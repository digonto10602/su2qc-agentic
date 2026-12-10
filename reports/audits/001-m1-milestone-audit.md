# Audit 001: milestone 1 (conductor core, replay, coverage table)

- Date: 2026-12-10
- Git commit at audit: `fa448c2` (HEAD; differs from the audited `2a96910` only in `notes/STATUS.md`)
- Commit range audited: `2bb5077..2a96910`
- Plan in force: `prompts/001-v1-build-plan.md` (§4 interfaces, §5 steps, §6 coverage rules, §9 do-not-retry), under `prompts/000-kickoff.md` (which wins where they differ); conventions in `docs/METHODS.md`
- Related reports: `reports/tests/014-m1-gate-full.md` (tester full, PASS), `reports/tests/010-m1-step-1-8-replay.md`, `reports/tests/012-m1-step-1-10-replay-evidence.md`, `reports/tests/013-m1-step-1-9b-coverage-fixes.md`, `reports/research/002-survey-existing-pipeline-coverage.md`
- Clones: `work/su2qc-skqd` @ `33fed93d` (clean apart from the three copied, untracked study folders), `work/su2qc-encoding` @ `5f4dd14c`
- Scratch scripts (read-only checks, all under 2 min CPU, cores 7-9, `nice 10`): `scratch/auditor/lookups.py`, `lookups2.py`, `cmp_probe.py`, `vol_check.py`

## Verdict: FAIL (one BLOCKING issue, small fix)

The numerical core is right: the Equal rule, the volatile-key stripping, the hash chain, the process-tree CPU and memory accounting, and the coupling filter of the coverage lookup all do what `docs/METHODS.md` says. I re-checked every ledger record's input and reference hashes against the clone's committed files: all 8 match `HEAD` (B-ledger check below).

One registered task gives a false seed record. Gate L3 is a seeded, randomised transpilation, but its registry entry says `"seeds": []`. METHODS §2.1 defines that as "this task draws no random numbers". This breaks the hard rule "record seeds". The false statement is also copied into ledger entry `seq 3`, and the seed appears nowhere else (the output file `validation/L3.json` does not record it either). Fixing it is a data change plus one re-replay of L3 (about 11 s of CPU).

## Checklist

| item | verdict | where |
|---|---|---|
| Equations match METHODS (Equal tolerance $\lvert a-b\rvert\le10^{-12}$ or $\le10^{-9}\max(\lvert a\rvert,\lvert b\rvert)$; kinds int/float/bool/null; NaN, $\pm\infty$, $-0.0$) | OK | `engine/compare.py:35-49`, `:53-69`, `:146` |
| Exact = identical canonical JSON after volatile removal; byte-identical = SHA-256 | OK | `engine/compare.py:151-178`, `:231` |
| Volatile keys remove only run-dependent values (all 9 outputs checked: only `runtime_s`, the `environment` block, timing floats/strings) | OK | `projects/su2qc-skqd/registry/*.json`; check `scratch/auditor/vol_check.py` |
| Volatile rule can never hide a verdict | ISSUE (N3, latent) | `engine/registry.py:76-86` |
| Time-evolution sign / Trotter order / qubit endianness | N/A (milestone 1 runs no physics code of its own; it replays source gates) | — |
| Lattice site labelling, static placements and $r$ labels | OK (site $s=2x_1+x_2$, so $(0,2)$ is $r=1$ and $(0,4)$ is $r=2$ on the bottom row) | `work/su2qc-skqd/src/skqd/lattice.py:4,43-44`; `scripts/gate_E3.py:91-98` |
| Couplings $(g^2,m)$ read from files | OK ($m=3g^2/16$: $g^2=1,2,4\to m=0.1875,0.375,0.75$, as in `src/skqd/exact.py:28-30`) | `results/coverage/coverage.md` overview |
| Truncation ($j_{\max}$): ladders only at $\tfrac12$, plaquette at $\tfrac12$ and $1$ | OK; ISSUE N5 (plaquette $j_{\max}=\tfrac12$ case lists two models that have no $j_{\max}$) | `projects/su2qc-encoding/coverage_rules.json:21-23` |
| Coverage does not over-claim | ISSUE N4 (stage-6 reason), N5, N8 (highest stored) | `projects/su2qc-skqd/coverage_rules.json:286` |
| Normalisation / real expectation values | N/A | — |
| Precision: reference paths in float64 | OK (Python floats are float64; no float32/GPU path; GPU never used) | — |
| Randomness: seeds fixed and recorded | **ISSUE B1 (BLOCKING)**, N1 | `projects/su2qc-skqd/registry/m1_gates.json:66`; `m1_gates_more.json:42-44` |
| Thread pins | OK (5 thread variables pinned to 1 by default; L3 `RAYON_NUM_THREADS=2` on 2 cores) | `engine/limits.py:72-74`, `:491-498` |
| Tests exercise the production path | OK (acceptance replay calls `engine.replay.replay`; evidence is generated from the real ledger) | `tests/acceptance/m1/test_m1_replay.py` |
| Replay: inputs from `HEAD`, reference from the working tree | ISSUE N2 (latent; today all references equal the `HEAD` blobs) | `engine/replay.py:158`, `:219`, `:226` |
| Ledger hash chain and canonical floats | OK; ISSUE N6 (the anchor check in the evidence is circular) | `engine/ledger.py:80-90`, `:209-245`; `engine/evidence.py:63-64` |
| CPU and memory accounting over the process tree | OK (fields 14-17 and 24 of `/proc/<pid>/stat` indexed correctly; no double counting; peak can be under-estimated between polls, documented) | `engine/limits.py:307-317`, `:653-711` |
| Provenance of numbers in `results/` | ISSUE N7 | `results/coverage/coverage.json`, `results/replay/m1-replay.*`, `results/tests/*.json` |

## BLOCKING

### B1. L3 is registered as "no random numbers", but it is a seeded randomised transpilation

- Where: `projects/su2qc-skqd/registry/m1_gates.json:66` (`"seeds": []` for `skqd.gate.L3`); copied into ledger entry `seq 3` (`ledger/runs.jsonl`, `"seeds": []`).
- Facts (clone `33fed93d`):
  - `scripts/laptop_L3_cz_counts.py:50,54,60` calls `cq.transpile_counts(..., optimization_level=args.level)` with `--level` defaulting to 3 (line 36).
  - `src/skqd/circuits_qiskit.py:104-113` defines `transpile_counts(..., seed: int = 7)` and calls `transpile(..., seed_transpiler=seed)`.
  - At optimization level 3, Qiskit's layout and routing (the steps that place logical qubits on hardware qubits and insert swaps) are randomised trials. `seed_transpiler` fixes their random stream (Qiskit `transpile` documentation, parameter `seed_transpiler`).
  - `grep -ci seed work/su2qc-skqd/validation/L3.json` gives 0, so the seed is recorded nowhere.
- Why it is wrong: METHODS §2.1 says "Every seed belongs to a task … A task without random numbers states `"seeds": []`." The owner's hard rule says "Fixed random seeds for every stochastic test; record seeds in results." Here the registry and the ledger say L3 draws no random numbers, but its integer outputs (16 CZ counts) come from seeded random trials. This is also the mechanism behind the thread-count dependence that METHODS §2.2 cites for L3. A reader who wants to understand or reproduce that effect is told there is no randomness at all.
- Fix (small, data only):
  1. Add `{"name": "seed_transpiler", "value": 7, "where": "src/skqd/circuits_qiskit.py:105"}` to L3's `seeds` (the default is reached through `scripts/laptop_L3_cz_counts.py:50`).
  2. Run `conductor.py replay skqd.gate.L3` once (about 11 s CPU, 0.55 GiB). This appends a ledger entry with the corrected `task_sha256`.
  3. Run `conductor.py evidence`; record the new ledger head.
  4. Unit test: for every registered task whose command reaches `transpile_counts` or `sample` of `circuits_qiskit`, `seeds` must be non-empty. A grep-based registry lint over the task's `where` and inputs is enough.

## NON-BLOCKING (ranked)

### N1. CV_2x2_info records only one of its two seed families

`projects/su2qc-skqd/registry/m1_gates_more.json:42-44` lists the draw seeds (2030..2049, first value 2030). The same code path also draws the random equal-size baselines with `np.random.default_rng(s)` for $s\in\{23,\dots,222\}$ (`scripts/gate_CV.py:186-195`, `RANDOM_SEEDS` at `scripts/gate_H0_2x2.py:50`). The output records these (`validation/CV_2x2_info.json:456`, `"random_seeds": "23..222"`), but neither the registry entry nor its notes mention them. Fix: add `{"name": "random_baseline_seeds_23_to_222_first", "value": 23, "where": "scripts/gate_H0_2x2.py:50"}` and extend the note. Do this in the same edit and re-replay as B1. Longer term, the seed schema should allow a range `{first, count}`.

### N2. Replay compares against the clone's working tree, not the committed reference

`engine/replay.py:158` (`references_dir = references_dir or clone`), `:219` and `:226` read the reference from the working tree, while the inputs come from `git archive HEAD` (`:75`) and the ledger's `commit` says `HEAD` (`:164`). An uncommitted edit of a reference is silently used and the run is labelled with the `HEAD` commit. One way this can happen: gate E3 run inside the clone, which do-not-retry item 1 forbids, rewrites `data/references.json` with its own output. A later E3 replay would then compare against itself and pass. Today this has not happened: for all 8 ledger entries every `references` SHA-256 equals `sha256(git show HEAD:<path>)`, and every `inputs` hash matches too (0 mismatches over 42–325 files per entry). Fix: take references from `git show HEAD:<reference>` into `run_dir/_conductor/ref/`, or refuse when the working-tree hash differs from the `HEAD` blob. Record `reference_source: "HEAD"`.

A related point: an output that is also an input (E3's `data/references.json`) passes trivially if the gate stops writing it. In this run it was rewritten (byte-identical: no). A check that "an output declared as rewritten must differ in mtime or bytes from the input copy" would make that explicit.

### N3. The volatile rule checks only the pointer's own path, not what it removes

`engine/registry.py:76-86` refuses pointers that contain `status`, `gate`, `criteria` or `passed` as a segment, or that remove the whole `/data`. A pointer such as `/data/checks` or `/summary` is accepted even if the value below it holds PASS flags. Probe: `compare_values({"a":{"passed":true}}, {"a":{"passed":false}}, volatile=["/a"])` gives `equal=True` (`scratch/auditor/cmp_probe.py`). None of the 10 registered pointers removes a flag or a PASS/FAIL text today (`scratch/auditor/vol_check.py`: removed leaves are only float, int and str run metadata). This is already in STATUS as a planner item. Fix: when the registry is loaded, refuse any pointer whose removed subtree in the reference contains a bool or a verdict word.

### N4. Stage 6 at $2\times2$–$2\times4$ is "runnable" for a reason that is not true

`projects/su2qc-skqd/coverage_rules.json:286` (fallback `max_Lx 4` + `skqd.gate.E3` registered) gives the reason "the registered small gates (E2, CS, E3) cover 2x2 to 2x4". The stage's own title is "full check of the circuits", and at $2\times5$/$2\times6$ its evidence is the `fullcheck_*` circuit verification. E2, CS and E3 do not touch the compressed families:
- E3 computes exact energies (stage 7 material);
- CS checks the structured plaquette gate at $2\times2$ only (`Model(2)`, `scripts/report_circuit_structure.py:58`);
- plan §8 lists the $2\times4$ circuit re-check as 750–1310 s per circuit, a long run.

Stored circuit verifications do exist for these sizes and are not used as evidence: `five_encodings_skqd_v1/results/verify/compressed_*_2x{2,3,4}.json` and `2x4_compression_using_ai_v1/reviews/001-independent-verification.json` (bar $\max\lvert\Delta\psi\rvert\le10^{-10}$, leakage $\le10^{-9}$). So the state may be right, but the justification is wrong and the real evidence is missing. Furthest stage for $2\times3$ (13) and $2\times4$ (10) depends on this cell. The fix is a planner change to plan §6: stage 6 `stored` from the verify files, with their couplings read from the files.

### N5. The "plaquette $j_{\max}=\tfrac12$" case lists two models that have no $j_{\max}$

The coverage lists `rishon` ("SU(2) quantum link model + det term") and `fuzzy` ("fuzzy gauge theory, K1 + r K2, r = 1") as encodings of the $j_{\max}=\tfrac12$ case, with their archives as stage 2/3 evidence. The source says these are different theories:
- in `results/crosscheck/gate-table.json` they are blocks B and C with `comparable_with: []`;
- their physical-state counts are 38 432 and 101 197 218, against 433 for the Kogut–Susskind rows;
- the $j_{\max}=1$ table marks them "not applicable: the model has no $j_{\max}$" (owner decision of 2026-12-02 in that repository).

This follows plan §6 ("rows with status final"), and each row shows its `model`, so furthest stage is not inflated: the three Kogut–Susskind encodings alone reach stage 5. The risk is in milestone 2 step 2.3, which recommends "fewest 2q gates among encodings of the requested theory". Fix (planner): carry `block` and `comparable_with` into the table. A plaquette request then names its theory (default Kogut–Susskind), and rishon/fuzzy are shown as "other models (no $j_{\max}$)".

The plaquette lookup also accepts `g2` and ignores it. That is defensible for two-qubit counts, because the gate table says `angle_linear: true`. It is not defensible for the T counts (`t_nominal`), which depend on the rotation angles. The answer should say that $g^2$ is not used.

### N6. The evidence's "verify with the head as anchor" is circular

`engine/evidence.py:63-64` takes the head from the same ledger and verifies against it, so it can never detect a cut tail. Yet `results/replay/m1-replay.md` reports "Ledger check (verify() with the head as anchor): PASS". Fix: `conductor.py evidence --anchor SEQ:HASH` taking the head from the previous gate report or tag (today `seq 7`, `b7c76627…dc217dd` from reports 012/014). Otherwise, word the line as "head recorded for later anchoring".

### N7. Provenance gaps in `results/`

- `results/coverage/coverage.json` names the clone commits and rules paths. It does not give the rules files' SHA-256 or the SHA-256 of `engine/coverage.py`, so a rules edit is not visible in the table.
- The table says evidence comes from `work/su2qc-skqd` "at commit `33fed93d`". All $2\times5$/$2\times6$ evidence (stages 3, 5, 6, 7) is from the untracked, copied `ladder_2x5_2x6_v1/` folder, which is not in that commit. Mark such evidence `untracked copy (report 001)`.
- Ledger records (`engine/replay.py:163-167`) carry no conductor commit, no machine, and no thread environment. Plan §3 says "seeds, threads, engines … copied into the ledger"; only seeds are, and threads are reachable only through `task_sha256`.
- Most `results/tests/*.json` files carry no commit or command inside the file (for example `014-m1-gate-acceptance-summary.json`, `012-thread-spotcheck.json`). `011-coverage-spotchecks.json` is an empty list.

### N8. Presentation

- "Highest stored" is 9 for `2x3-static`, `2x5` and `2x6` only because of the generic device-noise file (stage 9, not specific to any case). The highest case-specific stored stage is 7. Exclude stages 2 and 9 or footnote them (`engine/coverage.py:324`).
- `results/replay/m1-replay.md` shows L3 as `EQUAL` with no column saying the gate's own verdict is FAIL (exit 1, `run_status: FAILED` is only in the JSON twin). Add a "stored gate status" column so that EQUAL (reproduced) cannot be read as PASS.
- Lookup messages:
  - a request at $g^2=4$, $m=0.5$ says "stored files exist only at g2 = [4.0]", but the mismatch is $m$ (`engine/coverage.py:562`);
  - `Ly: 1` gets the message "more than two legs".
- The request field `static_sites` has no documented site convention. It should be written into METHODS §7: $s=x_1L_y+x_2$, with $x_1$ the column, as in `src/skqd/lattice.py:4`.

### N9. Remarks on Equal (no change proposed; kickoff definition)

- By the absolute rule, $10^{-13}$ and $9\times10^{-13}$ are Equal, and so are a residual of $10^{-15}$ and one of $10^{-12}$. Equal cannot see a 1000-fold degradation of a tiny residual. The gates' own criteria flags still catch any threshold crossing.
- JSON numbers that overflow (`1e400` vs `1e401`) both parse to $+\infty$ and are Equal. This is irrelevant for the stored files.
- The runner passes `PYTHONPATH` from the conductor's environment to the job. The scripts prepend their own `src`, so this is harmless today. Clearing `PYTHONPATH`/`PYTHONHOME` in `build_environment` would close the path by which a replay could import the original repository.

## What was checked and found right (for the record)

- **Seeds** E2 (20260914 at `scripts/gate_E2.py:40`), CS (3 at `scripts/report_circuit_structure.py:69`), L2 (11 at `src/skqd/circuits_qiskit.py:214`, used for both transpiler and simulator), H0_model (7 at `scripts/gate_H0P.py:471`): all match the clone. H0_dryrun draws nothing on its path. E3's unseeded eigen-solver start is documented.
- **L3 "EQUAL with expected failure"**: honest as a reproducibility statement. `expected_returncode: 1` is accepted only together with a full comparison that includes `/status` = FAIL and both criteria (35 606 and 55 459 CZ against a budget of 250). A crash, which also exits 1, leaves no output and therefore gives DIFFERENT. The thread choice (2) reproduces a reference made with 12 threads, and STATUS notes it as owner decision §11.6. The registry should say that the 16 integers come from seeded trials (see B1).
- **Ledger**: canonical JSON uses Python's shortest round-trip float `repr` with `allow_nan=False`. The line text must equal the canonical form, repeated keys are refused, and `seq`/`prev` links are checked. Truncation is detectable only with an external anchor (N6).
- **Coverage coupling filter**: `_matches` uses `numbers_equal`. Inheritance from stage 3 turns stages 6, 8, 10–13 to `missing` at another $g^2$ or $m$, and the inherited value agrees with the files that do record it (`data/hardware/H0_2x2_prep/index.json` and `K1_2x3_prep/index.json`: $g^2=4.0$). Static placements match unordered pairs; $[1,3]$ (top row) is correctly `missing`; out-of-range, repeated and unphysical ($g^2\le0$, NaN) requests raise `RequestError`.

## Return

VERDICT: FAIL. Blocking: B1, where `projects/su2qc-skqd/registry/m1_gates.json:66` registers L3 with `"seeds": []` although it runs a seeded level-3 transpilation (`seed_transpiler=7`, `src/skqd/circuits_qiskit.py:105`). Fix: add the seed (and N1's CV baseline seeds), re-replay L3, regenerate the evidence.
