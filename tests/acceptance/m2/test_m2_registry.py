"""M2 acceptance, registry rules folded in from milestone 1 (engine/registry.py).  Standard library only.

 - Volatile keys against the reference (audit 001 N3; docs/METHODS.md 1.2): a pointer is refused if the subtree it
   removes from the stored reference holds a flag (true/false), a verdict word (PASS, FAIL, PASSED, FAILED, STOP as
   a whole text value, any case) or a key named status, gate, criteria or passed.
 - Command rule (follow-up 1.5b of reports/tests/006; docs/METHODS.md 2.7): a task command is
   {python} [options from a short list] <script that is a declared input> [arguments of the script].
   Inline code cannot be written in any spelling, and a script's own option "-c" is no longer refused.
 - Seed ranges (audits 001 N1, 002 note 3; docs/METHODS.md 2.1): a seed is {name, value, where} or, for a run of
   consecutive seeds, {name, first, count, where}.
 - New optional task fields of milestone 2: untracked_inputs, project_inputs, parameters.
"""
import copy
import re
import unittest

from _m2util import CLONE_SKQD, ROOT, api, load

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


def variant(**changes):
    t = copy.deepcopy(GOOD)
    t.update(changes)
    return t


class Case(unittest.TestCase):
    def validate(self, task):
        api("registry").validate_task(task, environments=ENVS)

    def refused(self, task, msg=None):
        with self.assertRaises(api("registry").RegistryError, msg=msg):
            self.validate(task)


class TestVolatileAgainstReference(Case):
    DOC = {"status": "PASS", "runtime_s": 1.5,
           "environment": {"python": "3.12.1", "cpu_count": 12, "threads": {"OMP": "1"}, "zero": 0, "one": 1},
           "summary": {"note": "fine", "verdict": "FAIL"},
           "a": {"passed": True},
           "b": {"deep": [{"x": 1.0}, {"flag": False}]},
           "c": {"criteria": [1, 2]},
           "d": {"text": "the gate did not pass"},
           "e": [{"t": 1.0, "label": " pass "}, {"t": 2.0, "label": "ok"}],
           "data": {"timing": {"build": [3, 0.25], "run": [4, 0.5]}}}

    def offenders(self, pointers, doc=None):
        return api("registry").volatile_offenders(pointers, self.DOC if doc is None else doc)

    def test_run_metadata_may_be_volatile(self):
        self.assertEqual(self.offenders(["/runtime_s", "/environment", "/data/timing/*/1", "/d", "/absent", "/e/1"]), [])

    def test_flags_words_and_verdict_keys_are_found_at_any_depth(self):
        self.assertEqual(self.offenders(["/a"]), ["/a/passed"])
        self.assertEqual(self.offenders(["/summary"]), ["/summary/verdict"])
        self.assertEqual(self.offenders(["/b"]), ["/b/deep/1/flag"])
        self.assertEqual(self.offenders(["/b/deep/*"]), ["/b/deep/1/flag"])
        self.assertEqual(self.offenders(["/c"]), ["/c/criteria"])
        self.assertEqual(self.offenders(["/e"]), ["/e/0/label"])            # " pass " is a verdict word, "ok" is not
        self.assertEqual(self.offenders(["/e/*/label"]), ["/e/0/label"])
        self.assertEqual(self.offenders(["/runtime_s", "/b", "/a", "/environment"]), ["/a/passed", "/b/deep/1/flag"])

    def test_integers_are_not_flags(self):
        self.assertEqual(self.offenders(["/environment/zero", "/environment/one"]), [])
        self.assertEqual(self.offenders(["/x"], {"x": True}), ["/x"])
        self.assertEqual(self.offenders(["/x"], {"x": "Failed"}), ["/x"])
        self.assertEqual(self.offenders(["/x"], {"x": "passing"}), [])
        self.assertEqual(self.offenders(["/x"], {"x": None}), [])

    def test_registered_tasks_hide_nothing(self):
        R = api("registry")
        envs = R.load_environments(str(ROOT / "projects" / "environments.json"))
        registry = R.load_registry(str(ROOT / "projects" / "su2qc-skqd" / "registry"), environments=envs)
        checked = 0
        for name, task in registry.items():
            for output in task["outputs"]:
                reference = CLONE_SKQD / output["reference"]
                if output["compare"] == "json" and reference.is_file():
                    self.assertEqual(R.volatile_offenders(output["volatile"], load(reference)), [], name)
                    checked += 1
        self.assertGreaterEqual(checked, 8)


class TestCommandRule(Case):
    def test_script_options_belong_to_the_script(self):
        self.validate(variant(command=["{python}", "scripts/gate_E2.py", "-c", "cfg.json"]))     # was refused in M1
        self.validate(variant(command=["{python}", "scripts/gate_E2.py", "--model", "2", "-m", "x", "-e", "y"]))
        self.validate(variant(command=["{python}", "-B", "-I", "scripts/gate_E2.py"]))
        self.validate(variant(command=["{python}", "-u", "scripts/gate_E2.py"]))
        self.validate(variant(inputs=["src", "scripts"], command=["{python}", "scripts/gate_E2.py"]))   # inside a declared folder

    def test_inline_code_in_any_spelling_is_refused(self):
        for command in (["{python}", "-c", "print(1)"], ["{python}", "-Ic", "print(1)"], ["{python}", "-Bc", "print(1)"],
                        ["{python}", "-Sc", "print(1)"], ["{python}", "-cprint(1)"], ["{python}", "-I", "-c", "print(1)"],
                        ["{python}", "-"], ["{python}"], ["{python}", "-m", "http.server"],
                        ["{python}", "-X", "importtime", "scripts/gate_E2.py"], ["{python}", "-W", "ignore", "-c", "1"],
                        ["env", "python", "-c", "print(1)"], ["env", "python", "scripts/gate_E2.py"],
                        ["uv", "run", "python", "-c", "print(1)"], ["perl", "-e", "print 1"], ["node", "-e", "1"],
                        ["python3", "scripts/gate_E2.py"], ["/usr/bin/python3", "scripts/gate_E2.py"],
                        ["scripts/gate_E2.py"], ["{python}", "{python}", "scripts/gate_E2.py"]):
            self.refused(variant(command=command), repr(command))

    def test_the_script_must_be_a_declared_input(self):
        self.refused(variant(command=["{python}", "scripts/gate_E3.py"]))                         # not in inputs
        self.refused(variant(command=["{python}", "scripts/../scripts/gate_E2.py"]))
        self.refused(variant(command=["{python}", "/tmp/x.py"]))
        self.refused(variant(command=["{python}", "src/skqd"]))                                   # a folder is not a script
        self.refused(variant(inputs=["src/skqd", "scripts/gate_E2"], command=["{python}", "scripts/gate_E2.py"]))
        self.validate(variant(inputs=["src/skqd", "scripts/gate_E3.py"], command=["{python}", "scripts/gate_E3.py"]))

    def test_registered_tasks_still_load(self):
        R = api("registry")
        envs = R.load_environments(str(ROOT / "projects" / "environments.json"))
        registry = R.load_registry(str(ROOT / "projects" / "su2qc-skqd" / "registry"), environments=envs)
        for name in ("skqd.gate.E2", "skqd.gate.CS", "skqd.gate.E3", "skqd.gate.L3", "skqd.gate.L2",
                     "skqd.gate.CV_2x2_info", "skqd.gate.H0_dryrun", "skqd.gate.H0_model",
                     "skqd.gate.E1", "skqd.check.local_terms"):      # the last two are registered in milestone 2
            self.assertIn(name, registry)
            self.assertEqual(registry[name]["command"][0], "{python}")
        # gate E1 is registered so that its job file can be prepared; it is a long run and stays behind the owner's
        # long-run approval (CPU time recorded in its stored result, work/su2qc-skqd/validation/E1.json)
        recorded = load(CLONE_SKQD / "validation" / "E1.json")["runtime_s"]
        self.assertGreater(recorded, 120)                                   # premise
        self.assertGreaterEqual(registry["skqd.gate.E1"]["cost"]["cpu_seconds"], recorded)
        self.assertEqual(registry["skqd.gate.E1"]["cost"]["kind"], "none")


class TestSeedRanges(Case):
    def test_range_form(self):
        self.validate(variant(seeds=[{"name": "draws", "first": 2030, "count": 20, "where": "scripts/x.py:1"}]))
        self.validate(variant(seeds=[{"name": "one", "value": 7, "where": "a"},
                                     {"name": "many", "first": 23, "count": 200, "where": "b"}]))
        for bad in ({"name": "r", "first": 23, "where": "b"}, {"name": "r", "count": 200, "where": "b"},
                    {"name": "r", "first": 23, "count": 200, "value": 23, "where": "b"},
                    {"name": "r", "first": 23, "count": 1, "where": "b"}, {"name": "r", "first": 23, "count": 0, "where": "b"},
                    {"name": "r", "first": 23.0, "count": 200, "where": "b"}, {"name": "r", "first": 23, "count": 2.0, "where": "b"},
                    {"name": "r", "first": True, "count": 200, "where": "b"}, {"name": "r", "first": 23, "count": 200},
                    {"name": "r", "first": 23, "count": 200, "where": "b", "step": 2}):
            self.refused(variant(seeds=[bad]), repr(bad))

    def test_expand(self):
        R = api("registry")
        self.assertEqual(R.seed_values({"name": "one", "value": 7, "where": "a"}), [7])
        self.assertEqual(R.seed_values({"name": "many", "first": 23, "count": 4, "where": "b"}), [23, 24, 25, 26])

    def test_cv_task_states_its_two_seed_ranges_as_ranges(self):
        """The ranges are read from the stored result of the gate: the list of draw seeds and the text 'A..B' of the
        random-baseline seeds (work/su2qc-skqd/validation/CV_2x2_info.json)."""
        stored = load(CLONE_SKQD / "validation" / "CV_2x2_info.json")
        found = {}

        def walk(x):
            if isinstance(x, dict):
                for k, v in x.items():
                    if k == "draw_seeds" and isinstance(v, list):
                        found["draw"] = sorted({d["seed"] if isinstance(d, dict) else d for d in v})
                    elif k == "random_seeds" and isinstance(v, str):
                        a, b = map(int, re.match(r"(\d+)\.\.(\d+)", v).groups())
                        found["random"] = list(range(a, b + 1))
                    walk(v)
            elif isinstance(x, list):
                for v in x:
                    walk(v)
        walk(stored)
        self.assertEqual(sorted(found), ["draw", "random"])                 # premise: both are recorded in the result
        for values in found.values():
            self.assertEqual(values, list(range(values[0], values[0] + len(values))))   # premise: consecutive
        R = api("registry")
        envs = R.load_environments(str(ROOT / "projects" / "environments.json"))
        task = R.load_registry(str(ROOT / "projects" / "su2qc-skqd" / "registry"), environments=envs)["skqd.gate.CV_2x2_info"]
        ranges = sorted((s["first"], s["count"]) for s in task["seeds"] if "first" in s)
        self.assertEqual(ranges, sorted((v[0], len(v)) for v in found.values()))
        self.assertEqual(sorted(sum((R.seed_values(s) for s in task["seeds"]), [])), sorted(found["draw"] + found["random"]))


class TestNewTaskFields(Case):
    def test_untracked_and_project_inputs_and_parameters(self):
        t = variant(untracked_inputs=["ladder_2x5_2x6_v1/src/l56"],
                    project_inputs=["projects/su2qc-skqd/scripts/local_term_check.py"],
                    parameters={"Lx": {"type": "integer", "min": 3, "max": 8}},
                    command=["{python}", "projects/su2qc-skqd/scripts/local_term_check.py", "--lx", "{Lx}"],
                    check={"type": "verifier"})
        self.validate(t)
        self.refused(dict(t, untracked_inputs=["../outside"]))
        self.refused(dict(t, untracked_inputs="ladder_2x5_2x6_v1/src/l56"))
        self.refused(dict(t, project_inputs=["/etc/passwd"]))
        self.refused(dict(t, project_inputs=["owner/allowed_signers"]))      # protected places are not task inputs
        self.refused(dict(t, project_inputs=["tests/acceptance/m2/_m2util.py"]))
        self.refused(dict(t, parameters={"Lx": {"type": "text"}}))           # only bounded integers in milestone 2
        self.refused(dict(t, parameters={"Lx": {"type": "integer", "min": 3}}))
        self.refused(dict(t, parameters={"Lx": {"type": "integer", "min": 9, "max": 8}}))
        self.refused(dict(t, command=["{python}", "projects/su2qc-skqd/scripts/local_term_check.py", "--lx", "{Ly}"]))
        self.refused(dict(t, command=["{python}", "projects/su2qc-skqd/scripts/other.py", "--lx", "{Lx}"]))

    def test_task_hash_covers_the_new_fields(self):
        R = api("registry")
        t = variant(parameters={"Lx": {"type": "integer", "min": 3, "max": 8}},
                    command=["{python}", "scripts/gate_E2.py", "{Lx}"])
        self.validate(t)
        u = copy.deepcopy(t)
        u["parameters"]["Lx"]["max"] = 9
        self.assertNotEqual(R.task_sha256(t), R.task_sha256(u))

    def test_local_term_check_task_is_registered(self):
        R = api("registry")
        envs = R.load_environments(str(ROOT / "projects" / "environments.json"))
        task = R.load_registry(str(ROOT / "projects" / "su2qc-skqd" / "registry"), environments=envs)["skqd.check.local_terms"]
        self.assertEqual(task["environment"], "coding")
        self.assertEqual(task["check"], {"type": "verifier"})
        self.assertLessEqual(task["cost"]["cpu_seconds"], 120)
        self.assertLessEqual(task["cost"]["mem_bytes"], 1 << 30)
        self.assertEqual(task["cost"]["cores"], 1)
        self.assertIn("Lx", task["parameters"])
        self.assertTrue(any(p.startswith("ladder_2x5_2x6_v1/src") for p in task["untracked_inputs"]))
        for p in task["project_inputs"]:
            self.assertTrue((ROOT / p).is_file(), p)
        self.assertIn(task["command"][1], task["project_inputs"])
        self.assertEqual(task["env"]["OMP_NUM_THREADS"], "1")


if __name__ == "__main__":
    unittest.main()
