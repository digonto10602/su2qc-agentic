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
    test2m [--start-dir DIR] [--cores N] ID...

Implemented: ``test2m`` (step 1.2), ``compare`` (1.3).  ``replay`` (1.8), ``coverage`` and ``lookup`` (1.9)
still raise NotImplementedError.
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

    p = sub.add_parser("test2m", help="run test ids through the 2-minute wrapper")
    p.add_argument("--start-dir", default=os.path.join(ROOT, "tests", "acceptance", "m1"))
    p.add_argument("--cores", type=int, default=1, metavar="N",
                   help="idle cores of the machine share granted to each test (default 1)")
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
    result = testwrap.run_tests(args.ids, start_dir=args.start_dir, n_cores=args.cores)
    print(json.dumps(result, indent=1))
    return 0 if result["ok"] else 1


COMMANDS = {"compare": command_compare, "test2m": command_test2m}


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
