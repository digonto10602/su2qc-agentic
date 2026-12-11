"""Unit tests of engine/limits.py (step 1.1): small, fast, with their own child-process cleanup.

The locked acceptance tests (tests/acceptance/m1/test_m1_limits.py) check the behaviour the plan promises; these
tests check the pieces: parsing, environment scrubbing, accounting, both memory-enforcement modes, cleanup.
"""
import json
import os
import signal
import subprocess
import time
import unittest
from collections import namedtuple
from pathlib import Path
from unittest import mock

from _util import GIB, MIB, PY, ROOT, child, mark_children, project_share, tmpdir, write_share
from engine import limits as L

ENGINE_DIR = ROOT / "engine"


class TestParsing(unittest.TestCase):
    def test_core_lists(self):
        self.assertEqual(L.parse_core_list("7-9"), [7, 8, 9])
        self.assertEqual(L.parse_core_list("3,5-6"), [3, 5, 6])
        self.assertEqual(L.parse_core_list(" 2 , 0-1 ,1"), [0, 1, 2])
        for bad in ("", "seven", "9-7", "1-", "-1", "1,,2", "1;2", None, 7, ["7"]):
            with self.assertRaises(ValueError, msg=repr(bad)):
                L.parse_core_list(bad)

    def test_absurd_core_ranges_cost_nothing(self):
        t0 = time.monotonic()
        self.assertEqual(L.parse_core_list("0-999999999"), list(range(os.cpu_count())))
        self.assertEqual(L.parse_core_list("5000-999999999"), [])          # nothing of it exists on this machine
        self.assertEqual(L.parse_core_list("3,2-4", limit=4), [2, 3])
        with self.assertRaises(ValueError):
            L.parse_core_list("0-" + "9" * 300)
        self.assertLess(time.monotonic() - t0, 1.0)

    def test_proc_stat_with_awkward_command_name(self):
        # pid 4242, comm "(a) b (c", state S, ppid 7, pgrp 4242, session 4242; utime 150 stime 50 cutime 100 cstime 0 ticks
        fields = ["S", "7", "4242", "4242", "0", "-1", "4194304", "10", "0", "0", "0",
                  "150", "50", "100", "0", "20", "0", "1", "0", "99", "1000", "25"]
        line = "4242 ((a) b (c) " + " ".join(fields) + " 0 0\n"
        got = L.parse_proc_stat(line)
        tick = os.sysconf("SC_CLK_TCK")
        self.assertEqual((got["pid"], got["state"], got["ppid"], got["sid"]), (4242, "S", 7, 4242))
        self.assertAlmostEqual(got["cpu_seconds"], 300 / tick)          # utime + stime + cutime + cstime
        self.assertEqual(got["rss_bytes"], 25 * os.sysconf("SC_PAGE_SIZE"))

    def test_tree_members(self):
        def rec(pid, ppid, sid, state="S"):
            return {"pid": pid, "state": state, "ppid": ppid, "sid": sid, "cpu_seconds": 1.0, "rss_bytes": 10}
        records = [rec(100, 1, 100), rec(101, 100, 100), rec(102, 101, 100),       # the session
                   rec(103, 101, 103),                                              # left the session, parent known
                   rec(104, 103, 104),                                              # its child: found through parents
                   rec(200, 1, 200), rec(201, 200, 200),                            # somebody else
                   rec(100 + 9, 1, 100, "Z")]                                       # a zombie of the session
        pids = sorted(m["pid"] for m in L.tree_members(records, 100))
        self.assertEqual(pids, [100, 101, 102, 103, 104, 109])


class TestResources(unittest.TestCase):
    def share(self, **kw):
        return write_share(tmpdir(self) / "r.json", **kw)

    def test_tightening_and_owner_reserve(self):
        r = L.load_resources(self.share(cores="0-3", max_total_mem_gib=64, min_free_mem_gib=1))
        self.assertEqual((r["max_total_mem_bytes"], r["min_free_mem_bytes"]), (6 * GIB, 4 * GIB))
        # the floor never lies below the owner's reserve, whatever the kickoff floor is
        r = L.load_resources(self.share(min_free_mem_gib=1, owner_reserve_gib=5))
        self.assertEqual(r["min_free_mem_bytes"], 5 * GIB)
        r = L.load_resources(self.share(max_total_mem_gib=0.25))
        self.assertEqual(r["max_total_mem_bytes"], GIB // 4)

    def test_cores_lose_forbidden_ones_from_both_sources(self):
        r = L.load_resources(self.share(cores="16-19,2", forbidden_cores=[17]))
        self.assertEqual(r["cores"], [2, 16])
        with self.assertRaises(L.LimitError):                          # nothing left: fail closed
            L.load_resources(self.share(cores="18-19", forbidden_cores=[]))

    def test_other_keys_are_ignored_and_bad_values_refused(self):
        L.load_resources(self.share(_comment="x", gpu="shared", memory_enforcement="whatever"))
        bad = [dict(max_total_mem_gib=0), dict(max_total_mem_gib=-1), dict(max_total_mem_gib=True),
               dict(max_total_mem_gib="3"), dict(min_free_mem_gib=float("nan")), dict(nice=20), dict(nice=-1),
               dict(nice=True), dict(nice=1.5), dict(forbidden_cores=["18"]), dict(forbidden_cores=18),
               dict(owner_reserve_gib=-1), dict(cores="9-7")]
        for kw in bad:
            with self.assertRaises(L.LimitError, msg=str(kw)):
                L.load_resources(self.share(**kw))
        path = tmpdir(self) / "list.json"
        path.write_text("[1, 2]")
        with self.assertRaises(L.LimitError):
            L.load_resources(str(path))

    def test_absurd_core_range_in_the_share_file(self):
        t0 = time.monotonic()
        r = L.load_resources(self.share(cores="0-999999999"))
        self.assertEqual(r["cores"], sorted(set(range(os.cpu_count())) - {18, 19}))
        self.assertLess(time.monotonic() - t0, 1.0)
        with self.assertRaises(L.LimitError):                                # nothing of it on this machine
            L.load_resources(self.share(cores="5000-999999999"))

    def test_no_core_number_of_the_share_in_engine_code(self):
        spec = json.loads(L.DEFAULT_RESOURCES.read_text())["cores"]
        for source in ENGINE_DIR.glob("*.py"):
            text = source.read_text()
            self.assertFalse(f'"{spec}"' in text or f"'{spec}'" in text, source.name)

    def test_project_share_has_no_forbidden_core(self):
        r = L.load_resources()
        self.assertFalse(set(r["cores"]) & {18, 19})
        self.assertGreaterEqual(r["min_free_mem_bytes"], 4 * GIB)


class TestEnvironment(unittest.TestCase):
    def test_secret_looking_names_are_dropped(self):
        base = {"PATH": "/usr/bin", "XDG_RUNTIME_DIR": "/run/user/1000", "HOME": "/h",
                "NVIDIA_API_KEY": "a", "github_token": "b", "DB_PASSWORD": "c", "AWS_SECRET_ACCESS_KEY": "d",
                "SERVICE_CREDENTIALS": "e", "MYSQL_PASSWD": "f", "SSH_KEYGEN_X": "g"}
        got = L.build_environment(None, base=base)
        self.assertEqual({k for k in got if k in base}, {"PATH", "XDG_RUNTIME_DIR", "HOME"})

    def test_pins_defaults_and_task_override(self):
        got = L.build_environment({"RAYON_NUM_THREADS": "2", "EXTRA": "x"}, base={"PATH": "p"})
        self.assertEqual(got["RAYON_NUM_THREADS"], "2")
        self.assertEqual(got["OMP_NUM_THREADS"], "1")
        self.assertEqual(got["PYTHONDONTWRITEBYTECODE"], "1")
        self.assertEqual(got["EXTRA"], "x")
        for name in L.THREAD_ENV:
            self.assertIn(name, got)

    def test_task_env_is_the_tasks_own_decision(self):
        # the scrub applies to what the runner inherits; a variable the task itself names is passed on
        got = L.build_environment({"MY_TOKEN_FILE": "x"}, base={"A_TOKEN": "t"})
        self.assertNotIn("A_TOKEN", got)
        self.assertEqual(got["MY_TOKEN_FILE"], "x")


class TestAdmission(unittest.TestCase):
    def meminfo(self, kib_text):
        path = tmpdir(self) / "meminfo"
        path.write_text(kib_text)
        return str(path)

    def setUp(self):
        self.share = write_share(tmpdir(self) / "r.json", cores="0-3", max_total_mem_gib=3, min_free_mem_gib=4,
                                 owner_reserve_gib=2)

    def avail(self, gib):
        return self.meminfo(f"MemTotal: 1 kB\nMemAvailable: {int(gib * 1024 * 1024)} kB\n")

    def test_boundaries_and_reasons(self):
        ask = lambda avail, req, running: L.admission(int(req * GIB), self.avail(avail), int(running * GIB), self.share)
        self.assertTrue(ask(7.0, 3.0, 0.0)["admit"])                      # exactly the cap and exactly the floor left
        refused = ask(7.0 - 1 / 1024, 3.0, 0.0)
        self.assertFalse(refused["admit"])
        self.assertIn("floor", refused["reason"])
        over = ask(20.0, 1.0, 2.5)
        self.assertFalse(over["admit"])
        self.assertIn("cap", over["reason"])
        self.assertFalse(ask(3.99, 0.0, 0.0)["admit"])                    # below the floor even for a tiny job
        self.assertTrue(ask(4.0, 0.0, 0.0)["admit"])

    def test_bad_input_and_unreadable_meminfo(self):
        with self.assertRaises(L.LimitError):
            L.admission(-1, self.avail(10), 0, self.share)
        with self.assertRaises(L.LimitError):
            L.admission(1.5, self.avail(10), 0, self.share)
        with self.assertRaises(L.LimitError):
            L.admission(1, self.avail(10), -5, self.share)
        with self.assertRaises(L.LimitError):
            L.admission(1, self.meminfo("MemTotal: 5 kB\n"), 0, self.share)
        with self.assertRaises(L.LimitError):
            L.admission(1, str(tmpdir(self) / "absent"), 0, self.share)


class TestIdleCores(unittest.TestCase):
    def setUp(self):
        self.share = write_share(tmpdir(self) / "r.json", cores="2-5")

    def test_threshold_is_strict_and_input_is_validated(self):
        busy = {2: 0.25, 3: 0.2499, 4: 0.0, 5: 0.5, 6: 0.0}
        self.assertEqual(L.pick_idle_cores(busy, n=4, resources=self.share), [4, 3])      # 0.25 itself is busy
        self.assertEqual(L.pick_idle_cores({}, n=2, resources=self.share), [])
        for n in (0, -1, 5, True, 2.0, None):
            with self.assertRaises(L.LimitError, msg=repr(n)):
                L.pick_idle_cores(busy, n=n, resources=self.share)


class TestRunningJobs(unittest.TestCase):
    def entry(self, directory, name, pid, start, mem):
        path = Path(directory) / name
        path.write_text(json.dumps({"pid": pid, "start_ticks": start, "mem_bytes": mem, "command": "x"}))
        return path

    def test_sum_stale_and_damaged(self):
        d = tmpdir(self)
        self.assertEqual(L.running_job_bytes(d / "absent"), 0)
        me = L._process_start_ticks(os.getpid())
        self.entry(d, "a.json", os.getpid(), me, 100)
        self.entry(d, "b.json", os.getpid(), me, 23)
        stale = self.entry(d, "c.json", os.getpid(), me + 1, 1000)        # same pid, other start time: pid reuse
        gone = self.entry(d, "d.json", 2 ** 22 + 12345, 5, 1000)           # no such process
        self.assertEqual(L.running_job_bytes(d), 123)
        self.assertFalse(stale.exists() or gone.exists())                  # stale records are removed
        (d / "e.json").write_text("{not json")
        with self.assertRaises(L.LimitError):                              # a damaged record is never skipped silently
            L.running_job_bytes(d)

    def test_run_limited_records_the_job_while_it_runs_and_removes_it(self):
        mark_children(self)
        d = tmpdir(self)
        out = d / "listing.txt"
        code = f"import os; open({str(out)!r}, 'w').write(__import__('json').dumps(os.listdir({str(d / 'jobs')!r})))"
        with mock.patch.object(L, "RUNNING_DIR", d / "jobs"):
            # The memory limit is not what this test is about, and it must not depend on the size of the calling
            # process: the child is measured while it is still a fork of the runner, which in the full unit run is
            # a large process (88 MB seen against 64 MiB, KILLED_MEMORY).
            r = L.run_limited(child(code), cpu_seconds=10, mem_bytes=512 * MIB, cores=project_share()[:1],
                              wall_seconds=30)
            self.assertEqual(r["status"], "OK", r)
            listing = json.loads(out.read_text())
            self.assertEqual(len(listing), 1, listing)                       # one record existed during the run
            self.assertEqual(list((d / "jobs").glob("*")), [])             # and is gone afterwards
            self.assertEqual(L.running_job_bytes(), 0)

    def test_no_record_is_left_when_the_start_fails(self):
        d = tmpdir(self)
        with mock.patch.object(L, "RUNNING_DIR", d / "jobs"):
            with mock.patch.object(L.subprocess, "Popen", side_effect=OSError("cannot fork")):
                with self.assertRaises(OSError):
                    L.run_limited(child("print(1)"), cpu_seconds=5, mem_bytes=MIB, cores=project_share()[:1])
            self.assertTrue((d / "jobs").is_dir())                        # the record had been written ...
            self.assertEqual(list((d / "jobs").glob("*")), [])             # ... and was removed again


Rusage = namedtuple("Rusage", "ru_utime ru_stime ru_maxrss")


class TestFinalStatus(unittest.TestCase):
    def report(self, status=None, cpu=1.0, peak=10 * MIB, exit_code=0, ru=(0.0, 0.0, 0), scope=False, cpu_limit=5,
               mem_limit=100 * MIB):
        outcome = {"status": status, "cpu": cpu, "peak": peak, "rusage": Rusage(*ru), "exit_code": exit_code}
        return L._final_report(outcome, cpu_limit, mem_limit, [0], time.monotonic(), scope)

    def test_plain_outcomes(self):
        self.assertEqual(self.report()["status"], "OK")
        self.assertEqual(self.report(exit_code=3)["status"], "FAILED")
        self.assertEqual(self.report(status="KILLED_WALL", exit_code=-9)["status"], "KILLED_WALL")

    def test_kernel_accounting_can_only_raise_the_numbers(self):
        r = self.report(cpu=1.0, peak=10 * MIB, ru=(0.7, 0.6, 20 * 1024))        # ru_maxrss is in KiB
        self.assertAlmostEqual(r["cpu_seconds"], 1.3)
        self.assertEqual(r["peak_rss_bytes"], 20 * MIB)

    def test_overrun_between_two_polls_is_an_error_not_ok(self):
        self.assertEqual(self.report(ru=(5.5, 0.0, 0))["status"], "KILLED_CPU")
        self.assertEqual(self.report(ru=(1.0, 0.0, 101 * 1024))["status"], "KILLED_MEMORY")

    def test_kernel_kill_at_the_memory_limit_is_recognised_only_with_the_scope(self):
        hit = dict(exit_code=-signal.SIGKILL, peak=90 * MIB)
        self.assertEqual(self.report(scope=True, **hit)["status"], "KILLED_MEMORY")
        self.assertEqual(self.report(scope=False, **hit)["status"], "FAILED")
        self.assertEqual(self.report(scope=True, exit_code=-signal.SIGKILL, peak=10 * MIB)["status"], "FAILED")


class TestRequestValidation(unittest.TestCase):
    def go(self, **kw):
        args = dict(argv=child("print(1)"), cpu_seconds=5, mem_bytes=64 * MIB, cores=project_share()[:1])
        args.update(kw)
        return L.run_limited(**args)

    def test_bad_requests_raise_before_anything_starts(self):
        d = tmpdir(self)
        marker = d / "ran"
        argv = child(f"open({str(marker)!r}, 'w').close()")
        bad = [dict(argv=[]), dict(argv="echo hi"), dict(argv=[""]), dict(argv=[PY, 3]),
               dict(argv=["/nonexistent/program"]), dict(argv=["no-such-program-su2qc"]), dict(argv=["/etc"]),
               dict(cores="7"), dict(cores=[True]), dict(cores=project_share()[:1] * 2),
               dict(cores=[0, 1, 2, 3, 4]), dict(cpu_seconds=True), dict(cpu_seconds=float("nan")),
               dict(cpu_seconds="5"), dict(mem_bytes=1.5 * MIB), dict(mem_bytes=True), dict(wall_seconds=0),
               dict(wall_seconds=-1), dict(wall_seconds="9"), dict(cwd=str(d / "nope")), dict(env={"A": 1}),
               dict(env=["A=1"]), dict(resources=str(d / "no-such-share.json"))]
        for kw in bad:
            kw.setdefault("argv", argv)
            with self.assertRaises(L.LimitError, msg=str(kw)):
                self.go(**kw)
        self.assertFalse(marker.exists())

    def test_required_scope_that_does_not_exist_is_an_error(self):
        with mock.patch.dict(L._SCOPE_PROBE, {"available": False}):
            with self.assertRaises(L.LimitError):
                self.go(kernel_memory_scope=True)
            self.assertEqual(self.go(kernel_memory_scope=None)["memory_enforcement"], "polling")


class RunnerCase(unittest.TestCase):
    """Behaviour of the runner in both memory-enforcement modes."""
    MODES = (False, None)               # polling only; and "whatever works here" (the systemd scope when available)

    def setUp(self):
        mark_children(self)

    def run_job(self, code, **kw):
        kw.setdefault("cpu_seconds", 20)
        kw.setdefault("mem_bytes", 256 * MIB)
        kw.setdefault("cores", project_share()[:1])
        kw.setdefault("wall_seconds", 60)
        return L.run_limited(child(code), **kw)


class TestRunner(RunnerCase):
    def test_output_files_working_directory_and_exit_code(self):
        d = tmpdir(self)
        for mode in self.MODES:
            r = self.run_job("import os, sys; print(os.getcwd()); print('oops', file=sys.stderr); sys.exit(7)",
                             cwd=str(d), stdout_path=str(d / "o"), stderr_path=str(d / "e"), kernel_memory_scope=mode)
            self.assertEqual((r["status"], r["returncode"]), ("FAILED", 7))
            self.assertEqual((d / "o").read_text().strip(), str(d.resolve()))
            self.assertEqual((d / "e").read_text().strip(), "oops")
            self.assertEqual(r["cores"], project_share()[:1])

    def test_cpu_and_wall_kills_in_both_modes(self):
        for mode in self.MODES:
            r = self.run_job("while True:\n    pass\n", cpu_seconds=1, kernel_memory_scope=mode)
            self.assertEqual(r["status"], "KILLED_CPU", mode)
            self.assertLess(r["cpu_seconds"], 1 + 1.5)
            r = self.run_job("import time; time.sleep(30)", wall_seconds=0.5, kernel_memory_scope=mode)
            self.assertEqual(r["status"], "KILLED_WALL", mode)

    # The memory-kill tests use polling only: the runner kills before the kernel does, so they leave no kernel OOM
    # message on a shared machine.  The kernel path has its own single test below.
    def test_memory_kill_by_polling(self):
        r = self.run_job("b = bytearray(300 * 1024 * 1024)\nfor i in range(0, len(b), 4096):\n    b[i] = 1\n"
                         "import time; time.sleep(30)", mem_bytes=100 * MIB, kernel_memory_scope=False)
        self.assertEqual(r["status"], "KILLED_MEMORY")
        self.assertGreaterEqual(r["peak_rss_bytes"], 60 * MIB)

    def test_memory_of_the_tree_is_summed_by_polling(self):
        code = ("import os, time\n"
                "for i in range(2):\n"
                "    if os.fork() == 0:\n"
                "        b = bytearray(70 * 1024 * 1024)\n"
                "        for j in range(0, len(b), 4096):\n"
                "            b[j] = 1\n"
                "        time.sleep(30)\n"
                "        os._exit(0)\n"
                "time.sleep(30)\n")
        r = self.run_job(code, mem_bytes=120 * MIB, kernel_memory_scope=False)    # each child alone fits
        self.assertEqual(r["status"], "KILLED_MEMORY")

    def test_kernel_oom_kill_of_one_process_ends_the_whole_job(self):
        # Two children of 120 MiB each under a limit of 200 MiB: the kernel kills one of them at MemoryMax, the
        # other one and the parent survive, and the polled sum may never show more than the limit.  Only the
        # cgroup's oom_kill counter shows the violation.  The runner runs inside a systemd scope of its own, as
        # inside a test wrapper: the job's scope must not be confused with it (this case was a real defect).
        if not L.systemd_scope_available():
            self.skipTest("no user service manager here: polling is the only memory enforcement")
        d = tmpdir(self)
        inner = ("import os, signal, time\n"
                 "for i in range(2):\n"
                 "    if os.fork() == 0:\n"
                 "        signal.alarm(60)\n"
                 "        b = bytearray(120 * 1024 * 1024)\n"
                 "        for j in range(0, len(b), 4096):\n"
                 "            b[j] = 1\n"
                 "        time.sleep(20)\n"
                 "        os._exit(0)\n"
                 "time.sleep(20)\n")
        outer = (f"import sys; sys.path.insert(0, {str(ROOT)!r})\n"
                 "from engine import limits as L\n"
                 f"r = L.run_limited({child(inner)!r}, cpu_seconds=10, mem_bytes={200 * MIB}, cores={project_share()[:1]!r},\n"
                 "                  wall_seconds=30)\n"
                 f"open({str(d / 'status')!r}, 'w').write(r['status'] + ' ' + r['memory_enforcement'] + ' ' + str(r['peak_rss_bytes']))\n")
        t0 = time.monotonic()
        r = self.run_job(outer, mem_bytes=GIB, cpu_seconds=15, wall_seconds=40, kernel_memory_scope=None)
        self.assertEqual(r["status"], "OK")
        status, enforcement, peak = (d / "status").read_text().split()
        self.assertEqual((status, enforcement), ("KILLED_MEMORY", "systemd-scope"))
        self.assertGreaterEqual(int(peak), 0.8 * 200 * MIB)      # memory.peak of the scope, not the 11 MB the poll saw
        self.assertLess(time.monotonic() - t0, 10)               # killed at once, not after the 20 s of sleeping

    def test_nothing_survives_a_normal_exit_either(self):
        d = tmpdir(self)
        pid_file = d / "pid"
        code = ("import subprocess, sys\n"
                f"p = subprocess.Popen([sys.executable, '-I', '-B', '-c', 'import time; time.sleep(50)'])\n"
                f"open({str(pid_file)!r}, 'w').write(str(p.pid))\n")           # the parent ends, the sleeper stays
        for mode in self.MODES:
            r = self.run_job(code, kernel_memory_scope=mode)
            self.assertEqual(r["status"], "OK")
            pid = int(pid_file.read_text())
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline and _alive(pid):
                time.sleep(0.05)
            self.assertFalse(_alive(pid), f"leftover child survived the run (mode {mode})")

    def test_child_that_left_the_session_is_still_killed_through_its_parent(self):
        d = tmpdir(self)
        pid_file = d / "pid"
        code = ("import os, time\n"
                "pid = os.fork()\n"
                "if pid == 0:\n"
                "    os.setsid()\n"
                f"    open({str(pid_file)!r}, 'w').write(str(os.getpid()))\n"
                "    while True:\n"
                "        pass\n"
                "time.sleep(30)\n")
        r = self.run_job(code, cpu_seconds=2, kernel_memory_scope=False)
        self.assertEqual(r["status"], "KILLED_CPU")                           # the escaped child's CPU is counted
        pid = int(pid_file.read_text())
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and _alive(pid):
            time.sleep(0.05)
        self.assertFalse(_alive(pid))

    # ---- F1: SIGTERM and SIGHUP end the runner like SIGINT: job killed, record removed
    def _signal_the_runner(self, signum, scope):
        d = tmpdir(self)
        pid_file = d / "pid"
        job = f"import os, time; open({str(pid_file)!r}, 'w').write(str(os.getpid())); time.sleep(50)"
        runner = (f"import sys, pathlib; sys.path.insert(0, {str(ROOT)!r})\n"
                  "from engine import limits as L\n"
                  f"L.RUNNING_DIR = pathlib.Path({str(d / 'jobs')!r})\n"
                  f"L.run_limited({child(job)!r}, cpu_seconds=10, mem_bytes={64 * MIB}, cores={project_share()[:1]!r},\n"
                  f"              wall_seconds=60, kernel_memory_scope={scope!r})\n")
        proc = subprocess.Popen(child(runner), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        self.addCleanup(proc.kill)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and not pid_file.exists():
            time.sleep(0.02)
        self.assertTrue(pid_file.exists(), "the job never started")
        job_pid = int(pid_file.read_text())
        self.assertEqual(len(list((d / "jobs").glob("*.json"))), 1)       # the record exists while the job runs
        proc.send_signal(signum)
        self.assertEqual(proc.wait(timeout=15), 128 + signum)            # ended by SystemExit(128 + signal)
        self.assertFalse(_alive(job_pid), "the job outlived the runner")
        self.assertEqual(list((d / "jobs").glob("*")), [], "the running-job record was left behind")

    def test_sigterm_kills_the_job_and_removes_the_record(self):
        self._signal_the_runner(signal.SIGTERM, False)

    def test_sighup_kills_the_job_and_removes_the_record(self):
        self._signal_the_runner(signal.SIGHUP, None)               # also with the scope where it exists

    def test_termination_handlers_are_restored_and_ignored_signals_stay_ignored(self):
        before = {s: signal.getsignal(s) for s in L.TERMINATION_SIGNALS}
        self.assertEqual(self.run_job("print(1)", kernel_memory_scope=False)["status"], "OK")
        self.assertEqual({s: signal.getsignal(s) for s in L.TERMINATION_SIGNALS}, before)
        old = signal.signal(signal.SIGHUP, signal.SIG_IGN)
        try:
            self.run_job("print(1)", kernel_memory_scope=False)
            self.assertEqual(signal.getsignal(signal.SIGHUP), signal.SIG_IGN)
        finally:
            signal.signal(signal.SIGHUP, old)

    # ---- F2: a daemon that double-forks and leaves the session is still counted and killed (scope mode)
    ESCAPER = ("import os, time\n"
               "if os.fork() == 0:\n"
               "    os.setsid()\n"
               "    if os.fork() == 0:\n"
               "        open(PIDFILE, 'w').write(str(os.getpid()))\n"
               "        while True:\n"
               "            pass\n"
               "    os._exit(0)\n")

    def _wait_dead(self, pid):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and _alive(pid):
            time.sleep(0.05)
        self.assertFalse(_alive(pid), "the daemon survived")

    def test_daemon_that_left_the_session_is_counted_and_killed_in_scope_mode(self):
        if not L.systemd_scope_available():
            self.skipTest("no user service manager here: polling cannot follow an orphaned daemon")
        d = tmpdir(self)
        code = self.ESCAPER.replace("PIDFILE", repr(str(d / "pid"))) + "time.sleep(30)\n"
        r = self.run_job(code, cpu_seconds=2, kernel_memory_scope=True)
        self.assertEqual(r["status"], "KILLED_CPU")                    # the orphan's CPU time is counted
        self.assertGreaterEqual(r["cpu_seconds"], 1.5)
        self.assertLessEqual(r["cpu_seconds"], 2 + 1.5)
        self._wait_dead(int((d / "pid").read_text()))

    def test_daemon_left_behind_after_the_job_ended_is_killed_in_scope_mode(self):
        if not L.systemd_scope_available():
            self.skipTest("no user service manager here: polling cannot follow an orphaned daemon")
        d = tmpdir(self)
        wait = (f"while not os.path.exists({str(d / 'pid')!r}):\n    time.sleep(0.01)\n")
        code = self.ESCAPER.replace("PIDFILE", repr(str(d / "pid"))) + wait + "os._exit(0)\n"
        r = self.run_job(code, kernel_memory_scope=True)               # the job itself ends normally at once
        self.assertEqual((r["status"], r["returncode"]), ("OK", 0))
        self._wait_dead(int((d / "pid").read_text()))

    def test_runner_interrupted_kills_the_job(self):
        d = tmpdir(self)
        pid_file = d / "pid"
        code = f"import os, time; open({str(pid_file)!r}, 'w').write(str(os.getpid())); time.sleep(50)"

        def interrupted(*args, **kwargs):               # the runner is interrupted once the job is up
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline and not pid_file.exists():
                time.sleep(0.02)
            raise KeyboardInterrupt

        with mock.patch.object(L, "RUNNING_DIR", d / "jobs"), mock.patch.object(L, "_supervise", interrupted):
            with self.assertRaises(KeyboardInterrupt):
                self.run_job(code, kernel_memory_scope=False)
            self.assertEqual(list((d / "jobs").glob("*")), [])
        pid = int(pid_file.read_text())
        self.assertFalse(_alive(pid), "the job outlived an interrupted runner")

    def test_scope_mode_really_uses_the_kernel_limit(self):
        if not L.systemd_scope_available():
            self.skipTest("no user service manager here: polling is the only memory enforcement")
        # the job reads its own cgroup limit: the kernel enforces what the runner asked for
        d = tmpdir(self)
        code = ("import os\n"
                "rel = [l for l in open('/proc/self/cgroup') if l.startswith('0::')][0][3:].strip()\n"
                f"open({str(d / 'max')!r}, 'w').write(open('/sys/fs/cgroup' + rel + '/memory.max').read())\n"
                f"open({str(d / 'unit')!r}, 'w').write(rel.rsplit('/', 1)[-1])\n")
        r = self.run_job(code, mem_bytes=200 * MIB, kernel_memory_scope=True)
        self.assertEqual((r["status"], r["memory_enforcement"]), ("OK", "systemd-scope"))
        self.assertEqual(int((d / "max").read_text()), 200 * MIB)
        unit = (d / "unit").read_text()                          # kernel OOM lines show the owner through this name
        self.assertTrue(unit.startswith("su2qc-agentic-") and unit.endswith(".scope"), unit)


def _alive(pid):
    try:
        with open(f"/proc/{pid}/stat") as handle:
            return handle.read().rpartition(")")[2].split()[0] not in ("Z", "X")
    except (FileNotFoundError, ProcessLookupError):
        return False


if __name__ == "__main__":
    unittest.main()
