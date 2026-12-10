# Test report 012: milestone 1, step 1.10 (replay evidence)

- Date: 2026-12-10
- Git commit: 0114447 (HEAD; step 1.10 files are uncommitted: `projects/su2qc-skqd/registry/m1_gates_more.json`, `engine/evidence.py`, `tests/unit/test_evidence.py`, `ledger/runs.jsonl`, `results/replay/`, and the edit of `tests/unit/test_project_registry.py`; `conductor.py` also carries an `evidence` subcommand that was not in the brief)
- Prompt in force: `prompts/001-v1-build-plan.md` section 5 row 1.10 ("every row EQUAL; `Ledger.verify()` passes; the head `{seq, hash}` is quoted in the test report")
- Mode: step. Cores 7-9 with `nice -n 10`, `PYTHONDONTWRITEBYTECODE=1`, `-I -B`; MemAvailable 18.5 to 19.4 GiB before every replay (floor 4 GiB plus 1 GiB task cap); GPU never used. Kernel "Killed process" lines: 104 before and 104 after (no new kill).
- Related: `reports/tests/009-m1-step-1-7-project-registry.md`, `reports/tests/010-m1-step-1-8-replay.md`, `reports/research/002-survey-existing-pipeline-coverage.md` section 3. Step 1.9 files were not judged (another tester).
- Raw numbers: `results/tests/012-independent-replays.json`, `012-task-hash-match.json`, `012-volatile-necessity.json`, `012-thread-spotcheck.json`, `012-evidence-tamper.json`. Scripts in `scratch/tester/s110/`; scratch ledgers and run folders in `scratch/tester/rp_s110/` and `rp_s110t/` (never `ledger/runs.jsonl`).

## Verdict: PASS (no failure; four notes)

## Ledger head quoted (as the plan requires)

The real ledger `ledger/runs.jsonl` has 8 entries; `Ledger.verify(anchor=head)` returns 8; the head is

$\{\text{seq}=7,\ \text{hash}=\texttt{b7c76627de85e4b5fd3cd06064ff04706d32993291bef081774782db7dc217dd}\}$

which equals the builder's head. File sha256 `d2208d1eca6ba2125434eeb3073d8cbfef88e1591a45ef5766f2ef40d0cf37c9`, identical before and after all my runs (I never wrote to it).

## Commands

1. `scratch/tester/s110/verify1.py` (verify with and without anchor, wrong anchor, regenerate the report with `engine.evidence.generate` into `scratch/tester/s110/regen`), then `diff` against `results/replay/`; `conductor.py evidence --ledger ledger/runs.jsonl --out scratch/tester/s110/cli_out` and `diff -r` against `results/replay`.
2. `scratch/tester/rpdrive.py s110 L2 CV_2x2_info H0_dryrun H0_model` (each: `nice -n 10 taskset -c 7-9 /usr/bin/python3 -I -B conductor.py replay skqd.gate.<T> --runs-dir scratch/tester/rp_s110/runs --ledger scratch/tester/rp_s110/ledger.jsonl --wait-seconds 60`), `cmp_ledgers.py`, `hashmatch.py`, `rawdiff.py`, `volnec.py`, `threads.py`, `tamper.py`, `anchor.py`, mutants `emut.sh` with `strmut.py`.
3. `scratch/builder/run_filtered.py tests/unit 'test_*.py'`; `python3 -I -B -m unittest discover -s tests/acceptance/m1 -p test_m1_{registry,compare,ledger,guards,replay}.py`; `~/.claude/bin/acceptance-check`.

## Done-checks

| check | expected | got | tolerance | verdict |
|---|---|---|---|---|
| `Ledger.verify()` on the real ledger, with head as anchor and without | 8 entries | 8 and 8 | exact | PASS |
| head equals the builder's `{7, b7c76627...17dd}` | equal | equal | exact | PASS |
| wrong anchor (same seq, hash all zeros) | refused | `LedgerError` | exact | PASS |
| every row EQUAL | 8 of 8 | 8 of 8 (every output Equal; Exact for 6 of 9 outputs, as in the stored `m1-replay.json`) | exact | PASS |
| `results/replay/m1-replay.{md,json}` equals `engine.evidence.generate` output | identical | `diff` empty for both files; the CLI `conductor.py evidence` output also identical | byte level | PASS |
| four new tasks replayed independently | EQUAL | EQUAL, EQUAL, EQUAL, EQUAL | exact | PASS |
| real ledger task hashes equal `registry.task_sha256` of the current registry | 8 of 8 | 8 of 8 (also `seeds` equal to the task's and `limits` equal to the cost) | exact | PASS |
| every output of every new task: raw differences against the stored file are exactly the volatile keys | yes | yes (see table below) | exact | PASS |
| no user name or machine path in `ledger/runs.jsonl`, `results/replay/`, `projects/`, `engine/evidence.py`, `tests/unit/test_evidence.py` | none | `grep -rIn "<login>\|/home/"` 0 hits; the only absolute path in the ledger is `~/miniforge3/envs/coding/bin/python` | exact | PASS |
| unit folder (`run_filtered.py`) | OK | 233 OK in 33.7 s wall, 16.6 s user + 3.8 s sys CPU (includes the 24 coverage tests of step 1.9, 8 evidence tests, the edited registry test) | exact | PASS |
| registry acceptance | 15 OK | 15 OK | exact | PASS |
| regression: compare 39, ledger 14, guards 23, replay 13 | OK | 39 OK, 14 OK, 23 OK, 13 OK (replay 77.8 s wall, 74.8 s user + 5.7 s sys CPU) | exact | PASS |
| `acceptance-check` | PASS | `PASS: tests/acceptance matches acceptance-v1` | exact | PASS |
| clone `work/su2qc-skqd` untouched | only the three study folders untracked | same three, before and after | exact | PASS |

## Independent replay of the four new tasks (CLI, scratch ledger under `scratch/tester/rp_s110/`)

| task | status (CLI exit) | comparison | CPU s (mine / builder) | peak memory MiB (mine / builder) | core |
|---|---|---|---|---|---|
| `skqd.gate.L2` | EQUAL (0) | `validation/L2.json` Equal, Exact, not byte-identical | 2.71 / 2.90 | 193.8 / 193.8 | 9 |
| `skqd.gate.CV_2x2_info` | EQUAL (0) | Equal, Exact, not byte-identical | 3.96 / 3.91 | 124.4 / 124.1 | 7 |
| `skqd.gate.H0_dryrun` | EQUAL (0) | Equal, Exact, not byte-identical | 2.55 / 2.42 | 109.0 / 109.1 | 8 |
| `skqd.gate.H0_model` | EQUAL (0) | Equal, Exact, not byte-identical | 1.07 / 0.96 | 105.6 / 106.3 | 7 |

Wall 1.2 to 4.1 s per gate (whole four-replay driver 14 s), memory enforced by `systemd-scope`. The scratch ledger verifies (4 entries, head seq 3 hash `81b54d23dc6616d0fe4db3d8f340d273b85656ead8d1b6f3c370a2156ed00293`). Task hash, `inputs`, `references`, `comparisons` and clone commit of my four records are identical to the real ledger's; only the `outputs` hashes differ, as expected (the output files contain a run time and an environment block, volatile keys). CPU differs from the builder's by at most 7 percent (L2) and memory by at most 0.7 percent. Because a scratch copy contains only the declared inputs, four EQUAL results mean the input lists are complete; the builder's audit-hook trace is therefore confirmed.

## Volatile keys (check 3)

For each task I compared my fresh output with the stored file, raw, key by key (`rawdiff.py`):

| task | raw differing leaves | which | volatile keys declared | drop-one test (remove one declared key) | other values compared |
|---|---|---|---|---|---|
| L2 | 10 | `/runtime_s`, `/environment/*` (7), `/data/timing/0/1` (1.6 s vs 5.9 s), `/data/timing/1/1` | `/runtime_s`, `/environment`, `/data/timing/*/1` | each removal gives DIFFERENT (1, 7, 2 differences) | 28 leaves, all else equal and Exact |
| CV_2x2_info | 8 | `/runtime_s`, `/environment/*` | `/runtime_s`, `/environment` | DIFFERENT (1, 7) | 19045 leaves equal |
| H0_dryrun | 8 | `/runtime_s`, `/environment/*` | same | DIFFERENT (1, 7) | 9105 leaves equal |
| H0_model | 9 | `/runtime_s`, `/environment/*`, `/data/runtimes/analysis_s` | `/runtime_s`, `/environment`, `/data/runtimes/analysis_s` | DIFFERENT (1, 7, 1) | 858 leaves equal |

So every volatile key is necessary (removing it from the list makes the replay DIFFERENT) and the keys are sufficient (nothing else differs). They never hide a verdict: `/status`, `/gate` and `/criteria` are compared. Sensitivity of the comparison with those volatile lists: flipping `/status` gives DIFFERENT for all four; changing every `/criteria` leaf and 300 randomly chosen further leaves (seed 20261210; booleans negated, integers +1, decimals $\times(1+10^{-3})+10^{-3}$, texts with a suffix) gave 44, 308, 334, 318 mutations tested and 0 undetected.

**H0_model volatile key, narrower than report 002.** `/data/runtimes` holds only the one key `analysis_s` (`{"analysis_s": 2.4553...}` in the stored file), so `/data/runtimes/analysis_s` and `/data/runtimes` remove the same single value today (checked: with the broader pointer the result is also Equal, removing `/data/runtimes`). The narrow pointer is the right choice: if the gate ever adds a second key under `/data/runtimes` (say a count), the narrow rule would flag it as a difference instead of silently dropping it. It is stricter and costs nothing. L2's `/data/timing/*/1` is likewise narrow: the entries are `[label, time text]` pairs; index 0 (the label) stays compared and `*` matches exactly one segment.

## Seeds (check 3)

| task | registered seed | source line in the clone (commit 33fed93d) | verdict |
|---|---|---|---|
| L2 | 11, `src/skqd/circuits_qiskit.py:214` | `basis=(...), seed: int = 11, method: ...` in the signature of `sample`; the body passes `seed` to `_aer_simulator(seed=seed)` and to the transpiler; `laptop_L2_qiskit_check.py:87` calls `cq.sample(g, n, args.shots)` without a seed | correct (default seed) |
| CV_2x2_info | 2030, `scripts/gate_CV.py:74` | `DRAW_SEEDS_2X2 = tuple(range(2030, 2050))`; used as `np.random.default_rng(int(ds))` at :1339 | correct; only the first of 20 seeds is registered (a seed entry holds one integer), the other 19 are in `notes` |
| H0_model | 7, `scripts/gate_H0P.py:471` | `SCHEDULE_SEED = 7`; echoed into the output at `gate_H0_model.py:465` | correct, but see note N2 |
| H0_dryrun | none | no `default_rng`, `np.random` or simulator call in `gate_H0.py`; the random-string acceptance is an exhaustive count | correct |

Thread pins: OMP, OpenBLAS, MKL and Rayon set to 1 in all four. Spot check (`threads.py`, task copy with a changed pin, scratch ledger): L2 with `RAYON_NUM_THREADS=4` EQUAL and Exact (2.91 s CPU, 193.9 MiB); L2 with 2 EQUAL and Exact (2.86 s); H0_dryrun with `OMP_NUM_THREADS=4` EQUAL and Exact (2.37 s). The builder's claim that L2 and H0_dryrun do not depend on the thread count holds.

## Task hash match after the superseded ledger (check 5)

All 8 `task_sha256` values in `ledger/runs.jsonl` equal `registry.task_sha256` of the registry as loaded now. As a control, I loaded `scratch/builder/ledger-superseded-before-registry-edit.jsonl`: its E2, CS, E3, L3 and H0_dryrun rows match the current registry (the tasks did not change), whereas its L2, CV_2x2_info and H0_model rows do not (the seed `where` strings changed). That is exactly the set the builder said it re-ran, and the real ledger holds only the matching rows.

## Judgement of the edit in `tests/unit/test_project_registry.py`

Accepted. The test `test_tasks_present_and_stable_hashes` asserts equality of the sorted name list with a fixed list; the edit extends the list from 4 to the 8 names, which are exactly the 8 tasks of the registry and the 8 rows of the ledger. The assertion is still an exact-equality lock (a missing or an extra task fails), the hash-stability loop is unchanged, and the file is a unit test, not a locked acceptance test (the locked registry tests, 15, still pass untouched). Nothing was loosened. Minor: the thread-pin test checks only OMP, OpenBLAS and MKL, not Rayon, for the new tasks (see N3).

## Evidence generator (`engine/evidence.py`) beyond the builder's tests

- The report is a pure function of the ledger: regenerated twice (API and CLI), byte-identical to `results/replay/`.
- Tampering with copies of the ledger (`tamper.py`): editing a CPU value, editing a status, dropping a middle entry, swapping two entries and appending a non-entry each give `verify.ok = false` and zero rows. Cutting the last entry (a prefix of the chain) is still a valid chain (7 rows); it is detected only with an external anchor: `verify(anchor={7, b7c766...})` refuses it ("the tail was cut"). The head quoted in this report is therefore the anchor that protects the real ledger; `build` anchors on the ledger's own head, which cannot catch a cut tail by itself (N1).
- Mutants of `evidence.py` against `tests/unit/test_evidence.py` (8): 8 of 12 mutants killed (the unmutated base run passes, as it must): `all_equal` rules (2), `n_equal`, head source, CPU vs wall, MiB unit, Exact column, `verify.ok`. Survivors (4): dropping the anchored verify (equivalent, since the anchor is the file's own head and `entries()` already verifies the chain), truncating the shown hash to 15 digits, `sort_keys` off (the dict is built in a fixed order), and one identity mutant I used as a control (cannot be killed).

## Notes (no failure)

- **N1.** `build()` verifies against the ledger's own head, so a cut tail would pass inside the generator. Protection comes from quoting the head in a report outside the ledger (this report, STATUS). If the report is regenerated after a later replay, the head and this anchor change; the coordinator should record the new head each time.
- **N2.** H0_model registers seed 7 (the scheduling seed), which is only echoed into the output; no random number is drawn at replay time. The Aer sample seeds 11, 2011, 4011, 6011 are in `notes`, not in `seeds`, because they are in the names of stored sample files. Acceptable, but a reader of the ledger's `seeds` field alone would take 7 as the sampling seed.
- **N3.** `tests/unit/test_project_registry.py::test_thread_counts_are_pinned` does not check `RAYON_NUM_THREADS` for the new tasks (it is 1 in the registry; I checked by reading and by replay).
- **N4.** `conductor.py` now has an `evidence` subcommand (exit 0 only if the ledger verifies and every row is EQUAL). It works as described and prints absolute output paths to stdout (not stored anywhere). `os.chdir(ROOT)` inside `command_evidence` is a harmless side effect. It was not in the brief and is tested only through my CLI run, not by a unit test.
- The scratch `scratch/tester/mutate.py` was overwritten by another tester (coverage); I used my own `scratch/tester/s110/strmut.py`, so report 010's `rmut.sh` no longer works as it did.

## Result

PASS. Ledger verifies (8 entries, head seq 7, hash `b7c76627de85e4b5fd3cd06064ff04706d32993291bef081774782db7dc217dd`), every row EQUAL, report is the ledger's pure function, 4 of 4 independent replays EQUAL, 8 of 8 task hashes match, 233 of 233 unit tests, 15 of 15 registry acceptance (plus compare 39, ledger 14, guards 23, replay 13 as regression), `acceptance-check` PASS, 0 new kernel OOM kills (104 before and after). 0 failures, 0 pending; new failures versus report 010: none.
