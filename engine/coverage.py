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
  made at the requested ``g2``.  ``inherit_coupling_from``: stage number whose evidence carries the coupling for
  files that record none (they were built from those files); at another ``g2`` the stage becomes ``missing``.
* ``kind: "json-items"``: glob of one index file, ``object`` = JSON Pointer of a list of items; each item names a
  result file (``file_pointer``) and the case (``item_case``: ``pointer`` and ``regex`` with group ``Lx``);
  ``result_nonempty`` lists JSON Pointers into the *named result file* (``""`` = the whole document) that must be
  a non-empty object, list or text; evidence = the named files that exist, parse, and pass.  A file that does not
  parse is an error (``ValueError``), never skipped silently.
* ``ladder.static.placements``: ``[{"Lx", "sites", "key_contains", "source": {"file", "contains"}}]`` - the static
  charge placements for which a reference is stored.  A placement counts only if ``source.file`` (in the clone)
  contains every text in ``source.contains`` and matches every regular expression in ``source.matches`` (these tie
  the site pair to the reference key); its evidence is the stage-7 records whose key contains ``key_contains``.
* ``plaquette.archive_folders_field``: row field (a mapping) whose keys are the archive folders of an encoding
  (default: the encoding's own name); rules with ``for_each: "encoding"`` glob once per folder (``{folder}``).
"""
import fnmatch
import glob
import gzip
import hashlib
import json
import math
import os
import re
import subprocess

from . import compare
from .stages import encoding

GENERATOR_PATH = "engine/coverage.py"
STAGES = [str(i) for i in range(14)]
STATES = ("stored", "runnable", "needs-owner", "missing", "optional", "not-applicable")
PASSING = ("stored", "runnable", "optional", "not-applicable")
REQUEST_FIELDS = ("lattice", "jmax", "Lx", "g2", "m", "static_sites", "boundary", "Ly", "quarks", "theory",
                  "observable", "stop_after")
DEFAULT_THEORY = "kogut-susskind"        # the only theory with stored circuits and gates in milestone 2
DEFAULT_OBSERVABLE = "ground_state_energy"
MAX_STAGE_NUMBER = 13
MAX_SIZE = 1000                         # a request with Lx or Ly above this is malformed, not out of scope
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


def _applicable(when, Lx, registered, capabilities=()):
    """Does the ``when`` clause of a fallback hold?  An unknown ``Lx`` never satisfies ``max_Lx``.  ``capability``
    names something the generator found to be possible (``encoding-extrapolation``: the count tables of all measured
    ladder sizes have one common best encoding)."""
    if not when:
        return True
    if "capability" in when and when["capability"] not in capabilities:
        return False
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
        self._tracked = None

    def is_tracked(self, path):
        """Is ``path`` part of the commit of the clone?  (False where the clone is not a git repository of its own:
        nothing there belongs to a commit.)  One ``git ls-files`` per clone."""
        if self._tracked is None:
            self._tracked = set()
            if _clone_commit(self.clones) is not None:
                listing = subprocess.run(["git", "-C", self.clones, "ls-files", "-z"], capture_output=True, text=True,
                                         env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"})
                if listing.returncode == 0:
                    self._tracked = {name for name in listing.stdout.split("\0") if name}
        return os.path.relpath(path, self.clones) in self._tracked

    def doc(self, path, gzipped, keep=True):
        if not keep:
            return self._read(path, gzipped)
        if path not in self.docs:
            self.docs[path] = self._read(path, gzipped)
        return self.docs[path]

    @staticmethod
    def _read(path, gzipped):
        opener = gzip.open if gzipped else open
        try:
            with opener(path, "rt", encoding="utf-8") as fh:
                return json.load(fh)
        except (ValueError, OSError, EOFError) as exc:
            raise ValueError(f"coverage: cannot read JSON from {path}: {exc}") from exc

    def evidence(self, path, **extra):
        if path not in self.hashes:
            self.hashes[path] = _sha256(path)
        entry = {"path": os.path.relpath(path, self.root), "sha256": self.hashes[path]}
        entry.update({k: v for k, v in extra.items() if v})
        entry["tracked"] = self.is_tracked(path)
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


def _nonempty(value):
    return isinstance(value, (dict, list, str)) and len(value) > 0


def _collect(reader, clone, rule, subst):
    """Apply one evidence rule: list of (Lx or None, static or None, evidence entry); ``None`` = every case."""
    pattern = rule["glob"].format(**subst)
    hits = []
    if rule["kind"] == "files":
        for path in reader.files(clone, pattern):
            rel = os.path.relpath(path, clone)
            case = rule["case"]
            if rule.get("require"):                  # the file counts only if it says so (e.g. a passed verification)
                need = rule["require"]
                if _pointer(reader.doc(path, rule.get("gzip", False), keep=False), need["pointer"]) != need["equals"]:
                    continue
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
    elif rule["kind"] == "header-listed-files":
        # files named in the header of each matching file (``list_pointer``, paths relative to the folder
        # ``relative_to`` of the matching file); the named files that exist are the evidence, and the coupling is
        # read from the header that names them
        for path in reader.files(clone, pattern):
            doc = reader.doc(path, rule.get("gzip", False))
            label = _pointer(doc, rule["case"]["pointer"])
            names = _pointer(doc, rule["list_pointer"])
            match = re.search(rule["case"]["regex"], label) if isinstance(label, str) else None
            if not match or not isinstance(names, list):
                continue
            Lx = int(match.group("Lx"))
            base = os.path.normpath(os.path.join(os.path.dirname(path), rule["relative_to"]))
            params = reader.params(clone, doc, rule.get("params"), Lx) if rule.get("params") else {}
            for name in names:
                target = os.path.normpath(os.path.join(base, name)) if isinstance(name, str) else None
                if target and os.path.isfile(target) and os.path.commonpath([clone, target]) == clone \
                        and not any(fnmatch.fnmatch(os.path.relpath(target, clone), b) for b in reader.never):
                    hits.append((Lx, False, reader.evidence(target, params=params, rule=rule["id"],
                                                            note=rule.get("note"))))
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
    elif rule["kind"] == "json-items":
        seen = set()
        for path in reader.files(clone, pattern):
            items = _pointer(reader.doc(path, rule.get("gzip", False)), rule["object"])
            if not isinstance(items, list):
                continue
            for item in items:
                label = _pointer(item, rule["item_case"]["pointer"])
                target = _pointer(item, rule["file_pointer"])
                if not isinstance(label, str) or not isinstance(target, str):
                    continue
                match = re.search(rule["item_case"]["regex"], label)
                if not match:
                    continue
                result = os.path.join(clone, target)
                rel = os.path.relpath(result, clone)
                if result in seen or not os.path.isfile(result) or any(fnmatch.fnmatch(rel, b) for b in reader.never):
                    continue
                if rule.get("result_nonempty") is not None:
                    content = reader.doc(result, rule.get("gzip", False), keep=False)
                    if not all(_nonempty(_pointer(content, q)) for q in rule["result_nonempty"]):
                        continue
                seen.add(result)
                hits.append((int(match.group("Lx")), False, reader.evidence(result, rule=rule["id"], note=rule.get("note"))))
    else:
        raise RulesError(f"rule {rule.get('id')!r}: unknown kind {rule['kind']!r}")
    return hits


def _case_specific(spec):
    """False if every file the stage's rule points at is shared by all cases (``case: "any"`` and no placeholder in
    the glob, e.g. the compression manual of stage 2), else True."""
    rules = spec.get("evidence", [])
    return not (rules and all(r.get("case") == "any" and "{" not in r["glob"] for r in rules))


def _stage_entry(spec, hits, Lx, registered, blocked=None, keep_fallbacks=False, capabilities=()):
    """The entry of one stage of one case from its evidence ``hits`` (a list of evidence entries)."""
    entry = {"coupling": bool(spec.get("coupling", False)), "case_specific": _case_specific(spec)}
    if spec.get("inherit_coupling_from"):
        entry["inherit_coupling_from"] = spec["inherit_coupling_from"]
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
        chosen = next((f for f in fallbacks if _applicable(f.get("when"), Lx, registered, capabilities)), None)
        if chosen is None:
            raise RulesError(f"stage {spec.get('title')!r}: no applicable fallback for Lx={Lx}")
        entry.update(state=chosen["state"], evidence=[], why=chosen["why"])
        if chosen.get("basis"):
            entry["basis"] = chosen["basis"]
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


def _gap_info(stages, furthest):
    """(highest stored stage, stored stages beyond the first gap, one plain sentence)."""
    stored = [int(n) for n in STAGES if stages[n]["state"] == "stored"]
    beyond = [n for n in stored if furthest is None or n > furthest]
    text = ("stored beyond the gap: stages " + ", ".join(map(str, beyond))) if beyond else "stored beyond the gap: none"
    return (max(stored) if stored else None), beyond, text


def _finish_case(case):
    case["furthest_stage"], case["stopped_because"] = _furthest(case["stages"])
    case["highest_stored_stage"], case["stored_beyond_gap"], _ = _gap_info(case["stages"], case["furthest_stage"])
    specific = [int(n) for n in STAGES if case["stages"][n]["state"] == "stored" and case["stages"][n]["case_specific"]]
    case["highest_case_specific_stored_stage"] = max(specific) if specific else None
    case["couplings"] = _couplings(case["stages"])
    return case


def _ladder_cases(reader, clone, section, registered, capabilities=()):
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
            stages[number] = _stage_entry(spec, mine, Lx, registered, blocked, keep_fallbacks=generic,
                                          capabilities=capabilities)
        return stages

    base = {"jmax": section["jmax"][0]}
    placements = _valid_placements(clone, static_rule.get("placements", []))
    cases = []
    for Lx, static in sorted(discovered):
        case = {"id": f"ladder-2x{Lx}" + ("-static" if static else ""), "lattice": "ladder", "Lx": Lx,
                "static": static, **base, "stages": stages_for(Lx, static)}
        if static:
            case["static_placements"] = [
                {"sites": p["sites"], "key_contains": p["key_contains"], "source": p["source"]["file"]}
                for p in placements if p["Lx"] == Lx
                and any(p["key_contains"] in e.get("key", "") for e in case["stages"]["7"]["evidence"])]
        cases.append(_finish_case(case))
    generic = {}
    for name, static in (("ladder", False), ("ladder-static", True)):
        row = {"stages": stages_for(None, static, generic=True), "scope": _ladder_scope(section)}
        if static:
            row["placements_required"] = "placements" in static_rule
            row["placements"] = [{"Lx": c["Lx"], "sites": p["sites"]} for c in cases if c["static"]
                                 for p in c["static_placements"]]
        row["furthest_stage"], row["stopped_because"] = _furthest(row["stages"])
        generic[name] = row
    return cases, generic


def _ladder_scope(section):
    scope = {"jmax": section["jmax"], "legs": section["legs"], "min_Lx": section["min_Lx"],
             "boundary": section["boundary"], "not_covered": section["not_covered"]}
    if "beyond_stored_note" in section:
        scope["beyond_stored_note"] = section["beyond_stored_note"]
    return scope


def _valid_placements(clone, placements):
    """The rule's static placements whose source file in the clone really contains the quoted text."""
    valid = []
    for p in placements:
        path = os.path.join(clone, p["source"]["file"])
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            quotes = p["source"].get("contains", [])
            quotes = [quotes] if isinstance(quotes, str) else quotes
            if all(q in text for q in quotes) and all(re.search(m, text) for m in p["source"].get("matches", [])):
                valid.append(p)
    return valid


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
        prefix = section.get("theory_model_prefix", {}).get(DEFAULT_THEORY)
        folders_field = section.get("archive_folders_field")
        for row in rows:
            item = {"name": row[section["name_field"]], "model": row.get(section["model_field"]),
                    "block": row.get("block"), "comparable_with": row.get("comparable_with"),
                    "same_theory": None if prefix is None else str(row.get(section["model_field"]) or "").startswith(prefix)}
            mapping = row.get(folders_field) if folders_field else None
            item["archive_folders"] = sorted(mapping) if isinstance(mapping, dict) and mapping else [item["name"]]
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
                        count = 0
                        for folder in item["archive_folders"]:
                            found = _collect(reader, clone, rule, {**subst, "encoding": item["name"], "folder": folder})
                            hits += [ev for _, _, ev in found]
                            count += len(found)
                        item.setdefault("evidence_counts", {})[f"stage{number}:{rule['id']}"] = count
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


def _construction(spec, cases):
    """The construction rule of the ladder rules with the couplings at which the pieces exist: the ``(g2, m)`` pairs
    found in the pieces' stage of *every* source case (a ladder is placed from the pieces of all of them)."""
    pairs = None
    for case_id in spec["source_cases"]:
        case = next((c for c in cases if c["id"] == case_id), None)
        found = {(e["params"].get("g2"), e["params"].get("m"))
                 for e in (case["stages"][spec["pieces_stage"]]["evidence"] if case else []) if e.get("params")}
        pairs = found if pairs is None else pairs & found
    ordered = sorted(pairs or (), key=lambda p: (p[0] or 0, p[1] or 0))
    return {**spec, "couplings": [{"g2": g, **({} if m is None else {"m": m})} for g, m in ordered]}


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
    generic = {"registered_tasks": registered, "capabilities": [], "scope": {}}
    for rule_file in rule_files:
        with open(rule_file, encoding="utf-8") as fh:
            rules = json.load(fh)
        if rules.get("schema") != 1:
            raise RulesError(f"{rule_file}: unsupported schema {rules.get('schema')!r}")
        repo = rules["repo"]
        clone = os.path.abspath(str((clones or {}).get(repo, os.path.join(root, "work", repo))))
        sources[repo] = {"path": os.path.relpath(clone, root), "commit": _clone_commit(clone),
                         "rules": os.path.relpath(rule_file, root), "rules_sha256": _sha256(rule_file)}
        reader = _Reader(root, clone, rules.get("never_evidence", []))
        if "ladder" in rules:
            capabilities = []
            if encoding.can_extrapolate(clone, rules["ladder"], root):
                capabilities.append("encoding-extrapolation")
            generic["capabilities"] = sorted(set(generic.get("capabilities", [])) | set(capabilities))
            cases, rows = _ladder_cases(reader, clone, rules["ladder"], registered, capabilities)
            ladder_cases += cases
            generic.update(rows)
            if "construction" in rules["ladder"]:
                generic["construction"] = _construction(rules["ladder"]["construction"], cases)
        if "plaquette" in rules:
            plaquette_cases += _plaquette_cases(reader, clone, rules["plaquette"])
            generic["plaquette"] = {"scope": {"not_covered": rules["plaquette"]["not_covered"]}}
        if "not_covered_other" in rules:
            generic["scope"].update(rules["not_covered_other"])
    ladder_cases.sort(key=lambda c: (c["Lx"], c["static"]))
    plaquette_cases.sort(key=lambda c: c["jmax"])
    return {"schema": 1, "sources": sources, "generator": {"path": GENERATOR_PATH, "sha256": _sha256(__file__)},
            "cases": ladder_cases + plaquette_cases, "generic": generic}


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
        if name in request and request[name] > MAX_SIZE:
            raise RequestError(f"field {name!r} = {request[name]} is absurd (more than {MAX_SIZE})")
    for name in ("g2", "m", "jmax"):
        if name in request and not _is_number(request[name]):
            raise RequestError(f"field {name!r} must be a number, got {request[name]!r}")
        if name in request and not math.isfinite(request[name]):
            raise RequestError(f"field {name!r} must be a finite number, got {request[name]!r}")
    if "g2" in request and request["g2"] <= 0:
        raise RequestError(f"field 'g2' must be positive, got {request['g2']!r}")
    if "boundary" in request and not isinstance(request["boundary"], str):
        raise RequestError("field 'boundary' must be text")
    if "quarks" in request and not isinstance(request["quarks"], bool):
        raise RequestError("field 'quarks' must be true or false")
    for name in ("theory", "observable"):
        if name in request and not (isinstance(request[name], str) and request[name]):
            raise RequestError(f"field {name!r} must be text")
    if "stop_after" in request and not (_is_int(request["stop_after"]) and 0 <= request["stop_after"] <= MAX_STAGE_NUMBER):
        raise RequestError(f"field 'stop_after' must be an integer 0..{MAX_STAGE_NUMBER}, got {request['stop_after']!r}")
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


def _matches(params, request):
    """Do evidence parameters ``params`` agree with the requested g2 (and m, when both sides know it)?"""
    return (_same(params["g2"], float(request["g2"]))
            and ("m" not in request or "m" not in params or _same(params["m"], request["m"])))


def _filter_coupling(stages, request):
    """Keep only evidence made at the requested coupling (METHODS section 7).

    Evidence with a coupling read from its file is kept or dropped by that value.  Stages whose files record no
    coupling but name ``inherit_coupling_from`` take the coupling of that stage's evidence: at another ``g2`` they
    become ``missing``; otherwise a note says the coupling is inherited and not read from the file."""
    out = {}
    for number, entry in stages.items():
        entry = json.loads(json.dumps(entry))
        out[number] = entry
        if not entry.get("coupling"):
            continue
        tagged = [e for e in entry["evidence"] if "g2" in e.get("params", {})]
        source = entry.get("inherit_coupling_from")
        if entry["state"] == "stored" and tagged:
            keep = [e for e in tagged if _matches(e["params"], request)]
            if not keep:
                known = sorted({e["params"]["g2"] for e in tagged})
                entry.update(state="missing", evidence=[], n_files=0,
                             why=f"stored files exist only at g2 = {known}; another coupling needs a rebuild "
                                 f"and a new exact check")
                entry.pop("note", None)
            else:
                entry["evidence"] = keep + [e for e in entry["evidence"] if e not in tagged]
                entry["n_files"] = len(entry["evidence"])
        elif entry["state"] in ("stored", "runnable") and source:
            carriers = [e["params"] for e in stages[source]["evidence"] if "g2" in e.get("params", {})]
            known = sorted({c["g2"] for c in carriers})
            if carriers and not any(_matches(c, request) for c in carriers):
                entry.update(state="missing", evidence=[], n_files=0,
                             why=f"the files of this stage record no coupling; they were built from the stage {source} "
                                 f"circuits, which exist only at g2 = {known}")
                entry.pop("note", None)
            elif carriers:
                entry["coupling_note"] = (f"these files record no (g2, m); the coupling g2 = {known} is inherited "
                                          f"from the stage {source} circuits they were built from")
            elif entry["state"] == "stored":
                entry["coupling_note"] = "these files do not record (g2, m); that they match the requested coupling is not checked"
        elif entry["state"] == "stored":
            entry["coupling_note"] = "these files do not record (g2, m); that they match the requested coupling is not checked"
    return out


def _describe_placements(placements):
    return "; ".join(f"2x{p['Lx']} sites {p['sites']}" for p in placements) or "none"


def _filter_placement(stages, sites, case, row):
    """Static charges: stage 7 stays stored only for a placement whose reference is stored (rules ``placements``)."""
    entry = stages["7"]
    if not row.get("placements_required"):
        return
    if case is not None and entry["state"] == "stored":
        match = next((p for p in case["static_placements"] if sorted(p["sites"]) == sorted(sites)), None)
        if match is not None:
            entry["evidence"] = [e for e in entry["evidence"] if match["key_contains"] in e.get("key", "")]
            entry["n_files"] = len(entry["evidence"])
            entry.pop("note", None)
            return
    shown = f"stored static-charge references are for the placements: {_describe_placements(row['placements'])}"
    if entry["state"] == "stored":
        entry.update(state="missing", evidence=[], n_files=0, why=f"{shown}; static_sites {sorted(sites)} are not among them")
        entry.pop("note", None)
    else:
        entry["why"] = f"{entry.get('why', '')} ({shown})"


def _generic_stages(row, Lx, registered, capabilities=()):
    stages = {}
    for number, entry in row["stages"].items():
        entry = json.loads(json.dumps(entry))
        fallbacks = entry.pop("fallbacks", None)
        if fallbacks and entry["state"] != "stored":
            chosen = next((f for f in fallbacks if _applicable(f.get("when"), Lx, registered, capabilities)), None)
            if chosen is not None:
                entry.update(state=chosen["state"], why=chosen["why"])
                if chosen.get("basis"):
                    entry["basis"] = chosen["basis"]
        stages[number] = entry
    return stages


def _constructed(rule, Lx, request):
    """The construction facts if a ladder of length ``Lx`` without stored case is built by the term map rule at the
    requested coupling (the one of the stored pieces), else None."""
    if not rule or Lx < rule["min_Lx"] or not any(_matches(c, request) for c in rule["couplings"]):
        return None
    return {"rule": rule["rule"], "verified": rule["verified"], "stage_text": rule["stages"],
            "local_check": "available" if Lx <= rule["local_check_max_Lx"] else "not available"}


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
    if request.get("theory", DEFAULT_THEORY) != DEFAULT_THEORY:
        return _not_covered(f"theory {request['theory']!r} is not covered yet: only {DEFAULT_THEORY!r} has stored "
                            f"circuits, gates and counts in milestone 2")
    if request.get("observable", DEFAULT_OBSERVABLE) != DEFAULT_OBSERVABLE:
        return _not_covered(f"observable {request['observable']!r} is not covered yet: only {DEFAULT_OBSERVABLE!r} "
                            f"is computed by the pipeline in milestone 2")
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
        row = generic["ladder-static" if static else "ladder"]
        stages = case["stages"] if case is not None else _generic_stages(row, Lx, generic["registered_tasks"], generic.get("capabilities", ()))
        stages = _filter_coupling(stages, request)
        if static:
            _filter_placement(stages, sites, case, row)
        extra = {"ignored_fields": []}
        prefix = "" if (case is not None or static) else scope.get("beyond_stored_note", "") + " "
        built = None if (case is not None or static) else _constructed(generic.get("construction"), Lx, request)
        if built is not None:
            for number, text in built["stage_text"].items():
                entry = stages[number]
                entry.update(state="runnable", basis="constructed", evidence=[], n_files=0,
                             why=f"{text} (2x{Lx})")
                entry.pop("note", None)
            stages["3"]["local_check"] = built["local_check"]
            stages["3"]["why"] += f"; local term check: {built['local_check']}"
            extra["constructed"] = {"rule": built["rule"], "verified": built["verified"],
                                    "local_check": built["local_check"]}
            prefix = ""
    elif lattice == "plaquette":
        scope = generic["plaquette"]["scope"]["not_covered"]
        if request.get("quarks") or request.get("static_sites"):
            return _not_covered(scope["quarks"])
        case = next((c for c in table["cases"] if c["lattice"] == "plaquette" and _same(c["jmax"], jmax)), None)
        if case is None:
            have = sorted(c["jmax"] for c in table["cases"] if c["lattice"] == "plaquette")
            return _not_covered(f"{scope['jmax']} (j_max = {jmax} requested; stored: {have})")
        stages = json.loads(json.dumps(case["stages"]))
        extra = {"encodings": case["encodings"], "other_rows": case["other_rows"],
                 "ignored_fields": ["g2"] if "g2" in request else []}
    else:
        return _not_covered(f"lattice {lattice!r}: {generic['scope']['lattice']}")
    if lattice == "plaquette":
        prefix = ""
    far, why = _furthest(stages)
    highest, beyond, beyond_text = _gap_info(stages, far)
    missing = [{"stage": int(n), "what": stages[n]["why"]} for n in STAGES if stages[n]["state"] in ("missing", "needs-owner")]
    evidence = [e for n in STAGES for e in stages[n]["evidence"]]
    return {"covered": True, "answer": "covered", "furthest_stage": far, "stopped_because": prefix + why,
            "highest_stored_stage": highest, "stored_beyond_gap": beyond, "stored_beyond_gap_text": beyond_text,
            "missing": missing, "stages": stages, "evidence": evidence, **extra}


def load_request(path):
    """Read a request file; a repeated key (at any depth) is refused with ``RequestError`` naming the key."""
    def no_repeats(pairs):
        keys = [k for k, _ in pairs]
        for k in keys:
            if keys.count(k) > 1:
                raise RequestError(f"repeated key {k!r} in the request")
        return dict(pairs)
    with open(path, encoding="utf-8") as fh:
        return json.load(fh, object_pairs_hook=no_repeats)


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
        out.append(f"- `{repo}`: `{src['path']}` at commit `{src['commit']}`; rules `{src['rules']}` "
                   f"(SHA-256 `{src['rules_sha256'][:12]}`)")
    if table.get("generator"):
        out.append(f"- generator: `{table['generator']['path']}` (SHA-256 `{table['generator']['sha256'][:12]}`)")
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
        out += [f"## {c['id']}", "", f"- furthest stage: {c['furthest_stage']}", f"- stopped because: {c['stopped_because']}",
                "- " + _gap_info(c["stages"], c["furthest_stage"])[2]]
        if c.get("static_placements"):
            out.append("- stored static-charge placements: " + "; ".join(str(p["sites"]) for p in c["static_placements"]))
        if c["lattice"] == "plaquette":
            out.append("- encodings (status final): " + ", ".join(
                f"`{e['name']}` ({e['model']}; archive folders {', '.join(e['archive_folders'])})" for e in c["encodings"]))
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
