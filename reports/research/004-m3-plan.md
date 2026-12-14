# Research report 004 — milestone 3: what the clones hold for stages 8–13, and what the probes measured

- Date: 2026-12-14
- Git commit: `32faf4f`
- Prompt in force when written: `prompts/001-v1-build-plan.md` (under `prompts/000-kickoff.md`); this report backs the new `prompts/003-m3-plan.md`
- Author: planner agent
- Related reports: `reports/audits/003-m2-milestone-audit.md`, `reports/tests/020-m2-steps-2-4-2-6-2-7-2-8-followups.md`, `reports/tests/021-m2-gate-full.md`, `reports/benchmarks/002-m2-gate.md` §5, `reports/research/002-survey-existing-pipeline-coverage.md`

Words: **clone** = read-only copy of a source repository under `work/`; **probe** = a small run I made in a scratch copy to measure something; **shot** = one run of a circuit ending in one measured bit string; **counts** = how many shots gave each bit string; **manifest** = the JSON file stored beside a compiled circuit; **peak memory** = the largest resident memory of a process as reported by the kernel.

## 1. What was asked, what was done

Asked: the plan and the locked tests of milestone 3 (stages 8–13 on 2x2) with the fixes queued from milestone 2. Done: read the plans, the audit and tester reports and METHODS; oriented in the code with graphify; read the stage 8–13 entry points and stored references in the clones; ran the probes of §3; wrote `prompts/003-m3-plan.md`, `tests/acceptance/m3/` (71 tests), METHODS §14–§20.

How the probes were run: scratch copies of the clone made with `git archive HEAD` under `scratch/planner/m3/` (never inside the clones); launcher `scratch/planner/m3/run_probe.sh` = refuse below 4 GiB of available memory, `systemd-run --user --scope -p MemoryMax=1G` (scope `su2qc-agentic-planner-<n>`), `nice -n 10 taskset -c 7-9`, 120 s CPU limit, one thread unless stated; physics code with the read-only `coding` environment (`PYTHONDONTWRITEBYTECODE=1`). Machine: the desktop, load 1–6, 19–22 GiB available. Software: Qiskit 2.5.2, qiskit-aer 0.17.2, qiskit-ibm-runtime 0.49.0. No network, no vendor account, no graphics card, no scheduler.

## 2. Source repositories against the clones (read-only, `GIT_OPTIONAL_LOCKS=0`)

| Repository | Clone commit | Source commit now | Difference | Does a coverage rule read any changed file? |
|---|---|---|---|---|
| `~/Projects/su2qc-skqd` | `33fed93d` | `a208a1a8` (2026-12-13) | 5 commits, 41 files, all under `noisy_encodings_skqd_v1/` | no (no rule names that folder) |
| `~/Projects/su2qc-encoding` | `5f4dd14c` | `4e9f0aed` | 74 commits, 1562 files; the two gate tables unchanged; 39 new files under `compress/archive/paper/…` | no (the frozen glob `compress/archive/{folder}/entries/*.json` does not match them) |

The three untracked study folders copied into the skqd clone (`ladder_2x5_2x6_v1`, `compressed_noiseless_v1`, `gpu_env_v1`) are unchanged in the source (`diff -rq`, excluding scratch and cache files: no difference). Working tree of the source skqd repository: 366 status entries (373 on 2026-12-10). Conclusion: the clones need no refresh for milestone 3.

## 3. Stage by stage: entry points, stored references, measurements

### Stage 8 — vendor circuits

| | IBM | Quantinuum |
|---|---|---|
| Stored set | `data/hardware/H0_2x2_prep/` (`index.json`, `circuits/<id>.json`, `<id>.qpy.gz`; 28 step + 2 readout circuits) | `data/quantinuum/circuits_2x2/` (`index.json`, `<id>.manifest.json`, `.qasm`, `.json`; 28 + 2) |
| Build script | `scripts/h0_2x2_circuits.py` → `h0_ddtest_circuits.prepare_build`, `build_coarse` | `scripts/quantinuum_build_circuits.py` (Qiskit compile, then pytket) |
| Compare rule in the source | `scripts/h0_compare_prep.py`: `cz`, `depth`, `physical_qubits`, `logical_to_physical`, `measurement_map_clbit_to_physical`; tolerance $10^{-12}$ | manifest `transpile.ops`, `counts`, `qasm_sha256`, `json_sha256` |
| Stored hashes consistent (my stdlib check) | 30 of 30 | 30 of 30, and the QASM gate recount equals `counts` for all |
| Rebuild, one circuit `B0_ref06_k1` | 3.2 s CPU; `cz` 588, `depth` 1313: equal on all compared fields | — |
| Rebuild, all 28 | equal; 64.0 s CPU at 1 thread, 63.3 s at 2 threads; 228 MiB peak (two circuits) | Qiskit step: gate counts equal to the manifests; 1.7–2.0 s CPU, 199 MiB |
| Compiler threads | equal at 1 and 2 threads (all 28); 3 threads not measured | equal at 1, 2 and 3 threads, 0 differences each |
| Other compiler seed | not measured | seeds 8, 123: 0 differences |
| Other optimisation level | not measured | level 2: 21 of 28 differ; level 1: `B0_ref06_k1` has 288 two-qubit gates instead of 252 |

Files the IBM rebuild opened (to be declared as task inputs): `data/S2D_levers/family.json`, `data/S2D_levers/family/diag-hop0-hop1-hop2-hop3-plaq0_s2/<id>.qpy.gz`, `data/hardware/H0_2x2_prep/{live.json, select.json, ibm_kingston_full_20261002T1949Z.json}`, `data/hardware/H0_prep/{index.json, circuits/*.json}`, `validation/H0_ddtest.json`, `src`, and the scripts `gate_H0P, gate_S2D, gate_S2D_levers, h0_2x2_circuits, h0_backends, h0_build_circuits, h0_compare_prep, h0_ddtest_circuits, h0_idle_model, h0_kpilot_circuits, h0_patch_select, h0_qpu_time, h0_support_plan`. The Quantinuum Qiskit step opened `scripts/gate_S2D.py`, `gate_H0P.py`, `h0_backends.py` and the manifests. The folder `H0_2x2_prep` also holds two `account_check*` files: they must never be an input.

Not possible here: the pytket step. `pytket` is not importable in `coding`, and the isolated environment the source used (`~/.local/share/su2qc-quantinuum/venv`) does not exist on this machine. The index stores an absolute path of the laptop in its `python` field; it must not be copied.

The stored vendor sets are the *structured* circuits (manifest `circuit_family`), not the compressed families of stage 3. I did not find a stored vendor-compiled set of the compressed 2x2 family.

Documentation read: Qiskit transpiler reference, section "Reproducibility of the preset pipelines" (https://quantum.cloud.ibm.com/docs/en/api/qiskit/transpiler): for a fixed seed the output must be the same for any number of threads. This agrees with the measurement and contradicts the done-check of plan 001 row 3.1.

### Stage 9 — device numbers

`2x4_compression_using_ai_v1/noise/data/device_specs_{ibm,quantinuum,ionq}.json`: keys `vendor`, `access_date` (2026-10-21 in all three), `sources` (9, 11, 8 entries; every one has an `https://` address and `accessed`), `devices` (entries `{value, source}`; 33, 53, 25 source references, all resolving, except 0, 3, 1 entries whose source is null), `model_inputs` (2 device models each). `data/quantinuum/devices_20261002.json` holds the billing formula and device rows. No network is needed.

### Stage 10 — noisy simulation

Entry point: `scripts/gate_H0_model.py --sample echo --chunk i --shots-per-chunk N --seed 11 --outdir D` (seed of chunk $i$ = 11 + $iN$); stored samples `data/hardware/H0_model/aer_echo_chunk{0..3}_seed{11,2011,4011,6011}_2000shots.json` (laptop, 105.5 s for 2000 shots, 1136 distinct bit strings); circuit `B0_ref06_k1_rep1`; noise from `data/hardware/H0_ibm_fez/calibration_20260922T1400Z.json`.

| Probe | Result |
|---|---|
| CPU time | 200 shots 18.4 s; 400 shots 31.3 s; 60 shots 11.9 s → about $5.5\,\mathrm{s}+0.065\,\mathrm{s}$ per shot |
| Peak memory | 815 MiB at 60 shots |
| counts(seed 11, 200) + counts(seed 211, 200) vs counts(seed 11, 400) | equal, every count |
| seed 12 vs seed 11, 200 shots | differ by exactly 2 (one shot moved) |
| Against the stored laptop sample, same seed | shared shots 58 of 60, 192 of 200, 385 of 400; not a subset |
| Against the three other stored seeds | 35, 35, 41 of 60; 115, 117, 132 of 200; 229 of 400 (one chunk) |
| Settings (`record_fingerprint`, `backend_from_record`, `seed_transpiler`) | equal to the stored sample |

The per-shot seeding of Aer is an observation; my web search found no statement of it in Aer's documentation. `scripts/h0_qpu_time.py` must be an input of the sampling task (without it the script records a duration-check error in `schedule_info`). `scripts/laptop_L4_aer_noise.py` adapts its shot number to the timing and is not repeatable.

### Stage 11 — hardware

`scripts/h0_submit.py` has `--dry-run` (local simulator; the stored dry run took 1209 s) and `--backend` (real submission). Neither is to be run by the conductor. Stored plan `data/hardware/H0_2x2_prep/shot_plan.json`: `shots_by_circuit` (28 ids, equal to the step circuits of the index), `calibration_shots`, `plan_total_execution_s`, `cap_s`; it also names an account file and holds `remaining_s`, which must not be copied. Stored run `data/hardware/H0_2x2_ibm_kingston/` (`session.json`: backend `ibm_kingston`, created 2026-10-02; 30 count files).

### Stage 12 — analysis

Registered since milestone 1: `skqd.gate.CV_2x2_info` (4.4 s CPU, 125 MiB; inputs include the 30 count files) and `skqd.gate.H0_dryrun` (2.8 s, 109 MiB); both replay Equal and Exact (ledger seq 5, 6, 9–12; `reports/benchmarks/001`). `skqd.gate.H0_model` replays in 1.2 s.

### Stage 13 — page

The clone has tracked pages only for 2x3 (`explain/*2x3*.html`); for 2x2 the coverage table says stage 13 `missing`. `jinja2` and `matplotlib` exist in `coding`, `plotly` does not; the plan needs none of them (standard library, inline script).

### Conductor

| Probe (`scratch/planner/m3/cov_rss.py`, `struct_probe.py`) | Result |
|---|---|
| `coverage.generate`: CPU, peak, after the build | 2.3 s; 790 MiB; about 100 MiB; table file 287 kB |
| 2x2 request, stages 0–5 | `DONE` (4 `SKIPPED`); stage 1 recommends `spinnet`; stage 3 fetches `compressed_circuit_llm_2x2_classA` (12 qubits, package encoding) |
| Plaquette request | stage 3 `FAILED` (`FamilyError`), table says furthest 5 |
| 2x3 request | stage 6 `FAILED` ("no registered task is listed"), table says furthest 13 |
| Stages 0–7 on 2x2 | 34 s CPU (`reports/benchmarks/002`) |

## 4. What the results mean for the plan

- Stage 8 can be checked fully for IBM and partly (stored files + Qiskit step) for Quantinuum, in seconds to about a minute.
- The negative control of stage 8 must be the optimisation level, not the thread count.
- Stage 10 is exactly repeatable on one machine and obeys the call-size identity; across machines only a statistical statement holds. The bound $0.8N$ at $N=200$ separates the two cases by 11 and 4 standard deviations.
- The whole 2x2 IBM pipeline is estimated at about 70 s of CPU ($34+7+14+7$ and small parts), inside the 2-minute rule.
- The coverage table must be built in a child process so that the caller plus the Aer child stay under 1 GiB.

## 5. Problems and assumptions

- Thread- and seed-independence were measured at 2x2 only.
- The IBM route was not probed at another seed or optimisation level.
- The 70 s estimate of the whole pipeline is a sum of measured parts, not a measurement.
- The 815 MiB peak of the Aer child leaves little room under the 1 GiB test limit (plan §10, first risk).
- Scratch left behind: `scratch/planner/m3/` (probe scripts, scratch copies, one `runs/` folder of the structure probe that I could not remove because the delete command was refused). All of it is ignored by git.
