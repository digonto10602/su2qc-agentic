"""The pipeline: one request, as far as the coverage table allows (docs/METHODS.md section 8; plan 002 section 4).

``run`` validates the request, asks the coverage table (``engine.coverage.lookup``) how far it may go and runs
stage ``n`` only if (a) the table allows every stage ``0..n``, (b) stage ``n`` has code (a handler is registered in
``HANDLERS``; stage 4, the optional model search, is reported ``SKIPPED``), (c) ``n`` is not above ``stop_after``
(the smaller of the argument and the request field).  It stops at the first stage that fails one of these and says
which.  A request the table does not cover runs nothing and answers "not covered yet" with what is missing.

The report (``report.json`` in the run folder) is the returned dictionary without ``ledger_seq``; one ledger record
binds the request hash to the report's hash.  Standard library only; numerical work is done by registered tasks.

A stage handler is a function ``handler(context) -> {"status": "DONE" | "WAIT" | "FAILED", "why": text, "result":
json value}``; ``context`` is the dictionary built by ``run`` (request, coverage answer, folders, ledger path,
environments, resources, results of the earlier stages).  Each step of milestone 2 adds the handler of its stage to
``HANDLERS``; ``STAGES_BUILT`` follows from it.
"""
import json
import os
import platform
import time
import uuid

from . import coverage, guards, ledger, registry, replay, request as request_module

OPTIONAL_STAGE = 4                       # the model search: optional (kickoff E.6), reported SKIPPED
HANDLERS = {}                            # stage number -> handler; filled by the steps 2.2 .. 2.6
LAST_STAGE = 13
STAGE_NAMES = {0: "survey", 1: "encoding", 2: "families", 3: "circuits", 4: "model search", 5: "counts",
               6: "local tests and job files", 7: "small physics gates"}


def built_stages():
    """Stages with code: the registered handlers."""
    return tuple(sorted(HANDLERS))


STAGES_BUILT = ()                        # kept equal to ``built_stages()`` by ``register``


def register(stage, handler):
    """Register the handler of ``stage`` (called by the module of that stage when it is built)."""
    global STAGES_BUILT
    if not isinstance(stage, int) or stage == OPTIONAL_STAGE or not 0 <= stage <= LAST_STAGE:
        raise ValueError(f"stage {stage!r} cannot have a handler")
    HANDLERS[stage] = handler
    STAGES_BUILT = built_stages()


def environments_of(context):
    """The table of named interpreters: the argument of ``run`` or ``projects/environments.json``."""
    if context["environments"] is None:
        context["environments"] = registry.load_environments(
            os.path.join(context["project_root"], "projects", "environments.json"))
    return context["environments"]


def _stage_limit(request, argument):
    limits = [value for value in (argument, request.get("stop_after")) if value is not None]
    if any(not (isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= LAST_STAGE) for v in limits):
        raise request_module.RequestError(f"stop_after must be an integer 0..{LAST_STAGE}, got {limits}")
    return min(limits) if limits else LAST_STAGE


def _skipped_stage_text():
    return ("stage 4 (the search for compressed circuits with a model) is optional and has no code; the stored "
            "circuits of stage 3 are used (kickoff E.6)")


def run(request, *, project_root, runs_dir, ledger_path, stop_after=None, harness="none", model="none",
        environments=None, resources=None, wait_seconds=0, clones=None):
    """Run a request as far as allowed; returns the report dictionary (keys: ``request``, ``request_sha256``,
    ``answer``, ``covered``, ``coverage``, ``stages``, ``furthest_stage_done``, ``stopped_because``, ``missing``,
    ``run_dir``, ``report_path``, ``ledger_seq``).  Raises ``RequestError`` for a malformed request."""
    validated = request_module.validate(request)
    request_sha = request_module.sha256(validated)
    limit = _stage_limit(validated, stop_after)
    project_root = os.path.abspath(str(project_root))
    runs_dir = os.path.abspath(str(runs_dir))
    table = coverage.generate(project_root, clones=clones)
    answer = coverage.lookup(table, validated)

    run_dir = os.path.join(runs_dir, f"{time.strftime('%Y%m%dT%H%M%S')}-run-{request_sha[:8]}-{uuid.uuid4().hex[:6]}")
    guards.check_write(run_dir, project_root)
    os.makedirs(run_dir)
    report_path = os.path.join(run_dir, "report.json")

    context = {"request": validated, "request_sha256": request_sha, "coverage": answer, "table": table,
               "project_root": project_root, "run_dir": run_dir, "runs_dir": runs_dir,
               "ledger_path": os.path.abspath(str(ledger_path)), "environments": environments,
               "resources": resources, "wait_seconds": wait_seconds, "clones": clones, "harness": harness,
               "model": model, "results": {}, "stop_limit": limit}
    stages = []
    if not answer["covered"]:
        stopped = answer["stopped_because"]
    else:
        stopped = ""
        far = answer["furthest_stage"]
        for n in range(LAST_STAGE + 1):
            if n > limit:
                stopped = f"stop_after = {limit}: stage {n} was not asked for"
                break
            entry = answer["stages"][str(n)]
            if far is None or n > far:
                stages.append({"stage": n, "status": "STOPPED", "why": entry["why"], "result": None})
                stopped = entry["why"]
                break
            if n == OPTIONAL_STAGE:
                stages.append({"stage": n, "status": "SKIPPED", "why": _skipped_stage_text(), "result": None})
                continue
            if n not in HANDLERS:
                stopped = f"stage {n} is not built (stages with code: {list(built_stages())})"
                break
            try:
                outcome = HANDLERS[n](context)
            except (request_module.RequestError, KeyboardInterrupt, SystemExit):
                raise
            except Exception as exc:         # a stage that crashes is reported, with its name; never swallowed silently
                outcome = {"status": "FAILED", "why": f"{type(exc).__name__}: {exc}", "result": None}
            stages.append({"stage": n, "status": outcome["status"], "why": outcome["why"],
                           "result": outcome["result"]})
            if outcome["status"] == "DONE":
                context["results"][n] = outcome["result"]
                continue
            stopped = f"stage {n} {outcome['status']}: {outcome['why']}"
            break
        else:
            stopped = "every stage of the pipeline is done"

    done = [s["stage"] for s in stages if s["status"] in ("DONE", "SKIPPED")]
    report = {"request": validated, "request_sha256": request_sha, "answer": answer["answer"],
              "covered": answer["covered"], "coverage": answer, "stages": stages,
              "furthest_stage_done": max(done) if done else None, "stopped_because": stopped,
              "missing": answer["missing"], "run_dir": run_dir, "report_path": report_path}
    text = json.dumps(report, indent=1, sort_keys=True, allow_nan=False)
    with open(report_path, "w", encoding="utf-8") as handle:
        handle.write(text + "\n")

    conductor = replay.conductor_provenance()
    record = {"task": "pipeline.run", "commit": conductor["commit"],
              "conductor": conductor, "machine": replay.machine_description(),
              "environment": {"name": "conductor", "python_version": platform.python_version()},
              "inputs": {"request": request_sha}, "outputs": {"report.json": replay._sha256_file(report_path)},
              "harness": harness, "model": model, "request_sha256": request_sha, "answer": answer["answer"],
              "furthest_stage_done": report["furthest_stage_done"], "stopped_because": stopped}
    entry = ledger.Ledger(context["ledger_path"]).append(record)
    report["ledger_seq"] = entry["seq"]
    return report


# ------------------------------------------------------------------------------------------------- stage handlers
from .stages import survey as _survey          # noqa: E402  (stage 0, step 2.2)

register(0, _survey.handler)

from .stages import encoding as _encoding      # noqa: E402  (stage 1, step 2.3)

register(1, _encoding.stage1)

from .stages import families as _families      # noqa: E402  (stages 2 and 3, step 2.4)

register(2, _families.handler_stage2)
register(3, _families.handler_stage3)

from .stages import counts as _counts          # noqa: E402  (stage 5, step 2.5)

register(5, _counts.stage5)

from .stages import jobs as _jobs              # noqa: E402  (stages 6 and 7, step 2.6)

register(6, _jobs.handler_stage6)
register(7, _jobs.handler_stage7)
