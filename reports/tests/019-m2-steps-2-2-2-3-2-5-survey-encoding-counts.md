# Tester report 019 — milestone 2, steps 2.2 (survey and job plan), 2.3 (encoding recommendation), 2.5 (best-known counts), and the runner's fork-memory finding

- Date: 2026-12-11
- Git commit: `138d226` (HEAD at the end; the code under test is the uncommitted working tree, other builders were editing it)
- Prompt in force: `prompts/002-m2-plan.md` (§3.2, §3.3, §3.4, §4 `survey`, `encoding`, `counts`, §5 rows 2.2, 2.3, 2.5); `docs/METHODS.md` §3, §9, §10, §11
- Mode: step
- Related: `reports/tests/018-m2-step-2-1-request-pipeline-r1-r2a-dirty.md`, `reports/audits/001-m1-milestone-audit.md` (N5)
- Raw numbers: `results/tests/019-m2-steps-2-2-2-3-2-5.json`; probes in `scratch/tester/r2/` (ignored by git)
- Machine: i7-12700KF, cores 7–9 only (`nice -n 10 taskset -c 7-9`), load average 11–12, `MemAvailable` about 15 GiB, no GPU. My peak resident memory: 782 MiB (the wrapper's figure for the coverage-building tests), under my 1 GiB limit. No login name or home path is written here.
- Kernel log lines "Killed process": 131 at the start of this task, 131 at the end (no new kill during this task). Real ledger md5 unchanged. `work/` untouched.

## Verdict: 2.2 PASS, 2.3 PASS, 2.5 PASS (with notes; none blocks)

| Step | Done-check | Result |
|---|---|---|
| 2.2 | `test_m2_survey.*` (11) + `TestRun.test_static_charges_stop_where_the_table_says` | 12 / 12 PASS |
| 2.3 | `test_m2_encoding.*` (9) + `TestRun.test_stop_after_in_the_request_and_as_an_argument` | 10 / 10 PASS |
| 2.5 | `test_m2_counts.*` (10) + `TestRun.test_the_coverage_table_decides_how_far_a_request_goes` | 11 / 11 PASS |
| Regression | m1 coverage (15) through the wrapper | 15 / 15 PASS (65.9 s CPU) |
| Regression | `tests/guard` 11, `acceptance-check` | OK, PASS |
| Regression | unit folder (426 tests) | 421 PASS, 5 not: 4 belong to step 2.8 work in progress elsewhere, 1 timing test that passed on a re-run (below) |

Counts: passed 33 (done-checks) + 15 (m1 coverage) + 421 (unit) + 11 (guard) = 480; failed 0 for my three steps; "in progress elsewhere" 4; flaky-then-pass 1; new failures versus report 018: none attributable to these steps.

## Commands run (project root, `nice -n 10 taskset -c 7-9`)

```
conductor.py test2m --start-dir tests/acceptance/m2 --cores 1 <33 ids>     # 11 survey, 9 encoding, 10 counts, 3 test_m2_request
conductor.py test2m --cores 1 <15 ids of test_m1_coverage>
python3 scratch/builder/run_filtered.py tests/unit 'test_*.py'
python3 -m unittest <re-run of the five unit failures>
python3 -I -B -m unittest discover -s tests/guard ; ~/.claude/bin/acceptance-check
scratch/tester/r2/{survey_probe,survey_probe2,enc_show,enc_indep,enc_made,cov_cells,plaq_lookup,counts_indep,fork_probe,rss_probe}.py   # my own probes
```

A first try of the m1 coverage tests with `--cores 3` was refused after 120 s ("MACHINE BUSY: fewer than 3 core(s) of the machine share are idle", the wrapper's own refusal, exit 2, nothing ran); I repeated it with `--cores 1`, which these single-threaded tests need.

## Step 2.2 — survey and job plan (`engine/stages/survey.py`, `load_project_registries`)

Independent probes against my own implementation (first-fit decreasing with the plan's tie-break; exhaustive bin packing for the optimum):

| Check | Expected | Got | Result |
|---|---|---|---|
| `plan_jobs`, 3000 random synthetic jobs sets (0–9 jobs, 1–4 cores, cap 0.5–4 GiB) | no wave above the cap or the cores, every job once, reported sums right | 0 violations | PASS |
| same waves as my own FFD (sorted by memory descending, more cores, name) | identical | 0 differences | PASS |
| result independent of the order the jobs are given | identical | 0 differences | PASS |
| number of waves, memory the only binding resource (jobs above a fifth of the cap, optimum by exhaustive search) | $\mathrm{OPT}\le n\le\frac{11}{9}\mathrm{OPT}+\frac69$ | 0 failures | PASS |
| refusals: job above the cap, repeated name, too many cores, `n_cores` 0 or 5, float or bool or missing field | `LimitError` | all 8 refused | PASS |
| `stage0`, 2000 random synthetic shares (own `resources.json`, own fake `meminfo`, own busy fractions, running bytes) against my own statement of the rule | status equal | 0 mismatches (1427 `WAIT`, 573 `DONE`); a plan never exceeds `cap − running` or the idle cores; every `WAIT` has `plan` null and a text starting `MACHINE BUSY` | PASS |
| job larger than the cap, job needing more cores than the share has, unreadable and broken share file | `LimitError` (never waits) | refused in all four | PASS |
| exactly the cap | placed | `DONE` | PASS |
| running jobs leave too little (2 GiB running, 2 GiB job, cap 3) | `WAIT` | `WAIT: … leave only 1.00 GiB of the cap` | PASS |
| admission floor (3 GiB job with 6.2 GiB available, floor 4 GiB) | `WAIT` | `WAIT: the largest wave … would take available memory … below the floor` | PASS |
| idle threshold: busy fraction 0.25 / 0.2499 / 0.9 | idle only below 0.25 | idle cores `[8]` | PASS |
| no jobs on a fully busy machine | `DONE` | `DONE`, "no job to place: nothing to wait for", `survey.state` `BUSY`, empty plan | PASS |

Judgements.
- Waiting versus refusing is drawn correctly: anything that time can cure (no idle core, free memory under the floor, running jobs holding the cap, the largest wave breaking the floor) is `WAIT`; anything that cannot (a job above the whole cap or above the share's cores, an unreadable share file) raises `LimitError`.
- "No jobs, busy machine → `DONE`" is right for the pipeline: nothing needs to run, so there is nothing to wait for; the survey still records `state: BUSY`, so the report shows the machine was busy.
- The handler (`handler`) measures the cores for 0.5 s and then sleeps 2 s between surveys until `wait_seconds` is used up; with the CLI default of 600 s a request that needs a job (`stop_after` ≥ 6) on a busy share waits up to 10 minutes and then ends with stage 0 `WAIT` and exit code 3. Judged acceptable.
- The real share was busy while I tested (`stage0` on it gave `WAIT`, no core idle), which is consistent with load average 11–12.

## Step 2.3 — encoding recommendation, coverage capability, plaquette fields

Recomputed by me from `five_encodings_skqd_v1/results/counts/*.json` (median over the three recorded seeds, from `cz.per_seed`, not from the file's own `median` key) and from the two gate tables:

| Case | Mine | Code | Result |
|---|---|---|---|
| 2x2: best CZ per encoding (qubits) | spinnet 137 (15), lsh 185 (19), twelve 431 (24) | same | PASS |
| 2x3 | spinnet 495 (20), lsh 601 (31), twelve 786 (37) | same | PASS |
| 2x4 | spinnet 857 (25), lsh 1021 (43), twelve 1141 (50) | same | PASS |
| 2x5, 2x6, 2x7 (no table) | all three measured sizes have winner spinnet → `extrapolated` spinnet | `spinnet`, `basis: extrapolated` | PASS |
| plaquette $j_{\max}=1/2$, Kogut–Susskind rows, CX of the compressed circuit | spinnet 31 (17), lsh 68 (24), twelve 111 (31) | same; ranking `[spinnet, lsh, twelve]` | PASS |
| plaquette $j_{\max}=1$ | spinnet_j1 812 (50), lsh_j1 978 (42), kslink_j1 1548 (46) | same | PASS |
| rishon and fuzzy | listed as `other_models` only | `other_models` = `[rishon, fuzzy]`; never in `ranking` | PASS |

Made-up clones (scratch copies of the count files and gate tables, my own edits):

| Edit | Expected | Got | Result |
|---|---|---|---|
| lsh made cheapest at 2x4 only (CZ = 1) | 2x4 → lsh; sizes disagree → 2x5 and 2x9 get no recommendation | 2x4 `lsh`; 2x5, 2x9 `None`, basis `none` | PASS |
| rishon and fuzzy set to CX = 1, 1 qubit | Kogut–Susskind winner unchanged | `spinnet` unchanged, rishon/fuzzy only in `other_models` | PASS |
| tie on CX between twelve, lsh and spinnet; qubits 20, 20, 30 | tie → fewer qubits → name | `lsh` first, then `twelve`, then `spinnet` | PASS |
| request theory `fuzzy` or `quantum-link` | nothing recommended | `None`, basis `none`, "no stored rows of the theory …" | PASS |
| per-seed CZ of spinnet 2x3 changed to 5000, the file's `median` key left | (see note N1) | still 495: the code reads the stored `median` field | note N1 |

Coverage lookup of a plaquette: every encoding carries `block`, `same_theory` (true for the three Kogut–Susskind rows, false for rishon and fuzzy), `comparable_with` (the three KS rows list each other; rishon, fuzzy `[]`; the $j_{\max}=1$ file has none, so `None`); `ignored_fields` is `[]` without a coupling and `["g2"]` with one; requests for another theory are "not covered yet" with a `theory` text. All as in plan §4.

Changed coverage cells (current table against the committed `results/coverage/coverage.json`):

| Case | Furthest before → now | Changed stage | Reading |
|---|---|---|---|
| ladder-2x5, ladder-2x6 | 0 → 7 | stage 1 `missing` → `runnable`, basis `extrapolated` | as announced (owner decision A) |
| ladder-2x2, 2x3, 2x4 | 12, 13, 10 unchanged | stage 6 `runnable` → `stored` | this is step 2.6 (stored circuit verifications), done by another builder; not judged here |
| generic $L_x\ge7$ at another coupling (2x7, $g^2=2$) | 2 | stage 1 `runnable` extrapolated, stage 3 stops it | as announced; the construction text of step 2.7 is already in the table (2x7 at the stored coupling shows furthest 5, also another builder's step) |
| plaquettes, 2x3 static | unchanged | none | |

Judgement. The extrapolation rule is exactly "every measured size has the same winner"; the generator computes it as a table-wide capability (`encoding-extrapolation`), and the stage handler recomputes it per request, and both agree in the made-up test. Spinnet wins by a factor of 1.3–2.0 at every measured size, so the "sizes disagree" branch is exercised only by made-up tables.

## Step 2.5 — best-known counts

All 66 rows of `best_known` recounted by me from the files (my own code: gzip + gate-list count for families, median of `per_seed` for encoding steps, pointer lookup for plaquette rows), SHA-256 of each file recomputed:

| Kind | Rows | Agree with my recount | Result |
|---|---|---|---|
| `family` | 20 | 20 (every family file, recounted two-qubit gates, min and max, class and name) | PASS |
| `encoding-step` | 30 | 30 (median over seeds, qubits = wires, name `encoding/variant/step`) | PASS |
| `plaquette-headline` | 8 | 8 | PASS |
| `plaquette-general` | 8 | 8 | PASS |

Best known per case, mine against the code (rule: smallest maximal count; ties qubits, kind, name; Kogut–Susskind or model-less rows only): 2x2 `encoding-step spinnet/m7/step` 137; 2x3 `family …2x3_classB` 465; 2x4 `family …2x4_classB_v2` 763; 2x5 `family 2x5_classB_operator` 926; 2x6 `family 2x6_classB_operator` 1197; plaquette 1/2 `spinnet` 31; plaquette 1 `spinnet_j1` 812. All seven agree. `best_other_models` holds rishon and fuzzy of the $j_{\max}=1/2$ plaquette apart. The table contains no per-term sums (no `per_term`, `sum_over_terms`, `hop0`, `plaq0` anywhere in the serialised table).

Judgement on the hard-coded globs (`FAMILY_GLOBS`, `FAMILY_REPO` in `counts.py`). They duplicate what the coverage rules already hold as data (stage 3 rule `frozen-families-study-folders` / `frozen-families-ladder-study`), so there are two lists that must be kept equal by hand, and they already differ: the code takes every `*.json.gz` of `ladder_2x5_2x6_v1/families/` (so the four `_operator` files are rows), the coverage rule takes only `*_class[AB].json.gz`. That is consistent with the plan (20 family rows, "all 20 family files"), but a new family folder (for example a 2x7 study) would be visible to the coverage table and invisible to the count table, with no test noticing. Not a failure of any locked test; recommend reading the globs from the coverage rules (data, one place) or adding a unit test that the two lists find the same files. Also noted: the best known of 2x5 and 2x6 is a 2-circuit class B operator file; the table keeps `kind`, `class` and a note, as plan §10 expects, and `for_request` compares like with like.

## Runner and fork memory (`engine/limits.py`, `tests/unit/test_limits.py`)

Reproduced with `scratch/tester/r2/fork_probe.py`: a parent process that holds a given resident size launches a job of about 10 MiB (`python -c "time.sleep(0.5)"`) through `run_limited`.

| Parent resident | Job limit 128 MiB | 512 MiB | 1024 MiB |
|---|---|---|---|
| 25 MiB | OK, reported peak 19 MiB | OK | OK |
| 165 MiB | **KILLED_MEMORY**, reported peak 159 MiB | OK | OK |
| 315 MiB | **KILLED_MEMORY**, reported peak 309 MiB | OK | OK |

Reading: the peak reported for the child is the size of the parent at the moment of `fork`. The child is a copy of its large parent until it executes the new program, and `_supervise` (the polled resident sum) and `_final_report` (`ru_maxrss`, which the kernel carries over an exec) both see that copy. A job is therefore wrongly declared over its limit whenever the launching process is resident above the job's limit. No kernel OOM message is produced (log count unchanged); it is the runner's own verdict.

Could a real job launched from a large process be falsely killed? Yes, in principle, in the direction "false KILLED_MEMORY" (never a false pass). Today it does not happen: every registered task has a limit of at least 1 GiB, and the process that will launch them (`conductor.py run`) is resident at about 96–129 MiB after building the coverage table and the count table, although the coverage build itself peaks at 772 MiB (`ru_maxrss`; memory returned afterwards). The margin is about 8×. It would trigger for a launcher above 1 GiB resident, for a task registered with a small limit, or for tests that start small-limit jobs from a big test process (as the builder saw in the full unit run: 88 MB against 64 MiB). For the planner or builder: measure the job from its own cgroup (`memory.peak` of the scope) or discount what the child inherits at fork, rather than the child's resident size; nested runners (job started from another job) are the same effect.

The change 64 → 512 MiB in `test_limits.TestRunningJobs`: the test checks that exactly one running-job record exists while the child runs, that it is removed afterwards and that `running_job_bytes()` returns to 0; the child only lists a folder. The memory limit is not what it checks, so the larger limit does not hide anything; I do not judge it as weakening. (Every test that checks the memory verdict itself — `test_memory_limit_kills`, the one-line unit checks of `_final_report` — is unchanged.)

The five kernel kills of report 018 (11:14–11:17): they do not match this test. Kernel messages appear only when the kernel kills; the 64 MiB test never allocates, and its failure mode (above) leaves no kernel message. The kills were `python3` processes of about 105 MB resident killed inside `su2qc-agentic-<id>.scope` cgroups, which matches the deliberate allocation tests of `test_limits` (jobs that allocate 70–300 MiB under limits of 100–200 MiB) when another builder ran the unit folder. I did not run those tests, and the log count did not change during this task.

## Regression and the five unit-test failures

| Test | Result | Attribution |
|---|---|---|
| `test_limits.TestRunner.test_child_that_left_the_session_is_still_killed_through_its_parent` | `'OK' != 'KILLED_CPU'` once in the full run (load 12), PASS in the re-run | timing-sensitive under load; unrelated to these steps; noted for the owner list of load-sensitive tests (same family as the flaky gate test of benchmark 001) |
| `test_project_registry.TestShippedRegistry.test_inputs_and_references_exist_in_the_clone`, `.test_tasks_present_and_stable_hashes`; `test_registry_seeds.TestRegistrySeeds.test_every_traced_seed_source_is_recorded`, `.test_every_task_records_the_seeds_of_rules_a_and_b` | fail on both runs: the new task `skqd.check.local_terms` (step 2.8, `m2_gates.json`, `projects/su2qc-skqd/scripts/`) is registered but the older unit tests do not know it; its script path is looked up in the clone | **in progress elsewhere** (step 2.8 builder must extend the expected task list and the seed trace); not a failure of 2.2, 2.3 or 2.5 |

The unit tests of the three steps themselves (`test_survey` 21, `test_encoding` 13, `test_counts` 7, `test_coverage` 37) all pass.

## Notes for the coordinator (none blocks)

| # | Note | Severity |
|---|---|---|
| N1 | The recommendation and the `encoding-step` rows read the stored `cz.median` field; they do not recompute the median from `cz.per_seed`. In all 27 stored files the two agree (my recount, above), so the answer is right today; a stale or edited `median` would pass unseen. The plan says "median over the recorded compiler seeds" for the ladder metric; the plan asks for recomputation explicitly only for families. | low |
| N2 | Hard-coded family globs in `counts.py`, two lists to keep equal (above). | low |
| N3 | Runner counts a child's inherited parent memory (above); safe today by a factor 8, a trap later. | medium (design), none today |
| N4 | `plaquette` at $j_{\max}=1$: rishon and fuzzy are "not applicable" in the gate table and therefore absent from `other_models`; the lookup also lists only three encodings there. Correct, but a reader will not see why the two theories are missing at $j_{\max}=1$. | trivial |
| N5 | Stage 1 lists all variants (`compressed`, `general`, `m7`) as candidates, the `m7` variant wins at every size (for example spinnet 137 at 2x2, against 317 for compressed lsh); the report names the variant, so this is visible. | info |

## Summary

PASS for 2.2 (12 / 12, plan never exceeds cap or cores in 3000 + 2000 synthetic trials, waves within the Dósa bound, waiting and refusing split correctly), 2.3 (10 / 10, recommendation recomputed from the count files and both gate tables, rishon and fuzzy never ranked, extrapolation only with agreeing sizes, coverage cells 2x5 and 2x6 furthest 0 → 7 and generic $L_x\ge7$ furthest 2 as announced) and 2.5 (11 / 11, all 66 rows recounted, seven best-known rows agree, no per-term sums). m1 coverage 15 / 15. The fork-memory effect is real and reproduced; harmless with today's limits, and the 64 → 512 MiB edit does not weaken its test. Four unit failures belong to step 2.8 in progress.
