# Tester report 018 — milestone 2, step 2.1 (request schema, pipeline skeleton, `conductor.py run`) and the fixes R1, R2a, `dirty` of report 017

- Date: 2026-12-11
- Git commit: `9e7fd38` (HEAD; the code under test is the uncommitted working tree; HEAD moved from `f7744c0` to `9e7fd38` during the run because the coordinator committed STATUS notes only)
- Prompt in force: `prompts/002-m2-plan.md` (§4 request and pipeline interfaces, §5 row 2.1, exit codes); `docs/METHODS.md` §1.3, §5, §8
- Mode: step
- Related: `reports/tests/017-m2-steps-2-0a-c-registry-replay-wrapper.md` (R1, R2a, `dirty`, L1)
- Raw numbers: `results/tests/018-m2-step-2-1.json`. Probes: `scratch/tester/r2/` (not committed, scratch is ignored).
- Machine: 12th Gen Intel i7-12700KF, cores 7–9 only (`nice -n 10 taskset -c 7-9`), load average 10–12, `MemAvailable` about 15–16 GiB, no GPU, `coding` environment not needed (all tests here are standard library). No login name or home path is written in this report.
- Not touched by me: the real `ledger/runs.jsonl` (md5 equal before and after), `work/`, `runs/`, any locked test. All probe ledgers and run folders were scratch.
- Kernel log, lines containing "Killed process": 126 before, 131 after. The 5 new ones are at 11:14–11:17, all memory-cgroup kills of a `python3` of about 105 MB resident in scopes named `su2qc-agentic-<id>.scope`. I ran no memory-kill test (no `test_m1_limits`, no `test_m1_guards` in my lists); the other two builders run unit tests of the runner at the same time. I cannot separate them further, so I report them as "not from a test I ran, source not identified".

## Verdict: A = PASS, B = PASS (with notes; none blocks)

| Part | Result |
|---|---|
| A. R1 (reference copy), R2a (placeholder as script), `dirty`, ledger seq 11 | all four PASS |
| B. Step 2.1 done-check (8 locked tests) | 8 / 8 PASS (run twice, CPU 0.06–5.8 s per test) |
| B. The other `test_m2_request` tests | 4 FAIL only because stages 1, 2, 3, 5 have no handler yet; 1 PASS (belongs to step 2.2) |
| Regression | 31 / 31 earlier m2 tests, 96 / 96 m1 (compare, coverage, ledger, registry, replay), 354 unit, 11 guard, `acceptance-check` PASS |

Counts: passed 8 (done-check) + 31 (earlier m2) + 96 (m1 subset) + 354 unit + 11 guard = 500; failed 0; pending 4 (expected, reason below); new failures versus report 017: none.

## Commands run (project root, all pinned `nice -n 10 taskset -c 7-9`)

```
conductor.py test2m --start-dir tests/acceptance/m2 --cores 1 <8 done-check ids>          # twice
conductor.py test2m --start-dir tests/acceptance/m2 --cores 1 <5 other test_m2_request ids>
conductor.py test2m --start-dir tests/acceptance/m2 --cores 1 <31 ids: registry 12, replay_fixes 10, testwrap 9>
conductor.py test2m --cores 3 <96 ids of test_m1_compare, _coverage, _ledger, _registry, _replay>
python3 scratch/builder/run_filtered.py tests/unit 'test_*.py'
python3 -I -B -m unittest discover -s tests/guard
~/.claude/bin/acceptance-check
scratch/tester/r2/probe_r1.py, probe_r1_head.py, probe_r2a.py, dirty_probe2.py, check_ledger.py,
  cli_malformed.py, odd_requests.py, pipe_probe.py, rec_probe.py, m_probe.py       # my own probes
```

## A. Fixes of report 017

| Check | Expected | Got | Result |
|---|---|---|---|
| R1: gate that overwrites the output, every file of that name anywhere in its run folder, every `.json` under `_conductor/`, the clone's working-tree copy; committed reference says value 1, gate writes 2 | `DIFFERENT` | `DIFFERENT`, `reference_source` `HEAD`; the run folder holds only `_conductor/{stdout,stderr}.txt`, the gate's script and its output (no reference copy exists to overwrite; the gate reported "overwrote 2" files: its own output and the clone file) | PASS |
| R1 with an explicit `references_dir` that the gate also overwrites | `DIFFERENT`, `reference_source` `directory` | `DIFFERENT`, `directory` (the reference is read into memory before the job starts) | PASS |
| R1 control: gate writes the committed value | `EQUAL` | `EQUAL` | PASS |
| R1 sensitivity: the same probe against `HEAD`'s old `replay.py` (extracted with `git archive`) | false `EQUAL` (the bug of report 017) | `EQUAL` in both modes (the gate overwrote `_conductor/refs/validation/A.json`), so the probe does detect the bug | PASS (probe is valid) |
| Record keeps the committed reference hash after the gate rewrote the clone file | committed hash | `6b1d354f…ac48fd` (committed), not the hash of the rewritten file | PASS |
| R2a: `{x}.py` (declared literally), `src/{x}/run.py`, `{python}` as script, `-{x}` before the script | refused | all refused: "the script … must be a literal declared input, not a {placeholder}" | PASS |
| R2a: `{x}` as an argument after the script; literal script | accepted | accepted | PASS |
| `dirty`: edit of `notes/`, `ledger/`, `reports/`, `results/`, `tests/`, `config/`; untracked `notes/`, `scratch/`, `tests/`, a top-level `conductor_new.py`; ignored `.pyc` | `false` | `false` in every case | PASS |
| `dirty`: tracked edit in `engine/`, `conductor.py`, `projects/`; untracked file in `engine/`, `engine/stages/`, `projects/` | `true` | `true` in every case | PASS |
| Ledger append-only | first 11 lines equal to HEAD | 11 lines at HEAD, 12 now, prefix byte-identical (`cmp`) | PASS |
| `verify()` with the external anchor seq 10 `e1383ad6…2645a0` | OK | OK, 12 entries; a wrong anchor hash and an anchor beyond the head are refused | PASS |
| Seq 11 head hash | `8310391efc24971b77bdda30483cc670ef65c7fe5cb4b61b4ca51bc5d7716a49` | equal | PASS |
| Seq 11 is the CV replay with the current task hash | `skqd.gate.CV_2x2_info`, EQUAL, Exact, hash equals `registry.task_sha256` | EQUAL, `exact` true, `written` true, hash equal, CPU 3.9 s, peak 124 MiB | PASS |
| Seq 11 provenance | `reference_source`, `threads`, `machine`, `conductor` present | `reference_source` `HEAD`, `worktree_differs` `[]`, `threads` all five variables `1`, `machine {cpu_model, mem_total_bytes, n_cpus}`, `conductor {commit f7744c0…, dirty true}` (true because the engine was uncommitted) | PASS |
| No login name or home path in the ledger | none | none | PASS |

Judgement on `dirty`: it now means exactly what the coordinator stated. A `config/resources.json` edit does not count (the share limits are not hashed into records; I suggested it last time, the coordinator chose not to — fine, because `limits` and `machine` are in each record). Judged sound; the flag now separates code and registry changes from notes and ledger appends, which was the over-broad part of report 017.

## B. Step 2.1

### Locked tests

| Test | Result |
|---|---|
| `TestSchema` ×5 (`test_defaults_are_filled_and_stated`, `test_error_class_is_shared_with_coverage`, `test_malformed_request_is_an_error_not_a_guess`, `test_request_file_must_be_clean_json`, `test_request_hash_is_canonical`) | 5 PASS |
| `TestRun.test_ladder_at_jmax_one_is_not_covered_yet` | PASS |
| `TestRun.test_unknown_observable_is_not_covered_yet` | PASS |
| `TestCommandLine.test_exit_codes` | PASS |
| `TestRun.test_round_trip_on_2x2` | FAIL, expected: `[0] != [0, 1, 2, 3]` (stages 1–3 have no handler) |
| `TestRun.test_stop_after_in_the_request_and_as_an_argument` | FAIL, expected: `[0] != [0, 1]` |
| `TestRun.test_the_coverage_table_decides_how_far_a_request_goes` | FAIL, expected: `[0] != [0, 1, 2, 3, 4, 5]` |
| `TestCommandLine.test_one_command_runs_a_request` | FAIL, expected: `furthest_stage_done 0 != 3` |
| `TestRun.test_static_charges_stop_where_the_table_says` | PASS (a step 2.2 done-check; stage 0 was registered by the other builder while I tested) |

The four failures are the plan's "fail only because stage handlers do not exist yet": the actual list is `[0]`, i.e. stage 0 (newly registered by step 2.2) is done and the next stage is "not built". No failure is of another kind. `output_tail` of each non-PASS test (the stage lists above) was kept in `scratch/tester/r2/pending.json`.

### The 2.1 state of the skeleton (stage handlers removed)

While I tested, the builder of step 2.2 added `register(0, …)` to the end of `engine/pipeline.py`. To judge step 2.1 itself I used a scratch copy of the tree with those registration lines removed (`scratch/tester/r2/tree21`, the clones symlinked) and, for the API, `pipeline.HANDLERS.clear()`:

| Check | Expected | Got | Result |
|---|---|---|---|
| `conductor.py run` of a covered 2x2 request (scratch runs dir and ledger) | stops at "stage 0 is not built", one ledger record | exit 0, `stopped_because` = "stage 0 is not built (stages with code: [])", `stages` `[]`, `furthest_stage_done` null, exactly 1 ledger line, run folder holds only `report.json` | PASS |
| Same by API with fake handlers for 0, 1, 2, 3, 5, 6, 7 | stage 4 `SKIPPED`, stops at "stage 8 is not built" | stages 0–7 with 4 `SKIPPED`, furthest 7, "stage 8 is not built (stages with code: [0, 1, 2, 3, 5, 6, 7])" | PASS |
| `stop_after` 3 | no extra entry, text contains `stop_after` | stages 0–3, "stop_after = 3: stage 4 was not asked for" | PASS |
| request `stop_after` 1 with argument 0 | smaller wins | stages `[0]`, "stop_after = 0: …" | PASS |
| 2x3 with static charges, fake handlers | table's stage as `STOPPED`, last entry, `result` null | stages 0 `DONE`, 1 `STOPPED` with the table's own `why`, `stopped_because` equal to it | PASS |
| STOPPED comes before "not built" | yes | with stage 0 registered and nothing else, the static case gives `STOPPED` at stage 1, not "stage 1 is not built" (code: the table test precedes the handler test) | PASS |
| Handler raises `KeyError` / returns `WAIT` / returns `FAILED` | reported with the stage, never swallowed | `FAILED: KeyError: 'boom'`; `WAIT: MACHINE BUSY x`; `FAILED: bad`; one ledger record each | PASS |
| Request not covered (jmax 1.0) | `stages == []`, `furthest_stage_done` null, `missing` = lookup's | as stated, 1 ledger record | PASS |
| Bad `stop_after` argument (14, -1, `True`, 2.0, "3") | `RequestError`, nothing written | `RequestError`; no ledger file and no runs folder | PASS |
| Pipeline ledger record | `task pipeline.run`, `inputs.request`, `outputs.report.json`, `furthest_stage_done`, harness, model | present; plus `request_sha256`, `answer`, `stopped_because`, `conductor {commit, dirty}`, `machine`, `environment {name conductor, python_version}` | PASS |
| Record content, no paths or login name | none | none in the record (767 characters). `report.json` and standard output contain the absolute `run_dir` and `report_path`, as plan §4 prescribes (`report.json` is the returned dictionary); they are under the git-ignored `runs/`, not in the ledger | PASS |

### Malformed requests through the command line (50 cases, scratch ledger and runs dir)

45 cases gave exit 2, nothing on standard output, and **nothing written** (neither ledger nor runs folder): repeated key (top level and nested), BOM, UTF-16, Latin-1, empty file, whitespace only, JSON list / string / `null`, broken JSON, trailing text, two documents, `NaN` and `Infinity` and `1e999` for `g2`, unknown field, `Lx` as text / float / bool / 10^6 / 10^400, `g2` as text / null / bool / negative, `jmax` as text or null, unknown or non-text `theory`, `observable` as integer or empty text, `stop_after` 14 / -1 / 2.0 / true, `static_sites` as text / float / duplicate / negative, missing `lattice`, `boundary` as integer, `quarks` as text, 100 000 nested brackets, a NUL byte, a missing file. `--stop-after 14`, `-1` and a missing file also exit 2 with nothing written; `--stop-after x` exits 2 through argparse.

Five cases are accepted as valid requests and answered "not covered yet" (exit 1, one ledger record): `Lx` = 0 and -2, `jmax` = -0.5 and 0.25, `lattice` = "triangle". See note N1.

## Notes for the coordinator (none blocks step 2.1)

| # | Note | Severity | Guess |
|---|---|---|---|
| N1 | `Lx` ≤ 1, `jmax` that is negative or not a half-integer are not `RequestError`: they are answered "not covered yet" with a correct reason ("a ladder needs at least two columns"; "ladders exist at j_max = 1/2 only"). The plan's closed schema does not list them, so this is a choice, not a deviation; exit code is 1, not 2. | low | inherited from the milestone-1 validator, which the locked m1 tests fix |
| N2 | **Request identity does not normalise numbers.** `jmax` 1 vs 1.0, `g2` 4 vs 4.0, `m` 0 vs 0.0 vs -0.0 give different `request_sha256` (checked: 7d25… vs 0a77… for `g2`; 56f7… vs 0f24… for a plaquette `jmax`; three hashes for `m`), although the coverage answer is identical and METHODS §8 says "two requests that differ only in stated defaults or key order are the same request". The canonical JSON of METHODS §1.3 keeps `4` and `4.0` apart on purpose, so this follows the letter of the plan. Should it be normalised? My judgement: yes for the three real-valued fields (`jmax`, `g2`, `m`: convert to float, map -0.0 to 0.0 in `validate`) because the hash is the key that binds every replay record to a request and the same physics would otherwise get several identities. It would not break any locked test (`validate(n) == n` and the equality tests hold, since Python `1 == 1.0`). A planner decision, since it changes §8. | medium (design) | follows from `canonical` distinguishing integers from decimals |
| N3 | `pipeline.register(True, …)` is accepted (a bool is an `int`) and registers stage 1. Internal API only; no request can reach it. | trivial | `isinstance(stage, int)` without the bool exclusion that the request validator has |
| N4 | A `RequestError` raised inside a stage handler is re-raised by `run` after the run folder was created and before the report and ledger record are written: an empty run folder and no record. By reading the code only (no probe: no handler raises it today). | low | deliberate pass-through of `RequestError` |
| N5 | A covered request that stops at "stage 0 is not built" exits with code 0 (plan: 0 = covered and no stage FAILED or WAIT). Correct by the plan, but a skeleton run that did nothing looks like success; `furthest_stage_done` is null in the output. | info | follows the plan's exit-code text |
| N6 | Error messages: `jmax` = "half" says "field 'jmax' (number) is required" although it was given; stderr of a file error contains the full path of the file. | trivial | shared message for missing and wrong type |
| N7 | `STAGES_BUILT` is computed from the registered handlers and rebinds a module variable in `register`. Correct as long as it is read as `pipeline.STAGES_BUILT` after import (the registrations are at the bottom of the module, so a plain `from engine.pipeline import STAGES_BUILT` is also correct). Judged sound; the plan's fixed tuple is replaced by something that cannot drift from the code. | info | |

## Regression

| Check | Expected | Got | Result |
|---|---|---|---|
| m1 `compare`, `coverage`, `ledger`, `registry`, `replay` through the wrapper (96 ids; `limits` and `guards` not run, memory-kill tests not run) | all PASS | 96 PASS, 133.5 s CPU; wall 12.0 min because the shared cores 7–9 were busy (other sessions): 5 tests (`test_m1_replay` ×5) each needed one `BUSY` rerun ("0 of the 1 idle core(s) needed are free"), all PASS at attempt 2 | PASS |
| Earlier m2 tests through the wrapper: registry 12, replay_fixes 10, testwrap 9 | 31 PASS | 31 PASS, 12.0 s CPU, 56 s wall, 3 `BUSY` reruns | PASS |
| unit folder (`run_filtered.py tests/unit`) | OK | 354 tests OK, 65.7 s (includes `test_request` 9, `test_pipeline` 16, `test_survey` 21 of the builders; `test_replay` 41, `test_registry` 39, `test_compare` 31) | PASS |
| `tests/guard` | OK | 11 OK | PASS |
| `acceptance-check` | PASS | `PASS: tests/acceptance matches acceptance-v2` | PASS |

The unit tests of the builder for R1 (`test_a_job_cannot_reach_the_reference_it_is_compared_with`), `dirty` (`test_dirty_counts_code_registry_and_rules_only`) and `compare_raw` are present and pass; my independent probes agree with them.

## In progress elsewhere

The other two builders changed files while I ran (`engine/pipeline.py` at 11:06 got `register(0, …)`, `engine/stages/survey.py`, `engine/coverage.py` and the coverage rules under `projects/*/coverage_rules.json` appeared as modified). Every test of theirs that I happened to run passed; none failed, so nothing is reported as "in progress elsewhere" on the failure side. The 12 min m1 wall is the contention these builders (and others) cause on cores 7–9.

## Summary

PASS for A (R1 fixed and shown with a probe that fails on the old code, R2a fixed, `dirty` as stated, ledger seq 11 append-only, anchored, provenance complete) and for B (8 / 8 locked done-check tests; the 2.1 skeleton stops at "not built" with one ledger record; 45 / 45 malformed-file cases exit 2 with nothing written). Four more `test_m2_request` tests fail only for missing stage handlers. Open for the planner: N2 (request identity and number spelling). Nothing for the builder to fix.
