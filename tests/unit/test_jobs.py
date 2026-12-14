"""Unit tests of engine/stages/jobs.py and the stage_tasks.json reader of engine/stages/survey.py (plan 002 step 2.6)
beyond the locked acceptance tests: job-file text rules, bad input, the order and stopping rule of the stage handlers
(replay is replaced by a recorder, so no gate runs here)."""
import json
import os
import stat
import unittest
from unittest import mock

from _util import ROOT, tmpdir
from engine import registry
from engine.stages import jobs, survey

TASK = {"name": "demo.long", "stage": 7, "repo": "su2qc-skqd", "command": ["{python}", "scripts/gate_E1.py", "--note", "a b"],
        "environment": "coding", "inputs": ["src", "scripts/gate_E1.py"],
        "outputs": [{"path": "validation/E1.json", "compare": "json", "volatile": [], "reference": "validation/E1.json"}],
        "seeds": [], "env": {"OMP_NUM_THREADS": "1", "RAYON_NUM_THREADS": "2"},
        "cost": {"kind": "none", "cpu_seconds": 2135, "mem_bytes": 3 * (1 << 30) + 1, "cores": 2},
        "check": {"type": "equal-to-reference"}}
REQUEST = {"lattice": "ladder", "Lx": 2, "jmax": 0.5, "g2": 4.0, "static_sites": []}


def changed(**fields):
    task = json.loads(json.dumps(TASK))
    for key, value in fields.items():
        task[key] = value
    return task


class TestJobFileRules(unittest.TestCase):
    def test_slurm_time_rounds_minutes_up(self):
        self.assertEqual(jobs.slurm_time(1), "00:01:00")
        self.assertEqual(jobs.slurm_time(60), "00:01:00")
        self.assertEqual(jobs.slurm_time(61), "00:02:00")
        self.assertEqual(jobs.slurm_time(3600), "01:00:00")
        self.assertEqual(jobs.slurm_time(3601), "01:01:00")
        self.assertEqual(jobs.slurm_time(90.5), "00:02:00")
        self.assertEqual(jobs.slurm_time(100 * 3600), "100:00:00")
        for bad in (float("inf"), -1.5):
            with self.assertRaises(ValueError):
                jobs.slurm_time(bad)
        for bad in ([], {}, b"5", 3 + 0j):
            with self.assertRaises(TypeError):
                jobs.slurm_time(bad)

    def test_memory_is_rounded_up_to_whole_mebibytes(self):
        for mem, expected in ((1, 1), (1 << 20, 1), ((1 << 20) + 1, 2), (1 << 30, 1024)):
            text = jobs.job_file(changed(cost={"kind": "none", "cpu_seconds": 5, "mem_bytes": mem, "cores": 1}))
            self.assertIn(f"#SBATCH --mem={expected}M\n", text)

    def test_the_text_keeps_the_interpreter_open_and_quotes_arguments(self):
        text = jobs.job_file(TASK)
        self.assertIn("\n\"$SU2QC_PYTHON\" scripts/gate_E1.py --note 'a b'\n", text)
        self.assertIn("export OPENBLAS_NUM_THREADS=1\n", text)       # the pinned default of the replay
        self.assertIn("export RAYON_NUM_THREADS=2\n", text)           # the task's own value wins
        self.assertEqual(text.count("export OMP_NUM_THREADS"), 1)
        self.assertTrue(text.endswith("\n"))
        for word in ("--account", "--partition", "--qos", "--mail", "sbatch ", "srun "):
            self.assertNotIn(word, text)

    def test_a_task_that_cannot_be_written_is_refused(self):
        bad_tasks = [changed(name="a b"), changed(name="../x"), changed(name=5), changed(command=[]),
                     changed(command=["python", "x.py"]), changed(command=["{python}", 3]),
                     changed(parameters={"n": {"min": 1, "max": 2}}),
                     changed(cost={"kind": "none", "cpu_seconds": 5, "mem_bytes": 1, "cores": 0}),
                     changed(cost={"kind": "none", "cpu_seconds": 0, "mem_bytes": 1, "cores": 1}),
                     changed(cost={"kind": "none", "cpu_seconds": 5, "mem_bytes": 1, "cores": True}),
                     changed(cost=None)]
        for task in bad_tasks:
            with self.assertRaises((ValueError, TypeError), msg=repr(task.get("name"))):
                jobs.job_file(task)
        with self.assertRaises(TypeError):
            jobs.job_file("demo")

    def test_prepare_checks_everything_before_it_writes(self):
        tmp = tmpdir(self)
        with self.assertRaises(ValueError):
            jobs.prepare([TASK, changed(command=[])], str(tmp / "jobs"))
        self.assertFalse((tmp / "jobs").exists())
        with self.assertRaises(ValueError):
            jobs.prepare([TASK, TASK], str(tmp / "jobs"))
        self.assertFalse((tmp / "jobs").exists())

    def test_prepare_writes_one_text_file_per_task_without_execute_permission(self):
        tmp = tmpdir(self)
        other = changed(name="demo.other")
        out = jobs.prepare([TASK, other], str(tmp / "jobs" / "deeper"))
        self.assertEqual([j["task"] for j in out], ["demo.long", "demo.other"])
        self.assertEqual(sorted(os.listdir(tmp / "jobs" / "deeper")), ["demo.long.sbatch", "demo.other.sbatch"])
        for job in out:
            self.assertEqual(stat.S_IMODE(os.stat(job["path"]).st_mode), 0o644)
            self.assertEqual((job["mem"], job["time"]), ("3073M", "00:36:00"))
        self.assertEqual(jobs.prepare([], str(tmp / "none")), [])

    def test_the_registered_long_task_gets_a_file(self):
        environments = registry.load_environments(str(ROOT / "projects" / "environments.json"))
        task = registry.load_project_registries(str(ROOT), environments)["skqd.gate.E1"]
        text = jobs.job_file(task)
        self.assertIn("#SBATCH --time=00:15:00\n", text)
        self.assertIn("#SBATCH --mem=3072M\n", text)
        self.assertIn(registry.task_sha256(task), text)
        self.assertIn("\n\"$SU2QC_PYTHON\" scripts/gate_E1.py\n", text)
        self.assertNotIn(os.path.expanduser("~"), text)


def write_stage_tasks(root, document):
    folder = root / "projects" / "su2qc-skqd"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "stage_tasks.json").write_text(json.dumps(document))
    return str(root)


GOOD = {"description": "d", "stages": {"6": {"ladder-2x2": {"tasks": ["a"], "why": "w"}},
                                       "7": {"ladder-2x2": {"tasks": ["b", "c"], "why": "w"}}},
        "long": {"ladder-2x2": {"tasks": ["z"], "why": "w"}}}


class TestStageTasksReader(unittest.TestCase):
    def test_the_real_file_is_in_the_final_format(self):
        document = survey.read_stage_tasks(str(ROOT))
        self.assertEqual(document["stages"]["6"]["ladder-2x2"]["tasks"], ["skqd.gate.L2"])
        self.assertEqual(document["stages"]["7"]["ladder-2x2"]["tasks"], ["skqd.gate.E2", "skqd.gate.CS", "skqd.gate.E3"])
        self.assertEqual(document["long"]["ladder-2x2"]["tasks"], ["skqd.gate.E1"])
        environments = registry.load_environments(str(ROOT / "projects" / "environments.json"))
        registered = registry.load_project_registries(str(ROOT), environments)
        for entries in (*document["stages"].values(), document["long"]):
            for entry in entries.values():
                self.assertTrue(set(entry["tasks"]) <= set(registered), entry)

    def test_names_per_stage_and_limit(self):
        root = write_stage_tasks(tmpdir(self), GOOD)
        self.assertEqual(survey.tasks_at(root, REQUEST, 6), ["a"])
        self.assertEqual(survey.tasks_at(root, REQUEST, 7), ["b", "c"])
        self.assertEqual(survey.long_task_names(root, REQUEST), ["z"])
        self.assertEqual(survey.stage_task_names(root, REQUEST, 7), ["a", "b", "c"])
        self.assertEqual(survey.stage_task_names(root, REQUEST, 6), ["a"])
        self.assertEqual(survey.stage_task_names(root, REQUEST, 5), [])
        other = dict(REQUEST, Lx=3)
        self.assertEqual(survey.stage_task_names(root, other, 7), [])
        self.assertEqual(survey.long_task_names(root, other), [])

    def test_no_file_means_no_tasks(self):
        root = str(tmpdir(self))
        self.assertIsNone(survey.read_stage_tasks(root))
        self.assertEqual(survey.stage_task_names(root, REQUEST, 7), [])
        self.assertEqual(survey.long_task_names(root, REQUEST), [])

    def test_a_malformed_file_is_refused(self):
        def variant(change):
            document = json.loads(json.dumps(GOOD))
            change(document)
            return document
        bad = [[],
               variant(lambda d: d.pop("long")),
               variant(lambda d: d.update(extra=1)),
               variant(lambda d: d["stages"].update({"8": {}})),
               variant(lambda d: d["stages"]["6"].update({"ladder-2x2": ["a"]})),
               variant(lambda d: d["stages"]["6"]["ladder-2x2"].pop("why")),
               variant(lambda d: d["stages"]["6"]["ladder-2x2"].update(why="")),
               variant(lambda d: d["stages"]["6"]["ladder-2x2"].update(tasks=[])),
               variant(lambda d: d["stages"]["6"]["ladder-2x2"].update(tasks=["a", "a"])),
               variant(lambda d: d["stages"]["6"]["ladder-2x2"].update(tasks=[1])),
               variant(lambda d: d["long"].update({"ladder-2x2": {"tasks": ["z"]}}))]
        for document in bad:
            root = write_stage_tasks(tmpdir(self), document)
            with self.assertRaises(ValueError, msg=json.dumps(document)[:80]):
                survey.read_stage_tasks(root)


def fake_outcome(name, status="EQUAL", refused_by=None, reason="", seq=1):
    return {"task": name, "status": status, "comparisons": [], "run": None, "run_dir": None, "ledger_seq": seq,
            "refused_by": refused_by, "reason": reason, "reference_source": "HEAD", "worktree_differs": False}


class TestHandlers(unittest.TestCase):
    def context(self, tmp, request=REQUEST):
        return {"request": request, "request_sha256": "ab" * 32, "project_root": str(ROOT), "run_dir": str(tmp / "run"),
                "runs_dir": str(tmp), "ledger_path": str(tmp / "ledger.jsonl"), "environments": None, "resources": None,
                "wait_seconds": 7, "harness": "h", "model": "m",
                "coverage": {"stages": {"6": {"evidence": [{"id": "x", "path": "v.json", "verdict": "PASS"}]}}}}

    def run_handler(self, handler, outcomes, request=REQUEST):
        tmp = tmpdir(self)
        calls = []

        def fake(task, **kwargs):
            calls.append((task["name"], kwargs))
            return outcomes.get(task["name"], fake_outcome(task["name"], seq=len(calls)))
        os.makedirs(tmp / "run")
        with mock.patch.object(jobs.replay, "replay", side_effect=fake):
            return handler(self.context(tmp, request)), calls, tmp

    def test_stage_7_replays_the_listed_tasks_in_order_with_the_request_hash(self):
        out, calls, tmp = self.run_handler(jobs.handler_stage7, {})
        self.assertEqual([c[0] for c in calls], ["skqd.gate.E2", "skqd.gate.CS", "skqd.gate.E3"])
        for _, kwargs in calls:
            self.assertEqual(kwargs["request_sha256"], "ab" * 32)
            self.assertEqual((kwargs["wait_seconds"], kwargs["harness"], kwargs["model"]), (7, "h", "m"))
            self.assertEqual(kwargs["ledger_path"], str(tmp / "ledger.jsonl"))
            self.assertTrue(kwargs["runs_dir"].startswith(str(tmp / "run") + os.sep))
        self.assertEqual(out["status"], "DONE")
        self.assertEqual(list(out["result"]), ["tasks"])
        self.assertEqual([t["task"] for t in out["result"]["tasks"]], ["skqd.gate.E2", "skqd.gate.CS", "skqd.gate.E3"])
        self.assertEqual([t["ledger_seq"] for t in out["result"]["tasks"]], [1, 2, 3])
        json.dumps(out)

    def test_stage_6_reports_evidence_and_prepares_the_job_file_of_the_long_task(self):
        out, calls, tmp = self.run_handler(jobs.handler_stage6, {})
        self.assertEqual([c[0] for c in calls], ["skqd.gate.L2"])
        result = out["result"]
        self.assertEqual(result["verification_evidence"], [{"id": "x", "path": "v.json", "verdict": "PASS"}])
        self.assertEqual([j["task"] for j in result["jobs"]], ["skqd.gate.E1"])
        job = result["jobs"][0]
        self.assertIs(job["submitted"], False)
        self.assertTrue(job["path"].startswith(str(tmp / "run" / "jobs") + os.sep))
        self.assertTrue(os.path.isfile(job["path"]))

    def test_a_task_that_is_not_equal_stops_the_stage(self):
        out, calls, _ = self.run_handler(jobs.handler_stage7, {"skqd.gate.CS": fake_outcome("skqd.gate.CS", "DIFFERENT", seq=2)})
        self.assertEqual([c[0] for c in calls], ["skqd.gate.E2", "skqd.gate.CS"])
        self.assertEqual(out["status"], "FAILED")
        self.assertIn("skqd.gate.CS", out["why"])
        self.assertEqual([t["status"] for t in out["result"]["tasks"]], ["EQUAL", "DIFFERENT", "NOT_RUN"])
        self.assertIsNone(out["result"]["tasks"][2]["ledger_seq"])

    def test_a_busy_machine_gives_wait_and_another_refusal_gives_failed(self):
        for refused_by, status in (("memory", "WAIT"), ("cores", "WAIT"), ("guard", "FAILED"), ("volatile", "FAILED")):
            out, calls, _ = self.run_handler(jobs.handler_stage7, {
                "skqd.gate.E2": fake_outcome("skqd.gate.E2", "REFUSED", refused_by, "why not")})
            self.assertEqual((out["status"], len(calls)), (status, 1), refused_by)
            self.assertEqual(out["result"]["tasks"][0]["refused_by"], refused_by)

    def test_a_case_without_listed_tasks_stops_cleanly_without_running_anything(self):
        out, calls, _ = self.run_handler(jobs.handler_stage7, {}, request=dict(REQUEST, Lx=3))
        self.assertEqual((out["status"], calls), ("STOPPED", []))
        self.assertIsNone(out["result"])
        self.assertTrue(out["why"].startswith("not built for this case"), out["why"])
        self.assertIn("ladder-2x3", out["why"])

    def test_a_listed_task_that_is_not_registered_is_an_error(self):
        root = write_stage_tasks(tmpdir(self), {**GOOD, "stages": {"6": {}, "7": {"ladder-2x2": {"tasks": ["nope"], "why": "w"}}}})
        tmp = tmpdir(self)
        context = self.context(tmp)
        context["project_root"] = root
        context["environments"] = registry.load_environments(str(ROOT / "projects" / "environments.json"))
        with mock.patch.object(jobs.replay, "replay") as fake:
            with self.assertRaises(registry.RegistryError):
                jobs.handler_stage7(context)
        fake.assert_not_called()


if __name__ == "__main__":
    unittest.main()
