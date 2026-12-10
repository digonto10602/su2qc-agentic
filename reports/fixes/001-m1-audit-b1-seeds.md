# Fix 001: milestone-1 audit B1 (unrecorded L3 seed), N1 (CV baseline seeds), N6 (circular anchor), N8 (gate verdict column)

- Date: 2026-12-10
- Git commit at start: `9d6caa8` (working tree changes listed below, not committed)
- Plan in force: `prompts/001-v1-build-plan.md` (under `prompts/000-kickoff.md`); conventions `docs/METHODS.md` §1 (Equal), §2.1 (seeds)
- Related reports: `reports/audits/001-m1-milestone-audit.md` (B1, N1, N6, N8), `reports/tests/012-m1-step-1-10-replay-evidence.md` (external head seq 7), `reports/tests/014-m1-gate-full.md`
- Clone: `work/su2qc-skqd` @ `33fed93d` (read only; nothing written there)
- Machine share: every run on cores 7-9, `nice 10`; free memory before every run $\ge 13$ GiB ($\gg 4$ GiB floor + 1 GiB task cap)

## 1. The failure

The audit found that the registry entry of gate L3 states `"seeds": []`. METHODS §2.1 defines that as "this task draws no random numbers". Yet every transpilation in L3 is a seeded random search (B1). It also found that gate CV_2x2_info records only one of its two seed families (N1). The brief also asked for the following:

- a check of every registered task for other unrecorded seeds;
- an evidence report with one row per task (the latest), superseded entries listed, and an honest anchor statement (N6);
- a column showing the gate's own verdict (N8);
- a regression test.

## 2. Hypotheses and experiments

| # | hypothesis | experiment | result |
|---|---|---|---|
| H1 | L3 draws a library-default transpiler seed that the registry omits | read `src/skqd/circuits_qiskit.py:104-113`; dynamic trace (below) | **confirmed**: `transpile_counts(..., seed: int = 7)` at line 105, passed as `seed_transpiler=seed` to Qiskit `transpile` at line 112; the script calls it without a seed at `scripts/laptop_L3_cz_counts.py:50, 54, 60` (8 calls, optimization level 3) |
| H2 | CV draws the random-baseline seeds 23..222 without recording them | trace | **confirmed**: `np.random.default_rng(int(s))` at `scripts/gate_CV.py:195` for $s = 23,\dots,222$ (200 consecutive integers, 4800 generator constructions; constant `RANDOM_SEEDS = [23 + j for j in range(200)]` at `scripts/gate_H0_2x2.py:50`) |
| H3 | other registered tasks draw seeds the registry does not record (including library defaults and unseeded sources) | trace of all 8 commands + static scan | **refuted** beyond H1/H2: details below |
| H4 | the schema (one integer per seed entry) needs a change to represent a range honestly | check the existing convention and the existing unit test `test_seeds_match_the_source_lines` | **refuted**: the existing convention (`draw_seeds_2030_to_2049_first`, value = first, `where` = the line defining the range) states the full range; no schema change |

### Dynamic trace (the main experiment)

Script `scratch/fixer/seedtrace.py`, driver `scratch/fixer/trace_all.py`, summary `scratch/fixer/summarise.py`. For each registered task the driver does the following:

- unpacks the task's declared inputs at the clone's `HEAD` (as `engine/replay.py` does);
- runs the task's exact command and environment in a 1 GiB `systemd-run` scope;
- wraps these random-number entry points first:
  - `numpy.random.default_rng`, the global `np.random.*` draws and `np.random.seed`;
  - Python `random` (the global draws and `seed`);
  - Qiskit `transpile` / `generate_preset_pass_manager` (`seed_transpiler`);
  - `AerSimulator(...)`, `.from_backend`, `.run` (`seed_simulator`);
  - SciPy `eigsh` (`v0`);
  - every draw that ARPACK makes from its generator, including a restart request `ido = 4` (SciPy 1.18.1 `arpack.py:630-633, 832-839`).

For each call the trace records the value and the caller `file:line` inside the clone copy, and whether the call happened while a module was being imported. Versions: numpy 2.5.4, scipy 1.18.1, qiskit 2.5.2, qiskit-aer 0.17.2. Cost: about 60 s of CPU for all eight tasks. I ran the full trace twice by mistake, so about 1 min of extra CPU was used on cores 7-9.

Run-time seed sources (calls made at import time are listed afterwards):

| task | seed source observed | values | call site | in registry before | after |
|---|---|---|---|---|---|
| E2 | `default_rng` | 20260914 | `scripts/gate_E2.py:40` | yes | yes |
| CS | `default_rng` | 3 | `scripts/report_circuit_structure.py:69` | yes | yes |
| E3 | ARPACK start vector, **unseeded** (`eigsh(v0=None)`), 7 draws at each site | none | `src/skqd/exact.py:74`, `:77` | documented in notes ("Unseeded") | unchanged |
| L3 | `transpile(seed_transpiler=7)` × 8 | 7 | `src/skqd/circuits_qiskit.py:112` (default at `:105`) | **no** (B1) | yes |
| L2 | `transpile(seed_transpiler=11)`, `AerSimulator(seed_simulator=11)`, `run` with 11 | 11 | `src/skqd/circuits_qiskit.py:209, 183, 239` (default at `:214`) | yes | yes |
| CV_2x2_info | `default_rng` | $2030,\dots,2049$ (20) | `scripts/gate_CV.py:1339` (constant at `:74`) | first value only, range in the name | unchanged |
| CV_2x2_info | `default_rng` | $23,\dots,222$ (200) | `scripts/gate_CV.py:195` (constant `scripts/gate_H0_2x2.py:50`) | **no** (N1) | yes |
| CV_2x2_info | ARPACK generator created unseeded (`eigsh(v0=ones)` at `scripts/gate_CV.py:204`), 2200 calls | **0 draws** | SciPy internal | — | stated in notes |
| H0_dryrun | none | — | — | `[]` | `[]` |
| H0_model | none at run time (the seeded Aer samples are read from disk; `SCHEDULE_SEED` 7 is copied into the output) | — | — | 7 recorded | unchanged |

Import-time generators: Qiskit `quantum_info/operators/random.py:38` and `samplex.py:49`, and SciPy `stats/_distribution_infrastructure.py` (values 2354873452 and 615681484984984, plus `None`). These are created when the module loads. They come from lazy imports such as `from scipy.stats import poisson` inside a function, or the first `transpile` call. The gates never draw from them, so they are not task seeds. `RandomState` is not used anywhere in `src/` or `scripts/` (grep: 0 hits).

### Static scan (prototype `scratch/fixer/static_seeds.py`)

The scan reads the main script of each task with Python `ast`. It looks for calls to `src/skqd` functions with an integer seed default, and for integer-literal seeds. It finds exactly:

- L3: 7 (missing);
- L2: 11;
- E2: 20260914;
- CS: 3.

A static rule over *all* named seed constants of a script gives false alarms. `gate_CV.py` also holds `SEEDS = (20260914, 1, 2)` and `EXT_SEED_OFFSET = 1000000` for code paths that the registered command never reaches. So the CV seeds are checked against the traced table, not by that rule (section 4). In the first version of the lint, functions were matched by bare name. That flagged every script's `main` against a `main` in `src/skqd/campaign33/stats.py`, which draws seed 33. The final lint resolves each call through the file's imports, keyed by (module, function).

## 3. Root cause

This was a data error in the registry, not a code bug. L3's only random source is the default argument `seed: int = 7` of a library function, two calls deep (script → `cq.transpile_counts` → Qiskit `transpile(seed_transpiler=...)`). The script itself contains no seed, so a reading of the script alone showed none. The output file `validation/L3.json` does not record the seed either. CV's second seed family sits in a constant imported from another script (`gate_H0_2x2.RANDOM_SEEDS`). Nothing in the pipeline checked a registry entry's seeds against the code it runs.

## 4. Changes (diff summary)

- `projects/su2qc-skqd/registry/m1_gates.json`, L3:
  - `"seeds": [{"name": "seed_transpiler", "value": 7, "where": "src/skqd/circuits_qiskit.py:105"}]`;
  - the notes now explain the path (script lines 50/54/60 → line 112, 8 transpilations at level 3) and say that `validation/L3.json` does not record the seed.
- `projects/su2qc-skqd/registry/m1_gates_more.json`, CV_2x2_info:
  - added `{"name": "random_baseline_seeds_23_to_222_first", "value": 23, "where": "scripts/gate_H0_2x2.py:50"}`;
  - the notes now state the range, the use site (`gate_CV.py:195`), that the ARPACK generator at `:204` draws nothing (`v0` given), and that the other seed constants of the script are not reached.
  - Representation, within the schema: the range is in the name and its first value is the `value`, as for the existing draw-seed entry. The regression test checks that the `where` line really defines the consecutive range named, with the first value equal to `value`.
  - `engine/registry.py` is unchanged (no schema change).
- `engine/evidence.py`:
  - `build(ledger_path, anchor=None, anchor_source=None)`. Rows are the **latest entry of each task**; earlier entries go to `superseded` (`seq`, `task`, `task_sha256`, `status`, `hash`, `superseded_by`). `n_equal`/`all_equal` count the latest rows only. New keys `n_tasks` and `anchor`.
  - The ledger's own head is **no longer used as the anchor** (N6). With an external anchor (format-checked: `seq` an integer $\ge 0$, `hash` 64 lower-case hex digits), `Ledger.verify(anchor=...)` is run and the report names the anchor's source. Without one, the report says that a cut tail can be detected only against a head recorded outside the ledger.
  - New Markdown column "gate exit", with a sentence saying that EQUAL means "reproduced", not "passed" (N8). L3 shows `**1 (gate's own verdict: failure)**`. There is also a section "Superseded entries".
- `conductor.py`: `evidence` gains `--anchor-seq N --anchor-hash H [--anchor-source TEXT]`. Giving only one of the anchor options, or a source without an anchor, is an error (exit 2). Exit 0 only if the ledger verifies (against the anchor, if given) and every latest row is EQUAL. The usage text was updated.
- `tests/unit/test_evidence.py`:
  - wording updated;
  - fixture moved into `LedgerFixture`;
  - new classes `TestSupersededAndAnchor` (6 tests) and `TestEvidenceCommandLine` (1 test);
  - `test_a_cut_tail_is_not_hidden_by_the_report` now also requires the no-anchor statement.
- `tests/unit/test_registry_seeds.py` (new, 6 tests): the regression test (section 5).
- `ledger/runs.jsonl`: 2 entries appended by `conductor.py replay`, and nothing else changed (`git diff --numstat`: `2 0`).
- `results/replay/m1-replay.{md,json}`: regenerated by `conductor.py evidence` with the external anchor.
- `results/coverage/`: regenerated by `conductor.py coverage`; byte-identical to the committed files, because the table depends only on task names.

## 5. Regression test

`tests/unit/test_registry_seeds.py`, class `TestRegistrySeeds`. It reads the clone's source with standard-library `ast`, runs no gate, and takes about 0.5 s.

- `test_the_lint_catches_l3_registered_without_its_seed`: L3 with `seeds = []` must be refused by rule A (missing `(7, src/skqd/circuits_qiskit.py:105)`).
- `test_every_task_records_the_seeds_of_rules_a_and_b`:
  - Rule A: a `src/skqd` function with an integer default for `seed`/`seed_transpiler`/`seed_simulator`, called from the task's script without that argument (also through library wrappers, iterated to a fixed point, resolved through imports), must have its default recorded at the default's line.
  - Rule B: integer-literal seeds in the script must be recorded.
- `test_every_traced_seed_source_is_recorded`: the table from the trace above must be a subset of the registry. The table must list every registered task, so a new task has to be traced before it is added.
- `test_a_seed_range_states_its_range_and_first_value`: a seed whose `where` line defines a module constant with more than one integer must be a consecutive range, with `value` = first and `_<first>_to_<last>_` in the name. The test also requires that exactly 2 such ranges exist.
- `test_unseeded_sources_are_stated_in_the_notes` (E3), `test_the_library_defaults_are_found`.

Fails before the fix: `scratch/fixer/check_head_registry.py` runs the same checks against the registry files of `HEAD` (`9d6caa8`, copied to `scratch/fixer/head_registry/`):

- L3: rule A missing `(7, src/skqd/circuits_qiskit.py:105)`; traced missing the same;
- CV: traced missing `(23, scripts/gate_H0_2x2.py:50)`;
- the range test would count 1 range instead of 2.

After the fix all 6 tests pass. The new evidence tests fail on the old `engine/evidence.py`: `build()` had no `anchor` argument, and the old text said "with the head as anchor".

## 6. Replays (appended to `ledger/runs.jsonl`)

Command: `nice -n 10 taskset -c 7-9 /usr/bin/python3 -I -B conductor.py replay <task>`, run one after the other. `MemAvailable` before was 14.2 GiB and 14.3 GiB.

| task | seq | status | Equal / Exact | gate exit | CPU s | peak memory MiB | wall s | cores | new `task_sha256` |
|---|---|---|---|---|---|---|---|---|---|
| `skqd.gate.L3` | 8 | EQUAL | yes / yes | 1 (expected) | 10.24 | 536.9 | 7.99 | 9, 8 | `cdf2c975…4d02c67` |
| `skqd.gate.CV_2x2_info` | 9 | EQUAL | yes / yes | 0 | 3.92 | 124.3 | 4.02 | 9 | `dd3fbd6c…6c97c4cfb` |

The replays superseded seq 3 (L3, `task_sha256` `8a3cf0cd…`) and seq 5 (CV, `1319e772…`).

**New ledger head: `seq` = 9, `hash` = `68e7e03d14373bfe8b742ea1063add98955acc4176799a899afe76988860be46`.**

Checks:

- `Ledger.verify()` returns 10;
- `Ledger.verify(anchor={seq 7, b7c76627de85e4b5fd3cd06064ff04706d32993291bef081774782db7dc217dd})` (the head quoted in `reports/tests/012`) returns 10;
- for all 8 tasks, the latest entry's `task_sha256` equals `registry.task_sha256` of the current registry entry.

`conductor.py evidence --anchor-seq 7 --anchor-hash b7c7…17dd --anchor-source "reports/tests/012-m1-step-1-10-replay-evidence.md (head of 2026-12-10)"` exits 0: 8 tasks, 8 EQUAL, 10 entries, 2 superseded. The result files contain no home path (grep: 0).

## 7. Checks run

| check | command | result |
|---|---|---|
| registry acceptance | `scratch/fixer/run_acceptance.py test_m1_registry` (through `conductor.py test2m --cores 3`) | 15/15 PASS, 1.0 s CPU |
| replay acceptance | same, `test_m1_replay` | 13/13 PASS, 75.9 s CPU total, max 16.3 s per test |
| unit folder | `scratch/builder/run_filtered.py tests/unit 'test_*.py'` (memory-kill tests excluded by the OOM rule) | 259 PASS, 0 fail; 17.8 s user CPU. That is 246 + 6 new seed tests + 7 new evidence tests; report 014 counted 247 with its own runner, which may include a memory-kill test that this filter leaves out (not checked) |
| locked tests unchanged | `~/.claude/bin/acceptance-check` | PASS (matches `acceptance-v1`) |
| graph | `graphify update .` | done |

## 8. Remaining points and recommendations (not done here; outside my write scope)

1. **METHODS §2.1** (planner): write down the range convention (range in the name, first value as the value, `where` = the defining line). Also record that a library default seed reached through a call is a task seed, and that ARPACK's generator in SciPy 1.18 is unseeded but draws nothing when `v0` is given. A schema form `{first, count}` would be cleaner in the long run (audit N1) and would need a planner decision plus a change to the locked acceptance tests.
2. **E3**: its unseeded ARPACK start vector is the one remaining non-seeded random source among the registered tasks. In SciPy 1.18, `eigsh` accepts `rng=`. Seeding it would be a change in the source repository, which this project does not make.
3. **Static lint limit**: method calls (`obj.f()`) cannot be resolved statically. The traced table (check C) covers today's tasks. A task registered later should be traced with `scratch/fixer/seedtrace.py`, or with a conductor-owned version of it if the planner wants one.
4. **Gate verdict**: the "gate exit" column reads the exit code from the ledger. The gate's stored `/status` text is not in the ledger record, so the column shows the exit code, not the text.
5. Other audit notes (N2–N5, N7, the rest of N8, N9) are untouched.

## Verdict

FIXED. Audit B1 and N1 are resolved in the registry, re-replayed EQUAL, and guarded by a regression test that fails on the old registry. N6 and the N8 column are implemented in `engine/evidence.py` and `conductor.py evidence`, with unit tests.

## Follow-up (after commit `46e5e28`, tester `reports/tests/015-m1-audit-fix-recheck.md`, re-audit `reports/audits/002-m1-milestone-reaudit.md` note 2)

The coordinator set two constraints for this follow-up: no ledger append, and no change to the registry. `ledger/runs.jsonl` still has 10 lines, and `git diff HEAD -- ledger projects` is empty.

- **N-a (the explanation in a FAIL report contradicted the verdict).**
  - The paragraph after the ledger check is now built by `_ledger_check_text(verify, anchor, result)` in `engine/evidence.py`, and depends on the outcome.
    - On a PASS, the text is unchanged.
    - On an anchor mismatch or a cut tail: "The ledger does not match the external anchor or its hash chain is broken … Nothing in this ledger is evidence, so the report has no rows."
    - On a broken chain without an anchor: "The hash chain is broken …".
  - The "Rows" line of a failed check now reads "**Rows**: none, because the ledger check failed; all EQUAL over the latest rows: NO." It used to say "Ledger entries: 0".
  - An anchor without `--anchor-source` gets `source: null` and the text "recorded outside this ledger (where it was recorded is not stated)". It no longer prints "in given by the caller".
- **N-b (relative `--runs-dir`).**
  - Reproduced: `conductor.py replay skqd.gate.H0_model --runs-dir rel_runs --ledger scratch_ledger.jsonl` (in `scratch/fixer/nb/`) exited 2 with "git archive … could not open 'rel_runs/…/_conductor/inputs.tar' for writing". The cause is that `git -C <clone> archive -o <path>` resolves a relative `-o` path from the clone's folder.
  - Fix: one line at the start of `engine.replay.replay`, `runs_dir = os.path.abspath(runs_dir)`. This covers both the command line and direct callers.
  - After the fix the same command returned EQUAL: 0.97 s CPU, written to a scratch ledger, not the real one.
- **Re-audit note 2 (a non-EQUAL replay of the same task definition).**
  - `build` now returns `not_reproducible`: every superseded entry whose `task_sha256` equals that of its task's row and whose status is neither EQUAL nor REFUSED (a refused task never ran).
  - If the list is not empty:
    - `all_equal` is false;
    - the headline reads "all EQUAL over the latest rows: NO (`X` has a non-EQUAL replay of the same task definition at seq N (STATUS))";
    - a section "Tasks not reproduced: non-EQUAL replays of the same task definition" lists the entries;
    - `conductor.py evidence` exits 1 and prints `not_reproducible`.
  - Entries superseded by a changed definition do not count. Today seq 3 and seq 5 are both EQUAL and have different task hashes, so the verdict is unchanged.
- **Tests.**
  - New in `tests/unit/test_evidence.py`:
    - `TestOutcomeTexts`, 5 tests: anchor mismatch, cut tail against the anchor, edited chain without anchor, edited chain with anchor, anchor without source;
    - `TestSameDefinitionNotEqual`, 3 tests: same-hash DIFFERENT; FAILED counts and REFUSED does not; a changed definition does not count;
    - `TestEvidenceCommandLine.test_a_same_definition_non_equal_replay_is_exit_1`.
  - One more assertion in `test_the_latest_entry_of_a_task_is_its_row_and_earlier_ones_are_superseded`.
  - New in `tests/unit/test_replay.py`: `TestRunAndRecord.test_a_relative_runs_dir_is_taken_from_the_current_directory`.
  - Before the fix: the changed `test_evidence.py` and `test_replay.py`, run against `HEAD`'s `engine/` and `conductor.py` (unpacked to `scratch/fixer/old_head/`), give 7 failures and 3 errors in `test_evidence.py` (all 10 new or changed tests) and 1 error in the replay test. After the fix all pass.
- **Checks.**

  | check | result |
  |---|---|
  | unit folder (`run_filtered.py`) | 269 PASS (259 + 10 new) |
  | `test_m1_replay.TestReplayCommandLine` through `conductor.py test2m` | PASS, 3.2 s CPU |
  | `acceptance-check` | PASS |

- **`results/replay/`**, regenerated with the committed anchor arguments (`--anchor-seq 7 --anchor-hash b7c7…17dd --anchor-source "reports/tests/012-m1-step-1-10-replay-evidence.md (head of 2026-12-10)"`), exit 0:
  - `m1-replay.md` is byte-identical to the committed file; no passing-case text changed.
  - `m1-replay.json` gains one line, `"not_reproducible": []`. All other values are unchanged.
