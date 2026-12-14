"""Unit tests of engine/stages/counts.py (step 2.5) on made-up clones: one family file, a few count files and a
gate table, so that every rule (recount, kinds apart, best of a case, other theories apart, the request's gaps) is
shown with numbers that are written here.  The acceptance tests compare with the real files."""
import gzip
import json
import unittest
from pathlib import Path

from _util import ROOT, tmpdir
from engine.stages import counts as K

KS = "Kogut-Susskind, j_max = 1/2"


def family(path, name, cls, lattice, two_qubit_per_circuit, stated=None):
    """A family file whose circuit i has ``two_qubit_per_circuit[i]`` two-qubit gates and some one-qubit gates."""
    circuits = []
    for i, n in enumerate(two_qubit_per_circuit):
        gates = [["x", [0], None]] + [["cx", [0, 1], None]] * n + [["rz", [2], 0.5]]
        stated_n = n if stated is None else stated[i]
        circuits.append({"gates": gates, "metadata": {"n_2q": stated_n, "circuit_id": f"c{i}"}})
    doc = {"name": name, "lattice": lattice, "class": cls, "n_qubits": 12, "circuits": circuits}
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt") as fh:
        json.dump(doc, fh)


def counts(skqd, Lx, enc, cz, wires):
    folder = skqd / "five_encodings_skqd_v1" / "results" / "counts"
    folder.mkdir(parents=True, exist_ok=True)
    step = {"label": "step", "wires": wires, "cz": {"median": cz, "per_seed": {str(k): {"cz": cz} for k in (7, 8, 9)}}, "logical_whole_step": {"cx": cz}}
    (folder / f"compressed_{enc}_2x{Lx}.json").write_text(json.dumps(
        {"encoding": enc, "variant": "compressed", "steps": [step]}))


def gate_table(enc_clone, rows):
    folder = enc_clone / "results" / "crosscheck"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "gate-table.json").write_text(json.dumps({"rows": rows}))


def prow(name, model, head, hq, gen, gq, status="final"):
    return {"encoding": name, "model": model, "status": status, "headline": {"cx": head, "qubits": hq},
            "general": {"cx": gen, "qubits": gq}}


class TestCounts(unittest.TestCase):
    def setUp(self):
        tmp = tmpdir(self)
        self.skqd, self.enc = tmp / "skqd", tmp / "enc"
        self.skqd.mkdir()
        self.enc.mkdir()
        fam = self.skqd / "2x2_compression_using_ai_v1" / "data" / "families"
        family(fam / "a.json.gz", "2x2_classA_v1", "A", "2x2", [10, 12, 11])
        family(fam / "b.json.gz", "2x2_classA_v2", "A", "2x2", [9, 20])
        family(fam / "c.json.gz", "2x2_classB", "B", "2x2", [3, 4])
        counts(self.skqd, 2, "spinnet", 300, 19)
        counts(self.skqd, 2, "lsh", 350, 17)
        gate_table(self.enc, [prow("spinnet", KS, 31, 17, 54, 15), prow("lsh", KS, 31, 24, 94, 19),
                              prow("rishon", "SU(2) quantum link model", 5, 3, 7, 4),
                              prow("draft", KS, 1, 1, 1, 1, status="draft")])
        self.clones = {"su2qc-skqd": str(self.skqd), "su2qc-encoding": str(self.enc)}
        self.table = K.best_known(str(ROOT), clones=self.clones)

    def rows(self, kind, case=None):
        return [r for r in self.table["rows"] if r["kind"] == kind and (case is None or r["case"] == case)]

    def test_family_rows_are_recounted_not_copied(self):
        by = {r["name"]: r for r in self.rows("family")}
        self.assertEqual(by["2x2_classA_v1"]["n_2q"], {"min": 10, "max": 12})
        self.assertEqual(by["2x2_classA_v2"]["n_2q"], {"min": 9, "max": 20})
        self.assertEqual((by["2x2_classB"]["class"], by["2x2_classB"]["case"]), ("B", "ladder-2x2"))
        self.assertTrue(all(r["metadata_agrees"] for r in by.values()))
        self.assertEqual(by["2x2_classA_v1"]["source"]["pointer"], "/circuits")

    def test_metadata_that_disagrees_with_the_gate_list_is_flagged(self):
        fam = self.skqd / "2x2_compression_using_ai_v1" / "data" / "families"
        family(fam / "a.json.gz", "2x2_classA_v1", "A", "2x2", [10, 12, 11], stated=[10, 12, 99])
        row = next(r for r in K.best_known(str(ROOT), clones=self.clones)["rows"] if r["name"] == "2x2_classA_v1")
        self.assertEqual(row["n_2q"]["max"], 12)                        # the recount, not the stated 99
        self.assertFalse(row["metadata_agrees"])

    def test_kinds_are_kept_apart_and_best_is_the_smallest_row(self):
        best = self.table["best"]["ladder-2x2"]
        self.assertEqual((best["kind"], best["name"], best["n_2q"]), ("family", "2x2_classB", 4))
        self.assertEqual({r["kind"] for r in self.table["rows"] if r["case"] == "ladder-2x2"},
                         {"family", "encoding-step"})
        step = next(r for r in self.rows("encoding-step") if r["encoding"] == "spinnet")
        self.assertEqual((step["n_2q"], step["name"].count("/")), ({"min": 300, "max": 300}, 2))

    def test_plaquette_ties_go_to_fewer_qubits_and_other_theories_stay_apart(self):
        best = self.table["best"]["plaquette-jmax0.5"]
        self.assertEqual((best["kind"], best["name"], best["n_2q"], best["qubits"]),
                         ("plaquette-headline", "spinnet", 31, 17))
        other = self.table["best_other_models"]["plaquette-jmax0.5"]
        self.assertEqual(list(other), ["SU(2) quantum link model"])
        self.assertEqual(other["SU(2) quantum link model"]["n_2q"], 5)        # cheaper, but never the best
        self.assertEqual(len(self.rows("plaquette-headline")), 3)             # the draft row is not a row

    def test_request_gaps(self):
        request = {"lattice": "ladder", "Lx": 2}
        fetched = {"family": "2x2_classA_v1", "n_2q": {"min": 10, "max": 12}}
        out = K.for_request(request, fetched, self.table)
        self.assertEqual(out["best_same_kind"]["name"], "2x2_classA_v1")      # class A: 12 beats 20
        self.assertTrue(out["is_best_of_its_kind"])
        self.assertEqual(out["gap_to_best_any_kind"], 12 - 4)
        self.assertEqual(out["gap_to_best_same_kind"], 0)
        out = K.for_request(request, {"family": "2x2_classA_v2", "n_2q": {"min": 9, "max": 20}}, self.table)
        self.assertEqual((out["is_best_of_its_kind"], out["gap_to_best_same_kind"]), (False, 8))
        with self.assertRaises(ValueError):
            K.for_request(request, {"family": "nope", "n_2q": {"min": 1, "max": 1}}, self.table)
        with self.assertRaises(ValueError):
            K.for_request({"lattice": "plaquette", "jmax": 0.5}, fetched, self.table)

    def test_written_files(self):
        out = tmpdir(self)
        json_path, md_path = K.write_outputs(self.table, str(out / "sub"))
        self.assertEqual(json.loads(Path(json_path).read_text())["best"], self.table["best"])
        text = Path(md_path).read_text()
        self.assertIn("ladder-2x2", text)
        self.assertIn("quantum link", text)
        self.assertEqual(Path(md_path).read_text(), Path(K.write_outputs(self.table, str(out / "sub"))[1]).read_text())

    def test_stage5_handler(self):
        ctx = {"request": {"lattice": "ladder", "Lx": 2}, "project_root": str(ROOT), "clones": self.clones,
               "results": {3: {"family": "2x2_classA_v2", "n_2q": {"min": 9, "max": 20},
                               "encoding": "made-up-codec"}}}
        out = K.stage5(ctx)
        self.assertEqual(out["status"], "DONE")
        self.assertEqual(out["result"]["encoding"], "made-up-codec")        # the encoding of the family that was counted
        self.assertFalse(out["result"]["is_best_of_its_kind"])
        ctx["results"] = {}
        self.assertEqual(K.stage5(ctx)["status"], "FAILED")
        plaq = K.stage5({**ctx, "request": {"lattice": "plaquette", "jmax": 0.5}})
        self.assertEqual(plaq["result"]["best"]["name"], "spinnet")
        self.assertEqual(plaq["result"]["encoding"], "spinnet")
        self.assertEqual(len(plaq["result"]["rows"]), 6)


if __name__ == "__main__":
    unittest.main()
