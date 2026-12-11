# Tester report 020 — milestone 2, steps 2.4 (families), 2.6 (stages 6–7, job files, stage-6 coverage), 2.7 (ladder for any $L_x$), 2.8 (local term check), and the follow-ups of report 019

- Date: 2026-12-11
- Git commit: `3c35a39` (HEAD; the code under test is the uncommitted working tree)
- Prompt in force: `prompts/002-m2-plan.md` (§3.4–§3.6, §4, §5 rows 2.4, 2.6–2.8, §6, §8 decision A); `docs/METHODS.md` §9, §11, §12, §13; `reports/research/003-m2-ladder-rule-and-local-check-prototype.md`; `reports/audits/001-m1-milestone-audit.md` N4, N7, N8
- Mode: step
- Related: `reports/tests/018`, `reports/tests/019`
- Raw numbers: `results/tests/020-m2-steps-2-4-2-6-2-7-2-8-followups.json`; probe scripts and outputs in `scratch/tester/r3/` (ignored by git)
- Machine: i7-12700KF, cores 7–9 only (`nice -n 10 taskset -c 7-9`), load average 8–11, `MemAvailable` 16–17 GiB, no GPU. Largest resident memory the wrapper measured: 849 MiB (under my 3 GiB limit). No test or probe of mine ran more than one heavy process at a time.
- Kernel log lines "Killed process": 131 before, 131 after (no kill during this task). Real ledger `ledger/runs.jsonl` md5 `f62bc0e3dd220b3a7eeb1f3c0fa5226f` before and after (12 lines, head still seq 11 `8310391e…`); E1 appears in no ledger. `work/` untouched (the locked tests also assert the clone status is unchanged). No memory-kill test was run.

## Verdict: PASS for 2.4, 2.6, 2.7, 2.8 and both follow-ups, with 6 notes (none blocks)

| Step | Done-check | Result | CPU / wall (sum, one core) |
|---|---|---|---|
| 2.4 | `test_m2_families.*` (14) | 14 / 14 PASS | 80.0 s / 81.7 s |
| 2.4 | `test_m2_request.TestRun.test_round_trip_on_2x2`, `TestCommandLine.test_one_command_runs_a_request` | 2 / 2 PASS | 12.4 s / 13.7 s |
| 2.6 | `test_m2_stage67.*` (4) (the pipeline test now passes: it failed before only at `verification_evidence`) | 4 / 4 PASS | 39.4 s / 42.7 s |
| 2.6 coverage part | `test_m2_ladder…test_stage_6_of_the_small_ladders_rests_on_stored_circuit_verifications` | PASS (12.6 s CPU) | included in the next row |
| 2.7 | the other 16 `test_m2_ladder.*` | 16 / 16 PASS | 17 tests together: 48.9 s / 50.7 s |
| 2.8 | `test_m2_localcheck.*` (7), `test_m2_registry…test_local_term_check_task_is_registered`, `TestCommandRule.test_registered_tasks_still_load` | 9 / 9 PASS | 39.6 s / 42.3 s |
| whole m2 suite | all 118 once through the wrapper | **118 / 118 PASS**, 0 BUSY, 0 reruns | 231.4 s CPU / 261.5 s wall (largest single test 27.1 s CPU, limit 120 s) |
| m1 regression | `test_m1_coverage` (15), registry, replay, compare, ledger, guards (119 tests together) | 119 / 119 PASS; one BUSY rerun (below) | 101.3 s / 115.4 s |
| unit folder | `scratch/builder/run_filtered.py tests/unit 'test_*.py'` (skips the three memory-kill tests) | 446 / 446 OK | 54.8 s |
| guard | `tests/guard` | 11 / 11 OK | 2.8 s |
| acceptance-check | | PASS: `tests/acceptance matches acceptance-v2` | |

Counts: passed 46 (done-checks) + 118 (whole m2, includes the 46) + 119 (m1) + 446 (unit) + 11 (guard); failed 0; pending 0; new failures against report 019: none.

The one BUSY rerun (not a failure, kept as the plan asks): `test_m1_replay.TestReplayEqual.test_unexpected_exit_code_is_failed_not_equal`, attempt 1 ended with the test's own marker "MACHINE BUSY, NOT A CODE DEFECT … 0 of the 2 idle core(s) needed are free in the machine share" (`busy_output_tail` in the wrapper's JSON); attempt 2 PASS (8.2 s CPU).

Plan cost estimates against measurement: 2.6 plan 40 s, got 39.4 s; 2.8 plan about 45 s, got 39.6 s; 2.4 plan 60 s, got 80 s (load 8–11; the stage-3 fetch test takes 20.8–28.6 s); 2.7 plan "< 15 s", got 48.9 s (every test that builds the coverage table costs 2.5 s, the stage-6 test 12.6 s). No test comes near the 2-minute limit. Not a defect; the plan's estimate for 2.7 was low.

## Independent checks

### 2.4 Families (`scratch/tester/r3/family_probe.py`)

| Check | Expected | Got | Result |
|---|---|---|---|
| my own recount of all 20 family files (SHA-256 of the gate list, two-qubit count) | all circuits agree with their metadata | 20 / 20 files, all circuits | PASS |
| selection rule (METHODS §11): lattice and class match, no `kmin`, not `*_operator`, fewest two-qubit gates of the largest circuit, then name — my own code against `fetch`, lattices 2x2..2x6, classes A and B | same family | 10 / 10 agree; 2x4 class A: v2 (1492) over v1 (1740), class B: v2 (763) over v1 (800) | PASS |
| `fetch` returns the file hash of the copy, `verified` true | equal to SHA-256 of the copied file | equal in all 10 | PASS |
| tamper (scratch clone, one gate parameter of circuit 0 changed by $10^{-9}$) | `verify_family` fails and names the circuit | `ok False`, bad `['B0_ref06_k1']` | PASS |
| `fetch` from that scratch clone | `FamilyError`, nothing left | `FamilyError: family … fails verification: circuits ['B0_ref06_k1']`; run folder not created; into an existing folder with a file `keep.txt`: only `keep.txt` remains | PASS |
| count in the metadata raised by 1 (gates untouched) | found | `bad ['B0_ref06_k2']` | PASS |
| only candidate files opened (gzip spy during `fetch` of 2x4, class A) | the two 2x4 class A files, then the copy | opened: `…2x4_classA_v1`, `…2x4_classA_v2`, then the run-folder copy twice (verification and reading the circuit list); no other family file | PASS |

Judgements.
- "Only candidate files opened": true, with one caveat. A file is a candidate if its **file name** contains `2x<L>_class<A|B>`; the header (lattice, class) is checked only after opening. A family file with an unusual name would never be offered, even if its header fits. Today all 20 names follow the pattern; the coverage rules' globs are the same patterns. Acceptable.
- No repeated-key check on family files: acceptable. A duplicated key in a gzipped family file is accepted silently (last one wins; probe: `{"circuits":[], "circuits":[…]}` was loaded). The repeated-key rule protects human-written inputs (requests, registry, rules). A family file is machine-written, and `list_families` records its whole-file SHA-256 (tested against the family note's hashes); the content hash that matters is of the parsed gate list with the same parser that later stages use, so a duplicate key cannot make a verified circuit differ from the circuit that is used. Note N6 below is the real gap of this kind.

### 2.6 Job files and stages 6–7 (`job_probe.py`, `pipe/go2.py`)

| Check | Expected | Got | Result |
|---|---|---|---|
| E1 job file `#SBATCH` lines | job name, 1 node, cpus, mem, time from the task's limits; nothing else | `--job-name=skqd.gate.E1`, `--nodes=1`, `--cpus-per-task=1`, `--mem=3072M`, `--time=00:15:00`; limits of the task: 900 s CPU, 3 GiB, 1 core → $\lceil 900/60\rceil=15$ min, $3\cdot 1024=3072$ MiB | PASS |
| account, queue, partition, qos, mail, constraint line | none | none (regex over all `#SBATCH` lines: no hit) | PASS |
| text `PREPARED, NOT SUBMITTED`, `long-run approval`, task SHA-256 | present; SHA equals `registry.task_sha256` | `be38584b…f23d`, equal | PASS |
| deterministic; no home path, login name, date | two calls equal; none | equal; none | PASS |
| file mode; scheduler call | not executable; none anywhere | `0o644`; grep of `engine/`, `conductor.py`, `projects/` for `sbatch|srun|salloc|qsub|squeue|scancel` finds only the `#SBATCH` text lines and the extension `.sbatch`; the only `subprocess` uses are `git`, `ssh-keygen`/signing and the limits runner | PASS |
| interpreter | `"$SU2QC_PYTHON"`, no `{python}` left | yes | PASS |
| bad tasks (name with `/`, no cost, command not starting with `{python}`) | refused | `ValueError` ×3 | PASS |
| a 2x2 request to stage 7 through `conductor.py run` (scratch ledger and runs folder) | L2, E2, CS, E3 replayed EQUAL, E1 only as a file, never in the ledger | stage 6: `L2 EQUAL`, 5 evidence entries, jobs `[E1: submitted False, 00:15:00, 3072M]`; stage 7: `E2, CS, E3 EQUAL`; ledger tasks: L2, E2, CS, E3, `pipeline.run` (all with `request_sha256` `7c95ccc1…`); E1 in ledger: no; furthest stage 7, stopped because stage 8 is not built; exit 0 | PASS |

Judgement "empty stage → `FAILED`" (`jobs._run_tasks`: a stage the coverage table allows but for which `stage_tasks.json` lists no task). It is the safe choice (a stage that checked nothing is never reported `DONE`), but it is wrong in tone and it hides the gap. Probed: a request for 2x3 (`g2` 4, `m` 0.75, `stop_after` 6) gives stage 6 `FAILED: no registered task is listed for ladder-2x3 at stage 6`, exit code 3, `furthest_stage_done` 5, and **`missing: []`**, although the coverage table says stage 6 of 2x3 is `stored` (5 verification files) — the same for 2x4, 2x5 and 2x6. The plan scoped stages 6–7 to 2x2, so this is expected, but "FAILED" (exit 3) reads as a defect and `missing` is empty. See note N3.

### 2.7 Ladder for any $L_x$ (`termmap_indep.py`, `n4_probe.py`, pipeline probes)

I wrote the rule again from the METHODS §12 table (not importing `engine.ladder` for the rule) and compared.

| Check | Expected | Got | Result |
|---|---|---|---|
| my rule against `ladder.term_map` for $L_x=3,4,5,6,7,8,9,12$ | equal; all signs $+1$; names equal `geometry` | equal in all 8; 9, 13, 17, 21, 25, 29, 33, 45 terms | PASS |
| my rule against the stored maps `term_identity_2x5.json`, `_2x6.json` (`terms[*].source`) | 0 differences | 17 / 17 and 21 / 21 terms, 0 differences | PASS |
| totals (my rule with the per-term costs read from `report004_tables.json`) | 896, 1530, 2164, 2798 | 896, 1530, 2164, 2798; stored `predicted_classA_two_qubit_sum` at 2x5, 2x6: 2164, 2798; also 3432, 4066 at 7, 8 | PASS |
| increment per column | $n(\mathtt{hop3})+n(\mathtt{hop4})+n(\mathtt{hop5})+n(\mathtt{plaq1})$ | 634 for every step 3→4 … 7→8 | PASS |
| $L_x=2$ | refused | `ValueError` (`term_map`, `class_a_counts`, `local_term_check`) | PASS |
| 2x7 at the stored coupling (`g2` 4, `m` 0.75), `conductor.py run`, scratch ledger | stage 3 and 5 runnable "constructed, not verified by a full check", stage 6 needs-owner, furthest 5 | stage 1 extrapolated spinnet; stage 3 "constructed by the rule term-map-v1, not verified by a full check; local term check passed for all 25 terms"; stage 5 constructed counts; stage 6 STOPPED (owner approval); furthest 5; `missing` holds 6, 7, 8, 10–13; exit 0 | PASS |
| 2x9 | rule only | stage 3 "no local check at this length (the geometry code stops at 62 qubits)", furthest 5 | PASS |
| 2x7 at another coupling (`g2` 2, `m` 0.375) | nothing constructed | stage 3 STOPPED "no frozen compressed family…", furthest 2 | PASS (see N4) |
| 2x7 with `static_sites [0]` | static ladders never constructed | stops at stage 1 (furthest 0): "no gate counts with static charges are stored" | PASS |
| 2x2 at `m` 0.5 | stops at the coupling | stage 1 STOPPED "stored files exist only at g2 = [4.0]" | PASS |
| table provenance (N7) | hashes match | `generator.sha256` equals SHA-256 of `engine/coverage.py`; `rules_sha256` of both projects equal SHA-256 of their rules files | PASS |
| `highest_case_specific_stored_stage` (N8) | stage 2 and 9 are not case specific | 2x3: 13 / 13; 2x5: highest stored 9, case-specific 7; `case_specific` false exactly at stages 2 and 9 | PASS |

N4 (stage 6 of 2x2–2x4 from stored circuit verifications): I opened every stage-6 evidence file of the three cases.

| Case | `circuit-verifications` files | `/summary/status` | `Lx`, `variant` | max error (tolerance $10^{-10}$) | Result |
|---|---|---|---|---|---|
| 2x2 | `compressed_{lsh,spinnet,twelve}_2x2.json` | PASS ×3 | 2, `compressed` | 1.7e-14, 1.3e-14, 3.1e-13 | PASS |
| 2x3 | `…_2x3.json` | PASS ×3 | 3, `compressed` | 8.9e-14, 7.5e-14, 1.6e-12 | PASS |
| 2x4 | `…_2x4.json` | PASS ×3 | 4, `compressed` | 9.6e-14, 8.8e-14, 7.6e-13 | PASS |

Each file's hash equals the one in the table. The `family-header-verifications` files (2 for 2x2 and 2x3, 4 for 2x4) report `n_pass == n_circuits` (28, 44, 75). That makes 5 / 5 / 7 evidence files for 2x2 / 2x3 / 2x4 as announced, and 2 full-check files each for 2x5 and 2x6. Every file is tracked in the clone's commit except the ladder-study full checks (`tracked: false`, marked in the table).

Judgement "verify files with coupling lists are kept at any coupling": acceptable and conservative. Each of the nine files lists the points $(g^2,m)=(4.0,0.75)$ and $(2.0,0.375)$; the rule does not read them. Stage 6 takes its coupling from stage 3 (`inherit_coupling_from: "3"`), whose families exist only at $(4.0,0.75)$, and $(4.0,0.75)$ is in every file's list. So the table can never claim stage 6 at a coupling that no file verified; at $g^2=2$ it under-claims, because stage 3 is missing there (probed: 2x2 at $g^2=2$, $m=0.375$ has stages 3, 5, 6 `missing`). If the owner ever wants stage 6 at $g^2=2$, the rule must read the lists; today nothing needs it.

### 2.8 Local term check (`lc_probe.py`, `verdict_probe.py`)

Run through `localcheck.local_term_check` with a scratch ledger (CPU in the `coding` environment; limits 60 s CPU, 1 GiB, 1 core):

| $L_x$ | qubits | terms | status | max $\lvert h_t-\sigma h_{t'}\rvert$ | CPU | peak RSS |
|---|---|---|---|---|---|---|
| 5 | 36 | 17 | PASS 17 / 17 | 0.0 | 5.1 s | 471 MiB |
| 6 | 44 | 21 | PASS 21 / 21 | 0.0 | 6.2 s | 460 MiB |
| 7 | 52 | 25 | PASS 25 / 25 | 0.0 | 8.0 s | 473 MiB |
| 8 | 60 | 29 | PASS 29 / 29 | 0.0 | 10.5 s | 466 MiB |

Builder's figures were 5.5 / 6.5 / 8.5 / 9.7 s and at most 474 MiB: the memory agrees (limit $<1$ GiB), the CPU is the same at 5–7 and about 8 % above at $L_x=8$ (load 8–11); all far below 120 s. Each run wrote one ledger record.

Deliberately wrong maps ($L_x=5$, scratch ledger):

| Map entry | Expected | Got | Result |
|---|---|---|---|
| `hop3`: same source, sign $-1$ | FAIL, difference $2\max\lvert h\rvert$ | `FAIL`, 16 / 17 terms, difference 1.4142135624 ($=\sqrt2$) | PASS |
| `hop1` ← 2x4 `plaq1` (wrong support) | FAIL, `max_abs_diff` null | `FAIL`, support 6 qubits against 16, `max_abs_diff` None | PASS |
| `hop4` ← 2x4 `hop7`, sign $+1$ (same support, opposite-sign matrix) | FAIL, relation `negative` | `FAIL`, difference 1.4142135624, relation `negative` | PASS |
| `plaq1` ← 2x4 `plaq0` | FAIL | `FAIL`, supports 16 against 14 qubits, `max_abs_diff` None | PASS |
| $L_x=9$ | `NOT_AVAILABLE`, naming the 62-qubit limit, no ledger line | `NOT_AVAILABLE` ("at most 62 qubits, so Lx <= 8 (2x9 has 68 qubits)"), `run` null, `ledger_seq` null, ledger lines 8 → 8 | PASS |
| $L_x=2$, `True`, `7.0`; map for another $L_x$; map missing a term; sign 2; unknown source lattice | `ValueError` before anything runs | all `ValueError`, ledger unchanged | PASS |

Who decides the verdict. I replaced the project script, in scratch copies of `projects/`, by a stand-in that writes a chosen output for $L_x=3$ (9 terms), and ran the real `local_term_check` path:

| Made-up script output | Status | Result |
|---|---|---|
| all `max_abs_diff` exactly 0.0 (control) | PASS 9 / 9 | as expected: the script is the trust boundary |
| one `max_abs_diff` = `null` / NaN / $+\infty$ / text `"0.0"` / text `"nan"` / `true` / key missing | `FAIL`, 8 / 9 | never passes — PASS |
| `1e-12` / `1.0000001e-12` | PASS / FAIL | boundary respected — PASS |
| terms not a dict, a term missing, wrong `n_qubits`, wrong `Lx`, another source named, top level a list | `FAILED` with a reason, ledger record written | PASS |
| **`max_abs_diff` = −1.0** | **PASS 9 / 9** | **see N1** |
| a term entry is a text or `null`; `support` key missing | **uncaught `AttributeError` / `KeyError`**, no ledger record, run folder left behind | **see N2** |

Judgement: `localcheck.py` re-implements a verifier run with `replay.py`'s private helpers instead of extending replay. Confirmed. It reaches into `replay` for `_git`, `_materialise_inputs`, `_copy_tree`, `_sha256_file`, `_sha256_or_none`, `_python_version`, `_wait_for_memory`, `_wait_for_cores` (eight underscore-private names), plus `conductor_provenance`, `machine_description`, `CONDUCTOR_DIR`, and it repeats the skeleton of `replay.replay` by hand (guard check, run folder, inputs, memory and core wait, `run_limited`, record, refusals). It works and is tested, but every later change to replay's record layout or refusal rules (the provenance fields of N7 were exactly such a change) has to be mirrored here by hand. Recommendation for the auditor/planner: move the shared skeleton into one public function of `replay` (a "run a task, return the run" function) before milestone 3 adds more verifier tasks. Not a defect today.

### Follow-ups from report 019 (`counts_probe.py`)

| Check | Expected | Got | Result |
|---|---|---|---|
| count-table family rows come from the coverage rules | stage-3 evidence of the ladder cases + 4 `_operator` files = 20 rows | `best_known` rows: 20 family + 30 encoding-step + 8 + 8 plaquette; the 20 family paths equal exactly (16 stage-3 evidence files of the non-static ladder cases) ∪ (the 4 `ladder_2x5_2x6_v1/families/*_operator.json.gz`); none missing, none extra | PASS |
| rules really drive it | change the rules, the table follows | scratch copy with `families.also` emptied: 16 family rows; with the 2x5/2x6 evidence glob narrowed to `*_classA`: 18; a rule id that does not exist: `ValueError` naming it | PASS |
| median recomputed from `per_seed` for the encoding-step rows | refuses a disagreement | made-up copy of a count file (scratch): median raised by 1 with `per_seed` kept; `per_seed` raised with median kept; `per_seed` removed; `per_seed` holding text; median text → `ValueError` naming the file and step in all 5 cases | PASS |
| all real files agree | 30 / 30 | my own median over every step of the real files: 30 / 30 agree; `ladder_rows(check_median=True)` returns the 30 rows without error | PASS |

### Coverage table and hygiene

| Check | Expected | Got | Result |
|---|---|---|---|
| `conductor.py coverage --out scratch/tester/r3/cov` against `results/coverage/` | byte-identical | `coverage.json` (334 213 bytes) and `coverage.md` (31 326 bytes): identical | PASS |
| login name or `/home/` in `results/coverage/*` | none | 0 and 0 | PASS |
| login name or `/home/` in my `results/tests/020…json` | none | removed (5 absolute paths in error texts replaced by `.` and `USER`) | PASS |

## Notes (none blocks; for the coordinator and the auditor)

- **N1 — a negative `max_abs_diff` passes** (`localcheck._verdict`: `difference <= TOLERANCE` with no lower bound). A maximum of absolute values cannot be negative, so such a file is not a result of this check, and it should end `FAILED`. The real script cannot produce it (`np.abs().max()`); a buggy or replaced script could. Guess: the author tested `isfinite`/`bool`/`NaN` and forgot the sign. Suggested: require `0 <= difference`.
- **N2 — malformed term entries crash instead of ending `FAILED`**: an entry that is not an object, or lacks `support` or `n_local_states`, raises `AttributeError`/`KeyError` out of `local_term_check`; no ledger record is written and the run folder stays. In the pipeline this would end the whole request with a traceback rather than a `FAILED` stage. It never passes. Guess: `_verdict` validates the top level and the terms' names but trusts each entry's shape.
- **N3 — stage 6 for a case without a registered task ends `FAILED`, exit 3, `missing: []`** (2x3, 2x4, 2x5, 2x6 although the coverage table says stage 6 is `stored`). I would report this as a stop ("not built for this case: stored verification evidence is listed, no gate is registered") and put it in `missing`; reserve `FAILED` for a gate that ran and did not agree. Guess: the builder wanted a stage that checked nothing never to read `DONE`. For the planner, since the plan only scopes 2x2.
- **N4 — two small inconsistencies at other couplings**: (a) 2x7 at $g^2=2$ gets stage 1 `DONE` (extrapolated recommendation from count files that exist only at $g^2=4$), while 2x2 at another coupling stops at stage 1; (b) the stage-3 stop text for 2x7 at another coupling says "building one by placing the existing 2x4 pieces is later work (milestone 2)", which is stale now that the rule is built (it is only built at the stored coupling). Neither makes the table claim something false about stages 3 to 7.
- **N5 — `localcheck.py` duplicates the replay skeleton with eight private helpers** (judgement above).
- **N6 — `fetch` "verified" means internally consistent** (recomputed hashes and counts equal the circuits' own metadata), not equal to the frozen file: a family rewritten consistently would pass. The table already holds each file's SHA-256, and `fetch` returns the file hash, so the pipeline could compare the two; today nothing does. Job-file wording: the comment block contains the words "Account, queue and mail address are the owner's to add"; no `#SBATCH` line names them, but a naive text search for "account" or "mail" would hit.

Still open from earlier reports and not re-judged here: stage 1 cannot use the median check because locked `test_m2_encoding` made-up clones change `cz.median` but not `per_seed` (fixture change needed, planner); the runner's fork-memory accounting (report 019).

## Commands run (project root; `nice -n 10 taskset -c 7-9`)

```
conductor.py test2m --start-dir tests/acceptance/m2 --cores 1 <ids>        # fam (14), req24 (2), s67 (4), ladder (17), lc (9), all118 (118)
conductor.py test2m --start-dir tests/acceptance/m1 --cores 1 <119 ids>    # coverage, registry, replay, compare, ledger, guards
python3 -B scratch/builder/run_filtered.py tests/unit 'test_*.py'          # 446 OK
python3 -I -B -m unittest discover -s tests/guard                          # 11 OK
~/.claude/bin/acceptance-check                                             # PASS
conductor.py coverage --out scratch/tester/r3/cov ; cmp with results/coverage/
conductor.py run <request> --runs-dir scratch/tester/r3/pipe/runs --ledger scratch/tester/r3/pipe/ledger.jsonl   # 2x7, 2x7 g2=2, 2x9, 2x7 static, 2x2 m=0.5, 2x3 to 6/7, 2x2 to 7
scratch/tester/r3/{termmap_indep,family_probe,job_probe,lc_probe,verdict_probe,counts_probe,n4_probe}.py
```

Stochastic tests: none in this scope (the replayed gates use their registered seeds; every replay ended EQUAL against its stored reference).
