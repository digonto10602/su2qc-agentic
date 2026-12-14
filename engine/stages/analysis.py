"""Stage 12: the analysis of the stored hardware counts is run again (docs/METHODS.md section 18).  Standard library.

The registered gates that ``projects/su2qc-skqd/stage_tasks.json`` lists for stage 12 (``skqd.gate.CV_2x2_info``, the
analysis of the 30 stored count files of the 2x2 device run, and ``skqd.gate.H0_dryrun``, the analysis of the stored
dry-run counts) are replayed in a scratch copy with their recorded seeds.  Each output must be Equal (METHODS section 1)
*and* Exact (every whole number and text equal) to the stored result file; "equal but not exact" is a failure here.

The counts are not new: they are the stored files of the device run named in ``session.json`` (decision D9 of plan
003).  The result says so (``counts_source``), and lists headline numbers as ``(label, file, JSON Pointer)`` triples,
never as values: stage 13 copies the value from the file at the pointer.  No count is made here and no device is
contacted; the ``account_check*`` files of the run folder are never read.
"""
import glob
import json
import os

from .. import replay, registry
from . import survey

SKQD = "su2qc-skqd"
COUNTS_DIR = "data/hardware/H0_2x2_ibm_kingston/counts"
SESSION_FILE = "data/hardware/H0_2x2_ibm_kingston/session.json"
STAGE = 12
# (label in words, stored result file, JSON Pointer): this stage chooses what to show, never what the value is
HEADLINES = (
    ("2x2 sector B=0: number of basis states", "validation/CV_2x2_info.json", "/data/information/B=0/sector/dim"),
    ("2x2 sector B=0: exact ground-state energy E0", "validation/CV_2x2_info.json",
     "/data/information/B=0/sector/E0"),
    ("2x2 sector B=0: acceptance of random bit strings by the decoder",
     "validation/CV_2x2_info.json", "/data/information/B=0/sector/garbage_acceptance"),
    ("2x2 sector B=1: number of basis states", "validation/CV_2x2_info.json", "/data/information/B=1/sector/dim"),
    ("2x2 sector B=1: exact ground-state energy E0", "validation/CV_2x2_info.json",
     "/data/information/B=1/sector/E0"),
    ("dry run, B=0, one repetition: measured yield of accepted shots", "validation/H0_dryrun.json",
     "/data/f_comparison/B=0 r=1/measured_yield"),
    ("dry run, B=0, one repetition: predicted yield of accepted shots", "validation/H0_dryrun.json",
     "/data/f_comparison/B=0 r=1/predicted_yield"),
    ("dry run: distinct accepted strings that re-encode to themselves", "validation/H0_dryrun.json",
     "/data/codeword_roundtrip/distinct_accepted_strings"),
)


class AnalysisError(Exception):
    """A stored file needed for the result of stage 12 cannot be read or a headline pointer does not resolve."""


def _read_json(path, what):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError) as exc:
        raise AnalysisError(f"analysis: cannot read {what}: {exc}") from exc


def resolve_pointer(document, pointer):
    """RFC 6901 pointer into parsed JSON (``KeyError``, ``IndexError`` or ``ValueError`` when it does not resolve)."""
    node = document
    if pointer == "":
        return node
    if not pointer.startswith("/"):
        raise ValueError(f"not a JSON Pointer: {pointer!r}")
    for raw in pointer.split("/")[1:]:
        key = raw.replace("~1", "/").replace("~0", "~")
        node = node[int(key)] if isinstance(node, list) else node[key]
    return node


def counts_source(clone):
    """``{"kind": "stored", "path", "n_files", "backend", "run_date", "note"}`` of the stored device counts, from the
    count folder and ``session.json`` of the clone."""
    folder = os.path.join(clone, *COUNTS_DIR.split("/"))
    files = sorted(glob.glob(os.path.join(folder, "*.json")))
    if not files:
        raise AnalysisError(f"analysis: no stored count file in {COUNTS_DIR}")
    session = _read_json(os.path.join(clone, *SESSION_FILE.split("/")), "the session file of the device run")
    for field in ("backend", "created"):
        if not isinstance(session.get(field), str):
            raise AnalysisError(f"analysis: the session file states no {field!r}")
    return {"kind": "stored", "path": COUNTS_DIR, "n_files": len(files), "backend": session["backend"],
            "run_date": session["created"],
            "note": (f"stored counts of the device run on {session['backend']} made on {session['created']}; "
                     f"they are not a new hardware result")}


def headlines(clone):
    """The headline triples, each checked to resolve to a whole or decimal number in the stored file."""
    found = []
    cache = {}
    for label, file, pointer in HEADLINES:
        document = cache.setdefault(file, _read_json(os.path.join(clone, *file.split("/")), file))
        try:
            value = resolve_pointer(document, pointer)
        except (KeyError, IndexError, ValueError, TypeError) as exc:
            raise AnalysisError(f"analysis: the headline {label!r} does not resolve in {file}: {pointer!r}") from exc
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise AnalysisError(f"analysis: the headline {label!r} ({file} {pointer}) is not a number")
        found.append({"label": label, "file": file, "pointer": pointer})
    return found


def handler_stage12(context):
    """Pipeline handler of stage 12: replay the registered analyses of the stored counts."""
    from .. import pipeline
    request = context["request"]
    vendor = request.get("vendor")
    if not vendor:
        return {"status": "FAILED", "why": "the request names no vendor: there are no counts to analyse",
                "result": None}
    names = survey.tasks_at(context["project_root"], request, STAGE)
    if vendor != "ibm" or request.get("Lx") != 2 or not names:
        return {"status": "STOPPED", "result": None,
                "why": (f"{pipeline.NOT_BUILT}: no stored counts or registered analysis for the vendor {vendor!r} at "
                        f"2x{request.get('Lx')} (the stored device run is IBM, 2x2)")}
    environments = pipeline.environments_of(context)
    registered = registry.load_project_registries(context["project_root"], environments)
    unknown = [n for n in names if n not in registered]
    if unknown:
        raise registry.RegistryError(f"stage_tasks.json names task(s) that are not registered: {unknown}")
    clone = os.path.abspath(str((context.get("clones") or {}).get(
        SKQD, os.path.join(context["project_root"], "work", SKQD))))
    try:
        source = counts_source(clone)
    except AnalysisError as exc:
        return {"status": "FAILED", "why": str(exc), "result": None}
    runs_dir = os.path.join(context["run_dir"], f"stage{STAGE}")
    tasks, status, why = [], "DONE", ""
    for name in names:
        if status != "DONE":
            tasks.append({"task": name, "status": "NOT_RUN", "ledger_seq": None, "refused_by": None,
                          "reason": "an earlier task of this stage did not finish equal and exact"})
            continue
        outcome = replay.replay(
            registered[name], project_root=context["project_root"], environments=environments, runs_dir=runs_dir,
            ledger_path=context["ledger_path"], harness=context["harness"], model=context["model"],
            resources=context["resources"], wait_seconds=context["wait_seconds"],
            request_sha256=context["request_sha256"])
        tasks.append({"task": name, "status": outcome["status"], "ledger_seq": outcome["ledger_seq"],
                      "refused_by": outcome["refused_by"], "reason": outcome["reason"]})
        if outcome["status"] != "EQUAL":
            busy = outcome["status"] == "REFUSED" and outcome["refused_by"] in ("memory", "cores")
            status = "WAIT" if busy else "FAILED"
            why = f"task {name} ended {outcome['status']}: {outcome['reason'] or 'see its ledger record'}"
        elif not outcome["comparisons"] or not all(c.get("equal") and c.get("exact") for c in outcome["comparisons"]):
            status, why = "FAILED", f"task {name} is Equal but not Exact to its stored result file"
    if status != "DONE":
        return {"status": status, "why": why, "result": {"tasks": tasks, "counts_source": source, "headlines": []}}
    try:
        shown = headlines(clone)
    except AnalysisError as exc:
        return {"status": "FAILED", "why": str(exc), "result": {"tasks": tasks, "counts_source": source,
                                                                 "headlines": []}}
    return {"status": "DONE", "result": {"tasks": tasks, "counts_source": source, "headlines": shown},
            "why": (f"{len(tasks)} registered analyses replayed Equal and Exact on the stored counts "
                    f"({source['note']})")}
