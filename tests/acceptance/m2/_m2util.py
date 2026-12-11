"""Shared helpers of the milestone-2 acceptance tests (prompts/002-m2-plan.md, section "Interface").

Run one file (standard library only; test_m2_localcheck.py, test_m2_stage67.py and one test of
test_m2_replay_fixes.py also start jobs in the read-only physics environment `coding`):

    nice -n 10 taskset -c <cores of config/resources.json> /usr/bin/python3 -I -B -m unittest discover \
        -s tests/acceptance/m2 -p 'test_m2_*.py' -v

or, as the tester does, every id through the 2-minute wrapper:

    /usr/bin/python3 -I -B conductor.py test2m --start-dir tests/acceptance/m2 <module.Class.method> ...

The production modules are imported lazily through api(), so collecting the tests never fails on a missing
module; a missing implementation shows up as NotImplementedError (stubs) or ModuleNotFoundError (no stubs yet)
inside the test that needs it.

Rule 1 of prompts/000-kickoff.md: tests write only inside the project.  Every temporary file goes to
<project>/scratch/m2-tests/<unique>/ and is removed afterwards.  The clones under work/ are never written.

Expected values are read from files of the clones by the tests (never typed); the helper functions below are the
tests' own, independent reading of those files.
"""
import glob
import gzip
import hashlib
import importlib
import json
import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]                      # <project>/tests/acceptance/m2 -> <project>
FIX = HERE / "fixtures"
CLONE_SKQD = ROOT / "work" / "su2qc-skqd"
CLONE_ENC = ROOT / "work" / "su2qc-encoding"
PY = "/usr/bin/python3"                     # the conductor's interpreter: standard library only
CONDUCTOR = ROOT / "conductor.py"
RESOURCES = ROOT / "config" / "resources.json"

LADDER_STUDY = CLONE_SKQD / "ladder_2x5_2x6_v1"           # untracked study folder copied into the clone
C2X4 = CLONE_SKQD / "2x4_compression_using_ai_v1"
COUNTS_DIR = CLONE_SKQD / "five_encodings_skqd_v1" / "results" / "counts"
VERIFY_DIR = CLONE_SKQD / "five_encodings_skqd_v1" / "results" / "verify"
REPORT004 = C2X4 / "data" / "report004_tables.json"
GATE_TABLES = {0.5: CLONE_ENC / "results" / "crosscheck" / "gate-table.json",
               1.0: CLONE_ENC / "results" / "j1" / "crosscheck" / "gate-table.json"}
BUSY = "MACHINE BUSY, NOT A CODE DEFECT"


def api(name):
    """engine.<name>, imported from the project root (name may be dotted: "stages.encoding")."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    return importlib.import_module("engine." + name)


def tmpdir(test):
    d = ROOT / "scratch" / "m2-tests" / f"{type(test).__name__}-{os.getpid()}-{uuid.uuid4().hex[:8]}"
    d.mkdir(parents=True)
    test.addCleanup(shutil.rmtree, str(d), True)
    return d


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def load(path):
    with open(path, "rb") as fh:
        return json.loads(fh.read())


def load_gz(path):
    with gzip.open(path, "rt") as fh:
        return json.load(fh)


def dump(obj, path, **kw):
    with open(path, "w") as fh:
        json.dump(obj, fh, **kw)
    return path


def rel(path):
    """Path relative to the project root, as the conductor writes evidence paths."""
    return os.path.relpath(str(path), str(ROOT))


def git(repo, *args, check=True):
    """Read-only git on a repository (never takes its index lock)."""
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=check,
                          env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"}).stdout


def clone_head(clone):
    return git(clone, "rev-parse", "HEAD").strip()


def clone_status(clone=CLONE_SKQD):
    """What git says about tracked files of the clone; must be the same before and after every test."""
    return git(clone, "status", "--porcelain", "--untracked-files=no")


def is_tracked(clone, relative_path):
    """True if the file is part of the clone's commit (the three copied study folders are not)."""
    p = subprocess.run(["git", "-C", str(clone), "ls-files", "--error-unmatch", "--", str(relative_path)],
                       capture_output=True, text=True, env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"})
    return p.returncode == 0


def parse_cores(spec):
    out = set()
    for part in str(spec).split(","):
        lo, _, hi = part.strip().partition("-")
        out.update(range(int(lo), int(hi or lo) + 1))
    return sorted(out)


def configured_cores():
    """The cores config/resources.json gives this project, never 18 or 19 (kickoff rule 5)."""
    return sorted(set(parse_cores(load(RESOURCES)["cores"])) - {18, 19})


def write_resources(path, cores, max_total_mem_gib=3, min_free_mem_gib=4, forbidden=(18, 19), nice=10):
    """A resources file in the format of config/resources.json, for tests of the machine share."""
    return dump({"cores": cores, "forbidden_cores": list(forbidden), "max_total_mem_gib": max_total_mem_gib,
                 "min_free_mem_gib": min_free_mem_gib, "nice": nice}, path)


def write_meminfo(path, available_bytes):
    """A file in the format of /proc/meminfo with the given MemAvailable."""
    kb = int(available_bytes) // 1024
    Path(path).write_text(f"MemTotal:       32768000 kB\nMemFree:        {kb} kB\nMemAvailable:   {kb} kB\n")
    return str(path)


def not_busy(test, result):
    """Kickoff rule 5: a job refused because the shared machine is busy is the correct behaviour; the test simply
    cannot be decided now.  `result` is a replay / check / pipeline-task result with status and refused_by."""
    if isinstance(result, dict) and result.get("status") == "REFUSED" and result.get("refused_by") in ("memory", "cores"):
        test.fail(f"{BUSY} - wait and run this test again: {result.get('reason')}")
    return result


# ------------------------------------------------------------------ the tests' own reading of the stored files
def family_files():
    """Every frozen compressed-circuit family file of the clone (gzipped JSON with a 'circuits' list)."""
    pats = [CLONE_SKQD / "*_compression_using_ai_v1" / "data" / "families" / "*.json.gz",
            LADDER_STUDY / "families" / "*.json.gz"]
    return sorted(f for pat in pats for f in glob.glob(str(pat)))


def gates_sha256(gates):
    """The content hash of one circuit, as work/su2qc-skqd/2x4_compression_using_ai_v1/src/c2x4/families.py
    (gates_sha256) defines it: SHA-256 of the JSON text of the gate list with separators ',' and ':'."""
    return hashlib.sha256(json.dumps(gates, separators=(",", ":"), sort_keys=False).encode()).hexdigest()


def n_two_qubit(gates):
    """Two-qubit gates of an IR gate list [(name, qubits, parameter), ...]: the gates acting on two qubits."""
    return sum(1 for g in gates if len(g[1]) == 2)


def family_facts(path):
    """What the test itself reads from one family file."""
    doc = load_gz(path)
    circuits = doc["circuits"]
    counts = [n_two_qubit(c["gates"]) for c in circuits]
    return {"name": doc["name"], "lattice": doc["lattice"], "class": doc["class"], "n_circuits": len(circuits),
            "n_2q_min": min(counts), "n_2q_max": max(counts), "header": {k: v for k, v in doc.items() if k != "circuits"},
            "hashes_ok": all(gates_sha256(c["gates"]) == c["metadata"]["content_sha256"] for c in circuits),
            "counts_ok": all(n == c["metadata"]["n_2q"] for n, c in zip(counts, circuits))}


def count_rows(Lx, counts_dir=COUNTS_DIR):
    """One row per (encoding, variant, step) of the five-encodings count files at ladder length Lx.
    n_2q = two-qubit gates of the whole step after compilation to CZ with all-to-all connectivity, median over the
    recorded transpiler seeds ('cz' / 'median'); qubits = wires of the step, ancillas included."""
    rows = []
    for f in sorted(glob.glob(str(Path(counts_dir) / f"*_2x{Lx}.json"))):
        doc = load(f)
        for i, step in enumerate(doc["steps"]):
            rows.append({"encoding": doc["encoding"], "variant": doc["variant"], "step": step["label"],
                         "n_2q": step["cz"]["median"], "cx": step["logical_whole_step"]["cx"], "qubits": step["wires"],
                         "file": f, "pointer": f"/steps/{i}/cz/median"})
    return rows


def best_per_encoding(rows):
    """{encoding: its row with the fewest two-qubit gates; ties by fewer qubits, then variant and step name}."""
    best = {}
    for r in sorted(rows, key=lambda r: (r["n_2q"], r["qubits"], r["variant"], r["step"])):
        best.setdefault(r["encoding"], r)
    return best


def ranking(rows):
    """Encodings, best first: fewest two-qubit gates, ties by fewer qubits, then by name."""
    best = best_per_encoding(rows)
    return [e for e, _ in sorted(best.items(), key=lambda kv: (kv[1]["n_2q"], kv[1]["qubits"], kv[0]))]


def measured_ladder_sizes(counts_dir=COUNTS_DIR):
    import re
    return sorted({int(m.group(1)) for f in glob.glob(str(Path(counts_dir) / "*_2x*.json"))
                   for m in [re.search(r"_2x(\d+)\.json$", f)] if m})


def ks_rows(jmax):
    """Rows of a plaquette gate table that are final and encode the Kogut-Susskind theory (the test's own rule:
    the 'model' text of the row starts with 'Kogut-Susskind')."""
    return [r for r in load(GATE_TABLES[jmax])["rows"]
            if r.get("status") == "final" and r["model"].startswith("Kogut-Susskind")]


def term_identity(Lx):
    """The stored term-identity result of the ladder study (full enumeration of all code words)."""
    return load(LADDER_STUDY / "results" / "m2" / f"term_identity_2x{Lx}.json")


def class_a_cost():
    """{'2x4': {term: two-qubit gates}, '2x3': {...}} of the class A term circuits, as the source script
    ladder_2x5_2x6_v1/scripts/m2_term_identity.py reads them (A_it6 for 2x4, A for 2x3)."""
    doc = load(REPORT004)
    return {"2x4": {k: v["A_it6"] for k, v in doc["per_term_2x4"].items()},
            "2x3": {k: v["A"] for k, v in doc["per_term_2x3"].items()}}


def ladder_request(Lx, g2=None, static_sites=(), **more):
    """A ladder request, by default at the coupling of the stored circuits (read from a family header)."""
    return {"lattice": "ladder", "Lx": Lx, "jmax": 0.5, "g2": stored_g2() if g2 is None else g2,
            "static_sites": list(static_sites), **more}


_G2 = {}


def stored_g2():
    """The coupling g^2 of the stored compressed circuits, read from the header of a 2x2 family."""
    if "v" not in _G2:
        _G2["v"] = next(h["g2"] for h in (load_gz(f) for f in family_files()[:4]) if h.get("lattice") == "2x2" and "g2" in h)
    return _G2["v"]


# ------------------------------------------------------------------ a tiny made-up project with its own clone
TINY_ENVS = {"system": {"python": PY, "read_only": True}}

TINY_GATE = '''import json, os, sys, time
value = int(sys.argv[1])
os.makedirs("validation", exist_ok=True)
json.dump({"gate": "T", "status": "PASS", "criteria": [{"name": "x", "passed": True, "value": value}],
           "data": {"value": value, "x": 0.5}, "meta": {"host": "h", "ok": True},
           "runtime_s": time.time(), "environment": {"python": sys.version.split()[0]}},
          open(sys.argv[2], "w"), indent=1)
'''
TINY_NOOP = "import sys\nsys.exit(0)\n"


def tiny_reference(value):
    return {"gate": "T", "status": "PASS", "criteria": [{"name": "x", "passed": True, "value": value}],
            "data": {"value": value, "x": 0.5}, "meta": {"host": "h", "ok": True},
            "runtime_s": 1.0, "environment": {"python": "0"}}


def make_tiny_project(test):
    """<tmp>/proj with work/tinyrepo, a git repository holding two small gate scripts (standard library only) and
    committed reference files.  Returns (project root, clone).  Nothing here touches the real clones."""
    proj = tmpdir(test) / "proj"
    clone = proj / "work" / "tinyrepo"
    (clone / "validation").mkdir(parents=True)
    (clone / "gate.py").write_text(TINY_GATE)
    (clone / "noop.py").write_text(TINY_NOOP)
    for name, value in (("A", 1), ("B", 1), ("C", 1), ("D", 1)):
        dump(tiny_reference(value), clone / "validation" / f"{name}.json", indent=1)
    (proj / "owner" / "approvals").mkdir(parents=True)
    (proj / "owner" / "allowed_signers").write_text("")
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
    for args in (["init", "-q"], ["add", "-A"],
                 ["-c", "user.name=m2-test", "-c", "user.email=m2-test@example.invalid", "commit", "-q", "-m", "tiny"]):
        subprocess.run(["git", "-C", str(clone), *args], check=True, capture_output=True, env=env)
    return proj, clone


def tiny_task(name, script="gate.py", args=("1",), output="validation/A.json", inputs=None, volatile=None):
    return {"name": f"tiny.{name}", "stage": 7, "repo": "tinyrepo",
            "command": ["{python}", script, *args, *([output] if script == "gate.py" else [])],
            "environment": "system", "inputs": list(inputs or [script]),
            "outputs": [{"path": output, "compare": "json", "reference": output,
                         "volatile": list(volatile if volatile is not None else ["/runtime_s", "/environment"])}],
            "seeds": [], "cost": {"kind": "none", "cpu_seconds": 20, "mem_bytes": 1 << 28, "cores": 1},
            "check": {"type": "equal-to-reference"}}


def tiny_replay(test, proj, task, **kw):
    out = api("replay").replay(task, project_root=str(proj), environments=TINY_ENVS, runs_dir=str(proj / "runs"),
                               ledger_path=str(proj / "ledger.jsonl"), approvals_dir=str(proj / "owner" / "approvals"),
                               allowed_signers=str(proj / "owner" / "allowed_signers"), **kw)
    return not_busy(test, out)


def last_record(ledger_path):
    led = api("ledger").Ledger(str(ledger_path))
    led.verify()
    return led.entries()[-1]["record"]
