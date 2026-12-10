# Test report 014: milestone 1 gate, tester `full` (step 1.11 row 1, with step 1.9c)

- Date: 2026-12-10
- Git commit: f5cfb10 (HEAD; only `notes/STATUS.md` differs from b7043f2). Step 1.9c files uncommitted: `engine/coverage.py`, `projects/su2qc-skqd/coverage_rules.json`, `tests/unit/test_coverage.py`, `results/coverage/`. Clones `work/su2qc-skqd` @ 33fed93d, `work/su2qc-encoding` @ 5f4dd14c.
- Prompt in force: `prompts/001-v1-build-plan.md` section 5 row 1.11 under `prompts/000-kickoff.md`.
- Mode: full. Cores 7-9 (`nice -n 10 taskset -c 7-9`), MemAvailable 18.2 GiB before every heavy run, GPU not used.
- Related: `reports/tests/013-m1-step-1-9b-coverage-fixes.md` (J1-J3), `reports/tests/012-m1-step-1-10-replay-evidence.md`
- Raw numbers: `results/tests/014-m1-gate-acceptance-summary.json` (per-file counts and times); per-test records `scratch/tester/m1_test_m1_<file>.json`; kernel logs `scratch/tester/oom_before.txt`, `oom_after.txt`, `oom_after2.txt`; scripts `scratch/tester/run_m1.py`, `mutate_j3.py`, `lookups.py`, `summ.py`.

## Verdicts

- **Part A (step 1.9c): PASS.** All three claims verified; the table regenerates byte-identical; the placement rule catches every mutation of the clone text that I tried.
- **Part B (milestone 1 gate, tester full): PASS.** 145/145 acceptance tests, 247/247 unit tests, 11/11 guard tests, `acceptance-check` PASS, ledger verifies, evidence identical. Suite wall time is 2.4 times the plan estimate (deviation, not a failure; section "Timing").
- Hygiene: no key, token or e-mail address in committed files; the user's login name and first name appear in a few committed files (list below, for the coordinator to decide before the push).

## Part A: step 1.9c

| check | expected | got | tolerance | verdict |
|---|---|---|---|---|
| `tests/unit/test_coverage.py` | 37 OK | 37 OK, 10.5 s | exact | PASS |
| `conductor.py coverage --out scratch/tester/cov` vs `results/coverage/` | byte-identical | `diff -r` empty (both files) | bytes | PASS |
| J1 evidence counts, stage 10: 2x2 / 2x3 / 2x4 | 1 to 7, 77 to 82, 113 to 117 | 1 to 7, 77 to 82, 113 to 117 (old table from `git show HEAD:results/coverage/coverage.json`) | exact | PASS |
| J1: 15 `noisy_skqd.json` files added | 15 on disk, 15 counted | `find work/su2qc-skqd -name noisy_skqd.json` = 15 (2x2: 6, 2x3: 5, 2x4: 4); added 6+5+4 = 15; each parses as an object of 12 keys | exact | PASS |
| J1: no case state or furthest stage changed | none | state of every stage of all 8 cases equal; furthest and highest stored stage equal (2x2 12/12, 2x3 13, 2x3-static 0 (stored 9), 2x4 10, 2x5 0 (9), 2x6 0 (9), plaquettes 5) | exact | PASS |
| J1: unparseable result file | `ValueError` naming the file | unit test `test_a_result_file_that_does_not_parse_is_an_error` passes | exact | PASS |
| J2: stage 13 inherits coupling (rules file) | `inherit_coupling_from: "3"` | present; 2x3 at g2=4.0 stage 13 stored (6 files); 2x3 at g2=3.0 stage 13 `missing`, reason "record no coupling ... stage 3" | exact | PASS |
| J2: stored beyond the gap, 2x2 at g2=3.0 | builder says `[2]` in a test and "2 and 9" in text | real table (`conductor.py lookup`): `[2, 9]`, text "stored beyond the gap: stages 2, 9". The `[2]` is the toy project of the unit test, which has no stage 9. Both are right for their data; no contradiction | exact | PASS |
| J2: 2x2 at g2=4.0 | stage 13 missing (no page for 2x2) | missing, `stored_beyond_gap` `[]` | exact | PASS |
| J3 baseline (unchanged copy of `gate_E3.py`, scratch clone of symlinks, via the `clones=` argument of `coverage.generate`; `work/` untouched) | placements [0,2] and [0,4] | [[0,2],[0,4]] | exact | PASS |
| J3 mutation: `energies=r1.` replaced by `r2.` in the r=1 key | r=1 placement dropped | [[0,4]] | exact | PASS |
| J3 mutation: `energies=r2.` replaced by `r1.` in the r=2 key | r=2 placement dropped | [[0,2]] | exact | PASS |
| J3 mutation: `r1 = models["2x3+static(0, 2)"]` changed to `(0, 4)` | r=1 dropped | [[0,4]] | exact | PASS |
| J3 mutation: `r2 = models["...(0, 4)"]` changed to `(0, 2)` | r=2 dropped | [[0,2]] | exact | PASS |
| J3 mutation: loop pair `(3, (0, 2))` to `(0, 3)` | r=1 dropped | [[0,4]] | exact | PASS |
| J3 mutation: loop pair `(3, (0, 4))` to `(0, 5)` | r=2 dropped | [[0,2]] | exact | PASS |
| J3 mutation: key label `static r=1\|g2=` to `r=9` | r=1 dropped | [[0,4]] | exact | PASS |
| J3 consequence at lookup (`static_sites` [0,2] with the swap or label mutation) | stage 7 `missing` | stage 7 `missing`, "static-charge references are for the placements: 2x3 sites [0, 4]; static_sites [0, 2] are no..."; [0,4] still `stored` | exact | PASS |

Judgement notes on J3 (not failures): (1) My ninth mutation (extra `energies=r1.energies...` text on the key's first line) kept the original next line, so it was not a real change; the placements stayed, which is correct. (2) The stage-7 evidence list (4 `references.json` records) does not change when a placement is dropped; only `static_placements` and the lookup answer for `static_sites` do. That is what the rules text says ("evidence is the stage-7 records whose key contains ...") and is not wrong, but the table then still shows r=1 records as stage-7 evidence for a placement the table no longer lists. A guess at a cleaner design: filter the evidence by the valid placements too. Not required by the plan.

## Part B: milestone 1 gate

### 1. Acceptance tests through the wrapper (`conductor.py test2m --start-dir tests/acceptance/m1 --cores 3 <ids>`, one call per file, ids from the unittest loader; `scratch/tester/run_m1.py`)

| file | ids | PASS | other | wall (s) | CPU sum (s) | worst single test (CPU s) |
|---|---|---|---|---|---|---|
| `test_m1_compare.py` | 39 | 39 | 0 | 29.8 | 2.5 | 0.2 |
| `test_m1_coverage.py` | 15 | 15 | 0 | 55.9 | 46.8 | 6.0 (`test_generation_is_deterministic`) |
| `test_m1_guards.py` | 23 | 23 | 0 | 14.8 | 1.7 | 0.1 |
| `test_m1_ledger.py` | 14 | 14 | 0 | 9.4 | 1.0 | 0.2 |
| `test_m1_limits.py` | 26 | 26 | 0 | 29.9 | 13.4 | 3.1 (includes the deliberate memory-kill tests) |
| `test_m1_registry.py` | 15 | 15 | 0 | 18.7 | 1.0 | 0.1 |
| `test_m1_replay.py` | 13 | 13 | 0 | 78.6 | 72.4 | 14.9 (`test_e3_and_its_side_output`) |
| **total** | **145** | **145** | **0** | **237.3** | **138.8** | all far below 120 s |

No KILLED_*, no FAIL, none skipped. The 145 matches Appendix A of the plan.

### 2. Unit and guard tests (whole folders, once, including the OOM unit test)

| check | expected | got | verdict |
|---|---|---|---|
| `python3 -I -B -m unittest discover -s tests/unit -p 'test_*.py'` | all OK | Ran 247 tests in 33.9 s, OK (no skip) | PASS |
| `... discover -s tests/guard` | all OK | Ran 11 tests in 3.1 s, OK | PASS |

Note: `test_evidence.py` lines 124 and 126 open files with `open(p, "rb").read()` without closing them (4 `ResourceWarning`s printed). Harmless; a builder tidy-up item.

### 3. `acceptance-check`

`PASS: tests/acceptance matches acceptance-v1` (run before, during and after the gate; exit 0).

### 4. Ledger and evidence

| check | expected | got | verdict |
|---|---|---|---|
| `Ledger("ledger/runs.jsonl").verify(anchor={seq 7, hash b7c76627...dc217dd})` | 8 entries, head = anchor | returned 8, `head()` = `{seq 7, hash b7c76627de85e4b5fd3cd06064ff04706d32993291bef081774782db7dc217dd}`; a wrong anchor (all zeros) raises `LedgerError` | PASS |
| `ledger/runs.jsonl` unchanged by the gate | same bytes | sha256 `d2208d1e...f37c9` before and after, equal to `git show HEAD:ledger/runs.jsonl` | PASS |
| `conductor.py evidence --out scratch/tester/evid` | exit 0, identical to `results/replay/` | exit 0, `n_entries 8`, `n_equal 8`, `all_equal true`, `diff -r` empty | PASS |

### 5. OOM kills (kernel log: `journalctl -k -g "oom-kill:constraint"`, per boot)

Before the gate: 104 events (`scratch/tester/oom_before.txt`). After the acceptance run: 107; after the unit run: 109.

| time | scope (memcg) | process | attributed to |
|---|---|---|---|
| 16:38:59 | `app.slice/su2qc-agentic-dc252fbc1b1b.scope` | python3, anon 105 MB | ours: `test_m1_limits` memory test (limit 150 MiB vs 400 MiB) |
| 16:39:00 | `app.slice/su2qc-agentic-0d6f60c9d78a.scope` | python3, anon 153 MB | ours: `test_m1_limits` memory test (2 x 120 MiB vs 200 MiB) |
| 16:40:38 | `su2qc.slice/run-p1510560-i1455662.scope` | python, anon 1.5 GB | **not ours** (another session's `su2qc.slice`; same pattern as the 16:17:50 event at the start of the day, pid 1509474, 1.5 GB) |
| 16:41:21 | `app.slice/su2qc-agentic-15f75fe49a35.scope` (two kills, pids 1634279 and 1634280, anon 105 MB and 103 MB) | python3 | ours: the OOM unit test in `tests/unit/test_limits.py` |

Ours: 3 scopes, 4 killed processes (all in the labelled `su2qc-agentic-*` scopes). Others: 1. Total log lines grew by 5 (one scope logs two lines per event). The mapping of the first two to the two named tests is by time window and size (the wrapper ran only those two memory tests in that file, wall window 16:38:40-16:39:10); I did not record per-test scope names.

### 6. Timing against the plan estimate (about 90 s CPU, 100 s wall on 3 cores)

Acceptance suite through the wrapper: **237 s wall, 139 s CPU** (sum over the test process trees, as measured by the wrapper), i.e. 2.4 times the wall estimate and 1.5 times the CPU estimate; unit folder 34 s extra. Within the kickoff limit (each test far below 120 s). A guess at the causes: (a) the wrapper starts a fresh interpreter per test and samples core load before each (`core_busy_fractions` takes 0.5 s per call, so about 145 x 0.5 s = 70 s of the extra wall time); (b) the plan's estimate came from plain `unittest` on three idle cores, while the machine load average here was 7; (c) `test_m1_coverage` 46.8 s and `test_m1_replay` 72.4 s of CPU are 86 % of the total (the table is rebuilt in several tests). Flag, not a failure; the plan row 1.11 only requires all PASS.

### 7. Repository hygiene (`git ls-files`, 106 files; also all 43 commits for the login name)

| check | got | verdict |
|---|---|---|
| `.gitignore` covers `work/`, `runs/`, `scratch/`, `graphify-out/` | `git check-ignore -v` matches each (lines 2, 14, 12, 17); no tracked file under any of them | PASS |
| key shapes (`nvapi-`, `sk-`+20, `ghp_`, `github_pat_`, `AKIA`, `hf_`, `AIza`, PEM) | only fake probe values in `results/tests/007-ledger-probes.json` and report 007 (`sk-xxxx...`, `sk-test-fixture-large-file`) | PASS (fake) |
| e-mail addresses | `user@1000.service` (a systemd unit name in report 002), `unit@example.invalid` (test fixture); no real address | PASS |
| `.env`, `*.key`, `*.pem`, `id_*`, `owner/`, `allowed_signers` tracked | none | PASS |
| login name `<login>` / home path `/home/...` | **hits**: `reports/tests/009-m1-step-1-7-project-registry.md` (lines 30, 54: the interpreter path), `reports/tests/012-...md` (line 38: a grep command text), `results/tests/006-registry-probes-2.json` (lines 306, 310) and `results/tests/008-guards-signing-probes.json` (13 lines): absolute `scratch/tester/...` paths, `tests/guard/test_confine.py:128` (`~/.bashrc` inside a test string). Also in history: the same five files in 12, 6, 18, 14 and 43 commits respectively | LIST |
| owner's first name `Digonto` | `docs/design.md` (lines 4, 149), `prompts/000-kickoff.md:4`, `results/coverage/coverage.{json,md}` (copied from clone text "decided by Digonto 2026-12-02") | LIST |
| `ledger/runs.jsonl`, `config/resources.json`, `.claude/settings.json` | no home path, no name, no key | PASS |

The `<login>` and `Digonto` hits are for the coordinator and owner to decide (kickoff rule 7 covers keys, not names). The ones in `results/tests/*.json` and report 009 are the only ones that could be rewritten later without touching any test; `tests/guard/test_confine.py` is a test string, which I may not edit.

## Problems, assumptions

- I did not benchmark (mode full). No physics output changed: ledger and `results/coverage/` identical to what the builder generated.
- Pending acceptance tests: none (145 of 145 run and PASS).
- Scratch folders `scratch/m1-tests/` and `scratch/unit-tests/` hold no leftover test folders from this run, apart from the `013-lookup-probes*.json` files already there.
- I wrote nothing outside `reports/tests/`, `results/tests/` and `scratch/tester/`; `work/`, `ledger/`, `results/coverage/`, source and tests unchanged (`git status` shows only the five files of step 1.9c).
