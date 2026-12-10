# 002 — Survey of the existing pipeline pieces and what they cover

- Date: 2026-12-10 (Day 1)
- Git commit of su2qc-agentic: `b570d37`
- Prompt in force: `prompts/000-kickoff.md`; this survey feeds `prompts/001-v1-build-plan.md`
- Related: `reports/research/001-source-repos-uncommitted-changes.md` (how the clones were made), `docs/design.md` (revision 3.1), `docs/METHODS.md`
- Author: planner agent. Sources read: clone `work/su2qc-skqd` at `33fed93d`, clone `work/su2qc-encoding` at `5f4dd14c`, `work/su2qc-skqd/agentic/000-inventory.md`, and the memory notes in `work/memory-notes/` (lessons paraphrased only; no note text is copied because the notes are not yet screened).

Words used here. A **gate** (in the source repository's sense) is a script that checks one claim and writes `validation/<name>.json` with a `status` (PASS/FAIL), a list of `criteria` (each with `value`, `threshold`, `passed`), a `data` block, `runtime_s` and an `environment` block. A **clone** is my read-only copy of a source repository under `work/`. **Replay** means running an existing gate again, in a scratch copy, and comparing its result file with the stored one. **Equal / Exact / byte-identical** are the three comparison levels defined in `docs/METHODS.md` section 1. A **family** is a frozen set of compressed circuits stored as one gzipped JSON file. **2q count** means the number of two-qubit gates. **Class A / class B** are the two compressed-circuit variants of the source study (A: one fixed circuit per term; B: a state-dependent variant with fewer gates on average).

## 1. What was asked

Survey what already exists for each of the kickoff's pipeline stages 0–13 and for each coverage case (open $2\times L_x$ ladders with quarks and static charges at $j_{\max}=\tfrac12$; the single plaquette at $j_{\max}=\tfrac12$ and $1$): entry points, environment, stored results that can be reused, recorded cost, known failures, gaps; collect the facts needed to build a ladder of any $L_x$ from the 2x4 pieces; flag every place where the coverage table in `docs/design.md` §3 looks wrong.

## 2. What I did

1. Read the inventory, the gate scripts and their result files, the three study folders, the encoding repository's status and gate tables, and the memory-note indexes plus eight notes in full.
2. Replayed nine small gates in scratch copies (never inside the clone) and compared the result files with a prototype of the comparison tool (`scratch/planner/equal_proto.py`, later `scratch/planner/selfcheck/`). Every run: `coding` environment, `nice -n 10 taskset -c 4-7`, at most 10.3 s of CPU.
3. Checked the machine: 20 cores, 31 GiB of memory (about 17–18 GiB available during the survey), load 5–7 from other sessions; tools present: `git`, `tar`, `ssh-keygen`, `systemd-run`, `taskset`, `setsid`, `prlimit`; no `/usr/bin/time`. System Python is 3.14.10; the `coding` environment has Python 3.12.16, numpy 2.5.4, scipy 1.18.1, qiskit 2.5.2, qiskit-aer 0.17.2, cudaq 0.15.1.

## 3. Replay results (measured on 2026-12-10)

Command pattern, run from a scratch tree made with `git archive HEAD <inputs> | tar -x`:
`PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 nice -n 10 taskset -c 4-7 ~/miniforge3/envs/coding/bin/python scripts/<script>`; comparison against `work/su2qc-skqd/validation/<G>.json` with the keys `/runtime_s` and `/environment` removed. CPU time is the `user` time of bash `time`.

| Gate | Script | CPU | Verdict against the stored file |
|---|---|---|---|
| E2 | `scripts/gate_E2.py` | 4.2 s | Equal and Exact; not byte-identical (28 integers, 128 texts, 51 flags, 0 decimals) |
| CS | `scripts/report_circuit_structure.py` | 1.5 s | Equal, not Exact: 2 of 10 decimals differ, largest absolute difference $3.1\times10^{-18}$ on a number of size $4\times10^{-16}$ (pure round-off; the absolute rule decides) |
| E3 | `scripts/gate_E3.py` | 10.3 s | Equal only after also removing `/data/build_time_s` (5 wall-clock timings); not Exact. Side output `data/references.json`: Equal, not Exact, 114 of 179 decimals differ, largest relative difference $4.6\times10^{-13}$ |
| L2 | `scripts/laptop_L2_qiskit_check.py` | 2.3 s | 2 differences, both timing texts at `/data/timing/*/1`; Equal after declaring them volatile |
| L3 | `scripts/laptop_L3_cz_counts.py` | 9.0 s | Gate status FAIL (as stored; the script exits with code 1). Equal and Exact **when the Qiskit transpiler has 2 or more threads**; with exactly one thread (`RAYON_NUM_THREADS=1`, or one core and the variable unset) 16 integers differ (for example the CZ count 35606 becomes 35526). Six runs: 4 cores/unset Equal; 1 core/unset different; 4 cores/1 thread different; 1 core/4 threads Equal; 2 cores/2 threads Equal; 2 cores/unset Equal |
| L5 | `scripts/laptop_L5_cudaq_check.py` | 1.3 s | **Not Equal**: the stored file was made on the laptop with CUDA-Q target `qpp-cpu`; on this machine the script picked target `nvidia` (the graphics card) and the sampled values differ. Disclosure: this run used the graphics card for about 0.5 s |
| CV_2x2_info | `scripts/gate_CV.py --source counts data/hardware/H0_2x2_ibm_kingston/counts --model 2` | 3.8 s | Equal and Exact (12 563 decimals identical) |
| H0_dryrun | `scripts/gate_H0.py --counts data/hardware/H0_dryrun/counts --out H0_dryrun` | 2.1 s | Equal and Exact |
| H0_model | `scripts/gate_H0_model.py` | 0.8 s | 1 difference at `/data/runtimes/analysis_s` (a timing); Equal after declaring `/data/runtimes` volatile |
| CF_estimator_2x2_info | `scripts/cf_estimator_information.py` | — | Not replayed: input `data/cf_trajectories/r_nc.json` was not in my scratch copy. Unverified |

What this means for the build:
- The Equal definition of the kickoff is workable on real files: genuine reruns land within $5\times10^{-13}$ relative, three orders of magnitude inside the $10^{-9}$ tolerance; no rerun needed a looser tolerance.
- Nested timing keys exist and must be declared per task (`/data/build_time_s`, `/data/timing/*/1`, `/data/runtimes`). They cannot be guessed from the top level.
- **Thread count is part of a task.** The L3 result depends on one-thread versus many-thread transpilation. The runner must set the thread variables explicitly from the task, never from the number of cores that happen to be idle.
- **The simulation engine is part of a task.** L5 chooses its CUDA-Q target from the machine. A task that samples must name the target; otherwise the same commit gives unequal results on two machines.
- Gates must run in a scratch copy: E3 rewrites the tracked `data/references.json`; every gate writes `validation/` and `reports/`. The `environment.git_commit` written by a gate in a scratch copy is the commit of whatever repository encloses the scratch folder (here `b570d37` of su2qc-agentic), not the clone's commit: the conductor must record the clone commit itself.
- A gate script's exit code follows its status (L3 exits 1): "the run failed" and "the gate says FAIL, as stored" must be distinguished by an expected exit code in the task.

## 4. Stage-by-stage survey (paths relative to `work/su2qc-skqd` unless they start with `su2qc-encoding/`)

Environment for all entries: conda `coding` unless stated. "Cost" is the recorded `runtime_s` of the stored result or the inventory's table (`agentic/000-inventory.md` §3) unless marked measured.

| Stage (kickoff B) | Entry points that exist | Stored results to reuse | Cost recorded | Gaps / known failures |
|---|---|---|---|---|
| 0 survey machine, plan jobs | none as a script; the inventory §5 lists environments; the ladder study writes `ladder_2x5_2x6_v1/results/env.json` | — | — | to build (M1 runner: idle-core pick, memory admission). No environment lock file exists; four scripts hard-code an interpreter path under `anaconda3` that does not exist on this machine |
| 1 encoding recommendation | `five_encodings_skqd_v1/` (scripts + README); `su2qc-encoding/results/crosscheck/gate-table.json`, `su2qc-encoding/results/j1/crosscheck/gate-table.json` | `five_encodings_skqd_v1/results/counts/{compressed,general}_{twelve,spinnet,lsh}_2x{2,3,4}.json`, `five_encodings_skqd_v1/results/report/five_encodings_report.md`, `validation/ENC_compare.json`, `su2qc-encoding/results/summary/encodings-gate-counts.md` | table lookups: seconds | the recommendation rule itself is not code yet. Only (g², m) = (4, 0.75) and (2, 0.375) were measured |
| 2 compression rules and adopted circuits | `2x4_compression_using_ai_v1/MANUAL_lgt_circuit_compression.md`, `notes/009-family-api.md`, `families.py::get_family` (checks sha256 of each family) | frozen families in `2x{2,3,4}_compression_using_ai_v1/data/families/*.json.gz` (12 files), `ladder_2x5_2x6_v1/families/2x{5,6}_class{A,B}.json.gz` | loading: seconds | rules are prose + archives, not a machine-readable list |
| 3 apply to requested circuits | `get_family`; for 2x5/2x6 `ladder_2x5_2x6_v1/src/l56/families.py`, `c2x4_adapter.py` (rename qubits of 2x4/2x3 term circuits), `scripts/m2_term_identity.py` | the 16 family files above; 2q counts: 2x2 245, 2x3 871, 2x4 (v2) 1492, 2x5 2113, 2x6 2734 (class A, full step) | 2x5/2x6 class B build: 3587 s / 8024 s recorded | families exist only at (g², m) = (4, 0.75). `circuits_ir.py::diag_gates` raises `NotImplementedError` for charged vertices: no circuits with static charges. Construction for $L_x\ge7$ does not exist (section 5) |
| 4 model search for more compression | compression loop of the 2x4 study (`2x4_compression_using_ai_v1/scripts`, `reviews/`), encoding repo `compress/` (briefs, programs, archive, exact verifier) | archives `su2qc-encoding/compress/archive/<encoding>/entries/*.json` | per proposal: seconds to minutes | tied to Claude Code sub-agents today (inventory §9); the harness-neutral loop is Day 5–7 work |
| 5 gate counts against best known | `2x4_compression_using_ai_v1/scripts/report004_tables.py`; `scripts/laptop_L3_cz_counts.py` | `2x4_compression_using_ai_v1/data/report004_tables.json`, `ladder_2x5_2x6_v1/results/m2/classA_2x{5,6}.json`, `classB_*.json`, encoding gate tables | seconds | no single "best known" table across repositories; to generate |
| 6 local tests, HPC job preparation | `scripts/run_gate.py`; ladder `scripts/` with Slurm-free local runs; `gpu_env_v1/` (GPU environment notes) | `ladder_2x5_2x6_v1/results/m2/fullcheck_2x{5,6}_class{A,B}.json` | 2x5 full check 0.13 CPU-h (A), 0.14 (B); 2x6 3.73 CPU-h (A), 2.46 (B) | HPC job files are not generated by any script; parallel acceptance tests have crashed the machine by memory before (memory-note lesson: cap memory per job) |
| 7 correctness by existing physics tests | gates E1, E2, E3, S1, CS, L2 (`scripts/gate_*.py`, `scripts/laptop_*.py`) | `validation/{E1,E2,E3,S1,CS,L2}.json`, `data/references.json`, `ladder_2x5_2x6_v1/results/m1/exact_2x{5,6}_2B={0,2}.json` | E2 4 s, CS 1.5 s, E3 10 s, L2 2 s (measured); **E1 427 s, S1 223 s (over 2 minutes)** | E3's eigen-solver start vector is unseeded: last digits vary (inventory §4). E1 and S1 can only be replayed with the owner's approval |
| 8 vendor circuits, fixed compiler seeds | `scripts/quantinuum_*.py`, `scripts/h0_prepare*.py`; `2x4_compression_using_ai_v1/hardware/` | `data/quantinuum/circuits_2x{2,3,4}*/index.json`, `data/hardware/H0_2x2_prep/circuits`, `data/hardware/K1_2x3_prep`, `validation/Q0P_2x{2,3,4}.json` | seconds to minutes per circuit | **no IonQ circuits at 2x2** (IonQ appears only as noise models for compressed 2x3/2x4 and in cost tables). The transpiler result depends on the thread count (section 3) |
| 9 device-noise lookup, dated file with sources | `2x4_compression_using_ai_v1/noise/` (device specification files with URLs and dates) | `data/quantinuum/devices_20261002.json`, `data/hardware/device_survey_20260922/` | lookup only | a fresh lookup needs the network; frozen files are reusable as they are |
| 10 noisy simulation, fixed seeds | gates L4, S2D, H0_model, QN; `2x4_compression_using_ai_v1/noise/` (trajectory engine) | `validation/{L4,S2D,H0_model,QN_2x2,QN_2x4}.json`, `2x4_compression_using_ai_v1/noise/data/results/index.json` | H0_model 0.8 s (measured); **L4 677 s**; 2x4 Aer checks 750–1310 s per circuit | the 2x2 rows of the compressed-family noise campaign are empty (`n_rows = 0`). Aer seeds: nearby seeds are not independent and the call size changes the random stream (memory-note lesson) — the seed and the call size both belong to the task |
| 11 hardware submission as a signed dry run | `scripts/h0_submit.py` (`--max-qpu-seconds`), `scripts/quantinuum_submit.py` | dry-run sessions `data/hardware/*_dryrun`, real sessions `data/hardware/H0_2x2_ibm_kingston`, `K1_2x3_ibm_kingston` | — | never to be run by an agent. `data/hardware/*/account_check*.json` may hold account identifiers: never copy these as fixtures |
| 12 analysis of counts | `scripts/gate_CV.py`, `scripts/gate_H0.py`, H0_2x2 assemble | `validation/{H0_2x2,CV_2x2_info,H0_dryrun,K1_2x3_fpilot}.json`, counts under `data/hardware/H0_2x2_ibm_kingston/counts` | CV 3.8 s, H0_dryrun 2.1 s (measured); **H0_2x2 assemble 444 s** | full H0_2x2 re-analysis needs approval; the small ones replay Exact |
| 13 interactive HTML | `explain/*.html`, `explain/build_data.py`, `explain/data/*.py` | tracked pages for 2x3 (encodings, test results) | seconds | the newer pages and `explain/data/hw_2x2_runs.*` are untracked in the source and therefore absent from the clone (owner question 1 in `notes/STATUS.md`) |

Files that exist in the source repository but **not in the clone** because they were never committed there: most of `noisy_encodings_skqd_v1/` (its plan, the vendor packages with a dry-run `submit.py`, data, most reports and results, most scripts), `scripts/gate_NCPU_*.py`, and the newer `explain/` pages. Stages 8–12 for the other encodings therefore have no reusable files in `work/` today.

## 5. Facts for building a ladder of any $L_x$ from the 2x4 pieces

Source: `ladder_2x5_2x6_v1/` (prompts 000–001, `src/l56/`, `reports/tests/003-m2-compressed-circuits-2x5-2x6.md`, `results/`).

- Geometry of `Ladder(Lx)`: $L_x$ columns, $2L_x$ sites, $3L_x-2$ links, $L_x-1$ plaquettes, $8L_x-4$ qubits (2x2: 12, 2x3: 20, 2x4: 28, 2x5: 36, 2x6: 44).
- Every non-diagonal Hamiltonian term of 2x5 (17 terms) and 2x6 (21 terms) is identical, to $\le10^{-12}$ and on the same local code words, to a term of 2x4 or 2x3. The circuits are reused by renaming qubits (`l56.c2x4_adapter.rename`; source archives `{"2x4": "it6", "2x3": "L3_it1"}`); diagonal parts come from `CircuitFactory.diag_gates`; a clean-up pass (`pp2`) follows.
- Term maps (target term → source term): 2x5 hop0..11 → 2x4 hop0,1,2,3,4,5,3,7,5,6,4,8 and hop12 → 2x3 hop6; plaq0..3 → 2x4 plaq0,1,1,2. 2x6 hop0..15 → 2x4 hop0,1,2,3,4,5,3,7,5,3,4,5,6,7,8,9; plaq0..4 → 2x4 plaq0,1,1,1,2.
- Class A 2q counts per source term: hop0 130, hop1 52, hop2 110, hop3 168, hop4 130, hop5 134, hop6 124, hop7 130, hop8 114, hop9 52, plaq0 88, plaq1 202, plaq2 96. Sums over terms: 2x3 896, 2x4 1530, 2x5 2164, 2x6 2798, i.e. $+634$ per added column from 2x3 on. After the clean-up pass: 2x5 2113, 2x6 2734.
- Sector dimensions (baryon number 0 / 1): 2x4 12 843 / 8 934; 2x5 250 210 / 185 696; 2x6 4 958 027 / 3 849 850; 2x7 99 439 781 / 79 831 600 (about $\times20$ per column), from `ladder_2x5_2x6_v1/results/sector_dims_tm.json`.
- Limits of the existing code: `l56.Geometry` requires at most 62 qubits, so $L_x\le8$; the term-identity script enumerates every code word (17.3 million at 2x6), so it cannot check $L_x\ge7$ in 2 minutes; the main package's `Model(6)` would need about 43 GiB.
- Consequence: for $L_x\ge7$ the term map is a **rule to be derived and tested** (interior columns repeat with period 2 because of the staggered quarks; the last rung depends on the parity of $L_x$), with gate counts predicted by the $+634$ rule. What can be tested under 2 minutes: the rule reproduces the stored 2x5 and 2x6 maps and counts exactly, and local term matrices on the local code words agree. What cannot: the full-circuit check at $L_x\ge6$ (hours) and any exact spectrum at $L_x\ge7$.

## 6. Where the coverage table of `docs/design.md` §3 differs from the files

1. **Static charges do not reach stage 13 at 2x2.** Only the basis counts (gate E2 at 2x2, 2x3) and exact references (`data/references.json`, keys `2x3+static r=1`, `r=2`) exist. No circuits (`diag_gates` raises for charged vertices), no compressed families, no vendor circuits; the alternative codecs refuse static charges. Static charges stop at stage 7 (reference only).
2. **No IonQ circuits at 2x2.** IonQ exists as noise models for compressed 2x3/2x4 and in cost tables only.
3. **2x3 did have a hardware run**: the pilot K1_2x3_fpilot on ibm_kingston (`data/hardware/K1_2x3_ibm_kingston`, `validation/K1_2x3_fpilot.json`), with a NO-GO conclusion.
4. **2x4 is further than "stage 8 plus analytic"**: stored noisy-trajectory results for Quantinuum and IonQ models, native Quantinuum circuits, `validation/SKQD_2x4.json` and `CV_2x4_plan.json` exist.
5. **2x5 and 2x6 are missing from the table** although exact references and verified compressed families exist (stages 3, 5, 6, 7 stored; noiseless only).
6. **"Any g²" is not covered by stored circuits**: every family file carries `g2 = 4.0, m = 0.75`. Another coupling needs a rebuild and a new exact check.
7. **"Five encodings" of the plaquette at $j_{\max}=\tfrac12$ are three encodings of one theory plus two other models**: twelve, spinnet, lsh encode Kogut–Susskind; rishon (quantum link model) and fuzzy are different theories and are marked "not applicable" at $j_{\max}=1$, where the table has kslink_j1, spinnet_j1, lsh_j1.
8. The main package contains a 2x2 $j_{\max}=1$ truncation check inside gate E3 (exact numbers only, 152 states); no circuits.
9. The plaquette has gate tables and compression archives but **no vendor circuits, noise runs or hardware files** in the encoding repository: it stops before stage 8.
10. The 2x2 row "reaches 13" holds only up to stage 12 in the clone: the 2x2 hardware pages of stage 13 are untracked in the source (owner question 1).

The generated table (milestone 1, `engine/coverage.py`) will replace this list; `tests/acceptance/m1/test_m1_coverage.py` recomputes the main items from the files.

## 7. Lessons taken from the memory notes (paraphrased)

- Pin the linear-algebra thread count to 1 in every worker: the order of nearly degenerate states depends on it.
- Simulator seeds are tied to the call: the same seed with a different number of shots per call gives a different stream, and neighbouring seeds are correlated. Record seed and call size together.
- Wait loops that search the process list for a command name can match themselves; wait on process IDs.
- Several acceptance tests run in parallel without a memory cap have crashed the desktop; cap each job and admit by free memory.
- Since 2026-12-10 two other sessions use fixed core ranges on this machine and cores 18–19 belong to the owner; pick idle cores at run time instead of a fixed range.
- A status-updating script in the source repository rewrites whole tables; never let two writers share such a file (the ledger must be append-only with a lock).
- Agents never submit to a provider; submission scripts have dry-run modes and budget flags that must stay the only path.

## 8. Problems, assumptions, things not verified

- Hermes: the documentation index (https://hermes-agent.nousresearch.com/docs/llms.txt) says profiles live under `~/.hermes/profiles/<name>/` and that the variable `HERMES_HOME` moves the home folder. I could not open the profiles page itself (server error), so this is **unverified**; it matters on Day 5 (kickoff rule 8).
- Replays were made at the clone's current commit only, not at the historical commits listed in inventory §13.
- CF_estimator_2x2_info was not replayed (missing input in my scratch copy).
- The equality of the L3 result for 2 and 4 transpiler threads is an observation on one script, not a guarantee of Qiskit.
- Costs marked "recorded" come from the stored files or the inventory, measured on other days and partly on another machine.
- Cores: the replays of §3 ran on cores 4–7 as my brief said. During the day the coordinator corrected the share to the cores written in `config/resources.json` (7–9, memory cap 3 GiB); everything after the correction (the self-check of the acceptance tests, the measurements in plan §4) ran on that share. The measured CPU times of §3 do not depend on which cores were used.
- One incident: my first self-check of the acceptance tests, run against a deliberately broken runner, left three busy child processes behind (the test detected the fault but did not clean up); the coordinator killed them. The tests now carry their own kernel limits and a cleanup, and the second self-check ended with no process left (plan §7).
- Later measurement through the scratch conductor on the corrected share (plan §4 table): E2 4.7 s / 144 MiB, CS 2.5 s / 583 MiB, E3 12.0 s / 217 MiB, L3 7.9 s / 544 MiB (CPU time / peak memory), all Equal.
