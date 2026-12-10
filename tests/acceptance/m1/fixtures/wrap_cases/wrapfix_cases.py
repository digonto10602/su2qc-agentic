"""Fixture for test_m1_limits.TestTwoMinuteWrapper: three tiny cases the 2-minute wrapper must tell apart.
The file name does not start with test_, so neither unittest discovery nor pytest collects it by itself;
the wrapper is given the ids explicitly."""
import resource
import signal
import unittest

# Safety net: if the wrapper under test fails to stop the endless case, the kernel does
# (20 s of CPU time, 120 s of life), so a wrong wrapper cannot leave a busy loop behind.
resource.setrlimit(resource.RLIMIT_CPU, (20, 20))
signal.alarm(120)


class Cases(unittest.TestCase):
    def test_quick_pass(self):
        self.assertEqual(1 + 1, 2)

    def test_quick_fail(self):
        self.assertEqual(1 + 1, 3)

    def test_spins_forever(self):
        while True:
            pass
