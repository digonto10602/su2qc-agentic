"""Shared helpers of the milestone-1 acceptance tests (prompts/001-v1-build-plan.md, section "Interface").

Run (standard library only, no physics environment except test_m1_replay.py):

    /usr/bin/python3 -I -B -m unittest discover -s tests/acceptance/m1 -p 'test_m1_*.py' -v

The production modules are imported lazily through api(), so collecting the tests never fails on a missing
module; a missing implementation shows up as NotImplementedError (stubs) or ModuleNotFoundError (no stubs yet)
inside the test that needs it.

Rule 1 of prompts/000-kickoff.md: tests write only inside the project.  Every temporary file goes to
<project>/scratch/m1-tests/<unique>/ and is removed afterwards.
"""
import hashlib
import importlib
import json
import os
import shutil
import signal
import subprocess
import sys
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]                      # <project>/tests/acceptance/m1 -> <project>
FIX = HERE / "fixtures"
REPLAY_FIX = FIX / "replay_33fed93d"        # outputs of the planner's replay of 2026-12-10 (see PROVENANCE.md)
CLONE_SKQD = ROOT / "work" / "su2qc-skqd"
CLONE_ENC = ROOT / "work" / "su2qc-encoding"
PY = "/usr/bin/python3"                     # the conductor's interpreter: standard library only
CONDUCTOR = ROOT / "conductor.py"

VOL_GATE = ["/runtime_s", "/environment"]   # the two volatile keys every gate JSON of su2qc-skqd carries


def api(name):
    """engine.<name>, imported from the project root."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    return importlib.import_module("engine." + name)


def tmpdir(test):
    d = ROOT / "scratch" / "m1-tests" / f"{type(test).__name__}-{os.getpid()}-{uuid.uuid4().hex[:8]}"
    d.mkdir(parents=True)
    test.addCleanup(shutil.rmtree, str(d), True)
    return d


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def load(path):
    with open(path, "rb") as fh:
        return json.loads(fh.read())


def dump(obj, path, **kw):
    with open(path, "w") as fh:
        json.dump(obj, fh, **kw)
    return path


def leaves(doc, path=""):
    """(json pointer, value) for every leaf of a parsed JSON document."""
    if isinstance(doc, dict):
        for k, v in doc.items():
            yield from leaves(v, path + "/" + str(k).replace("~", "~0").replace("/", "~1"))
    elif isinstance(doc, list):
        for i, v in enumerate(doc):
            yield from leaves(v, f"{path}/{i}")
    else:
        yield path, doc


def set_pointer(doc, pointer, value):
    parts = [p.replace("~1", "/").replace("~0", "~") for p in pointer.split("/")[1:]]
    cur = doc
    for p in parts[:-1]:
        cur = cur[int(p)] if isinstance(cur, list) else cur[p]
    last = parts[-1]
    if isinstance(cur, list):
        cur[int(last)] = value
    else:
        cur[last] = value


def run_py(code, *args, timeout=60, env=None):
    """Run a snippet with the conductor's interpreter in isolated mode, project root on sys.path."""
    pre = f"import sys; sys.path.insert(0, {str(ROOT)!r})\n"
    return subprocess.run([PY, "-I", "-B", "-c", pre + code, *map(str, args)], capture_output=True, text=True,
                          timeout=timeout, env=env)


RESOURCES = ROOT / "config" / "resources.json"   # the desktop share of this project (cores, memory cap)


def parse_cores(spec):
    """'7-9,12' -> [7, 8, 9, 12]"""
    out = set()
    for part in str(spec).split(","):
        lo, _, hi = part.strip().partition("-")
        out.update(range(int(lo), int(hi or lo) + 1))
    return sorted(out)


def configured_cores():
    """The cores config/resources.json gives this project, never 18 or 19 (kickoff rule 5)."""
    return sorted(set(parse_cores(load(RESOURCES)["cores"])) - {18, 19})


def allowed_cores(n=2):
    """n cores the tests may run children on: inside the configured set and inside this process's own affinity."""
    ok = sorted(set(configured_cores()) & set(os.sched_getaffinity(0))) or configured_cores()
    if len(ok) < n:
        raise RuntimeError(f"config/resources.json gives {len(ok)} usable core(s); this test needs {n}")
    return ok[:n]


def write_resources(path, cores, max_total_mem_gib=3, min_free_mem_gib=4, forbidden=(18, 19), nice=10):
    """A resources file in the format of config/resources.json, for tests of the limits."""
    return dump({"cores": cores, "forbidden_cores": list(forbidden), "max_total_mem_gib": max_total_mem_gib,
                 "min_free_mem_gib": min_free_mem_gib, "nice": nice}, path)


# Every child process a test starts must die with the test, whatever the runner under test does: a runner that
# fails to kill must fail the test, not leave busy loops behind on a shared machine.  Two independent barriers:
# CHILD_GUARD, put at the top of every child script, makes the child end by itself; mark_children() kills
# whatever still carries the test's environment marker when the test ends.
CHILD_GUARD = ("import resource as _r, signal as _s\n"
               "_r.setrlimit(_r.RLIMIT_CPU, (20, 20))\n"       # at most 20 s of CPU per process, enforced by the kernel
               "_s.alarm(120)\n")                               # and at most 120 s of life
MARKER = "SU2QC_M1_CHILD"


def mark_children(test):
    marker = "m1-" + uuid.uuid4().hex
    os.environ[MARKER] = marker                 # inherited by every process started from now on

    def reap():
        os.environ.pop(MARKER, None)
        needle = f"{MARKER}={marker}".encode()
        for name in os.listdir("/proc"):
            if not name.isdigit() or int(name) == os.getpid():
                continue
            try:
                with open(f"/proc/{name}/environ", "rb") as fh:
                    if needle in fh.read().split(b"\0"):
                        os.kill(int(name), signal.SIGKILL)
            except (OSError, ValueError):
                continue
    test.addCleanup(reap)
    return marker


def clone_head(clone):
    return subprocess.run(["git", "-C", str(clone), "rev-parse", "HEAD"], capture_output=True, text=True,
                          check=True, env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"}).stdout.strip()


# ---------------------------------------------------------------- owner-signature test material
def make_keypair(directory, name="testkey"):
    """A throw-away ed25519 key pair inside the test's temporary folder (never the owner's key)."""
    key = Path(directory) / name
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "m1-test", "-f", str(key)], check=True,
                   capture_output=True)
    return key, Path(str(key) + ".pub")


def write_allowed_signers(path, pubkeys, identity="owner"):
    lines = []
    for pub in pubkeys:
        kind, blob = Path(pub).read_text().split()[:2]
        lines.append(f"{identity} {kind} {blob}\n")
    Path(path).write_text("".join(lines))
    return Path(path)


def sign(key, file_path, namespace="su2qc-agentic"):
    """Detached OpenSSH signature <file>.sig, as the owner would make it:
    ssh-keygen -Y sign -f <private key> -n su2qc-agentic <file>"""
    sig = Path(str(file_path) + ".sig")
    if sig.exists():
        sig.unlink()
    subprocess.run(["ssh-keygen", "-Y", "sign", "-f", str(key), "-n", namespace, str(file_path)], check=True,
                   capture_output=True)
    return sig


def write_approval(directory, kind, subject, sha256, key=None, name=None):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    p = directory / (name or f"{kind}-{uuid.uuid4().hex[:6]}.json")
    dump({"kind": kind, "subject": subject, "sha256": sha256, "note": "m1 acceptance test", "date": "2026-12-10"}, p,
         indent=1, sort_keys=True)
    if key is not None:
        sign(key, p)
    return p
