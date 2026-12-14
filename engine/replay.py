"""Replay of a registered gate in a scratch copy, compared with the stored result (docs/METHODS.md section 5).

The clone of the source repository is never written.  For each replay the task's declared inputs are taken out of
the clone at its ``HEAD`` commit (``git archive``, committed content only) into a fresh run folder, the command
runs there under the limits of ``engine.limits``, each declared output is compared with its reference file as
committed in the clone (``git show HEAD:<path>``, METHODS 5.3; a reference folder can be given explicitly), and one
ledger entry is appended whatever the outcome.  Files of ``untracked_inputs`` (not in the commit) are copied from the
clone's folder and ``project_inputs`` from this project; both are hashed and named in the record.

Order inside ``replay``: validate the task -> guard (``guards.check_task``) -> references and the volatile-key check
against them (``REFUSED`` with ``refused_by: "volatile"`` if a pointer would hide a flag or a verdict) -> scratch copy
and input hashes -> admission by memory (free memory floor, share cap, jobs already running) -> idle cores of the machine share ->
run -> compare.  If memory or cores are not available the replay waits up to ``wait_seconds`` and then returns
``REFUSED`` (kickoff rule 5: wait, never push in); the scratch copy of a refused replay is removed because
nothing ran in it.  The scratch copy of a replay that ran is kept: its outputs are what the ledger hashes
refer to (the caller chooses ``runs_dir``, e.g. ``runs/``, and may delete old run folders).

Standard library only.
"""
import hashlib
import os
import platform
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
COMPARISON_KEYS = ("output", "equal", "exact", "byte_identical", "written", "error")   # what the ledger keeps
OLD_MTIME = 946684800                        # 2000-01-01: an output that is also an input gets this time before the run
CODE_PATHS = ("engine", "conductor.py", "projects")     # what "the conductor is dirty" refers to
ENGINE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # the repository that holds engine/


class ReplayError(Exception):
    """The replay cannot be carried out (bad clone, missing input, unsupported check).  Not a verdict."""


# ----------------------------------------------------------------------------------------------- helpers
def sha256_file(path):
    """SHA-256 (64 hex digits) of the bytes of the file ``path``.  The public helper of the engine."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


_sha256_file = sha256_file                      # the name used inside this module before the helper became public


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


def head_commit(clone):
    """The commit the clone is at (full hash)."""
    return _git(clone, "rev-parse", "HEAD").strip()


def _git_bytes(clone, *args):
    """Like ``_git`` but returns ``(returncode, stdout bytes)`` and does not raise on a failing git command."""
    env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}
    try:
        result = subprocess.run(["git", "-C", clone, *args], env=env, capture_output=True,
                                stdin=subprocess.DEVNULL, timeout=GIT_TIMEOUT_SECONDS)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ReplayError(f"git {args[0]} on {clone} could not run: {type(exc).__name__}: {exc}") from exc
    return result.returncode, result.stdout


def _committed_bytes(clone, path):
    """The bytes of ``path`` as committed at the clone's HEAD, or None if the commit has no such file."""
    code, data = _git_bytes(clone, "show", f"HEAD:{path}")
    return data if code == 0 else None


def _worktree_differs(clone, paths):
    """Sorted tracked files below ``paths`` whose content in the clone's folder differs from the commit (what a
    reader of the folder would see that the replay does not use)."""
    code, data = _git_bytes(clone, "diff", "--name-only", "-z", "HEAD", "--", *paths)
    if code != 0:
        raise ReplayError(f"git diff on {clone} failed (exit {code})")
    return sorted({name.decode("utf-8", "surrogateescape") for name in data.split(b"\0") if name})


def _copy_tree(source_root, relative, run_dir):
    """Copy ``source_root/relative`` (a file or a folder) into ``run_dir`` under the same relative path; refuses a
    missing path and symbolic links; skips Python byte-code.  Returns the relative paths of the files copied."""
    source = os.path.join(source_root, relative)
    if os.path.islink(source) or not os.path.exists(source):
        raise ReplayError(f"input {relative!r} does not exist in {source_root} (or is a symbolic link)")
    copied = []

    def copy_file(src, rel):
        if os.path.islink(src):
            raise ReplayError(f"input {rel!r} is a symbolic link; links are not followed")
        target = os.path.join(run_dir, rel)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copyfile(src, target)
        copied.append(rel)

    if os.path.isfile(source):
        copy_file(source, relative)
    else:
        for base, dirs, files in os.walk(source):
            dirs[:] = sorted(d for d in dirs if d != "__pycache__")
            for name in sorted(files):
                if not name.endswith(".pyc"):
                    src = os.path.join(base, name)
                    copy_file(src, os.path.relpath(src, source_root))
    if not copied:
        raise ReplayError(f"input {relative!r} of {source_root} holds no file")
    return copied


def _cpu_model():
    try:
        with open("/proc/cpuinfo", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if line.startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or platform.machine() or "unknown"


def _mem_total_bytes():
    with open("/proc/meminfo", encoding="ascii", errors="replace") as handle:
        for line in handle:
            if line.startswith("MemTotal:"):
                return int(line.split()[1]) * 1024
    raise ReplayError("MemTotal not found in /proc/meminfo")


def machine_description():
    """What the ledger says about the machine: no host name, no user name, no path (the ledger is public)."""
    return {"n_cpus": os.cpu_count(), "cpu_model": _cpu_model(), "mem_total_bytes": _mem_total_bytes()}


def conductor_provenance():
    """``{"commit", "dirty"}`` of the repository that holds ``engine/`` (not of the clone): ``dirty`` is true if a
    tracked file differs from the commit or an untracked file exists under ``CODE_PATHS`` (the conductor's code, the
    registry and the rules); notes, reports, results, scratch files and the ledger do not count."""
    code, head = _git_bytes(ENGINE_ROOT, "rev-parse", "HEAD")
    if code != 0:
        raise ReplayError(f"the conductor's own repository {ENGINE_ROOT} has no readable commit")
    code, changed = _git_bytes(ENGINE_ROOT, "status", "--porcelain", "--untracked-files=no", "--", *CODE_PATHS)
    code2, new = _git_bytes(ENGINE_ROOT, "ls-files", "--others", "--exclude-standard", "--", *CODE_PATHS)
    if code != 0 or code2 != 0:
        raise ReplayError(f"git status of the conductor's own repository {ENGINE_ROOT} failed")
    return {"commit": head.decode("ascii").strip(), "dirty": bool(changed.strip() or new.strip())}


def _volatile_hits(output, data):
    """Places below the output's volatile pointers in the stored reference ``data`` (bytes) that hide a flag or a
    verdict (``registry.volatile_offenders``).  An unreadable reference hides nothing here: the comparison reports it."""
    if data is None or output["compare"] == "bytes" or not output["volatile"]:
        return []
    try:
        text = compare._decode_utf8(data, output["reference"])
        if output["compare"] == "json":
            return registry.volatile_offenders(output["volatile"], compare._parse_json(text, output["reference"]))
        docs = [compare._parse_json(line, output["reference"]) for line in text.split("\n") if line.strip()]
        return [f"/{number}{hit}" for number, doc in enumerate(docs)       # a pointer applies to every line
                for hit in registry.volatile_offenders(output["volatile"], doc)]
    except ValueError:
        return []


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


def _compare_output(output, reference, produced_path, written=True):
    """``compare_raw(reference bytes, produced file)`` as a dict; ``reference`` is the stored reference held in
    memory (None if there is none), so that the job cannot touch it.  An unreadable file or malformed JSON is a
    not-Equal comparison that says why (``error``), not an exception.  ``written`` is False if the command did not write the
    output (METHODS 5.3): the comparison is then not made and the result is not Equal."""
    if not written:
        return {"output": output["path"], "reference": output["reference"], "equal": False, "exact": False,
                "byte_identical": False, "differences": [], "volatile_removed": [], "n_values": 0, "sha256_a": None,
                "sha256_b": None, "written": False,
                "error": f"the command did not write {output['path']}: the file is the unchanged copy of a declared "
                         f"input"}
    try:
        if reference is None:
            raise FileNotFoundError(f"reference {output['reference']} does not exist (in the commit, or in the "
                                    f"reference folder)")
        with open(produced_path, "rb") as handle:
            produced = handle.read()
        result = compare.compare_raw(reference, produced, output["reference"], produced_path,
                                     volatile=output["volatile"], kind=output["compare"])
    except (OSError, ValueError) as exc:
        result = {"equal": False, "exact": False, "byte_identical": False, "differences": [],
                  "volatile_removed": [], "n_values": 0, "sha256_a": None, "sha256_b": None,
                  "error": f"{type(exc).__name__}: {exc}"}
    return {"output": output["path"], "reference": output["reference"], "written": True, **result}


# ----------------------------------------------------------------------------------------------- scratch run
def run_task_in_scratch(task, command, *, project_root, runs_dir, record, python, job_env, cores=None, resources=None,
                        wait_seconds=0, prepare=None, extra_inputs=None, age=()):
    """The part of a run that replay and the verifier checks share: make a scratch folder, copy the inputs into it,
    wait for the machine share, run the command under the limits, hash the outputs.

    ``record`` is the ledger record of the caller; this function fills ``inputs`` (every tracked, untracked, project
    and extra input with its SHA-256), the lists ``untracked_inputs`` and ``project_inputs`` (they must exist in the
    record when the task has such inputs), ``environment["python_version"]`` and ``outputs`` (SHA-256 of every output
    the task declares, ``None`` if absent).  ``prepare(run_dir)``: called once the folder exists, before any input is
    copied; it returns ``None`` or ``(refused_by, reason)`` to stop the run.  ``extra_inputs``: ``{relative path:
    bytes}`` written into the folder after the copies and recorded as inputs.  ``age``: relative paths whose time is
    set to the year 2000 before the run (outputs that are also inputs).  ``cores``: the cores of the machine share or
    ``None`` to wait for idle ones.  The caller has checked the guards.

    Returns ``{"refused_by", "reason", "run", "run_dir", "before"}``.  ``refused_by`` is ``None`` when the command
    ran (``run`` is the result of ``limits.run_limited``, ``run_dir`` the kept folder, ``before`` the modification
    times in ns of the aged files); otherwise it is ``"memory"``, ``"cores"`` or whatever ``prepare`` returned, the
    folder is removed and ``run`` and ``run_dir`` are ``None``."""
    clone = os.path.join(project_root, "work", task["repo"])
    cost = task["cost"]
    run_dir = os.path.join(runs_dir, f"{time.strftime('%Y%m%dT%H%M%S')}-{task['name']}-{uuid.uuid4().hex[:6]}")
    guards.check_write(run_dir, project_root)
    os.makedirs(os.path.join(run_dir, CONDUCTOR_DIR))
    keep = False
    before = {}
    try:
        stop = prepare(run_dir) if prepare else None
        if stop:
            return {"refused_by": stop[0], "reason": stop[1], "run": None, "run_dir": None, "before": before}
        record["inputs"] = _materialise_inputs(clone, task["inputs"], run_dir)
        for relative in task.get("untracked_inputs", ()):
            for copied in _copy_tree(clone, relative, run_dir):
                record["inputs"][copied] = _sha256_file(os.path.join(run_dir, copied))
                record["untracked_inputs"].append(copied)
        for relative in task.get("project_inputs", ()):
            for copied in _copy_tree(project_root, relative, run_dir):
                record["project_inputs"][copied] = _sha256_file(os.path.join(run_dir, copied))
        for relative, data in (extra_inputs or {}).items():
            with open(os.path.join(run_dir, relative), "wb") as handle:
                handle.write(data)
            record["inputs"][relative] = hashlib.sha256(data).hexdigest()
        record["environment"]["python_version"] = _python_version(python)
        for relative in age:                                  # outputs that exist now are copies of inputs: age them
            produced = os.path.join(run_dir, relative)
            if os.path.isfile(produced):
                os.utime(produced, (OLD_MTIME, OLD_MTIME))
                before[relative] = os.stat(produced).st_mtime_ns

        # admission: memory first, then idle cores of the share; wait, never push in
        deadline = time.monotonic() + wait_seconds
        verdict = _wait_for_memory(cost["mem_bytes"], deadline, resources)
        if not verdict["admit"]:
            return {"refused_by": "memory", "reason": verdict["reason"], "run": None, "run_dir": None,
                    "before": before}
        if cores is None:
            cores = _wait_for_cores(cost["cores"], deadline, resources)
            if len(cores) < cost["cores"]:
                return {"refused_by": "cores", "run": None, "run_dir": None, "before": before,
                        "reason": f"{len(cores)} of the {cost['cores']} idle core(s) needed are free in the machine "
                                  f"share"}

        # run in the scratch copy (the runner counts the job in runs/_running while it lives)
        argv = [python if part == "{python}" else part for part in command]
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
    return {"refused_by": None, "reason": "", "run": run, "run_dir": run_dir, "before": before}


# ----------------------------------------------------------------------------------------------- replay
def replay(task, *, project_root, environments, runs_dir, ledger_path, harness="none", model="none",
           approvals_dir=None, allowed_signers=None, references_dir=None, cores=None, resources=None,
           wait_seconds=0, parameters=None, request_sha256=None):
    """Replay one task; returns the dict described in plan section 4:
    ``{"task", "status", "comparisons", "run", "run_dir", "ledger_seq", "refused_by", "reason",
    "reference_source", "worktree_differs"}``.

    ``references_dir``: a folder to read the reference files from; by default they are the committed files of the
    clone (``reference_source`` ``"HEAD"``, otherwise ``"directory"``).  ``cores``: a list of cores of the machine
    share, or None to wait for idle ones.  ``parameters``: values of the task's declared parameters (``{name:
    integer}``).  ``request_sha256``: the request this replay belongs to, written into the record.  Raises
    ``registry.RegistryError``, ``guards.GuardError`` only for a bad task or path (a refused task is returned as
    ``REFUSED``), ``limits.LimitError`` for a bad request, ``ReplayError`` when the clone or an input cannot be
    used."""
    registry.validate_task(task, environments)
    command = registry.bind_command(task, parameters or {})
    runs_dir = os.path.abspath(runs_dir)        # git archive runs in the clone's folder: no relative paths past here
    if task["check"]["type"] == "verifier":
        raise ReplayError(f"{task['name']}: check type 'verifier' is not supported by replay in milestone 1")
    clone = os.path.join(project_root, "work", task["repo"])
    approvals_dir = approvals_dir or os.path.join(project_root, "owner", "approvals")
    allowed_signers = allowed_signers or os.path.join(project_root, "owner", "allowed_signers")
    reference_source = "directory" if references_dir else "HEAD"
    environment = environments[task["environment"]]
    python = os.path.expanduser(environment["python"])
    cost = task["cost"]

    record = {"task": task["name"], "task_sha256": registry.task_sha256(task),
              "commit": head_commit(clone),
              "conductor": conductor_provenance(), "machine": machine_description(),
              "environment": {"name": task["environment"], "python": environment["python"]},
              "inputs": {}, "outputs": {}, "references": {}, "seeds": task["seeds"], "harness": harness,
              "model": model, "limits": {key: cost[key] for key in ("cpu_seconds", "mem_bytes", "cores")},
              "reference_source": reference_source}
    record["worktree_differs"] = _worktree_differs(
        clone, [*task["inputs"], *(output["reference"] for output in task["outputs"])])
    job_env = {**environment.get("env", {}), **task.get("env", {})}
    full_env = limits.build_environment(job_env)
    record["threads"] = {name: full_env[name] for name in limits.THREAD_ENV}
    if "parameters" in task:
        record["parameters"] = dict(parameters)
    if request_sha256 is not None:
        record["request_sha256"] = request_sha256
    if task.get("untracked_inputs"):
        record["untracked_inputs"] = []
    if task.get("project_inputs"):
        record["project_inputs"] = {}
    ledger_file = ledger.Ledger(ledger_path)

    def finish(status, *, comparisons=(), run=None, run_dir=None, refused_by=None, reason=""):
        record.update(status=status, run=run, refused_by=refused_by, reason=reason,
                      comparisons=[{key: c.get(key) for key in COMPARISON_KEYS if key in c} for c in comparisons])
        entry = ledger_file.append(record)
        return {"task": task["name"], "status": status, "comparisons": list(comparisons), "run": run,
                "run_dir": run_dir, "ledger_seq": entry["seq"], "refused_by": refused_by, "reason": reason,
                "reference_source": reference_source, "worktree_differs": record["worktree_differs"]}

    # 1. guard: money and long runs need an owner signature
    try:
        guards.check_task(task, approvals_dir=approvals_dir, allowed_signers=allowed_signers)
    except guards.GuardError as exc:
        return finish("REFUSED", refused_by="guard", reason=str(exc))

    # 2.-4. scratch copy, references, input hashes, admission, run (references: committed files or an explicit
    # folder, kept in memory only - a gate that overwrote a copy in its own folder would otherwise be compared with
    # itself - and a volatile key may not hide a verdict in them)
    reference_data = {}                                      # the stored references, held in memory

    def read_references(_run_dir):
        for output in task["outputs"]:
            if reference_source == "HEAD":
                data = _committed_bytes(clone, output["reference"])
            else:
                path = os.path.join(references_dir, output["reference"])
                data = None
                if os.path.isfile(path):
                    with open(path, "rb") as handle:
                        data = handle.read()
            record["references"][output["path"]] = None if data is None else hashlib.sha256(data).hexdigest()
            reference_data[output["path"]] = data
            hits = _volatile_hits(output, data)
            if hits:
                return ("volatile", f"the volatile keys of output {output['path']!r} would hide a flag, a verdict "
                                    f"word or a verdict key of the stored reference at: {', '.join(hits)}")
        return None

    scratch = run_task_in_scratch(
        task, command, project_root=project_root, runs_dir=runs_dir, record=record, python=python, job_env=job_env,
        cores=cores, resources=resources, wait_seconds=wait_seconds, prepare=read_references,
        age=[output["path"] for output in task["outputs"]])
    if scratch["refused_by"]:
        return finish("REFUSED", refused_by=scratch["refused_by"], reason=scratch["reason"])
    run, run_dir, before = scratch["run"], scratch["run_dir"], scratch["before"]
    if run["status"].startswith("KILLED"):
        return finish(run["status"], run=run, run_dir=run_dir)
    if run["returncode"] != task.get("expected_returncode", 0):
        return finish("FAILED", run=run, run_dir=run_dir)

    # 5. compare every declared output with its reference
    comparisons = []
    for output in task["outputs"]:
        produced = os.path.join(run_dir, output["path"])
        unchanged = output["path"] in before and os.stat(produced).st_mtime_ns == before[output["path"]]
        comparison = _compare_output(output, reference_data[output["path"]], produced, written=not unchanged)
        if not os.path.isfile(produced):
            comparison["written"] = False
        comparisons.append(comparison)
    key = "exact" if task["check"]["type"] == "exact-to-reference" else "equal"
    return finish("EQUAL" if all(c[key] for c in comparisons) else "DIFFERENT", comparisons=comparisons, run=run,
                  run_dir=run_dir)
