# Audit 004: milestone 3 gate, step 2 of 4 (physics and numerics review)

- Date: 2026-12-14
- Git: audited range `milestone-2` (`ca165fa`) .. `75bb6fb`. HEAD at writing is `0e6951e`; the only change after `75bb6fb` is one line of `notes/STATUS.md`.
- Plan in force: `prompts/003-m3-plan.md` with amendments A1 and A2. Acceptance: `acceptance-v5`. Methods: `docs/METHODS.md` §14–§20.
- Related: `reports/tests/023-m3-gate-full.md` (gate step 1, PASS), `reports/tests/022-m3-steps-3-0-to-3-6.md`, `reports/research/004-m3-plan.md`, `reports/audits/003-m2-milestone-audit.md`.
- Auditor: read-only, except this report and `scratch/auditor/m3/` (probe scripts and their outputs). Nothing under `private/` was opened, listed or searched.

## Verdict

**PASS WITH NOTES.** There are no blocking issues. The six new stages do what the plan and METHODS say, and the numbers I re-derived agree with the plan. Each of the four main notes is about a check that is **weaker than the words describing it**, not about a wrong result today:

- **N1.** The stage-8 rebuild compares manifest summary fields. It does not compare the circuits themselves.
- **N2.** The stage-10 "settings" comparison is computed but never used in the verdict.
- **N3.** A damaged stored circuit set ends as a clean `STOPPED` with exit code 0.
- **N4.** The noise file leaves out the definitions of the numbers it freezes.

The memory margin of the whole-pipeline test (tester N-G1) is a reliability risk. It is not a physics risk, and I do not block on it (N5).

## 1. What was checked, and how

- **Orientation and reading.** Graphify orientation: `graphify query` on the stage-8 rebuild and the stage-10 split identity. Then I read every new stage module, the three project scripts, the three new registry files and `stage_tasks.json`. I also read the diffs of `pipeline.py`, `coverage.py` (cache and filters), `encoding.py`, `families.py`, `jobs.py`, `localcheck.py`, `request.py`, `registry.py`, `replay.py` and `conductor.py`.
- **Source scripts.** I read the scripts that the stages claim to follow, in the read-only clone:
  - `scripts/h0_compare_prep.py`
  - `scripts/gate_H0_model.py`: `chunk_seed`, `sample_chunk`
  - `scripts/gate_H0P.py`: `schedule_circuit`, `SCHEDULE_SEED`
- **Stored files.** I read the stored IBM and Quantinuum manifests and indexes, the noise source files, the shot plan, and the headline values against `data/references.json`.
- **Probes I ran myself** (cores 7–9, `nice -n 10`, MemAvailable 17 GiB, each probe under 1 GiB and under 30 s of CPU): see §4.

## 2. Checklist

| Item | Verdict | Where / evidence |
|---|---|---|
| Equations in code match METHODS term by term | OK with notes | The split identity (`simulate.py:36-43`) is exactly METHODS §16. The Equal rule for `T_s` and `scheduled_duration_s` (`vendor.py:209-213`) calls `compare.numbers_equal` (METHODS §1). The `not_fetched` rule (`noise.py:124`) is exactly METHODS §15. The page format rule (`page.py:95-104`) is exactly METHODS §19. `n_zz` also counts `ZZ` lines (`vendor.py:35`): this is more complete than METHODS §14 ("RZZ"), and matches the manifest's $n_{zz}=n_{zzphase}+n_{zzmax}$. **N1** covers what the rebuild compares. |
| Time-evolution sign / ordering | N/A | M3 adds no time evolution. Circuits are compiled again or simulated by the source's own code. |
| Basis, index conventions, endianness | OK | Count tables are compared key by key as Qiskit strings, with no reordering (`simulate.py:42`). `measurement_map_clbit_to_physical` is compared exactly, after a JSON round trip, on both sides (`vendor_rebuild.py:41-43,68`). |
| Truncation / sizes consistent with the plan | OK | `rebuild="first_last"` (2 of 28) and `sim_shots=20` are recorded in the report, the ledger and the page. The full sizes are locked in their own tests (plan §3.0 table). `MAX_SHOTS=600` costs about $23+0.05\cdot1200\approx83$ s against a 110 s task limit (see N8). |
| Normalisation; real expectation values | N/A | No expectation values are computed in M3. Count totals are checked: $\sum_k c_k=N$ (`simulate.py:85`). |
| Precision (float64 reference) | OK | Everything is standard-library Python floats (double precision). No GPU and no float32. |
| Randomness: seeds fixed and recorded; statistics | OK | The seed comes from the stored `seed_base`, 11 (`simulate.py:46-58`). Ledger `parameters` is exactly `{seed, shots}`. The schedule seed is 7 and the compile seed is 7, both recorded. The cross-machine bound has a stated, re-derived statistical basis (§4). |
| Tests exercise the production path | OK | The acceptance tests call `vendor.rebuild_check`, `simulate.sample_check` and `pipeline.run` directly. The whole-pipeline test runs one `pipeline.run`. No duplicate implementation was found. |
| Tolerances not loosened vs m1/m2 | OK | `git diff milestone-2..75bb6fb --stat` shows nothing under `tests/acceptance/m1`, `tests/acceptance/m2`, `engine/compare.py`, `engine/limits.py` or `engine/guards.py`. The only relaxed assertion (A1, `accessed`) is documented and paid for by `not_fetched`. |
| No hard-coded expected numbers in source | OK with note | Stage 12 headlines are (file, pointer) pairs, never values (`analysis.py:25-40`). `max_spend` is checked against `cap_s` at run time (`hardware.py:104-106`). The script writes `"schedule": "asap"` as a typed text and compares it with the stored `"asap"`, so that comparison checks nothing (`aer_split.py:54`, N7). |
| Provenance: commit, parameters, seed, threads, input hashes | OK with note | The rebuild record has `parameters` (vendor, Lx, seed, level, ids), `threads` including `RAYON_NUM_THREADS`, the hashes of the manifests in `compared_with`, and `inputs` through `run_task_in_scratch`. The simulator record has `{seed, shots}`, `threads` and `inputs`, including the calibration record hash. The `pipeline.run` record has `parameters == checks` and `mass_used`. The stage-11 record has no `threads` field (`hardware.py:184-191`; N9, trivial). |
| Stage 8 compares against the stored manifests | ISSUE (non-blocking) | **N1**, `vendor.py:32-34,216-239`; `page.py:68-70` |
| Stage 8 Equal rule at $10^{-9}$ relative | OK | §4 (c) |
| Stage 8 `first_last` deterministic and honestly reported | OK | `vendor.py:264-277` uses the index order and types no names. The result carries `selection = {rule, n_selected, n_available}` and its `why` reads "rule first_last: 2 of 28 step circuits compiled again; 2 of 2 rebuilt equal" (tester's run). |
| Stage 8 `not_checked` (pytket) stated | OK | `vendor.py:36-44`. The IBM text is inaccurate, see N1. |
| Stage 9: values copied, `not_fetched`, unsourced, no network | OK with note | Probe §4 (d): `devices`, `sources` and `model_inputs` are exactly equal to the source files for all three vendors. `not_fetched` is `["gambetta2025"]`, `[]`, `["aq64_news"]`. No network import anywhere in `engine/` or the scripts. **N4**: definitions and assumption labels are dropped. |
| Stage 10: identity logic, observed-not-documented label, bound, CPU / one thread / record pinned, H0_model Equal | OK with notes | §4 (a, b). **N2**: the settings are not part of the verdict. **N7**: threads and schedule are reported from the environment and a typed text, not read from the simulator. |
| Stage 10 memory (tester N-G1) | ISSUE (non-blocking) | **N5** |
| Stage 11: cannot submit; `max_spend` = `cap_s`; REFUSED without signature; `prepared_not_run` | OK | No vendor or network import. Submit scripts never appear as a command (grep). `max_spend` 46 equals `cap_s` 46 (stored shot plan), unit qpu-seconds. The guard raises `PaidTaskError`, so the ledger says `REFUSED` and the stage says `PREPARED` (`hardware.py:207-212`). `remaining_s` and `account_check` are not copied (`hardware.py:32-33`). |
| Stage 12: Equal **and** Exact; headlines real; "stored counts" stated | OK with note | `analysis.py:139-144` requires both. Headline values re-read: $E_0(B{=}0)=-3.6407665507263425$ and $E_0(B{=}1)=-1.8615880345350209$ equal `data/references.json` (`2x2|g2=4.0|2B=0`, `2B=2`). The decoder acceptance equals $\mathrm{dim}/2^{12}$ ($38/4096$, $20/4096$). See N6. |
| Stage 13: every number traced, formats, no hidden digits, no over-claim | OK with notes | Number elements use `repr` or an allowed format only, and `.0f` is refused (`page.py:95-104`). `verify` re-reads every span. The stage-8 and stage-10 prose claims more than the checks do (N1, N2). The "2 of 28" wording is honest. |
| Step 3.0 fixes and audit-003 N1–N13 | OK | See §5 |
| Volatile pointers added in M3 | OK | There are three, all `/cpu_seconds`, all on verifier outputs whose reference is never read (`m3_vendor.json`, `m3_sim.json`). The dry run has none. No older volatile list changed. |

## 3. Issues (all NON-BLOCKING)

### N1. Stage 8 "rebuilt equal" compares manifest summary fields, not the circuits; the IBM `not_checked` text and the page prose say more than is checked

**Where:**
- `engine/stages/vendor.py:32-34` (field list) and `:216-239` (`compare_rebuild`).
- `engine/stages/vendor.py:41-43`: the IBM text in `NOT_CHECKED`.
- `projects/su2qc-skqd/scripts/vendor_rebuild.py:35-36,68`.
- `engine/stages/page.py:68-70`, which says the stage "asks whether the same compiler settings give the same circuits".

**What the source uses as "identical".** The source's own comparison, `scripts/h0_compare_prep.py` (`compare`), counts a circuit as identical only if all of these hold:

$$\texttt{QuantumCircuit.\_\_eq\_\_}(q_a,q_b)\ \wedge\ \mathrm{count\_ops}_a=\mathrm{count\_ops}_b\ \wedge\ \mathrm{final\_index\_layout}_a=\mathrm{final\_index\_layout}_b\ \wedge\ \text{manifest fields}.$$

Plan §3.1 and METHODS §14 say "fields of `scripts/h0_compare_prep.py` plus `ops`, `n_delays`". The code takes only the manifest fields. It drops the circuit equality, which is the check that sees gate order, rotation angles and where the delays sit.

**What the stage compares instead:**
- IBM: `cz`, `depth`, `n_delays`, `ops`, the qubit lists and maps, and two durations.
- Quantinuum: only the gate-count table `ops` of the Qiskit step. The stored `transpile.global_phase` (for example $0.8357604851206188$ for `B0_ref06_k1`) is a cheap fingerprint of the angles, and it is not compared.

**Failure scenario.** Suppose a change in the source route moves dynamical-decoupling delays between qubits, or between positions, while keeping their number and total length. Or suppose it changes a rotation angle. The gate counts and depth stay the same, so the stage would still say EQUAL as long as the qubit lists, maps and both durations are unchanged too. In my probe (§4 e), exchanging the durations of two delays on different qubits left `count_ops` and depth unchanged ($1313=1313$), while `QuantumCircuit.__eq__` turned False. I did not check `T_s` and `scheduled_duration_s` for that altered circuit. This is a possibility, not a demonstrated false EQUAL.

**Today's result is right.** My probe rebuilt `B0_ref06_k1` through the production `rebuild_check` and loaded both circuits. The result is:

$$\texttt{QuantumCircuit.\_\_eq\_\_}=\text{True},\quad \mathrm{count\_ops}\ \text{equal},\quad \mathrm{final\_index\_layout}\ \text{equal}.$$

The uncompressed QPY bytes differ (191071 bytes each, likely the QPY header). So the stronger check passes and is affordable.

**Suggested minimal fix (planner decides, because it touches the plan's field list).**
- The script loads the stored QPY of each selected circuit. That is a circuit file, not a manifest, so the rule "never reads a stored manifest" holds. The script writes `circuit_equal_stored: true|false`, `final_index_layout` of both circuits, and (Quantinuum) `global_phase`. The conductor then requires `circuit_equal_stored` and compares `global_phase` with the stored value by the Equal rule.
- Until then, correct the IBM `not_checked` text ("QuantumCircuit equality of `h0_compare_prep.py` is not checked") and the page prose ("asks whether the same settings give the same gate counts, layout and durations").
- Test: a made-up rebuilt output with one changed delay or angle must end DIFFERENT.

### N2. Stage 10: the settings comparison is computed but never decides; the page says the stage checks it

**Where:**
- `engine/stages/simulate.py:181-184`: the status comes from the identity only.
- `engine/stages/simulate.py:187-197`: `_settings_vs_stored` is documented as "information, not a verdict".
- `engine/stages/page.py:74-77`: "It checks … that the settings are the stored ones".
- METHODS §16: "The settings (…) are compared exactly".

**Failure scenario.** After a clone refresh, the calibration record or `SCHEDULE_SEED` changes, and the stored samples are not remade. Then `settings_equal_stored` holds `false` entries, but stage 10 still ends `DONE`, the answer has exit code 0, and the page sentence still claims the settings were checked.

**Today it is fine.** All six settings are `true` in the tester's IBM run (`scratch/tester/gate/f_ibm/.../report.json`). The locked test `TestStoredSample.test_settings_equal_the_stored_sample` checks them, but outside the pipeline.

**Fix.**
- Status `DIFFERENT` (stage `FAILED`) when any value of `settings_equal_stored` is `false` or the dictionary is `None`.
- Add one cheap non-triviality guard: the two half-calls must differ, $c(s,N/2)\neq c(s+N/2,N/2)$, as the locked test already asserts at $N=60$. This stops a deterministic, noise-free output from satisfying the identity trivially at $N=20$.
- Unit test: a made-up output with `record_fingerprint` changed must end FAILED.

Small wording point on the same stage: its `why` says "2 registered task(s) replayed equal", but the count includes the three-call verifier, which is not a replay (`simulate.py:229,235`).

### N3. A damaged stored vendor set ends as a clean `STOPPED` with exit code 0

**Where:** `engine/stages/vendor.py:483-486` and `:503-504`. Every `VendorError` becomes `STOPPED "not built for this case: …"`, the pipeline then adds it to `missing` (`pipeline.py`, `NOT_BUILT` branch), and `conductor.py run` exits 0.

**What the plan says.** Plan §3.0 defines `FAILED` as "a check ran and disagreed". It defines `STOPPED / not built` as "no code or registered task exists for the case".

**Probe** (`scratch/auditor/m3/probe_stop.py`, a made-up clone holding only the IBM set): an `index.json` emptied to `{"circuits": []}`, or made unreadable, gives `STOPPED | not built for this case: vendor: the index of the IBM set lists no circuits`, and counts as `missing`.

The coverage rule for IBM stage 8 globs `circuits/*`, so the table still says "stored" and the pipeline reaches stage 8. The damaged reference is then reported as a gap in coverage, with exit code 0. This is not a false `DONE`: the furthest stage stays 7, and the reason text names the problem. But a script that trusts the exit code would read it as clean.

The same mapping hides a stored Quantinuum index without its `transpile` settings (`vendor.py:331-336`).

**Fix.** Keep `STOPPED` only for `_check_vendor_and_size` and a missing set folder. Any other `VendorError` raised once the set exists should be `FAILED`.

### N4. The frozen noise file drops the definitions of its numbers and the source's assumption labels

**Where:** `engine/stages/noise.py:113` keeps only the dict entries of `model_inputs` and drops `_note`. `noise.py:157-160` does not copy `conventions`, nor IBM's `public_platform_snapshot_2026-10-21` or Quantinuum's `emulator_noise_model_description`.

**Why it matters.** `p1` and `p2` mean different things per vendor. In the sources' own `conventions`:
- IBM: average gate infidelity from randomized benchmarking.
- Quantinuum: the two-qubit number is $F_T=F_{RB}+L/D$, including leakage.
- IonQ: direct randomized benchmarking.

A depolarising model needs the conversion $p_{\rm dep}=\tfrac{d+1}{d}\,r$ (with $d=2^n$) only for an average infidelity $r$. The frozen file alone no longer says which kind of number it holds. (Reference: Nielsen, *Phys. Lett. A* **303**, 249 (2002), doi:10.1016/S0375-9601(02)01272-0.)

**Assumptions are lost too.** IonQ's `_note` says "ionq_tempo is a TARGET-SPEC model … p1, SPAM, T2 and durations are inherited from Forte (assumption, labelled in every result)". The frozen file drops that label. My probe found four `model_inputs` numbers that appear nowhere as a device-table value:
- `ionq_forte.T1` $=10.0$
- `ionq_tempo.T1` $=10.0$
- `ionq_tempo.p2` $=0.001$, which is $1-0.999$
- `quantinuum_helios_1.mem_depth1` $=0.00057$

None of the four is listed under `unsourced`, because that list only catches `source: null`.

**Scope.** No M3 stage uses these numbers: stage 10 uses the IBM calibration record. The plan asked only for "the device entries, copied", so this is a plan gap, not a builder deviation.

**Fix (planner).** Copy `conventions` and `model_inputs._note` word for word. Add a list `model_inputs_not_in_devices` (JSON pointers of model-input numbers with no equal device value). Show both on the page, as rule 5 of METHODS §19 does for `not_fetched`.

### N5. Memory margin of the whole-pipeline test (tester N-G1): acceptable for this gate, must be settled before milestone 4

The whole-pipeline test's process tree peaks at 980–1001 MiB of the 1024 MiB cap. That is the Aer child at 861–880 MiB plus the test process at 117–120 MiB, measured over 4 runs in report 023. The child also has its own 1 GiB cap, with a margin of about 14 %.

**Why it does not block.**
- A breach gives `KILLED_MEMORY`, a loud failure. It can never give a false pass.
- The cause is identified and stable to about 1 %.
- Plan §10 already makes a kill on an idle machine a stop.

**Why it must be settled before milestone 4.** M4 will add work to the pipeline process (C1, the conversion of the compressed family). Any growth of about 25 MiB in the test process or the child turns the locked test red.

**For the planner, with no change of limit and no edit by builders:**
- (a) Drop the coverage table and earlier stage results from the pipeline process before stage 10 starts its child. The test process holds 117 MiB at that moment.
- (b) Measure where the 860 MiB of the Aer child goes. Is it imports and the 156-qubit target, or the noise model? Do this before deciding anything that departs from the source path, which plan §9 forbids without a new decision.
- (c) Write down whether a child that already runs under its own cap should count against the caller's cap. That is an accounting decision of METHODS §3, not a tolerance.

### N6. Stage 12 headlines are model numbers, not results of the counts (wording)

**Where:** `engine/stages/analysis.py:25-40`. The five `CV_2x2_info` headlines (sector dimension, exact $E_0$, acceptance of random strings) are numbers of the model. They are the same with or without the device counts. The only count-derived headlines come from the dry-run counts (`H0_dryrun`), not from the 2026-10-02 device run that the stage is named after.

The labels are honest ("exact ground-state energy"), so this is not wrong. But the section "Analysis of the stored counts" shows no number that depends on those counts.

**Suggestion.** Add one count-derived quantity of `CV_2x2_info` (for example the energy estimate or the coverage at the full shot count) as a headline, chosen by pointer as now.

### N7. Stage 10 self-reported settings

- `aer_split.py:56` reports `threads` from the `OMP_NUM_THREADS` text. It does not come from the simulator.
- `aer_split.py:54` writes `"schedule": "asap"` as a typed text, so its comparison with the stored `"asap"` checks nothing.

The one-thread claim is still true in practice: the task env sets 1, and `taskset` pins the job to one core.

**Suggestion.** Record what Aer reports, `result.metadata` (`parallel_shots`, `parallel_state_update`, `omp_enabled`) and `simulator.options.max_parallel_threads`. Take the schedule from the scheduled circuit (`schedule_info` already carries it) instead of a typed text.

### N8. Stale cost text in the simulator registry entry

`projects/su2qc-skqd/registry/m3_sim.json` `notes` still says "5.5 s + 0.065 s per shot … 815 MiB … about 84 s". Plan A2 corrected this to $23\,\mathrm{s}+0.05\,\mathrm{s}\times2N$, with 880–920 MiB at $N=200$.

At $N=600$ the corrected formula gives about 83 s. With the run-to-run spread of +25 % (plan §2 row 13), that is up to about 104 s, against `cpu_seconds: 110`. This is tight but inside the limit.

Correct the notes when the task is next re-registered. The text is part of the task hash, but this task needs no signature.

### N9. Trivia

- **Stage-11 ledger record.** It has no `threads` field (`hardware.py:184-191`). Plan §4 lists `threads` for verifier-task records. No numerics depend on it.
- **Headline file path.** `page.headline_table` reads headlines from `work/su2qc-skqd/…` (`page.py:269`), even when the run's `clones` mapping names another folder. Stage 12 resolved them in `clone`. The two agree in every M3 path, because `rebuild_check` and `sample_check` require the registered clone anyway.
- **Unsourced pointers.** `noise.unsourced` pointers are built without RFC 6901 escaping (`noise.py:76,81`). No source key contains `~` or `/` today.
- **Cache key (tester N-G3, low).** The cache key does not hash the modules that `jobs.py` imports. That is harmless today, because `verification_verdict` uses none of them.

## 4. Independent checks, with numbers

All probe scripts are in `scratch/auditor/m3/`.

**(a) The A2 argument for $N=20$** (plan §3.3, METHODS §16). From the four stored echo chunks (8000 shots, seeds 11, 2011, 4011, 6011, all `record_fingerprint` `7fd6d65e…`, `schedule` asap, `seed_transpiler` 7, circuit `B0_ref06_k1_rep1`):
- 2480 distinct strings; the largest $p_k$ is $0.024125$.
- $\sum_k p_k^2=0.00205$ (plug-in estimate); the unbiased estimate $\sum_k c_k(c_k-1)/(N(N-1))$ is $0.00193$.

The plan's $0.0021$ and its detection probability $1-\sum_k p_k^2\approx0.998$ hold.

**(b) The cross-machine bound** $n_{\rm shared}\ge0.8N=160$ at $N=200$. I drew 200 shots out of chunk 0 and compared them with each of the other three 2000-shot chunks (200 repetitions each). The mean overlaps are $116.8\pm6.4$, $118.2\pm6.3$ and $120.9\pm6.8$. This agrees with the plan's measured 115, 117, 132 and spread of about 7.

The bound 160 is therefore about $6$ standard deviations above independent samples. It is $11$ standard deviations below the same-seed expectation $N(1-e)=192$, where $\sqrt{Ne(1-e)}=\sqrt{200\cdot0.04\cdot0.96}=2.8$.

The source itself documents the seed rule ("shot $j$ … `seed_simulator + j`") as *measured on Aer 0.17.2*, in `scripts/gate_H0_model.py` (`chunk_seed`). Aer's own documentation does not state it. METHODS §16 labels it "observed", which is correct.

**(c) The Equal rule for durations.** Take $T_s=4.424\times10^{-5}\,$s (`B0_ref06_k1`). Every stored leading delay is a multiple of $4\,$ns ($32, 232, 432, 464, 532\,$ns). The smallest possible schedule change is therefore $4\times10^{-9}/4.424\times10^{-5}\approx9\times10^{-5}$ relative. The tolerance is $10^{-9}$ relative, or $10^{-12}\,$s absolute (which is $2.3\times10^{-8}$ relative here). So the tolerance is 3 to 5 orders of magnitude below any real change.

The plan's phrase "a real change is one gate, $\ge10^{-3}$ relative" overstates the smallest change, but its conclusion stands. Units are seconds on both sides, because the script copies the same manifest fields from `build_coarse`. A change of unit would show as DIFFERENT, never as a false EQUAL.

**(d) Noise freeze** (`probe_noise.py`, output in `scratch/auditor/m3/noise/`).
- For all three vendors, `devices`, `sources` and the copied `model_inputs` entries are exactly equal to the source JSON.
- `not_fetched`: IBM `["gambetta2025"]`, Quantinuum `[]`, IonQ `["aq64_news"]`.
- `unsourced`: 0, 3 and 1 entries.
- Dropped fields and untraced numbers: see N4.

**(e) The IBM rebuild compared at circuit level** (`probe_rebuild.py`, then `probe_qpy_eq.py` in the `coding` environment).
- `rebuild_check("ibm", 2, ids=["B0_ref06_k1"])` gives `EQUAL`, 1 of 1, compiler `{seed_transpiler 7, family_seed 2, threads 1}`.
- Stored against rebuilt QPY: `QuantumCircuit.__eq__` True, `count_ops` equal, `final_index_layout` equal. The uncompressed bytes differ, though both are 191071 bytes.
- A copy with two delay durations exchanged is not equal to the stored circuit, yet it has equal `count_ops` and the same depth (1313).

**(f) The page.** In the tester's IBM run page, the stage-10 sentence and the stage-8 sentence are as quoted in N1 and N2. The checks sentence and the `selection` spans are traced to `/checks/*` and `/stages/8/result/selection/*`. The stage-12 sentence and the head say "not a new device run". No home-folder path appears.

## 5. Step 3.0 and the audit-003 notes

| Note | Status | Evidence |
|---|---|---|
| N1 encodings | Resolved | `pipeline._encodings`. For 2x2, `kind = differ`: recommended `spinnet`, fetched and counted `skqd.codec` (the header's own words, rule `families.encoding_header`). For 2x5, `unstated`. |
| N2 clean stop | Resolved, with a side effect | The plaquette request stops at stage 3, and stage 6 or 7 without tasks gives `STOPPED "not built …"` (`families.py`, `jobs.py`). N3 above is the over-broad use of the same status. |
| N3 mass used | Resolved | `mass_used` in the `pipeline.run` record. `lookup` gives `mass = {value, source}`. |
| N4 extrapolation coupling | Resolved | `coverage._filter_extrapolation` |
| N5 stage-6 verdicts | Resolved | `jobs.verification_verdict`. 2x2, 2x3 and 2x4 each have 7 of 7 `PASS` in `results/coverage/coverage.json`; the two `_k5` files are now found. A non-`PASS` file fails stage 6. Unresolved names are listed. |
| N6 margins | Resolved | `encoding.margins_and_slopes`. `per_column` is a whole number when the step is 1. |
| N7 ≥3-qubit gates; jmax `1` vs `1.0` | Resolved | `families.n_two_qubit` raises on a gate on more than two qubits. `request.validate` turns `jmax`, `g2` and `m` into floats and $-0.0$ into $0.0$. |
| N8 local check planned at stage 0 | Resolved | `survey.local_check_names` |
| N9 per-column increment | Resolved | `ladder.py`: $N(L_x+1)-N(L_x)$ |
| N10 | Text | METHODS §13 |
| N11 | Deferred to M5 | Plan §7 |
| N12 G2 | Resolved (ruling A2-a) | `script_constants`, and the result's `g2` is compared exactly (`localcheck.coupling_problem`). The tester's tampered script ends FAILED. |
| N13 volatile | Reviewed | See the volatile-pointers row of §2 |
| P1 median check | Resolved as ruled | `encoding.stage1` FAILS on an inconsistent real file. The fixture is untouched. |
| R2b env refusal | Resolved | `registry.CODE_PATH_ENV` and `LD_`/`DYLD_` prefixes |
| Cache key N-T1 | Resolved | `coverage._GENERATOR_SOURCES` includes `compare.py` and `jobs.py`. N-G3 remains (low, N9). |
| A2-b `generator_sources` | As ratified | `coverage.generate` |

## 6. Problems and assumptions of this audit

- I rebuilt one IBM circuit at circuit level, not 28. The claim that the stronger check is affordable for all of them rests on the source's own `h0_compare_prep.py` having passed on the full set in the source project.
- I did not run the whole pipeline or any 200-shot simulation (by instruction). The memory judgement in N5 uses the tester's measurements.
- The overlap numbers in §4 (b) come from resampling a stored chunk. They are not new simulations, so they model "another seed" by sampling without replacement within one 2000-shot sample.
