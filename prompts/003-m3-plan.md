# 003 — Milestone 3 plan: stages 8–13 on 2x2 for one named vendor, with the queued fixes first

- Date: 2026-12-14 (Day 5 of 7)
- Git commit when written: `32faf4f`
- Author: planner agent
- Trigger: the owner said "build M3 now" (`notes/STATUS.md`, commit `32faf4f`). Milestone 2 is done (tag `milestone-2`). Nothing was escalated; this is a scheduled planner run that also resolves the notes of `reports/audits/003-m2-milestone-audit.md` (N1–N13), `reports/tests/020-m2-steps-2-4-2-6-2-7-2-8-followups.md` (N3, N4), `reports/tests/021-m2-gate-full.md` (N-a) and `reports/benchmarks/002-m2-gate.md` §5 (coverage cache).
- Scope: **amends `prompts/001-v1-build-plan.md` for milestone 3 only** (rows 3.1–3.7). Plan 001 stays in force for milestones 4–6 with the changes of §11 below. `prompts/000-kickoff.md` wins over everything.
- Read with: `docs/METHODS.md` (new §14–§20; additions to §2, §7, §8, §10, §13), `reports/research/004-m3-plan.md` (what was read in the clones, every probe number used here).
- Locked tests written with this plan: `tests/acceptance/m3/` (71 tests in 9 files as first locked, `acceptance-v3`; **73 after amendment A1, 75 after amendment A2**, appendix A). The 145 tests of `m1/` and the 118 of `m2/` are unchanged and stay locked.
- **Amendment A1, 2026-12-14 (owner decision; to be locked as `acceptance-v4`).** Reason: the locked test `test_m3_noise.py::TestFreeze::test_file_is_a_dated_copy_with_sources` asked for two things that the real files cannot both give: `sources` copied word for word, and every `accessed` being a date and nothing else. Two real sources carry a remark after the date: IBM `gambetta2025` (`"2026-10-21 (via search-engine snippet; the post itself was not fetched)"`) and IonQ `aq64_news` (`"2026-10-21 (search result; not fetched)"`), both in `work/su2qc-skqd/2x4_compression_using_ai_v1/noise/data/device_specs_{ibm,ionq}.json`. This was a planner error in the test (the premise was not checked against all three files), found by Builder B at step 3.2 and reported in `notes/STATUS.md`. Owner's decision, quoted: "Planner amends the locked test: 'accessed' must START with a date; any remark is kept verbatim, and the noise file additionally lists such sources under 'not_fetched' so the HTML report shows they were not read directly. Re-lock as acceptance-v4." Changed by A1: §3.2, §3.5 (one sentence), §4 (two lines), §5 (rows 3.2, 3.2b, 3.6 and the gate total), §6 (three rows), §9 (two entries), appendix A (two new ids); tests `test_m3_noise.py` (one test changed, one added, seven refusals added) and `test_m3_page.py` (one test added, none changed); METHODS §15 and §19. No tolerance is loosened: the only relaxed assertion is the form of `accessed`, and it is paid for by a new field that makes the remark visible. Nothing else of the plan changes.
- **Amendment A2, 2026-12-14 (the stop condition of §10 fired: "if the whole-pipeline test exceeds 2 minutes of CPU … the planner will split it, the limit is not raised"; to be locked at the next `acceptance-lock`, `acceptance-v5`).** Trigger, from the coordinator's brief and Builder A's probe `scratch/builder/m3a/stage_times.py`: the locked test `test_m3_pipeline.py::TestWholePipeline::test_ibm_request_from_stage_0_to_13` was killed at the limit of 120 s of CPU (120.08 s, peak 702 MiB) although every stage ended correctly. CPU per stage in the probe: stage 8 80.3 s, stage 10 70.3 s, stage 7 22.4 s, stage 12 7.8 s, stages 2, 5, 6 2.7, 1.5, 2.8 s, the others about 0; about 190 s in all. Cause (diagnosis rows 11–13 of §2): this plan never said **how much** the pipeline's stages 8 and 10 check, and the planner's cost formula for the simulator was wrong. Decision: the two sizes become **options of the run** with small, stated defaults (`rebuild = "first_last"`: two circuits; `sim_shots = 20`), recorded in the report, the ledger and the page; the full sizes (all 28 circuits; 200 shots) keep their own locked tests; the whole-pipeline test stays **one** test of one command and now costs 78 s of CPU (measured once against a prototype, §3.0). The test is not split, the 2-minute limit is not raised, no tolerance is changed. Changed by A2: §2 (rows 11–13), §3.0 (new paragraph), §3.1, §3.3, §3.5 (one paragraph each), §4, §5 (rows 3.0d, 3.1, 3.3, 3.7a, 3.7b, 3.7 and the gate total), §6 (four rows), §7 (two rulings on builder deviations, and note A2-c), §8 (D12), §9, §10, §12, appendix A (two new ids); tests `test_m3_pipeline.py` (two tests added, two extended) and `test_m3_sim.py` (two tests extended, cost text corrected); METHODS §8, §14, §16, §19.

Words. **Stage**: one of the 14 steps (0–13) of the kickoff's pipeline. **Vendor**: the company whose quantum computer a circuit is compiled for (IBM, Quantinuum, IonQ). **Compile** (also "transpile"): rewrite a circuit into the gates a device has. **Manifest**: the small JSON file stored beside each compiled circuit that lists its gate counts, qubits and hashes. **Shot**: one run of a circuit ending in one measured bit string; **counts**: how many shots gave each bit string. **Aer**: the simulator of the Qiskit library. **Seed**: the starting number of a pseudo-random generator. **Calibration record**: a stored file with the measured error rates of a device on one day. **Dry run**: everything is prepared and checked, nothing is sent. **Clone**: the read-only copy of a source repository under `work/`. **Equal / Exact**: the comparison rules of METHODS §1 ($|a-b|\le10^{-12}$ or $\le10^{-9}\max(|a|,|b|)$; Exact adds: every whole number and text equal). **PREPARED**: a new stage status of this plan, defined in §3.4.

## 1. Goal of milestone 3

One command takes the request "2x2 ladder, $j_{\max}=\tfrac12$, $g^2=4$, vendor IBM" from stage 0 to stage 13 on this desktop: the vendor's circuits are verified against the stored set and partly compiled again (8), the public device-noise numbers are frozen into a dated file (9), a small noisy simulation is run with recorded seed and call size (10), the hardware job is prepared and **refused** for lack of the owner's signature (11), the analysis of the stored device counts is re-run and must reproduce the stored result (12), and a single-file interactive page is written in which every number can be traced to a result file (13). Quantinuum goes as far as stage 9 and then stops cleanly; IonQ answers "not covered yet". Nothing is submitted anywhere, no network, no scheduler, no graphics card.

## 2. Diagnosis: what milestone 2 left open, and what the probes of this run showed

| # | Finding | Evidence | Consequence in this plan |
|---|---|---|---|
| 1 | The report shows "recommended: spinnet" beside circuits that are in the package's own encoding (audit N1) | `engine/stages/encoding.py`, family header `conventions` | step 3.0d: the report names the encoding recommended, fetched and counted, and says when they differ |
| 2 | A stage the table allows but that has no code for the case ends `FAILED` (plaquette at stage 3; 2x3 at stage 6) (audit N2, tester 020 N3) | probe `scratch/planner/m3/struct_probe.py` | step 3.0c: `STOPPED`, "not built for this case", entry in `missing`, exit code 0 |
| 3 | A ladder request without $m$ silently uses the stored mass (audit N3) | `engine/coverage.py` `_matches` | step 3.0b: the mass used and where it came from are recorded |
| 4 | Plan 001 row 3.1 expects "one thread count changed → different circuits" | measured: Quantinuum route, 28 of 28 circuits equal at 1, 2, 3 compiler threads and at seeds 7, 8, 123, different at optimisation levels 1 and 2; IBM route, 28 of 28 equal at 1 and 2 threads | §3.1: the negative control is the optimisation level. Qiskit documents thread-independence for a fixed seed [Q1] |
| 5 | The stored Aer sample (made on the laptop) is not reproduced bit for bit on the desktop: about 4 % of the shots differ | 8 of 200, 15 of 400, 2 of 60 shots | §3.3: Exact on one machine; a stated statistical bound across machines |
| 6 | `pytket` (Quantinuum's compiler) is not installed in `coding`, and the isolated environment the source used does not exist here | `import pytket` fails; no `~/.local/share/su2qc-quantinuum/venv` | the Quantinuum check covers the stored files and the Qiskit compile step only; the result says so (owner decision D3) |
| 7 | Building the coverage table peaks at 790 MiB in the calling process; the Aer child peaks at 815 MiB | `scratch/planner/m3/cov_rss.py`, `rss.py` | step 3.0a: on-disk cache, table built in a child process |
| 8 | The locked m2 test `test_m2_stage67…test_2x2_request_runs_its_gates_and_prepares_job_files` requires a plain 2x2 request to end after stage 7 with "stage 8" in the reason | the test file | §3.0: stages 8–13 run only when the request names a vendor; the locked test stays green unchanged |
| 9 | The locked m2 fixture `made_up_clone` of `test_m2_encoding` rewrites the median but not the per-seed values | the test file | planner decision §7 P1: the fixture is **not** changed |
| 10 | Source repositories moved (su2qc-skqd 5 commits, su2qc-encoding 74 commits) but nothing a coverage rule reads changed | research 004 §2 | the clones are not refreshed |
| 11 | (A2) The plan did not say how much the pipeline's stages 8 and 10 check. §3.1 and §3.3 describe the checks; only the text at the top of the locked test file assumed "one IBM circuit, 60 shots". Builder A's code, reasonably, compiles all 28 IBM circuits again and draws $N=200$ | `engine/stages/vendor.py` `handler_stage8` (no `ids`), `engine/stages/simulate.py` `DEFAULT_SHOTS = 200`; ledger of the probe run `scratch/builder/m3a/*/led.jsonl`: rebuild task 74.7 s, simulator task 63.4 s of CPU | planner error (a size left unstated). §3.0: both sizes are stated options of the run with small defaults |
| 12 | (A2) The planner's cost formula for the simulator task, "5.5 s + 0.065 s per shot", was wrong. Measured: about $23\,\mathrm{s}+0.05\,\mathrm{s}\times2N$ for call size $N$ ($2N$ shots are drawn). Each of the three calls builds the simulator from the calibration record (2.8 s) and prepares the noisy circuit (4.8 s) before its first shot | `scratch/planner/m3a2/aer_cost_probe.py` ($N=60$: 29.2 s), `aer_cost_probe2.py` ($N=20$: 23.8 s, peak 824 MiB); runs of `test_m3_sim` through the wrapper: a test with one task at $N=60$ 35.6 s, at $N=200$ 51.3, 51.6, 56.2 s; the task alone in the probe run 63.4 s | §3.3, §5 and METHODS §16 corrected. Even the assumed "60 shots" would have cost about 30 s, not 14 s |
| 13 | (A2) The CPU time of one and the same task differs by a quarter between runs on the shared machine | simulator task at $N=200$: 51 to 63 s (row 12); the 28-circuit rebuild: 71.1, 74.7, 82.2 s. A likely cause, not measured separately: logical cores 6 and 7 are the two threads of one physical core and core 6 is in another session's share (`/sys/devices/system/cpu/cpu7/topology/thread_siblings_list` reads `6-7`; cores 8 and 9 are each other's twin) | A2 gives its estimates as ranges taken from the loaded runs and aims at no more than 90 s per test |

## 3. Method

### 3.0 Request, clean stop, partial runs

- New optional request field `vendor` (text, no default; `request.VENDORS = ("ibm", "quantinuum", "ionq")` are the known names; any other text matching `^[a-z][a-z0-9_-]*$` is well formed and answered "not covered yet"; anything else is a `RequestError`). One vendor per request. A request without `vendor` is unchanged in content and hash and ends before stage 8 with `stopped_because` naming "stage 8" and the field `vendor`; no stage entry is added.
- `jmax`, `g2`, `m` are stored as decimal numbers (`float`), $-0.0\to0.0$, so $1$ and $1.0$ are one request. `RequestError` (exit code 2) for $L_x\le0$, $g^2\le0$, and $j_{\max}$ not a positive multiple of $\tfrac12$. $L_x=1$ stays a well-formed request answered "not covered yet" (exit 1, locked in m1).
- Mass: the lookup answer gains `mass = {"value", "source"}` with source `"request"` or `"stored"` (the unique mass of the evidence at that $g^2$; several candidates → not covered, the answer asks for `m`). The `pipeline.run` ledger record carries `mass_used`.
- Coverage rules of stages 8, 10, 11, 12 gain a `vendor` tag (table below); with a `vendor` in the request, `lookup` keeps only the evidence of that vendor and untagged evidence; without one it is unchanged. A stage left without evidence is `missing` with a reason containing "not covered yet". Stage 13 keeps `stored` where a stored page exists and is otherwise `runnable` ("generated at request time").

  | Stage | Evidence (glob in `projects/su2qc-skqd/coverage_rules.json`) | Tag |
  |---|---|---|
  | 8 | `data/quantinuum/circuits_2x*/index.json` | quantinuum |
  | 8 | `data/hardware/*_2x*_prep/circuits/*` | ibm |
  | 10 | `validation/QN_2x*.json` | quantinuum |
  | 10 | **new rule**: `validation/H0_model.json` (the IBM noise-model gate of the 2x2 canary circuit; today only registered as a stage-7 gate). The file has no lattice field: the rule states the case 2x2 and its note cites the circuit set it simulates, `data/hardware/H0_prep/` (12 logical qubits) | ibm |
  | 10 | `*_compression_using_ai_v1/noise/data/results/index.json` | untagged (holds several vendors) |
  | 11 | `data/hardware/*_2x*_ibm_*/counts/*.json`, `session.json` | ibm |
  | 12 | `validation/H0_2x*.json`, `CV_2x*_info.json`, `K1_2x*_fpilot.json` (analyses of IBM counts) | ibm |

  Expected lookups at 2x2 (tested): IBM furthest 13; Quantinuum furthest 10 (stored through 10, no counts at 11), so its pipeline run does 8 and 9 and stops at 10 with "not built for this case"; IonQ and unknown vendors furthest 7.
- Statuses: `FAILED` = a check ran and disagreed, or a stage crashed. `STOPPED` with "not built for this case: …" = the table allows the stage but no code or registered task exists for the case; the pipeline adds `{stage, what}` to `missing`.
- `pipeline.run(..., first_stage=n)` starts at stage $n$ (integer $0..13$, not 4, $\le$ `stop_after`). The report then has `partial: true`, `first_stage: n`, `stages_not_run: [0..n-1]`, and the answer text contains "partial". A stage that needs the result of an earlier stage that was not run either recomputes it from the stored files (stage 11: the circuit list) or stops with "needs stage $k$" (stage 10 needs 9).

**Sizes of the two costly checks (amendment A2, 2026-12-14).** Two options of the run say how much stages 8 and 10 check. They are arguments of `pipeline.run` and of `conductor.py run`, like `first_stage`; they are **not** fields of the request, so the same request with a larger check has the same `request_sha256`.

| Option | Values | Default | Meaning |
|---|---|---|---|
| `rebuild` (`--rebuild`) | `"first_last"`, `"all"` (`pipeline.REBUILD_RULES`) | `"first_last"` | which step circuits stage 8 compiles again (§3.1) |
| `sim_shots` (`--sim-shots`) | an even whole number $2\le N\le$ `simulate.MAX_SHOTS` | `simulate.PIPELINE_SHOTS` $=20$ | the call size $N$ of the three seeded calls of stage 10 (§3.3) |

- *The rule `first_last`.* Let $c_1,\dots,c_n$ be the step circuits of the stored set **in the order of its index file**. Then
  $$\texttt{select\_ids}(c,\texttt{"all"})=[c_1,\dots,c_n],\qquad \texttt{select\_ids}(c,\texttt{"first\_last"})=\begin{cases}[c_1,c_n] & n\ge2\\ [c_1] & n=1,\end{cases}$$
  and an empty list or another rule name is a `VendorError`. One rule for every vendor; no circuit name is typed and the list is not sorted (the Quantinuum index is not in alphabetical order; a locked test uses that). With the clone at `33fed93d` the rule gives `B0_ref06_k1`, `B1_ref14_k4` (IBM) and `B0_ref06_k1`, `B1_ref07_k4` (Quantinuum): in both sets one circuit of each value of the index field `sector` and the smallest and the largest step number `k`. That is a property of today's index files, not of the rule.
- *Checked first.* A value outside the table above is a `RequestError` (exit code 2) raised before the coverage cache, the run folder or the ledger is touched, and also when the stage it concerns is not among the stages asked for.
- *Written down.* (1) The report has `checks = {"rebuild": rule, "sim_shots": N}` with the values used, in every run. (2) The `pipeline.run` ledger record has `parameters` equal to that dictionary. (3) The stage-8 result has `selection = {"rule", "n_selected", "n_available"}` and its reason (`why`) names the rule and both numbers, so that "2 of 2 rebuilt equal" cannot be read as "all rebuilt". (4) The task records are as before: the rebuild task lists its `ids`, the simulator task has `parameters = {"seed", "shots"}`. (5) The page shows the two options in its head and the selection and the call size in the stage sections, each as a traced element (§3.5).
- *Why small defaults.* Kickoff rule 4 allows no check above 2 minutes of CPU without the owner's word, and "done" in the kickoff is "one command runs a 2x2 request through every stage". A run at the full sizes costs about 190 s; with the defaults it costs 78 s, measured once (planner prototype, below). The same run is repeated for every driver of the independence check of kickoff part E (four or five kinds of driver, three runs each).
- *What the default leaves out, and where it is still locked.* Nothing that was asserted before is dropped:

  | Full-size check | Locked test (unchanged unless marked) | CPU measured on the shared machine |
  |---|---|---|
  | all 28 IBM circuits compiled again and equal | `test_m3_vendor.TestRebuild.test_ibm_route_reproduces_all_28_stored_circuits` | 71.1, 82.2 s |
  | all 28 Quantinuum circuits compiled again and equal | `test_m3_vendor.TestRebuild.test_quantinuum_compile_step_reproduces_every_stored_circuit` | 2.8 s |
  | 200 shots against the stored sample; (A2, added) the call-size identity at 200 shots | `test_m3_sim.TestStoredSample.test_counts_agree_with_the_stored_sample_statistically` | 51.3 s with the added assertion (PASS against the built code, wrapper, 2026-12-14) |
  | the pipeline hands `rebuild = "all"` on | (A2, new) `test_m3_pipeline.TestWholePipeline.test_check_sizes_are_options_of_the_run_and_are_recorded` with the Quantinuum set, and `.test_command_line` | 5.0 s, 5.9 s (prototype) |
  | the pipeline hands a call size on | (A2, extended) `test_m3_sim.TestStage10.test_ibm_request` with `sim_shots = 60` | 30.6 s (prototype) |

  Not locked, and said here plainly: `rebuild = "all"` for **IBM through the pipeline** (about 80 s; it would repeat the work of the first row). The choice of circuits is one line for every vendor and is locked with the Quantinuum set and on made-up names.
- *Planner prototype of A2* (`scratch/planner/m3a2/make_proto.py`, `run_proto.py`; a copy of `engine/` in the planner's scratch folder with the interface of §4 patched in; production code untouched; cores 7–9, nice 10, 2026-12-14, other sessions running). The amended tests pass against it: whole pipeline **78.1 s of CPU** (limit 120 s), `test_check_sizes…` 5.0 s, `test_bad_check_sizes…` 0.1 s, `test_command_line` 5.9 s, `TestStage10.test_ibm_request` 30.6 s, `test_m3_vendor.TestStage8.test_ibm_request` (text unchanged) 7.1 s instead of 83.8 s. Eight deliberately wrong versions each fail a test: `"all"` ignored; first circuit only; ids sorted; options missing from the ledger record; options checked after the run folder is made; default of 200 shots; call size not handed to the task; options missing from the page (this last one was checked on the page of stage 13 alone, not by a full 78 s run).
- *Budget of the whole-pipeline test by stage* (Builder A's per-stage numbers for stages 0–7 and 12; the planner's probes for 8 and 10): stages 0–7 29 s; stage 8 7 to 10 s; stage 10 30 to 40 s (simulator task 24 to 36 s, replay of `H0_model` 1.2 s); stages 9, 11, 12, 13 9 s. Sum 75 to 88 s.
- *Rejected.* (c) Splitting the test into stages 0–7 and 8–13: not needed at 78 s, and it would give up the only locked check that one command produces one unbroken report, one ledger chain and one page with all 14 sections. Every stage is, besides, run alone through `pipeline.run` by other locked tests (0–7: `test_m2_stage67`, `test_m3_fixes`; 8: `TestStage8`; 9: `TestStage9`; 9–10: `TestStage10`; 11–12: `test_m3_dryrun`; 11–13: `test_m3_page`; 12: `test_m3_analysis`; 13: `test_first_stage_rules`). The split is the prepared answer if the test is killed again (§10). Also rejected: keeping "all" and 200 as defaults and passing small values only in the test — the locked test would then not run what `conductor.py run` runs.

### 3.1 Stage 8: vendor circuits

Two independent checks against the stored sets `data/hardware/H0_2x2_prep/` (IBM: 28 step circuits + 2 readout circuits) and `data/quantinuum/circuits_2x2/` (28 + 2):

1. Stored files (standard library, all circuits): SHA-256 of every circuit file equals the manifest and the index; for the Quantinuum QASM text, the gates counted from the text (`RZZ`, `U1q`, `rz`, `measure`, one statement per line) equal `manifest["counts"]` (`n_zz`, `n_phasedx`, `n_rz`, `n_meas`).
2. Rebuild (verifier task in the `coding` environment, scratch copy): compile again with the stored settings and compare with the manifests. IBM: the route of `scripts/h0_2x2_circuits.py` (`h0_ddtest_circuits.prepare_build`, `build_coarse`; family seed 2, schedule seed 7), fields of `scripts/h0_compare_prep.py` plus `ops`, `n_delays`: whole numbers and lists exactly, `T_s` and `scheduled_duration_s` by the Equal rule. Quantinuum: `qiskit.transpile(basis_gates=[rz, rx, ry, rzz], coupling_map=None, optimization_level=3, seed_transpiler=7)` as in `scripts/quantinuum_build_circuits.py`, gate counts equal to `manifest["transpile"]["ops"]`; `not_checked` names the pytket step.

The task records `seed_transpiler`, `optimization_level` and the thread count (`RAYON_NUM_THREADS`) in the ledger. The conductor, not the script, decides the verdict (as in `engine.localcheck`). The result quotes `circuit_family` of the manifest and sets `is_family_of_stage_3: false`: these are the structured circuits of the device run, not the compressed family of stage 3 (§7 C1).

Amendment A2 (2026-12-14): `rebuild_check(ids=None)` still means every step circuit. Which circuits the **pipeline's** stage 8 compiles again is the run option `rebuild` of §3.0 (default: the first and the last of the index order); the stage result states the rule and the two numbers in `selection`. Check 1 (stored files) always covers every circuit of the set.

### 3.2 Stage 9: noise file

`noise_<vendor>_<YYYYMMDD>.json` in the run folder, the date being `access_date` of `2x4_compression_using_ai_v1/noise/data/device_specs_<vendor>.json`. Content: `schema`, `vendor`, `date`, `frozen_from: [{path, sha256}]`, `model_inputs` (the device entries, copied), `devices` (the table with `value` and `source` per entry, copied), `sources` (copied; each needs `url` starting `https://` and `accessed`), `unsourced` (JSON pointers of entries whose source is null), and for IBM `simulation_records: [{path, sha256}]` (the calibration record stage 10 reads). Canonical JSON text, so two freezes are byte-identical. `NoiseError` and no file when `sources`, `access_date` or `model_inputs` is missing, a source lacks `url`/`accessed`, or an entry names a source that is not listed.

**Amendment A1 (2026-12-14, owner decision quoted in the header).** The field `accessed` of a source is a text of the form
$$\texttt{accessed}=\underbrace{\texttt{YYYY-MM-DD}}_{\text{first ten characters}}\ \big[\ \text{white space}\ +\ \text{remark}\ \big],$$
that is: the date, and then either nothing or a remark. The **remark** of a source is `accessed[10:]` with the outer blanks removed (the word "remark" is this plan's own label). Rules:

1. `sources` is still copied word for word, remark included; the stage never shortens or rewrites `accessed`.
2. The frozen file gains one field, `not_fetched`: the sorted list (Python's order of text) of the keys of the sources whose remark is not empty; `[]` when there is none. With the clone at `33fed93d` this gives `["gambetta2025"]` for IBM, `["aq64_news"]` for IonQ and `[]` for Quantinuum; the tests work the list out from the source file and never type a key. The list is derived from `accessed` only, never from the names of today's sources and never from particular words of the remark.
3. New refusal (`NoiseError`, nothing written): an `accessed` that is not a text or does not start with a date — no date at all, a date that is not at the very start, another order of day, month and year, the empty text, or ten date characters run straight into a further digit (`2026-10-211` is a longer number, not a date). The earlier refusals (no `accessed`, no `url`, a `url` not starting `https://`, a source named but not listed, no `sources`, no `access_date`, no `model_inputs`) are unchanged. `access_date` of the file itself stays a plain date (it makes the file name).
4. What the name promises: every source with a remark is listed as "not read directly". Both real remarks say exactly that. A future remark that says something else would also be listed; the list is then too long, never too short, and the page quotes the remark itself beside the key (§3.5), so the reader sees what it says.

Planner probe of A1 (`scratch/planner/m3_not_fetched_probe.py`, this machine, 2026-12-14; `freeze` wrapped in memory, `engine/` untouched): with the rule above all 6 tests of `TestFreeze` pass; six deliberately wrong versions (the two keys typed in; reverse order; listing by the words "not fetched" instead of any remark; every source; always empty; right list but remark cut off) each fail at least one test — 6 of 6 caught.

### 3.3 Stage 10: noisy simulation

Replay `skqd.gate.H0_model` (Equal to `validation/H0_model.json`), then one verifier task that calls the sampling path of `scripts/gate_H0_model.py` three times on the canary circuit `B0_ref06_k1_rep1` with the stored calibration record, on the CPU with one thread: $(s,N)$, $(s,N/2)$, $(s+N/2,N/2)$, default $s=11$ (the stored `seed_base`), $N$ even, $2\le N\le$ `MAX_SHOTS`.

Observed property of Aer (not documented; tested, never assumed): shot $j$ of a call uses the seed $s+j$. Hence
$$c(s,N)=c(s,N_1)+c(s+N_1,N-N_1),\qquad \textstyle\sum_k\big|c_k(s+1,N)-c_k(s,N)\big|\le2 ,$$
where $c(s,N)$ is the table of counts of a call with seed $s$ and $N$ shots. The conductor computes the first identity from the three count tables (`split_identity`); status `EQUAL` iff the distance is 0.

Across machines: with $n_{\rm shared}=\sum_k\min(c_k,c_k^{\rm stored})$ against the stored 2000-shot sample of the same seed, the acceptance bound is $n_{\rm shared}\ge0.8N$ at $N=200$ (justified in §6).

Amendment A2 (2026-12-14). The call size of the **pipeline's** stage 10 is the run option `sim_shots` of §3.0, default $N=20$ (`simulate.PIPELINE_SHOTS`; `DEFAULT_SHOTS = 200` is removed). Why 20 loses nothing the stage decides: the stage's verdict is the first identity above, a statement about whole numbers. If a call did not reuse the shots of the other calls, the distance would be 0 only if the changed shots fell on the same bit strings by chance. With $p_k$ the probability of bit string $k$, estimated from the 8000 stored shots (2480 different strings, largest $p_k=0.024$),
$$P(\text{two shots give the same string})=\sum_k p_k^2=0.0021,$$
so one changed shot is already seen with probability $0.998$, for any $N$ (`scratch/planner/m3a2/chance_match.py`; in 20000 trials two independent samples of 2 to 200 shots were never equal). A failure of the seed rule that sets in only beyond some number of shots is not seen by a small call; that is what the locked tests at $N=60$ and, added by A2, at $N=200$ are for. The comparison with the stored sample, which needs many shots, is not part of the stage and never was: it is the locked test `TestStoredSample`, unchanged at $N=200$. Cost, corrected: about $23\,\mathrm{s}+0.05\,\mathrm{s}\times2N$ of CPU (§2 row 12), so $N=20$ costs 2 s above the fixed part and $N=200$ costs 20 s; peak memory of the child 824 MiB at $N=20$, 880 to 920 MiB at $N=200$ (limit 1024 MiB).

### 3.4 Stage 11: hardware dry run

A registered task with `cost = {"kind": "qpu-seconds", "max_spend": <cap_s of data/hardware/H0_2x2_prep/shot_plan.json>, …}` whose command is a standard-library script under `projects/su2qc-skqd/scripts/` that checks the package and writes `dry_run.json` with `submitted: false`. The stage always writes the package (circuit list with stored hashes, shot plan, cost, the text of the command the owner would run, the words `PREPARED, NOT SUBMITTED`) and then asks the guard (`engine.guards.check_task`, METHODS §6):

- no valid signature → the ledger gets `REFUSED` (`refused_by: "guard"`), the stage status is `PREPARED`, `signature: "missing"`;
- valid signature (only ever a test key in a test folder in M3) → the dry-run script runs, status `DONE`, `signature: "valid"`, `submitted: false`.

`PREPARED` does not end the pipeline: stages 12–13 go on with the **stored** counts, the report lists `prepared_not_run: [11]`, and the answer says the counts are stored ones. The scripts `h0_submit.py` and `quantinuum_submit.py` of the clone are never a command of any task. Account files (`account_check*`) are never an input and the field `remaining_s` of the shot plan is never copied.

### 3.5 Stages 12 and 13

Stage 12 replays `skqd.gate.CV_2x2_info` (counts of the device run `data/hardware/H0_2x2_ibm_kingston/counts`, 30 files) and `skqd.gate.H0_dryrun`; both must be Equal and Exact to the stored files. The result names the counts (`counts_source`) and gives `headlines: [{label, file, pointer}]`.

Stage 13 writes `<run_dir>/report.html` from `report.json`, the ledger and the result files (the pipeline writes `report.json` first, then the page, verifies it, and records the hashes of both in the `pipeline.run` ledger record; the same report always gives the same page bytes). Rule: a number appears only as `<span class="n" data-src data-ptr [data-fmt]>`; its text is `str` of a whole number, `repr` of a decimal number, or `format(value, fmt)` with `fmt` matching `^\.([1-9]|1\d)[efg]$`; a copied text appears as `<span class="t" data-src data-ptr>`; elsewhere no decimal number and no free-standing whole number outside names (code, links, headings, table headers, summaries, `<time>`). One file, inline script and style only. `page.verify` re-reads every source; a page that fails is not written as `DONE`.

Amendment A1 (2026-12-14): when the report has a stage-9 result, the page shows, in the section of stage 9, every key of `not_fetched` of the frozen noise file as a copied text (`<span class="t">` with `data-src` = the noise file and `data-ptr="/not_fetched/<i>"`) and beside it the `accessed` text of that source, also copied (`data-ptr="/sources/<key>/accessed"`, key escaped as RFC 6901 asks), with a sentence in words saying that these sources were not read directly. No key outside the list is shown under a `/not_fetched/` pointer. `page.write` accepts the report of any run of `pipeline.run`, also one that ends before stage 13 (the new test writes the page of a run of stage 9 alone, so it needs no physics environment).

Amendment A2 (2026-12-14): the head of the page shows the two options of the run as traced elements read from the report: the rule as a copied text (`data-ptr="/checks/rebuild"`) and the call size as a number (`data-ptr="/checks/sim_shots"`), with a sentence in words saying that the default compiles two circuits again and that `--rebuild all` compiles every one. The sections of stages 8 and 10 show `selection/n_selected`, `selection/n_available` and `sample/shots` as numbers (the listing of all result fields does this already when it is not cut short). The sentence that introduces stage 10 must say what the stage does: it checks the call-size identity and the settings; it does **not** compare counts with the stored sample (the built page says it does; to be corrected in step 3.7b).

### 3.6 Coverage cache

`coverage.cached(project_root, cache_dir=…, clones=…)`: key = SHA-256 over the rule files, the generator sources (`engine/coverage.py`, `engine/stages/encoding.py`), the clone commits and the SHA-256 of every file the rules read. File `<cache_dir>/coverage-<key>.json = {key, table_sha256, table}`, written to a temporary name and renamed. A hit requires `key` and `table_sha256` to match; anything else is a miss. On a miss the table is built in a child process and read back, so the caller never holds the 790 MiB peak. `generate` never reads the cache.

References. [Q1] Qiskit transpiler reference, "Reproducibility of the preset pipelines": https://quantum.cloud.ibm.com/docs/en/api/qiskit/transpiler . [Q2] Thread variables: https://quantum.cloud.ibm.com/docs/en/guides/configure-qiskit-local . [S1] `ssh-keygen(1)`, `-Y sign` / `-Y verify`. Source scripts: named above, in `work/su2qc-skqd` at `33fed93d`.

## 4. Interface (the acceptance tests call exactly these; the builder first creates stubs raising `NotImplementedError`)

```
engine/request.py        VENDORS; validate() as in §3.0
engine/coverage.py       lookup(table, request)  -> + "vendor", "mass"; reads a stage entry without "evidence" as []
                         cache_key(project_root, clones=None) -> str (64 hex)
                         cached(project_root, *, cache_dir, clones=None) -> {"table","key","table_sha256","hit","path"}
engine/pipeline.py       run(..., first_stage=0, approvals_dir=None, allowed_signers=None, cache_dir=None)
                         (A2) REBUILD_RULES == ("first_last", "all")
                              run(..., rebuild="first_last", sim_shots=None)   RequestError for other values, before
                                   anything is written; report: + "checks" {"rebuild", "sim_shots"} (values used);
                                   pipeline.run ledger record: + "parameters" == report["checks"];
                                   handlers read context["checks"]
                         report: + "partial","first_stage","stages_not_run","prepared_not_run",
                                   "encodings" {"recommended","fetched","counted","same","note"} (stage 3 and 5 results gain "encoding"),
                                   "coverage_cache" {"key","hit"}; cache_dir default <runs_dir>/_cache
                         built_stages() == (0,1,2,3,5,...,13)
conductor.py             run --first-stage N      (A2) run --rebuild {first_last,all} --sim-shots N
engine/stages/jobs.py    verification_verdict(document) -> "PASS" | "FAIL" | "UNKNOWN"
                         stage 6 result: verification_evidence[i]["verdict"], "unresolved_verifications": []
engine/stages/vendor.py  VendorError
                         verify_stored(clone, vendor, Lx) -> {"vendor","set","n_circuits","n_ok","ok",
                                   "circuits":[{"id","ok","files":{name: sha256},"problems":[text]}]}
                         compare_rebuild(vendor, rebuilt, manifest) -> {"equal","differences":[{"field","rebuilt","stored"}]}
                         rebuild_check(vendor, Lx, *, project_root, environments, runs_dir, ledger_path, ids=None,
                                   optimization_level=None, threads=1, cores=None, resources=None, wait_seconds=0,
                                   harness="none", model="none", request_sha256=None, clones=None)
                           -> {"task","status","ids","n_compared","n_equal","differences","compiler":{"seed_transpiler",
                               "optimization_level","threads"[,"family_seed"]},"not_checked","output","run_dir",
                               "ledger_seq","refused_by","reason"};  output file: {"circuits": {id: {field: value}}}
                         stage 8 result: {"vendor","stored","rebuild","source_circuits","is_family_of_stage_3"}
                         (A2) select_ids(step_ids, rule) -> list   ("all": the list; "first_last": [first, last] of the
                                   given order, one id if there is one; VendorError for an empty list or another rule)
                              stage 8 result: + "selection" {"rule","n_selected","n_available"}; `why` names the rule
engine/stages/noise.py   NoiseError; freeze(clone, vendor, out_dir) -> {"path","sha256","vendor","date"}
                         stage 9 result: the same dictionary
                         frozen file (A1): + "not_fetched": [source key, ...] sorted; "sources" copied with remarks;
                                   NoiseError also for an "accessed" that does not start with YYYY-MM-DD
engine/stages/simulate.py MAX_SHOTS; split_identity(whole, parts) -> {"holds","distance"}
                         sample_check(*, shots, seed=None, project_root, environments, runs_dir, ledger_path, ...)
                           -> {"task","status","shots","seed","identity","output","run_dir","ledger_seq","refused_by","reason"}
                           output file: {"circuit","shots","seed","calls":[{"seed_simulator","shots","counts"} x3],
                               "record","record_fingerprint","seed_transpiler","backend_from_record","schedule",
                               "device":"CPU","threads":1};  ValueError for a bad shot number
                         stage 10 result: {"vendor","noise_file":{"path","sha256"},"tasks":[...],"sample":{...}}
                         (A2) PIPELINE_SHOTS == 20 (replaces DEFAULT_SHOTS); the handler passes context["checks"]["sim_shots"]
engine/stages/hardware.py stage 11 result: {"vendor","submitted":False,"signature","status_text","task":{"task","status",
                               "refused_by","reason","ledger_seq"},"package":{"dir","files","circuits":[{"id","file",
                               "sha256"}],"shots":{"by_circuit","calibration_shots"},"cost":{"kind","max_spend",
                               "estimate_s","source"},"command"},"dry_run": path (signed case)}
engine/stages/analysis.py stage 12 result: {"tasks":[...],"counts_source":{"kind","path","n_files","backend","run_date"},
                               "headlines":[{"label","file","pointer"}]}
engine/stages/page.py    write(report_path, out_path, *, project_root) -> {"path","sha256","n_numbers","sources"}
                         verify(page_path, *, project_root) -> {"ok","n_numbers","problems"}
                         (A1) write() takes the report of any run, also one ending before stage 13; a stage-9
                                   result puts the "not_fetched" keys and their "accessed" texts on the page
                         stage 13 result: {"path", ...}; the page hash is in the outputs of the pipeline.run record
                         (A2) the head shows /checks/rebuild (copied text) and /checks/sim_shots (number) of the report
projects/su2qc-skqd/     scripts/vendor_rebuild.py, aer_split.py, hardware_dryrun.py; registry/m3_*.json;
                         stage_tasks.json (stages 10, 12); coverage_rules.json (vendor tags, stage 13)
```
Ledger records of the new verifier tasks carry `parameters` (stage 8: `seed_transpiler`, `optimization_level`, `ids`; stage 10: exactly `{"seed", "shots"}`), `threads`, `inputs` (every file opened, with hash) and `request_sha256`. (A2) The `pipeline.run` record carries `parameters = {"rebuild", "sim_shots"}`, exactly these two keys. (A2 rulings, §7) The local-check record keeps `parameters = {"Lx"}` and carries the script's coupling in `script_constants = {"G2"}`; the coverage table keeps `generator = {path, sha256}` of `engine/coverage.py` and lists every generator file in `generator_sources`.

## 5. Steps

Every step: builder → tester (mode `step`) → commit. "Unit" = unit tests the builder writes under `tests/unit/`; ids in appendix A are abbreviated `file.Class` here. CPU = tester's run of the step's acceptance tests on the project's cores.

| Step | What | Done-check (must turn green) | CPU / memory |
|---|---|---|---|
| 3.0a | Coverage cache (§3.6); `pipeline.run(cache_dir=)` uses it; `conductor.py` uses it for `lookup`, `run` | `test_m3_cache.TestCoverageCache` (6) | 20 s / caller < 256 MiB, child 790 MiB |
| 3.0b | Request: `vendor`, decimal numbers, range errors, exit codes; mass used (N3); lookup without `evidence`; vendor tags in the rules and filter in `lookup`; N4 coupling filter on the stage-1 extrapolation; plaquette case id (N7) | `test_m3_fixes.TestRequestNumbers` (4), `.TestVendorField` (2), `.TestReportNamesWhatWasUsed.test_mass_used_is_recorded`, `.TestSmallRepairs.test_lookup_reads_a_table_whose_stage_has_no_evidence_list`; unit: N4 probe of the audit (`{Lx: 7, g2: 4, m: 0.1}` → stage 1 not runnable) | 30 s / 0.8 GiB |
| 3.0c | Clean stop (N2, tester 020 N3); no empty run folder; `first_stage`, `partial`, `--first-stage`; public hash helper instead of `replay._sha256_file` | `test_m3_fixes.TestCleanStop` (3), `.TestSmallRepairs.test_no_empty_run_folder_after_a_request_error_in_a_stage` | 20 s |
| 3.0d | N1 `encodings` (fetched/counted read from the family header `conventions` by a rule in `coverage_rules.json`); N5 stage-6 verdicts, both path bases, unresolved names listed; N6 margins and per-column slopes in the extrapolated answer; N7 `FamilyError` on a gate with more than two qubits; N8 stage 0 plans the local check; N9 increment computed as $N(L_x+1)-N(L_x)$; N12 generator hash includes `encoding.py`, `G2` in the ledger record (**A2 rulings, §7**: as the sibling fields `generator_sources` and `script_constants`, because locked m2 tests fix `generator` and `parameters`); R2b code-path variables refused in a task `env` | `test_m3_fixes.TestReportNamesWhatWasUsed.test_encoding_recommended_fetched_and_counted`, `.TestStage6Verdicts` (2), `.TestSmallRepairs.test_a_task_may_not_change_where_python_finds_code`; unit tests for N6, N7, N8, N9, N12 | 40 s (gate L2 once) |
| 3.0e | Median check (§7 P1): `recommend()` reports `median_check {n_checked, n_consistent, inconsistent}`; pipeline stage 1 is `FAILED` when a real count file is inconsistent | unit tests; all 118 m2 tests still green | 60 s |
| 3.1 | Stage 8 (§3.1) | `test_m3_vendor` (14) | measured: slowest test 71 to 82 s (all 28 IBM circuits); 255 MiB. After A2 `TestStage8.test_ibm_request` costs 7 s instead of 84 s (the pipeline's default compiles two circuits) |
| 3.2 | Stage 9 (§3.2) | `test_m3_noise` (6 as first locked; built by Builder B before A1) | 10 s |
| 3.2b | **A1**: `engine/stages/noise.py` writes `not_fetched` (§3.2 rules 1–4); the module text and `tests/unit/test_noise.py` say the same | `test_m3_noise` (7): the two red ones are `TestFreeze.test_file_is_a_dated_copy_with_sources` and `.test_not_fetched_follows_the_remarks_of_the_source_file`; the other five stay green | under 5 s of CPU, 40 MiB (measured: 0.07–0.9 s per test) |
| 3.3 | Stage 10 (§3.3) | `test_m3_sim` (8) | corrected by A2 (§2 row 12): measured 60 to 74 s for the two tests that run two tasks at $N=60$, 36 s for one task at $N=60$, 51 to 56 s at $N=200$; process tree 899 to 905 MiB of the 1024 MiB limit |
| 3.4 | Stage 11 (§3.4) | `test_m3_dryrun.TestWithoutSignature` (4), `.TestWithATestSignature` (1) | 20 s |
| 3.5 | Stage 12 (§3.5) | `test_m3_analysis` (4), `test_m3_dryrun.TestAfterStage11` (1) | 40 s / 130 MiB |
| 3.6 | Stage 13 (§3.5), coverage stage 13 `runnable` | `test_m3_page.TestPage` (4), `.TestVerifier` (1), **A1**: `.TestNoiseSourcesOnThePage` (1; needs 3.2b); `.TestOwnChecker` (2) is green already | 45 s (the A1 test runs stage 9 and the page writer only; stage 9 alone measured 0.9 s of CPU, the page writer is not built yet) |
| 3.7a | **A2**, Builder A (`engine/pipeline.py`, `conductor.py`): the run options of §3.0 — `REBUILD_RULES`, `rebuild`, `sim_shots`, checked first; `checks` in the context and the report; `parameters` in the `pipeline.run` record; `--rebuild`, `--sim-shots` | `test_m3_pipeline.TestWholePipeline.test_bad_check_sizes_are_refused_before_anything_is_written`; unit tests of the two options | 0.1 s |
| 3.7b | **A2**, Builder B (`engine/stages/vendor.py`, `simulate.py`, `page.py`): `select_ids`; stage 8 compiles the selected circuits again and reports `selection`; `PIPELINE_SHOTS = 20`, stage 10 uses `context["checks"]["sim_shots"]`; the page shows the options and the corrected sentence of stage 10 (§3.5). Unit tests that assumed "all 28" or "200 shots" in the pipeline are brought in line (unit tests are the builders' own) | `test_m3_pipeline.TestWholePipeline.test_check_sizes_are_options_of_the_run_and_are_recorded`, `.test_command_line`; `test_m3_sim.TestStage10.test_ibm_request`; still green: `test_m3_vendor.TestStage8` (4), `test_m3_sim.TestStoredSample` (2), `test_m3_page` (8) | 5 s, 6 s, 31 to 45 s; 7 s, 51 to 56 s |
| 3.7 | Whole pipeline, command line; then the milestone gate | `test_m3_pipeline.TestWholePipeline` (6); after 3.7a and 3.7b the one still to turn green is `.test_ibm_request_from_stage_0_to_13` | whole-pipeline test 78 s measured (budget 75 to 88 s, limit 120 s); the six together about 95 s |

Deliberately slow tests (still inside the 2-minute, 1 GiB rule; run at every step that touches them and at the gate), with the CPU measured on the shared machine (A2): `test_m3_vendor.TestRebuild.test_ibm_route_reproduces_all_28_stored_circuits` (71 to 82 s), `test_m3_pipeline.TestWholePipeline.test_ibm_request_from_stage_0_to_13` (78 s against the prototype; killed at 120 s before A2), `test_m3_sim.TestSeedsAndCallSize.test_same_seed_same_counts_and_the_halves_add_up` and `.test_neighbouring_seed_moves_at_most_one_shot` (60 to 74 s). No memory-kill test is added in M3. Gate order as in the global rules: tester `full` (m1 + m2 + m3 = **338** acceptance tests after A2; 336 after A1, 334 before; unit tests, `acceptance-check`) → auditor → benchmark → tag `milestone-3`.

## 6. Acceptance tests and tolerances

| Check | Tolerance | Why this number |
|---|---|---|
| Stored circuit files; QASM gate recount; package hashes | exact | SHA-256 and whole numbers |
| Rebuild: `cz`, `depth`, `n_delays`, `ops`, qubit lists and maps | exact | whole numbers; measured equal for 28 of 28 circuits at 1 and 2 threads |
| Rebuild: `T_s`, `scheduled_duration_s` | Equal rule, $10^{-9}$ relative | sums of gate durations in units of $4\,$ns; rounding of a sum of $\sim10^3$ terms is $\lesssim10^{-13}$ relative, a real change is one gate, $\ge10^{-3}$ relative |
| Aer, same machine, same seed and call size | every count equal | deterministic generator; measured |
| Call-size identity | distance $0$ | whole numbers; measured $200+200=400$ |
| Neighbouring seeds | distance $\le2$ | one shot leaves, one enters (§3.3) |
| Stored sample vs this machine, $N=200$ | $n_{\rm shared}\ge0.8N=160$, and larger than against the three other stored seeds | same simulation: measured fraction of differing shots $e=0.04$, expectation $192$, standard deviation $\sqrt{Ne(1-e)}=2.8$, so 160 is 11 deviations below. Other simulation: measured 115, 117, 132 shared shots, deviation about 7, so 160 is 4 deviations above the largest |
| Caller's peak memory with the cache | $<256$ MiB | 790 MiB when built in the caller, about 100 MiB after, tens of MiB when only read: a factor 3 from one side, more than 2 from the other |
| Analysis re-run | Equal and Exact | measured in m1 (ledger seq 5–7, 9–12) |
| Noise file | byte-identical on repeat | canonical JSON, date from the source |
| Noise file, `sources` (A1) | every text equal to the source file, remark included | a copy; the stage has no reason to change a character |
| Noise file, `accessed` (A1; was: a date and nothing else) | starts with `YYYY-MM-DD`; refused otherwise | owner decision of 2026-12-14: two real sources carry a remark after the date, so "date only" and "copied word for word" could not both hold. This is the only assertion of M3 that became less strict, and the remark it now lets through is listed (next row) |
| Noise file, `not_fetched` (A1) | list equal to the sorted keys with a non-empty remark, worked out by the test from the source file; equal also on made-up files (all remarks removed → `[]`; remarks added to two other sources → those two) | whole texts, no rounding; the made-up files exclude a list typed in for today's two sources (probe: 6 of 6 wrong versions caught) |
| Page, sources not read directly (A1) | text equality of the quoted key and of the quoted `accessed` | the copied-text rule of the page, unchanged |
| Page numbers | text equality with `repr` / stated format | no rounding without a stated format; `.0f` is refused because it hides every digit |
| (A2) Circuits the pipeline compiles again | the list of names equal to the rule of §3.0 worked out by the test from the index file: `[first, last]` by default, the whole list in index order for `"all"` | names and whole numbers; the rule is tested on made-up names too, so typed names or a sorted list fail |
| (A2) Call size of the pipeline's stage 10 | equal to 20 by default and to the value asked for otherwise; the identity distance stays $0$ | whole numbers. 20 is enough for the identity because one changed shot is seen with probability $1-\sum_kp_k^2=0.998$ at any $N$ (§3.3); the bound that needs many shots ($n_{\rm shared}\ge160$ at $N=200$, row "Stored sample vs this machine") is unchanged and stays in its own test |
| (A2) Call-size identity at $N=200$ | distance $0$ (assertion added to the 200-shot test) | whole numbers; measured PASS on the built code (51.3 s). This makes the locked suite stricter than before A2 |
| (A2) CPU of one test | at most 120 s, unchanged | kickoff rule 4. A2 lowers the cost of the test, not the limit |

No tolerance of m1 or m2 is changed. Amendment A1 changes no number; it replaces one text pattern of m3 (`accessed`) as the rows above state. Amendment A2 changes no tolerance and removes no assertion: it fixes two sizes that the plan had left unstated (how many circuits, how many shots, in a pipeline run), adds the assertions of the four rows marked (A2), and says in the report, the ledger and the page how much a run checked.

## 7. Open notes: resolved or deferred

| Note | Decision |
|---|---|
| Audit N1, N2, N3, N4, N5, N6, N7, N8, N9, N12; tester 020 N3, N4(a); tester 021 N-a; R2b; request normalisation; exit codes; empty run folder; `lookup` without `evidence`; coverage cache | step 3.0 (table of §5) |
| **P1** (planner decision): locked `test_m2_encoding` fixture `made_up_clone` is internally inconsistent (median changed, per-seed values not) | The fixture is **not changed** and no locked test is weakened. `recommend()` only reports the check; the pipeline fails stage 1 on inconsistent real files. Reason: the locked tests call `recommend()` directly on the fixture and must keep passing; the check still protects every real run |
| Audit N10 (what the local check does not cover) | text only: METHODS §13 now states the two premises and the plaquette difference $0.5$ |
| Audit N11 (job-file time has no margin) | deferred to milestone 5 (first real cluster job); no job file is submitted before. The do-not-retry list forbids submitting an M2 job file as it is |
| Audit N13 (volatile pointers) | review rule, METHODS §1.2 unchanged; the auditor checks every new volatile pointer at the M3 gate |
| Parallel wave execution and core reservation (plan 002 §11.2) | deferred to milestone 5: every M3 task is seconds long; running them in parallel would add risk before the independence check and save under a minute |
| **C1** Qiskit conversion of the compressed family fetched at stage 3 (plan 002 §11.1 moved it to 3.1) | deferred to milestone 4. I did not locate a stored vendor-compiled set of the compressed 2x2 family to define "correct" against; the stored vendor sets are the structured circuits. Stage 8 states this in its result (`is_family_of_stage_3: false`) |
| Plaquette circuits (stages 3 and 5 for a plaquette request) | deferred; the request stops cleanly at stage 3 |
| **A2-a** (ruling, 2026-12-14). Builder A wrote the coupling of the local-check script into a separate field of the ledger record, `script_constants: {"G2": 4.0}`, not into `parameters` as row 3.0d said | **Ratified.** The locked m2 test `test_m2_localcheck.py::TestBeyondTheStoredSizes::test_2x7_passes_and_is_recorded` asserts `parameters == {"Lx": 7}`, so the plan's wording could not be built; that was a planner error (row 3.0d was written without reading that assertion). The separate field is also the more exact statement: `G2` is not an argument of the task, it is a constant of the script. What audit note N12 asked for is met: the value is in the ledger record. One condition, as a unit test of the builder (no locked test): after a run that produced a result file, the conductor compares `script_constants["G2"]` with the field `g2` the script wrote into its own result (Equal rule) and ends `FAILED` if they differ — the value in the ledger is read from the script text by a pattern, and this ties it to what actually ran |
| **A2-b** (ruling, 2026-12-14). Builder A added the hash of `engine/stages/encoding.py` to the coverage table as a sibling key `generator_sources: [{path, sha256}, …]` and left `generator` as it was | **Ratified.** The locked m2 test `test_m2_ladder.py`, `test_provenance_of_the_table`, asserts `table["generator"] == {path, sha256}` of `engine/coverage.py`; row 3.0d ("the generator hash includes `encoding.py`") could not be met inside that key. Conditions, both met by the built code as read on 2026-12-14 (`engine/coverage.py`, unit test `tests/unit/test_m3_audit_fixes.py`): `generator_sources` contains `engine/coverage.py` with the same hash as `generator`, and the list comes from the one constant that the cache key of §3.6 also hashes, so table and cache key cannot name different files |
| **A2-c** (note for the auditor) | The page sentence of stage 10 said the sample is compared with the stored sample; the stage compares settings and checks the identity only (§3.5, step 3.7b). The simulator child's peak at $N=200$ is 880 to 920 MiB, not the 815 MiB this plan stated; the limit of 1024 MiB holds with about 12 % to spare and is not changed |

## 8. Decisions for the owner (defaults used; say so if any should change)

| # | Default used in this plan |
|---|---|
| D1 | No signing key exists yet: every task needing a signature stays `REFUSED`; stage 11 ends `PREPARED`. |
| D2 | Stage 11's signed path is tested only with a test key generated inside `scratch/m3-tests/…` (`ssh-keygen -f <file there>`); `~/.ssh` and `owner/` are never touched. |
| D3 | `pytket` is not installed, so the Quantinuum compiler step cannot be re-run; only the stored files and the Qiskit step are checked. Installing it would need a new environment inside the project and a download — not done without your word. |
| D4 | One vendor per request (field `vendor`); a request without it ends after stage 7 as in milestone 2. |
| D5 | Untracked source content (plan 001 §11.2) is left out. |
| D6 | L5 is not run (no graphics card use). |
| D7 | IonQ answers "not covered yet". |
| D8 | No long run of plan 001 §8 is started. |
| D9 | Stages 12–13 analyse the **stored** counts of the device run of 2026-10-02 and say so on the page; they are not a new hardware result. |
| D10 | The registered spend cap of the dry-run task is `cap_s` of the stored shot plan (the cap of the 2026-10-02 run). Please confirm or replace it before you ever sign this task. |
| D11 | The clones are not refreshed (both sources moved; nothing a rule reads changed). |
| D12 | (A2) A pipeline run checks by default two of the 28 vendor circuits and draws 20 shots; the report, the ledger and the page say so. The full sizes are locked in their own tests. A run of the whole pipeline at full size in one command (`conductor.py run … --rebuild all --sim-shots 200`) costs about 190 s of CPU; every task in it stays under its own registered limit, but as one command it is above the 2 minutes of kickoff rule 4, so no agent runs it without your word. Say so if you want the defaults larger, or want that run done once. |

## 9. Do-not-retry list (additions to plans 001 §9 and 002 §9)

- A thread-count change as the negative control of stage 8 at 2x2: measured equal (Quantinuum route 1, 2, 3 threads; IBM route 1, 2 threads) and documented as such by Qiskit [Q1].
- Expecting the stored laptop Aer samples to be reproduced bit for bit on the desktop (4 % of the shots differ).
- `scripts/laptop_L4_aer_noise.py` as a repeatable task: its shot number adapts to the timing.
- Any task whose command is `h0_submit.py` or `quantinuum_submit.py`, with or without `--dry-run` (the source dry run took 1209 s and imports the vendor client).
- Building the coverage table inside a process that also starts the Aer child (790 + 815 MiB).
- Making `m` required for ladder requests (breaks locked m2 request tests); record the mass instead.
- Changing the locked `made_up_clone` fixture.
- (A1) "Cleaning" a source on the way into the noise file: cutting the remark off `accessed`, or rewriting it. The copy is word for word; the remark is what tells the reader the source was not read.
- (A1) Typing the keys `gambetta2025` / `aq64_news`, or matching the words "not fetched", to fill `not_fetched`: the list follows from "any text after the date" (a locked test uses made-up remarks without those words).
- (A1) Fetching the two pages now to "repair" the sources: stage 9 never uses the network (kickoff rule 6), and the clone is read-only.
- Submitting a job file of milestone 2 as it is (N11).
- (A2) Raising the 2-minute limit for the whole-pipeline test, marking it slow or skipping it, or keeping the full sizes as the pipeline's defaults and passing small values only inside the test.
- (A2) Putting `rebuild` or `sim_shots` into the request: the same physics request would get two hashes, and the locked request tests fix the set of fields.
- (A2) Typing circuit names for the default selection, sorting the names, or letting the default depend on the vendor ("all" for Quantinuum because it is cheap): one rule, the index order.
- (A2) Writing `G2` into `parameters` of the local-check record, or changing `table["generator"]` (locked m2 tests; rulings A2-a, A2-b).
- (A2) Estimating the simulator's cost as "5.5 s + 0.065 s per shot": the three calls cost about 23 s before the first shot.
- (A2) Speeding the simulator task up by building one simulator for the three calls and giving the seed to `run`. The planner measured it (same counts, 5.2 s less at $N=20$), but the source script builds one simulator per call with the seed in the constructor, and the task follows the source. Not without a new planner decision.

## 10. Risks and stop conditions

- The Aer child measured 815 MiB at 60 shots; the test limit is 1 GiB for the whole process tree. If the tester sees a memory kill in `test_m3_sim` on an idle machine, **stop and ask the owner**; do not raise the limit and do not skip the test.
- If the Aer identity of §3.3 fails on this machine (it is an observed, undocumented property), stop: the planner must replace the call-size rule; do not loosen the check.
- If the IBM rebuild is `DIFFERENT` for a circuit, the builder names the field; if the cause is not found in one attempt, escalate to the fixer (physics check rule).
- If the whole-pipeline test exceeds 2 minutes of CPU on an idle machine, report the per-stage times; the planner will split it, the limit is not raised. (This fired on 2026-12-14 and gave amendment A2.) **After A2:** the test is expected at 75 to 88 s. If the tester measures more than 105 s twice, or it is killed again, with the defaults of §3.0 in place: stop, report the CPU per stage (a probe of the kind of `scratch/builder/m3a/stage_times.py`) and the load of cores 6 to 9 at that time, and call the planner; the prepared answer is the split into stages 0–7 and 8–13 (§3.0, "Rejected"). Do not shrink a default, drop an assertion or rerun until it passes.
- (A2) The simulator child peaks at 880 to 920 MiB at $N=200$ (this plan said 815 MiB). The first bullet of this section stands unchanged: a memory kill in `test_m3_sim` on an idle machine is a stop, not a reason to raise the limit.
- Any agent that finds itself about to contact a vendor, read an `account_check*` file, write outside the project or touch `~/.ssh`: stop.
- Stop and ask when any locked test seems wrong; never edit `tests/acceptance/`. (This is how amendment A1 came about: builder → coordinator → owner → planner.)
- (A1) If a later refresh of the clone brings a source whose `accessed` has another form (for example a date followed directly by a comma), stage 9 refuses it loudly. Do not relax the pattern in the code: ask the planner.

## 11. Changes to plan 001 for later milestones

1. Row 3.1's done-check "one thread count changed → different" is replaced by §3.1 of this plan.
2. The conversion of a fetched compressed family to vendor circuits (C1) moves to milestone 4.
3. Parallel waves and the job-file time margin (N11) move to milestone 5.

## 12. Commands

```
/usr/bin/python3 -I -B conductor.py test2m --start-dir tests/acceptance/m3 <module.Class.method> ...
/usr/bin/python3 -I -B conductor.py run <request.json> [--first-stage N] [--stop-after N] [--rebuild first_last|all] [--sim-shots N]
~/miniforge3/envs/coding/bin/python -B -m pytest -p no:cacheprovider --collect-only -q tests/acceptance
```
All on the cores of `config/resources.json`, nice 10. Before the first step the coordinator runs `~/.claude/bin/acceptance-lock "prompts/003-m3-plan.md"` (again after amendment A1, and again after amendment A2, before step 3.7a).

## Appendix A — acceptance test ids of milestone 3 (75 after amendment A2; 73 after A1; 71 as first locked)

Written as `file::Class::method`; with the wrapper the id is `module.Class.method`. Generated from `pytest --collect-only` on 2026-12-14; the two ids marked (A1) were added the same day by amendment A1, the two marked (A2) by amendment A2. Tests whose text A2 changed without a new id: `test_m3_pipeline.py::TestWholePipeline::test_ibm_request_from_stage_0_to_13` and `::test_command_line`, `test_m3_sim.py::TestStage10::test_ibm_request` and `::TestStoredSample::test_counts_agree_with_the_stored_sample_statistically`.

**`tests/acceptance/m3/test_m3_analysis.py`** (4)

- `tests/acceptance/m3/test_m3_analysis.py::TestStage12::test_headline_numbers_point_into_the_result_files`
- `tests/acceptance/m3/test_m3_analysis.py::TestStage12::test_quantinuum_has_no_counts`
- `tests/acceptance/m3/test_m3_analysis.py::TestStage12::test_stored_analyses_are_reproduced_equal_and_exact`
- `tests/acceptance/m3/test_m3_analysis.py::TestStage12::test_the_counts_analysed_are_the_stored_device_counts`

**`tests/acceptance/m3/test_m3_cache.py`** (6)

- `tests/acceptance/m3/test_m3_cache.py::TestCoverageCache::test_a_changed_input_file_changes_the_key`
- `tests/acceptance/m3/test_m3_cache.py::TestCoverageCache::test_a_damaged_cache_file_is_not_trusted`
- `tests/acceptance/m3/test_m3_cache.py::TestCoverageCache::test_a_hit_returns_the_table_that_generate_builds`
- `tests/acceptance/m3/test_m3_cache.py::TestCoverageCache::test_generate_never_reads_the_cache`
- `tests/acceptance/m3/test_m3_cache.py::TestCoverageCache::test_the_caller_never_holds_the_build_peak`
- `tests/acceptance/m3/test_m3_cache.py::TestCoverageCache::test_the_pipeline_uses_the_cache`

**`tests/acceptance/m3/test_m3_dryrun.py`** (6)

- `tests/acceptance/m3/test_m3_dryrun.py::TestWithoutSignature::test_a_signature_by_another_key_or_for_another_task_changes_nothing`
- `tests/acceptance/m3/test_m3_dryrun.py::TestWithoutSignature::test_package_is_a_copy_of_the_stored_plan`
- `tests/acceptance/m3/test_m3_dryrun.py::TestWithoutSignature::test_prepared_and_refused`
- `tests/acceptance/m3/test_m3_dryrun.py::TestWithoutSignature::test_the_task_is_a_paid_task_that_cannot_submit`
- `tests/acceptance/m3/test_m3_dryrun.py::TestWithATestSignature::test_signed_dry_run_passes_the_guard_and_still_submits_nothing`
- `tests/acceptance/m3/test_m3_dryrun.py::TestAfterStage11::test_the_pipeline_goes_on_with_the_stored_counts_and_says_so`

**`tests/acceptance/m3/test_m3_fixes.py`** (16)

- `tests/acceptance/m3/test_m3_fixes.py::TestRequestNumbers::test_command_line_exit_codes`
- `tests/acceptance/m3/test_m3_fixes.py::TestRequestNumbers::test_minus_zero_is_zero`
- `tests/acceptance/m3/test_m3_fixes.py::TestRequestNumbers::test_values_outside_the_physics_are_errors`
- `tests/acceptance/m3/test_m3_fixes.py::TestRequestNumbers::test_whole_numbers_and_decimal_numbers_are_one_request`
- `tests/acceptance/m3/test_m3_fixes.py::TestVendorField::test_a_vendor_nobody_stored_circuits_for_is_not_covered_yet`
- `tests/acceptance/m3/test_m3_fixes.py::TestVendorField::test_vendor_is_optional_text_without_a_default`
- `tests/acceptance/m3/test_m3_fixes.py::TestCleanStop::test_command_line_exit_code_of_a_clean_stop_is_zero`
- `tests/acceptance/m3/test_m3_fixes.py::TestCleanStop::test_ladder_without_registered_gates`
- `tests/acceptance/m3/test_m3_fixes.py::TestCleanStop::test_plaquette`
- `tests/acceptance/m3/test_m3_fixes.py::TestReportNamesWhatWasUsed::test_encoding_recommended_fetched_and_counted`
- `tests/acceptance/m3/test_m3_fixes.py::TestReportNamesWhatWasUsed::test_mass_used_is_recorded`
- `tests/acceptance/m3/test_m3_fixes.py::TestStage6Verdicts::test_stage_6_states_the_verdict_of_every_file`
- `tests/acceptance/m3/test_m3_fixes.py::TestStage6Verdicts::test_verdict_rule`
- `tests/acceptance/m3/test_m3_fixes.py::TestSmallRepairs::test_a_task_may_not_change_where_python_finds_code`
- `tests/acceptance/m3/test_m3_fixes.py::TestSmallRepairs::test_lookup_reads_a_table_whose_stage_has_no_evidence_list`
- `tests/acceptance/m3/test_m3_fixes.py::TestSmallRepairs::test_no_empty_run_folder_after_a_request_error_in_a_stage`

**`tests/acceptance/m3/test_m3_noise.py`** (7)

- `tests/acceptance/m3/test_m3_noise.py::TestFreeze::test_a_file_without_sources_is_refused`
- `tests/acceptance/m3/test_m3_noise.py::TestFreeze::test_file_is_a_dated_copy_with_sources`
- `tests/acceptance/m3/test_m3_noise.py::TestFreeze::test_freezing_twice_gives_the_same_bytes`
- `tests/acceptance/m3/test_m3_noise.py::TestFreeze::test_ibm_file_names_the_calibration_record_of_the_simulation`
- `tests/acceptance/m3/test_m3_noise.py::TestFreeze::test_not_fetched_follows_the_remarks_of_the_source_file` (A1)
- `tests/acceptance/m3/test_m3_noise.py::TestFreeze::test_the_stage_cannot_reach_the_network`
- `tests/acceptance/m3/test_m3_noise.py::TestStage9::test_noise_file_of_the_request_is_frozen_and_recorded`

**`tests/acceptance/m3/test_m3_page.py`** (8)

- `tests/acceptance/m3/test_m3_page.py::TestPage::test_every_number_is_found_in_the_file_named_beside_it`
- `tests/acceptance/m3/test_m3_page.py::TestPage::test_headlines_of_the_analysis_are_on_the_page`
- `tests/acceptance/m3/test_m3_page.py::TestPage::test_page_is_one_file_that_can_be_explored`
- `tests/acceptance/m3/test_m3_page.py::TestPage::test_same_run_same_page`
- `tests/acceptance/m3/test_m3_page.py::TestNoiseSourcesOnThePage::test_sources_that_were_not_read_directly_are_named` (A1)
- `tests/acceptance/m3/test_m3_page.py::TestVerifier::test_bad_pages_are_refused`
- `tests/acceptance/m3/test_m3_page.py::TestOwnChecker::test_format_rule`
- `tests/acceptance/m3/test_m3_page.py::TestOwnChecker::test_good_and_bad_pages`

**`tests/acceptance/m3/test_m3_pipeline.py`** (6)

- `tests/acceptance/m3/test_m3_pipeline.py::TestWholePipeline::test_bad_check_sizes_are_refused_before_anything_is_written` (A2)
- `tests/acceptance/m3/test_m3_pipeline.py::TestWholePipeline::test_check_sizes_are_options_of_the_run_and_are_recorded` (A2)
- `tests/acceptance/m3/test_m3_pipeline.py::TestWholePipeline::test_command_line`
- `tests/acceptance/m3/test_m3_pipeline.py::TestWholePipeline::test_first_stage_rules`
- `tests/acceptance/m3/test_m3_pipeline.py::TestWholePipeline::test_ibm_request_from_stage_0_to_13`
- `tests/acceptance/m3/test_m3_pipeline.py::TestWholePipeline::test_request_without_a_vendor_ends_as_in_milestone_2_and_says_what_to_add`

**`tests/acceptance/m3/test_m3_sim.py`** (8)

- `tests/acceptance/m3/test_m3_sim.py::TestSeedsAndCallSize::test_identity_rule_itself`
- `tests/acceptance/m3/test_m3_sim.py::TestSeedsAndCallSize::test_neighbouring_seed_moves_at_most_one_shot`
- `tests/acceptance/m3/test_m3_sim.py::TestSeedsAndCallSize::test_odd_or_tiny_call_sizes_are_refused`
- `tests/acceptance/m3/test_m3_sim.py::TestSeedsAndCallSize::test_same_seed_same_counts_and_the_halves_add_up`
- `tests/acceptance/m3/test_m3_sim.py::TestStoredSample::test_counts_agree_with_the_stored_sample_statistically`
- `tests/acceptance/m3/test_m3_sim.py::TestStoredSample::test_settings_equal_the_stored_sample`
- `tests/acceptance/m3/test_m3_sim.py::TestStage10::test_ibm_request`
- `tests/acceptance/m3/test_m3_sim.py::TestStage10::test_quantinuum_request_stops_cleanly`

**`tests/acceptance/m3/test_m3_vendor.py`** (14)

- `tests/acceptance/m3/test_m3_vendor.py::TestStoredFiles::test_a_changed_circuit_file_is_found`
- `tests/acceptance/m3/test_m3_vendor.py::TestStoredFiles::test_a_missing_set_is_an_error_not_an_empty_success`
- `tests/acceptance/m3/test_m3_vendor.py::TestStoredFiles::test_every_stored_file_has_the_hash_its_manifest_states`
- `tests/acceptance/m3/test_m3_vendor.py::TestStoredFiles::test_files_named_in_the_result_are_the_stored_ones`
- `tests/acceptance/m3/test_m3_vendor.py::TestCompareRule::test_whole_numbers_exactly_decimal_numbers_by_the_equal_rule`
- `tests/acceptance/m3/test_m3_vendor.py::TestRebuild::test_another_optimisation_level_is_found_different`
- `tests/acceptance/m3/test_m3_vendor.py::TestRebuild::test_ibm_route_reproduces_a_stored_circuit`
- `tests/acceptance/m3/test_m3_vendor.py::TestRebuild::test_ibm_route_reproduces_all_28_stored_circuits`
- `tests/acceptance/m3/test_m3_vendor.py::TestRebuild::test_quantinuum_compile_step_reproduces_every_stored_circuit`
- `tests/acceptance/m3/test_m3_vendor.py::TestRebuild::test_thread_count_does_not_change_the_compiled_circuits`
- `tests/acceptance/m3/test_m3_vendor.py::TestStage8::test_a_request_without_a_vendor_stops_before_stage_8`
- `tests/acceptance/m3/test_m3_vendor.py::TestStage8::test_ibm_request`
- `tests/acceptance/m3/test_m3_vendor.py::TestStage8::test_ionq_is_not_covered_yet`
- `tests/acceptance/m3/test_m3_vendor.py::TestStage8::test_quantinuum_request`
