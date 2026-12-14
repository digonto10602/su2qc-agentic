"""Stages 6 and 7: run the registered small gates of a case and prepare job files for the long ones
(docs/METHODS.md section 9; plan 002 step 2.6).  Standard library only.

* ``handler_stage6`` / ``handler_stage7``: replay the registered tasks that ``projects/su2qc-skqd/stage_tasks.json``
  lists for the case, one after another, each recorded in the ledger with the request's SHA-256.  Stage 6 also returns the
  coverage table's stored verification evidence of the case and the job files of its long tasks.
* ``job_file`` / ``prepare``: a Slurm batch script as plain text for a long task.  It is **never submitted**: this module
  calls no scheduler command, writes the file without execute permission, and the file carries the task's SHA-256, which
  is what a signed long-run approval binds to.  No account, queue, partition, constraint or mail address is written; the
  owner's cluster account is not this project's to guess.
"""
import json
import math
import os
import re
import shlex

from .. import limits, registry, replay
from . import survey

SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
NEEDS = "long-run approval"
NOT_RUN = "NOT_RUN"


# ------------------------------------------------------------------------------------------------- verdicts
def _is_count(value):
    return isinstance(value, int) and not isinstance(value, bool)


def verification_verdict(document):
    """``"PASS"``, ``"FAIL"`` or ``"UNKNOWN"`` for a stored verification file (audit 003 N5).

    Read from ``summary``: ``status`` (``PASS`` or ``FAIL``) and the counts ``n_pass`` and ``n_circuits`` (all circuits
    pass iff ``n_pass == n_circuits``, and ``n_circuits`` is above 0).  Every indicator that is present must pass;
    one failing indicator makes ``FAIL``; no indicator (or a document that is not an object with a summary) is
    ``UNKNOWN``, never a pass."""
    summary = document.get("summary") if isinstance(document, dict) else None
    if not isinstance(summary, dict):
        return "UNKNOWN"
    indicators = []
    status = summary.get("status")
    if isinstance(status, str) and status in ("PASS", "FAIL"):
        indicators.append(status == "PASS")
    passed, total = summary.get("n_pass"), summary.get("n_circuits")
    if _is_count(passed) and _is_count(total) and total > 0:
        indicators.append(passed == total)
    if not indicators:
        return "UNKNOWN"
    return "PASS" if all(indicators) else "FAIL"


def _verdict_of_file(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return verification_verdict(json.load(handle))
    except (OSError, ValueError):
        return "UNKNOWN"                 # unreadable or not JSON: no verdict (the report says so; it is never a pass)


# ------------------------------------------------------------------------------------------------- job files
def _positive_number(value, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{what} must be a number, not {value!r}")
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{what} must be a finite positive number, not {value!r}")
    return value


def slurm_time(cpu_seconds):
    """``HH:MM:00`` for the CPU limit ``cpu_seconds``, the minutes rounded up (METHODS section 9)."""
    value = _positive_number(cpu_seconds, "cpu_seconds")
    minutes = -(-value // 60) if isinstance(value, int) else math.ceil(value / 60)
    minutes = int(minutes)
    return f"{minutes // 60:02d}:{minutes % 60:02d}:00"


def _mebibytes(mem_bytes):
    value = _positive_number(mem_bytes, "mem_bytes")
    return int(-(-value // (1 << 20))) if isinstance(value, int) else math.ceil(value / (1 << 20))


def _check_for_job_file(task):
    if not isinstance(task, dict):
        raise TypeError("a task must be a dict")
    name = task.get("name")
    if not isinstance(name, str) or not SAFE_NAME.match(name):
        raise ValueError(f"task name {name!r} cannot be used in a job file")
    if "parameters" in task:
        raise ValueError(f"task {name!r} has parameters: a job file needs fixed values (not supported)")
    command = task.get("command")
    if not isinstance(command, list) or not command or not all(isinstance(part, str) for part in command):
        raise ValueError(f"task {name!r}: the command must be a non-empty list of strings")
    if command[0] != "{python}":
        raise ValueError(f"task {name!r}: the command must start with the placeholder {{python}}")
    cost = task.get("cost")
    if not isinstance(cost, dict):
        raise ValueError(f"task {name!r}: no cost")
    cores = cost.get("cores")
    if isinstance(cores, bool) or not isinstance(cores, int) or cores < 1:
        raise ValueError(f"task {name!r}: cores must be a positive integer, not {cores!r}")
    return name, command, cost


def job_file(task):
    """The Slurm batch script text of ``task``: header, a comment block saying it is prepared and not submitted, the
    exports of the task's environment and the command with ``"$SU2QC_PYTHON"`` for the interpreter."""
    name, command, cost = _check_for_job_file(task)
    task_hash = registry.task_sha256(task)
    environment = {**limits.PINNED_ENV, **task.get("env", {})}
    outputs = [output["path"] for output in task.get("outputs", [])]
    lines = [
        "#!/bin/bash",
        f"#SBATCH --job-name={name}",
        "#SBATCH --nodes=1",
        f"#SBATCH --cpus-per-task={cost['cores']}",
        f"#SBATCH --mem={_mebibytes(cost['mem_bytes'])}M",
        f"#SBATCH --time={slurm_time(cost['cpu_seconds'])}",
        "#",
        "# PREPARED, NOT SUBMITTED.  This file is text written by the conductor (docs/METHODS.md section 9);",
        "# nothing in this project submits it.  Running it needs a signed long-run approval of the owner",
        "# that binds to exactly this task:",
        f"#   task        {name}",
        f"#   task_sha256 {task_hash}",
        f"#   repository  {task.get('repo')}",
        f"#   environment {task.get('environment')}",
        f"#   inputs      {', '.join(task.get('inputs', []))}",
        f"#   outputs     {', '.join(outputs)}",
        "# The time is the task's CPU limit rounded up to whole minutes, the memory its memory limit rounded up",
        "# to whole MiB, the cpus its cores.  Account, queue and mail address are the owner's to add.",
        "# Run it in a copy of the repository that holds the inputs, with SU2QC_PYTHON set to the interpreter",
        f"# of the environment {task.get('environment')!r}.",
        "",
        "set -eu",
        f': "${{SU2QC_PYTHON:?set SU2QC_PYTHON to the interpreter of the environment {task.get("environment")}}}"',
    ]
    lines += [f"export {key}={shlex.quote(str(value))}" for key, value in sorted(environment.items())]
    lines.append(" ".join(['"$SU2QC_PYTHON"', *[shlex.quote(part) for part in command[1:]]]))
    return "\n".join(lines) + "\n"


def prepare(tasks, out_dir):
    """Write one job file per task into ``out_dir`` (created if missing) and describe each:
    ``{task, path, sha256, task_sha256, time, mem, cpus, submitted: False, needs}``.  Nothing is submitted."""
    import hashlib
    names = [task.get("name") if isinstance(task, dict) else None for task in tasks]
    if len(set(names)) != len(names):
        raise ValueError(f"prepare: a task is listed twice: {names}")
    texts = [job_file(task) for task in tasks]                    # every task is checked before anything is written
    os.makedirs(out_dir, exist_ok=True)
    described = []
    for task, text in zip(tasks, texts):
        path = os.path.join(os.path.abspath(out_dir), f"{task['name']}.sbatch")
        data = text.encode("utf-8")
        with open(path, "wb") as handle:
            handle.write(data)
        os.chmod(path, 0o644)
        cost = task["cost"]
        described.append({"task": task["name"], "path": path, "sha256": hashlib.sha256(data).hexdigest(),
                          "task_sha256": registry.task_sha256(task), "time": slurm_time(cost["cpu_seconds"]),
                          "mem": f"{_mebibytes(cost['mem_bytes'])}M", "cpus": cost["cores"],
                          "submitted": False, "needs": NEEDS})
    return described


# ------------------------------------------------------------------------------------------------- stage handlers
def _run_tasks(context, stage):
    """Replay the tasks that ``stage_tasks.json`` lists for the case at ``stage``; returns ``(status, why, tasks)``."""
    from .. import pipeline
    environments = pipeline.environments_of(context)
    names = survey.tasks_at(context["project_root"], context["request"], stage)
    case = survey.case_id(context["request"])
    if not names:
        return "STOPPED", (f"not built for this case: no registered task is listed for {case} at stage {stage} in "
                           f"stage_tasks.json"), []
    registered = registry.load_project_registries(context["project_root"], environments)
    unknown = [name for name in names if name not in registered]
    if unknown:
        raise registry.RegistryError(f"stage_tasks.json names task(s) that are not registered: {unknown}")
    runs_dir = os.path.join(context["run_dir"], f"stage{stage}")
    tasks, status, why = [], "DONE", f"{len(names)} registered task(s) replayed equal to their stored references"
    for name in names:
        if status != "DONE":
            tasks.append({"task": name, "status": NOT_RUN, "ledger_seq": None, "refused_by": None,
                          "reason": "an earlier task of this stage did not finish equal"})
            continue
        outcome = replay.replay(
            registered[name], project_root=context["project_root"], environments=environments, runs_dir=runs_dir,
            ledger_path=context["ledger_path"], harness=context["harness"], model=context["model"],
            resources=context["resources"], wait_seconds=context["wait_seconds"],
            request_sha256=context["request_sha256"])
        tasks.append({"task": name, "status": outcome["status"], "ledger_seq": outcome["ledger_seq"],
                      "refused_by": outcome["refused_by"], "reason": outcome["reason"]})
        if outcome["status"] != "EQUAL":
            busy = outcome["status"] == "REFUSED" and outcome["refused_by"] in ("memory", "cores")
            status = "WAIT" if busy else "FAILED"
            why = f"task {name} ended {outcome['status']}: {outcome['reason'] or 'see its ledger record'}"
    return status, why, tasks


def _long_tasks(context):
    """The registered tasks of the case (stages 6, 7 and the long list) whose CPU limit is over the 2-minute rule."""
    from .. import pipeline
    project_root, request = context["project_root"], context["request"]
    names = [*survey.tasks_at(project_root, request, 6), *survey.tasks_at(project_root, request, 7),
             *survey.long_task_names(project_root, request)]
    registered = registry.load_project_registries(project_root, pipeline.environments_of(context))
    unknown = [name for name in names if name not in registered]
    if unknown:
        raise registry.RegistryError(f"stage_tasks.json names task(s) that are not registered: {unknown}")
    chosen = []
    for name in names:
        if registered[name]["cost"]["cpu_seconds"] > limits.TEST_CPU_SECONDS and registered[name] not in chosen:
            chosen.append(registered[name])
    return chosen


def handler_stage6(context):
    """Stage 6: the small gates of the case, the stored verifications of its circuits, the job files of its long tasks."""
    status, why, tasks = _run_tasks(context, 6)
    if status == "STOPPED":
        return {"status": status, "why": why, "result": None}
    entry = context["coverage"]["stages"]["6"]
    evidence = entry.get("evidence", [])
    for item in evidence:                # the table states the verdict of the files it was told to read; any other is read here
        if "verdict" not in item:
            item["verdict"] = _verdict_of_file(os.path.join(context["project_root"], item["path"]))
    unresolved = list(entry.get("unresolved", []))
    if status == "DONE":
        bad = [item for item in evidence if item["verdict"] != "PASS"]
        if bad:
            status = "FAILED"
            why = "stored verification of the circuits is not a pass: " + "; ".join(
                f"{item['path']} is {item['verdict']}" for item in bad)
    jobs = prepare(_long_tasks(context), os.path.join(context["run_dir"], "jobs"))
    return {"status": status, "why": why,
            "result": {"tasks": tasks, "verification_evidence": evidence, "unresolved_verifications": unresolved,
                       "jobs": jobs}}


def handler_stage7(context):
    """Stage 7: the registered small gates of the case at stage 7, replayed one after another."""
    status, why, tasks = _run_tasks(context, 7)
    return {"status": status, "why": why, "result": None if status == "STOPPED" else {"tasks": tasks}}
