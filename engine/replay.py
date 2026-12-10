"""Replay of a registered gate in a scratch copy, compared with the stored result (docs/METHODS.md section 5).

The clone of the source repository is never written.  For each replay the task's declared inputs are taken out of
the clone at its ``HEAD`` commit (``git archive``, committed content only) into a fresh run folder, the command
runs there under the limits of ``engine.limits``, each declared output is compared with its reference file in the
untouched clone, and one ledger entry is appended whatever the outcome.

Order inside ``replay``: validate the task -> guard (``guards.check_task``) -> scratch copy and input hashes ->
admission by memory (free memory floor, share cap, jobs already running) -> idle cores of the machine share ->
run -> compare.  If memory or cores are not available the replay waits up to ``wait_seconds`` and then returns
``REFUSED`` (kickoff rule 5: wait, never push in); the scratch copy of a refused replay is removed because
nothing ran in it.  The scratch copy of a replay that ran is kept: its outputs are what the ledger hashes
refer to (the caller chooses ``runs_dir``, e.g. ``runs/``, and may delete old run folders).

Standard library only.
"""
import hashlib
import os
import shutil
import subprocess
import tarfile
import time
import uuid

from . import compare, guards, ledger, limits, registry

STATUSES = ("EQUAL", "DIFFERENT", "FAILED", "KILLED_CPU", "KILLED_MEMORY", "KILLED_WALL", "REFUSED")
CONDUCTOR_DIR = "_conductor"                 # the conductor's own files inside a run folder (stdout, stderr)
POLL_SECONDS = 2.0                           # pause between two admission questions while waiting
CORE_SAMPLE_SECONDS = 0.5                    # window of one idle-core measurement
GIT_TIMEOUT_SECONDS = 120
PYTHON_PROBE_TIMEOUT_SECONDS = 60
COMPARISON_KEYS = ("output", "equal", "exact", "byte_identical", "error")     # what the ledger keeps of a comparison


class ReplayError(Exception):
    """The replay cannot be carried out (bad clone, missing input, unsupported check).  Not a verdict."""


# ----------------------------------------------------------------------------------------------- helpers
def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _sha256_or_none(path):
    """SHA-256 of a regular file, or None if there is none (a missing output or reference is a fact, not an error)."""
    return _sha256_file(path) if os.path.isfile(path) else None


def _git(clone, *args):
    """Run git on the clone without taking its index lock; the clone must not change (GIT_OPTIONAL_LOCKS=0)."""
    env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}
    try:
        result = subprocess.run(["git", "-C", clone, *args], env=env, capture_output=True, text=True,
                                stdin=subprocess.DEVNULL, timeout=GIT_TIMEOUT_SECONDS)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ReplayError(f"git {args[0]} on {clone} could not run: {type(exc).__name__}: {exc}") from exc
    if result.returncode != 0:
        raise ReplayError(f"git {' '.join(args[:2])} on {clone} failed (exit {result.returncode}): "
                          f"{result.stderr.strip() or result.stdout.strip()}")
    return result.stdout


def _materialise_inputs(clone, inputs, run_dir):
    """Copy the declared inputs, as committed at the clone's HEAD, into ``run_dir``; returns ``{path: sha256}``.

    The archive goes through a file inside the run folder (no pipe stays open) and is unpacked with the standard
    library's ``data`` filter, which refuses absolute paths, links leaving the folder and device files."""
    conductor_dir = os.path.join(run_dir, CONDUCTOR_DIR)
    archive = os.path.join(conductor_dir, "inputs.tar")
    _git(clone, "archive", "--format=tar", "-o", archive, "HEAD", "--", *inputs)
    try:
        with tarfile.open(archive) as tar:
            tar.extractall(run_dir, filter="data")
    except (tarfile.TarError, OSError) as exc:
        raise ReplayError(f"inputs of the clone {clone} cannot be unpacked: {type(exc).__name__}: {exc}") from exc
    finally:
        os.unlink(archive)
    hashes = {}
    for base, dirs, files in os.walk(run_dir):
        if os.path.abspath(base) == os.path.abspath(conductor_dir):
            dirs[:] = []
            continue
        for name in sorted(files):
            path = os.path.join(base, name)
            if os.path.isfile(path):
                hashes[os.path.relpath(path, run_dir)] = _sha256_file(path)
    if not hashes:
        raise ReplayError(f"none of the declared inputs {list(inputs)} exists at the clone's commit")
    return hashes


def _python_version(python):
    try:
        result = subprocess.run([python, "-I", "-c", "import sys; print(sys.version.split()[0])"],
                                capture_output=True, text=True, stdin=subprocess.DEVNULL,
                                timeout=PYTHON_PROBE_TIMEOUT_SECONDS)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ReplayError(f"interpreter {python} cannot be started: {type(exc).__name__}: {exc}") from exc
    if result.returncode != 0 or not result.stdout.strip():
        raise ReplayError(f"interpreter {python} did not report its version: {result.stderr.strip()}")
    return result.stdout.strip()


def _wait_for_memory(mem_bytes, deadline, resources):
    """Ask ``limits.admission`` (with the jobs already running) until it says yes or the deadline passes."""
    while True:
        verdict = limits.admission(mem_bytes, running_bytes=limits.running_job_bytes(), resources=resources)
        if verdict["admit"] or time.monotonic() >= deadline:
            return verdict
        time.sleep(min(POLL_SECONDS, max(0.0, deadline - time.monotonic())))


def _wait_for_cores(n_cores, deadline, resources):
    """Idle cores of the machine share until there are ``n_cores`` of them or the deadline passes."""
    while True:
        cores = limits.pick_idle_cores(limits.core_busy_fractions(CORE_SAMPLE_SECONDS), n=n_cores,
                                       resources=resources)
        if len(cores) >= n_cores or time.monotonic() >= deadline:
            return cores
        time.sleep(min(POLL_SECONDS, max(0.0, deadline - time.monotonic())))


def _compare_output(output, reference_path, produced_path):
    """``compare_files(reference, produced)`` as a dict; an unreadable file or malformed JSON is a not-Equal
    comparison that says why (``error``), not an exception."""
    try:
        result = compare.compare_files(reference_path, produced_path, volatile=output["volatile"],
                                       kind=output["compare"])
    except (OSError, ValueError) as exc:
        result = {"equal": False, "exact": False, "byte_identical": False, "differences": [],
                  "volatile_removed": [], "n_values": 0, "sha256_a": None, "sha256_b": None,
                  "error": f"{type(exc).__name__}: {exc}"}
    return {"output": output["path"], "reference": output["reference"], **result}


# ----------------------------------------------------------------------------------------------- replay
def replay(task, *, project_root, environments, runs_dir, ledger_path, harness="none", model="none",
           approvals_dir=None, allowed_signers=None, references_dir=None, cores=None, resources=None,
           wait_seconds=0):
    """Replay one task; returns the dict described in plan section 4:
    ``{"task", "status", "comparisons", "run", "run_dir", "ledger_seq", "refused_by", "reason"}``.

    ``references_dir``: where the reference files are looked up (default: the clone).  ``cores``: a list of cores
    of the machine share, or None to wait for idle ones.  Raises ``registry.RegistryError``, ``guards.GuardError``
    only for a bad task or path (a refused task is returned as ``REFUSED``), ``limits.LimitError`` for a bad
    request, ``ReplayError`` when the clone or an input cannot be used."""
    registry.validate_task(task, environments)
    runs_dir = os.path.abspath(runs_dir)        # git archive runs in the clone's folder: no relative paths past here
    if task["check"]["type"] == "verifier":
        raise ReplayError(f"{task['name']}: check type 'verifier' is not supported by replay in milestone 1")
    clone = os.path.join(project_root, "work", task["repo"])
    approvals_dir = approvals_dir or os.path.join(project_root, "owner", "approvals")
    allowed_signers = allowed_signers or os.path.join(project_root, "owner", "allowed_signers")
    references_dir = references_dir or clone
    environment = environments[task["environment"]]
    python = os.path.expanduser(environment["python"])
    cost = task["cost"]

    record = {"task": task["name"], "task_sha256": registry.task_sha256(task),
              "commit": _git(clone, "rev-parse", "HEAD").strip(),
              "environment": {"name": task["environment"], "python": environment["python"]},
              "inputs": {}, "outputs": {}, "references": {}, "seeds": task["seeds"], "harness": harness,
              "model": model, "limits": {key: cost[key] for key in ("cpu_seconds", "mem_bytes", "cores")}}
    ledger_file = ledger.Ledger(ledger_path)

    def finish(status, *, comparisons=(), run=None, run_dir=None, refused_by=None, reason=""):
        record.update(status=status, run=run, refused_by=refused_by, reason=reason,
                      comparisons=[{key: c.get(key) for key in COMPARISON_KEYS if key in c} for c in comparisons])
        entry = ledger_file.append(record)
        return {"task": task["name"], "status": status, "comparisons": list(comparisons), "run": run,
                "run_dir": run_dir, "ledger_seq": entry["seq"], "refused_by": refused_by, "reason": reason}

    # 1. guard: money and long runs need an owner signature
    try:
        guards.check_task(task, approvals_dir=approvals_dir, allowed_signers=allowed_signers)
    except guards.GuardError as exc:
        return finish("REFUSED", refused_by="guard", reason=str(exc))

    # 2. scratch copy and input hashes
    run_dir = os.path.join(runs_dir, f"{time.strftime('%Y%m%dT%H%M%S')}-{task['name']}-{uuid.uuid4().hex[:6]}")
    guards.check_write(run_dir, project_root)
    os.makedirs(os.path.join(run_dir, CONDUCTOR_DIR))
    keep = False
    try:
        record["inputs"] = _materialise_inputs(clone, task["inputs"], run_dir)
        record["environment"]["python_version"] = _python_version(python)

        # 3. admission: memory first, then idle cores of the share; wait, never push in
        deadline = time.monotonic() + wait_seconds
        verdict = _wait_for_memory(cost["mem_bytes"], deadline, resources)
        if not verdict["admit"]:
            return finish("REFUSED", refused_by="memory", reason=verdict["reason"])
        if cores is None:
            cores = _wait_for_cores(cost["cores"], deadline, resources)
            if len(cores) < cost["cores"]:
                return finish("REFUSED", refused_by="cores",
                              reason=f"{len(cores)} of the {cost['cores']} idle core(s) needed are free in the "
                                     f"machine share")

        # 4. run in the scratch copy (the runner counts the job in runs/_running while it lives)
        argv = [python if part == "{python}" else part for part in task["command"]]
        job_env = {**environment.get("env", {}), **task.get("env", {})}
        run = limits.run_limited(
            argv, cpu_seconds=cost["cpu_seconds"], mem_bytes=cost["mem_bytes"], cores=cores, cwd=run_dir,
            env=job_env, resources=resources, wall_seconds=10 * cost["cpu_seconds"] + 60,
            stdout_path=os.path.join(run_dir, CONDUCTOR_DIR, "stdout.txt"),
            stderr_path=os.path.join(run_dir, CONDUCTOR_DIR, "stderr.txt"))
        keep = True
    finally:
        if not keep:
            shutil.rmtree(run_dir, ignore_errors=True)       # nothing ran: no evidence to keep

    for output in task["outputs"]:
        record["outputs"][output["path"]] = _sha256_or_none(os.path.join(run_dir, output["path"]))
        record["references"][output["path"]] = _sha256_or_none(os.path.join(references_dir, output["reference"]))
    if run["status"].startswith("KILLED"):
        return finish(run["status"], run=run, run_dir=run_dir)
    if run["returncode"] != task.get("expected_returncode", 0):
        return finish("FAILED", run=run, run_dir=run_dir)

    # 5. compare every declared output with its reference
    comparisons = [_compare_output(output, os.path.join(references_dir, output["reference"]),
                                   os.path.join(run_dir, output["path"])) for output in task["outputs"]]
    key = "exact" if task["check"]["type"] == "exact-to-reference" else "equal"
    return finish("EQUAL" if all(c[key] for c in comparisons) else "DIFFERENT", comparisons=comparisons, run=run,
                  run_dir=run_dir)
