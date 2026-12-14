"""Stage 8: the circuits of one vendor (docs/METHODS.md section 14).  Standard library only.

Two independent checks against the stored circuit sets of the ``su2qc-skqd`` clone (the reference of "correct"):

1. ``verify_stored``: every circuit file has the SHA-256 that its manifest and the index of the set state; for the
   Quantinuum QASM text the gates counted from the text (one statement per line) equal the counts of the manifest.
2. ``rebuild_check``: the circuits are compiled again with the stored settings in the verifier task of the project
   (``projects/su2qc-skqd/scripts/vendor_rebuild.py``, environment ``coding``, a scratch copy of the clone), and
   this module - not the script - compares the numbers the script wrote with the stored manifests
   (``compare_rebuild``): whole numbers, lists and gate-count tables exactly, decimal numbers by the Equal rule.

The stored sets are the structured circuits of the device run, not the compressed family of stage 3; the stage
result says so (``is_family_of_stage_3: false``).  Never imports a vendor client; never reads an account file.
"""
import hashlib
import json
import os
import re
import time

from .. import guards, ledger, limits, registry, replay
from ..compare import numbers_equal

SKQD = "su2qc-skqd"
VENDORS_WITH_CIRCUITS = ("ibm", "quantinuum")
IBM_SET = os.path.join("data", "hardware", "H0_2x2_prep")        # the only stored IBM set (2x2)
IBM_LX = 2
QUANTINUUM_DIR = os.path.join("data", "quantinuum")
TASKS = {"ibm": "skqd.vendor.ibm_rebuild", "quantinuum": "skqd.vendor.quantinuum_rebuild"}
REQUEST_FILE = "vendor_rebuild_request.json"
OUTPUT_FILE = "vendor_rebuild.json"
IBM_EXACT_FIELDS = ("cz", "depth", "n_delays", "ops", "physical_qubits", "logical_to_physical",
                    "measurement_map_clbit_to_physical")
IBM_DECIMAL_FIELDS = ("T_s", "scheduled_duration_s")
QASM_COUNTS = {"n_zz": r"^(?:RZZ|ZZ)\b", "n_phasedx": r"^U1q\(", "n_rz": r"^rz\(", "n_meas": r"^measure\b"}
NOT_CHECKED = {
    "quantinuum": ("pytket: the compile step to the native gates (ZZPhase, PhasedX, Rz) that follows the Qiskit "
                   "step, and the QASM and JSON it writes, were not re-run (pytket is not installed here, owner "
                   "decision D3); the stored files are checked by hash and gate count only (check 1). The two "
                   "calibration circuits are not rebuilt."),
    "ibm": ("the two readout calibration circuits and the dynamical-decoupling checks of the source build are not "
            "re-run; the compared fields are those of scripts/h0_compare_prep.py plus ops, n_delays, T_s and "
            "scheduled_duration_s."),
}
MAX_THREADS = limits.MAX_CORES
RULES = ("first_last", "all")                    # which step circuits the pipeline's stage 8 compiles again (plan 003 A2)
DEFAULT_RULE = "first_last"


class VendorError(Exception):
    """The request for stage 8 cannot be answered: no stored set for that vendor and size, a bad circuit name, a bad
    setting.  Not a verdict."""


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _read_json(path, what):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError) as exc:
        raise VendorError(f"vendor: cannot read {what} ({os.path.basename(path)}): {exc}") from exc


def _check_vendor_and_size(vendor, Lx):
    if not isinstance(vendor, str) or vendor not in VENDORS_WITH_CIRCUITS:
        raise VendorError(f"vendor {vendor!r}: no stored circuit set (not covered yet); sets exist for "
                          f"{list(VENDORS_WITH_CIRCUITS)}")
    if isinstance(Lx, bool) or not isinstance(Lx, int):
        raise VendorError(f"Lx must be a whole number, got {Lx!r}")
    if vendor == "ibm" and Lx != IBM_LX:
        raise VendorError(f"no stored IBM circuit set for 2x{Lx} (the set is {IBM_SET.replace(os.sep, '/')}, 2x{IBM_LX})")


def _set_folder(clone, vendor, Lx):
    """``(relative folder of the stored set, absolute path)``; ``VendorError`` if the folder is not there."""
    relative = IBM_SET if vendor == "ibm" else os.path.join(QUANTINUUM_DIR, f"circuits_2x{Lx}")
    folder = os.path.join(os.path.abspath(str(clone)), relative)
    if not os.path.isdir(folder):
        raise VendorError(f"no stored {vendor} circuit set for 2x{Lx}: {relative.replace(os.sep, '/')} is missing")
    return relative.replace(os.sep, "/"), folder


def _plain_name(name):
    return isinstance(name, str) and name not in ("", ".", "..") and os.sep not in name and "/" not in name


# ------------------------------------------------------------------------------------------------ check 1
def _hash_problems(label, name, path, *stated):
    """``(sha256 or None, problems)`` for one file against the hashes that its manifest and index state."""
    if not os.path.isfile(path):
        return None, [f"{label}: file {name} is missing"]
    digest = _sha256_file(path)
    problems = []
    for source, wanted in stated:
        if wanted != digest:
            problems.append(f"{label}: sha256 of {name} is {digest}, the {source} states {wanted}")
    return digest, problems


def _verify_ibm(folder):
    index = _read_json(os.path.join(folder, "index.json"), "the index of the IBM set")
    entries = index.get("circuits")
    if not isinstance(entries, list) or not entries:
        raise VendorError("vendor: the index of the IBM set lists no circuits")
    circuits = []
    for entry in entries:
        cid = entry.get("id") if isinstance(entry, dict) else None
        if not _plain_name(cid):
            raise VendorError(f"vendor: the index of the IBM set has an entry without a usable id: {entry!r}")
        problems, files = [], {}
        manifest_name = f"{cid}.json"
        manifest_path = os.path.join(folder, "circuits", manifest_name)
        try:
            with open(manifest_path, encoding="utf-8") as handle:
                manifest = json.load(handle)
        except (OSError, ValueError) as exc:
            circuits.append({"id": cid, "ok": False, "files": {},
                             "problems": [f"{cid}: manifest {manifest_name} cannot be read: {exc}"]})
            continue
        files[manifest_name] = _sha256_file(manifest_path)
        qpy_name = manifest.get("qpy")
        if manifest.get("id") != cid:
            problems.append(f"{cid}: the manifest names the circuit {manifest.get('id')!r}")
        if entry.get("qpy") != qpy_name:
            problems.append(f"{cid}: the index names the file {entry.get('qpy')!r}, the manifest {qpy_name!r}")
        if not _plain_name(qpy_name):
            problems.append(f"{cid}: the manifest names no usable circuit file")
        else:
            digest, found = _hash_problems(cid, qpy_name, os.path.join(folder, "circuits", qpy_name),
                                           ("manifest", manifest.get("qpy_gz_sha256")),
                                           ("index", entry.get("qpy_gz_sha256")))
            problems += found
            if digest:
                files[qpy_name] = digest
        circuits.append({"id": cid, "ok": not problems, "files": files, "problems": problems})
    return circuits


def _qasm_counts(text):
    return {key: len(re.findall(pattern, text, re.M)) for key, pattern in QASM_COUNTS.items()}


def _verify_quantinuum(folder):
    index = _read_json(os.path.join(folder, "index.json"), "the index of the Quantinuum set")
    steps, calibration, stated = index.get("circuits"), index.get("calibration"), index.get("files")
    if not isinstance(steps, list) or not isinstance(calibration, list) or not isinstance(stated, dict):
        raise VendorError("vendor: the index of the Quantinuum set has no circuits, calibration or files table")
    circuits = []
    for cid in [*steps, *calibration]:
        if not _plain_name(cid):
            raise VendorError(f"vendor: the index of the Quantinuum set names a circuit {cid!r}")
        manifest_path = os.path.join(folder, f"{cid}.manifest.json")
        try:
            with open(manifest_path, encoding="utf-8") as handle:
                manifest = json.load(handle)
        except (OSError, ValueError) as exc:
            circuits.append({"id": cid, "ok": False, "files": {},
                             "problems": [f"{cid}: manifest {cid}.manifest.json cannot be read: {exc}"]})
            continue
        problems, files = [], {}
        names = manifest.get("files") if isinstance(manifest.get("files"), dict) else {}
        from_index = stated.get(cid) if isinstance(stated.get(cid), dict) else {}
        text = None
        for kind in ("qasm", "json"):
            name = names.get(kind)
            if not _plain_name(name):
                problems.append(f"{cid}: the manifest names no {kind} file")
                continue
            digest, found = _hash_problems(cid, name, os.path.join(folder, name),
                                           ("manifest", manifest.get(f"{kind}_sha256")),
                                           ("index", from_index.get(f"{kind}_sha256")))
            problems += found
            if digest:
                files[name] = digest
                if kind == "qasm":
                    with open(os.path.join(folder, name), encoding="utf-8", errors="replace") as handle:
                        text = handle.read()
        if text is not None:
            counted, wanted = _qasm_counts(text), manifest.get("counts") or {}
            for key, number in counted.items():
                if wanted.get(key) != number:
                    problems.append(f"{cid}: {key} counted from the QASM text is {number}, the manifest states "
                                    f"{wanted.get(key)!r}")
        circuits.append({"id": cid, "ok": not problems, "files": files, "problems": problems})
    return circuits


def verify_stored(clone, vendor, Lx):
    """Check 1: the stored files of the set of ``vendor`` at 2x``Lx`` in ``clone`` (a folder holding the
    ``su2qc-skqd`` files).  Returns ``{"vendor", "set", "n_circuits", "n_ok", "ok", "circuits": [{"id", "ok", "files":
    {file name: sha256}, "problems": [text]}]}``.  ``VendorError`` if there is no stored set (never an empty
    success)."""
    _check_vendor_and_size(vendor, Lx)
    relative, folder = _set_folder(clone, vendor, Lx)
    circuits = _verify_ibm(folder) if vendor == "ibm" else _verify_quantinuum(folder)
    n_ok = sum(1 for c in circuits if c["ok"])
    return {"vendor": vendor, "set": relative, "n_circuits": len(circuits), "n_ok": n_ok,
            "ok": n_ok == len(circuits), "circuits": circuits}


# ------------------------------------------------------------------------------------------------ check 2
def _decimal_equal(a, b):
    for value in (a, b):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return False
    return numbers_equal(a, b)


def compare_rebuild(vendor, rebuilt, manifest):
    """The rule of the comparison.  ``rebuilt`` maps field name to the rebuilt value, ``manifest`` is the stored
    manifest.  IBM: ``cz``, ``depth``, ``n_delays``, ``ops``, ``physical_qubits``, ``logical_to_physical`` and
    ``measurement_map_clbit_to_physical`` exactly; ``T_s`` and ``scheduled_duration_s`` by the Equal rule (METHODS
    section 1).  Quantinuum: the gate-count table ``ops`` against ``manifest["transpile"]["ops"]``, exactly.  A
    field that is missing in ``rebuilt`` is a difference.  Returns ``{"equal", "differences": [{"field",
    "rebuilt", "stored"}]}``."""
    if vendor == "ibm":
        fields = [(name, manifest.get(name), False) for name in IBM_EXACT_FIELDS] + \
                 [(name, manifest.get(name), True) for name in IBM_DECIMAL_FIELDS]
    elif vendor == "quantinuum":
        fields = [("ops", (manifest.get("transpile") or {}).get("ops"), False)]
    else:
        raise VendorError(f"vendor {vendor!r}: no rebuild rule")
    differences = []
    for name, stored, decimal in fields:
        if name not in rebuilt:
            differences.append({"field": name, "rebuilt": None, "stored": stored})
            continue
        got = rebuilt[name]
        same = _decimal_equal(got, stored) if decimal else (got == stored and _same_types(got, stored))
        if not same:
            differences.append({"field": name, "rebuilt": got, "stored": stored})
    return {"equal": not differences, "differences": differences}


def _same_types(a, b):
    """Equality that does not let ``True == 1`` or ``2.0 == 2`` pass for a whole number or a list of them."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same_types(a[k], b[k]) for k in a)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(_same_types(x, y) for x, y in zip(a, b))
    return type(a) is type(b) and a == b


def _stored_manifest(folder, vendor, cid):
    name = f"{cid}.json" if vendor == "ibm" else f"{cid}.manifest.json"
    path = os.path.join(folder, "circuits", name) if vendor == "ibm" else os.path.join(folder, name)
    return _read_json(path, f"the manifest of {cid}"), path


def _step_ids(vendor, folder):
    index = _read_json(os.path.join(folder, "index.json"), "the index of the set")
    if vendor == "ibm":
        return [c["id"] for c in index.get("circuits", []) if isinstance(c, dict) and c.get("kind") == "coarse_step"], index
    return list(index.get("circuits", [])), index


def select_ids(step_ids, rule):
    """The step circuits a pipeline run compiles again (plan 003 section 3.0, amendment A2).

    ``step_ids`` in the order of the index file of the stored set (never sorted).  ``"all"``: every one;
    ``"first_last"``: the first and the last, or the one when there is only one.  An empty list or another rule is a
    ``VendorError``.  One rule for every vendor; no name is typed here."""
    if rule not in RULES:
        raise VendorError(f"unknown rule {rule!r} for the circuits to compile again; the rules are {list(RULES)}")
    ids = list(step_ids)
    if not ids:
        raise VendorError("the stored set has no step circuit to compile again")
    if rule == "all" or len(ids) == 1:
        return ids
    return [ids[0], ids[-1]]


def _threads(threads):
    if isinstance(threads, bool) or not isinstance(threads, int) or not 1 <= threads <= MAX_THREADS:
        raise VendorError(f"threads must be a whole number 1..{MAX_THREADS}, got {threads!r}")
    return threads


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def rebuild_check(vendor, Lx, *, project_root, environments, runs_dir, ledger_path, ids=None, optimization_level=None,
                  threads=1, cores=None, resources=None, wait_seconds=0, harness="none", model="none",
                  request_sha256=None, clones=None):
    """Check 2: compile the step circuits again (verifier task of the project, ``coding`` environment, scratch copy)
    and compare with the stored manifests.

    ``ids``: names of step circuits (default: every step circuit of the set).  ``optimization_level``: Quantinuum
    route only (default: the stored one); the IBM route re-schedules a stored compiled circuit and has no such
    setting.  ``threads``: compiler threads, written to ``RAYON_NUM_THREADS`` for the run and recorded.  The scratch
    copy is made from ``work/su2qc-skqd``; ``clones`` may name the same folder.

    Returns ``{"task", "status", "ids", "n_compared", "n_equal", "differences", "compiler": {"seed_transpiler",
    "optimization_level", "threads"[, "family_seed"]}, "not_checked", "output", "run_dir", "ledger_seq",
    "refused_by", "reason"}``.  ``status`` is ``EQUAL``, ``DIFFERENT`` (a stored number differs), ``REFUSED`` (the
    guard, or memory or cores of the machine share busy), ``KILLED_*`` or ``FAILED`` (no usable result).  A request
    that cannot be answered raises ``VendorError`` before anything runs."""
    _check_vendor_and_size(vendor, Lx)
    threads = _threads(threads)
    project_root = os.path.abspath(str(project_root))
    runs_dir = os.path.abspath(str(runs_dir))
    work_clone = os.path.join(project_root, "work", SKQD)
    clone = os.path.abspath(str((clones or {}).get(SKQD) or work_clone))
    if os.path.realpath(clone) != os.path.realpath(work_clone):
        raise VendorError("the rebuild runs in a scratch copy of the registered clone work/su2qc-skqd; a different "
                          "clone cannot be compared with it")
    relative, folder = _set_folder(clone, vendor, Lx)
    all_ids, index = _step_ids(vendor, folder)
    if ids is None:
        ids = list(all_ids)
    elif (not isinstance(ids, (list, tuple)) or not ids or len(set(ids)) != len(ids)
          or any(i not in all_ids for i in ids)):
        raise VendorError(f"ids must be a non-empty list of different step circuits of the set {relative}")
    ids = list(ids)
    manifests = {cid: _stored_manifest(folder, vendor, cid) for cid in ids}
    if vendor == "ibm":
        if optimization_level is not None:
            raise VendorError("the IBM route re-schedules a stored compiled circuit; it has no optimization_level")
        seeds = sorted({m["schedule_info"].get("seed_transpiler") for m, _ in manifests.values()})
        seed = seeds[0] if len(seeds) == 1 else seeds
        level = None
    else:
        stored_settings = index.get("transpile") or {}
        level = stored_settings.get("optimization_level") if optimization_level is None else optimization_level
        seed = stored_settings.get("seed_transpiler")
        if not _is_int(level) or not 0 <= level <= 3 or not _is_int(seed):
            raise VendorError(f"optimization_level must be a whole number 0..3 and the stored seed a whole number, "
                              f"got {level!r} and {seed!r}")
    compiler = {"seed_transpiler": seed, "optimization_level": level, "threads": threads}
    if vendor == "ibm":
        families = sorted({m.get("seed") for m, _ in manifests.values()})
        compiler["family_seed"] = families[0] if len(families) == 1 else families

    request = {"vendor": vendor, "Lx": Lx, "ids": ids, "optimization_level": level, "seed_transpiler": seed,
               "threads": threads}
    request_bytes = json.dumps(request, indent=1, sort_keys=True).encode("utf-8") + b"\n"

    folder_registry = os.path.join(project_root, "projects", SKQD, "registry")
    tasks = registry.load_registry(folder_registry, environments)
    name = TASKS[vendor]
    if name not in tasks:
        raise registry.RegistryError(f"task {name!r} is not registered in {folder_registry}")
    task = tasks[name]
    registry.validate_task(task, environments)
    command = registry.bind_command(task, {})
    environment = environments[task["environment"]]
    python = os.path.expanduser(environment["python"])
    cost = task["cost"]
    job_env = {**environment.get("env", {}), **task.get("env", {}), "RAYON_NUM_THREADS": str(threads)}
    full_env = limits.build_environment(job_env)
    record = {"task": task["name"], "task_sha256": registry.task_sha256(task), "commit": replay.head_commit(work_clone),
              "conductor": replay.conductor_provenance(), "machine": replay.machine_description(),
              "environment": {"name": task["environment"], "python": environment["python"]},
              "inputs": {}, "untracked_inputs": [], "project_inputs": {}, "outputs": {}, "seeds": task["seeds"],
              "harness": harness, "model": model,
              "parameters": {"vendor": vendor, "Lx": Lx, "seed_transpiler": seed, "optimization_level": level,
                             "ids": ids},
              "limits": {key: cost[key] for key in ("cpu_seconds", "mem_bytes", "cores")},
              "threads": {n: full_env[n] for n in limits.THREAD_ENV},
              "request_sha256": request_sha256, "check": task["check"]["type"],
              "stored_set": relative, "compared_with": {}}
    ledger_file = ledger.Ledger(ledger_path)
    base = {"task": task["name"], "ids": ids, "n_compared": 0, "n_equal": 0, "differences": [],
            "compiler": compiler, "not_checked": NOT_CHECKED[vendor], "output": None, "run_dir": None}

    def finish(status, *, run=None, run_dir=None, refused_by=None, reason="", differences=(), n_equal=0, output=None,
               n_compared=0, compiler_seen=None):
        record.update(status=status, run=run, refused_by=refused_by, reason=reason, n_compared=n_compared,
                      n_equal=n_equal, n_differences=len(differences))
        entry = ledger_file.append(record)
        return {**base, "status": status, "n_compared": n_compared, "n_equal": n_equal,
                "differences": list(differences), "run_dir": run_dir, "output": output,
                "compiler": compiler_seen or compiler, "ledger_seq": entry["seq"], "refused_by": refused_by,
                "reason": reason}

    approvals = os.path.join(project_root, "owner", "approvals")
    signers = os.path.join(project_root, "owner", "allowed_signers")
    try:
        guards.check_task(task, approvals_dir=approvals, allowed_signers=signers)
    except guards.GuardError as exc:
        return finish("REFUSED", refused_by="guard", reason=str(exc))

    if cores is None and threads > cost["cores"]:        # the threads need cores of their own
        wanted = replay._wait_for_cores(threads, time.monotonic() + wait_seconds, resources)
        if len(wanted) < threads:
            return finish("REFUSED", refused_by="cores",
                          reason=f"{len(wanted)} of the {threads} idle core(s) needed for {threads} compiler "
                                 f"threads are free in the machine share")
        cores = wanted
    scratch = replay.run_task_in_scratch(
        task, command, project_root=project_root, runs_dir=runs_dir, record=record, python=python, job_env=job_env,
        cores=cores, resources=resources, wait_seconds=wait_seconds, extra_inputs={REQUEST_FILE: request_bytes})
    if scratch["refused_by"]:
        return finish("REFUSED", refused_by=scratch["refused_by"], reason=scratch["reason"])
    run, run_dir = scratch["run"], scratch["run_dir"]
    produced_path = os.path.join(run_dir, OUTPUT_FILE)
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
        return finish("FAILED", run=run, run_dir=run_dir,
                      reason=f"the script ended with code {run['returncode']}: {tail.strip()}")
    try:
        with open(produced_path, encoding="utf-8") as handle:
            produced = json.load(handle)
    except (OSError, ValueError, RecursionError) as exc:
        return finish("FAILED", run=run, run_dir=run_dir, reason=f"no usable {OUTPUT_FILE}: {exc}")

    problem = _output_problem(produced, request)
    if problem:
        return finish("FAILED", run=run, run_dir=run_dir, output=produced_path, reason=problem)
    differences, n_equal = [], 0
    for cid in ids:
        manifest, path = manifests[cid]
        record["compared_with"][os.path.relpath(path, clone).replace(os.sep, "/")] = _sha256_file(path)
        rebuilt = produced["circuits"][cid]
        if not isinstance(rebuilt, dict):
            found = [{"field": "(circuit)", "rebuilt": rebuilt, "stored": None}]
        else:
            found = compare_rebuild(vendor, rebuilt, manifest)["differences"]
            if vendor == "ibm":                       # provenance: the same input circuit, the same two seeds
                for field, stored in (("source_qpy_sha256", manifest.get("source_qpy_sha256")),
                                      ("seed", manifest.get("seed")),
                                      ("seed_transpiler", manifest["schedule_info"].get("seed_transpiler"))):
                    if rebuilt.get(field) != stored:
                        found.append({"field": field, "rebuilt": rebuilt.get(field), "stored": stored})
        if found:
            differences += [{"id": cid, **d} for d in found]
        else:
            n_equal += 1
    seen = dict(compiler)
    seen.update({k: v for k, v in (produced.get("compiler") or {}).items() if k in ("seed_transpiler", "family_seed")})
    status = "EQUAL" if not differences else "DIFFERENT"
    return finish(status, run=run, run_dir=run_dir, output=produced_path, differences=differences, n_equal=n_equal,
                  n_compared=len(ids), compiler_seen=seen)


def _output_problem(produced, request):
    """Why the script's file is not the answer to this request (``""`` if it is)."""
    if not isinstance(produced, dict) or not isinstance(produced.get("circuits"), dict):
        return f"{OUTPUT_FILE} has no 'circuits' table"
    if produced.get("vendor") != request["vendor"]:
        return f"the script rebuilt for {produced.get('vendor')!r}, the request is for {request['vendor']!r}"
    got = produced.get("settings") or {}
    wanted = {"vendor": request["vendor"], "optimization_level": request["optimization_level"],
              "seed_transpiler": request["seed_transpiler"], "threads": request["threads"],
              "rayon_num_threads": str(request["threads"])}
    if got != wanted:
        return f"the script ran with other settings than asked: {got} instead of {wanted}"
    if sorted(produced["circuits"]) != sorted(request["ids"]):
        return "the script did not rebuild exactly the requested circuits"
    return ""


# ------------------------------------------------------------------------------------------------ stage handler
def handler_stage8(context):
    """Pipeline handler of stage 8: both checks for the vendor of the request."""
    from .. import pipeline
    request = context["request"]
    vendor, Lx = request.get("vendor"), request.get("Lx")
    if not vendor:
        return {"status": "FAILED", "why": "the request names no vendor: there are no vendor circuits to check",
                "result": None}
    if vendor not in VENDORS_WITH_CIRCUITS:
        return {"status": "STOPPED", "why": f"not covered yet: no stored circuit set for the vendor {vendor!r}",
                "result": None}
    clone = os.path.abspath(str((context.get("clones") or {}).get(
        SKQD, os.path.join(context["project_root"], "work", SKQD))))
    try:
        stored = verify_stored(clone, vendor, Lx)
    except VendorError as exc:
        return {"status": "STOPPED", "why": f"{pipeline.NOT_BUILT}: {exc}", "result": None}
    if not stored["ok"]:
        bad = [c["id"] for c in stored["circuits"] if not c["ok"]]
        return {"status": "FAILED", "why": f"{len(bad)} of {stored['n_circuits']} stored circuit(s) do not match "
                                            f"their manifest or index: {bad[:5]}",
                "result": {"vendor": vendor, "stored": stored, "rebuild": None, "source_circuits": None,
                           "is_family_of_stage_3": False}}
    rule = (context.get("checks") or {}).get("rebuild", DEFAULT_RULE)
    try:
        _relative, folder = _set_folder(clone, vendor, Lx)
        available, _index = _step_ids(vendor, folder)
        selected = select_ids(available, rule)
        rebuild = rebuild_check(
            vendor, Lx, project_root=context["project_root"], environments=pipeline.environments_of(context),
            runs_dir=os.path.join(context["run_dir"], "stage8"), ledger_path=context["ledger_path"], ids=selected,
            resources=context["resources"], wait_seconds=context["wait_seconds"], harness=context["harness"],
            model=context["model"], request_sha256=context["request_sha256"], clones=context.get("clones"))
    except VendorError as exc:
        return {"status": "STOPPED", "why": f"{pipeline.NOT_BUILT}: {exc}", "result": None}
    selection = {"rule": rule, "n_selected": len(selected), "n_available": len(available)}
    family = _circuit_family(clone, vendor, Lx, rebuild["ids"])
    result = {"vendor": vendor, "stored": stored, "rebuild": rebuild, "selection": selection,
              "source_circuits": family, "is_family_of_stage_3": False}
    named = (f"rule {rule}: {selection['n_selected']} of {selection['n_available']} step circuits compiled again")
    if rebuild["status"] == "EQUAL":
        return {"status": "DONE", "why": (f"{stored['n_ok']} of {stored['n_circuits']} stored files match their "
                                          f"hashes; {named}; {rebuild['n_equal']} of {rebuild['n_compared']} "
                                          f"rebuilt equal to the stored manifests"), "result": result}
    busy = rebuild["status"] == "REFUSED" and rebuild["refused_by"] in ("memory", "cores")
    why = (f"the rebuild ({named}) ended {rebuild['status']}: "
           f"{rebuild['reason'] or str(len(rebuild['differences'])) + ' stored number(s) differ'}")
    return {"status": "WAIT" if busy else "FAILED", "why": why, "result": result}


def _circuit_family(clone, vendor, Lx, ids):
    """The words of the stored set about what its circuits are (manifest field ``circuit_family`` or ``family``)."""
    _relative, folder = _set_folder(clone, vendor, Lx)
    manifest, _path = _stored_manifest(folder, vendor, ids[0])
    return manifest.get("circuit_family") or manifest.get("family")
