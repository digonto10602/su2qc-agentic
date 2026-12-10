"""Replay evidence report generated purely from the ledger (plan prompts/001 section 5, step 1.10).

``build`` reads the ledger (``engine.ledger.Ledger``, which checks the whole hash chain), takes the head
``{seq, hash}`` and the result of ``Ledger.verify()``, and turns the **latest entry of each task** into one row:
task, the clone's commit, status, the gate's own exit code, the three comparison levels (Equal / Exact /
byte-identical, docs/METHODS.md section 1) per declared output, CPU seconds, peak memory, wall seconds, and the
ledger sequence number and hash of the entry.  Earlier entries of the same task (for example a replay before its
registry entry was corrected) are *superseded*: they are listed separately with their ``seq``, ``task_sha256`` and
status, and "all EQUAL" is stated over the latest rows only.

Anchor (audit 001 N6): a hash chain shows that no entry was edited, inserted or removed in the middle, but a ledger
whose last entries were cut is still a valid chain.  A cut tail is detectable only against a head recorded
*outside* the ledger (a gate report, a tag).  ``build(..., anchor={"seq", "hash"}, anchor_source=text)`` verifies
against such an external head and the report names its source; without one the report says plainly that a cut
tail cannot be detected and quotes the head for later anchoring.  The ledger's own last entry is never used as
the anchor (that check would be circular).
``write_outputs`` writes ``m1-replay.md`` and ``m1-replay.json`` from that dict.  No number is typed by hand and
nothing is read from anywhere but the ledger: the report is a view of the ledger, so it cannot disagree with it.

The report is deterministic: the same ledger gives the same bytes (no clock, no host name, no user name; the
interpreter path in a record already uses ``~``).  A refused or killed replay has no run numbers; its row says
so (``None`` in the JSON, ``-`` in the text) instead of inventing them.

Standard library only.
"""
import json
import os

from . import ledger as ledger_module

MIB = 1 << 20
REPORT_NAME = "m1-replay"
NOT_A_RESULT = ("EQUAL", "REFUSED")     # statuses of an earlier entry that do not make a task non-reproducible


class EvidenceError(Exception):
    """The ledger cannot be turned into a report (for example it does not exist)."""


def _row(entry):
    """One ledger entry as a flat row; every value is copied from the entry, none computed beyond a count."""
    record = entry["record"]
    run = record.get("run") or {}
    environment = record.get("environment") or {}
    return {
        "seq": entry["seq"], "hash": entry["hash"], "prev": entry["prev"],
        "task": record["task"], "task_sha256": record.get("task_sha256"), "commit": record["commit"],
        "status": record.get("status"), "refused_by": record.get("refused_by"), "reason": record.get("reason", ""),
        "environment": {"name": environment.get("name"), "python": environment.get("python"),
                        "python_version": environment.get("python_version")},
        "limits": record.get("limits"),
        "run_status": run.get("status"), "returncode": run.get("returncode"),
        "cpu_seconds": run.get("cpu_seconds"), "peak_rss_bytes": run.get("peak_rss_bytes"),
        "wall_seconds": run.get("wall_seconds"),
        "n_inputs": len(record.get("inputs") or {}),
        "comparisons": [{"output": c.get("output"), "equal": c.get("equal"), "exact": c.get("exact"),
                         "byte_identical": c.get("byte_identical"), "error": c.get("error")}
                        for c in record.get("comparisons") or []],
    }


def _check_anchor(anchor):
    if anchor is None:
        return None
    if (not isinstance(anchor, dict) or set(anchor) != {"seq", "hash"} or isinstance(anchor["seq"], bool)
            or not isinstance(anchor["seq"], int) or anchor["seq"] < 0 or not isinstance(anchor["hash"], str)
            or len(anchor["hash"]) != 64 or any(c not in "0123456789abcdef" for c in anchor["hash"])):
        raise EvidenceError(f"an anchor is {{'seq': int >= 0, 'hash': 64 lower-case hex digits}}, got {anchor!r}")
    return {"seq": anchor["seq"], "hash": anchor["hash"]}


def build(ledger_path, anchor=None, anchor_source=None):
    """The report as a dict: ``{"ledger", "verify", "anchor", "head", "n_entries", "n_tasks", "n_equal",
    "all_equal", "rows", "superseded", "not_reproducible"}``.

    ``verify`` is ``{"ok", "entries", "error"}`` from ``Ledger.verify(anchor=anchor)``.  ``anchor`` is an external
    head ``{"seq", "hash"}`` (recorded outside this ledger, e.g. in a gate report; ``anchor_source`` names where),
    or None: then only the chain is checked and the report says that a cut tail is not detectable.  If the chain is
    damaged or the anchor does not match there are no rows (nothing in such a ledger is evidence) and ``ok`` is false.
    ``rows`` holds the latest entry of each task (in ledger order), ``superseded`` every earlier entry of a task
    with the ``seq`` of the entry that replaced it; ``n_equal`` counts the rows.  ``not_reproducible`` lists every
    superseded entry that has the **same** ``task_sha256`` as its task's row and ran without being EQUAL (any
    status but EQUAL and REFUSED; a refused task never ran): the same definition gave another result, so the task
    is not shown as reproduced.  ``all_equal`` is true only if every row is EQUAL and ``not_reproducible`` is
    empty.  Entries superseded by a changed definition (another ``task_sha256``) do not count against a task.
    ``ledger`` is the path as given; the caller should pass a path relative to the project so that the report does
    not carry a user name."""
    anchor = _check_anchor(anchor)
    anchor_info = None if anchor is None else {**anchor, "source": anchor_source or None}
    if not os.path.isfile(ledger_path):
        raise EvidenceError(f"no ledger file at {ledger_path}")
    led = ledger_module.Ledger(ledger_path)
    try:
        entries = led.entries()
        head = led.head()
        count = led.verify(anchor=anchor)
        verify = {"ok": True, "entries": count, "error": None}
    except ledger_module.LedgerError as exc:
        return {"ledger": str(ledger_path), "verify": {"ok": False, "entries": None, "error": str(exc)},
                "anchor": anchor_info, "head": None, "n_entries": 0, "n_tasks": 0, "n_equal": 0, "all_equal": False,
                "rows": [], "superseded": [], "not_reproducible": []}
    latest = {}
    for entry in entries:
        latest[entry["record"]["task"]] = entry["seq"]
    rows, superseded = [], []
    for entry in entries:
        row = _row(entry)
        newest = latest[row["task"]]
        if entry["seq"] == newest:
            rows.append(row)
        else:
            superseded.append({"seq": row["seq"], "task": row["task"], "task_sha256": row["task_sha256"],
                               "status": row["status"], "hash": row["hash"], "superseded_by": newest})
    n_equal = sum(1 for row in rows if row["status"] == "EQUAL")
    current = {row["task"]: row["task_sha256"] for row in rows}
    not_reproducible = [old for old in superseded
                        if old["task_sha256"] == current[old["task"]] and old["status"] not in NOT_A_RESULT]
    return {"ledger": str(ledger_path), "verify": verify, "anchor": anchor_info, "head": head,
            "n_entries": len(entries), "n_tasks": len(rows), "n_equal": n_equal,
            "all_equal": bool(rows) and n_equal == len(rows) and not not_reproducible, "rows": rows,
            "superseded": superseded, "not_reproducible": not_reproducible}


# ----------------------------------------------------------------------------------------------- text form
def _flag(value):
    return "-" if value is None else ("yes" if value else "no")


def _cell(value, spec):
    return "-" if value is None else format(value, spec)


def _gate_exit(row):
    """The gate's own verdict as its exit code: EQUAL says the stored result was reproduced, not that it passed."""
    code = row["returncode"]
    if code is None:
        return "-"
    return "0" if code == 0 else f"**{code} (gate's own verdict: failure)**"


def _short(value, n=16):
    return "-" if value is None else f"`{value[:n]}`"


def _ledger_check_text(verify, anchor, result):
    """The "Ledger check" paragraph; the explanation follows the outcome, so a FAIL is never explained as a PASS."""
    if anchor is not None:
        where = f"in {anchor['source']}" if anchor.get("source") else "(where it was recorded is not stated)"
        text = (f"**Ledger check** (`Ledger.verify()` over the whole hash chain, with the external anchor "
                f"`seq` = {anchor['seq']}, `hash` = `{anchor['hash']}`, recorded outside this ledger {where}): "
                f"{result}.")
        if verify["ok"]:
            return text + (" The anchor entry is still in its place, so no entry up to it was removed, replaced or "
                           "re-written; entries after it are covered by the chain only.")
        return text + (" The ledger does not match the external anchor or its hash chain is broken: entries may "
                       "have been removed, replaced or edited. Nothing in this ledger is evidence, so the report "
                       "has no rows.")
    text = f"**Ledger check** (`Ledger.verify()` over the whole hash chain, no external anchor): {result}."
    if verify["ok"]:
        return text + (" The chain shows that no entry was edited, inserted or removed before the last one. A cut "
                       "tail (the last entries removed) leaves a valid chain and is detectable only against a head "
                       "recorded outside this ledger (`conductor.py evidence --anchor-seq N --anchor-hash H`); the "
                       "head below is quoted for that purpose.")
    return text + (" The hash chain is broken (an entry was edited, inserted, removed or cut in the middle of a "
                   "line). Nothing in this ledger is evidence, so the report has no rows.")


def to_markdown(report):
    """The Markdown text of ``report`` (a dict from ``build``)."""
    verify, head, anchor = report["verify"], report["head"], report.get("anchor")
    result = f"PASS, {verify['entries']} entries" if verify["ok"] else f"FAIL, {verify['error']}"
    lines = [
        "# Replay evidence, milestone 1 (generated from the ledger)",
        "",
        f"Ledger: `{report['ledger']}`. Generated by `engine/evidence.py` (`build`, `write_outputs`); "
        "every value below is copied from a ledger entry, none is typed by hand.",
        "",
    ]
    lines += [_ledger_check_text(verify, anchor, result), ""]
    if head is not None:
        lines += [f"**Ledger head**: `seq` = {head['seq']}, `hash` = `{head['hash']}`.", ""]
    n_superseded = len(report.get("superseded") or [])
    conflicts = report.get("not_reproducible") or []
    if not verify["ok"]:
        lines += ["**Rows**: none, because the ledger check failed; all EQUAL over the latest rows: NO.", ""]
    else:
        verdict = "yes" if report["all_equal"] else "NO"
        if conflicts:
            verdict += " (" + "; ".join(f"`{c['task']}` has a non-EQUAL replay of the same task definition at seq "
                                        f"{c['seq']} ({c['status']})" for c in conflicts) + ")"
        lines += [f"**Rows** (the latest entry of each task): {report['n_tasks']} tasks, {report['n_equal']} with "
                  f"status EQUAL; all EQUAL over the latest rows: {verdict}. "
                  f"Ledger entries: {report['n_entries']}, of which {n_superseded} superseded (listed below).", ""]
    lines += [
        "Equal, Exact and byte-identical are the three comparison levels of `docs/METHODS.md` section 1 "
        "(Equal: integers, texts and flags equal, decimals within the stated tolerance, volatile keys removed; "
        "Exact: the same with decimals equal to the last bit; byte-identical: the files are the same bytes). "
        "The status of a task is EQUAL when every declared output is Equal.",
        "",
        "EQUAL means that the replay reproduced the stored result, **not** that the gate passed. The column "
        "\"gate exit\" is the exit code of the gate script in the replay: a non-zero code is the gate's own verdict "
        "\"failure\"; such a row is EQUAL only because the task expects that exit code and the reproduced result "
        "records the same failure as the stored one.",
        "",
        "## Tasks",
        "",
        "| seq | task | clone commit | status | gate exit | CPU s | peak memory MiB | wall s | entry hash |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for row in report["rows"]:
        peak = None if row["peak_rss_bytes"] is None else row["peak_rss_bytes"] / MIB
        lines.append(f"| {row['seq']} | `{row['task']}` | `{row['commit'][:12]}` | {row['status']} | "
                     f"{_gate_exit(row)} | {_cell(row['cpu_seconds'], '.2f')} | {_cell(peak, '.1f')} | "
                     f"{_cell(row['wall_seconds'], '.2f')} | `{row['hash'][:16]}` |")
    lines += ["", "## Outputs", "",
              "| seq | task | output | Equal | Exact | byte-identical |", "|---|---|---|---|---|---|"]
    for row in report["rows"]:
        for comparison in row["comparisons"]:
            lines.append(f"| {row['seq']} | `{row['task']}` | `{comparison['output']}` | {_flag(comparison['equal'])} | "
                         f"{_flag(comparison['exact'])} | {_flag(comparison['byte_identical'])} |")
    problems = [row for row in report["rows"] if row["status"] != "EQUAL"]
    if problems:
        lines += ["", "## Rows that are not EQUAL", ""]
        for row in problems:
            lines.append(f"- seq {row['seq']}, `{row['task']}`: {row['status']}"
                         + (f" (refused by {row['refused_by']})" if row["refused_by"] else "")
                         + (f": {row['reason']}" if row["reason"] else ""))
    if conflicts:
        lines += ["", "## Tasks not reproduced: non-EQUAL replays of the same task definition", "",
                  "An earlier entry with the same `task_sha256` as the task's row ran and was not EQUAL: the same "
                  "definition gave a different result, so a later EQUAL does not show that the task is reproducible.",
                  "", "| seq | task | task_sha256 | status | entry hash | row seq |", "|---|---|---|---|---|---|"]
        for old in conflicts:
            lines.append(f"| {old['seq']} | `{old['task']}` | {_short(old['task_sha256'])} | {old['status']} | "
                         f"`{old['hash'][:16]}` | {old['superseded_by']} |")
    if report.get("superseded"):
        lines += ["", "## Superseded entries", "",
                  "Earlier entries of a task that has a later entry in the ledger. They stay in the ledger "
                  "(append-only) but are not rows of the report; a different `task_sha256` means the registry "
                  "entry of the task changed between the two runs.", "",
                  "| seq | task | task_sha256 | status | entry hash | superseded by seq |", "|---|---|---|---|---|---|"]
        for old in report["superseded"]:
            lines.append(f"| {old['seq']} | `{old['task']}` | {_short(old['task_sha256'])} | {old['status']} | "
                         f"`{old['hash'][:16]}` | {old['superseded_by']} |")
    lines += ["", "Full entry hashes and task hashes, input counts, limits and interpreter versions are in the JSON "
                  f"twin `{REPORT_NAME}.json`; the complete records are in the ledger.", ""]
    return "\n".join(lines)


def write_outputs(report, out_dir):
    """Write ``m1-replay.md`` and ``m1-replay.json`` into ``out_dir``; returns the two paths."""
    os.makedirs(out_dir, exist_ok=True)
    md_path = os.path.join(out_dir, REPORT_NAME + ".md")
    json_path = os.path.join(out_dir, REPORT_NAME + ".json")
    with open(md_path, "w", encoding="utf-8") as fh:
        fh.write(to_markdown(report))
    with open(json_path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1, sort_keys=True)
        fh.write("\n")
    return [md_path, json_path]


def generate(ledger_path, out_dir, anchor=None, anchor_source=None):
    """``build`` + ``write_outputs``; returns ``(report, [md_path, json_path])``."""
    report = build(ledger_path, anchor=anchor, anchor_source=anchor_source)
    return report, write_outputs(report, out_dir)
