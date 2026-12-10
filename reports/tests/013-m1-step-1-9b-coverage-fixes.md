# Test report 013: milestone 1, step 1.9b (builder's answer to report 011)

- Date: 2026-12-10
- Git commit: 0142135 (HEAD; step 1.9b files uncommitted: `engine/coverage.py` (769 lines), `conductor.py`, both `coverage_rules.json`, `tests/unit/test_coverage.py` (35 tests), regenerated `results/coverage/`). Clones `work/su2qc-skqd` @ 33fed93d, `work/su2qc-encoding` @ 5f4dd14c.
- Prompt in force: `prompts/001-v1-build-plan.md` section 4 to 6 under `prompts/000-kickoff.md` part C and rule 10 ("never type a number by hand").
- Mode: step. Cores 7-9 (`nice -n 10 taskset -c 7-9 /usr/bin/python3 -I -B`), MemAvailable 18.3 GiB before, no systemd scope of mine, kernel "Killed process" count 104 before and 104 after (0 new).
- Related: `reports/tests/011-m1-step-1-9-coverage.md` (findings F1 to F6), `reports/tests/012-m1-step-1-10-replay-evidence.md`
- Raw numbers: `results/tests/013-lookup-probes.json` (+`S2x`, `M_` parts), `013-lookup-probes-static-etc.json`. Scripts: `scratch/tester/lkdrive2.py`, `lk3.py`, `mutate2.py`. Regenerated tables `scratch/tester/cov2_1`, `cov2_5`, evidence `scratch/tester/ev_out`.

## Verdict: PASS (all done-checks and all claims verified; two judgements go against the builder: the `n_rows` filter and stage 13 not inherited)

No failing check. Two things I would change (J1, J2), neither alters a state of any case in this clone except the stage 13 display at another coupling.

## Done-checks

| check | expected | got | verdict |
|---|---|---|---|
| `test_m1_coverage.*` | 15 OK | 15 OK, 11.4 s | PASS |
| `test_m1_replay.TestReplayCommandLine` | OK | 1 OK, 3.4 s | PASS |
| unit folder via `run_filtered.py` | 244 OK | 244 OK, 34.1 s wall, 17.6 s user + 3.5 s sys | PASS |
| `tests/unit/test_coverage.py` | 35 OK | 35 OK, 10.5 s | PASS |
| `tests/guard` | OK | 11 OK | PASS |
| `acceptance-check` | PASS | `PASS: tests/acceptance matches acceptance-v1` | PASS |
| `coverage --out` against `results/coverage/` | byte-identical | `coverage.json` (267 403 B) and `coverage.md` (28 386 B) identical for `PYTHONHASHSEED` 1 and 5, from another working folder | PASS |
| evidence cells (all) | file exists, SHA-256 equal | 769 cells, 551 distinct files, 0 bad (was 491/318 before) | PASS |
| `conductor.py evidence --out scratch/tester/ev_out` | identical to `results/replay/` | rc 0; `m1-replay.json` and `m1-replay.md` byte-identical; 8 of 8 EQUAL, chain verifies, head seq 7 `b7c76627...`; `ledger/runs.jsonl` md5 `d48160d2...` and folder listing unchanged (the command only reads it); missing ledger gives rc 2 `EvidenceError` | PASS |
| unit test of `evidence` (tester 012 N4) | exists | `TestEvidenceCommand` in `test_coverage.py` (exit 0, 1 for a non-EQUAL row, 1 for a damaged chain, 2 for a missing ledger) plus `tests/unit/test_evidence.py` for the report | PASS |

## Builder's claims, one by one

| claim | check | result |
|---|---|---|
| F1: 2x3 stage 10 stored from 77 non-empty files, furthest 9 to 13 | table: 77 evidence cells, all from `noise-campaign-items` (analytic_f 30, noise_behaviour 21, skqd_energy 21, accuracy 3, engine_validation 2), all exist and are non-empty; `ladder-2x3` furthest 13, highest stored 13 | PASS |
| 2x4 stage 10: 112 files plus `QN_2x4.json` | 113 cells (112 items + 1 `noise-gate-qn`) | PASS |
| 2x2 stage 10 | 1 cell (`QN_2x2.json`) | as stated |
| F2: plaquette fuzzy folders from the gate table | encoding `fuzzy` has `archive_folders` [`fuzzy_link`, `fuzzy_ub`], 45 entries for stages 2 and 3 (4 + 41); `-pre-008` folders not counted; j_max = 1 table has no fuzzy (not applicable) | PASS |
| F3/F6: `inherit_coupling_from: "3"` on stages 6, 8, 10, 11, 12 | rules confirm; lookup 2x2 at g2 = 3.0 gives `R-S-p----S----` (stages 6, 8, 10, 11, 12 missing); 2x3 at g2 = 2, m = 0.375: stage 6 now missing (was "runnable" in report 011) | PASS |
| F4/F5: validation | g2 = -4: exit 2 "must be positive"; g2 NaN: exit 2 "finite"; jmax NaN: exit 2; Lx = 10^30: exit 2 "absurd (more than 1000)"; repeated `lattice` key: exit 2 naming the key; nested repeated key (`static_sites` twice in one request): exit 2 | PASS |
| static placements | [0,2] and [2,0] give stage 7 stored with key `2x3+static r=1|g2=4.0|2B=0`; [0,4] at g2 = 2 gives `r=2|g2=2.0`; [0,3], [0,1], [2], [0,5] give stage 7 missing, naming "2x3 sites [0, 2]; 2x3 sites [0, 4]; static_sites [0, 3] are not among them"; [0,4] at g2 = 3 missing with "stored files exist only at g2 = [2.0, 4.0]"; 2x2 and 2x4 static: missing | PASS |
| `highest_stored_stage`, `stored_beyond_gap(_text)` in every lookup answer | present in every covered answer of the probe set; 2x5: "stored beyond the gap: stages 2, 3, 5, 6, 7, 9"; static 2x3: "2, 7, 9"; plaquette: "none" | PASS |
| 2x7+: "covered, furthest 0" with the milestone-2 reason | stop reason starts "ladders beyond the stored sizes are built from the 2x4 pieces in milestone 2 - not built yet. stage 1: missing ..." | PASS |

## Lookup answers that changed since report 011 (all 56 probes re-run)

| request | before (011) | now |
|---|---|---|
| 2x3, g2 4 | furthest 9, stage 10 missing | furthest 13, every stage stored, runnable or optional |
| 2x5, 2x6, 2x7, 2x10 | furthest 0, no hint | furthest 0, plus `stored_beyond_gap` [2, 3, 5, 6, 7, 9] (2x5, 2x6) or [2, 9] (2x7+) |
| 2x7+ stop reason | stage 1 only | milestone-2 text first, then stage 1 |
| 2x2, g2 5.5 | stages 8, 10, 11, 12 still stored | missing |
| 2x3, g2 2, m 0.375 | stage 6 runnable | stage 6 missing |
| 2x3 static [2], [0,1], [0,5] | stage 7 stored | stage 7 missing, placements named |
| 2x3 static [0,2] / [0,4] | stored | stored, evidence reduced to the matching key (r=1 / r=2) |
| g2 = -4, NaN; Lx = 10^30; repeated key | answered | exit 2, field named |
| 2x2, 2x4, plaquette, not-covered answers, other malformed requests | as before | unchanged (same states, same exit codes) |

## Mutation of the new features (temporary root `scratch/tester/mutroot2`, real rules untouched)

| mutation | effect | verdict |
|---|---|---|
| stage 11 `inherit_coupling_from` removed | 2x2 at g2 = 3: stage 11 becomes stored (`rmsmommmmsmsmm`) | features covered |
| static placement quote replaced by a text not in `gate_E3.py` | lookup [0,2]: stage 7 missing | covered |
| static placement `r=2` sites changed to [0,5] | lookup [0,4]: stage 7 missing | covered |
| `json-items` `file_pointer` misspelled | 2x3 furthest 13 becomes 9 | covered |
| `json-items` `item_case` regex broken | 2x3 furthest 13 becomes 9 | covered |
| `json-items` without `where_positive` | table changes (the 15 `noisy_skqd` files appear), no state changes | see J1 |
| plaquette `archive_folders_field` removed | table changes (fuzzy folders vanish), case states unchanged | covered |

## Judgements (my views, not decisions)

**J1. `where_positive: ["/n_rows"]` is the wrong filter.** The six 2x2 items (and 5 for 2x3, 4 for 2x4) with `n_rows = 0` are all `test: noisy_skqd`, files of 173 to 201 kB. I opened the 2x3 one: it holds `noise` (per-circuit results for B = 0 and B = 1), `summary` (shots 28 800 to 41 400, `acceptance`, `f_hit`, bootstrap confidence intervals, `CV3_dE`), a `budget_entry` and a `provenance` with `noise_spec_sha256` and the sparse-trajectory engine. So they are the real noisy SKQD runs, not empty results: `n_rows` counts rows of a table that this test type does not have. Across the 15 index items with `n_rows = 0`, all are `noisy_skqd`; every other item type has `n_rows > 0`. The filter therefore removes exactly the headline noisy-simulation files and keeps the secondary ones. No case state changes today (stage 10 is stored for 2x2, 2x3, 2x4 either way), but the evidence list is incomplete and a future size with only `noisy_skqd` files would be wrongly "missing". A size or file-size test (> 0 bytes), or a pointer into the file such as `/noise` being non-empty, would fit the data. The builder's statement that "the six 2x2 items are empty" is not true.

**J2. Stage 13 not inherited.** I looked at the six 2x3 pages: they print their coupling (`g^2=4` 1 to 8 times; the two results pages also mention `g^2=1`, `1.5`, `3`). They show results at $g^2 = 4$, so at another $g^2$ the lookup still says "stored beyond the gap: stages 2, 9, 13" for 2x3 at g2 = 3.0 and 5.5. I would inherit stage 13 from stage 3 like 8 to 12, or at least not count it in `highest_stored_stage` there. Not a physics error, a claim that is stronger than the files.

**J3. Static placement table in the rules (rule 10).** Acceptable, in my view, with one hole. It is a mapping of identifiers (which site pair gave which reference key), not a physics number or result; it is not used to produce any reported number; and it is guarded: a placement counts only if the quoted text sits in `scripts/gate_E3.py` of the clone, and the rule data would fail visibly (stage 7 missing) if the script changed. I confirmed the quoted tuple lines in the clone (line 51: `((3, (0, 2)), (3, (0, 4)))`). The hole: the quote proves the pair (0, 2) exists, not that it produced the key `r=1`. That link is made in lines 91 and 95 of the same script (`r1 = models["2x3+static(0, 2)"]...` then `refs[f"2x3+static r=1|..."] = ... r1...`). Two more quotes (`models["2x3+static(0, 2)"].reference` and the `r=1` line) would make the guard cover the link. Deriving the table purely from the files is not possible: `references.json` stores only `r=1` and `r=2`, the site numbers exist only in the script. Reading the Python source for the pairs is the closest "from the files" option, and the owner may prefer that over a typed list; it is the owner's call under rule 10.

**J4. `inherit_coupling_from: "3"` for 6, 8, 10, 11, 12.** Reasonable: all stored circuits, hardware runs and noise results derive from the stage-3 families at $g^2 = 4.0$ (the families carry g2 and m). Caveat to keep visible: it is an inference (verified here only by the facts that no g2 or m key exists in those files and that the circuits are at 4.0), already stated in the stage `why` text. For a size with no stage 3 family (2x5, 2x6 at stage 6 only through classA/B families, fine) the inheritance is skipped, as intended.

## Other checks

- Clones read-only: `git status --porcelain` of `work/su2qc-skqd` lists only the 3 copied study folders; `work/su2qc-encoding` clean.
- `conductor.py coverage` without `--out` was not run (it would overwrite `results/coverage/`); `lookup` regenerates the table in memory, about 2.8 s per call (56 probes: 137 s total, each below 3 s).
- Timings of every check below 2 minutes of CPU.
