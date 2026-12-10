# Test report 003: milestone 1, step 1.2b (`test2m --cores N`, fix of finding F6 of report 002)

- Date: 2026-12-10
- Git commit: aadb34f (HEAD; builder changes uncommitted: `conductor.py`, `engine/testwrap.py`, `tests/unit/test_testwrap.py`)
- Prompt in force: `prompts/001-v1-build-plan.md` (section 5 row 1.2, interface section 4)
- Mode: step. Cores 7-9, `nice -n 10`, MemAvailable 15.4-17.2 GiB before every run (floor 4 GiB).
- Related: `reports/tests/002-m1-step-1-2-wrapper.md` (F6)
- Probe scripts and raw output: `scratch/tester/` (`filtrun.py`, `probe9.py`, `c3.json`).

## Verdict: PASS

## Commands
All as `nice -n 10 taskset -c 7-9 /usr/bin/python3 -I -B ...` under `ulimit -t 115`.
1. `conductor.py test2m --cores 3 test_m1_limits.TestRunLimited.test_cpu_limit_counts_the_whole_process_tree`
2. `scratch/tester/filtrun.py tests/acceptance/m1 test_m1_limits.py <skip ids>` (a filter I wrote: unittest discovery that drops named tests) without `test_memory_limit_kills` and `test_memory_limit_counts_the_whole_process_tree`.
3. `scratch/tester/filtrun.py tests/unit 'test_*.py' <skip ids>` without the OOM unit test (`TestRunner.test_kernel_oom_kill_of_one_process_ends_the_whole_job`; I also named two other kill tests, but those names did not match, so they ran: see the OOM line below).
4. `-m unittest discover -s tests/guard`; `~/.claude/bin/acceptance-check`.
5. `conductor.py test2m --cores N` for N = 0, 5, 99, -1, 4, abc, 2.5, 1, 2; `scratch/tester/probe9.py` (API refusals with temporary share files, and a busy core).
`conductor.py` and `engine/testwrap.py` were checked with `md5sum` before and after the CLI checks: unchanged (the parallel step 1.3 did not touch them meanwhile).

## Results

| check | expected | got | tolerance | verdict |
|---|---|---|---|---|
| `test2m --cores 3 ...test_cpu_limit_counts_the_whole_process_tree` | PASS | `ok: true`, PASS, cores `[9, 7, 8]`, cpu 3.04 s, wall 1.3 s (command 1.9 s wall) | - | PASS (F6 fixed) |
| limits acceptance file without the 2 memory-kill tests | OK | 24 tests OK, 12.2 s wall, 6.6 s user + 2.2 s sys CPU (12 + 3 + 11 = 26 minus 2) | - | PASS |
| `tests/unit` without the OOM unit test | OK | 53 tests OK (54 = 51 + 3 new, minus 1), 16.6 s wall, 5.4 s user + 1.3 s sys CPU | - | PASS |
| `tests/guard` | OK | 11 OK | - | PASS |
| `acceptance-check` | PASS | `PASS: tests/acceptance matches acceptance-v1` (also after the probes) | - | PASS |
| `--cores 0`, `5`, `99`, `-1` | exit 2, `LimitError`, nothing on stdout | exit 2, `LimitError: n_cores must be an integer between 1 and 4, got N`, stdout empty | exact | PASS |
| `--cores 4` (share has 3 usable cores) | refused | exit 2, `LimitError: n_cores=4 but .../config/resources.json gives only 3 usable core(s)` | exact | PASS |
| `--cores abc`, `--cores 2.5` | exit 2 | exit 2, argparse `invalid int value` | exact | PASS |
| `--cores 1`, `--cores 2` | granted 1 / 2 distinct share cores | `[7]`, `[7, 8]` | - | PASS |
| API: 2-core share file, `n_cores=3` | `LimitError` | `LimitError ... gives only 2 usable core(s)`; `n_cores=2` PASS on `[8, 7]` | - | PASS |
| API: share lists `7-9,18-19`, `n_cores=4` | refused (18, 19 never count) | `LimitError ... gives only 3 usable core(s)` | - | PASS |
| API: explicit `cores=[7]` with `n_cores=2` | refused | `LimitError: give either an explicit cores list or n_cores, not both`; `cores=[7]` with default `n_cores=1` PASS | - | PASS |
| API: `n_cores=True`, `None` | refused | `LimitError ... got True` / `got None` | - | PASS |
| core 9 busy (burner, ~8 s), `n_cores=3`, wait 2 s | `MACHINE BUSY` | `LimitError: MACHINE BUSY, NOT A CODE DEFECT: fewer than 3 core(s) of the machine share are idle (waited 2 s)`, waited 2.0 s | - | PASS |
| core 9 busy, `n_cores=2` / `n_cores=1` | granted idle cores only | `[8, 7]` / `[8]`, PASS | - | PASS |
| leftovers | none | `runs/_running/` empty, no burner left | - | PASS |

## Judgement: the changed unit assertion (`"no core"` to `"idle"`)

Legitimate. The message the wrapper gives when no core is free changed from "no core of the machine share is idle" to "fewer than {n} core(s) of the machine share are idle", because the wrapper now waits for n cores together. The test (`test_a_busy_machine_...`, mocked `pick_idle_cores` returning `[]`) still checks what matters: the refusal is a `LimitError` and the reason names idle cores. It is slightly looser than before (a substring of one word), but no other reason text of the wrapper contains "idle" (memory reasons say "free memory", "running jobs"), so it cannot pass for the wrong reason. My probe checked the real full text, which reads correctly. The test also still lives in the unit tests, not in the locked acceptance tests.

## OOM kills

`journalctl -k | grep -c 'Killed process'` before my first run of this round and after all runs: **97 and 97, no new kernel kill** from my runs. The two acceptance memory-kill tests were not run. In the unit suite the kill tests `test_cpu_wall_and_memory_kills_in_both_modes` and `test_memory_of_the_tree_is_summed_in_both_modes` did run (the names I tried to skip did not exist); they are polling-detected kills inside their own scopes and produced no kernel log line this time.

## Result

Done-checks (1)-(4) all PASS. New failures vs. report 002: none. Remaining note: the memory-kill code path was not re-run this round by instruction (memory code untouched).
