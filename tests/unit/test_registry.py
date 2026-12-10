"""Unit tests of engine/registry.py (step 1.5): the closed schema, the volatile-key rule, hashing, loading."""
import copy
import json
import unittest

from _util import tmpdir
from engine import registry as R

ENVS = {"coding": {"python": "/opt/py/bin/python"}, "system": {"python": "/usr/bin/python3"}}

GOOD = {
    "name": "skqd.demo", "stage": 7, "repo": "su2qc-skqd", "command": ["{python}", "scripts/gate.py"],
    "environment": "coding", "inputs": ["src", "scripts/gate.py"],
    "outputs": [{"path": "validation/X.json", "compare": "json", "volatile": ["/runtime_s", "/environment"],
                 "reference": "validation/X.json"}],
    "seeds": [{"name": "rng", "value": 7, "where": "scripts/gate.py:40"}],
    "cost": {"kind": "none", "cpu_seconds": 30, "mem_bytes": 2 ** 30, "cores": 1},
    "check": {"type": "equal-to-reference"},
}


def variant(**changes):
    task = copy.deepcopy(GOOD)
    task.update(changes)
    return task


class Case(unittest.TestCase):
    def ok(self, task):
        R.validate_task(task, ENVS)

    def refused(self, task, why="", contains=None):
        with self.assertRaises(R.RegistryError, msg=why) as caught:
            R.validate_task(task, ENVS)
        if contains:
            self.assertIn(contains, str(caught.exception))
        return str(caught.exception)


class TestSchema(Case):
    def test_good_task_and_optional_fields(self):
        self.ok(GOOD)
        self.ok(variant(env={"RAYON_NUM_THREADS": "2"}, notes="n", description="d", expected_returncode=255))
        self.ok(variant(cost=dict(GOOD["cost"], max_spend=0.5, kind="qpu-seconds")))
        self.ok(variant(cost=dict(GOOD["cost"], cpu_seconds=0.5)))

    def test_error_names_the_task_and_the_problem(self):
        message = self.refused(variant(stage=99))
        self.assertIn("skqd.demo", message)
        self.assertIn("stage", message)
        self.assertIn("None", self.refused([1]))                                # not an object: no name to show

    def test_not_a_dict_and_bad_environment_table(self):
        for bad in (None, [], "task", 5):
            self.refused(bad, repr(bad))
        with self.assertRaises(R.RegistryError):
            R.validate_task(GOOD, ["coding"])

    def test_unknown_and_missing_fields(self):
        for extra in ("tolerance", "skip", "timeout", "Name", "cmd"):
            self.refused(variant(**{extra: 1}), extra, "closed")
        for field in R.REQUIRED_TASK_FIELDS:
            task = copy.deepcopy(GOOD)
            del task[field]
            self.refused(task, field, field)
        for sub, key in (("outputs", "volatile"), ("outputs", "reference")):
            out = dict(GOOD["outputs"][0])
            del out[key]
            self.refused(variant(outputs=[out]), key)
        self.refused(variant(outputs=[dict(GOOD["outputs"][0], extra=1)]), "extra output field")
        self.refused(variant(seeds=[{"name": "a", "value": 1}]), "seed without where")
        self.refused(variant(seeds=[{"name": "a", "value": 1, "where": "x", "extra": 1}]), "extra seed field")
        self.refused(variant(cost=dict(GOOD["cost"], budget=5)), "extra cost field")
        self.refused(variant(check={"type": "equal-to-reference", "tolerance": 1}), "extra check field")

    def test_names(self):
        for bad in ("", " x", "-x", ".x", "a b", "a/b", "x" * 200, None, 5, ["a"]):
            self.refused(variant(name=bad), repr(bad))
        for bad in ("", "a b", None):
            self.refused(variant(repo=bad), repr(bad))
        for good in ("a", "skqd.gate.E2", "t-1_x.y"):
            self.ok(variant(name=good))

    def test_flags_and_floats_are_not_integers(self):
        self.refused(variant(stage=True))
        self.refused(variant(cost=dict(GOOD["cost"], cores=True)))
        self.refused(variant(cost=dict(GOOD["cost"], mem_bytes=1e9)))
        self.refused(variant(cost=dict(GOOD["cost"], cpu_seconds=True)))
        self.refused(variant(cost=dict(GOOD["cost"], cpu_seconds=float("nan"))))
        self.refused(variant(cost=dict(GOOD["cost"], cpu_seconds=float("inf"))))
        self.refused(variant(seeds=[{"name": "a", "value": True, "where": "x"}]))
        self.refused(variant(expected_returncode=True))

    def test_cost_edges(self):
        self.ok(variant(cost=dict(GOOD["cost"], mem_bytes=6 * 2 ** 30, cores=4)))
        self.refused(variant(cost=dict(GOOD["cost"], mem_bytes=6 * 2 ** 30 + 1)))
        self.refused(variant(cost=dict(GOOD["cost"], mem_bytes=0)))
        self.refused(variant(cost=dict(GOOD["cost"], cores=0)))
        self.refused(variant(cost=dict(GOOD["cost"], cores=5)))
        self.refused(variant(cost=dict(GOOD["cost"], kind="")))
        self.refused(variant(cost=dict(GOOD["cost"], max_spend=-1)))
        self.refused(variant(cost=dict(GOOD["cost"], cpu_seconds=-1)))
        self.refused(variant(cost=[1, 2, 3, 4]))

    def test_seed_rules(self):
        self.ok(variant(seeds=[{"name": "a", "value": -5, "where": "x"}, {"name": "b", "value": 2 ** 40, "where": "y"}]))
        self.refused(variant(seeds=[{"name": "a", "value": 1, "where": "x"}, {"name": "a", "value": 2, "where": "y"}]),
                     "duplicate seed name")
        self.refused(variant(seeds=[{"name": "", "value": 1, "where": "x"}]))
        self.refused(variant(seeds=["seed"]))
        self.refused(variant(seeds={}))

    def test_check_types(self):
        for good in R.CHECK_TYPES:
            self.ok(variant(check={"type": good}))
        for bad in ({}, {"type": None}, {"type": "Equal-To-Reference"}, "equal-to-reference", None):
            self.refused(variant(check=bad), repr(bad))

    def test_env(self):
        self.refused(variant(env={"A B": "1"}))
        self.refused(variant(env={"1A": "1"}))
        self.refused(variant(env={"A": 1}))
        self.refused(variant(env=None))
        for name in ("NVIDIA_API_KEY", "gh_token", "MY_PASSWORD"):
            self.refused(variant(env={name: "x"}), name, "access key")

    def test_text_fields(self):
        self.refused(variant(notes=5))
        self.refused(variant(description=["x"]))


class TestCommand(Case):
    def test_shells_in_any_position_are_refused(self):
        for command in (["bash", "-c", "x"], ["/bin/sh", "-c", "x"], ["/usr/bin/env", "bash", "-c", "x"],
                        ["{python}", "script.py", "zsh"], ["dash"], ["C:/win/cmd"], ["busybox", "sh"]):
            self.refused(variant(command=command), str(command), "shell")

    def test_inline_interpreter_code_is_refused(self):
        self.refused(variant(command=["{python}", "-c", "print(1)"]), contains="inline")
        self.refused(variant(command=["/usr/bin/python3", "-I", "-c", "print(1)"]), contains="inline")
        self.ok(variant(command=["{python}", "-I", "-B", "scripts/gate.py", "--flag"]))
        self.ok(variant(command=["make", "-c", "x"]))                       # only interpreters take code that way

    def test_shape(self):
        for bad in ("{python} x", [], [""], ["{python}", ""][:1] + [3], None, {"a": 1}, ("{python}",), ["a\x00b"]):
            self.refused(variant(command=bad), repr(bad))
        self.ok(variant(command=["{python}", ""]))                           # an empty argument is allowed after argv[0]


class TestPaths(Case):
    def test_inputs_and_outputs_are_relative_paths_inside_the_clone(self):
        bad_paths = ["../x", "a/../b", "/abs", "~/x", "-rf", "a//b", "a/", "", "a\\b", "a/./..", None, 5, "x\x00"]
        for path in bad_paths:
            self.refused(variant(inputs=["ok", path]), f"input {path!r}")
            self.refused(variant(outputs=[dict(GOOD["outputs"][0], path=path)]), f"output {path!r}")
            self.refused(variant(outputs=[dict(GOOD["outputs"][0], reference=path)]), f"reference {path!r}")
        for good in ("a", "a/b.json", "dir/sub/file.py", "x..y", ".hidden/f"):
            self.ok(variant(inputs=[good]))

    def test_duplicates_and_empties(self):
        self.refused(variant(inputs=["a", "a"]))
        self.refused(variant(outputs=[GOOD["outputs"][0], GOOD["outputs"][0]]))
        self.refused(variant(inputs=[]))
        self.refused(variant(outputs=[]))
        self.refused(variant(outputs=[dict(GOOD["outputs"][0], volatile=["/a", "/a"])]))

    def test_compare_kinds(self):
        for kind in R.COMPARE_KINDS:
            self.ok(variant(outputs=[dict(GOOD["outputs"][0], compare=kind, volatile=[] if kind == "bytes" else ["/t"])]))
        self.refused(variant(outputs=[dict(GOOD["outputs"][0], compare="bytes")]), "bytes with volatile keys")
        self.refused(variant(outputs=[dict(GOOD["outputs"][0], compare="JSON")]))


class TestVolatileRule(Case):
    def volatile(self, *pointers):
        return variant(outputs=[dict(GOOD["outputs"][0], volatile=list(pointers))])

    def test_allowed(self):
        for pointer in ("/runtime_s", "/environment", "/data/build_time_s", "/data/timing/*/1", "/data/runtimes",
                        "/environment/*", "/a~1b", "/data/x/*", "/timing/*"):
            self.ok(self.volatile(pointer))
        self.ok(self.volatile())

    def test_verdicts_cannot_be_hidden_at_any_depth(self):
        for pointer in ("/status", "/gate", "/criteria", "/criteria/3", "/criteria/*/passed", "/data/criteria",
                        "/data/x/passed", "/environment/status", "/x/gate/y", "/data", "/data/*", "/data/*/*",
                        "/*", "/*/status", "/*/t", "", "/", "//", "/a//b", "/a/", "runtime_s", "/a~2", "/a~", None, 5):
            self.refused(self.volatile("/runtime_s", pointer), repr(pointer))

    def test_wording_of_the_reason(self):
        self.assertIn("verdict", R.check_volatile_pointer("/criteria/1/value"))
        self.assertIn("leading", R.check_volatile_pointer("/*/x"))
        self.assertIsNone(R.check_volatile_pointer("/runtime_s"))


class TestHash(Case):
    def test_independent_of_key_order_at_every_level(self):
        shuffled = {k: GOOD[k] for k in reversed(list(GOOD))}
        shuffled["cost"] = dict(reversed(list(GOOD["cost"].items())))
        shuffled["outputs"] = [dict(reversed(list(GOOD["outputs"][0].items())))]
        self.assertEqual(R.task_sha256(GOOD), R.task_sha256(shuffled))

    def test_every_field_matters_including_list_order(self):
        base = R.task_sha256(GOOD)
        changes = [dict(name="x"), dict(stage=8), dict(command=["{python}", "scripts/other.py"]),
                   dict(inputs=["scripts/gate.py", "src"]), dict(check={"type": "exact-to-reference"}),
                   dict(seeds=[]), dict(env={"A": "1"}), dict(notes="n"),
                   dict(cost=dict(GOOD["cost"], cores=2)), dict(cost=dict(GOOD["cost"], cpu_seconds=30.0))]
        hashes = {R.task_sha256(variant(**c)) for c in changes}
        self.assertEqual(len(hashes), len(changes))
        self.assertNotIn(base, hashes)

    def test_known_value_and_unhashable(self):
        text = json.dumps(GOOD, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        import hashlib
        self.assertEqual(R.task_sha256(GOOD), hashlib.sha256(text.encode()).hexdigest())
        with self.assertRaises(R.RegistryError):
            R.task_sha256(variant(notes=float("nan")))
        with self.assertRaises(R.RegistryError):
            R.task_sha256(variant(notes=object()))


class TestLoading(unittest.TestCase):
    def setUp(self):
        self.dir = tmpdir(self)

    def write(self, name, doc):
        path = self.dir / name
        path.write_text(doc if isinstance(doc, str) else json.dumps(doc))
        return path

    def test_environments_table(self):
        path = self.write("env.json", {"environments": {"coding": {"python": "~/x/bin/python", "read_only": True}}})
        self.assertEqual(R.load_environments(path)["coding"]["python"], "~/x/bin/python")
        for bad in ({}, {"environments": {}}, {"environments": []}, {"environments": {"c": {}}},
                    {"environments": {"c": {"python": ""}}}, {"environments": {"c d": {"python": "/p"}}},
                    {"environments": {"c": {"python": "/p"}}, "extra": 1}, [1]):
            with self.assertRaises(R.RegistryError, msg=str(bad)):
                R.load_environments(self.write("bad.json", bad))
        for broken in ("{", '{"environments": {"a": {"python": "/p"}, "a": {"python": "/q"}}}'):
            with self.assertRaises(R.RegistryError):
                R.load_environments(self.write("bad2.json", broken))
        with self.assertRaises(R.RegistryError):
            R.load_environments(self.dir / "absent.json")

    def test_registry_files(self):
        folder = self.dir / "reg"
        folder.mkdir()
        (folder / "a.json").write_text(json.dumps({"tasks": [GOOD], "description": "first"}))
        (folder / "b.json").write_text(json.dumps({"tasks": [variant(name="other")]}))
        (folder / "ignored.txt").write_text("not json at all")
        reg = R.load_registry(folder, ENVS)
        self.assertEqual(sorted(reg), ["other", "skqd.demo"])
        self.assertEqual(reg["skqd.demo"], GOOD)
        self.assertEqual(R.load_registry(self.dir / "reg", ENVS), reg)              # a Path or a text both work

    def test_bad_registries_are_refused_with_the_file_named(self):
        folder = self.dir / "reg"
        folder.mkdir()
        for index, doc in enumerate(('{"tasks": ', '{"tasks": {}}', '{"jobs": []}', '[]', '{"tasks": [], "x": 1}',
                                     '{"tasks": [{"name": "a"}]}')):
            (folder / "z.json").write_text(doc)
            with self.assertRaises(R.RegistryError, msg=doc) as caught:
                R.load_registry(folder, ENVS)
            self.assertIn("z.json", str(caught.exception))
        (folder / "z.json").write_text(json.dumps({"tasks": [GOOD]}))
        (folder / "y.json").write_text(json.dumps({"tasks": [GOOD]}))
        with self.assertRaises(R.RegistryError) as caught:
            R.load_registry(folder, ENVS)
        self.assertIn("twice", str(caught.exception))
        with self.assertRaises(R.RegistryError):
            R.load_registry(self.dir / "no-such-folder", ENVS)

    def test_empty_directory_is_an_empty_registry(self):
        (self.dir / "empty").mkdir()
        self.assertEqual(R.load_registry(self.dir / "empty", ENVS), {})

    def test_task_with_unknown_environment_in_a_file(self):
        folder = self.dir / "reg"
        folder.mkdir()
        (folder / "a.json").write_text(json.dumps({"tasks": [variant(environment="nowhere")]}))
        with self.assertRaises(R.RegistryError) as caught:
            R.load_registry(folder, ENVS)
        self.assertIn("nowhere", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
