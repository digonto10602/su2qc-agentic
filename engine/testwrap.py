"""The 2-minute test wrapper (kickoff rule 4; docs/METHODS.md section 3).

Every test id runs in its own process under ``limits.run_limited``: at most ``TEST_CPU_SECONDS`` (120 s) of CPU time
summed over the whole process tree of the test, the cores of the machine share, the memory cap of the share.  The
wrapper reports PASS, FAIL or the way the limit was broken (``KILLED_CPU``, ``KILLED_MEMORY``, ``KILLED_WALL``).

Rules:
* A limit of more than ``TEST_CPU_SECONDS`` is refused (``LimitError``); only the owner can raise the limit, by a
  signed approval handled elsewhere (guards), never through this function.
* Tests run one after the other.  A test that itself starts jobs through the runner is counted by
  ``limits.running_job_bytes`` with the memory limit of the test on top, so two tests in parallel would double-count.
* Before each test the wrapper asks ``limits.admission`` (with the memory limit of the jobs already running) and
  waits up to ``wait_seconds`` for free memory and for an idle core of the share; after that it raises
  ``LimitError`` whose text starts with ``MACHINE BUSY`` (kickoff rule 5: wait, never push in).
* One sample of the core load (0.5 s) serves the tests of the same call that start less than
  ``SAMPLE_MAX_AGE_SECONDS`` after it; the first test of a call always takes a fresh sample, and a sample that did
  not show enough idle cores is never reused (docs/METHODS.md section 3).
* A test that fails with the words ``MACHINE BUSY, NOT A CODE DEFECT`` in its output was refused by the shared
  machine, not by the code: it is run again up to ``busy_retries`` times after ``busy_pause_seconds``.  If it is busy
  every time its status is ``BUSY`` (never PASS).  Any other failure is final at the first attempt.
* A test passes only if the runner says ``OK`` (exit code 0 and no limit broken).  Exit code 0 together with a
  ``KILLED_*`` status is not a pass.
"""
import contextlib
import os
import re
import sys
import tempfile
import time
from pathlib import Path

from . import limits
from .limits import TEST_CPU_SECONDS, LimitError

WAIT_SECONDS = 120                      # how long to wait for memory and an idle core before giving up
WALL_FACTOR, WALL_EXTRA = 3, 60         # wall-clock limit of one test: 3 x CPU limit + 60 s (a test that only waits)
OUTPUT_TAIL_CHARS = 4000
SAMPLE_MAX_AGE_SECONDS = 5.0            # a load sample with enough idle cores serves the tests that start within this
MAX_BUSY_RETRIES = 5                    # upper bound of ``busy_retries``
BUSY_MARKER = "MACHINE BUSY, NOT A CODE DEFECT"

TEST_ID = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*){2}")      # module.Class.method

# Runs one unittest id in an isolated interpreter: the start directory is put on the path (isolated mode ignores
# the working directory), then the standard test runner takes over.
_RUNNER_CODE = ("import sys, unittest\n"
                "sys.path.insert(0, sys.argv[1])\n"
                "unittest.main(module=None, argv=['unittest', sys.argv[2]], verbosity=1)\n")


def _pause(seconds):
    """The wait between two admission questions (a function of its own so that tests can replace it)."""
    time.sleep(seconds)


def _wait_for_start(mem_bytes, cores, resources, wait_seconds, n_cores=1, sample=None):
    """Wait until memory admission allows ``mem_bytes`` and ``n_cores`` cores of the share are idle (all of them at
    the same time); returns the cores to use.

    ``sample`` is the load-sample cache of one ``run_tests`` call, a dict ``{"fractions", "taken"}`` or ``None``
    (never reuse).  A cached sample is used if it is younger than ``SAMPLE_MAX_AGE_SECONDS`` and shows enough idle
    cores; a sample that does not is thrown away at once, so a busy picture is never reused.  Memory admission is
    asked every time."""
    deadline = time.monotonic() + wait_seconds
    reason = ""
    while True:
        verdict = limits.admission(mem_bytes, running_bytes=limits.running_job_bytes(), resources=resources)
        if verdict["admit"]:
            if cores is not None:
                return list(cores)
            idle = []
            if sample is not None and sample.get("fractions") is not None \
                    and time.monotonic() - sample["taken"] < SAMPLE_MAX_AGE_SECONDS:
                idle = limits.pick_idle_cores(sample["fractions"], n=n_cores, resources=resources)
            if len(idle) != n_cores:
                fractions = limits.core_busy_fractions(0.5)
                taken = time.monotonic()
                idle = limits.pick_idle_cores(fractions, n=n_cores, resources=resources)
                if sample is not None:
                    sample["fractions"], sample["taken"] = (fractions, taken) if len(idle) == n_cores else (None, 0.0)
            if len(idle) == n_cores:
                return idle
            reason = f"fewer than {n_cores} core(s) of the machine share are idle"
        else:
            reason = verdict["reason"]
        if time.monotonic() >= deadline:
            raise LimitError(f"MACHINE BUSY, NOT A CODE DEFECT: {reason} (waited {wait_seconds} s)")
        _pause(1.0)


def _tail(path):
    try:
        text = Path(path).read_text(errors="replace")
    except OSError:
        return ""
    return text[-OUTPUT_TAIL_CHARS:]


def run_tests(test_ids, *, start_dir, cpu_seconds=TEST_CPU_SECONDS, mem_bytes=2 ** 30, cores=None, resources=None,
              wait_seconds=WAIT_SECONDS, n_cores=1, busy_retries=2, busy_pause_seconds=5.0):
    """Run each test id (``module.Class.method``, the module found in ``start_dir``) in its own limited process.

    ``cores=None`` takes ``n_cores`` (default 1) idle cores of the machine share for every test (waiting up to
    ``wait_seconds`` until that many are idle together).  ``n_cores`` must be between 1 and ``MAX_CORES`` and at
    most the number of usable cores of the share, else ``LimitError``; it cannot be combined with an explicit
    ``cores`` list.  A test that needs several cores (for example a test of a process tree) is granted them here.
    Returns ``{"ok", "cpu_limit_seconds", "tests": [{"id", "status", "cpu_seconds", "peak_rss_bytes",
    "wall_seconds", "returncode", "cores", ...}]}`` with status ``PASS``, ``FAIL`` or ``KILLED_CPU`` /
    ``KILLED_MEMORY`` / ``KILLED_WALL``.  Failing tests carry ``output_tail`` (the end of the test's output) and a
    passing test that was skipped carries ``skipped: True``.  A bad request raises ``LimitError`` before any test
    starts.

    Machine busy: a test whose failing output contains ``BUSY_MARKER`` is run again, at most ``busy_retries`` more
    times (an integer from 0 to ``MAX_BUSY_RETRIES``), after ``busy_pause_seconds`` each; every entry carries
    ``attempts`` and ``busy_attempts``, and a test that is busy in every attempt has the status ``BUSY`` (not PASS,
    and ``ok`` is false).  A test that was busy and later ran has ``busy_output_tail`` (the output of the first
    refused attempt).  Any other failure is final at once."""
    if not isinstance(test_ids, (list, tuple)) or not test_ids:
        raise LimitError(f"test_ids must be a non-empty list, got {test_ids!r}")
    for test_id in test_ids:
        if not isinstance(test_id, str) or not TEST_ID.fullmatch(test_id):
            raise LimitError(f"test id {test_id!r} is not of the form module.Class.method")
    if isinstance(cpu_seconds, bool) or not isinstance(cpu_seconds, (int, float)) or not 0 < cpu_seconds <= TEST_CPU_SECONDS:
        raise LimitError(f"cpu_seconds must be in (0, {TEST_CPU_SECONDS}]: the 2-minute rule cannot be raised here, "
                         f"got {cpu_seconds!r}")
    start_dir = Path(start_dir)
    if not start_dir.is_dir():
        raise LimitError(f"start_dir {str(start_dir)!r} is not a directory")
    share = limits.load_resources(resources)
    if not isinstance(n_cores, int) or isinstance(n_cores, bool) or not 1 <= n_cores <= limits.MAX_CORES:
        raise LimitError(f"n_cores must be an integer between 1 and {limits.MAX_CORES}, got {n_cores!r}")
    if n_cores > len(share["cores"]):
        raise LimitError(f"n_cores={n_cores} but {share['path']} gives only {len(share['cores'])} usable core(s)")
    if cores is not None and n_cores != 1:
        raise LimitError("give either an explicit cores list or n_cores, not both")
    if not isinstance(busy_retries, int) or isinstance(busy_retries, bool) or not 0 <= busy_retries <= MAX_BUSY_RETRIES:
        raise LimitError(f"busy_retries must be an integer between 0 and {MAX_BUSY_RETRIES}, got {busy_retries!r}")
    if isinstance(busy_pause_seconds, bool) or not isinstance(busy_pause_seconds, (int, float)) \
            or not 0 <= busy_pause_seconds <= 600:
        raise LimitError(f"busy_pause_seconds must be a number from 0 to 600, got {busy_pause_seconds!r}")
    if not isinstance(mem_bytes, int) or isinstance(mem_bytes, bool) or not 0 < mem_bytes <= share["max_total_mem_bytes"]:
        raise LimitError(f"mem_bytes must be in (0, {share['max_total_mem_bytes']}] by the machine share, got {mem_bytes!r}")

    scratch_root = limits.PROJECT_ROOT / "scratch" / "testwrap"
    scratch_root.mkdir(parents=True, exist_ok=True)
    results = []
    sample = {"fractions": None, "taken": 0.0}                  # one cache per call: the first test always samples
    with tempfile.TemporaryDirectory(dir=scratch_root) as scratch:
        for index, test_id in enumerate(test_ids):
            attempts = busy_attempts = 0
            first_busy_tail = None
            while True:
                granted = _wait_for_start(mem_bytes, cores, resources, wait_seconds, n_cores, sample)
                out_path = os.path.join(scratch, f"{index}.{attempts}.out")
                err_path = os.path.join(scratch, f"{index}.{attempts}.err")
                attempts += 1
                report = limits.run_limited(
                    [sys.executable, "-I", "-B", "-c", _RUNNER_CODE, str(start_dir.resolve()), test_id],
                    cpu_seconds=cpu_seconds, mem_bytes=mem_bytes, cores=granted,
                    wall_seconds=WALL_FACTOR * cpu_seconds + WALL_EXTRA, cwd=str(limits.PROJECT_ROOT),
                    stdout_path=out_path, stderr_path=err_path, resources=resources)
                if report["status"] == "OK":
                    status = "PASS"          # exit code 0 and no limit broken; anything else is not a pass
                elif report["status"] == "FAILED":
                    status = "FAIL"
                else:
                    status = report["status"]
                output = _tail(err_path)
                full_tail = (_tail(out_path) + output)[-OUTPUT_TAIL_CHARS:]
                if status == "FAIL" and BUSY_MARKER in full_tail:
                    busy_attempts += 1
                    if first_busy_tail is None:
                        first_busy_tail = full_tail
                    if busy_attempts <= busy_retries:
                        sample["fractions"], sample["taken"] = None, 0.0     # the machine just said it is busy
                        if busy_pause_seconds > 0:
                            _pause(busy_pause_seconds)
                        continue
                    status = "BUSY"
                break
            entry = {"id": test_id, "status": status, "cpu_seconds": report["cpu_seconds"],
                     "peak_rss_bytes": report["peak_rss_bytes"], "wall_seconds": report["wall_seconds"],
                     "returncode": report["returncode"], "cores": report["cores"],
                     "attempts": attempts, "busy_attempts": busy_attempts}
            if status == "PASS" and re.search(r"skipped=\d+", output):
                entry["skipped"] = True
            if status != "PASS":
                entry["output_tail"] = full_tail
            if busy_attempts and status != "BUSY":
                entry["busy_output_tail"] = first_busy_tail
            results.append(entry)
    with contextlib.suppress(OSError):
        os.rmdir(scratch_root)                                  # only if empty; another run may be using it
    return {"ok": all(t["status"] == "PASS" for t in results), "cpu_limit_seconds": cpu_seconds, "tests": results}
