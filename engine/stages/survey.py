"""Stage 0: survey of the machine share and the job plan (docs/METHODS.md section 9; plan 002 step 2.2).

``plan_jobs`` puts jobs into waves (sets of jobs that may run at the same time) by first-fit decreasing: jobs sorted by
memory (largest first; ties by more cores, then by name), each into the first wave in which the memory sum stays
within the cap and the core sum within the number of cores, else into a new wave.  For one resource the number of waves
is at most 11/9 OPT + 6/9 (Dosa 2007, doi:10.1007/978-3-540-74450-4_1).  The plan therefore never exceeds the cap or
the cores and does not depend on the order of the jobs given.

``stage0`` reads the machine share (``config/resources.json`` through ``engine.limits``), measures the idle cores (busy
fraction below ``limits.IDLE_BUSY_BELOW``), the available memory and the jobs already running, and plans the jobs in
the part of the cap that is left.  It answers ``WAIT`` ("MACHINE BUSY ...", no plan) when no core is idle, when free
memory is below the floor, when a job does not fit into what the running jobs leave free, or when free memory minus
the largest wave is below the floor (the stricter reading of kickoff rule 5, METHODS 3).  A job larger than the whole
cap, or an unreadable share file, raises ``limits.LimitError``: that can never be cured by waiting.

``handler`` is the stage-0 handler of ``engine.pipeline``: the jobs are the registered tasks that stages 6 and 7 of the
request's case will run (``projects/su2qc-skqd/stage_tasks.json``; none if the file does not exist yet or the run
stops before stage 6).  Standard library only.
"""
import json
import os
import time

from .. import limits, registry

JOB_FIELDS = ("name", "mem_bytes", "cores", "cpu_seconds")
STAGE_TASKS_FILE = os.path.join("projects", "su2qc-skqd", "stage_tasks.json")
TASK_STAGES = (6, 7, 10, 12)     # the stages whose registered tasks the file lists (replayed by the stage handlers)
POLL_SECONDS = 2.0                      # pause between two surveys while the handler waits for the machine


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == value and abs(value) != float("inf")


def _check_jobs(jobs):
    """``LimitError`` unless ``jobs`` is a list of ``{name, mem_bytes, cores, cpu_seconds}`` with distinct names,
    integer bytes > 0, integer cores 1..``MAX_CORES`` and a number of CPU seconds > 0."""
    if not isinstance(jobs, (list, tuple)):
        raise limits.LimitError("jobs must be a list")
    names = set()
    for job in jobs:
        if not isinstance(job, dict) or any(field not in job for field in JOB_FIELDS):
            raise limits.LimitError(f"every job needs the fields {list(JOB_FIELDS)}, got {job!r}")
        if not isinstance(job["name"], str) or not job["name"]:
            raise limits.LimitError(f"job name must be non-empty text, got {job['name']!r}")
        if job["name"] in names:
            raise limits.LimitError(f"job name {job['name']!r} is used twice")
        names.add(job["name"])
        if not _is_int(job["mem_bytes"]) or job["mem_bytes"] <= 0:
            raise limits.LimitError(f"job {job['name']!r}: mem_bytes must be a positive integer, got {job['mem_bytes']!r}")
        if not _is_int(job["cores"]) or not 1 <= job["cores"] <= limits.MAX_CORES:
            raise limits.LimitError(f"job {job['name']!r}: cores must be an integer 1..{limits.MAX_CORES}, "
                                    f"got {job['cores']!r}")
        if not _is_number(job["cpu_seconds"]) or job["cpu_seconds"] <= 0:
            raise limits.LimitError(f"job {job['name']!r}: cpu_seconds must be a number > 0, got {job['cpu_seconds']!r}")


def plan_jobs(jobs, *, n_cores, max_total_mem_bytes):
    """First-fit-decreasing waves of ``jobs``; ``{"waves": [[name, ...], ...], "wave_mem_bytes", "wave_cores",
    "n_waves"}``.  ``LimitError`` for a job that can never be placed, a repeated name, a missing or non-integer field,
    or ``n_cores`` outside 1..``MAX_CORES``."""
    if not _is_int(n_cores) or not 1 <= n_cores <= limits.MAX_CORES:
        raise limits.LimitError(f"n_cores must be an integer 1..{limits.MAX_CORES}, got {n_cores!r}")
    if not _is_int(max_total_mem_bytes) or max_total_mem_bytes <= 0:
        raise limits.LimitError(f"max_total_mem_bytes must be a positive integer, got {max_total_mem_bytes!r}")
    _check_jobs(jobs)
    for job in jobs:
        if job["mem_bytes"] > max_total_mem_bytes:
            raise limits.LimitError(f"job {job['name']!r} needs {job['mem_bytes']} bytes, more than the whole "
                                    f"memory cap {max_total_mem_bytes}: it can never run")
        if job["cores"] > n_cores:
            raise limits.LimitError(f"job {job['name']!r} needs {job['cores']} cores, more than the {n_cores} "
                                    f"available: it can never run")
    waves = []                                           # each wave: [memory sum, core sum, [names]]
    for job in sorted(jobs, key=lambda j: (-j["mem_bytes"], -j["cores"], j["name"])):
        for wave in waves:
            if wave[0] + job["mem_bytes"] <= max_total_mem_bytes and wave[1] + job["cores"] <= n_cores:
                wave[0] += job["mem_bytes"]
                wave[1] += job["cores"]
                wave[2].append(job["name"])
                break
        else:
            waves.append([job["mem_bytes"], job["cores"], [job["name"]]])
    return {"waves": [w[2] for w in waves], "wave_mem_bytes": [w[0] for w in waves],
            "wave_cores": [w[1] for w in waves], "n_waves": len(waves)}


def stage0(jobs, *, resources=None, meminfo_path="/proc/meminfo", busy_fraction=None, running_bytes=None):
    """Survey the share and plan ``jobs``; ``{"status": "DONE" | "WAIT", "why", "survey", "plan"}``.

    ``busy_fraction`` (``{core: fraction}``) and ``running_bytes`` are measured when None; tests give them."""
    share = limits.load_resources(resources)
    _check_jobs(jobs)
    cap, floor = share["max_total_mem_bytes"], share["min_free_mem_bytes"]
    for job in jobs:
        if job["mem_bytes"] > cap:
            raise limits.LimitError(f"job {job['name']!r} needs {job['mem_bytes']} bytes, more than the whole memory "
                                    f"cap {cap} of the machine share: it can never run")
        if job["cores"] > len(share["cores"]):
            raise limits.LimitError(f"job {job['name']!r} needs {job['cores']} cores, the machine share has "
                                    f"{len(share['cores'])}: it can never run")
    if busy_fraction is None:
        busy_fraction = limits.core_busy_fractions(0.5)
    if running_bytes is None:
        running_bytes = limits.running_job_bytes()
    idle = sorted(limits.pick_idle_cores(busy_fraction, n=limits.MAX_CORES, resources=resources))
    available = limits._mem_available_bytes(meminfo_path)
    cap_left = max(0, cap - running_bytes)
    survey = {"share": {"cores": share["cores"], "max_total_mem_bytes": cap, "min_free_mem_bytes": floor,
                        "nice": share["nice"]},
              "idle_cores": idle, "mem_available_bytes": available, "running_job_bytes": running_bytes,
              "cap_left_bytes": cap_left, "state": "READY"}

    def wait(reason):
        survey["state"] = "BUSY"
        return {"status": "WAIT", "why": f"MACHINE BUSY: {reason}", "survey": survey, "plan": None}

    gib = 1 << 30
    if not jobs:
        survey["state"] = "READY" if idle and available >= floor else "BUSY"
        return {"status": "DONE", "why": "no job to place: nothing to wait for", "survey": survey,
                "plan": {"waves": [], "wave_mem_bytes": [], "wave_cores": [], "n_waves": 0}}
    if not idle:
        return wait(f"no core of the share {share['cores']} is idle (busy fraction below "
                    f"{limits.IDLE_BUSY_BELOW} needed); waiting for {sorted(j['name'] for j in jobs)}")
    if available < floor:
        return wait(f"available memory {available / gib:.2f} GiB is below the floor {floor / gib:.2f} GiB; "
                    f"waiting for {sorted(j['name'] for j in jobs)}")
    for job in sorted(jobs, key=lambda j: j["name"]):
        if job["mem_bytes"] > cap_left:
            return wait(f"job {job['name']!r} needs {job['mem_bytes'] / gib:.2f} GiB but the jobs already running "
                        f"({running_bytes / gib:.2f} GiB) leave only {cap_left / gib:.2f} GiB of the cap "
                        f"{cap / gib:.2f} GiB")
        if job["cores"] > len(idle):
            return wait(f"job {job['name']!r} needs {job['cores']} cores but only {len(idle)} of the share are idle")
    plan = plan_jobs(jobs, n_cores=len(idle), max_total_mem_bytes=cap_left)
    largest = max(plan["wave_mem_bytes"])
    if available - largest < floor:
        return wait(f"the largest wave ({largest / gib:.2f} GiB, jobs {plan['waves'][plan['wave_mem_bytes'].index(largest)]}) "
                    f"would take available memory {available / gib:.2f} GiB below the floor {floor / gib:.2f} GiB")
    return {"status": "DONE", "why": f"{len(jobs)} job(s) planned in {plan['n_waves']} wave(s) on {len(idle)} idle "
                                     f"core(s) within {cap_left / gib:.2f} GiB",
            "survey": survey, "plan": plan}


# ------------------------------------------------------------------------------------------------- pipeline handler
def case_id(request):
    """The coverage table's id of the case of a validated request (``ladder-2x2``, ``ladder-2x3-static``,
    ``plaquette-jmax0.5``)."""
    if request["lattice"] == "ladder":
        return f"ladder-2x{request['Lx']}" + ("-static" if request.get("static_sites") else "")
    return f"plaquette-jmax{float(request['jmax'])}"


def read_stage_tasks(project_root):
    """The checked content of ``stage_tasks.json`` (``None`` if the file does not exist): ``{"stages": {"6": {case:
    {"tasks": [names], "why": text}}, "7": ...}, "long": {case: {"tasks": [names], "why": text}}}``."""
    path = os.path.join(project_root, STAGE_TASKS_FILE)
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as handle:
        document = json.load(handle)

    def bad(text):
        raise ValueError(f"{STAGE_TASKS_FILE}: {text}")

    def check_entries(entries, where):
        if not isinstance(entries, dict):
            bad(f"{where} must be an object {{case id: entry}}")
        for case, entry in entries.items():
            if (not isinstance(entry, dict) or set(entry) != {"tasks", "why"} or not isinstance(entry["why"], str)
                    or not entry["why"] or not isinstance(entry["tasks"], list) or not entry["tasks"]
                    or not all(isinstance(n, str) for n in entry["tasks"])
                    or len(set(entry["tasks"])) != len(entry["tasks"])):
                bad(f"{where}[{case!r}] must be {{\"tasks\": [distinct names], \"why\": text}}")

    if not isinstance(document, dict) or not {"stages", "long"} <= set(document) or \
            set(document) - {"description", "stages", "long"}:
        bad("must be an object with the keys 'stages' and 'long' (and 'description')")
    if not isinstance(document["stages"], dict) or set(document["stages"]) - {str(n) for n in TASK_STAGES}:
        bad(f"'stages' must be an object whose keys are among {[str(n) for n in TASK_STAGES]}")
    for stage, entries in document["stages"].items():
        check_entries(entries, f"stages[{stage!r}]")
    check_entries(document["long"], "long")
    return document


def tasks_at(project_root, request, stage):
    """Names of the registered tasks that stage ``stage`` (one of ``TASK_STAGES``) replays for the case of ``request``."""
    document = read_stage_tasks(project_root)
    if document is None:
        return []
    return list(document["stages"].get(str(stage), {}).get(case_id(request), {}).get("tasks", []))


def long_task_names(project_root, request):
    """Names of the registered long tasks (over the 2-minute rule) of the case: job files only, never run."""
    document = read_stage_tasks(project_root)
    if document is None:
        return []
    return list(document["long"].get(case_id(request), {}).get("tasks", []))


def stage_task_names(project_root, request, stop_limit):
    """Names of the registered tasks that stages 6 and 7 run for the case of ``request`` and that are within
    ``stop_limit`` (the last stage the run may reach); read from ``stage_tasks.json``, which may not exist yet."""
    names = []
    for stage in (6, 7):
        if stage <= stop_limit:
            names += [n for n in tasks_at(project_root, request, stage) if n not in names]
    return names


def local_check_names(coverage_answer, stop_limit):
    """The registered task of the local term check of stage 3, if this request will run it: a constructed ladder whose
    local check is available (``Lx`` up to the geometry limit), and a run that reaches stage 3 (audit 003 N8)."""
    from .. import localcheck
    constructed = coverage_answer.get("constructed") or {}
    return [localcheck.TASK] if constructed.get("local_check") == "available" and stop_limit >= 3 else []


def jobs_for(project_root, names, environments):
    """The jobs (``{name, mem_bytes, cores, cpu_seconds}``) of the registered tasks ``names``."""
    registered = registry.load_project_registries(project_root, environments)
    unknown = [n for n in names if n not in registered]
    if unknown:
        raise registry.RegistryError(f"stage_tasks.json names task(s) that are not registered: {unknown}")
    return [{"name": n, "mem_bytes": registered[n]["cost"]["mem_bytes"], "cores": registered[n]["cost"]["cores"],
             "cpu_seconds": registered[n]["cost"]["cpu_seconds"]} for n in names]


def handler(context):
    """Stage 0 of the pipeline.  Waits up to ``context["wait_seconds"]`` for the machine if a job must run."""
    from .. import pipeline
    names = stage_task_names(context["project_root"], context["request"], context["stop_limit"])
    names += [n for n in local_check_names(context.get("coverage") or {}, context["stop_limit"]) if n not in names]
    jobs = []
    if names:
        jobs = jobs_for(context["project_root"], names, pipeline.environments_of(context))
    resources = context["resources"]
    deadline = time.monotonic() + context["wait_seconds"]
    while True:
        result = stage0(jobs, resources=resources)
        if result["status"] == "DONE" or time.monotonic() >= deadline:
            return {"status": result["status"], "why": result["why"], "result": result}
        time.sleep(min(POLL_SECONDS, max(0.0, deadline - time.monotonic())))
