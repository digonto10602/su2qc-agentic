# Test report 010: milestone 1, step 1.8 (replay and `conductor.py replay`)

- Date: 2026-12-10
- Git commit: 1d0f049 (HEAD; builder changes uncommitted: `engine/replay.py`, `conductor.py`, `tests/unit/test_replay.py` (26); step 1.7 files are in the working tree as well)
- Prompt in force: `prompts/001-v1-build-plan.md` (section 4 `engine/replay.py`, section 5 row 1.8), `docs/METHODS.md` section 5
- Mode: step. Cores 7-9, `nice -n 10`, `ulimit -t` 100-115, `PYTHONDONTWRITEBYTECODE=1`; MemAvailable 14.2-20.8 GiB before every gate run (floor 4 GiB plus 1 GiB task cap). Kernel "Killed process" count 99 before and 99 after (no memory-kill test run).
- Related: `reports/tests/009-m1-step-1-7-project-registry.md`, `reports/tests/008-m1-step-1-6-signing-guards.md`
- Raw numbers: `results/tests/010-replay-cli-runs.json` (four CLI replays), `results/tests/010-replay-probes.json` (35 API probes), `results/tests/009-volatile-necessity.json`. Scripts: `scratch/tester/rpdrive.py`, `rpprobe.py`, `rpprobe2.py`, `rpprobe3.py`, `rmut.sh`. Ledgers and run folders: `scratch/tester/rp_{a,b,c,d}/` (never the real `ledger/`; `ledger/` does not exist in the project).
- `conductor.py` was edited by the step 1.9 builder at 16:04:21, after my four CLI replays (16:01 to 16:02). I re-ran the replay CLI on the new file: the parallel CS and E2 replays and the error exits of `rpprobe3.py` (about 16:05, EQUAL and EQUAL), the acceptance test `TestReplayCommandLine` (OK, 2.8 s), `tests/unit/test_replay.py` (26 OK) and one more CLI replay of E2 (EQUAL, 4.6 s CPU, 144 MiB). No change in behaviour.

## Verdict: PASS (three recommendations, no failure)

## Commands
1. `PYTHONDONTWRITEBYTECODE=1 nice -n 10 taskset -c 7-9 /usr/bin/python3 -I -B -m unittest discover -s tests/acceptance/m1 -p test_m1_replay.py -v`
2. `scratch/builder/run_filtered.py tests/unit 'test_*.py'`, `-s tests/guard`, `acceptance-check`
3. `scratch/tester/rpdrive.py a E2 CS E3 L3` (each through `/usr/bin/python3 -I -B conductor.py replay skqd.gate.<G> --runs-dir scratch/tester/rp_a/runs --ledger scratch/tester/rp_a/ledger.jsonl --wait-seconds 60`)
4. `rpprobe.py`, `rpprobe2.py`, `rpprobe3.py`; mutants `rmut.sh`; `conductor.py test2m` for the three longest tests

## Done-checks

| check | expected | got | verdict |
|---|---|---|---|
| `test_m1_replay.*` | 13 OK | 13 OK in 86.7 s wall, 83.9 s user + 6.7 s sys CPU (all children included) | PASS |
| whole unit folder (via `run_filtered.py`) | OK | 201 OK, 24.0 s wall, 8.5 s user + 2.8 s sys CPU | PASS |
| `tests/guard` | OK | 11 OK | PASS |
| `acceptance-check` | PASS | `PASS: tests/acceptance matches acceptance-v1` | PASS |
| registry acceptance (regression) | 15 OK | 15 OK | PASS |

## Independent replay of the four gates (CLI, ledger under `scratch/tester/rp_a/`)

| gate | status, exit code of the CLI | CPU of the gate (s) | wall (s) | peak RSS | cores | comparisons | builder's numbers |
|---|---|---|---|---|---|---|---|
| E2 | EQUAL, 0 | 4.37 | 4.5 | 144 MiB | [9] | `validation/E2.json`: equal, exact, not byte-identical | 4.6 s, 144 MiB |
| CS | EQUAL, 0 | 2.75 | 2.8 | 584 MiB | [7] | equal, not exact | 3.3 s, 584 MiB |
| E3 | EQUAL, 0 | 18.76 | 18.9 | 216 MiB | [9] | `validation/E3.json` and `data/references.json`: both equal, not exact | 15.3 s, 216 MiB |
| L3 | EQUAL, 0 (gate exit code 1 as expected) | 9.91 | 8.4 | 542 MiB | [7, 8] | equal, exact | 12.3 s, 529 MiB |

Memory is enforced by `systemd-scope` for all four (`memory_enforcement` in the record). CPU times differ by up to 20 percent from the builder's because the machine was loaded differently (E3 went from 12 s to 19 s of CPU on a busy core); all are far below the task limits (30, 30, 60, 60 s).

Ledger: `Ledger.verify()` returns 4 entries; head `{"seq": 3, "hash": "476224b58befa8ec025d5f1c5db59035a98c38fdeb23f8d03826c115107c2cc2"}` (scratch ledger; the real one does not exist yet). Every record has the clone commit `33fed93d` (not this project's), `task_sha256`, `environment {name, python, python_version 3.12.16}`, `limits`, `seeds` equal to the task's, `harness` and `model` "none", `run {status, returncode, cpu_seconds, peak_rss_bytes, wall_seconds, cores, memory_enforcement}`, `comparisons` reduced to `output, equal, exact, byte_identical`. **Under `inputs`, `outputs` and `references` all values over the four records are 64 lower-case hex digits** (42 to 43 input files each; no marker texts, no non-hash value).

## Clone untouched, scratch location

- `git -C work/su2qc-skqd status --porcelain` before and after all my runs: identical, only the three copied untracked study folders (`compressed_noiseless_v1/`, `gpu_env_v1/`, `ladder_2x5_2x6_v1/`).
- `validation/E2.json` and `data/references.json` of the clone keep their mtime of 10:46:37; `find work/su2qc-skqd -newermt 15:50` lists only `.git` and `.git/index` (mtime 15:51:04, which is before all of my replays; every replay since leaves it unchanged; the engine calls git with `GIT_OPTIONAL_LOCKS=0` and only `archive` and `rev-parse`). So the index was refreshed by an earlier plain `git status` (the builder's or mine at the start of the task, both read-only), not by the replay.
- Scratch copies live under the `--runs-dir` (here `scratch/tester/rp_a/runs/<stamp>-<task>-<hex>/`; default `runs/`, ignored by git), never under `work/`. Content: `_conductor/` (stdout, stderr), the declared inputs, and the gate's outputs (E3 also `data/`). 3.0 MiB for four runs. A `runs_dir` inside `tests/acceptance`, outside the project, or with `..` into a protected place is refused with `ProtectedPathError` (3 of 3); the CLI exits 2 with the message and creates nothing there.

## Negative probes (`rpprobe.py`, API; real CS gate for each; ledger verified at the end)

| probe | expected | got |
|---|---|---|
| CS with `expected_returncode: 1` (gate exits 0) | `FAILED`, no comparisons | `FAILED`, comparisons `[]`, ledger status FAILED |
| reference with a changed value (criteria value $\times 1.001 + 10^{-3}$) | `DIFFERENT` | `DIFFERENT`, the difference names `criteria` |
| reference changed by $10^{-12}$ relative on a decimal (value $3.97\times10^{-16}$) | `EQUAL` | `EQUAL` |
| same value changed by $10^{-6}$ relative | `DIFFERENT` by relative tolerance, but the absolute tolerance $10^{-12}$ also accepts it (the value is $4\times10^{-16}$) | `EQUAL`; correct by the "or" rule of METHODS 1.1 (my first expectation was wrong) |
| reference with a flipped `passed` flag; with a flipped `status` | `DIFFERENT` | `DIFFERENT` (2 of 2) |
| only `/runtime_s` and `/environment/python` differ in the reference | `EQUAL` | `EQUAL` |
| reference file missing | `DIFFERENT`, `references` recorded `null` | `DIFFERENT`, `null` |
| declared output the gate does not write | `DIFFERENT` with a reason, `outputs` `null` | `DIFFERENT`, `error` present in the comparison, `null` in the record |
| unsigned long task (121 s) with an empty signer list; unsigned paid task; 500 s with the project's default (missing) `owner/approvals` | `REFUSED`, `refused_by` `guard`, no run folder, `inputs` and `outputs` `{}` | as expected (3 of 3; the run-folder count is unchanged) |
| `check.type` `verifier` | `ReplayError`, nothing appended | `ReplayError` |
| `exact-to-reference` on CS (round-off $3\times10^{-18}$, not Exact) | `DIFFERENT` | `DIFFERENT` |
| input missing at the commit; an untracked folder as input | `ReplayError` | `ReplayError` (2 of 2) |
| gate with `src` left out of the inputs | `FAILED` (the script cannot import) | `FAILED`, return code 1 |
| task with an unknown field | `RegistryError` | `RegistryError` |
| explicit `cores=[8]` | run on `[8]` | `[8]` |
| ledger after 12 replays | verifies, all hash-map values sha256 or null | verifies, no bad value |
| CLI: unknown task; `--runs-dir` in `tests/acceptance` | exit 2, message on stderr | exit 2 with `RegistryError` / `ProtectedPathError`; nothing created |
| CLI: two replays (CS, E2) started at the same time into one ledger | both EQUAL, chain intact | both EQUAL, `verify` 2, `seq` 0, 1 (see N1) |

Result: 34 of 35 probe rows as expected in the first run; the one difference was my own error (an integer criterion changed to a float is a type difference, so `DIFFERENT` is right); redone with a decimal value (`rpprobe2.py`) as shown above.

## Mutations (unit tests of `tests/unit/test_replay.py`, copy under `scratch/tester/mut/r_*`)

| mutant | killed |
|---|---|
| `expected_returncode` ignored; `any` instead of `all`; exactness ignored for `exact-to-reference`; guard skipped; volatile keys ignored; environment and task `env` merged in the other order; scratch copy of a refused run kept; KILLED status not mapped; ledger `inputs` empty; `verifier` check removed | killed (10 of 10) |
| wall limit removed (`wall_seconds=None`) | **survives** (no replay-level test; the kill itself is covered by step 1.2's runner tests) |
| `GIT_OPTIONAL_LOCKS` removed | **survives** (no test; my observation above shows the index untouched) |

## Judgement of the builder's choices

1. **Scratch copy kept after a run: accepted.** The hashes in the ledger refer to those outputs, so keeping them is the evidence; `runs/` is git-ignored; a copy is a few hundred kB to 1 MB. A copy of a refused replay (nothing ran) is removed. Recommend a documented clean-up rule for old run folders at the milestone gate.
2. **`verifier` check type raises `ReplayError`: accepted for milestone 1.** The registry still accepts the type (acceptance test), so a registered `verifier` task fails loudly at replay time instead of being compared by a rule nobody wrote; nothing is appended to the ledger for it (R1).
3. **Missing output = DIFFERENT: accepted.** The gate ran with the expected exit code but did not produce the declared file; the record shows `null` and the comparison an `error` text, so the cause is visible. A separate status would not change the verdict.
4. **Environment `env` merged under the task's `env`: accepted.** The task wins (the mutant that reverses it is killed); the runner adds its own pins and removes secret-named variables (`limits.build_environment`).
5. **Wall limit $10\times$ CPU limit $+60$ s: accepted as a safety net.** E2 and CS may hang up to 360 s, E3 and L3 660 s without using CPU before `KILLED_WALL`. Not tested at the replay level (surviving mutant).
6. **E3 against the 2-minute rule.** E3's replay uses 12 to 19 s of CPU (limit 60); the test `test_e3_and_its_side_output` measured through `conductor.py test2m --cores 2`: 16.6 s CPU, 237 MiB (PASS); `test_l3_expected_fail_is_still_equal` 8.4 s CPU, 577 MiB; `test_ledger_entry` 5.0 s, 151 MiB. The longest test is under 17 s against the 120 s ceiling; the whole file is 91 s CPU over 13 tests.

## Notes and recommendations

- **R1.** `replay` raises `ReplayError` (no ledger entry) for a bad clone, a missing input or a `verifier` check, while a guard refusal, a memory or core refusal and every run outcome are recorded. If the conductor should leave a trace for refused set-ups too, that is a later decision; nothing in the plan requires it.
- **R2.** The reference is read from the clone's working tree (or `references_dir`), whereas inputs come from `HEAD`. With a clean clone these agree; if someone edits a stored result in the clone without committing, replay compares against the edited file and the ledger records that file's hash under `references`, so it is visible but not flagged. A check that the reference equals the committed blob (`git cat-file`) would close it. Not required by the plan.
- **N1.** Two replays started at the same moment both chose core 8 (`cores [[8], [8]]`): the idle-core pick is a measurement without a reservation, so concurrent replays can share a core. Results and the ledger are unaffected (both EQUAL, chain intact); CPU time is counted per process tree and a shared core only stretches wall time. Worth a reservation file in `runs/_running/` if parallel replays become normal.
- **N2.** The environment's interpreter path is an absolute path with the user name (also in each ledger record); see report 009, R1.

## Result

PASS: 13 of 13 replay acceptance tests (86.7 s wall, about 91 s CPU), 201 of 201 unit tests, 11 of 11 guard tests, `acceptance-check` PASS, regression registry 15 of 15. Four independent CLI replays: all EQUAL, ledger verifies, clone untouched. 0 kernel OOM kills (99 before and after).
