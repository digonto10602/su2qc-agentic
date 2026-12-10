"""Running a task under CPU, memory and core limits (docs/METHODS.md section 3; kickoff rules 4, 5, 9).

Standard library only, Linux only (reads ``/proc``).

Two layers of limits
--------------------
* The **ceilings of the kickoff** are constants of this module: at most ``MAX_CORES`` cores, never the cores in
  ``FORBIDDEN_CORES``, at most ``MAX_TOTAL_MEM_BYTES`` for all jobs together, no start while less than
  ``MIN_FREE_MEM_BYTES`` is available, at most ``TEST_CPU_SECONDS`` per test.
* The **machine share** is data, read from ``config/resources.json`` at every call (``load_resources``): the cores
  this project may use, the memory cap for all its jobs together, the free-memory floor and the niceness.  The file
  can only tighten the ceilings.  No core number of the share is written anywhere in the code.

How a job is limited
--------------------
The job starts in its own session (``setsid``), so it and everything it starts can be found and killed together.
Every poll (``POLL_SECONDS``, at most 0.25 s) sums CPU time (user + system, including children that already ended
and were collected) and resident memory over the whole process tree; over a limit the whole tree gets SIGKILL.
With ``p`` busy processes the CPU time can exceed the limit ``T`` by at most ``p * POLL_SECONDS`` plus the time
to deliver the kill.

Where ``systemd-run --user --scope`` works, the job additionally runs inside a transient scope with
``MemoryMax=<limit>`` and ``MemorySwapMax=0``: the kernel then enforces the memory limit exactly, also between two
polls.  The polling stays the primary method (it works without a user service manager); the scope is a second
barrier.  Core binding (``sched_setaffinity``) and niceness are applied to the job before it starts.

Known limits of the method (flagged, not hidden):
* A job that leaves its session (``setsid``) and is then orphaned escapes the tree accounting; descendants that
  keep their parent chain are still found.  The memory scope (a cgroup) is not escaped.
* Shared pages of forked workers are counted once per worker, so the memory sum can only over-estimate.
* ``peak_rss_bytes`` is the larger of the polled tree sum and the kernel's ``ru_maxrss`` (one process), so a very
  short job is still measured.
* A job that ends successfully but over its CPU or memory limit (between two polls) is reported as
  ``KILLED_CPU`` / ``KILLED_MEMORY``: the limit is a budget, and an overrun is an error even if nothing was left
  to kill.  ``returncode`` still shows the real exit code.
"""
import contextlib
import json
import math
import os
import re
import shutil
import signal
import subprocess
import time
import uuid
from pathlib import Path

# ----------------------------------------------------------------------------- ceilings of the kickoff
MAX_CORES = 4
FORBIDDEN_CORES = frozenset({18, 19})
MAX_TOTAL_MEM_BYTES = 6 * 2 ** 30
MIN_FREE_MEM_BYTES = 4 * 2 ** 30
TEST_CPU_SECONDS = 120
IDLE_BUSY_BELOW = 0.25

# ----------------------------------------------------------------------------- implementation constants
POLL_SECONDS = 0.1                      # must stay <= 0.25 (METHODS section 3)
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RESOURCES = PROJECT_ROOT / "config" / "resources.json"
RUNNING_DIR = PROJECT_ROOT / "runs" / "_running"      # one small file per running job (admission accounting)

# A variable whose name contains one of these words never reaches a job (kickoff rule 7).
SECRET_NAME = re.compile(r"KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL", re.IGNORECASE)
# Thread counts belong to the task (METHODS section 2): the default is one thread; the task's env may override.
THREAD_ENV = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS",
              "RAYON_NUM_THREADS")
PINNED_ENV = {"PYTHONDONTWRITEBYTECODE": "1", **{name: "1" for name in THREAD_ENV}}

# A kernel kill at the memory limit is recognised if the job's peak was at least this fraction of the limit.
OOM_PEAK_FRACTION = 0.8

STATUSES = ("OK", "FAILED", "KILLED_CPU", "KILLED_MEMORY", "KILLED_WALL")

_CLOCK_TICKS = os.sysconf("SC_CLK_TCK")
_PAGE_BYTES = os.sysconf("SC_PAGE_SIZE")


class LimitError(Exception):
    """A request violates a limit, or the machine share cannot be read.  Raised before anything starts."""


# ============================================================================= the machine share
def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def parse_core_list(spec):
    """``"4-6"`` -> [7, 8, 9]; ``"3,5-6"`` -> [3, 5, 6].  Raises ValueError for anything else."""
    if not isinstance(spec, str) or not spec.strip():
        raise ValueError(f"core list must be non-empty text such as '4-6' or '3,5-6', got {spec!r}")
    cores = set()
    for part in spec.split(","):
        match = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+)\s*)?", part)
        if not match:
            raise ValueError(f"bad core range {part!r} in {spec!r}")
        low = int(match.group(1))
        high = int(match.group(2)) if match.group(2) is not None else low
        if high < low:
            raise ValueError(f"reversed core range {part!r} in {spec!r}")
        cores.update(range(low, high + 1))
    return sorted(cores)


def load_resources(path=None):
    """Read the machine share and tighten it by the ceilings.

    ``path=None`` means ``<project>/config/resources.json``.  File keys: ``cores`` (text such as ``"4-6"``),
    ``forbidden_cores`` (list of integers), ``max_total_mem_gib``, ``min_free_mem_gib``, ``owner_reserve_gib``
    (optional), ``nice`` (optional); other keys are ignored.

    Returns ``{"path", "cores", "nice", "max_total_mem_bytes", "min_free_mem_bytes"}`` where
    cores = listed cores minus ``FORBIDDEN_CORES`` minus the file's ``forbidden_cores``;
    cap = min(file, ``MAX_TOTAL_MEM_BYTES``);
    floor = max(file, ``MIN_FREE_MEM_BYTES``, owner reserve): the floor never lies below the owner's reserve.
    An unreadable or inconsistent file raises ``LimitError`` (fail closed).
    """
    path = DEFAULT_RESOURCES if path is None else Path(path)
    try:
        with open(path, "rb") as handle:
            doc = json.loads(handle.read())
        if not isinstance(doc, dict):
            raise ValueError("top level must be a JSON object")
        listed = parse_core_list(doc["cores"])
        extra_forbidden = doc.get("forbidden_cores", [])
        if not isinstance(extra_forbidden, list) or not all(_is_int(c) for c in extra_forbidden):
            raise ValueError("forbidden_cores must be a list of integers")
        cap_gib, floor_gib = doc["max_total_mem_gib"], doc["min_free_mem_gib"]
        reserve_gib = doc.get("owner_reserve_gib", 0)
        for name, value in (("max_total_mem_gib", cap_gib), ("min_free_mem_gib", floor_gib),
                            ("owner_reserve_gib", reserve_gib)):
            if not _is_number(value) or value < 0:
                raise ValueError(f"{name} must be a non-negative number, got {value!r}")
        if cap_gib <= 0:
            raise ValueError("max_total_mem_gib must be positive")
        nice = doc.get("nice", 0)
        if not _is_int(nice) or not 0 <= nice <= 19:
            raise ValueError(f"nice must be an integer 0..19, got {nice!r}")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise LimitError(f"machine share {path} cannot be used: {type(exc).__name__}: {exc}") from exc
    cores = sorted(set(listed) - FORBIDDEN_CORES - set(extra_forbidden))
    if not cores:
        raise LimitError(f"machine share {path} leaves no usable core after removing forbidden cores")
    gib = 2 ** 30
    return {"path": str(path), "cores": cores, "nice": nice,
            "max_total_mem_bytes": min(int(cap_gib * gib), MAX_TOTAL_MEM_BYTES),
            "min_free_mem_bytes": max(int(floor_gib * gib), MIN_FREE_MEM_BYTES, int(reserve_gib * gib))}


# ============================================================================= cores and memory admission
def core_busy_fractions(sample_seconds=0.5):
    """Busy fraction of every core over a sampling window, from ``/proc/stat``: ``{core: fraction in [0, 1]}``.

    Time spent waiting for input/output counts as idle (the core is free to compute)."""
    if not _is_number(sample_seconds) or sample_seconds <= 0:
        raise LimitError(f"sample_seconds must be positive, got {sample_seconds!r}")
    before = _read_cpu_times()
    time.sleep(sample_seconds)
    after = _read_cpu_times()
    fractions = {}
    for core, (total_a, idle_a) in after.items():
        total_b, idle_b = before.get(core, (total_a, idle_a))
        span = total_a - total_b
        fractions[core] = 0.0 if span <= 0 else min(1.0, max(0.0, 1.0 - (idle_a - idle_b) / span))
    return fractions


def _read_cpu_times():
    """{core: (total ticks, idle ticks)}; total = user nice system idle iowait irq softirq steal (guest is in user)."""
    times = {}
    with open("/proc/stat") as handle:
        for line in handle:
            match = re.match(r"cpu(\d+)\s+(.*)", line)
            if match:
                fields = [int(x) for x in match.group(2).split()]
                times[int(match.group(1))] = (sum(fields[:8]), fields[3] + fields[4])
    return times


def pick_idle_cores(busy_fraction, n=MAX_CORES, resources=None):
    """Up to ``n`` idle cores of the machine share, idlest first, ties by core number.

    Idle means busy fraction below ``IDLE_BUSY_BELOW``.  Cores outside the share and forbidden cores are never
    returned.  The result can be shorter than ``n``, or ``[]``: the caller then waits.  ``n`` outside
    1..``MAX_CORES`` raises ``LimitError``."""
    if not _is_int(n) or not 1 <= n <= MAX_CORES:
        raise LimitError(f"at most {MAX_CORES} cores may be used and at least 1; asked for {n!r}")
    share = set(load_resources(resources)["cores"])
    idle = sorted((fraction, core) for core, fraction in busy_fraction.items()
                  if core in share and core not in FORBIDDEN_CORES and fraction < IDLE_BUSY_BELOW)
    return [core for _, core in idle[:n]]


def _mem_available_bytes(meminfo_path):
    try:
        with open(meminfo_path) as handle:
            for line in handle:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError) as exc:
        raise LimitError(f"cannot read MemAvailable from {meminfo_path}: {exc}") from exc
    raise LimitError(f"no MemAvailable line in {meminfo_path}")


def admission(mem_request_bytes, meminfo_path="/proc/meminfo", running_bytes=0, resources=None):
    """May a job asking for ``mem_request_bytes`` start now?  ``{"admit": bool, "reason": str}``.

    With cap C and floor F of the machine share and A = MemAvailable, the job is admitted only if
    (a) A >= F, (b) running_bytes + request <= C, (c) A - request >= F.  Condition (c) is stricter than the
    kickoff's wording: the job itself may not push free memory below the floor either.  ``running_bytes`` is the
    sum of the limits of the jobs already running (see ``running_job_bytes``).  A refusal is not an error: the
    caller waits and asks again (kickoff rule 5)."""
    if not _is_int(mem_request_bytes) or mem_request_bytes < 0:
        raise LimitError(f"mem_request_bytes must be a non-negative integer, got {mem_request_bytes!r}")
    if not _is_int(running_bytes) or running_bytes < 0:
        raise LimitError(f"running_bytes must be a non-negative integer, got {running_bytes!r}")
    share = load_resources(resources)
    cap, floor = share["max_total_mem_bytes"], share["min_free_mem_bytes"]
    available = _mem_available_bytes(meminfo_path)
    gib = 2 ** 30
    if available < floor:
        return {"admit": False, "reason": f"free memory {available / gib:.2f} GiB is below the floor "
                                          f"{floor / gib:.2f} GiB: wait"}
    if running_bytes + mem_request_bytes > cap:
        return {"admit": False, "reason": f"running jobs {running_bytes / gib:.2f} GiB plus this job "
                                          f"{mem_request_bytes / gib:.2f} GiB would exceed the memory cap "
                                          f"{cap / gib:.2f} GiB of the machine share: wait"}
    if available - mem_request_bytes < floor:
        return {"admit": False, "reason": f"this job ({mem_request_bytes / gib:.2f} GiB) would take free memory "
                                          f"{available / gib:.2f} GiB below the floor {floor / gib:.2f} GiB: wait"}
    return {"admit": True, "reason": ""}


# ============================================================================= running-jobs accounting
def _process_start_ticks(pid):
    """Start time of a process in clock ticks since boot (field 22 of /proc/<pid>/stat), None if it is gone."""
    try:
        with open(f"/proc/{pid}/stat") as handle:
            return int(handle.read().rpartition(")")[2].split()[19])
    except (OSError, IndexError, ValueError):
        return None


def _register_job(mem_bytes, argv, directory):
    """Write one file saying 'this runner holds ``mem_bytes`` of the cap'; returns its path."""
    directory = Path(directory)
    entry = {"pid": os.getpid(), "start_ticks": _process_start_ticks(os.getpid()), "mem_bytes": mem_bytes,
             "command": argv[0], "started_unix": time.time()}
    try:
        directory.mkdir(parents=True, exist_ok=True)
        final = directory / f"{os.getpid()}-{uuid.uuid4().hex[:12]}.json"
        partial = final.with_suffix(".tmp")
        partial.write_text(json.dumps(entry))
        os.replace(partial, final)          # atomic: a reader never sees half a file
    except OSError as exc:
        raise LimitError(f"cannot record the running job in {directory}: {exc}") from exc
    return final


def running_job_bytes(directory=None):
    """Sum of the memory limits of the jobs of ``run_limited`` that are running now (all runner processes).

    Entries of runners that no longer exist (killed without cleanup) are removed.  A damaged entry raises
    ``LimitError``: the accounting must not silently under-count."""
    directory = Path(RUNNING_DIR if directory is None else directory)
    if not directory.is_dir():
        return 0
    total = 0
    for path in sorted(directory.glob("*.json")):
        try:
            entry = json.loads(path.read_text())
            pid, start, mem = entry["pid"], entry["start_ticks"], entry["mem_bytes"]
            if not (_is_int(pid) and _is_int(mem) and mem >= 0):
                raise ValueError("fields have the wrong type")
        except FileNotFoundError:
            continue                          # the job ended between listing and reading
        except (OSError, ValueError, KeyError) as exc:
            raise LimitError(f"damaged running-job record {path}: {exc}") from exc
        if _process_start_ticks(pid) == start and start is not None:
            total += mem
        else:
            with contextlib.suppress(FileNotFoundError):
                path.unlink()                 # stale: its runner is gone
    return total


# ============================================================================= process tree measurement
def parse_proc_stat(text):
    """Fields of one ``/proc/<pid>/stat`` line that the runner needs (``man 5 proc``).

    The command name sits in parentheses and may itself contain ``)`` and spaces, so the line is split at the
    last ``)``.  Returns ``{"pid", "state", "ppid", "sid", "cpu_seconds", "rss_bytes"}``; ``cpu_seconds`` is
    utime + stime + cutime + cstime (children that were already collected count)."""
    head, _, tail = text.rpartition(")")
    rest = tail.split()
    ticks = sum(int(x) for x in rest[11:15])           # fields 14..17: utime stime cutime cstime
    return {"pid": int(head.split(" ", 1)[0]), "state": rest[0], "ppid": int(rest[1]), "sid": int(rest[3]),
            "cpu_seconds": ticks / _CLOCK_TICKS, "rss_bytes": int(rest[21]) * _PAGE_BYTES}


def _snapshot():
    """Every process of the machine as parsed stat records (processes that vanish while reading are skipped)."""
    records = []
    for name in os.listdir("/proc"):
        if name.isdigit():
            try:
                with open(f"/proc/{name}/stat") as handle:
                    records.append(parse_proc_stat(handle.read()))
            except (OSError, ValueError, IndexError):
                continue                               # the process ended while we looked
    return records


def tree_members(records, root_pid):
    """Records of the job's process tree: every member of the session ``root_pid`` plus every descendant of the
    root by parent links (this also finds a child that left the session while it still has a parent)."""
    by_parent = {}
    for record in records:
        by_parent.setdefault(record["ppid"], []).append(record)
    members = {r["pid"]: r for r in records if r["sid"] == root_pid or r["pid"] == root_pid}
    pending = list(members)
    while pending:
        for child in by_parent.get(pending.pop(), ()):
            if child["pid"] not in members:
                members[child["pid"]] = child
                pending.append(child["pid"])
    return list(members.values())


def tree_usage(root_pid):
    """(cpu_seconds, rss_bytes, live_pids) of the job's process tree now."""
    members = tree_members(_snapshot(), root_pid)
    return (sum(m["cpu_seconds"] for m in members), sum(m["rss_bytes"] for m in members),
            [m["pid"] for m in members if m["state"] not in ("Z", "X")])


def _kill_tree(root_pid, grace_seconds=3.0):
    """SIGKILL the session and every descendant until nothing of the tree is alive (zombies do not count).

    Each round first looks at the whole tree and only then kills, so a child cannot be orphaned (and lost from
    the parent chain) before it has been seen."""
    deadline = time.monotonic() + grace_seconds
    while True:
        _, _, live = tree_usage(root_pid)
        live = [pid for pid in live if pid != os.getpid()]
        for pid in live:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.kill(pid, signal.SIGKILL)
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(root_pid, signal.SIGKILL)
        if not live:
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.02)


# ============================================================================= kernel memory scope (systemd)
_SCOPE_PROBE = {}


def _scope_prefix(mem_bytes):
    return ["systemd-run", "--user", "--scope", "--quiet", "-p", f"MemoryMax={mem_bytes}", "-p", "MemorySwapMax=0",
            "-p", "OOMPolicy=continue", "--"]


def systemd_scope_available(env=None):
    """True if ``systemd-run --user --scope -p MemoryMax=...`` works here (probed once per process)."""
    if "available" not in _SCOPE_PROBE:
        ok = False
        binary = shutil.which("systemd-run")
        true = shutil.which("true")
        if binary and true:
            try:
                probe = subprocess.run(_scope_prefix(2 ** 30) + [true], env=env, stdin=subprocess.DEVNULL,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
                ok = probe.returncode == 0
            except (OSError, subprocess.TimeoutExpired):
                ok = False
        _SCOPE_PROBE["available"] = ok
    return _SCOPE_PROBE["available"]


def _cgroup_dir(pid):
    """Directory of the transient scope the process lives in, or None if it is not in a ``run-*.scope``.

    Right after the start the job is still inside the runner's own cgroup (which is itself a ``run-*.scope`` when
    the runner was started by ``systemd-run``, for example a test inside a limited job); callers compare with
    the runner's own scope and wait until the job has moved into its own."""
    try:
        with open(f"/proc/{pid}/cgroup") as handle:
            for line in handle:
                if line.startswith("0::"):
                    relative = line[3:].strip()
                    if relative.rsplit("/", 1)[-1].startswith("run-") and relative.endswith(".scope"):
                        return Path("/sys/fs/cgroup") / relative.lstrip("/")
    except OSError:
        pass
    return None


def _oom_kills(cgroup):
    """Number of kernel OOM kills inside the cgroup so far (``memory.events``), 0 if it cannot be read."""
    try:
        for line in (cgroup / "memory.events").read_text().splitlines():
            name, _, value = line.partition(" ")
            if name == "oom_kill":
                return int(value)
    except (OSError, ValueError):
        pass
    return 0


# ============================================================================= the runner
def build_environment(env=None, base=None):
    """Environment of a job: ``base`` (default: this process's) without secret-looking names, plus the pinned
    thread settings (``PINNED_ENV``), plus the task's own ``env`` (which wins)."""
    base = os.environ if base is None else base
    merged = {k: v for k, v in base.items() if not SECRET_NAME.search(k)}
    merged.update(PINNED_ENV)
    merged.update(env or {})
    return merged


def _validate_request(argv, cpu_seconds, mem_bytes, cores, wall_seconds, cwd, env, resources):
    """Raise ``LimitError`` for a bad request; returns (share, cores)."""
    share = load_resources(resources)
    if not isinstance(argv, (list, tuple)) or not argv or not all(isinstance(a, str) for a in argv) or not argv[0]:
        raise LimitError(f"argv must be a non-empty list of text, got {argv!r}")
    if not isinstance(cores, (list, tuple, set, frozenset)) or not all(_is_int(c) for c in cores):
        raise LimitError(f"cores must be a list of integers, got {cores!r}")
    cores = list(cores)
    if not cores:
        raise LimitError("at least one core is needed")
    if len(set(cores)) != len(cores):
        raise LimitError(f"cores listed twice: {cores}")
    if len(cores) > MAX_CORES:
        raise LimitError(f"at most {MAX_CORES} cores may be used, asked for {len(cores)}")
    if set(cores) & FORBIDDEN_CORES:
        raise LimitError(f"cores {sorted(FORBIDDEN_CORES)} are never usable, asked for {sorted(set(cores) & FORBIDDEN_CORES)}")
    if not set(cores) <= set(share["cores"]):
        raise LimitError(f"cores {sorted(set(cores) - set(share['cores']))} are outside the machine share "
                         f"{share['cores']} of {share['path']}")
    if any(c < 0 or c >= (os.cpu_count() or 0) for c in cores):
        raise LimitError(f"cores {cores} do not exist on this machine ({os.cpu_count()} cores)")
    if not _is_number(cpu_seconds) or cpu_seconds <= 0:
        raise LimitError(f"cpu_seconds must be positive, got {cpu_seconds!r}")
    if not _is_int(mem_bytes) or mem_bytes <= 0:
        raise LimitError(f"mem_bytes must be a positive integer, got {mem_bytes!r}")
    if mem_bytes > share["max_total_mem_bytes"]:
        raise LimitError(f"mem_bytes {mem_bytes} exceeds the memory cap {share['max_total_mem_bytes']} of the "
                         f"machine share (ceiling {MAX_TOTAL_MEM_BYTES})")
    if wall_seconds is not None and (not _is_number(wall_seconds) or wall_seconds <= 0):
        raise LimitError(f"wall_seconds must be positive or None, got {wall_seconds!r}")
    if cwd is not None and not Path(cwd).is_dir():
        raise LimitError(f"cwd {cwd!r} is not a directory")
    if env is not None and not (isinstance(env, dict) and all(isinstance(k, str) and isinstance(v, str)
                                                              for k, v in env.items())):
        raise LimitError("env must map text to text")
    return share, cores


def _check_program(argv0, cwd, env):
    """Refuse a program that cannot be started, before anything starts (the systemd scope would only report an
    exit code).  Bare names are searched in the job's PATH, names with a slash relative to ``cwd``."""
    if "/" in argv0:
        path = argv0 if os.path.isabs(argv0) else os.path.join(cwd or os.getcwd(), argv0)
    else:
        path = shutil.which(argv0, path=env.get("PATH", os.defpath))
    if not path or not os.path.isfile(path) or not os.access(path, os.X_OK):
        raise LimitError(f"program {argv0!r} was not found or is not executable")


def run_limited(argv, *, cpu_seconds, mem_bytes, cores, wall_seconds=None, cwd=None, env=None, stdout_path=None,
                stderr_path=None, resources=None, kernel_memory_scope=None):
    """Run ``argv`` (never through a shell) under the limits and return what happened.

    ``cpu_seconds``: limit on CPU time summed over the whole process tree.  ``mem_bytes``: limit on resident
    memory summed over the tree (at most the machine share's cap).  ``cores``: 1..``MAX_CORES`` cores inside the
    machine share; the job is bound to them.  ``wall_seconds``: optional limit on elapsed time.  ``env``: the
    task's own environment variables (see ``build_environment``).  ``resources``: path of the machine-share file
    or None for the project's.  ``kernel_memory_scope``: None = use ``systemd-run --user --scope`` with
    ``MemoryMax`` when it works, True = require it (``LimitError`` if unavailable), False = polling only.

    Returns ``{"status", "returncode", "cpu_seconds", "peak_rss_bytes", "wall_seconds", "cores",
    "memory_enforcement"}`` with status one of ``STATUSES`` and ``memory_enforcement`` ``"systemd-scope"`` or
    ``"polling"``.  A bad request raises ``LimitError`` before anything starts.  Nothing of the job survives
    this call, also when the runner itself fails."""
    share, cores = _validate_request(argv, cpu_seconds, mem_bytes, cores, wall_seconds, cwd, env, resources)
    child_env = build_environment(env)
    _check_program(argv[0], cwd, child_env)
    use_scope = False
    if kernel_memory_scope is not False:
        use_scope = systemd_scope_available(child_env)
        if kernel_memory_scope and not use_scope:
            raise LimitError("kernel_memory_scope=True but 'systemd-run --user --scope -p MemoryMax=...' does not work here")
    command = (_scope_prefix(mem_bytes) if use_scope else []) + list(argv)
    nice_step = max(0, share["nice"] - os.nice(0))

    def bind_and_nice():                              # runs in the child between fork and exec
        os.sched_setaffinity(0, cores)
        if nice_step:
            os.nice(nice_step)

    job_file = _register_job(mem_bytes, list(argv), RUNNING_DIR)
    started = time.monotonic()
    proc = None
    try:
        with contextlib.ExitStack() as files:
            out = files.enter_context(open(stdout_path, "wb")) if stdout_path else subprocess.DEVNULL
            err = files.enter_context(open(stderr_path, "wb")) if stderr_path else subprocess.DEVNULL
            proc = subprocess.Popen(command, cwd=cwd, env=child_env, stdin=subprocess.DEVNULL, stdout=out,
                                    stderr=err, start_new_session=True, preexec_fn=bind_and_nice)
            outcome = _supervise(proc.pid, cpu_seconds, mem_bytes, wall_seconds, started, use_scope)
    finally:
        if proc is not None:
            _kill_tree(proc.pid)                       # also reached when the runner is interrupted
            with contextlib.suppress(ChildProcessError):
                os.wait4(proc.pid, 0)
            proc.poll()                                # tell the Popen object the job is gone (no ResourceWarning)
        with contextlib.suppress(FileNotFoundError):
            job_file.unlink()
    return _final_report(outcome, cpu_seconds, mem_bytes, cores, started, use_scope)


def _supervise(pid, cpu_limit, mem_limit, wall_limit, started, use_scope):
    """Poll the job until it ends or breaks a limit; kill the whole tree on a break.  Returns raw facts."""
    status, cpu, peak, rusage, exit_code, cgroup = None, 0.0, 0, None, None, None
    own_cgroup = _cgroup_dir(os.getpid()) if use_scope else None
    while True:
        done, wait_status, rusage_now = os.wait4(pid, os.WNOHANG)
        tree_cpu, tree_rss, _ = tree_usage(pid)
        cpu, peak = max(cpu, tree_cpu), max(peak, tree_rss)
        if done:
            rusage, exit_code = rusage_now, os.waitstatus_to_exitcode(wait_status)
            break
        if use_scope and cgroup is None:
            candidate = _cgroup_dir(pid)
            if candidate != own_cgroup:                 # the job has moved into the scope made for it
                cgroup = candidate
        if cpu >= cpu_limit:
            status = "KILLED_CPU"
        elif tree_rss > mem_limit or (cgroup is not None and _oom_kills(cgroup) > 0):
            status = "KILLED_MEMORY"                  # polled sum, or the kernel already killed a process at MemoryMax
        elif wall_limit is not None and time.monotonic() - started >= wall_limit:
            status = "KILLED_WALL"
        if status:
            _kill_tree(pid)
            _, wait_status, rusage = os.wait4(pid, 0)
            exit_code = os.waitstatus_to_exitcode(wait_status)
            break
        time.sleep(POLL_SECONDS)
    return {"status": status, "cpu": cpu, "peak": peak, "rusage": rusage, "exit_code": exit_code}


def _final_report(outcome, cpu_limit, mem_limit, cores, started, use_scope):
    rusage = outcome["rusage"]
    cpu = max(outcome["cpu"], rusage.ru_utime + rusage.ru_stime)       # kernel accounting of the collected job
    peak = max(outcome["peak"], rusage.ru_maxrss * 1024)               # ru_maxrss is in KiB on Linux
    status, exit_code = outcome["status"], outcome["exit_code"]
    if status is None:
        if use_scope and exit_code == -signal.SIGKILL and peak >= OOM_PEAK_FRACTION * mem_limit:
            status = "KILLED_MEMORY"                  # the kernel killed the last process at MemoryMax
        elif cpu > cpu_limit:
            status = "KILLED_CPU"                     # ended between two polls, but over its budget
        elif peak > mem_limit:
            status = "KILLED_MEMORY"
        else:
            status = "OK" if exit_code == 0 else "FAILED"
    return {"status": status, "returncode": exit_code, "cpu_seconds": cpu, "peak_rss_bytes": peak,
            "wall_seconds": time.monotonic() - started, "cores": list(cores),
            "memory_enforcement": "systemd-scope" if use_scope else "polling"}
