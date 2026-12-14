# Benchmark report 003: milestone 3 gate (gate step 3)

- Date: 2026-12-14 (measured 17:54 to 18:30, local time)
- Git commit: `aca831b` for all code measured. HEAD at the end of the run is `5ef5bda`; it differs from `aca831b` only in `notes/STATUS.md` (checked with `git diff --stat`). Working tree clean at the start and the end (`git status --short` empty apart from my own `results/benchmarks/003-m3-gate.json` and this report).
- Prompt in force: `prompts/003-m3-plan.md` with amendments A1 (`acceptance-v4`) and A2 (`acceptance-v5`), under `prompts/000-kickoff.md`
- Mode: benchmark (the auditor passed with notes, `reports/audits/004-m3-milestone-audit.md`)
- Related: `reports/benchmarks/002-m2-gate.md` (compared against; raw `results/benchmarks/002-m2-gate.json`), `reports/tests/023-m3-gate-full.md` (Aer child 861 to 880 MiB, whole-pipeline peak 980 to 1001 MiB)
- Raw numbers: `results/benchmarks/003-m3-gate.json` (commit, commands, parameters, machine state, per-test numbers, per-request ledger records). Working files and scripts: `scratch/tester/bench3/` (git-ignored).

## Verdict (a measurement, no pass/fail)

- **No slowdown against benchmark 002; every number is lower, by 16 to 36 %.** m1 (143 tests) 130.8 s wall / 105.9 s CPU against 200.6 s / 141.4 s; m2 (118 tests) 255.2 s / 211.5 s against 403.0 s / 285.1 s. All 143 + 118 + 75 = 336 acceptance tests PASS (the 2 memory-kill tests of m1 left out as instructed), 0 BUSY, 0 extra attempts.
- The two repetitions of m1 and m2 agree within 2 % (CPU: m1 105.7 and 106.1 s; m2 214.5 and 208.6 s), so the drop against 002 is **not noise**. Most of it is the machine: benchmark 002 ran at load average 8.4 to 10.6 (three sessions), this run at 0.9 to 2.0. Test files that never build the coverage table (`test_m1_replay` CPU $-23\,\%$, `test_m2_stage67` $-25\,\%$, `test_m2_localcheck` $-16\,\%$, `test_m2_replay_fixes` $-17\,\%$, and the trivial files `test_m1_guards`/`ledger`/`registry` $-23$ to $-32\,\%$) fall by about the same 16 to 32 %. A gate replay run alone (E3, 10.2 s CPU against 12.9 to 13.9 s in 002) falls by 21 to 27 %. I did not change any code between the two benchmarks, so the speed-up is load/clock state, not code (my inference).
- The coverage cache (step 3.0a) works as built (warm hit 0.20 s and 24 MiB against a 1.52 s and 776 MiB build) but its effect on the m2 suite **cannot be read off this comparison as the ~91 s that 002 predicted**; see section 1.
- No physics output changed: every replay in the requests is EQUAL (L2, E2, CS, E3, `skqd.vendor.ibm_rebuild`, `skqd.vendor.quantinuum_rebuild`, `H0_model`, `skqd.sim.aer_split`, `CV_2x2_info`, `H0_dryrun`); `acceptance-check` PASS (matches `acceptance-v5`); the real ledger `ledger/runs.jsonl` md5 `94330d3abb96...` unchanged; the hardware dry run is `REFUSED` in the IBM request, which is the designed outcome without an owner signature (stage 11 `PREPARED`, nothing submitted).
- **Memory margin is the one number that is tight:** the whole-pipeline acceptance test peaks at **997.8 MiB of the 1024 MiB cap (margin 26 MiB, 2.6 %)**, of which the Aer child is 869 to 872 MiB (section 4).

## Conditions

| item | value |
|---|---|
| machine | desktop shared with other sessions; job pinned with `nice -n 10 taskset -c 7-9` (`nproc` 3); i7-12700KF; GPU not used; `coding` environment read-only |
| limits kept | at most 3 GiB planned (largest single process 998 MiB); MemAvailable 16.3 to 17.1 GiB at every start (never below 4 GiB); no test over 2 min CPU (worst 68.0 s); no memory-kill test, no E1, no L4, no H0_2x2 assemble; never `--rebuild all --sim-shots 200` |
| load average (1 / 5 / 15 min) at start of m1 rep 1 | 1.24, 1.30, 1.45 (17:54) |
| start of m2 rep 1, m3 rep 1 | 2.01, 1.59, 1.54; 2.01, 1.88, 1.68 |
| start of the request block and of the coverage block | 1.3 to 1.7 and 1.6 to 1.7 (values per command in the JSON) |
| start of m1 rep 2 / m2 rep 2 | m2 rep 2 started at 1.24, 1.48, 1.64 |
| seed | none needed; replays and Aer calls use their registered seeds |
| `acceptance-check` | PASS: tests/acceptance matches acceptance-v5 |

Order of the runs: m1 rep 1, m2 rep 1, m3, then the requests (IBM, Quantinuum, 2x2 without vendor, 2x7), then coverage, then m1 rep 2, m2 rep 2, the 2x2 and 2x7 requests again, then the Aer probes. A second repetition was done for m1, m2, 2x2 and 2x7 because they differed from 002 by more than 15 %; m3, IBM and Quantinuum have no earlier benchmark and one repetition was requested.

## 1. Suites through the wrapper (`conductor.py test2m --cores 3`, one call per file)

Command per file: `nice -n 10 taskset -c 7-9 /usr/bin/python3 -I -B conductor.py test2m --start-dir tests/acceptance/<m1|m2|m3> --cores 3 <ids of the file>`. Values "rep 1 / rep 2"; the change is the mean of the repetitions against the 002 mean of its two repetitions ("002" column is wall / CPU).

### m1 (143 tests)

| file | tests | wall s | CPU s | peak MiB | 002 wall / CPU | change wall / CPU |
|---|---|---|---|---|---|---|
| `test_m1_compare` | 39 | 6.4 / 6.4 | 1.7 / 1.7 | 35 | 11.4 / 2.3 | $-44\,\%$ / $-26\,\%$ |
| `test_m1_coverage` | 15 | 34.9 / 33.4 | 30.3 / 29.5 | 797 | 51.4 / 45.7 | $-34\,\%$ / $-35\,\%$ |
| `test_m1_guards` | 23 | 3.6 / 3.6 | 1.1 / 1.1 | 21 | 4.7 / 1.5 | $-23\,\%$ / $-29\,\%$ |
| `test_m1_ledger` | 14 | 2.7 / 2.7 | 0.7 / 0.7 | 54 | 3.8 / 1.0 | $-28\,\%$ / $-32\,\%$ |
| `test_m1_limits` | 24 | 16.2 / 16.1 | 12.5 / 12.5 | 60 | 22.9 / 13.1 | $-29\,\%$ / $-4\,\%$ |
| `test_m1_registry` | 15 | 2.6 / 2.5 | 0.6 / 0.6 | 21 | 7.2 / 0.8 | $-65\,\%$ / $-23\,\%$ |
| `test_m1_replay` | 13 | 65.6 / 64.9 | 58.8 / 60.1 | 627 | 99.2 / 77.0 | $-34\,\%$ / $-23\,\%$ |
| **total** | **143** | **132.1 / 129.6** | **105.7 / 106.1** | | **200.6 / 141.4** | $-35\,\%$ / $-25\,\%$ |

### m2 (118 tests)

| file | tests | wall s | CPU s | peak MiB | 002 wall / CPU | change wall / CPU |
|---|---|---|---|---|---|---|
| `test_m2_counts` | 10 | 27.7 / 28.0 | 25.0 / 25.2 | 797 | 47.0 / 35.8 | $-41\,\%$ / $-30\,\%$ |
| `test_m2_encoding` | 9 | 4.8 / 4.5 | 3.5 / 3.4 | 777 | 6.2 / 5.0 | $-25\,\%$ / $-31\,\%$ |
| `test_m2_families` | 14 | 57.5 / 55.7 | 52.6 / 51.6 | 850 | 91.4 / 72.8 | $-38\,\%$ / $-28\,\%$ |
| `test_m2_ladder` | 17 | 36.2 / 34.9 | 31.8 / 31.1 | 777 | 62.8 / 45.0 | $-43\,\%$ / $-30\,\%$ |
| `test_m2_localcheck` | 7 | 39.3 / 38.3 | 34.9 / 33.6 | 489 | 48.6 / 40.8 | $-20\,\%$ / $-16\,\%$ |
| `test_m2_registry` | 14 | 2.4 / 2.4 | 0.6 / 0.6 | 23 | 7.1 / 0.8 | $-66\,\%$ / $-23\,\%$ |
| `test_m2_replay_fixes` | 10 | 11.9 / 11.9 | 5.6 / 5.4 | 144 | 14.4 / 6.6 | $-17\,\%$ / $-17\,\%$ |
| `test_m2_request` | 13 | 38.4 / 37.0 | 31.9 / 30.4 | 869 | 74.5 / 41.1 | $-49\,\%$ / $-24\,\%$ |
| `test_m2_stage67` | 4 | 28.9 / 27.7 | 26.1 / 24.9 | 806 | 38.0 / 33.8 | $-25\,\%$ / $-25\,\%$ |
| `test_m2_survey` | 11 | 2.0 / 2.0 | 0.5 / 0.5 | 22 | 2.9 / 0.6 | $-30\,\%$ / $-22\,\%$ |
| `test_m2_testwrap` | 9 | 9.4 / 9.2 | 2.0 / 1.9 | 38 | 9.8 / 2.7 | $-5\,\%$ / $-28\,\%$ |
| **total** | **118** | **258.7 / 251.6** | **214.5 / 208.6** | | **403.0 / 285.1** | $-37\,\%$ / $-26\,\%$ |

### m3 (75 tests; no earlier baseline, one repetition)

| file | tests | wall s | CPU s | peak MiB (largest test) |
|---|---|---|---|---|
| `test_m3_analysis` | 4 | 25.3 | 20.9 | 156 |
| `test_m3_cache` | 6 | 6.1 | 4.6 | 816 |
| `test_m3_dryrun` | 6 | 12.3 | 9.5 | 155 |
| `test_m3_fixes` | 16 | 37.2 | 28.5 | 825 |
| `test_m3_noise` | 7 | 1.9 | 0.9 | 32 |
| `test_m3_page` | 8 | 42.1 | 34.8 | 156 |
| `test_m3_pipeline` | 6 | 79.2 | 72.6 | **998** |
| `test_m3_sim` | 8 | 199.6 | **204.6** | 909 |
| `test_m3_vendor` | 14 | 90.1 | 87.6 | 258 |
| **total** | **75** | **493.9** | **464.0** | |

All three suites together: 336 tests, 782 s CPU (m1 105.9 + m2 211.5 + m3 464.0, means of the repetitions), 880 s wall. m3 alone is 59 % of that CPU. The plan A2 estimate for the whole pipeline test was 78 s CPU; measured 59.7 s CPU (`test_ibm_request_from_stage_0_to_13`, stop rule 105 s: not reached). Slowest tests: `test_m3_vendor.TestRebuild.test_ibm_route_reproduces_all_28_stored_circuits` 68.0 s CPU (the full 28-circuit rebuild), `test_m3_sim` five tests at 26 to 52 s CPU each (905 MiB), the whole-pipeline test 59.7 s. None is near the 120 s kill limit.

Wrapper overhead (wall minus CPU of all tests): m1 about 25 s, m2 about 44 s, m3 about 30 s (0.17, 0.37, 0.40 s per test); 002 had 35 to 61 s and 73 to 111 s for m1 and m2.

**Did the coverage cache (step 3.0a) reduce the m2 CPU as 002 section 5 predicted (about 91 s)?** The measured m2 CPU fell by 74 s (285.1 to 211.5 s), but the comparison is confounded by the machine (load 9 then, 1.2 to 2 now). Files that do not build the table fell by 16 to 25 % by themselves, and the coverage table build alone fell from 2.5 s to 1.52 s ($-39\,\%$) with no change to it. Scaling the 002 CPU by the 0.75 to 0.84 factor seen on the non-coverage files gives an expected 214 to 240 s without any cache effect; 211.5 s is at or just below the low end, so the cache accounts for about 0 to 30 s (my estimate, uncertain by that amount), **not 91 s**. A bound from the other side: a hit saves at most $1.52-0.20 = 1.3$ s here, so even 38 table-building tests could save at most about 50 s at today's speed. The prediction of 002 used the table build at 2.5 s on a loaded machine; the cache does what it should per call, but only the tests that go through `coverage.cached` (pipeline requests, lookups) use it, and the m1 and m2 coverage tests call `generate` directly on purpose. To measure the cache effect cleanly, one would run m2 twice on the same quiet machine with the cache switched off, which needs a source switch I may not add.

## 2. Requests (`conductor.py run`, fresh scratch ledger and runs folder per run; cold cache each time)

Command: `nice -n 10 taskset -c 7-9 /usr/bin/python3 -I -B conductor.py run <request.json> --runs-dir scratch/tester/bench3/runs_<tag>/runs --ledger scratch/tester/bench3/runs_<tag>/ledger.jsonl --wait-seconds 120 [--stop-after N]`, measured from a parent process with `getrusage` (CPU of the whole command with its children; "peak" is the largest resident set of any process of the tree). Requests: ladder $2\times2$ (or $2\times7$), $j_{\max}=1/2$, $g^2=4.0$, no static sites, `vendor` as named.

| request | exit | wall s | CPU s | peak MiB | furthest stage done | stopped because | 002 CPU (wall) |
|---|---|---|---|---|---|---|---|
| **IBM 2x2, stages 0 to 13, defaults** (rebuild `first_last`, 20 shots) | 0 | 61.4 | 58.4 | **869** | 13 | every stage done | new |
| Quantinuum 2x2, no stop | 0 | 28.6 | 26.2 | 773 | 9 | stage 10 STOPPED: no noisy simulation is built for the vendor `quantinuum` | new |
| 2x2 no vendor, `stop_after` 7 (rep 1, rep 2) | 0 | 26.9, 26.5 | 25.0, 24.6 | 773 | 7 | `stop_after = 7` | 34.5, 32.3 ($-27\,\%$) (35.3, 33.3 s) |
| 2x7 no vendor, `stop_after` 5 (rep 1, rep 2) | 0 | 13.9, 13.6 | 13.1, 12.7 | 773 | 5 | `stop_after = 5` | 16.6, 16.7 ($-22\,\%$) (17.1, 17.3 s) |

2x2 and 2x7 are more than 15 % below 002, so each was repeated; the repetitions agree within 2 to 3 %. As with the suites, this is the machine (E3 alone 10.2 s CPU now, 12.9 to 13.9 s then); no request is slower than in 002.

### Jobs inside the IBM request (scratch-ledger records; CPU s, job peak MiB)

| stage | job | status | CPU s | peak MiB |
|---|---|---|---|---|
| 6 | `skqd.gate.L2` | EQUAL | 2.27 | 194 |
| 7 | `skqd.gate.E2` | EQUAL | 4.11 | 144 |
| 7 | `skqd.gate.CS` | EQUAL | 1.77 | 583 |
| 7 | `skqd.gate.E3` | EQUAL | 10.31 | 216 |
| 8 | `skqd.vendor.ibm_rebuild` (2 of 28 circuits) | EQUAL | 5.99 | 225 |
| 10 | `skqd.gate.H0_model` | EQUAL | 0.79 | 110 |
| 10 | `skqd.sim.aer_split` (20 shots, seed 11) | EQUAL | **18.52** | **869** |
| 11 | `skqd.hardware.dry_run` | REFUSED (no owner signature; stage PREPARED, nothing submitted) | none | none |
| 12 | `skqd.gate.CV_2x2_info` | EQUAL | 3.53 | 124 |
| 12 | `skqd.gate.H0_dryrun` | EQUAL | 2.10 | 110 |

Jobs add up to 49.4 s of the 58.4 s CPU; the remaining 9.0 s is the conductor itself (coverage table build in a child 1.8 s, survey, family copy and hash checks of 30 stored files, noise-file freeze, page). The report carries no time per stage, so per-stage CPU is the job CPU above; the per-stage split of the other 9 s was not measured (it would need cumulative `--stop-after` runs, not done to keep the run lean). By stage the CPU is: 7 (gates) 16.2 s, 10 (Aer) 19.3 s, 8 (IBM rebuild) 6.0 s, 12 (analysis) 5.6 s, 6 (L2) 2.3 s. The two largest are the Aer job (32 % of the request) and the three gate replays (28 %). In the Quantinuum request, stage 8 (28 Quantinuum circuits, first/last = 2) costs 1.0 s CPU (199 MiB). The request ends with exit 0 at stage 9 and says why; it is not a failure.

## 3. `conductor.py coverage` and the cache

`coverage` always rebuilds (no cache). The cache is measured through `engine.coverage.cached(root, cache_dir=scratch/tester/bench3/cache)` in a fresh process each time (`scratch/tester/bench3/cached_probe.py`); same pinning.

| call | wall s | CPU s | peak MiB | 002 |
|---|---|---|---|---|
| `conductor.py coverage --out ...` (2 runs) | 1.53, 1.52 | 1.52, 1.52 | 776, 776 | 2.5 s, 775 MiB ($-39\,\%$ time, memory unchanged) |
| `cached`, cold (key miss, table built in a child, written, read back) | 1.79 | 1.79 | 773 | |
| `cached`, warm (hit) (2 runs) | 0.20, 0.20 | 0.20, 0.20 | **24.3, 24.4** | |

A hit costs 0.20 s and 24 MiB against 1.52 s and 776 MiB for a build: $-87\,\%$ time and $-97\,\%$ memory. A miss costs 0.27 s more than a plain build (child process, write, read back). Load 1.6 at the time of all five runs.

## 4. Memory headroom: the Aer child at `sim_shots` 20

One measurement as asked, plus one probe that answers a question the first one raises. Stage-10 job `skqd.sim.aer_split` run through `conductor.py run ... --first-stage 9 --stop-after 10 --sim-shots N` (scratch ledger; the job's own peak is the runner's measurement of its process tree):

| source | `sim_shots` | Aer child peak MiB | job CPU s |
|---|---|---|---|
| inside the full IBM 0 to 13 request | 20 | **869** | 18.52 |
| stages 9 to 10 only | 20 | 871 | 18.67 |
| stages 9 to 10 only | 4 | 872 | 16.00 |
| tester 023 (earlier) | 20 | 861 to 880 | |

- The Aer child peak is **869 to 872 MiB at 20 shots**, in agreement with tester 023 (861 to 880 MiB). Against the 1024 MiB cap of a job the margin is about 152 MiB (15 %).
- **It does not depend on the shots:** 4 shots 872 MiB and 16.0 s CPU, 20 shots 871 MiB and 18.7 s. About 16 s CPU and 870 MiB are a fixed cost of setting up the simulation; each shot costs about $0.17$ s CPU $((18.67-16.00)/16)$. So `sim_shots` is not the lever for memory.
- The test that wraps the whole pipeline (test process plus the Aer child inside its 1 GiB budget) peaks at **997.8 MiB** (`test_ibm_request_from_stage_0_to_13`; tester 023: 980 to 1001): margin 26 MiB (2.6 %). The `test_m3_sim` tests peak at 904 to 909 MiB. The margin of the Aer child alone is acceptable; the margin of the whole-pipeline test is not.

## 5. One concrete suggestion (nothing changed)

**Target the fixed setup cost of `aer_split.py`, not the shots.** Both the largest CPU item of the milestone-3 suite (`test_m3_sim`: 204.6 s of 464 s, 44 % of m3 and 26 % of all 782 s of the three suites, from five tests at 26 to 52 s each that start the job two or three times) and the memory margin (998 of 1024 MiB) come from the same thing: the job costs about 16 s CPU and 870 MiB before it simulates a single shot, whatever the shot count. The script builds the simulator with `AerSimulator.from_backend(backend_from_record(<stored calibration>))`; my guess, not measured, is that the noise model is built for the full device (156 qubits) while the circuit uses 15 qubits. Suggested change for the planner and builder: (a) first measure where the 16 s and 870 MiB go (`tracemalloc`/`cProfile` inside `aer_split.py`, one 20-shot run, 25 s CPU); (b) if it is the noise model, build it for the used qubits only, or build the simulator once and run the three seeded calls on it. Expected effect, if the guess is right: the Aer child falls well below 500 MiB, the whole-pipeline test gets over 100 MiB of margin instead of 26, and `test_m3_sim` falls by a large part of its 205 s. The result must stay bit-identical (the split identity at distance 0 and the registered counts are the test). No limit should be raised; the 1 GiB cap is doing its job.

## Problems and assumptions

- **The comparison with 002 is confounded by machine load** (002: 8.4 to 10.6, now 0.9 to 2.0), so "no slowdown" is established but the size of any code speed-up is not. The coverage-cache effect on m2 CPU is therefore estimated at 0 to 30 s with wide uncertainty, not measured. A clean A/B needs the cache switched off by an option, which does not exist.
- m3, the IBM request and the Quantinuum request have no earlier benchmark; they are first references and are single repetitions (as instructed), except that the Aer job was measured three times (18.52, 18.67 s; and 16.00 s at 4 shots).
- Per-stage CPU is only available for stages that run a registered job; the conductor's own 9 s in the IBM request is not split by stage.
- The first attempt to probe the Aer child with `--first-stage 10` ended at once with "needs stage 9: the noise file was not made in this run"; rerun with `--first-stage 9`. Costs 1.8 s each; not counted above.
- Quantinuum request ends at stage 9 (exit 0): "no noisy simulation is built for the vendor `quantinuum`"; that is the designed boundary (stage 10 is IBM only), not a failure.
- Limits kept: wrote only `reports/benchmarks/`, `results/benchmarks/` and `scratch/tester/`; source, ledger, locked tests, `work/`, `private/` not touched or read.
