# Benchmark report 001: milestone 1 baseline (gate step 3)

- Date: 2026-12-10
- Git commit: d43b84c (HEAD) plus the uncommitted fixer follow-up (`conductor.py`, `engine/evidence.py`, `engine/replay.py`, two unit-test files; verified PASS in report 016). Clones `work/su2qc-skqd` @ 33fed93d.
- Prompt in force: `prompts/001-v1-build-plan.md` section 5 row 1.11 ("benchmark (suite time)"; estimate about 90 s CPU, 100 s wall on 3 cores), under `prompts/000-kickoff.md`.
- Mode: benchmark. This is the **baseline**: no earlier file in `reports/benchmarks/`, so nothing to compare with and no slowdown flag is possible. The project has no `CLAUDE.md`; the default 10 % slowdown threshold applies from the next benchmark on.
- Related: `reports/tests/016-m1-fixer-followup-evidence.md` (Part A, PASS), `reports/tests/014-m1-gate-full.md` (first full run of the suite: 237 s wall, 139 s CPU), `reports/audits/002-m1-milestone-reaudit.md`.
- Raw numbers: `results/benchmarks/001-m1-baseline.json` (commit, commands, machine state, every per-file and per-test number); working files `scratch/tester/bench/` (`suite_rep{1,2,3}.json`, `rest.json`, scripts `run_suite.py`, `run_rest.py`, `summ_*.py`, `collate.py`).

## Verdict (benchmark: no pass/fail, a measurement)

- Suite through the 2-minute wrapper: **245 s wall (median; range 219 to 265), 148 s CPU (median; range 133 to 159)**, against the plan's estimate of 100 s wall and 90 s CPU: 2.5 times the wall estimate, 1.6 times the CPU estimate.
- The estimate is met by the **same tests in one plain `unittest` process per file, without the wrapper**: 96 s wall, 92 s CPU (median). The extra cost is the wrapper, not the code under test (breakdown below).
- All replays EQUAL 8 of 8 on a scratch ledger; coverage table byte-identical to `results/coverage/`; evidence identical to `results/replay/` except one text (the anchor source, set differently on purpose). No physics output changed.
- One transient failure in repetition 3 (details under "Problems").

## Conditions

| item | value |
|---|---|
| machine, cores | the desktop shared with two other sessions; this job pinned to cores 7-9 (`nice -n 10 taskset -c 7-9`); `nproc` inside the pin: 3; GPU not used |
| memory | at most 3 GiB by the share; largest single test 775 MiB (`test_m1_coverage.TestGeneratedFromFiles.test_generation_is_deterministic`) |
| load average (1, 5, 15 min) and MemAvailable at the start of repetition 1 | 7.46, 8.35, 10.11; 15.6 GiB (17:24:47) |
| start of repetition 2 | 9.18, 8.22, 9.47; 15.4 GiB (17:30:02) |
| start of repetition 3 | 15.48, 11.31, 10.33; 13.3 GiB (17:35:42) |
| end of repetition 3 | 12.79, 12.59, 11.31; 11.0 GiB (17:42:04) |
| replay / coverage / evidence block | start 12.89, 12.61, 11.32 and 10.8 GiB; end 13.58, 12.87, 11.51 and 10.9 GiB (17:42 to 17:43) |
| kernel OOM kills (`journalctl -k -g "oom-kill:constraint"`) | 110 before, 110 after |
| seed | none needed; replays use the registered task seeds; the suite has no random input |

The load average counts all sessions on the machine; it rose from 7.5 to 15.5 during the measurement, so the spread below is partly the other sessions' load.

## 1. Acceptance suite through the wrapper, 143 tests

Command (per file): `nice -n 10 taskset -c 7-9 /usr/bin/python3 -I -B conductor.py test2m --start-dir tests/acceptance/m1 --cores 3 <ids>`; 3 repetitions, one call per file, ids from the unittest loader. **Excluded** (the two deliberate memory-kill tests; run once in the gate, report 014): `test_m1_limits.TestRunLimited.test_memory_limit_kills` and `test_m1_limits.TestRunLimited.test_memory_limit_counts_the_whole_process_tree`. 145 − 2 = 143 ids.

Median over the 3 repetitions (min to max). "Wrapper CPU" is the sum over the test process trees as measured by the wrapper; "plain" is the same ids in one `unittest` process, CPU from `getrusage` of the child.

| file | tests | wrapper wall (s) | wrapper CPU (s) | plain wall (s) | plain CPU (s) |
|---|---|---|---|---|---|
| `test_m1_compare` | 39 | 26.7 (25.3 to 28.4) | 2.4 (2.3 to 2.7) | 0.2 | 0.2 |
| `test_m1_coverage` | 15 | 56.0 (52.6 to 60.3) | 45.5 (43.7 to 49.7) | 13.3 (12.6 to 15.4) | 13.2 (12.5 to 15.3) |
| `test_m1_guards` | 23 | 15.0 (14.9 to 19.6) | 1.9 (1.7 to 2.1) | 0.3 | 0.3 |
| `test_m1_ledger` | 14 | 9.7 (9.5 to 10.1) | 1.1 (0.9 to 1.3) | 0.9 | 0.2 |
| `test_m1_limits` | 24 | 34.9 (28.1 to 45.2) | 14.2 (13.3 to 14.5) | 12.4 (12.3 to 12.6) | 9.1 (8.1 to 9.5) |
| `test_m1_registry` | 15 | 11.4 (9.7 to 12.9) | 1.2 (0.9 to 1.2) | 0.1 | 0.1 |
| `test_m1_replay` | 13 | 86.5 (77.5 to 95.1) | 81.0 (70.2 to 88.4) | 69.9 (67.7 to 86.9) | 70.8 (67.3 to 91.0) |
| **total** | **143** | **245.3 (219.0 to 265.1)** | **148.0 (133.0 to 159.1)** | **96.2 (94.8 to 116.4)** | **92.1 (90.4 to 116.6)** |

Per repetition: wrapper wall 219.0, 245.3, 265.1 s; wrapper CPU 133.0, 148.0, 159.1 s; plain wall 96.2, 94.8, 116.4 s. Wall and CPU rise together with the load average (7.5, 9.2, 15.5 at the start): the work is the same, CPU seconds get slower on a busy machine (shared caches, hyper-threads). Worst single test: `test_e3_and_its_side_output`, 17.1 s wall / 17.9 s CPU, far below the 120 s rule. Test status: 143 of 143 PASS in repetitions 1 and 2; 142 PASS and 1 FAIL in repetition 3 (see "Problems").

Against the plan estimate (about 90 s CPU, 100 s wall on 3 cores):

| quantity | plan | wrapper | ratio | plain `unittest` | ratio |
|---|---|---|---|---|---|
| wall | 100 s | 245 s (219 to 265) | 2.5 | 96 s (95 to 116) | 0.96 |
| CPU | 90 s | 148 s (133 to 159) | 1.6 | 92 s (90 to 117) | 1.02 |

(Report 014 measured 237 s wall and 139 s CPU for 145 tests including the two memory-kill ones; the 143-test result here is consistent with it.)

## 2. Cost of one replay per gate (scratch ledger `scratch/tester/bench/ledger.jsonl`)

`conductor.py replay skqd.gate.<T> --runs-dir scratch/tester/bench/runs --ledger scratch/tester/bench/ledger.jsonl --wait-seconds 60`, each task once, in the order of the table. The reference columns are the entries behind the rows of `results/replay/m1-replay.md` (the ledger values of 2026-12-10 at about load 7).

| task | status | CPU s | ref CPU s | ratio | wall of the run s | whole command s | ref wall s | peak MiB | ref peak MiB |
|---|---|---|---|---|---|---|---|---|---|
| E2 | EQUAL | 4.81 | 4.42 | 1.09 | 4.93 | 5.62 | 4.55 | 143.8 | 144.0 |
| CS | EQUAL | 4.00 | 2.94 | 1.36 | 4.11 | 4.78 | 3.06 | 582.6 | 583.6 |
| E3 | EQUAL | 21.26 | 17.42 | 1.22 | 21.46 | 22.14 | 17.57 | 215.9 | 216.5 |
| L3 (2 cores) | EQUAL | 12.18 | 10.24 | 1.19 | 10.44 | 11.11 | 7.99 | 519.5 | 536.9 |
| L2 | EQUAL | 3.12 | 2.90 | 1.07 | 3.18 | 3.84 | 3.03 | 193.8 | 193.8 |
| CV_2x2_info | EQUAL | 4.41 | 3.92 | 1.13 | 4.54 | 5.29 | 4.02 | 124.5 | 124.3 |
| H0_dryrun | EQUAL | 2.83 | 2.42 | 1.17 | 2.96 | 3.69 | 2.49 | 108.9 | 109.1 |
| H0_model | EQUAL | 1.18 | 0.96 | 1.23 | 1.25 | 1.94 | 1.10 | 105.8 | 106.3 |
| **sum** | 8 of 8 EQUAL | **53.8** | **45.2** | **1.19** | 52.9 | 58.4 | | | |

- Peak memory agrees with the ledger to within 3.3 % (L3) and otherwise 0.7 % or less; the memory limit was enforced by a systemd scope in all eight. Every replay used the same clone commit and the same `task_sha256` as the ledger entry.
- CPU is 7 % to 36 % higher than the ledger values (sum +19 %). The ledger values were taken at load about 7, these at load about 12.5 to 13.5; the physics did not change (all EQUAL). The CPU limits in the registry (30 or 60 s) still leave a factor 2.8 (E3, 21.3 s of 60 s) or more. A guess: contention on shared caches and hyper-threads.
- The whole command costs 0.6 to 0.9 s more than the run itself (task copy, input hashing, admission with a 0.5 s core-load sample, comparison, ledger append).

## 3. `coverage` and `evidence`

| command | runs | wall s | CPU s |
|---|---|---|---|
| `conductor.py coverage --out scratch/tester/bench/cov<i>` | 3 | 3.54, 3.29, 3.55 (median 3.54) | 3.52, 3.27, 3.53 |
| `conductor.py evidence --out scratch/tester/bench/ev<i>` (anchor seq 7) | 3 | 0.094, 0.099, 0.092 (median 0.094) | 0.092, 0.097, 0.091 |

Coverage output: both files byte-identical to `results/coverage/` (`cmp`). Evidence output: identical to `results/replay/` (`.json` byte-identical; `.md` differs only in line 5, the text of `--anchor-source`, which I set to a shorter text on purpose).

## 4. Where the suite time goes

Medians over the three repetitions; the wrapper takes the whole 245.3 s as follows.

| part | seconds | how obtained |
|---|---|---|
| same tests in plain `unittest` (wall) | 96 | measured, section 1 |
| extra CPU because every test starts a fresh interpreter and sets up again | 56 | 148.0 (wrapper CPU) − 92.1 (plain CPU); 32 s of it in `test_m1_coverage` (the table is rebuilt for each of the 15 tests: 45.5 s against 13.2 s), 10 s in `test_m1_replay`, 5 s in `test_m1_limits` |
| core-load sample, 0.5 s before every test | 71.6 | 143 × 0.501 s; the sample is `core_busy_fractions(0.5)` (measured: 0.501 s per call, 5 calls) called from `engine/testwrap._wait_for_start` for every test |
| rest of the wrapper: admission, scratch files, scope start, poll granularity (`POLL_SECONDS = 0.1`), waiting for 3 idle cores | about 21 | remainder: 245.3 − 96 − 56 − 71.6; consistent with (total wall − sum of the tests' own wall) = 87.4 s minus the 71.6 s sample = 15.8 s outside the test processes, plus about 10 s (wall minus CPU) inside them |

Per test: the 112 tests that use less than 0.5 s CPU have a median wall of 0.146 s each (CPU 0.071 s), plus about 0.6 s outside the test process, of which 0.5 s is the sample. A trivial child (`python -I -B -c pass`) costs 0.15 s through `run_limited` (12 runs: 0.148 to 0.161 s; the first call 0.07 s), a bare interpreter 0.009 s, interpreter plus `import unittest` 0.035 s, `systemd-run --user --scope true` 0.016 s. So the fixed cost of one wrapped test is about 0.15 s (poll of 0.1 s plus start-up) in the test process and 0.5 s of load sampling before it.

**Confirmed:** the suspicion in report 014 holds. The 0.5 s sample is 29 % of the wall time (71.6 of 245.3 s) and is the largest single cost that does not depend on the code under test. The second large item is the per-test fresh process in `test_m1_coverage` (32 s of CPU).

**One concrete suggestion (nothing changed):** in `engine/testwrap._wait_for_start`, take the core-load sample once per `run_tests` call, or re-take it only if the previous sample is older than about 5 s, instead of once per test. Expected saving: 143 × 0.5 s = 71.6 s becomes between 7 × 0.5 s = 3.5 s (once per file) and about 20 s (every 5 s), i.e. 50 to 68 s, or 20 to 28 % of the 245 s. Trade-off: kickoff rule 5 says to wait for idle cores; the cache of up to 5 s keeps that rule in a time scale that is much shorter than any other session's job (the tests run 0.15 s on average), and the rule is still checked before the first test of every call. A second candidate, bigger for one file but needing a test change (so for the planner, not the builder): `test_m1_coverage` rebuilds the coverage table in every test process (45 s CPU against 13 s in one process).

## Problems and assumptions

- **Repetition 3 had one failing test**: `test_m1_replay.TestReplayNegative.test_cpu_limit_is_enforced_on_the_gate` ended after 0.26 s CPU and 0.85 s wall (it needs about 2.5 s). Four reruns through the wrapper at load 13 all PASS (2.45 to 2.56 s CPU). The output of the failed run was not stored (my summary script kept only status and times; an error of mine), so the cause is not confirmed. A guess: the "MACHINE BUSY, NOT A CODE DEFECT" refusal of the test helper (no idle core), because the start of repetition 3 was at load average 15.5. Support: in repetition 2 the plain run of the same file stopped with exactly that message ("0 of the 2 idle core(s) needed are free in the machine share") on another test of the file. This is a flaw of the test's dependence on a free machine, not a numerical error; whether the helper should wait before giving up is for the planner or the builder to decide.
- Because of that, repetition 3 has CPU and wall about 1 test shorter than a clean one; the effect on the medians is below the spread (the test normally needs 2.5 s).
- The plain-`unittest` comparison is my own addition (the plan asked for the wrapper only); it runs the same ids with no wall or memory limits, one process per file.
- Load changed between repetitions; no repetition was run on an idle machine, so the 219 s figure may still contain contention. A re-measure on a quiet machine would lower the baseline.
- The first call of `run_limited` in a process probes systemd once (0.07 s), included in the numbers.
- Limits kept: only `reports/`, `results/benchmarks/`, `results/tests/` and `scratch/tester/` written; no memory-kill test; cores 7-9 only; GPU not used (L2 runs with `device="CPU"` by default; no `--gpu` flag in its command); `ledger/runs.jsonl` unchanged (sha256 `4cef0a36...`, 10 lines); acceptance tests untouched.
