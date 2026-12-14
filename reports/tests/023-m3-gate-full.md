# Tester report 023 - milestone 3 gate, step 1 of 4 (mode: full), also the step test of 3.7a/3.7b

- Date: 2026-12-14
- Git: HEAD `d117b8d` ("STATUS: 3.7a/b built; M3 gate step 1 (tester full) running"), **plus an uncommitted working tree** of 14 modified files (the 3.7a/b change set: `conductor.py`, `engine/coverage.py`, `engine/localcheck.py`, `engine/pipeline.py`, `engine/stages/page.py`, `engine/stages/simulate.py`, `engine/stages/vendor.py`, and 7 unit-test files). `git status` shows no untracked file outside `scratch/` and `private/`. Nothing under `engine/`, `conductor.py`, `projects/`, `tests/` changed while I ran (I did not touch them; the sources were not modified by any other session as far as `git status` shows at the end).
- Prompt in force: `prompts/003-m3-plan.md` with amendments A1 and A2 (acceptance locked as `acceptance-v5`).
- Related: `reports/tests/022-m3-steps-3-0-to-3-6.md`, `reports/research/004-m3-plan.md`, `reports/tests/021-m2-gate-full.md`.
- Machine: cores 7-9 only (`nice -n 10 taskset -c 7-9`), `MemAvailable` 17.0-17.7 GiB at every start, load average below 1.4 at the start, no GPU, `coding` environment read-only, `PYTHONDONTWRITEBYTECODE=1`. I never opened, listed or grepped `private/`. I did not run `--rebuild all --sim-shots 200`, E1, L4, the H0_2x2 assemble or a full-size pipeline run.
- Raw numbers (JSON, sample files, scripts): `scratch/tester/gate/` (`out/` = step A, `res/` = memory samples, `f/`, `f_ibm/`, `nt1/`, `nt4/`, `g2/`, `cov/`, `evidence/`, scripts `*.py` next to them). Nothing was written outside `scratch/tester/` and this report, with one disclosed slip (section 8).

## Verdict

**PASS.** 338 of 338 acceptance tests pass (m1 145, m2 118, m3 75), 623 of 623 unit tests pass, the OOM unit test passes, `acceptance-check` PASS (`acceptance-v5`), ledger verifies from genesis with head seq 12 `d0d3e1da7ae89544ab5b0caa915df6ff3c843cc6fdb192589c0f7a4265aad1ce`, evidence 8/8 EQUAL, no write to the real ledger, 3.7 checks all as specified, hygiene clean. No memory kill, no BUSY rerun, no test above 73 s CPU.

One thing needs the coordinator's attention, not a failure: **the whole-pipeline test passes with only 23 to 43 MiB (2.3 to 4.2 %) of margin under the 1 GiB memory cap** (section 5). The cause is identified (the Aer simulator child plus the test process at stage 10), it is independent of cold or warm coverage cache and of the shot count, and it is stable to about 1 % over 6 runs. It will fail the day the simulator child grows by about 3 %. Plan section 10 says a memory kill on an idle machine is a stop; none occurred, so I did not stop, but I report the thin margin as a risk.

## 1. Acceptance tests (step A)

Driver `scratch/tester/gate/run_a.py`: one `conductor.py test2m --cores 3 --busy-retries 3` call per acceptance file, sequential, ids enumerated by `scratch/tester/gate/ids.py` (counts checked against the plan: 145 / 118 / 75). m1 includes the two memory-kill tests (`test_memory_limit_kills`, `test_memory_limit_counts_the_whole_process_tree`), run once, in `test_m1_limits`. Total wall 882 s (17:17:22 to 17:32:04), total CPU of the tests 777 s.

| Group | Expected | Got | BUSY reruns (`attempts`>1 or `busy_attempts`>0) | Max CPU of one test (limit 120 s) | PASS/FAIL |
|---|---|---|---|---|---|
| m3: analysis 4, cache 6, dryrun 6, fixes 16, noise 7, page 8, pipeline 6, sim 8, vendor 14 | 75 | 75 PASS | 0 | 72.5 s (vendor, all 28 circuits) | PASS |
| m2: counts 10, encoding 9, families 14, ladder 17, localcheck 7, registry 14, replay_fixes 10, request 13, stage67 4, survey 11, testwrap 9 | 118 | 118 PASS | 0 | 26.1 s | PASS |
| m1: compare 39, coverage 15, guards 23, ledger 14, limits 26, registry 15, replay 13 | 145 | 145 PASS | 0 | 11.3 s | PASS |
| `~/.claude/bin/acceptance-check` (before, after step A, at the end) | PASS acceptance-v5 | `PASS: tests/acceptance matches acceptance-v5` (3 times) | | | PASS |

Compared with report 022: the one expected failure there (`test_m3_sim.TestStage10.test_ibm_request`, `TypeError ... sim_shots`) now passes (27.7 s CPU, 909 MiB); `test_m3_pipeline` is no longer excluded and passes 6/6 (whole-pipeline test 57.4 s CPU, 1000.7 MiB). The two m1 memory-kill tests passed (0.1 s each; `peak_rss` 156 and 230 MiB, as designed).

PENDING tests (NotImplementedError): **0**.

## 2. Unit suite and the OOM unit test (step B)

| Check | Expected | Got | PASS/FAIL |
|---|---|---|---|
| `scratch/builder/run_filtered.py tests/unit 'test_*.py'` (cores 7-9, no `nohup`, own session) | all pass | **623 tests, OK**, wall 49.6 s, user CPU 25.6 s, system CPU 4.9 s, peak tree RSS 919.1 MiB (2 processes at t=5.4 s: unit process + a coverage-cache child) | PASS |
| Number of unit tests vs report 022 | at least 601 | 623 (+22: `TestCheckOptions` 6, `TestEncodingWords`, `TestEncodingAnswer`, vendor `select_ids`, simulate, page, localcheck coupling, audit-fix tests) | PASS |
| `test_limits.TestRunner.test_kernel_oom_kill_of_one_process_ends_the_whole_job`, once (gate only) | pass, one labelled kernel kill | OK in 0.26 s; kernel log: one OOM kill in scope `su2qc-agentic-89d614698548.scope` (anon-rss 104432 kB, 17:33:19) | PASS |

The unit run was started with `start_new_session=True`, not `nohup`, so the SIGHUP test of `engine/limits.py:570` is valid (the cause of the two invalid runs in report 022).

## 3. Ledger and evidence (step C)

| Check | Expected | Got | PASS/FAIL |
|---|---|---|---|
| `Ledger.verify()` from genesis | OK, 13 entries | OK, 13 entries | PASS |
| `Ledger.verify(anchor={seq 12, hash d0d3e1da7ae89544ab5b0caa915df6ff3c843cc6fdb192589c0f7a4265aad1ce})` | OK | OK; a wrong hash at the same seq is refused | PASS |
| Head | seq 12, hash `d0d3e1da7ae89544ab5b0caa915df6ff3c843cc6fdb192589c0f7a4265aad1ce` | `es[-1]["seq"] == 12`, `es[-1]["hash"] == d0d3e1da7ae89544ab5b0caa915df6ff3c843cc6fdb192589c0f7a4265aad1ce` (True) | PASS |
| `ledger/runs.jsonl` unchanged by every test and run of mine | md5 `94330d3abb96eefc0cab9f87f07f566d`, 13 lines | same md5 before step A, after A, after B, after all of E, F, G (checked 4 times); `git status` shows no change to `ledger/` or `results/` | PASS |
| `conductor.py evidence --anchor-seq 12 --anchor-hash ... --out scratch/tester/gate/evidence` | exit 0, 8/8 EQUAL | exit 0, `verify.ok = true`, `n_entries = 13`, `n_tasks = 8`, `n_equal = 8`, `all_equal = true`, `not_reproducible = []` | PASS |
| My evidence output vs `results/replay/m1-replay.{json,md}` | same | differ in one phrase only: the `anchor.source` text I typed ("STATUS.md M2 gate" vs "notes/STATUS.md (head of 2026-12-11)"); all numbers identical | PASS |

## 4. Coverage regenerated (step D)

`conductor.py coverage --out scratch/tester/gate/cov` (1.8 s wall, 1.3 s CPU, peak 773 MiB in one process; run twice: byte-identical `coverage.json` and `coverage.md`, so deterministic). Compared with the committed `results/coverage/coverage.json` by a structural diff (`scratch/tester/gate/covdiff*.py`): 143 differences, all in these groups.

| Difference | Count | Expected? |
|---|---|---|
| new `vendor` tag on evidence items of stages 8, 10, 11, 12 (107 x `"ibm"`, 4 x `"quantinuum"`; nothing else) | 111 | yes (vendor tags) |
| stage 13 `state` missing -> `runnable`, new `why` text, for the 2x2, 2x4, 2x5, 2x6 cases and the generic ladder rows; `ladder-2x2` `furthest_stage` 12 -> 13, `stopped_because` -> "every stage 0..13 has a stored result, a registered task or is optional" | 4 cases + 3 generic | yes (stage 13 runnable). No other case changes its furthest stage: 2x3 13, 2x3-static 0, 2x4 10, 2x5 7, 2x6 7, plaquettes 5, 5 |
| stage 6 evidence: a `verdict` field on every verification item, all `PASS` (2x2 7, 2x3 7, 2x4 7 items); two new items per 2x2 and 2x3 case (`eval_arch_*_k5_pruned.json`, rule `family-header-verifications`), `n_files` 5 -> 7 | 21 verdicts, 4 new items | yes (the new rule and the verdict rule of step 3.0) |
| stage 10 for 2x2: one new item `H0_model.json` (rule `noise-gate-h0-model`), `n_files` 7 -> 8, longer `note` | 1 | yes (new rule of 3.3) |
| `generic.registered_tasks`: + `skqd.hardware.dry_run`, `skqd.sim.aer_split`, `skqd.vendor.ibm_rebuild`, `skqd.vendor.quantinuum_rebuild` | 1 | yes |
| `sources.su2qc-skqd.rules_sha256`, `generator.sha256` (new `engine/coverage.py`), new sibling key `generator_sources` with 4 files (`engine/coverage.py`, `engine/compare.py`, `engine/stages/encoding.py`, `engine/stages/jobs.py`) | 3 | yes (audit N-T1 fix) |

Nothing unexplained. **Finding for the coordinator:** `results/coverage/` in the repository is stale (it predates the M3 rules and this step); it has to be regenerated and committed, or the next `lookup` after a clean checkout will still be answered from the cache but the committed file will disagree with the code. I did not write it (limit).

## 5. Resources (step E)

Method. Every test ran through `conductor.py test2m --cores 3 --busy-retries 0` (the wrapper that enforces 120 s CPU and a 1 GiB memory cap), launched by `scratch/tester/gate/sample_run.py`, which samples the whole process tree below it every 0.1 s: per process RSS, PSS (`smaps_rollup`, shared pages once), anonymous RSS, command line, and `memory.current/peak` of every `su2qc-agentic-*` cgroup scope.

What the wrapper enforces: `engine/limits.py:674` kills with `KILLED_MEMORY` when the **polled sum of RSS of the job's process tree** exceeds the limit (shared pages counted once per process, so the sum can only over-estimate). The cgroup (`memory.peak`) of the test's own scope never gets near 1 GiB here (255 MiB), because the simulator child runs in its own scope. So the margin that matters is the RSS sum against $1024$ MiB.

`test_m3_pipeline.TestWholePipeline.test_ibm_request_from_stage_0_to_13` (the locked whole-pipeline test, 3 sampled runs plus the one in step A):

| Run | Result | CPU (limit 120 s) | Wrapper peak (limit 1024 MiB) | Margin to the cap | My RSS-sum incl. wrapper processes | PSS-sum | Wall |
|---|---|---|---|---|---|---|---|
| step A | PASS | 57.4 s | 1000.7 MiB | 23.3 MiB (2.3 %) | - | - | 60.3 s |
| E1 | PASS | 58.2 s | 980.5 MiB | 43.5 MiB (4.2 %) | 999.3 MiB | 979.0 MiB | 62.0 s |
| E2 | PASS | 60.3 s | 995.7 MiB | 28.3 MiB (2.8 %) | 1014.4 MiB | 994.2 MiB | 63.5 s |
| E3 | PASS | 58.4 s | 996.7 MiB | 27.3 MiB (2.7 %) | 1015.6 MiB | 995.4 MiB | 62.4 s |

(The `test2m` launcher, 18.3 MiB, is in my RSS-sum but not in the wrapper's peak. CPU 57.4 to 60.3 s: 48 to 50 % of the limit, so the A2 split holds, plan section 10 "more than 105 s twice" is not near.)

**Which process makes the peak.** In all three sampled runs the peak is at $t\approx 52$ to $54$ s, during stage 10, with three processes alive:

| Process (run E1 at the peak) | RSS | PSS | anonymous |
|---|---|---|---|
| `projects/su2qc-skqd/scripts/aer_split.py --seed 11 --shots ...` (the Aer simulator child, its own cgroup scope) | 860.7 MiB (E2 879.1, E3 880.3) | 857.5 MiB | 796.1 MiB |
| the test process itself (`unittest`, it runs the pipeline in-process) | 120.2 MiB (E2, E3 117.0) | 110.8 MiB | 108.4 MiB |
| the `test2m` launcher | 18.3 MiB | 10.7 MiB | 9.9 MiB |

So the wrapper's job-tree peak $\approx 860\!-\!880 + 117\!-\!120 \approx 980\!-\!1000$ MiB is **the Aer simulator child plus the test process**, not the coverage-cache child and not two big processes coexisting by accident. Timeline of E1 (largest process per 5 s window): coverage table loaded in the test process 0-6 s (test process up to 262 MiB, then it falls back to 117 MiB), `laptop_L2` 193 MiB, `report_circuit_structure` 584 MiB (15 s), E3 203 MiB, vendor rebuild 226 MiB (28 to 33 s), H0_model 105 MiB, **`aer_split` 35 to 54 s, growing from 760 to 861 MiB**, CV and H0 gates 124 and 108 MiB. The window of the peak is the last 10 s of the simulator call, where its RSS has reached its plateau.

**Cold versus warm coverage cache.** The locked test uses a warm shared cache (`scratch/m3-tests/_cache`, `_m3util.py:73`). I also ran the same IBM request from the command line with a cold cache and `--sim-shots 6` (`F_ibm_cold`): the cache child (`python3 -I -B -c`, 773.1 MiB) lives from $t=0.3$ to $1.8$ s, alone with its 29.6 MiB caller; the later peak is again `aer_split` 879.1 MiB + the `conductor.py run` process 116.6 MiB = **995.8 MiB at $t=52.0$ s**. So cold or warm does not matter for the whole-pipeline peak, and the cache child (about 816 MiB in the builder's number, 773 MiB in mine) never overlaps the simulator. The sim shot count does not matter either: 6 shots gave the same 879 MiB child as 20.

Other tests asked for:

| Test | Result | CPU | Wrapper peak | Peak made of (RSS) | Margin |
|---|---|---|---|---|---|
| `test_m3_pipeline.TestWholePipeline.test_command_line` | PASS | 4.7 s | 827.4 MiB (A: 827.3) | cold-cache child 773.5 + `conductor.py run` 29.6 + test process 24.5 (the test has no shared cache here, so it builds the table: this is the 773 MiB child) | 196 MiB |
| `test_m3_fixes.TestCleanStop.test_command_line_exit_code_of_a_clean_stop_is_zero` | PASS | 4.4 s | 824.3 MiB | same three processes | 200 MiB |
| `test_m3_sim.TestStage10.test_ibm_request` | PASS | 28.0 s | 909.4 MiB (A: 909.0) | `aer_split` 877.8 + test process 31.8 | 115 MiB (11 %) |
| `test_m3_sim.TestSeedsAndCallSize.test_same_seed_same_counts_and_the_halves_add_up` | PASS | 52.2 s | 905.0 MiB (A: 902.4) | `aer_split` 880.9 + test process 24.6 | 119 MiB (12 %) |
| all 8 `test_m3_sim` tests in step A | PASS | 27.0 to 52.6 s | 895 to 909 MiB | same pattern | 115 to 129 MiB |
| unit suite (system Python, no cap) | OK | 30.5 s | 919.1 MiB | unit process + coverage child | no cap |

Memory kills in E: 0. The unit and acceptance memory-kill tests were run once each (section 7).

Judgement (a guess where it says so). The 2.3 to 4.2 % margin is real but reproducible: the simulator child is 861 to 880 MiB (about 2 % spread) and the test process 117 to 120 MiB. Anything that adds about 25 MiB to either (another library import in the pipeline, a bigger Aer build, another Python minor version, more data held by the pipeline after the coverage load) turns this into `KILLED_MEMORY` on an idle machine. Options for the planner, not for me (a guess): hold less in the test process (it carries 117 MiB, of which most is the coverage table and reports), reduce the simulator's baseline (its size is the 12-qubit noisy simulator and the import, not the shots), or state in the plan that the pipeline test's cap is 1.25 GiB. I did not change anything, per plan section 10 ("do not change limits").

## 6. 3.7-specific checks (step F)

Nothing in this section ran the 200-shot or all-circuit configuration. Scripts: `scratch/tester/gate/f_checks.py`, `f_report.py`, `f_select.py`, `nt1/nt1.py`, `g2/g2.py`; run folders `f/`, `f_ibm/`, `nt1/`, `nt4/`, `g2/`.

| Check | Expected | Got | PASS/FAIL |
|---|---|---|---|
| IBM request to stage 13, `--sim-shots 6` (cold scratch cache, scratch ledger, `--harness tester`): `report.checks` | `{"rebuild": "first_last", "sim_shots": 6}` | exactly that; `covered = true`, furthest stage 13 | PASS |
| Same run: ledger `pipeline.run` record `parameters` | same dict | `{'rebuild': 'first_last', 'sim_shots': 6}` (seq 10); the task records `skqd.sim.aer_split` parameters `{'seed': 11, 'shots': 6}` (EQUAL) and `skqd.vendor.ibm_rebuild` `ids = ['B0_ref06_k1', 'B1_ref14_k4']` (EQUAL) | PASS |
| Same run: stage 8 `selection` and text | rule `first_last`, 2 of 28 | `{'rule': 'first_last', 'n_selected': 2, 'n_available': 28}`; why: "30 of 30 stored files match their hashes; rule first_last: 2 of 28 step circuits compiled again; 2 of 2 rebuilt equal to the stored manifests" | PASS |
| Same run: stage 10 | 6 shots, whole = halves | `sample.shots = 6`; "6 shots at seed 11: the whole call equals its two halves (distance 0)" | PASS |
| Page `report.html`: options sentence and spans | rule and number as spans with pointers | spans `/checks/rebuild = first_last`, `/checks/sim_shots = 6`, `/stages/8/result/selection/{rule,n_selected,n_available} = first_last, 2, 28`, `/stages/10/result/sample/shots = 6`; the text says "The default compiles two circuits again; asking for the rule all compiles every step circuit again." No `/home/` path, no login name in the page | PASS |
| `select_ids` on the real index (`data/hardware/H0_2x2_prep`, 28 ids, index order = sorted) | first_last = first and last; `all` = 28 in index order | `['B0_ref06_k1', 'B1_ref14_k4']`; `all` equals the index order, 28 ids; one id gives the one; `"ALL"`, `""`, `None`, `"first"`, `["all"]` and an empty list refused (`VendorError`) | PASS |
| Bad values (11 cases: `--rebuild ALL`, empty, `none`; `--sim-shots 0, 1, 21, -2, 602, 1000000, 2.0, abc`) | exit 2, nothing on standard output, nothing written | all 11: exit 2, 0 bytes on standard output, the run folder, the ledger and even the scratch parent folder do not exist afterwards. `2.0` and `abc` are refused by the argument parser (`invalid int value`), the rest by `RequestError` ("sim_shots must be an even whole number from 2 to 600, got 21"; "rebuild must be one of ['first_last', 'all'], got 'ALL'") | PASS |
| Boundary values accepted | 2 and 600 shots accepted | both exit 0 with `--stop-after 0`, recorded in report and ledger | PASS |
| Request hash independent of the options (4 option sets: default, `all`+60, 2, 600) | same hash | all four `1f062d8c489cba57fe629f7ddc36339676368fea72bb917aebd476d0b56b03e1`; the `request` block of the report has no `checks` key; default recorded as `{"rebuild": "first_last", "sim_shots": 20}` in report and ledger | PASS |
| N-T1 (audit of report 022): key of the coverage cache after editing a source of the table, scratch copy `nt1/root`, clones read-only | changes for `jobs.py` and `compare.py` | `_GENERATOR_SOURCES = (coverage.py, compare.py, stages/encoding.py, stages/jobs.py)`; appending a line to each of these four changes the key (4 of 4), restoring each restores the key `e603c893...`; `ladder.py` and `registry.py` (not imported by the table builder) leave it unchanged | PASS (see note N-G3) |
| N-T4: 2x5 request to stage 5: encoding wording | "not stated", not "different" | `encodings.kind = "unstated"`; answer: "encoding recommended at stage 1: spinnet; of the circuits fetched at stage 3: not stated in the family header; of the gates counted at stage 5: not stated in the family header. The encoding is not stated for the circuits fetched at stage 3 and for the gates counted at stage 5, so it is not known whether ..."; no "are in not stated"; `same = false` | PASS |
| N-T4 control: 2x2 request (both stated, differ from the recommendation) | still "differ" | `kind = "differ"`, the recommendation sentence unchanged | PASS |
| G2 cross-check, scratch project whose script text names `G2 = 4.0` on its first assignment but runs with `G2 = 3.0` (second line), `local_term_check(Lx=3)` real run | not PASS: FAILED with a coupling reason | `status = FAILED`, `n_pass = 0`, reason "the coupling the script ran with (g2 = 3.0 in local_term_check.json) is not the G2 = 4.0 the ledger record names from the script text"; ledger record status `FAILED`, `script_constants {"G2": 4.0}`, `parameters {"Lx": 3}`, run folder kept | PASS |
| G2 control: unedited script, `Lx = 3` | PASS 9 of 9 | `status = PASS`, `n_pass = 9`, record `PASS`, `parameters {"Lx": 3}` (unchanged), `script_constants {"G2": 4.0}` | PASS |
| `DEFAULT_SHOTS` left anywhere | none | none in code or tests (the unit test asserts it is gone); the plan text mentions it only to say it is removed | PASS |

## 7. Hygiene and kernel (step G)

| Check | Expected | Got | PASS/FAIL |
|---|---|---|---|
| Login name (case-insensitive) in any tracked or to-be-committed file (208 files from `git ls-files` plus untracked-not-ignored, excluding `scratch/`, `private/`) | 0 | 0 hits | PASS |
| `/home/<name>` path in the same files | 0 | 0 hits (the literal text `/home/` occurs only inside reports and one test that talk about the check: `tests/unit/test_encoding.py:144`, `PROVENANCE.md`, reports 012, 014, 020, 022) | PASS |
| `git check-ignore -v private/` | ignored | `.gitignore:14:private/ private/` | PASS |
| Tracked paths starting with `private/` | 0 | 0 (`git ls-files`), 0 untracked-not-ignored | PASS |
| Package token from `private/` in tracked files | not testable without reading `private/` | not checked, by instruction; the two checks above are the substitute | n/a |
| Kernel OOM kills (`journalctl -k`, kernel messages `oom-kill:`), before / after all my runs | 0 before; only the deliberate ones after | before 0, after **3**, all in labelled scopes: `su2qc-agentic-3cc73da920c1.scope` and `su2qc-agentic-ed352d670d56.scope` at 17:30:49 (the two m1 memory-kill tests in `test_m1_limits`, 26 tests run 17:30:39 to 17:30:55; victims `python3`, anon-rss 104 MiB and 153 MiB), and `su2qc-agentic-89d614698548.scope` at 17:33:19 (the unit OOM test). No other kill, no kill in any E or F run | PASS |
| Write to the real ledger | none | md5 `94330d3abb96eefc0cab9f87f07f566d` unchanged (4 checks) | PASS |
| `results/`, `notes/`, `work/`, `projects/`, `engine/`, `tests/` changed by me | none | `git status` shows only the 14 modified files of the builder; no new untracked file outside `scratch/` | PASS |

## 8. Problems, notes, disclosures

- **N-G1 (risk, no failure).** Whole-pipeline test margin 23 to 43 MiB of 1024 MiB (section 5). Cause: Aer child 861-880 MiB + test process 117-120 MiB at stage 10, independent of cache state and shot count. Concerns `tests/acceptance/m3/test_m3_pipeline.py` (locked) and `engine/stages/simulate.py` (child `projects/su2qc-skqd/scripts/aer_split.py`). For the planner / coordinator.
- **N-G2.** `results/coverage/` is stale against HEAD (section 4); regenerate with the coordinator's step and commit.
- **N-G3 (low).** The cache key covers `jobs.py` and `compare.py` now, but not the modules that `jobs.py` itself imports (`survey`, `registry`, `limits`, `replay`; lazy `pipeline`). `jobs.verification_verdict` does not call them, so this is not a stale-cache path today; a future change of that function that does would silently skip the key. My own suggestion, not a requirement.
- **N-G4.** `conductor.py` has no `ledger verify` subcommand; I used `Ledger.verify()` (plain and anchored) and `conductor.py evidence --anchor-seq 12 --anchor-hash ...`, which verifies the chain from genesis.
- **N-G5 (cosmetic).** In `conductor.py run` the argument-parser errors (`--sim-shots abc`, `2.0`) print the usage text and exit 2, the validation errors print `error: RequestError: ...`; both exit 2 with empty standard output. Fine.
- **Disclosure (my slip).** My first G2 script run put a run folder `runs_g2/` at the project root (the "unedited script" control used the real project root and I derived its runs folder from it). It was untracked and held only a scratch run; I moved it to `scratch/tester/gate/g2/genuine/runs_g2_moved` the same minute and checked `git status` (no untracked file outside `scratch/`). The ledger used was a scratch ledger. No other write outside `scratch/tester/` and this report. The `evidence` and `coverage` outputs went to `scratch/tester/gate/`.
- Not done by instruction: `--rebuild all --sim-shots 200`, E1, L4, H0_2x2 assemble, the full-size run, GPU.
- Not checked (no way to without `private/`): any package token from `private/` in tracked files.

## 9. Commands

```
~/.claude/bin/acceptance-check
python3 -I -B scratch/tester/gate/run_a.py            # step A; per file: nice -n 10 taskset -c 7-9 python3 -I -B conductor.py test2m --start-dir tests/acceptance/<m1|m2|m3> --cores 3 --busy-retries 3 <ids>
python3 -I -B scratch/tester/gate/summ.py             # summary of out/*.json
python3 -I -B scratch/tester/gate/unit_run.py unit_all python3 -I -B scratch/builder/run_filtered.py tests/unit 'test_*.py'
python3 -I -B scratch/tester/gate/unit_run.py unit_oom python3 -I -B -c "<unittest test_limits.TestRunner.test_kernel_oom_kill_of_one_process_ends_the_whole_job>"
python3 -I -B conductor.py evidence --anchor-seq 12 --anchor-hash d0d3e1da7ae89544ab5b0caa915df6ff3c843cc6fdb192589c0f7a4265aad1ce --anchor-source "STATUS.md M2 gate" --out scratch/tester/gate/evidence
python3 -I -B conductor.py coverage --out scratch/tester/gate/cov      # twice (cov, cov2); python3 -I -B scratch/tester/gate/covdiff.py covdiff2.py covdiff3.py
python3 -I -B scratch/tester/gate/sample_run.py <tag> tests/acceptance/m3 <test id>      # E_whole_1..3, E_cmdline, E_fix_cmdline, E_sim_stage10, E_sim_halves; analyze_e*.py
python3 -I -B scratch/tester/gate/sample_cmd.py F_ibm_cold python3 -I -B conductor.py run scratch/tester/m3s/req_ibm.json --runs-dir scratch/tester/gate/f_ibm/runs --ledger scratch/tester/gate/f_ibm/ledger.jsonl --harness tester --model sonnet --sim-shots 6
python3 -I -B scratch/tester/gate/f_checks.py ; f_report.py ; f_select.py ; nt1/nt1.py ; g2/g2.py
python3 -I -B conductor.py run scratch/tester/m3s/req_2x5.json --runs-dir scratch/tester/gate/nt4/runs --ledger scratch/tester/gate/nt4/ledger.jsonl --stop-after 5 --harness tester --model sonnet
journalctl -k --no-pager | grep "oom-kill:"     # before: scratch/tester/gate/kern_before.txt, after: kern_end.txt
```
Seeds: Aer seed 11 (the stored `seed_base`) in all simulator runs, shots 6 (F run) and the defaults/200 inside the locked tests; there is no other random number. Parameters of the F runs: request `{"lattice":"ladder","Lx":2,"jmax":0.5,"g2":4,"vendor":"ibm"}`, request hash `1f062d8c...b03e1`.
