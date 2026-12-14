"""Stages 2 and 3: the compressed-circuit families (docs/METHODS.md section 11; plan 002 step 2.4).

A **family** is a gzipped JSON file ``{name, lattice, class, ..., circuits: [{gates, metadata}]}``; a gate is
``[name, [qubits], parameter]``.  As the source study defines it (``2x4_compression_using_ai_v1/src/c2x4/families.py``,
``gates_sha256``) the content hash of a circuit is the SHA-256 of the JSON text of its gate list with separators ``,``
and ``:`` (keys and order as stored), and the two-qubit count is the number of gates that act on two qubits.  The
conductor recomputes both for every circuit with the standard library and compares them with the circuit's metadata:
nothing is taken from a header on trust, and no Qiskit is needed (the conversion to Qiskit circuits is step 3.1).

* ``list_families`` (stage 2): every family file of the clone with its SHA-256, its verified counts and whether the
  file is part of the clone's commit; the two rule documents of the compression study; the archives of the plaquette
  compression search (the clone of the encoding study).
* ``verify_family``: recompute and compare, return the ids of the circuits that disagree.
* ``fetch`` (stage 3): choose the family of a request by the rule of METHODS 11 (families of the request's lattice
  and class that cover the full range of Krylov steps: no ``kmin`` in the header, name not ending in ``_operator``;
  fewest two-qubit gates of the largest circuit, then the name), copy it into the run folder and verify it there.
  The coverage table decides whether a family exists at the request's size and coupling.

No function writes into a clone.  Standard library only.
"""
import glob
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import zlib

from .. import coverage
from . import encoding as _encoding_stage

SKQD = "su2qc-skqd"
ENCODING = "su2qc-encoding"
FAMILY_PATTERNS = (os.path.join("*_compression_using_ai_v1", "data", "families", "*.json.gz"),
                   os.path.join("ladder_2x5_2x6_v1", "families", "*.json.gz"))
RULE_DOCUMENTS = (os.path.join("2x4_compression_using_ai_v1", "MANUAL_lgt_circuit_compression.md"),
                  os.path.join("2x4_compression_using_ai_v1", "notes", "009-family-api.md"))
ARCHIVE_PATTERN = os.path.join("compress", "archive", "*", "entries", "*.json")
OPTIONAL_HEADER_KEYS = ("g2", "m", "n_qubits", "kmin", "addon_of")
GIT_TIMEOUT_SECONDS = 120
CONSTRUCTED_ENCODING = "not stated (a constructed ladder has no circuit file; its terms come from stored families)"


class FamilyError(Exception):
    """A family cannot be listed, verified or fetched."""


# ------------------------------------------------------------------------------------------------- helpers
def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def gates_sha256(gates):
    """Content hash of one circuit, as ``c2x4.families.gates_sha256`` defines it."""
    return hashlib.sha256(json.dumps(gates, separators=(",", ":"), sort_keys=False).encode()).hexdigest()


def n_two_qubit(gates):
    """Number of gates of an IR gate list that act on two qubits.  A gate on three or more qubits would be counted as
    zero two-qubit gates, so it is an error (audit 003 N7): nothing is decomposed silently."""
    for gate in gates:
        if len(gate[1]) > 2:
            raise FamilyError(f"a gate on {len(gate[1])} qubits ({gate[0]!r}): the two-qubit count is defined for "
                              f"gates on at most two qubits")
    return sum(1 for gate in gates if len(gate[1]) == 2)


def header_encoding(document, project_root):
    """The encoding a family says its circuits are in, read from its header by the rule ``families.encoding_header`` of
    ``coverage_rules.json`` (``pointer`` into the header, ``regex`` with the group ``encoding``, ``unstated`` = the
    text for a header that names none).  ``FamilyError`` if no rules file has that rule."""
    rule = None
    for _, rules in _encoding_stage._rules(project_root):
        rule = rules.get("families", {}).get("encoding_header", rule)
    if rule is None:
        raise FamilyError("no coverage rules file has the rule families.encoding_header: the encoding of a family "
                          "cannot be read from its header")
    node = document
    for part in rule["pointer"].lstrip("/").split("/"):
        node = node.get(part) if isinstance(node, dict) else None
    match = re.search(rule["regex"], node) if isinstance(node, str) else None
    return match.group("encoding") if match else rule["unstated"]


def _load(path):
    try:
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            document = json.load(handle)
    except (OSError, EOFError, zlib.error, ValueError) as exc:      # BadGzipFile is an OSError, JSONDecodeError a ValueError
        raise FamilyError(f"{path}: cannot be read as a gzipped JSON family ({type(exc).__name__}: {exc})") from exc
    if not isinstance(document, dict) or not isinstance(document.get("circuits"), list) or not document["circuits"]:
        raise FamilyError(f"{path}: not a family (an object with a non-empty 'circuits' list is expected)")
    return document


def _check(document, path):
    """``(bad circuit ids in file order, recomputed two-qubit counts)`` of a loaded family."""
    bad, counts = [], []
    for index, circuit in enumerate(document["circuits"]):
        try:
            gates, metadata = circuit["gates"], circuit["metadata"]
            count = n_two_qubit(gates)
            ident = metadata.get("circuit_id", f"#{index}")
            agrees = gates_sha256(gates) == metadata.get("content_sha256") and count == metadata.get("n_2q")
        except (KeyError, TypeError, AttributeError, IndexError) as exc:
            raise FamilyError(f"{path}: circuit {index} is malformed ({type(exc).__name__}: {exc})") from exc
        counts.append(count)
        if not agrees:
            bad.append(ident)
    return bad, counts


def verify_family(path):
    """Recompute the content hash and the two-qubit count of every circuit of the family file ``path``.

    ``{"ok", "bad", "n_circuits", "n_2q": {"min", "max"}, "sha256"}``; ``bad`` = circuit ids (file order) whose
    recomputed hash or count differs from the circuit's metadata.  An unreadable or malformed file raises
    ``FamilyError``."""
    document = _load(path)
    bad, counts = _check(document, path)
    return {"ok": not bad, "bad": bad, "n_circuits": len(counts), "n_2q": {"min": min(counts), "max": max(counts)},
            "sha256": _sha256_file(path)}


def _clone(project_root, repo, clones):
    return os.path.abspath((clones or {}).get(repo) or os.path.join(str(project_root), "work", repo))


def _git(folder, *args):
    env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}
    try:
        result = subprocess.run(["git", "-C", folder, *args], env=env, capture_output=True, text=True,
                                stdin=subprocess.DEVNULL, timeout=GIT_TIMEOUT_SECONDS)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise FamilyError(f"git {args[0]} on {folder} could not run: {type(exc).__name__}: {exc}") from exc
    if result.returncode != 0:
        raise FamilyError(f"git {args[0]} on {folder} failed: {result.stderr.strip()}")
    return result.stdout


def _family_files(clone):
    return sorted(path for pattern in FAMILY_PATTERNS for path in glob.glob(os.path.join(clone, pattern)))


def _rel(path, project_root):
    return os.path.relpath(path, str(project_root))


# ------------------------------------------------------------------------------------------------- stage 2
def list_families(project_root, clones=None):
    """Every family file with its verified counts, the rule documents, the plaquette archives and the sources.

    ``{"families", "rules", "archives", "sources"}``.  A family entry: ``path`` (relative to the project), ``sha256``
    (of the file), ``name``, ``lattice``, ``class``, ``n_circuits``, ``n_2q {min, max}`` (recomputed from the gate
    lists), ``content_verified`` (every circuit's hash and count agree with its metadata), ``tracked`` (the file is
    part of the clone's commit; the three study folders copied into the clone are not) and, where the header has
    them, ``g2``, ``m``, ``n_qubits``, ``kmin``, ``addon_of``.  Deterministic: sorted by path."""
    project_root = os.path.abspath(str(project_root))
    skqd, encoding = _clone(project_root, SKQD, clones), _clone(project_root, ENCODING, clones)
    files = _family_files(skqd)
    tracked = set(_git(skqd, "ls-files", "-z").split("\0")) if files else set()
    families = []
    for path in files:
        document = _load(path)
        bad, counts = _check(document, path)
        entry = {"path": _rel(path, project_root), "sha256": _sha256_file(path), "name": document.get("name"),
                 "lattice": document.get("lattice"), "class": document.get("class"),
                 "n_circuits": len(counts), "n_2q": {"min": min(counts), "max": max(counts)},
                 "content_verified": not bad, "tracked": os.path.relpath(path, skqd) in tracked}
        for key in OPTIONAL_HEADER_KEYS:
            if key in document:
                entry[key] = document[key]
        families.append(entry)
    rules = []
    for document_path in RULE_DOCUMENTS:
        path = os.path.join(skqd, document_path)
        if not os.path.isfile(path):
            raise FamilyError(f"rule document {_rel(path, project_root)} does not exist")
        rules.append({"path": _rel(path, project_root), "sha256": _sha256_file(path)})
    folders = {}
    for path in sorted(glob.glob(os.path.join(encoding, ARCHIVE_PATTERN))):
        folders.setdefault(os.path.basename(os.path.dirname(os.path.dirname(path))), []).append(
            {"path": _rel(path, project_root), "sha256": _sha256_file(path)})
    archives = [{"folder": folder, "n_entries": len(entries), "entries": entries}
                for folder, entries in sorted(folders.items())]
    sources = {repo: {"path": _rel(folder, project_root), "commit": _git(folder, "rev-parse", "HEAD").strip()}
               for repo, folder in ((SKQD, skqd), (ENCODING, encoding))}
    return {"families": families, "rules": rules, "archives": archives, "sources": sources}


# ------------------------------------------------------------------------------------------------- stage 3
def _candidates(skqd, lattice, family_class):
    """Verified facts of the families of ``lattice`` and ``family_class`` that cover the full range of k.

    Only files whose name contains ``<lattice>_class<class>`` are opened (the header of each is checked as well), so
    a request costs the verification of two or three files, not of all twenty."""
    needle = f"{lattice}_class{family_class}"
    found = []
    for path in _family_files(skqd):
        if needle not in os.path.basename(path):
            continue
        document = _load(path)
        if (document.get("lattice"), document.get("class")) != (lattice, family_class):
            continue
        if "kmin" in document or str(document.get("name", "")).endswith("_operator"):
            continue
        bad, counts = _check(document, path)
        found.append({"path": path, "name": document.get("name"), "n_2q_max": max(counts), "bad": bad})
    return found


def _recorded_sha256(stage, relative_path):
    """The SHA-256 the coverage table records for the file at ``relative_path`` (stage evidence), or ``None``."""
    for item in stage.get("evidence") or ():
        if item.get("path") == relative_path and isinstance(item.get("sha256"), str):
            return item["sha256"]
    return None


def fetch(request, *, project_root, run_dir, family_class="A", clones=None, table=None):
    """Copy the verified family of the request into ``run_dir``.

    Returns ``{"family", "source_path", "sha256", "path", "verified", "n_circuits", "n_2q", "circuits":
    [{circuit_id, n_2q, content_sha256}]}``.  ``FamilyError`` if the coverage table does not say that stage 3 is
    ``stored`` for this request (size and coupling), if the lattice is not a ladder, if the class is not ``A`` or
    ``B``, if verification fails, or if the file's SHA-256 differs from the one the coverage table records for it
    (or the table records none); nothing is left in ``run_dir`` then.  ``table``: a coverage table already
    generated for this project (default: generated here)."""
    project_root = os.path.abspath(str(project_root))
    if family_class not in ("A", "B"):
        raise FamilyError(f"family class must be 'A' or 'B', got {family_class!r}")
    if request.get("lattice") != "ladder":
        raise FamilyError(f"no compressed-circuit family for a {request.get('lattice')!r} request (ladders only)")
    if table is None:
        table = coverage.generate(project_root, clones=clones)
    answer = coverage.lookup(table, request)
    stage = answer["stages"].get("3") if answer["covered"] else None
    if stage is None or stage["state"] != "stored":
        why = answer["stopped_because"] if stage is None else stage["why"]
        raise FamilyError(f"no stored circuits for this request (stage 3 is "
                          f"{'not covered' if stage is None else stage['state']}): {why}")
    lattice = f"2x{request['Lx']}"
    skqd = _clone(project_root, SKQD, clones)
    candidates = sorted(_candidates(skqd, lattice, family_class), key=lambda c: (c["n_2q_max"], c["name"]))
    if not candidates:
        raise FamilyError(f"no family file for lattice {lattice}, class {family_class}")
    chosen = candidates[0]
    if chosen["bad"]:
        raise FamilyError(f"family {chosen['name']} fails verification: circuits {chosen['bad']}")
    recorded = _recorded_sha256(stage, _rel(chosen["path"], project_root))
    if recorded is None:
        raise FamilyError(f"the coverage table records no hash for {_rel(chosen['path'], project_root)}, so the file "
                          f"cannot be compared with the frozen one")
    if _sha256_file(chosen["path"]) != recorded:
        raise FamilyError(f"{_rel(chosen['path'], project_root)} is not the frozen file: its SHA-256 differs from the "
                          f"one in the coverage table ({recorded[:12]})")
    created = not os.path.isdir(run_dir)
    os.makedirs(run_dir, exist_ok=True)
    destination = os.path.join(str(run_dir), os.path.basename(chosen["path"]))
    if os.path.exists(destination):
        raise FamilyError(f"{destination} exists already")
    try:
        shutil.copyfile(chosen["path"], destination)
        digest = _sha256_file(chosen["path"])
        copy = verify_family(destination)                     # verified again where it will be used
        if copy["sha256"] != recorded or copy["sha256"] != digest or not copy["ok"]:
            raise FamilyError(f"the copy of {chosen['name']} in the run folder fails verification: {copy['bad']}")
        loaded = _load(destination)
        circuits = [{"circuit_id": c["metadata"]["circuit_id"], "n_2q": c["metadata"]["n_2q"],
                     "content_sha256": c["metadata"]["content_sha256"]} for c in loaded["circuits"]]
        encoding_name = header_encoding(loaded, project_root)
    except BaseException:
        if os.path.exists(destination):
            os.unlink(destination)
        if created and not os.listdir(run_dir):
            os.rmdir(run_dir)
        raise
    return {"family": chosen["name"], "source_path": _rel(chosen["path"], project_root), "sha256": digest,
            "path": destination, "verified": True, "n_circuits": copy["n_circuits"], "n_2q": copy["n_2q"],
            "encoding": encoding_name, "circuits": circuits}


# ------------------------------------------------------------------------------------------------- pipeline handlers
def handler_stage2(context):
    """Stage 2 of the pipeline: list the families, the rules and the archives."""
    result = list_families(context["project_root"], context["clones"])
    return {"status": "DONE", "why": f"{len(result['families'])} family files, {len(result['rules'])} rule documents, "
                                     f"{len(result['archives'])} archive folders listed",
            "result": result}


def _constructed_stage3(context):
    """Stage 3 of a constructed ladder (coverage ``constructed``): the term map of the rule ``term-map-v1`` and the
    local term check of it (``engine.localcheck``; ``NOT_AVAILABLE`` beyond the geometry code; never a full check)."""
    from .. import ladder, localcheck, pipeline
    Lx = context["request"]["Lx"]
    check = localcheck.local_term_check(
        Lx, project_root=context["project_root"], environments=pipeline.environments_of(context),
        runs_dir=context["runs_dir"], ledger_path=context["ledger_path"], resources=context["resources"],
        wait_seconds=context["wait_seconds"], harness=context["harness"], model=context["model"])
    result = {"constructed": ladder.term_map(Lx), "local_check": check, "encoding": CONSTRUCTED_ENCODING}
    note = f"the term map of 2x{Lx} is constructed by the rule term-map-v1, {ladder.NOT_VERIFIED}"
    if check["status"] in ("PASS", "NOT_AVAILABLE"):
        detail = (f"local term check passed for all {check['n_terms']} terms" if check["status"] == "PASS"
                  else "no local check at this length (the geometry code stops at 62 qubits)")
        return {"status": "DONE", "why": f"{note}; {detail}", "result": result}
    if check["status"] == "REFUSED" and check["refused_by"] in ("memory", "cores"):
        return {"status": "WAIT", "why": f"MACHINE BUSY, NOT A CODE DEFECT: {check['reason']}", "result": result}
    return {"status": "FAILED", "why": f"{note}; local term check {check['status']}: {check['reason'] or 'a term '
                                                                                                       'differs'}",
            "result": result}


def handler_stage3(context):
    """Stage 3 of the pipeline: the verified family (class A) of the request, copied into the run folder; for a
    constructed ladder the term map and its local check."""
    if context.get("coverage", {}).get("constructed"):
        return _constructed_stage3(context)
    if context["request"].get("lattice") != "ladder":
        return {"status": "STOPPED", "result": None,
                "why": "not built for this case: stage 3 copies the compressed-circuit families of ladders; the "
                       "circuits of a single plaquette are entries of the archive of the encoding repository, which "
                       "this stage does not copy yet"}
    result = fetch(context["request"], project_root=context["project_root"],
                   run_dir=os.path.join(context["run_dir"], "family"), clones=context["clones"],
                   table=context["table"])
    return {"status": "DONE", "why": f"family {result['family']} ({result['n_circuits']} circuits) copied and "
                                     f"verified", "result": result}
