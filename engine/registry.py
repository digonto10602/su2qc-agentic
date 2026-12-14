"""Task registry: a closed schema, validation, canonical hash, loading (plan section 4; docs/METHODS.md 1.2 and 2).

A **task** is one registered command with its environment, inputs, outputs, seeds, cost and check.  The schema is
closed: every required field must be present and no other field is allowed, so a task cannot carry a switch that
the conductor does not know (``skip_check``, ``tolerance`` ...).  Everything that is wrong makes the task, and with
it the whole registry, unusable: nothing is silently dropped or corrected.

Task fields
-----------
``name`` (text), ``stage`` (integer 0..13), ``repo`` (text), ``command`` (non-empty list of text, never through a
shell, no inline ``-c`` code for an interpreter; ``{python}`` stands for the interpreter of the environment), ``environment`` (a name of the environments
table), ``inputs`` (non-empty list of relative paths inside the clone), ``outputs`` (non-empty list of
``{path, compare, volatile, reference}``), ``seeds`` (list of ``{name, value, where}``, ``[]`` for none),
``cost`` (``{kind, cpu_seconds, mem_bytes, cores}`` and optionally ``max_spend``), ``check`` (``{type}``);
optional: ``env`` (text to text), ``notes``, ``description``, ``expected_returncode`` (integer 0..255, default 0),
``untracked_inputs`` (like ``inputs``, but files that are not part of the clone's commit; copied from its folder and
marked as untracked in every record), ``project_inputs`` (relative paths under ``projects/`` of this project, copied
from the project), ``parameters`` (``{name: {"type": "integer", "min": a, "max": b}}``; ``{name}`` in an argument of
the command stands for the value given to a run).  Everything is part of the task's SHA-256.

Command rule (METHODS 2.7): ``["{python}", option..., script, argument...]``; each option is one of ``-B -I -u -E -s``;
the script is a relative ``.py`` path that is a declared input (``inputs``, ``untracked_inputs`` or
``project_inputs``, or inside a declared folder); arguments after the script belong to the script.

Seeds: ``{name, value, where}`` or, for consecutive seeds, ``{name, first, count, where}`` (``count`` >= 2).

Volatile keys (JSON Pointers, ``*`` = one segment) are removed before two results are compared.  They may never
hide a verdict: ``status``, ``gate``, ``criteria`` and ``passed`` are refused as any segment of a pointer, so are a
leading ``*``, the whole document, the whole ``/data`` block (also as ``/data/*``), and empty segments.
"""
import hashlib
import json
import os
import re
from pathlib import Path

from .compare import _escape, _matches, _parse_volatile
from .limits import MAX_CORES, MAX_TOTAL_MEM_BYTES, SECRET_NAME

REQUIRED_TASK_FIELDS = ("name", "stage", "repo", "command", "environment", "inputs", "outputs", "seeds", "cost",
                        "check")
OPTIONAL_TASK_FIELDS = ("env", "notes", "description", "expected_returncode", "untracked_inputs", "project_inputs",
                        "parameters")
OUTPUT_FIELDS = ("path", "compare", "volatile", "reference")
SEED_FIELDS = ("name", "value", "where")
SEED_RANGE_FIELDS = ("name", "first", "count", "where")
PARAMETER_FIELDS = ("type", "min", "max")
PYTHON_OPTIONS = ("-B", "-I", "-u", "-E", "-s")          # interpreter options a command may carry (METHODS 2.7)
PLACEHOLDER = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
VERDICT_WORDS = frozenset({"PASS", "FAIL", "PASSED", "FAILED", "STOP"})
COST_FIELDS = ("kind", "cpu_seconds", "mem_bytes", "cores")
OPTIONAL_COST_FIELDS = ("max_spend",)
COMPARE_KINDS = ("json", "jsonl", "bytes")
CHECK_TYPES = ("equal-to-reference", "exact-to-reference", "verifier")
SHELLS = frozenset({"sh", "bash", "zsh", "dash", "fish", "ksh", "csh", "tcsh", "ash", "busybox", "cmd", "powershell",
                    "pwsh"})
VERDICT_SEGMENTS = frozenset({"status", "gate", "criteria", "passed"})
MAX_STAGE = 13
NAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}")
ENV_NAME_PATTERN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


class RegistryError(Exception):
    """A task, an environments table or a registry file is invalid."""


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == value and abs(value) != float("inf")


def _is_text(value):
    return isinstance(value, str) and value != "" and "\x00" not in value


def _relative_path(value):
    """A path inside the clone: text, not absolute, no ``..`` or empty segment, no ``~``, not an option."""
    return (_is_text(value) and not value.startswith(("/", "~", "-")) and "\\" not in value
            and all(part not in ("", "..") for part in value.split("/")))


# ============================================================================= volatile keys
def check_volatile_pointer(pointer):
    """Return None if ``pointer`` may be declared volatile, else the reason it is refused."""
    if not isinstance(pointer, str) or not pointer.startswith("/") or "\x00" in pointer:
        return "a volatile key is a JSON Pointer starting with '/'"
    segments = pointer.split("/")[1:]
    if any(segment == "" for segment in segments):
        return "empty segment (this would be the whole document or a key without a name)"
    for segment in segments:
        if "~" in segment.replace("~0", "").replace("~1", ""):
            return "bad escape (only ~0 and ~1 exist)"
    if segments[0] == "*":
        return "a leading '*' would remove every top-level key, verdicts included"
    for segment in segments:
        if segment in VERDICT_SEGMENTS:
            return f"segment {segment!r} belongs to a verdict and may never be volatile"
    if segments[0] == "data" and all(s in ("data", "*") for s in segments):
        return "the whole /data block may not be volatile"
    return None


def volatile_offenders(pointers, document):
    """Sorted JSON Pointers of the places below the volatile ``pointers`` of ``document`` (a stored reference) that
    would hide a verdict (METHODS 1.2): a flag (true/false; the integers 0 and 1 are not flags), a text that is a
    verdict word as a whole (trimmed, any case: PASS, FAIL, PASSED, FAILED, STOP) or a key named ``status``,
    ``gate``, ``criteria`` or ``passed``.  A pointer that matches nothing hides nothing."""
    patterns = []
    for pointer in pointers:
        reason = check_volatile_pointer(pointer)
        if reason:
            raise RegistryError(f"volatile key {pointer!r}: {reason}")
        patterns.append(_parse_volatile(pointer))
    found = set()

    def scan(value, path):
        """Offenders inside the subtree at ``path`` (the node itself included)."""
        if isinstance(value, bool):
            found.add(path)
        elif isinstance(value, str):
            if value.strip().upper() in VERDICT_WORDS:
                found.add(path)
        elif isinstance(value, dict):
            for key, child in value.items():
                child_path = f"{path}/{_escape(key)}"
                if key in VERDICT_SEGMENTS:
                    found.add(child_path)
                else:
                    scan(child, child_path)
        elif isinstance(value, list):
            for index, child in enumerate(value):
                scan(child, f"{path}/{index}")

    def walk(value, path, segments):
        if segments and _matches(patterns, segments):
            if segments[-1] in VERDICT_SEGMENTS:
                found.add(path)
            else:
                scan(value, path)
            return
        if isinstance(value, dict):
            for key, child in value.items():
                walk(child, f"{path}/{_escape(key)}", segments + [key])
        elif isinstance(value, list):
            for index, child in enumerate(value):
                walk(child, f"{path}/{index}", segments + [str(index)])

    walk(document, "", [])
    return sorted(found)


# ============================================================================= validation
def validate_task(task, environments):
    """Raise ``RegistryError`` (naming the task and the problem) unless ``task`` is a complete, valid task.

    ``environments`` is the table of named interpreters (``load_environments``)."""
    label = task.get("name") if isinstance(task, dict) else None

    def bad(message):
        raise RegistryError(f"task {label!r}: {message}")

    if not isinstance(task, dict):
        bad("a task is an object")
    if not isinstance(environments, dict):
        raise RegistryError("environments must be a table name -> description")
    missing = [f for f in REQUIRED_TASK_FIELDS if f not in task]
    if missing:
        bad(f"required field(s) {missing} missing")
    unknown = sorted(set(task) - set(REQUIRED_TASK_FIELDS) - set(OPTIONAL_TASK_FIELDS))
    if unknown:
        bad(f"unknown field(s) {unknown}: the schema is closed")

    if not (isinstance(task["name"], str) and NAME_PATTERN.fullmatch(task["name"])):
        bad("name must be letters, digits, '_', '.', '-' (at most 128, not starting with a punctuation mark)")
    if not _is_int(task["stage"]) or not 0 <= task["stage"] <= MAX_STAGE:
        bad(f"stage must be an integer 0..{MAX_STAGE}")
    if not (isinstance(task["repo"], str) and NAME_PATTERN.fullmatch(task["repo"])):
        bad("repo must be the name of a repository (letters, digits, '_', '.', '-')")
    if not isinstance(task["environment"], str) or task["environment"] not in environments:
        bad(f"environment {task['environment']!r} is not in the environments table {sorted(environments)}")
    _check_inputs(task["inputs"], bad)
    _check_extra_inputs(task, bad)
    _check_parameters(task.get("parameters", {}), bad)
    _check_command(task, bad)
    _check_outputs(task["outputs"], bad)
    _check_seeds(task["seeds"], bad)
    _check_cost(task["cost"], bad)
    _check_check(task["check"], bad)
    if "expected_returncode" in task and (not _is_int(task["expected_returncode"])
                                          or not 0 <= task["expected_returncode"] <= 255):
        bad("expected_returncode must be an integer 0..255")
    if "env" in task:
        _check_env(task["env"], bad)
    for field in ("notes", "description"):
        if field in task and not isinstance(task[field], str):
            bad(f"{field} must be text")


def _declared(script, task):
    """True if ``script`` is a declared input: equal to an entry of ``inputs``, ``untracked_inputs`` or
    ``project_inputs``, or inside a declared folder (compared by path components)."""
    parts = script.split("/")
    for entry in (*task["inputs"], *task.get("untracked_inputs", ()), *task.get("project_inputs", ())):
        entry_parts = entry.split("/")
        if parts[:len(entry_parts)] == entry_parts:
            return True
    return False


def _check_command(task, bad):
    """The positional command rule of METHODS 2.7: ``{python}``, options of a short list, a declared script, then
    arguments that belong to the script (``{name}`` only for a declared parameter)."""
    command = task["command"]
    if not isinstance(command, list) or not command or not all(isinstance(a, str) and "\x00" not in a for a in command):
        bad("command must be a non-empty list of text (an argument list, never one shell string)")
    for argument in command:
        if os.path.basename(argument) in SHELLS:
            bad(f"command may not go through a shell ({argument!r}); give the program and its arguments")
    if command[0] != "{python}":
        bad("command[0] must be '{python}' (the interpreter of the named environment); no other program, no 'env', "
            "no shell")
    index = 1
    while index < len(command) and command[index] in PYTHON_OPTIONS:
        index += 1
    if index >= len(command):
        bad(f"command has no script: after '{{python}}' come options from {list(PYTHON_OPTIONS)}, then a script "
            f"that is a declared input (inline code, '-', '-m' and other options are not allowed)")
    script = command[index]
    if PLACEHOLDER.search(script):
        bad(f"the script {script!r} must be a literal declared input, not a {{placeholder}}")
    if not (_relative_path(script) and script.endswith(".py") and len(script) > 3):
        bad(f"{script!r} is not a script: expected a relative path ending in '.py' after at most the options "
            f"{list(PYTHON_OPTIONS)} (inline code in any spelling, '-m', other options are refused)")
    if not _declared(script, task):
        bad(f"script {script!r} is not a declared input (inputs, untracked_inputs or project_inputs)")
    parameters = task.get("parameters", {})
    for argument in command[index + 1:]:
        for name in PLACEHOLDER.findall(argument):
            if name not in parameters:
                bad(f"argument {argument!r} uses {{{name}}}, which is not a declared parameter")


def _check_extra_inputs(task, bad):
    seen = set(task["inputs"])
    for field, prefix in (("untracked_inputs", None), ("project_inputs", "projects")):
        if field not in task:
            continue
        paths = task[field]
        if not isinstance(paths, list) or not paths:
            bad(f"{field} must be a non-empty list of relative paths")
        for path in paths:
            if not _relative_path(path):
                bad(f"{field} entry {path!r} must be a relative path (no '..', no leading '/', '~' or '-')")
            if prefix and path.split("/")[0] != prefix:
                bad(f"{field} entry {path!r} must lie under {prefix}/ of this project")
            if path in seen:
                bad(f"{field} entry {path!r} is listed twice (also in inputs or another input list)")
            seen.add(path)


def _check_parameters(parameters, bad):
    if not isinstance(parameters, dict):
        bad("parameters must map names to {type, min, max}")
    for name, spec in parameters.items():
        if not isinstance(name, str) or not ENV_NAME_PATTERN.fullmatch(name) or name == "python":
            bad(f"parameter name {name!r} must be an identifier (not 'python')")
        if (not isinstance(spec, dict) or set(spec) != set(PARAMETER_FIELDS) or spec["type"] != "integer"
                or not _is_int(spec["min"]) or not _is_int(spec["max"])):
            bad(f"parameter {name!r} must be exactly {{'type': 'integer', 'min': int, 'max': int}}, got {spec!r}")
        if spec["min"] > spec["max"]:
            bad(f"parameter {name!r}: min {spec['min']} is above max {spec['max']}")


def bind_command(task, values):
    """The command of ``task`` with ``{name}`` replaced by the integer ``values[name]`` (RegistryError if a declared
    parameter is missing, not an integer, out of its bounds, or a value is given that is not declared)."""
    parameters = task.get("parameters", {})
    if set(values) != set(parameters):
        raise RegistryError(f"task {task.get('name')!r}: parameters given {sorted(values)}, declared {sorted(parameters)}")
    for name, spec in parameters.items():
        value = values[name]
        if not _is_int(value) or not spec["min"] <= value <= spec["max"]:
            raise RegistryError(f"task {task.get('name')!r}: parameter {name} = {value!r} is not an integer in "
                                f"[{spec['min']}, {spec['max']}]")
    return [PLACEHOLDER.sub(lambda m: str(values[m.group(1)]) if m.group(1) in values else m.group(0), argument)
            for argument in task["command"]]


def _check_inputs(inputs, bad):
    if not isinstance(inputs, list) or not inputs:
        bad("inputs must be a non-empty list of relative paths")
    for path in inputs:
        if not _relative_path(path):
            bad(f"input {path!r} must be a relative path inside the clone (no '..', no leading '/', '~' or '-')")
    if len(set(inputs)) != len(inputs):
        bad("inputs lists a path twice")


def _check_outputs(outputs, bad):
    if not isinstance(outputs, list) or not outputs:
        bad("outputs must be a non-empty list")
    seen = set()
    for output in outputs:
        if not isinstance(output, dict) or set(output) != set(OUTPUT_FIELDS):
            bad(f"each output needs exactly the fields {list(OUTPUT_FIELDS)}, got {output!r}")
        if not _relative_path(output["path"]) or not _relative_path(output["reference"]):
            bad(f"output path and reference must be relative paths, got {output['path']!r} / {output['reference']!r}")
        if output["path"] in seen:
            bad(f"output {output['path']!r} is declared twice")
        seen.add(output["path"])
        if output["compare"] not in COMPARE_KINDS:
            bad(f"compare must be one of {list(COMPARE_KINDS)}, got {output['compare']!r}")
        volatile = output["volatile"]
        if not isinstance(volatile, list):
            bad("volatile must be a list (empty if nothing is volatile)")
        for pointer in volatile:
            reason = check_volatile_pointer(pointer)
            if reason:
                bad(f"volatile key {pointer!r} of output {output['path']!r}: {reason}")
        if len(set(volatile)) != len(volatile):
            bad(f"volatile keys of output {output['path']!r} contain a duplicate")
        if output["compare"] == "bytes" and volatile:
            bad("a bytes comparison takes no volatile keys")


def _check_seeds(seeds, bad):
    if not isinstance(seeds, list):
        bad("seeds must be a list (empty if the task uses no random numbers)")
    names = set()
    for seed in seeds:
        if not isinstance(seed, dict) or set(seed) not in (set(SEED_FIELDS), set(SEED_RANGE_FIELDS)):
            bad(f"each seed needs exactly the fields {list(SEED_FIELDS)} or, for consecutive seeds, "
                f"{list(SEED_RANGE_FIELDS)}, got {seed!r}")
        if not _is_text(seed["name"]) or not _is_text(seed["where"]):
            bad(f"seed {seed!r}: name and where must be text")
        if "value" in seed:
            if not _is_int(seed["value"]):
                bad(f"seed {seed['name']!r}: value must be an integer")
        elif not _is_int(seed["first"]) or not _is_int(seed["count"]) or seed["count"] < 2:
            bad(f"seed {seed['name']!r}: first must be an integer and count an integer >= 2")
        if seed["name"] in names:
            bad(f"seed {seed['name']!r} is listed twice")
        names.add(seed["name"])


def seed_values(seed):
    """The integers a seed entry stands for: ``[value]`` or ``[first, first+1, ..., first+count-1]``."""
    if isinstance(seed, dict) and "first" in seed and "count" in seed and "value" not in seed:
        if not _is_int(seed["first"]) or not _is_int(seed["count"]) or seed["count"] < 2:
            raise RegistryError(f"seed {seed!r}: first and count must be integers, count >= 2")
        return list(range(seed["first"], seed["first"] + seed["count"]))
    if isinstance(seed, dict) and "value" in seed and "first" not in seed and "count" not in seed and _is_int(seed["value"]):
        return [seed["value"]]
    raise RegistryError(f"seed {seed!r} has neither a value nor first and count")


def _check_cost(cost, bad):
    allowed = set(COST_FIELDS) | set(OPTIONAL_COST_FIELDS)
    if not isinstance(cost, dict) or not set(COST_FIELDS) <= set(cost) or set(cost) - allowed:
        bad(f"cost needs {list(COST_FIELDS)} (and may have {list(OPTIONAL_COST_FIELDS)}), got {cost!r}")
    if not _is_text(cost["kind"]):
        bad("cost.kind must be text ('none' for a free task)")
    if not _is_number(cost["cpu_seconds"]) or cost["cpu_seconds"] <= 0:
        bad("cost.cpu_seconds must be a number > 0")
    if not _is_int(cost["mem_bytes"]) or not 0 < cost["mem_bytes"] <= MAX_TOTAL_MEM_BYTES:
        bad(f"cost.mem_bytes must be an integer in (0, {MAX_TOTAL_MEM_BYTES}] (6 GiB)")
    if not _is_int(cost["cores"]) or not 1 <= cost["cores"] <= MAX_CORES:
        bad(f"cost.cores must be an integer 1..{MAX_CORES}")
    if "max_spend" in cost and (not _is_number(cost["max_spend"]) or cost["max_spend"] < 0):
        bad("cost.max_spend must be a number >= 0")


def _check_check(check, bad):
    if not isinstance(check, dict) or set(check) != {"type"} or check["type"] not in CHECK_TYPES:
        bad(f"check must be {{'type': one of {list(CHECK_TYPES)}}}, got {check!r}")


CODE_PATH_ENV = ("PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "PYTHONUSERBASE", "PYTHONEXECUTABLE",
                 "PYTHONPLATLIBDIR", "PYTHONINSPECT", "PYTHONBREAKPOINT")     # where or what Python loads and runs
CODE_PATH_ENV_PREFIXES = ("LD_", "DYLD_")                                    # the dynamic loader's search and preload


def _check_env(env, bad):
    if not isinstance(env, dict):
        bad("env must map variable names to text")
    for name, value in env.items():
        if not isinstance(name, str) or not ENV_NAME_PATTERN.fullmatch(name):
            bad(f"env name {name!r} is not a valid variable name")
        if not isinstance(value, str) or "\x00" in value:
            bad(f"env value of {name!r} must be text")
        if SECRET_NAME.search(name):
            bad(f"env name {name!r} looks like an access key; registries are committed and never hold secrets")
        if name in CODE_PATH_ENV or name.startswith(CODE_PATH_ENV_PREFIXES):
            bad(f"env name {name!r} changes where Python or the loader finds code; a task runs the code of its "
                f"declared inputs only")


# ============================================================================= hash and loading
def task_sha256(task):
    """SHA-256 of the canonical JSON of the task (sorted keys, separators ``,`` and ``:``, ASCII escapes); it does
    not depend on the order of keys, and approvals bind to it (METHODS section 6)."""
    try:
        text = json.dumps(task, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise RegistryError(f"task cannot be hashed, it is not JSON: {exc}") from exc
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def _no_repeated_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"repeated key {key!r}")
        result[key] = value
    return result


def _read_json(path):
    try:
        with open(path, "rb") as handle:
            return json.loads(handle.read().decode("utf-8"), object_pairs_hook=_no_repeated_keys)
    except (OSError, ValueError, RecursionError) as exc:       # UnicodeDecodeError and JSONDecodeError are ValueErrors
        raise RegistryError(f"{path}: cannot be read as JSON: {type(exc).__name__}: {exc}") from exc


def load_environments(path):
    """The environments table ``{name: {"python": path, ...}}`` of ``{"environments": {...}}`` in ``path``."""
    doc = _read_json(path)
    if not isinstance(doc, dict) or set(doc) - {"environments", "description", "notes"} or "environments" not in doc:
        raise RegistryError(f"{path}: must be an object with the key 'environments'")
    table = doc["environments"]
    if not isinstance(table, dict) or not table:
        raise RegistryError(f"{path}: 'environments' must be a non-empty object")
    for name, entry in table.items():
        if not NAME_PATTERN.fullmatch(name):
            raise RegistryError(f"{path}: environment name {name!r} is not valid")
        if not isinstance(entry, dict) or not _is_text(entry.get("python")):
            raise RegistryError(f"{path}: environment {name!r} needs a 'python' interpreter path")
    return table


def load_registry(directory, environments):
    """All tasks of the ``*.json`` files of ``directory`` (each ``{"tasks": [...]}``), as ``{name: task}``.

    Every task is validated; one bad task, a repeated name or an unreadable file refuses the whole registry."""
    folder = Path(directory)
    if not folder.is_dir():
        raise RegistryError(f"registry directory {str(folder)!r} does not exist")
    registry, origin = {}, {}
    for path in sorted(folder.glob("*.json")):
        doc = _read_json(path)
        if not isinstance(doc, dict) or "tasks" not in doc or set(doc) - {"tasks", "description", "notes"}:
            raise RegistryError(f"{path}: must be an object with the key 'tasks'")
        if not isinstance(doc["tasks"], list):
            raise RegistryError(f"{path}: 'tasks' must be a list")
        for task in doc["tasks"]:
            try:
                validate_task(task, environments)
            except RegistryError as exc:
                raise RegistryError(f"{path.name}: {exc}") from exc
            if task["name"] in registry:
                raise RegistryError(f"task {task['name']!r} is defined twice ({origin[task['name']]} and {path.name})")
            registry[task["name"]] = task
            origin[task["name"]] = path.name
    return registry


def load_project_registries(project_root, environments):
    """All tasks of every ``projects/*/registry`` folder under ``project_root`` as ``{name: task}``; a name that is
    registered in two projects is an error."""
    found = {}
    projects = Path(project_root) / "projects"
    for folder in sorted(projects.glob("*/registry")):
        for name, task in load_registry(folder, environments).items():
            if name in found:
                raise RegistryError(f"task {name!r} is registered in two projects")
            found[name] = task
    return found
