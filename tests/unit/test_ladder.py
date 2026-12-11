"""Unit tests of engine/ladder.py and of the coverage rules added in step 2.7 (constructed ladders, provenance of
the table, case-specific stages), on small made-up data.  The acceptance tests use the real files."""
import copy
import gzip
import json
import unittest
from pathlib import Path

from _util import ROOT, tmpdir
from engine import coverage as C
from engine import ladder as Lad
from test_coverage import ladder_rules, make_project, write


class TestGeometryAndMap(unittest.TestCase):
    def test_small_sizes_by_hand(self):
        g = Lad.geometry(3)
        self.assertEqual((g["n_sites"], g["n_links"], g["n_plaquettes"], g["n_qubits"]), (6, 7, 2, 20))
        self.assertEqual(g["terms"], ["hop0", "hop1", "hop2", "hop3", "hop4", "hop5", "hop6", "plaq0", "plaq1"])

    def test_term_map_of_2x3_and_2x5_by_hand(self):
        t3 = {k: (v["source_lattice"], v["source_term"]) for k, v in Lad.term_map(3)["terms"].items()}
        self.assertEqual(t3, {"hop0": ("2x4", "hop0"), "hop1": ("2x4", "hop1"), "hop2": ("2x4", "hop2"),
                              "hop3": ("2x4", "hop6"), "hop4": ("2x4", "hop4"), "hop5": ("2x4", "hop8"),
                              "hop6": ("2x3", "hop6"), "plaq0": ("2x4", "plaq0"), "plaq1": ("2x4", "plaq2")})
        t5 = {k: v["source_term"] for k, v in Lad.term_map(5)["terms"].items()}
        self.assertEqual([t5[f"hop{i}"] for i in range(13)],
                         ["hop0", "hop1", "hop2", "hop3", "hop4", "hop5", "hop3", "hop7", "hop5", "hop6", "hop4",
                          "hop8", "hop6"])                      # last entry: the 2x3 rung (odd Lx)
        self.assertEqual([t5[f"plaq{i}"] for i in range(4)], ["plaq0", "plaq1", "plaq1", "plaq2"])

    def test_rule_domain_and_types(self):
        for bad in (1, 2, 2.0, "4", True, None):
            with self.assertRaises(ValueError, msg=repr(bad)):
                Lad.term_map(bad)
        with self.assertRaises(ValueError):
            Lad.geometry(1)
        self.assertEqual(Lad.term_map(2 + 1)["rule"], "term-map-v1")


def family(path, lattice, cls, n2q, name, **header):
    gates = [["cx", [0, 1], None]] * n2q + [["x", [0], None]]
    doc = {"name": name, "lattice": lattice, "class": cls, "n_qubits": 8, **header,
           "circuits": [{"gates": gates, "metadata": {"n_2q": n2q}}]}
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt") as fh:
        json.dump(doc, fh)


class TestCountsOnMadeUpFiles(unittest.TestCase):
    def setUp(self):
        self.root = tmpdir(self)
        rules = self.root / "projects" / "su2qc-skqd"
        rules.mkdir(parents=True)
        (rules / "coverage_rules.json").write_text((ROOT / "projects" / "su2qc-skqd" / "coverage_rules.json").read_text())
        clone = self.root / "work" / "su2qc-skqd"
        self.clone = clone
        costs4 = {f"hop{i}": 10 + i for i in range(10)} | {f"plaq{i}": 100 + i for i in range(3)}
        costs4["hop7"] = costs4["hop4"]                  # the premise of the per-column increment (stored: equal)
        costs3 = {f"hop{i}": 50 + i for i in range(7)} | {f"plaq{i}": 200 + i for i in range(2)}
        costs4["hop9"] = costs3["hop6"]                  # premise: the last rung costs the same at either parity
        write(clone / Lad.REPORT004, {"per_term_2x4": {k: {"A_it6": v} for k, v in costs4.items()},
                                      "per_term_2x3": {k: {"A": v} for k, v in costs3.items()}})
        self.costs4, self.costs3 = costs4, costs3
        fam = clone / "2x3_compression_using_ai_v1" / "data" / "families"
        family(fam / "a.json.gz", "2x3", "A", 7, "f3")
        family(fam / "b.json.gz", "2x3", "A", 3, "f3_k5", kmin=5)          # partial range: not a full family
        family(fam / "c.json.gz", "2x3", "B", 1, "f3B")
        family(fam / "d.json.gz", "2x3", "A", 2, "f3_operator")
        self.clones = {"su2qc-skqd": str(clone)}

    def out(self, Lx):
        return Lad.class_a_counts(Lx, str(self.root), clones=self.clones)

    def test_sum_per_term_and_increment_from_the_report(self):
        out = self.out(5)
        t = Lad.term_map(5)["terms"]
        want = {k: (self.costs4 if v["source_lattice"] == "2x4" else self.costs3)[v["source_term"]] for k, v in t.items()}
        self.assertEqual(out["per_term"], want)
        self.assertEqual(out["sum_over_terms"], sum(want.values()))
        self.assertEqual(out["per_column_increment"], self.costs4["hop3"] + self.costs4["hop4"] + self.costs4["hop5"]
                         + self.costs4["plaq1"])
        self.assertEqual(self.out(6)["sum_over_terms"] - out["sum_over_terms"], out["per_column_increment"])

    def test_only_full_class_a_families_count_for_basis_and_savings(self):
        out3 = self.out(3)
        self.assertEqual((out3["basis"], out3["family_n_2q"]), ("stored", 7))
        self.assertEqual(out3["cleanup_savings_observed"], {"3": out3["sum_over_terms"] - 7})
        out7 = self.out(7)
        self.assertEqual(out7["basis"], "constructed")
        self.assertNotIn("family_n_2q", out7)
        self.assertIn("not verified by a full check", out7["verified"])
        self.assertEqual(out7["cleanup_savings_observed"], out3["cleanup_savings_observed"])

    def test_missing_report_is_an_error(self):
        (self.clone / Lad.REPORT004).unlink()
        with self.assertRaises(ValueError):
            self.out(4)


class TestConstructionInCoverage(unittest.TestCase):
    """A toy project whose 2x3 and 2x4 families are at g2 = 2 and whose rules carry a construction rule."""

    def setUp(self):
        self.root, self.clones = make_project(self)
        rules = ladder_rules()
        rules["ladder"]["construction"] = {
            "rule": "term-map-v1", "min_Lx": 3, "source_cases": ["ladder-2x4", "ladder-2x3"], "pieces_stage": "3",
            "local_check_max_Lx": 6, "verified": "not verified by a full check",
            "stages": {"3": "placed from pieces; not verified by a full check", "5": "summed; not verified"}}
        write(self.root / "projects" / "toy" / "coverage_rules.json", rules)
        write(Path(self.clones["toy"]) / "fam" / "c.json.gz", {"lattice": "2x3", "g2": 2.0}, gz=True)
        self.table = C.generate(self.root, clones=self.clones)

    def ask(self, Lx, g2):
        return C.lookup(self.table, {"lattice": "ladder", "Lx": Lx, "jmax": 0.5, "g2": g2})

    def test_couplings_are_those_of_every_source_case(self):
        self.assertEqual(self.table["generic"]["construction"]["couplings"], [{"g2": 2.0}])

    def test_constructed_at_the_coupling_of_the_pieces_and_labelled(self):
        for Lx, check in ((6, "available"), (7, "not available")):
            r = self.ask(Lx, 2.0)
            self.assertEqual((r["stages"]["3"]["state"], r["stages"]["3"]["basis"]), ("runnable", "constructed"))
            self.assertEqual(r["stages"]["5"]["basis"], "constructed")
            self.assertEqual(r["stages"]["3"]["local_check"], check)
            self.assertIn("not verified by a full check", r["stages"]["3"]["why"])
            self.assertEqual(r["constructed"], {"rule": "term-map-v1", "verified": "not verified by a full check",
                                                "local_check": check})
            self.assertEqual(r["stages"]["6"]["state"], "needs-owner")
            self.assertNotIn("BEYOND-NOTE", r["stopped_because"])

    def test_not_constructed_at_another_coupling_or_where_a_case_exists(self):
        r = self.ask(6, 3.0)
        self.assertEqual(r["stages"]["3"]["state"], "missing")
        self.assertNotIn("constructed", r)
        self.assertIn("BEYOND-NOTE", r["stopped_because"])
        r = self.ask(3, 2.0)                                   # a stored case exists: never called constructed
        self.assertNotIn("constructed", r)
        self.assertNotEqual(r["stages"]["3"].get("basis"), "constructed")

    def test_the_stored_table_is_not_changed_by_a_lookup(self):
        before = json.dumps(self.table, sort_keys=True)
        self.ask(8, 2.0)
        self.assertEqual(json.dumps(self.table, sort_keys=True), before)


class TestProvenanceAndCaseSpecific(unittest.TestCase):
    def setUp(self):
        self.root, self.clones = make_project(self)
        self.table = C.generate(self.root, clones=self.clones)

    def test_rules_and_generator_are_hashed(self):
        import hashlib
        for repo, src in self.table["sources"].items():
            digest = hashlib.sha256((Path(self.root) / src["rules"]).read_bytes()).hexdigest()
            self.assertEqual(src["rules_sha256"], digest, repo)
        self.assertEqual(self.table["generator"]["path"], "engine/coverage.py")
        self.assertEqual(self.table["generator"]["sha256"],
                         hashlib.sha256((ROOT / "engine" / "coverage.py").read_bytes()).hexdigest())

    def test_clone_that_is_not_a_repository_has_nothing_tracked(self):
        evidence = [e for c in self.table["cases"] for s in c["stages"].values() for e in s["evidence"]]
        self.assertTrue(evidence)
        self.assertTrue(all(e["tracked"] is False for e in evidence))

    def test_tracked_follows_the_commit(self):
        import os
        import subprocess
        clone = self.clones["toy"]
        env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
        subprocess.run(["git", "-C", clone, "init", "-q"], check=True, env=env)
        subprocess.run(["git", "-C", clone, "add", "MANUAL.md"], check=True, env=env)
        subprocess.run(["git", "-C", clone, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q",
                        "-m", "x"], check=True, env=env, capture_output=True)
        table = C.generate(self.root, clones=self.clones)
        flags = {e["path"]: e["tracked"] for c in table["cases"] for s in c["stages"].values() for e in s["evidence"]}
        self.assertIs(flags["work/toy/MANUAL.md"], True)
        self.assertIs(flags["work/toy/counts/enc_2x2.json"], False)

    def test_manual_stage_is_not_case_specific_but_counts_are(self):
        c = next(c for c in self.table["cases"] if c["id"] == "ladder-2x2")
        self.assertIs(c["stages"]["2"]["case_specific"], False)       # one manual for every ladder
        self.assertIs(c["stages"]["1"]["case_specific"], True)
        self.assertEqual(c["highest_case_specific_stored_stage"], max(
            int(n) for n, s in c["stages"].items() if s["state"] == "stored" and s["case_specific"]))
        self.assertIn(self.table["generic"]["ladder"]["stages"]["2"]["case_specific"], (False,))


if __name__ == "__main__":
    unittest.main()


class TestStage6FromStoredVerifications(unittest.TestCase):
    """Rules ``require`` (a file counts only if it says PASS) and ``header-listed-files`` (the verification files
    named in the header of a family), on a toy clone."""

    def setUp(self):
        self.root, self.clones = make_project(self)
        rules = ladder_rules()
        stage = rules["ladder"]["stages"]["6"]
        stage["coupling"] = True
        stage["inherit_coupling_from"] = "3"
        stage["evidence"] = [
            {"id": "verify", "kind": "files", "glob": "verify/c_*_2x*.json", "require": {"pointer": "/summary/status",
             "equals": "PASS"}, "case": {"from": "path", "regex": "_2x(?P<Lx>\\d+)\\.json$"}},
            {"id": "listed", "kind": "header-listed-files", "glob": "study/data/families/*.json.gz", "gzip": True,
             "list_pointer": "/verification_files", "relative_to": "../..",
             "case": {"from": "header", "pointer": "/lattice", "regex": "^2x(?P<Lx>\\d+)$"},
             "params": {"g2": ["/g2"], "m": ["/m"]}}]
        write(self.root / "projects" / "toy" / "coverage_rules.json", rules)
        clone = Path(self.clones["toy"])
        write(clone / "verify" / "c_a_2x2.json", {"summary": {"status": "PASS"}})
        write(clone / "verify" / "c_b_2x2.json", {"summary": {"status": "FAIL"}})          # not evidence
        write(clone / "verify" / "c_c_2x2.json", {"summary": {}})                          # not evidence
        write(clone / "study" / "data" / "ev.json", {})
        write(clone / "study" / "data" / "families" / "f.json.gz",
              {"lattice": "2x2", "g2": 4.0, "m": 0.75, "verification_files": ["data/ev.json", "data/gone.json", 5]},
              gz=True)
        write(clone / "outside.json", {})
        write(clone / "study" / "data" / "families" / "g.json.gz",
              {"lattice": "2x2", "g2": 4.0, "verification_files": ["../../../outside.json", "../../../../x.json"]},
              gz=True)
        self.table = C.generate(self.root, clones=self.clones)

    def test_only_passed_and_existing_files_inside_the_clone_are_evidence(self):
        entry = next(c for c in self.table["cases"] if c["id"] == "ladder-2x2")["stages"]["6"]
        paths = sorted(e["path"] for e in entry["evidence"])
        self.assertEqual(entry["state"], "stored")
        self.assertEqual(paths, ["work/toy/study/data/ev.json", "work/toy/verify/c_a_2x2.json"])
        listed = next(e for e in entry["evidence"] if e["rule"] == "listed")
        self.assertEqual(listed["params"], {"g2": 4.0, "m": 0.75})             # the coupling comes from the header

    def test_without_a_stored_verification_the_stage_is_not_runnable_by_a_gate(self):
        entry = next(c for c in self.table["cases"] if c["id"] == "ladder-2x3")["stages"]["6"]
        self.assertNotEqual(entry["state"], "stored")
