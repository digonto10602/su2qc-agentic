"""Stage 5: best-known gate counts (docs/METHODS.md section 11).  Standard library only.

``best_known`` builds one table with a row per stored count; every number is read (family rows: recounted) from the
stored files of the two repositories, and each row names its file, the SHA-256 of the file and a JSON Pointer:

* ``family``: one per frozen family file; the two-qubit gates of every circuit are counted from the gate list
  (a gate acting on two qubits), minimum and maximum over the circuits.  These count a compressed circuit before
  compilation.  The family files are found by the ``families`` section of ``projects/su2qc-skqd/coverage_rules.json``:
  the patterns of the stage 3 evidence rules of the coverage table (one source) plus the ``*_operator`` files, which
  stage 3 does not offer but this table counts.
* ``encoding-step``: one per (encoding, variant, step) of the five-encodings count files; CZ gates of the whole step
  after compilation, median over the recorded transpiler seeds; qubits = wires, ancillas included.
* ``plaquette-headline`` and ``plaquette-general``: one pair per final row of a plaquette gate table; CX gates of the
  compressed (headline) circuit and of the general circuit.

Rows of different kinds count different things, so they are never merged: the best known of a case is the row with
the smallest maximal count (ties: fewer qubits, then kind, then name) among the rows of the Kogut-Susskind theory or
without a theory; rows of other theories are kept apart in ``best_other_models`` (audit 001 N5).  A request's count
is reported against the best of its own kind (family rows of the same class) and, separately, the best of any kind.
Per-term sums are not part of this table: they are no upper bound of a family's count (plan 002 section 2, item 13).
"""
import glob
import gzip
import json
import os
import subprocess

from . import encoding, families

DEFAULT_THEORY = encoding.DEFAULT_THEORY
NOTE = ("Rows of different kinds count different things: a family row counts the two-qubit gates of a compressed "
        "circuit before compilation, an encoding-step row the CZ gates of a whole step after compilation (with "
        "ancillas), a plaquette row the CX gates of a circuit of another system. The request's count is compared "
        "with the best of its own kind (families of the same class) and, separately, with the best of any kind; "
        "the gap to a row of another kind is not a saving.")
_FAMILY_CACHE = {}


def _read_gz(path):
    try:
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, EOFError, ValueError) as exc:
        raise ValueError(f"counts: cannot read the family file {path}: {exc}") from exc


def _family_facts(path):
    """Header facts and the recounted two-qubit gates of one family file (cached while the file does not change)."""
    stat = os.stat(path)
    key = (path, stat.st_size, stat.st_mtime_ns)
    if key not in _FAMILY_CACHE:
        doc = _read_gz(path)
        counts = [families.n_two_qubit(circuit["gates"]) for circuit in doc["circuits"]]
        if not counts:
            raise ValueError(f"counts: the family file {path} has no circuit")
        stated = [circuit["metadata"].get("n_2q") for circuit in doc["circuits"]]
        _FAMILY_CACHE[key] = {"name": doc["name"], "lattice": doc["lattice"], "class": doc["class"],
                              "n_qubits": doc.get("n_qubits"), "has_kmin": "kmin" in doc, "n_circuits": len(counts),
                              "n_2q": {"min": min(counts), "max": max(counts)},
                              "metadata_agrees": counts == stated}
    return _FAMILY_CACHE[key]


def family_globs(rules):
    """The file patterns (relative to the clone) of the family files of one project's coverage ``rules``: those of the
    stage-3 evidence rules named in ``rules["families"]["stage3_evidence"]`` (the same text the coverage table matches,
    so the two cannot differ) followed by the ``also`` patterns (the ``*_operator`` families, counted here but not
    offered by stage 3).  Raises ``ValueError`` for a rule that does not exist."""
    section = rules["families"]
    evidence = {rule.get("id"): rule for rule in rules["ladder"]["stages"]["3"].get("evidence", [])}
    patterns = []
    for rule_id in section["stage3_evidence"]:
        if rule_id not in evidence or "glob" not in evidence[rule_id]:
            raise ValueError(f"counts: the families rules name the stage 3 evidence rule {rule_id!r}, which has no glob")
        patterns.append(evidence[rule_id]["glob"])
    patterns += [entry["glob"] for entry in section.get("also", [])]
    return patterns


def family_paths(clone, rules):
    """Sorted absolute paths of the family files of the clone (each file once, whatever patterns match it)."""
    return sorted({path for pattern in family_globs(rules) for path in glob.glob(os.path.join(clone, pattern))})


def _commit(clone):
    env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}
    top = subprocess.run(["git", "-C", clone, "rev-parse", "--show-toplevel"], capture_output=True, text=True, env=env)
    if top.returncode != 0 or os.path.realpath(top.stdout.strip()) != os.path.realpath(clone):
        return None
    head = subprocess.run(["git", "-C", clone, "rev-parse", "HEAD"], capture_output=True, text=True, env=env)
    return head.stdout.strip() if head.returncode == 0 else None


def _row(kind, case, name, n_2q, qubits, source, **more):
    row = {"kind": kind, "case": case, "name": name, "n_2q": n_2q, "qubits": qubits, "source": source}
    row.update(more)
    return row


def _best_key(row):
    return (row["n_2q"]["max"], row["qubits"] if row["qubits"] is not None else float("inf"), row["kind"],
            row["name"])


def _summary(row):
    return {"kind": row["kind"], "name": row["name"], "n_2q": row["n_2q"]["max"], "qubits": row["qubits"],
            "model": row.get("model")}


def best_known(project_root, clones=None):
    """One table with a row per stored count and the best known row of every case.

    Returns ``{"rows", "best", "best_other_models", "sources"}``.  Row: ``kind, case, name, n_2q {min, max}, qubits,
    source {path, sha256, pointer}`` and, by kind, ``class`` / ``encoding, variant, step`` / ``model``.
    ``best[case] = {kind, name, n_2q, qubits, model}``; ``best_other_models[case][model]`` the same for the rows of
    another theory.  ``sources[repository] = {path, commit}``."""
    root = os.path.abspath(str(project_root))
    rows, sources, prefixes = [], {}, {}
    for _, rules in encoding._rules(root):
        repo = rules["repo"]
        clone = encoding._clone(root, clones, repo)
        sources[repo] = {"path": os.path.relpath(clone, root), "commit": _commit(clone)}
        if "ladder" in rules:
            pattern, regex = encoding.ladder_rule(rules["ladder"])
            for Lx, found in sorted(encoding.ladder_rows(clone, pattern, regex, root, check_median=True).items()):
                for r in found:
                    rows.append(_row("encoding-step", f"ladder-2x{Lx}", f"{r['encoding']}/{r['variant']}/{r['step']}",
                                     {"min": r["n_2q"], "max": r["n_2q"]}, r["qubits"],
                                     {"path": os.path.relpath(r["file"], root), "sha256": encoding._sha256(r["file"]),
                                      "pointer": r["pointer"]},
                                     encoding=r["encoding"], variant=r["variant"], step=r["step"]))
        if "families" in rules:
            for path in family_paths(clone, rules):
                facts = _family_facts(path)
                rows.append(_row("family", f"ladder-{facts['lattice']}", facts["name"], dict(facts["n_2q"]),
                                 facts["n_qubits"],
                                 {"path": os.path.relpath(path, root), "sha256": encoding._sha256(path),
                                  "pointer": "/circuits"},
                                 **{"class": facts["class"], "n_circuits": facts["n_circuits"],
                                    "metadata_agrees": facts["metadata_agrees"]}))
        section = rules.get("plaquette")
        if section is not None:
            prefixes.update(section.get("theory_model_prefix", {}))
            for case in section["cases"]:
                path = os.path.join(clone, case["gate_table"])
                if not os.path.isfile(path):
                    continue
                table = encoding._load(path)
                for part in section["rows"].lstrip("/").split("/"):
                    table = table[part]
                sha, rel = encoding._sha256(path), os.path.relpath(path, root)
                for i, entry in enumerate(table):
                    if entry.get(section["status_field"]) != section["final_status"]:
                        continue
                    for kind, field in (("plaquette-headline", "headline"), ("plaquette-general", "general")):
                        block = entry[field]
                        rows.append(_row(kind, f"plaquette-jmax{case['jmax']}", entry[section["name_field"]],
                                         {"min": block["cx"], "max": block["cx"]}, block.get("qubits"),
                                         {"path": rel, "sha256": sha, "pointer": f"{section['rows']}/{i}/{field}/cx"},
                                         model=entry.get(section["model_field"])))
    rows.sort(key=lambda r: (r["case"], r["kind"], r["source"]["path"], r["source"]["pointer"], r["name"]))
    prefix = prefixes.get(DEFAULT_THEORY)
    best, other = {}, {}
    for case in sorted({r["case"] for r in rows}):
        mine = [r for r in rows if r["case"] == case]
        same = [r for r in mine if not r.get("model") or (prefix is not None and r["model"].startswith(prefix))]
        if same:
            best[case] = _summary(min(same, key=_best_key))
        foreign = {}
        for r in mine:
            if r not in same:
                foreign.setdefault(r["model"], []).append(r)
        if foreign:
            other[case] = {model: _summary(min(rs, key=_best_key)) for model, rs in sorted(foreign.items())}
    return {"rows": rows, "best": best, "best_other_models": other, "sources": sources, "note": NOTE}


def for_request(request, fetched, table):
    """The request's count against the best known of its own kind and of any kind.

    ``fetched`` is the result of ``families.fetch`` (``family`` name and ``n_2q {min, max}``); the kind is
    ``family`` and the class is that of the family's row in ``table``.  Returns ``{"case", "request {family, kind,
    n_2q}", "best_same_kind", "best_any_kind", "is_best_of_its_kind", "gap_to_best_same_kind",
    "gap_to_best_any_kind", "note"}``."""
    if request.get("lattice") != "ladder":
        raise ValueError(f"for_request: only ladder requests have a family count, got {request.get('lattice')!r}")
    case = f"ladder-2x{request['Lx']}"
    mine = next((r for r in table["rows"] if r["kind"] == "family" and r["case"] == case
                 and r["name"] == fetched["family"]), None)
    if mine is None:
        raise ValueError(f"for_request: the family {fetched['family']!r} has no row in the table for {case}")
    same = [r for r in table["rows"] if r["kind"] == "family" and r["case"] == case and r["class"] == mine["class"]]
    best_same = min(same, key=_best_key)
    anyk = table["best"][case]
    count = fetched["n_2q"]["max"]
    return {"case": case, "request": {"family": fetched["family"], "kind": "family", "n_2q": fetched["n_2q"]},
            "best_same_kind": {"name": best_same["name"], "kind": "family", "class": best_same["class"],
                               "n_2q": best_same["n_2q"]["max"], "qubits": best_same["qubits"]},
            "best_any_kind": {"name": anyk["name"], "kind": anyk["kind"], "n_2q": anyk["n_2q"],
                              "qubits": anyk["qubits"]},
            "is_best_of_its_kind": count == best_same["n_2q"]["max"],
            "gap_to_best_same_kind": count - best_same["n_2q"]["max"],
            "gap_to_best_any_kind": count - anyk["n_2q"], "note": NOTE}


def _range(n_2q):
    return str(n_2q["max"]) if n_2q["min"] == n_2q["max"] else f"{n_2q['min']} to {n_2q['max']}"


def write_outputs(table, out_dir):
    """Write ``best-known.json`` and ``best-known.md`` into ``out_dir``; returns the two paths."""
    os.makedirs(out_dir, exist_ok=True)
    json_path = os.path.join(out_dir, "best-known.json")
    md_path = os.path.join(out_dir, "best-known.md")
    with open(json_path, "w", encoding="utf-8") as fh:
        json.dump(table, fh, indent=1, sort_keys=True, allow_nan=False)
        fh.write("\n")
    lines = ["# Best known gate counts", "", table.get("note", NOTE), "", "Sources: " + "; ".join(
        f"{repo} at {s['commit']}" for repo, s in sorted(table["sources"].items())), "",
        "## Best known per case", "", "| case | kind | name | two-qubit gates | qubits |", "|---|---|---|---|---|"]
    for case, b in sorted(table["best"].items()):
        lines.append(f"| {case} | {b['kind']} | {b['name']} | {b['n_2q']} | {b['qubits']} |")
    if table["best_other_models"]:
        lines += ["", "## Best known of other theories (never compared with the table above)", "",
                  "| case | model | kind | name | two-qubit gates | qubits |", "|---|---|---|---|---|---|"]
        for case, models in sorted(table["best_other_models"].items()):
            for model, b in sorted(models.items()):
                lines.append(f"| {case} | {model} | {b['kind']} | {b['name']} | {b['n_2q']} | {b['qubits']} |")
    lines += ["", "## Every stored row", "", "| case | kind | name | two-qubit gates | qubits | file |",
              "|---|---|---|---|---|---|"]
    for r in table["rows"]:
        lines.append(f"| {r['case']} | {r['kind']} | {r['name']} | {_range(r['n_2q'])} | {r['qubits']} | "
                     f"{r['source']['path']} |")
    with open(md_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return [json_path, md_path]


def stage5(context):
    """Pipeline handler of stage 5: the counts of the request against the best known.

    A stored family (stage 3 result with ``family``) is counted against the table; a constructed ladder
    (stage 3 result with ``constructed``) gets the class A counts of ``engine.ladder`` (labelled as constructed, not
    verified by a full check); a plaquette request gets the best known of its case."""
    request, root, clones = context["request"], context["project_root"], context["clones"]
    if request["lattice"] == "plaquette":
        table = best_known(root, clones)
        case = f"plaquette-jmax{request['jmax']}"
        result = {"case": case, "best": table["best"].get(case),
                  "best_other_models": table["best_other_models"].get(case, {}),
                  "rows": [r for r in table["rows"] if r["case"] == case], "note": NOTE}
        best = table["best"].get(case)
        result["encoding"] = best["name"] if isinstance(best, dict) and best.get("name") else "not stated"
        return {"status": "DONE", "why": f"best known counts of {case}", "result": result}
    fetched = context["results"].get(3)
    if isinstance(fetched, dict) and "constructed" in fetched:
        from .. import ladder
        result = ladder.class_a_counts(request["Lx"], root, clones)
        result["encoding"] = fetched.get("encoding", "not stated")
        return {"status": "DONE", "why": f"class A counts of the constructed ladder 2x{request['Lx']} "
                                         f"({result.get('verified', '')})", "result": result}
    if not isinstance(fetched, dict) or "family" not in fetched:
        return {"status": "FAILED", "why": "stage 3 gave no family to count", "result": None}
    result = for_request(request, fetched, best_known(root, clones))
    result["encoding"] = fetched["encoding"]             # the encoding of the family that was counted
    return {"status": "DONE", "why": f"{result['request']['family']}: {result['request']['n_2q']['max']} "
                                     f"two-qubit gates at most; best of its kind {result['best_same_kind']['n_2q']}",
            "result": result}
