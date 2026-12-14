"""Unit tests of engine/stages/hardware.py and projects/su2qc-skqd/scripts/hardware_dryrun.py (step 3.4) on a tiny
made-up set.  The pipeline behaviour (REFUSED / PREPARED / DONE with a test key) is in test_m3_dryrun.py."""
import hashlib
import json
import os
import subprocess
import unittest

from _util import PY, ROOT, tmpdir
from engine import registry
from engine.stages import hardware as H

SCRIPT = ROOT / "projects" / "su2qc-skqd" / "scripts" / "hardware_dryrun.py"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def make_clone(root, cap=46, tamper=False, drop_circuit=False):
    folder = root / "data" / "hardware" / "H0_2x2_prep"
    (folder / "circuits").mkdir(parents=True)
    entries = []
    for name in ("A", "B"):
        data = f"circuit {name}".encode()
        if not drop_circuit or name != "B":
            (folder / "circuits" / f"{name}.qpy.gz").write_bytes(data + (b"x" if tamper and name == "B" else b""))
        entries.append({"id": name, "qpy": f"{name}.qpy.gz", "qpy_gz_sha256": sha(data)})
    (folder / "index.json").write_text(json.dumps({"circuits": entries, "python": "/opt/x/python"}))
    plan = {"shots_by_circuit": {"A": 10, "B": 20}, "calibration_shots": 5, "cap_s": cap, "plan_total_execution_s": 1.5,
            "n_jobs": 2, "remaining_s": 551.0, "account_check": "data/hardware/H0_2x2_prep/account_check_x.json"}
    (folder / "shot_plan.json").write_text(json.dumps(plan))
    return str(root)


def task(cap=46):
    return {"cost": {"kind": "qpu-seconds", "cpu_seconds": 30, "mem_bytes": 1, "cores": 1, "max_spend": cap}}


class TestBuildPackage(unittest.TestCase):
    def test_package_copies_the_plan_and_leaves_out_the_account_fields(self):
        clone, out = make_clone(tmpdir(self)), tmpdir(self) / "pkg"
        package = H.build_package(clone, out, task())
        self.assertEqual([c["id"] for c in package["circuits"]], ["A", "B"])
        self.assertEqual(package["cost"], {"kind": "qpu-seconds", "max_spend": 46, "estimate_s": 1.5,
                                           "source": "data/hardware/H0_2x2_prep/shot_plan.json"})
        self.assertEqual(package["shots"], {"by_circuit": {"A": 10, "B": 20}, "calibration_shots": 5})
        for name, digest in package["files"].items():
            text = (out / name).read_text()
            self.assertEqual(sha(text.encode()), digest)
            for word in ("remaining_s", "account_check", "551", "/opt/x/python"):
                self.assertNotIn(word, text, name)
        self.assertIn(H.STATUS_TEXT, (out / "STATUS.txt").read_text())

    def test_problems_are_errors_and_write_nothing(self):
        for kw, cap in (({"tamper": True}, 46), ({"drop_circuit": True}, 46), ({}, 47)):
            out = tmpdir(self) / "pkg"
            with self.assertRaises(H.HardwareError, msg=(kw, cap)):
                H.build_package(make_clone(tmpdir(self), **kw), out, task(cap))
            self.assertFalse(out.exists())


class TestDryRunScript(unittest.TestCase):
    def run_script(self, clone):
        done = subprocess.run([PY, "-I", "-B", str(SCRIPT)], cwd=clone, capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        with open(os.path.join(clone, "dry_run.json"), encoding="utf-8") as handle:
            return json.load(handle)

    def test_it_says_submitted_false_and_counts_matching_files(self):
        out = self.run_script(make_clone(tmpdir(self)))
        self.assertEqual((out["submitted"], out["n_circuits"], out["n_matching"]), (False, 2, 2))
        self.assertEqual(out["plan"]["cap_s"], 46)
        self.assertNotIn("remaining_s", json.dumps(out))
        self.assertNotIn("account_check", json.dumps(out))

    def test_a_changed_file_is_not_matching(self):
        out = self.run_script(make_clone(tmpdir(self), tamper=True))
        self.assertEqual((out["n_circuits"], out["n_matching"]), (2, 1))


class TestVerdictAndTask(unittest.TestCase):
    def test_verdict(self):
        path = tmpdir(self) / "d.json"
        circuits = [1, 2]
        for document, ok in (({"submitted": False, "n_circuits": 2, "n_matching": 2}, True),
                             ({"submitted": True, "n_circuits": 2, "n_matching": 2}, False),
                             ({"n_circuits": 2, "n_matching": 2}, False),
                             ({"submitted": False, "n_circuits": 2, "n_matching": 1}, False),
                             ({"submitted": False, "n_circuits": 3, "n_matching": 3}, False)):
            path.write_text(json.dumps(document))
            self.assertEqual(H._verdict(str(path), circuits)[0], ok, document)
        self.assertFalse(H._verdict(str(tmpdir(self) / "missing.json"), circuits)[0])

    def test_the_registered_task_has_the_stored_cap_and_no_submission(self):
        envs = registry.load_environments(str(ROOT / "projects" / "environments.json"))
        registered = registry.load_registry(str(ROOT / "projects" / "su2qc-skqd" / "registry"), envs)[H.TASK]
        plan = json.loads((ROOT / "work" / "su2qc-skqd" / H.PLAN_FILE).read_text())
        self.assertEqual((registered["cost"]["kind"], registered["cost"]["max_spend"]), ("qpu-seconds", plan["cap_s"]))
        self.assertEqual(registered["stage"], 11)
        self.assertEqual(registered["environment"], "system")
        for word in ("h0_submit", "quantinuum_submit", "account_check\"", "sbatch"):
            self.assertNotIn(word, " ".join(registered["command"]))
        self.assertFalse([p for p in registered["inputs"] if "account" in p])


if __name__ == "__main__":
    unittest.main()
