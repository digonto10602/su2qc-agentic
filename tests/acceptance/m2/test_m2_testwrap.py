"""M2 acceptance, the 2-minute wrapper (engine/testwrap.py): two changes asked for by the milestone-1 benchmark
(reports/benchmarks/001).  Standard library only; about 2 s of CPU per test.

 1. Load sample.  The wrapper measured the load of the machine share for 0.5 s before every test (29 % of the
    suite's wall time).  Now one sample serves the tests that start within SAMPLE_MAX_AGE_SECONDS (5 s) of it; a
    sample that did not show enough idle cores is never reused.  Kickoff rule 5 (wait for idle cores) is kept: the
    other sessions' jobs last minutes to hours, a test 0.15 s on average, and the first test of every call is
    always preceded by a fresh sample.
 2. Machine busy.  A test that ends with the words "MACHINE BUSY, NOT A CODE DEFECT" was refused by the shared
    machine, not by the code (kickoff rule 5: wait, never push in).  The wrapper waits and runs such a test again,
    at most busy_retries more times, and says so in the result; a test that stays busy is BUSY, never PASS.
    Any other failure is final at the first attempt.
"""
import os
import unittest

from _m2util import FIX, api, configured_cores, tmpdir

CASES = FIX / "wrap_cases"
QUICK = [f"wrapbusy_cases.Quick.test_{c}" for c in "abcdef"]


class WrapCase(unittest.TestCase):
    def setUp(self):
        self.state = tmpdir(self)
        os.environ["SU2QC_M2_WRAP_STATE"] = str(self.state)
        self.addCleanup(os.environ.pop, "SU2QC_M2_WRAP_STATE", None)

    def run_tests(self, ids, **kw):
        kw.setdefault("busy_pause_seconds", 0)
        return api("testwrap").run_tests(ids, start_dir=str(CASES), cpu_seconds=10, mem_bytes=1 << 28, **kw)

    def attempts(self, name):
        path = self.state / name
        return len(path.read_text().splitlines()) if path.exists() else 0


class TestLoadSample(WrapCase):
    def count_samples(self, max_age=None, fractions=None):
        limits, testwrap = api("limits"), api("testwrap")
        real = limits.core_busy_fractions
        calls = []

        def counting(sample_seconds=0.5):
            calls.append(sample_seconds)
            if fractions is not None:
                return fractions(len(calls))
            return real(sample_seconds)

        limits.core_busy_fractions = counting
        self.addCleanup(setattr, limits, "core_busy_fractions", real)
        if max_age is not None:
            old = testwrap.SAMPLE_MAX_AGE_SECONDS
            testwrap.SAMPLE_MAX_AGE_SECONDS = max_age
            self.addCleanup(setattr, testwrap, "SAMPLE_MAX_AGE_SECONDS", old)
        return calls

    def test_one_sample_serves_the_tests_that_follow_quickly(self):
        self.assertEqual(api("testwrap").SAMPLE_MAX_AGE_SECONDS, 5.0)
        idle = {c: 0.0 for c in configured_cores()}
        calls = self.count_samples(fractions=lambda n: idle)
        out = self.run_tests(QUICK)
        self.assertTrue(out["ok"], out)
        self.assertEqual(len(out["tests"]), 6)
        self.assertLessEqual(len(calls), 2, calls)                          # six tests of 0.15 s each: far inside 5 s
        self.assertGreaterEqual(len(calls), 1)                              # but never without a sample

    def test_every_call_starts_with_a_fresh_sample(self):
        idle = {c: 0.0 for c in configured_cores()}
        calls = self.count_samples(fractions=lambda n: idle)
        self.run_tests(QUICK[:1])
        self.run_tests(QUICK[:1])
        self.assertEqual(len(calls), 2)

    def test_an_old_sample_is_not_used(self):
        idle = {c: 0.0 for c in configured_cores()}
        calls = self.count_samples(max_age=0.0, fractions=lambda n: idle)
        out = self.run_tests(QUICK)
        self.assertTrue(out["ok"])
        self.assertEqual(len(calls), 6)

    def test_a_busy_sample_is_never_reused(self):
        cores = configured_cores()
        busy, idle = {c: 1.0 for c in cores}, {c: 0.0 for c in cores}
        calls = self.count_samples(fractions=lambda n: busy if n <= 2 else idle)
        testwrap = api("testwrap")
        real_pause = testwrap._pause
        testwrap._pause = lambda seconds: None                              # do not really wait between two questions
        self.addCleanup(setattr, testwrap, "_pause", real_pause)
        out = self.run_tests(QUICK[:2])
        self.assertTrue(out["ok"], out)
        self.assertEqual(len(calls), 3)                                     # busy, busy, idle; then the idle one is reused
        for t in out["tests"]:
            self.assertTrue(set(t["cores"]) <= set(cores))

    def test_still_refuses_when_the_share_stays_busy(self):
        cores = configured_cores()
        calls = self.count_samples(fractions=lambda n: {c: 1.0 for c in cores})
        testwrap = api("testwrap")
        real_pause = testwrap._pause
        testwrap._pause = lambda seconds: None
        self.addCleanup(setattr, testwrap, "_pause", real_pause)
        with self.assertRaises(api("limits").LimitError) as ctx:
            self.run_tests(QUICK[:1], wait_seconds=0.2)
        self.assertTrue(str(ctx.exception).startswith("MACHINE BUSY"))
        self.assertGreaterEqual(len(calls), 1)


class TestMachineBusy(WrapCase):
    def test_busy_test_is_run_again_and_reported(self):
        out = self.run_tests(["wrapbusy_cases.Busy.test_busy_once"])
        t = out["tests"][0]
        self.assertEqual(t["status"], "PASS", t)
        self.assertEqual((t["attempts"], t["busy_attempts"]), (2, 1))
        self.assertEqual(self.attempts("busy_once"), 2)
        self.assertTrue(out["ok"])

    def test_test_that_stays_busy_is_busy_not_pass(self):
        out = self.run_tests(["wrapbusy_cases.Busy.test_always_busy"], busy_retries=2)
        t = out["tests"][0]
        self.assertEqual(t["status"], "BUSY", t)
        self.assertEqual((t["attempts"], t["busy_attempts"]), (3, 3))
        self.assertEqual(self.attempts("always_busy"), 3)
        self.assertFalse(out["ok"])
        self.assertIn("MACHINE BUSY, NOT A CODE DEFECT", t["output_tail"])
        out = self.run_tests(["wrapbusy_cases.Busy.test_always_busy"], busy_retries=0)
        self.assertEqual((out["tests"][0]["status"], out["tests"][0]["attempts"]), ("BUSY", 1))

    def test_ordinary_failure_is_final_at_once(self):
        out = self.run_tests(["wrapbusy_cases.Busy.test_plain_failure",
                              "wrapbusy_cases.Busy.test_failure_that_only_mentions_the_words",
                              "wrapbusy_cases.Quick.test_a"])
        plain, mentions, quick = out["tests"]
        self.assertEqual((plain["status"], plain["attempts"], plain["busy_attempts"]), ("FAIL", 1, 0))
        self.assertEqual((mentions["status"], mentions["attempts"]), ("FAIL", 1))
        self.assertEqual((quick["status"], quick["attempts"], quick["busy_attempts"]), ("PASS", 1, 0))
        self.assertEqual(self.attempts("plain_failure"), 1)
        self.assertEqual(self.attempts("mentions"), 1)
        self.assertFalse(out["ok"])
        self.assertTrue(plain["output_tail"])

    def test_retry_count_is_bounded(self):
        LimitError = api("limits").LimitError
        for bad in (-1, 6, 1.5, "2", True):
            with self.assertRaises(LimitError, msg=repr(bad)):
                self.run_tests(QUICK[:1], busy_retries=bad)
        self.assertEqual(api("testwrap").MAX_BUSY_RETRIES, 5)


if __name__ == "__main__":
    unittest.main()
