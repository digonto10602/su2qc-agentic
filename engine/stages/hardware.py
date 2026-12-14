"""Stage 11: the hardware dry run and the status PREPARED (docs/METHODS.md section 17).  Standard library only.

Nothing is submitted to any vendor, ever, by this module.  It imports no network or vendor module, starts no
process of its own, never uses the submission scripts of the source clone, never reads an account file
(``account_check*``) and never copies the remaining-time field of the shot plan.

The stage always writes a *package* into the run folder - the circuit list with the SHA-256 of every stored circuit
file (read now, compared with the index of the set), the shot plan and the cost estimate copied from
``data/hardware/H0_2x2_prep/shot_plan.json``, a note for the owner and the words ``PREPARED, NOT SUBMITTED`` - and
then asks the guard (METHODS section 6) about the registered paid task ``skqd.hardware.dry_run``
(``cost.kind = "qpu-seconds"``, ``max_spend`` = ``cap_s`` of the stored shot plan):

* no valid owner signature for exactly this task: ledger record ``REFUSED`` (``refused_by: guard``), stage status
  ``PREPARED``, ``signature: "missing"``; nothing ran;
* a valid signature: the standard-library script ``projects/su2qc-skqd/scripts/hardware_dryrun.py`` runs in a scratch
  copy and writes ``dry_run.json`` with ``submitted: false``; stage status ``DONE``, ``signature: "valid"``.

A dry run is still not a hardware run: the result says ``submitted: false`` in both cases.
"""
import hashlib
import json
import os

from .. import guards, ledger, registry, replay

SKQD = "su2qc-skqd"
TASK = "skqd.hardware.dry_run"
PREP = "data/hardware/H0_2x2_prep"
PLAN_FILE = PREP + "/shot_plan.json"
STATUS_TEXT = "PREPARED, NOT SUBMITTED"
OUTPUT_FILE = "dry_run.json"
PLAN_FIELDS = ("shots_by_circuit", "calibration_shots", "cap_s", "plan_total_execution_s", "n_jobs",
               "total_coarse_shots")
OWNER_NOTE = (
    "{status}\n"
    "\n"
    "This folder is the package of the 2x2 hardware run, prepared by the conductor from stored files of the source\n"
    "project (the circuit list with the hash of every circuit file, the shot plan, the cost estimate).\n"
    "Nothing has been sent to any device or vendor.  The conductor holds no submission command: it never imports a\n"
    "vendor client and never starts the submission script of the source project.\n"
    "\n"
    "What the owner would do: check the cost in cost.json (device time in seconds, and the cap that the paid task\n"
    "may spend), sign the paid-task approval for exactly the registered task {task} (the signature binds to the\n"
    "hash of the task, so a changed cap needs a new signature), and submit the stored circuit set with the shot plan\n"
    "in shot_plan.json from the source project with the owner's own account, outside this project.\n"
)


class HardwareError(Exception):
    """The package cannot be made (a stored file is missing, a hash differs, the registered cap is not the stored
    one).  Not a verdict about the device."""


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
        raise HardwareError(f"hardware: cannot read {what}: {exc}") from exc


def _write(path, text):
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def build_package(clone, out_dir, task):
    """Write the package of the owner into ``out_dir`` and describe it: ``{"dir", "files": {name: sha256},
    "circuits": [{id, file, sha256}], "shots": {"by_circuit", "calibration_shots"}, "cost": {kind, max_spend,
    estimate_s, source}, "command"}``.  ``HardwareError`` if a circuit file is missing or differs from the index, or
    if the registered cap is not ``cap_s`` of the stored plan."""
    clone = os.path.abspath(str(clone))
    folder = os.path.join(clone, *PREP.split("/"))
    index = _read_json(os.path.join(folder, "index.json"), "the index of the stored 2x2 set")
    plan = _read_json(os.path.join(folder, "shot_plan.json"), "the stored shot plan")
    entries = index.get("circuits")
    if not isinstance(entries, list) or not entries:
        raise HardwareError("hardware: the index of the stored 2x2 set lists no circuits")
    circuits = []
    for entry in entries:
        name = os.path.basename(str(entry.get("qpy")))
        path = os.path.join(folder, "circuits", name)
        if not os.path.isfile(path):
            raise HardwareError(f"hardware: circuit file {name} of the stored set is missing")
        digest = _sha256_file(path)
        if digest != entry.get("qpy_gz_sha256"):
            raise HardwareError(f"hardware: circuit file {name} has sha256 {digest}, the index states "
                                f"{entry.get('qpy_gz_sha256')}")
        circuits.append({"id": entry["id"], "file": f"{PREP}/circuits/{name}", "sha256": digest})
    for field in ("shots_by_circuit", "calibration_shots", "cap_s", "plan_total_execution_s"):
        if field not in plan:
            raise HardwareError(f"hardware: the stored shot plan has no field {field!r}")
    cost_registered = task["cost"]
    if cost_registered.get("max_spend") != plan["cap_s"]:
        raise HardwareError(f"hardware: the registered spend cap {cost_registered.get('max_spend')!r} is not cap_s "
                            f"{plan['cap_s']!r} of the stored shot plan")
    cost = {"kind": cost_registered["kind"], "max_spend": plan["cap_s"], "estimate_s": plan["plan_total_execution_s"],
            "source": PLAN_FILE}
    command = OWNER_NOTE.format(status=STATUS_TEXT, task=TASK)
    out_dir = os.path.abspath(str(out_dir))
    os.makedirs(out_dir, exist_ok=True)
    texts = {
        "circuits.json": json.dumps({"set": PREP, "circuits": circuits}, indent=1, sort_keys=True) + "\n",
        "shot_plan.json": json.dumps({"source": PLAN_FILE, **{f: plan[f] for f in PLAN_FIELDS if f in plan}}, indent=1,
                                     sort_keys=True) + "\n",
        "cost.json": json.dumps(cost, indent=1, sort_keys=True) + "\n",
        "STATUS.txt": command,
    }
    files = {name: _write(os.path.join(out_dir, name), text) for name, text in texts.items()}
    return {"dir": out_dir, "files": files, "circuits": circuits,
            "shots": {"by_circuit": plan["shots_by_circuit"], "calibration_shots": plan["calibration_shots"]},
            "cost": cost, "command": command}


def _run_dry(task, context, record, environments):
    """Run the dry-run script in a scratch copy; ``(status, run_dir, output path, reason, refused_by)``."""
    environment = environments[task["environment"]]
    python = os.path.expanduser(environment["python"])
    job_env = {**environment.get("env", {}), **task.get("env", {})}
    command = registry.bind_command(task, {})
    scratch = replay.run_task_in_scratch(
        task, command, project_root=context["project_root"], runs_dir=os.path.join(context["run_dir"], "stage11"),
        record=record, python=python, job_env=job_env, resources=context["resources"],
        wait_seconds=context["wait_seconds"])
    if scratch["refused_by"]:
        return "REFUSED", None, None, scratch["reason"], scratch["refused_by"]
    run, run_dir = scratch["run"], scratch["run_dir"]
    if run["status"].startswith("KILLED"):
        return run["status"], run_dir, None, "", None
    if run["returncode"] != 0:
        return "FAILED", run_dir, None, f"the dry-run script ended with code {run['returncode']}", None
    return "RAN", run_dir, os.path.join(run_dir, OUTPUT_FILE), "", None


def _verdict(output_path, circuits):
    """``(ok, reason)``: the file says ``submitted: false`` and every circuit file matches the index."""
    try:
        with open(output_path, encoding="utf-8") as handle:
            produced = json.load(handle)
    except (OSError, ValueError) as exc:
        return False, f"no usable {OUTPUT_FILE}: {exc}"
    if not isinstance(produced, dict) or produced.get("submitted") is not False:
        return False, f"{OUTPUT_FILE} does not say submitted: false"
    if produced.get("n_circuits") != len(circuits) or produced.get("n_matching") != len(circuits):
        return False, (f"the script found {produced.get('n_matching')} of {produced.get('n_circuits')} circuit files "
                       f"matching the index, the package has {len(circuits)}")
    return True, ""


def handler_stage11(context):
    """Pipeline handler of stage 11."""
    from .. import pipeline
    request = context["request"]
    vendor = request.get("vendor")
    if vendor != "ibm" or request.get("Lx") != 2:
        return {"status": "STOPPED", "result": None,
                "why": (f"{pipeline.NOT_BUILT}: no hardware dry run is built for the vendor {vendor!r} at "
                        f"2x{request.get('Lx')} (the stored device run is IBM, 2x2)")}
    environments = pipeline.environments_of(context)
    project_root = context["project_root"]
    tasks = registry.load_project_registries(project_root, environments)
    if TASK not in tasks:
        raise registry.RegistryError(f"task {TASK!r} is not registered")
    task = tasks[TASK]
    registry.validate_task(task, environments)
    clone = os.path.abspath(str((context.get("clones") or {}).get(SKQD, os.path.join(project_root, "work", SKQD))))
    try:
        package = build_package(clone, os.path.join(context["run_dir"], "stage11", "package"), task)
    except HardwareError as exc:
        return {"status": "FAILED", "why": str(exc), "result": None}

    work_clone = os.path.join(project_root, "work", SKQD)
    environment = environments[task["environment"]]
    record = {"task": task["name"], "task_sha256": registry.task_sha256(task), "commit": replay.head_commit(work_clone),
              "conductor": replay.conductor_provenance(), "machine": replay.machine_description(),
              "environment": {"name": task["environment"], "python": environment["python"]},
              "inputs": {}, "untracked_inputs": [], "project_inputs": {}, "outputs": {}, "seeds": task["seeds"],
              "harness": context["harness"], "model": context["model"], "parameters": {},
              "limits": {key: task["cost"][key] for key in ("cpu_seconds", "mem_bytes", "cores")},
              "request_sha256": context["request_sha256"], "check": task["check"]["type"],
              "cost": dict(task["cost"]), "package_files": package["files"], "submitted": False}
    ledger_file = ledger.Ledger(context["ledger_path"])

    def finish(status, signature, *, run=None, refused_by=None, reason="", run_dir=None, dry_run=None):
        record.update(status=status, run=run, refused_by=refused_by, reason=reason, signature=signature)
        entry = ledger_file.append(record)
        return {"task": TASK, "status": status, "refused_by": refused_by, "reason": reason,
                "ledger_seq": entry["seq"], "run_dir": run_dir, "dry_run": dry_run}

    def result(task_result, signature):
        return {"vendor": vendor, "submitted": False, "signature": signature, "status_text": STATUS_TEXT,
                "task": {k: task_result[k] for k in ("task", "status", "refused_by", "reason", "ledger_seq")},
                "package": package, "dry_run": task_result.get("dry_run")}

    approvals = context.get("approvals_dir") or os.path.join(project_root, "owner", "approvals")
    signers = context.get("allowed_signers") or os.path.join(project_root, "owner", "allowed_signers")
    try:
        guards.check_task(task, approvals_dir=approvals, allowed_signers=signers)
    except (guards.PaidTaskError, guards.LongRunError) as exc:
        refused = finish("REFUSED", "missing", refused_by="guard", reason=str(exc))
        return {"status": "PREPARED", "result": result(refused, "missing"),
                "why": f"package written, nothing submitted: no valid owner signature for task {TASK} ({exc})"}

    status, run_dir, output, reason, refused_by = _run_dry(task, context, record, environments)
    if status == "REFUSED":
        busy = refused_by in ("memory", "cores")
        refused = finish("REFUSED", "valid", refused_by=refused_by, reason=reason)
        return {"status": "WAIT" if busy else "FAILED", "result": result(refused, "valid"),
                "why": f"the dry run was refused by the machine share ({refused_by}): {reason}"}
    if status != "RAN":
        failed = finish(status, "valid", run_dir=run_dir, reason=reason)
        return {"status": "FAILED", "result": result(failed, "valid"),
                "why": f"the dry run ended {status}: {reason or 'see its ledger record'}"}
    ok, reason = _verdict(output, package["circuits"])
    done = finish("DONE" if ok else "FAILED", "valid", run_dir=run_dir, reason=reason, dry_run=output)
    if not ok:
        return {"status": "FAILED", "result": result(done, "valid"), "why": f"the dry run failed: {reason}"}
    return {"status": "DONE", "result": result(done, "valid"),
            "why": f"valid owner signature; the dry-run script checked {len(package['circuits'])} circuit files; "
                   f"{STATUS_TEXT}"}
