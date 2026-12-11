"""M2 acceptance, step 2.7: a ladder of any length built from the pieces that exist at 2x4 and 2x3 - the term map
rule and the two-qubit counts (engine/ladder.py), and how the coverage table reports such a ladder.
Standard library only.

Kickoff C: "Build longer ladders by placing the pieces that already exist at 2x4."

Geometry (work/su2qc-skqd/src/skqd/lattice.py): columns c = 0..Lx-1, site s = 2c + row; links in start-site order,
so column c < Lx-1 holds hop(3c) = bottom link to the next column, hop(3c+1) = rung, hop(3c+2) = top link, and the
last column holds one rung, hop(3Lx-3); plaquette p sits between columns p and p+1.

Term map rule (docs/METHODS.md section 12), for Lx >= 3; source terms are terms of the 2x4 ladder unless marked:
  bottom link, column c:  c = 0 -> hop0;   1 <= c <= Lx-3 -> hop3;   c = Lx-2 -> hop6
  top link,    column c:  c = 0 -> hop2;   1 <= c <= Lx-3 -> hop5;   c = Lx-2 -> hop8
  rung,        column c:  c = 0 -> hop1;   c = Lx-1 -> hop9 if Lx is even, hop6 of the 2x3 ladder if Lx is odd;
                          otherwise hop4 if c is odd, hop7 if c is even
  plaquette p:            p = 0 -> plaq0;  p = Lx-2 -> plaq2;  otherwise plaq1
All with sign +1.  The stored maps of 2x5 and 2x6 (full enumeration of the code words, ladder study) are the test.
"""
import unittest

from _m2util import (CLONE_SKQD, LADDER_STUDY, REPORT004, ROOT, VERIFY_DIR, api, class_a_cost, family_facts,
                     family_files, is_tracked, ladder_request, load, measured_ladder_sizes, rel, sha256_file,
                     term_identity)

STORED = (5, 6)                               # ladder lengths with a stored term-identity result


class TestGeometry(unittest.TestCase):
    def test_counts_of_sites_links_plaquettes_qubits(self):
        L = api("ladder")
        for Lx in range(2, 13):
            g = L.geometry(Lx)
            self.assertEqual((g["n_sites"], g["n_links"], g["n_plaquettes"]), (2 * Lx, 3 * Lx - 2, Lx - 1))
            self.assertEqual(g["terms"], [f"hop{i}" for i in range(3 * Lx - 2)] + [f"plaq{i}" for i in range(Lx - 1)])
        for Lx in STORED:                                                   # qubits and term names from the stored files
            stored = term_identity(Lx)
            self.assertEqual(L.geometry(Lx)["n_qubits"], stored["n_qubits"])
            self.assertEqual(L.geometry(Lx)["terms"], list(stored["terms"]))
        for f in family_files():                                            # and from every family header
            h = family_facts(f)["header"]
            self.assertEqual(L.geometry(int(h["lattice"].split("x")[1]))["n_qubits"], h["n_qubits"], f)

    def test_bad_lengths(self):
        L = api("ladder")
        for bad in (1, 0, -3, 2.0, "4", True, None):
            with self.assertRaises((ValueError, TypeError), msg=repr(bad)):
                L.geometry(bad)
        for bad in (2, 1, 0, 3.0, "5"):                                     # the rule starts at Lx = 3
            with self.assertRaises((ValueError, TypeError), msg=repr(bad)):
                L.term_map(bad)


class TestTermMap(unittest.TestCase):
    def test_rule_reproduces_the_stored_maps_exactly(self):
        L = api("ladder")
        for Lx in STORED:
            stored = term_identity(Lx)
            self.assertEqual(stored["status"], "PASS")                      # premise
            got = L.term_map(Lx)["terms"]
            self.assertEqual(list(got), list(stored["terms"]))
            for name, s in stored["terms"].items():
                src = s["source"]
                self.assertEqual((got[name]["source_lattice"], got[name]["source_term"], got[name]["sign"]),
                                 (src["lattice"], src["term"], src["sign"]), (Lx, name))

    def test_rule_reproduces_the_term_sources_written_in_the_families(self):
        L = api("ladder")
        seen = 0
        for f in family_files():
            h = family_facts(f)["header"]
            if "term_sources" not in h:
                continue
            got = L.term_map(int(h["lattice"].split("x")[1]))["terms"]
            for name, s in h["term_sources"].items():
                self.assertEqual(f'{got[name]["source_lattice"]}:{got[name]["source_term"]}', s["source"], (f, name))
                self.assertEqual(got[name]["sign"], s["sign"])
            seen += 1
        self.assertGreaterEqual(seen, 2)

    def test_2x4_maps_onto_itself(self):
        got = api("ladder").term_map(4)["terms"]
        for name, t in got.items():
            self.assertEqual((t["source_lattice"], t["source_term"], t["sign"]), ("2x4", name, 1), name)

    def test_structure_for_any_length(self):
        L = api("ladder")
        cost = class_a_cost()
        for Lx in range(3, 21):
            m = L.term_map(Lx)
            self.assertEqual(m["Lx"], Lx)
            terms = m["terms"]
            self.assertEqual(list(terms), L.geometry(Lx)["terms"])
            for name, t in terms.items():
                self.assertIn(t["source_term"], cost[t["source_lattice"]], (Lx, name))   # a piece that exists
                self.assertEqual(t["sign"], 1)
                self.assertEqual(t["source_term"][:3], name[:3])                         # hop -> hop, plaq -> plaq
            # the two ends are the two ends of the source ladders; the middle repeats with period 2
            left = [terms[f"hop{i}"]["source_term"] for i in range(3)] + [terms["plaq0"]["source_term"]]
            self.assertEqual(left, ["hop0", "hop1", "hop2", "plaq0"])
            if Lx >= 7:
                for c in range(1, Lx - 4):
                    a = [terms[f"hop{3 * c + k}"] for k in range(3)] + [terms[f"plaq{c}"]]
                    b = [terms[f"hop{3 * (c + 2) + k}"] for k in range(3)] + [terms[f"plaq{c + 2}"]]
                    self.assertEqual([(x["source_lattice"], x["source_term"]) for x in a],
                                     [(x["source_lattice"], x["source_term"]) for x in b], (Lx, c))
        # the right end depends on the parity of Lx only
        for Lx in range(5, 19):
            a, b = L.term_map(Lx)["terms"], L.term_map(Lx + 2)["terms"]
            tail = lambda t, n: [(t[f"hop{3 * n - 3 - k}"]["source_lattice"], t[f"hop{3 * n - 3 - k}"]["source_term"]) for k in range(7)]
            self.assertEqual(tail(a, Lx), tail(b, Lx + 2), Lx)


class TestCounts(unittest.TestCase):
    def test_totals_equal_the_stored_sums(self):
        L = api("ladder")
        report = load(REPORT004)
        want = {3: report["per_term_2x3_sums"]["A"], 4: report["per_term_2x4_sums"]["A_it6"]}
        for Lx in STORED:
            want[Lx] = term_identity(Lx)["predicted_classA_two_qubit_sum"]
        for Lx, total in sorted(want.items()):
            out = L.class_a_counts(Lx, project_root=str(ROOT))
            self.assertEqual(out["sum_over_terms"], total, Lx)
            self.assertEqual(sum(out["per_term"].values()), total, Lx)
        for Lx in STORED:
            stored = term_identity(Lx)["terms"]
            out = L.class_a_counts(Lx, project_root=str(ROOT))
            self.assertEqual(out["per_term"], {k: v["predicted_classA_n2q"] for k, v in stored.items()}, Lx)
            built = load(LADDER_STUDY / "results" / "m2" / f"classA_2x{Lx}.json")
            self.assertEqual(out["sum_over_terms"], built["gate_counts"]["sum_term_n2q_ir_level_diag_excluded"])
            self.assertEqual(out["per_term"], {k: v["n_2q"] for k, v in built["terms"].items()}, Lx)

    def test_every_added_column_costs_the_same(self):
        L = api("ladder")
        cost = class_a_cost()["2x4"]
        self.assertEqual(cost["hop4"], cost["hop7"])                        # premise: both rung parities cost the same
        step = cost["hop3"] + cost["hop4"] + cost["hop5"] + cost["plaq1"]   # one more interior column
        totals = {Lx: L.class_a_counts(Lx, project_root=str(ROOT))["sum_over_terms"] for Lx in range(3, 15)}
        for Lx in range(3, 14):
            self.assertEqual(totals[Lx + 1] - totals[Lx], step, Lx)
        out = L.class_a_counts(11, project_root=str(ROOT))
        self.assertEqual(out["per_column_increment"], step)
        self.assertEqual(out["sum_over_terms"], totals[3] + 8 * step)

    def test_sources_and_honest_labels(self):
        L = api("ladder")
        out = L.class_a_counts(5, project_root=str(ROOT))
        self.assertEqual({s["path"]: s["sha256"] for s in out["sources"]}, {rel(REPORT004): sha256_file(REPORT004)})
        self.assertEqual(out["basis"], "stored")                            # a frozen family exists at 2x5
        self.assertEqual(out["what_is_counted"], "two-qubit gates of the class A term circuits, diagonal group excluded, "
                                                 "before the clean-up pass")
        for Lx in (7, 8, 12):
            out = L.class_a_counts(Lx, project_root=str(ROOT))
            self.assertEqual(out["basis"], "constructed")
            self.assertIn("not verified by a full check", out["verified"])

    def test_observed_savings_of_the_clean_up_pass_are_read_from_the_files(self):
        """Stored families have fewer two-qubit gates than the sum over terms (clean-up pass, diagonal group
        included).  The difference is reported for the sizes that have a family; nothing is extrapolated."""
        L = api("ladder")
        families = {}
        for f in family_files():
            facts = family_facts(f)
            h = facts["header"]
            if h["class"] == "A" and "kmin" not in h and not h["name"].endswith("_operator"):
                Lx = int(h["lattice"].split("x")[1])
                families[Lx] = min(families.get(Lx, facts["n_2q_max"]), facts["n_2q_max"])
        out = L.class_a_counts(9, project_root=str(ROOT))
        want = {str(Lx): L.class_a_counts(Lx, project_root=str(ROOT))["sum_over_terms"] - n
                for Lx, n in families.items() if Lx >= 3}
        self.assertGreaterEqual(len(want), 4)
        self.assertEqual(out["cleanup_savings_observed"], want)
        self.assertNotIn("family_n_2q", out)                                # no family exists at 2x9: none is invented


class TestCoverageOfConstructedLadders(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.C = api("coverage")
        cls.table = cls.C.generate(str(ROOT))

    def lookup(self, Lx, **more):
        return self.C.lookup(self.table, api("request").validate(ladder_request(Lx, **more)))

    def test_long_ladder_is_constructed_and_says_so(self):
        for Lx in (7, 8):
            r = self.lookup(Lx)
            self.assertEqual(r["answer"], "covered")
            s3, s5 = r["stages"]["3"], r["stages"]["5"]
            self.assertEqual((s3["state"], s3["basis"]), ("runnable", "constructed"), Lx)
            self.assertEqual((s5["state"], s5["basis"]), ("runnable", "constructed"), Lx)
            self.assertIn("not verified by a full check", s3["why"])
            self.assertEqual(s3["local_check"], "available")
            self.assertEqual(r["stages"]["1"]["state"], "runnable")
            self.assertEqual(r["stages"]["1"]["basis"], "extrapolated")
            self.assertEqual(r["stages"]["6"]["state"], "needs-owner")      # the full check is a long run (plan 001 s. 8)
            self.assertEqual(r["stages"]["7"]["state"], "needs-owner")
            self.assertEqual(r["furthest_stage"], 5, Lx)
            self.assertIn("stage 6", r["stopped_because"])
            self.assertEqual(r["constructed"], {"rule": "term-map-v1", "verified": "not verified by a full check",
                                                "local_check": "available"})

    def test_beyond_the_existing_geometry_code_only_the_rule_remains(self):
        r = self.lookup(9)
        s3 = r["stages"]["3"]
        self.assertEqual((s3["state"], s3["basis"]), ("runnable", "constructed"))
        self.assertEqual(s3["local_check"], "not available")
        self.assertEqual(r["constructed"]["local_check"], "not available")
        self.assertEqual(r["furthest_stage"], 5)

    def test_stored_sizes_are_not_called_constructed(self):
        for Lx in (4, 5, 6):
            r = self.lookup(Lx)
            self.assertEqual(r["stages"]["3"]["state"], "stored", Lx)
            self.assertNotEqual(r["stages"]["3"].get("basis"), "constructed")
            self.assertNotIn("constructed", r)
        sizes = measured_ladder_sizes()
        for Lx in (5, 6):                                                   # no count table at these sizes
            self.assertNotIn(Lx, sizes)
            r = self.lookup(Lx)
            self.assertEqual((r["stages"]["1"]["state"], r["stages"]["1"]["basis"]), ("runnable", "extrapolated"))
            self.assertGreaterEqual(r["furthest_stage"], 7)
        r = self.lookup(4)
        self.assertEqual(r["stages"]["1"]["state"], "stored")
        self.assertNotEqual(r["stages"]["1"].get("basis"), "extrapolated")

    def test_other_coupling_is_not_constructed_either(self):
        r = self.lookup(7, g2=ladder_request(7)["g2"] + 1.5)                # the pieces exist at one coupling only
        self.assertNotEqual(r["stages"]["3"]["state"], "runnable")
        self.assertLess(r["furthest_stage"], 3)

    def test_stage_6_of_the_small_ladders_rests_on_stored_circuit_verifications(self):
        """Audit 001 note N4: gates E2, CS, E3 do not check the compressed circuits; the stored verification files do."""
        for Lx in measured_ladder_sizes():
            r = self.lookup(Lx)
            s6 = r["stages"]["6"]
            self.assertEqual(s6["state"], "stored", Lx)
            paths = {e["path"] for e in s6["evidence"]}
            want = {rel(f) for f in VERIFY_DIR.glob(f"compressed_*_2x{Lx}.json")}
            self.assertTrue(want)
            for f in VERIFY_DIR.glob(f"compressed_*_2x{Lx}.json"):
                self.assertEqual(load(f)["summary"]["status"], "PASS", f)   # premise
            for f in family_files():
                h = family_facts(f)["header"]
                if h["lattice"] == f"2x{Lx}":
                    study = CLONE_SKQD / f"2x{Lx}_compression_using_ai_v1"
                    for vf in h.get("verification_files", []):
                        if (study / vf).is_file():
                            want.add(rel(study / vf))
            self.assertTrue(want <= paths, sorted(want - paths))
            self.assertFalse(any("validation/E" in p or "validation/CS" in p for p in paths))

    def test_provenance_of_the_table(self):
        """Audit 001 note N7: the rules and the generator are named with their hashes; evidence from the copied,
        untracked study folders is marked."""
        for repo, src in self.table["sources"].items():
            self.assertEqual(src["rules_sha256"], sha256_file(ROOT / src["rules"]), repo)
        self.assertEqual(self.table["generator"], {"path": "engine/coverage.py",
                                                   "sha256": sha256_file(ROOT / "engine" / "coverage.py")})
        checked = 0
        for case in self.table["cases"]:
            if case["lattice"] != "ladder":
                continue
            for stage in case["stages"].values():
                for ev in stage.get("evidence", [])[:3]:
                    repo, inside = ev["path"].split("/", 2)[1:]             # work/<repository>/<path inside it>
                    self.assertIs(ev["tracked"], is_tracked(ROOT / "work" / repo, inside), ev["path"])
                    checked += 1
        self.assertGreater(checked, 20)
        self.assertTrue(any(ev.get("tracked") is False for case in self.table["cases"]
                            for stage in case["stages"].values() for ev in stage.get("evidence", [])))

    def test_highest_stored_stage_that_belongs_to_the_case(self):
        """Audit 001 note N8: stages 2 and 9 are stored for every ladder (not case-specific files)."""
        for case in self.table["cases"]:
            if case["lattice"] != "ladder":
                continue
            specific = [int(n) for n, s in case["stages"].items() if s["state"] == "stored" and s["case_specific"]]
            self.assertEqual(case["highest_case_specific_stored_stage"], max(specific) if specific else None, case["id"])
            for n in ("2", "9"):
                self.assertIs(case["stages"][n]["case_specific"], False, (case["id"], n))
            self.assertIs(case["stages"]["7"]["case_specific"], True, case["id"])


if __name__ == "__main__":
    unittest.main()
