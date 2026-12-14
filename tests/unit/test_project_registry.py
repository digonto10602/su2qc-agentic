"""Unit tests of the shipped project data (step 1.7): projects/environments.json and the su2qc-skqd registry.

Checks beyond the locked acceptance test: the interpreters exist, every input and reference exists in the clone,
the thread counts are pinned in each task, the open owner decisions are marked, and L5 is not registered.
"""
import glob
import os
import unittest

from _util import ROOT
from engine import registry as R

CLONE = ROOT / "work" / "su2qc-skqd"
THREADS = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS")


class TestShippedRegistry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.envs = R.load_environments(str(ROOT / "projects" / "environments.json"))
        cls.reg = R.load_registry(str(ROOT / "projects" / "su2qc-skqd" / "registry"), cls.envs)

    def test_environments(self):
        self.assertEqual(set(self.envs), {"coding", "system"})
        for name, entry in self.envs.items():
            self.assertTrue(os.access(os.path.expanduser(entry["python"]), os.X_OK), f"{name}: {entry['python']}")
            self.assertIs(entry["read_only"], True)
            self.assertEqual(entry["env"]["PYTHONDONTWRITEBYTECODE"], "1")

    def test_tasks_present_and_stable_hashes(self):
        self.assertEqual(sorted(self.reg), ["skqd.check.local_terms", "skqd.gate.CS", "skqd.gate.CV_2x2_info", "skqd.gate.E1", "skqd.gate.E2",
                                            "skqd.gate.E3",
                                            "skqd.gate.H0_dryrun", "skqd.gate.H0_model", "skqd.gate.L2", "skqd.gate.L3",
                                            "skqd.hardware.dry_run", "skqd.sim.aer_split", "skqd.vendor.ibm_rebuild", "skqd.vendor.quantinuum_rebuild"])
        for task in self.reg.values():
            self.assertEqual(R.task_sha256(task), R.task_sha256(dict(reversed(list(task.items())))))

    def test_inputs_and_references_exist_in_the_clone(self):
        for task in self.reg.values():
            for rel in (*task["inputs"], *task.get("untracked_inputs", ())):
                found = glob.glob(str(CLONE / rel)) if "*" in rel else ([str(CLONE / rel)] if (CLONE / rel).exists() else [])
                self.assertTrue(found, f"{task['name']}: input {rel}")
            for rel in task.get("project_inputs", ()):
                self.assertTrue((ROOT / rel).is_file(), f"{task['name']}: project input {rel}")
            if task["check"]["type"] != "verifier":                  # a verifier has no stored reference
                for out in task["outputs"]:
                    self.assertTrue((CLONE / out["reference"]).is_file(), f"{task['name']}: {out['reference']}")
            script = task["command"][1]
            self.assertIn(script, [*task["inputs"], *task.get("project_inputs", ())])

    def test_seeds_match_the_source_lines(self):
        for task in self.reg.values():
            for seed in task["seeds"]:
                path, line = seed["where"].rsplit(":", 1)
                text = (CLONE / path).read_text().splitlines()[int(line) - 1]
                self.assertIn(str(R.seed_values(seed)[0]), text, f"{task['name']}: {seed}")   # first value of a range

    def test_thread_counts_are_pinned(self):
        for task in self.reg.values():
            for var in THREADS:
                self.assertEqual(task["env"][var], "1", task["name"])
        l3 = self.reg["skqd.gate.L3"]
        self.assertEqual(l3["env"]["RAYON_NUM_THREADS"], "2")
        self.assertEqual(l3["expected_returncode"], 1)
        self.assertEqual(l3["cost"]["cores"], 2)
        self.assertIn("owner decision 11.6", l3["notes"])

    def test_e3_volatile_keys_and_side_output(self):
        outs = {o["path"]: o for o in self.reg["skqd.gate.E3"]["outputs"]}
        self.assertEqual(sorted(outs["validation/E3.json"]["volatile"]),
                         ["/data/build_time_s", "/environment", "/runtime_s"])
        self.assertEqual(outs["data/references.json"]["volatile"], [])

    def test_l5_is_not_registered(self):
        self.assertFalse([n for n in self.reg if "L5" in n])


if __name__ == "__main__":
    unittest.main()
