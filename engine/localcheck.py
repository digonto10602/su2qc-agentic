"""The local term check of a constructed ladder (docs/METHODS.md section 13).  Standard library only.

``local_term_check`` runs the registered verifier task ``skqd.check.local_terms`` (the project script
``projects/su2qc-skqd/scripts/local_term_check.py``, numpy, in the read-only environment ``coding``) in a scratch
copy of its inputs under the limits of the machine share, then decides the verdict itself from the numbers the
script wrote: a term passes only if its supports, its local code words and its local matrix agree with the source
term of the term map (maximal difference at most ``TOLERANCE``).  The script never decides.

The replay of milestone 1 (``engine.replay``) compares outputs with stored references; a verifier has none, so this
module does the few steps that differ (inputs, scratch copy, run, record) with the helpers of ``engine.replay``.
Everything is recorded in the ledger: task hash, parameter, input hashes (tracked and untracked), the project
script, the term map, the interpreter, the limits, the run and the verdict.
"""
import hashlib
import json
import math
import os
import re

from . import guards, ladder, ledger, limits, registry, replay

MAX_LX = 8                 # the source geometry code holds a code word in one 64-bit integer: 62 qubits at most
MIN_LX = ladder.MIN_LX_RULE
TOLERANCE = 1e-12
TASK = "skqd.check.local_terms"
METHOD = "projected-sweep"
SOURCE_LATTICES = ("2x4", "2x3")
OUTPUT = "local_term_check.json"
TERM_MAP_FILE = "term_map.json"
MAX_QUBITS = 62
NOT_VERIFIED = ladder.NOT_VERIFIED


def _check_length(Lx):
    if isinstance(Lx, bool) or not isinstance(Lx, int):
        raise ValueError(f"Lx must be an integer, got {Lx!r}")
    if Lx < MIN_LX:
        raise ValueError(f"the term map rule and its check start at Lx = {MIN_LX}, got {Lx}")


def _checked_map(Lx, term_map):
    """The term map to check: the rule's, or the caller's after a strict check of its form (``ValueError``)."""
    if term_map is None:
        return ladder.term_map(Lx), "rule"
    if not isinstance(term_map, dict) or term_map.get("Lx") != Lx or not isinstance(term_map.get("terms"), dict):
        raise ValueError(f"the term map is not a map for Lx = {Lx} ({{'Lx', 'terms'}})")
    expected = ladder.geometry(Lx)["terms"]
    if sorted(term_map["terms"]) != sorted(expected):
        missing = sorted(set(expected) - set(term_map["terms"]))
        extra = sorted(set(term_map["terms"]) - set(expected))
        raise ValueError(f"the term map must name exactly the terms of the 2x{Lx} ladder (missing {missing}, "
                         f"unknown {extra})")
    clean = {}
    for name in expected:                                    # the order of the ladder, not of the caller
        entry = term_map["terms"][name]
        if not isinstance(entry, dict) or set(entry) != {"source_lattice", "source_term", "sign"}:
            raise ValueError(f"term {name!r}: an entry needs exactly source_lattice, source_term and sign")
        lattice, term, sign = entry["source_lattice"], entry["source_term"], entry["sign"]
        if lattice not in SOURCE_LATTICES:
            raise ValueError(f"term {name!r}: source lattice {lattice!r} is not one of {list(SOURCE_LATTICES)}")
        if not isinstance(term, str) or term not in ladder.geometry(int(lattice.split("x")[1]))["terms"]:
            raise ValueError(f"term {name!r}: {term!r} is not a term of the {lattice} ladder")
        if isinstance(sign, bool) or sign not in (1, -1):
            raise ValueError(f"term {name!r}: sign must be 1 or -1, got {sign!r}")
        clean[name] = {"source_lattice": lattice, "source_term": term, "sign": sign}
    return {"Lx": Lx, "rule": term_map.get("rule", "given by the caller"), "terms": clean}, "caller"


def _load_task(project_root, environments):
    folder = os.path.join(project_root, "projects", "su2qc-skqd", "registry")
    tasks = registry.load_registry(folder, environments)
    if TASK not in tasks:
        raise registry.RegistryError(f"task {TASK!r} is not registered in {folder}")
    return tasks[TASK]


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _entry_problem(name, got):
    """Why the script's entry for term ``name`` is not the shape the script writes (``""`` if it is): an object with
    a ``source`` object, a ``support`` list of qubit numbers, a positive ``n_local_states``, a ``relation`` that is
    text or null and a ``max_abs_diff`` that is null (the supports or local code words differ) or a finite number of
    at least 0 (a maximum of absolute values)."""
    if not isinstance(got, dict):
        return f"term {name}: the entry is not an object"
    if not isinstance(got.get("source"), dict):
        return f"term {name}: the entry has no 'source' object"
    support = got.get("support")
    if not isinstance(support, list) or not support or not all(_is_int(q) and q >= 0 for q in support):
        return f"term {name}: 'support' is not a list of qubit numbers"
    if not _is_int(got.get("n_local_states")) or got["n_local_states"] < 1:
        return f"term {name}: 'n_local_states' is not a positive integer"
    if got.get("relation") is not None and not isinstance(got["relation"], str):
        return f"term {name}: 'relation' is neither text nor null"
    difference = got.get("max_abs_diff", "missing")
    if difference is not None and (isinstance(difference, bool) or not isinstance(difference, (int, float))
                                   or (isinstance(difference, float) and not math.isfinite(difference)) or difference < 0):
        return f"term {name}: 'max_abs_diff' is {difference!r}, not null or a finite number of at least 0"
    return ""


def _verdict(Lx, mapping, produced):
    """Judge the numbers written by the script: ``(terms, n_pass, problem)``; ``problem`` is a text if the file does
    not describe the requested check or has a malformed entry (then the status is FAILED, not FAIL).  A term whose
    ``max_abs_diff`` is null (different supports or local code words) does not pass; a number passes if it is at
    most ``TOLERANCE``."""
    if not isinstance(produced, dict) or produced.get("Lx") != Lx or not isinstance(produced.get("terms"), dict):
        return {}, 0, "the result file is not a result for this ladder"
    if produced.get("n_qubits") != ladder.geometry(Lx)["n_qubits"]:
        return {}, 0, f"the script counted {produced.get('n_qubits')} qubits, the geometry says " \
                      f"{ladder.geometry(Lx)['n_qubits']}"
    expected = list(mapping["terms"])
    if list(produced["terms"]) != expected:
        return {}, 0, "the script did not check exactly the terms of the ladder, in order"
    for name in expected:                                    # the shape of every entry first, then the verdicts
        problem = _entry_problem(name, produced["terms"][name])
        if problem:
            return {}, 0, problem
    terms, n_pass = {}, 0
    for name in expected:
        got, wanted = produced["terms"][name], mapping["terms"][name]
        source = got["source"]
        if (source.get("lattice"), source.get("term"), source.get("sign")) != \
                (wanted["source_lattice"], wanted["source_term"], wanted["sign"]):
            return {}, 0, f"term {name}: the script checked another source than the term map names"
        difference = got["max_abs_diff"]
        passed = difference is not None and difference <= TOLERANCE
        n_pass += passed
        terms[name] = {"support": got["support"], "n_local_states": got["n_local_states"], "source": source,
                       "relation": got.get("relation"), "max_abs_diff": difference, "pass": passed}
    return terms, n_pass, ""


def coupling_problem(declared, produced):
    """``""`` if the coupling the ledger record names (``declared``, read from the script text by
    ``script_constant``) is the one the script wrote into its own result (``g2``; the Equal rule: the same number),
    else the text that says what differs (plan 003 ruling A2-a).  A result with no number ``g2`` is a difference."""
    wrote = produced.get("g2") if isinstance(produced, dict) else None
    if isinstance(wrote, bool) or not isinstance(wrote, (int, float)):
        return f"the result file states no coupling g2 (the ledger names G2 = {declared!r} from the script text)"
    if wrote != declared:
        return (f"the coupling the script ran with (g2 = {wrote!r} in {OUTPUT}) is not the G2 = {declared!r} the "
                f"ledger record names from the script text")
    return ""


def script_constant(project_root, task, name):
    """The number the project script of ``task`` assigns to the module constant ``name`` (a line ``NAME = 4.0``), read
    from the script text, so that a constant that is not an argument is still written into the ledger record
    (audit 003 N12).  ``ValueError`` if the task has no project script or the script has no such line."""
    pattern = re.compile(rf"^{re.escape(name)}\s*=\s*([-+0-9.eE]+)\s*(?:#.*)?$", re.M)
    for relative in task.get("project_inputs", []):
        path = os.path.join(project_root, relative)
        if relative.endswith(".py") and os.path.isfile(path):
            with open(path, encoding="utf-8") as handle:
                match = pattern.search(handle.read())
            if match:
                return float(match.group(1))
    raise ValueError(f"task {task.get('name')!r}: no project script assigns the constant {name} (a line '{name} = <number>')")


def local_term_check(Lx, *, project_root, environments, runs_dir, ledger_path, term_map=None, cores=None,
                     resources=None, wait_seconds=0, harness="none", model="none"):
    """Check every term of the ladder 2 x Lx against its source term by the projected sweep.

    Returns ``{"status", "Lx", "n_qubits", "terms", "n_terms", "n_pass", "tolerance", "method", "verified", "run",
    "run_dir", "ledger_seq", "refused_by", "reason", "term_map_source"}``; ``status`` is ``PASS``, ``FAIL`` (a term
    differs), ``NOT_AVAILABLE`` (Lx above ``MAX_LX``: nothing runs and nothing is recorded), ``REFUSED`` (memory or
    cores of the machine share busy), ``KILLED_*`` or ``FAILED`` (the script did not produce a usable result).
    ``term_map`` is a map of the form of ``ladder.term_map`` (default: the rule's map).  A bad ``Lx`` or a map that
    is not for this ``Lx`` raises ``ValueError`` before anything runs."""
    _check_length(Lx)
    geometry = ladder.geometry(Lx)
    base = {"Lx": Lx, "n_qubits": geometry["n_qubits"], "terms": {}, "n_terms": len(geometry["terms"]), "n_pass": 0,
            "tolerance": TOLERANCE, "method": METHOD, "verified": f"the term map is {NOT_VERIFIED}",
            "run": None, "run_dir": None, "ledger_seq": None, "refused_by": None, "reason": ""}
    if Lx > MAX_LX:
        return {**base, "status": "NOT_AVAILABLE", "term_map_source": None,
                "reason": f"the geometry code of the source study keeps a code word in one 64-bit integer: at most "
                          f"{MAX_QUBITS} qubits, so Lx <= {MAX_LX} (2x{Lx} has {geometry['n_qubits']} qubits); "
                          f"the term map is then a rule without a check"}
    mapping, map_source = _checked_map(Lx, term_map)
    project_root = os.path.abspath(str(project_root))
    runs_dir = os.path.abspath(str(runs_dir))
    task = _load_task(project_root, environments)
    registry.validate_task(task, environments)
    command = registry.bind_command(task, {"Lx": Lx})
    clone = os.path.join(project_root, "work", task["repo"])
    environment = environments[task["environment"]]
    python = os.path.expanduser(environment["python"])
    cost = task["cost"]
    map_bytes = json.dumps(mapping, indent=1, sort_keys=True).encode("utf-8") + b"\n"
    map_sha = hashlib.sha256(map_bytes).hexdigest()

    job_env = {**environment.get("env", {}), **task.get("env", {})}
    full_env = limits.build_environment(job_env)
    record = {"task": task["name"], "task_sha256": registry.task_sha256(task),
              "commit": replay.head_commit(clone),
              "conductor": replay.conductor_provenance(), "machine": replay.machine_description(),
              "environment": {"name": task["environment"], "python": environment["python"]},
              "inputs": {}, "untracked_inputs": [], "project_inputs": {}, "outputs": {}, "seeds": task["seeds"],
              "harness": harness, "model": model,
              "parameters": {"Lx": Lx},
              # a constant of the script that is not an argument (locked m2 test: `parameters` is exactly {Lx})
              "script_constants": {"G2": script_constant(project_root, task, "G2")},
              "limits": {key: cost[key] for key in ("cpu_seconds", "mem_bytes", "cores")},
              "threads": {name: full_env[name] for name in limits.THREAD_ENV},
              "term_map_sha256": map_sha, "term_map_source": map_source, "check": task["check"]["type"]}
    ledger_file = ledger.Ledger(ledger_path)

    def finish(status, *, terms=None, n_pass=0, run=None, run_dir=None, refused_by=None, reason=""):
        record.update(status=status, run=run, refused_by=refused_by, reason=reason, n_terms=base["n_terms"],
                      n_pass=n_pass)
        entry = ledger_file.append(record)
        return {**base, "status": status, "terms": terms or {}, "n_pass": n_pass, "run": run, "run_dir": run_dir,
                "ledger_seq": entry["seq"], "refused_by": refused_by, "reason": reason,
                "term_map_source": map_source}

    approvals = os.path.join(project_root, "owner", "approvals")
    signers = os.path.join(project_root, "owner", "allowed_signers")
    try:
        guards.check_task(task, approvals_dir=approvals, allowed_signers=signers)
    except guards.GuardError as exc:
        return finish("REFUSED", refused_by="guard", reason=str(exc))

    scratch = replay.run_task_in_scratch(
        task, command, project_root=project_root, runs_dir=runs_dir, record=record, python=python, job_env=job_env,
        cores=cores, resources=resources, wait_seconds=wait_seconds, extra_inputs={TERM_MAP_FILE: map_bytes})
    if scratch["refused_by"]:
        return finish("REFUSED", refused_by=scratch["refused_by"], reason=scratch["reason"])
    run, run_dir = scratch["run"], scratch["run_dir"]

    produced_path = os.path.join(run_dir, OUTPUT)
    if run["status"].startswith("KILLED"):
        return finish(run["status"], run=run, run_dir=run_dir)
    if run["returncode"] != 0:
        tail = ""
        try:
            with open(os.path.join(run_dir, replay.CONDUCTOR_DIR, "stderr.txt"), encoding="utf-8",
                      errors="replace") as handle:
                tail = handle.read()[-1000:]
        except OSError:
            pass
        return finish("FAILED", run=run, run_dir=run_dir, reason=f"the script ended with code {run['returncode']}: "
                                                                  f"{tail.strip()}")
    try:
        with open(produced_path, encoding="utf-8") as handle:
            produced = json.load(handle)
    except (OSError, ValueError, RecursionError) as exc:
        return finish("FAILED", run=run, run_dir=run_dir, reason=f"no usable {OUTPUT}: {exc}")
    problem = coupling_problem(record["script_constants"]["G2"], produced)
    if not problem:
        terms, n_pass, problem = _verdict(Lx, mapping, produced)
    if problem:
        return finish("FAILED", run=run, run_dir=run_dir, reason=problem)
    status = "PASS" if n_pass == len(terms) else "FAIL"
    return finish(status, terms=terms, n_pass=n_pass, run=run, run_dir=run_dir)
