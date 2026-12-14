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
        produced["terms"]["hop0"]["max_abs_diff"] = None             # different supports or code words: a verdict, FAIL
        terms, n_pass, problem = LC._verdict(3, mapping, produced)
        self.assertEqual((terms["hop0"]["pass"], n_pass, problem), (False, len(terms) - 1, ""))
        produced["terms"]["hop0"]["max_abs_diff"] = 3                  # an integer is a number
        self.assertFalse(LC._verdict(3, mapping, produced)[0]["hop0"]["pass"])
        produced["terms"]["hop0"]["max_abs_diff"] = 0                  # and zero is the best possible result
        self.assertTrue(LC._verdict(3, mapping, produced)[0]["hop0"]["pass"])

    def test_a_difference_must_be_a_finite_number_of_at_least_zero(self):
        """N1: a maximum of absolute values is never negative; anything else is a malformed result, not a pass."""
        mapping, _ = self.produced()
        for value in (-1.0, -1e-30, -1, float("nan"), float("inf"), -float("inf"), "0", "0.0", True, False, [], {}, 10 ** 400):
            _, produced = self.produced()
            produced["terms"]["hop0"]["max_abs_diff"] = value
            terms, n_pass, problem = LC._verdict(3, mapping, produced)
            if value == 10 ** 400:                                   # a huge integer is a finite number: it fails the bar
                self.assertEqual((problem, n_pass), ("", len(terms) - 1))
                continue
            self.assertIn("hop0", problem, repr(value))
            self.assertIn("max_abs_diff", problem)
            self.assertEqual((terms, n_pass), ({}, 0))
        _, produced = self.produced()
        del produced["terms"]["hop0"]["max_abs_diff"]
        self.assertIn("max_abs_diff", LC._verdict(3, mapping, produced)[2])

    def test_a_malformed_entry_is_a_problem_not_an_exception(self):
        """N2: the shape of every term entry is checked; no AttributeError or KeyError reaches the caller."""
        mapping, _ = self.produced()
        changes = {
            "text": lambda t: "hop0 is fine",
            "null": lambda t: None,
            "list": lambda t: [t],
            "number": lambda t: 0.0,
            "no support": lambda t: {k: v for k, v in t.items() if k != "support"},
            "support text": lambda t: {**t, "support": "01"},
            "support null": lambda t: {**t, "support": None},
            "support empty": lambda t: {**t, "support": []},
            "support floats": lambda t: {**t, "support": [0.5]},
            "support bool": lambda t: {**t, "support": [True]},
            "support negative": lambda t: {**t, "support": [-1]},
            "no n_local_states": lambda t: {k: v for k, v in t.items() if k != "n_local_states"},
            "n_local_states zero": lambda t: {**t, "n_local_states": 0},
            "n_local_states text": lambda t: {**t, "n_local_states": "2"},
            "n_local_states float": lambda t: {**t, "n_local_states": 2.0},
            "no source": lambda t: {k: v for k, v in t.items() if k != "source"},
            "source text": lambda t: {**t, "source": "x"},
            "source null": lambda t: {**t, "source": None},
            "relation number": lambda t: {**t, "relation": 1},
        }
        for label, change in changes.items():
            _, produced = self.produced()
            produced["terms"]["hop1"] = change(produced["terms"]["hop1"])
            terms, n_pass, problem = LC._verdict(3, mapping, produced)
            self.assertIn("hop1", problem, label)
            self.assertEqual((terms, n_pass), ({}, 0), label)
        _, produced = self.produced()
        produced["terms"]["hop1"]["relation"] = None                  # null is what the script writes for "differs"
        self.assertEqual(LC._verdict(3, mapping, produced)[2], "")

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


class TestMalformedScriptResultEndsFailed(unittest.TestCase):
    """N1 and N2 end to end: the run itself is replaced by a stand-in that leaves a given result file; the verdict,
    the ledger record and the run folder are the real ones."""

    def local_check(self, text, ledger_name="runs.jsonl"):
        from unittest import mock
        root = tmpdir(self)
        run_dir = root / "run"
        run_dir.mkdir()
        (run_dir / LC.OUTPUT).write_text(text)
        scratch = {"refused_by": None, "reason": "", "run": {"status": "DONE", "returncode": 0}, "run_dir": str(run_dir),
                   "before": {}}
        envs = registry.load_environments(str(ROOT / "projects" / "environments.json"))
        with mock.patch.object(LC.replay, "run_task_in_scratch", return_value=scratch) as call:
            out = LC.local_term_check(3, project_root=str(ROOT), environments=envs, runs_dir=str(root / "runs"),
                                      ledger_path=str(root / ledger_name))
        self.assertEqual(call.call_count, 1)
        lines = (root / ledger_name).read_text().splitlines()
        return out, [json.loads(line) for line in lines], run_dir

    @staticmethod
    def script_g2():
        task = {"name": "t", "project_inputs": ["projects/su2qc-skqd/scripts/local_term_check.py"]}
        return LC.script_constant(str(ROOT), task, "G2")

    def result(self, change):
        mapping = ladder.term_map(3)
        terms = {name: {"support": [0], "n_local_states": 2, "relation": "identical", "max_abs_diff": 0.0,
                        "source": {"lattice": t["source_lattice"], "term": t["source_term"], "sign": t["sign"],
                                   "source_support": [0]}} for name, t in mapping["terms"].items()}
        produced = {"Lx": 3, "n_qubits": ladder.geometry(3)["n_qubits"], "g2": self.script_g2(), "terms": terms}
        change(produced)
        return json.dumps(produced)

    def test_a_good_result_passes_and_is_recorded(self):
        out, records, _ = self.local_check(self.result(lambda p: None))
        self.assertEqual((out["status"], out["n_pass"], len(records)), ("PASS", 9, 1))
        self.assertEqual(records[0]["record"]["status"], "PASS")

    def test_the_ledger_coupling_must_be_the_one_the_script_wrote(self):
        """Plan 003 ruling A2-a: ``script_constants["G2"]`` is read from the script text; the result file's own ``g2``
        must be that number, or the check ends FAILED (with its ledger record and run folder)."""
        g2 = self.script_g2()
        out, records, _ = self.local_check(self.result(lambda p: None))
        self.assertEqual((out["status"], records[0]["record"]["script_constants"]), ("PASS", {"G2": g2}))
        for label, change in (("another value", lambda p: p.update(g2=g2 + 1.0)),
                              ("tiny difference", lambda p: p.update(g2=g2 * (1 + 1e-12))),
                              ("text", lambda p: p.update(g2=str(g2))), ("boolean", lambda p: p.update(g2=True)),
                              ("null", lambda p: p.update(g2=None)), ("missing", lambda p: p.pop("g2"))):
            out, records, run_dir = self.local_check(self.result(change))
            self.assertEqual((out["status"], out["n_pass"], out["terms"]), ("FAILED", 0, {}), label)
            self.assertIn("coupling", out["reason"], label)
            self.assertEqual([r["record"]["status"] for r in records], ["FAILED"], label)
            self.assertTrue(run_dir.is_dir(), label)

    def test_coupling_problem_is_empty_only_for_the_same_number(self):
        self.assertEqual(LC.coupling_problem(4.0, {"g2": 4.0}), "")
        self.assertEqual(LC.coupling_problem(4.0, {"g2": 4}), "")            # a whole number written as 4 is 4.0
        for produced in ({"g2": 4.5}, {"g2": "4.0"}, {"g2": None}, {"g2": True}, {}, [], None):
            self.assertTrue(LC.coupling_problem(4.0, produced), produced)

    def test_malformed_results_end_failed_with_a_ledger_record_and_keep_the_folder(self):
        def negative(p):
            p["terms"]["hop0"]["max_abs_diff"] = -1.0

        def text_entry(p):
            p["terms"]["hop2"] = "oops"

        def null_entry(p):
            p["terms"]["hop2"] = None

        def no_support(p):
            del p["terms"]["hop2"]["support"]

        for label, text in (("negative", self.result(negative)), ("text entry", self.result(text_entry)),
                            ("null entry", self.result(null_entry)), ("no support", self.result(no_support)),
                            ("nan", self.result(lambda p: p["terms"]["hop0"].update(max_abs_diff=float("nan")))),
                            ("not json", "{"), ("deep", "[" * 100000), ("a list", "[]")):
            out, records, run_dir = self.local_check(text)
            self.assertEqual(out["status"], "FAILED", label)
            self.assertEqual(out["n_pass"], 0, label)
            self.assertEqual(out["terms"], {}, label)
            self.assertEqual([r["record"]["status"] for r in records], ["FAILED"], label)
            self.assertEqual(out["ledger_seq"], records[0]["seq"], label)
            self.assertTrue(out["reason"], label)
            self.assertTrue(run_dir.is_dir(), label)                 # the evidence stays, as for any other bad result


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
