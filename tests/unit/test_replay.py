"""Unit tests of engine/replay.py (step 1.8) on tiny fake repositories under scratch/unit-tests/.

The locked acceptance tests (tests/acceptance/m1/test_m1_replay.py) replay the real gates; these check the pieces
with a fake clone, a fake task and the system Python: committed content only, status mapping, refusals, waiting,
cleanup of the scratch copy, ledger content.  The fake script starts with the child guard (kernel CPU and
lifetime limit); the admission is replaced where a test must run whatever the machine's free memory is.
"""
import copy
import hashlib
import io
import json
import os
import subprocess
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from _util import CHILD_GUARD, PY, ROOT, mark_children, tmpdir
import conductor
from engine import guards, ledger, limits, registry, replay

ENVS = {"system": {"python": PY, "env": {"FROM_ENVIRONMENT": "env-level", "SHARED": "environment"}}}
SCRIPT = CHILD_GUARD + '''
import json, os, sys, time
mode = os.environ.get("MODE", "same")
while mode == "spin":
    pass
doc = {"value": 1 if mode == "same" else 2, "x": 0.1 + 0.2, "stamp": time.time(),
       "from_environment": os.environ.get("FROM_ENVIRONMENT"), "shared": os.environ.get("SHARED")}
os.makedirs("validation", exist_ok=True)
with open("validation/out.json", "w") as handle:
    json.dump(doc, handle)
with open("validation/side.txt", "w") as handle:
    handle.write("written in the scratch copy")
sys.exit(int(os.environ.get("EXIT", "0")))
'''
REFERENCE = {"value": 1, "x": 0.3, "stamp": 0, "from_environment": "env-level", "shared": "task"}


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def git(folder, *args):
    subprocess.run(["git", "-C", str(folder), "-c", "user.name=unit", "-c", "user.email=unit@example.invalid",
                    "-c", "commit.gpgsign=false", *args], check=True, capture_output=True, text=True)


def porcelain(folder):
    return subprocess.run(["git", "-C", str(folder), "status", "--porcelain"], check=True, capture_output=True,
                          text=True, env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"}).stdout


def make_task(**changes):
    task = {"name": "fake.gate", "stage": 7, "repo": "fakerepo", "command": ["{python}", "-I", "-B", "scripts/gate.py"],
            "environment": "system", "inputs": ["src", "scripts/gate.py"],
            "outputs": [{"path": "validation/out.json", "compare": "json", "volatile": ["/stamp"],
                         "reference": "validation/out.json"}],
            "seeds": [{"name": "none", "value": 0, "where": "scripts/gate.py:1"}],
            "cost": {"kind": "none", "cpu_seconds": 20, "mem_bytes": 256 * 2 ** 20, "cores": 1},
            "check": {"type": "equal-to-reference"}, "env": {"SHARED": "task"}}
    task.update(changes)
    return task


class FakeProject(unittest.TestCase):
    """A project root with one committed fake clone ``work/fakerepo``; replays never touch the real project."""

    def setUp(self):
        mark_children(self)
        self.root = tmpdir(self)
        self.clone = self.root / "work" / "fakerepo"
        (self.clone / "src").mkdir(parents=True)
        (self.clone / "scripts").mkdir()
        (self.clone / "validation").mkdir()
        (self.clone / "src" / "lib.py").write_text("VALUE = 1\n")
        (self.clone / "scripts" / "gate.py").write_text(SCRIPT)
        (self.clone / "validation" / "out.json").write_text(json.dumps(REFERENCE))
        git(self.clone, "init", "-q")
        git(self.clone, "add", "-A")
        git(self.clone, "commit", "-q", "-m", "fake")
        self.commit = subprocess.run(["git", "-C", str(self.clone), "rev-parse", "HEAD"], check=True,
                                     capture_output=True, text=True).stdout.strip()
        self.ledger_path = self.root / "ledger.jsonl"
        self.runs = self.root / "runs"
        self.cores = [limits.load_resources()["cores"][0]]
        admit = mock.patch.object(replay.limits, "admission", return_value={"admit": True, "reason": ""})
        self.admission = admit.start()
        self.addCleanup(admit.stop)

    def replay(self, task=None, **kw):
        kw.setdefault("cores", self.cores)
        return replay.replay(task or make_task(), project_root=str(self.root), environments=ENVS,
                             runs_dir=str(self.runs), ledger_path=str(self.ledger_path), **kw)

    def last(self):
        return ledger.Ledger(str(self.ledger_path)).entries()[-1]["record"]

    def run_dirs(self):
        return sorted(os.listdir(self.runs)) if self.runs.is_dir() else []


class TestRunAndRecord(FakeProject):
    def test_equal_and_the_clone_is_untouched(self):
        out = self.replay()
        self.assertEqual(out["status"], "EQUAL", out)
        self.assertEqual(porcelain(self.clone), "")
        self.assertEqual(out["run"]["returncode"], 0)
        self.assertTrue(out["comparisons"][0]["equal"])
        self.assertEqual(out["comparisons"][0]["output"], "validation/out.json")
        self.assertTrue(os.path.isfile(os.path.join(out["run_dir"], "validation", "side.txt")))
        self.assertFalse(os.path.exists(self.clone / "validation" / "side.txt"))      # written in the copy only
        self.assertIsNone(out["refused_by"])

    def test_a_relative_runs_dir_is_taken_from_the_current_directory(self):
        """Fix 001 follow-up N-b: git archive runs in the clone's folder, so a relative run folder must be resolved
        against the caller's current directory first (it used to fail with 'could not open ... for writing')."""
        here = os.getcwd()
        self.addCleanup(os.chdir, here)
        os.chdir(self.root)
        out = replay.replay(make_task(), project_root=str(self.root), environments=ENVS, runs_dir="runs",
                            ledger_path="ledger.jsonl", cores=self.cores)
        self.assertEqual(out["status"], "EQUAL", out)
        self.assertTrue(os.path.isabs(out["run_dir"]))
        self.assertEqual(os.path.dirname(out["run_dir"]), str(self.runs.resolve()))
        self.assertEqual(porcelain(self.clone), "")
        self.assertFalse((self.clone / "runs").exists())
        self.assertEqual(self.last()["status"], "EQUAL")

    def test_only_committed_content_is_used(self):
        (self.clone / "scripts" / "gate.py").write_text("raise SystemExit(7)\n")       # uncommitted edit
        (self.clone / "src" / "untracked.py").write_text("X = 1\n")
        out = self.replay()
        self.assertEqual(out["status"], "EQUAL", out)
        self.assertNotIn("src/untracked.py", self.last()["inputs"])

    def test_record_fields(self):
        out = self.replay(harness="unit-harness", model="unit-model")
        rec = self.last()
        self.assertEqual(rec["task"], "fake.gate")
        self.assertEqual(rec["task_sha256"], registry.task_sha256(make_task()))
        self.assertEqual(rec["commit"], self.commit)
        self.assertEqual((rec["harness"], rec["model"], rec["status"]), ("unit-harness", "unit-model", "EQUAL"))
        self.assertEqual(rec["environment"]["name"], "system")
        self.assertRegex(rec["environment"]["python_version"], r"^\d+\.\d+")
        self.assertEqual(rec["inputs"], {"src/lib.py": sha256(b"VALUE = 1\n"),
                                         "scripts/gate.py": sha256(SCRIPT.encode())})
        produced = os.path.join(out["run_dir"], "validation", "out.json")
        with open(produced, "rb") as handle:
            self.assertEqual(rec["outputs"], {"validation/out.json": sha256(handle.read())})
        self.assertEqual(rec["references"], {"validation/out.json": sha256(json.dumps(REFERENCE).encode())})
        self.assertEqual(rec["limits"], {"cpu_seconds": 20, "mem_bytes": 256 * 2 ** 20, "cores": 1})
        self.assertEqual(rec["seeds"], make_task()["seeds"])
        self.assertEqual(rec["comparisons"], [{"output": "validation/out.json", "equal": True, "exact": False,
                                               "byte_identical": False, "written": True}])
        self.assertGreater(rec["run"]["cpu_seconds"], 0)
        self.assertEqual(self.last_seq(), out["ledger_seq"])

    def last_seq(self):
        return ledger.Ledger(str(self.ledger_path)).entries()[-1]["seq"]

    def test_environment_variables_task_wins_over_environment(self):
        out = self.replay()
        with open(os.path.join(out["run_dir"], "validation", "out.json")) as handle:
            doc = json.load(handle)
        self.assertEqual((doc["from_environment"], doc["shared"]), ("env-level", "task"))

    def test_conductor_files_and_no_leftovers(self):
        out = self.replay()
        names = sorted(os.listdir(os.path.join(out["run_dir"], "_conductor")))
        self.assertEqual(names, ["stderr.txt", "stdout.txt"])                         # the tar archive is gone, no reference copy
        self.assertEqual(len(self.run_dirs()), 1)

    def test_exact_check_demands_exact(self):
        out = self.replay(make_task(check={"type": "exact-to-reference"}))
        self.assertEqual(out["status"], "DIFFERENT")                                  # 0.1 + 0.2 is not 0.3 exactly
        self.assertTrue(out["comparisons"][0]["equal"])
        self.assertFalse(out["comparisons"][0]["exact"])


class TestStatuses(FakeProject):
    def test_wrong_exit_code_is_failed(self):
        task = make_task(env={"SHARED": "task", "EXIT": "3"})
        out = self.replay(task)
        self.assertEqual((out["status"], out["run"]["returncode"], out["comparisons"]), ("FAILED", 3, []))
        self.assertEqual(self.last()["status"], "FAILED")

    def test_expected_nonzero_exit_code_can_be_equal(self):
        out = self.replay(make_task(env={"SHARED": "task", "EXIT": "3"}, expected_returncode=3))
        self.assertEqual(out["status"], "EQUAL", out)

    def test_changed_result_is_different_and_the_difference_is_named(self):
        out = self.replay(make_task(env={"SHARED": "task", "MODE": "other"}))
        self.assertEqual(out["status"], "DIFFERENT")
        self.assertEqual([d["path"] for d in out["comparisons"][0]["differences"]], ["/value"])

    def test_missing_output_is_different_with_a_reason(self):
        task = make_task()
        task["outputs"].append({"path": "validation/never.json", "compare": "json", "volatile": [],
                                "reference": "validation/never.json"})
        out = self.replay(task)
        self.assertEqual(out["status"], "DIFFERENT")
        bad = [c for c in out["comparisons"] if c["output"] == "validation/never.json"][0]
        self.assertFalse(bad["equal"])
        self.assertIn("error", bad)
        rec = self.last()
        self.assertIsNone(rec["outputs"]["validation/never.json"])
        self.assertIsNone(rec["references"]["validation/never.json"])

    def test_cpu_limit_kills_and_no_comparison_is_made(self):
        task = make_task(env={"SHARED": "task", "MODE": "spin"},
                         cost={"kind": "none", "cpu_seconds": 1, "mem_bytes": 256 * 2 ** 20, "cores": 1})
        out = self.replay(task)
        self.assertEqual((out["status"], out["comparisons"]), ("KILLED_CPU", []))
        self.assertLessEqual(self.last()["run"]["cpu_seconds"], 1 + 1.5)
        self.assertEqual(self.last()["status"], "KILLED_CPU")

    def test_verifier_check_is_not_supported_yet(self):
        with self.assertRaisesRegex(replay.ReplayError, "verifier"):
            self.replay(make_task(check={"type": "verifier"}))
        self.assertEqual(ledger.Ledger(str(self.ledger_path)).entries(), [])


class TestRefusals(FakeProject):
    def test_long_task_without_signature_is_refused_before_anything_is_copied(self):
        task = make_task(cost={"kind": "none", "cpu_seconds": 121, "mem_bytes": 2 ** 20, "cores": 1})
        out = self.replay(task, approvals_dir=str(self.root / "approvals"),
                          allowed_signers=str(self.root / "allowed_signers"))
        self.assertEqual((out["status"], out["refused_by"], out["run_dir"]), ("REFUSED", "guard", None))
        self.assertIn("long-run", out["reason"])
        self.assertEqual(self.run_dirs(), [])
        self.assertEqual(self.last()["status"], "REFUSED")
        self.assertEqual(self.last()["refused_by"], "guard")

    def test_paid_task_is_refused(self):
        task = make_task(cost={"kind": "api", "cpu_seconds": 5, "mem_bytes": 2 ** 20, "cores": 1, "max_spend": 1})
        out = self.replay(task, approvals_dir=str(self.root / "approvals"),
                          allowed_signers=str(self.root / "allowed_signers"))
        self.assertEqual((out["status"], out["refused_by"]), ("REFUSED", "guard"))

    def test_memory_refusal_asks_with_the_running_jobs_and_removes_the_copy(self):
        self.admission.return_value = {"admit": False, "reason": "free memory is low: wait"}
        with mock.patch.object(replay.limits, "running_job_bytes", return_value=123456):
            out = self.replay(wait_seconds=0)
        self.assertEqual((out["status"], out["refused_by"], out["run_dir"]), ("REFUSED", "memory", None))
        self.assertEqual(out["reason"], "free memory is low: wait")
        self.assertEqual(self.admission.call_args.args, (256 * 2 ** 20,))
        self.assertEqual(self.admission.call_args.kwargs["running_bytes"], 123456)
        self.assertEqual(self.run_dirs(), [])                                        # nothing ran, nothing kept
        self.assertEqual(self.last()["status"], "REFUSED")
        self.assertTrue(self.last()["inputs"])                                       # but the inputs were hashed

    def test_core_refusal(self):
        with mock.patch.object(replay.limits, "core_busy_fractions", return_value={}) as busy, \
                mock.patch.object(replay.limits, "pick_idle_cores", return_value=[]) as pick:
            out = self.replay(cores=None, wait_seconds=0)
        self.assertEqual((out["status"], out["refused_by"], out["run_dir"]), ("REFUSED", "cores", None))
        self.assertIn("idle core", out["reason"])
        self.assertEqual(pick.call_args.kwargs["n"], 1)
        busy.assert_called()
        self.assertEqual(self.run_dirs(), [])

    def test_it_waits_and_then_runs(self):
        self.admission.side_effect = [{"admit": False, "reason": "busy"}, {"admit": False, "reason": "busy"},
                                      {"admit": True, "reason": ""}]
        with mock.patch.object(replay, "POLL_SECONDS", 0.01):
            out = self.replay(wait_seconds=30)
        self.assertEqual(out["status"], "EQUAL", out)
        self.assertEqual(self.admission.call_count, 3)

    def test_idle_cores_are_chosen_when_none_are_given(self):
        with mock.patch.object(replay.limits, "core_busy_fractions", return_value={}), \
                mock.patch.object(replay.limits, "pick_idle_cores", return_value=self.cores):
            out = self.replay(cores=None)
        self.assertEqual(out["status"], "EQUAL", out)
        self.assertEqual(out["run"]["cores"], self.cores)

    def test_core_outside_the_share_is_a_limit_error_and_leaves_no_copy(self):
        with self.assertRaises(limits.LimitError):
            self.replay(cores=[18])
        self.assertEqual(self.run_dirs(), [])
        self.assertEqual(ledger.Ledger(str(self.ledger_path)).entries(), [])


class TestBadInput(FakeProject):
    def test_missing_input_is_a_replay_error_and_leaves_no_copy(self):
        with self.assertRaises(replay.ReplayError):
            self.replay(make_task(inputs=["src", "scripts/gate.py", "scripts/nowhere.py"]))
        self.assertEqual(self.run_dirs(), [])
        self.assertEqual(ledger.Ledger(str(self.ledger_path)).entries(), [])

    def test_not_a_git_clone_is_a_replay_error(self):
        with self.assertRaises(replay.ReplayError):
            self.replay(make_task(repo="norepo"))

    def test_invalid_task_is_refused_by_the_registry(self):
        task = copy.deepcopy(make_task())
        task["command"] = ["sh", "-c", "true"]
        with self.assertRaises(registry.RegistryError):
            self.replay(task)

    def test_run_folder_inside_a_protected_place_is_refused(self):
        with self.assertRaises(guards.ProtectedPathError):
            replay.replay(make_task(), project_root=str(self.root), environments=ENVS,
                          runs_dir=str(self.root / "owner" / "runs"), ledger_path=str(self.ledger_path),
                          cores=self.cores)


class TestConductorCommand(unittest.TestCase):
    def main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = conductor.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_unknown_task_is_exit_2_with_a_message(self):
        code, out, err = self.main("replay", "no.such.task")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("no registered task called 'no.such.task'", err)

    def test_find_task_returns_task_and_environments(self):
        task, envs = conductor.find_task("skqd.gate.E2")
        self.assertEqual(task["name"], "skqd.gate.E2")
        self.assertIn("coding", envs)

    def test_parser_defaults(self):
        args = conductor.build_parser().parse_args(["replay", "skqd.gate.E2"])
        self.assertEqual(args.wait_seconds, 600)
        self.assertTrue(args.ledger.endswith(os.path.join("ledger", "runs.jsonl")))
        self.assertTrue(args.runs_dir.endswith("runs"))


class TestMilestone2Replay(FakeProject):
    """Plan 002 step 2.0b on the fake project: references, input lists, parameters, provenance."""

    def commit_file(self, relative, text):
        (self.clone / relative).parent.mkdir(parents=True, exist_ok=True)
        (self.clone / relative).write_text(text)
        git(self.clone, "add", "-A")
        git(self.clone, "commit", "-q", "-m", relative)

    def test_untracked_and_project_inputs_are_copied_hashed_and_named(self):
        (self.clone / "extra").mkdir()
        (self.clone / "extra" / "table.txt").write_text("1 2 3\n")
        (self.clone / "extra" / "__pycache__").mkdir()
        (self.clone / "extra" / "__pycache__" / "x.pyc").write_bytes(b"\0")
        (self.root / "projects" / "p").mkdir(parents=True)
        (self.root / "projects" / "p" / "helper.py").write_text("H = 1\n")
        out = self.replay(make_task(untracked_inputs=["extra"], project_inputs=["projects/p/helper.py"]))
        self.assertEqual(out["status"], "EQUAL", out)
        rec = self.last()
        self.assertEqual(rec["untracked_inputs"], ["extra/table.txt"])
        self.assertEqual(rec["inputs"]["extra/table.txt"], sha256(b"1 2 3\n"))
        self.assertEqual(rec["project_inputs"], {"projects/p/helper.py": sha256(b"H = 1\n")})
        self.assertNotIn("projects/p/helper.py", rec["inputs"])
        self.assertTrue(os.path.isfile(os.path.join(out["run_dir"], "projects", "p", "helper.py")))
        self.assertFalse(os.path.exists(os.path.join(out["run_dir"], "extra", "__pycache__")))
        self.assertEqual(porcelain(self.clone), "?? extra/\n")                         # the replay left the clone alone

    def test_a_missing_untracked_or_project_input_is_a_replay_error_without_a_copy(self):
        for field, path in (("untracked_inputs", "extra/none.txt"), ("project_inputs", "projects/none.txt")):
            with self.assertRaises(replay.ReplayError, msg=field):
                self.replay(make_task(**{field: [path]}))
        self.assertEqual(self.run_dirs(), [])

    def test_the_script_can_be_a_project_input(self):
        (self.root / "projects" / "p").mkdir(parents=True)
        (self.root / "projects" / "p" / "gate.py").write_text(SCRIPT)
        task = make_task(inputs=["src"], project_inputs=["projects/p/gate.py"],
                         command=["{python}", "-I", "-B", "projects/p/gate.py"])
        self.assertEqual(self.replay(task)["status"], "EQUAL")

    def test_parameters_and_request_hash_are_bound_and_recorded(self):
        task = make_task(parameters={"n": {"type": "integer", "min": 1, "max": 5}},
                         command=["{python}", "-I", "-B", "scripts/gate.py", "{n}"])
        out = self.replay(task, parameters={"n": 3}, request_sha256="ab" * 32)
        self.assertEqual(out["status"], "EQUAL", out)
        rec = self.last()
        self.assertEqual((rec["parameters"], rec["request_sha256"]), ({"n": 3}, "ab" * 32))
        before = len(ledger.Ledger(str(self.ledger_path)).entries())
        for bad in (None, {"n": 9}, {"n": 1, "k": 2}):
            with self.assertRaises(registry.RegistryError, msg=repr(bad)):
                self.replay(task, parameters=bad)
        self.assertEqual(len(ledger.Ledger(str(self.ledger_path)).entries()), before)      # nothing recorded
        plain = self.replay()
        self.assertNotIn("parameters", self.last())
        self.assertNotIn("request_sha256", self.last())
        self.assertEqual(plain["status"], "EQUAL")

    def test_worktree_differs_lists_inputs_and_references(self):
        (self.clone / "src" / "lib.py").write_text("VALUE = 2\n")
        (self.clone / "validation" / "out.json").write_text(json.dumps(dict(REFERENCE, value=9)))
        out = self.replay()
        self.assertEqual(out["status"], "EQUAL", out)
        self.assertEqual(out["worktree_differs"], ["src/lib.py", "validation/out.json"])
        self.assertEqual(self.last()["worktree_differs"], ["src/lib.py", "validation/out.json"])
        self.assertEqual(self.last()["references"]["validation/out.json"], sha256(json.dumps(REFERENCE).encode()))

    def test_reference_missing_in_the_commit_is_a_difference_not_a_fallback_to_the_folder(self):
        (self.clone / "validation" / "later.json").write_text(json.dumps(REFERENCE))        # present, not committed
        task = make_task(outputs=[dict(make_task()["outputs"][0], reference="validation/later.json")])
        out = self.replay(task)
        self.assertEqual(out["status"], "DIFFERENT", out)
        self.assertIn("FileNotFoundError", out["comparisons"][0]["error"])
        self.assertIsNone(self.last()["references"]["validation/out.json"])

    def test_a_job_cannot_reach_the_reference_it_is_compared_with(self):
        """Report 017 R1: the stored reference is held in memory.  A gate that writes its own output over every
        place where a copy of the reference could lie in its folder still gets DIFFERENT."""
        script = CHILD_GUARD + '''
import json, os
doc = {"value": 2, "x": 0.3, "stamp": 0, "from_environment": "env-level", "shared": "task"}
for target in ("validation/out.json", "_conductor/refs/validation/out.json", "refs/validation/out.json"):
    os.makedirs(os.path.dirname(target), exist_ok=True)
    json.dump(doc, open(target, "w"))
'''
        self.commit_file("scripts/overwrite.py", script)
        task = make_task(inputs=["src", "scripts/overwrite.py"], command=["{python}", "-I", "-B", "scripts/overwrite.py"])
        out = self.replay(task)
        self.assertEqual(out["status"], "DIFFERENT", out)
        self.assertEqual([d["path"] for d in out["comparisons"][0]["differences"]], ["/value"])
        self.assertEqual(self.last()["references"]["validation/out.json"], sha256(json.dumps(REFERENCE).encode()))

    def test_dirty_counts_code_registry_and_rules_only(self):
        repo = self.root / "conductor-repo"
        for name in ("engine/a.py", "conductor.py", "projects/p/r.json", "notes/STATUS.md", "ledger/runs.jsonl",
                     "scratch/x.txt", "reports/r.md", "results/o.json"):
            (repo / name).parent.mkdir(parents=True, exist_ok=True)
            (repo / name).write_text("0\n")
        git(repo, "init", "-q")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "c")
        with mock.patch.object(replay, "ENGINE_ROOT", str(repo)):
            self.assertFalse(replay.conductor_provenance()["dirty"])
            for name in ("notes/STATUS.md", "ledger/runs.jsonl", "scratch/x.txt", "reports/r.md", "results/o.json"):
                (repo / name).write_text("changed\n")
            (repo / "reports" / "new.md").write_text("new\n")
            (repo / "scratch" / "new.py").write_text("new\n")
            self.assertFalse(replay.conductor_provenance()["dirty"])
            for name in ("engine/a.py", "conductor.py", "projects/p/r.json"):
                with self.subTest(tracked=name):
                    (repo / name).write_text("changed\n")
                    self.assertTrue(replay.conductor_provenance()["dirty"])
                    git(repo, "checkout", "--", name)
                    self.assertFalse(replay.conductor_provenance()["dirty"])
            for name in ("engine/new.py", "projects/p/new.json", "projects/q/deep/new.json"):
                with self.subTest(untracked=name):
                    (repo / name).parent.mkdir(parents=True, exist_ok=True)
                    (repo / name).write_text("new\n")
                    self.assertTrue(replay.conductor_provenance()["dirty"])
                    (repo / name).unlink()
            self.assertEqual(replay.conductor_provenance()["commit"], subprocess.run(
                ["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip())

    def test_directory_source_is_named(self):
        refs = self.root / "refs"
        (refs / "validation").mkdir(parents=True)
        (refs / "validation" / "out.json").write_text(json.dumps(dict(REFERENCE, value=2)))
        out = self.replay(references_dir=str(refs))
        self.assertEqual((out["status"], out["reference_source"]), ("DIFFERENT", "directory"))
        self.assertEqual(self.last()["references"]["validation/out.json"],
                         sha256(json.dumps(dict(REFERENCE, value=2)).encode()))

    def test_volatile_check_reads_jsonl_lines_and_refuses_before_any_copy(self):
        self.commit_file("validation/rows.jsonl", '{"t": 1.0, "ok": true}\n{"t": 2.0, "ok": false}\n')
        output = {"path": "validation/rows.jsonl", "compare": "jsonl", "volatile": ["/t", "/ok"],
                  "reference": "validation/rows.jsonl"}
        out = self.replay(make_task(outputs=[output]))
        self.assertEqual((out["status"], out["refused_by"]), ("REFUSED", "volatile"), out)
        self.assertIn("/0/ok", out["reason"])
        self.assertIn("/1/ok", out["reason"])
        self.assertEqual(self.run_dirs(), [])
        harmless = dict(output, volatile=["/t"])
        self.assertNotEqual(self.replay(make_task(outputs=[harmless]))["refused_by"], "volatile")

    def test_an_unparsable_reference_is_left_to_the_comparison(self):
        self.commit_file("validation/broken.json", "{not json")
        output = dict(make_task()["outputs"][0], reference="validation/broken.json")
        out = self.replay(make_task(outputs=[output]))
        self.assertEqual(out["status"], "DIFFERENT", out)
        self.assertIn("error", out["comparisons"][0])

    def test_provenance_has_no_host_name_and_names_the_conductor(self):
        import platform
        self.replay()
        rec = self.last()
        self.assertEqual(sorted(rec["conductor"]), ["commit", "dirty"])
        self.assertRegex(rec["conductor"]["commit"], r"^[0-9a-f]{40}$")
        self.assertEqual(sorted(rec["machine"]), ["cpu_model", "mem_total_bytes", "n_cpus"])
        self.assertEqual(sorted(rec["threads"]), sorted(limits.THREAD_ENV))
        self.assertEqual(set(rec["threads"].values()), {"1"})
        self.assertNotIn(platform.node(), self.ledger_path.read_text())

    def test_output_that_is_an_input_is_aged_and_detected(self):
        """An output that the command rewrites counts as written; one that it does not touch does not."""
        task = make_task(inputs=["src", "scripts/gate.py", "validation/out.json"])
        out = self.replay(task)
        self.assertEqual((out["status"], out["comparisons"][0]["written"]), ("EQUAL", True))
        self.commit_file("scripts/noop.py", "pass\n")
        task = make_task(inputs=["src", "scripts/noop.py", "validation/out.json"],
                         command=["{python}", "-I", "-B", "scripts/noop.py"])
        out = self.replay(task)
        self.assertEqual((out["status"], out["comparisons"][0]["written"]), ("DIFFERENT", False))
        self.assertIn("did not write", out["comparisons"][0]["error"])

    def test_missing_output_is_not_written(self):
        self.commit_file("scripts/noop.py", "pass\n")
        task = make_task(inputs=["src", "scripts/noop.py"], command=["{python}", "-I", "-B", "scripts/noop.py"])
        out = self.replay(task)
        self.assertEqual((out["status"], out["comparisons"][0]["written"]), ("DIFFERENT", False))


class TestRunTaskInScratch(FakeProject):
    """N5: the shared scratch run that replay and the verifier checks use."""

    def scratch(self, task=None, **kw):
        task = task or make_task()
        record = {"inputs": {}, "outputs": {}, "environment": {"name": "system", "python": PY}}
        kw.setdefault("cores", self.cores)
        out = replay.run_task_in_scratch(task, registry.bind_command(task, {}), project_root=str(self.root),
                                         runs_dir=str(self.runs), record=record, python=PY,
                                         job_env=dict(task["env"]), **kw)
        return out, record

    def test_it_runs_hashes_and_records(self):
        out, record = self.scratch(extra_inputs={"extra.json": b"{}"})
        self.assertEqual((out["refused_by"], out["run"]["returncode"]), (None, 0))
        self.assertTrue(os.path.isfile(os.path.join(out["run_dir"], "validation", "out.json")))
        self.assertEqual(sorted(record["inputs"]), ["extra.json", "scripts/gate.py", "src/lib.py"])
        self.assertEqual(record["inputs"]["extra.json"], sha256(b"{}"))
        with open(os.path.join(out["run_dir"], "validation", "out.json"), "rb") as handle:
            self.assertEqual(record["outputs"], {"validation/out.json": sha256(handle.read())})
        self.assertIn("python_version", record["environment"])

    def test_a_refusal_removes_the_folder_and_runs_nothing(self):
        out, record = self.scratch(prepare=lambda run_dir: ("volatile", "a reason"))
        self.assertEqual((out["refused_by"], out["reason"], out["run"], out["run_dir"]), ("volatile", "a reason", None, None))
        self.assertEqual(self.run_dirs(), [])
        self.assertEqual((record["inputs"], record["outputs"]), ({}, {}))      # prepare stopped it before any copy
        self.admission.return_value = {"admit": False, "reason": "no memory"}
        out, _ = self.scratch()
        self.assertEqual((out["refused_by"], out["reason"]), ("memory", "no memory"))
        self.assertEqual(self.run_dirs(), [])

    def test_aged_outputs_are_reported(self):
        task = make_task(inputs=["src", "scripts/gate.py", "validation/out.json"])
        out, _ = self.scratch(task, age=["validation/out.json", "validation/none.json"])
        self.assertEqual(list(out["before"]), ["validation/out.json"])

    def test_the_verifier_check_modules_use_no_private_helper_of_replay(self):
        for name in ("localcheck",):
            with open(os.path.join(ROOT, "engine", f"{name}.py"), encoding="utf-8") as handle:
                self.assertNotIn("replay._", handle.read(), name)


if __name__ == "__main__":
    unittest.main()
