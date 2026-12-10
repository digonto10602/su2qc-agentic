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
optional: ``env`` (text to text), ``notes``, ``description``, ``expected_returncode`` (integer 0..255, default 0).

Volatile keys (JSON Pointers, ``*`` = one segment) are removed before two results are compared.  They may never
hide a verdict: ``status``, ``gate``, ``criteria`` and ``passed`` are refused as any segment of a pointer, so are a
leading ``*``, the whole document, the whole ``/data`` block (also as ``/data/*``), and empty segments.
"""
import hashlib
import json
import os
import re
from pathlib import Path

from .limits import MAX_CORES, MAX_TOTAL_MEM_BYTES, SECRET_NAME

REQUIRED_TASK_FIELDS = ("name", "stage", "repo", "command", "environment", "inputs", "outputs", "seeds", "cost",
                        "check")
OPTIONAL_TASK_FIELDS = ("env", "notes", "description", "expected_returncode")
OUTPUT_FIELDS = ("path", "compare", "volatile", "reference")
SEED_FIELDS = ("name", "value", "where")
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
    _check_command(task["command"], bad)
    if not isinstance(task["environment"], str) or task["environment"] not in environments:
        bad(f"environment {task['environment']!r} is not in the environments table {sorted(environments)}")
    _check_inputs(task["inputs"], bad)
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


def _check_command(command, bad):
    if not isinstance(command, list) or not command or not all(isinstance(a, str) and "\x00" not in a for a in command):
        bad("command must be a non-empty list of text (an argument list, never one shell string)")
    if not command[0]:
        bad("command[0] must not be empty")
    for argument in command:
        if os.path.basename(argument) in SHELLS:
            bad(f"command may not go through a shell ({argument!r}); give the program and its arguments")
    interpreter = os.path.basename(command[0])
    if (command[0] == "{python}" or interpreter.startswith("python")) and "-c" in command[1:]:
        bad("inline code ('-c') is refused: the code of a task lives in an input file, whose hash is recorded")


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
        if not isinstance(seed, dict) or set(seed) != set(SEED_FIELDS):
            bad(f"each seed needs exactly the fields {list(SEED_FIELDS)}, got {seed!r}")
        if not _is_text(seed["name"]) or not _is_int(seed["value"]) or not _is_text(seed["where"]):
            bad(f"seed {seed!r}: name and where must be text, value an integer")
        if seed["name"] in names:
            bad(f"seed {seed['name']!r} is listed twice")
        names.add(seed["name"])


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
