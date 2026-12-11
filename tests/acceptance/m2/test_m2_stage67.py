"""M2 acceptance, step 2.6: stages 6 and 7 on 2x2 - the registered small gates run as tasks of a request, and the
job files of the longer runs are prepared, not run (engine/pipeline.py, engine/stages/jobs.py).

TestPipelineThroughStage7 NEEDS THE PHYSICS ENVIRONMENT `coding` (read-only): it replays the gates L2, E2, CS and E3
once, about 35 s of CPU in one test (measured by the tester on 2026-12-10, reports/benchmarks/001: 3.1 + 4.8 + 4.0 +
21.3 s at load 13).  TestJobFiles is standard library only.

Kickoff B.6-7: "run tests locally and prepare HPC jobs; correctness by the existing physics tests"; rule 6: no
submission to anything.  Job-file rule (docs/METHODS.md section 9): a Slurm batch script as text, with
--time = the task's CPU limit rounded up to whole minutes (HH:MM:SS), --mem = the task's memory limit in MiB
rounded up, --cpus-per-task = the task's cores; no account, no queue, never passed to sbatch.
"""
import math
import os
import re
import stat
import unittest

from _m2util import BUSY, ROOT, api, clone_status, ladder_request, load, sha256_file, tmpdir

STAGE7 = {"skqd.gate.E2", "skqd.gate.CS", "skqd.gate.E3"}        # plan 001 row 2.6
STAGE6 = {"skqd.gate.L2"}

TASK = {"name": "demo.long", "stage": 7, "repo": "su2qc-skqd", "command": ["{python}", "scripts/gate_E1.py", "--full"],
        "environment": "coding", "inputs": ["src", "scripts/gate_E1.py"],
        "outputs": [{"path": "validation/E1.json", "compare": "json", "volatile": ["/runtime_s"], "reference": "validation/E1.json"}],
        "seeds": [], "env": {"OMP_NUM_THREADS": "1", "RAYON_NUM_THREADS": "2"},
        "cost": {"kind": "none", "cpu_seconds": 2135, "mem_bytes": 3 * (1 << 30) + 1, "cores": 2},
        "check": {"type": "equal-to-reference"}}


def slurm_time(cpu_seconds):
    minutes = math.ceil(cpu_seconds / 60)
    return f"{minutes // 60:02d}:{minutes % 60:02d}:00"


class TestJobFiles(unittest.TestCase):
    def test_time_format(self):
        J = api("stages.jobs")
        for cpu in (1, 59, 60, 61, 121, 427, 3600, 3601, 13428, 86400, 90000):
            self.assertEqual(J.slurm_time(cpu), slurm_time(cpu), cpu)
            self.assertRegex(J.slurm_time(cpu), r"^\d{2,}:[0-5]\d:00$")
        for bad in (0, -5, "60", None, float("nan"), True):
            with self.assertRaises((ValueError, TypeError), msg=repr(bad)):
                J.slurm_time(bad)

    def test_job_file_text(self):
        J, R = api("stages.jobs"), api("registry")
        text = J.job_file(TASK)
        lines = text.splitlines()
        self.assertEqual(lines[0], "#!/bin/bash")
        sbatch = [l for l in lines if l.startswith("#SBATCH")]
        self.assertIn(f"#SBATCH --time={slurm_time(TASK['cost']['cpu_seconds'])}", sbatch)
        self.assertIn(f"#SBATCH --mem={math.ceil(TASK['cost']['mem_bytes'] / (1 << 20))}M", sbatch)
        self.assertIn(f"#SBATCH --cpus-per-task={TASK['cost']['cores']}", sbatch)
        self.assertIn("#SBATCH --nodes=1", sbatch)
        self.assertIn("#SBATCH --job-name=demo.long", sbatch)
        # nothing that belongs to the owner's account is written, and nothing is submitted
        self.assertFalse([l for l in sbatch if re.search(r"--(account|qos|partition|constraint|mail-user)\b", l)], sbatch)
        self.assertIn("PREPARED, NOT SUBMITTED", text)
        self.assertIn(R.task_sha256(TASK), text)                            # the approval binds to exactly this task
        self.assertIn("long-run", text)
        body = [l for l in lines if l and not l.startswith("#")]
        self.assertIn("export OMP_NUM_THREADS=1", body)
        self.assertIn("export RAYON_NUM_THREADS=2", body)
        self.assertIn("export PYTHONDONTWRITEBYTECODE=1", body)
        self.assertTrue(any(l.endswith("scripts/gate_E1.py --full") for l in body), body)
        self.assertFalse(any(re.match(r"\s*(sbatch|srun|salloc|qsub)\b", l) for l in body), body)
        self.assertNotIn(os.path.expanduser("~"), text)                     # no path of this machine in a job file
        self.assertEqual(J.job_file(TASK), text)                            # deterministic: no date, no host name

    def test_prepare_writes_text_files_and_submits_nothing(self):
        J = api("stages.jobs")
        tmp = tmpdir(self)
        # a fake sbatch first on PATH: if anything calls it, a marker file appears
        fake_bin = tmp / "bin"
        fake_bin.mkdir()
        marker = tmp / "sbatch-was-called"
        for tool in ("sbatch", "srun", "qsub"):
            (fake_bin / tool).write_text(f"#!/bin/sh\ntouch '{marker}'\n")
            (fake_bin / tool).chmod(0o755)
        old = os.environ["PATH"]
        os.environ["PATH"] = f"{fake_bin}{os.pathsep}{old}"
        try:
            out = J.prepare([TASK], str(tmp / "jobs"))
        finally:
            os.environ["PATH"] = old
        self.assertFalse(marker.exists(), "a job was submitted")
        self.assertEqual(len(out), 1)
        job = out[0]
        self.assertEqual(job["task"], "demo.long")
        self.assertIs(job["submitted"], False)
        self.assertEqual(job["needs"], "long-run approval")
        self.assertEqual(job["task_sha256"], api("registry").task_sha256(TASK))
        self.assertEqual((job["time"], job["cpus"]), (slurm_time(TASK["cost"]["cpu_seconds"]), TASK["cost"]["cores"]))
        self.assertEqual(open(job["path"]).read(), J.job_file(TASK))
        self.assertEqual(job["sha256"], sha256_file(job["path"]))
        self.assertTrue(os.path.realpath(job["path"]).startswith(os.path.realpath(tmp / "jobs") + os.sep))
        self.assertFalse(os.stat(job["path"]).st_mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH))   # text, not a program


class TestPipelineThroughStage7(unittest.TestCase):
    def test_2x2_request_runs_its_gates_and_prepares_job_files(self):
        tmp = tmpdir(self)
        before = clone_status()
        fake_bin = tmp / "bin"
        fake_bin.mkdir()
        marker = tmp / "sbatch-was-called"
        (fake_bin / "sbatch").write_text(f"#!/bin/sh\ntouch '{marker}'\n")
        (fake_bin / "sbatch").chmod(0o755)
        old = os.environ["PATH"]
        os.environ["PATH"] = f"{fake_bin}{os.pathsep}{old}"
        try:
            out = api("pipeline").run(ladder_request(2), project_root=str(ROOT), runs_dir=str(tmp / "runs"),
                                      ledger_path=str(tmp / "ledger.jsonl"), wait_seconds=60)
        finally:
            os.environ["PATH"] = old
        self.assertEqual(clone_status(), before, "the pipeline changed the clone")
        self.assertFalse(marker.exists(), "a job was submitted")
        by_stage = {s["stage"]: s for s in out["stages"]}
        for s in out["stages"]:
            if s["status"] == "WAIT":
                self.fail(f"{BUSY} - wait and run this test again: {s['why']}")
        tasks = [t for n in (6, 7) if n in by_stage and by_stage[n]["result"] for t in by_stage[n]["result"]["tasks"]]
        for t in tasks:
            if t["status"] == "REFUSED" and t.get("refused_by") in ("memory", "cores"):
                self.fail(f"{BUSY} - wait and run this test again: {t.get('reason')}")
        self.assertEqual(sorted(by_stage), [0, 1, 2, 3, 4, 5, 6, 7])
        self.assertEqual([s["status"] for s in out["stages"]], ["DONE"] * 4 + ["SKIPPED"] + ["DONE"] * 3, out["stopped_because"])
        self.assertEqual(out["furthest_stage_done"], 7)
        self.assertIn("stage 8", out["stopped_because"])                    # built in milestone 3

        s6, s7 = by_stage[6]["result"], by_stage[7]["result"]
        self.assertTrue(STAGE6 <= {t["task"] for t in s6["tasks"]}, s6["tasks"])
        self.assertTrue(STAGE7 <= {t["task"] for t in s7["tasks"]}, s7["tasks"])
        led = api("ledger").Ledger(str(tmp / "ledger.jsonl"))
        led.verify()
        entries = {e["seq"]: e["record"] for e in led.entries()}
        R = api("registry")
        envs = R.load_environments(str(ROOT / "projects" / "environments.json"))
        registry = R.load_registry(str(ROOT / "projects" / "su2qc-skqd" / "registry"), environments=envs)
        for t in s6["tasks"] + s7["tasks"]:
            self.assertEqual(t["status"], "EQUAL", t)
            rec = entries[t["ledger_seq"]]
            self.assertEqual((rec["task"], rec["status"]), (t["task"], "EQUAL"))
            self.assertEqual(rec["request_sha256"], out["request_sha256"])   # the run belongs to this request
            self.assertEqual(rec["task_sha256"], R.task_sha256(registry[t["task"]]))
            self.assertLessEqual(rec["run"]["cpu_seconds"], 120)
        self.assertEqual(entries[out["ledger_seq"]]["task"], "pipeline.run")

        # stage 6 also names the stored verifications of the compressed circuits (audit 001 N4) ...
        cov6 = out["coverage"]["stages"]["6"]
        self.assertEqual(s6["verification_evidence"], cov6["evidence"])
        self.assertTrue(s6["verification_evidence"])
        # ... and prepares, without running or submitting it, a job file for every registered task of this request
        # that is longer than the 2-minute rule
        long_tasks = {n for n, t in registry.items() if t["cost"]["cpu_seconds"] > 120}
        self.assertTrue(long_tasks, "premise of plan 002 step 2.6: at least one long task (gate E1) is registered")
        jobs = {j["task"]: j for j in s6["jobs"]}
        self.assertTrue(jobs)
        self.assertTrue(set(jobs) <= long_tasks)
        for name, job in jobs.items():
            self.assertIs(job["submitted"], False)
            self.assertEqual(job["task_sha256"], R.task_sha256(registry[name]))
            self.assertEqual(open(job["path"]).read(), api("stages.jobs").job_file(registry[name]))
            self.assertTrue(os.path.realpath(job["path"]).startswith(os.path.realpath(out["run_dir"]) + os.sep))
            self.assertNotIn(name, {e["task"] for e in entries.values()})    # prepared only: it never ran
        self.assertEqual(load(out["report_path"])["furthest_stage_done"], 7)


if __name__ == "__main__":
    unittest.main()
