# History rewrite of 2026-12-10 (owner decision: public repository)

Before the first push, every commit was rewritten with `git filter-branch --tree-filter` (script `scratch/coordinator/scrub_tree.sh`, not committed): the login name and home-folder paths were replaced by `~` (bare login name by `<login>`). Commit messages, authors, dates and all other file contents are unchanged; the ledger `ledger/runs.jsonl` is byte-identical. Five files in the final tree changed (reports/tests/009, 012, 014; results/tests/006, 008); `tests/guard/test_confine.py` was changed in a normal commit first.

Reports and STATUS written before the rewrite cite the OLD commit ids. Use this table to translate. Tag `acceptance-v1`: old ecf454d -> new be50dfa (the locked files under `tests/acceptance/` are unchanged; `acceptance-check` PASS after the rewrite).

| # | old | new | subject |
|---|---|---|---|
| 1 | 2bb5077 | 375b2ed | Set up su2qc-agentic from starter zip; confine-writes hook with tests |
| 2 | b570d37 | 475b60d | Day 1: clones recorded, source-repo changes listed, STATUS started (reports/research/001) |
| 3 | 49ac5c4 | e8f0f44 | Desktop share: cores 7-9, <=3 GiB, 18-19 never; hook enforces taskset/numactl share and fi |
| 4 | ecf454d | 1250853 | acceptance: lock acceptance-v1 - prompts/001-v1-build-plan.md: milestone 1 (conductor core |
| 5 | f15e6e2 | d22d195 | Owner memory reserve 2 GiB; ignore runs/ and ledger locks |
| 6 | 5404898 | 5fe52dc | STATUS: plan 001 in force, acceptance-v1 locked, M1 steps 1.0-1.1 to builder |
| 7 | 3d949a6 | 34c2ae6 | Usage guard: statusline records rate limits; checkpoint at 90%, no new agents at 95%; resu |
| 8 | 41507d8 | cba1d60 | M1 steps 1.0-1.1: conductor stubs and runner with limits and machine share (prompts/001, r |
| 9 | e63ae20 | eb38627 | STATUS: step 1.2 + runner fixes F1-F5 to builder |
| 10 | cde6fdf | 27d8751 | M1 step 1.2: 2-minute test wrapper (test2m); runner fixes F1-F4, scopes named su2qc-agenti |
| 11 | 9ef2b9a | 9461fa8 | STATUS: resume notes before usage checkpoint (next: F6, then step 1.3) |
| 12 | aadb34f | 389d8c2 | STATUS: paused at 89% five-hour usage; F6 built, awaiting tester (checkpoint 20261210T1721 |
| 13 | b46131a | af8ace5 | STATUS: resumed after usage reset; tester F6, builder step 1.3 |
| 14 | 0e8e9d0 | cf84180 | M1 step 1.2b: test2m --cores N for multi-core tests (F6) (prompts/001, reports/tests/003) |
| 15 | fd87ab3 | 72496e3 | STATUS: F6 done (0e8e9d0); step 1.3 running |
| 16 | 2eae893 | cf7189c | STATUS: step 1.3 built, tester running; step 1.4 building |
| 17 | 08a7df6 | 2fded39 | STATUS: 1.4 built; 1.5 building; 1.3 under test |
| 18 | 5b92143 | 1c04509 | M1 step 1.3: Equal/Exact comparison tool and conductor.py compare (prompts/001, reports/te |
| 19 | 9895029 | ece69cd | STATUS: 1.3 done (5b92143); 1.4 under test; 1.5 building |
| 20 | 53edf30 | c838f6a | STATUS: 1.5 built; 1.6 building (fresh builder) |
| 21 | b8dbeb4 | c85fded | M1 step 1.4: append-only hash-chained ledger (prompts/001, reports/tests/005) |
| 22 | b7461ca | 8c86024 | STATUS: 1.4 done (b8dbeb4); 1.4b, 1.5 test, 1.6 running |
| 23 | 4456a8f | c635917 | STATUS: 1.4b built, awaiting tester |
| 24 | 572bc14 | ac7e0be | Ignore graphify-out (regenerable code map) |
| 25 | 12cc60c | 06243c7 | M1 step 1.5: task registry with closed schema, task hash, loaders (prompts/001, reports/te |
| 26 | 6b6b1e5 | 6601a14 | STATUS: 1.5 done (12cc60c); 1.4b+1.6 under test; 1.7 building |
| 27 | 39b87fe | 8e174f6 | STATUS: 1.7 built; 1.8 building |
| 28 | a0b67ae | beb3da6 | M1 step 1.4b: ledger S1 (sha256-or-null under inputs/outputs/references), value-pattern wo |
| 29 | 892c3f7 | 283debb | M1 step 1.6: OpenSSH signature check and guards (protected paths, thresholds, paid and lon |
| 30 | 1d0f049 | a1e6a8a | STATUS: 1.4b, 1.6 done; 1.7+1.8 under test; 1.9 building |
| 31 | 822896b | e77179d | M1 step 1.7: environments table and m1 gate registry (E2, CS, E3, L3) (reports/tests/009) |
| 32 | 9b1461f | 4fca0a0 | M1 step 1.8: replay in scratch copies with limits, Equal comparison and ledger record (rep |
| 33 | 47b1323 | 3cf4423 | STATUS: 1.7, 1.8 done; 1.9 under test; 1.10 building |
| 34 | b1b3ffa | 89f2261 | STATUS: 1.10 built (8/8 replays EQUAL), under test |
| 35 | f3eca3d | a212689 | M1 step 1.9: coverage table generated from the clones; conductor.py coverage, lookup (and  |
| 36 | 0114447 | b4b9e7c | STATUS: 1.9 done (f3eca3d); 1.9b running; interim coverage decisions |
| 37 | 707e46a | 459f1c6 | M1 step 1.10: four more gates registered (L2, CV_2x2_info, H0_dryrun, H0_model); 8/8 repla |
| 38 | 2a884e6 | 9225cc7 | STATUS: 1.10 done (707e46a); 1.9b running, then milestone 1 gate |
| 39 | 0142135 | 339ace9 | STATUS: 1.9b built, under test |
| 40 | 9cb12fa | f105c62 | M1 step 1.9b: coverage fixes (noise items per size, fuzzy archives, coupling inheritance,  |
| 41 | b7043f2 | ac1b245 | STATUS: 1.9b done; 1.9c running |
| 42 | f5cfb10 | 7edbefe | STATUS: 1.9c built; milestone 1 gate tester full running |
| 43 | 2a96910 | bdc84da | M1 step 1.9c (noisy_skqd results counted, stage-13 coupling, placement->r proof) + milesto |
| 44 | 7cd1133 | 2c4fda0 | STATUS: gate step 1 PASS; auditor running; push hygiene question for owner |
| 45 | fa448c2 | 92a8f53 | STATUS: owner decision - public repo; scrub login name and home paths from files and histo |
| 46 | 9d6caa8 | c905dd5 | M1 audit FAIL (B1: L3 seed_transpiler=7 unrecorded) (reports/audits/001); fixer running |
| 47 | 6a1b4a9 | 8befc37 | STATUS: audit fix FIXED, under test |
| 48 | 46e5e28 | 9c116c8 | Fix M1 audit B1/N1: record L3 seed_transpiler=7 and CV baseline seeds 23..222; replay L3 ( |
| 49 | f477d0f | 8a3eaa8 | STATUS: audit fix committed; ledger head seq 9 recorded; auditor re-check running |
| 50 | d43b84c | 840c6ad | M1 gate step 2: re-audit PASS WITH NOTES (reports/audits/002) |
| 51 | 0a7ec07 | 7c15d62 | Fixer follow-ups (evidence failure texts, same-definition non-EQUAL flagged, relative --ru |
| 52 | 6deefaa | 99b1567 | Guard test builds the home path at run time; STATUS: gate steps 1-3 done, open flaky-under |
