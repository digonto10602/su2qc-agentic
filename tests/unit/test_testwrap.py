"""Unit tests of engine/testwrap.py and of the conductor command ``test2m`` (step 1.2)."""
import json
import os
import subprocess
import sys
import unittest
from unittest import mock

from _util import CHILD_GUARD, GIB, PY, ROOT, mark_children, project_share, tmpdir, write_share
from engine import limits as L
from engine import testwrap as W

CASES = '''"""Throw-away cases for the wrapper tests (written by the test into its own folder)."""
import unittest


class Cases(unittest.TestCase):
    def test_pass(self):
        pass

    def test_fail(self):
        self.fail("the visible reason")

    def test_skipped(self):
        self.skipTest("nothing to compare")

    def test_error(self):
        raise RuntimeError("boom")

    def test_spins(self):
        import resource
        resource.setrlimit(resource.RLIMIT_CPU, (20, 20))
        while True:
            pass
'''


class WrapCase(unittest.TestCase):
    def setUp(self):
        mark_children(self)
        self.dir = tmpdir(self)
        (self.dir / "unitwrap_cases.py").write_text(CASES)
        self.start = str(self.dir)

    def ids(self, *names):
        return [f"unitwrap_cases.Cases.test_{n}" for n in names]

    def run_wrap(self, names, **kw):
        kw.setdefault("start_dir", self.start)
        kw.setdefault("cpu_seconds", 5)
        kw.setdefault("cores", project_share()[:1])
        return W.run_tests(self.ids(*names), **kw)


class TestRunTests(WrapCase):
    def test_statuses_are_told_apart_and_reported_in_order(self):
        r = self.run_wrap(["pass", "fail", "skipped", "error", "spins"], cpu_seconds=1)
        by = {t["id"].rsplit("_", 1)[-1]: t for t in r["tests"]}
        self.assertEqual([t["id"] for t in r["tests"]], self.ids("pass", "fail", "skipped", "error", "spins"))
        self.assertEqual({k: v["status"] for k, v in by.items()},
                         {"pass": "PASS", "fail": "FAIL", "skipped": "PASS", "error": "FAIL", "spins": "KILLED_CPU"})
        self.assertTrue(by["skipped"].get("skipped"))
        self.assertNotIn("skipped", by["pass"])
        self.assertIn("the visible reason", by["fail"]["output_tail"])
        self.assertIn("boom", by["error"]["output_tail"])
        self.assertLessEqual(by["spins"]["cpu_seconds"], 1 + 1.5)
        self.assertFalse(r["ok"])
        self.assertEqual(r["cpu_limit_seconds"], 1)
        for t in r["tests"]:
            self.assertEqual(t["cores"], project_share()[:1])

    def test_all_passing_is_ok(self):
        r = self.run_wrap(["pass", "skipped"])
        self.assertTrue(r["ok"])

    def test_unknown_test_is_a_failure_not_a_pass(self):
        r = W.run_tests(["unitwrap_cases.Cases.test_missing", "no_such_module.Cases.test_x"], start_dir=self.start,
                        cpu_seconds=5, cores=project_share()[:1])
        self.assertEqual([t["status"] for t in r["tests"]], ["FAIL", "FAIL"])

    def test_returncode_zero_with_a_killed_status_is_not_a_pass(self):
        fake = {"status": "KILLED_CPU", "returncode": 0, "cpu_seconds": 5.5, "peak_rss_bytes": 1, "wall_seconds": 5.6,
                "cores": [0]}
        with mock.patch.object(L, "run_limited", return_value=fake):
            r = self.run_wrap(["pass"])
        self.assertEqual(r["tests"][0]["status"], "KILLED_CPU")
        self.assertEqual(r["tests"][0]["returncode"], 0)
        self.assertFalse(r["ok"])
        for status in ("KILLED_MEMORY", "KILLED_WALL"):
            with mock.patch.object(L, "run_limited", return_value=dict(fake, status=status)):
                self.assertEqual(self.run_wrap(["pass"])["tests"][0]["status"], status)

    def test_bad_requests_raise_before_any_test_starts(self):
        marker = self.dir / "started"
        (self.dir / "unitwrap_cases.py").write_text(CASES + f"\nopen({str(marker)!r}, 'w').close()\n")
        bad = [dict(test_ids=[]), dict(test_ids="unitwrap_cases.Cases.test_pass"), dict(test_ids=["Cases.test_pass"]),
               dict(test_ids=["a.b.c.d"]), dict(test_ids=["a.b.c; rm"]), dict(test_ids=[5]),
               dict(cpu_seconds=121), dict(cpu_seconds=0), dict(cpu_seconds=True), dict(cpu_seconds="5"),
               dict(mem_bytes=0), dict(mem_bytes=7 * GIB), dict(mem_bytes=1.5), dict(start_dir=str(self.dir / "nope")),
               dict(resources=str(self.dir / "no-share.json"))]
        for kw in bad:
            args = dict(test_ids=self.ids("pass"), start_dir=self.start, cpu_seconds=5, cores=project_share()[:1])
            args.update(kw)
            with self.assertRaises(L.LimitError, msg=str(kw)):
                W.run_tests(**args)
        self.assertFalse(marker.exists())

    def test_default_limit_and_no_raising(self):
        r = W.run_tests(self.ids("pass"), start_dir=self.start, cores=project_share()[:1])
        self.assertEqual(r["cpu_limit_seconds"], 120)
        with self.assertRaises(L.LimitError):
            W.run_tests(self.ids("pass"), start_dir=self.start, cpu_seconds=120.5, cores=project_share()[:1])


class TestAdmissionBeforeStart(WrapCase):
    def test_admission_is_asked_with_the_running_jobs_before_every_test(self):
        calls = []

        def admission(mem_request_bytes, meminfo_path="/proc/meminfo", running_bytes=0, resources=None):
            calls.append((mem_request_bytes, running_bytes))
            return {"admit": True, "reason": ""}

        with mock.patch.object(L, "admission", admission), mock.patch.object(L, "running_job_bytes", return_value=12345):
            r = self.run_wrap(["pass", "pass"], mem_bytes=512 * 2 ** 20)
        self.assertTrue(r["ok"])
        self.assertEqual(calls, [(512 * 2 ** 20, 12345)] * 2)

    def test_a_busy_machine_makes_the_wrapper_wait_then_refuse(self):
        refused = {"admit": False, "reason": "free memory 1.00 GiB is below the floor 4.00 GiB: wait"}
        with mock.patch.object(L, "admission", return_value=refused), mock.patch.object(W, "_pause") as sleep:
            with self.assertRaises(L.LimitError) as caught:
                self.run_wrap(["pass"], wait_seconds=0)
            self.assertIn("MACHINE BUSY", str(caught.exception))
            self.assertIn("below the floor", str(caught.exception))
        self.assertFalse(sleep.called)                    # no wait time was granted

    def test_it_waits_and_asks_again_until_admitted(self):
        answers = iter([{"admit": False, "reason": "wait"}, {"admit": False, "reason": "wait"},
                        {"admit": True, "reason": ""}])
        with mock.patch.object(L, "admission", side_effect=lambda *a, **k: next(answers)), \
                mock.patch.object(W, "_pause") as sleep:
            r = self.run_wrap(["pass"], wait_seconds=60)
        self.assertTrue(r["ok"])
        self.assertEqual(sleep.call_count, 2)

    def test_default_cores_are_idle_cores_of_the_share_and_wait_when_none_is_idle(self):
        share = project_share()
        busy_then_idle = iter([[], [share[0]]])
        with mock.patch.object(L, "core_busy_fractions", return_value={}), \
                mock.patch.object(L, "pick_idle_cores", side_effect=lambda *a, **k: next(busy_then_idle)) as pick, \
                mock.patch.object(W, "_pause"):
            r = W.run_tests(self.ids("pass"), start_dir=self.start, cpu_seconds=5)
        self.assertEqual(pick.call_count, 2)
        self.assertEqual(r["tests"][0]["cores"], [share[0]])
        with mock.patch.object(L, "core_busy_fractions", return_value={}), \
                mock.patch.object(L, "pick_idle_cores", return_value=[]):
            with self.assertRaises(L.LimitError) as caught:
                W.run_tests(self.ids("pass"), start_dir=self.start, cpu_seconds=5, wait_seconds=0)
        self.assertIn("idle", str(caught.exception))

    def test_n_cores_default_is_one_and_n_cores_idle_cores_are_waited_for(self):
        share = L.load_resources()["cores"]
        seen = []

        def pick(busy, n=4, resources=None):
            seen.append(n)
            return share[:n] if len(seen) > 1 else share[:n - 1]          # the first look finds one core too few

        with mock.patch.object(L, "core_busy_fractions", return_value={}), \
                mock.patch.object(L, "pick_idle_cores", side_effect=pick), mock.patch.object(W, "_pause"):
            one = W.run_tests(self.ids("pass"), start_dir=self.start, cpu_seconds=5)
            self.assertEqual(seen, [1, 1])                                    # default: one core, as before
            self.assertEqual(one["tests"][0]["cores"], share[:1])
            seen.clear()
            r = W.run_tests(self.ids("pass"), start_dir=self.start, cpu_seconds=5, n_cores=len(share))
        self.assertEqual(seen, [len(share)] * 2)                              # asked again until all were idle
        self.assertEqual(r["tests"][0]["cores"], share)

    def test_three_cores_on_a_three_core_share_and_more_is_refused(self):
        mine = L.load_resources()["cores"][:3]                  # a share of three cores: those of this project
        three = write_share(self.dir / "three.json", cores=",".join(str(c) for c in mine))
        with mock.patch.object(L, "core_busy_fractions", return_value={c: 0.0 for c in mine}):
            r = W.run_tests(self.ids("pass"), start_dir=self.start, cpu_seconds=5, n_cores=3, resources=three,
                            wait_seconds=0)
        self.assertTrue(r["ok"])
        self.assertEqual(sorted(r["tests"][0]["cores"]), sorted(mine))
        marker = self.dir / "started"
        (self.dir / "unitwrap_cases.py").write_text(CASES + f"\nopen({str(marker)!r}, 'w').close()\n")
        for kw in (dict(n_cores=len(mine) + 1, resources=three), dict(n_cores=0), dict(n_cores=5), dict(n_cores=True),
                   dict(n_cores=2.0), dict(n_cores=2, cores=project_share()[:1])):
            with self.assertRaises(L.LimitError, msg=str(kw)):
                W.run_tests(self.ids("pass"), start_dir=self.start, cpu_seconds=5, **kw)
        self.assertFalse(marker.exists())

    def test_tests_run_one_at_a_time(self):
        d = self.dir
        (d / "unitwrap_seq.py").write_text(
            "import os, time, unittest\n"
            f"DIR = {str(d)!r}\n"
            "class Seq(unittest.TestCase):\n"
            "    def _go(self, name):\n"
            "        other = 'b' if name == 'a' else 'a'\n"
            "        open(f'{DIR}/{name}.start', 'w').close()\n"
            "        time.sleep(0.5)\n"
            "        self.assertFalse(os.path.exists(f'{DIR}/{other}.start') and not os.path.exists(f'{DIR}/{other}.end'))\n"
            "        open(f'{DIR}/{name}.end', 'w').close()\n"
            "    def test_a(self): self._go('a')\n"
            "    def test_b(self): self._go('b')\n")
        r = W.run_tests(["unitwrap_seq.Seq.test_a", "unitwrap_seq.Seq.test_b"], start_dir=self.start, cpu_seconds=5,
                        cores=project_share()[:1])
        self.assertTrue(r["ok"], r)


BUSY_CASES = '''"""Throw-away cases for the busy-rerun tests."""
import os
import unittest

STATE = os.environ["UNITWRAP_STATE"]
WORDS = "MACHINE BUSY, NOT A CODE DEFECT"


def attempt(name):
    with open(os.path.join(STATE, name), "a") as fh:
        fh.write("x\\n")
    with open(os.path.join(STATE, name)) as fh:
        return len(fh.readlines())


class Busy(unittest.TestCase):
    def test_busy_once(self):
        if attempt("once") == 1:
            self.fail(WORDS + ": first")

    def test_always(self):
        attempt("always")
        self.fail(WORDS)

    def test_plain(self):
        attempt("plain")
        self.fail("an ordinary defect")

    def test_pass_that_prints_the_words(self):
        attempt("printer")
        print(WORDS)
'''


class TestBusyAndSample(unittest.TestCase):
    def setUp(self):
        mark_children(self)
        self.dir = tmpdir(self)
        (self.dir / "unitbusy_cases.py").write_text(BUSY_CASES)
        (self.dir / "unitwrap_cases.py").write_text(CASES)
        os.environ["UNITWRAP_STATE"] = str(self.dir)
        self.addCleanup(os.environ.pop, "UNITWRAP_STATE", None)

    def go(self, ids, **kw):
        kw.setdefault("busy_pause_seconds", 0)
        kw.setdefault("cpu_seconds", 5)
        kw.setdefault("cores", project_share()[:1])
        return W.run_tests(ids, start_dir=str(self.dir), **kw)

    def count(self, name):
        path = self.dir / name
        return len(path.read_text().splitlines()) if path.exists() else 0

    def test_busy_then_pass_keeps_the_first_refusal(self):
        t = self.go(["unitbusy_cases.Busy.test_busy_once"])["tests"][0]
        self.assertEqual((t["status"], t["attempts"], t["busy_attempts"]), ("PASS", 2, 1))
        self.assertIn("first", t["busy_output_tail"])
        self.assertNotIn("output_tail", t)

    def test_always_busy_is_busy_with_the_output_kept(self):
        r = self.go(["unitbusy_cases.Busy.test_always"], busy_retries=1)
        t = r["tests"][0]
        self.assertEqual((t["status"], t["attempts"], t["busy_attempts"]), ("BUSY", 2, 2))
        self.assertIn(W.BUSY_MARKER, t["output_tail"])
        self.assertFalse(r["ok"])
        self.assertEqual(self.count("always"), 2)

    def test_only_a_failure_with_the_words_is_rerun(self):
        r = self.go(["unitbusy_cases.Busy.test_plain", "unitbusy_cases.Busy.test_pass_that_prints_the_words"])
        plain, printer = r["tests"]
        self.assertEqual((plain["status"], plain["attempts"]), ("FAIL", 1))
        self.assertEqual((printer["status"], printer["attempts"], printer["busy_attempts"]), ("PASS", 1, 0))

    def test_killed_test_is_not_rerun_even_with_the_words(self):
        fake = {"status": "KILLED_CPU", "returncode": -9, "cpu_seconds": 5.5, "peak_rss_bytes": 1, "wall_seconds": 5.6,
                "cores": [0]}
        with mock.patch.object(L, "run_limited", return_value=fake) as run, \
                mock.patch.object(W, "_tail", return_value=W.BUSY_MARKER):
            t = self.go(["unitwrap_cases.Cases.test_pass"])["tests"][0]
        self.assertEqual((t["status"], t["attempts"]), ("KILLED_CPU", 1))
        self.assertEqual(run.call_count, 1)

    def test_the_pause_is_taken_between_attempts_only(self):
        with mock.patch.object(W, "_pause") as pause:
            self.go(["unitbusy_cases.Busy.test_always"], busy_retries=2, busy_pause_seconds=7)
        self.assertEqual([c.args for c in pause.call_args_list], [(7,), (7,)])      # after attempts 1 and 2, not 3

    def test_bad_retry_and_pause_values_are_refused_before_any_test(self):
        for kw in (dict(busy_retries=-1), dict(busy_retries=6), dict(busy_retries=1.0), dict(busy_retries=True),
                   dict(busy_pause_seconds=-1), dict(busy_pause_seconds="1"), dict(busy_pause_seconds=True)):
            with self.assertRaises(L.LimitError, msg=str(kw)):
                self.go(["unitbusy_cases.Busy.test_always"], **kw)
        self.assertEqual(self.count("always"), 0)

    def sample_run(self, n_tests, fractions, **kw):
        share = L.load_resources()["cores"]
        calls = []

        def sampler(seconds=0.5):
            calls.append(seconds)
            return fractions(len(calls), share)

        with mock.patch.object(L, "core_busy_fractions", side_effect=sampler), mock.patch.object(W, "_pause"):
            r = W.run_tests(["unitwrap_cases.Cases.test_pass"] * n_tests, start_dir=str(self.dir), cpu_seconds=5, **kw)
        return r, calls

    def test_one_sample_serves_the_following_tests_of_a_call(self):
        r, calls = self.sample_run(4, lambda n, share: {c: 0.0 for c in share})
        self.assertTrue(r["ok"])
        self.assertEqual(len(calls), 1)
        r, calls = self.sample_run(4, lambda n, share: {c: 0.0 for c in share}, n_cores=3)
        self.assertEqual(len(calls), 1)                                  # a sample with three idle cores serves n_cores=3

    def test_an_old_sample_is_replaced_and_a_busy_one_is_not_kept(self):
        with mock.patch.object(W, "SAMPLE_MAX_AGE_SECONDS", 0.0):
            _, calls = self.sample_run(3, lambda n, share: {c: 0.0 for c in share})
        self.assertEqual(len(calls), 3)
        _, calls = self.sample_run(2, lambda n, share: {c: (1.0 if n == 1 else 0.0) for c in share})
        self.assertEqual(len(calls), 2)                                  # busy, then idle; the idle one serves test 2

    def test_a_sample_with_too_few_idle_cores_is_not_reused_for_more_cores(self):
        share = L.load_resources()["cores"]
        _, calls = self.sample_run(2, lambda n, s: {c: (0.0 if c == s[0] else 1.0) for c in s} if n == 1
                                   else {c: 0.0 for c in s}, n_cores=2)
        self.assertEqual(len(calls), 2)
        self.assertGreaterEqual(len(share), 2)

    def test_explicit_cores_never_sample(self):
        r, calls = self.sample_run(2, lambda n, share: {}, cores=project_share()[:1])
        self.assertTrue(r["ok"])
        self.assertEqual(calls, [])

    def test_busy_rerun_forgets_the_sample(self):
        share = L.load_resources()["cores"]
        calls = []

        def sampler(seconds=0.5):
            calls.append(seconds)
            return {c: 0.0 for c in share}

        with mock.patch.object(L, "core_busy_fractions", side_effect=sampler), mock.patch.object(W, "_pause"):
            W.run_tests(["unitbusy_cases.Busy.test_busy_once"], start_dir=str(self.dir), cpu_seconds=5)
        self.assertEqual(len(calls), 2)                                   # fresh sample before the second attempt


class TestConductorCommand(unittest.TestCase):
    FIX = ROOT / "tests" / "acceptance" / "m1" / "fixtures" / "wrap_cases"

    def run_conductor(self, *args):
        return subprocess.run([PY, "-I", "-B", str(ROOT / "conductor.py"), "test2m", *args], capture_output=True,
                              text=True, timeout=100)

    def test_exit_codes_and_json(self):
        p = self.run_conductor("--start-dir", str(self.FIX), "wrapfix_cases.Cases.test_quick_pass")
        self.assertEqual(p.returncode, 0, p.stderr)
        out = json.loads(p.stdout)
        self.assertTrue(out["ok"])
        self.assertEqual(out["tests"][0]["status"], "PASS")
        self.assertEqual(out["cpu_limit_seconds"], 120)
        p = self.run_conductor("--start-dir", str(self.FIX), "wrapfix_cases.Cases.test_quick_fail")
        self.assertEqual(p.returncode, 1)
        self.assertEqual(json.loads(p.stdout)["tests"][0]["status"], "FAIL")
        p = self.run_conductor("--start-dir", str(self.FIX), "not-a-test-id")
        self.assertEqual(p.returncode, 2)
        self.assertIn("LimitError", p.stderr)
        self.assertEqual(p.stdout, "")

    def test_busy_retries_option(self):
        p = self.run_conductor("--start-dir", str(self.FIX), "--busy-retries", "9", "wrapfix_cases.Cases.test_quick_pass")
        self.assertEqual(p.returncode, 2)
        self.assertIn("LimitError", p.stderr)
        p = self.run_conductor("--start-dir", str(self.FIX), "--busy-retries", "0", "wrapfix_cases.Cases.test_quick_pass")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout)["tests"][0]["attempts"], 1)

    def test_cores_option(self):
        p = self.run_conductor("--start-dir", str(self.FIX), "--cores", "2", "wrapfix_cases.Cases.test_quick_pass")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(len(json.loads(p.stdout)["tests"][0]["cores"]), 2)
        p = self.run_conductor("--start-dir", str(self.FIX), "--cores", "99", "wrapfix_cases.Cases.test_quick_pass")
        self.assertEqual(p.returncode, 2)
        self.assertIn("LimitError", p.stderr)


if __name__ == "__main__":
    unittest.main()
