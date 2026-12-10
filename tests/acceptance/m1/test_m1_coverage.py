"""M1 acceptance: the coverage table generated from the files (engine/coverage.py).  Standard library only.

Kickoff C: "Generate the coverage table from the files; do not trust my summary."  So every expectation below is
recomputed by the test from files in the two clones under work/ with a rule written next to it; no coverage
statement is typed here.  The first test runs the generator on a tiny made-up clone, which a table typed by hand
cannot pass.

Stage numbers 0-13 are the kickoff's (section B).  State of a stage for a case: "stored" (result files exist in
the clones; evidence listed), "runnable" (a registered task can produce it within the limits), "needs-owner"
(only with a longer run, money or a signature), "missing" (no code path), "optional", "not-applicable".
"""
import glob
import gzip
import json
import os
import re
import shutil
import unittest

from _m1util import CLONE_ENC, CLONE_SKQD, ROOT, api, clone_head, dump, load, sha256_file, tmpdir

STATES = {"stored", "runnable", "needs-owner", "missing", "optional", "not-applicable"}
STAGES = [str(i) for i in range(14)]
_TABLE = {}


def table():
    if "t" not in _TABLE:
        _TABLE["t"] = api("coverage").generate(str(ROOT))
    return _TABLE["t"]


def lookup(**request):
    request.setdefault("boundary", "open")
    return api("coverage").lookup(table(), request)


def ladders_with_stored_exact_reference():
    """Rule: Lx has a stored exact reference if data/references.json has a key '2x<Lx>|...' or the ladder study
    holds results/m1/exact_2x<Lx>_2B=*.json."""
    found = set()
    for key in load(CLONE_SKQD / "data" / "references.json")["references"]:
        m = re.fullmatch(r"2x(\d+)\|.*", key)
        if m:
            found.add(int(m.group(1)))
    for f in glob.glob(str(CLONE_SKQD / "ladder_2x5_2x6_v1" / "results" / "m1" / "exact_2x*_2B=*.json")):
        found.add(int(re.search(r"exact_2x(\d+)_", os.path.basename(f)).group(1)))
    return found


def family_headers():
    """(file, header) of every frozen compressed-circuit family (gzipped JSON with a 'circuits' list)."""
    pats = [CLONE_SKQD / "*_compression_using_ai_v1" / "data" / "families" / "*.json.gz",
            CLONE_SKQD / "ladder_2x5_2x6_v1" / "families" / "*_class[AB].json.gz"]
    out = []
    for pat in pats:
        for f in sorted(glob.glob(str(pat))):
            with gzip.open(f, "rt") as fh:
                h = json.load(fh)
            out.append((f, h))
    return out


class TestGeneratedFromFiles(unittest.TestCase):
    def test_made_up_clone_gives_a_different_table(self):
        tmp = tmpdir(self)
        fake_skqd, fake_enc = tmp / "skqd", tmp / "enc"
        (fake_skqd / "data").mkdir(parents=True)
        fake_enc.mkdir()
        real = load(CLONE_SKQD / "data" / "references.json")
        only_2x2 = {k: v for k, v in real["references"].items() if k.startswith("2x2|")}
        self.assertTrue(only_2x2)
        dump({"references": only_2x2, "derived": {}}, fake_skqd / "data" / "references.json")
        t = api("coverage").generate(str(ROOT), clones={"su2qc-skqd": str(fake_skqd), "su2qc-encoding": str(fake_enc)})
        ladders = [c for c in t["cases"] if c["lattice"] == "ladder"]
        with_evidence = {c["Lx"] for c in ladders if any(s["state"] == "stored" for s in c["stages"].values())}
        self.assertEqual(with_evidence, {2})
        c2 = next(c for c in ladders if c["Lx"] == 2 and not c["static"])
        self.assertEqual(c2["stages"]["7"]["state"], "stored")
        for s in ("3", "8", "10", "11", "12"):
            self.assertNotEqual(c2["stages"][s]["state"], "stored", s)        # no circuits, counts or results there
        for c in t["cases"]:
            if c["lattice"] == "plaquette":
                self.assertFalse([s for s in c["stages"].values() if s["state"] == "stored"])
        self.assertNotEqual(t["cases"], table()["cases"])

    def test_sources_are_the_clone_commits(self):
        t = table()
        self.assertEqual(t["sources"]["su2qc-skqd"]["commit"], clone_head(CLONE_SKQD))
        self.assertEqual(t["sources"]["su2qc-encoding"]["commit"], clone_head(CLONE_ENC))

    def test_shape_and_evidence(self):
        t = table()
        self.assertTrue(t["cases"])
        n_evidence = 0
        for c in t["cases"]:
            self.assertEqual(sorted(c["stages"], key=int), STAGES, c["id"])
            for num, s in c["stages"].items():
                self.assertIn(s["state"], STATES, (c["id"], num))
                if s["state"] == "stored":
                    self.assertTrue(s["evidence"], (c["id"], num))            # nothing is "stored" without a file
                else:
                    self.assertTrue(s.get("why"), (c["id"], num))             # and nothing is absent without a reason
                for ev in s.get("evidence", []):
                    p = ROOT / ev["path"]
                    self.assertTrue(p.is_file(), ev["path"])
                    n_evidence += 1
            self.assertIn("furthest_stage", c)
            self.assertTrue(c["stopped_because"])
        self.assertGreater(n_evidence, 20)

    def test_evidence_hashes(self):
        seen = {}
        for c in table()["cases"]:
            for s in c["stages"].values():
                for ev in s.get("evidence", []):
                    seen[ev["path"]] = ev["sha256"]
        for path, digest in sorted(seen.items())[:200]:                       # bounded: hashing stays under seconds
            if (ROOT / path).stat().st_size < 5_000_000:
                self.assertEqual(digest, sha256_file(ROOT / path), path)

    def test_generation_is_deterministic(self):
        again = api("coverage").generate(str(ROOT))
        self.assertEqual(json.dumps(again, sort_keys=True), json.dumps(table(), sort_keys=True))


class TestLadders(unittest.TestCase):
    def test_ladder_sizes_come_from_the_reference_files(self):
        expect = ladders_with_stored_exact_reference()
        self.assertTrue(expect)
        got = {c["Lx"] for c in table()["cases"]
               if c["lattice"] == "ladder" and not c["static"] and c["stages"]["7"]["state"] == "stored"}
        self.assertEqual(got, expect)

    def test_compressed_circuit_evidence_matches_the_family_files(self):
        with_family = {int(h["lattice"].split("x")[1]) for _, h in family_headers()}
        got = {c["Lx"] for c in table()["cases"]
               if c["lattice"] == "ladder" and not c["static"] and c["stages"]["3"]["state"] == "stored"}
        self.assertEqual(got, with_family)

    def test_2x2_reaches_the_analysis_of_hardware_counts(self):
        counts = glob.glob(str(CLONE_SKQD / "data" / "hardware" / "H0_2x2_ibm_kingston" / "counts" / "*.json"))
        self.assertTrue(counts)                                               # premise, from the files
        self.assertTrue((CLONE_SKQD / "validation" / "H0_2x2.json").is_file())
        g2 = next(h["g2"] for _, h in family_headers() if h.get("lattice") == "2x2" and "g2" in h)
        r = lookup(lattice="ladder", Lx=2, jmax=0.5, g2=g2, static_sites=[])
        self.assertEqual(r["answer"], "covered")
        self.assertEqual(r["stages"]["11"]["state"], "stored")
        self.assertTrue(any("H0_2x2_ibm_kingston" in ev["path"] for ev in r["stages"]["11"]["evidence"]))
        self.assertGreaterEqual(r["furthest_stage"], 12)

    def test_other_coupling_has_no_stored_circuits(self):
        g2s = {h["g2"] for _, h in family_headers() if h.get("lattice") == "2x2" and "g2" in h}
        self.assertTrue(g2s)
        stored = lookup(lattice="ladder", Lx=2, jmax=0.5, g2=max(g2s), static_sites=[])
        other = lookup(lattice="ladder", Lx=2, jmax=0.5, g2=max(g2s) + 1.5, static_sites=[])
        self.assertEqual(stored["stages"]["3"]["state"], "stored")
        self.assertNotEqual(other["stages"]["3"]["state"], "stored")
        self.assertLess(other["furthest_stage"], stored["furthest_stage"])
        self.assertTrue(other["stopped_because"])

    def test_static_charges_stop_before_the_circuits(self):
        refs = load(CLONE_SKQD / "data" / "references.json")["references"]
        key = next(k for k in refs if k.startswith("2x3+static"))             # premise: a stored static reference
        g2 = refs[key]["g2"]
        plain = lookup(lattice="ladder", Lx=3, jmax=0.5, g2=g2, static_sites=[])
        static = lookup(lattice="ladder", Lx=3, jmax=0.5, g2=g2, static_sites=[0, 2])
        self.assertEqual(static["stages"]["7"]["state"], "stored")
        self.assertTrue(any(ev["path"].endswith("data/references.json") for ev in static["stages"]["7"]["evidence"]))
        self.assertNotEqual(static["stages"]["3"]["state"], "stored")
        self.assertNotEqual(static["stages"]["8"]["state"], "stored")
        self.assertLess(static["furthest_stage"], plain["furthest_stage"])
        self.assertIn(3, [m["stage"] for m in static["missing"]])
        self.assertTrue(all(m["what"] for m in static["missing"]))

    def test_long_ladder_has_no_stored_or_quick_exact_reference(self):
        known = ladders_with_stored_exact_reference()
        for Lx in (max(known) + 1, max(known) + 3):
            r = lookup(lattice="ladder", Lx=Lx, jmax=0.5, g2=4.0, static_sites=[])
            self.assertIn(r["stages"]["7"]["state"], {"needs-owner", "missing"}, Lx)
            self.assertNotEqual(r["stages"]["3"]["state"], "stored", Lx)
            self.assertIn(7, [m["stage"] for m in r["missing"]], Lx)
            self.assertTrue(r["stopped_because"])
            self.assertTrue(r["furthest_stage"] is None or r["furthest_stage"] < 7)


class TestPlaquette(unittest.TestCase):
    def encodings(self, rel, only_final):
        rows = load(CLONE_ENC / rel)["rows"]
        return sorted(r["encoding"] for r in rows if (r.get("status") == "final" or not only_final))

    def test_encodings_come_from_the_gate_tables(self):
        half = self.encodings("results/crosscheck/gate-table.json", only_final=True)
        one = self.encodings("results/j1/crosscheck/gate-table.json", only_final=True)
        self.assertTrue(half and one)
        r_half = lookup(lattice="plaquette", jmax=0.5)
        r_one = lookup(lattice="plaquette", jmax=1.0)
        self.assertEqual(r_half["answer"], "covered")
        self.assertEqual(r_one["answer"], "covered")
        self.assertEqual(sorted(e["name"] for e in r_half["encodings"]), half)
        self.assertEqual(sorted(e["name"] for e in r_one["encodings"]), one)
        models = {r["encoding"]: r["model"] for r in load(CLONE_ENC / "results/crosscheck/gate-table.json")["rows"]}
        for e in r_half["encodings"]:
            self.assertEqual(e["model"], models[e["name"]])                    # which theory each row encodes

    def test_plaquette_has_gate_counts_but_no_vendor_circuits(self):
        for jmax in (0.5, 1.0):
            r = lookup(lattice="plaquette", jmax=jmax)
            self.assertEqual(r["stages"]["5"]["state"], "stored")
            self.assertTrue(any("gate-table.json" in ev["path"] for ev in r["stages"]["5"]["evidence"]))
            self.assertNotEqual(r["stages"]["8"]["state"], "stored")
            self.assertLess(r["furthest_stage"], 8)
            self.assertIn(8, [m["stage"] for m in r["missing"]])


class TestNotCovered(unittest.TestCase):
    def test_not_covered_requests_say_so_and_name_what_is_missing(self):
        requests = [dict(lattice="ladder", Lx=2, jmax=1.0, g2=4.0, static_sites=[]),
                    dict(lattice="ladder", Lx=3, jmax=0.5, g2=4.0, static_sites=[], boundary="periodic"),
                    dict(lattice="square", Lx=3, Ly=3, jmax=0.5, g2=4.0),
                    dict(lattice="ladder", Lx=1, jmax=0.5, g2=4.0, static_sites=[]),
                    dict(lattice="plaquette", jmax=1.5),
                    dict(lattice="plaquette", jmax=0.5, quarks=True),
                    dict(lattice="cube", jmax=0.5)]
        for req in requests:
            r = lookup(**req)
            self.assertEqual(r["answer"], "not covered yet", req)
            self.assertTrue(r["missing"], req)
            self.assertTrue(all(isinstance(m["what"], str) and m["what"] for m in r["missing"]), req)
            self.assertIsNone(r["furthest_stage"], req)

    def test_malformed_request_is_an_error_not_a_guess(self):
        C = api("coverage")
        for req in ({}, {"lattice": "ladder"}, {"lattice": "ladder", "Lx": "four", "jmax": 0.5},
                    {"lattice": "ladder", "Lx": 2.5, "jmax": 0.5}, {"lattice": "ladder", "Lx": 2, "jmax": 0.5,
                                                                    "unknown_field": 1}):
            with self.assertRaises(C.RequestError, msg=str(req)):
                C.lookup(table(), req)


if __name__ == "__main__":
    unittest.main()
