"""Unit tests of the milestone-3 request rules (plan 003 section 3.0, step 3.0b): decimal numbers, range errors,
the field ``vendor``.  Standard library only."""
import math
import unittest

from _util import ROOT  # noqa: F401  (puts the project on sys.path)
from engine import coverage, request as R

LADDER = {"lattice": "ladder", "Lx": 2, "jmax": 0.5, "g2": 4.0}
PLAQUETTE = {"lattice": "plaquette", "jmax": 0.5}


class TestDecimalNumbers(unittest.TestCase):
    def test_whole_and_decimal_numbers_are_one_request(self):
        for name in ("jmax", "g2", "m"):
            as_int = dict(LADDER, m=1)
            as_int[name] = 1
            as_float = dict(as_int, **{name: 1.0})
            self.assertEqual(R.sha256(as_int), R.sha256(as_float), name)
            self.assertIs(type(R.validate(as_int)[name]), float, name)
        self.assertIs(type(R.validate(LADDER)["Lx"]), int)

    def test_minus_zero_is_zero(self):
        checked = R.validate(dict(LADDER, m=-0.0))
        self.assertEqual(math.copysign(1.0, checked["m"]), 1.0)
        self.assertEqual(R.sha256(dict(LADDER, m=-0.0)), R.sha256(dict(LADDER, m=0.0)))

    def test_the_input_is_not_changed(self):
        original = dict(LADDER, g2=4, m=-0.0)
        R.validate(original)
        self.assertIs(type(original["g2"]), int)
        self.assertEqual(math.copysign(1.0, original["m"]), -1.0)

    def test_values_outside_the_physics(self):
        for bad in (dict(LADDER, Lx=0), dict(LADDER, Lx=-3), dict(LADDER, g2=0), dict(LADDER, g2=-0.0),
                    dict(LADDER, g2=-1), dict(PLAQUETTE, jmax=0), dict(PLAQUETTE, jmax=-0.5),
                    dict(PLAQUETTE, jmax=0.25), dict(PLAQUETTE, jmax=0.75), dict(PLAQUETTE, jmax=float("nan")),
                    dict(PLAQUETTE, jmax=float("inf")), dict(PLAQUETTE, jmax=10 ** 400), dict(LADDER, m=10 ** 400)):
            with self.assertRaises(R.RequestError, msg=repr(bad)):
                R.validate(bad)

    def test_what_stays_a_request(self):
        R.validate(dict(LADDER, Lx=1))                         # not covered yet, but a well-formed request
        for jmax in (0.5, 1, 1.5, 2.0, 7):
            R.validate(dict(PLAQUETTE, jmax=jmax))
        R.validate(dict(LADDER, m=-0.5))                       # a mass has no sign rule

    def test_the_lookup_of_the_coverage_module_refuses_the_same_requests(self):
        for bad in (dict(LADDER, Lx=0), dict(PLAQUETTE, jmax=0.25), dict(LADDER, vendor="IBM")):
            with self.assertRaises(coverage.RequestError, msg=repr(bad)):
                coverage._validate(bad)


class TestVendor(unittest.TestCase):
    def test_known_vendors_and_other_lower_case_names_are_well_formed(self):
        self.assertEqual(R.VENDORS, ("ibm", "quantinuum", "ionq"))
        for name in (*R.VENDORS, "some-other_vendor2", "a"):
            self.assertEqual(R.validate(dict(LADDER, vendor=name))["vendor"], name)

    def test_bad_vendors(self):
        for bad in ("", " ibm", "IBM", "ibm ", "ibm\n", "2ibm", "-x", "i b m", 3, None, ["ibm"], True, 1.0):
            with self.assertRaises(R.RequestError, msg=repr(bad)):
                R.validate(dict(LADDER, vendor=bad))

    def test_no_default_and_a_new_hash(self):
        self.assertNotIn("vendor", R.validate(LADDER))
        self.assertNotEqual(R.sha256(dict(LADDER, vendor="ibm")), R.sha256(LADDER))
        self.assertNotEqual(R.sha256(dict(LADDER, vendor="ibm")), R.sha256(dict(LADDER, vendor="ionq")))


if __name__ == "__main__":
    unittest.main()
