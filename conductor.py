#!/usr/bin/python3
"""Launcher of the conductor (plan prompts/001-v1-build-plan.md, section 4).

Standard library only.  Run as ``/usr/bin/python3 -I -B conductor.py <command>``; isolated mode does not look
at the working directory, so this file puts its own folder on ``sys.path`` before importing ``engine``.

Commands (each prints JSON on standard output; exit code 0 success, 1 negative verdict, 2 error with the
message on standard error):

    compare A B [--volatile PTR]... [--kind json|jsonl|bytes]
    replay TASK [--runs-dir DIR] [--ledger FILE] [--wait-seconds S]
    coverage [--out DIR]
    lookup REQUEST.json
    run REQUEST.json [--runs-dir D] [--ledger F] [--stop-after N] [--first-stage N] [--rebuild first_last|all]
        [--sim-shots N] [--harness H] [--model M] [--wait-seconds S]
    evidence [--ledger FILE] [--out DIR] [--anchor-seq N --anchor-hash H [--anchor-source TEXT]]
    test2m [--start-dir DIR] [--cores N] [--busy-retries N] ID...

Implemented: ``test2m`` (step 1.2), ``compare`` (1.3), ``replay`` (1.8), ``coverage`` and ``lookup`` (1.9).
``lookup`` exits 0 when the request is covered, 1 for "not covered yet" (the answer is printed either way).
``run`` (2.1) runs the pipeline as far as the coverage table allows and prints the report: exit 0 = covered and no
stage ``FAILED`` or ``WAIT`` (a clean ``STOPPED``, for a stage the table allows but nothing is built for, is 0);
1 = "not covered yet"; 2 = error (``RequestError: ...`` on standard error, nothing on standard output; for example
``Lx`` not above 0, ``g2`` not above 0, ``jmax`` not a positive multiple of 1/2); 3 = a stage ``FAILED`` or ``WAIT``.
``--first-stage N`` starts at stage N (a partial run, said in the report).  ``--rebuild`` (which step circuits
stage 8 compiles again: the first and the last, or all) and ``--sim-shots`` (the call size of the three seeded calls
of stage 10) are options of the run, not of the request; the report's ``checks`` and the ledger record's
``parameters`` say what was used; a value outside the table is an error (exit code 2) before anything is written.
``lookup`` and ``run`` keep the coverage table in a cache (``runs/_cache`` for ``lookup``, ``<runs-dir>/_cache`` for ``run``); ``coverage`` always builds it.
``evidence`` (1.10) writes ``results/replay/m1-replay.{md,json}`` from the ledger; exit 0 only if the ledger chain
verifies (against the external anchor ``--anchor-seq/--anchor-hash`` if given: a head recorded outside the ledger,
the only way a cut tail is detected), the latest entry of every task is EQUAL and no earlier entry with the same
task definition (``task_sha256``) ran without being EQUAL; 1 otherwise, 2 on error (for example no ledger file, or
only one of the two anchor options).
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def build_parser():
    parser = argparse.ArgumentParser(prog="conductor")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("compare", help="compare two result files (Equal / Exact / byte-identical)")
    p.add_argument("a")
    p.add_argument("b")
    p.add_argument("--volatile", action="append", default=[], metavar="PTR")
    p.add_argument("--kind", choices=("json", "jsonl", "bytes"), default="json")

    p = sub.add_parser("replay", help="replay a registered gate in a scratch copy")
    p.add_argument("task")
    p.add_argument("--runs-dir", default=os.path.join(ROOT, "runs"))
    p.add_argument("--ledger", default=os.path.join(ROOT, "ledger", "runs.jsonl"))
    p.add_argument("--wait-seconds", type=float, default=600)

    p = sub.add_parser("coverage", help="generate the coverage table")
    p.add_argument("--out", default=os.path.join(ROOT, "results", "coverage"))

    p = sub.add_parser("lookup", help="answer one request from the coverage table")
    p.add_argument("request")

    p = sub.add_parser("run", help="run the pipeline for one request, as far as the coverage table allows")
    p.add_argument("request")
    p.add_argument("--runs-dir", default=os.path.join(ROOT, "runs"))
    p.add_argument("--ledger", default=os.path.join(ROOT, "ledger", "runs.jsonl"))
    p.add_argument("--stop-after", type=int, default=None, metavar="N", help="last stage to run (0..13)")
    p.add_argument("--first-stage", type=int, default=0, metavar="N",
                   help="stage to start at (0..13, not 4); the report then says partial")
    p.add_argument("--rebuild", default="first_last", metavar="RULE",
                   help="which step circuits stage 8 compiles again: first_last (default) or all")
    p.add_argument("--sim-shots", type=int, default=None, metavar="N",
                   help="call size of the three seeded simulator calls of stage 10 (even; default 20)")
    p.add_argument("--harness", default="none")
    p.add_argument("--model", default="none")
    p.add_argument("--wait-seconds", type=float, default=600)

    p = sub.add_parser("evidence", help="write the replay evidence report from the ledger")
    p.add_argument("--ledger", default=os.path.join(ROOT, "ledger", "runs.jsonl"))
    p.add_argument("--out", default=os.path.join(ROOT, "results", "replay"))
    p.add_argument("--anchor-seq", type=int, default=None, metavar="N",
                   help="seq of a ledger head recorded outside the ledger (with --anchor-hash)")
    p.add_argument("--anchor-hash", default=None, metavar="H", help="hash of that head (64 hex digits)")
    p.add_argument("--anchor-source", default=None, metavar="TEXT",
                   help="where the anchor was recorded, quoted in the report (e.g. a report path)")

    p = sub.add_parser("test2m", help="run test ids through the 2-minute wrapper")
    p.add_argument("--start-dir", default=os.path.join(ROOT, "tests", "acceptance", "m1"))
    p.add_argument("--cores", type=int, default=1, metavar="N",
                   help="idle cores of the machine share granted to each test (default 1)")
    p.add_argument("--busy-retries", type=int, default=2, metavar="N",
                   help="reruns of a test refused by the busy machine (default 2, at most 5)")
    p.add_argument("ids", nargs="+", metavar="ID")
    return parser


def command_compare(args):
    """Compare two result files; exit 0 if Equal, 1 if not (the full result is printed either way)."""
    from engine import compare
    result = compare.compare_files(args.a, args.b, volatile=args.volatile, kind=args.kind)
    print(json.dumps(result, indent=1))
    return 0 if result["equal"] else 1


def command_test2m(args):
    """Run test ids through the 2-minute wrapper; exit 0 if every test passed, 1 otherwise."""
    from engine import testwrap
    result = testwrap.run_tests(args.ids, start_dir=args.start_dir, n_cores=args.cores,
                                busy_retries=args.busy_retries)
    print(json.dumps(result, indent=1))
    return 0 if result["ok"] else 1


def find_task(name):
    """The registered task called ``name``: every ``projects/*/registry`` folder is read (and validated)."""
    from engine import registry
    projects = os.path.join(ROOT, "projects")
    environments = registry.load_environments(os.path.join(projects, "environments.json"))
    found = {}
    for project in sorted(os.listdir(projects)):
        folder = os.path.join(projects, project, "registry")
        if os.path.isdir(folder):
            for task_name, task in registry.load_registry(folder, environments).items():
                if task_name in found:
                    raise registry.RegistryError(f"task {task_name!r} is registered in two projects")
                found[task_name] = task
    if name not in found:
        raise registry.RegistryError(f"no registered task called {name!r}; known: {sorted(found)}")
    return found[name], environments


def command_replay(args):
    """Replay one registered task in a scratch copy; exit 0 if the status is EQUAL, 1 otherwise."""
    from engine import replay
    task, environments = find_task(args.task)
    result = replay.replay(task, project_root=ROOT, environments=environments, runs_dir=args.runs_dir,
                           ledger_path=args.ledger, wait_seconds=args.wait_seconds)
    print(json.dumps(result, indent=1))
    return 0 if result["status"] == "EQUAL" else 1


def command_coverage(args):
    """Generate the coverage table from the rules and the clones; write coverage.json and coverage.md."""
    from engine import coverage
    table = coverage.generate(ROOT)
    paths = coverage.write_outputs(table, args.out)
    print(json.dumps({"written": paths, "cases": [c["id"] for c in table["cases"]],
                      "sources": table["sources"]}, indent=1))
    return 0


def command_lookup(args):
    """Answer one request file from the coverage table (read from the cache if nothing it is made from changed);
    exit 0 if covered, 1 for "not covered yet", 2 for a malformed request."""
    from engine import coverage
    request = coverage.load_request(args.request)      # refuses a repeated key, naming it
    cached = coverage.cached(ROOT, cache_dir=os.path.join(ROOT, "runs", "_cache"))
    answer = coverage.lookup(cached["table"], request)
    print(json.dumps(answer, indent=1))
    return 0 if answer["covered"] else 1


def command_run(args):
    """Run the pipeline for one request file; the report is printed.  Exit codes: 0 covered and no stage FAILED or
    WAIT, 1 not covered yet, 3 a stage FAILED or WAIT (2, a malformed request or another error, comes from main)."""
    from engine import pipeline, request
    validated = request.load(args.request)            # a bad request is an error before anything is written
    result = pipeline.run(validated, project_root=ROOT, runs_dir=args.runs_dir, ledger_path=args.ledger,
                          stop_after=args.stop_after, first_stage=args.first_stage, harness=args.harness,
                          model=args.model, wait_seconds=args.wait_seconds, rebuild=args.rebuild,
                          sim_shots=args.sim_shots)
    print(json.dumps(result, indent=1))
    if not result["covered"]:
        return 1
    return 3 if any(s["status"] in ("FAILED", "WAIT") for s in result["stages"]) else 0


def command_evidence(args):
    """Write the replay evidence report; exit 0 only if the ledger verifies (against the external anchor, if one is
    given), the latest row of every task is EQUAL and no same-definition replay was non-EQUAL."""
    from engine import evidence
    if (args.anchor_seq is None) != (args.anchor_hash is None):
        raise ValueError("--anchor-seq and --anchor-hash go together")
    if args.anchor_source is not None and args.anchor_seq is None:
        raise ValueError("--anchor-source needs --anchor-seq and --anchor-hash")
    anchor = None if args.anchor_seq is None else {"seq": args.anchor_seq, "hash": args.anchor_hash}
    ledger_path, out_dir = os.path.abspath(args.ledger), os.path.abspath(args.out)
    inside = os.path.commonpath([ledger_path, ROOT]) == ROOT
    if inside:                          # the report quotes the ledger path: keep it relative to the project
        ledger_path = os.path.relpath(ledger_path, ROOT)
        os.chdir(ROOT)
    report, written = evidence.generate(ledger_path, out_dir, anchor=anchor, anchor_source=args.anchor_source)
    print(json.dumps({"ledger": report["ledger"], "verify": report["verify"], "anchor": report["anchor"],
                      "head": report["head"], "n_entries": report["n_entries"], "n_tasks": report["n_tasks"],
                      "n_equal": report["n_equal"], "all_equal": report["all_equal"],
                      "superseded": [[s["seq"], s["task"]] for s in report["superseded"]],
                      "not_reproducible": [[s["seq"], s["task"], s["status"]] for s in report["not_reproducible"]],
                      "written": written}, indent=1))
    return 0 if report["verify"]["ok"] and report["all_equal"] else 1


COMMANDS = {"compare": command_compare, "test2m": command_test2m, "replay": command_replay,
            "coverage": command_coverage, "lookup": command_lookup, "evidence": command_evidence,
            "run": command_run}


def main(argv=None):
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:                    # argparse already wrote its message on standard error
        return 2 if exc.code else 0
    try:
        handler = COMMANDS.get(args.command)
        if handler is None:
            raise NotImplementedError(f"conductor.py {args.command}: not implemented yet")
        return handler(args)
    except Exception as exc:                     # a tool error is exit code 2 with the message on standard error
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
