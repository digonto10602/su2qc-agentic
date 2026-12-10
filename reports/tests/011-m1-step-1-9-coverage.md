# Test report 011: milestone 1, step 1.9 (coverage table, `conductor.py coverage` and `lookup`)

- Date: 2026-12-10
- Git commit: 47b1323 (HEAD; step 1.7 to 1.9 files are uncommitted in the working tree: `engine/coverage.py`, `conductor.py`, `projects/su2qc-skqd/coverage_rules.json`, `projects/su2qc-encoding/coverage_rules.json`, `tests/unit/test_coverage.py`, `results/coverage/`). Clones: `work/su2qc-skqd` @ 33fed93d, `work/su2qc-encoding` @ 5f4dd14c.
- Prompt in force: `prompts/001-v1-build-plan.md` (section 4 coverage interface, section 5 row 1.9, section 6 coverage rules), under `prompts/000-kickoff.md` part C. Compared with `reports/research/002-survey-existing-pipeline-coverage.md` section 6.
- Mode: step. Cores 7-9 (`nice -n 10 taskset -c 7-9 /usr/bin/python3 -I -B`), `PYTHONDONTWRITEBYTECODE=1`, MemAvailable 16.9 to 20.1 GiB before and after, no systemd scopes used by me.
- Related: `reports/tests/010-m1-step-1-8-replay.md`
- Raw numbers: `results/tests/011-coverage-spotchecks.json`, `011-lookup-probes.json`, `011-lookup-probesS2x.json`, `011-lookup-probesM_.json`, `011-mutations.json`. Scripts: `scratch/tester/covcheck.py`, `lkdrive.py`, `mutate.py`. Regenerated tables: `scratch/tester/cov*/`.

## Verdict: PASS on every done-check, with two findings that make the table state wrong against the files (F1, F2) and four smaller ones (F3 to F6)

The code does what plan section 4 to 6 say, and all locked tests pass. But the plan's own rule for stage 10 and the builder's per-encoding rule for the plaquette each miss evidence that exists in the clones. F1 changes a `furthest_stage` (2x3: 9 against 13). These are rule-data changes (plan section 6 row 10 for F1), so the planner or coordinator decides. I did not touch rules or source.

## Commands
1. `python3 -I -B -m unittest discover -s tests/acceptance/m1 -p test_m1_coverage.py -v`
2. `scratch/builder/run_filtered.py tests/unit 'test_*.py'`; `-s tests/guard`; `-p test_coverage.py -s tests/unit`; `~/.claude/bin/acceptance-check`; `-p test_m1_replay.py -k TestReplayCommandLine` (replay command line only, as asked)
3. `conductor.py coverage --out scratch/tester/cov` (and `cov_h1`, `cov_h2`, `cov_h3`: other working folder, `PYTHONHASHSEED` 1, 2, 7) and `cmp` against `results/coverage/`
4. `scratch/tester/covcheck.py` (491 evidence cells re-hashed; targeted re-reads), `lkdrive.py` (60 `conductor.py lookup` calls), `mutate.py` (11 rule mutants on a temporary project root, `engine.coverage.generate(root)`; the real rules never edited)

## Done-checks

| check | expected | got | tolerance | verdict |
|---|---|---|---|---|
| `test_m1_coverage.*` | 15 OK | 15 OK, 14.0 s wall, 12.6 s user + 1.2 s sys | none | PASS |
| unit folder via `run_filtered.py` | OK | 225 OK, 36.5 s wall, 19.3 s user + 3.9 s sys | none | PASS |
| `tests/unit/test_coverage.py` alone | 24 OK | 24 OK, 10.2 s wall, 9.1 s user | none | PASS |
| `tests/guard` | OK | 11 OK, 3.5 s | none | PASS |
| `acceptance-check` | PASS | `PASS: tests/acceptance matches acceptance-v1` | none | PASS |
| `test_m1_replay.TestReplayCommandLine` | OK | 1 OK, 4.0 s | none | PASS |
| `conductor.py coverage --out scratch/tester/cov` against `results/coverage/` | identical | `coverage.json` (155 918 bytes) and `coverage.md` (26 518 bytes) byte-identical; no timestamp in either file; 2.6 s | none | PASS |
| same, other working folder, `PYTHONHASHSEED` 1, 2, 7 | identical to each other | identical (h1 = h2 = h3) | none | PASS |

Note on the table being a pure function. The step 1.10 builder added `projects/su2qc-skqd/registry/m1_gates_more.json` (mtime 16:15) after my first regeneration (16:10, byte-identical). A regeneration after 16:15 differs from `results/coverage/` in exactly one place: `generic.registered_tasks` gains `CV_2x2_info`, `H0_dryrun`, `H0_model`, `L2` (and the header line of `coverage.md`). Every case, stage state and evidence list is identical (checked by removing that key). So the table is a function of clone files + rules + registered tasks, as designed, but `results/coverage/` is stale once step 1.10 lands and must be regenerated in that commit.

## Rules are data

`engine/coverage.py` (628 lines) contains no ladder size, coupling, encoding name, path or glob of the clones (grep for `2x`, `g2`, `jmax`, `0.75`, `quantinuum`, `encod`: only the docstring, field names of the request, the case-id format `ladder-2x{Lx}`, and the generic code reading rules). Sizes come from the rules `discovers` flags, couplings from file pointers, encodings from the gate-table rows. Eleven rule mutants (below) each change the table, ten of them in the expected place.

## Evidence spot-checks (independent: `covcheck.py` opens the files itself)

All 491 evidence cells of the table (318 distinct files): file exists, SHA-256 recomputed equals the table value. 0 bad. Targeted re-reads:

| # | cell | expected (from the file) | got in table | verdict |
|---|---|---|---|---|
| 1 | 2x2 stage 1, `five_encodings_skqd_v1/results/counts/compressed_twelve_2x2.json` | `provenance.parameters` g2 = 4.0, m = 0.75 | {g2 4.0, m 0.75}, 9 files | PASS |
| 2 | 2x4 stage 5, `compressed_twelve_2x4.json` | g2 = 4.0 | g2 4.0 | PASS |
| 3 | 2x3 stage 3, family `compressed_circuit_llm_2x3_classA.json.gz` | header lattice `2x3`, g2 4.0, m 0.75 | `2x3`, {4.0, 0.75} | PASS |
| 4 | 2x4 stage 3 `..._2x4_classA_v1.json.gz` | lattice `2x4`, g2 4.0 | same; 4 files (v1, v2, A, B) | PASS |
| 5 | 2x5, 2x6 stage 3, `ladder_2x5_2x6_v1/families/2x5_classA.json.gz` | header has no g2, m; read from `exact_2x5_2B=0.json` (4.0, 0.75) | {4.0, 0.75}; 2 files each (the `_operator` files correctly not matched) | PASS |
| 6 | 2x3 stage 7, `data/references.json` | keys with g2 1.0 (m 0.1875), 2.0 (0.375), 4.0 (0.75); static keys `r=1`, `r=2` at g2 2.0 and 4.0 | table: 6 plain + 4 static items, same couplings | PASS |
| 7 | 2x2 stage 11, `H0_2x2_ibm_kingston/counts` | 30 count files + `session.json` | 30 + 1 | PASS |
| 8 | 2x2 stage 8 `H0_2x2_prep/circuits` | 60 files | 60 | PASS |
| 9 | 2x3 stage 13, `explain/*2x3*.html` | 6 pages | 6 | PASS |
| 10 | plaquette, `results/crosscheck/gate-table.json` | 5 rows `final`: twelve, spinnet, lsh, rishon, fuzzy, with their `model` text | same 5, same model texts; j_max = 1: 3 final + rishon and fuzzy as "not applicable" | PASS |
| 11 | plaquette stage 2 archive counts | lsh 29, rishon 23, spinnet 23, twelve 22 entries | same | PASS |
| 12 | 2x4 stage 10, `2x4_compression_using_ai_v1/noise/data/results/index.json` | exists | stored | PASS (but see F1) |

Report 002 section 6, ten differences, against the generated table: (1) static stops at 7: yes, 2x3-static stages 2, 7, 9 stored only; (2) no IonQ at 2x2: not visible (the table does not name vendors); (3) 2x3 hardware K1 pilot: stages 11, 12 stored; (4) 2x4 beyond stage 8: stages 8, 10 stored; (5) 2x5, 2x6 listed with 3, 5, 6, 7 stored; (6) only g2 = 4.0 has circuits: yes, g2 = 5.5 turns stages 1, 3, 5 to missing with "stored files exist only at g2 = [4.0]"; (7) five encodings, three plus two: yes; (8) 2x2 j_max = 1 truncation check: named in the "not covered" text; (9) plaquette stops before stage 8: furthest 5, stage 6 missing; (10) 2x2 stage 13 missing: yes.

## Lookup probes (CLI, `conductor.py lookup`, exit codes 0 covered / 1 not covered / 2 error; every call 2.7 to 3.0 s)

Stage string: 0..13, S stored, R runnable, O needs-owner, - missing, p optional.

| request | rc | furthest | stages | why it stopped / what is missing |
|---|---|---|---|---|
| 2x2, g2 4, m 0.75 | 0 | 12 | `RSSSpSRSSSSSS-` | stage 13: no tracked page (matches the test: 12 reached) |
| 2x3 | 0 | 9 | `RSSSpSRSSS-SSS` | stage 10 (see F1) |
| 2x4 | 0 | 10 | `RSSSpSRSSSSO--` | stage 11 needs-owner (hardware) |
| 2x5 | 0 | 0 | `R-SSpSSS-S-O--` | stage 1 missing: no gate-count file for this size; stored 3, 5, 6, 7 |
| 2x6 | 0 | 0 | same as 2x5 | same |
| 2x7 | 0 | 0 | `R-S-p-OO-S-O--` | stage 1 missing; stage 3: "building one by placing the existing 2x4 pieces is later work (milestone 2)"; stages 6, 7 needs-owner |
| 2x10 | 0 | 0 | same as 2x7 | same |
| 2x3 static [0,5] | 0 | 0 | `R-S-p--S-S----` | stage 1 missing; stage 3 names `circuits_ir.py` NotImplementedError; stage 7 stored (r = 1, 2 references) |
| 2x4 static, 2x2 static | 0 | 0 | `R-S-p----S----` | stage 7 missing (no stored static reference) |
| 2x3, g2 5.5 | 0 | 0 | `R-S-p---SS-SSS` | stage 1: stored files exist only at g2 = [4.0] |
| 2x2, g2 5.5, no m | 0 | 0 | `R-S-p---SSSSS-` | same; stages 8, 10-12 still "stored" (F3) |
| 2x3, g2 2, m 0.375 | 0 | 0 | `R-S-p-RSSS-SSS` | stage 7 stored; stages 1, 3, 5 missing |
| 2x3, g2 2, m 0.75 (wrong m) | 0 | 0 | stage 7 missing | m checked |
| 2x3, j_max 1 | 1 | null | none | "ladders exist at j_max = 1/2 only ..." |
| 2x3, pure gauge (`quarks` false) | 1 | null | none | "the ladder code always carries staggered quarks ..." |
| plaquette j_max 1/2 | 0 | 5 | `RSSSpS--------` | stage 6 missing (no registered task or stored full check) |
| plaquette j_max 1 | 0 | 5 | same | same |
| plaquette j_max 1.5 | 1 | null | none | names stored j_max values [0.5, 1.0] |
| plaquette with quarks | 1 | null | none | "single plaquette is pure gauge" |
| square 3x3 | 1 | null | none | "only open two-leg ladders and the single plaquette are covered" |
| ladder with Ly = 3; periodic; Lx = 1; Lx = -3; `boundary` "OPEN" | 1 | null | none | each names the matching reason (legs, boundary, Lx < 2; "OPEN" capital is refused as not "open") |
| malformed: `{}`, no `lattice`, Lx "four", Lx 2.5, Lx true, unknown field, no g2 for a ladder, JSON list, `jmax` true, `jmax` "1/2", g2 "4.0", static sites duplicated, static sites a string, static site 9 on 2x2, bad JSON, empty file, missing file, a folder, no argument | 2 | | | error on standard error with the field named |
| g2 = -4, g2 = NaN (JSON `NaN`), Lx = 10^30 | 0 | 0 | stage 1 missing | answered, not rejected (F4) |
| duplicate JSON key (`lattice` twice) | 0 | | | last key wins silently (F5) |

All 11 "not covered yet" answers carry a non-empty `missing` list with a text naming what is missing (the acceptance test requires this and passes). Exit codes behave as specified in all 60 calls. Wall time per `lookup` 2.7 to 3.0 s (the table is regenerated at each call; fine for now).

## Mutation (11 rule changes in a temporary root `scratch/tester/mutroot`, the real rule files untouched)

| mutation | effect on the table | verdict |
|---|---|---|
| stage 5 glob misspelled | 2x2, 2x3, 2x4 stage 5 missing, furthest 12/9/10 becomes 4 | changed (PASS) |
| stage 7 g2 pointer misspelled | couplings of 2x2, 2x3, 2x3-static, 2x4 change | changed |
| plaquette j = 1 gate-table path misspelled | case `plaquette-jmax1.0` disappears | changed |
| stage 6 `max_Lx` 4 to 2 | 2x3, 2x4 stage 6 missing, furthest 9, 10 becomes 5 | changed |
| stage 8 index name misspelled | 2x4 stage 8 missing, furthest 10 becomes 7 | changed |
| stage 3 second glob `classA` to `classB` | evidence paths change | changed |
| stage 1 g2 pointer replaced by the m pointer | couplings of 2x2, 2x3, 2x4 change | changed |
| static allowed stages plus "3" | evidence/reason text changes | changed |
| plaquette `final_status` renamed | both plaquette cases: stage 2, 3 missing, furthest 5 becomes 1 | changed |
| `never_evidence` emptied | none: no matching `account_check` file is hit by any glob in this clone | equal (the unit test `test_account_files_are_never_evidence` covers it) |
| stage 11 fallback `needs-owner` to `missing` | 2x4, 2x5, 2x6 stage 11 `O` becomes `-` | changed |

## Findings

**F1 (table says "missing" where files exist; changes a furthest stage; plan section 6 row 10 is the cause).** The rule `noise-campaign-index` assigns `2x{Lx}_compression_using_ai_v1/noise/data/results/index.json` to the size in the folder name. The one existing index sits in the 2x4 folder but lists the whole campaign: 204 items, of which lattice 2x2 6, 2x3 82 (5 `noisy_skqd`, 21 `noise_behaviour`, 21 `skqd_energy`, 30 `analytic_f`, 3 `accuracy`, 2 `engine_validation`), 2x4 116. All 204 listed files exist. The 2x3 noisy results are also stored as files under `2x3_compression_using_ai_v1/noise/data/results/2x3/.../quantinuum_h2_2/noisy_skqd.json` (header `lattice: 2x3`). Result: the table gives 2x3 stage 10 "missing" and `furthest_stage` 9, while with those files stages 6 to 13 are all stored, runnable or optional, i.e. furthest 13. Guess: the plan author read the path, not the index content. Fix is rule data: read `lattice` from each index item (a `json-items` rule kind) or glob the `noise/data/results/2x{Lx}/` folders.

**F2 (plaquette fuzzy has no stage 2/3 evidence although the gate table cites it).** The glob `compress/archive/{encoding}/entries/*.json` is run for the row names. The `fuzzy` row's headline in the gate table is `fuzzy_ub:r10-F1-010 + 4 x fuzzy_link:r02-F2-001`; the clone has `compress/archive/fuzzy_ub/entries` (41 entries) and `fuzzy_link/entries` (4). The glob misses both, so 4 of 5 encodings show archive evidence (lsh 29, rishon 23, spinnet 23, twelve 22). Case-level state (stage 2, 3 stored) is unchanged; the per-encoding statement "fuzzy has no adopted circuits" is silently implied. Guess: the builder mapped encoding name to folder name one to one. Fix: take the folders from the gate table's `units` keys.

**F3 (builder ambiguity 3, my view below).** At g2 = 5.5 the stages 8, 10, 11, 12 stay "stored" with only a `coupling_note` because the hardware, vendor and validation files carry no (g2, m) (checked: no g2 or m key in `QN_2x2.json`, `CV_2x2_info.json`, `circuits_2x2/index.json`, `H0_2x2_ibm_kingston/session.json`). The statement "stored at this coupling" is not checked.

**F4 (small).** g2 = -4, g2 = NaN and Lx = 10^30 are not rejected as malformed; they are answered (covered, furthest 0). A non-positive or non-finite coupling is not a physical request.

**F5 (small).** A request with a repeated JSON key is accepted (last wins). The plan's METHODS section 1 refuses repeated keys in `compare`; the same rule is not applied to requests.

**F6 (small, logic).** `runnable` at stage 6 is kept when the requested g2 appears among "couplings found in the files" of the case. For 2x3 at g2 = 2.0 the couplings come from the stage-7 references, not from the coupling at which the registered gates (E2, CS, E3) run, so "runnable at g2 = 2" is not shown by any file. Also the lookup answer has no `highest_stored_stage` field (the table has it).

## My view on the builder's seven ambiguities (I do not decide them)

1. **Furthest 0 for 2x5, 2x6, static; `highest_stored_stage` added.** Keep the strict definition of `furthest_stage` (plan section 3 and METHODS section 7 define it; the locked tests need it: static furthest less than plain). The extra field is a good idea. But the lookup answer omits it (table only): add it, and a short "stored beyond the gap: 2, 3, 5, 6, 7" to the answer, otherwise a user asking about 2x5 reads "furthest 0" and misses that circuits and exact references exist. Whether stage 1 (gate-count comparison of encodings) should block a size that has frozen circuits is a plan question.
2. **Static placements not matched to sites.** A real limit: the clone stores references for site pairs (0, 2) (`r=1`) and (0, 4) (`r=2`) at 2x3 only (`scripts/gate_E3.py`, keys `2x3+static(0, 2)`). A request with sites [2], [0, 1] or [0, 5] still gets stage 7 "stored". The acceptance test passes [0, 2] and expects stored, so a match is feasible. I suggest a placement table in the rules, taken from `gate_E3.py`, and "missing, with the stored placements named" otherwise; at least the existing note should appear in the lookup output (it is in the stage entry; I saw it).
3. **Hardware/vendor files without (g2, m), kept as stored with a note.** Defensible, but wrong in spirit at another coupling (F3). A safer rule: such a stage inherits the coupling of the stage-3 circuit family it was built from (all stored circuits are at g2 = 4.0), and is `missing` at another g2 with that reason.
4. **Pure-gauge ladder "not covered".** Agrees with plan section 6 ("ladders ... quarks": the ladder code always carries quarks; kickoff part C accepts ladders "with quarks and static charges"). Correct for milestone 1.
5. **2x7: "covered, furthest 0" or "not covered yet"?** Kickoff part C says to accept any open 2xLx ladder, to build longer ones from the 2x4 pieces, and to report the furthest stage and why it stopped; "not covered yet" is for what is out of scope (periodic, more legs, other lattices, other j_max, no quarks). So I read "covered, furthest 0, stopped at stage 1" as the better fit, provided the answer says plainly that the 2x4-piece construction is not implemented yet (the stage 3 reason says so; the headline stop reason names stage 1 only). Wording suggestion: stop reason for sizes without a case should mention that stage 3 would be built from the 2x4 pieces (milestone 2). A reader of "covered" next to "furthest 0" could think the pipeline works at 2x7. The owner should confirm the reading.
6. **Stage-1 matching includes `general_*` and `m7_*`.** Matches the plan's glob (`*_2x{Lx}.json`) and the files are gate counts of the same sizes; harmless. The table does not distinguish the variants (9 files per size, 3 encodings x 3 variants), so it cannot say which encoding is recommended. Fine for stored-or-not.
7. **Plaquette fuzzy folders `fuzzy_link`, `fuzzy_ub`.** Not right in the source repository: the gate table itself cites both folders for `fuzzy` (5 times each), and the clone has 41 + 4 entries there plus their `-pre-008` archives (correctly not counted). See F2.

## Other checks

- Clones read-only: `git status --porcelain` of `work/su2qc-skqd` still lists only the three copied untracked study folders; `work/su2qc-encoding` clean; both clean as before.
- Kernel "Killed process" count 99 before, 102 after. The three new kills (16:13:56, 16:14:04 and one near it) are in `su2qc.slice/run-p...scope` (another session's slice, python at 1.5 GiB), not in `su2qc-agentic-*` scopes; I started no memory-limit test and no `systemd-run` scope. Expected 0 new from me: 0.
- Not run (as instructed): `conductor.py coverage` without `--out` (would overwrite `results/coverage/`); the remaining replay tests (verified in report 010).
