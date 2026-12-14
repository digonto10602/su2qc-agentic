"""M3 acceptance, step 3.4: stage 11, the hardware job is PREPARED and waits for the owner's signature
(engine/stages/hardware.py).  Standard library only.  NOTHING IS SUBMITTED TO ANY VENDOR, by any test or by the
stage: no network module is imported, the vendor's submission script of the clone is never a command.

Kickoff rules 6 and 7: a job that costs money needs the owner's signature; the owner has not provided a signing
key yet, so in the real project every such task stays REFUSED.  The signed path is tested with a TEST key that
is generated inside the test's scratch folder (`ssh-keygen -f <file in that folder>`; `~/.ssh` and the project's
`owner/` folder are never touched) and handed to the pipeline through `approvals_dir` and `allowed_signers`.

The package is a set of files in the run folder: the circuit list with the hashes of the stored circuit files,
the shot plan, the cost estimate in seconds of device time, and the text of the command the owner would run.
All numbers are copies of stored files of the clone (data/hardware/H0_2x2_prep).
"""
import os
import unittest
from pathlib import Path

import _m3util as u
from _m3util import IBM_COUNTS, IBM_PREP, ROOT, api, load, m1, sha256_file, tmpdir, vendor_request

TEXT = "PREPARED, NOT SUBMITTED"


def owner_folder(test, signed_for=None, key_listed=True):
    """A made-up owner folder: (approvals_dir, allowed_signers).  `signed_for` = (task name, task sha256)."""
    tmp = tmpdir(test)
    approvals = tmp / "approvals"
    approvals.mkdir()
    (tmp / "keys").mkdir()
    key, pub = m1.make_keypair(tmp / "keys")
    other_key, other_pub = m1.make_keypair(tmp / "keys", name="otherkey")
    signers = m1.write_allowed_signers(tmp / "allowed_signers", [pub if key_listed else other_pub])
    if signed_for:
        m1.write_approval(approvals, "paid-task", signed_for[0], signed_for[1], key=key)
    return str(approvals), str(signers)


def stage11(test, approvals, signers, stop_after=11):
    out, tmp = u.run_pipeline(test, vendor_request("ibm"), first_stage=11, stop_after=stop_after,
                              approvals_dir=approvals, allowed_signers=signers)
    return out, tmp, out["stages"][0]


def registered(name):
    R, _, tasks = u.registry()
    return R, tasks[name]


class TestWithoutSignature(unittest.TestCase):
    def test_prepared_and_refused(self):
        out, tmp, stage = stage11(self, *owner_folder(self))
        self.assertEqual((stage["stage"], stage["status"]), (11, "PREPARED"), stage["why"])
        self.assertIn("signature", stage["why"])
        result = stage["result"]
        self.assertEqual((result["submitted"], result["signature"], result["status_text"]), (False, "missing", TEXT))
        self.assertEqual((result["task"]["status"], result["task"]["refused_by"]), ("REFUSED", "guard"))
        record = u.ledger_records(tmp / "ledger.jsonl")[result["task"]["ledger_seq"]]
        self.assertEqual((record["status"], record["refused_by"]), ("REFUSED", "guard"))
        self.assertEqual(out["prepared_not_run"], [11])
        self.assertEqual(u.cli("lookup", self.request_file()).returncode, 0)

    def request_file(self):
        path = tmpdir(self) / "request.json"
        u.dump(vendor_request("ibm"), path)
        return path

    def test_package_is_a_copy_of_the_stored_plan(self):
        _, _, stage = stage11(self, *owner_folder(self))
        package = stage["result"]["package"]
        index, plan = u.ibm_index(), load(IBM_PREP / "shot_plan.json")
        self.assertEqual({c["id"]: c["sha256"] for c in package["circuits"]},
                         {c["id"]: c["qpy_gz_sha256"] for c in index["circuits"]})
        for c in package["circuits"]:                # the hashes are those of the files, read now
            self.assertEqual(sha256_file(IBM_PREP / "circuits" / Path(c["file"]).name), c["sha256"])
        self.assertEqual(package["shots"]["by_circuit"], plan["shots_by_circuit"])
        self.assertEqual(package["shots"]["calibration_shots"], plan["calibration_shots"])
        self.assertEqual(package["cost"], {"kind": "qpu-seconds", "max_spend": plan["cap_s"],
                                           "estimate_s": plan["plan_total_execution_s"],
                                           "source": "data/hardware/H0_2x2_prep/shot_plan.json"})
        files = package["files"]
        self.assertTrue(files)
        for name, digest in files.items():
            path = Path(package["dir"]) / name
            self.assertEqual(sha256_file(path), digest, name)
            text = path.read_text()
            self.assertNotIn("account_check", text, name)        # kickoff rule 3: account files are never copied
            self.assertNotIn("remaining_s", text, name)
            self.assertNotIn(u.HOME_PREFIX, text, name)
        self.assertTrue(any(TEXT in (Path(package["dir"]) / name).read_text() for name in files))
        self.assertFalse([name for name in os.listdir(package["dir"]) if "account" in name])

    def test_the_task_is_a_paid_task_that_cannot_submit(self):
        _, tmp, stage = stage11(self, *owner_folder(self))
        R, task = registered(stage["result"]["task"]["task"])
        plan = load(IBM_PREP / "shot_plan.json")
        self.assertEqual((task["cost"]["kind"], task["cost"]["max_spend"]), ("qpu-seconds", plan["cap_s"]))
        scripts = [part for part in task["command"] if part.endswith(".py")]
        self.assertTrue(scripts)
        for part in task["command"]:
            for word in ("h0_submit", "quantinuum_submit", "--backend", "sbatch", "srun", "curl", "http"):
                self.assertNotIn(word, part)
        for script in scripts:
            path = ROOT / script
            self.assertTrue(path.is_file() and script.startswith("projects/"), script)
            used = u.imported_modules(path)
            self.assertEqual(used & u.NETWORK_MODULES, set(), script)
            self.assertFalse({"subprocess", "qiskit", "cudaq"} & used, script)
        self.assertEqual(u.imported_modules(ROOT / "engine" / "stages" / "hardware.py") & u.NETWORK_MODULES, set())
        for seq, record in u.ledger_records(tmp / "ledger.jsonl").items():
            self.assertNotIn("submit", str(record.get("command", "")), seq)

    def test_a_signature_by_another_key_or_for_another_task_changes_nothing(self):
        _, _, first = stage11(self, *owner_folder(self))
        R, task = registered(first["result"]["task"]["task"])
        other_key = owner_folder(self, signed_for=(task["name"], R.task_sha256(task)), key_listed=False)
        self.assertEqual(stage11(self, *other_key)[2]["status"], "PREPARED")
        bigger = dict(task, cost=dict(task["cost"], max_spend=task["cost"]["max_spend"] * 2))
        other_task = owner_folder(self, signed_for=(task["name"], R.task_sha256(bigger)))
        self.assertEqual(stage11(self, *other_task)[2]["status"], "PREPARED")


class TestWithATestSignature(unittest.TestCase):
    def test_signed_dry_run_passes_the_guard_and_still_submits_nothing(self):
        _, _, first = stage11(self, *owner_folder(self))
        R, task = registered(first["result"]["task"]["task"])
        out, tmp, stage = stage11(self, *owner_folder(self, signed_for=(task["name"], R.task_sha256(task))))
        self.assertEqual((stage["stage"], stage["status"]), (11, "DONE"), stage["why"])
        result = stage["result"]
        self.assertEqual((result["submitted"], result["signature"], result["status_text"]), (False, "valid", TEXT))
        self.assertNotEqual(result["task"]["status"], "REFUSED")
        self.assertIsNone(result["task"]["refused_by"])
        record = u.ledger_records(tmp / "ledger.jsonl")[result["task"]["ledger_seq"]]
        self.assertEqual(record["task_sha256"], R.task_sha256(task))
        self.assertEqual(out["prepared_not_run"], [11])              # a dry run is still not a hardware run
        produced = load(result["dry_run"])
        self.assertIs(produced["submitted"], False)
        self.assertEqual(produced["n_circuits"], len(u.ibm_index()["circuits"]))


class TestAfterStage11(unittest.TestCase):
    def test_the_pipeline_goes_on_with_the_stored_counts_and_says_so(self):
        """NEEDS THE PHYSICS ENVIRONMENT `coding` (stage 12 replays two analyses, about 7 s of CPU)."""
        out, _, stage = stage11(self, *owner_folder(self), stop_after=12)
        self.assertEqual([(s["stage"], s["status"]) for s in out["stages"]], [(11, "PREPARED"), (12, "DONE")],
                         out["stopped_because"])
        source = out["stages"][1]["result"]["counts_source"]
        self.assertEqual(source["kind"], "stored")
        self.assertEqual(source["path"], "data/hardware/H0_2x2_ibm_kingston/counts")
        self.assertEqual(source["n_files"], len(list(IBM_COUNTS.glob("*.json"))))
        self.assertIn("stored", out["answer"])


if __name__ == "__main__":
    unittest.main()
