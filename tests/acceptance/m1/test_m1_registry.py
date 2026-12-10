"""M1 acceptance: the task registry (engine/registry.py and projects/su2qc-skqd/registry/).  Standard library only.

Kickoff A: "a registry of every task: command, environment, inputs, outputs, seeds, time and memory cost, and
its check".  A task that leaves one of these out, hides a criterion behind a volatile key, or runs through a shell
string must be refused when the registry is loaded.
"""
import copy
import unittest

from _m1util import CLONE_SKQD, RESOURCES, ROOT, api, configured_cores, dump, load, tmpdir

ENVS = {"coding": {"python": "~/miniforge3/envs/coding/bin/python", "read_only": True},
        "system": {"python": "/usr/bin/python3", "read_only": True}}

GOOD = {
    "name": "skqd.demo", "stage": 7, "repo": "su2qc-skqd",
    "command": ["{python}", "scripts/gate_E2.py"],
    "environment": "coding",
    "inputs": ["src/skqd", "scripts/gate_E2.py"],
    "outputs": [{"path": "validation/E2.json", "compare": "json", "volatile": ["/runtime_s", "/environment"],
                 "reference": "validation/E2.json"}],
    "seeds": [{"name": "rng", "value": 20260914, "where": "scripts/gate_E2.py"}],
    "cost": {"kind": "none", "cpu_seconds": 30, "mem_bytes": 1 << 30, "cores": 1},
    "check": {"type": "equal-to-reference"},
}

M1_TASKS = ("skqd.gate.E2", "skqd.gate.CS", "skqd.gate.E3", "skqd.gate.L3")


def variant(**changes):
    t = copy.deepcopy(GOOD)
    for k, v in changes.items():
        t[k] = v
    return t


class TestValidation(unittest.TestCase):
    def validate(self, task):
        api("registry").validate_task(task, environments=ENVS)

    def refused(self, task, msg=None):
        with self.assertRaises(api("registry").RegistryError, msg=msg):
            self.validate(task)

    def test_complete_task_is_accepted(self):
        self.validate(GOOD)
        self.validate(variant(seeds=[]))                    # deterministic task: the empty list is stated, not omitted
        self.validate(variant(env={"RAYON_NUM_THREADS": "1"}, notes="free text"))
        self.validate(variant(expected_returncode=1))       # a gate whose stored verdict is FAIL exits with 1
        for bad in ("1", 1.0, True, -1, 256, None):
            self.refused(variant(expected_returncode=bad), repr(bad))
        self.refused(variant(env={"OMP_NUM_THREADS": 4}))   # environment values are text
        self.refused(variant(env="OMP_NUM_THREADS=4"))

    def test_every_required_field(self):
        self.assertEqual(set(api("registry").REQUIRED_TASK_FIELDS),
                         {"name", "stage", "repo", "command", "environment", "inputs", "outputs", "seeds", "cost",
                          "check"})
        for field in GOOD:
            t = copy.deepcopy(GOOD)
            del t[field]
            self.refused(t, field)

    def test_unknown_field_is_refused(self):
        self.refused(variant(tolerance=1e-3))
        self.refused(variant(skip_check=True))

    def test_command_is_an_argument_list(self):
        self.refused(variant(command="{python} scripts/gate_E2.py"))
        self.refused(variant(command=[]))
        self.refused(variant(command=["{python}", 5]))
        self.refused(variant(command=["bash", "-c", "python scripts/gate_E2.py > /tmp/x"]))
        self.refused(variant(command=["sh", "-c", "true"]))

    def test_environment_must_be_known(self):
        self.refused(variant(environment="my-new-env"))
        self.refused(variant(environment=""))

    def test_stage_is_one_of_the_fourteen(self):
        for bad in (-1, 14, 7.0, "7", None, True):
            self.refused(variant(stage=bad), repr(bad))
        for good in (0, 13):
            self.validate(variant(stage=good))

    def test_cost_statement(self):
        for missing in ("kind", "cpu_seconds", "mem_bytes", "cores"):
            c = dict(GOOD["cost"])
            del c[missing]
            self.refused(variant(cost=c), missing)
        self.refused(variant(cost=dict(GOOD["cost"], cpu_seconds=0)))
        self.refused(variant(cost=dict(GOOD["cost"], mem_bytes=6 * (1 << 30) + 1)))
        self.refused(variant(cost=dict(GOOD["cost"], cores=5)))
        self.validate(variant(cost=dict(GOOD["cost"], cpu_seconds=600)))     # a long run can be registered;
        #                                                   running it is what needs the owner (test_m1_guards)

    def test_outputs_and_check(self):
        out = GOOD["outputs"][0]
        self.refused(variant(outputs=[]))
        self.refused(variant(outputs=[dict(out, compare="approximately")]))
        self.refused(variant(outputs=[{k: v for k, v in out.items() if k != "volatile"}]))
        self.refused(variant(outputs=[dict(out, path="../outside.json")]))
        self.refused(variant(outputs=[dict(out, path="/abs/validation/E2.json")]))
        self.refused(variant(check={}))
        self.refused(variant(check={"type": "trust-me"}))

    def test_volatile_keys_cannot_hide_a_verdict(self):
        out = GOOD["outputs"][0]
        for ptr in ("/status", "/criteria", "/criteria/*", "/criteria/*/passed", "/criteria/*/value",
                    "/criteria/3/passed", "/criteria/*/threshold", "/criteria/*/name", "", "/", "/*", "/data"):
            self.refused(variant(outputs=[dict(out, volatile=["/runtime_s", ptr])]), repr(ptr))
        self.validate(variant(outputs=[dict(out, volatile=["/runtime_s", "/environment", "/data/build_time_s",
                                                           "/data/timing/*/1"])]))

    def test_inputs(self):
        self.refused(variant(inputs=[]))
        self.refused(variant(inputs=["../su2qc-skqd/src"]))
        self.refused(variant(inputs=["/etc/passwd"]))
        self.refused(variant(inputs="src/skqd"))

    def test_seeds(self):
        self.refused(variant(seeds=None))
        self.refused(variant(seeds=[{"name": "rng"}]))
        self.refused(variant(seeds=[{"name": "rng", "value": "random"}]))
        self.refused(variant(seeds=[{"name": "rng", "value": 1.5}]))

    def test_task_hash(self):
        R = api("registry")
        h = R.task_sha256(GOOD)
        self.assertRegex(h, r"^[0-9a-f]{64}$")
        self.assertEqual(h, R.task_sha256(dict(reversed(list(GOOD.items())))))       # key order does not matter
        self.assertNotEqual(h, R.task_sha256(variant(command=["{python}", "scripts/gate_E3.py"])))
        self.assertNotEqual(h, R.task_sha256(variant(cost=dict(GOOD["cost"], cpu_seconds=31))))


class TestLoading(unittest.TestCase):
    def test_load_directory_and_duplicates(self):
        R = api("registry")
        d = tmpdir(self)
        dump({"tasks": [GOOD, variant(name="skqd.demo2")]}, d / "a.json")
        dump({"tasks": [variant(name="skqd.demo3")]}, d / "b.json")
        reg = R.load_registry(str(d), environments=ENVS)
        self.assertEqual(sorted(reg), ["skqd.demo", "skqd.demo2", "skqd.demo3"])
        self.assertEqual(reg["skqd.demo"], GOOD)
        dump({"tasks": [variant(name="skqd.demo2")]}, d / "c.json")
        with self.assertRaises(R.RegistryError):
            R.load_registry(str(d), environments=ENVS)

    def test_one_bad_task_refuses_the_whole_registry(self):
        R = api("registry")
        d = tmpdir(self)
        bad = variant(name="skqd.bad")
        del bad["check"]
        dump({"tasks": [GOOD, bad]}, d / "a.json")
        with self.assertRaises(R.RegistryError) as ctx:
            R.load_registry(str(d), environments=ENVS)
        self.assertIn("skqd.bad", str(ctx.exception))


class TestProjectRegistry(unittest.TestCase):
    """The registry shipped with milestone 1: the four replay tasks, each pointing at files that exist."""

    def test_m1_replay_tasks_exist_and_point_at_real_files(self):
        R = api("registry")
        envs = R.load_environments(str(ROOT / "projects" / "environments.json"))
        self.assertIn("coding", envs)
        reg = R.load_registry(str(ROOT / "projects" / "su2qc-skqd" / "registry"), environments=envs)
        for name in M1_TASKS:
            self.assertIn(name, reg)
            t = reg[name]
            self.assertEqual(t["repo"], "su2qc-skqd")
            self.assertEqual(t["environment"], "coding")
            self.assertEqual(t["cost"]["kind"], "none")
            self.assertLessEqual(t["cost"]["cpu_seconds"], 120)
            self.assertLessEqual(t["cost"]["cores"], len(configured_cores()))        # fits the machine share
            self.assertLessEqual(t["cost"]["mem_bytes"], load(RESOURCES)["max_total_mem_gib"] * (1 << 30))
            self.assertEqual(t["check"]["type"], "equal-to-reference")
            for rel in t["inputs"]:
                self.assertTrue((CLONE_SKQD / rel).exists(), f"{name}: input {rel}")
            for out in t["outputs"]:
                self.assertTrue((CLONE_SKQD / out["reference"]).is_file(), f"{name}: reference {out['reference']}")
                if out["path"].startswith("validation/"):          # every gate JSON carries these two
                    self.assertIn("/runtime_s", out["volatile"])
                    self.assertIn("/environment", out["volatile"])
        gate = lambda n: reg[n]["outputs"][0]["path"]
        self.assertEqual([gate(n) for n in M1_TASKS],
                         ["validation/E2.json", "validation/CS.json", "validation/E3.json", "validation/L3.json"])
        e3_paths = sorted(o["path"] for o in reg["skqd.gate.E3"]["outputs"])
        self.assertEqual(e3_paths, ["data/references.json", "validation/E3.json"])    # E3 rewrites its own input


if __name__ == "__main__":
    unittest.main()
