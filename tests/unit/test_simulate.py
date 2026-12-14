"""Unit tests of engine/stages/simulate.py (step 3.3): the rules that need no Aer run.  The runs are acceptance tests
(test_m3_sim.py)."""
import json
import unittest
from unittest import mock

from _util import ROOT, tmpdir
from engine import registry
from engine.stages import simulate as S
from engine.stages import survey

CLONE = ROOT / "work" / "su2qc-skqd"


def good(seed=11, shots=4):
    half = shots // 2
    return {"seed": seed, "shots": shots, "device": "CPU", "threads": 1,
            "calls": [{"seed_simulator": seed, "shots": shots, "counts": {"00": shots - 1, "01": 1}},
                      {"seed_simulator": seed, "shots": half, "counts": {"00": half}},
                      {"seed_simulator": seed + half, "shots": half, "counts": {"00": half - 1, "01": 1}}]}


class TestIdentity(unittest.TestCase):
    def test_distance_is_the_sum_of_absolute_differences(self):
        whole = {"a": 3, "b": 2, "c": 1}
        self.assertEqual(S.split_identity(whole, [{"a": 1, "b": 2}, {"a": 2, "c": 1}]), {"holds": True, "distance": 0})
        self.assertEqual(S.split_identity(whole, [{"a": 1, "b": 2}, {"a": 2, "d": 1}]), {"holds": False, "distance": 2})
        self.assertEqual(S.split_identity({}, [{}, {}]), {"holds": True, "distance": 0})
        self.assertEqual(S.split_identity({"a": 1}, [{"a": 1}, {"a": 1}]), {"holds": False, "distance": 1})


class TestChecks(unittest.TestCase):
    def test_bad_shots_and_seeds_raise(self):
        for shots in (0, 1, 3, -2, 2.0, "4", True, None, S.MAX_SHOTS + 2):
            with self.assertRaises(ValueError, msg=repr(shots)):
                S._check_shots(shots)
        for shots in (2, 4, S.MAX_SHOTS):
            S._check_shots(shots)
        for seed in (-1, 1.0, True, "11", S.MAX_SEED + 1):
            with self.assertRaises(ValueError, msg=repr(seed)):
                S._check_seed(seed)

    def test_the_output_check_accepts_the_right_file_and_names_each_wrong_one(self):
        self.assertEqual(S._output_problem(good(), 11, 4), "")
        for change in (lambda d: d["calls"].pop(), lambda d: d["calls"][1].update(seed_simulator=12),
                       lambda d: d["calls"][2].update(shots=1), lambda d: d["calls"][0]["counts"].update({"00": 9}),
                       lambda d: d["calls"][0]["counts"].update({"00": 2.5}), lambda d: d.update(threads=2),
                       lambda d: d.update(device="GPU"), lambda d: d.update(seed=12), lambda d: d.pop("calls")):
            produced = good()
            change(produced)
            self.assertNotEqual(S._output_problem(produced, 11, 4), "")
        self.assertNotEqual(S._output_problem([], 11, 4), "")

    def test_a_clone_that_is_not_the_scratch_source_is_refused(self):
        envs = registry.load_environments(str(ROOT / "projects" / "environments.json"))
        tmp = tmpdir(self)
        with self.assertRaises(ValueError):
            S.sample_check(shots=4, project_root=str(ROOT), environments=envs, runs_dir=str(tmp / "r"),
                           ledger_path=str(tmp / "l.jsonl"), clones={"su2qc-skqd": str(tmp)})

    def test_the_stored_seed_base_and_a_disagreement(self):
        self.assertEqual(S.stored_seed_base(str(CLONE)), 11)
        clone = tmpdir(self)
        folder = clone / S.SAMPLE_DIR
        folder.mkdir(parents=True)
        (folder / "aer_echo_chunk0_seed11_10shots.json").write_text(json.dumps({"seed_base": 11}))
        (folder / "aer_echo_chunk1_seed12_10shots.json").write_text(json.dumps({"seed_base": 12}))
        with self.assertRaises(ValueError):
            S.stored_seed_base(str(clone))
        with self.assertRaises(ValueError):
            S.stored_seed_base(str(tmpdir(self)))

    def test_the_registered_task_matches_the_module(self):
        envs = registry.load_environments(str(ROOT / "projects" / "environments.json"))
        task = registry.load_registry(str(ROOT / "projects" / "su2qc-skqd" / "registry"), envs)[S.TASK]
        self.assertEqual((task["stage"], task["check"]["type"], task["cost"]["kind"]), (10, "verifier", "none"))
        self.assertEqual(task["parameters"]["shots"]["max"], S.MAX_SHOTS)
        self.assertEqual(task["parameters"]["seed"]["max"], S.MAX_SEED)
        self.assertLessEqual(task["cost"]["cpu_seconds"], 120)
        self.assertLessEqual(task["cost"]["mem_bytes"], 1 << 30)
        self.assertEqual(task["env"]["OMP_NUM_THREADS"], "1")
        self.assertNotIn("PYTHONPATH", task["env"])
        self.assertEqual(sorted(task["parameters"]), ["seed", "shots"])


class TestHandlerStops(unittest.TestCase):
    def context(self, vendor, Lx=2, results=None):
        return {"request": {"vendor": vendor, "Lx": Lx}, "results": results or {}, "project_root": str(ROOT)}

    def test_other_vendors_and_sizes_are_not_built_and_stage_9_is_needed(self):
        for vendor, Lx in (("quantinuum", 2), ("ionq", 2), ("ibm", 3)):
            out = S.handler_stage10(self.context(vendor, Lx, {9: {"path": "x", "sha256": "y"}}))
            self.assertEqual(out["status"], "STOPPED", vendor)
            self.assertTrue(out["why"].startswith("not built for this case"), out["why"])
        out = S.handler_stage10(self.context("ibm"))
        self.assertEqual(out["status"], "STOPPED")
        self.assertIn("needs stage 9", out["why"])
        self.assertEqual(S.handler_stage10(self.context(None))["status"], "FAILED")


class TestPipelineShots(unittest.TestCase):
    def run10(self, checks):
        tmp = tmpdir(self)
        seen = {}

        def fake_sample(**kw):
            seen.update(kw)
            return {"task": "t", "status": "EQUAL", "shots": kw["shots"], "seed": 11, "ledger_seq": 1,
                    "refused_by": None, "reason": "", "identity": {"holds": True, "distance": 0}}

        context = {"request": {"vendor": "ibm", "Lx": 2}, "results": {9: {"path": "x", "sha256": "y"}},
                   "project_root": str(ROOT), "run_dir": str(tmp), "ledger_path": str(tmp / "l.jsonl"),
                   "environments": None, "resources": None, "wait_seconds": 0, "harness": "none", "model": "none",
                   "request_sha256": "0" * 64, "clones": None, "coverage": None}
        if checks is not None:
            context["checks"] = checks
        with mock.patch.object(S, "sample_check", fake_sample), \
                mock.patch("engine.stages.jobs._run_tasks", lambda c, n: ("DONE", "", [])):
            return S.handler_stage10(context), seen

    def test_the_call_size_is_the_option_of_the_run(self):
        self.assertEqual(S.PIPELINE_SHOTS, 20)
        self.assertFalse(hasattr(S, "DEFAULT_SHOTS"))
        for checks, shots in (({"rebuild": "first_last", "sim_shots": 60}, 60), (None, S.PIPELINE_SHOTS),
                              ({"rebuild": "all", "sim_shots": S.PIPELINE_SHOTS}, S.PIPELINE_SHOTS)):
            out, seen = self.run10(checks)
            self.assertEqual(out["status"], "DONE", out["why"])
            self.assertEqual(seen["shots"], shots)
            self.assertEqual(out["result"]["sample"]["shots"], shots)


class TestStageTasksFile(unittest.TestCase):
    """Stage 10 takes its tasks from stage_tasks.json (the reader accepts the stages 6, 7, 10 and 12 only)."""

    def write(self, stages):
        root = tmpdir(self)
        path = root / survey.STAGE_TASKS_FILE
        path.parent.mkdir(parents=True)
        entry = {"ladder-2x2": {"tasks": ["a"], "why": "w"}}
        path.write_text(json.dumps({"stages": {k: entry for k in stages}, "long": entry}))
        return str(root)

    def test_the_allowed_stage_keys(self):
        request = {"lattice": "ladder", "Lx": 2, "static_sites": []}
        root = self.write(["6", "7", "10", "12"])
        self.assertEqual(survey.tasks_at(root, request, 10), ["a"])
        self.assertEqual(survey.stage_task_names(root, request, 13), ["a"])      # stage 0 plans stages 6 and 7 only
        for bad in ("8", "9", "11", "13", "ten", "10.0", "010", " 10"):
            with self.assertRaises(ValueError, msg=bad):
                survey.read_stage_tasks(self.write(["6", bad]))

    def test_the_real_file_lists_the_replayed_gate_of_stage_10(self):
        request = {"lattice": "ladder", "Lx": 2, "static_sites": []}
        self.assertEqual(survey.tasks_at(str(ROOT), request, 10), ["skqd.gate.H0_model"])
        self.assertEqual(survey.tasks_at(str(ROOT), dict(request, Lx=3), 10), [])


if __name__ == "__main__":
    unittest.main()
