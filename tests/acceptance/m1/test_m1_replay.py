"""M1 acceptance: replay of small existing gates through the conductor, shown Equal (engine/replay.py).

THIS FILE NEEDS THE PHYSICS ENVIRONMENT: the existing conda environment `coding`, used read-only through the
interpreter named in projects/environments.json (kickoff rule 9).  The test process itself is the system
Python with the standard library only; the conductor starts the gate scripts in the other interpreter.

CPU cost measured by the planner on 2026-12-10 (fixtures/replay_33fed93d/PROVENANCE.md): E2 4.2 s, CS 1.5 s,
E3 10.3 s, L3 9.0 s (6.8 s with one thread).  Each test method below runs one gate once: far below 2 minutes.

What a wrong implementation gets wrong here: running the gate inside the clone (E3 overwrites the tracked
data/references.json), comparing without the declared volatile keys, reporting Equal for a changed reference,
recording the wrong commit, or not enforcing the CPU limit.
"""
import copy
import json
import os
import subprocess
import unittest

from _m1util import CLONE_SKQD, CONDUCTOR, PY, ROOT, api, clone_head, dump, load, sha256_file, tmpdir

WATCHED = ("validation/E2.json", "validation/CS.json", "validation/E3.json", "validation/L3.json",
           "data/references.json")


def clone_state():
    porcelain = subprocess.run(["git", "-C", str(CLONE_SKQD), "status", "--porcelain", "--", "validation", "data",
                                "reports", "src", "scripts"], capture_output=True, text=True, check=True,
                               env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"}).stdout
    return porcelain, {rel: sha256_file(CLONE_SKQD / rel) for rel in WATCHED}


class ReplayCase(unittest.TestCase):
    def setUp(self):
        self.R = api("registry")
        self.envs = self.R.load_environments(str(ROOT / "projects" / "environments.json"))
        self.reg = self.R.load_registry(str(ROOT / "projects" / "su2qc-skqd" / "registry"), environments=self.envs)
        self.tmp = tmpdir(self)
        self.ledger_path = self.tmp / "ledger.jsonl"
        self.before = clone_state()

    def replay(self, task, **kw):
        out = api("replay").replay(task, project_root=str(ROOT), environments=self.envs,
                                   runs_dir=str(self.tmp / "runs"), ledger_path=str(self.ledger_path), **kw)
        self.assertEqual(clone_state(), self.before, "the replay changed the clone")
        if out["status"] == "REFUSED" and out.get("refused_by") in ("memory", "cores"):
            # Kickoff rule 5: no start while free memory is below the floor or no core of the share is idle.
            # The refusal is the correct behaviour; the test simply cannot be decided now.
            self.fail(f"MACHINE BUSY, NOT A CODE DEFECT - wait and run this test again: {out.get('reason')}")
        return out

    def last_record(self):
        led = api("ledger").Ledger(str(self.ledger_path))
        led.verify()
        return led.entries()[-1]


class TestReplayEqual(ReplayCase):
    def check_equal(self, name, n_outputs=1):
        task = self.reg[name]
        out = self.replay(task)
        self.assertEqual(out["status"], "EQUAL", out)
        self.assertEqual(out["run"]["returncode"], task.get("expected_returncode", 0))
        self.assertNotIn("KILLED", out["run"]["status"])
        self.assertEqual(len(out["comparisons"]), n_outputs)
        for c in out["comparisons"]:
            self.assertTrue(c["equal"], c)
            self.assertIsInstance(c["exact"], bool)
            self.assertIsInstance(c["byte_identical"], bool)
            self.assertEqual(c["differences"], [])
        self.assertLessEqual(out["run"]["cpu_seconds"], 120)
        return out

    def test_e2(self):
        out = self.check_equal("skqd.gate.E2")
        produced = os.path.join(out["run_dir"], "validation", "E2.json")
        self.assertTrue(os.path.isfile(produced))
        self.assertTrue(os.path.realpath(produced).startswith(str(self.tmp) + os.sep))
        self.assertEqual(load(produced)["status"], load(CLONE_SKQD / "validation" / "E2.json")["status"])

    def test_cs(self):
        self.check_equal("skqd.gate.CS")

    def test_e3_and_its_side_output(self):
        out = self.check_equal("skqd.gate.E3", n_outputs=2)
        self.assertEqual(sorted(c["output"] for c in out["comparisons"]),
                         ["data/references.json", "validation/E3.json"])

    def test_l3_expected_fail_is_still_equal(self):
        self.assertEqual(load(CLONE_SKQD / "validation" / "L3.json")["status"], "FAIL")
        task = self.reg["skqd.gate.L3"]
        self.assertEqual(task["expected_returncode"], 1)                # the script exits 1 when its gate fails
        # Measured 2026-12-10: with one transpiler thread the CZ counts differ from the stored file (16 integers);
        # with 2 or 4 threads they are identical to it.  The thread count therefore belongs to the task.
        self.assertGreaterEqual(int(task["env"]["RAYON_NUM_THREADS"]), 2)
        self.assertGreaterEqual(task["cost"]["cores"], 2)
        out = self.check_equal("skqd.gate.L3")
        self.assertEqual(load(os.path.join(out["run_dir"], "validation", "L3.json"))["status"], "FAIL")

    def test_unexpected_exit_code_is_failed_not_equal(self):
        task = copy.deepcopy(self.reg["skqd.gate.L3"])
        del task["expected_returncode"]                                 # now exit code 0 is expected
        out = self.replay(task)
        self.assertEqual(out["status"], "FAILED")
        self.assertEqual(out["run"]["returncode"], 1)
        self.assertEqual(self.last_record()["record"]["status"], "FAILED")


class TestReplayRecord(ReplayCase):
    def test_ledger_entry(self):
        task = self.reg["skqd.gate.E2"]
        out = self.replay(task, harness="none", model="none")
        e = self.last_record()
        rec = e["record"]
        self.assertEqual(e["seq"], out["ledger_seq"])
        self.assertEqual(rec["task"], "skqd.gate.E2")
        self.assertEqual(rec["task_sha256"], self.R.task_sha256(task))
        self.assertEqual(rec["commit"], clone_head(CLONE_SKQD))          # the clone's commit, not this project's
        self.assertEqual((rec["harness"], rec["model"]), ("none", "none"))
        self.assertEqual(rec["environment"]["name"], "coding")
        self.assertTrue(rec["environment"]["python_version"])
        self.assertEqual(rec["seeds"], task["seeds"])
        self.assertEqual(rec["status"], "EQUAL")
        self.assertEqual(rec["inputs"]["scripts/gate_E2.py"], sha256_file(CLONE_SKQD / "scripts" / "gate_E2.py"))
        self.assertIn("src/skqd/codec.py", rec["inputs"])                # a folder input is recorded file by file
        produced = os.path.join(out["run_dir"], "validation", "E2.json")
        self.assertEqual(rec["outputs"]["validation/E2.json"], sha256_file(produced))
        self.assertEqual(rec["references"]["validation/E2.json"], sha256_file(CLONE_SKQD / "validation" / "E2.json"))
        self.assertGreater(rec["run"]["cpu_seconds"], 0)
        self.assertEqual(rec["limits"]["cpu_seconds"], task["cost"]["cpu_seconds"])

    def test_harness_and_model_are_recorded(self):
        self.replay(self.reg["skqd.gate.CS"], harness="fallback-loop", model="test-model-name")
        rec = self.last_record()["record"]
        self.assertEqual((rec["harness"], rec["model"]), ("fallback-loop", "test-model-name"))


class TestReplayNegative(ReplayCase):
    def altered_references(self, change):
        refs = self.tmp / "refs"
        (refs / "validation").mkdir(parents=True)
        doc = load(CLONE_SKQD / "validation" / "E2.json")
        ptr = change(doc)
        dump(doc, refs / "validation" / "E2.json", indent=1)
        return refs, ptr

    def test_flipped_pass_flag_in_the_reference_is_reported(self):
        def flip(doc):
            doc["criteria"][0]["passed"] = not doc["criteria"][0]["passed"]
            return "/criteria/0/passed"
        refs, ptr = self.altered_references(flip)
        out = self.replay(self.reg["skqd.gate.E2"], references_dir=str(refs))
        self.assertEqual(out["status"], "DIFFERENT")
        self.assertEqual([d["path"] for d in out["comparisons"][0]["differences"]], [ptr])
        self.assertEqual(self.last_record()["record"]["status"], "DIFFERENT")

    def test_missing_reference_is_not_equal(self):
        refs = self.tmp / "empty_refs"
        refs.mkdir()
        out = self.replay(self.reg["skqd.gate.E2"], references_dir=str(refs))
        self.assertNotEqual(out["status"], "EQUAL")
        self.assertNotEqual(self.last_record()["record"]["status"], "EQUAL")

    def test_undeclared_volatile_key_is_reported(self):
        task = copy.deepcopy(self.reg["skqd.gate.E2"])
        task["outputs"][0]["volatile"] = ["/environment"]              # /runtime_s no longer declared
        out = self.replay(task)
        self.assertEqual(out["status"], "DIFFERENT")
        self.assertEqual([d["path"] for d in out["comparisons"][0]["differences"]], ["/runtime_s"])

    def test_cpu_limit_is_enforced_on_the_gate(self):
        task = copy.deepcopy(self.reg["skqd.gate.E3"])
        task["cost"]["cpu_seconds"] = 2                                 # the gate needs about 10 s
        out = self.replay(task)
        self.assertEqual(out["status"], "KILLED_CPU")
        self.assertEqual(out["comparisons"], [])
        rec = self.last_record()["record"]
        self.assertEqual(rec["status"], "KILLED_CPU")
        self.assertLessEqual(rec["run"]["cpu_seconds"], 2 + 1.5)

    def test_long_run_is_refused_without_signature(self):
        task = copy.deepcopy(self.reg["skqd.gate.E2"])
        task["cost"]["cpu_seconds"] = 121
        approvals = self.tmp / "approvals"
        approvals.mkdir()
        signers = self.tmp / "allowed_signers"
        signers.write_text("")
        out = self.replay(task, approvals_dir=str(approvals), allowed_signers=str(signers))
        self.assertEqual(out["status"], "REFUSED")
        self.assertEqual(out["refused_by"], "guard")
        self.assertTrue(out["reason"])
        self.assertEqual(self.last_record()["record"]["status"], "REFUSED")
        self.assertEqual(out["comparisons"], [])
        self.assertFalse(os.path.exists(os.path.join(out.get("run_dir") or str(self.tmp / "none"),
                                                     "validation", "E2.json")))


class TestReplayCommandLine(unittest.TestCase):
    def test_one_command_replays_a_gate(self):
        tmp = tmpdir(self)
        before = clone_state()
        p = subprocess.run([PY, "-I", "-B", str(CONDUCTOR), "replay", "skqd.gate.CS", "--runs-dir", str(tmp / "runs"),
                            "--ledger", str(tmp / "ledger.jsonl"), "--wait-seconds", "0"], capture_output=True,
                           text=True, timeout=300)
        self.assertIn(p.returncode, (0, 1), p.stderr)                   # 2 would be a tool error
        out = json.loads(p.stdout)
        if out["status"] == "REFUSED" and out.get("refused_by") in ("memory", "cores"):
            self.fail(f"MACHINE BUSY, NOT A CODE DEFECT - wait and run this test again: {out.get('reason')}")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(out["status"], "EQUAL")
        self.assertIn("EQUAL", p.stdout)
        self.assertEqual(clone_state(), before)
        led = api("ledger").Ledger(str(tmp / "ledger.jsonl"))
        led.verify()
        self.assertEqual(led.entries()[-1]["record"]["task"], "skqd.gate.CS")


if __name__ == "__main__":
    unittest.main()
