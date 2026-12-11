"""Unit tests of engine/localcheck.py (step 2.8): the checks that need no physics run.  The runs themselves (2x5,
2x6, wrong maps, 2x7, the limit) are acceptance tests (test_m2_localcheck.py)."""
import copy
import json
import os
import subprocess
import unittest
from pathlib import Path

from _util import ROOT, tmpdir
from engine import ladder
from engine import localcheck as LC
from engine import registry

CODING = os.path.expanduser(json.loads((ROOT / "projects" / "environments.json").read_text())
                            ["environments"]["coding"]["python"])
SCRIPT = ROOT / "projects" / "su2qc-skqd" / "scripts" / "local_term_check.py"


class TestMapChecks(unittest.TestCase):
    def test_default_map_is_the_rule_and_a_good_caller_map_is_normalised(self):
        mapping, source = LC._checked_map(5, None)
        self.assertEqual((source, mapping), ("rule", ladder.term_map(5)))
        shuffled = copy.deepcopy(ladder.term_map(5))
        shuffled["terms"] = dict(reversed(list(shuffled["terms"].items())))
        mapping, source = LC._checked_map(5, shuffled)
        self.assertEqual((source, list(mapping["terms"])), ("caller", ladder.geometry(5)["terms"]))

    def test_malformed_maps_are_refused(self):
        good = ladder.term_map(5)

        def bad(change):
            term_map = copy.deepcopy(good)
            change(term_map)
            with self.assertRaises(ValueError):
                LC._checked_map(5, term_map)

        bad(lambda m: m["terms"].pop("hop3"))
        bad(lambda m: m["terms"].update(extra=dict(source_lattice="2x4", source_term="hop0", sign=1)))
        bad(lambda m: m.update(Lx=6))
        bad(lambda m: m["terms"]["hop3"].update(sign=2))
        bad(lambda m: m["terms"]["hop3"].update(sign=True))
        bad(lambda m: m["terms"]["hop3"].update(source_lattice="2x5"))
        bad(lambda m: m["terms"]["hop3"].update(source_term="hop99"))
        bad(lambda m: m["terms"]["hop3"].update(source_term="plaq9"))
        bad(lambda m: m["terms"]["hop3"].pop("sign"))
        bad(lambda m: m["terms"]["hop3"].update(note="x"))
        with self.assertRaises(ValueError):
            LC._checked_map(5, [])

    def test_bad_lengths(self):
        for bad in (2, 1, 0, -4, 5.0, "5", True, None):
            with self.assertRaises(ValueError, msg=repr(bad)):
                LC.local_term_check(bad, project_root=str(ROOT), environments={}, runs_dir="x", ledger_path="y")


class TestVerdict(unittest.TestCase):
    def produced(self, Lx=3, diff=0.0):
        mapping = ladder.term_map(Lx)
        terms = {name: {"support": [0], "n_local_states": 2, "relation": "identical", "max_abs_diff": diff,
                        "source": {"lattice": t["source_lattice"], "term": t["source_term"], "sign": t["sign"],
                                   "source_support": [0]}} for name, t in mapping["terms"].items()}
        return mapping, {"Lx": Lx, "n_qubits": ladder.geometry(Lx)["n_qubits"], "terms": terms}

    def test_tolerance_decides_and_none_never_passes(self):
        mapping, produced = self.produced()
        terms, n_pass, problem = LC._verdict(3, mapping, produced)
        self.assertEqual((n_pass, problem, len(terms)), (len(terms), "", 9))
        produced["terms"]["hop0"]["max_abs_diff"] = LC.TOLERANCE                 # the bar itself passes
        self.assertTrue(LC._verdict(3, mapping, produced)[0]["hop0"]["pass"])
        produced["terms"]["hop0"]["max_abs_diff"] = LC.TOLERANCE * 1.01
        self.assertFalse(LC._verdict(3, mapping, produced)[0]["hop0"]["pass"])
        for value in (None, float("nan"), "0", True):
            produced["terms"]["hop0"]["max_abs_diff"] = value
            terms, n_pass, _ = LC._verdict(3, mapping, produced)
            self.assertFalse(terms["hop0"]["pass"], value)
            self.assertEqual(n_pass, len(terms) - 1)

    def test_a_result_that_is_not_the_requested_check_is_a_problem_not_a_verdict(self):
        mapping, produced = self.produced()
        for change in (lambda p: p.update(Lx=4), lambda p: p.update(n_qubits=1), lambda p: p["terms"].pop("hop0"),
                       lambda p: p["terms"]["hop1"]["source"].update(term="hop9"),
                       lambda p: p["terms"]["hop1"]["source"].update(sign=-1),
                       lambda p: p.update(terms=dict(reversed(list(p["terms"].items()))))):
            _, p = self.produced()
            change(p)
            self.assertNotEqual(LC._verdict(3, mapping, p)[2], "")
        self.assertNotEqual(LC._verdict(3, mapping, [])[2], "")


class TestNotAvailable(unittest.TestCase):
    def test_beyond_the_geometry_code_nothing_runs_and_nothing_is_recorded(self):
        tmp = tmpdir(self)
        out = LC.local_term_check(LC.MAX_LX + 1, project_root=str(ROOT), environments={}, runs_dir=str(tmp / "runs"),
                                  ledger_path=str(tmp / "ledger.jsonl"))
        self.assertEqual((out["status"], out["run"], out["terms"]), ("NOT_AVAILABLE", None, {}))
        self.assertIn("62", out["reason"])
        self.assertIn("not verified by a full check", out["verified"])
        self.assertEqual(os.listdir(tmp), [])

    def test_max_lx_is_the_last_length_that_fits_62_qubits(self):
        self.assertLessEqual(ladder.geometry(LC.MAX_LX)["n_qubits"], 62)
        self.assertGreater(ladder.geometry(LC.MAX_LX + 1)["n_qubits"], 62)


class TestRegisteredTask(unittest.TestCase):
    def test_task_matches_the_module(self):
        envs = registry.load_environments(str(ROOT / "projects" / "environments.json"))
        task = LC._load_task(str(ROOT), envs)
        self.assertEqual(task["parameters"]["Lx"]["max"], LC.MAX_LX)
        self.assertEqual(task["parameters"]["Lx"]["min"], LC.MIN_LX)
        self.assertEqual(task["outputs"][0]["path"], LC.OUTPUT)
        self.assertEqual(task["project_inputs"], ["projects/su2qc-skqd/scripts/local_term_check.py"])
        self.assertEqual(registry.bind_command(task, {"Lx": 6})[-2:], ["--lx", "6"])


class TestScriptComparison(unittest.TestCase):
    """The comparison function of the script, on small arrays, in the physics environment."""

    def run_py(self, code):
        out = subprocess.run([CODING, "-I", "-B", "-c", code], capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def test_identical_negative_and_different(self):
        code = (f"import importlib.util, json, numpy as np\n"
                f"spec = importlib.util.spec_from_file_location('ltc', {str(SCRIPT)!r})\n"
                f"m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)\n"
                f"from types import SimpleNamespace as S\n"
                f"h = np.array([[0, .5], [.5, 0.]])\n"
                f"mk = lambda h, st=(0, 1), sup=(0, 1): S(h=h, states=np.array(st), support=list(sup))\n"
                f"out = [m.compare(np, mk(h), mk(h), 1), m.compare(np, mk(h), mk(-h), 1), m.compare(np, mk(h), mk(-h), -1),\n"
                f"       m.compare(np, mk(h), mk(h * 0.9), 1), m.compare(np, mk(h), mk(h, st=(0, 2)), 1),\n"
                f"       m.compare(np, mk(h), mk(h, sup=(0, 1, 2)), 1)]\n"
                f"print(json.dumps(out))\n")
        got = self.run_py(code)
        self.assertEqual(got[0], ["identical", 0.0])
        self.assertEqual(got[1][0], "negative")
        self.assertAlmostEqual(got[1][1], 1.0)                  # sign +1 against the opposite matrix: 2 |h|
        self.assertEqual(got[2], ["negative", 0.0])             # the right sign repairs it
        self.assertEqual(got[3][0], None)
        self.assertAlmostEqual(got[3][1], 0.05)
        self.assertEqual(got[4], [None, None])                  # other local code words: no number
        self.assertEqual(got[5], [None, None])                  # other support size


class TestStage3OfAConstructedLadder(unittest.TestCase):
    """The stage-3 branch for a constructed ladder, with a stand-in for the check."""

    def run_stage(self, Lx, check):
        from unittest import mock
        from engine.stages import families
        context = {"request": {"Lx": Lx}, "coverage": {"constructed": {"rule": "term-map-v1"}},
                   "project_root": str(ROOT), "environments": {}, "runs_dir": "r", "ledger_path": "l",
                   "resources": None, "wait_seconds": 0, "harness": "none", "model": "none"}
        with mock.patch.object(LC, "local_term_check", return_value=check) as call:
            out = families.handler_stage3(context)
        return out, call

    def test_statuses_map_to_the_stage_status(self):
        base = {"n_terms": 25, "refused_by": None, "reason": ""}
        out, call = self.run_stage(7, {**base, "status": "PASS"})
        self.assertEqual(out["status"], "DONE")
        self.assertIn("not verified by a full check", out["why"])
        self.assertEqual(out["result"]["constructed"], ladder.term_map(7))
        self.assertEqual(call.call_args.args, (7,))
        out, _ = self.run_stage(9, {**base, "status": "NOT_AVAILABLE", "reason": "62 qubits"})
        self.assertEqual(out["status"], "DONE")
        self.assertEqual(out["result"]["local_check"]["status"], "NOT_AVAILABLE")
        out, _ = self.run_stage(7, {**base, "status": "REFUSED", "refused_by": "cores", "reason": "no idle core"})
        self.assertEqual(out["status"], "WAIT")
        self.assertTrue(out["why"].startswith("MACHINE BUSY"))
        for status in ("FAIL", "FAILED", "KILLED_CPU", "REFUSED"):
            out, _ = self.run_stage(7, {**base, "status": status, "refused_by": "guard" if status == "REFUSED" else None})
            self.assertEqual(out["status"], "FAILED", status)


if __name__ == "__main__":
    unittest.main()
