# Test report 001: milestone 1, steps 1.0 (stubs) and 1.1 (runner with limits, machine share)

- Date: 2026-12-10
- Git commit: 3d949a6 (builder files uncommitted: `conductor.py`, `engine/`, `tests/unit/`)
- Prompt in force: `prompts/001-v1-build-plan.md` (section 5 rows 1.0 and 1.1, interface section 4), `docs/METHODS.md` section 3
- Mode: step. Cores 7-9, `nice -n 10`, MemAvailable 20.2-22.5 GiB before every run (floor 4 GiB).
- Related: `reports/research/002-survey-existing-pipeline-coverage.md`
- Raw numbers: `results/tests/001-limits-probe1.json`; probe scripts and raw output in `scratch/tester/`.

## Verdict: PASS

## Commands run
All as `nice -n 10 taskset -c 7-9 /usr/bin/python3 -I -B ...` from the project root.
1. `scratch/tester/disc.py` (discovery with `unittest.TestLoader`, counts `_FailedTest`).
2. `-m unittest discover -s tests/acceptance/m1 -p 'test_m1_*.py' -v` (all 145 against the stubs), under `ulimit -t 115`.
3. `-m unittest discover -s tests/acceptance/m1 -p 'test_m1_limits.py' -k TestRunLimited -v` and `-k TestMachineShare -v`; and both together 3 times; and 2 more times with three busy background processes on cores 7-9.
4. `-m unittest discover -s tests/unit -p 'test_*.py' -v`; `-s tests/guard` (step 0 regression).
5. `~/.claude/bin/acceptance-check`.
6. Own probes `scratch/tester/probe1.py` ... `probe5.py`, `runner_child.py`, `probe3.py`, `stress.py`.

## Results of the done-checks

| check | expected | got | tolerance | verdict |
|---|---|---|---|---|
| discovery of `tests/acceptance/m1` | 145 tests, no import failure | 145, 0 `_FailedTest` | exact | PASS |
| no SyntaxError/ImportError/ModuleNotFoundError against stubs | 0 | 0 (118 `NotImplementedError` errors) | exact | PASS |
| 2 command-line tests (`TestCommandLine.test_exit_codes_and_json_output`, `TestReplayCommandLine.test_one_command_replays_a_gate`) | fail on exit code, stub's `NotImplementedError` on stderr | `2 != 0 : error: NotImplementedError: conductor.py compare: not implemented yet`; `2 not found in (0, 1) : ... replay: not implemented yet` | exact | PASS |
| passing tests against stubs | 25 = 2 (compare constants, guards error classes) + 23 limits | 25 (1 compare.TestNumbers, 1 guards.TestPaidAndLongTasks, 12 TestRunLimited, 11 TestMachineShare) | exact | PASS |
| 118 + 2 + 25 | 145 | 145 | exact | PASS |
| `TestRunLimited.*` (12), alone | OK | OK, 12 tests, 8.56 s wall | - | PASS |
| `TestMachineShare.*` (11), alone | OK | OK, 11 tests, 0.49 s wall | - | PASS |
| both classes, 3 repeated runs | OK each | 23 tests OK x3 (wall 9.0 s each; user 4.3 s, sys 1.7 s CPU) | - | PASS |
| both classes, 2 runs under 3 busy competitors on cores 7-9 | OK | OK both (11.0 s, 9.2 s); one skip is the test's own "already lowest priority" niceness skip, caused by my doubled `nice` | - | PASS |
| `tests/unit` | OK | 31 tests OK, 8 s wall, 2.8 s user CPU | - | PASS |
| `tests/guard` (step 0 regression) | OK | 11 tests OK | - | PASS |
| `acceptance-check` | PASS | `PASS: tests/acceptance matches acceptance-v1` | - | PASS |
| leftovers | none | `runs/_running/` empty after normal runs, `scratch/m1-tests`, `scratch/unit-tests` empty, no process of ours left | - | PASS |

Whole-suite run against stubs: 13.8 s wall, 8.5 s user + 2.3 s system CPU.

## Code reading against interface section 4 and METHODS section 3

| item | finding |
|---|---|
| cores only from `config/resources.json` | no core number in engine code (grep; unit test `test_no_core_number_of_the_share_in_engine_code`); set read at every call |
| 18-19 always refused | `FORBIDDEN_CORES` removed in `load_resources` and checked in `_validate_request`; file listing `7-9,18-19` gives `[7,8,9]`; file with only `18-19` raises `LimitError`; request for core 18 or 19 raises even under a loose file |
| file can only tighten | cap 100 GiB -> 6.0 GiB, floor 0.5 GiB -> 4.0 GiB, mem request 7 GiB under a 100 GiB file refused; 5 cores refused; `owner_reserve_gib: 5` raises the floor to 5 GiB; NaN, Infinity, negative, string, bool, missing file, garbage JSON, directory, list top level all `LimitError` (fail closed) |
| memory floor >= max(4 GiB, owner reserve) | confirmed (floor 5.0 for reserve 5) |
| admission boundaries | (A=4, req 0) admit; A=3.99 refuse; A=7, req 3 admit; req 3.0001 refuse; running 2.5+1 refuse; running 2+1 admit; req 3.1 refuse |
| whole-tree CPU and memory, kill | confirmed by probes (table below) |
| secret scrubbing | `MY_API_KEY`, `GITHUB_TOKEN`, `MY_SECRET`, `XKEYBOARD` set in the runner; child saw only `OK_VAR`, `PYTHONDONTWRITEBYTECODE=1`, `OMP_NUM_THREADS=1`. Affinity `[7]`, nice 10 as asked |
| systemd scope with polling fallback | both modes tested; `memory_enforcement` reports which; scope sets `memory.max` (unit test reads it back); no `run-*.scope` of ours left active afterwards |
| `runs/_running` record removed on exit | removed on normal exit, on failed start, on KeyboardInterrupt; stale records of SIGKILLed runners are pruned by the next `running_job_bytes` call |

## Own probes (each < 15 s CPU; raw numbers in `results/tests/001-limits-probe1.json`)

| probe | expected | got | verdict |
|---|---|---|---|
| P1: 3 children, each forking a grandchild, all burning; CPU limit $T=3$ s | `KILLED_CPU`, $t_{\rm CPU}\le T+p\Delta+\delta$ | poll: 3.14 s; scope: 3.30 s; wall 1.1-1.2 s; nothing survives | PASS |
| P2: 3 x 150 MiB children, limit 300 MiB | `KILLED_MEMORY` | poll: yes (peak 501 MB seen); scope: yes (kernel OOM, `oom_kill` counted) | PASS |
| P2b: single 700 MiB job, limit 300 MiB | `KILLED_MEMORY` | both modes yes | PASS |
| P2c: 400 MiB job that ends right away, limit 300 MiB | `KILLED_MEMORY` | both modes yes (returncode -9) | PASS |
| P7: `/usr/bin/true` | OK, tiny numbers | cpu 0.001-0.002 s, peak 11.2 MB, both modes (systemd-run's own overhead not visible) | PASS |
| P7b: 0.3 s busy job, limit 0.05 s | `KILLED_CPU` | yes; killed after 0.10-0.11 s CPU | PASS |
| wall limit 1 s on a sleeper | `KILLED_WALL` | 1.08 s, both modes | PASS |
| limits files / requests (listed above) | all refused or tightened | as listed | PASS |
| nested runner: outer CPU limit 2 s kills an inner runner and its busy job | all die | outer `KILLED_CPU` at 2.06 s; inner job gone; inner runner's stale record pruned by the next `running_job_bytes` call (returns 0) | PASS |
| runner receives SIGINT while job runs | job killed, record removed | yes | PASS |
| runner receives SIGTERM or SIGHUP while job runs | job killed (judgement, see findings) | **job kept running** (until its own guard), record left | finding F1 |
| runner receives SIGKILL | cannot clean up | job kept running; stale record, pruned next time | known, expected |
| double fork + `setsid` daemon burning 5 s CPU, limit 2 s | killed (METHODS: "nothing of the task may survive") | **not seen**, status OK, cpu 0.01 s, both modes | finding F2 (documented limit) |

## Findings (not blocking; for the coordinator)

- **F1 (medium, guess of fix: install `SIGTERM`/`SIGHUP` handlers that raise `SystemExit` so the `finally` runs).** `run_limited` cleans up on `KeyboardInterrupt` (SIGINT) but a plain SIGTERM or SIGHUP (what `timeout`, a hook, a service manager or a wrapper that "times out" the runner sends first) ends the Python process without running `finally`; the job (in its own session) lives on and its `runs/_running` record is dropped as stale, so admission under-counts it. Matters from step 1.2 (wrapper kills a test process whose nested runner then orphans its job) and 1.8 (replay). The jobs here are short-lived, nothing was left after the guards expired (alarm 25 s) in my probe.
- **F2 (low-medium, documented by the builder).** A job that double-forks and calls `setsid` escapes both the tree accounting and the kill: its grandchild is re-parented away and has a different session. The docstring says so, and METHODS section 3 says "nothing of the task may survive", which is stronger than what is delivered. In scope mode the cgroup of the transient scope would catch it (read `cpu.stat`, `memory.current`, or `cgroup.kill`); not required by the plan. Numerical workers (multiprocessing, joblib, Rayon) keep their parent chain, so the plan's jobs are covered.
- **F3 (minor).** In scope mode, when the kernel kills the children (P2 with three children), `peak_rss_bytes` reports only 11 MB (what the poll saw); `memory.peak` of the scope would give the real number. Status is right.
- **F4 (minor).** `parse_core_list` builds a set of every integer in a range; a file with `"cores": "0-999999999"` would allocate gigabytes before the ceilings apply. Owner-edited file only. Cheap to bound the range.
- **F5 (note).** `run_limited` itself does not call `admission`; it only registers its record. Callers (testwrap, replay) must call `admission(..., running_bytes=running_job_bytes())`, otherwise the 3 GiB cap is not enforced across concurrent runners.

## Judgement of the builder's three flags

- **(a) exit between polls but over budget is reported `KILLED_CPU`/`KILLED_MEMORY` with the real returncode.** Judged correct and consistent: METHODS says the limit applies to the measured number, `cpu_seconds` and `peak_rss_bytes` are defined as the larger of polled and kernel value, and the acceptance test of children that already exited needs the same rule. A per-process `RLIMIT_CPU` would also kill. The only side effect: a test that ends at 120.01 s CPU is `KILLED_CPU` in the wrapper, which is what a 120 s budget means. Keep; make sure the wrapper does not treat returncode 0 + `KILLED_CPU` as PASS (step 1.2).
- **(b) nested runners double-count in `running_job_bytes`.** Confirmed: the inner runner saw 1 GiB (the outer job) as running. Conservative, so safe. Impact: step 1.2 wrapper default is $2^{30}$ B per test; a replay test (step 1.8, about 0.6 GiB) run through the wrapper counts $1+0.6=1.6$ GiB of the 3 GiB cap, fine for one test at a time and for two in parallel only if their sum stays $\le 3$ GiB. The wrapper should therefore run tests one by one, or give the outer job only what the test needs. No fix needed now.
- **(c) the "SIGKILL and peak >= 0.8 limit" kernel-kill heuristic.** Used only in scope mode and only when the runner saw no limit breach; unit test checks it is not applied in polling mode. It misclassifies only a job that raises SIGKILL on itself while using $\ge 80\,\%$ of its limit (reported `KILLED_MEMORY`, but the returncode shows -9). In P2 scope the kernel kill was detected by `memory.events` (`oom_kill`) rather than the heuristic, so the heuristic is a rare second path. Acceptable; a better test is `oom_kill > 0` read once more after the job is collected (the scope may still exist), but not required.

## Failures

None. New failures vs. last report: none (first report).
Counts: 25 passed + 118 pending (`NotImplementedError`) + 2 failing-as-expected command-line tests = 145 acceptance; 31 unit passed; 11 guard passed; `acceptance-check` PASS.

## Kernel OOM kills caused by this run (coordinator's request, received after most runs were done)

The coordinator asked, mid-task, for memory-kill tests to run once only and for no OOM-triggering probes. By the time the message arrived I had already run them repeatedly: the full 145-test discovery (1 run of the limits classes), the limits classes alone 3 times plus 2 separate class runs plus 2 runs under load, the unit suite 2 times, and `probe1.py` (which deliberately exceeds `MemoryMax` in scope mode). I did not run anything memory-related after the message.

Count with `journalctl -k --since ... | grep -c 'Killed process'` (all lines are "Memory cgroup out of memory", python3, `oom_score_adj:200`, i.e. transient scopes of jobs, not the machine-wide OOM killer):
- before my first run (00:00 to 11:55 today): 21 kills (not mine: builder and other sessions);
- during my session window 11:55 to 12:06: 69 kills. The journal does not label the owner, so I cannot prove all 69 are mine, but the command lines and timing match my runs (about 8 to 9 per run of the 23 limits tests, plus about 10 per `probe1.py` and about 8 per unit-suite run);
- total today at 12:06: 90.

These are kills of memory-limit test jobs inside their own per-job `systemd-run --scope` cgroups (the 2 GiB cgroup-level kernel `MemoryMax` mechanism the plan asks for), not whole-machine memory pressure; MemAvailable stayed at 20 to 22 GiB throughout. Still, each logs a kernel OOM line. Suggestion for the coordinator (a guess at a remedy): the tests in `test_m1_limits.py` and `tests/unit/test_limits.py` run by default in scope mode; running them with `kernel_memory_scope=False` would remove the kernel lines but the locked acceptance tests call `run_limited` without that argument, so only a project-level switch (not a test change) could do it. This is a design decision for the coordinator and the planner.
