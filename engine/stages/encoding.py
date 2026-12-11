"""Stage 1: encoding recommendation (docs/METHODS.md section 10).  Standard library only.

Rule: among the encodings of the requested theory, recommend the one whose best stored circuit has the fewest
two-qubit gates; ties go to fewer qubits, then to the name.  Everything is read from the stored count files at every
call; no answer is typed into this module.  Where the files live comes from the coverage rules of the projects
(``projects/*/coverage_rules.json``: the evidence rule ``five-encodings-counts`` of ``ladder`` stage 1, the cases of
``plaquette`` and their ``theory_model_prefix``).

* Ladder ``2 x Lx``: the rows are the entries ``steps[i]`` of the count files; $n$ = ``cz.median`` (CZ gates of one
  whole step after compilation, median over the recorded compiler seeds), $q$ = ``wires`` (ancillas included).
* Plaquette: the rows of the gate table of the requested ``jmax`` with status ``final`` whose model text starts with
  the prefix of the requested theory; $n$ = ``headline.cx``, $q$ = ``headline.qubits``.  Rows of other theories are
  listed under ``other_models`` and never ranked (audit 001 N5: rishon is a quantum link model and fuzzy a fuzzy
  gauge theory; their gate-table rows say ``comparable_with: []``).
* A ladder size without a count table: if every measured size has the same winner, that winner is recommended with
  ``basis: "extrapolated"``; if the measured sizes disagree, or there is no table at all, nothing is recommended.
"""
import glob
import hashlib
import json
import os
import re
import statistics

DEFAULT_THEORY = "kogut-susskind"
LADDER_EVIDENCE_ID = "five-encodings-counts"
METRICS = {"ladder": "cz_median", "plaquette": "headline_cx"}
_FILE_CACHE = {}


# ----------------------------------------------------------------------------------------------------- files
def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _load(path):
    """Parse a JSON file (cached while its size and modification time stay the same); a bad file is an error."""
    stat = os.stat(path)
    key = (path, stat.st_size, stat.st_mtime_ns)
    if key not in _FILE_CACHE:
        try:
            with open(path, encoding="utf-8") as fh:
                _FILE_CACHE[key] = json.load(fh)
        except (OSError, ValueError) as exc:
            raise ValueError(f"encoding: cannot read JSON from {path}: {exc}") from exc
    return _FILE_CACHE[key]


def _rules(project_root):
    """``[(rules file, parsed document)]`` of every project, in name order."""
    found = []
    for path in sorted(glob.glob(os.path.join(project_root, "projects", "*", "coverage_rules.json"))):
        with open(path, encoding="utf-8") as fh:
            found.append((path, json.load(fh)))
    return found


def _clone(project_root, clones, repo):
    return os.path.abspath(str((clones or {}).get(repo, os.path.join(project_root, "work", repo))))


def ladder_rule(section):
    """The count-file rule of a ``ladder`` rules section: ``(glob, size regex)``."""
    for rule in section["stages"]["1"].get("evidence", []):
        if rule.get("id") == LADDER_EVIDENCE_ID:
            return rule["glob"], rule["case"]["regex"]
    raise ValueError(f"the ladder rules have no stage 1 evidence rule {LADDER_EVIDENCE_ID!r}")


# ----------------------------------------------------------------------------------------------------- ladder
def checked_cz_median(step, path, index):
    """The CZ count of one step: the median recomputed from ``cz.per_seed`` (``{seed: {"cz": n, ...}}``), which must
    equal the stored ``cz.median``; a missing or malformed ``per_seed`` or a stored median that disagrees is a
    ``ValueError`` naming the file and the step (nothing is taken from a stored summary on trust)."""
    where = f"{path}: steps[{index}].cz"
    try:
        cz = step["cz"]
        values = [seed["cz"] for seed in cz["per_seed"].values()]
        stored = cz["median"]
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError(f"encoding: {where} has no usable per_seed table or median: {exc!r}") from exc
    if not values or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in values) \
            or isinstance(stored, bool) or not isinstance(stored, (int, float)):
        raise ValueError(f"encoding: {where}: per_seed must hold a number 'cz' per seed and the median a number")
    recomputed = statistics.median(values)
    if recomputed != stored:
        raise ValueError(f"encoding: {where}: the stored median {stored!r} disagrees with the median {recomputed!r} "
                         f"recomputed from per_seed {values!r}")
    return stored


def ladder_rows(clone, pattern, size_regex, project_root, check_median=False):
    """``{Lx: [row]}`` of the count files found under ``clone``.  Row: ``encoding, variant, step, n_2q, cx, qubits,
    file, pointer`` (``file`` absolute; the path shown to the reader is made relative to ``project_root``).  With ``check_median`` the
    stored ``cz.median`` must equal the median recomputed from ``cz.per_seed`` (``ValueError`` naming the file)."""
    by_size = {}
    for path in sorted(glob.glob(os.path.join(clone, pattern))):
        match = re.search(size_regex, os.path.relpath(path, clone))
        if not match or not os.path.isfile(path):
            continue
        doc = _load(path)
        for i, step in enumerate(doc["steps"]):
            by_size.setdefault(int(match.group("Lx")), []).append({
                "encoding": doc["encoding"], "variant": doc["variant"], "step": step["label"],
                "n_2q": checked_cz_median(step, path, i) if check_median else step["cz"]["median"],
                "qubits": step["wires"],
                "cx": step.get("logical_whole_step", {}).get("cx"),
                "file": path, "pointer": f"/steps/{i}/cz/median"})
    return by_size


def _best_per_encoding(rows):
    best = {}
    for row in sorted(rows, key=lambda r: (r["n_2q"], r["qubits"], r["variant"], r["step"])):
        best.setdefault(row["encoding"], row)
    return best


def _ranking(best):
    return [name for name, _ in sorted(best.items(), key=lambda kv: (kv[1]["n_2q"], kv[1]["qubits"], kv[0]))]


def common_winner(by_size):
    """``(winner or None, {Lx: ranking})``: the encoding that wins at every measured size, if there is one."""
    per_size = {Lx: _ranking(_best_per_encoding(rows)) for Lx, rows in sorted(by_size.items())}
    winners = {ranking[0] for ranking in per_size.values() if ranking}
    return (next(iter(winners)) if len(winners) == 1 and per_size else None), per_size


def can_extrapolate(clone, section, project_root):
    """Does the ladder rules ``section`` allow an extrapolated recommendation (some table, all sizes one winner)?"""
    try:
        pattern, regex = ladder_rule(section)
    except ValueError:
        return False                     # rules without the count-file rule cannot extrapolate
    return common_winner(ladder_rows(clone, pattern, regex, project_root))[0] is not None


def _source(row, project_root):
    return {"path": os.path.relpath(row["file"], project_root), "sha256": _sha256(row["file"]),
            "pointer": row["pointer"]}


def _candidate(row, project_root):
    return {"encoding": row["encoding"], "variant": row["variant"], "step": row["step"], "n_2q": row["n_2q"],
            "cx": row["cx"], "qubits": row["qubits"], "source": _source(row, project_root)}


def _answer(basis, metric, recommended, why, **more):
    out = {"recommended": recommended, "basis": basis, "metric": metric, "candidates": [], "ranking": [],
           "per_encoding": {}, "measured_sizes": [], "other_models": [], "why": why}
    out.update(more)
    return out


def _recommend_ladder(request, project_root, clones):
    metric = METRICS["ladder"]
    Lx = request["Lx"]
    by_size, repo = {}, None
    for _, rules in _rules(project_root):
        if "ladder" in rules:
            repo = rules["repo"]
            pattern, regex = ladder_rule(rules["ladder"])
            by_size = ladder_rows(_clone(project_root, clones, repo), pattern, regex, project_root)
            break
    sizes = sorted(by_size)
    if not sizes:
        return _answer("none", metric, None, "no gate-count table of the five-encodings study was found: nothing "
                       "to recommend from", measured_sizes=[])
    winner, per_size = common_winner(by_size)
    if Lx in by_size:
        best = _best_per_encoding(by_size[Lx])
        ranking = _ranking(best)
        top = best[ranking[0]]
        why = (f"2x{Lx}: {ranking[0]} has the fewest CZ gates of its best stored step "
               f"({top['n_2q']}, {top['qubits']} qubits) of {len(ranking)} encodings; ties go to fewer qubits, "
               f"then to the name; measured in the count files of the five-encodings study")
        return _answer("measured", metric, ranking[0], why, ranking=ranking, measured_sizes=sizes,
                       candidates=[_candidate(r, project_root) for r in sorted(
                           by_size[Lx], key=lambda r: (r["encoding"], r["variant"], r["step"]))],
                       per_encoding={e: {"n_2q": r["n_2q"], "qubits": r["qubits"], "variant": r["variant"],
                                         "step": r["step"]} for e, r in best.items()},
                       per_size={str(k): v for k, v in per_size.items()})
    if winner is None:
        shown = {f"2x{k}": v[0] for k, v in per_size.items() if v}
        return _answer("none", metric, None,
                       f"2x{Lx} is not measured and the measured sizes disagree on the best encoding ({shown}): "
                       f"no recommendation", measured_sizes=sizes, per_size={str(k): v for k, v in per_size.items()})
    why = (f"2x{Lx} is not measured (count tables exist for 2x{', 2x'.join(map(str, sizes))}); {winner} has the "
           f"fewest CZ gates at every measured size, so it is recommended by extrapolation, not by measurement")
    return _answer("extrapolated", metric, winner, why, ranking=[winner], measured_sizes=sizes,
                   per_size={str(k): v for k, v in per_size.items()})


# ------------------------------------------------------------------------------------------------- plaquette
def _recommend_plaquette(request, project_root, clones):
    metric = METRICS["plaquette"]
    jmax = float(request["jmax"])
    theory = request.get("theory", DEFAULT_THEORY)
    for _, rules in _rules(project_root):
        section = rules.get("plaquette")
        if section is None:
            continue
        case = next((c for c in section["cases"] if float(c["jmax"]) == jmax), None)
        if case is None:
            return _answer("none", metric, None, f"no gate table for j_max = {jmax} (stored: "
                           f"{sorted(c['jmax'] for c in section['cases'])})")
        prefix = section["theory_model_prefix"].get(theory)
        if prefix is None:
            return _answer("none", metric, None, f"no stored rows of the theory {theory!r}: nothing to recommend")
        path = os.path.join(_clone(project_root, clones, rules["repo"]), case["gate_table"])
        if not os.path.isfile(path):
            return _answer("none", metric, None, f"the gate table {case['gate_table']} is not in the clone")
        rows = _load(path)
        for part in section["rows"].lstrip("/").split("/"):
            rows = rows[part]
        sha = _sha256(path)
        rel = os.path.relpath(path, project_root)
        candidates, other = [], []
        for i, row in enumerate(rows):
            if row.get(section["status_field"]) != section["final_status"]:
                continue
            name, model = row[section["name_field"]], row.get(section["model_field"]) or ""
            if model.startswith(prefix):
                head = row["headline"]
                candidates.append({"encoding": name, "variant": "compressed", "step": head.get("loop_unit"),
                                   "n_2q": head["cx"], "cx": head["cx"], "qubits": head["qubits"],
                                   "source": {"path": rel, "sha256": sha,
                                              "pointer": f"{section['rows']}/{i}/headline/cx"}})
            else:
                same = row.get("comparable_with")
                other.append({"encoding": name, "model": model,
                              "why": f"a different theory from {theory!r} (model: {model}); its gate counts are "
                                     f"listed but never compared with those of the encodings of {theory!r}"
                                     + (" (the gate table says comparable_with: [])" if same == [] else "")})
        if not candidates:
            return _answer("none", metric, None, f"no final row of the theory {theory!r} in {rel}",
                           other_models=other)
        order = sorted(candidates, key=lambda c: (c["n_2q"], c["qubits"], c["encoding"]))
        ranking = [c["encoding"] for c in order]
        top = order[0]
        why = (f"j_max = {jmax}: {top['encoding']} has the fewest CX gates in its compressed headline circuit "
               f"({top['n_2q']}, {top['qubits']} qubits) among the {len(order)} {theory} rows of {rel}; ties go to "
               f"fewer qubits, then to the name; {len(other)} row(s) of other theories are listed apart")
        return _answer("measured", metric, ranking[0], why, candidates=candidates, ranking=ranking,
                       per_encoding={c["encoding"]: {"n_2q": c["n_2q"], "qubits": c["qubits"],
                                                     "variant": c["variant"], "step": c["step"]}
                                     for c in candidates}, other_models=other)
    return _answer("none", metric, None, "no plaquette rules were found")


# ----------------------------------------------------------------------------------------------------- API
def recommend(request, *, project_root, clones=None):
    """The encoding with the fewest stored two-qubit gates for the request's theory and size.

    Returns ``{"recommended", "basis" ("measured" | "extrapolated" | "none"), "metric" ("cz_median" |
    "headline_cx"), "candidates", "ranking", "per_encoding", "measured_sizes", "other_models", "why"}``; the ladder
    answers also carry ``per_size`` (the ranking at every measured size)."""
    project_root = os.path.abspath(str(project_root))
    lattice = request.get("lattice")
    if lattice == "ladder":
        if request.get("theory", DEFAULT_THEORY) != DEFAULT_THEORY:
            return _answer("none", METRICS["ladder"], None,
                           f"the count tables are of the theory {DEFAULT_THEORY!r}; the theory "
                           f"{request['theory']!r} has no stored counts")
        return _recommend_ladder(request, project_root, clones)
    if lattice == "plaquette":
        return _recommend_plaquette(request, project_root, clones)
    return _answer("none", "none", None, f"lattice {lattice!r}: no encoding tables")


def stage1(context):
    """Pipeline handler of stage 1: the recommendation for the request of the run."""
    result = recommend(context["request"], project_root=context["project_root"], clones=context["clones"])
    if result["recommended"] is None:
        return {"status": "FAILED", "why": result["why"], "result": result}
    return {"status": "DONE", "why": result["why"], "result": result}
