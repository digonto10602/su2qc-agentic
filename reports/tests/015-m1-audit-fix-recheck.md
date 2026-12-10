# Test report 015: re-check of the milestone-1 audit fix (B1, N1, N6, N8)

- Date: 2026-12-10
- Git commit: `6a1b4a9` (HEAD; it differs from `9d6caa8` only in `notes/STATUS.md`). The fix itself is uncommitted: `conductor.py`, `engine/evidence.py`, `ledger/runs.jsonl` (2 lines added), `projects/su2qc-skqd/registry/m1_gates.json`, `m1_gates_more.json`, `results/replay/m1-replay.{md,json}`, `tests/unit/test_evidence.py`, new `tests/unit/test_registry_seeds.py`.
- Prompt in force: `prompts/001-v1-build-plan.md` (under `prompts/000-kickoff.md`)
- Mode: step (verification of the fixer's fix; no benchmark)
- Related: `reports/audits/001-m1-milestone-audit.md`, `reports/fixes/001-m1-audit-b1-seeds.md`, `reports/tests/012`, `reports/tests/014`
- Machine share: cores 7-9, `nice -n 10`, free memory $\ge 11$ GiB before every run, no GPU. Kernel OOM events (24 h, `journalctl -k`): 330 before, 330 after, none ours.
- Raw numbers: `results/tests/015-m1-audit-fix-recheck-summary.json`, `results/tests/ledger_check_015.json`, `results/tests/015-e3-eigsh-spread.json` (commit `6a1b4a9`, clone `33fed93d`)

**VERDICT: PASS** (0 failed, 0 pending, 0 new failures; 3 minor notes, none blocking).

## Results

| # | check | expected | got | tolerance | result |
|---|---|---|---|---|---|
| 1a | L3 seed reaches the transpiler | `seed_transpiler=7` from the default `seed: int = 7` (`circuits_qiskit.py:105`), passed at `:113`; the script calls without a seed (`laptop_L3_cz_counts.py:50, 54, 60`) | same (static reading); registry now holds `{seed_transpiler, 7, circuits_qiskit.py:105}` | exact | PASS |
| 1b | the seed matters | CZ counts depend on the seed | routed on heavy-hex $d=3$, level 3: seed 7 gives 55 459 CZ (the stored value), seed 8 gives 55 392, seed 9 gives 54 697. All-to-all coarse step: 35 606 for seeds 7 to 11 (seed inert there) | exact | PASS |
| 1c | CV baseline seeds | $23,\dots,222$ (200 integers) | `RANDOM_SEEDS = [23 + j for j in range(200)]` at `gate_H0_2x2.py:50`, used `np.random.default_rng(int(s))` at `gate_CV.py:195`; the stored `validation/CV_2x2_info.json:456` says `"23..222"`; registry now has the entry with value 23 | exact | PASS |
| 1d | other unrecorded seeds, by static reading (own method) | none beyond E3 | see section 1; none found | n/a | PASS |
| 1e | E3 unseeded eigensolver cannot change an Equal verdict | spread $\ll$ tolerance | two own replays EQUAL; max $\lvert\Delta\rvert$ against the stored file over 239 decimals: $2.9\times10^{-13}$ and $1.8\times10^{-13}$ (tolerance: relative $10^{-9}$ or absolute $10^{-12}$) | see text | PASS (with the caveat in section 1) |
| 2a | `test_registry_seeds.py` on the current registry | 6 pass | 6 pass (0.6 s) | exact | PASS |
| 2b | same test on the registry files of `HEAD` | fails | 4 of 6 fail: L3 rule A (missing $(7,$ `circuits_qiskit.py:105)`), traced L3, traced CV $(23,$ `gate_H0_2x2.py:50)$, range count $1 \ne 2$ | exact | PASS (fails as it should) |
| 3a | ledger append-only | first 8 lines byte-identical to `HEAD` | `cmp` identical; `git diff --numstat` is `2 0`; 10 lines | exact | PASS |
| 3b | `verify()` | 10 entries | plain 10; anchor seq 7 `b7c76627…17dd` 10; new head seq 9 `68e7e03d…0be46` 10 | exact | PASS |
| 3c | wrong anchors refused | `LedgerError` | wrong hash at 7 refused ("replaced or re-written"); seq 10 refused ("tail was cut"); seq 9 with the seq-7 hash refused | exact | PASS |
| 3d | latest entry hash = current registry | 8 of 8 | 8 of 8 `task_sha256` match; the 2 superseded entries (seq 3 L3, seq 5 CV) do not match, as expected | exact | PASS |
| 4a | `evidence` with the committed anchor reproduces `results/replay/` | byte-identical | `m1-replay.md` and `.json` both `cmp`-identical; exit 0 | exact | PASS |
| 4b | no anchor | exit 0 and the report says a cut tail is undetectable | exit 0; text: "A cut tail … is detectable only against a head recorded outside this ledger" | exact | PASS |
| 4c | wrong anchor | non-zero exit | wrong hash 1; wrong seq 1; seq beyond head 1; one anchor argument only 2; source without anchor 2; hash not 64 lower-case hex 2 | exact | PASS |
| 4d | tampered ledger copies (scratch) | cut tail found only with an anchor; edited line always | cut tail without anchor: exit 0 (stated limit); cut tail against head seq 9: exit 1; edited entry: exit 1 | exact | PASS |
| 4e | L3 row shows its own verdict | non-zero gate exit marked | row seq 8: `**1 (gate's own verdict: failure)**`, other 7 rows `0` | exact | PASS |
| 5 | independent L3 replay in a scratch ledger | EQUAL | EQUAL, Equal and Exact, 31 values, gate exit 1 (expected), 12.2 s CPU, 541 MiB peak, 10.6 s wall | rel $10^{-9}$ / abs $10^{-12}$ | PASS |
| 6a | `test_m1_registry` through the wrapper | 15 pass | 15 pass, 1.2 s CPU | exact | PASS |
| 6b | `test_m1_replay` through the wrapper | 13 pass | 13 pass, 95.7 s CPU, longest test 23.1 s | exact | PASS |
| 6c | unit folder (`scratch/builder/run_filtered.py tests/unit 'test_*.py'`) | all pass | 259 of 259 pass, 41.3 s wall | exact | PASS |
| 6d | guard tests | 11 pass | 11 pass (4.3 s) | exact | PASS |
| 6e | `~/.claude/bin/acceptance-check` | PASS | "PASS: tests/acceptance matches acceptance-v1" | exact | PASS |
| 7 | login name or home-folder path in changed or new files (11 files, incl. ledger lines 8 and 9, the fix report, my result files) | none | 0 hits in each; 0 in the added lines of the diff | exact | PASS |

`ledger/runs.jsonl` was never appended to by this run: its SHA-256 (`4cef0a36…e399`) is the same before and after every command (checked with `sha256sum -c`).

Unit count 259 against 247: the folder now holds 260 tests (`unittest discover`). Report 014 ran all of them without a filter: 247. The fix added 6 seed tests and 7 evidence tests ($247 + 6 + 7 = 260$). The filtered runner leaves out one test by name, `test_limits.TestRunner.test_kernel_oom_kill_of_one_process_ends_the_whole_job` (the OOM-noise rule), so $260 - 1 = 259$. The difference is fully explained.

## 1. Seeds in detail

**L3 call chain (static).** `scripts/laptop_L3_cz_counts.py` calls `cq.transpile_counts(gates, n, optimization_level=args.level)` at lines 50, 54 (no `seed`) and `…, coupling_map=cmap, optimization_level=…` at line 60. The function signature at `src/skqd/circuits_qiskit.py:104-105` has `seed: int = 7`, and line 112-113 passes `seed_transpiler=seed` to Qiskit `transpile`. The registry entry `where` points to the line of the default (105), the right place to change it. The 8 transpilations are 6 per-term plus 1 coarse step all-to-all plus 1 routed (default `--heavy-hex 3`).

**Does the seed change numbers?** The audit called the transpilation a seeded randomised search. I measured it. In the routed case, which is the default, it is: 55 459 / 55 392 / 54 697 CZ for seeds 7 / 8 / 9 (scratch script `scratch/tester/l3_seed_sensitivity_routed.py`, level 3, heavy-hex $d=3$). For the all-to-all coarse step the count is the same for seeds 7 to 11 (35 606). So the stored routed integer (55 459) depends on the seed and the registry must record it: confirmed. The gate's verdict (both counts above the 250 budget) does not depend on it.

**CV.** 200 seeds $23,\dots,222$: `gate_H0_2x2.py:50`, used by `Context.random_at` at `gate_CV.py:186-195`, which runs for the registered command (`--source counts … --model 2`). The 20 draw seeds are `range(2030, 2050)` at `gate_CV.py:74`, used at line 1339. `eigsh(…, v0=np.ones(…))` at lines 148 and 204 gets a start vector, so it draws nothing.

**Range-as-name convention** (`random_baseline_seeds_23_to_222_first`, value 23, `where` = the line defining the range). My judgement: honest, because the name states the range and the first value is the value; checkable, because `test_a_seed_range_states_its_range_and_first_value` reads the `where` line and requires a consecutive range, `value` = first and `_<first>_to_<last>_` in the name; and any change is caught by `task_sha256`. Weaknesses: the count is only in the name (a string), and one integer per entry does not say "range" to a tool that reads the field `value` alone. A `{first, count}` form (audit N1) remains the cleaner long-term answer and needs a planner decision. Acceptable for milestone 1.

**Own search for remaining unrecorded seeds (method different from the fixer's runtime trace).** I built the import closure of each of the 8 command scripts with `ast` (`scratch/tester/static_closure.py`, result `static_closure.json`) and searched every file in it for `default_rng`, `RandomState`, `np.random`, `random`, `seed`, `rng`, `shuffle`, `permutation`, `eigsh`, `lobpcg`, `v0`, `PYTHONHASHSEED`. For `gate_CV.py` I also built the call graph from `run_2x2`, the only function the registered command reaches (`--source counts … --model 2` goes to `run_2x2`, `gate_CV.py:3485`). Findings:

- E2 (`default_rng(20260914)`) and CS (`default_rng(3)`): recorded. `krylov.sample_counts` takes an `rng` argument, never one of its own.
- L3 (7) and L2 (11: simulator, transpiler and the chunk seed `seed + chunk * stride`; one chunk here): recorded.
- CV: the two families above. The other seeds of `gate_CV.py` (`SEEDS`, `EXT_SEED_OFFSET`, `sample_*`, `mc_acceptance`, `extend_sequences`) lie outside the call graph of `run_2x2`. Agrees with the fixer.
- H0_model: the registered command has no `--sample`, so `AerSimulator`/`schedule_circuit` are not called; the seed 7 recorded at `gate_H0P.py:471` is information copied into the output. H0_dryrun: none.
- E3 only: `spl.eigsh` without `v0` at `exact.py:74, 77` (only for sectors with more than 4 000 states, i.e. E3). Documented as "Unseeded" in the registry notes. The other tasks reach `exact.py` only through small sectors (dense `eigh`).
- Not found: `RandomState`, `random.seed`, hash-order dependence. I did not find `PYTHONHASHSEED` handling, but I found no place where a set of strings drives an output order either (not exhaustively checked; the replays are Exact for 6 of 8 tasks, which is evidence of no such dependence).

So the registered set matches the fixer's trace: no other unrecorded seed.

**E3 and the Equal verdict.** The sparse solver draws a random start vector, so decimals differ at round-off level. Two fresh replays (EQUAL both): largest absolute difference to the stored file $2.9\times10^{-13}$ and $1.8\times10^{-13}$ over 239 decimals in `validation/E3.json` (and the same in `data/references.json`); `docs/METHODS.md` §1.5 quotes $1.8\times10^{-14}$ run to run and $4.6\times10^{-13}$ between machines. The Equal tolerance is relative $10^{-9}$ **or** absolute $10^{-12}$: the margin is a factor 3 to 5 on the absolute criterion and at least $10^{3}$ on the relative one for values above $10^{-3}$. It cannot change an Equal verdict in any practical sense. In principle two things could: a number rounded to 4 decimals (the gate stores `round(v, 4)`) that lies within about $10^{-13}$ of a rounding boundary would flip the fourth decimal (probability about $10^{-9}$ per number), and a criterion with a threshold that close. I did not find any, and nothing suggests it; I cannot rule it out by calculation alone.

## 2. Regression test

Method: `scratch/tester/mk_headroot.py` builds `scratch/tester/headroot/projects/` with the two registry files taken from `git show HEAD:…` (the other files and `environments.json` unchanged), and `scratch/tester/run_seedtest_headroot.py <root>` runs the six tests with `ROOT` pointed at that folder.

- On the current files: `Ran 6 tests … OK`.
- On the `HEAD` files: `Ran 6 tests … FAILED (failures=4)`:
  - `test_every_task_records_the_seeds_of_rules_a_and_b (task=L3)`: `{(7, 'src/skqd/circuits_qiskit.py:105'): 'A: scripts/laptop_L3_cz_counts.py:60 calls transpile_counts without a seed'}`;
  - `test_every_traced_seed_source_is_recorded (task=L3)`: `{(7, …:105)}` not in `set()`;
  - `test_every_traced_seed_source_is_recorded (task=CV_2x2_info)`: $(23,$ `scripts/gate_H0_2x2.py:50)` missing;
  - `test_a_seed_range_states_its_range_and_first_value`: `1 != 2`.

Note (not a defect): rule A, which needs no hand-written table, finds the L3 omission by itself from the code. The CV baseline range is a constant, which neither rule A nor rule B (integer literals) sees; it is guarded by the hand-kept table `TRACED_SEEDS` and the range count 2 in the test. A task that is registered later has to be traced by hand; the test says so in its failure message ("trace a new task's seeds before registering it").

## 3. Notes (not blocking)

- **N-a. A FAIL evidence report contradicts itself.** In the report produced with a wrong anchor the line reads "FAIL, entry 7 differs from the anchor (replaced or re-written). The anchor entry is still in its place, so no entry up to it was removed, replaced or re-written". For an edited ledger without anchor: "FAIL, ledger line 4: hash does not match the content (entry edited). The chain shows that no entry was edited…". Cause: `engine/evidence.py:147-156` appends the explanatory sentence unconditionally. The exit code (1) and the first words ("FAIL") are right, so this misleads only a reader who stops at the second sentence. Also, without `--anchor-source` the text reads "recorded outside this ledger in given by the caller". A later fix: print the explanation only when `verify["ok"]` is true. Guess: the builder wrote the text for the passing case.
- **N-b. `conductor.py replay` with a relative `--runs-dir` fails**: `ReplayError: git archive … could not open 'scratch/tester/rp_L3/runs/…/inputs.tar' for writing` (the path is used from the clone's working directory). With an absolute path it works. Not part of this fix; the default `runs` path is absolute.
- **N-c. Anchor bookkeeping.** `results/replay/` is anchored to the old head (seq 7, `b7c76627…17dd`, quoted in report 012), which is valid. The new head, seq 9, `68e7e03d14373bfe8b742ea1063add98955acc4176799a899afe76988860be46`, is now also recorded outside the ledger here and in `reports/fixes/001`; STATUS should quote it too, so that a later `--anchor-seq 9` has an external source.

## 4. Commands run (cwd the project root; every run on `nice -n 10 taskset -c 7-9`)

```
python3 -I -B scratch/tester/static_closure.py
python3 -I -B scratch/tester/mk_headroot.py
python3 -I -B scratch/tester/run_seedtest_headroot.py scratch/tester/headroot   # HEAD files: 4 failures
python3 -I -B scratch/tester/run_seedtest_headroot.py .                          # current files: OK
python3 -I -B scratch/tester/check_ledger.py                                     # results/tests/ledger_check_015.json
/usr/bin/python3 -I -B conductor.py evidence --out scratch/tester/ev_a --anchor-seq 7 --anchor-hash b7c76627de85e4b5fd3cd06064ff04706d32993291bef081774782db7dc217dd --anchor-source "reports/tests/012-m1-step-1-10-replay-evidence.md (head of 2026-12-10)"
   (and: no anchor; wrong hash; wrong seq; seq 12; one argument; source only; bad hash format; head seq 9; two tampered ledger copies)
/usr/bin/python3 -I -B conductor.py replay skqd.gate.L3 --runs-dir <abs scratch> --ledger <abs scratch ledger>
/usr/bin/python3 -I -B conductor.py replay skqd.gate.E3 ...   (twice)  +  python3 -I -B scratch/tester/e3_spread.py
~/miniforge3/envs/coding/bin/python -I -B scratch/tester/l3_seed_sensitivity{,_routed}.py   # OMP_NUM_THREADS=2
/usr/bin/python3 -I -B scratch/fixer/run_acceptance.py test_m1_registry   # then test_m1_replay (wrapper, 3 cores)
/usr/bin/python3 -I -B scratch/builder/run_filtered.py tests/unit 'test_*.py'
/usr/bin/python3 -I -B -m unittest discover -s tests/guard -p 'test_*.py'
~/.claude/bin/acceptance-check
graphify update .; graphify affected "engine/evidence.py"   # conductor.py, test_evidence.py, test_replay.py: all inside the unit run
```

## 5. Limits and disclosures

- Scratch replays (L3 once, E3 twice) write only under `scratch/tester/`; `ledger/runs.jsonl`, the registry, `results/replay/` and the locked tests were not touched.
- Two commands were rejected by the confine hook before they ran (a redirect target with a shell variable); they were re-issued unchanged in meaning. One L3 replay attempt failed on the relative `--runs-dir` (N-b) and was repeated with an absolute path.
- Not run: the memory-kill unit test (OOM rule), L2 (it touches the GPU path in its own script), benchmarks, the full acceptance suite (step mode; the full suite is the milestone gate of report 014, and only registry and replay tests are affected by this fix).
