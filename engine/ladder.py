"""Ladders of any length: geometry, the term map rule, class A counts (docs/METHODS.md section 12).  Standard library
only.

``geometry`` names the terms of a ladder 2 x Lx, ``term_map`` is the rule ``term-map-v1`` (for every term of a long
ladder, the term of the 2x4 ladder, or of the 2x3 ladder, that has the same local matrix), and ``class_a_counts``
adds up the stored two-qubit gate counts of the class A circuits of the source terms.  The counts are read from the
stored table ``report004_tables.json``; nothing is typed in here.  What the sum counts is stated in the output: the
class A term circuits before the clean-up pass of the source study, diagonal group excluded.  It is not a bound on
the count of a finished family, and the savings of the clean-up pass are reported only where a family exists.
"""
import json
import os

from .stages import counts as _counts
from .stages import encoding as _encoding

RULE = "term-map-v1"
MIN_LX_RULE = 3
SOURCE_REPO = "su2qc-skqd"
REPORT004 = "2x4_compression_using_ai_v1/data/report004_tables.json"
WHAT_IS_COUNTED = ("two-qubit gates of the class A term circuits, diagonal group excluded, "
                   "before the clean-up pass")
NOT_VERIFIED = "not verified by a full check"


def _check_length(Lx, minimum):
    if isinstance(Lx, bool) or not isinstance(Lx, int):
        raise ValueError(f"the ladder length Lx must be an integer, got {Lx!r}")
    if Lx < minimum:
        raise ValueError(f"the ladder length Lx must be at least {minimum}, got {Lx}")


def geometry(Lx):
    """Sites, links, plaquettes, qubits and term names of the ladder 2 x Lx (Lx >= 2).

    ``{"Lx", "n_sites", "n_links", "n_plaquettes", "n_qubits", "terms"}``; ``terms`` = ``hop0 .. hop{n_links-1}``
    then ``plaq0 ..``.  Site ``s = 2c + row``; column ``c < Lx-1`` holds ``hop(3c)`` (bottom link), ``hop(3c+1)``
    (rung) and ``hop(3c+2)`` (top link), the last column one rung ``hop(3Lx-3)``; ``plaq(p)`` lies between columns
    ``p`` and ``p+1``.  Qubits: ``8 Lx - 4``."""
    _check_length(Lx, 2)
    links, plaquettes = 3 * Lx - 2, Lx - 1
    return {"Lx": Lx, "n_sites": 2 * Lx, "n_links": links, "n_plaquettes": plaquettes, "n_qubits": 8 * Lx - 4,
            "terms": [f"hop{i}" for i in range(links)] + [f"plaq{i}" for i in range(plaquettes)]}


def _source(Lx, name):
    """(source lattice, source term) of one term of the ladder with Lx >= 3 columns (METHODS section 12)."""
    if name.startswith("plaq"):
        p = int(name[4:])
        return "2x4", "plaq0" if p == 0 else "plaq2" if p == Lx - 2 else "plaq1"
    index = int(name[3:])
    column, place = divmod(index, 3)
    if column == Lx - 1:                                   # the single rung of the last column
        return ("2x4", "hop9") if Lx % 2 == 0 else ("2x3", "hop6")
    if place == 1:                                         # a rung
        if column == 0:
            return "2x4", "hop1"
        return "2x4", "hop4" if column % 2 == 1 else "hop7"
    first, middle, last = ("hop0", "hop3", "hop6") if place == 0 else ("hop2", "hop5", "hop8")
    return "2x4", first if column == 0 else last if column == Lx - 2 else middle


def term_map(Lx):
    """Rule ``term-map-v1``: ``{"Lx", "rule", "terms": {name: {source_lattice, source_term, sign}}}`` for Lx >= 3.

    Every sign is +1, as in the stored maps of 2x5 and 2x6.  ``ValueError`` for Lx < 3: the rule does not hold
    at 2x2."""
    _check_length(Lx, MIN_LX_RULE)
    terms = {}
    for name in geometry(Lx)["terms"]:
        lattice, term = _source(Lx, name)
        terms[name] = {"source_lattice": lattice, "source_term": term, "sign": 1}
    return {"Lx": Lx, "rule": RULE, "terms": terms}


def _stored_costs(clone):
    path = os.path.join(clone, REPORT004)
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        return path, {"2x4": {k: v["A_it6"] for k, v in doc["per_term_2x4"].items()},
                      "2x3": {k: v["A"] for k, v in doc["per_term_2x3"].items()}}
    except (OSError, ValueError, KeyError) as exc:
        raise ValueError(f"ladder: cannot read the class A term counts from {path}: {exc}") from exc


def _sum_over_terms(Lx, costs):
    mapping = term_map(Lx)["terms"]
    per_term = {name: costs[t["source_lattice"]][t["source_term"]] for name, t in mapping.items()}
    return per_term, sum(per_term.values())


def _full_class_a_families(clone, root):
    """``{Lx: fewest two-qubit gates (largest circuit) among the full class A families of 2x Lx}``: families of class
    A that cover the whole range of Krylov steps (no ``kmin``) and are not ``*_operator`` files."""
    rules = next((r for _, r in _encoding._rules(root) if r["repo"] == SOURCE_REPO and "families" in r), None)
    if rules is None:
        raise ValueError(f"ladder: no coverage rules with a 'families' section for {SOURCE_REPO} under {root}")
    found = {}
    for path in _counts.family_paths(clone, rules):
        facts = _counts._family_facts(path)
        if facts["class"] != "A" or facts["has_kmin"] or facts["name"].endswith("_operator"):
            continue
        Lx = int(facts["lattice"].split("x")[1])
        found[Lx] = min(found.get(Lx, facts["n_2q"]["max"]), facts["n_2q"]["max"])
    return found


def class_a_counts(Lx, project_root, clones=None):
    """Two-qubit gates of the class A term circuits of the ladder, read from the stored tables.

    Returns ``{"Lx", "per_term", "sum_over_terms", "per_column_increment", "sources", "basis", "verified",
    "what_is_counted", "cleanup_savings_observed"}`` and ``family_n_2q`` only where a full class A family exists at
    this ``Lx``.  ``basis`` is ``stored`` if such a family exists, else ``constructed`` (and ``verified`` then says
    ``not verified by a full check``).  ``cleanup_savings_observed`` maps ``"<Lx>"`` to ``sum_over_terms`` minus
    the family's count for every ``Lx >= 3`` that has a full class A family; nothing is extrapolated."""
    _check_length(Lx, MIN_LX_RULE)
    root = os.path.abspath(str(project_root))
    clone = os.path.abspath(str((clones or {}).get(SOURCE_REPO, os.path.join(root, "work", SOURCE_REPO))))
    path, costs = _stored_costs(clone)
    per_term, total = _sum_over_terms(Lx, costs)
    cost = costs["2x4"]
    families = _full_class_a_families(clone, root)
    savings = {str(size): _sum_over_terms(size, costs)[1] - n for size, n in sorted(families.items())
               if size >= MIN_LX_RULE}
    out = {"Lx": Lx, "per_term": per_term, "sum_over_terms": total,
           "per_column_increment": cost["hop3"] + cost["hop4"] + cost["hop5"] + cost["plaq1"],
           "sources": [{"path": os.path.relpath(path, root), "sha256": _encoding._sha256(path)}],
           "what_is_counted": WHAT_IS_COUNTED, "cleanup_savings_observed": savings}
    if Lx in families:
        out["basis"] = "stored"
        out["family_n_2q"] = families[Lx]
        out["verified"] = ("a frozen class A family of this size is stored; the sum over terms is not its count "
                           "(see family_n_2q and cleanup_savings_observed)")
    else:
        out["basis"] = "constructed"
        out["verified"] = (f"term map {RULE} placed from the 2x4 and 2x3 pieces; {NOT_VERIFIED} of the assembled "
                           f"circuits; the sum over terms is neither a bound nor a final count")
    return out
