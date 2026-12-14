"""Unit tests of the milestone-3 parts of engine/coverage.py (plan 003 steps 3.0a and 3.0b): the vendor tags and
the vendor filter of ``lookup``, the mass used, the coupling filter of the extrapolated stage 1 (audit 003 N4),
the fixed-case rule, a table without ``evidence`` lists, and the on-disk cache.  Uses the real clones read-only."""
import copy
import json
import unittest

from _util import ROOT, tmpdir
from engine import coverage, request as R

LADDER = {"lattice": "ladder", "Lx": 2, "jmax": 0.5, "g2": 4.0}


class TestLookup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # the table comes through the cache: it is built in a child process, so this test process never holds the
        # 800 MiB peak of building it (the runner is the parent of the memory-limited replay tests that follow)
        cls.table = coverage.cached(str(ROOT), cache_dir=str(ROOT / "scratch" / "unit-tests" / "_cache"))["table"]

    def ask(self, table=None, **more):
        return coverage.lookup(table or self.table, R.validate({**LADDER, **more}))

    def test_furthest_stage_of_each_vendor_at_2x2(self):
        self.assertEqual(self.ask()["furthest_stage"], 13)
        self.assertEqual(self.ask(vendor="ibm")["furthest_stage"], 13)
        self.assertEqual(self.ask(vendor="quantinuum")["furthest_stage"], 10)
        self.assertEqual(self.ask(vendor="ionq")["furthest_stage"], 7)
        self.assertEqual(self.ask(vendor="some-other-vendor")["furthest_stage"], 7)
        self.assertEqual(self.ask(vendor="ionq")["vendor"], "ionq")
        self.assertIsNone(self.ask()["vendor"])

    def test_the_filter_keeps_the_vendors_evidence_and_untagged_evidence(self):
        for vendor, other in (("ibm", "quantinuum"), ("quantinuum", "ibm")):
            stage8 = self.ask(vendor=vendor)["stages"]["8"]
            self.assertEqual(stage8["state"], "stored")
            self.assertTrue(stage8["evidence"])
            self.assertEqual({e.get("vendor") for e in stage8["evidence"]}, {vendor})
            self.assertEqual(stage8["n_files"], len(stage8["evidence"]))
        stage9 = self.ask(vendor="ibm")["stages"]["9"]            # untagged evidence stays for every vendor
        self.assertEqual(stage9["n_files"], self.ask()["stages"]["9"]["n_files"])
        self.assertTrue(all("vendor" not in e for e in stage9["evidence"]))

    def test_a_stage_with_only_other_vendors_is_not_covered_yet(self):
        stage = self.ask(vendor="ionq")["stages"]["8"]
        self.assertEqual((stage["state"], stage["evidence"], stage["n_files"]), ("missing", [], 0))
        self.assertIn("not covered yet", stage["why"])
        self.assertIn("ibm", stage["why"])
        missing = self.ask(vendor="ionq")["missing"]
        self.assertIn(8, [m["stage"] for m in missing])

    def test_lookup_does_not_change_the_table(self):
        before = json.dumps(self.table, sort_keys=True)
        for vendor in (None, "ibm", "ionq"):
            self.ask(**({} if vendor is None else {"vendor": vendor}))
        self.assertEqual(json.dumps(self.table, sort_keys=True), before)

    def test_the_noise_model_gate_is_stage_10_evidence_of_ibm_at_2x2(self):
        evidence = self.ask(vendor="ibm")["stages"]["10"]["evidence"]
        gate = [e for e in evidence if e["path"].endswith("validation/H0_model.json")]
        self.assertEqual([(e["vendor"], e["rule"]) for e in gate], [("ibm", "noise-gate-h0-model")])
        quantinuum = self.ask(vendor="quantinuum")["stages"]["10"]["evidence"]
        self.assertFalse([e for e in quantinuum if e["path"].endswith("H0_model.json")])
        self.assertTrue([e for e in quantinuum if e["path"].endswith("validation/QN_2x2.json")])

    def test_stage_13_is_made_at_request_time_unless_a_page_is_stored(self):
        self.assertEqual(self.ask()["stages"]["13"]["state"], "runnable")
        stored = coverage.lookup(self.table, R.validate(dict(LADDER, Lx=3)))["stages"]["13"]
        self.assertEqual(stored["state"], "stored")

    def test_mass_of_the_request_and_of_the_stored_files(self):
        stored = self.ask()["mass"]
        self.assertEqual(stored["source"], "stored")
        self.assertIsInstance(stored["value"], float)
        given = self.ask(m=stored["value"])["mass"]
        self.assertEqual(given, {"value": stored["value"], "source": "request"})
        other = self.ask(m=stored["value"] + 1)                      # another mass: the stored files do not fit
        self.assertEqual(other["mass"]["source"], "request")
        self.assertLess(other["furthest_stage"], self.ask()["furthest_stage"])

    def test_no_stored_mass_at_another_coupling(self):
        answer = self.ask(g2=3.0)
        self.assertEqual(answer["mass"], {"value": None, "source": "none"})

    def test_several_stored_masses_ask_for_the_mass(self):
        table = copy.deepcopy(self.table)
        case = next(c for c in table["cases"] if c["id"] == "ladder-2x2")
        extra = copy.deepcopy(case["stages"]["7"]["evidence"][0])
        extra["params"] = {"g2": 4.0, "m": 0.5}
        case["stages"]["7"]["evidence"].append(extra)
        answer = self.ask(table)
        self.assertFalse(answer["covered"])
        self.assertIn("'m'", answer["stopped_because"])
        self.assertIsNone(answer["mass"])
        self.assertEqual(answer["vendor"], None)
        chosen = self.ask(table, m=0.5)
        self.assertTrue(chosen["covered"])
        self.assertEqual(chosen["mass"], {"value": 0.5, "source": "request"})

    def test_plaquette_has_no_mass(self):
        answer = coverage.lookup(self.table, R.validate({"lattice": "plaquette", "jmax": 0.5}))
        self.assertIsNone(answer["mass"])

    def test_extrapolated_stage_1_needs_measured_sizes_at_the_requested_coupling(self):
        """Audit 003 N4: {Lx: 7, g2: 4, m: 0.1} got a runnable stage 1 although the tables exist at (4, 0.75) only."""
        probe = self.ask(Lx=7, m=0.1)
        self.assertNotEqual(probe["stages"]["1"]["state"], "runnable")
        self.assertEqual(probe["stages"]["1"]["state"], "missing")
        self.assertEqual(probe["furthest_stage"], 0)
        self.assertIn("extrapolated", probe["stages"]["1"]["why"])
        self.assertEqual(self.ask(Lx=7, g2=3.0)["stages"]["1"]["state"], "missing")
        fits = self.ask(Lx=7)                                          # at the coupling of the tables: as before
        self.assertEqual((fits["stages"]["1"]["state"], fits["stages"]["1"]["basis"]), ("runnable", "extrapolated"))
        self.assertEqual(self.ask(Lx=7, m=fits["mass"]["value"])["stages"]["1"]["state"], "runnable")

    def test_a_table_without_evidence_lists_is_read_as_having_none(self):
        table = copy.deepcopy(self.table)

        def strip(node):
            if isinstance(node, dict):
                if node.get("evidence") == []:
                    del node["evidence"]
                for value in node.values():
                    strip(value)
            elif isinstance(node, list):
                for value in node:
                    strip(value)

        strip(table)
        for request in (dict(), dict(Lx=3), dict(Lx=7), dict(Lx=3, static_sites=[0, 2]), dict(vendor="ibm"),
                        dict(g2=3.0)):
            self.assertEqual({k: v["state"] for k, v in self.ask(table, **request)["stages"].items()},
                             {k: v["state"] for k, v in self.ask(**request)["stages"].items()}, request)
        plaquette = R.validate({"lattice": "plaquette", "jmax": 0.5})
        self.assertEqual(coverage.lookup(table, plaquette)["furthest_stage"],
                         coverage.lookup(self.table, plaquette)["furthest_stage"])


class TestFixedCase(unittest.TestCase):
    def test_a_rule_can_state_the_case_of_a_file_with_no_lattice_field(self):
        clone = tmpdir(self)
        (clone / "f.json").write_text("{}")
        reader = coverage._Reader(str(clone), str(clone), [])
        rule = {"id": "r", "kind": "files", "glob": "f.json", "case": {"from": "fixed", "Lx": 2}, "vendor": "ibm"}
        (hit,) = coverage._collect(reader, str(clone), rule, {})
        self.assertEqual(hit[:2], (2, False))
        self.assertEqual((hit[2]["vendor"], hit[2]["rule"], hit[2]["path"]), ("ibm", "r", "f.json"))
        untagged = coverage._collect(reader, str(clone), {k: v for k, v in rule.items() if k != "vendor"}, {})
        self.assertNotIn("vendor", untagged[0][2])


class TestCache(unittest.TestCase):
    def project(self, schema=1):
        root = tmpdir(self)
        (root / "projects" / "x" / "registry").mkdir(parents=True)
        (root / "projects" / "x" / "coverage_rules.json").write_text(json.dumps({"schema": schema, "repo": "x"}))
        return root

    def test_the_key_follows_every_input(self):
        root = self.project()
        base = coverage.cache_key(str(root))
        self.assertRegex(base, r"^[0-9a-f]{64}$")
        self.assertEqual(coverage.cache_key(str(root)), base)
        (root / "projects" / "x" / "registry" / "t.json").write_text("{}")
        with_task = coverage.cache_key(str(root))
        self.assertNotEqual(with_task, base)                                    # a registered task changes the table
        (root / "projects" / "x" / "coverage_rules.json").write_text(json.dumps({"schema": 1, "repo": "x", "a": 1}))
        self.assertNotEqual(coverage.cache_key(str(root)), with_task)

    def test_the_key_sees_the_clone_files_the_rules_name(self):
        root = self.project()
        rules = {"schema": 1, "repo": "x", "ladder": {"stages": {"1": {"evidence": [{"glob": "d/*.json"}]}}}}
        (root / "projects" / "x" / "coverage_rules.json").write_text(json.dumps(rules))
        clone = root / "clone"
        (clone / "d").mkdir(parents=True)
        (clone / "d" / "a.json").write_text("1")
        (clone / "other.json").write_text("1")
        clones = {"x": str(clone)}
        base = coverage.cache_key(str(root), clones=clones)
        (clone / "other.json").write_text("2")                                  # a file no rule names
        self.assertEqual(coverage.cache_key(str(root), clones=clones), base)
        (clone / "d" / "a.json").write_text("2")
        changed = coverage.cache_key(str(root), clones=clones)
        self.assertNotEqual(changed, base)
        (clone / "d" / "b.json").write_text("2")                                # a new file the glob matches
        self.assertNotEqual(coverage.cache_key(str(root), clones=clones), changed)

    def test_a_build_that_fails_in_the_child_is_an_error_of_the_same_kind(self):
        root = self.project(schema=2)
        with self.assertRaises(coverage.RulesError) as caught:
            coverage.cached(str(root), cache_dir=str(root / "cache"))
        self.assertIn("schema", str(caught.exception))
        self.assertFalse(list((root / "cache").glob("coverage-*.json")))         # nothing half-written is left as a hit

    def test_no_rules_no_key(self):
        with self.assertRaises(coverage.RulesError):
            coverage.cache_key(str(tmpdir(self)))


if __name__ == "__main__":
    unittest.main()
