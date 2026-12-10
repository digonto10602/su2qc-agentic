"""Helpers shared by the builder's unit tests (not the locked acceptance tests).

Every test that starts child processes uses ``CHILD_GUARD`` at the top of the child script (the kernel ends the
child after 20 s of CPU or 60 s of life) and ``mark_children`` (everything that still carries the test's
environment marker is killed when the test ends), so a broken runner can never leave busy processes behind.
"""
import json
import os
import shutil
import signal
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PY = "/usr/bin/python3"
MIB = 1 << 20
GIB = 1 << 30
CHILD_GUARD = ("import resource as _r, signal as _s\n"
               "_r.setrlimit(_r.RLIMIT_CPU, (20, 20))\n"
               "_s.alarm(60)\n")
MARKER = "SU2QC_UNIT_CHILD"


def child(code):
    """argv of a python child that carries the guard."""
    return [PY, "-I", "-B", "-c", CHILD_GUARD + code]


def tmpdir(test):
    """A fresh folder under <project>/scratch/unit-tests/, removed when the test ends."""
    path = ROOT / "scratch" / "unit-tests" / f"{type(test).__name__}-{os.getpid()}-{uuid.uuid4().hex[:8]}"
    path.mkdir(parents=True)
    test.addCleanup(shutil.rmtree, str(path), True)
    return path


def mark_children(test):
    """Kill every process that inherited this test's marker when the test ends."""
    marker = "unit-" + uuid.uuid4().hex
    os.environ[MARKER] = marker

    def reap():
        os.environ.pop(MARKER, None)
        needle = f"{MARKER}={marker}".encode()
        for name in os.listdir("/proc"):
            if name.isdigit() and int(name) != os.getpid():
                try:
                    with open(f"/proc/{name}/environ", "rb") as handle:
                        if needle in handle.read().split(b"\0"):
                            os.kill(int(name), signal.SIGKILL)
                except (OSError, ValueError):
                    continue
    test.addCleanup(reap)


def project_share():
    """Cores of config/resources.json (never 18-19) that this process may also run on."""
    from engine import limits
    cores = limits.load_resources()["cores"]
    usable = [c for c in cores if c in os.sched_getaffinity(0)] or cores
    return usable


def write_share(path, cores="0-3", **kw):
    """A machine-share file in the format of config/resources.json."""
    doc = {"cores": cores, "forbidden_cores": [18, 19], "max_total_mem_gib": 3, "min_free_mem_gib": 4, "nice": 10}
    doc.update(kw)
    Path(path).write_text(json.dumps(doc))
    return str(path)
