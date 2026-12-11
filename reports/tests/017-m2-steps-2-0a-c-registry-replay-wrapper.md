# Tester report 017 — milestone 2, steps 2.0a (registry rules), 2.0b (replay fixes), 2.0c (test wrapper)

- Date: 2026-12-11
- Git commit: `29c97ba` (HEAD at the end of the run; it was `c402b6a` when I started — the coordinator committed STATUS in between, the code under test is the same uncommitted working tree)
- Prompt in force: `prompts/002-m2-plan.md` (§4, §5 rows 2.0a–2.0c, §6, §8 decision C); `docs/METHODS.md` §1.2, §2.7, §3, §5
- Mode: step
- Related: `reports/audits/001-m1-milestone-audit.md` (N2, N3, N7), `reports/audits/002-m1-milestone-reaudit.md`, `reports/benchmarks/001-m1-baseline.md`, `reports/tests/006-m1-step-1-5-registry.md` (R1/R2)
- Raw numbers: `results/tests/017-m2-steps-2-0a-c.json`
- Machine: 12th Gen Intel i7-12700KF, cores 7–9 only (`nice -n 10 taskset -c 7-9`), load average 10.9–12.6 throughout (other sessions busy), `MemAvailable` 15–17 GiB, no GPU, `coding` environment read-only. Out-of-memory kills in the kernel log today: 48 before, 48 after (none caused by this run). Gate E1 was **not** run. The real `ledger/runs.jsonl` was not written (md5 checked before and after); all replays used a scratch ledger.

## Verdict: PASS (with notes; none blocks)

| Step | Done-check | Result |
|---|---|---|
| 2.0a | 12 tests of §5 (`TestVolatileAgainstReference` 4, `TestSeedRanges` 3, `TestCommandRule` 3, `TestNewTaskFields` 2) | 12 / 12 PASS; the 2 excluded tests fail only for the missing `skqd.check.local_terms` (see below) |
| 2.0b | `test_m2_replay_fixes.*` | 10 / 10 PASS |
| 2.0c | `test_m2_testwrap.*` | 9 / 9 PASS |
| Regression | m1 acceptance through the wrapper (143, without the two memory-kill tests) | 143 / 143 PASS, twice |
| Regression | unit folder (304 tests), `tests/guard` (11), `acceptance-check` | 304 OK, 11 OK, PASS |

Counts: passed 143 (m1) + 31 (m2 done-checks) + 304 unit + 11 guard; failed 0; pending 2 (the two excluded m2 tests, correct reason); new failures versus the last report: none.

## Commands run

All from the project root, pinned `nice -n 10 taskset -c 7-9`.

```
conductor.py test2m --start-dir tests/acceptance/m2 --cores 1 <33 ids of test_m2_registry, test_m2_replay_fixes, test_m2_testwrap>
conductor.py test2m --cores 3 <143 ids of tests/acceptance/m1 without test_memory_limit_kills, test_memory_limit_counts_the_whole_process_tree>
python3 scratch/tester/suite2.py            # same 143 ids through engine.testwrap.run_tests(n_cores=3), counting load samples
python3 scratch/builder/run_filtered.py tests/unit 'test_*.py'
python3 -m unittest discover -s tests/guard
~/.claude/bin/acceptance-check
python3 scratch/tester/real_replays.py      # conductor.py replay of CV_2x2_info and E3 into a scratch ledger / runs folder
scratch/tester/evade.py, probe_replay.py, wrap_probe.py, dirty_probe.py   # my own probes (below)
```

## Acceptance tests of the three steps (wrapper, cores 7–9)

| Check | Expected | Got | Tolerance | Result |
|---|---|---|---|---|
| `test_m2_registry` 12 tests of 2.0a | PASS | PASS (each 0.1 s CPU) | exact | PASS |
| `TestCommandRule.test_registered_tasks_still_load` | fails only for `skqd.check.local_terms` | `AssertionError: 'skqd.check.local_terms' not found in {...}` (the first `assertIn` that can fail; E1 is in the registry, the E1 lines after it were not reached, so I checked them myself: E1 `cost.cpu_seconds` 900 ≥ recorded `runtime_s` 427.24, `cost.kind` `none`, `command[0]` `{python}`) | exact | PASS (expected failure) |
| `TestNewTaskFields.test_local_term_check_task_is_registered` | fails only for the missing task | `KeyError: 'skqd.check.local_terms'` | exact | PASS (expected failure) |
| `test_m2_replay_fixes` 10 tests | PASS | PASS (largest: real gate record 5.1 s CPU) | exact | PASS |
| `test_m2_testwrap` 9 tests | PASS | PASS (all one attempt, no busy attempt, 0.1–0.7 s CPU) | exact | PASS |

`output_tail` of the two non-PASS tests (kept as required by plan 002 2.0c; the long registry dump is cut, the machine path is replaced by `<project>`):

```
test_m2_registry.TestCommandRule.test_registered_tasks_still_load
...  AssertionError: 'skqd.check.local_terms' not found in {'skqd.gate.E2': {...}, ..., 'skqd.gate.E1': {'name': 'skqd.gate.E1', 'stage': 7, 'repo': 'su2qc-skqd', 'command': ['{python}', 'scripts/gate_E1.py'], ... 'cost': {'kind': 'none', 'cpu_seconds': 900, 'mem_bytes': 3221225472, 'cores': 1}, ...}}
Ran 1 test in 0.002s
FAILED (failures=1)

test_m2_registry.TestNewTaskFields.test_local_term_check_task_is_registered
ERROR: test_local_term_check_task_is_registered (...)
  File "<project>/tests/acceptance/m2/test_m2_registry.py", line 221, in test_local_term_check_task_is_registered
    task = R.load_registry(...)["skqd.check.local_terms"]
KeyError: 'skqd.check.local_terms'
Ran 1 test in 0.002s
FAILED (errors=1)
```

Both go green in step 2.8 (task `skqd.check.local_terms`).

## Regression

| Check | Expected | Got | Result |
|---|---|---|---|
| m1 acceptance via wrapper, 143 tests | all PASS | run 1: 143 PASS; run 2: 143 PASS; no test needed a second attempt | PASS |
| unit folder | OK | 304 tests, OK, 44 s wall | PASS |
| `tests/guard` | OK | 11 tests OK | PASS |
| `acceptance-check` | PASS | `PASS: tests/acceptance matches acceptance-v2` | PASS |

## Independent checks

### Ledger

| Check | Expected | Got | Result |
|---|---|---|---|
| append-only against the committed ledger | first 10 lines byte-identical | 10 lines at HEAD, 11 now, prefix identical | PASS |
| `verify()` with anchor seq 9 `68e7e03d…0be46` | OK | OK, 11 entries, head seq 10 `e1383ad6bffead40589adc8ef3318027e560df8a07075dc38b474572402645a0` (equals the builder's) | PASS |
| seq 10 is the CV replay and its task hash is the current one | equal | `skqd.gate.CV_2x2_info`, EQUAL, Exact; `task_sha256` `6553448e…ed12` = `registry.task_sha256` of the loaded task | PASS |
| seeds in that record equal the source constants | `range(2030, 2050)` and `[23+j for j in range(200)]` | `{first 2030, count 20}` (`scripts/gate_CV.py:74`), `{first 23, count 200}` (`scripts/gate_H0_2x2.py:50`); read from the clone: `DRAW_SEEDS_2X2 = tuple(range(2030, 2050))`, `RANDOM_SEEDS = [23 + j for j in range(200)]` | PASS |
| no login name or home path in the record | none | none (`~/miniforge3/...` only) | PASS |
| real ledger untouched by me | md5 equal | equal before and after | PASS |

Note L1: the seq-10 record was made before step 2.0b, so it has **no** `conductor`, `threads`, `machine`, `reference_source` or `worktree_differs` fields (its keys: commit, comparisons, environment, harness, inputs, limits, model, outputs, reason, references, refused_by, run, seeds, status, task, task_sha256). Plan 002 §5 only asked for one CV replay with the new task hash, so this is not a failure; but the ledger's newest record for CV has none of the N7 provenance. The coordinator may want one more CV replay (4 s) after 2.0b is committed, and a new head anchor.

### Replay fixes (2.0b), with my own probes on a made-up git project

| Check | Expected | Got | Result |
|---|---|---|---|
| uncommitted edit of a reference in a scratch clone copy | not used; named in `worktree_differs` | acceptance tests PASS; real clone: `worktree_differs: []`, `reference_source: HEAD` for CV and E3 | PASS |
| output that is an input but never written | `written: false`, DIFFERENT | acceptance tests PASS | PASS |
| a command that only `touch`es such a file | (undefined in the plan) | counts as written (`written: true`, EQUAL) — mtime based | note |
| volatile pointer hiding a flag (`/meta` over `/meta/ok`) | REFUSED before any copy | `REFUSED`, `refused_by: volatile`, reason names `/meta/ok`, `run_dir: None` (nothing left), ledger record present | PASS |
| real replays with the new code (scratch ledger) | EQUAL | CV: EQUAL, Exact, written, 4.9 s wall, 4.1 s CPU, 124 MiB; E3: EQUAL (not Exact, as in milestone 1), both outputs written, 15.3 s wall, 14.5 s CPU, 216 MiB | PASS |
| provenance fields | present, correct | `conductor {commit 29c97ba…, dirty true}`, `threads` all five variables `1`, `machine {n_cpus 20, cpu_model, mem_total_bytes}`; no host, user name or home path (grep) | PASS |

Judgement "dirty": defined as "any tracked file of the whole repository differs from HEAD, or an untracked file lies in `engine/` or is `conductor.py`". I tested it in a throw-away clone: clean → `false`; editing only `notes/STATUS.md` → `true`; appending a line to `ledger/runs.jsonl` only → `true`; untracked `engine/newmod.py` → `true`; untracked file under `projects/` → `false`; ignored `.pyc` → `false`. Verdict: acceptable but over-broad in one direction and narrow in the other. Because the ledger itself is tracked, the second replay of a session already says `dirty: true` until the coordinator commits, so the flag does not separate "engine code changed" from "ledger/notes changed". The narrow side is covered: project scripts and registry files are hashed in the record (`task_sha256`, `project_inputs`), so an untracked file under `projects/` is not invisible. Conductor commit source: `HEAD` of the repository that holds `engine/` (`ENGINE_ROOT` from the module path), not of the clone — correct (confirmed: it is the conductor's commit, not `33fed93d`). Suggestion (not a blocker): restrict `dirty` to `engine/`, `conductor.py`, `projects/` and `config/`.

### Registry (2.0a)

Command rule, my evasion attempts on a copy of gate E2 (`scratch/tester/evade.py`; only `{python}` may lead):

| Attempt | Result |
|---|---|
| `-Ic CODE`, `-c CODE`, `-cCODE`, `-I -c CODE`, `-m`, `-`, `--`, `-W`, `-X`, `-S`, combined `-Bu` | refused (not a script) |
| `perl -e`, `env python ...`, `python3` literal, `sh -c`, one joined string | refused (command[0] not `{python}` / shell) |
| absolute script, `..` in script, script not `.py`, script `.py`, null byte, undeclared script | refused |
| `{python}` script `-c cfg.json` (script's own option) | accepted, correct |
| undeclared placeholder after the script (`{Lx}`, `{python}`) | refused |
| script inside a declared folder (`src/skqd/evil.py`, `src` declared) | accepted (by METHODS §2.7: files under a declared folder are hashed) |
| all five allowed options in front | accepted |

Findings (none breaks a locked test):

- **R2a (real gap, low risk):** a placeholder in the script position or an option position is not checked. `["{python}", "{x}.py"]` with a declared parameter `x` and a literal input `{x}.py` validates, and `bind_command` then produces `["{python}", "1.py"]` — a script that is not a declared input and has no recorded hash. It needs a file literally named `{x}.py` to be declared, so it cannot happen by accident, and no registered task does it; the same for a path such as `src/{x}/run.py` (that one stays inside a declared folder, harmless). Cure: refuse `{…}` anywhere except in arguments after the script.
- **R2b (outside the rule, pre-existing):** `env` may set `PYTHONPATH`, `PYTHONSTARTUP`, `LD_PRELOAD`; `PYTHONPATH` injects code that has no recorded hash unless the command carries `-I`. METHODS §2.7 claims "the code that runs always has a recorded hash", so this contradicts the sentence in spirit. Not introduced by this step; for the planner.
- **R2c (false positive):** any argument whose basename is `sh`, `bash`, … (even a plain script argument such as `--shell bash`) is refused by the old shell test. Conservative; fine.
- **R2d:** the volatile-key check matches the key names `status`, `gate`, `criteria`, `passed` case-sensitively (`Status`, `PASSED` as keys are not found), as METHODS §1.2 says; verdict words as texts are case-insensitive. A text `"PASS (3/3)"` or `"OK"` is not a verdict word. By the written rule; mention for the planner.

Gate E1: `m2_gates.json` loads; `guards.check_task` on it with an empty approvals folder raises `LongRunError: skqd.gate.E1: 900 s of CPU is over 120 s; needs an owner-signed long-run approval` (E2 is allowed); no `owner/approvals` folder exists in the project. The script writes `reports/E1_gauss_law_two_builders.md` through `skqd.report.write_report`, whose `ROOT` is the folder two levels above `src/skqd`, i.e. the **scratch copy** during a replay, never the clone. E2 and E3 write `reports/E2_…md`, `reports/E3_…md` the same way and the milestone-1 registry does not declare them either. Judgement: it need **not** be declared. It is a side-effect report with a timestamp and environment, it is not compared, and declaring it would add a comparison of volatile text. The `notes` field already says so. (E1 was never replayed; its volatile keys, cost and seeds are the planner's estimate, as stated in the notes.)

### Wrapper (2.0c)

- Sample cache (my probe `scratch/tester/wrap_probe.py`, counting calls of `limits.core_busy_fractions`): 6 quick tests → 1 sample; 2 tests of 3 s followed by 6 quick tests → 2 samples in 8.2 s; explicit `cores=[7]` → 0 samples. A busy sample is dropped at once (`fractions=None`), a sample is never kept after a BUSY refusal, memory admission is asked at every test (0.1 ms).
- BUSY: reruns are bounded by `busy_retries` (default 2, ≤ 5, checked up front); `ok` is false for `BUSY`; a test with the marker that passes stays PASS; a failure without the exact marker is final at the first attempt (probe: a real failure whose message holds the marker in lower case ran once, status FAIL). All covered by the 9 acceptance tests and by my probes.
- Builder's design choices (the builder's list was not given to me; I judged what the code shows): (1) one cache per `run_tests` call, the first test always samples — sound; (2) a sample is reused only if younger than 5 s **and** it shows enough idle cores for this test, otherwise it is thrown away — sound, a busy picture can never serve a later test; (3) memory admission is not cached — sound; (4) the busy marker is searched in the last 4000 characters of the output of a **failed** test and the rerun forgets the sample, pauses 5 s, keeps the first refusal's output as `busy_output_tail` — sound; a real failure that prints the exact marker text would be shown as `BUSY` instead of `FAIL`, never as PASS, which is the safe direction (METHODS §3 says so). A KILLED test is never rerun.
- Re-measurement of the 143 m1 tests through `test2m --cores 3` (same 143 ids as benchmark 001), share idle apart from desktop programs, other sessions' jobs on other cores:

| Run | Wall | CPU (sum) | Sum of test walls | Load samples | Load average before / after |
|---|---|---|---|---|---|
| benchmark 001 (median of runs) | 245 s (219–265) | 148 s | — | 143 (0.5 s each = 72 s) | 7.5 – 15.5 |
| builder, contended | 288 s | — | — | — | — |
| this report, run 1 (`conductor.py test2m`) | 211 s | 146.5 s | 159.0 s | not counted | 12.37 / 11.47 |
| this report, run 2 (`suite2.py`) | 192.5 s | 141.4 s | 153.3 s | 40 (20 s total) | 12.18 / 10.93 |

  All 143 PASS in both runs, `attempts` 1 everywhere. Saved against the baseline median: 34 s (run 1) and 52.5 s (run 2); the plan expected 50–68 s. Run 2 meets it, run 1 is 16 s short; the spread of my two runs (19 s) is as large as the spread of benchmark 001 (46 s), so I read it as "about 40–50 s saved, 72 s of sampling reduced to 20 s". The 40 remaining samples are as expected (143 tests of about 1.3 s each, one sample per 5 s window). The rest of the wall (about 40–50 s) is process and scope start-up per test, not the wrapper's own checks (profiled: admission 0.1 ms). CPU time is unchanged, as it should be.

## Checks that have no test (flagged)

| Item | Status |
|---|---|
| R1 (replay): the committed reference is written to `<run folder>/_conductor/refs/<path>` and the **job runs in that folder**. My probe (`scratch/tester/probe_replay.py`, test `p1`): a made-up gate that writes value 2 and overwrites `_conductor/refs/validation/A.json` with the same document (committed reference says 1) gets status **EQUAL**; the record still shows the committed hash. Real gates do not touch `_conductor`, and E3's own rewrite of `data/references.json` goes to another path, so the N2 case is fixed; but a gate that can reach the staged reference can again compare with itself. Not a failure of any locked test; strictly weaker than "compare with bytes held by the conductor". Suggested: compare against the bytes held in memory (or stage the reference after the run). Guess for the origin: a convenience of reusing the file-based comparison function. | note for builder/auditor |
| L1: seq-10 CV record has no provenance fields (above) | note |

## Summary

PASS for 2.0a, 2.0b, 2.0c: 12 + 10 + 9 locked tests green, the 2 excluded tests fail only for the missing `skqd.check.local_terms`; 143 m1 acceptance tests, 304 unit tests, 11 guard tests, `acceptance-check`, ledger verification all green; E1 stays REFUSED. Wall of the m1 suite through the wrapper: 211 s and 192.5 s (benchmark 001: 245 s) at load average about 12; CPU 146.5 s and 141.4 s (148 s). Notes for the coordinator: R1 (reference staged inside the job's folder), R2a (placeholder allowed in the script position), L1 (seq 10 lacks provenance), `dirty` definition, R2b (`PYTHONPATH` through `env`).
