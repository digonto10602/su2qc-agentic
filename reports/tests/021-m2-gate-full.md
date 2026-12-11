# Tester report 021 — milestone 2 gate, step 1: mode `full` (m1 + m2 acceptance, unit, guard, acceptance-check, ledger, coverage, hygiene) and Part A pre-gate fixes

- Date: 2026-12-11
- Git commit: `754b0c1` (HEAD). The code under test includes six uncommitted files (Part A): `engine/localcheck.py`, `engine/replay.py`, `engine/stages/families.py`, `tests/unit/test_{families,localcheck,replay}.py`.
- Prompt in force: `prompts/002-m2-plan.md` (§5 row 2.9, §12)
- Mode: full
- Related: `reports/tests/020` (notes N1, N2, N5, N6), `reports/tests/019`, `reports/tests/017`
- Raw numbers: `results/tests/021-m2-gate-full.json`; probe scripts and outputs in `scratch/tester/r4/` (ignored by git)
- Machine: cores 7-9 only (`nice -n 10 taskset -c 7-9`), `MemAvailable` about 18 GiB, no GPU, load average 8-10. Largest resident memory measured by the wrapper: 891 MiB (limit 3 GiB). One heavy process at a time.
- Real ledger `ledger/runs.jsonl` md5 `94330d3abb96eefc0cab9f87f07f566d` before and after (13 lines, head seq 12). Nothing written to `results/` except this task's JSON, nothing to `work/`. E1 never run.

## Verdict: PASS (Part A: PASS; Part B: PASS), with 5 notes (none blocks)

Counts: acceptance 263 / 263 (m1 145, m2 118); unit 458 / 458; guard 11 / 11; failed 0; pending 0; BUSY reruns 0. One harness mistake of mine, recorded below (not a code failure).

## Part B 1. Acceptance tests through the wrapper (one `conductor.py test2m` call per file, `--cores 1`, `--busy-retries 3`)

| File | tests | PASS | CPU sum (s) | wall of the call (s) | largest single test CPU (s) | peak RSS (MiB) |
|---|---|---|---|---|---|---|
| test_m1_compare | 39 | 39 | 1.8 | 6.5 | 0.1 | 31 |
| test_m1_coverage | 15 | 15 | 32.6 | 37.1 | 3.8 | 783 |
| test_m1_guards | 23 | 23 | 1.2 | 3.8 | 0.1 | 22 |
| test_m1_ledger | 14 | 14 | 0.7 | 2.9 | 0.1 | 54 |
| test_m1_limits | 26 | 26 (25 + 1 rerun, below) | 12.5 | 16.7 + rerun | 3.3 | 159 |
| test_m1_registry | 15 | 15 | 0.7 | 2.6 | 0.1 | 21 |
| test_m1_replay | 13 | 13 | 62.0 | 69.3 | 11.8 | 615 |
| **m1 total** | **145** | **145** | **111.5** | **138.9** | 11.8 | |
| test_m2_counts | 10 | 10 | 25.8 | 28.7 | 5.5 | 782 |
| test_m2_encoding | 9 | 9 | 3.6 | 5.0 | 1.6 | 776 |
| test_m2_families | 14 | 14 | 54.8 | 59.9 | 19.5 | 850 |
| test_m2_ladder | 17 | 17 | 32.8 | 37.4 | 9.1 | 776 |
| test_m2_localcheck | 7 | 7 | 35.5 | 41.3 | 10.7 | 473 |
| test_m2_registry | 14 | 14 | 0.7 | 2.5 | 0.1 | 23 |
| test_m2_replay_fixes | 10 | 10 | 5.7 | 14.0 | 4.7 | 144 |
| test_m2_request | 13 | 13 | 29.3 | 36.2 | 7.4 | 802 |
| test_m2_stage67 | 4 | 4 | 26.9 | 30.0 | 26.7 | 777 |
| test_m2_survey | 11 | 11 | 0.5 | 2.1 | 0.0 | 22 |
| test_m2_testwrap | 9 | 9 | 2.2 | 8.4 | 0.4 | 38 |
| **m2 total** | **118** | **118** | **217.8** | **266.6** | 26.7 | |

No test came near the 120 s CPU limit (largest 26.7 s). Plan estimate for the gate: about 6 min CPU; measured 329 s CPU (5.5 min), 405 s wall.

**Non-PASS, with `output_tail` (one, my own harness error, not a code failure).** `test_m1_limits.TestRunLimited.test_cpu_limit_counts_the_whole_process_tree`, first call (`--cores 1`):
```
File ".../tests/acceptance/m1/test_m1_limits.py", line 93, in test_cpu_limit_counts_the_whole_process_tree
    r = self.run_limited(child(code), cpu_seconds=3, cores=allowed_cores(min(3, len(configured_cores()))))
File ".../tests/acceptance/m1/_m1util.py", line 122, in allowed_cores
RuntimeError: config/resources.json gives 1 usable core(s); this test needs 3
```
Cause: I gave that call one core, and the test needs three in its own affinity (as in report 014, which used `--cores 3`). I reran that one test alone with `--cores 3`: PASS, 2.82 s CPU, one attempt. The other 25 tests of the file were not rerun, so the two deliberate memory-kill tests ran exactly once (`test_memory_limit_kills`, `test_memory_limit_counts_the_whole_process_tree`: PASS, 0.15 s and 0.10 s CPU).

**BUSY reruns:** none (every `attempts` = 1).

## Part B 2. Unit folder and guard

| Check | Expected | Got | Result |
|---|---|---|---|
| `unittest discover -s tests/unit` in full, including the kernel-OOM unit test `test_limits.TestRunner.test_kernel_oom_kill_of_one_process_ends_the_whole_job` and `test_memory_kill_by_polling` | all OK, none skipped | 458 ran, OK, 0 skipped, 52.4 s wall, 33.5 s CPU, peak 811 MiB (report 020: 446 without the three memory-kill tests; the Part A tests add the rest) | PASS |
| `unittest discover -s tests/guard` | 11 OK | 11 OK, 2.6 s | PASS |

## Part B 3 - 6

| Check | Expected | Got | Result |
|---|---|---|---|
| OOM kills (`journalctl -k`, lines "Killed process") before / after | only my two deliberate memory-kill acceptance tests and the one kernel-OOM unit test | 131 before, 134 after = 3 new. 12:31:17 scope `su2qc-agentic-35b286cf81ff.scope` and 12:31:18 `su2qc-agentic-262e06a0d8aa.scope` (acceptance `test_m1_limits`, directly after the file ran); 12:39:31 `su2qc-agentic-4bf20ea60dfb.scope` (unit run). All three in `su2qc-agentic-*` scopes, none in any other slice or scope. | PASS |
| `~/.claude/bin/acceptance-check` | PASS against `acceptance-v2` | `PASS: tests/acceptance matches acceptance-v2` | PASS |
| `Ledger.verify(anchor)` with seq 12 `d0d3e1da…ad` | OK | OK, 13 entries; a wrong anchor (64 zeros) is refused (`entry 12 differs from the anchor`) | PASS |
| `conductor.py evidence … --anchor-seq 12 …` | exit 0, every latest row EQUAL, no same-definition non-EQUAL | exit 0; 8 tasks, 8 EQUAL, `not_reproducible: []`, 5 superseded rows (seq 3, 5, 9, 10, 11), head seq 12 = anchor; no home path in either written file | PASS |
| `conductor.py coverage --out scratch/…` against `results/coverage/` | byte-identical | `coverage.json` md5 `c9d881d0…` and `coverage.md` md5 `421100d3…`, both identical (`cmp`) | PASS |
| Hygiene, `git ls-files` plus the 6 uncommitted files (167 files) | no login name, no home path, no address, no key | login name: 0 hits. Home-path text: 5 lines in reports and `PROVENANCE.md`, all of them sentences that name the search pattern (no real path; same 5 lines in `git log -p master`). E-mail shapes: `example.invalid` test fixtures and two `@contextlib.contextmanager` decorators. Key shapes: fake probe values in `results/tests/007-ledger-probes.json`, the ledger's own regex, unit-test strings. No `.env`, no private-key file. `.gitignore` covers `work/`, `runs/`, `scratch/`, `graphify-out/`, `__pycache__/` (checked with `git check-ignore`); `git ls-files` has no file under them. | PASS |

## Part A. Pre-gate fixes (scratch probes with made-up inputs)

**N1 and N2, end to end** (`scratch/tester/r4/a_localcheck_probe.py`): a scratch project root whose copy of `local_term_check.py` is a stub that writes a chosen result file; the real `local_term_check`, `replay.run_task_in_scratch`, `_verdict` and ledger are used, $L_x = 3$ (9 terms). 40 cases, 40 as expected.

| Case group | Expected | Got | Result |
|---|---|---|---|
| good result; `max_abs_diff` $=0$ and $=10^{-12}$ (the bar itself) | PASS (9 / 9) | PASS, PASS | PASS |
| `max_abs_diff` $=-10^{-3}$, $-1$, NaN, $+\infty$, $-\infty$, `"0.0"`, `true`, `false`, `[0.0]`, key missing | FAILED, `n_pass` 0, ledger record, run folder kept, reason names the term | FAILED in 10 / 10; ledger record present and folder kept in each | PASS |
| `max_abs_diff` null; $10^{-6}$ | FAIL, 8 of 9 pass (null still a FAIL) | FAIL, `n_pass` = 8, both | PASS |
| term entry is text / null / list / number / `true` / `{}`; `support` text / null / `[]` / `[1.5]` / `[true]` / missing; `n_local_states` 0 / `"2"` / null / missing; `source` text / null / missing; `relation` 5 | FAILED, no exception | FAILED in 20 / 20, reason names the term and the field | PASS |
| `terms` a list; top level list; top level null; invalid JSON; 200 000-fold nested list; no file | FAILED, no exception | FAILED in 6 / 6 (nested list: "Stack overflow while decoding", no `RecursionError`) | PASS |
| ledger | 40 records | 40 lines, statuses FAIL, FAILED, PASS only | PASS |

**N5, one public replay helper** (`a_replay_probe.py`, `cmp_cv.py`):

| Check | Expected | Got | Result |
|---|---|---|---|
| fresh replay of `skqd.gate.CV_2x2_info` into a scratch ledger and scratch runs folder | EQUAL; same record keys as the committed seq 12 | status EQUAL, exit 0; top-level key set identical (21 keys); 7 value differences, all provenance, time or the hash of a volatile-bearing output: `conductor.commit` (`754b0c1…` vs `5b73781…`), `conductor.dirty` (true vs false), CPU 3.69 vs 4.07 s, wall 3.73 vs 4.16 s, peak RSS 130.18 vs 129.99 MB, cores [7] vs [8], output `validation/CV_2x2_info.json` SHA-256 (the file holds `runtime_s`, a volatile key: seq 5, 9, 10, 11, 12 all have different hashes). The `comparisons` block (Equal and Exact) is identical. | PASS |
| `replay()` of a `verifier` task | still refused | `ReplayError: skqd.check.local_terms: check type 'verifier' is not supported by replay in milestone 1`, nothing in the ledger, no run folder (the text is the same as in HEAD, line 290) | PASS |
| `localcheck.py` uses no underscore-private name of `replay` | none | none (it uses `run_task_in_scratch`, `head_commit`, `conductor_provenance`, `machine_description`, `CONDUCTOR_DIR`) | PASS |
| grep `replay\._` / `from .replay import _` over `engine/`, `conductor.py`, `tests/`, `projects/` | none | **1 hit outside `replay.py` and its own test: `engine/pipeline.py:142` uses `replay._sha256_file`.** It is in HEAD (not changed by Part A) and is not part of the verifier path; the other hit is the unit test's own `assertNotIn("replay._", …)` string. | NOTE (see N-a) |
| `run_task_in_scratch` and `localcheck` behave the same in practice | local check 2x3 ledger record unchanged in shape | covered by the 40 cases above and by the 7 `test_m2_localcheck` acceptance tests (all PASS, $L_x$ = 3..8 and $L_x$ = 9 NOT_AVAILABLE) | PASS |

**N6, `fetch` against the frozen SHA-256** (`a_fetch_probe.py`; scratch project root holding copies of the two 2x2 class A family files; request 2x2, $g^2=4$, $m=0.75$): 

| Case | Expected | Got | Result |
|---|---|---|---|
| unmodified file, real table | fetch works | OK, hash `fbdd73b1…` equals the table's, `verified` true | PASS |
| file re-written with one extra header key (circuits intact, `verify_family` still `ok`), table has the old hash | `FamilyError` "not the frozen file", nothing left in the run folder | `…is not the frozen file: its SHA-256 differs…`, run folder not created | PASS |
| same file, table hash replaced by the new hash | OK (proves the comparison is with the table) | OK | PASS |
| table entry for the file removed; `sha256` key removed; `sha256` null / 12345 / list | `FamilyError` "records no hash", nothing left | 5 / 5 `FamilyError` with that text, nothing left | PASS |
| table hash `000…0` (well-formed, wrong) | `FamilyError` not the frozen file | as expected | PASS |
| original bytes restored, real table | OK | OK | PASS |
| table whose stage 3 has no `evidence` key, or `evidence: null` | `FamilyError` | `KeyError: 'evidence'` and `TypeError`, raised in `coverage.lookup` → `_filter_coupling` (`engine/coverage.py:643`), before `fetch` reaches its own code | NOTE (see N-b), not an N6 defect |

Raw: 10 of the 12 fetch probe cases PASS and the 2 others are the NOTE row (my probe expected a `FamilyError` from a hand-damaged table; `fetch` is never called with hand-damaged tables, the generator always writes `evidence`).

## Notes (none blocks)

- N-a. `engine/pipeline.py:142` still calls the private `replay._sha256_file`. The N5 grep as worded in the brief gives this one hit. It predates Part A and is a plain file hash. Suggest the builder either exposes it (e.g. a public `replay.sha256_file`) or uses `hashlib` there; the auditor may want to see it.
- N-b. `coverage.lookup` raises `KeyError` / `TypeError` on a table whose stage lacks `evidence` or has `evidence: null` (pre-existing, only reachable with a hand-written table). Low risk.
- N-c. The committed `results/replay/m1-replay.{md,json}` are stale: they show head seq 9, anchor seq 7, 10 entries, 2 superseded. The ledger now has 13 entries, head seq 12; `conductor.py evidence` regenerates them (my copy is in `scratch/tester/r4/evid/`, not written to `results/`). Coordinator: regenerate and commit with the gate commit if wanted.
- N-d. Cosmetic: the reason for a missing `max_abs_diff` reads `'max_abs_diff' is 'missing'` (the default value of the lookup is the text `missing`); a result file that really holds the text `"missing"` gives the same message. No effect on the verdict.
- N-e. Time: the whole gate costs 329 s CPU through the wrapper for acceptance (plan: about 6 min CPU) and 52 s for the unit folder. m1 through the wrapper: 138.9 s wall as 7 calls (report 017: 192-211 s for the 143-test subset).

## Commands (all from the project root; Part A probes ran under `/usr/bin/python3 -I -B`)

```
nice -n 10 taskset -c 7-9 /usr/bin/python3 -I -B conductor.py test2m --start-dir tests/acceptance/<m1|m2> --cores 1 --busy-retries 3 <ids of one file>   # driver: scratch/tester/r4/run_all.py
nice -n 10 taskset -c 7-9 /usr/bin/python3 -I -B conductor.py test2m --start-dir tests/acceptance/m1 --cores 3 --busy-retries 3 test_m1_limits.TestRunLimited.test_cpu_limit_counts_the_whole_process_tree
nice -n 10 taskset -c 7-9 /usr/bin/python3 -I -B -m unittest discover -s tests/unit -p 'test_*.py' -v      # and -s tests/guard
~/.claude/bin/acceptance-check
conductor.py evidence --out scratch/tester/r4/evid --anchor-seq 12 --anchor-hash d0d3e1da7ae89544ab5b0caa915df6ff3c843cc6fdb192589c0f7a4265aad1ce --anchor-source "notes/STATUS.md (head of 2026-12-11)"
conductor.py coverage --out scratch/tester/r4/cov
conductor.py replay --runs-dir scratch/tester/r4/runs --ledger scratch/tester/r4/cv_ledger.jsonl --wait-seconds 300 skqd.gate.CV_2x2_info
```
