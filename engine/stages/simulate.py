"""Stage 10: the noisy simulation (docs/METHODS.md section 16).  Standard library only.

Two parts.  First the replay of the registered gates that ``projects/su2qc-skqd/stage_tasks.json`` lists for stage 10
(``skqd.gate.H0_model``, Equal to ``validation/H0_model.json``; it reads the stored seeded Aer samples).  Then ``sample_check``: one verifier task (``skqd.sim.aer_split``, project
script ``projects/su2qc-skqd/scripts/aer_split.py``, environment ``coding``, scratch copy, CPU, one thread) calls the
sampling path of ``scripts/gate_H0_model.py`` three times - ``(s, N)``, ``(s, N/2)``, ``(s + N/2, N/2)`` - and this
module, not the script, checks the call-size identity on whole numbers::

    c(s, N) = c(s, N/2) + c(s + N/2, N/2)         (distance = sum_k | c_k(whole) - c_k(first) - c_k(second) |)

Aer gives shot j of a call the seed ``s + j``; that is observed, not documented, so it is tested in every run and
the pair (seed, call size) is written to the ledger.  The status is ``EQUAL`` iff the distance is 0.
"""
import glob
import json
import os

from .. import guards, ledger, limits, registry, replay

SKQD = "su2qc-skqd"
TASK = "skqd.sim.aer_split"
REQUEST_VENDORS = ("ibm",)                       # vendors with a stored calibration record to simulate
MAX_SHOTS = 600                                  # the task's parameter bound; 2 x shots drawn, about 84 s of CPU
MAX_SEED = 2147483000
PIPELINE_SHOTS = 20                              # the pipeline's default call size N (plan 003 section 3.3, amendment A2)
OUTPUT_FILE = "aer_split.json"
SAMPLE_DIR = os.path.join("data", "hardware", "H0_model")
SAMPLE_GLOB = "aer_*_chunk*_seed*_*shots.json"
STORED_SETTINGS = ("circuit", "record", "record_fingerprint", "seed_transpiler", "backend_from_record", "schedule")


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def split_identity(whole, parts):
    """The call-size identity on whole numbers: ``whole`` and every table of ``parts`` map a bit string to a number
    of shots.  Returns ``{"holds", "distance"}`` with ``distance`` the sum over keys of ``|whole - sum(parts)|``."""
    keys = set(whole)
    for part in parts:
        keys |= set(part)
    distance = sum(abs(int(whole.get(k, 0)) - sum(int(part.get(k, 0)) for part in parts)) for k in keys)
    return {"holds": distance == 0, "distance": distance}


def stored_seed_base(clone):
    """The ``seed_base`` of the stored seeded samples of the clone (11); ``ValueError`` if there are none or they
    disagree."""
    bases = set()
    for path in sorted(glob.glob(os.path.join(os.path.abspath(str(clone)), SAMPLE_DIR, SAMPLE_GLOB))):
        try:
            with open(path, encoding="utf-8") as handle:
                bases.add(json.load(handle)["seed_base"])
        except (OSError, ValueError, KeyError) as exc:
            raise ValueError(f"cannot read the seed of the stored sample {os.path.basename(path)}: {exc}") from exc
    if len(bases) != 1 or not all(_is_int(b) for b in bases):
        raise ValueError(f"the stored samples in {SAMPLE_DIR} do not state one seed_base: {sorted(map(str, bases))}")
    return bases.pop()


def _check_shots(shots):
    if not _is_int(shots) or shots < 2 or shots % 2 or shots > MAX_SHOTS:
        raise ValueError(f"shots must be an even whole number from 2 to {MAX_SHOTS}, got {shots!r}")


def _check_seed(seed):
    if not _is_int(seed) or not 0 <= seed <= MAX_SEED:
        raise ValueError(f"seed must be a whole number from 0 to {MAX_SEED}, got {seed!r}")


def _output_problem(document, seed, shots):
    """Why the script's file is not the answer to this request (``""`` if it is)."""
    if not isinstance(document, dict) or not isinstance(document.get("calls"), list):
        return f"{OUTPUT_FILE} has no 'calls' list"
    half = shots // 2
    plan = [(seed, shots), (seed, half), (seed + half, half)]
    if len(document["calls"]) != 3:
        return f"the script made {len(document['calls'])} calls, not 3"
    for number, (call, (want_seed, want_shots)) in enumerate(zip(document["calls"], plan), start=1):
        if not isinstance(call, dict) or not isinstance(call.get("counts"), dict):
            return f"call {number} has no count table"
        if (call.get("seed_simulator"), call.get("shots")) != (want_seed, want_shots):
            return (f"call {number} ran with seed {call.get('seed_simulator')!r} and {call.get('shots')!r} shots, "
                    f"the request asks for seed {want_seed} and {want_shots} shots")
        if not all(_is_int(n) and n >= 0 for n in call["counts"].values()) or sum(call["counts"].values()) != want_shots:
            return f"the counts of call {number} are not whole numbers that add up to {want_shots} shots"
    if (document.get("seed"), document.get("shots")) != (seed, shots):
        return "the file states another seed or call size than the request"
    if document.get("device") != "CPU" or document.get("threads") != 1:
        return f"the simulation did not run on the CPU with one thread: {document.get('device')!r}, {document.get('threads')!r}"
    return ""


def sample_check(*, shots, seed=None, project_root, environments, runs_dir, ledger_path, cores=None, resources=None,
                 wait_seconds=0, harness="none", model="none", request_sha256=None, clones=None):
    """Run the three calls of the verifier task and decide the identity.  ``shots``: even, ``2 <= shots <=
    MAX_SHOTS`` (``ValueError`` otherwise).  ``seed``: default the ``seed_base`` of the stored samples.

    Returns ``{"task", "status", "shots", "seed", "identity", "settings_equal_stored", "output", "run_dir",
    "ledger_seq", "refused_by", "reason"}``; ``status`` is ``EQUAL`` (the identity holds), ``DIFFERENT`` (it does
    not), ``REFUSED`` (the guard, or memory or cores of the machine share busy), ``KILLED_*`` or ``FAILED`` (no
    usable file).  ``identity`` is ``{"holds", "distance"}`` or ``None`` when no table was read.
    ``settings_equal_stored``: for each of the settings the script reports, whether it equals the stored sample's."""
    _check_shots(shots)
    project_root = os.path.abspath(str(project_root))
    runs_dir = os.path.abspath(str(runs_dir))
    work_clone = os.path.join(project_root, "work", SKQD)
    clone = os.path.abspath(str((clones or {}).get(SKQD) or work_clone))
    if os.path.realpath(clone) != os.path.realpath(work_clone):
        raise ValueError("the simulation runs in a scratch copy of the registered clone work/su2qc-skqd; a different "
                         "clone cannot be compared with it")
    if seed is None:
        seed = stored_seed_base(clone)
    _check_seed(seed)
    _check_seed(seed + shots // 2)

    folder = os.path.join(project_root, "projects", SKQD, "registry")
    tasks = registry.load_registry(folder, environments)
    if TASK not in tasks:
        raise registry.RegistryError(f"task {TASK!r} is not registered in {folder}")
    task = tasks[TASK]
    registry.validate_task(task, environments)
    parameters = {"seed": seed, "shots": shots}
    command = registry.bind_command(task, parameters)
    environment = environments[task["environment"]]
    python = os.path.expanduser(environment["python"])
    cost = task["cost"]
    job_env = {**environment.get("env", {}), **task.get("env", {})}
    full_env = limits.build_environment(job_env)
    record = {"task": task["name"], "task_sha256": registry.task_sha256(task), "commit": replay.head_commit(work_clone),
              "conductor": replay.conductor_provenance(), "machine": replay.machine_description(),
              "environment": {"name": task["environment"], "python": environment["python"]},
              "inputs": {}, "untracked_inputs": [], "project_inputs": {}, "outputs": {}, "seeds": task["seeds"],
              "harness": harness, "model": model, "parameters": parameters,
              "limits": {key: cost[key] for key in ("cpu_seconds", "mem_bytes", "cores")},
              "threads": {name: full_env[name] for name in limits.THREAD_ENV},
              "request_sha256": request_sha256, "check": task["check"]["type"]}
    ledger_file = ledger.Ledger(ledger_path)

    def finish(status, *, run=None, run_dir=None, refused_by=None, reason="", identity=None, output=None,
               equal_stored=None):
        record.update(status=status, run=run, refused_by=refused_by, reason=reason, identity=identity)
        entry = ledger_file.append(record)
        return {"task": task["name"], "status": status, "shots": shots, "seed": seed, "identity": identity,
                "settings_equal_stored": equal_stored, "output": output, "run_dir": run_dir,
                "ledger_seq": entry["seq"], "refused_by": refused_by, "reason": reason}

    try:
        guards.check_task(task, approvals_dir=os.path.join(project_root, "owner", "approvals"),
                          allowed_signers=os.path.join(project_root, "owner", "allowed_signers"))
    except guards.GuardError as exc:
        return finish("REFUSED", refused_by="guard", reason=str(exc))
    scratch = replay.run_task_in_scratch(task, command, project_root=project_root, runs_dir=runs_dir, record=record,
                                         python=python, job_env=job_env, cores=cores, resources=resources,
                                         wait_seconds=wait_seconds)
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
    problem = _output_problem(produced, seed, shots)
    if problem:
        return finish("FAILED", run=run, run_dir=run_dir, output=produced_path, reason=problem)
    whole, first, second = (call["counts"] for call in produced["calls"])
    identity = split_identity(whole, [first, second])
    equal_stored = _settings_vs_stored(clone, produced)
    return finish("EQUAL" if identity["holds"] else "DIFFERENT", run=run, run_dir=run_dir, output=produced_path,
                  identity=identity, equal_stored=equal_stored)


def _settings_vs_stored(clone, produced):
    """Compare the settings the script reports with those of the first stored sample (information, not a verdict)."""
    paths = sorted(glob.glob(os.path.join(clone, SAMPLE_DIR, SAMPLE_GLOB)))
    if not paths:
        return None
    try:
        with open(paths[0], encoding="utf-8") as handle:
            stored = json.load(handle)
    except (OSError, ValueError):
        return None
    return {key: produced.get(key) == stored.get(key) for key in STORED_SETTINGS}


# ------------------------------------------------------------------------------------------------ stage handler
def handler_stage10(context):
    """Pipeline handler of stage 10: replay the registered tasks of stage 10, then the three-call sample."""
    from .. import pipeline
    request = context["request"]
    vendor = request.get("vendor")
    if not vendor:
        return {"status": "FAILED", "why": "the request names no vendor: there is no noise to simulate",
                "result": None}
    if vendor not in REQUEST_VENDORS or request.get("Lx") != 2:
        return {"status": "STOPPED", "result": None,
                "why": (f"{pipeline.NOT_BUILT}: no noisy simulation is built for the vendor {vendor!r} at "
                        f"2x{request.get('Lx')} (the stored simulation is IBM, 2x2)")}
    noise = context["results"].get(9)
    if not noise:
        return {"status": "STOPPED", "result": None,
                "why": "needs stage 9: the noise file was not made in this run (start at stage 9 or earlier)"}
    from . import jobs
    environments = pipeline.environments_of(context)
    status, why, tasks = jobs._run_tasks(context, 10)
    if status != "DONE":                       # STOPPED (no task listed), WAIT (machine busy) or FAILED
        return {"status": status, "why": why, "result": None}
    runs_dir = os.path.join(context["run_dir"], "stage10")
    shots = (context.get("checks") or {}).get("sim_shots", PIPELINE_SHOTS)
    sample = sample_check(
        shots=shots, project_root=context["project_root"], environments=environments, runs_dir=runs_dir,
        ledger_path=context["ledger_path"], resources=context["resources"], wait_seconds=context["wait_seconds"],
        harness=context["harness"], model=context["model"], request_sha256=context["request_sha256"],
        clones=context.get("clones"))
    tasks.append({"task": sample["task"], "status": sample["status"], "ledger_seq": sample["ledger_seq"],
                  "refused_by": sample["refused_by"], "reason": sample["reason"]})
    result = {"vendor": vendor, "noise_file": {"path": noise["path"], "sha256": noise["sha256"]}, "tasks": tasks,
              "sample": sample}
    if sample["status"] == "EQUAL":
        return {"status": "DONE", "result": result,
                "why": (f"{len(tasks)} registered task(s) replayed equal; {sample['shots']} shots at seed {sample['seed']}: the "
                        f"whole call equals its two halves (distance {sample['identity']['distance']})")}
    busy = sample["status"] == "REFUSED" and sample["refused_by"] in ("memory", "cores")
    why = (f"the three-call sample ended {sample['status']}: "
           f"{sample['reason'] or 'the call-size identity does not hold, distance ' + str(sample['identity']['distance'])}")
    return {"status": "WAIT" if busy else "FAILED", "result": result, "why": why}
