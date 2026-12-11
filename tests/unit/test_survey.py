"""Unit tests of engine/stages/survey.py (plan 002 step 2.2) beyond the locked acceptance tests: field checks, the
tie rule of the plan, the corner cases of the survey and the pipeline handler with a made-up project."""
import json
import unittest
from unittest import mock

from _util import ROOT, tmpdir
from engine import limits, pipeline, registry
from engine.stages import survey

GIB = 1 << 30
MIB = 1 << 20


def job(name, mem=GIB, cores=1, cpu=10):
    return {"name": name, "mem_bytes": mem, "cores": cores, "cpu_seconds": cpu}


def stage_tasks(stages):
    """A stage_tasks.json document of the final format: every entry is {tasks, why}."""
    return {"stages": {stage: {case: {"tasks": names, "why": "test"} for case, names in cases.items()}
                       for stage, cases in stages.items()}, "long": {}}


def share_file(tmp, cores="2-4", cap=3, floor=4):
    path = tmp / "resources.json"
    path.write_text(json.dumps({"cores": cores, "forbidden_cores": [18, 19], "max_total_mem_gib": cap,
                                "min_free_mem_gib": floor, "nice": 10}))
    return str(path)


def meminfo(tmp, available):
    path = tmp / "meminfo"
    path.write_text(f"MemAvailable: {available // 1024} kB\n")
    return str(path)


class TestPlanDetails(unittest.TestCase):
    def test_ties_go_to_more_cores_then_the_name(self):
        jobs = [job("b", GIB, 1), job("a", GIB, 1), job("c", GIB, 2)]
        plan = survey.plan_jobs(jobs, n_cores=2, max_total_mem_bytes=2 * GIB)
        self.assertEqual(plan["waves"], [["c"], ["a", "b"]])
        self.assertEqual((plan["wave_mem_bytes"], plan["wave_cores"], plan["n_waves"]), ([GIB, 2 * GIB], [2, 2], 2))

    def test_field_checks(self):
        bad_jobs = [job("a", cores=True), job("a", mem=True), job("a", cpu=0), job("a", cpu=float("nan")),
                    job("a", cpu="5"), job("", 1), dict(job("a"), extra=1) | {"cores": None}, "a", None]
        for bad in bad_jobs:
            with self.assertRaises(limits.LimitError, msg=repr(bad)):
                survey.plan_jobs([bad], n_cores=2, max_total_mem_bytes=GIB * 3)
        with self.assertRaises(limits.LimitError):
            survey.plan_jobs("ab", n_cores=2, max_total_mem_bytes=GIB)
        with self.assertRaises(limits.LimitError):
            survey.plan_jobs([job("a")], n_cores=2, max_total_mem_bytes=0)
        survey.plan_jobs([dict(job("a"), extra=1)], n_cores=2, max_total_mem_bytes=GIB)       # extra keys are harmless
        survey.plan_jobs([job("a", cpu=0.5)], n_cores=2, max_total_mem_bytes=GIB)

    def test_the_jobs_given_are_not_changed(self):
        jobs = [job("b"), job("a")]
        before = json.dumps(jobs)
        survey.plan_jobs(jobs, n_cores=2, max_total_mem_bytes=3 * GIB)
        self.assertEqual(json.dumps(jobs), before)


class TestSurvey(unittest.TestCase):
    def setUp(self):
        self.tmp = tmpdir(self)
        self.res = share_file(self.tmp)
        self.mem = meminfo(self.tmp, 20 * GIB)

    def stage0(self, jobs, busy, **more):
        return survey.stage0(jobs, resources=self.res, meminfo_path=self.mem, busy_fraction=busy,
                             running_bytes=more.pop("running_bytes", 0), **more)

    def test_no_job_is_done_even_on_a_busy_machine_but_the_state_says_so(self):
        out = self.stage0([], {2: 1.0, 3: 1.0, 4: 1.0})
        self.assertEqual((out["status"], out["plan"]["waves"], out["plan"]["n_waves"]), ("DONE", [], 0))
        self.assertEqual((out["survey"]["state"], out["survey"]["idle_cores"]), ("BUSY", []))
        self.assertEqual(self.stage0([], {2: 0.0})["survey"]["state"], "READY")

    def test_a_core_missing_from_the_sample_is_not_idle(self):
        out = self.stage0([job("a")], {3: 0.0})
        self.assertEqual(out["survey"]["idle_cores"], [3])

    def test_idle_cores_are_listed_by_core_number_and_at_most_four(self):
        self.res = share_file(self.tmp, cores="2-9")
        out = self.stage0([job("a")], {c: 0.01 * c for c in range(2, 10)})
        self.assertEqual(out["survey"]["idle_cores"], [2, 3, 4, 5])
        self.assertEqual(out["survey"]["share"]["cores"], list(range(2, 10)))

    def test_a_job_with_more_cores_than_are_idle_waits_but_more_than_the_share_is_an_error(self):
        out = self.stage0([job("two", cores=2)], {2: 0.0, 3: 0.9, 4: 0.9})
        self.assertEqual(out["status"], "WAIT")
        self.assertIn("two", out["why"])
        self.assertTrue(out["why"].startswith("MACHINE BUSY"))
        with self.assertRaises(limits.LimitError):
            self.stage0([job("four", cores=4)], {2: 0.0, 3: 0.0, 4: 0.0})

    def test_wait_messages_name_the_cause(self):
        out = self.stage0([job("a")], {2: 1.0, 3: 1.0, 4: 1.0})
        self.assertIn("no core", out["why"])
        self.assertIn("'a'", out["why"])
        self.mem = meminfo(self.tmp, 3 * GIB)
        self.assertIn("floor", self.stage0([job("a")], {2: 0.0})["why"])

    def test_cap_left_never_goes_below_zero(self):
        out = self.stage0([job("a")], {2: 0.0}, running_bytes=10 * GIB)
        self.assertEqual((out["status"], out["survey"]["cap_left_bytes"]), ("WAIT", 0))

    def test_survey_is_json_and_unchanged_by_the_plan(self):
        out = self.stage0([job("a"), job("b")], {2: 0.0, 3: 0.0})
        json.dumps(out)
        self.assertEqual(out["survey"]["share"]["nice"], 10)
        self.assertEqual(out["survey"]["share"]["min_free_mem_bytes"], 4 * GIB)
        self.assertEqual(out["plan"]["waves"], [["a", "b"]])

    def test_the_real_share_file_is_the_default(self):
        out = survey.stage0([], busy_fraction={}, running_bytes=0)
        self.assertEqual(out["survey"]["share"]["cores"], limits.load_resources()["cores"])


class TestCaseAndTasks(unittest.TestCase):
    def test_case_ids_are_those_of_the_coverage_table(self):
        self.assertEqual(survey.case_id({"lattice": "ladder", "Lx": 2, "static_sites": []}), "ladder-2x2")
        self.assertEqual(survey.case_id({"lattice": "ladder", "Lx": 3, "static_sites": [0, 2]}), "ladder-2x3-static")
        self.assertEqual(survey.case_id({"lattice": "plaquette", "jmax": 1}), "plaquette-jmax1.0")
        self.assertEqual(survey.case_id({"lattice": "plaquette", "jmax": 0.5}), "plaquette-jmax0.5")

    def write_stage_tasks(self, root, doc):
        path = root / survey.STAGE_TASKS_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc))

    def test_task_names_by_stage_limit_and_form(self):
        tmp = tmpdir(self)
        request = {"lattice": "ladder", "Lx": 2, "static_sites": []}
        self.assertEqual(survey.stage_task_names(str(tmp), request, 13), [])               # no file yet
        self.write_stage_tasks(tmp, stage_tasks({"6": {"ladder-2x2": ["t.L2"]},
                                                 "7": {"ladder-2x2": ["t.E2", "t.L2"], "ladder-2x3": ["t.other"]}}))
        self.assertEqual(survey.stage_task_names(str(tmp), request, 13), ["t.L2", "t.E2"])
        self.assertEqual(survey.stage_task_names(str(tmp), request, 6), ["t.L2"])
        self.assertEqual(survey.stage_task_names(str(tmp), request, 5), [])
        self.assertEqual(survey.stage_task_names(str(tmp), dict(request, Lx=9), 13), [])

    def test_duplicate_registration_across_projects_is_an_error(self):
        tmp = tmpdir(self)
        task = {"name": "t.A", "stage": 7, "repo": "r", "command": ["{python}", "s.py"], "environment": "system",
                "inputs": ["s.py"], "outputs": [{"path": "o.json", "compare": "json", "volatile": [], "reference": "o.json"}],
                "seeds": [], "cost": {"kind": "none", "cpu_seconds": 5, "mem_bytes": GIB, "cores": 1},
                "check": {"type": "equal-to-reference"}}
        for project in ("p1", "p2"):
            (tmp / "projects" / project / "registry").mkdir(parents=True)
            (tmp / "projects" / project / "registry" / "a.json").write_text(json.dumps({"tasks": [task]}))
        with self.assertRaises(registry.RegistryError):
            registry.load_project_registries(str(tmp), {"system": {"python": "/usr/bin/python3"}})


class TestHandler(unittest.TestCase):
    """The pipeline handler with a made-up project root (one registered task) and a synthetic machine."""

    def setUp(self):
        self.tmp = tmpdir(self)
        task = {"name": "t.A", "stage": 7, "repo": "r", "command": ["{python}", "s.py"], "environment": "system",
                "inputs": ["s.py"], "outputs": [{"path": "o.json", "compare": "json", "volatile": [], "reference": "o.json"}],
                "seeds": [], "cost": {"kind": "none", "cpu_seconds": 5, "mem_bytes": GIB, "cores": 1},
                "check": {"type": "equal-to-reference"}}
        (self.tmp / "projects" / "p" / "registry").mkdir(parents=True)
        (self.tmp / "projects" / "p" / "registry" / "a.json").write_text(json.dumps({"tasks": [task]}))
        (self.tmp / survey.STAGE_TASKS_FILE).parent.mkdir(parents=True, exist_ok=True)
        (self.tmp / survey.STAGE_TASKS_FILE).write_text(json.dumps(stage_tasks({"7": {"ladder-2x2": ["t.A"]}})))
        self.context = {"project_root": str(self.tmp), "request": {"lattice": "ladder", "Lx": 2, "static_sites": []},
                        "stop_limit": 13, "resources": share_file(self.tmp), "wait_seconds": 0,
                        "environments": {"system": {"python": "/usr/bin/python3"}}}
        for name, value in (("core_busy_fractions", {2: 0.0, 3: 0.0, 4: 0.0}), ("running_job_bytes", 0),
                            ("_mem_available_bytes", 20 * GIB)):
            patcher = mock.patch.object(limits, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_the_registered_task_is_planned(self):
        out = survey.handler(self.context)
        self.assertEqual((out["status"], out["result"]["plan"]["waves"]), ("DONE", [["t.A"]]))

    def test_a_stop_before_stage_7_plans_nothing(self):
        out = survey.handler(dict(self.context, stop_limit=5))
        self.assertEqual((out["status"], out["result"]["plan"]["n_waves"]), ("DONE", 0))

    def test_a_busy_machine_waits_for_the_job_that_must_run(self):
        with mock.patch.object(limits, "core_busy_fractions", return_value={2: 1.0, 3: 1.0, 4: 1.0}):
            out = survey.handler(self.context)
            self.assertEqual(out["status"], "WAIT")
            self.assertTrue(out["why"].startswith("MACHINE BUSY"))
            self.assertIsNone(out["result"]["plan"])

    def test_it_waits_up_to_wait_seconds_and_goes_on_when_the_machine_frees_up(self):
        samples = iter([{2: 1.0, 3: 1.0, 4: 1.0}, {2: 1.0, 3: 1.0, 4: 1.0}, {2: 0.0, 3: 0.0, 4: 0.0}])
        with mock.patch.object(limits, "core_busy_fractions", side_effect=lambda *_: next(samples)), \
                mock.patch.object(survey, "POLL_SECONDS", 0.01):
            out = survey.handler(dict(self.context, wait_seconds=30))
        self.assertEqual(out["status"], "DONE")

    def test_it_gives_up_after_wait_seconds(self):
        with mock.patch.object(limits, "core_busy_fractions", return_value={2: 1.0}), \
                mock.patch.object(survey, "POLL_SECONDS", 0.01):
            out = survey.handler(dict(self.context, wait_seconds=0.05))
        self.assertEqual(out["status"], "WAIT")

    def test_a_task_that_is_not_registered_is_an_error_not_a_skip(self):
        (self.tmp / survey.STAGE_TASKS_FILE).write_text(json.dumps(stage_tasks({"7": {"ladder-2x2": ["t.missing"]}})))
        with self.assertRaises(registry.RegistryError):
            survey.handler(self.context)

    def test_the_handler_is_registered_for_stage_0(self):
        self.assertIs(pipeline.HANDLERS[0], survey.handler)
        self.assertIn(0, pipeline.STAGES_BUILT)


if __name__ == "__main__":
    unittest.main()
