"""Unit tests of engine/stages/vendor.py (step 3.1) on tiny made-up circuit sets.  The rebuild runs and the real
stored sets are acceptance tests (test_m3_vendor.py)."""
import copy
import hashlib
import json
import unittest
from pathlib import Path
from unittest import mock

from _util import ROOT, tmpdir
from engine import registry
from engine.stages import vendor as V

QASM = "OPENQASM 2.0;\nqreg q[2];\nRZZ(0.1*pi) q[0],q[1];\nrz(0.2*pi) q[0];\nU1q(1.0*pi,0.0*pi) q[1];\nmeasure q[0] -> c[0];\n"


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def make_quantinuum(root, qasm=QASM, counts=None):
    """A clone holding a one-circuit Quantinuum set at 2x2."""
    folder = root / V.QUANTINUUM_DIR / "circuits_2x2"
    js = "{}"
    write(folder / "C1.qasm", qasm)
    write(folder / "C1.json", js)
    counts = counts or {"n_zz": 1, "n_phasedx": 1, "n_rz": 1, "n_meas": 1}
    manifest = {"id": "C1", "files": {"qasm": "C1.qasm", "json": "C1.json"}, "qasm_sha256": sha(QASM),
                "json_sha256": sha(js), "counts": counts, "transpile": {"ops": {"rzz": 1, "rz": 1}}}
    write(folder / "C1.manifest.json", json.dumps(manifest))
    index = {"circuits": ["C1"], "calibration": [], "transpile": {"optimization_level": 3, "seed_transpiler": 7},
             "files": {"C1": {"qasm_sha256": sha(QASM), "json_sha256": sha(js)}},
             "python": "/opt/someone/venv/bin/python"}
    write(folder / "index.json", json.dumps(index))
    return str(root)


def make_ibm(root, tamper=False):
    folder = root / V.IBM_SET
    blob = "not really qpy"
    write(folder / "circuits" / "C1.qpy.gz", blob + ("x" if tamper else ""))
    manifest = {"id": "C1", "qpy": "C1.qpy.gz", "qpy_gz_sha256": sha(blob)}
    write(folder / "circuits" / "C1.json", json.dumps(manifest))
    write(folder / "index.json", json.dumps({"circuits": [{"id": "C1", "kind": "coarse_step", "qpy": "C1.qpy.gz",
                                                          "qpy_gz_sha256": sha(blob)}]}))
    return str(root)


class TestVerifyStored(unittest.TestCase):
    def test_a_good_quantinuum_set_and_no_home_path_in_the_result(self):
        clone = make_quantinuum(tmpdir(self))
        out = V.verify_stored(clone, "quantinuum", 2)
        self.assertEqual((out["n_circuits"], out["n_ok"], out["ok"]), (1, 1, True))
        self.assertEqual(sorted(out["circuits"][0]["files"]), ["C1.json", "C1.qasm"])
        self.assertNotIn("someone", json.dumps(out))

    def test_a_changed_statement_changes_hash_and_count(self):
        clone = tmpdir(self)
        make_quantinuum(clone)
        text = QASM.replace("RZZ(0.1*pi) q[0],q[1];\n", "")
        write(clone / V.QUANTINUUM_DIR / "circuits_2x2" / "C1.qasm", text)
        out = V.verify_stored(str(clone), "quantinuum", 2)
        self.assertFalse(out["ok"])
        problems = " ".join(out["circuits"][0]["problems"])
        self.assertIn("sha256", problems)
        self.assertIn("n_zz", problems)

    def test_a_wrong_count_alone_is_found(self):
        clone = make_quantinuum(tmpdir(self), counts={"n_zz": 2, "n_phasedx": 1, "n_rz": 1, "n_meas": 1})
        out = V.verify_stored(clone, "quantinuum", 2)
        self.assertFalse(out["ok"])
        self.assertTrue(all("n_zz" in p for p in out["circuits"][0]["problems"]))

    def test_ibm_hash_and_a_missing_file(self):
        clone = tmpdir(self)
        self.assertTrue(V.verify_stored(make_ibm(clone), "ibm", 2)["ok"])
        bad = V.verify_stored(make_ibm(clone, tamper=True), "ibm", 2)
        self.assertEqual((bad["ok"], bad["n_ok"]), (False, 0))
        (clone / V.IBM_SET / "circuits" / "C1.qpy.gz").unlink()
        self.assertIn("missing", V.verify_stored(str(clone), "ibm", 2)["circuits"][0]["problems"][0])

    def test_no_set_is_an_error(self):
        clone = make_quantinuum(tmpdir(self))
        for vendor, Lx in (("ionq", 2), ("ibm", 3), ("ibm", 2), ("quantinuum", 3), ("nobody", 2), ("ibm", True),
                           ("quantinuum", "2"), (None, 2)):
            with self.assertRaises(V.VendorError, msg=(vendor, Lx)):
                V.verify_stored(clone, vendor, Lx)

    def test_a_file_name_that_leaves_the_folder_is_a_problem_not_a_read(self):
        clone = tmpdir(self)
        make_quantinuum(clone)
        path = clone / V.QUANTINUUM_DIR / "circuits_2x2" / "C1.manifest.json"
        manifest = json.loads(path.read_text())
        manifest["files"]["qasm"] = "../../../etc/hostname"
        path.write_text(json.dumps(manifest))
        out = V.verify_stored(str(clone), "quantinuum", 2)
        self.assertFalse(out["ok"])
        self.assertIn("no qasm file", out["circuits"][0]["problems"][0])


class TestCompareRule(unittest.TestCase):
    MANIFEST = {"cz": 5, "depth": 9, "n_delays": 2, "ops": {"cz": 5, "delay": 2}, "physical_qubits": [1, 2],
                "logical_to_physical": [2, 1], "measurement_map_clbit_to_physical": {"0": 2, "1": 1},
                "T_s": 4.4e-05, "scheduled_duration_s": 4.6e-05, "transpile": {"ops": {"rzz": 3}}}

    def rebuilt(self):
        return {k: copy.deepcopy(v) for k, v in self.MANIFEST.items() if k != "transpile"}

    def test_equal_and_each_field_found(self):
        self.assertEqual(V.compare_rebuild("ibm", self.rebuilt(), self.MANIFEST), {"equal": True, "differences": []})
        for field, value in (("cz", 6), ("ops", {"cz": 5}), ("physical_qubits", [2, 1]),
                             ("measurement_map_clbit_to_physical", {"0": 1, "1": 2}), ("depth", 9.0),
                             ("n_delays", True), ("T_s", 4.4e-05 * 1.000001)):
            changed = dict(self.rebuilt(), **{field: value})
            out = V.compare_rebuild("ibm", changed, self.MANIFEST)
            self.assertEqual([d["field"] for d in out["differences"]], [field], field)

    def test_the_equal_rule_for_decimals_and_a_non_number(self):
        r = self.rebuilt()
        r["T_s"] = self.MANIFEST["T_s"] * (1 + 1e-10)
        self.assertTrue(V.compare_rebuild("ibm", r, self.MANIFEST)["equal"])
        r["T_s"] = "4.4e-05"
        self.assertFalse(V.compare_rebuild("ibm", r, self.MANIFEST)["equal"])
        r["T_s"] = float("nan")
        self.assertFalse(V.compare_rebuild("ibm", r, self.MANIFEST)["equal"])

    def test_missing_fields_and_quantinuum_ops(self):
        r = self.rebuilt()
        del r["depth"], r["T_s"]
        out = V.compare_rebuild("ibm", r, self.MANIFEST)
        self.assertEqual(sorted(d["field"] for d in out["differences"]), ["T_s", "depth"])
        self.assertTrue(V.compare_rebuild("quantinuum", {"ops": {"rzz": 3}}, self.MANIFEST)["equal"])
        self.assertFalse(V.compare_rebuild("quantinuum", {"ops": {"rzz": 3, "rz": 0}}, self.MANIFEST)["equal"])
        self.assertFalse(V.compare_rebuild("quantinuum", {}, self.MANIFEST)["equal"])
        with self.assertRaises(V.VendorError):
            V.compare_rebuild("ionq", {}, self.MANIFEST)


class TestRequestChecks(unittest.TestCase):
    """Everything rebuild_check refuses before it starts a job (the clone and project are the real ones; nothing runs)."""

    def call(self, vendor="quantinuum", Lx=2, **kw):
        tmp = tmpdir(self)
        envs = registry.load_environments(str(ROOT / "projects" / "environments.json"))
        return V.rebuild_check(vendor, Lx, project_root=str(ROOT), environments=envs, runs_dir=str(tmp / "runs"),
                               ledger_path=str(tmp / "ledger.jsonl"), **kw)

    def test_bad_requests_raise_before_anything_runs(self):
        for kw in ({"vendor": "ionq"}, {"Lx": 7}, {"vendor": "ibm", "Lx": 3}, {"threads": 0}, {"threads": 1.0},
                   {"threads": V.MAX_THREADS + 1}, {"ids": []}, {"ids": ["nope"]},
                   {"ids": ["B0_ref06_k1", "B0_ref06_k1"]}, {"optimization_level": 4}, {"optimization_level": True},
                   {"vendor": "ibm", "optimization_level": 3}, {"ids": ["CAL_zeros"]}):
            with self.assertRaises(V.VendorError, msg=kw):
                self.call(**kw)

    def test_a_clone_that_is_not_the_scratch_source_is_refused(self):
        with self.assertRaises(V.VendorError):
            self.call(clones={"su2qc-skqd": str(tmpdir(self))})

    def test_the_registered_tasks_follow_the_command_rule_and_hide_nothing(self):
        envs = registry.load_environments(str(ROOT / "projects" / "environments.json"))
        tasks = registry.load_registry(str(ROOT / "projects" / "su2qc-skqd" / "registry"), envs)
        for name in V.TASKS.values():
            task = tasks[name]
            self.assertEqual((task["stage"], task["check"]["type"], task["cost"]["kind"]), (8, "verifier", "none"))
            self.assertLessEqual(task["cost"]["cpu_seconds"], 120)
            self.assertNotIn("PYTHONPATH", task.get("env", {}))
            self.assertNotIn("submit", " ".join(task["command"]))
            inputs = [*task["inputs"], *task.get("project_inputs", [])]
            self.assertFalse([p for p in inputs if "account" in p], inputs)
            self.assertFalse([p for p in inputs if p.rstrip("/").endswith("H0_2x2_prep")], "a whole folder with account files")


class TestOutputProblem(unittest.TestCase):
    REQUEST = {"vendor": "quantinuum", "Lx": 2, "ids": ["A", "B"], "optimization_level": 3, "seed_transpiler": 7,
               "threads": 2}

    def produced(self):
        return {"vendor": "quantinuum", "circuits": {"A": {}, "B": {}},
                "settings": {"vendor": "quantinuum", "optimization_level": 3, "seed_transpiler": 7, "threads": 2,
                             "rayon_num_threads": "2"}}

    def test_the_right_answer_has_no_problem_and_each_wrong_one_has(self):
        self.assertEqual(V._output_problem(self.produced(), self.REQUEST), "")
        for change in (lambda p: p["circuits"].pop("B"), lambda p: p["circuits"].update(C={}),
                       lambda p: p["settings"].update(rayon_num_threads="1"),
                       lambda p: p["settings"].update(optimization_level=2), lambda p: p.update(vendor="ibm"),
                       lambda p: p.pop("circuits")):
            produced = self.produced()
            change(produced)
            self.assertNotEqual(V._output_problem(produced, self.REQUEST), "")
        self.assertNotEqual(V._output_problem([], self.REQUEST), "")


if __name__ == "__main__":
    unittest.main()


class TestSelectIds(unittest.TestCase):
    def test_rules_on_made_up_names(self):
        self.assertEqual(V.select_ids(["a", "b", "c", "d"], "first_last"), ["a", "d"])
        self.assertEqual(V.select_ids(["d", "c", "b", "a"], "first_last"), ["d", "a"])
        self.assertEqual(V.select_ids(["a", "b"], "first_last"), ["a", "b"])
        self.assertEqual(V.select_ids(["a"], "first_last"), ["a"])
        self.assertEqual(V.select_ids(["b", "c", "a"], "all"), ["b", "c", "a"])
        self.assertEqual(V.select_ids(("b", "a"), "all"), ["b", "a"])

    def test_the_input_is_not_changed(self):
        names = ["c", "a", "b"]
        V.select_ids(names, "first_last")
        self.assertEqual(names, ["c", "a", "b"])

    def test_empty_lists_and_other_rules_are_errors(self):
        for ids, rule in (([], "first_last"), ([], "all"), (["a", "b"], "last"), (["a", "b"], None), (["a"], "")):
            with self.assertRaises(V.VendorError, msg=repr((ids, rule))):
                V.select_ids(ids, rule)

    def test_the_default_rule_is_the_first_of_the_rules(self):
        self.assertEqual((V.DEFAULT_RULE, V.RULES), ("first_last", ("first_last", "all")))


class TestStage8Selection(unittest.TestCase):
    """handler_stage8 on the stored Quantinuum set with the compiler run replaced by a fake: what is asked for and what
    the result and the reason say."""

    def run8(self, checks, status="EQUAL"):
        tmp = tmpdir(self)
        seen = {}

        def fake(vendor, Lx, **kw):
            seen.update(kw)
            ids = kw["ids"]
            return {"task": "t", "status": status, "ids": ids, "n_compared": len(ids), "n_equal": len(ids),
                    "differences": [], "ledger_seq": 1, "refused_by": None, "reason": ""}

        context = {"request": {"vendor": "quantinuum", "Lx": 2}, "project_root": str(ROOT), "run_dir": str(tmp),
                   "ledger_path": str(tmp / "l.jsonl"), "environments": None, "resources": None, "wait_seconds": 0,
                   "harness": "none", "model": "none", "request_sha256": "0" * 64, "clones": None}
        if checks is not None:
            context["checks"] = checks
        with mock.patch.object(V, "rebuild_check", fake):
            return V.handler_stage8(context), seen

    def index(self):
        folder = ROOT / "work" / "su2qc-skqd" / "data" / "quantinuum" / "circuits_2x2"
        return list(json.loads((folder / "index.json").read_text())["circuits"])

    def test_default_and_all(self):
        steps = self.index()
        for checks, rule, ids in (({"rebuild": "first_last", "sim_shots": 20}, "first_last", [steps[0], steps[-1]]),
                                  ({"rebuild": "all", "sim_shots": 20}, "all", steps), (None, "first_last",
                                                                                         [steps[0], steps[-1]])):
            out, seen = self.run8(checks)
            self.assertEqual(out["status"], "DONE", out["why"])
            self.assertEqual(seen["ids"], ids)
            self.assertEqual(out["result"]["selection"],
                             {"rule": rule, "n_selected": len(ids), "n_available": len(steps)})
            self.assertIn(rule, out["why"])
            self.assertIn(f"{len(ids)} of {len(steps)} step circuits", out["why"])

    def test_the_reason_of_a_failure_names_the_rule(self):
        out, _ = self.run8({"rebuild": "first_last", "sim_shots": 20}, status="DIFFERENT")
        self.assertEqual(out["status"], "FAILED")
        self.assertIn("first_last", out["why"])

    def test_a_rule_that_does_not_exist_stops_the_stage(self):
        out, seen = self.run8({"rebuild": "some", "sim_shots": 20})
        self.assertEqual(out["status"], "STOPPED")
        self.assertNotIn("ids", seen)
