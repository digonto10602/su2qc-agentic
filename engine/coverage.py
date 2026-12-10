"""Coverage table generated from files, and request lookup (docs/METHODS.md section 7, plan section 6).

Standard library only.

What this module does
---------------------
``generate(project_root)`` reads the coverage rules of every project (``projects/<repo>/coverage_rules.json``) and
the two read-only clones of the repositories (``work/<repo>`` unless ``clones`` says otherwise).  A rule says *where
to look*: a glob pattern relative to the clone and how to read from a matching file (a) which case it belongs to
(ladder length, static charges) and (b) the coupling ``(g2, m)`` it was made at.  Nothing about a case is typed in
this module or in the rules: the ladder sizes, couplings, encodings and evidence all come from the files found.

State of a stage of a case: ``stored`` (a file matches; the evidence lists path and SHA-256), ``runnable``,
``needs-owner``, ``missing``, ``optional``, ``not-applicable``.  A stage with no matching file takes the first
applicable *fallback* of its rule.  The **furthest stage** of a case is the largest ``n`` such that stages
``0..n`` are all ``stored``, ``runnable``, ``optional`` or ``not-applicable`` (METHODS section 7); the first
stage that is not says why the chain stops.

``lookup(table, request)`` answers one physics request from the table; anything outside the scope of the rules is
answered ``not covered yet`` with the missing piece named.  A malformed request raises ``RequestError``.

Rule file format (``schema`` 1)
-------------------------------
Top level: ``repo``, optional ``never_evidence`` (fnmatch patterns on the clone-relative path that can never be
evidence, e.g. account files), and a ``ladder`` and/or a ``plaquette`` section (see the two shipped files).

A stage is ``{"title", "coupling"?, "fixed"?, "evidence"?, "fallbacks"?}``:

* ``fixed``: ``{"state", "why"}`` - the stage has this state for every case (stage 0 and 4).
* ``evidence``: list of rules.  ``kind: "files"`` (glob; every matching file is evidence) or ``kind: "json-keys"``
  (glob of one file, ``object`` = JSON Pointer of a mapping; every key matching ``key_regex`` is evidence).
  ``case``: ``"any"`` (evidence for every case) or ``{"from": "path"|"header", "regex", "pointer"?}`` (named
  group ``Lx``; for json-keys the regex is ``key_regex`` with named groups ``Lx`` and ``static``).  ``gzip``:
  gzipped JSON.  ``params``: ``{"g2": [source, ...], "m": [...]}``, each source a JSON Pointer into the matching
  document or ``{"file", "pointer"}`` (file relative to the clone, ``{Lx}`` substituted); the first source that
  gives a number is used.  ``discovers``: the Lx (and static flag) found by this rule create a case.
  ``for_each: "encoding"``: (plaquette) the glob is run once per encoding of the case.  ``note``/``static_note``:
  text copied to the stage entry.
* ``fallbacks``: list of ``{"when"?, "state", "why"}``; ``when`` may hold ``min_Lx``, ``max_Lx``,
  ``task_registered`` (a task name found in ``projects/*/registry/*.json``).  The first applicable one is used.
* ``coupling``: the stage's stored results depend on the coupling ``(g2, m)``; ``lookup`` then keeps only evidence
  made at the requested ``g2``.
"""
import fnmatch
import glob
import gzip
import hashlib
import json
import os
import re
import subprocess

from . import compare

STAGES = [str(i) for i in range(14)]
STATES = ("stored", "runnable", "needs-owner", "missing", "optional", "not-applicable")
PASSING = ("stored", "runnable", "optional", "not-applicable")
REQUEST_FIELDS = ("lattice", "jmax", "Lx", "g2", "m", "static_sites", "boundary", "Ly", "quarks")
MD_EVIDENCE_SHOWN = 3                   # evidence paths printed per stage in coverage.md (coverage.json lists all)
_MISSING = object()


class RequestError(Exception):
    """A physics request is malformed (unknown field, wrong type)."""


class RulesError(Exception):
    """A coverage rules file is malformed."""


# ------------------------------------------------------------------------------------------------- small helpers
def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _pointer(doc, pointer):
    """The value of JSON Pointer ``pointer`` in ``doc``, or ``_MISSING``."""
    if pointer == "":
        return doc
    for part in pointer.lstrip("/").split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if isinstance(doc, dict) and part in doc:
            doc = doc[part]
        elif isinstance(doc, list) and part.isdigit() and int(part) < len(doc):
            doc = doc[int(part)]
        else:
            return _MISSING
    return doc


def _clone_commit(clone):
    """``HEAD`` of the git repository whose top folder is exactly ``clone``; ``None`` if it is not one."""
    env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}
    top = subprocess.run(["git", "-C", clone, "rev-parse", "--show-toplevel"], capture_output=True, text=True, env=env)
    if top.returncode != 0 or os.path.realpath(top.stdout.strip()) != os.path.realpath(clone):
        return None
    head = subprocess.run(["git", "-C", clone, "rev-parse", "HEAD"], capture_output=True, text=True, env=env)
    return head.stdout.strip() if head.returncode == 0 else None


def _applicable(when, Lx, registered):
    """Does the ``when`` clause of a fallback hold?  An unknown ``Lx`` never satisfies ``max_Lx``."""
    if not when:
        return True
    if "max_Lx" in when and (Lx is None or Lx > when["max_Lx"]):
        return False
    if "min_Lx" in when and Lx is not None and Lx < when["min_Lx"]:
        return False
    if "task_registered" in when and when["task_registered"] not in registered:
        return False
    return True


def _furthest(stages):
    """(furthest stage or None, why the chain stops) by METHODS section 7."""
    far = None
    for number in STAGES:
        entry = stages[number]
        if entry["state"] not in PASSING:
            return far, f"stage {number}: {entry['state']} - {entry.get('why', '')}"
        far = int(number)
    return far, "every stage 0..13 has a stored result, a registered task or is optional"


# ------------------------------------------------------------------------------------------------- the generator
class _Reader:
    """Reads the files of the clones once; hashes each evidence file once."""

    def __init__(self, root, clones, never):
        self.root, self.clones, self.never = root, clones, never
        self.docs, self.hashes = {}, {}

    def doc(self, path, gzipped):
        if path not in self.docs:
            opener = gzip.open if gzipped else open
            try:
                with opener(path, "rt", encoding="utf-8") as fh:
                    self.docs[path] = json.load(fh)
            except (ValueError, OSError, EOFError) as exc:
                raise ValueError(f"coverage: cannot read JSON from {path}: {exc}") from exc
        return self.docs[path]

    def evidence(self, path, **extra):
        if path not in self.hashes:
            self.hashes[path] = _sha256(path)
        entry = {"path": os.path.relpath(path, self.root), "sha256": self.hashes[path]}
        entry.update({k: v for k, v in extra.items() if v})
        return entry

    def files(self, clone, pattern):
        found = []
        for path in sorted(glob.glob(os.path.join(clone, pattern))):
            rel = os.path.relpath(path, clone)
            if os.path.isfile(path) and not any(fnmatch.fnmatch(rel, bad) for bad in self.never):
                found.append(path)
        return found

    def params(self, clone, doc, spec, Lx):
        """{"g2": x, "m": y} read from the files; names with no readable number are left out."""
        found = {}
        for name, sources in (spec or {}).items():
            for source in sources:
                if isinstance(source, str):
                    value = _pointer(doc, source)
                else:
                    other = os.path.join(clone, source["file"].format(Lx=Lx))
                    value = _pointer(self.doc(other, False), source["pointer"]) if os.path.isfile(other) else _MISSING
                if value is not _MISSING and _is_number(value):
                    found[name] = float(value)
                    break
        return found


def _collect(reader, clone, rule, subst):
    """Apply one evidence rule: list of (Lx or None, static or None, evidence entry); ``None`` = every case."""
    pattern = rule["glob"].format(**subst)
    hits = []
    if rule["kind"] == "files":
        for path in reader.files(clone, pattern):
            rel = os.path.relpath(path, clone)
            case = rule["case"]
            if case == "any":
                Lx, static, doc = None, None, None
            else:
                text = rel
                doc = None
                if case["from"] == "header":
                    doc = reader.doc(path, rule.get("gzip", False))
                    text = _pointer(doc, case["pointer"])
                    if not isinstance(text, str):
                        continue
                match = re.search(case["regex"], text)
                if not match:
                    continue
                Lx, static = int(match.group("Lx")), bool(rule.get("static", False))
            if rule.get("params") and doc is None:
                doc = reader.doc(path, rule.get("gzip", False))
            params = reader.params(clone, doc, rule.get("params"), Lx) if rule.get("params") else {}
            hits.append((Lx, static, reader.evidence(path, params=params, rule=rule["id"], note=rule.get("note"))))
    elif rule["kind"] == "json-keys":
        for path in reader.files(clone, pattern):
            table = _pointer(reader.doc(path, False), rule["object"])
            if not isinstance(table, dict):
                continue
            for key, record in table.items():
                match = re.search(rule["key_regex"], key)
                if not match:
                    continue
                static = match.groupdict().get("static") is not None
                Lx = int(match.group("Lx"))
                params = reader.params(clone, record, rule.get("params"), Lx)
                note = rule.get("static_note") if static else None
                hits.append((Lx, static, reader.evidence(path, key=key, params=params, rule=rule["id"], note=note)))
    else:
        raise RulesError(f"rule {rule.get('id')!r}: unknown kind {rule['kind']!r}")
    return hits


def _stage_entry(spec, hits, Lx, registered, blocked=None, keep_fallbacks=False):
    """The entry of one stage of one case from its evidence ``hits`` (a list of evidence entries)."""
    entry = {"coupling": bool(spec.get("coupling", False))}
    fallbacks = spec.get("fallbacks", [])
    if "fixed" in spec:
        entry.update(state=spec["fixed"]["state"], evidence=[], why=spec["fixed"]["why"])
    elif blocked is not None:
        entry.update(state=blocked["state"], evidence=[], why=blocked["why"])
    elif hits:
        evidence = sorted(hits, key=lambda e: (e["path"], e.get("key", "")))
        entry.update(state="stored", evidence=evidence)
        notes = sorted({e["note"] for e in evidence if e.get("note")})
        if notes:
            entry["note"] = " ".join(notes)
    else:
        chosen = next((f for f in fallbacks if _applicable(f.get("when"), Lx, registered)), None)
        if chosen is None:
            raise RulesError(f"stage {spec.get('title')!r}: no applicable fallback for Lx={Lx}")
        entry.update(state=chosen["state"], evidence=[], why=chosen["why"])
    entry["n_files"] = len(entry["evidence"])
    if entry["state"] != "stored" and not entry.get("why"):
        raise RulesError(f"stage {spec.get('title')!r}: a stage that is not stored needs a reason")
    if keep_fallbacks and entry["state"] not in ("stored",) and "fixed" not in spec and blocked is None:
        entry["fallbacks"] = fallbacks
    return entry


def _couplings(stages):
    pairs = {(e["params"].get("g2"), e["params"].get("m")) for s in stages.values() for e in s["evidence"]
             if e.get("params")}
    return [{"g2": g, "m": m} for g, m in sorted(pairs, key=lambda p: (p[0] is None, p[0] or 0, p[1] is None, p[1] or 0))]


def _finish_case(case):
    case["furthest_stage"], case["stopped_because"] = _furthest(case["stages"])
    case["highest_stored_stage"] = max((int(n) for n, e in case["stages"].items() if e["state"] == "stored"),
                                       default=None)
    case["couplings"] = _couplings(case["stages"])
    return case


def _ladder_cases(reader, clone, section, registered):
    """(cases, generic rows) of one ladder section."""
    stage_rules = section["stages"]
    static_rule = section["static"]
    all_hits = {n: [] for n in STAGES}
    discovered = set()
    for number in STAGES:
        for rule in stage_rules[number].get("evidence", []):
            for Lx, static, ev in _collect(reader, clone, rule, {}):
                all_hits[number].append((Lx, static, ev))
                if rule.get("discovers") and Lx is not None:
                    discovered.add((Lx, bool(static)))

    def stages_for(Lx, static, generic=False):
        stages = {}
        for number in STAGES:
            spec = stage_rules[number]
            mine = [ev for (hLx, hstatic, ev) in all_hits[number]
                    if (hLx is None and hstatic is None) or (hLx == Lx and bool(hstatic) == static)]
            blocked = None
            if static and number not in static_rule["allowed_stages"]:
                blocked = {"state": static_rule["default"]["state"],
                           "why": static_rule["why"].get(number, static_rule["default"]["why"])}
            stages[number] = _stage_entry(spec, mine, Lx, registered, blocked, keep_fallbacks=generic)
        return stages

    base = {"jmax": section["jmax"][0]}
    cases = []
    for Lx, static in sorted(discovered):
        case = {"id": f"ladder-2x{Lx}" + ("-static" if static else ""), "lattice": "ladder", "Lx": Lx,
                "static": static, **base, "stages": stages_for(Lx, static)}
        cases.append(_finish_case(case))
    generic = {}
    for name, static in (("ladder", False), ("ladder-static", True)):
        row = {"stages": stages_for(None, static, generic=True), "scope": _ladder_scope(section)}
        row["furthest_stage"], row["stopped_because"] = _furthest(row["stages"])
        generic[name] = row
    return cases, generic


def _ladder_scope(section):
    return {"jmax": section["jmax"], "legs": section["legs"], "min_Lx": section["min_Lx"],
            "boundary": section["boundary"], "not_covered": section["not_covered"]}


def _plaquette_cases(reader, clone, section):
    cases = []
    for rule_case in section["cases"]:
        table_path = os.path.join(clone, rule_case["gate_table"])
        if not os.path.isfile(table_path):
            continue
        rows = _pointer(reader.doc(table_path, False), section["rows"])
        if not isinstance(rows, list):
            raise RulesError(f"{table_path}: {section['rows']} is not a list")
        final, other = [], []
        for row in rows:
            item = {"name": row[section["name_field"]], "model": row.get(section["model_field"])}
            if row.get(section["status_field"]) == section["final_status"]:
                final.append(item)
            else:
                other.append({**item, "status": row.get(section["status_field"])})
        subst = {"gate_table": rule_case["gate_table"]}
        stages = {}
        for number in STAGES:
            spec = section["stages"][number]
            hits = []
            for rule in spec.get("evidence", []):
                if rule.get("for_each") == "encoding":
                    for item in final:
                        found = _collect(reader, clone, rule, {**subst, "encoding": item["name"]})
                        hits += [ev for _, _, ev in found]
                        item.setdefault("evidence_counts", {})[f"stage{number}:{rule['id']}"] = len(found)
                else:
                    hits += [ev for _, _, ev in _collect(reader, clone, rule, subst)]
            stages[number] = _stage_entry(spec, hits, None, ())
        case = {"id": f"plaquette-jmax{rule_case['jmax']}", "lattice": "plaquette", "Lx": None, "static": False,
                "jmax": rule_case["jmax"], "encodings": final, "other_rows": other, "stages": stages}
        cases.append(_finish_case(case))
    return cases


def _registered_tasks(root):
    names = set()
    for path in sorted(glob.glob(os.path.join(root, "projects", "*", "registry", "*.json"))):
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        names |= {task["name"] for task in doc.get("tasks", [])}
    return sorted(names)


def generate(project_root, clones=None):
    """The coverage table computed from the rules of every project and the files of the clones.

    ``clones`` maps repository name to clone folder (default ``<project_root>/work/<repo>``).  Returns
    ``{"schema", "sources": {repo: {"path", "commit"}}, "cases": [...], "generic": {...}}`` with the case and
    stage shape of plan section 4; evidence paths are relative to the project root."""
    root = os.path.abspath(str(project_root))
    rule_files = sorted(glob.glob(os.path.join(root, "projects", "*", "coverage_rules.json")))
    if not rule_files:
        raise RulesError(f"no projects/*/coverage_rules.json under {root}")
    registered = _registered_tasks(root)
    sources, ladder_cases, plaquette_cases = {}, [], []
    generic = {"registered_tasks": registered, "scope": {}}
    for rule_file in rule_files:
        with open(rule_file, encoding="utf-8") as fh:
            rules = json.load(fh)
        if rules.get("schema") != 1:
            raise RulesError(f"{rule_file}: unsupported schema {rules.get('schema')!r}")
        repo = rules["repo"]
        clone = os.path.abspath(str((clones or {}).get(repo, os.path.join(root, "work", repo))))
        sources[repo] = {"path": os.path.relpath(clone, root), "commit": _clone_commit(clone),
                         "rules": os.path.relpath(rule_file, root)}
        reader = _Reader(root, clone, rules.get("never_evidence", []))
        if "ladder" in rules:
            cases, rows = _ladder_cases(reader, clone, rules["ladder"], registered)
            ladder_cases += cases
            generic.update(rows)
        if "plaquette" in rules:
            plaquette_cases += _plaquette_cases(reader, clone, rules["plaquette"])
            generic["plaquette"] = {"scope": {"not_covered": rules["plaquette"]["not_covered"]}}
        if "not_covered_other" in rules:
            generic["scope"].update(rules["not_covered_other"])
    ladder_cases.sort(key=lambda c: (c["Lx"], c["static"]))
    plaquette_cases.sort(key=lambda c: c["jmax"])
    return {"schema": 1, "sources": sources, "cases": ladder_cases + plaquette_cases, "generic": generic}


# ------------------------------------------------------------------------------------------------- lookup
def _validate(request):
    if not isinstance(request, dict):
        raise RequestError("a request is a JSON object")
    unknown = sorted(set(request) - set(REQUEST_FIELDS))
    if unknown:
        raise RequestError(f"unknown request field(s): {unknown}; allowed: {list(REQUEST_FIELDS)}")
    if not isinstance(request.get("lattice"), str) or not request["lattice"]:
        raise RequestError("field 'lattice' (text) is required")
    if not _is_number(request.get("jmax")):
        raise RequestError("field 'jmax' (number) is required")
    for name in ("Lx", "Ly"):
        if name in request and not _is_int(request[name]):
            raise RequestError(f"field {name!r} must be an integer, got {request[name]!r}")
    for name in ("g2", "m"):
        if name in request and not _is_number(request[name]):
            raise RequestError(f"field {name!r} must be a number, got {request[name]!r}")
    if "boundary" in request and not isinstance(request["boundary"], str):
        raise RequestError("field 'boundary' must be text")
    if "quarks" in request and not isinstance(request["quarks"], bool):
        raise RequestError("field 'quarks' must be true or false")
    if "static_sites" in request:
        sites = request["static_sites"]
        if not isinstance(sites, list) or not all(_is_int(s) for s in sites) or len(set(sites)) != len(sites):
            raise RequestError("field 'static_sites' must be a list of distinct integer site numbers")
    if request["lattice"] == "ladder":
        if "Lx" not in request:
            raise RequestError("a ladder request needs the integer field 'Lx'")
        if "g2" not in request:
            raise RequestError("a ladder request needs the number field 'g2'")


def _not_covered(*reasons):
    return {"covered": False, "answer": "not covered yet", "furthest_stage": None, "stopped_because": reasons[0],
            "missing": [{"stage": None, "what": r} for r in reasons], "stages": {}, "evidence": []}


def _same(a, b):
    return compare.numbers_equal(a, b)


def _filter_coupling(stages, request, couplings):
    """Keep only evidence made at the requested g2 (and m, when both are known); see METHODS section 7."""
    g2 = float(request["g2"])
    out = {}
    for number, entry in stages.items():
        entry = json.loads(json.dumps(entry))
        out[number] = entry
        if not entry.get("coupling"):
            continue
        tagged = [e for e in entry["evidence"] if "g2" in e.get("params", {})]
        known = sorted({e["params"]["g2"] for e in tagged})
        if entry["state"] == "stored" and tagged:
            keep = [e for e in tagged if _same(e["params"]["g2"], g2)
                    and ("m" not in request or "m" not in e["params"] or _same(e["params"]["m"], request["m"]))]
            if not keep:
                entry.update(state="missing", evidence=[], n_files=0,
                             why=f"stored files exist only at g2 = {known}; another coupling needs a rebuild "
                                 f"and a new exact check")
                entry.pop("note", None)
            else:
                entry["evidence"] = keep + [e for e in entry["evidence"] if e not in tagged]
                entry["n_files"] = len(entry["evidence"])
        elif entry["state"] == "stored":
            entry["coupling_note"] = "these files do not record (g2, m); that they match the requested coupling is not checked"
        elif entry["state"] == "runnable" and couplings and not any(c["g2"] is not None and _same(c["g2"], g2)
                                                                    for c in couplings):
            entry.update(state="missing", why=f"the registered small gates run at the stored coupling only "
                                              f"(g2 = {sorted({c['g2'] for c in couplings})}), not at g2 = {g2}")
    return out


def _generic_stages(row, Lx, registered):
    stages = {}
    for number, entry in row["stages"].items():
        entry = json.loads(json.dumps(entry))
        fallbacks = entry.pop("fallbacks", None)
        if fallbacks and entry["state"] != "stored":
            chosen = next((f for f in fallbacks if _applicable(f.get("when"), Lx, registered)), None)
            if chosen is not None:
                entry.update(state=chosen["state"], why=chosen["why"])
        stages[number] = entry
    return stages


def lookup(table, request):
    """Answer one request: furthest stage reached and why it stopped, or ``not covered yet`` and what is missing.

    ``answer = {"covered", "answer", "furthest_stage", "stopped_because", "missing": [{"stage", "what"}],
    "stages", "evidence", "encodings"?}``.  Raises ``RequestError`` for a malformed request."""
    _validate(request)
    generic = table["generic"]
    lattice, jmax = request["lattice"], float(request["jmax"])
    if request.get("boundary", "open") != "open":
        scope = (generic.get("ladder") or generic.get("plaquette"))["scope"]["not_covered"]
        return _not_covered(scope.get("boundary", "only open boundaries are covered"))
    if lattice == "ladder":
        scope = generic["ladder"]["scope"]
        Lx = request["Lx"]
        if "Ly" in request and request["Ly"] != scope["legs"]:
            return _not_covered(scope["not_covered"]["legs"])
        if Lx < scope["min_Lx"]:
            return _not_covered(scope["not_covered"]["Lx"])
        if not any(_same(jmax, j) for j in scope["jmax"]):
            return _not_covered(scope["not_covered"]["jmax"])
        if request.get("quarks") is False:
            return _not_covered(scope["not_covered"]["quarks"])
        sites = request.get("static_sites", [])
        if any(s < 0 or s >= 2 * Lx for s in sites):
            raise RequestError(f"static_sites must be site numbers 0..{2 * Lx - 1} of a 2x{Lx} ladder")
        static = bool(sites)
        case = next((c for c in table["cases"] if c["lattice"] == "ladder" and c["Lx"] == Lx
                     and c["static"] == static), None)
        if case is not None:
            stages, couplings = case["stages"], case["couplings"]
        else:
            stages = _generic_stages(generic["ladder-static" if static else "ladder"], Lx, generic["registered_tasks"])
            couplings = []
        stages = _filter_coupling(stages, request, couplings)
        extra = {}
    elif lattice == "plaquette":
        scope = generic["plaquette"]["scope"]["not_covered"]
        if request.get("quarks") or request.get("static_sites"):
            return _not_covered(scope["quarks"])
        case = next((c for c in table["cases"] if c["lattice"] == "plaquette" and _same(c["jmax"], jmax)), None)
        if case is None:
            have = sorted(c["jmax"] for c in table["cases"] if c["lattice"] == "plaquette")
            return _not_covered(f"{scope['jmax']} (j_max = {jmax} requested; stored: {have})")
        stages = json.loads(json.dumps(case["stages"]))
        extra = {"encodings": case["encodings"], "other_rows": case["other_rows"]}
    else:
        return _not_covered(f"lattice {lattice!r}: {generic['scope']['lattice']}")
    far, why = _furthest(stages)
    missing = [{"stage": int(n), "what": stages[n]["why"]} for n in STAGES if stages[n]["state"] in ("missing", "needs-owner")]
    evidence = [e for n in STAGES for e in stages[n]["evidence"]]
    return {"covered": True, "answer": "covered", "furthest_stage": far, "stopped_because": why, "missing": missing,
            "stages": stages, "evidence": evidence, **extra}


# ------------------------------------------------------------------------------------------------- output files
_ABBREVIATION = {"stored": "S", "runnable": "R", "needs-owner": "O", "missing": "-", "optional": "opt",
                 "not-applicable": "n/a"}


def _evidence_text(entry):
    """Evidence of a stored stage for the Markdown table: one line per folder (file count, first file, hash prefix)."""
    groups = {}
    for ev in entry["evidence"]:
        groups.setdefault(os.path.dirname(ev["path"]), []).append(ev)
    lines = []
    for folder, items in list(groups.items())[:MD_EVIDENCE_SHOWN]:
        first = items[0]
        name = os.path.basename(first["path"]) + (f" key `{first['key']}`" if "key" in first else "")
        params = f" {first['params']}" if first.get("params") else ""
        lines.append(f"`{folder}/` {len(items)} item(s) (first `{name}` `{first['sha256'][:12]}`{params})")
    if len(groups) > MD_EVIDENCE_SHOWN:
        lines.append(f"(+{len(groups) - MD_EVIDENCE_SHOWN} more folders; all paths in coverage.json)")
    if entry.get("note"):
        lines.append(f"note: {entry['note']}")
    return "<br>".join(lines)


def render_markdown(table):
    """The coverage table as Markdown (deterministic: the same table gives the same text)."""
    out = ["# Coverage table (generated)", "",
           "Generated by `conductor.py coverage` from the files of the two clones; do not edit by hand. "
           "A stage is `S` stored (result files exist, evidence listed), `R` runnable (a registered task fits the "
           "limits), `O` needs the owner (longer run, money or signature), `-` missing, `opt` optional.", "",
           "## Sources", ""]
    for repo, src in sorted(table["sources"].items()):
        out.append(f"- `{repo}`: `{src['path']}` at commit `{src['commit']}`; rules `{src['rules']}`")
    out += ["", "Registered tasks used for `runnable`: " + (", ".join(f"`{t}`" for t in table["generic"]["registered_tasks"])
                                                           or "none"), "", "## Overview", "",
            "| case | " + " | ".join(STAGES) + " | furthest | highest stored | couplings found in the files |",
            "|---|" + "---|" * len(STAGES) + "---|---|---|"]
    for c in table["cases"]:
        cells = " | ".join(_ABBREVIATION[c["stages"][n]["state"]] for n in STAGES)
        pairs = "; ".join(f"g2={p['g2']}, m={p['m']}" for p in c["couplings"]) or "none"
        out.append(f"| {c['id']} | {cells} | {c['furthest_stage']} | {c['highest_stored_stage']} | {pairs} |")
    out += ["", "Furthest stage = the largest n with stages 0..n all stored, runnable, optional or not applicable. "
                "Highest stored = the largest stage with a stored result, even if an earlier stage is missing "
                "(static charges: only the exact reference, stage 7).", ""]
    for c in table["cases"]:
        out += [f"## {c['id']}", "", f"- furthest stage: {c['furthest_stage']}", f"- stopped because: {c['stopped_because']}"]
        if c["lattice"] == "plaquette":
            out.append("- encodings (status final): " + ", ".join(f"`{e['name']}` ({e['model']})" for e in c["encodings"]))
            if c["other_rows"]:
                out.append("- other rows of the gate table: " + ", ".join(f"`{e['name']}` ({e['status']})" for e in c["other_rows"]))
        out += ["", "| stage | state | evidence (path, SHA-256 prefix) or reason |", "|---|---|---|"]
        for n in STAGES:
            e = c["stages"][n]
            if e["state"] == "stored":
                text = _evidence_text(e)
            else:
                text = e["why"]
            out.append(f"| {n} | {e['state']} | {text} |")
        out.append("")
    out += ["## Other ladder sizes and static-charge ladders (generic rows)", "",
            "A ladder size without its own case is answered from these rows (a stage with no stored file takes the "
            "fallback of the rule; `lookup` applies the size, e.g. runnable only for Lx up to the rule's limit).", ""]
    for name in ("ladder", "ladder-static"):
        row = table["generic"].get(name)
        if row:
            out += [f"### {name}", "", "| stage | state | reason or evidence |", "|---|---|---|"]
            for n in STAGES:
                e = row["stages"][n]
                text = e.get("why") or ", ".join(f"`{x['path']}`" for x in e["evidence"][:MD_EVIDENCE_SHOWN])
                out.append(f"| {n} | {e['state']} | {text} |")
            out.append("")
    scope = table["generic"].get("ladder", {}).get("scope", {})
    out += ["## Not covered yet (answer `not covered yet` and name what is missing)", ""]
    for key, text in sorted(scope.get("not_covered", {}).items()):
        out.append(f"- ladder, {key}: {text}")
    for key, text in sorted(table["generic"].get("plaquette", {}).get("scope", {}).get("not_covered", {}).items()):
        out.append(f"- plaquette, {key}: {text}")
    for key, text in sorted(table["generic"]["scope"].items()):
        out.append(f"- {key}: {text}")
    out.append("")
    return "\n".join(out)


def write_outputs(table, out_dir):
    """Write ``coverage.json`` and ``coverage.md`` into ``out_dir``; returns their paths."""
    os.makedirs(out_dir, exist_ok=True)
    paths = {}
    for name, text in (("coverage.json", json.dumps(table, indent=1) + "\n"), ("coverage.md", render_markdown(table))):
        paths[name] = os.path.join(out_dir, name)
        with open(paths[name], "w", encoding="utf-8") as fh:
            fh.write(text)
    return paths
