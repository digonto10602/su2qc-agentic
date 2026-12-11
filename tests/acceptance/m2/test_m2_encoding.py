"""M2 acceptance, step 2.3 (and audit 001 note N5): stage 1 - the encoding recommendation computed from the stored
count tables (engine/stages/encoding.py).  Standard library only.

Kickoff B.1: "recommend an encoding from measured tables".  Rule (docs/METHODS.md section 10): among the encodings
of the requested theory, the one whose best stored circuit has the fewest two-qubit gates; ties by fewer qubits,
then by name.  Ladders: the count files of the five-encodings study, n_2q = two-qubit gates of the whole step after
compilation to CZ with all-to-all connectivity, median over the recorded transpiler seeds.  Plaquette: the gate
table of the requested j_max, n_2q = CX of the headline (compressed) circuit; rows of other theories (rishon: a
quantum link model, fuzzy: a fuzzy gauge theory; neither has a j_max) are listed apart and never compared.

Every expectation is recomputed here from the files; a made-up clone with another winner shows that no answer is
typed into the code.
"""
import unittest

from _m2util import (CLONE_ENC, CLONE_SKQD, COUNTS_DIR, GATE_TABLES, ROOT, api, best_per_encoding, count_rows, dump,
                     ks_rows, ladder_request, load, measured_ladder_sizes, ranking, rel, sha256_file, tmpdir)


def recommend(request, **kw):
    return api("stages.encoding").recommend(api("request").validate(request), project_root=str(ROOT), **kw)


class TestLadder(unittest.TestCase):
    def test_recommendation_is_recomputed_from_the_count_files(self):
        sizes = measured_ladder_sizes()
        self.assertTrue(sizes)
        for Lx in sizes:
            rows = count_rows(Lx)
            self.assertGreaterEqual(len({r["encoding"] for r in rows}), 2, Lx)      # premise: something to compare
            out = recommend(ladder_request(Lx))
            self.assertEqual(out["basis"], "measured", Lx)
            self.assertEqual(out["metric"], "cz_median")
            self.assertEqual(out["ranking"], ranking(rows), Lx)
            self.assertEqual(out["recommended"], ranking(rows)[0], Lx)
            best = best_per_encoding(rows)
            self.assertEqual(sorted(out["per_encoding"]), sorted(best))
            for enc, row in best.items():
                got = out["per_encoding"][enc]
                self.assertEqual((got["n_2q"], got["qubits"], got["variant"], got["step"]),
                                 (row["n_2q"], row["qubits"], row["variant"], row["step"]), (Lx, enc))
            self.assertTrue(out["why"])

    def test_every_candidate_names_its_file(self):
        Lx = measured_ladder_sizes()[0]
        rows = count_rows(Lx)
        out = recommend(ladder_request(Lx))
        key = lambda c: (c["encoding"], c["variant"], c["step"])
        self.assertEqual(sorted(map(key, out["candidates"])), sorted(map(key, rows)))
        mine = {key(r): r for r in rows}
        for c in out["candidates"]:
            r = mine[key(c)]
            self.assertEqual((c["n_2q"], c["cx"], c["qubits"]), (r["n_2q"], r["cx"], r["qubits"]))
            self.assertEqual(c["source"]["path"], rel(r["file"]))
            self.assertEqual(c["source"]["sha256"], sha256_file(r["file"]))
            self.assertEqual(c["source"]["pointer"], r["pointer"])

    def test_size_without_a_table_is_marked_extrapolated(self):
        sizes = measured_ladder_sizes()
        winners = {ranking(count_rows(Lx))[0] for Lx in sizes}
        self.assertEqual(len(winners), 1)                                   # premise: the same winner at every size
        for Lx in (max(sizes) + 1, max(sizes) + 5):
            out = recommend(ladder_request(Lx))
            self.assertEqual(out["basis"], "extrapolated", Lx)
            self.assertEqual(out["measured_sizes"], sizes)
            self.assertEqual(out["recommended"], next(iter(winners)))
            self.assertEqual(out["candidates"], [])
            self.assertIn("not measured", out["why"])

    def made_up_clone(self, tables):
        """A clone that holds only count files: {Lx: {encoding: (cz median, wires)}}."""
        tmp = tmpdir(self)
        fake = tmp / "skqd"
        counts = fake / "five_encodings_skqd_v1" / "results" / "counts"
        counts.mkdir(parents=True)
        template = load(sorted(COUNTS_DIR.glob("compressed_*_2x2.json"))[0])
        for Lx, table in tables.items():
            for enc, (cz, wires) in table.items():
                doc = {k: v for k, v in template.items() if k not in ("terms",)}
                doc = dict(doc, encoding=enc, Lx=Lx, variant="compressed")
                step = dict(template["steps"][0], label="step", wires=wires)
                step["cz"] = dict(step["cz"], median=cz, min=cz, max=cz)
                doc["steps"] = [step]
                dump(doc, counts / f"compressed_{enc}_2x{Lx}.json")
        return {"su2qc-skqd": str(fake), "su2qc-encoding": str(CLONE_ENC)}

    def test_made_up_tables_give_another_answer(self):
        clones = self.made_up_clone({2: {"alpha": (500, 20), "beta": (300, 30), "gamma": (300, 25)}})
        out = recommend(ladder_request(2), clones=clones)
        self.assertEqual(out["ranking"], ["gamma", "beta", "alpha"])        # 300 < 500; the tie goes to fewer qubits
        self.assertEqual(out["recommended"], "gamma")
        clones = self.made_up_clone({2: {"alpha": (300, 25), "beta": (300, 25)}})
        self.assertEqual(recommend(ladder_request(2), clones=clones)["recommended"], "alpha")   # full tie: by name

    def test_no_extrapolation_when_the_measured_sizes_disagree(self):
        clones = self.made_up_clone({2: {"alpha": (100, 10), "beta": (200, 10)},
                                     3: {"alpha": (900, 10), "beta": (800, 10)}})
        out = recommend(ladder_request(6), clones=clones)
        self.assertIsNone(out["recommended"])
        self.assertEqual(out["basis"], "none")
        self.assertEqual(out["measured_sizes"], [2, 3])
        self.assertTrue(out["why"])
        empty = tmpdir(self) / "empty"
        empty.mkdir()
        out = recommend(ladder_request(2), clones={"su2qc-skqd": str(empty), "su2qc-encoding": str(CLONE_ENC)})
        self.assertIsNone(out["recommended"])                               # no table at all: nothing is recommended
        self.assertEqual((out["basis"], out["measured_sizes"]), ("none", []))


class TestPlaquette(unittest.TestCase):
    def expected(self, jmax):
        rows = ks_rows(jmax)
        self.assertGreaterEqual(len(rows), 2)
        order = sorted(rows, key=lambda r: (r["headline"]["cx"], r["headline"]["qubits"], r["encoding"]))
        return rows, [r["encoding"] for r in order]

    def test_recommendation_among_the_kogut_susskind_rows(self):
        for jmax in sorted(GATE_TABLES):
            rows, order = self.expected(jmax)
            out = recommend({"lattice": "plaquette", "jmax": jmax})
            self.assertEqual(out["metric"], "headline_cx")
            self.assertEqual(out["basis"], "measured")
            self.assertEqual(out["ranking"], order, jmax)
            self.assertEqual(out["recommended"], order[0], jmax)
            by = {r["encoding"]: r for r in rows}
            for enc, got in out["per_encoding"].items():
                self.assertEqual((got["n_2q"], got["qubits"]), (by[enc]["headline"]["cx"], by[enc]["headline"]["qubits"]))
            for c in out["candidates"]:
                self.assertEqual(c["source"]["sha256"], sha256_file(GATE_TABLES[jmax]))

    def test_other_theories_are_listed_apart_and_never_compared(self):
        table = load(GATE_TABLES[0.5])["rows"]
        others = sorted(r["encoding"] for r in table if not r["model"].startswith("Kogut-Susskind"))
        self.assertTrue(others)                                             # premise: rishon and fuzzy are in the table
        # premise of note N5: the table itself says they cannot be compared with anything
        self.assertTrue(all(r["comparable_with"] == [] for r in table if r["encoding"] in others))
        out = recommend({"lattice": "plaquette", "jmax": 0.5})
        self.assertEqual(sorted(o["encoding"] for o in out["other_models"]), others)
        models = {r["encoding"]: r["model"] for r in table}
        for o in out["other_models"]:
            self.assertEqual(o["model"], models[o["encoding"]])
            self.assertTrue(o["why"])
            self.assertNotIn(o["encoding"], out["ranking"])
            self.assertNotIn(o["encoding"], out["per_encoding"])
        # a cheaper row of another theory must not win: make one up
        tmp = tmpdir(self)
        fake = tmp / "enc"
        (fake / "results" / "crosscheck").mkdir(parents=True)
        doc = load(GATE_TABLES[0.5])
        for r in doc["rows"]:
            if r["encoding"] in others:
                r["headline"] = dict(r["headline"], cx=1, qubits=1)
        dump(doc, fake / "results" / "crosscheck" / "gate-table.json")
        out2 = recommend({"lattice": "plaquette", "jmax": 0.5},
                         clones={"su2qc-skqd": str(CLONE_SKQD), "su2qc-encoding": str(fake)})
        self.assertEqual(out2["recommended"], out["recommended"])

    def test_requests_for_another_theory_are_not_covered_yet(self):
        C = api("coverage")
        table = C.generate(str(ROOT))
        for theory in ("quantum-link", "fuzzy"):
            r = C.lookup(table, api("request").validate({"lattice": "plaquette", "jmax": 0.5, "theory": theory}))
            self.assertEqual(r["answer"], "not covered yet", theory)
            self.assertTrue(any("theory" in m["what"] or "model" in m["what"] for m in r["missing"]), r["missing"])
        r = C.lookup(table, api("request").validate(dict(ladder_request(2), theory="fuzzy")))
        self.assertEqual(r["answer"], "not covered yet")
        with self.assertRaises(C.RequestError):
            api("request").validate({"lattice": "plaquette", "jmax": 0.5, "theory": "string-theory"})

    def test_lookup_says_which_rows_share_the_theory_and_that_g2_is_not_used(self):
        C = api("coverage")
        table = C.generate(str(ROOT))
        r = C.lookup(table, api("request").validate({"lattice": "plaquette", "jmax": 0.5, "g2": 4.0}))
        self.assertEqual(r["answer"], "covered")
        rows = {x["encoding"]: x for x in load(GATE_TABLES[0.5])["rows"]}
        ks = {x["encoding"] for x in ks_rows(0.5)}
        for e in r["encodings"]:
            self.assertEqual(e["same_theory"], e["name"] in ks, e["name"])
            self.assertEqual(e["block"], rows[e["name"]]["block"])
            self.assertEqual(e["comparable_with"], rows[e["name"]]["comparable_with"])
        self.assertEqual(r["ignored_fields"], ["g2"])
        r = C.lookup(table, api("request").validate({"lattice": "plaquette", "jmax": 0.5}))
        self.assertEqual(r["ignored_fields"], [])


if __name__ == "__main__":
    unittest.main()
