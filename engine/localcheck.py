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
import os
import shutil
import time
import uuid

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


def _verdict(Lx, mapping, produced):
    """Judge the numbers written by the script: ``(terms, n_pass, problem)``; ``problem`` is a text if the file does
    not describe the requested check (then the status is FAILED, not FAIL)."""
    if not isinstance(produced, dict) or produced.get("Lx") != Lx or not isinstance(produced.get("terms"), dict):
        return {}, 0, "the result file is not a result for this ladder"
    if produced.get("n_qubits") != ladder.geometry(Lx)["n_qubits"]:
        return {}, 0, f"the script counted {produced.get('n_qubits')} qubits, the geometry says " \
                      f"{ladder.geometry(Lx)['n_qubits']}"
    expected = list(mapping["terms"])
    if list(produced["terms"]) != expected:
        return {}, 0, "the script did not check exactly the terms of the ladder, in order"
    terms, n_pass = {}, 0
    for name in expected:
        got, wanted = produced["terms"][name], mapping["terms"][name]
        source = got.get("source", {})
        if (source.get("lattice"), source.get("term"), source.get("sign")) != \
                (wanted["source_lattice"], wanted["source_term"], wanted["sign"]):
            return {}, 0, f"term {name}: the script checked another source than the term map names"
        difference = got.get("max_abs_diff")
        passed = isinstance(difference, (int, float)) and not isinstance(difference, bool) \
            and difference == difference and difference <= TOLERANCE
        n_pass += bool(passed)
        terms[name] = {"support": got["support"], "n_local_states": got["n_local_states"], "source": source,
                       "relation": got.get("relation"), "max_abs_diff": difference, "pass": bool(passed)}
    return terms, n_pass, ""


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
              "commit": replay._git(clone, "rev-parse", "HEAD").strip(),
              "conductor": replay.conductor_provenance(), "machine": replay.machine_description(),
              "environment": {"name": task["environment"], "python": environment["python"]},
              "inputs": {}, "untracked_inputs": [], "project_inputs": {}, "outputs": {}, "seeds": task["seeds"],
              "harness": harness, "model": model, "parameters": {"Lx": Lx},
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

    run_dir = os.path.join(runs_dir, f"{time.strftime('%Y%m%dT%H%M%S')}-{task['name']}-{uuid.uuid4().hex[:6]}")
    guards.check_write(run_dir, project_root)
    os.makedirs(os.path.join(run_dir, replay.CONDUCTOR_DIR))
    keep = False
    try:
        record["inputs"] = replay._materialise_inputs(clone, task["inputs"], run_dir)
        for relative in task["untracked_inputs"]:
            for copied in replay._copy_tree(clone, relative, run_dir):
                record["inputs"][copied] = replay._sha256_file(os.path.join(run_dir, copied))
                record["untracked_inputs"].append(copied)
        for relative in task["project_inputs"]:
            for copied in replay._copy_tree(project_root, relative, run_dir):
                record["project_inputs"][copied] = replay._sha256_file(os.path.join(run_dir, copied))
        with open(os.path.join(run_dir, TERM_MAP_FILE), "wb") as handle:
            handle.write(map_bytes)
        record["inputs"][TERM_MAP_FILE] = map_sha
        record["environment"]["python_version"] = replay._python_version(python)

        deadline = time.monotonic() + wait_seconds
        verdict = replay._wait_for_memory(cost["mem_bytes"], deadline, resources)
        if not verdict["admit"]:
            return finish("REFUSED", refused_by="memory", reason=verdict["reason"])
        if cores is None:
            cores = replay._wait_for_cores(cost["cores"], deadline, resources)
            if len(cores) < cost["cores"]:
                return finish("REFUSED", refused_by="cores",
                              reason=f"{len(cores)} of the {cost['cores']} idle core(s) needed are free in the "
                                     f"machine share")
        argv = [python if part == "{python}" else part for part in command]
        run = limits.run_limited(
            argv, cpu_seconds=cost["cpu_seconds"], mem_bytes=cost["mem_bytes"], cores=cores, cwd=run_dir,
            env=job_env, resources=resources, wall_seconds=10 * cost["cpu_seconds"] + 60,
            stdout_path=os.path.join(run_dir, replay.CONDUCTOR_DIR, "stdout.txt"),
            stderr_path=os.path.join(run_dir, replay.CONDUCTOR_DIR, "stderr.txt"))
        keep = True
    finally:
        if not keep:
            shutil.rmtree(run_dir, ignore_errors=True)       # nothing ran: no evidence to keep

    produced_path = os.path.join(run_dir, OUTPUT)
    record["outputs"][OUTPUT] = replay._sha256_or_none(produced_path)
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
    except (OSError, ValueError) as exc:
        return finish("FAILED", run=run, run_dir=run_dir, reason=f"no usable {OUTPUT}: {exc}")
    terms, n_pass, problem = _verdict(Lx, mapping, produced)
    if problem:
        return finish("FAILED", run=run, run_dir=run_dir, reason=problem)
    status = "PASS" if n_pass == len(terms) else "FAIL"
    return finish(status, terms=terms, n_pass=n_pass, run=run, run_dir=run_dir)
