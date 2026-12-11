"""Fixture for test_m2_testwrap: tiny cases for the wrapper's load-sample cache and its "machine busy" rule.
The file name does not start with test_, so neither unittest discovery nor pytest collects it by itself;
the wrapper is given the ids explicitly.  State between attempts is kept in the folder named by the environment
variable SU2QC_M2_WRAP_STATE (a scratch folder of the calling test)."""
import os
import resource
import signal
import unittest

# Safety net, as in the milestone-1 fixture: the kernel ends a case that a wrong wrapper fails to stop.
resource.setrlimit(resource.RLIMIT_CPU, (20, 20))
signal.alarm(120)

BUSY = "MACHINE BUSY, NOT A CODE DEFECT - wait and run this test again: synthetic refusal of the fixture"


def attempt(name):
    """Count this attempt in the state folder; returns its number (1 for the first)."""
    path = os.path.join(os.environ["SU2QC_M2_WRAP_STATE"], name)
    with open(path, "a") as fh:
        fh.write("x\n")
    with open(path) as fh:
        return len(fh.readlines())


class Quick(unittest.TestCase):
    def test_a(self):
        self.assertEqual(1 + 1, 2)

    def test_b(self):
        self.assertEqual(1 + 1, 2)

    def test_c(self):
        self.assertEqual(1 + 1, 2)

    def test_d(self):
        self.assertEqual(1 + 1, 2)

    def test_e(self):
        self.assertEqual(1 + 1, 2)

    def test_f(self):
        self.assertEqual(1 + 1, 2)


class Busy(unittest.TestCase):
    def test_busy_once(self):
        if attempt("busy_once") == 1:
            self.fail(BUSY)

    def test_always_busy(self):
        attempt("always_busy")
        self.fail(BUSY)

    def test_plain_failure(self):
        attempt("plain_failure")
        self.assertEqual(1 + 1, 3)

    def test_failure_that_only_mentions_the_words(self):
        attempt("mentions")
        self.fail("the machine was busy, but this is a code defect")
