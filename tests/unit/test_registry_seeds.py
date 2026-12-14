"""Regression test for audit 001 B1/N1 (reports/fixes/001): a registered task may not draw seeds it does not record.

docs/METHODS.md section 2.1: every seed of a task is in its registry entry as ``{name, value, where}``; ``[]`` means
"draws no random numbers".  Gate L3 was registered with ``[]`` although every one of its Qiskit transpilations runs
with ``seed_transpiler = 7``, the default of ``transpile_counts`` in the clone's library (B1), and gate CV_2x2_info
did not record its 200 random-baseline seeds 23..222 (N1).

Three checks over the clone's source (Python ``ast``, standard library only, no gate is run):

A. library default seeds: a function of ``src/skqd`` with an integer default for ``seed``, ``seed_transpiler`` or
   ``seed_simulator`` draws that default when called without it (also through another library function that
   calls it without the seed).  If a task's script makes such a call, the registry must hold the default with
   ``where`` = the line of the default.  This is the rule that catches L3.
B. literal seeds: an integer literal given to ``default_rng``/``RandomState``/``seed``/``Random`` or as a seed
   keyword in the task's script must be recorded with its own line.
C. traced sources: the seed sources seen when the eight registered commands were run with every random-number
   entry point wrapped (scratch/fixer/seedtrace.py, reports/fixes/001) must be recorded; a ranged seed (a module
   constant holding consecutive integers) states its range in the name and its first value as the value.

A static rule over *all* seed constants of a script is not possible: gate_CV.py also holds seeds (``SEEDS``,
``EXT_SEED_OFFSET``) of code paths that the registered command does not reach; those are covered by C.
"""
import ast
import copy
import unittest

from _util import ROOT
from engine import registry as R

CLONE = ROOT / "work" / "su2qc-skqd"
SEED_PARAMS = ("seed", "seed_transpiler", "seed_simulator")
RNG_CALLS = ("default_rng", "RandomState", "seed", "Random")

# C. Seed sources observed at run time per registered task (reports/fixes/001, clone 33fed93d):
#    (value, where).  Every registered task must be listed: a new task is traced before it is added here.
TRACED_SEEDS = {
    "skqd.gate.E2": {(20260914, "scripts/gate_E2.py:40")},
    "skqd.gate.CS": {(3, "scripts/report_circuit_structure.py:69")},
    "skqd.gate.E3": set(),
    "skqd.gate.L3": {(7, "src/skqd/circuits_qiskit.py:105")},
    "skqd.gate.L2": {(11, "src/skqd/circuits_qiskit.py:214")},
    "skqd.gate.CV_2x2_info": {(2030, "scripts/gate_CV.py:74"), (23, "scripts/gate_H0_2x2.py:50")},
    "skqd.gate.H0_dryrun": set(),
    "skqd.gate.H0_model": set(),
    "skqd.gate.E1": set(),      # a long run, never traced (needs the owner's approval): no random call found statically
    "skqd.check.local_terms": set(),   # a project script (projects/...): no random numbers, none found by the lint
    "skqd.hardware.dry_run": set(),    # a standard-library check of stored files: no random numbers
    "skqd.sim.aer_split": {(11, "scripts/gate_H0_model.py:381"), (7, "scripts/gate_H0P.py:471")},
    "skqd.vendor.ibm_rebuild": {(7, "scripts/gate_S2D_levers.py:80")},        # SCHEDULE_SEED, written to every manifest
    "skqd.vendor.quantinuum_rebuild": {(7, "scripts/quantinuum_build_circuits.py:50")},   # TRANSPILE of the source
}
# Unseeded random sources seen in the trace; the task's notes must say so (METHODS 2.1 point 5).
TRACED_UNSEEDED = {"skqd.gate.E3": ("src/skqd/exact.py:74", "src/skqd/exact.py:77")}


def _parse(rel):
    """Parse a script of the clone, or a project script (``projects/...``, a task's ``project_inputs``)."""
    base = ROOT if rel.startswith("projects/") else CLONE
    return ast.parse((base / rel).read_text(encoding="utf-8"), rel)


def _callee(call):
    func = call.func
    return func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else None


def _int_constant(node):
    return isinstance(node, ast.Constant) and type(node.value) is int


def _passes(call, param, positional):
    """Whether ``call`` gives ``param`` (by keyword or by position); ``**kwargs`` counts as not given."""
    if any(k.arg == param for k in call.keywords):
        return True
    if param not in positional:
        return False
    index = positional.index(param) - (1 if positional and positional[0] in ("self", "cls") else 0)
    return len(call.args) > index and not any(isinstance(a, ast.Starred) for a in call.args[:index + 1])


def _module_of(rel):
    """``src/skqd/a/b.py`` -> ``skqd.a.b`` (``__init__.py`` is its package)."""
    parts = rel[len("src/"):-len(".py")].split("/")
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def _imports(tree, module, library_modules):
    """Aliases of one file, imports at any depth: ``({alias: module}, {alias: (module, function)})``."""
    modules, names = {}, {}
    package = module.rsplit(".", 1)[0] if module else ""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    modules[alias.asname] = alias.name
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:                                      # relative import inside the library
                anchor = package.split(".")[:len(package.split(".")) - (node.level - 1)]
                base = ".".join(anchor + ([base] if base else []))
            for alias in node.names:
                local = alias.asname or alias.name
                if f"{base}.{alias.name}" in library_modules:
                    modules[local] = f"{base}.{alias.name}"
                else:
                    names[local] = (base, alias.name)
    return modules, names


def _resolve(call, modules, names, module):
    """``(module, function)`` of a call through the file's imports; a bare name in a library module is its own."""
    func = call.func
    if isinstance(func, ast.Name):
        if func.id in names:
            return names[func.id]
        return (module, func.id) if module else None
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id in modules:
        return (modules[func.value.id], func.attr)
    return None


def _library():
    """``{module: (tree, {top-level function name: node})}`` of ``src/skqd``."""
    out = {}
    for path in sorted((CLONE / "src" / "skqd").rglob("*.py")):
        rel = path.relative_to(CLONE).as_posix()
        tree = _parse(rel)
        out[_module_of(rel)] = (rel, tree, {n.name: n for n in tree.body
                                            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))})
    return out


def library_seed_defaults():
    """``{(module, function): (param, positional params, value, where)}`` for top-level functions of ``src/skqd``
    with an integer seed default, and (to a fixed point) those that call one of them without giving the seed
    (``param`` is then ``""``: every call draws the default).  Calls are resolved through each file's imports;
    method calls (``obj.f()``) cannot be resolved statically and are covered by the traced table (check C)."""
    library = _library()
    seeded = {}
    for module, (rel, _tree, functions) in library.items():
        for name, node in functions.items():
            args = node.args
            positional = [a.arg for a in args.posonlyargs + args.args]
            pairs = list(zip((args.posonlyargs + args.args)[len(positional) - len(args.defaults):], args.defaults))
            pairs += [(a, d) for a, d in zip(args.kwonlyargs, args.kw_defaults) if d is not None]
            for arg, default in pairs:
                if arg.arg in SEED_PARAMS and _int_constant(default):
                    seeded.setdefault((module, name), (arg.arg, positional, default.value, f"{rel}:{default.lineno}"))
    changed = True
    while changed:
        changed = False
        for module, (rel, tree, functions) in library.items():
            modules, names = _imports(tree, module, library)
            for name, node in functions.items():
                if (module, name) in seeded:
                    continue
                for call in (n for n in ast.walk(node) if isinstance(n, ast.Call)):
                    target = seeded.get(_resolve(call, modules, names, module))
                    if target and (not target[0] or not _passes(call, target[0], target[1])):
                        positional = [a.arg for a in node.args.posonlyargs + node.args.args]
                        seeded[(module, name)] = ("", positional, target[2], target[3])
                        changed = True
                        break
    return seeded


def required_seeds(task, library):
    """``{(value, where): reason}`` that rules A and B demand for ``task`` (its script = ``command[1]``)."""
    script = task["command"][1]
    tree = _parse(script)
    modules, names = _imports(tree, "", {module for module, _ in library})
    need = {}
    for call in (n for n in ast.walk(tree) if isinstance(n, ast.Call)):
        name = _callee(call)
        target = library.get(_resolve(call, modules, names, ""))
        if target and (not target[0] or not _passes(call, target[0], target[1])):
            need[(target[2], target[3])] = f"A: {script}:{call.lineno} calls {name} without a seed"
        if name in RNG_CALLS and call.args and _int_constant(call.args[0]):
            need[(call.args[0].value, f"{script}:{call.args[0].lineno}")] = f"B: literal seed in {name}"
        for keyword in call.keywords:
            if keyword.arg in SEED_PARAMS and _int_constant(keyword.value):
                need[(keyword.value.value, f"{script}:{keyword.value.lineno}")] = f"B: {keyword.arg}= literal"
    return need


def missing_seeds(task, library):
    recorded = {(v, s["where"]) for s in task["seeds"] for v in R.seed_values(s)}
    return {key: why for key, why in required_seeds(task, library).items() if key not in recorded}


def module_constant_at(where):
    """The value of a module-level assignment on line ``where`` (``path:line``), or None if there is none."""
    path, line = where.rsplit(":", 1)
    for stmt in _parse(path).body:
        if isinstance(stmt, ast.Assign) and stmt.lineno == int(line):
            code = compile(ast.Expression(stmt.value), path, "eval")
            return eval(code, {"__builtins__": {}, "range": range, "tuple": tuple, "list": list})   # noqa: S307
    return None


class TestRegistrySeeds(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        envs = R.load_environments(str(ROOT / "projects" / "environments.json"))
        cls.reg = R.load_registry(str(ROOT / "projects" / "su2qc-skqd" / "registry"), envs)
        cls.library = library_seed_defaults()

    def test_the_library_defaults_are_found(self):
        cq = "skqd.circuits_qiskit"
        self.assertEqual(self.library[(cq, "transpile_counts")][2:], (7, "src/skqd/circuits_qiskit.py:105"))
        self.assertEqual(self.library[(cq, "sample")][2:], (11, "src/skqd/circuits_qiskit.py:214"))

    def test_the_lint_catches_l3_registered_without_its_seed(self):
        """The state before the fix (seeds []) must be refused by rule A."""
        task = copy.deepcopy(self.reg["skqd.gate.L3"])
        task["seeds"] = []
        missing = missing_seeds(task, self.library)
        self.assertIn((7, "src/skqd/circuits_qiskit.py:105"), missing)
        self.assertTrue(missing[(7, "src/skqd/circuits_qiskit.py:105")].startswith("A: scripts/laptop_L3"))

    def test_every_task_records_the_seeds_of_rules_a_and_b(self):
        for name, task in sorted(self.reg.items()):
            with self.subTest(task=name):
                self.assertEqual(missing_seeds(task, self.library), {})

    def test_every_traced_seed_source_is_recorded(self):
        self.assertEqual(set(self.reg), set(TRACED_SEEDS), "trace a new task's seeds before registering it")
        for name, task in sorted(self.reg.items()):
            recorded = {(v, s["where"]) for s in task["seeds"] for v in R.seed_values(s)}
            with self.subTest(task=name):
                self.assertLessEqual(TRACED_SEEDS[name], recorded)

    def test_unseeded_sources_are_stated_in_the_notes(self):
        for name in TRACED_UNSEEDED:
            self.assertIn("Unseeded", self.reg[name]["notes"], name)
            self.assertIn("eigen-solver", self.reg[name]["notes"], name)

    def test_a_seed_range_states_its_range_and_first_value(self):
        """A range is written ``{name, first, count, where}`` and must equal the source constant at ``where``:
        ``first`` is its first element and ``count`` its length (stricter than the milestone-1 test, which only
        looked at the first value and a convention in the name)."""
        ranges = 0
        for name, task in sorted(self.reg.items()):
            for seed in task["seeds"]:
                value = module_constant_at(seed["where"])
                if isinstance(value, (list, tuple)) and len(value) > 1:
                    ranges += 1
                    with self.subTest(task=name, seed=seed["name"]):
                        self.assertEqual(list(value), list(range(value[0], value[0] + len(value))),
                                         "only consecutive ranges can be written as first and count")
                        self.assertEqual(set(seed), {"name", "first", "count", "where"})
                        self.assertEqual(seed["first"], value[0])
                        self.assertEqual(seed["count"], len(value))
                        self.assertEqual(R.seed_values(seed), list(value))
                else:
                    with self.subTest(task=name, seed=seed["name"]):
                        self.assertIn("value", seed)          # a single value is not written as a range
        self.assertEqual(ranges, 2)          # CV: draw seeds 2030..2049 and baseline seeds 23..222


if __name__ == "__main__":
    unittest.main()
