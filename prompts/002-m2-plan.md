# 002 — Milestone 2 plan: request to stage 7 on 2x2, ladder construction for any $L_x$, folded-in fixes

- Date: 2026-12-11 (Day 2 of 7)
- Git commit when written: `dd5327c`
- Author: planner agent
- Trigger: the owner said "start milestone 2" (`notes/STATUS.md`, 2026-12-11). Milestone 1 is done (tag `milestone-1`). Nothing was escalated; this is a scheduled planner run that also resolves the open notes of `reports/audits/001-m1-milestone-audit.md` (N2–N5, N7, N8), `reports/audits/002-m1-milestone-reaudit.md` (notes 3, 4), `reports/tests/006-m1-step-1-5-registry.md` (follow-up 1.5b), `reports/tests/013`–`016`, `reports/benchmarks/001-m1-baseline.md` and `reports/fixes/001-m1-audit-b1-seeds.md` §6.
- Scope: **amends `prompts/001-v1-build-plan.md` for milestone 2 only.** Plan 001 stays in force for milestones 3–6, with the three changes listed in §11 below. `prompts/000-kickoff.md` wins over both.
- Read with: `docs/METHODS.md` (§8–§13 are new, §1, §2, §3, §5, §7 have additions), `reports/research/003-m2-ladder-rule-and-local-check-prototype.md` (prototype numbers behind this plan), `reports/research/002-survey-existing-pipeline-coverage.md` §5.
- Locked tests written with this plan: `tests/acceptance/m2/` (118 tests, appendix A). The 145 tests of `tests/acceptance/m1/` are unchanged and stay locked.

Words. **Request**: the JSON file that states the physics case (lattice, size, cut-off, coupling). **Stage**: one of the 14 steps (0–13) of the kickoff's pipeline. **Family**: one gzipped JSON file holding the compressed circuits of one ladder size and one class. **Class A / class B**: the two kinds of compressed circuits of the source study — A acts correctly on every physical state ("operator" circuits), B only on one given input state. **Term**: one summand of the Hamiltonian (`hop<i>` = one link, `plaq<i>` = one plaquette). **Support** of a term: the qubits it acts on. **Code word**: a bit string of the qubit register that represents a physical (gauge-invariant) state. **Term map**: the table that says, for every term of a long ladder, which term of the 2x4 (or 2x3) ladder it is a copy of. **Wave** (my own word): a set of jobs that the job plan lets run at the same time. **Constructed** (my own label): a result obtained from the term map rule for a ladder size that has no stored files. **Slurm**: the job scheduler of computing clusters; a *job file* is the text file one would hand to its `sbatch` command.

Rule for every sub-agent that touches code (owner's global rule): `graphify-out/graph.json` exists — orient with `graphify query "<question>"`, `graphify explain "<symbol>"`, `graphify affected "<symbol>"`, `graphify god-nodes` before reading many files; after changing code run `graphify update .`. No graph exists for the clones; do not build one there.

## 1. Goal of milestone 2

One command, `conductor.py run REQUEST.json`, takes a physics request, asks the coverage table how far it may go, runs stages 0, 1, 2, 3, 5, 6 and 7 (stage 4, the model search, is optional and skipped), writes a report and a ledger entry, and says the furthest stage and why it stopped. For a ladder of any length $L_x\ge3$ the conductor builds the term map and the class A two-qubit gate counts from the pieces that exist at 2x4 and 2x3, and for $3\le L_x\le8$ it can check the map term by term in seconds. Everything that is not backed by a stored file says so in its output.

## 2. Diagnosis: what milestone 1 left open, and what the prototype showed

Nothing failed; these are corrections of plan 001 and of the milestone-1 code, each with its evidence.

| # | Finding | Evidence | Consequence in this plan |
|---|---|---|---|
| 1 | A replay reads its **reference from the clone's folder**, its inputs from the commit. A gate run inside a clone (E3 rewrites `data/references.json`) would later be compared with itself. | audit 001 N2 | step 2.0b: reference = committed file |
| 2 | An output that is also a declared input is "produced" even if the command never writes it. | found while writing the N2 tests | step 2.0b: `written` flag |
| 3 | A volatile key is checked by name only; a pointer such as `/meta` can hide a nested flag. | audit 001 N3; all 20 registered pointer/reference pairs are clean today (planner check) | steps 2.0a, 2.0b |
| 4 | Stage 6 of 2x2–2x4 is `runnable` because gates E2, CS, E3 exist — these do not check the compressed circuits. Stored verifications of exactly those circuits exist and were unused. | audit 001 N4; 9 files `five_encodings_skqd_v1/results/verify/compressed_*_2x{2,3,4}.json` (all PASS) and the `verification_files` of 8 family headers | step 2.6: stage 6 `stored` with that evidence |
| 5 | The plaquette table mixes three theories; rishon and fuzzy state `comparable_with: []`. | audit 001 N5 | step 2.3: recommendation inside one theory only |
| 6 | Ledger records do not say which conductor commit ran, nor the thread settings; the coverage table does not hash its rules. | audit 001 N7 | steps 2.0b, 2.7 |
| 7 | The inline-code check matches the literal `-c`: `-Ic`, `perl -e` pass, a script's own `-c cfg.json` is refused. | tests 006 R1/R2 | step 2.0a: positional command rule |
| 8 | Seed ranges are written in the seed's *name*. | audit 001 N1, audit 002 note 3 | step 2.0a: `{name, first, count, where}` |
| 9 | The wrapper samples the core load for 0.5 s before every test: 71.6 s of 245.3 s wall (29 %). | benchmark 001 | step 2.0c: one sample serves 5 s |
| 10 | `test_cpu_limit_is_enforced_on_the_gate` failed once at load average 15.5 (0.26 s CPU, 0.85 s wall instead of 2.5 s; output not kept). Suspected: the "MACHINE BUSY" refusal. Not confirmed. | benchmark 001 "Problems" | step 2.0c: busy results are rerun and reported as such; the output tail is kept. A per-process CPU limit would not have helped (do-not-retry 5) |
| 11 | Plan 001 row 2.4 wanted stage 3 through the source function `get_family` (needs Qiskit). The family's content hash is plain SHA-256 of the JSON gate list. | `2x4_compression_using_ai_v1/src/c2x4/families.py::gates_sha256`; all 20 family files re-verified with the standard library in 3.3 s CPU | step 2.4 uses the standard library; the Qiskit conversion moves to step 3.1, where circuits are first needed |
| 12 | Plan 001 row 2.7 said "for any $L_x\ge2$". The rule does not hold at $L_x=2$ (terms `hop0`, `hop2`, `plaq0` of 2x2 match no term of 2x4 or 2x3). | prototype, research 003 §2 | rule domain $L_x\ge3$; 2x2 keeps its own stored family |
| 13 | The sum over terms is **not** an upper bound of a family's gate count: the diagonal part adds gates (38 at 2x5) and the clean-up pass removes more. | `ladder_2x5_2x6_v1/results/m2/classA_2x5.json` | counts are labelled with what they count; savings are reported as observed, never extrapolated |
| 14 | The existing geometry code keeps a code word in one 64-bit integer: 62 qubits at most, so $L_x\le8$ ($8L_x-4=60$). | `ladder_2x5_2x6_v1/src/l56/sector.py` raises at $L_x=9$ | local check available for $3\le L_x\le8$; $L_x\ge9$ is "rule only" |
| 15 | Gate L2 (Qiskit circuits against the numpy reference) is filed under stage 5 in the registry; it is a local correctness test. | `projects/su2qc-skqd/registry/m1_gates_more.json` | the pipeline's stage-to-task map runs it at stage 6; its registration (and hash) is not touched |

## 3. Method

Full definitions, equations and sources are in `docs/METHODS.md`; section numbers below refer to it.

**Stages with code in milestone 2:** 0, 1, 2, 3, 5, 6, 7 (`engine.pipeline.STAGES_BUILT`). Stage 4 is reported `SKIPPED` (optional, kickoff E.6). Stages 8–13 are milestone 3.

**3.1 Request and pipeline (§8).** A request is validated against a closed schema, defaults are filled in and stated, and its identity is the SHA-256 of the canonical JSON of the validated request. The pipeline looks the request up in the coverage table and runs stage $n$ only if every stage $0..n$ is allowed by the table, $n$ is built, and $n\le$ `stop_after`.

**3.2 Job plan (§9).** First-fit decreasing: sort jobs by memory (largest first; ties by more cores, then name); put each into the first wave where $\sum M\le C'$ and $\sum\text{cores}\le n_{\rm idle}$, with $C'=C-M_{\rm running}$ the part of the cap that running conductor jobs leave free. For one resource the number of waves obeys $\mathrm{FFD}\le\tfrac{11}{9}\mathrm{OPT}+\tfrac{6}{9}$ (Dósa 2007, doi:10.1007/978-3-540-74450-4_1). A job file for a long run is Slurm text with `--time` $=\lceil T_{\rm CPU}/60\ \mathrm{s}\rceil$ minutes, `--mem` $=\lceil M/2^{20}\rceil$ M, `--cpus-per-task`; it is never submitted.

**3.3 Encoding recommendation (§10).** Among the encodings of the requested theory, the one whose best stored circuit has the fewest two-qubit gates; ties by fewer qubits, then by name. Ladder: CZ count of the whole step after compilation, median over the recorded compiler seeds 7, 8, 9. Plaquette: CX of the compressed circuit, Kogut–Susskind rows only. A ladder size without a table gets the common winner of all measured sizes, marked `extrapolated`; if the measured sizes disagree, nothing is recommended.

**3.4 Families and counts (§11).** Content hash of a circuit $=\mathrm{SHA256}$ of its gate list written as JSON with separators `,` and `:`; two-qubit count = number of gates acting on two qubits. Both are recomputed for every circuit. Best known of a case = the row with the smallest maximal two-qubit count; rows of different kinds are never silently mixed.

**3.5 Term map rule (§12).** For $L_x\ge3$, columns $c=0..L_x-1$, links `hop(3c)` (bottom), `hop(3c+1)` (rung), `hop(3c+2)` (top), last column one rung `hop(3L_x-3)`, plaquette $p$ between columns $p$ and $p+1$; sources are 2x4 terms unless marked, all signs $+1$:

| Target term | Source |
|---|---|
| bottom link, column $c$ | $c=0$: `hop0`; $1\le c\le L_x-3$: `hop3`; $c=L_x-2$: `hop6` |
| top link, column $c$ | $c=0$: `hop2`; $1\le c\le L_x-3$: `hop5`; $c=L_x-2$: `hop8` |
| rung, column $c$ | $c=0$: `hop1`; $c=L_x-1$: `hop9` if $L_x$ even, `hop6` of **2x3** if $L_x$ odd; otherwise `hop4` if $c$ odd, `hop7` if $c$ even |
| plaquette $p$ | $p=0$: `plaq0`; $p=L_x-2$: `plaq2`; otherwise `plaq1` |

Class A two-qubit count: $N(L_x)=\sum_t n(\text{source}(t))$ with the per-term costs read from `2x4_compression_using_ai_v1/data/report004_tables.json`; hence $N(L_x+1)-N(L_x)=n(\texttt{hop3})+n(\texttt{hop4})+n(\texttt{hop5})+n(\texttt{plaq1})$ for $L_x\ge3$.

**3.6 Local term check (§13).** For each term $t$ of the target with source $t'$ and sign $\sigma$: equal support size, equal set of local code words, and $\max|h_t-\sigma h_{t'}|\le10^{-12}$ on them. The local code words of the target are obtained by a projected sweep: the site-by-site construction of the code words, where after each site only the bits of the support and of the links still open are kept and duplicates are removed. Exact, no enumeration of all code words.

## 4. Interface (the acceptance tests call exactly these; the builder first creates stubs raising `NotImplementedError`)

All modules are standard library only and live in `engine/`. Paths in results are relative to the project root. No function writes into a clone.

**`engine/request.py`**
- `RequestError` — the same object as `engine.coverage.RequestError`.
- `validate(request) -> dict` — new object. Allowed fields: `lattice`, `jmax`, `Lx`, `g2`, `m`, `static_sites`, `boundary`, `Ly`, `quarks` (as in milestone 1) and `theory`, `observable`, `stop_after`. Required: `lattice`, `jmax`; for a ladder also `Lx` (integer, not a flag) and `g2` (finite number). Defaults written into the result: `boundary: "open"`, `static_sites: []`, `theory: "kogut-susskind"`, `observable: "ground_state_energy"`. `theory` must be one of `THEORIES = ("kogut-susskind", "quantum-link", "fuzzy")` (the three models of the source gate tables); `observable` is any text; `stop_after` an integer 0..13; `static_sites` a list of distinct non-negative integers, stored sorted. Anything else raises `RequestError`.
- `sha256(request) -> str` — SHA-256 of the canonical JSON (METHODS §1.3) of `validate(request)`.
- `load(path) -> dict` — reads a file and validates it; a repeated key, a byte-order mark, non-UTF-8 bytes, broken JSON or a non-object raise `RequestError`.
- `engine.coverage.lookup` accepts the three new fields; a theory other than `kogut-susskind` or an observable other than `ground_state_energy` answers "not covered yet" with a `missing` entry `{"stage": null, "what": ...}` whose text contains the word `theory` resp. `observable`.

**`engine/pipeline.py`**
- `STAGES_BUILT = (0, 1, 2, 3, 5, 6, 7)`.
- `run(request, *, project_root, runs_dir, ledger_path, stop_after=None, harness="none", model="none", environments=None, resources=None, wait_seconds=0, clones=None) -> dict` with keys `request` (validated), `request_sha256`, `answer`, `covered`, `coverage` (the lookup result), `stages`, `furthest_stage_done`, `stopped_because`, `missing`, `run_dir`, `report_path`, `ledger_seq`.
  - `stages`: list of `{stage, status, why, result}` in order. Status: `DONE`, `SKIPPED` (stage 4), `STOPPED` (the coverage table does not allow this stage; `why` is the table's `why` of that stage, `result` null; it is the last entry), `WAIT` (stage 0 found the machine share busy for a job that must run; `why` starts with `MACHINE BUSY`), `FAILED`.
  - A stop because of `stop_after` (the smaller of the argument and the request field) or because the next stage is not built adds no entry; `stopped_because` then contains `stop_after` resp. `stage 8`.
  - Not covered: `stages == []`, `furthest_stage_done is None`, `missing` = the lookup's.
  - `report.json` in `run_dir` is the returned dictionary without `ledger_seq`. One ledger record per call: `task: "pipeline.run"`, `inputs: {"request": <request sha>}`, `outputs: {"report.json": <sha of the file>}`, `furthest_stage_done`, `harness`, `model`, plus the fields the ledger requires.
  - Stage results: 0 → `stages.survey.stage0` over the registered tasks stages 6–7 will run (none if the run stops earlier); 1 → `stages.encoding.recommend`; 2 → `stages.families.list_families`; 3 → `stages.families.fetch` for a stored size, or for a constructed size `{"constructed": ladder.term_map(Lx), "local_check": <result of localcheck.local_term_check or its NOT_AVAILABLE>}` (a `FAIL` there makes the stage `FAILED`); 5 → `stages.counts.for_request` resp. `ladder.class_a_counts`; 6 → `{"tasks", "verification_evidence", "jobs"}`; 7 → `{"tasks"}`.
  - `tasks`: list of `{task, status, ledger_seq, refused_by, reason}`, one replay each, in plan order, one after another. Every such ledger record carries `request_sha256`. `verification_evidence` is the coverage table's stage-6 evidence of the case. `jobs` = `stages.jobs.prepare` over every registered task of the case with `cost.cpu_seconds > 120`, written under `run_dir`.
  - Which tasks belong to which stage and case is data: `projects/su2qc-skqd/stage_tasks.json` (`{"stages": {"6": {"ladder-2x2": ["skqd.gate.L2"]}, "7": {"ladder-2x2": ["skqd.gate.E2", "skqd.gate.CS", "skqd.gate.E3"]}}, "long": {"ladder-2x2": ["skqd.gate.E1"]}}`, each entry with a `why`).
- `conductor.py run REQUEST.json [--runs-dir D] [--ledger F] [--stop-after N] [--harness H] [--model M] [--wait-seconds S]`: prints the report as JSON. Exit code 0 = covered and no stage `FAILED` or `WAIT`; 1 = "not covered yet"; 2 = error (`RequestError: ...` on standard error, nothing on standard output); 3 = a stage `FAILED` or `WAIT`.

**`engine/stages/survey.py`**
- `plan_jobs(jobs, *, n_cores, max_total_mem_bytes) -> {"waves": [[name, ...], ...], "wave_mem_bytes": [...], "wave_cores": [...], "n_waves": int}`; a job is `{name, mem_bytes, cores, cpu_seconds}`. `LimitError` for a job that can never be placed, a repeated name, a missing or non-integer field, `n_cores` outside 1..4.
- `stage0(jobs, *, resources=None, meminfo_path="/proc/meminfo", busy_fraction=None, running_bytes=None) -> {"status": "DONE"|"WAIT", "why", "survey", "plan"}`. `survey`: `share {cores, max_total_mem_bytes, min_free_mem_bytes, nice}`, `idle_cores` (busy fraction $<0.25$), `mem_available_bytes`, `running_job_bytes`, `cap_left_bytes`, `state` (`READY`/`BUSY`). `busy_fraction=None` measures (`limits.core_busy_fractions`), `running_bytes=None` reads `limits.running_job_bytes()`. Plan = `plan_jobs(jobs, n_cores=len(idle_cores), max_total_mem_bytes=cap_left)`. `WAIT` (plan null, `why` starting `MACHINE BUSY` and naming the job) when no core is idle, available memory is below the floor, available memory minus the largest wave is below the floor, or a job does not fit into `cap_left`. A job larger than the whole cap, or an unreadable share file, raises `LimitError`. With no job to place the status is `DONE`.

**`engine/stages/encoding.py`**
- `recommend(request, *, project_root, clones=None) -> {"recommended", "basis", "metric", "candidates", "ranking", "per_encoding", "measured_sizes", "other_models", "why"}`. `basis`: `measured`, `extrapolated` or `none` (then `recommended` is null). `metric`: `cz_median` (ladder) or `headline_cx` (plaquette). Candidate: `{encoding, variant, step, n_2q, cx, qubits, source {path, sha256, pointer}}`. `per_encoding[e]`: `{n_2q, qubits, variant, step}` of its best candidate. `other_models`: `[{encoding, model, why}]`. `clones` = `{repository name: path}` as in `coverage.generate`.
- Coverage lookup of a plaquette: every entry of `encodings` gains `block`, `same_theory`, `comparable_with` (read from the gate table); the answer gains `ignored_fields` (`["g2"]` if the request states a coupling, which the plaquette tables do not depend on; else `[]`).

**`engine/stages/families.py`**
- `FamilyError`.
- `list_families(project_root, clones=None) -> {"families", "rules", "archives", "sources"}`. Family entry: `path, sha256, name, lattice, class, n_circuits, n_2q {min, max}, g2, m, n_qubits, content_verified, tracked` (plus `kmin`, `addon_of` when the header has them). `rules`: `[{path, sha256}]` of the compression manual and the family note. `archives`: `[{folder, n_entries, entries [{path, sha256}]}]` of `work/su2qc-encoding/compress/archive/*/entries/*.json`, entries sorted by path.
- `verify_family(path) -> {"ok", "bad", "n_circuits", "n_2q {min, max}", "sha256"}`; `bad` = circuit ids (file order) whose recomputed content hash or two-qubit count differs from the circuit's metadata.
- `fetch(request, *, project_root, run_dir, family_class="A", clones=None) -> {"family", "source_path", "sha256", "path", "verified", "n_circuits", "n_2q", "circuits": [{circuit_id, n_2q, content_sha256}]}`. Selection: families of the request's lattice and class that cover the full range of $k$ (no `kmin` in the header, name not ending in `_operator`); fewest two-qubit gates of the largest circuit, then name. `FamilyError` if the coverage lookup does not say stage 3 is `stored` for this request (size, coupling), if the class is not `A` or `B`, or if verification fails; nothing is left in `run_dir` then.

**`engine/stages/counts.py`**
- `best_known(project_root, clones=None) -> {"rows", "best", "best_other_models", "sources"}`. Row: `kind, case, name, n_2q {min, max}, qubits, source {path, sha256, pointer}`; kinds `family` (+ `class`), `encoding-step` (+ `encoding, variant, step`; `name` = `encoding/variant/step`), `plaquette-headline`, `plaquette-general` (+ `model`; `name` = encoding). `case` uses the coverage table's ids. `best[case]`: `{kind, name, n_2q, qubits, model}` = smallest `n_2q.max`, ties by qubits, kind, name, over rows without a model or of the Kogut–Susskind model. `best_other_models[case][model]` for the other models. `sources[repository] = {path, commit}`.
- `for_request(request, fetched, table) -> {"case", "request {family, kind, n_2q}", "best_same_kind {name, n_2q}", "best_any_kind {name, kind, n_2q}", "is_best_of_its_kind", "gap_to_best_any_kind", "note"}`; same kind = family rows of the same class.
- `write_outputs(table, out_dir) -> [paths]` writes `best-known.json` and `best-known.md`.

**`engine/stages/jobs.py`**
- `slurm_time(cpu_seconds) -> "HH:MM:00"`; `job_file(task) -> str`; `prepare(tasks, out_dir) -> [{task, path, sha256, task_sha256, time, mem, cpus, submitted: False, needs: "long-run approval"}]`. Job-file text: first line `#!/bin/bash`; `#SBATCH` lines `--job-name=<task name>`, `--nodes=1`, `--cpus-per-task`, `--mem`, `--time` and no account, queue, partition or mail line; a comment block with `PREPARED, NOT SUBMITTED`, the task's SHA-256 and the words `long-run approval`; `export` lines for the task's `env` and `PYTHONDONTWRITEBYTECODE=1`; the command with `"$SU2QC_PYTHON"` in place of the interpreter. Deterministic (no date, host or home path); written without execute permission; no scheduler command is ever called.

**`engine/ladder.py`**
- `geometry(Lx) -> {"Lx", "n_sites", "n_links", "n_plaquettes", "n_qubits", "terms"}` for integer $L_x\ge2$; `terms` = `hop0..`, then `plaq0..`.
- `term_map(Lx) -> {"Lx", "rule": "term-map-v1", "terms": {name: {source_lattice, source_term, sign}}}` for $L_x\ge3$; `ValueError` otherwise.
- `class_a_counts(Lx, project_root, clones=None) -> {"Lx", "per_term", "sum_over_terms", "per_column_increment", "sources [{path, sha256}]", "basis", "verified", "what_is_counted", "cleanup_savings_observed"}` (+ `family_n_2q` only where a full class A family exists). `basis`: `stored` if such a family exists at this $L_x$, else `constructed`, and then `verified` contains `not verified by a full check`. `what_is_counted` is exactly `two-qubit gates of the class A term circuits, diagonal group excluded, before the clean-up pass`. `cleanup_savings_observed`: `{"<Lx>": sum_over_terms − family count}` for every $L_x\ge3$ that has a full class A family.

**`engine/localcheck.py`**
- `MAX_LX = 8`.
- `local_term_check(Lx, *, project_root, environments, runs_dir, ledger_path, term_map=None, cores=None, resources=None, wait_seconds=0, harness="none", model="none") -> dict`: `status` (`PASS`, `FAIL`, `NOT_AVAILABLE`, `REFUSED`, `KILLED_*`, `FAILED`), `Lx`, `n_qubits`, `terms {name: {support, n_local_states, source {lattice, term, sign, source_support}, relation, max_abs_diff, pass}}`, `n_terms`, `n_pass`, `tolerance` ($10^{-12}$), `method` (`projected-sweep`), `verified` (contains `not verified by a full check`), `run {cpu_seconds, peak_rss_bytes, ...}`, `run_dir`, `ledger_seq`, `refused_by`, `reason`. `relation` is what the matrices show (`identical`, `negative` or null); `max_abs_diff` $=\max|h_t-\sigma h_{t'}|$ for the map's sign $\sigma$ (null when supports or local code words differ); `pass` is recomputed by the conductor from these numbers. A map that is not for this $L_x$ or misses a term, or a bad $L_x$, raises `ValueError` before anything runs. $L_x>$ `MAX_LX`: `NOT_AVAILABLE`, `reason` naming the 62-qubit limit, `run` null, no ledger entry.
- The numerical part is the project script `projects/su2qc-skqd/scripts/local_term_check.py` (numpy; run in the `coding` environment through the runner, in a scratch copy), registered as task `skqd.check.local_terms`: `check {"type": "verifier"}`, `parameters {"Lx": {"type": "integer", "min": 3, "max": 8}}`, `inputs ["src/skqd"]`, `untracked_inputs ["ladder_2x5_2x6_v1/src/l56"]`, `project_inputs [the script]`, `seeds []`, `env {"OMP_NUM_THREADS": "1", ...}` (all five thread variables at 1), cost 60 s CPU / 1 GiB / 1 core, output `local_term_check.json` in the run folder. A map given by the caller is written into the run folder and read by the script; the record then also holds its SHA-256. Ledger record: `parameters {"Lx": n}`, every input file with its hash, `untracked_inputs` (the files that are not in the clone's commit), `project_inputs {path: sha256}`, status = the check's status.

**`engine/registry.py`** (additions)
- `volatile_offenders(pointers, document) -> sorted list of JSON Pointers` (METHODS §1.2).
- `seed_values(seed) -> list of integers`; seeds are `{name, value, where}` or `{name, first, count, where}` with integer `count` $\ge2$.
- Optional task fields `untracked_inputs`, `project_inputs` (paths under `projects/` only), `parameters` (`{name: {"type": "integer", "min", "max"}}`; `{name}` in the command), check type `verifier` (no reference needed). All are part of the task's SHA-256.
- Command rule (METHODS §2.7).

**`engine/replay.py`** (changes): result and ledger record gain `reference_source` (`"HEAD"` or `"directory"`), `worktree_differs`; every comparison gains `written`; status `REFUSED` with `refused_by: "volatile"`; records gain `conductor {commit, dirty}`, `threads`, `machine {n_cpus, cpu_model, mem_total_bytes}` (no host name), and where they apply `parameters`, `untracked_inputs`, `project_inputs`, `request_sha256`.

**`engine/testwrap.py`** (changes): `SAMPLE_MAX_AGE_SECONDS = 5.0`, `MAX_BUSY_RETRIES = 5`; `run_tests(..., busy_retries=2, busy_pause_seconds=5.0)`; every test entry gains `attempts`, `busy_attempts`; new status `BUSY`.

**`engine/coverage.py`** (changes): `sources[repo].rules_sha256`; `generator {path, sha256}`; every evidence entry gains `tracked`; every stage gains `case_specific` and, where it applies, `basis`; every case gains `highest_case_specific_stored_stage`; lookups of constructed ladders ($L_x\ge7$ at the coupling of the stored pieces) gain `constructed: {"rule": "term-map-v1", "verified": "not verified by a full check", "local_check": "available" | "not available"}`, their stages 3 and 5 are `runnable` with `basis: "constructed"`, the `why` of stage 3 contains `not verified by a full check`, and stage 3 carries the same `local_check` value (`available` for $L_x\le8$). Stage 1 without a count table is `runnable` with `basis: "extrapolated"` when `stages.encoding` can extrapolate. Stages 6 and 7 of a constructed ladder stay `needs-owner`, stage 7 stays in `missing`, and `stopped_because` names `stage 6`. At another coupling nothing is constructed (stage 3 not `runnable`). `case_specific` is false for stages whose rule points at documents shared by all ladders (2 and 9 today), true otherwise.

## 5. Steps

One step = one builder run + one tester run (mode `step`). Ids are relative to `tests/acceptance/m2/`; `X.*` means every test of that class (appendix A). Cost = CPU time of the step's acceptance tests on one core of the share; memory is the peak of one test.

| Step | What | Files | Done-check (must turn green) | Cost |
|---|---|---|---|---|
| 2.0a | Registry rules: command rule (follow-up 1.5b), seed ranges, the three new task fields and `verifier`, `volatile_offenders`. Data: re-register gate CV with two range seeds; register gate E1 (`scripts/gate_E1.py`, CPU limit 900 s, 3 GiB, 1 core, volatile `/runtime_s`, `/environment`) — never run without approval. Replay CV once (its task hash changed) and note the new ledger head. The unit test `tests/unit/test_registry_seeds.py::test_a_seed_range_states_its_range_and_first_value` is replaced by one that checks `first` and `count` against the source constant. | `engine/registry.py`, `projects/su2qc-skqd/registry/*.json`, unit tests | `test_m2_registry.TestVolatileAgainstReference.*` (4), `TestCommandRule.test_inline_code_in_any_spelling_is_refused`, `.test_script_options_belong_to_the_script`, `.test_the_script_must_be_a_declared_input`, `TestSeedRanges.*` (3), `TestNewTaskFields.test_task_hash_covers_the_new_fields`, `.test_untracked_and_project_inputs_and_parameters` — 12 tests; all of m1 still green | < 2 s; CV replay 4 s |
| 2.0b | Replay: reference from the committed file (N2), `written` flag, refusal on a volatile pointer that hides a flag or verdict in the reference (N3), provenance fields (N7). | `engine/replay.py`, `engine/ledger.py` if needed | `test_m2_replay_fixes.*` — 10 tests; m1 replay tests still green | 12 s (E2 replay 5 s); 0.5 GiB |
| 2.0c | Wrapper: load-sample cache, busy rerun, `BUSY` status. The tester keeps `output_tail` of every non-PASS test in its report. | `engine/testwrap.py`, `conductor.py test2m` | `test_m2_testwrap.*` — 9 tests; then the tester re-measures the m1 suite through the wrapper and compares with benchmark 001 (expected: 50–68 s less wall) | 15 s |
| 2.1 | Request schema, pipeline skeleton (lookup, report, ledger record, stop rules), `conductor.py run`. Stubs for every module of §4. | `engine/request.py`, `engine/pipeline.py`, `engine/stages/__init__.py`, `conductor.py`, `engine/coverage.py` (three request fields) | `test_m2_request.TestSchema.*` (5), `TestRun.test_ladder_at_jmax_one_is_not_covered_yet`, `.test_unknown_observable_is_not_covered_yet`, `TestCommandLine.test_exit_codes` — 8 tests | < 5 s |
| 2.2 | Stage 0: survey and job plan. | `engine/stages/survey.py` | `test_m2_survey.*` (11), `test_m2_request.TestRun.test_static_charges_stop_where_the_table_says` — 12 tests | < 5 s |
| 2.3 | Stage 1: encoding recommendation; theory handling of the plaquette lookup (N5); coverage stage 1 `runnable` with `basis: "extrapolated"` where no table exists but all measured sizes agree. | `engine/stages/encoding.py`, `engine/coverage.py`, `projects/*/coverage_rules.json` | `test_m2_encoding.*` (9), `test_m2_request.TestRun.test_stop_after_in_the_request_and_as_an_argument` — 10 tests | < 10 s |
| 2.4 | Stage 2 (list) and stage 3 (verified fetch). | `engine/stages/families.py` | `test_m2_families.*` (14), `test_m2_request.TestRun.test_round_trip_on_2x2`, `TestCommandLine.test_one_command_runs_a_request` — 16 tests | 4 s per test that lists (3.3 s for the 20 files), 60 s in total; 0.25 GiB |
| 2.5 | Stage 5: best-known table and the request's counts. | `engine/stages/counts.py` | `test_m2_counts.*` (10), `test_m2_request.TestRun.test_the_coverage_table_decides_how_far_a_request_goes` — 11 tests | 45 s in total |
| 2.6 | Stages 6 and 7 on 2x2: stage-to-task map, replays as tasks of a request, job files; coverage stage 6 of 2x2–2x4 `stored` from the circuit verifications (N4). | `engine/stages/jobs.py`, `engine/pipeline.py`, `projects/su2qc-skqd/stage_tasks.json`, coverage rules | `test_m2_stage67.*` (4), `test_m2_ladder.TestCoverageOfConstructedLadders.test_stage_6_of_the_small_ladders_rests_on_stored_circuit_verifications` — 5 tests | 40 s (L2 3 + E2 5 + CS 4 + E3 21 s measured at load 13, plus the stages before); 0.55 GiB |
| 2.7 | Ladder for any $L_x\ge3$: geometry, term map rule, class A counts; coverage of constructed ladders, table provenance (N7), case-specific stored stage (N8). | `engine/ladder.py`, `engine/coverage.py`, coverage rules | `test_m2_ladder.TestGeometry.*` (2), `TestTermMap.*` (4), `TestCounts.*` (4), `TestCoverageOfConstructedLadders` except the stage-6 test (6) — 16 tests; m1 coverage tests still green | < 15 s |
| 2.8 | Local term check: project script, task registration, conductor function; pipeline stage 3 of a constructed ladder calls it. | `projects/su2qc-skqd/scripts/local_term_check.py`, `engine/localcheck.py`, registry file | `test_m2_localcheck.*` (7), `test_m2_registry.TestNewTaskFields.test_local_term_check_task_is_registered`, `TestCommandRule.test_registered_tasks_still_load` — 9 tests. Tester also runs `conductor.py run` on a 2x7 request and reports the furthest stage (expected 5) | 5–9 s per run (measured: 4.9, 5.9, 7.1, 8.8 s at $L_x=5..8$), about 45 s in total; 0.48 GiB |
| 2.9 | Gate: tester `full` (m1 + m2, unit tests, `acceptance-check`), auditor, benchmark, tag `milestone-2`. | — | 145 + 118 acceptance tests | about 6 min CPU through the wrapper |

Order: 2.0a → 2.0b → 2.0c → 2.1 → … → 2.9. Steps 2.0a–2.0c first because every later step writes ledger records and runs through the wrapper.

## 6. Acceptance tests and tolerances

All 118 tests are new; none of milestone 1 is changed and no tolerance is loosened. Every test failed against commit `dd5327c` for the right reason (missing module, missing function, missing field or the old behaviour): 118 of 118, 35 s wall, 27 s CPU, command in §12. `pytest --collect-only tests/acceptance` collects 263 tests (145 + 118) without errors.

Expected values are read by the tests from files of the clones, or computed by the tests' own independent code (`_m2util.py`: family hashing, count-file ranking, first-fit decreasing, exact bin packing). The only numbers typed into tests are tolerances and limits:

| Quantity | Value | Justification |
|---|---|---|
| Local term check, $\max\lvert h_t-\sigma h_{t'}\rvert$ | $\le10^{-12}$ | The source study's own bar (`m2_term_identity.py`, `TOL`). Matrix elements are of order 0.25–0.71 in double precision ($2.2\times10^{-16}$ relative); measured differences are exactly $0.0$ for all terms at $L_x=3..8$ and in the stored results. A wrong source differs by $2\max\lvert h\rvert=1.41$ (wrong sign, measured) or already in the support (16 against 14 qubits, measured). |
| Wrong-sign case must show a difference | $>10^{-3}$ | Measured 1.414; the bound is nine orders above the tolerance and three below the effect, so it only says "clearly not round-off". |
| Peak memory of the 2x6 check | $<1\ \mathrm{GiB}$ | Measured 472 MiB; the stored full enumeration needed 2.2 GiB. The bound separates the two methods with a factor 2 on each side. |
| CPU time per check | $\le120$ s | Kickoff rule 4; measured 4.9–8.8 s. |
| Number of waves | $\mathrm{OPT}\le n\le\tfrac{11}{9}\mathrm{OPT}+\tfrac69$ | Theorem (Dósa 2007); tested only where memory is the single binding resource (every job above a fifth of the cap), OPT by exhaustive search for $\le9$ jobs. |
| Idle core | busy fraction $<0.25$ | METHODS §3, unchanged. |
| Load samples for six short tests | 1 or 2 | Six tests take 1–3 s, the sample is valid 5 s; 2 allows one expiry on a loaded machine. |
| Everything else | exact equality | integers, texts, hashes, lists. |

Tests that pin an observed property of the stored files (marked `# premise` in the code): if one fails on its premise line, the clone changed — stop and call the planner; do not edit the test.

Tests that need the `coding` environment (read-only, through `projects/environments.json`): `test_m2_localcheck.*`, `test_m2_stage67.TestPipelineThroughStage7.*`, `test_m2_replay_fixes.TestRecordProvenance.test_real_gate_record`. All others are standard library only.

What these tests do **not** show (honest limits): the pipeline's stage 3 for a constructed ladder is covered only by the tester's run in step 2.8, not by a locked test; parallel execution inside a wave is not built; no test runs a job file.

## 7. Open notes: resolved or deferred

| Note | Decision |
|---|---|
| Audit 001 N2, N3, N4, N5, N7, N8 | Steps 2.0b; 2.0a + 2.0b; 2.6; 2.3; 2.0b + 2.7; 2.7. |
| Audit 002 note 3 (seed `{first, count}`) | Step 2.0a. Compatible with the locked m1 tests (checked: they refuse only missing or non-integer values). |
| Audit 002 note 4 (E3: absolute margin about 3) | **Deferred, watch only.** Reason: the two measured replays are Equal; changing the tolerance is not justified by any failure. If E3 turns `DIFFERENT` with all differences below $10^{-11}$ absolute on decimals near zero: stop and call the planner. |
| Tests 006 follow-up 1.5b | Step 2.0a. |
| Benchmark 001: load sample | Step 2.0c. |
| Benchmark 001: one failure at load 15.5 | Step 2.0c (rerun on the busy marker, output kept). If the same test fails **without** the marker: stop, planner (plan 001 §10, timing bound). |
| Benchmark 001: `test_m1_coverage` rebuilds the table in every test (32 s CPU) | **Deferred.** Reason: the m1 tests are locked and correct; only their cost is high. The m2 coverage tests build the table once per class. |
| Fixes 001 §6: library-default seeds, ARPACK | METHODS §2.1, §2.5 (text only). |
| `static_sites` convention | METHODS §7. |
| Parallel execution of a wave | **Deferred to milestone 3.** Reason: two replays started together would each pick "the idlest cores" from the same sample and can land on the same core; needs a core reservation first. The plan is computed and reported; execution is one job after another. |
| Proof of the term map rule for $L_x\ge9$ without the 62-qubit code | **Deferred.** Reason: needs new numerical code (an induction on the boundary states of the sweep) that no stored result can test. Stated as "rule only" in every output. |
| Qiskit conversion of a family (`get_family`) | Moved to step 3.1 (finding 11). |

## 8. Owner decisions

Steps that depend on an open decision use the default below until the owner answers. None blocks milestone 2.

| # | Decision | Default used | Steps |
|---|---|---|---|
| A | **How a constructed ladder is reported.** $L_x\ge7$: stage 1 `runnable` (extrapolated encoding), stage 3 and 5 `runnable` with `basis: "constructed"` and the text "not verified by a full check", stage 6 `needs-owner` (the full check is a long run) → furthest stage 5. 2x5 and 2x6: stage 1 extrapolated → furthest stage 7 instead of 0. Coordinator's interim reading (strict furthest stage) is kept. | as described | 2.3, 2.7 |
| B | **Extrapolated encoding recommendation** ("spin network" for $L_x\ge5$ because it wins at 2x2, 2x3, 2x4 in every variant). The owner may prefer "missing" instead. | extrapolate, flagged | 2.3 |
| C | **Busy rerun in the wrapper** (a test refused by the shared machine is rerun up to 2 times after 5 s; never counted as PASS) and the 5 s load-sample cache. Both read kickoff rule 5 ("wait, never push in"). | on | 2.0c |
| D | Plan 001 §11.1 **signature key**: still open. Gate E1 is registered so that its job file can be written; it stays refused. | refuse | 2.0a, 2.6 |
| E | Plan 001 §11.2 **untracked material**: the local check uses `ladder_2x5_2x6_v1/src/l56` (already copied into the clone, not in its commit). Every record and evidence entry marks such files (`untracked_inputs`, `tracked: false`). | use, marked | 2.7, 2.8 |
| F | Plan 001 §11.4 **admission rule** (a job may not itself push free memory below 4 GiB): stage 0 applies it to the largest wave. | keep | 2.2 |
| G | Plan 001 §11.5 **coverage gaps**: unchanged; requests for another theory or observable answer "not covered yet". | not covered yet | 2.1, 2.3 |

## 9. Do-not-retry list (additions to plan 001 §9)

1. Listing all code words of a ladder with $L_x\ge7$ (17.3 million at 2x6, 2.2 GiB and 92 s there, about ×20 per column).
2. Applying the term map rule at $L_x=2$, or guessing sources by formula for it.
3. Calling the sum over terms an upper bound, or extrapolating the clean-up savings (25, 38, 51, 64 at $L_x=3..6$ are observations).
4. `Geometry(Lx)` of the source code for $L_x\ge9$ (raises; do not widen the integer type in the clone).
5. A per-process CPU limit (`RLIMIT_CPU`) as the cure for the one flaky failure: the failed run used 0.26 s of CPU, it was not over any limit.
6. Matching forbidden options by text (`"-c" in command`): the rule is positional.
7. Reading a reference from the clone's folder when the clone has a commit.
8. Typing a recommended encoding, a gate count or a term map into code: all are computed from files; the made-up-clone tests catch it.
9. Importing Qiskit or numpy into `engine/`: the conductor stays standard library only; numerical work is a registered task in the `coding` environment.
10. Running replays of one wave in parallel before a core reservation exists.
11. Editing a locked m1 test to make a new field fit: every change of this plan was checked to be compatible with them.

## 10. Risks and stop conditions

| Risk | Sign | Action |
|---|---|---|
| A change of coverage states breaks a locked m1 test | `test_m1_coverage` fails after 2.3, 2.6 or 2.7 | stop the step; the m1 tests win; call the planner (checked in advance: `test_long_ladder…` allows stage 3 not `stored`, furthest $<7$, stage 7 in `missing`) |
| The new command rule refuses a registered task | `test_registered_tasks_still_load` fails | fix the registration's `inputs`, not the rule |
| Gate E1's volatile keys are unknown (never replayed here) | first approved run is `DIFFERENT` on timing keys only | re-register with the keys found; needs a new approval (the hash changed) |
| The machine share is busy | tests end `BUSY` | not a builder attempt; wait and rerun; never widen the share |
| The clone changes | a `# premise` line fails | stop; planner |
| The local check disagrees with the rule at $L_x=7$ or 8 | status `FAIL` | stop and ask the owner: this would contradict the stored 2x5 and 2x6 results or reveal a size-dependent effect |
| Best-known rows mislead (a 2-circuit class B file is "best" at 2x5) | reader confusion | the table keeps `kind`, `class` and a note; do not filter rows silently |

Stop and ask the owner: anything in plan 001 §10's list; a locked test or tolerance looks wrong; this plan fails twice for the same step.

## 11. Changes to plan 001 for later milestones

1. Step 3.1 gains the Qiskit conversion of a fetched family (`get_family` in a scratch copy), moved from row 2.4.
2. Parallel execution of a wave (core reservation) is added to milestone 3 as a small step before stage 10.
3. Plan 001 §6's rule "stage 6 `runnable` from gates E2, CS, E3" is replaced by this plan's N4 rule.

## 12. Commands

- All m2 tests, plain: `nice -n 10 taskset -c <cores of config/resources.json> /usr/bin/python3 -I -B -m unittest discover -s tests/acceptance/m2 -p 'test_m2_*.py'` (check `grep MemAvailable /proc/meminfo` $\ge4$ GiB first).
- One id through the wrapper: `/usr/bin/python3 -I -B conductor.py test2m --start-dir tests/acceptance/m2 <module.Class.method>`.
- Collection check: `<coding python> -B -m pytest --collect-only -q -p no:cacheprovider tests/acceptance` with `PYTHONDONTWRITEBYTECODE=1`.

## Appendix A — acceptance test ids of milestone 2 (118)

- `test_m2_request.TestSchema` (5): `test_defaults_are_filled_and_stated`, `test_error_class_is_shared_with_coverage`, `test_malformed_request_is_an_error_not_a_guess`, `test_request_file_must_be_clean_json`, `test_request_hash_is_canonical`
- `test_m2_request.TestRun` (6): `test_ladder_at_jmax_one_is_not_covered_yet`, `test_round_trip_on_2x2`, `test_static_charges_stop_where_the_table_says`, `test_stop_after_in_the_request_and_as_an_argument`, `test_the_coverage_table_decides_how_far_a_request_goes`, `test_unknown_observable_is_not_covered_yet`
- `test_m2_request.TestCommandLine` (2): `test_exit_codes`, `test_one_command_runs_a_request`
- `test_m2_survey.TestJobPlan` (4): `test_a_job_that_can_never_run_is_refused`, `test_number_of_waves_against_the_optimum`, `test_plan_is_first_fit_decreasing`, `test_plan_never_exceeds_the_cap_or_the_cores`
- `test_m2_survey.TestStageZero` (7): `test_busy_cores_are_not_planned_on`, `test_job_too_large_for_the_share_is_refused_not_planned`, `test_jobs_already_running_take_their_part_of_the_cap`, `test_plan_on_an_idle_share`, `test_refuses_on_a_busy_share`, `test_the_cap_and_the_cores_come_from_the_file`, `test_unreadable_share_refuses`
- `test_m2_encoding.TestLadder` (5): `test_every_candidate_names_its_file`, `test_made_up_tables_give_another_answer`, `test_no_extrapolation_when_the_measured_sizes_disagree`, `test_recommendation_is_recomputed_from_the_count_files`, `test_size_without_a_table_is_marked_extrapolated`
- `test_m2_encoding.TestPlaquette` (4): `test_lookup_says_which_rows_share_the_theory_and_that_g2_is_not_used`, `test_other_theories_are_listed_apart_and_never_compared`, `test_recommendation_among_the_kogut_susskind_rows`, `test_requests_for_another_theory_are_not_covered_yet`
- `test_m2_families.TestList` (7): `test_contents_are_verified_not_copied_from_headers`, `test_every_family_file_is_listed_with_its_hash`, `test_file_hashes_are_those_of_the_family_note`, `test_ladder_study_families_match_their_build_results`, `test_listing_is_deterministic`, `test_rules_documents_and_plaquette_archives_are_listed`, `test_untracked_copies_are_marked`
- `test_m2_families.TestVerify` (4): `test_count_that_disagrees_with_the_gates_is_found`, `test_one_changed_gate_is_found`, `test_sound_family_passes`, `test_unreadable_family_is_an_error`
- `test_m2_families.TestFetch` (3): `test_fetch_copies_the_verified_family_into_the_run_folder`, `test_no_family_for_a_size_without_a_file`, `test_the_newer_cheaper_2x4_family_is_chosen_by_rule`
- `test_m2_counts.TestRows` (6): `test_cases_are_those_of_the_coverage_table`, `test_encoding_step_rows_equal_the_count_files`, `test_family_counts_equal_the_stored_tables_of_the_compression_study`, `test_family_rows_are_recounted_from_the_gate_lists`, `test_ladder_study_counts_equal_its_stored_results`, `test_plaquette_rows_equal_the_gate_tables`
- `test_m2_counts.TestBest` (4): `test_best_known_per_case_is_the_smallest_row`, `test_plaquette_best_stays_inside_one_theory`, `test_request_counts_against_the_best_known`, `test_written_table`
- `test_m2_stage67.TestJobFiles` (3): `test_job_file_text`, `test_prepare_writes_text_files_and_submits_nothing`, `test_time_format`
- `test_m2_stage67.TestPipelineThroughStage7` (1): `test_2x2_request_runs_its_gates_and_prepares_job_files`
- `test_m2_ladder.TestGeometry` (2): `test_bad_lengths`, `test_counts_of_sites_links_plaquettes_qubits`
- `test_m2_ladder.TestTermMap` (4): `test_2x4_maps_onto_itself`, `test_rule_reproduces_the_stored_maps_exactly`, `test_rule_reproduces_the_term_sources_written_in_the_families`, `test_structure_for_any_length`
- `test_m2_ladder.TestCounts` (4): `test_every_added_column_costs_the_same`, `test_observed_savings_of_the_clean_up_pass_are_read_from_the_files`, `test_sources_and_honest_labels`, `test_totals_equal_the_stored_sums`
- `test_m2_ladder.TestCoverageOfConstructedLadders` (7): `test_beyond_the_existing_geometry_code_only_the_rule_remains`, `test_highest_stored_stage_that_belongs_to_the_case`, `test_long_ladder_is_constructed_and_says_so`, `test_other_coupling_is_not_constructed_either`, `test_provenance_of_the_table`, `test_stage_6_of_the_small_ladders_rests_on_stored_circuit_verifications`, `test_stored_sizes_are_not_called_constructed`
- `test_m2_localcheck.TestAgainstStoredIdentity` (2): `test_2x5`, `test_2x6`
- `test_m2_localcheck.TestWrongMapFails` (3): `test_incomplete_or_malformed_map_is_refused_before_anything_runs`, `test_source_with_another_support_fails`, `test_source_with_the_opposite_sign_fails`
- `test_m2_localcheck.TestBeyondTheStoredSizes` (2): `test_2x7_passes_and_is_recorded`, `test_lengths_beyond_the_geometry_code_are_not_available`
- `test_m2_replay_fixes.TestReferenceIsTheCommittedFile` (4): `test_clean_clone_reports_nothing_unusual`, `test_edited_reference_in_the_folder_is_not_used`, `test_explicit_reference_folder_is_named_as_such`, `test_reference_overwritten_by_the_gate_itself_cannot_make_it_pass`
- `test_m2_replay_fixes.TestOutputThatIsAlsoAnInput` (2): `test_output_not_written_by_the_command_is_not_equal`, `test_output_rewritten_with_the_same_content_is_equal`
- `test_m2_replay_fixes.TestVolatileAgainstTheReference` (2): `test_harmless_volatile_keys_still_pass`, `test_pointer_whose_subtree_holds_a_flag_is_refused_before_the_run`
- `test_m2_replay_fixes.TestRecordProvenance` (2): `test_real_gate_record`, `test_tiny_record_names_conductor_threads_and_machine`
- `test_m2_registry.TestVolatileAgainstReference` (4): `test_flags_words_and_verdict_keys_are_found_at_any_depth`, `test_integers_are_not_flags`, `test_registered_tasks_hide_nothing`, `test_run_metadata_may_be_volatile`
- `test_m2_registry.TestCommandRule` (4): `test_inline_code_in_any_spelling_is_refused`, `test_registered_tasks_still_load`, `test_script_options_belong_to_the_script`, `test_the_script_must_be_a_declared_input`
- `test_m2_registry.TestSeedRanges` (3): `test_cv_task_states_its_two_seed_ranges_as_ranges`, `test_expand`, `test_range_form`
- `test_m2_registry.TestNewTaskFields` (3): `test_local_term_check_task_is_registered`, `test_task_hash_covers_the_new_fields`, `test_untracked_and_project_inputs_and_parameters`
- `test_m2_testwrap.TestLoadSample` (5): `test_a_busy_sample_is_never_reused`, `test_an_old_sample_is_not_used`, `test_every_call_starts_with_a_fresh_sample`, `test_one_sample_serves_the_tests_that_follow_quickly`, `test_still_refuses_when_the_share_stays_busy`
- `test_m2_testwrap.TestMachineBusy` (4): `test_busy_test_is_run_again_and_reported`, `test_ordinary_failure_is_final_at_once`, `test_retry_count_is_bounded`, `test_test_that_stays_busy_is_busy_not_pass`
