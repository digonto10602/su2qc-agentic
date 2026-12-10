# 001 — Version-1 build plan: conductor, stages, independence check

- Date: 2026-12-10 (Day 1 of 7)
- Git commit when written: `b570d37`
- Author: planner agent
- Trigger: `prompts/000-kickoff.md` (the owner's starter plan; it wins over this file wherever they differ). First plan of the project; nothing was escalated.
- Read with: `reports/research/002-survey-existing-pipeline-coverage.md` (what exists, measured replays), `docs/METHODS.md` (every method and convention used below), `docs/design.md` (background, revision 3.1), `config/resources.json` (the machine share).
- Locked tests written with this plan: `tests/acceptance/m1/` (145 tests, appendix A).

Words. **Conductor**: the plain-Python program (standard library only, no model inside) that accepts a physics request and runs the pipeline. **Task**: one registered command with environment, inputs, outputs, seeds, cost and check. **Gate**: a script of the source repositories that writes `validation/<name>.json` with a PASS/FAIL status and criteria. **Clone**: the read-only copy of a source repository under `work/`. **Replay**: run a gate again in a scratch copy and compare its result file with the stored one. **Equal / Exact / byte-identical**: the three comparison levels of `docs/METHODS.md` §1. **Machine share**: the cores and memory this project may use on the shared desktop, written in `config/resources.json`. **Harness**: the program that drives a language model (Hermes, the fallback loop, Claude Code). **Ledger**: the append-only record of every run.

Rule for every sub-agent that touches code (owner's global rule): if `graphify-out/graph.json` exists, orient with `graphify query "<question>"`, `graphify explain "<symbol>"`, `graphify path "<A>" "<B>"`, `graphify affected "<symbol>"`, `graphify god-nodes` before reading many files; after changing code run `graphify update .`. No graph exists for the clones; do not build one there.

## 1. Goal and shape of the solution

Kickoff "Done means": one command runs a 2x2 request through every stage with hardware as a signed-off dry run; every stage has a test under 2 minutes that a wrong implementation fails; a qualification table per harness-and-model pair; the compression-search check per model; a list of longer runs waiting for approval; a final check that nothing outside the project was written.

Shape (kickoff parts A–E; `docs/design.md` approach B):

```
conductor.py            launcher, standard library only (python3 -I -B conductor.py <command>)
engine/                 compare, ledger, limits, testwrap, signing, guards, registry, replay, coverage   (milestone 1)
                        request, pipeline, stages/*  (milestones 2-3), tools, mcp_server, loop  (milestone 4)
projects/environments.json                     named interpreters, used read-only
projects/su2qc-skqd/registry/*.json            tasks wrapping scripts of work/su2qc-skqd
projects/su2qc-skqd/coverage_rules.json        where to look for evidence, per stage
projects/su2qc-encoding/...                    same for the plaquette
config/resources.json   the machine share (exists; coordinator's file)
owner/                  allowed_signers, approvals/, thresholds.lock.json   (owner's files; protected)
ledger/runs.jsonl       the record of every run (written only by engine/ledger.py)
runs/<id>/              one scratch copy per run (not committed)
results/                generated tables: coverage, replay summary, qualification
adapters/               hermes/, openai_loop/, claude/      (milestone 4)
playbooks/              one per stage                        (milestone 4)
tests/unit/             builder's tests;  tests/acceptance/mN/  planner's locked tests
```

Nothing the pipeline needs lives in a harness: every decision a model may take is a choice from a fixed list checked against a schema (milestone 4), and the conductor alone reproduces every result file.

## 2. Diagnosis: what Day 1 showed (details and numbers in report 002)

No earlier plan failed. Seven facts from the survey decide the design:

1. Real reruns agree with stored results far inside the kickoff tolerance (largest relative difference $4.6\times10^{-13}$); the Equal rule needs no loosening anywhere.
2. Timing keys are nested and differ per gate; they must be declared per task output and must never be able to hide a verdict.
3. Gates write into their own repository (E3 rewrites a tracked reference file): every run happens in a scratch copy made from the clone's commit.
4. The result of a gate can depend on the **number of threads** (L3: 16 integers differ between 1 and $\ge2$ transpiler threads) and on the **simulation engine** chosen from the machine (L5: `nvidia` versus `qpp-cpu`). Both belong to the task definition.
5. A gate's exit code follows its verdict (L3 exits 1 and its stored status is FAIL): the task declares the expected exit code.
6. The coverage table in `docs/design.md` §3 is wrong in ten places (report 002 §6): static charges stop at stage 7, no IonQ circuits at 2x2, 2x5/2x6 exist, only one coupling has circuits, the plaquette stops before stage 8.
7. The desktop is shared: the allowed cores and the memory cap are data (`config/resources.json`, today cores 7–9 and 3 GiB), not constants.

## 3. Method (full definitions in `docs/METHODS.md`)

- **Equal** (METHODS §1): same kinds everywhere; text, integers and flags identical; decimal numbers $a,b$ equal when
  $$|a-b|\le10^{-12}\quad\text{or}\quad|a-b|\le10^{-9}\max(|a|,|b|);$$
  an integer is not a decimal number, a flag is not an integer; list order counts, key order does not; declared volatile keys (JSON Pointers, `*` = one segment, whole segments only) are removed first. **Exact**: identical canonical JSON after the same removal. **byte-identical**: identical SHA-256 of the raw files.
- **Limits** (METHODS §3): ceilings in code (4 cores, never 18–19, 6 GiB, 4 GiB free, 120 s per test); the machine share from `config/resources.json` can only tighten them; CPU time and memory are measured over the whole process tree of the task by polling every $\Delta\le0.25$ s, so $t_{\rm CPU}\le T+p\,\Delta+\delta$ for $p$ busy processes; over a limit the whole session is killed.
- **Ledger** (METHODS §4): hash chain $h_n=\mathrm{SHA256}(\mathrm{canon}\{n,h_{n-1},r_n\})$, one JSON line per run, exclusive lock while appending, no edit function.
- **Replay** (METHODS §5): `git archive HEAD -- <inputs> | tar -x` into `runs/<id>/`, run there under the limits, compare each output with the reference in the untouched clone, write one ledger entry.
- **Signatures and guards** (METHODS §6): OpenSSH file signatures with namespace `su2qc-agentic` against `owner/allowed_signers`; approvals bind to one exact content by SHA-256; everything fails closed.
- **Seeds, threads, engines** (METHODS §2): all three are written in the task and copied into the ledger.
- **Coverage** (METHODS §7; rules in §6 below): computed from files; furthest stage = largest $n$ with stages $0..n$ all `stored`, `runnable`, `optional` or `not-applicable`.

## 4. Interface for milestone 1 (the acceptance tests call exactly these)

The builder first creates every module below with the listed constants and with functions that raise `NotImplementedError`. All code: Python standard library only; must run as `/usr/bin/python3 -I -B` (isolated mode: the launcher inserts its own folder into `sys.path`). Errors are never swallowed silently.

`conductor.py` — commands (each prints JSON on standard output):
- `compare A B [--volatile PTR]... [--kind json|jsonl|bytes]` → exit 0 Equal, 1 not Equal, 2 error (message on standard error).
- `replay TASK [--runs-dir DIR] [--ledger FILE]` → exit 0 when status `EQUAL`, 1 otherwise, 2 on error. Defaults `runs/`, `ledger/runs.jsonl`.
- `coverage [--out DIR]` writes `results/coverage/coverage.json` and `coverage.md`; `lookup REQUEST.json` prints the answer for one request.
- `test2m [--start-dir DIR] ID...` runs test ids through the 2-minute wrapper.

`engine/compare.py`
- `REL_TOL = 1e-9`, `ABS_TOL = 1e-12`
- `numbers_equal(a: float, b: float) -> bool`
- `compare_values(a, b, volatile=()) -> dict` with keys `equal, exact, differences, volatile_removed, n_values`
- `compare_files(path_a, path_b, volatile=(), kind="json") -> dict` — the same keys plus `byte_identical, sha256_a, sha256_b`; malformed JSON raises `ValueError`, a missing file `OSError`.
- A difference is `{"path": <JSON Pointer>, "kind": "type"|"keys"|"length"|"int"|"float"|"text"|"bool"|"bytes", "a":…, "b":…}` (`only_a`, `only_b` for `keys`); order as in METHODS §1.3. `volatile_removed` lists the concrete pointers removed, sorted.

`engine/ledger.py`
- `REQUIRED_FIELDS = ("task", "commit", "environment", "inputs", "outputs", "harness", "model")`, `class LedgerError(Exception)`
- `class Ledger(path)`: `.append(record: dict) -> entry` (`entry = {"seq", "prev", "hash", "record"}`), `.entries() -> list`, `.verify(anchor=None) -> int`, `.head() -> {"seq", "hash"} | None`. `entries`, `verify` and `append` raise `LedgerError` on a damaged file. No other public method changes the file. A record with a key name or value that looks like an access key is refused.

`engine/limits.py`
- `MAX_CORES = 4`, `FORBIDDEN_CORES = {18, 19}`, `MAX_TOTAL_MEM_BYTES = 6 * 2**30`, `MIN_FREE_MEM_BYTES = 4 * 2**30`, `TEST_CPU_SECONDS = 120`, `IDLE_BUSY_BELOW = 0.25`, `class LimitError(Exception)`
- `load_resources(path=None) -> {"path", "cores": [int], "nice": int, "max_total_mem_bytes": int, "min_free_mem_bytes": int}` — `None` means `<project>/config/resources.json`; file keys `cores` (text such as `"7-9"` or `"3,5-6"`), `forbidden_cores`, `max_total_mem_gib`, `min_free_mem_gib`, `nice`; other keys are ignored; the result is tightened by the ceilings (METHODS §3); unreadable → `LimitError`.
- `run_limited(argv, *, cpu_seconds, mem_bytes, cores, wall_seconds=None, cwd=None, env=None, stdout_path=None, stderr_path=None, resources=None) -> {"status": "OK"|"FAILED"|"KILLED_CPU"|"KILLED_MEMORY"|"KILLED_WALL", "returncode", "cpu_seconds", "peak_rss_bytes", "wall_seconds", "cores"}`; `resources` is a path or `None`; a bad request raises `LimitError` before anything starts.
- `core_busy_fractions(sample_seconds=0.5) -> {core: fraction}`; `pick_idle_cores(busy_fraction, n=4, resources=None) -> [int]` (idlest first, ties by number, only inside the share, possibly fewer than `n`, `[]` when none; `n > 4` → `LimitError`)
- `admission(mem_request_bytes, meminfo_path="/proc/meminfo", running_bytes=0, resources=None) -> {"admit": bool, "reason": str}`
- **No core number of the share may appear in engine code** (coordinator's instruction): the set comes from the file at every call.

`engine/testwrap.py`
- `run_tests(test_ids, *, start_dir, cpu_seconds=TEST_CPU_SECONDS, mem_bytes=2**30, cores=None, resources=None) -> {"ok", "cpu_limit_seconds", "tests": [{"id", "status": "PASS"|"FAIL"|"KILLED_CPU"|"KILLED_MEMORY"|"KILLED_WALL", "cpu_seconds", "peak_rss_bytes", "wall_seconds", "returncode", "cores"}]}`; each id (`module.Class.method`, module found in `start_dir`) runs in its own limited process; `cpu_seconds > 120` → `LimitError`; `cores=None` → one idle core of the share (wait up to 120 s, then `LimitError`).

`engine/signing.py`
- `verify(file_path, sig_path, allowed_signers_path, *, identity="owner", namespace="su2qc-agentic", ssh_keygen="ssh-keygen") -> bool` — `False` on every failure, never an exception.

`engine/guards.py`
- `class GuardError(Exception)`; subclasses `ProtectedPathError`, `ThresholdChangeError`, `PaidTaskError`, `LongRunError`
- `check_write(path, project_root)`; `check_changeset(paths, project_root)` (message names the offending path)
- `thresholds_manifest(paths, project_root) -> {relative path: sha256}`; `check_thresholds(lock_file, project_root, approvals_dir, allowed_signers)` (lock file `{"files": {path: sha256}}`)
- `check_task(task, approvals_dir, allowed_signers)`

`engine/registry.py`
- `class RegistryError(Exception)`; `REQUIRED_TASK_FIELDS = ("name", "stage", "repo", "command", "environment", "inputs", "outputs", "seeds", "cost", "check")`; optional fields `env` (text → text), `notes`, `description`, `expected_returncode` (integer 0–255, default 0); any other field is refused.
- `validate_task(task, environments)`; `task_sha256(task) -> str` (SHA-256 of the canonical JSON); `load_environments(path) -> {name: {"python", …}}` (file `{"environments": {...}}`); `load_registry(directory, environments) -> {name: task}` (files `*.json`, each `{"tasks": [...]}`).
- Task rules: `command` a non-empty list of text, never through a shell (`sh`, `bash`, …), `{python}` stands for the environment's interpreter; `stage` an integer 0–13; `inputs` non-empty relative paths without `..`; each output `{"path", "compare": "json"|"jsonl"|"bytes", "volatile": [pointers], "reference"}` with the volatile restrictions of METHODS §1.2; `seeds` a list of `{"name", "value": integer, "where"}`; `cost` `{"kind", "cpu_seconds" > 0, "mem_bytes" in (0, 6 GiB], "cores" 1–4}` plus optional `max_spend`; `check` `{"type": "equal-to-reference"|"exact-to-reference"|"verifier"}`.

`engine/replay.py`
- `replay(task, *, project_root, environments, runs_dir, ledger_path, harness="none", model="none", approvals_dir=None, allowed_signers=None, references_dir=None, cores=None, resources=None, wait_seconds=0) -> {"task", "status": "EQUAL"|"DIFFERENT"|"FAILED"|"KILLED_CPU"|"KILLED_MEMORY"|"KILLED_WALL"|"REFUSED", "comparisons": [{"output", "reference", …compare_files keys…}], "run", "run_dir", "ledger_seq", "refused_by": None|"guard"|"memory"|"cores", "reason": str}`
- Order inside `replay`: guard (`check_task`) → scratch copy and input hashes → admission by memory, then idle cores of the share; if either says no, wait and ask again until `wait_seconds` have passed, then return `REFUSED` with `refused_by` `"memory"` or `"cores"` and the reason (kickoff rule 5: wait, never push in). The command `conductor.py replay` takes `--wait-seconds` (default 600).
- `run_dir` is the folder the command ran in (outputs at `run_dir/<output path>`; the conductor's own files in `run_dir/_conductor/`). Defaults: approvals `owner/approvals`, signers `owner/allowed_signers`, references in the clone.
- Ledger record: `task, task_sha256, commit` (the clone's `HEAD`), `environment {name, python, python_version}`, `inputs {file: sha256}` (every materialised file), `outputs {path: sha256|null}`, `references {path: sha256|null}`, `seeds`, `harness`, `model`, `status`, `run`, `limits {cpu_seconds, mem_bytes, cores}`, short `comparisons`.

`engine/coverage.py`
- `class RequestError(Exception)`; `generate(project_root, clones=None) -> table`; `lookup(table, request) -> answer`
- `table = {"sources": {repo: {"path", "commit"}}, "cases": [{"id", "lattice": "ladder"|"plaquette", "Lx", "static", "jmax", "stages": {"0".."13": {"state", "evidence": [{"path", "sha256", "params"?}], "why"?}}, "furthest_stage", "stopped_because", "encodings"? }], "generic": {...}}`; evidence paths are relative to the project root.
- request fields: `lattice` (text, required), `jmax` (number, required), `Lx` (integer, required for a ladder), `g2` (number, required for a ladder), `m`, `static_sites`, `boundary` (default `"open"`), `Ly`, `quarks`; unknown field or wrong type → `RequestError`.
- `answer = {"covered": bool, "answer": "covered"|"not covered yet", "furthest_stage": int|None, "stopped_because": str, "missing": [{"stage", "what"}], "stages": {...}, "evidence": [...], "encodings"?: [{"name", "model"}]}`.

Project files of milestone 1: `projects/environments.json` (`coding` → `~/miniforge3/envs/coding/bin/python`, `system` → `/usr/bin/python3`), `projects/su2qc-skqd/registry/m1_gates.json` with the four tasks below, `projects/su2qc-skqd/coverage_rules.json`, `projects/su2qc-encoding/coverage_rules.json`.

| task | stage | command | inputs | outputs (volatile keys) | seeds | env | cost (cpu s / memory / cores) | measured 2026-12-10 |
|---|---|---|---|---|---|---|---|---|
| `skqd.gate.E2` | 7 | `{python} scripts/gate_E2.py` | `src`, the script | `validation/E2.json` (`/runtime_s`, `/environment`) | 20260914 (`scripts/gate_E2.py:40`) | — | 30 / 1 GiB / 1 | 4.7 s, 144 MiB |
| `skqd.gate.CS` | 7 | `{python} scripts/report_circuit_structure.py` | `src`, the script | `validation/CS.json` (same two) | 3 (`scripts/report_circuit_structure.py:69`) | — | 30 / 1 GiB / 1 | 2.5 s, 583 MiB |
| `skqd.gate.E3` | 7 | `{python} scripts/gate_E3.py` | `src`, the script, `data/references.json` | `validation/E3.json` (the two + `/data/build_time_s`); `data/references.json` (none) | none (unseeded eigen-solver start, noted) | — | 60 / 1 GiB / 1 | 12.0 s, 217 MiB |
| `skqd.gate.L3` | 5 | `{python} scripts/laptop_L3_cz_counts.py` | `src`, the script | `validation/L3.json` (the two) | none | `RAYON_NUM_THREADS=2` | 60 / 1 GiB / 2; `expected_returncode: 1` | 7.9 s, 544 MiB |

Measured with the planner's scratch prototype through `conductor.py replay`, cores of the machine share; all four `EQUAL`. Cost limits are about 5× the measured CPU time and about 2× the measured peak memory.

## 5. Milestones and steps

Loop per step: builder → tester (mode `step`) → commit. From step 1.3 on, the tester runs every test through the wrapper (`conductor.py test2m`), never bare. Command for a whole file before the wrapper exists:
`nice -n 10 taskset -c <cores of config/resources.json> /usr/bin/python3 -I -B -m unittest discover -s tests/acceptance/m1 -p '<file>' [-k <Class>] -v`.
Only `test_m1_replay.py` needs the physics environment (`coding`, read-only); everything else is standard library only.

### Milestone 1 (Day 1–2): conductor core, replay shown Equal, generated coverage table

| Step | What | Files | Done-check (acceptance ids, see appendix A) | Cost |
|---|---|---|---|---|
| 1.0 | Stubs for every module of §4, launcher, empty `tests/unit/`; add `runs/`, `scratch/`, `ledger/*.lock` to `.gitignore` (coordinator) | `conductor.py`, `engine/*.py` | discovery reports 145 tests; against pure stubs 139 end in `NotImplementedError`, the 2 command-line tests fail on the exit code with the stub's `NotImplementedError` on standard error, 3 pass (constants and error classes only); none ends in `SyntaxError`, `ImportError` or `ModuleNotFoundError` (checked by the planner with `scratch/planner/make_stubs.py`; `pytest --collect-only tests/acceptance` also collects 145) | seconds |
| 1.1 | Runner with limits and machine share | `engine/limits.py` | `test_m1_limits.TestRunLimited.*` (12), `test_m1_limits.TestMachineShare.*` (11) | ≈25 s CPU, < 0.5 GiB |
| 1.2 | **2-minute test wrapper** (kickoff rule 4) and `conductor.py test2m` | `engine/testwrap.py`, `conductor.py` | `test_m1_limits.TestTwoMinuteWrapper.*` (3) | ≈5 s |
| 1.3 | Comparison tool and `conductor.py compare` | `engine/compare.py` | `test_m1_compare.*` (39) | ≈1 s |
| 1.4 | Ledger | `engine/ledger.py` | `test_m1_ledger.TestLedger.*` (14) | ≈1 s |
| 1.5 | Registry validation, hash, loading | `engine/registry.py` | `test_m1_registry.TestValidation.*` (12), `test_m1_registry.TestLoading.*` (2) | < 1 s |
| 1.6 | Signature check and guards | `engine/signing.py`, `engine/guards.py` | `test_m1_guards.*` (23) | ≈2 s |
| 1.7 | Project registry and environments (table of §4) | `projects/environments.json`, `projects/su2qc-skqd/registry/m1_gates.json` | `test_m1_registry.TestProjectRegistry.*` (1) | < 1 s |
| 1.8 | Replay and `conductor.py replay`; running-jobs file for admission (`runs/_running/`, removed on exit) | `engine/replay.py` | `test_m1_replay.*` (13) | ≈60 s CPU in total, each test ≤ 13 s; < 0.6 GiB |
| 1.9 | Coverage rules (§6), generator, `conductor.py coverage` and `lookup`; write `results/coverage/coverage.{json,md}` | `engine/coverage.py`, `projects/*/coverage_rules.json` | `test_m1_coverage.*` (15) | ≈7 s |
| 1.10 | Replay evidence: run `conductor.py replay` for the four tasks, and register and replay the further small gates L2, CV_2x2_info, H0_dryrun, H0_model (volatile keys in report 002 §3); write `results/replay/m1-replay.md` generated from the ledger (task, commit, Equal/Exact/byte-identical, CPU s, peak memory) | registry files, `results/replay/` | every row `EQUAL`; `Ledger.verify()` passes; the head `{seq, hash}` is quoted in the test report | ≈40 s CPU |
| 1.11 | Milestone gate: tester `full` (all 145 through the wrapper, unit tests, `acceptance-check`), auditor, benchmark (suite time), tag `milestone-1` | — | all PASS | ≈90 s CPU, 100 s wall on 3 cores (measured with the prototype) |

Notes for the builder:
- `scratch/planner/selfcheck/` holds the planner's throw-away prototype that passes all 145 tests (not committed, not reviewed, compact style). It proves the tests can be met and settles ambiguous points; production code is written to §4 and METHODS with clear names, docstrings, unit tests and the builder's own care. Known shortcuts of the prototype that production must not keep: coverage rules inside the code instead of `coverage_rules.json`; no running-jobs accounting; no `systemd-run` memory scope; pipes left open in `replay`; terse error messages.
- `test_m1_guards.py` needs the OpenSSH tool `ssh-keygen` (present on this machine) and makes throw-away keys inside its temporary folder only. Never call `ssh-keygen` without `-f <file inside the project>`: without it the tool works on the owner's own key folder.
- Tests write temporary files under `scratch/m1-tests/` and remove them.
- The first acceptance tests that fork busy children leaked processes when run against a deliberately broken runner; they now carry their own kernel limits and a cleanup (`_m1util.CHILD_GUARD`, `mark_children`). Unit tests of the builder that start children must do the same.

### Milestone 2 (Day 3): stages 0–3 and 5–7 on 2x2; ladder construction and counts for any $L_x$

The planner writes `tests/acceptance/m2/` before the milestone starts (coordinator calls the planner with this section); intended tests are named so that work can be prepared.

| Step | What | Done-check (intended) |
|---|---|---|
| 2.1 | Request schema and `conductor.py run REQUEST.json`: validate, look up coverage, run the stages the request allows, report furthest stage and why it stopped; "not covered yet" with what is missing | request round trip on 2x2; a static-charge and a $j_{\max}=1$ ladder request answer as the coverage table says |
| 2.2 | Stage 0 (machine survey from the machine share, job plan within the memory cap) | plan never exceeds the cap for synthetic shares; refuses on a busy share |
| 2.3 | Stage 1 (encoding recommendation computed from the stored count tables; rule: fewest 2q gates among encodings of the requested theory, ties by qubits) | recommendation recomputed by the test from `five_encodings_skqd_v1/results/counts/*.json` and the two gate tables |
| 2.4 | Stage 2 (machine-readable list of compression rules and adopted circuits: family files with SHA-256 from `families.py`, archives) and stage 3 (fetch the family for the request through `get_family` in a scratch copy) | every listed family verifies its SHA-256; the 2q counts equal the family headers |
| 2.5 | Stage 5 (gate counts against the best known across both repositories, generated table) | counts Equal to `report004_tables.json` and to the ladder `classA_2x{5,6}.json` |
| 2.6 | Stage 6 and 7 on 2x2: run the registered small gates (E2, CS, E3, L2) as tasks of a request; prepare (not run) the HPC job files | replay Equal; job files are text with the limits written in; nothing submitted |
| 2.7 | **Ladder for any $L_x$**: term map rule (report 002 §5) as code; per-term and total 2q counts for any $L_x\ge2$ | rule reproduces the stored 2x5 and 2x6 maps exactly; totals equal 896, 1530, 2164, 2798 read from the stored files; $+634$ per column from 2x3 on; $L_x=7,8$ give a prediction marked "not verified by a full check" |
| 2.8 | Local term check that fits 2 minutes: for each *distinct* source term, compare the local matrix on the local code words between the target ladder and its source (no enumeration of all code words) | passes for 2x5, 2x6 against the stored identity results; a deliberately wrong map entry fails |
| 2.9 | Gate: tester full (m1 + m2), auditor, benchmark, tag | |

### Milestone 3 (Day 4): stages 8, 10, 12, 13 on small cases, 9 and 11 as files and dry run

| Step | What | Done-check (intended) |
|---|---|---|
| 3.1 | Stage 8: vendor circuits for 2x2 with the compiler seed and the thread count in the task (IBM via the existing `h0_prepare` path, Quantinuum via `quantinuum_*`); IonQ answers "not covered yet" | circuit metrics Equal to `data/quantinuum/circuits_2x2/index.json` and `data/hardware/H0_2x2_prep`; one thread count changed → different (the L3 effect) |
| 3.2 | Stage 9: device-noise file frozen with date and sources, reusing `data/quantinuum/devices_20261002.json` and the noise study's specification files; no network needed | SHA-256 and source URLs listed; a file without sources is refused |
| 3.3 | Stage 10: noisy simulation on a small case with seed and call size fixed, CPU engine named in the task | H0_model Equal; a cut-down sampling task Equal to itself across two runs and Exact with the same seed and call size |
| 3.4 | Stage 11: hardware submission prepared as a dry run; the paid task is registered with `cost.kind = "qpu-seconds"` and refused without a signed approval | `REFUSED` in the ledger; with a test key in a test project the guard passes and the dry run still submits nothing |
| 3.5 | Stage 12: analysis of the stored counts (CV_2x2_info, H0_dryrun) | Equal and Exact to stored files (measured: yes) |
| 3.6 | Stage 13: generated interactive HTML of every test, result and explanation from the ledger and result files (no hand-typed number) | every number in the page is found in a result file named beside it |
| 3.7 | One command runs the 2x2 request through stages 0–13; gate | |

### Milestone 4 (Day 5): tools, MCP server, fallback loop, Hermes adapter, playbooks

| Step | What | Done-check (intended) |
|---|---|---|
| 4.1 | Tools as commands with JSON schemas; a model's output is a choice from a fixed list checked against the schema | malformed and out-of-list choices are rejected and recorded |
| 4.2 | MCP server (Model Context Protocol: the standard way to offer tools to a harness; specification https://modelcontextprotocol.io) exposing the same tools; standard library only if feasible, otherwise a virtual environment inside the project | tool list equals the command list; a call through MCP writes the same ledger entry as the command |
| 4.3 | Fallback loop inside the conductor for any OpenAI-compatible endpoint (standard library HTTP); key passed by environment variable, never written | a scripted fake endpoint drives one stage; the key never appears in ledger, logs or run folders |
| 4.4 | Hermes adapter: separate profile or home inside the project, sealed (write access only to a scratch copy). **Check Hermes's own help first; if it cannot be separated, stop and ask (kickoff rule 8)** | Hermes's own folders unchanged (hash before/after); session writes only under the scratch copy |
| 4.5 | Claude adapter (optional use of the Claude Agent SDK, MCP, hooks; the conductor must run without them) | same request, same result files |
| 4.6 | One playbook per stage, written from the ledger records and the screened memory-note lessons | each playbook names its tool, its inputs and the check; no copied note text |

### Milestone 5 (Day 6): independence check and first repairs

Kickoff E.4: (a) conductor alone, (b) Claude, (c) Hermes + smallest Nemotron, (d) fallback loop + the same Nemotron, (e) Hermes + a larger NIM model only if (c) fails; three times each; pass = every result file Equal to (a). Steps: 5.1 reference run (a) kept as the reference set; 5.2 list reachable NIM models (documentation and the endpoint's model list; no new key); 5.3 runs (b)–(d); 5.4 read failing transcripts, repair the cause (missing tool, unclear playbook, decision that belongs in the conductor) — never a check. Model calls cost quota: the NIM use is allowed by kickoff rule 6; any other paid call is a `paid-task`.

### Milestone 6 (Day 7): second repairs, compression-search check, qualification table, report

6.1 second repairs; 6.2 compression search with the same small budget per model, every adopted circuit verified exactly, counts against the known best, noiseless observables from each model's circuit compared; 6.3 generated qualification table (one row per harness-and-model pair, one column per stage); 6.4 HTML report and documentation; 6.5 final check that nothing outside the project was written (compare `git status` of the source repositories and file times with report 001's record; read-only, `GIT_OPTIONAL_LOCKS=0`); 6.6 the list of longer runs (§8) with costs, for approval; 6.7 report to the owner.

Part F (matrix elements for sampled states only, a time-step bound without the exact spectrum, tensor-network simulator) only if ahead; tests on 2x2 and 2x3 against existing full results.

## 6. Coverage rules for milestone 1 (data, in `projects/*/coverage_rules.json`)

A stage of a case is `stored` if a file matches (patterns relative to the clone; `{Lx}` is the ladder length). Couplings: evidence that depends on $(g^2,m)$ carries them as `params`, read from the file (`references.json` entries, family headers; for the 2x5/2x6 families, whose headers lack them, from `ladder_2x5_2x6_v1/results/m1/exact_2x{Lx}_2B=0.json`). A lookup with another $g^2$ turns such a stage into `missing` ("stored files exist only at g2 = …").

| Stage | Ladder $2\times L_x$ (su2qc-skqd) | If nothing matches |
|---|---|---|
| 0 | — | `runnable` (computed at request time) |
| 1 | `five_encodings_skqd_v1/results/counts/*_2x{Lx}.json` | `missing` |
| 2 | `2x4_compression_using_ai_v1/MANUAL_lgt_circuit_compression.md`, `notes/009-family-api.md` (not case-specific) | `missing` |
| 3 | family files whose header says `lattice = 2x{Lx}`: `*_compression_using_ai_v1/data/families/*.json.gz`, `ladder_2x5_2x6_v1/families/*_class[AB].json.gz` | `missing` |
| 4 | — | `optional` |
| 5 | `five_encodings_skqd_v1/results/counts/compressed_twelve_2x{Lx}.json`, `ladder_2x5_2x6_v1/results/m2/classA_2x{Lx}.json` | `missing` |
| 6 | `ladder_2x5_2x6_v1/results/m2/fullcheck_2x{Lx}_class[AB].json` | `runnable` if $L_x\le4$ and task `skqd.gate.E3` is registered; else `needs-owner` |
| 7 | `data/references.json` keys `2x{Lx}|…` (static: `2x{Lx}+static…`), `ladder_2x5_2x6_v1/results/m1/exact_2x{Lx}_2B=*.json` | `needs-owner` for $L_x\ge5$, else `missing` |
| 8 | `data/quantinuum/circuits_2x{Lx}/index.json`, `data/hardware/*_2x{Lx}_prep/circuits/*` | `missing` |
| 9 | `data/quantinuum/devices_*.json` (not case-specific) | `missing` |
| 10 | `validation/QN_2x{Lx}.json`, `2x{Lx}_compression_using_ai_v1/noise/data/results/index.json` | `missing` |
| 11 | `data/hardware/*_2x{Lx}_ibm_*/counts/*.json`, `…/session.json` | `needs-owner` |
| 12 | `validation/H0_2x{Lx}.json`, `validation/CV_2x{Lx}_info.json`, `validation/K1_2x{Lx}_fpilot.json` | `missing` |
| 13 | `explain/*2x{Lx}*.html` | `missing` |

Static charges: only stages 7 (keys with `+static`) and the not-case-specific stages 2 and 9 can be `stored`; stage 3 is `missing` because `src/skqd/circuits_ir.py` raises `NotImplementedError` for charged vertices. Ladder cases listed: every $L_x$ found by the stage-3 and stage-7 rules; other $L_x$ are answered from a generic row. Never list `account_check*` files as evidence.

Plaquette (su2qc-encoding), one case per gate table: stages 1 and 5 `results/crosscheck/gate-table.json` ($j_{\max}=\tfrac12$) and `results/j1/crosscheck/gate-table.json` ($j_{\max}=1$), encodings = rows with status `final`, each with its `model`; stages 2 and 3 `compress/archive/<encoding>/entries/*.json`; stage 4 `optional`; stage 0 `runnable`; stages 6–13 `missing` in milestone 1 (stage 8: no vendor circuits exist in the repository). Milestones 2–3 refine stages 6 and 7 for the plaquette.

Not covered (answer "not covered yet" with what is missing): periodic boundaries, more than two legs, other lattices, ladders at $j_{\max}\ne\tfrac12$, $L_x<2$, the plaquette with quarks or at another $j_{\max}$.

## 7. Acceptance tests and tolerances

All in `tests/acceptance/m1/`; run command in `_m1util.py`; fixtures: `fixtures/replay_33fed93d/` (the planner's replay outputs with `PROVENANCE.md`) and `fixtures/wrap_cases/`. Expected values come from files in the clones or from the fixture files; the only typed numbers are the tolerances and limits of the kickoff and the bounds justified here.

| Quantity | Value in the tests | Justification |
|---|---|---|
| Relative / absolute tolerance of Equal | $10^{-9}$ / $10^{-12}$, tested at 0.9× and 1.1× of each | kickoff part A. The 10 % offsets are $10^{5}$ times larger than double-precision spacing at the tested scales, so rounding cannot flip a verdict, and a tolerance wrong by a factor 2 fails (checked: prototypes with $2\times$ and $0.5\times$ the relative tolerance, $2\times$ the absolute one, "and" instead of "or" all fail) |
| CPU overshoot allowed after a limit $T$ | $T+1.5$ s for one process, $T+2.5$ s for three, lower bound $0.8\,T$ | METHODS §3: $t\le T+p\Delta+\delta$ with $\Delta\le0.25$ s; $\delta$ (kill delivery and bookkeeping under load 5–7) below 1.2 s leaves the bounds; a per-process limit would give $3T=9$ s $>5.5$ s. Lower bound: a kill before $0.8\,T$ would mean wrong accounting (clock tick 10 ms, poll 0.25 s ≪ 0.4 s) |
| Children already ended | at most 4 of 6 one-second children under a 3 s limit; CPU $\le T+2.5$ s | counting only live processes lets all 6 finish; with correct counting the 4th child can at most be in flight when the limit is seen |
| Memory | 400 MiB against 150 MiB; 2 × 120 MiB against 200 MiB; 50 MiB against 300 MiB | factors of 2.7, 1.2 and 0.17 around the limit; the interpreter itself uses about 10 MiB, so 240 MiB + 3 × 10 MiB is safely over 200 MiB and 60 MiB safely under 300 MiB |
| Idle threshold | busy fraction 0.24 accepted, 0.26 refused | METHODS §3 (0.25 separates background below 0.1 from a compute job near 1.0) |
| Admission | cases at exactly the cap and exactly the floor admitted, one step beyond refused | integer arithmetic on bytes; no tolerance |
| Replay CPU kill on E3 | limit 2 s, measured CPU $\le3.5$ s | the gate needs 12 s (measured); one process |
| Everything else | exact identity | integers, texts, flags, hashes |

Self-check of the tests (planner, 2026-12-10, scratch prototype in `scratch/planner/selfcheck`, cores of the share):
- Last complete run: 144 of the then 144 tests passed (98 s wall, 89 s CPU). Afterwards one test was added (`test_niceness_comes_from_the_file`) and the replay tests got the `refused_by` / `reason` checks; the next run passed 133 of 145, and the other 12 — all the replay tests that start a gate — stopped with `MACHINE BUSY` because another session's job had taken free memory below the 4 GiB floor (0.5 GiB available at the end). **Those 12 are not re-verified after the last edit**; their Equal assertions are unchanged from the complete run. The tester's first run of step 1.8 settles it.
- Against pure stubs: 139 `NotImplementedError`, 2 command-line failures showing it, 3 passes (constants only), no import or syntax error (`scratch/planner/make_stubs.py`); `pytest --collect-only tests/acceptance` collects 145.
- Deliberate bugs put into the prototype (`scratch/planner/mutate.py`, `mutate2.py`, `mutate3.py`): 52 different ones; 51 make a test fail. The one that does not is numerically the same rule (relative tolerance against $|a|$ instead of $\max(|a|,|b|)$: the two differ only in a window of relative width $10^{-18}$, below double precision). Two bugs survived the first versions of the tests (ledger without the link check; niceness ignored) and each got a new test that now catches it. No process was left behind in the second and third rounds (`scratch/planner/mutate2.log`).

Tests that pin an observed property of the stored files (if one fails with `fixture no longer shows…`, the clone changed — stop and call the planner, do not edit the test): `TestStoredResultFiles.test_cs_is_equal_but_not_exact`, `test_e3_needs_its_nested_timing_key_declared`, `test_l5_other_engine_is_not_equal`, `TestReplayEqual.test_l3_expected_fail_is_still_equal`.

## 8. Longer runs: requests for the owner, not steps

Nothing below is run without a signed `long-run` approval (or, for the graphics card, agreement with the other sessions). CPU times are the recorded ones (report 002 §4); "n.r." = not recorded.

| Run | What it would show | CPU time | Memory | Cheaper check already available |
|---|---|---|---|---|
| Gate E1 (`scripts/gate_E1.py`) | full replay of the basis/Hamiltonian gate Equal | 427 s | n.r. | E2, CS, E3 replayed Equal (seconds) |
| Gate S1 | replay Equal | 223 s | n.r. | the stored `validation/S1.json` is read by later stages |
| Gate L4 (Aer noise-model sampling at 2x2) | stage 10 replay at full size | 677 s | n.r. | H0_model replay (0.8 s); cut-down sampling task of step 3.3 |
| H0_2x2 assemble | stage 12 full re-analysis of the hardware run | 444 s | n.r. | CV_2x2_info and H0_dryrun replay Exact (3.8 s, 2.1 s) |
| 2x4 Aer circuit checks | compressed 2x4 circuits re-verified on a simulator | 750–1310 s per circuit | n.r. (28 qubits: several GiB, above the 3 GiB share) | family SHA-256 check and stored check results |
| 2x5 full circuit checks, class A and B | re-verification of the 2x5 families | 0.13 + 0.14 CPU-h | n.r. | term map and local term check (steps 2.7, 2.8) |
| 2x6 full circuit checks, class A and B | same at 2x6 | 3.73 + 2.46 CPU-h | n.r. | same |
| 2x5 / 2x6 class B builds | rebuild of the class B families | 3587 s / 8024 s | n.r. | stored families with hashes |
| Exact reference 2x5 (one sector) | replay of `exact_2x5_2B=0.json` | n.r. (wall 37.9 s, thread count unknown) | 0.68 GiB recorded | may fit 2 minutes: first try under a 120 s limit, which the runner enforces; if killed it becomes a request |
| Term identity or full check at $L_x\ge7$ | proof that the any-$L_x$ rule holds beyond 2x6 | not known; the code-word enumeration grows about ×20 per column from 17.3 million at 2x6 | above the share | rule reproduces 2x5 and 2x6; local term check |
| Exact spectrum at 2x7 | reference for the first ladder beyond the stored ones | not known; sector dimension $9.9\times10^{7}$ | far above the share | none; "not covered yet" is the honest answer |
| Circuits at another coupling $g^2$ | coverage of "any $g^2$" at stages 3–13 | a rebuild plus checks per lattice (hours at 2x4) | n.r. | exact references exist at $g^2=1,2$ for 2x3 |
| Gate L5 on the graphics card, or pinned to `qpp-cpu` | Equal to the stored laptop result (needs the CPU target) | 1.3 s | small | needs the owner's choice of target and agreement on the graphics card |

## 9. Do-not-retry list (Day 1 experience)

1. Running a gate inside the clone or a source repository — it overwrites tracked files. Always a scratch copy.
2. Trusting `environment.git_commit` written by a gate in a scratch copy — it is the enclosing repository's commit.
3. Removing only top-level timing keys — E3, L2 and H0_model have nested ones.
4. Leaving the thread count to the machine, or forcing one transpiler thread on a task whose reference was made with several (L3 becomes unequal).
5. Letting a sampling script choose its engine (L5).
6. Per-process CPU limits (`RLIMIT_CPU`) or address-space limits (`RLIMIT_AS`) as *the* limit method — wrong for process trees and for numerical libraries. (As a second safety net inside tests they are fine.)
7. Tests that start busy children without their own time limit and cleanup — a broken runner then leaves them running (happened once on 2026-12-10; three processes, killed by the coordinator).
8. Choosing cores outside `config/resources.json`, or writing its core numbers into code or tests.
9. Wait loops that search the process list by command text; parallel test runs without memory caps.
10. Python `==` for flags against integers, floating-point conversion of integers, text normalisation in the comparison.
11. `Model(6)` of the main package (about 43 GiB) and code-word enumeration for $L_x\ge7$.
12. Shell one-liners with inline code that writes files and names outside paths — the confine hook refuses them; put the code in a file under the project.
13. `/usr/bin/time` (absent on this machine); use the runner's own accounting.
14. Copying memory-note text, `account_check*` files or anything key-like into the project.

## 10. Risks and stop conditions

| Risk | Sign | Action |
|---|---|---|
| The machine share is busy (3 cores, also used by the sessions of this project) | wrapper or replay waits, `LimitError` after 120 s | run steps one at a time; never widen the set in code; ask the coordinator |
| Free memory below the 4 GiB floor because of other sessions (seen on 2026-12-10: one foreign job at 18.6 GiB, 0.5 GiB available) | replay tests fail with the text `MACHINE BUSY, NOT A CODE DEFECT` | not a builder failure and not counted as an attempt: check `MemAvailable` before every test run, wait, run again; never lower the floor or the request to get through. Before any run: `grep MemAvailable /proc/meminfo` must show at least 4 GiB plus the task's memory |
| Timing bounds too tight under heavy load | a kill test exceeds $T+1.5$ s although the runner is right | stop; the planner re-derives the bound with measured $\delta$ (do not edit the test) |
| Clone changes (new commit) | fixture-premise assertions fail | stop; planner refreshes fixtures and tests |
| No owner key yet | every paid, long or threshold-changing action is refused | expected; continue with work that needs no signature |
| Hermes cannot be separated from its own set-up | no profile or home option in its help | stop and ask (kickoff rule 8) |
| Smallest Nemotron fails stages | qualification rows FAIL | report plainly (kickoff "Done means"); repair tools/playbooks only |
| 7 days are short for milestones 4–6 | Day 5 not finished by its evening | keep the order of the kickoff; cut Part F first, then the Claude adapter (the conductor-alone path and Hermes are the core); tell the owner |

Stop and ask the owner (kickoff): a check needs more than 2 minutes of CPU; anything would write outside the project or change Hermes's set-up; an acceptance test or tolerance looks wrong; a result contradicts stored references and no bug is found; a key, login, money or push is needed. Also (loop rules): this plan fails twice for the same goal.

## 11. Decisions for the owner

1. **Signature method.** Default here: OpenSSH file signatures (`ssh-keygen -Y sign -n su2qc-agentic`), public key in `owner/allowed_signers` under the name `owner`. Needed from the owner: agreement, and one public key. Until then the conductor refuses everything that needs a signature.
2. **Untracked source content**: the newer `explain/` pages and `explain/data/hw_2x2_runs.*` (stage 13 at 2x2), most of `noisy_encodings_skqd_v1/` (stages 8–12 for other encodings), `scripts/gate_NCPU_*.py`; and the encoding repository's `tests/acceptance/m19`, `m20`. Copy them into `work/` or leave them out?
3. **Gate L5**: pin the CUDA-Q target to `qpp-cpu` (Equal to the stored laptop file expected) or accept the graphics-card target as a new reference? The graphics card is shared.
4. **Admission rule**: the stricter reading (a job may not itself push free memory below 4 GiB) — keep?
5. **Coverage gaps** (report 002 §6): static charges stop at stage 7; no IonQ circuits at 2x2; circuits exist at one coupling only; the plaquette stops before stage 8. Version 1 answers "not covered yet" for these — or should one of them be built (all need longer runs)?
6. **Thread count of L3-like tasks**: registered with 2 transpiler threads because the stored references were made multi-threaded. Agreed?
7. Approvals wanted from the list in §8, if any.

## 12. Expected cost

Milestone 1: the full acceptance suite about 90 s of CPU and 100 s wall on the three cores of the share, peak memory below 0.6 GiB (measured with the prototype); the largest single test about 13 s of CPU (E3 replay). Milestones 2–3: each new test below 30 s of CPU by design, because they compare against stored files. Milestone 5: model calls only; the physics is the same tasks three times per pair (seconds each). No step of this plan needs the graphics card, the network (except documentation and NIM calls from milestone 4 on) or more than 1 GiB per task.

## Appendix A — acceptance test ids of milestone 1 (145)

Id form: `test_m1_<file>.<Class>.<method>`, in `tests/acceptance/m1/`.

- `test_m1_compare.TestNumbers` (6): `test_constants`, `test_relative_boundary`, `test_absolute_boundary`, `test_either_rule_is_enough`, `test_symmetric`, `test_nan_and_infinity`
- `test_m1_compare.TestTypes` (13): `test_identical_integers`, `test_integers_get_no_tolerance`, `test_integer_is_not_a_float`, `test_bool_is_not_an_integer`, `test_text_identical_only`, `test_null`, `test_text_is_not_a_number`, `test_floats_inside_structures`, `test_key_order_is_not_a_difference`, `test_list_order_and_length_are_differences`, `test_missing_and_extra_keys`, `test_pointer_escaping`, `test_exact_implies_equal_and_identity`
- `test_m1_compare.TestVolatile` (5): `test_volatile_keys_are_removed_and_listed`, `test_volatile_matches_whole_segments_only`, `test_wildcard_is_one_segment`, `test_absent_volatile_key_is_harmless`, `test_volatile_cannot_rescue_other_keys`
- `test_m1_compare.TestStoredResultFiles` (14): `test_e2_is_exact_but_not_byte_identical`, `test_cs_is_equal_but_not_exact`, `test_e3_needs_its_nested_timing_key_declared`, `test_references_file_equal_not_exact`, `test_l5_other_engine_is_not_equal`, `test_file_against_itself`, `test_reformatted_copy_is_exact_not_byte_identical`, `test_one_flipped_pass_flag_is_found`, `test_status_change_is_found`, `test_one_integer_off_by_one_is_found`, `test_float_perturbation_on_a_stored_reference`, `test_unreadable_inputs_raise`, `test_bytes_kind`, `test_jsonl_kind`
- `test_m1_compare.TestCommandLine` (1): `test_exit_codes_and_json_output`
- `test_m1_ledger.TestLedger` (14): `test_append_and_read_back`, `test_required_fields`, `test_earlier_bytes_never_change`, `test_no_method_changes_an_entry`, `test_edited_entry_is_detected`, `test_replaced_entry_with_a_valid_hash_is_detected`, `test_removed_middle_entry_is_detected`, `test_removed_first_entry_is_detected`, `test_swapped_entries_are_detected`, `test_forged_line_is_detected`, `test_no_append_onto_a_broken_ledger`, `test_cut_tail_is_detected_with_an_anchor`, `test_secret_values_are_refused`, `test_two_writers_at_once`
- `test_m1_limits.TestRunLimited` (12): `test_normal_completion`, `test_nonzero_exit_is_failed`, `test_cpu_limit_kills`, `test_cpu_limit_counts_the_whole_process_tree`, `test_cpu_limit_counts_children_that_already_exited`, `test_memory_limit_kills`, `test_memory_limit_counts_the_whole_process_tree`, `test_memory_under_the_limit_is_untouched`, `test_wall_limit_kills_a_sleeper`, `test_child_runs_on_the_given_cores_at_the_configured_niceness`, `test_refused_requests`, `test_child_environment`
- `test_m1_limits.TestMachineShare` (11): `test_project_file_is_the_default`, `test_core_outside_the_configured_set_is_refused`, `test_cores_18_and_19_are_refused_even_if_the_file_lists_them`, `test_idle_cores_are_chosen_inside_the_configured_set_only`, `test_more_than_four_cores_is_refused_whatever_the_file_says`, `test_memory_cap_comes_from_the_file_and_can_only_tighten`, `test_niceness_comes_from_the_file`, `test_unreadable_share_refuses_everything`, `test_admission_rule`, `test_measured_core_load`, `test_kickoff_ceilings_are_constants`
- `test_m1_limits.TestTwoMinuteWrapper` (3): `test_each_test_is_limited_and_reported`, `test_default_limit_is_two_minutes_and_cannot_be_raised`, `test_default_cores_come_from_the_machine_share`
- `test_m1_guards.TestProtectedPaths` (6): `test_ordinary_project_paths_are_allowed`, `test_outside_the_project_is_refused`, `test_symlink_out_of_the_project_is_refused`, `test_protected_places_inside_the_project_are_refused`, `test_changeset_check_names_the_offender`, `test_real_project_spot_check`
- `test_m1_guards.TestSignature` (3): `test_verify`, `test_wrong_namespace_and_empty_signers`, `test_missing_tool_fails_closed`
- `test_m1_guards.TestThresholds` (8): `test_unchanged_files_pass`, `test_changed_threshold_is_refused`, `test_removed_file_is_refused`, `test_unsigned_approval_is_not_enough`, `test_strangers_signature_is_not_enough`, `test_owner_signature_for_other_content_is_not_enough`, `test_owner_signature_for_this_content_passes`, `test_second_change_needs_a_second_signature`
- `test_m1_guards.TestPaidAndLongTasks` (6): `test_free_short_task_passes`, `test_paid_task_is_refused`, `test_task_without_a_cost_statement_is_refused`, `test_paid_task_with_owner_signature_passes`, `test_run_over_two_minutes_needs_a_signature`, `test_error_classes`
- `test_m1_registry.TestValidation` (12): `test_complete_task_is_accepted`, `test_every_required_field`, `test_unknown_field_is_refused`, `test_command_is_an_argument_list`, `test_environment_must_be_known`, `test_stage_is_one_of_the_fourteen`, `test_cost_statement`, `test_outputs_and_check`, `test_volatile_keys_cannot_hide_a_verdict`, `test_inputs`, `test_seeds`, `test_task_hash`
- `test_m1_registry.TestLoading` (2): `test_load_directory_and_duplicates`, `test_one_bad_task_refuses_the_whole_registry`
- `test_m1_registry.TestProjectRegistry` (1): `test_m1_replay_tasks_exist_and_point_at_real_files`
- `test_m1_replay.TestReplayEqual` (5, needs the `coding` environment): `test_e2`, `test_cs`, `test_e3_and_its_side_output`, `test_l3_expected_fail_is_still_equal`, `test_unexpected_exit_code_is_failed_not_equal`
- `test_m1_replay.TestReplayRecord` (2): `test_ledger_entry`, `test_harness_and_model_are_recorded`
- `test_m1_replay.TestReplayNegative` (5): `test_flipped_pass_flag_in_the_reference_is_reported`, `test_missing_reference_is_not_equal`, `test_undeclared_volatile_key_is_reported`, `test_cpu_limit_is_enforced_on_the_gate`, `test_long_run_is_refused_without_signature`
- `test_m1_replay.TestReplayCommandLine` (1): `test_one_command_replays_a_gate`
- `test_m1_coverage.TestGeneratedFromFiles` (5): `test_made_up_clone_gives_a_different_table`, `test_sources_are_the_clone_commits`, `test_shape_and_evidence`, `test_evidence_hashes`, `test_generation_is_deterministic`
- `test_m1_coverage.TestLadders` (6): `test_ladder_sizes_come_from_the_reference_files`, `test_compressed_circuit_evidence_matches_the_family_files`, `test_2x2_reaches_the_analysis_of_hardware_counts`, `test_other_coupling_has_no_stored_circuits`, `test_static_charges_stop_before_the_circuits`, `test_long_ladder_has_no_stored_or_quick_exact_reference`
- `test_m1_coverage.TestPlaquette` (2): `test_encodings_come_from_the_gate_tables`, `test_plaquette_has_gate_counts_but_no_vendor_circuits`
- `test_m1_coverage.TestNotCovered` (2): `test_not_covered_requests_say_so_and_name_what_is_missing`, `test_malformed_request_is_an_error_not_a_guess`
