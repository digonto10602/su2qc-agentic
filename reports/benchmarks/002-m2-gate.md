# Benchmark report 002: milestone 2 gate (gate step 3)

- Date: 2026-12-11 (measured 12:51 to 13:22, local time)
- Git commit: `64ccacc` (HEAD, working tree clean: `git status --short` empty at the start and at the end)
- Prompt in force: `prompts/002-m2-plan.md` section 5 row 2.9 (estimate "about 6 min CPU through the wrapper" for 145 + 118 tests), under `prompts/000-kickoff.md`
- Mode: benchmark (the auditor passed with notes, `reports/audits/003-m2-milestone-audit.md`)
- Related: `reports/benchmarks/001-m1-baseline.md` (compared against; raw `results/benchmarks/001-m1-baseline.json`), `reports/tests/017-m2-steps-2-0a-c-registry-replay-wrapper.md` (m1 suite 192 to 211 s after the wrapper speed-up), `reports/tests/020-m2-steps-2-4-2-6-2-7-2-8-followups.md` (local check costs), `reports/tests/021-m2-gate-full.md`
- Raw numbers: `results/benchmarks/002-m2-gate.json` (commit, commands, parameters, machine state, every per-test number); working files and scripts in `scratch/tester/bench2/` (git-ignored)

## Verdict (a measurement, no pass/fail)

- **No slowdown against benchmark 001.** The m1 suite through the wrapper takes **200.6 s wall (185.1 to 216.1) and 141.4 s CPU (138.4 to 144.4)** against 245.3 s and 148.0 s in benchmark 001: wall $-18\,\%$, CPU $-4.5\,\%$. It sits in the 192 to 211 s window of report 017. The one file whose wall time is above benchmark 001 is `test_m1_replay` (99.2 s against 86.5 s, $+15\,\%$) but its CPU is $-5\,\%$ and its two repetitions are 113.6 s and 84.7 s: that is machine load (see "Problems"), not code.
- The m2 suite (118 tests) takes **403.0 s wall (381.2 to 424.8) and 285.1 s CPU (281.9 to 288.2)**. Both suites together (261 tests): 426 s CPU, 604 s wall. The plan's estimate for row 2.9 was "about 6 min CPU" (360 s) for 263 tests, so the measured CPU is 18 % above the estimate (the estimate is the plan's, not a test tolerance).
- 261 of 261 tests PASS in both repetitions, 0 BUSY, 0 busy reruns, 0 extra attempts. No physics output changed: the 2x2 request replays L2, E2, CS, E3 all EQUAL (2 of 2 repetitions), the local term check passes every term at $L_x=3..8$ with maximum difference exactly 0.0, `coverage` output is byte-identical to `results/coverage/`, `evidence` output equals `results/replay/` except the text of the anchor source (set differently on purpose).
- Two behaviours found while measuring (not slowdowns, both already known to the auditor): a plaquette request ends `FAILED` at stage 3 (exit 3), and a $2\times5$ request that is asked for stage 7 ends `FAILED` at stage 6 (exit 3). Details under "Problems".

## Conditions

| item | value |
|---|---|
| machine | desktop shared with two other sessions; this job pinned with `nice -n 10 taskset -c 7-9` (`nproc` 3); CPU i7-12700KF; GPU not used; `coding` environment read-only |
| limits kept | at most 3 GiB; MemAvailable above 4 GiB (never below 14.9 GiB); no test over 2 min CPU (worst 34.4 s); no memory-kill test, no E1 |
| seed | none needed; no stochastic input; replays use their registered seeds |
| load average (1, 5, 15 min) and MemAvailable at the start of m1 rep 1 | 8.82, 8.73, 8.68; 16.15 GiB (12:51:55) |
| end of m1 rep 1 = start of m2 rep 1 | 10.64, 9.70, 9.08; 14.91 GiB (12:55:31) |
| end of m2 rep 1 = start of m1 rep 2 | 8.85, 9.35, 9.17; 15.27 GiB (13:01:52) |
| end of m1 rep 2 = start of m2 rep 2 | 9.17, 9.20, 9.14; 15.16 GiB (13:04:57) |
| end of m2 rep 2 | 8.50, 8.97, 9.09; 15.91 GiB (13:12:02) |
| local check block, start | 8.41, 8.91, 9.07; 15.92 GiB (13:12:27) |
| coverage / evidence block, start | 8.53, 8.90, 9.06 (3 coverage runs); 8.65, 8.92, 9.07 (3 evidence runs) |
| requests block (per request) | start and end load, MemAvailable are in `results/benchmarks/002-m2-gate.json`, `requests`; load 8.5 to 9.4, MemAvailable 15.4 to 16.1 GiB in all |
| real ledger `ledger/runs.jsonl` | md5 `94330d3a...` before and after (unchanged); every request and check wrote to a scratch ledger |
| kernel OOM kill lines (`journalctl -k -g "oom-kill:constraint"`) | 134 before, 134 after |
| `acceptance-check` | PASS: tests/acceptance matches acceptance-v2 |

The load average counts all sessions; it stayed between 8.4 and 10.6 the whole time (benchmark 001 had 7.5 to 15.5), so this run is quieter than the baseline.

## 1. Suites through the wrapper (`conductor.py test2m --cores 3`, one call per file, 2 repetitions)

Command per file: `nice -n 10 taskset -c 7-9 /usr/bin/python3 -I -B conductor.py test2m --start-dir tests/acceptance/<m1|m2> --cores 3 <ids of the file>`. m1: 145 ids minus the two memory-kill tests (`test_memory_limit_kills`, `test_memory_limit_counts_the_whole_process_tree`) = 143. m2: all 118. Order of the four runs: m1 rep 1, m2 rep 1, m1 rep 2, m2 rep 2. "Median" of two repetitions is their mean; both values are shown so the spread is visible.

### m1 (143 tests) against benchmark 001 (median of 3, 245.3 s wall, 148.0 s CPU)

| file | tests | wall s rep 1 / rep 2 | wall median | wall 001 | wall change | CPU s rep 1 / rep 2 | CPU median | CPU 001 | CPU change | flag |
|---|---|---|---|---|---|---|---|---|---|---|
| `test_m1_compare` | 39 | 15.9 / 6.9 | 11.4 | 26.7 | $-57\,\%$ | 2.3 / 2.3 | 2.3 | 2.4 | $-4\,\%$ | |
| `test_m1_coverage` | 15 | 51.8 / 51.1 | 51.4 | 56.0 | $-8\,\%$ | 46.8 / 44.7 | 45.7 | 45.5 | $+0\,\%$ | |
| `test_m1_guards` | 23 | 3.9 / 5.4 | 4.7 | 15.0 | $-69\,\%$ | 1.5 / 1.5 | 1.5 | 1.9 | $-21\,\%$ | |
| `test_m1_ledger` | 14 | 2.9 / 4.6 | 3.8 | 9.7 | $-61\,\%$ | 0.9 / 1.0 | 1.0 | 1.1 | $-9\,\%$ | |
| `test_m1_limits` | 24 | 23.7 / 22.1 | 22.9 | 34.9 | $-34\,\%$ | 13.1 / 13.1 | 13.1 | 14.2 | $-8\,\%$ | |
| `test_m1_registry` | 15 | 4.2 / 10.2 | 7.2 | 11.4 | $-37\,\%$ | 0.9 / 0.8 | 0.8 | 1.2 | $-33\,\%$ | |
| `test_m1_replay` | 13 | 113.6 / 84.7 | 99.2 | 86.5 | **$+15\,\%$** | 78.9 / 75.1 | 77.0 | 81.0 | $-5\,\%$ | wall only, see Problems |
| **total** | **143** | **216.1 / 185.1** | **200.6** | **245.3** | $-18\,\%$ | **144.4 / 138.4** | **141.4** | **148.0** | $-4.5\,\%$ | |

All 143 PASS in both repetitions. Worst single test: `test_m1_replay.TestReplayEqual.test_e3_and_its_side_output`, 16.9 s CPU / 16.2 s wall (limit 120 s). Largest peak memory: `test_m1_coverage` 782 MiB.

### m2 (118 tests; no earlier m2 baseline, so the first reference)

| file | tests | wall s rep 1 / rep 2 | wall median | CPU s rep 1 / rep 2 | CPU median | peak MiB (largest test) |
|---|---|---|---|---|---|---|
| `test_m2_counts` | 10 | 52.0 / 42.1 | 47.0 | 36.3 / 35.4 | 35.8 | 782 |
| `test_m2_encoding` | 9 | 6.2 / 6.2 | 6.2 | 5.0 / 4.9 | 5.0 | 776 |
| `test_m2_families` | 14 | 94.5 / 88.4 | 91.4 | 71.3 / 74.3 | 72.8 | 850 |
| `test_m2_ladder` | 17 | 51.8 / 73.8 | 62.8 | 44.1 / 45.8 | 45.0 | 776 |
| `test_m2_localcheck` | 7 | 45.0 / 52.2 | 48.6 | 40.3 / 41.3 | 40.8 | 477 |
| `test_m2_registry` | 14 | 11.6 / 2.6 | 7.1 | 0.8 / 0.8 | 0.8 | 23 |
| `test_m2_replay_fixes` | 10 | 14.6 / 14.3 | 14.4 | 6.6 / 6.6 | 6.6 | 144 |
| `test_m2_request` | 13 | 53.6 / 95.4 | 74.5 | 41.2 / 41.1 | 41.1 | 802 |
| `test_m2_stage67` | 4 | 38.3 / 37.8 | 38.0 | 33.0 / 34.6 | 33.8 | 777 |
| `test_m2_survey` | 11 | 3.7 / 2.2 | 2.9 | 0.6 / 0.6 | 0.6 | 22 |
| `test_m2_testwrap` | 9 | 9.9 / 9.8 | 9.8 | 2.7 / 2.7 | 2.7 | 38 |
| **total** | **118** | **381.2 / 424.8** | **403.0** | **281.9 / 288.2** | **285.1** | 850 |

All 118 PASS in both repetitions, 0 BUSY. Worst test: `test_m2_stage67.TestPipelineThroughStage7.test_2x2_request_runs_its_gates_and_prepares_job_files`, 34.4 s CPU / 35.2 s wall (the stage-7 replays of the 2x2 request, see section 2). Next: `test_m2_families.TestFetch.test_fetch_copies_the_verified_family_into_the_run_folder` 26.0 s CPU (850 MiB, the largest peak of all 261 tests).

### Wrapper overhead

Wall time outside the test processes (file wall minus the sum of the tests' own wall): m1 60.7 s and 35.2 s (0.42 and 0.25 s per test), m2 73.0 s and 111.0 s (0.62 and 0.94 s per test). Benchmark 001 had about 87 s for m1 of which 71.6 s was the 0.5 s core-load sample before every test; the cached sample (step 2.0c) is clearly working: the m1 overhead per test is down from 0.61 s to 0.25 to 0.42 s. The rest varies from run to run and the same file can take 2.6 s or 11.6 s of wall with identical CPU (`test_m2_registry`): a guess is the 1 s wait-and-resample loop of `_wait_for_start` when the other sessions' load leaves fewer than 3 idle cores of 7-9 at the moment of a test.

Tests that rebuild the coverage table: 15 of 143 in m1 and 23 of 118 in m2 have a peak above 700 MiB (the table build is the only 700 MiB step); together they use 46.8 + 156.8 s CPU in repetition 1 (44.7 + 160.6 s in repetition 2), which is 48 % of the CPU of the two suites. This includes the replays and fetches they do after the build, so it is an upper bound on the cost of the build itself (see the suggestion).

## 2. Pipeline requests (`conductor.py run`, scratch ledger and runs folder, fresh for every run; 2 repetitions)

Command: `nice -n 10 taskset -c 7-9 /usr/bin/python3 -I -B conductor.py run <request.json> --runs-dir scratch/tester/bench2/runs_<tag>/runs --ledger scratch/tester/bench2/runs_<tag>/ledger.jsonl --wait-seconds 120`, measured from a parent process with `getrusage` (CPU of the whole command including the jobs it started; "peak" is the largest resident set of any process of the tree, which is the conductor itself). Requests (`scratch/tester/bench2/req/`): ladder with $j_{\max}=1/2$, $g^2=4.0$ (the coupling of the stored circuits, read from a family header), no static sites; `stop_after` 7 for $2\times2$ and $2\times5$, 5 for $2\times7$; plaquette $j_{\max}=1/2$ without `stop_after`.

| request | exit | wall s (rep 1, rep 2) | CPU s | peak MiB | furthest stage done | stopped because |
|---|---|---|---|---|---|---|
| 2x2 to stage 7 | 0 | 35.3, 33.3 | 34.5, 32.3 | 776 | 7 | `stop_after = 7` |
| 2x5 to stage 7 | **3** | 9.1, 8.7 | 8.6, 8.2 | 776 | 5 | stage 6 FAILED: no registered task is listed for ladder-2x5 at stage 6 in `stage_tasks.json` |
| 2x7 to stage 5 | 0 | 17.1, 17.3 | 16.6, 16.7 | 776 | 5 | `stop_after = 5` |
| plaquette $j_{\max}=1/2$ | **3** | 6.2, 5.8 | 5.7, 5.2 | 776 | 2 | stage 3 FAILED: `FamilyError: no compressed-circuit family for a 'plaquette' request (ladders only)` |

The coverage table says furthest stage 12 (2x2), 7 (2x5), 5 (2x7, then stage 6 needs the owner), 5 (plaquette) (`conductor.py lookup`); the pipeline handlers stop earlier for 2x5 and the plaquette (both known: audit notes N2 and N3 of `reports/audits/003`).

### Jobs inside the requests (from the scratch-ledger records: CPU, wall of the job, peak memory of the job)

| request | job (task) | status | CPU s (rep 1, rep 2) | job wall s | peak MiB |
|---|---|---|---|---|---|
| 2x2, stage 6 | `skqd.gate.L2` | EQUAL | 3.45, 2.77 | 3.60, 2.84 | 194 |
| 2x2, stage 7 | `skqd.gate.E2` | EQUAL | 4.37, 4.52 | 4.48, 4.60 | 153, 154 |
| 2x2, stage 7 | `skqd.gate.CS` | EQUAL | 2.55, 2.91 | 2.59, 2.98 | 583 |
| 2x2, stage 7 | `skqd.gate.E3` | EQUAL | 13.87, 12.86 | 13.98, 12.97 | 215, 217 |
| 2x7, stage 3 | `skqd.check.local_terms` ($L_x=7$, 25 terms) | PASS | 8.24, 8.01 | 8.40, 8.18 | 475, 473 |

Against report 001 (replays at load 12.5 to 13.5): E2 4.81 s, CS 4.00 s, E3 21.26 s, L2 3.12 s; now at load about 9, E2, CS and E3 are 6 to 38 % lower (E3 21.3 s down to 12.9 and 13.9 s), L2 is $-11\,\%$ and $+10\,\%$ in the two repetitions. Peak memory: L2, CS, E3 agree with 001 (194, 583, 215 to 217 MiB); **E2 is 153 to 154 MiB against 143.8 (+6.6 %)**, below the 10 % threshold, with a CPU that is lower than in 001; a guess is the runner measuring the child while it is still a fork of the large conductor process (the effect of `reports/tests/019`), not a change in the gate.

### Cost per stage (cumulative `--stop-after N` runs, 2 repetitions each, median wall; difference of two consecutive medians)

The report does not carry a time per stage, so the stage cost is the difference between runs that stop after consecutive stages; resolution is about 0.5 s (several increments come out $-0.4$ s, i.e. zero within noise). Stage 4 is `SKIPPED` (no code). "Wall of stop N" is the median over the two repetitions. The full runs of the first table were used for the last increment.

| request | wall of stop 0, 1, 2, 3, 5, 6 | stage 0 (start, coverage table) | stage 1 | stage 2 survey | stage 3 | stage 5 | stage 6 | stage 7 |
|---|---|---|---|---|---|---|---|---|
| 2x2 | 2.9, 2.6, 6.1, 6.1, 7.6, 11.3; full 34.3 | 2.9 | 0 | 3.5 | 0 | 1.6 | 3.7 (L2, 2.8 to 3.5 s CPU) | 23.0 (E2 + CS + E3 = 20.2 to 21.3 s CPU of jobs) |
| 2x5 | 2.9, 2.7, 6.1, 7.5, 9.3; full 8.9 | 2.9 | 0 | 3.4 | 1.4 | 1.9 | 0 (fails at once) | not reached |
| 2x7 | 2.7, 3.0, 5.9, 15.4; full (to 5) 17.2 | 2.7 | 0.2 | 2.9 | **9.5** (local term check 8.0 to 8.2 s CPU) | 1.8 | not reached (needs the owner) | not reached |

So every non-job stage is cheap; what a request costs is (a) 2.4 s CPU and 775 MiB for building the coverage table at the start (`conductor.py coverage` alone: 2.5 s, section 4), (b) the survey 3 s, (c) the jobs. For 2x2 stage 7 (three gate replays) is 67 % of the wall; for 2x7 the local term check is 48 % and the table build 16 %.

## 3. Local term check alone, $L_x=3..8$ (`engine.localcheck.local_term_check`, scratch ledger, one run each, limits 60 s CPU, 1 GiB, 1 core)

| $L_x$ | qubits | terms | status | max $\lvert h_t-\sigma h_{t'}\rvert$ | CPU s | job wall s | whole call wall s | peak MiB | report 020 CPU s | report 020 peak MiB |
|---|---|---|---|---|---|---|---|---|---|---|
| 3 | 20 | 9 | PASS 9 of 9 | 0.0 | 2.67 | 2.78 | 3.42 | 240.3 | not measured | |
| 4 | 28 | 13 | PASS 13 of 13 | 0.0 | 3.51 | 3.63 | 4.19 | 408.3 | not measured | |
| 5 | 36 | 17 | PASS 17 of 17 | 0.0 | 5.34 | 5.44 | 6.00 | 471.1 | 5.1 | 471 |
| 6 | 44 | 21 | PASS 21 of 21 | 0.0 | 6.15 | 6.27 | 6.82 | 460.4 | 6.2 | 460 |
| 7 | 52 | 25 | PASS 25 of 25 | 0.0 | 7.93 | 7.99 | 8.55 | 474.9 | 8.0 | 473 |
| 8 | 60 | 29 | PASS 29 of 29 | 0.0 | 9.76 | 9.92 | 10.48 | 465.9 | 10.5 | 466 |

Load 8.4 to 8.8 at the start of each row, MemAvailable 15.5 to 15.9 GiB. CPU against report 020: $+5\,\%$, $-1\,\%$, $-1\,\%$, $-7\,\%$ (within noise); peak memory identical to 1 MiB. CPU grows about linearly with the number of qubits, from 2.7 s at 20 qubits to 9.8 s at 60; memory does not grow beyond about 475 MiB. Every row is far under the 120 s rule and the 1 GiB job limit.

## 4. `coverage` and `evidence`

Each timed from a parent process (`getrusage` of the child), 3 repetitions, cores 7-9.

| command | wall s (3 runs) | CPU s | peak MiB | benchmark 001 |
|---|---|---|---|---|
| `conductor.py coverage --out ...` | 2.48, 2.64, 2.50 | 2.47, 2.63, 2.49 | 774.5, 774.7, 774.6 | 3.54 s wall (3.29 to 3.55) at load 13; peak 765 to 890 MiB (reports 019 and 020) |
| `conductor.py evidence --out ... --anchor-seq 12 --anchor-hash d0d3e1da...` | 0.044, 0.051, 0.042 | 0.043, 0.050, 0.042 | 20.6 | 0.094 s (anchor seq 7) |

Outputs: `coverage.json` and `coverage.md` byte-identical to `results/coverage/` (`cmp`). `evidence`: `m1-replay.json` and `.md` differ from `results/replay/` only in the text of `--anchor-source` (I passed "STATUS 2026-12-11 (head seq 12)" on purpose); exit code 0, ledger verifies with the anchor at seq 12 (13 entries).

Where the 2.5 s of `coverage` goes (profile, `scratch/tester/bench2/prof_cov.py`, `prof_cov2.py`): 302 JSON documents, 90.3 MB, are parsed with `json.loads`: 2.11 s of 2.53 s (84 %); six files account for 60 % of the parse time (22.4 MB: 0.42 s; 14.3 MB: 0.78 s; 10.1, 7.1, 7.4, 6.5 MB: 0.13 to 0.20 s each). The rest (hashing, gzip, `git ls-files`, plaquette cases) is about 0.4 s. The 775 MiB peak is the parsed documents held in `Reader.docs`.

## 5. One concrete suggestion for the largest cost (nothing changed)

**The largest avoidable cost is rebuilding the coverage table from 90 MB of JSON on every call: 2.4 to 2.5 s CPU and 775 MiB for each of at least 38 tests (15 in m1, 23 in m2 peak above 700 MiB) and for the start of every `conductor.py run`.** At 2.4 s each that is at least 91 s of the 426 s CPU of the two suites (21 %) and 70 to 90 % of the cost of any request that stops before stage 3 or runs no job (the stop-0 run: 2.9 s wall in total).

Suggested change: cache the table build on disk, keyed by content hashes, not by time stamps: key = SHA-256 over (the rules files, the HEAD commits of the clones, and the SHA-256 of every input file the build reads; those hashes are already computed by `Reader.evidence`, 786 references, about 0.06 s). A hit returns the stored `coverage.json` (0.1 to 0.2 s, a few MB of memory instead of 775 MiB); any change of an input changes the key, so a stale table cannot be served. The 302 inputs and the six big files (60 % of the parse time) are then read only on a miss. Expected saving: about 2.3 s per call, i.e. 90 s CPU of the suites (about 20 %) and 2.3 s of every request.

Trade-offs for the planner: (1) the locked tests `test_m1_coverage.test_generation_is_deterministic` and the like call `coverage.generate` directly and must keep exercising the real build, so the cache belongs in the callers (`pipeline.run`, `conductor.py lookup`, `conductor.py run`) behind an explicit argument, never inside `generate` by default; (2) the key must include the untracked study folders, which is why it has to be content hashes; (3) a cache file is a new write location (`scratch/` or `runs/`), which the confine rules have to allow. A smaller alternative with no cache: read only the fields the build needs from the six big files (a streaming parse), which would cut the parse time and the 775 MiB peak but not remove the repeated work.

## Problems and assumptions

- **Plaquette request ends `FAILED` at stage 3 (exit 3)** although the coverage table says furthest stage 5: `FamilyError: no compressed-circuit family for a 'plaquette' request (ladders only)`. This is audit note N2 of `reports/audits/003-m2-milestone-audit.md`; the cost in section 2 (5.8 to 6.2 s) is that of stages 0 to 2 plus the failure.
- **2x5 request to stage 7 ends `FAILED` at stage 6 (exit 3)**: `no registered task is listed for ladder-2x5 at stage 6 in stage_tasks.json` (audit note N3; the table says furthest 7 for 2x5). So the request asked for in the brief ("2x5 to stage 7") could only be timed up to stage 5; its cost, 8.7 to 9.1 s, is stages 0 to 5. The stage-7 replays (L2, E2, CS, E3) were measured on 2x2 only.
- **Wall time varies more than CPU time**, especially `test_m1_replay` (113.6 s then 84.7 s with CPU 78.9 s then 75.1 s) and `test_m2_request` (53.6 s then 95.4 s with CPU 41.2 s then 41.1 s). Same tests, same CPU, so the extra wall is waiting, not work. A guess: waits for 3 idle cores of 7-9 (the wrapper polls once per second when the sample shows fewer idle cores) and the 3-core grant colliding with the other sessions' threads. I did not record the idle-core state at each wait, so this is not confirmed.
- **Two repetitions only** (the brief asked for 2): the "median" of two is their mean, and the spread is between the two values shown. The benchmark-001 comparison uses its 3-repetition medians. A comparison that is meant to detect changes below about 10 % in the wall time of a single file needs more repetitions and a quiet machine; the CPU columns are more stable (differences between repetitions 0 to 5 %, except `test_m1_coverage`, 46.8 vs 44.7 s, 4.5 %).
- Stage costs come from differences between runs of different `--stop-after` (the report carries no per-stage times). Resolution about 0.5 s; two increments of $-0.4$ s are noise. The stage-3 cost of the 2x2 request (family copy and verification) is not resolved from zero by this method.
- Peak memory of a request is the conductor's own 776 MiB (table build); the jobs run as children with their own peaks (largest 583 MiB, CS), so a worst case of about 1.4 GiB at any moment, inside the 3 GiB share (my inference, not a measured sum; the wrapper and runner measure each process separately).
- The plain-`unittest` comparison of benchmark 001 was not repeated (not asked); the m1 numbers here are through the wrapper only.
- Limits kept: wrote only `reports/benchmarks/`, `results/benchmarks/` and `scratch/tester/`; source, ledger, locked tests, `work/` untouched; no memory-kill test, no E1; cores 7-9 only; GPU not used; the real ledger's md5 is unchanged.
