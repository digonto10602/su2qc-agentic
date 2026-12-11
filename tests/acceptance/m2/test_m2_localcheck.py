"""M2 acceptance, step 2.8: the local term check that fits 2 minutes (engine/localcheck.py and the task
skqd.check.local_terms).

THIS FILE NEEDS THE PHYSICS ENVIRONMENT: the existing conda environment `coding`, used read-only through the
interpreter named in projects/environments.json (kickoff rule 9).  The test process itself is the system Python
with the standard library only; the conductor starts the check in the other interpreter, in a scratch copy.

What is checked (docs/METHODS.md section 13).  For a target ladder 2xLx and every non-diagonal term t with source
term t' given by the term map: (i) the supports have the same size; (ii) the local code words - the bit patterns
that the code words of the whole ladder show on the support - are the same set on both sides; (iii) the local
matrices agree, max |h_t - sign * h_t'| <= 1e-12.  The local code words of the target are found without listing
the code words of the whole ladder (17.3 million at 2x6): the site-by-site construction keeps, after each site,
only the bits of the support and of the links still open, and removes duplicates (a transfer-matrix sweep).

Tolerance 1e-12 (plan 002 section 6): the source study's own bar (ladder_2x5_2x6_v1/scripts/m2_term_identity.py,
TOL); matrix elements are of order 0.1 to 1 in double precision (2.2e-16), the stored differences are exactly 0.0,
and a wrong source term differs by 2|h| (sign) or in the support itself.

CPU cost measured by the planner on 2026-12-11 (reports/research/003): 4.9 s at Lx = 5, 5.9 s at 6, 7.1 s at 7,
8.8 s at 8 (one core, peak memory 475 MiB), so each test below is far under 2 minutes.
"""
import copy
import os
import unittest

from _m2util import CLONE_SKQD, LADDER_STUDY, ROOT, api, clone_status, last_record, not_busy, sha256_file, term_identity, tmpdir

TOL = 1e-12
TASK = "skqd.check.local_terms"


class LocalCheckCase(unittest.TestCase):
    def setUp(self):
        self.R = api("registry")
        self.envs = self.R.load_environments(str(ROOT / "projects" / "environments.json"))
        self.tmp = tmpdir(self)
        self.ledger_path = self.tmp / "ledger.jsonl"
        self.before = clone_status()

    def check(self, Lx, **kw):
        out = api("localcheck").local_term_check(Lx, project_root=str(ROOT), environments=self.envs,
                                                 runs_dir=str(self.tmp / "runs"), ledger_path=str(self.ledger_path), **kw)
        self.assertEqual(clone_status(), self.before, "the check changed the clone")
        return not_busy(self, out)

    def assert_matches_stored(self, Lx, out):
        stored = term_identity(Lx)
        self.assertEqual(stored["status"], "PASS")                          # premise
        self.assertEqual(out["status"], "PASS", {k: v for k, v in out.items() if k != "terms"})
        self.assertEqual((out["Lx"], out["n_qubits"]), (Lx, stored["n_qubits"]))
        self.assertEqual(list(out["terms"]), list(stored["terms"]))
        for name, s in stored["terms"].items():
            t = out["terms"][name]
            self.assertEqual(t["support"], s["support"], name)
            self.assertEqual(t["n_local_states"], s["n_local_states"], name)
            self.assertEqual((t["source"]["lattice"], t["source"]["term"], t["source"]["sign"]),
                             (s["source"]["lattice"], s["source"]["term"], s["source"]["sign"]), name)
            self.assertEqual(t["source"]["source_support"], s["source"]["source_support"], name)
            self.assertEqual(t["relation"], "identical", name)
            self.assertLessEqual(t["max_abs_diff"], TOL, name)
            self.assertIs(t["pass"], True, name)
        self.assertEqual((out["n_terms"], out["n_pass"]), (len(stored["terms"]), len(stored["terms"])))
        self.assertEqual(out["tolerance"], TOL)
        self.assertLessEqual(out["run"]["cpu_seconds"], 120)


class TestAgainstStoredIdentity(LocalCheckCase):
    def test_2x5(self):
        self.assert_matches_stored(5, self.check(5))

    def test_2x6(self):
        out = self.check(6)
        self.assert_matches_stored(6, out)
        # no enumeration of all code words: the stored full check needed 2.2 GiB and 92 s at this size
        self.assertLess(out["run"]["peak_rss_bytes"], 1 << 30)
        self.assertEqual(out["method"], "projected-sweep")


class TestWrongMapFails(LocalCheckCase):
    def wrong(self, change):
        term_map = copy.deepcopy(api("ladder").term_map(5))
        change(term_map["terms"])
        return self.check(5, term_map=term_map)

    def test_source_with_another_support_fails(self):
        def change(terms):
            terms["plaq1"]["source_term"] = "plaq0"                         # a boundary plaquette for an interior one
        out = self.wrong(change)
        self.assertEqual(out["status"], "FAIL")
        failed = [n for n, t in out["terms"].items() if not t["pass"]]
        self.assertEqual(failed, ["plaq1"])
        self.assertIsNone(out["terms"]["plaq1"]["relation"])
        self.assertEqual(out["n_pass"], out["n_terms"] - 1)

    def test_source_with_the_opposite_sign_fails(self):
        stored = term_identity(5)["terms"]["hop7"]
        negative = [m for m in stored["matches"] if m["relation"] == "negative" and m["lattice"] == "2x4"]
        self.assertTrue(negative)                                           # premise: same support and code words, sign -1

        def change(terms):
            terms["hop7"]["source_term"] = negative[0]["term"]              # sign left at +1: wrong
        out = self.wrong(change)
        self.assertEqual(out["status"], "FAIL")
        self.assertEqual([n for n, t in out["terms"].items() if not t["pass"]], ["hop7"])
        self.assertEqual(out["terms"]["hop7"]["relation"], "negative")
        self.assertGreater(out["terms"]["hop7"]["max_abs_diff"], 1e-3)

        def repaired(terms):
            terms["hop7"]["source_term"] = negative[0]["term"]
            terms["hop7"]["sign"] = -1                                      # the same source at the angle -theta: right
        out = self.wrong(repaired)
        self.assertEqual(out["status"], "PASS")
        self.assertLessEqual(out["terms"]["hop7"]["max_abs_diff"], TOL)

    def test_incomplete_or_malformed_map_is_refused_before_anything_runs(self):
        L = api("localcheck")
        term_map = copy.deepcopy(api("ladder").term_map(5))
        del term_map["terms"]["hop3"]
        with self.assertRaises(ValueError):
            self.check(5, term_map=term_map)
        term_map = copy.deepcopy(api("ladder").term_map(6))                  # a map for another length
        with self.assertRaises(ValueError):
            self.check(5, term_map=term_map)
        for bad in (2, 1, "5", 5.0):
            with self.assertRaises((ValueError, TypeError)):
                self.check(bad)
        self.assertFalse(os.path.exists(self.tmp / "runs") and os.listdir(self.tmp / "runs"))
        self.assertTrue(hasattr(L, "MAX_LX"))


class TestBeyondTheStoredSizes(LocalCheckCase):
    def test_2x7_passes_and_is_recorded(self):
        out = self.check(7, harness="none", model="none")
        self.assertEqual(out["status"], "PASS", {k: v for k, v in out.items() if k != "terms"})
        want = api("ladder").term_map(7)["terms"]
        self.assertEqual(list(out["terms"]), list(want))
        for name, t in out["terms"].items():
            self.assertEqual((t["source"]["lattice"], t["source"]["term"], t["source"]["sign"]),
                             (want[name]["source_lattice"], want[name]["source_term"], want[name]["sign"]), name)
            self.assertLessEqual(t["max_abs_diff"], TOL)
        self.assertEqual(out["n_qubits"], api("ladder").geometry(7)["n_qubits"])
        self.assertIn("not verified by a full check", out["verified"])
        # the record of the run
        rec = last_record(self.ledger_path)
        self.assertEqual(rec["task"], TASK)
        self.assertEqual(rec["parameters"], {"Lx": 7})
        self.assertEqual(rec["status"], "PASS")
        self.assertEqual((rec["harness"], rec["model"]), ("none", "none"))
        self.assertEqual(rec["environment"]["name"], "coding")
        sector = "ladder_2x5_2x6_v1/src/l56/sector.py"
        self.assertEqual(rec["inputs"][sector], sha256_file(CLONE_SKQD / sector))
        self.assertEqual(rec["inputs"]["src/skqd/codec.py"], sha256_file(CLONE_SKQD / "src" / "skqd" / "codec.py"))
        self.assertIn(sector, rec["untracked_inputs"])                      # a copied study folder, not in the commit
        self.assertNotIn("src/skqd/codec.py", rec["untracked_inputs"])
        script = next(iter(rec["project_inputs"]))
        self.assertEqual(rec["project_inputs"][script], sha256_file(ROOT / script))
        self.assertTrue(script.startswith("projects/su2qc-skqd/"))
        produced = os.path.join(out["run_dir"], "local_term_check.json")
        self.assertEqual(rec["outputs"]["local_term_check.json"], sha256_file(produced))
        self.assertTrue(os.path.realpath(produced).startswith(str(self.tmp) + os.sep))
        task = self.R.load_registry(str(ROOT / "projects" / "su2qc-skqd" / "registry"), environments=self.envs)[TASK]
        self.assertEqual(rec["task_sha256"], self.R.task_sha256(task))
        self.assertEqual(task["check"]["type"], "verifier")
        self.assertEqual(task["seeds"], [])                                 # no random numbers in the check

    def test_lengths_beyond_the_geometry_code_are_not_available(self):
        L = api("localcheck")
        # the existing geometry code keeps a code word in one 64-bit integer: at most 62 qubits
        self.assertEqual(L.MAX_LX, max(Lx for Lx in range(3, 40) if api("ladder").geometry(Lx)["n_qubits"] <= 62))
        out = self.check(L.MAX_LX + 1)
        self.assertEqual(out["status"], "NOT_AVAILABLE")
        self.assertIn("62", out["reason"])
        self.assertIsNone(out["run"])
        self.assertFalse(self.ledger_path.exists() and self.ledger_path.read_text().strip())   # nothing ran, nothing recorded


if __name__ == "__main__":
    unittest.main()
