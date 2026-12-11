# Audit 003: milestone 2 (request to stage 7, ladders of any length, local term check)

- Date: 2026-12-11
- Git commit at audit: `2e1d5a8` (HEAD). The audited range is `milestone-1..023d778` (`0b8dc44..023d778`). The only change after it is `notes/STATUS.md`.
- Plan in force: `prompts/002-m2-plan.md`, which amends `prompts/001-v1-build-plan.md`. `prompts/000-kickoff.md` wins over both. Methods: `docs/METHODS.md` §1–§13.
- Related: `reports/tests/021-m2-gate-full.md` (gate step 1, PASS), `reports/tests/017`–`020`, `reports/research/003-m2-ladder-rule-and-local-check-prototype.md`, `reports/audits/001-m1-milestone-audit.md`, `reports/audits/002-m1-milestone-reaudit.md`.
- Auditor scratch: `scratch/auditor/lc5.py` (git ignores it). It ran on cores 7–9 at `nice` 10, with the `coding` environment read-only, `PYTHONDONTWRITEBYTECODE=1`, and a 115 s CPU limit. It used 5.5 s of CPU. I wrote nothing to `work/` or to the real ledger. My one pipeline probe wrote to `scratch/auditor/ledger.jsonl`. I did not run E1, did not use the GPU, and ran no memory-kill test.

## Verdict: PASS WITH NOTES

I found no blocking issue. The physics core of the milestone is correct as implemented. That core is the term map rule, the projected sweep, the class A sums and the job-file limits. I recomputed the local term check at $L_x=5$ by full enumeration and it agrees term by term with the conductor's script and with the stored result. The notes below are mostly labelling, consistency and robustness gaps. The most important one, N1, concerns what the pipeline report implies about which encoding its circuits use.

## How I checked

- **Orientation and reading.** I used graphify (`god-nodes`, `query` on the local check and the term map). Then I read the code: `engine/ladder.py`, `engine/localcheck.py`, `projects/su2qc-skqd/scripts/local_term_check.py`, `engine/stages/{survey,encoding,families,counts,jobs}.py`, `engine/pipeline.py`, the replay changes, and the coverage diff and rules.
- **Source geometry.** I read the source repository's `src/skqd/lattice.py` (links, `eta`, plaquettes, site parity) and `ladder_2x5_2x6_v1/src/l56/sector.py` (vertex options, the code-word construction, `local_term` with the Jordan–Wigner sign).
- **Independent recomputation at $L_x=5$** (`scratch/auditor/lc5.py`). I enumerated all 801 080 code words of the $2\times5$ ladder (every sector), and every code word of $2\times4$ and $2\times3$. I built every local term from the full list. For all 17 terms I compared:
  1. the sweep's local code words with the projection of the full list;
  2. the target's local code words and matrix with the source term named by `engine.ladder.term_map(5)`;
  3. support, number of local states and source with the stored `term_identity_2x5.json`.

  Result: **17 of 17 agree**. Sweep = projection for every term. $\max|h_t-h_{t'}|=0.0$ for every term. Every $h_t$ is exactly Hermitian. Against the negated source the difference is $\sqrt2\approx1.414$ for hopping terms and $0.5$ for plaquettes. The stored supports, local-state counts and sources are all equal to mine.
- **Probes** (standard library, read-only on the project): `ladder.class_a_counts` for $L_x=3..10$; `coverage.lookup` with and without the mass $m$, at $L_x=2,7,9$; `encoding.recommend` for plaquettes and for $2\times7$; `counts.stage5` for a plaquette request with $j_{\max}$ written as `1` and as `1.0`. One pipeline run for a plaquette request went into a scratch ledger. I also opened the stage-6 evidence files and counted gate names and arities over all 20 family files.

## Checklist

| Item | Verdict | Where |
|---|---|---|
| Geometry and link/site numbering against the source | OK | `engine/ladder.py:33-46` against `work/su2qc-skqd/src/skqd/lattice.py:57-103`: site $s=2c+r$. In column $c<L_x-1$, links come in start-site order: `hop(3c)` (bottom), `hop(3c+1)` (rung), `hop(3c+2)` (top). The last rung is `hop(3L_x-3)`. `plaq(p)` sits between columns $p$ and $p+1$. Qubits $8L_x-4$. |
| Term map: source by position and rung parity | OK | `engine/ladder.py:49-62`. Rung phase $\eta=(-1)^{c}$ (`lattice.py:78-82`). Odd $c$ maps to 2x4 `hop4` (column 1, $\eta=-1$). Even $c$ maps to 2x4 `hop7` (column 2, $\eta=+1$). The last rung goes to 2x4 `hop9` (odd column) or 2x3 `hop6` (even column). Bottom and top links have $\eta=i$ in every column, and their hopping element does not depend on site parity, so one interior source is right. Confirmed by my recomputation at $L_x=5$ (odd: `hop12` maps to 2x3 `hop6`, 18 local states). |
| Domain $L_x\ge3$; behaviour at $L_x=2$ | OK | `ladder.py:65-75` raises `ValueError` below 3. The two branches "first column" and "column $L_x-2$" only coincide at $L_x=2$. |
| Local check, exactness of the projected sweep | OK (recomputed) | `local_term_check.py:40-84`. Vertex options at site $s$ depend only on the flux bits of links ending at $s$ (`sector.py:73-82`, `100-135`). Those bits are kept because such a link is still open after site $s-1$. Duplicates on (support ∪ open links) have identical continuations. At the last site no link is open. See N10 for what the check does not cover. |
| Local check: Jordan–Wigner sign, staggering, Gauss law at the support boundary | OK | The support includes the flux bits of the JW sites, and the sign $(-1)^{\sum_{x<z<y}n_z}$ is computed inside the support (`sector.py:236-239`). $\eta_l$ comes from the target's own geometry, so a wrong sign shows (the wrong-sign test case gives `negative`, $\max$ difference 1.414). Hopping changes only flux bits of link $l$ and the vertex blocks of $x$ and $y$, so Gauss's law at neighbouring vertices is untouched. |
| Local check: tolerance $10^{-12}$, verdict by the conductor, $L_x\le8$ | OK | `engine/localcheck.py:21-23`, `103-132`. Measured differences are exactly 0, while a wrong source differs by $\ge0.5$. The 64-bit word gives $8L_x-4\le62$, so $L_x\le8$ (`sector.py:58-59`). |
| Class A counts: what they count, no extrapolated savings, labels | OK (note N9) | `ladder.py:115-148`. $N=896,1530,2164,2798,3432,4066,4700,5334$ for $L_x=3..10$, increment $+634$. Savings are observed only (25, 38, 51, 64). `basis: constructed` carries "not verified by a full check". |
| Encoding recommendation: rule, same-theory comparison, extrapolation label | OK with notes N1, N6 | `engine/stages/encoding.py:120-200`. Rishon and fuzzy rows go under `other_models` and are never ranked. The extrapolated answer says "by extrapolation, not by measurement". |
| Counts: two-qubit rule, best-known table | OK with note N7 | `families.py:61-63`, `counts.py:52-53`. Gate names over all 20 families: two-qubit gates are only `cx`, `cp`, `cz`. No `swap`, `ecr`, `rzz` and no gate on three or more qubits, so "number of gates on two qubits" is right today. |
| Coverage: stage 6 from stored verifications | OK with note N5 | `projects/su2qc-skqd/coverage_rules.json` stage 6. All 8 header-listed evaluation files that resolve show $n_{\rm pass}=n_{\rm circuits}$ with bar $\max\text{dev}\le10^{-10}$. All 9 `compressed_*` verify files are PASS with tol $10^{-10}$ (max error $\le1.6\times10^{-12}$). |
| Coverage: constructed ladders, static ladders, couplings | OK with notes N3, N4 | `engine/coverage.py` `_construction`, `_constructed`. Constructed only at the intersection of the 2x4 and 2x3 stage-3 couplings, $\{(g^2,m)=(4,0.75)\}$. Static ladders are never constructed. |
| Job plan (first-fit decreasing, Dósa bound, cap, wait vs refuse) | OK with note N8 | `engine/stages/survey.py:62-150`. The ordering key is deterministic. The bound is cited correctly (Dósa 2007, doi:10.1007/978-3-540-74450-4_1), and only for memory as the single resource. A job above the whole cap raises `LimitError`; above what is left it waits. |
| Job files: rounding, no submission path | OK with note N11 | `engine/stages/jobs.py:34-44`: ceiling for minutes and for MiB. No scheduler command anywhere in `engine/` or `conductor.py` (grep). Mode 0644. |
| Replay/ledger: reference from `HEAD`, `written`, provenance | OK | `engine/replay.py:120-124`, `418-470`. Ledger seq 11 and 12: `reference_source: HEAD`, `worktree_differs: []`, threads all 1, machine with no host name. Seq 12 has `conductor.dirty: false`. Seq 10 predates the provenance fields. |
| Fork-memory accounting (tester 019) | OK as stated (false kill only) | `engine/limits.py:652-711`. The peak is the polled tree sum and `ru_maxrss` of the job's own process id (from `wait4`), not of all children. The fork copy can only raise the peak, so the error is a false `KILLED_MEMORY`, never a false pass. |
| Time-evolution sign, Trotter order | N/A | No circuit is assembled or evolved in milestone 2. |
| Precision (float64 reference) | OK | The local check is numpy float64/complex128. The conductor is standard library. No float32 or GPU path. |
| Randomness: seeds | OK | CV seeds as `{first, count}` ranges (ledger seq 10–12). The local check is deterministic (`seeds: []`). |
| Tests exercise production code | OK | `tests/acceptance/m2/test_m2_localcheck.py:38-42` call `engine.localcheck.local_term_check`, which runs the registered task and the project script. Expected values come from the stored files. |
| No hard-coded answers in source | OK (minor N12) | Counts, maps and recommendations are computed from files. `G2 = 4.0` in the script is a parameter that cancels in the comparison, not an expected answer. |
| Audit 001 N2 (reference from the working tree) | Resolved | `replay.py:423-427` uses `git show HEAD:<path>` and keeps the reference in memory. |
| Audit 001 N3 (volatile key hides a verdict) | Resolved (limit noted in N13) | `engine/registry.py:106-151`. The check refuses before the run. |
| Audit 001 N4 (stage 6 over-claim) | Resolved | Stage 6 of 2x2–2x4 is now `stored` from verifications of the circuits themselves. |
| Audit 001 N7 (provenance) | Resolved | `rules_sha256` and `generator` are in `results/coverage/coverage.json`. Conductor commit and dirty flag, threads and machine are in the ledger records. |
| Audit 001 N8 (highest stored stage) | Resolved | `highest_case_specific_stored_stage` in every case (2x3-static: 7). |
| Provenance of `results/` | OK (minor N12) | `results/replay/m1-replay.*` regenerated at head seq 12 with the external anchor. `results/tests/*.json` carry the commit. The coverage table carries clone commits, the rules hash and the generator hash. |

## Issues (all NON-BLOCKING), ranked

### N1. The encoding recommended at stage 1 is not the encoding of the circuits used in stages 3–7, and the report does not say so

- **Where.** `engine/stages/encoding.py:146-200` (stage 1), `engine/stages/families.py:201-260` (stage 3), `engine/pipeline.py:98-127`.
- **What happens.**
  - For every ladder, stage 1 recommends `spinnet`. Spinnet is the spin-network encoding, which `five_encodings_skqd_v1/src/fenc/codecs/spinnet.py` defines as `skqd.codec_dedup.DedupCodec`: one qubit per link plus one per vertex.
  - Stage 3 then fetches a frozen family whose header says "codec layout of skqd.codec" with $8L_x-4$ qubits: 12, 20 and 28 qubits at $2\times2$, $2\times3$, $2\times4$. That is the package's original codec.
  - The package codec is none of the three ranked encodings (`spinnet`, `lsh`, `twelve`). In particular `twelve` has $3N_l+2N_s$ qubits (`twelve.py:5-9`).
  - Stages 5–7 then count and check those package-codec circuits.
- **Why it matters.** A reader of `report.json` sees "recommended: spinnet" next to a fetched family and its counts. Nothing says that the counts and checks are of another encoding, or that the recommendation was not applied.
- **Fix (small).**
  - Have stage 3 state the family's encoding, read from the header `conventions`.
  - Have stage 1 or the report say: "the stored families of stage 3 are in encoding X; the recommendation is not applied in milestone 2".
  - Planner: decide whether stage 3 should depend on stage 1.

### N2. Plaquette requests: the coverage table says furthest stage 5, but the pipeline always ends `FAILED` at stage 3 (exit code 3)

- **Where.** `engine/stages/families.py:216-217`, reached from `engine/pipeline.py:113-125`.
- **Probe.** The request `{"lattice": "plaquette", "jmax": 1}` gave stages 0–2 `DONE`, then stage 3 `FAILED: FamilyError: no compressed-circuit family for a 'plaquette' request (ladders only)`, so `furthest_stage_done` was 2. `results/coverage/coverage.json` gives the plaquette cases `furthest_stage: 5`.
- **Same class as tester 020 N3.** A stage that the table allows but that has no code for the case reads as a defect, and `missing` is empty.
- **Fix.** Report such a stage as `STOPPED` ("not built for this lattice in milestone 2"), add it to `missing`, and reserve `FAILED` for checks that ran and disagreed.

### N3. A ladder request without `m` matches evidence at any mass, and the answer does not state which mass it used

- **Where.** `engine/coverage.py:625-628` (`_matches`: the mass is compared only "when both sides know it"); `engine/request.py` has no default for `m`.
- **Probe.** `{Lx: 2, g2: 4}` reaches furthest stage 12, on files made at $m=0.75$. `{Lx: 2, g2: 4, m: 0.1}` reaches furthest stage 0.
- **Why it matters.** The ground-state energy and the diagonal term depend on $m$: $H_{\rm diag}=m\sum_s(\ldots)+\tfrac{g^2}{2}\sum_l(\ldots)$ (`sector.py` docstring, `skqd.hamiltonian.Terms.groups`). The validated request then holds no $m$, so the request hash does not fix the physics.
- **Fix.** Either make `m` required for ladders, or fill in the mass of the evidence and state it in the validated request and the report.

### N4. Stage 1 "extrapolated" ignores the coupling (tester 020 N4(a), still open)

- **Where.** `engine/coverage.py:135-150` (`capability` fallback). The stage-1 fallback has no coupling clause.
- **Probe.** `{Lx: 7, g2: 4, m: 0.1}` gets stage 1 `runnable` with `basis: extrapolated`, so furthest stage 2. At $L_x=2$ the same coupling stops at stage 1.
- **Why it matters.** The count tables exist only at $g^2=4$, $m=0.75$.
- **Fix.** Planner: apply the coupling filter to the extrapolation (the measured sizes must exist at the requested coupling).

### N5. Stage-6 evidence rule `family-header-verifications`: no pass requirement, and 4 of 12 named files are silently not found

- **Where.** `projects/su2qc-skqd/coverage_rules.json`, stage 6, rule `family-header-verifications` (`relative_to: "../.."`, no `require`).
- **Problem 1.** The rule counts any file that exists. Today all 8 resolved files pass ($28/28$, $44/44$, $75/75$). A future failed evaluation file named in a header would still make stage 6 `stored`.
- **Problem 2.** The four `_k5` headers name their files relative to the clone root (`2x2_compression_using_ai_v1/data/c2x2/eval_…_k5_pruned.json`). The files exist, but they are resolved relative to the study folder, so they are dropped without a word. This direction under-claims, so it fails safe.
- **Fix.** Add `"require": {"pointer": ...}` that checks $n_{\rm pass}=n_{\rm circuits}$, or `summary.n_pass` against the bar. Try both bases, or report unresolved names.

### N6. The extrapolation basis "wins at every measured size" does not look at the trend; the margins should be shown

- **Data.** Best step of each encoding (variant `m7`), CZ median over seeds 7, 8, 9, from `five_encodings_skqd_v1/results/counts/m7_*_2x*.json`:

  | Encoding | $2\times2$ | $2\times3$ | $2\times4$ | Growth per column |
  |---|---|---|---|---|
  | `spinnet` | 137 | 495 | 857 | $+358$, $+362$ |
  | `twelve` | 431 | 786 | 1141 | $+355$, $+355$ |
  | `lsh` | 185 | 601 | 1021 | $+416$, $+420$ |

- **Reading.** The spinnet-to-twelve gap shrinks: 294, 291, 284. A straight line through these points crosses near $L_x\approx45$. So for every size the pipeline can reach in practice the extrapolation is very likely right.
- **Why it is still a note.** Agreement at three sizes is not by itself a basis. The output is correctly labelled "not measured".
- **Fix.** Add to the extrapolated answer the margins and per-column slopes at the measured sizes, so a reader can judge it.

### N7. The two-qubit count has no guard for gates on three or more qubits

- **Where.** `engine/stages/families.py:61-63` and `engine/stages/counts.py:52` use `len(gate[1]) == 2`.
- **Problem.** A `ccx` or a three-qubit `unitary` would be counted as zero two-qubit gates. None exists today: all two-qubit gates are `cx`, `cp`, `cz`, and nothing acts on more than two qubits.
- **Fix.** Raise `FamilyError` on any gate with more than two qubits. Do not decompose silently.
- **Related, also minor.** `counts.stage5` builds the plaquette case id from the raw `jmax` (`counts.py:236`). `jmax: 1` gives `plaquette-jmax1`, which matches no case: `DONE` with `best: null` and 0 rows. `jmax: 1.0` gives 6 rows (probe). It cannot be reached through the pipeline today because of N2. Fix: use `float(jmax)`, as `survey.case_id` does, or normalise in `request.validate` (STATUS already lists this).

### N8. Stage 0 does not plan the stage-3 local check of a constructed ladder

- **Where.** `engine/stages/survey.py:216-241`. Only stage 6–7 tasks are planned.
- **Effect.** For $2\times7$, stage 0 says "no job to place", yet stage 3 runs a task with a 1 GiB limit. The machine share is still respected, because `replay.run_task_in_scratch` applies admission itself. The stage-0 plan is incomplete, not unsafe.
- **Fix.** Add `skqd.check.local_terms` to the jobs of a constructed ladder with $L_x\le8$.

### N9. `per_column_increment` assumes two equalities that the code does not check

- **Where.** `engine/ladder.py:136`: `hop3 + hop4 + hop5 + plaq1`.
- **The exact difference.** Adding one column changes the sum by
  $$N(L_x+1)-N(L_x)=n(\texttt{hop3})+n(\texttt{hop5})+n(\texttt{plaq1})+n(\text{rung of column }L_x-1)+\big[n(\text{last rung})_{L_x+1}-n(\text{last rung})_{L_x}\big].$$
  The rung of column $L_x-1$ is `hop4` or `hop7` by parity. The last rung is 2x4 `hop9` or 2x3 `hop6`.
- **Today.** The code's field is exact only because $n(\texttt{hop4})=n(\texttt{hop7})=130$ and $n(\texttt{hop9}_{2\times4})=n(\texttt{hop6}_{2\times3})=52$. The totals $N(L_x)$ are summed directly, so they are right in any case.
- **Fix.** Compute the field as $N(L_x+1)-N(L_x)$, or assert both equalities.

### N10. What the local check does not cover

The source study's full check also assembled every term over all code words and checked closure (`m2_term_identity.py`, "assembly raises if e|s' is not a codeword"). At $2\times5$ it also compared with the package's full matrices. The milestone-2 check compares local tables only.

That is enough given two premises:
- **Locality by construction.** `local_term` uses only support bits. Hopping touches only link $l$ and the vertices $x$ and $y$.
- **The JW parity identity.** "$n_z$ odd iff the $j=\tfrac12$ flux count at $z$ is odd" holds for $j_{\max}=\tfrac12$ at non-static sites. It fails at static sites, which are never constructed.

METHODS §13 should state both premises. Also, "a wrong source differs by $2\max|h|\approx1.41$" (plan §6, METHODS §13) holds for hopping terms. For plaquettes the difference is $0.5$, which is still far above $10^{-3}$.

### N11. Job-file `--time` equals the local CPU limit, with no margin

- **Where.** `engine/stages/jobs.py:82`. METHODS §9 argues that run time is at most CPU time if a core is busy throughout.
- **Why that is thin.** The conductor's own runner allows wall time $10\,T_{\rm CPU}+60$ s (`replay.py`, `run_limited` call). A cluster core may also be slower than this machine, which raises $T_{\rm CPU}$ itself.
- **Effect.** Nothing runs today. A job submitted with this file could be killed by Slurm before its local limit.
- **Fix.** A stated safety factor, for example $2\times$, written into the comment block.

### N12. Small provenance gaps

- The coverage table hashes only `engine/coverage.py`. The table also depends on `engine/stages/encoding.py` (`can_extrapolate`) and has no conductor commit.
- `local_term_check.py:28` fixes `G2 = 4.0` (it cancels in $h_t-\sigma h_{t'}$, since both plaquette sides scale as $1/(2g^2)$). It is written into the output file but not into the ledger `parameters`.
- `engine/pipeline.py:142` uses the private `replay._sha256_file` (tester 021 N-a).

### N13. The volatile check catches flags and verdict words, not numbers

`engine/registry.py:106-151` (METHODS §1.2). A volatile pointer whose subtree holds a numerical result, such as a maximum error, would still remove it from the comparison. The registered pointers today are timing and environment keys only, so there is no effect. Keep the registry review that every new volatile pointer covers metadata only.

## What I did not check

- E1 and every long run, as instructed.
- Replays of E2, CS, E3 and L2. Tester 021 ran them through the acceptance suite.
- The term map rule for $L_x\ge9$. No numerical check exists there; it is labelled "rule only". The translation-invariance argument above (interior rungs repeat with period 2 in $\eta$; bottom and top links and plaquettes do not depend on the column) supports it, but it is an argument, not a check.
- Owner decisions A–G of plan 002 §8 were taken as given.
