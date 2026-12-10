# Test report 002: milestone 1, step 1.2 (2-minute test wrapper) and fixes for findings F1-F4 of report 001

- Date: 2026-12-10
- Git commit: e63ae20 (HEAD; builder changes uncommitted: `conductor.py`, `engine/limits.py`, `engine/testwrap.py`, `tests/unit/test_limits.py`, `tests/unit/test_testwrap.py`)
- Prompt in force: `prompts/001-v1-build-plan.md` (section 5 row 1.2, interface section 4), `docs/METHODS.md` section 3
- Mode: step. Cores 7-9, `nice -n 10`, MemAvailable 14.7-17.2 GiB before every run (floor 4 GiB).
- Related: `reports/tests/001-m1-steps-1-0-1-1-limits.md`
- Probe scripts and raw output: `scratch/tester/` (`probe3.py`, `probe4.py`, `probe6.py`, `probe7.py`, `probe8.py`, `oom_since.txt`).

## Verdict: PASS (one design finding F6 for the milestone gate, not a failure of step 1.2)

## Commands
All as `nice -n 10 taskset -c 7-9 /usr/bin/python3 -I -B ...` under `ulimit -t 115`.
1. `scratch/tester/disc.py` (discovery count); `~/.claude/bin/acceptance-check`.
2. `-m unittest discover -s tests/acceptance/m1 -p 'test_m1_limits.py' -v` (ONE run: 12 + 3 + 11 tests, includes the two memory-kill acceptance tests).
3. `-m unittest discover -s tests/unit -p 'test_*.py' -v` (ONE run); `-s tests/guard`.
4. Probes F1 (`probe3.py`), F2 (`probe4.py`), F4 (inline), wrapper (`probe6.py`, `probe7.py`, `probe8.py`), `conductor.py test2m ...` (5 invocations).
5. `journalctl -k --since "2026-12-10 12:14:15" | grep 'Killed process'` and `task_memcg=` check.
No memory-kill test was repeated and no OOM-triggering probe was run (owner rule).

## Done-checks

| check | expected | got | tolerance | verdict |
|---|---|---|---|---|
| discovery | 145, no import failure | 145, 0 failed imports | exact | PASS |
| `acceptance-check` | PASS | `PASS: tests/acceptance matches acceptance-v1` | - | PASS |
| `TestTwoMinuteWrapper.*` | 3 OK | 3 OK | - | PASS |
| `TestRunLimited.*` / `TestMachineShare.*` | 12 / 11 OK | 12 / 11 OK (26 tests with the wrapper class, OK, 12.3 s wall, 6.7 s user + 2.0 s sys CPU) | - | PASS |
| `tests/unit` | OK | 51 tests OK (39 in `test_limits.py`, 12 in `test_testwrap.py`), 16.4 s wall, 5.8 s user + 2.1 s sys CPU. The brief said 40 + 12 = 52; unittest reports 51 | - | PASS (count note) |
| `tests/guard` | OK | 11 OK | - | PASS |
| leftovers | none | `runs/_running/` empty after normal runs, no `scratch/testwrap`, no process of ours, 0 active `su2qc-agentic-*` scopes | - | PASS |

## Probes for the earlier findings

| probe | expected | got | verdict |
|---|---|---|---|
| F1: SIGTERM to the runner while its job sleeps | job tree and `runs/_running` record gone | TERM: job dead, record removed. HUP: job dead, record removed. INT: job dead, record removed | PASS |
| F1: SIGKILL to the runner | cannot be handled | job lives on until its own guard; stale record, pruned by the next `running_job_bytes()` call (as documented) | as documented |
| F2: double fork + `setsid` daemon burning 5 s CPU, limit 2 s, scope mode | counted and killed | `KILLED_CPU`, cpu 2.01 s, no survivor | PASS |
| F2: same in polling mode | documented as not followed | status OK, cpu 0.02 s (the daemon escapes, as the docstring says) | documented limit |
| F4: `parse_core_list("0-999999999")` | clipped, no allocation | `[0..19]` in 0.04 s total; `load_resources` on a file with that spec gives `[0..17]` (18, 19 removed); a spec of 300 characters or `"1,"*150` gives `ValueError: core list longer than 200 characters`; `"7-9"` and `"3,5-6"` unchanged | PASS |
| F3 (`memory.peak` after kernel kill) | covered by unit test | not re-probed (would need an extra OOM kill; owner rule) | not re-run |

## Wrapper checks (`probe6.py`, `probe7.py`; cpu limit 1 s unless stated)

| check | expected | got | verdict |
|---|---|---|---|
| statuses in order | PASS, FAIL, PASS, FAIL (unknown id is a failure) | `test_pass` PASS rc 0; `test_fail` FAIL rc 1; `test_work` (0.4 s CPU) PASS, cpu 0.45 s; unknown id FAIL rc 1; `ok` False | PASS |
| 0.4 s busy test, limit 0.1 s | `KILLED_CPU`, not PASS | `KILLED_CPU`, rc -9, cpu 0.125 s, `ok` False | PASS |
| rc 0 with `KILLED_*` is not a pass | not PASS | the real runner reports -9 on a kill, so I could not produce rc 0 + `KILLED_*` without a mock; unit test `test_returncode_zero_with_a_killed_status_is_not_a_pass` mocks `run_limited` for `KILLED_CPU`, `KILLED_MEMORY`, `KILLED_WALL` and passes; the code maps only runner status `OK` to PASS | PASS (code read plus unit test) |
| cpu limit over 120 s refused | `LimitError` | 120.0001, 121, 1e9, 0, -1, NaN, True all `LimitError`; exactly 120 accepted; default 120 | PASS |
| admission asked with `running_job_bytes()` before each test | calls carry the running bytes | with a fake record of 1.5 GiB in `RUNNING_DIR` a spy saw `admission(1073741824, running_bytes=1610612736)` before both of two tests | PASS |
| running 2.5 GiB plus a 1 GiB test, cap 3 GiB | `MACHINE BUSY` after the wait | `LimitError: MACHINE BUSY, NOT A CODE DEFECT: running jobs 2.50 GiB plus this job 1.00 GiB would exceed the memory cap 3.00 GiB of the machine share: wait (waited 2 s)`, waited 2.0 s | PASS |
| free memory short (temporary share file with `owner_reserve_gib: 1000`; no memory eaten; `config/resources.json` untouched) | `MACHINE BUSY` | `MACHINE BUSY, NOT A CODE DEFECT: free memory 16.20 GiB is below the floor 1000.00 GiB: wait (waited 2 s)` | PASS |
| `cores=None` | one idle core of the share | `[7]`, PASS | PASS |
| tests one at a time | sequential | one `for` loop in `run_tests`; unit test checks no overlap of two sleeping tests | PASS |
| CLI `conductor.py test2m` | rc 0 PASS, 1 FAIL, 2 error | PASS test rc 0 with JSON; failing stub test rc 1 with `output_tail`; `bad_id` rc 2 `LimitError ... module.Class.method`; `--start-dir /nonexistent` rc 2 `LimitError` | PASS |
| nested: limits tests run through the wrapper | same status as bare | `test_cpu_limit_kills` PASS (cpu 2.25 s), `test_wall_limit_kills_a_sleeper` PASS, `test_child_runs_on_the_given_cores...` PASS (a `su2qc-agentic-*` scope inside a scope works) | PASS |

## OOM kills (owner rule)

`journalctl -k --since "2026-12-10 12:14:15" | grep -c 'Killed process'` after all my runs: **3** (the day's total before the window was 94; my previous round had caused about 69). The 3 kills: 2 at 12:14:26 (the two acceptance memory-kill tests) and 1 at 12:14:41 (the unit OOM test). All three `oom-kill:` lines have `task_memcg=/user.slice/user-1000.slice/user@1000.service/app.slice/su2qc-agentic-<id>.scope` with ids `511b548e16fb`, `144019e6809a`, `1115bd287c7e` (3 of 3). No other kill line appeared in the window. Each memory-kill test ran once.

## Findings

- **F6 (for step 1.11, not a failure of 1.2).** `conductor.py test2m` gives each test one idle core (interface: `cores=None` is one core) and has no option to give more. The locked test `test_m1_limits.TestRunLimited.test_cpu_limit_counts_the_whole_process_tree` needs 3 cores in its own affinity (`allowed_cores(3)`). Through the CLI it errors: `RuntimeError: config/resources.json gives 1 usable core(s); this test needs 3`. Through the API with `cores=[7, 8, 9]` it PASSes (cpu 3.14 s, wall 1.3 s). The milestone gate "all 145 through the wrapper" will therefore fail on this one test unless the wrapper can grant 3 cores. Guess at a remedy: add `--cores N` to `test2m`; for the coordinator to decide, no test or tolerance is touched.
- **Note.** Documented limit stays: polling mode (no user service manager) cannot follow an orphaned `setsid` daemon.
- **Note.** Unit-test count is 51 (39 + 12), not 52.

## Result

Acceptance: 26 of 26 limits-file tests PASS (23 earlier + 3 wrapper); the other 119 m1 tests were not re-run this round (pending stubs, unchanged by this step; discovery 145). Unit 51 PASS; guard 11 PASS; `acceptance-check` PASS. New failures vs. report 001: none.
