"""The pipeline: one request, as far as the coverage table allows (docs/METHODS.md section 8; plan 002 section 4).

``run`` validates the request, asks the coverage table (``engine.coverage.lookup``; the table comes from
``engine.coverage.cached``, a cache on disk) how far it may go and runs stage ``n`` only if (a) the table allows every
stage ``0..n``, (b) stage ``n`` has code (a handler is registered in ``HANDLERS``; stage 4, the optional model search,
is reported ``SKIPPED``), (c) ``n`` is not above ``stop_after`` (the smaller of the argument and the request field),
(d) for ``n >= 8`` the request names a ``vendor``.  It stops at the first stage that fails one of these and says
which.  A request the table does not cover runs nothing and answers "not covered yet" with what is missing.

Statuses of a stage: ``DONE``, ``SKIPPED`` (stage 4), ``PREPARED`` (ready, waiting for the owner's signature; the
run goes on), ``STOPPED`` (the table does not allow the stage, or it allows it but there is no code or registered
task for the case: the reason starts with "not built for this case" and the stage is added to ``missing``), ``WAIT``
(machine busy), ``FAILED`` (a check ran and disagreed, or the stage crashed).  ``first_stage = n`` starts at stage
``n``: the report then says ``partial: true`` and lists ``stages_not_run``.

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
FIRST_VENDOR_STAGE = 8                   # stages 8..13 are about one vendor's device and need the request field vendor
NOT_STATED = "not stated"                # the start of an encoding name that a source does not give
NOT_BUILT = "not built for this case"    # the start of the reason of a STOPPED stage that has no code for the case
REBUILD_RULES = ("first_last", "all")    # which step circuits stage 8 compiles again (plan 003 section 3.0, amendment A2)
CONTINUING = ("DONE", "PREPARED")        # statuses after which the next stage runs
STAGE_NAMES = {0: "survey", 1: "encoding", 2: "families", 3: "circuits", 4: "model search", 5: "counts",
               6: "local tests and job files", 7: "small physics gates", 8: "vendor circuits", 9: "noise file",
               10: "noisy simulation", 11: "hardware dry run", 12: "analysis of counts", 13: "page"}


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


def _first_stage(argument, limit):
    """The stage a run starts at: an integer 0..13, not 4 (no code), not above the last stage asked for."""
    if not (isinstance(argument, int) and not isinstance(argument, bool) and 0 <= argument <= LAST_STAGE):
        raise request_module.RequestError(f"first_stage must be an integer 0..{LAST_STAGE}, got {argument!r}")
    if argument == OPTIONAL_STAGE:
        raise request_module.RequestError(f"first_stage cannot be {OPTIONAL_STAGE}: that stage (the optional model "
                                          f"search) has no code")
    if argument > limit:
        raise request_module.RequestError(f"first_stage = {argument} is above the last stage asked for ({limit})")
    return argument


def _checks(rebuild, sim_shots):
    """The two sizes of the costly checks, validated as a whole before anything is written: ``{"rebuild": rule,
    "sim_shots": N}``.  ``rebuild`` is one of ``REBUILD_RULES`` (a text, nothing else); ``sim_shots`` is ``None`` (the
    default, ``simulate.PIPELINE_SHOTS``) or an even whole number from 2 to ``simulate.MAX_SHOTS``."""
    if not isinstance(rebuild, str) or rebuild not in REBUILD_RULES:
        raise request_module.RequestError(f"rebuild must be one of {list(REBUILD_RULES)}, got {rebuild!r}")
    if sim_shots is None:
        sim_shots = _simulate.PIPELINE_SHOTS
    top = _simulate.MAX_SHOTS
    if not (isinstance(sim_shots, int) and not isinstance(sim_shots, bool) and 2 <= sim_shots <= top
            and sim_shots % 2 == 0):
        raise request_module.RequestError(f"sim_shots must be an even whole number from 2 to {top}, got {sim_shots!r}")
    return {"rebuild": rebuild, "sim_shots": sim_shots}


def _encodings(results):
    """What the report says about the encoding (audit 003 N1): the one stage 1 recommended, the one of the circuits
    stage 3 fetched and the one stage 5 counted (``None`` for a stage that did not run), whether all three are one
    name, and, when they are known and differ, the sentence that says so."""
    def pick(stage, key):
        result = results.get(stage)
        value = result.get(key) if isinstance(result, dict) else None
        return value if isinstance(value, str) and value.strip() else None

    recommended, fetched, counted = pick(1, "recommended"), pick(3, "encoding"), pick(5, "encoding")
    known = None not in (recommended, fetched, counted)
    same = known and recommended == fetched == counted
    unstated = [what for what, value in (("the circuits fetched at stage 3", fetched),
                                         ("the gates counted at stage 5", counted))
                if value is not None and value.startswith(NOT_STATED)]
    if same:
        kind = "same"
        note = f"the recommended, the fetched and the counted encoding are all {recommended}"
    elif known and unstated:
        # a source that does not name its encoding is not a different encoding: say "not stated" and what is unknown
        kind = "unstated"
        note = (f"encoding recommended at stage 1: {recommended}; of the circuits fetched at stage 3: {fetched}; of the "
                f"gates counted at stage 5: {counted}. The encoding is not stated for {' and for '.join(unstated)}, so "
                f"it is not known whether the circuits and counts of this report are in the recommended encoding")
    elif known:
        kind = "differ"
        note = (f"the encoding recommended at stage 1 is {recommended} (fewest gates in the five-encodings study), but "
                f"the circuits fetched at stage 3 are in {fetched} and the gates counted at stage 5 are those of "
                f"{counted}: the recommendation is not what the circuits and counts of this report are")
    else:
        kind = "incomplete"
        note = "the encodings of stages 1, 3 and 5 are not all known (a stage did not run)"
    return {"recommended": recommended, "fetched": fetched, "counted": counted, "same": same, "kind": kind,
            "note": note}


def _write_report(report, path):
    text = json.dumps(report, indent=1, sort_keys=True, allow_nan=False)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text + "\n")


def _remove_if_empty(folder):
    """Remove the run folder of a run that raised before it wrote anything; a folder with content stays."""
    try:
        os.rmdir(folder)
    except OSError:                      # not empty (it holds evidence of the run) or already gone: nothing to clean
        pass


def _skipped_stage_text():
    return ("stage 4 (the search for compressed circuits with a model) is optional and has no code; the stored "
            "circuits of stage 3 are used (kickoff E.6)")


def run(request, *, project_root, runs_dir, ledger_path, stop_after=None, first_stage=0, harness="none",
        model="none", environments=None, resources=None, wait_seconds=0, clones=None, approvals_dir=None,
        allowed_signers=None, cache_dir=None, rebuild="first_last", sim_shots=None):
    """Run a request as far as allowed; returns the report dictionary (keys: ``request``, ``request_sha256``,
    ``answer``, ``covered``, ``coverage``, ``coverage_cache`` (``key``, ``hit``), ``stages``,
    ``furthest_stage_done``, ``stopped_because``, ``missing``, ``partial``, ``first_stage``, ``stages_not_run``,
    ``prepared_not_run``, ``checks``, ``run_dir``, ``report_path``, ``ledger_seq``).  Raises ``RequestError`` for a
    malformed request, for a ``first_stage`` that is not a stage with code or is above the last stage asked for, and
    for a ``rebuild`` or ``sim_shots`` outside the table below (checked first, before the coverage cache, the run
    folder or the ledger is touched).

    ``rebuild`` (``REBUILD_RULES``) says which step circuits stage 8 compiles again: ``"first_last"`` (the default:
    the first and the last of the index order) or ``"all"``.  ``sim_shots`` is the call size of the three seeded
    calls of stage 10 (default ``simulate.PIPELINE_SHOTS``).  They are options of the run, not fields of the request
    (the request hash does not change); the report's ``checks`` and the ``parameters`` of the ledger record state them.

    ``cache_dir`` is where the coverage table is kept between runs (default ``<runs_dir>/_cache``);
    ``approvals_dir`` and ``allowed_signers`` are the owner's signatures that a guarded stage checks (default: the
    project's own ``owner/`` folder)."""
    validated = request_module.validate(request)
    request_sha = request_module.sha256(validated)
    checks = _checks(rebuild, sim_shots)
    limit = _stage_limit(validated, stop_after)
    first = _first_stage(first_stage, limit)
    project_root = os.path.abspath(str(project_root))
    runs_dir = os.path.abspath(str(runs_dir))
    cache_dir = os.path.join(runs_dir, "_cache") if cache_dir is None else os.path.abspath(str(cache_dir))
    guards.check_write(cache_dir, project_root)
    cached = coverage.cached(project_root, cache_dir=cache_dir, clones=clones)
    table = cached["table"]
    answer = coverage.lookup(table, validated)

    run_dir = os.path.join(runs_dir, f"{time.strftime('%Y%m%dT%H%M%S')}-run-{request_sha[:8]}-{uuid.uuid4().hex[:6]}")
    guards.check_write(run_dir, project_root)
    os.makedirs(run_dir)
    report_path = os.path.join(run_dir, "report.json")

    context = {"request": validated, "request_sha256": request_sha, "coverage": answer, "table": table,
               "project_root": project_root, "run_dir": run_dir, "runs_dir": runs_dir,
               "ledger_path": os.path.abspath(str(ledger_path)), "environments": environments,
               "resources": resources, "wait_seconds": wait_seconds, "clones": clones, "harness": harness,
               "model": model, "results": {}, "stop_limit": limit, "first_stage": first, "checks": dict(checks),
               "approvals_dir": approvals_dir, "allowed_signers": allowed_signers}
    stages = []
    missing = [dict(item) for item in answer["missing"]]
    try:
        if not answer["covered"]:
            stopped = answer["stopped_because"]
        else:
            stopped = ""
            far = answer["furthest_stage"]
            for n in range(first, LAST_STAGE + 1):
                if n > limit:
                    stopped = f"stop_after = {limit}: stage {n} was not asked for"
                    break
                if n >= FIRST_VENDOR_STAGE and not validated.get("vendor"):
                    stopped = (f"stage {n} is not run: the request names no vendor; add the field 'vendor' "
                               f"({', '.join(repr(v) for v in request_module.VENDORS)}) to run the stages "
                               f"{FIRST_VENDOR_STAGE}..{LAST_STAGE}")
                    break
                entry = answer["stages"][str(n)]
                if far is None or n > far:
                    why = entry.get("why") or answer["stopped_because"]
                    stages.append({"stage": n, "status": "STOPPED", "why": why, "result": None})
                    stopped = why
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
                except Exception as exc:     # a stage that crashes is reported, with its name; never swallowed silently
                    outcome = {"status": "FAILED", "why": f"{type(exc).__name__}: {exc}", "result": None}
                stages.append({"stage": n, "status": outcome["status"], "why": outcome["why"],
                               "result": outcome["result"]})
                if outcome["status"] in CONTINUING:
                    context["results"][n] = outcome["result"]
                    continue
                if outcome["status"] == "STOPPED" and outcome["why"].startswith(NOT_BUILT):
                    missing.append({"stage": n, "what": outcome["why"]})
                stopped = f"stage {n} {outcome['status']}: {outcome['why']}"
                break
            else:
                stopped = "every stage of the pipeline is done"
    except BaseException:
        _remove_if_empty(run_dir)            # a refused request leaves no empty folder behind
        raise

    done = [s["stage"] for s in stages if s["status"] in ("DONE", "SKIPPED")]
    # a stage that was only prepared, or ran a dry run that submitted nothing, is not a run on the device
    prepared = [s["stage"] for s in stages if s["status"] == "PREPARED"
                or (isinstance(s.get("result"), dict) and s["result"].get("submitted") is False)]
    text_answer = answer["answer"]
    if first > 0:
        text_answer += f" (partial run: stages 0..{first - 1} were not run in this call)"
    if prepared:
        text_answer += (f"; stage(s) {prepared} prepared, not run: the later stages use the stored results "
                        f"(stored counts), not a new device run")
    encodings = _encodings(context["results"])
    if encodings["kind"] in ("differ", "unstated"):
        text_answer += f"; {encodings['note']}"
    report = {"request": validated, "request_sha256": request_sha, "answer": text_answer,
              "covered": answer["covered"], "coverage": answer, "coverage_cache": {"key": cached["key"], "hit": cached["hit"]},
              "stages": stages, "furthest_stage_done": max(done) if done else None, "stopped_because": stopped,
              "encodings": encodings, "checks": dict(checks),
              "missing": missing, "partial": first > 0, "first_stage": first, "stages_not_run": list(range(first)),
              "prepared_not_run": prepared, "run_dir": run_dir, "report_path": report_path}
    _write_report(report, report_path)
    outputs = {}
    page_stage = next((s for s in stages if s["stage"] == 13 and s["status"] == "DONE"), None)
    if page_stage is not None:               # stage 13: the page is made from the finished report and checked
        try:
            outputs["report.html"] = _page.finish(report_path, project_root=project_root)["sha256"]
        except _page.PageError as exc:       # a page that fails its check is not a done stage: the report says so
            page_stage.update(status="FAILED", why=str(exc), result=None)
            context["results"].pop(13, None)
            done = [s["stage"] for s in stages if s["status"] in ("DONE", "SKIPPED")]
            report["furthest_stage_done"] = max(done) if done else None
            report["stopped_because"] = stopped = f"stage 13 FAILED: {exc}"
            _write_report(report, report_path)
    outputs["report.json"] = replay.sha256_file(report_path)
    noise_file = context["results"].get(9)           # stage 9: the frozen noise file belongs to the run's outputs
    if isinstance(noise_file, dict) and noise_file.get("path"):
        outputs[os.path.basename(noise_file["path"])] = noise_file["sha256"]

    conductor = replay.conductor_provenance()
    record = {"task": "pipeline.run", "commit": conductor["commit"],
              "conductor": conductor, "machine": replay.machine_description(),
              "environment": {"name": "conductor", "python_version": platform.python_version()},
              "inputs": {"request": request_sha}, "outputs": outputs,
              "harness": harness, "model": model, "request_sha256": request_sha, "answer": text_answer,
              "furthest_stage_done": report["furthest_stage_done"], "stopped_because": report["stopped_because"],
              "first_stage": first, "prepared_not_run": prepared, "mass_used": answer.get("mass"),
              "parameters": dict(checks)}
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

from .stages import noise as _noise            # noqa: E402  (stage 9, step 3.2)

register(9, _noise.handler_stage9)

from .stages import vendor as _vendor          # noqa: E402  (stage 8, step 3.1)

register(8, _vendor.handler_stage8)

from .stages import simulate as _simulate      # noqa: E402  (stage 10, step 3.3)

register(10, _simulate.handler_stage10)

from .stages import hardware as _hardware      # noqa: E402  (stage 11, step 3.4)

register(11, _hardware.handler_stage11)

from .stages import analysis as _analysis      # noqa: E402  (stage 12, step 3.5)

register(12, _analysis.handler_stage12)

from .stages import page as _page              # noqa: E402  (stage 13, step 3.6)

register(13, _page.handler_stage13)
