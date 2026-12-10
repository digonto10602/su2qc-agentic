# Audit 002: milestone 1 re-audit, limited to the fix of audit 001 B1

- Date: 2026-12-10
- Git commit at audit: `f477d0f` (HEAD; differs from the fix commit `46e5e28` only in `notes/STATUS.md`)
- Commit range audited: `9d6caa8..46e5e28`
- Plan in force: `prompts/001-v1-build-plan.md` (under `prompts/000-kickoff.md`); conventions `docs/METHODS.md` §2.1 (seeds), §4 (ledger)
- Related reports: `reports/audits/001-m1-milestone-audit.md` (B1, N1, N6, N8), `reports/fixes/001-m1-audit-b1-seeds.md`, `reports/tests/015-m1-audit-fix-recheck.md`
- Scratch: `scratch/auditor/recheck.py` (read-only; about 2 s CPU, cores 7-9, `nice 10`)

## Verdict: PASS WITH NOTES

B1 is fixed. N1, N6 and N8 of audit 001 are fixed as well. The remaining notes of audit 001 (N2–N5, N7, N9, and the rest of N8) are untouched by this fix and stay open as non-blocking items for the planner and builder.

## Checklist for the fix

| item | verdict | evidence |
|---|---|---|
| L3 seed recorded at the right place | OK | `projects/su2qc-skqd/registry/m1_gates.json:66` now holds `{seed_transpiler, 7, src/skqd/circuits_qiskit.py:105}`. Line 105 of the clone reads `optimization_level: int = 3, seed: int = 7) -> dict:` |
| CV baseline seeds recorded | OK | `m1_gates_more.json` has a second entry `{random_baseline_seeds_23_to_222_first, 23, scripts/gate_H0_2x2.py:50}`. Line 50 reads `RANDOM_SEEDS = [23 + j for j in range(200)]`, which is $23,\dots,222$ |
| No other unrecorded seed | OK (two independent methods agree: the fixer's run-time trace and the tester's static import closure; both also agree with my audit-001 source reading) | `reports/fixes/001` §2, `reports/tests/015` §1 |
| Seed matters (it is not just a formality) | OK, measured by the tester | routed CZ count 55 459 / 55 392 / 54 697 for seeds 7 / 8 / 9; the verdict (FAIL against the budget of 250) is unchanged |
| Ledger append-only | OK | first 8 lines byte-identical to the ledger of `2a96910`; 10 lines now |
| Ledger verify with the external anchor (seq 7, `b7c76627…dc217dd`) | OK | `verify(anchor=…)` gives 10; head is seq 9, `68e7e03d14373bfe8b742ea1063add98955acc4176799a899afe76988860be46` |
| New entries match the current registry and the clone's commit | OK | seq 8 (L3) and seq 9 (CV): `task_sha256` equals `registry.task_sha256` of the current task; 0 mismatches between the recorded input and reference hashes and `git show HEAD:<path>`; both are Equal and Exact; L3 exit code 1 as expected |
| Evidence: one row per task, superseded entries listed, external anchor (N6), gate exit column (N8) | OK | `results/replay/m1-replay.md`; anchor named with its source (report 012); L3 row shows `1 (gate's own verdict: failure)` |
| Regression test catches B1 | OK | `tests/unit/test_registry_seeds.py`: 6/6 pass on the new files and 4/6 fail on the old files (tester 015 §2) |
| Physics outputs changed | none | the clone was untouched; only seed records, notes and report text changed |

## Notes (not blocking)

1. **Tester N-a, evidence text in FAIL reports (`engine/evidence.py:147-156`).** The explanatory sentence after the verdict is added whether or not the check passed. In a FAIL report it therefore contradicts the FAIL. In the committed, passing report the sentence is true and not misleading, so I do not block on it. Fix: print the sentence only when `verify["ok"]` is true.
2. **"Latest entry per task" can hide a failed earlier reproduction.** `engine/evidence.py:97-112` counts "all EQUAL" over the latest entries only. A task replayed twice with the same `task_sha256`, first DIFFERENT and then EQUAL, would show "all EQUAL: yes". Such a task is not reproducible. The earlier status is visible in the "Superseded entries" table, so it is not hidden outright, but the headline would not show it. Today both superseded entries have a different `task_sha256` from their successors (the registry changed) and both were EQUAL, so there is no effect. Suggestion: when a superseded entry has the same `task_sha256` as its successor but a different status, mark it in the headline.
3. **Range-as-name seed convention.** The range is stated only in the seed's name, with the first value as `value`. This is acceptable for milestone 1 and is guarded by `test_a_seed_range_states_its_range_and_first_value`. A `{first, count}` form still needs a planner decision (audit 001 N1).
4. **E3's unseeded eigen-solver.** The tester measured a spread of $\le2.9\times10^{-13}$ absolute against the Equal tolerance $10^{-12}$ absolute or $10^{-9}$ relative. The absolute margin is only a factor of about 3. Most of these decimals are of order 1, so they pass on the relative rule with about $10^{3}$ margin. For decimals near zero, though, only the absolute rule applies. That makes E3 the task most likely to turn non-Equal on another machine (METHODS §2.5 already quotes $4.6\times10^{-13}$ between machines). Worth watching; nothing to change.
5. **Tester N-b and N-c** (relative `--runs-dir`; recording the new head outside the ledger) are agreed. STATUS now records head seq 9 (commit `f477d0f`).

## Return

VERDICT: PASS WITH NOTES. No blocking issues.
