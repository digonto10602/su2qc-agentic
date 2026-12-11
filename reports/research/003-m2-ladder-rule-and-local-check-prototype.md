# 003 — Milestone 2 research: term map rule, local term check prototype, and the rules of stages 0–5

- Date: 2026-12-11 (Day 2)
- Git commit of su2qc-agentic: `dd5327c`
- Prompt in force when written: `prompts/001-v1-build-plan.md` (under `prompts/000-kickoff.md`); this note feeds `prompts/002-m2-plan.md`
- Related: `reports/research/002-survey-existing-pipeline-coverage.md` (§5: the stored term maps), `reports/audits/001-m1-milestone-audit.md`, `reports/audits/002-m1-milestone-reaudit.md`, `reports/benchmarks/001-m1-baseline.md`, `docs/METHODS.md` §8–§13
- Author: planner agent. Clones read: `work/su2qc-skqd` at `33fed93d`, `work/su2qc-encoding` at `5f4dd14c`. Nothing in the clones, in `src`-like folders or in `tests/acceptance/m1/` was changed. Throw-away scripts are in `scratch/planner/m2/` (git-ignored).

Words. A **term** is one summand of the Hamiltonian (`hop<i>`: one link, `plaq<i>`: one plaquette). Its **support** is the set of qubits it acts on. A **code word** is a bit string of the register that represents a physical (gauge-invariant) state. The **local code words** of a term are the bit patterns that code words show on its support; the **local matrix** $h_t$ is the term restricted to them. A **term map** says which term of the 2x4 (or 2x3) ladder a term of a longer ladder copies. A **family** is one file of compressed circuits. **Projected sweep** is my own name for the method of §3.

## 1. What was asked

Prepare milestone 2: methods for stages 0–3 and 5–7, a ladder construction for any length, a term check that fits 2 minutes of CPU, and decisions on the open notes of the milestone-1 audit and benchmark. This note records the research and the prototype numbers; the decisions are in plan 002.

## 2. The term map rule

**Action.** I read the stored maps `ladder_2x5_2x6_v1/results/m2/term_identity_2x{5,6}.json` (made by the source study by listing all code words), wrote the rule below as a function, and tested it with the prototype of §3 at $L_x=2..9$.

**Rule** (columns $c=0..L_x-1$; `hop(3c)` bottom link, `hop(3c+1)` rung, `hop(3c+2)` top link, last column one rung; sources in the 2x4 ladder unless marked; sign $+1$ everywhere):

| Target | Source |
|---|---|
| bottom link, column $c$ | `hop0` ($c=0$), `hop3` ($1\le c\le L_x-3$), `hop6` ($c=L_x-2$) |
| top link, column $c$ | `hop2`, `hop5`, `hop8` for the same three ranges |
| rung, column $c$ | `hop1` ($c=0$); interior: `hop4` (odd $c$), `hop7` (even $c$); last: `hop9` (even $L_x$), 2x3 `hop6` (odd $L_x$) |
| plaquette $p$ | `plaq0` ($p=0$), `plaq1` (interior), `plaq2` ($p=L_x-2$) |

**Result.**

| $L_x$ | Qubits | Outcome of the prototype (command in §3) |
|---|---|---|
| 2 | 12 | rule fails: `hop0`, `hop2`, `plaq0` match no term of 2x4 or 2x3 — the 2x2 ladder is its own case |
| 3 | 20 | all terms identical to the rule's source; 2.2 s CPU |
| 4 | 28 | identity map; 3.3 s CPU |
| 5 | 36 | all 17 terms identical; supports, numbers of local code words and source supports equal the stored file; also equal to the projection of the full code-word list; 4.9 s CPU, 475 MiB |
| 6 | 44 | all 21 terms identical; equal to the stored file; 5.9 s CPU, 472 MiB |
| 7 | 52 | all 25 terms identical; 7.1 s CPU, 472 MiB |
| 8 | 60 | all 29 terms identical; 8.8 s CPU, 475 MiB |
| 9 | 68 | not possible with the existing code: `ValueError: codewords must fit an int64` (62 qubits at most) |

All differences $\max|h_t-h_{t'}|$ are exactly $0.0$; the tolerance of the source study is $10^{-12}$. About 1.9 s of each run is the full enumeration of the two source ladders (2x4 and 2x3), which is cheap.

**Counts.** Per-term class A two-qubit counts from `2x4_compression_using_ai_v1/data/report004_tables.json` (`per_term_2x4[*].A_it6`, `per_term_2x3[*].A`) summed over the map: 896, 1530, 2164, 2798 at $L_x=3,4,5,6$, equal to the stored sums (`per_term_2x3_sums.A`, `per_term_2x4_sums.A_it6`, `predicted_classA_two_qubit_sum` of the two term-identity files). One more column adds $168+130+134+202=634$ (`hop3`, `hop4` = `hop7`, `hop5`, `plaq1`). The stored families have 871, 1492, 2113, 2734 two-qubit gates: 25, 38, 51, 64 fewer. `classA_2x5.json` shows why this is not a simple bound: the diagonal part adds 38 gates and the clean-up pass removes more. I therefore do not call the sum a bound and do not extrapolate the savings, although they grow by 13 per column in these four cases.

**Meaning.** A term's local matrix depends only on where it sits relative to the two ends and, for a rung, on the parity of its column. The two interior rungs of 2x4 (`hop4`, `hop7`) have the same support and local code words and opposite sign (the stored files record the relation `negative`); I observed this, I did not derive it.

## 3. Local term check without listing all code words

**Candidates.**

| Method | Correctness | Cost | Fit |
|---|---|---|---|
| Full enumeration (the source study's `m2_term_identity.py`) | exact | 17.3 million code words at 2x6: 92 s and 2.2 GiB recorded there; about ×20 per column | fails the 2-minute and 3 GiB limits from 2x6 or 2x7 on |
| **Projected sweep** (chosen) | exact: partial code words that agree on the support bits and on the flux bits of the links still open have the same continuations, so de-duplicating them loses nothing of the projection | kept words $\le2^{|\mathrm{supp}|+|\mathrm{open}|}$, independent of $L_x$; measured peak 7 324 (2x5), 14 648 (2x6) | seconds, 0.5 GiB; reuses the source functions `Geometry`, `vertex_options`, `local_term` |
| Sampling code words at random | not exact: rare local patterns can be missed | cheap | rejected: a missed pattern would pass a wrong map |

**Action.** Prototype `scratch/planner/m2/proto_local_check.py`, run as

`nice -n 10 taskset -c 7-9 ~/miniforge3/envs/coding/bin/python scratch/planner/m2/proto_local_check.py <Lx> [full]`

with `PYTHONDONTWRITEBYTECODE=1`, the five thread variables at 1 and `ulimit -v 3145728`; $g^2=4$ (`l56.prov.G2`). The option `full` also lists all code words and compares the projections (done at 2x5).

**Two wrong map entries** (`scratch/planner/m2/proto_wrong.py`, $L_x=5$, 3.2 s CPU):

| Entry | What the check sees |
|---|---|
| `plaq1` ← 2x4 `plaq0` | support 16 against 14 qubits, 1831 against 383 local code words: fails at once |
| `hop7` ← 2x4 `hop4`, sign $+1$ | same support and local code words; $\max|h_t-h_{t'}|=1.414$ ($=2\max|h|$, $\max|h|=0.707$); with sign $-1$ the difference is 0 |
| `hop3` ← 2x4 `hop6` | support 11 against 10 qubits: fails |

**Limits.** $3\le L_x\le8$ only (62-qubit limit of the source geometry code). The check proves that the placed pieces are the right pieces; it does not run an assembled circuit.

## 4. Stored tables behind stages 1, 2, 3, 5 (read-only inspection)

- **Count files** `five_encodings_skqd_v1/results/counts/<variant>_<encoding>_2x<Lx>.json`: 27 files (3 variants × 3 encodings × $L_x=2,3,4$); per step `cz {per_seed {7, 8, 9}, min, median, max}` and `wires`. Ranking by `cz.median`, then `wires`: spin network, loop-string-hadron, twelve-qubit link at every measured size (e.g. 2x2: 137, 185, 431 CZ in the `m7` variant; 245, 317, 1859 in `compressed`).
- **Plaquette gate tables**: $j_{\max}=1/2$: Kogut–Susskind rows `twelve` (111 CX), `spinnet` (31), `lsh` (68); `rishon` (block B, quantum link model) and `fuzzy` (block C) state `comparable_with: []`. $j_{\max}=1$: `kslink_j1` (1548), `spinnet_j1` (812), `lsh_j1` (978); `rishon` and `fuzzy` are "not applicable" there.
- **Families**: 20 files (12 tracked in the 2x2, 2x3, 2x4 study folders, 8 in the untracked ladder study). Every circuit's `content_sha256` equals SHA-256 of its gate list as compact JSON, and its `n_2q` equals the number of gates on two qubits: all 20 files pass, 3.3 s CPU, 234 MiB (`scratch/planner/m2/time_families.py`). The 12 file hashes equal the list in `2x4_compression_using_ai_v1/notes/009-family-api.md`. So stage 3 needs no Qiskit in milestone 2.
- **Circuit verifications**: 9 files `five_encodings_skqd_v1/results/verify/compressed_*_2x{2,3,4}.json`, all `PASS`; 8 family headers name `verification_files` that exist (the four `_k5` add-on families name a path that resolves from the clone root instead of the study folder).
- **Volatile keys**: none of the 20 registered pointer/reference pairs removes a flag, a verdict word or a key named `status`, `gate`, `criteria`, `passed`.
- **Gate E1**: recorded run time 427 s (`validation/E1.json`), so it is a long run; its volatile keys beyond `/runtime_s` and `/environment` are unknown until it is run.

## 5. Job plan

Candidates: exact bin packing (optimal, exponential), next-fit (never revisits a wave), first-fit decreasing. Chosen: first-fit decreasing — deterministic, independent of input order, with the proven tight bound $\mathrm{FFD}\le\tfrac{11}{9}\mathrm{OPT}+\tfrac69$ for one resource. The acceptance test checks the bound against an exhaustive optimum for up to 9 jobs where memory is the only binding resource. Slurm options and formats were read from the `sbatch` manual page.

## 6. Acceptance tests against the current code

Command: `nice -n 10 taskset -c 7-9 /usr/bin/python3 -I -B -m unittest discover -s tests/acceptance/m2 -p 'test_m2_*.py' -v` (available memory 15.0 GiB before the run). Result at commit `dd5327c`: 118 tests, 0 pass, 118 fail (missing module, function or field, or the old behaviour), 35 s wall, 27 s CPU; no test hangs. `pytest --collect-only tests/acceptance`: 263 collected, no error.

## 7. Problems and assumptions

- The Kogut–Susskind reference (Phys. Rev. D 11, 395) could not be opened at the publisher (HTTP 403); its bibliographic data come from a secondary listing.
- The cause of the one flaky m1 failure of benchmark 001 is still not confirmed (its output was not kept); the plan's cure (rerun on the busy marker, keep the output) addresses the suspected cause only.
- The rule for $L_x\ge9$ rests on the pattern seen at $L_x=3..8$; no check exists there.
- The premises of the m2 tests that sit behind a call of not-yet-existing code were checked by separate read-only scripts (`scratch/planner/m2/premises.py`, `premises2.py`), not by the tests themselves.

## Sources

- G. Dósa, "The tight bound of first fit decreasing bin-packing algorithm is FFD(I) ≤ 11/9 OPT(I) + 6/9", ESCAPE 2007, LNCS 4614, doi:10.1007/978-3-540-74450-4_1; G. Dósa, R. Li, X. Han, Z. Tuza, Theor. Comput. Sci. 510 (2013) 13, doi:10.1016/j.tcs.2013.09.007.
- Slurm `sbatch` manual, https://slurm.schedmd.com/sbatch.html (`--time` formats; `--mem`: "Default units are mebibytes"; `--cpus-per-task`; `--test-only`).
- Yu et al., "Quantum-Centric Algorithm for Sample-Based Krylov Diagonalization", arXiv:2501.09702.
- J. Kogut, L. Susskind, Phys. Rev. D 11, 395 (1975), doi:10.1103/PhysRevD.11.395 (see §7).
