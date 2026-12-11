"""Unit tests of engine/request.py and of the request fields in engine/coverage.py (plan 002 step 2.1)."""
import json
import unittest

from _util import ROOT, tmpdir
from engine import coverage, request as R

GOOD = {"lattice": "ladder", "Lx": 2, "jmax": 0.5, "g2": 4.0}


class TestValidate(unittest.TestCase):
    def test_static_sites_are_stored_sorted_and_the_input_is_not_changed(self):
        original = dict(GOOD, static_sites=[2, 0])
        checked = R.validate(original)
        self.assertEqual(checked["static_sites"], [0, 2])
        self.assertEqual(original["static_sites"], [2, 0])
        checked["static_sites"].append(9)
        self.assertEqual(original["static_sites"], [2, 0])

    def test_closed_schema_and_types(self):
        for bad in (dict(GOOD, theory="string-theory"), dict(GOOD, theory=""), dict(GOOD, observable=""),
                    dict(GOOD, static_sites=[0, 0]), dict(GOOD, stop_after=None), dict(GOOD, g2=-1.0),
                    dict(GOOD, g2=float("inf")), dict(GOOD, quarks="yes"), dict(GOOD, boundary=1),
                    {"lattice": "ladder", "jmax": 0.5, "g2": 4.0}):
            with self.assertRaises(R.RequestError, msg=repr(bad)):
                R.validate(bad)
        for theory in R.THEORIES:
            self.assertEqual(R.validate(dict(GOOD, theory=theory))["theory"], theory)
        self.assertEqual(R.validate(dict(GOOD, stop_after=0))["stop_after"], 0)
        self.assertEqual(R.validate(dict(GOOD, stop_after=13))["stop_after"], 13)

    def test_plaquette_request_gets_the_defaults_too(self):
        checked = R.validate({"lattice": "plaquette", "jmax": 1})
        self.assertEqual((checked["boundary"], checked["static_sites"], checked["theory"], checked["observable"]),
                         ("open", [], "kogut-susskind", "ground_state_energy"))

    def test_hash_sees_every_field(self):
        base = R.sha256(GOOD)
        for change in (dict(theory="fuzzy"), dict(observable="x"), dict(stop_after=3), dict(m=0.75), dict(jmax=1.0)):
            self.assertNotEqual(R.sha256(dict(GOOD, **change)), base, change)
        self.assertEqual(R.sha256(dict(GOOD, static_sites=[2, 0])), R.sha256(dict(GOOD, static_sites=[0, 2])))

    def test_load_reports_the_file_problem_as_a_request_error(self):
        tmp = tmpdir(self)
        with self.assertRaises(R.RequestError):
            R.load(str(tmp / "absent.json"))
        (tmp / "nested.json").write_text('{"lattice": "ladder", "Lx": 2, "jmax": 0.5, "g2": 4.0, "m": 1, "m": 2}')
        with self.assertRaises(R.RequestError) as caught:
            R.load(str(tmp / "nested.json"))
        self.assertIn("repeated key", str(caught.exception))
        (tmp / "ok.json").write_text(json.dumps(GOOD))
        self.assertEqual(R.load(str(tmp / "ok.json")), R.validate(GOOD))


class TestCoverageFields(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.table = coverage.generate(str(ROOT))

    def lookup(self, **more):
        return coverage.lookup(self.table, dict(GOOD, **more))

    def test_other_theory_is_not_covered_yet(self):
        for theory in ("quantum-link", "fuzzy", "anything"):
            answer = self.lookup(theory=theory)
            self.assertEqual((answer["covered"], answer["answer"]), (False, "not covered yet"))
            self.assertIsNone(answer["missing"][0]["stage"])
            self.assertIn("theory", answer["missing"][0]["what"])

    def test_other_observable_is_not_covered_yet(self):
        answer = self.lookup(observable="string_tension")
        self.assertFalse(answer["covered"])
        self.assertIn("observable", answer["missing"][0]["what"])
        self.assertIn("string_tension", answer["missing"][0]["what"])

    def test_default_values_and_stop_after_do_not_change_the_answer(self):
        base = self.lookup()
        self.assertTrue(base["covered"])
        again = self.lookup(theory="kogut-susskind", observable="ground_state_energy", stop_after=2)
        self.assertEqual(again["furthest_stage"], base["furthest_stage"])
        self.assertEqual(again["missing"], base["missing"])

    def test_the_new_fields_are_checked_for_their_type_by_the_lookup_too(self):
        for bad in (dict(theory=3), dict(observable=None), dict(stop_after=14), dict(stop_after=True)):
            with self.assertRaises(coverage.RequestError, msg=repr(bad)):
                self.lookup(**bad)


if __name__ == "__main__":
    unittest.main()
