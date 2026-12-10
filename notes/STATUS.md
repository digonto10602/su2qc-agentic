# STATUS — su2qc-agentic

- Updated: 2026-12-10 (Day 1)
- Plan in force: `prompts/000-kickoff.md` (starter plan); `prompts/001-*` being written by the planner
- Design background: `docs/design.md` (revision 3.1; the kickoff wins where they differ)
- Coordinator: main Claude Code session. Only the coordinator edits this file, commits and tags.

## Owner decisions (durable; the pipeline must not depend on harness memory for these)

| Date | Decision |
|---|---|
| 2026-12-10 | No push now. After each milestone gate passes, the coordinator may push **su2qc-agentic only** to the owner's GitHub. Visibility of the GitHub repository (public/private) to be confirmed with the owner at the first push. Kickoff rule 6 still applies to everything else. |
| 2026-12-10 | Design doc stays at `docs/design.md` (prompt number 000 is taken by the kickoff). |

## Done

- Day 1 step 0: confine hook `.claude/hooks/confine.py` + `tests/guard/test_confine.py` (7 tests PASS, live-blocked in session). Commit `2bb5077`.
- Clones `work/su2qc-skqd` @ `33fed93d`, `work/su2qc-encoding` @ `5f4dd14c`; three untracked study folders copied without raw data; 98 memory notes copied to `work/memory-notes/` (unscreened). See `reports/research/001-source-repos-uncommitted-changes.md`.

## Current step

Day 1: planner surveys both clones + memory notes and writes `prompts/001-*` (full v1 plan with milestones per kickoff day) and `tests/acceptance/m1/` (locked definition of correct for milestone 1). Then: coordinator runs `acceptance-lock`; builder generates the coverage table from the files.

## Open questions for the owner

1. May the untracked `explain/` pages/generators and `explain/data/hw_2x2_runs.*` in su2qc-skqd be copied into the clone like the study folders? (report 001)
2. su2qc-encoding has untracked `tests/acceptance/m19/`, `m20/` — ignore them (current assumption) or copy?

## Open failures (attempt counters)

None.

## Limits in force (kickoff rules 4, 5)

Tests ≤ 2 min CPU each, enforced by a wrapper (to be built). ≤ 4 idle cores, never cores 18–19; jobs < 6 GiB total; wait if free memory < 4 GiB. Other sessions' jobs are running in both source repositories — never disturb them.
