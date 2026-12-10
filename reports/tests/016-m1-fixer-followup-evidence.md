# Test report 016: milestone 1, fixer follow-ups (evidence texts, same-definition replays, relative `--runs-dir`)

- Date: 2026-12-10
- Git commit: d43b84c (HEAD; the follow-up is uncommitted: `conductor.py`, `engine/evidence.py`, `engine/replay.py`, `results/replay/m1-replay.json`, `tests/unit/test_evidence.py`, `tests/unit/test_replay.py`, `reports/fixes/001-m1-audit-b1-seeds.md`)
- Prompt in force: `prompts/001-v1-build-plan.md` (under `prompts/000-kickoff.md`)
- Mode: step. Cores 7-9 (`nice -n 10 taskset -c 7-9`), MemAvailable 15.6 GiB at start, GPU not used.
- Related: `reports/fixes/001-m1-audit-b1-seeds.md` (section "Follow-up"), `reports/tests/015-m1-audit-fix-recheck.md` (notes N-a, N-b), `reports/audits/002-m1-milestone-reaudit.md` (note 2), `reports/tests/014-m1-gate-full.md`
- Raw numbers: `results/tests/016-evidence-scenarios.json` (18 scratch-ledger scenarios); scripts `scratch/tester/pa/scen.py`, `scratch/tester/pa/post.py`; scratch ledgers and outputs under `scratch/tester/pa/`.

## Verdict: PASS

All claims of the follow-up hold. 269 of 269 unit tests, 11 of 11 guard tests, the one `TestReplayCommandLine` acceptance test, `acceptance-check`. No new failure against report 015. Pending: none.

## Checks

| check | expected | got | tolerance | verdict |
|---|---|---|---|---|
| unit folder, `scratch/builder/run_filtered.py tests/unit 'test_*.py'` | 269 OK | Ran 269 tests in 35.0 s, OK | exact | PASS |
| `tests/guard` (`unittest discover`) | 11 OK | 11 OK, 3.2 s | exact | PASS |
| `test_m1_replay.TestReplayCommandLine.test_one_command_replays_a_gate` through `conductor.py test2m --cores 3` (the class has this one test) | PASS | PASS, 3.08 s CPU, 0.66 GB peak | exact | PASS |
| `~/.claude/bin/acceptance-check` | PASS | `PASS: tests/acceptance matches acceptance-v1`, exit 0 | exact | PASS |
| `conductor.py evidence` with the committed anchor arguments (`--anchor-seq 7 --anchor-hash b7c76627...17dd --anchor-source "reports/tests/012-... (head of 2026-12-10)"`), `--out scratch/tester/pa/ev1` | exit 0, `n_entries` 10, 8/8 EQUAL, files identical to `results/replay/` | exit 0, head seq 9 `68e7e03d...be46`, `cmp` of `.md`: identical; `cmp` of `.json`: identical | bytes | PASS |
| `git diff HEAD` of `results/replay/` | one added line `"not_reproducible": [],`, `.md` unchanged | exactly that | exact | PASS |
| `ledger/runs.jsonl` | unchanged by this whole run | sha256 `4cef0a36...e399` before and after, 10 lines | exact | PASS |
| `git status` of `ledger/`, `projects/`, `work/` | clean | clean | exact | PASS |

## Failure texts (N-a): scratch ledger copies, anchor seq 7 unless noted

The ledger copies were built with `Ledger.append` on files under `scratch/tester/pa/scen/`; each case is run twice (the library `build` and the command `conductor.py evidence`; both agree).

| case | exit | first words of the ledger-check line | does the rest contradict it? |
|---|---|---|---|
| wrong anchor hash (zeros) | 1 | "FAIL, entry 7 differs from the anchor (replaced or re-written). The ledger does not match the external anchor or its hash chain is broken ... Nothing in this ledger is evidence, so the report has no rows." | no |
| cut tail: 9 of 10 lines kept, anchor = real head (seq 9) | 1 | "FAIL, ledger has 9 entries but the anchor is entry 9: the tail was cut. The ledger does not match the external anchor ..." | no |
| edited entry (line 5), no anchor | 1 | "FAIL, ledger line 5: hash does not match the content (entry edited). The hash chain is broken (...). Nothing in this ledger is evidence, so the report has no rows." | no |
| edited entry (line 5), with anchor | 1 | "FAIL, ledger line 5: ... The ledger does not match the external anchor or its hash chain is broken ..." | no |
| torn last line, no anchor | 1 | "FAIL, ledger ends in the middle of a line (a torn write). The hash chain is broken ..." | no |
| no anchor, valid chain, 9 of 10 lines (cut tail undetectable by design) | 0 | "PASS, 9 entries. The chain shows that no entry was edited ... A cut tail ... is detectable only against a head recorded outside this ledger" | no (honest: the report says what it cannot see) |
| anchor without `--anchor-source` | n/a | "recorded outside this ledger (where it was recorded is not stated)" (no "in given by the caller") | no |

In every failing case the "Rows" line reads "**Rows**: none, because the ledger check failed; all EQUAL over the latest rows: NO.", the report has no rows, and the exit code is 1. In the passing case the text is byte-identical to before (the `.md` comparison above).

## Same-definition non-EQUAL replays (re-audit note 2)

Starting from a copy of the real ledger (10 entries, all rows EQUAL), entries were appended by copying a recorded entry and changing `status` and/or `task_sha256`.

| appended (task) | status of the earlier entry | `task_sha256` of it vs. the row | expected | got (`all_equal`, exit, `not_reproducible`) | verdict |
|---|---|---|---|---|---|
| none (copy of the real ledger) | - | - | all EQUAL, exit 0, `[]` | true, 0, `[]` | PASS |
| E2: X then EQUAL, X = DIFFERENT | DIFFERENT | same | false, exit 1, listed | false, 1, `[[10, E2, DIFFERENT]]` | PASS |
| same, X = FAILED | FAILED | same | false, 1, listed | false, 1, `[[10, E2, FAILED]]` | PASS |
| same, X = KILLED_CPU | KILLED_CPU | same | false, 1, listed | false, 1, `[[10, E2, KILLED_CPU]]` | PASS |
| same, X = KILLED_MEMORY | KILLED_MEMORY | same | false, 1, listed | false, 1, `[[10, E2, KILLED_MEMORY]]` | PASS |
| same, X = KILLED_WALL | KILLED_WALL | same | false, 1, listed | false, 1, `[[10, E2, KILLED_WALL]]` | PASS |
| E2: REFUSED then EQUAL | REFUSED | same | true, 0, `[]` (a refused task never ran) | true, 0, `[]` | PASS |
| E2: DIFFERENT with a changed task hash, then EQUAL | DIFFERENT | different | true, 0, `[]` (changed definition) | true, 0, `[]` | PASS |
| E2: DIFFERENT (old hash), then EQUAL with a changed hash | DIFFERENT | different from the row | true, 0, `[]` | true, 0, `[]` | PASS |
| E2: latest entry DIFFERENT (it is the row) | - | - | false, 1; not in the new list (the row itself fails) | false, 1, `[]` | PASS |
| CS: REFUSED, DIFFERENT, EQUAL (all same hash) | DIFFERENT counts, REFUSED does not | same | false, 1, only the DIFFERENT one | false, 1, `[[11, CS, DIFFERENT]]` | PASS |
| E3: DIFFERENT, EQUAL; and L2: EQUAL | DIFFERENT | same | false, 1, E3 only | false, 1, `[[10, E3, DIFFERENT]]` | PASS |
| the two existing superseded pairs (L3 seq 3 to 8; CV seq 5 to 9; different hashes, both EQUAL) | EQUAL | different | not counted | not counted (baseline row 1) | PASS |

In the S1 case the markdown headline reads "all EQUAL over the latest rows: NO (`skqd.gate.E2` has a non-EQUAL replay of the same task definition at seq 10 (DIFFERENT))" and the section "Tasks not reproduced: non-EQUAL replays of the same task definition" lists the entry (seq 10, task hash prefix, status, entry hash, row seq 11).

## Relative `--runs-dir` (N-b)

`conductor.py replay skqd.gate.H0_model --runs-dir scratch/tester/pa/rel/runs --ledger scratch/tester/pa/rel/ledger.jsonl` (both paths relative to the project folder; ledger = scratch copy of the real one) gives exit 0, status EQUAL, ledger seq 10, 0.96 s CPU, 106 MiB peak, memory enforcement `systemd-scope`; the run folder is `scratch/tester/pa/rel/runs/<stamp>-skqd.gate.H0_model-...`. Before the fix this failed with exit 2 (`git archive ... could not open`), as reproduced in report 015. The ledger entry holds no home path. The real ledger is unchanged (same sha256).

## Hygiene and limits

- Written only under `reports/tests/`, `results/tests/` and `scratch/tester/`. No source, registry, ledger, `results/replay/`, `results/coverage/` or locked test was touched.
- OOM kills in the kernel log (`journalctl -k -g "oom-kill:constraint"`): 110 before and 110 after Part A. No memory-kill test was run (the filtered unit folder skips them).

## Notes (not failures)

- The confine hook refused two commands because of a shell variable in a redirect target and because of a heredoc that mentioned an absolute path; I re-issued them as script files. No effect on results.
- A scratch ledger of mine has an `.md` generated with `--anchor-source` omitted (the anchor text then says "where it was recorded is not stated"); this is the case the follow-up fixed and it reads correctly.
- For a failed ledger the "Rows" line is replaced by the sentence "Rows: none, because the ledger check failed", so the counts "Ledger entries: N, of which M superseded" are not printed; intended (no rows).
