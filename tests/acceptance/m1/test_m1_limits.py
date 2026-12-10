"""M1 acceptance: the runner that enforces CPU, memory and core limits (engine/limits.py) and the 2-minute test
wrapper (engine/testwrap.py).  Standard library only.

Kickoff rules 4 and 5: every test at most 2 minutes of CPU time, enforced by a wrapper; at most 4 idle cores,
never cores 18-19; total memory under 6 GiB; wait if free memory is below 4 GiB.
Machine share (coordinator, 2026-12-10): the cores and the memory cap this project may use are written in
config/resources.json and change when the sessions sharing the desktop renegotiate.  The runner reads them from
that file; it may choose idle cores only inside the configured set, the file can only tighten the kickoff limits,
and cores 18-19 are refused even if the file lists them.  No test below contains the configured core numbers.

Timing bounds (justified in prompts/001, section "Tolerances"): the runner polls at most every 0.25 s, so p busy
processes can overshoot a CPU limit by at most p x 0.25 s plus the time to deliver the kill; the tests allow
1.5 s for one process and 2.5 s for three.  CPU time can only be accrued more slowly on a busy machine, never
faster, so the upper bounds do not depend on the load.  Each test uses at most about 6 s of CPU and 0.4 GiB.

Safety: every child script starts with CHILD_GUARD (the kernel ends it after 20 s of CPU or 120 s of life) and
every test kills whatever it started when it ends (mark_children), so a runner that fails to kill fails the
test without leaving busy processes behind.
"""
import json
import os
import time
import unittest
from pathlib import Path

from _m1util import (CHILD_GUARD, FIX, PY, RESOURCES, allowed_cores, api, configured_cores, load, mark_children,
                     tmpdir, write_resources)

MIB = 1 << 20
GIB = 1 << 30

SPIN = "while True:\n    pass\n"


def child(code):
    return [PY, "-I", "-B", "-c", CHILD_GUARD + code]


def gone(pid):
    """True if the process no longer runs (absent, or a zombie waiting to be collected)."""
    try:
        with open(f"/proc/{pid}/stat") as fh:
            return fh.read().rsplit(")", 1)[1].split()[0] == "Z"
    except (FileNotFoundError, ProcessLookupError):
        return True


class LimitsCase(unittest.TestCase):
    def setUp(self):
        mark_children(self)

    def run_limited(self, argv, **kw):
        kw.setdefault("cpu_seconds", 20)
        kw.setdefault("mem_bytes", 512 * MIB)
        kw.setdefault("cores", allowed_cores(1))
        kw.setdefault("wall_seconds", 60)
        return api("limits").run_limited(argv, **kw)


class TestRunLimited(LimitsCase):
    def test_normal_completion(self):
        d = tmpdir(self)
        r = self.run_limited(child("print('ok')"), stdout_path=str(d / "out.txt"))
        self.assertEqual((r["status"], r["returncode"]), ("OK", 0))
        self.assertEqual((d / "out.txt").read_text().strip(), "ok")
        self.assertLess(r["cpu_seconds"], 5)
        self.assertGreater(r["peak_rss_bytes"], 0)

    def test_nonzero_exit_is_failed(self):
        r = self.run_limited(child("import sys; sys.exit(3)"))
        self.assertEqual((r["status"], r["returncode"]), ("FAILED", 3))

    def test_cpu_limit_kills(self):
        t0 = time.monotonic()
        r = self.run_limited(child(SPIN), cpu_seconds=2)
        self.assertEqual(r["status"], "KILLED_CPU")
        self.assertGreaterEqual(r["cpu_seconds"], 0.8 * 2)
        self.assertLessEqual(r["cpu_seconds"], 2 + 1.5)
        self.assertLess(time.monotonic() - t0, 30)

    def test_cpu_limit_counts_the_whole_process_tree(self):
        d = tmpdir(self)
        code = ("import os, signal\n"
                f"pids = open({str(d / 'pids')!r}, 'w')\n"
                "for i in range(3):\n"
                "    pid = os.fork()\n"
                "    if pid == 0:\n"
                "        signal.alarm(120)\n"
                "        while True:\n"
                "            pass\n"
                "    pids.write(str(pid) + '\\n'); pids.flush()\n"
                "os.wait()\n")
        r = self.run_limited(child(code), cpu_seconds=3, cores=allowed_cores(min(3, len(configured_cores()))))
        self.assertEqual(r["status"], "KILLED_CPU")
        self.assertGreaterEqual(r["cpu_seconds"], 0.8 * 3)
        self.assertLessEqual(r["cpu_seconds"], 3 + 2.5)      # a per-process limit would let this reach 9 s
        pids = [int(x) for x in (d / "pids").read_text().split()]
        self.assertEqual(len(pids), 3)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not all(gone(p) for p in pids):
            time.sleep(0.1)
        self.assertTrue(all(gone(p) for p in pids), "a grandchild survived the kill")

    def test_cpu_limit_counts_children_that_already_exited(self):
        d = tmpdir(self)
        burn = "import time\nwhile time.process_time() < 1.0:\n    pass\n"
        code = ("import subprocess, sys\n"
                "for i in range(6):\n"
                f"    subprocess.run([sys.executable, '-I', '-B', '-c', {burn!r}], check=True)\n"
                f"    open({str(d)!r} + '/done' + str(i), 'w').close()\n")
        r = self.run_limited(child(code), cpu_seconds=3)
        self.assertEqual(r["status"], "KILLED_CPU")
        done = len(list(Path(d).glob("done*")))
        self.assertLessEqual(done, 4)                         # 6 would mean finished children were not counted
        self.assertLessEqual(r["cpu_seconds"], 3 + 1.5 + 1.0)  # + one whole child that may just have finished

    def test_memory_limit_kills(self):
        code = ("import time\n"
                "b = bytearray(400 * 1024 * 1024)\n"
                "for i in range(0, len(b), 4096):\n"
                "    b[i] = 1\n"
                "time.sleep(30)\n")
        t0 = time.monotonic()
        r = self.run_limited(child(code), mem_bytes=150 * MIB)
        self.assertEqual(r["status"], "KILLED_MEMORY")
        self.assertLess(time.monotonic() - t0, 20)
        self.assertGreaterEqual(r["peak_rss_bytes"], 100 * MIB)

    def test_memory_limit_counts_the_whole_process_tree(self):
        code = ("import os, signal, time\n"
                "for i in range(2):\n"
                "    if os.fork() == 0:\n"
                "        signal.alarm(60)\n"
                "        b = bytearray(120 * 1024 * 1024)\n"
                "        for j in range(0, len(b), 4096):\n"
                "            b[j] = 1\n"
                "        time.sleep(30)\n"
                "        os._exit(0)\n"
                "time.sleep(30)\n")
        r = self.run_limited(child(code), mem_bytes=200 * MIB)     # each child alone stays under the limit
        self.assertEqual(r["status"], "KILLED_MEMORY")

    def test_memory_under_the_limit_is_untouched(self):
        code = ("b = bytearray(50 * 1024 * 1024)\n"
                "for i in range(0, len(b), 4096):\n"
                "    b[i] = 1\n"
                "print(len(b))\n")
        r = self.run_limited(child(code), mem_bytes=300 * MIB)
        self.assertEqual(r["status"], "OK")
        self.assertGreaterEqual(r["peak_rss_bytes"], 40 * MIB)
        self.assertLess(r["peak_rss_bytes"], 300 * MIB)

    def test_wall_limit_kills_a_sleeper(self):
        t0 = time.monotonic()
        r = self.run_limited(child("import time; time.sleep(60)"), wall_seconds=1)
        self.assertEqual(r["status"], "KILLED_WALL")
        self.assertLess(time.monotonic() - t0, 10)
        self.assertLess(r["cpu_seconds"], 2)

    def test_child_runs_on_the_given_cores_at_the_configured_niceness(self):
        d = tmpdir(self)
        cores = allowed_cores(1)
        r = self.run_limited(child("import os; print([sorted(os.sched_getaffinity(0)), os.nice(0)])"), cores=cores,
                             stdout_path=str(d / "aff.txt"))
        self.assertEqual(r["status"], "OK")
        affinity, nice = json.loads((d / "aff.txt").read_text())
        self.assertEqual(affinity, sorted(cores))
        self.assertEqual(sorted(r["cores"]), sorted(cores))
        self.assertGreaterEqual(nice, load(RESOURCES).get("nice", 0))

    def test_refused_requests(self):
        L = api("limits")
        ok = allowed_cores(1)
        argv = child("print('must not run')")
        bad = [dict(cores=[18]), dict(cores=[19]), dict(cores=ok + [19]), dict(cores=[]),
               dict(cores=[10 ** 6]),                          # not a core of this machine
               dict(mem_bytes=6 * GIB + 1), dict(mem_bytes=0), dict(cpu_seconds=0), dict(cpu_seconds=-1)]
        for kw in bad:
            with self.assertRaises(L.LimitError, msg=str(kw)):
                self.run_limited(argv, **kw)

    def test_child_environment(self):
        d = tmpdir(self)
        os.environ["SU2QC_M1_TEST_API_KEY"] = "dummy-value-not-a-key"
        self.addCleanup(os.environ.pop, "SU2QC_M1_TEST_API_KEY", None)
        code = ("import os, json\n"
                "names = ['PYTHONDONTWRITEBYTECODE', 'OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',\n"
                "         'RAYON_NUM_THREADS', 'SU2QC_M1_TEST_API_KEY', 'M1_EXTRA']\n"
                "print(json.dumps({n: os.environ.get(n) for n in names}))\n")
        r = self.run_limited(child(code), env={"M1_EXTRA": "x"}, stdout_path=str(d / "env.txt"))
        self.assertEqual(r["status"], "OK")
        got = json.loads((d / "env.txt").read_text())
        want = {"PYTHONDONTWRITEBYTECODE": "1", "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1",
                "MKL_NUM_THREADS": "1", "RAYON_NUM_THREADS": "1", "SU2QC_M1_TEST_API_KEY": None, "M1_EXTRA": "x"}
        self.assertEqual(got, want)
        # the thread count is part of a task (the stored L3 gate result needs 2 or more transpiler threads):
        # a value given by the task wins over the default, so the result never depends on how many cores were idle
        r = self.run_limited(child(code), env={"RAYON_NUM_THREADS": "2", "M1_EXTRA": "x"},
                             stdout_path=str(d / "env2.txt"))
        self.assertEqual(json.loads((d / "env2.txt").read_text()), dict(want, RAYON_NUM_THREADS="2"))


class TestMachineShare(LimitsCase):
    """config/resources.json decides which cores and how much memory; the code only knows the kickoff's ceilings."""

    def res(self, cores, **kw):
        return str(write_resources(tmpdir(self) / "resources.json", cores, **kw))

    def spec(self, cores):
        return ",".join(str(c) for c in cores)

    def test_project_file_is_the_default(self):
        L = api("limits")
        r = L.load_resources()                                  # no argument: <project>/config/resources.json
        self.assertEqual(r["cores"], configured_cores())
        self.assertEqual(r["max_total_mem_bytes"], int(min(load(RESOURCES)["max_total_mem_gib"], 6) * GIB))
        self.assertEqual(r["min_free_mem_bytes"], int(max(load(RESOURCES)["min_free_mem_gib"], 4) * GIB))
        self.assertFalse(set(r["cores"]) & {18, 19})
        outside = sorted(set(range(os.cpu_count())) - set(configured_cores()) - {18, 19})
        if outside:                                             # a core of this machine the file does not give us
            with self.assertRaises(L.LimitError):
                self.run_limited(child("print('must not run')"), cores=outside[:1])
            idle_everywhere = {c: 0.0 for c in range(os.cpu_count())}
            self.assertTrue(set(L.pick_idle_cores(idle_everywhere, n=1)) <= set(configured_cores()))

    def test_core_outside_the_configured_set_is_refused(self):
        L = api("limits")
        mine = allowed_cores(1)
        res = self.res(self.spec(mine))                         # a share of exactly one core
        d = tmpdir(self)
        r = self.run_limited(child("print('ran')"), cores=mine, resources=res, stdout_path=str(d / "o.txt"))
        self.assertEqual(r["status"], "OK")
        others = sorted(set(range(os.cpu_count())) - set(mine) - {18, 19})
        for cores in ([others[0]], mine + [others[0]], [others[-1]]):
            with self.assertRaises(L.LimitError, msg=str(cores)):
                self.run_limited(child("print('must not run')"), cores=cores, resources=res)

    def test_cores_18_and_19_are_refused_even_if_the_file_lists_them(self):
        L = api("limits")
        mine = allowed_cores(1)
        res = self.res(self.spec(mine + [18, 19]), forbidden=[])     # a file that tries to hand them out
        self.assertEqual(L.load_resources(res)["cores"], mine)
        for cores in ([18], [19], mine + [18]):
            with self.assertRaises(L.LimitError, msg=str(cores)):
                self.run_limited(child("print('must not run')"), cores=cores, resources=res)
        idle = {c: 0.0 for c in range(20)}
        self.assertEqual(L.pick_idle_cores(idle, n=4, resources=self.res("16-19", forbidden=[])), [16, 17])

    def test_idle_cores_are_chosen_inside_the_configured_set_only(self):
        L = api("limits")
        busy = {c: 0.02 for c in range(20)}
        busy.update({0: 0.0, 1: 0.0, 4: 0.01, 5: 0.95, 6: 0.60, 18: 0.0, 19: 0.0})
        res = self.res("3-8")
        self.assertEqual(L.pick_idle_cores(busy, n=4, resources=res), [4, 3, 7, 8])   # idlest first, ties by number
        self.assertEqual(L.pick_idle_cores(busy, n=1, resources=res), [4])
        self.assertEqual(L.pick_idle_cores(busy, n=2, resources=self.res("5-6")), [])  # nothing idle: the caller waits
        with self.assertRaises(L.LimitError):
            L.pick_idle_cores(busy, n=5, resources=self.res("0-17"))                   # never more than 4 cores
        few = {c: 0.9 for c in range(20)}
        few.update({7: 0.10, 9: 0.24, 11: 0.26, 12: 0.5})
        self.assertEqual(L.pick_idle_cores(few, n=4, resources=self.res("0-17")), [7, 9])   # idle = below 0.25
        self.assertEqual(L.IDLE_BUSY_BELOW, 0.25)

    def test_more_than_four_cores_is_refused_whatever_the_file_says(self):
        L = api("limits")
        res = self.res("0-17")
        with self.assertRaises(L.LimitError):
            self.run_limited(child("print('must not run')"), cores=[0, 1, 2, 3, 4], resources=res)

    def test_memory_cap_comes_from_the_file_and_can_only_tighten(self):
        L = api("limits")
        mine = allowed_cores(1)
        res3 = self.res(self.spec(mine), max_total_mem_gib=3)
        with self.assertRaises(L.LimitError):
            self.run_limited(child("print('must not run')"), mem_bytes=3 * GIB + 1, cores=mine, resources=res3)
        res1 = self.res(self.spec(mine), max_total_mem_gib=0.25)
        with self.assertRaises(L.LimitError):
            self.run_limited(child("print('must not run')"), mem_bytes=300 * MIB, cores=mine, resources=res1)
        loose = self.res(self.spec(mine), max_total_mem_gib=64, min_free_mem_gib=0)   # looser than the kickoff
        r = L.load_resources(loose)
        self.assertEqual(r["max_total_mem_bytes"], 6 * GIB)
        self.assertEqual(r["min_free_mem_bytes"], 4 * GIB)
        with self.assertRaises(L.LimitError):
            self.run_limited(child("print('must not run')"), mem_bytes=6 * GIB + 1, cores=mine, resources=loose)

    def test_niceness_comes_from_the_file(self):
        now = os.nice(0)                                        # this test process may already run niced
        if now >= 19:
            self.skipTest("already at the lowest priority; nothing to distinguish")
        want = min(19, now + 3)
        mine = allowed_cores(1)
        d = tmpdir(self)
        r = self.run_limited(child("import os; print(os.nice(0))"), cores=mine, stdout_path=str(d / "n.txt"),
                             resources=self.res(self.spec(mine), nice=want))
        self.assertEqual(r["status"], "OK")
        self.assertEqual(int((d / "n.txt").read_text()), want)   # child niceness = max(current, configured)

    def test_unreadable_share_refuses_everything(self):
        L = api("limits")
        d = tmpdir(self)
        (d / "broken.json").write_text('{"cores": ')
        (d / "nocores.json").write_text('{"max_total_mem_gib": 3, "min_free_mem_gib": 4}')
        (d / "badcores.json").write_text('{"cores": "seven", "max_total_mem_gib": 3, "min_free_mem_gib": 4}')
        for name in ("broken.json", "nocores.json", "badcores.json", "missing.json"):
            with self.assertRaises(L.LimitError, msg=name):
                L.load_resources(str(d / name))
            with self.assertRaises(L.LimitError, msg=name):
                self.run_limited(child("print('must not run')"), resources=str(d / name))

    def meminfo(self, available_gib):
        p = tmpdir(self) / "meminfo"
        p.write_text(f"MemTotal:       32693700 kB\nMemFree:         1000000 kB\n"
                     f"MemAvailable:   {int(available_gib * 1024 * 1024)} kB\nSwapTotal:      41082968 kB\n")
        return str(p)

    def test_admission_rule(self):
        L = api("limits")
        six = self.res("0-3", max_total_mem_gib=6)
        three = self.res("0-3", max_total_mem_gib=3)
        cases = [  # (share, available GiB, request GiB, already running GiB, admit?)
            (six, 3.0, 0.5, 0.0, False),      # free memory already below 4 GiB: wait
            (six, 10.0, 5.0, 2.0, False),     # 7 GiB of own jobs: over the 6 GiB total
            (six, 10.0, 2.0, 1.0, True),
            (six, 4.5, 1.0, 0.0, False),      # the job itself would take free memory below 4 GiB
            (six, 10.0, 6.0, 0.0, True),      # exactly the cap, exactly 4 GiB left: allowed
            (six, 10.0, 6.0, 0.001, False),
            (three, 10.0, 2.0, 1.0, True),    # exactly the configured 3 GiB
            (three, 10.0, 2.0, 1.5, False),   # over the configured total although under the kickoff's 6 GiB
            (three, 10.0, 3.5, 0.0, False),
        ]
        for res, avail, req, running, admit in cases:
            r = L.admission(mem_request_bytes=int(req * GIB), running_bytes=int(running * GIB),
                            meminfo_path=self.meminfo(avail), resources=res)
            self.assertEqual(r["admit"], admit, (avail, req, running, r))
            self.assertTrue(isinstance(r["reason"], str) and (admit or r["reason"]))

    def test_measured_core_load(self):
        L = api("limits")
        busy = L.core_busy_fractions(sample_seconds=0.2)
        self.assertEqual(sorted(busy), list(range(os.cpu_count())))
        self.assertTrue(all(0.0 <= v <= 1.0 for v in busy.values()))

    def test_kickoff_ceilings_are_constants(self):
        L = api("limits")
        self.assertEqual(L.MAX_CORES, 4)
        self.assertEqual(set(L.FORBIDDEN_CORES), {18, 19})
        self.assertEqual(L.MAX_TOTAL_MEM_BYTES, 6 * GIB)
        self.assertEqual(L.MIN_FREE_MEM_BYTES, 4 * GIB)
        self.assertEqual(L.TEST_CPU_SECONDS, 120)


class TestTwoMinuteWrapper(LimitsCase):
    """engine/testwrap.py runs each test id in its own limited process (kickoff rule 4)."""
    START = str(FIX / "wrap_cases")
    IDS = ["wrapfix_cases.Cases.test_quick_pass", "wrapfix_cases.Cases.test_quick_fail",
           "wrapfix_cases.Cases.test_spins_forever"]

    def test_each_test_is_limited_and_reported(self):
        W = api("testwrap")
        r = W.run_tests(self.IDS, start_dir=self.START, cpu_seconds=2, cores=allowed_cores(1))
        by = {t["id"]: t for t in r["tests"]}
        self.assertEqual(by[self.IDS[0]]["status"], "PASS")
        self.assertEqual(by[self.IDS[1]]["status"], "FAIL")
        self.assertEqual(by[self.IDS[2]]["status"], "KILLED_CPU")
        self.assertLessEqual(by[self.IDS[2]]["cpu_seconds"], 2 + 1.5)
        self.assertFalse(r["ok"])
        self.assertEqual(r["cpu_limit_seconds"], 2)
        r = W.run_tests(self.IDS[:1], start_dir=self.START, cpu_seconds=2, cores=allowed_cores(1))
        self.assertTrue(r["ok"])

    def test_default_limit_is_two_minutes_and_cannot_be_raised(self):
        W, L = api("testwrap"), api("limits")
        r = W.run_tests(self.IDS[:1], start_dir=self.START, cores=allowed_cores(1))
        self.assertEqual(r["cpu_limit_seconds"], 120)
        with self.assertRaises(L.LimitError):
            W.run_tests(self.IDS[:1], start_dir=self.START, cpu_seconds=121, cores=allowed_cores(1))

    def test_default_cores_come_from_the_machine_share(self):
        W = api("testwrap")
        r = W.run_tests(self.IDS[:1], start_dir=self.START)     # no cores given: the wrapper asks the runner
        self.assertTrue(r["ok"])
        self.assertTrue(r["tests"][0]["cores"])
        self.assertTrue(set(r["tests"][0]["cores"]) <= set(configured_cores()))


if __name__ == "__main__":
    unittest.main()
