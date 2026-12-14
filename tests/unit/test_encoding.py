"""Unit tests of engine/stages/encoding.py (step 2.3) on made-up count files and gate tables.

The acceptance tests compare with the real files of the clones; here every case is a handful of tiny files so that
each rule (ranking, ties, extrapolation, other theories, the coverage capability) is shown on its own.
"""
import json
import shutil
import unittest
from pathlib import Path

from _util import ROOT, tmpdir
from engine import coverage as C
from engine.stages import encoding as E

CLONE_ENC = ROOT / "work" / "su2qc-encoding"
CLONE_SKQD = ROOT / "work" / "su2qc-skqd"


def write_counts(clone, tables, variants=("compressed",)):
    """``tables = {Lx: {encoding: (cz median, wires)}}`` as count files of the five-encodings study."""
    folder = Path(clone) / "five_encodings_skqd_v1" / "results" / "counts"
    folder.mkdir(parents=True, exist_ok=True)
    for Lx, table in tables.items():
        for enc, (cz, wires) in table.items():
            for variant in variants:
                step = {"label": "step", "wires": wires, "cz": {"median": cz, "per_seed": {"7": {"cz": cz}}},
                "logical_whole_step": {"cx": cz + 1}}
                doc = {"encoding": enc, "variant": variant, "Lx": Lx, "steps": [step],
                       "provenance": {"parameters": {"g2": 4.0, "m": 0.75}}}
                (folder / f"{variant}_{enc}_2x{Lx}.json").write_text(json.dumps(doc))


def request(Lx, **more):
    return {"lattice": "ladder", "Lx": Lx, "jmax": 0.5, "g2": 4.0, "theory": "kogut-susskind", **more}


class TestLadder(unittest.TestCase):
    def setUp(self):
        self.tmp = tmpdir(self)
        self.skqd = self.tmp / "skqd"
        self.clones = {"su2qc-skqd": str(self.skqd), "su2qc-encoding": str(CLONE_ENC)}

    def rec(self, Lx, **more):
        return E.recommend(request(Lx, **more), project_root=str(ROOT), clones=self.clones)

    def test_fewest_gates_then_fewest_qubits_then_name(self):
        write_counts(self.skqd, {2: {"b": (100, 20), "a": (100, 20), "c": (100, 18), "d": (90, 99), "e": (200, 1)}})
        out = self.rec(2)
        self.assertEqual(out["ranking"], ["d", "c", "a", "b", "e"])
        self.assertEqual((out["recommended"], out["basis"], out["metric"]), ("d", "measured", "cz_median"))
        self.assertEqual(out["measured_sizes"], [2])
        self.assertEqual(out["other_models"], [])

    def test_best_row_of_an_encoding_is_taken_over_variants(self):
        write_counts(self.skqd, {2: {"a": (300, 10)}}, variants=("general",))
        write_counts(self.skqd, {2: {"a": (250, 12), "b": (260, 5)}}, variants=("compressed",))
        out = self.rec(2)
        self.assertEqual(out["per_encoding"]["a"]["variant"], "compressed")
        self.assertEqual(out["recommended"], "a")
        self.assertEqual(len(out["candidates"]), 3)

    def test_extrapolation_needs_one_winner_at_every_size(self):
        write_counts(self.skqd, {2: {"a": (1, 1), "b": (2, 1)}, 3: {"a": (5, 1), "b": (9, 1)}})
        out = self.rec(7)
        self.assertEqual((out["basis"], out["recommended"], out["candidates"]), ("extrapolated", "a", []))
        self.assertEqual(out["measured_sizes"], [2, 3])
        self.assertIn("not measured", out["why"])
        write_counts(self.skqd, {4: {"a": (9, 1), "b": (1, 1)}})
        out = self.rec(7)
        self.assertEqual((out["basis"], out["recommended"]), ("none", None))
        self.assertEqual(self.rec(4)["recommended"], "b")                # a measured size is still answered

    def test_no_table_means_no_recommendation(self):
        self.skqd.mkdir()
        out = self.rec(2)
        self.assertEqual((out["basis"], out["recommended"], out["measured_sizes"]), ("none", None, []))

    def test_other_theory_has_no_counts(self):
        write_counts(self.skqd, {2: {"a": (1, 1)}})
        self.assertIsNone(self.rec(2, theory="fuzzy")["recommended"])

    def test_a_broken_count_file_is_an_error(self):
        write_counts(self.skqd, {2: {"a": (1, 1)}})
        (self.skqd / "five_encodings_skqd_v1" / "results" / "counts" / "compressed_b_2x2.json").write_text("{")
        with self.assertRaises(ValueError):
            self.rec(2)

    def test_the_file_cache_follows_the_file(self):
        write_counts(self.skqd, {2: {"a": (1, 1), "b": (2, 1)}})
        self.assertEqual(self.rec(2)["recommended"], "a")
        write_counts(self.skqd, {2: {"a": (5, 1), "b": (2, 1)}})
        self.assertEqual(self.rec(2)["recommended"], "b")

    def test_stage_handler_reports_done_or_failed(self):
        write_counts(self.skqd, {2: {"a": (1, 1)}})
        ctx = {"request": request(2), "project_root": str(ROOT), "clones": self.clones}
        self.assertEqual(E.stage1(ctx)["status"], "DONE")
        self.assertEqual(E.stage1(ctx)["result"]["recommended"], "a")
        empty = self.tmp / "empty"
        empty.mkdir()
        ctx["clones"] = {**self.clones, "su2qc-skqd": str(empty)}
        self.assertEqual(E.stage1(ctx)["status"], "FAILED")


class TestMedianCheck(unittest.TestCase):
    """Plan 003 P1: ``recommend`` reports the median check, ``stage1`` fails on an inconsistent file."""
    REAL_COUNTS = CLONE_SKQD / "five_encodings_skqd_v1" / "results" / "counts"

    def scratch_clone(self):
        tmp = tmpdir(self)
        skqd = tmp / "skqd"
        folder = skqd / "five_encodings_skqd_v1" / "results" / "counts"
        folder.mkdir(parents=True)
        for path in sorted(self.REAL_COUNTS.glob("*.json")):
            shutil.copy(path, folder / path.name)
        return {"su2qc-skqd": str(skqd), "su2qc-encoding": str(CLONE_ENC)}, folder

    def test_real_files_are_all_consistent(self):
        out = E.recommend(request(2), project_root=str(ROOT))
        check = out["median_check"]
        docs = [json.loads(p.read_text()) for p in self.REAL_COUNTS.glob("*.json")]
        n_steps = sum(len(d["steps"]) for d in docs if "steps" in d and "encoding" in d)
        self.assertEqual((check["n_checked"], check["n_consistent"], check["inconsistent"]),
                         (n_steps, n_steps, []))
        self.assertGreater(n_steps, 0)
        self.assertEqual(E.check_medians(str(ROOT)), check)

    def test_a_changed_per_seed_value_is_listed(self):
        clones, folder = self.scratch_clone()
        target = sorted(folder.glob("compressed_*_2x2.json"))[0]
        doc = json.loads(target.read_text())
        values = doc["steps"][0]["cz"]["per_seed"]
        for seed in values.values():                # every seed changed, so that the median must change
            seed["cz"] += 1000
        target.write_text(json.dumps(doc))
        out = E.recommend(request(2), project_root=str(ROOT), clones=clones)
        check = out["median_check"]
        self.assertEqual(len(check["inconsistent"]), 1)
        self.assertEqual(check["n_consistent"], check["n_checked"] - 1)
        bad = check["inconsistent"][0]
        self.assertTrue(bad["path"].endswith(target.name), bad)
        self.assertEqual(bad["pointer"], "/steps/0/cz/median")
        self.assertIn("disagrees", bad["why"])
        self.assertNotIn("/home/", json.dumps(check))
        result = E.stage1({"request": request(2), "project_root": str(ROOT), "clones": clones})
        self.assertEqual(result["status"], "FAILED")
        self.assertIn(target.name, result["why"])

    def test_clean_scratch_copy_is_done_and_missing_per_seed_is_listed(self):
        clones, folder = self.scratch_clone()
        context = {"request": request(2), "project_root": str(ROOT), "clones": clones}
        self.assertEqual(E.stage1(context)["status"], "DONE")
        target = sorted(folder.glob("compressed_*_2x2.json"))[0]
        doc = json.loads(target.read_text())
        del doc["steps"][0]["cz"]["per_seed"]
        target.write_text(json.dumps(doc))
        check = E.recommend(request(2), project_root=str(ROOT), clones=clones)["median_check"]
        self.assertEqual(len(check["inconsistent"]), 1)
        self.assertIn("per_seed", check["inconsistent"][0]["why"])

    def test_answers_without_a_ladder_table_report_nothing_checked(self):
        empty = {"n_checked": 0, "n_consistent": 0, "inconsistent": []}
        self.assertEqual(E.recommend({"lattice": "plaquette", "jmax": 0.5}, project_root=str(ROOT))["median_check"],
                         empty)


class TestPlaquette(unittest.TestCase):
    def table(self, rows):
        folder = tmpdir(self) / "enc" / "results" / "crosscheck"
        folder.mkdir(parents=True)
        (folder / "gate-table.json").write_text(json.dumps({"rows": rows}))
        return {"su2qc-skqd": str(CLONE_SKQD), "su2qc-encoding": str(folder.parents[1])}

    @staticmethod
    def row(name, model, cx, qubits, status="final", comparable=None):
        return {"encoding": name, "model": model, "status": status, "block": "A", "comparable_with": comparable or [],
                "headline": {"cx": cx, "qubits": qubits, "loop_unit": "step"}}

    def rec(self, clones, **more):
        return E.recommend({"lattice": "plaquette", "jmax": 0.5, "theory": "kogut-susskind", **more},
                           project_root=str(ROOT), clones=clones)

    def test_only_final_rows_of_the_theory_are_ranked(self):
        ks = "Kogut-Susskind, j_max = 1/2"
        clones = self.table([self.row("x", ks, 50, 9), self.row("y", ks, 50, 8), self.row("z", ks, 10, 3, "draft"),
                             self.row("cheap", "quantum link model", 1, 1)])
        out = self.rec(clones)
        self.assertEqual(out["ranking"], ["y", "x"])
        self.assertEqual([o["encoding"] for o in out["other_models"]], ["cheap"])
        self.assertIn("comparable_with: []", out["other_models"][0]["why"])
        self.assertEqual(out["candidates"][0]["source"]["pointer"], "/rows/0/headline/cx")

    def test_no_row_of_the_theory_or_no_table(self):
        clones = self.table([self.row("cheap", "quantum link model", 1, 1)])
        out = self.rec(clones)
        self.assertEqual((out["basis"], out["recommended"]), ("none", None))
        self.assertEqual(len(out["other_models"]), 1)
        self.assertIsNone(self.rec(clones, theory="fuzzy")["recommended"])      # no rows are keyed to that theory
        self.assertIsNone(E.recommend({"lattice": "plaquette", "jmax": 3.0}, project_root=str(ROOT))["recommended"])


class TestCoverageCapability(unittest.TestCase):
    def table(self, tables):
        tmp = tmpdir(self)
        skqd = tmp / "skqd"
        write_counts(skqd, tables)
        clones = {"su2qc-skqd": str(skqd), "su2qc-encoding": str(CLONE_ENC)}
        return C.generate(str(ROOT), clones=clones)

    def stage1(self, table, Lx):
        return C.lookup(table, request(Lx))["stages"]["1"]

    def test_unmeasured_size_is_runnable_and_extrapolated_when_all_sizes_agree(self):
        table = self.table({2: {"a": (1, 1), "b": (2, 1)}, 3: {"a": (1, 1), "b": (2, 1)}})
        self.assertIn("encoding-extrapolation", table["generic"]["capabilities"])
        entry = self.stage1(table, 9)
        self.assertEqual((entry["state"], entry["basis"]), ("runnable", "extrapolated"))

    def test_disagreeing_sizes_leave_the_stage_missing(self):
        table = self.table({2: {"a": (1, 1), "b": (2, 1)}, 3: {"a": (2, 1), "b": (1, 1)}})
        self.assertEqual(table["generic"]["capabilities"], [])
        entry = self.stage1(table, 9)
        self.assertEqual(entry["state"], "missing")
        self.assertNotIn("basis", entry)

    def test_plaquette_encodings_carry_block_and_theory(self):
        table = C.generate(str(ROOT))
        case = next(c for c in table["cases"] if c["lattice"] == "plaquette")
        for e in case["encodings"]:
            self.assertEqual(e["same_theory"], e["model"].startswith("Kogut-Susskind"))
            self.assertIn("block", e)


if __name__ == "__main__":
    unittest.main()
