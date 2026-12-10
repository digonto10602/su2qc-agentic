# STATUS — su2qc-agentic

- Updated: 2026-12-10 (Day 1)
- Plan in force: `prompts/001-v1-build-plan.md` (under `prompts/000-kickoff.md`, which wins). Acceptance: `tests/acceptance/m1/` locked as `acceptance-v1` (145 tests).
- Design background: `docs/design.md` (revision 3.1; the kickoff wins where they differ)
- Coordinator: main Claude Code session. Only the coordinator edits this file, commits and tags.

## Owner decisions (durable; the pipeline must not depend on harness memory for these)

| Date | Decision |
|---|---|
| 2026-12-10 | No push now. After each milestone gate passes, the coordinator may push **su2qc-agentic only** to the owner's GitHub. Visibility of the GitHub repository (public/private) to be confirmed with the owner at the first push. Kickoff rule 6 still applies to everything else. |
| 2026-12-10 | Owner (answered at milestone-1 gate): the GitHub repository is **public**. Before the first push, **clean files + history**: replace the login name and home-folder paths with `~` in all commits (local history rewrite before any push, tags included); keep the owner's first name. Do the rewrite after audit + benchmark, before tagging `milestone-1`; re-run `acceptance-check` and ledger verify afterwards. |
| 2026-12-10 | Design doc stays at `docs/design.md` (prompt number 000 is taken by the kickoff). |
| 2026-12-10 | Owner: cores 18–19 stay free for the owner, always. Owner: use the desktop optimally while sharing with the other Claude sessions. |
| 2026-12-10 | Desktop share agreed with the su2qc-skqd session (cores 0–6, HC round 5 for 1–2 days) and the su2qc-encoding session (cores 10–17): **su2qc-agentic gets cores 7–9 and ≤ 3 GiB total** (stricter of the two proposals, 3 vs 4 GiB). Single source: `config/resources.json`. Enforced by: this session's process pinned to 7–9 (children inherit); confine hook refuses `taskset`/`numactl` outside the share and anything on 18–19; memory per job via `systemd-run --user --scope -p MemoryMax=… -p MemorySwapMax=0` (to be built into the runner). To borrow more cores, message the owning session first. The shared ledger `~/.claude/desktop-resources.md` is outside this folder (kickoff rule 1), so our row is kept by the other sessions on our message. |

| 2026-12-10 | Owner (after an OOM kill at 11:34 — it was in su2qc-encoding's `su2qc.slice`, pids 76622/76625, not ours): leave 2 GiB for the owner, keep only our own chunk (3 GiB) for finishing our jobs, the rest is for the other sessions. `config/resources.json` → `owner_reserve_gib: 2`; admission floor stays 4 GiB free (kickoff rule 5, contains the owner's 2 GiB). Desktop memory now: owner 2 + desktop ≈6 + skqd 10 + encoding 9 + agentic 3 = 30 of 31.2 GiB. |

| 2026-12-10 | Owner: save work before the five-hour ("daily") or seven-day usage limit reaches 95 %, so work can resume when it comes back. Implemented: `.claude/hooks/statusline.py` records `rate_limits` to `runs/usage/usage.json`; `.claude/hooks/usage_guard.py` (PreToolUse, all tools) at ≥ 90 % snapshots the whole working tree to `refs/checkpoints/<UTC stamp>` (branch, index and files untouched) and tells coordinator + agents to write resume notes and wrap up; at ≥ 95 % refuses new agents/workflows. Tests: `tests/guard/test_usage_guard.py`. |

## How to resume after a usage-limit stop

1. Start Claude Code in `~/Projects/su2qc-agentic` (resume the session or start fresh); read this file first.
2. `git log --oneline -5`; `git for-each-ref refs/checkpoints/` — the newest checkpoint holds uncommitted work at the moment of the stop. Compare with `git diff <checkpoint> --stat`; restore single files with `git checkout <checkpoint> -- <path>` only if they are missing from the working tree.
3. Re-pin the new session: `taskset -a -cp 7-9 <claude pid>` (cores from `config/resources.json`).
4. Continue from "Current step" below; an agent that was running when the limit hit is re-briefed from its step (its files on disk are kept, but its report may be missing — the tester decides what is done).

## Done

- Day 1 step 0: confine hook `.claude/hooks/confine.py` + `tests/guard/test_confine.py` (7 tests PASS, live-blocked in session). Commit `2bb5077`.
- Clones `work/su2qc-skqd` @ `33fed93d`, `work/su2qc-encoding` @ `5f4dd14c`; three untracked study folders copied without raw data; 98 memory notes copied to `work/memory-notes/` (unscreened). See `reports/research/001-source-repos-uncommitted-changes.md`.

## Current step

Steps 1.0–1.1 DONE (`reports/tests/001`, commit `41507d8`). Step 1.2 DONE: 2-minute wrapper + runner fixes F1–F4 + scope names (`reports/tests/002-m1-step-1-2-wrapper.md`, commit `cde6fdf`).

**RESUMED 15:37 EST** (paused 12:21–15:37 for the five-hour usage window).

**NEXT ACTION (resume here):**
1. F6 DONE: `test2m --cores N` (tester PASS `reports/tests/003-m1-step-1-2b-cores.md`, commit `0e8e9d0`).
2. Step 1.3 DONE: tester PASS `reports/tests/004-m1-step-1-3-compare.md`, commit `5b92143`. For the planner (next run): add to METHODS §1 that repeated keys, a BOM and non-UTF-8 input are refused with ValueError (tester 004 suggestion).
2b. Step 1.4 DONE (`reports/tests/005`, `b8dbeb4`). Step 1.4b DONE: ledger S1 + word boundaries + token-count names (`reports/tests/007-m1-step-1-4b-ledger-fixes.md`, `a0b67ae`). Doc note: "auth" refused as any word in a name.
2c. Step 1.5 DONE: tester PASS `reports/tests/006-m1-step-1-5-registry.md`, commit `12cc60c`. Follow-up 1.5b (later, small): inline-code check is literal `-c` only — evadable (`-Ic`, `perl -e`) and refuses a script's own `-c cfg.json` (R1/R2); for the planner: add the stricter volatile rule (verdict words at any depth) and the refusal of repeated keys/BOM/non-UTF-8 to METHODS.
2d. Step 1.6 DONE: signing + guards (`reports/tests/008-m1-step-1-6-signing-guards.md`, `892c3f7`). For the conductor wiring (step 1.8/1.10): R2 fail if `owner/thresholds.lock.json` is missing (an empty lock passes); R3 pass `ssh_keygen="/usr/bin/ssh-keygen"` explicitly.
2e. Step 1.7 DONE: environments + m1 gate registry (`reports/tests/009`, `822896b`); interpreter path stored as `~/miniforge3/...` (no user name in committed files or ledger records, tester R1).
2f. Step 1.8 DONE: replay (`reports/tests/010-m1-step-1-8-replay.md`, `9b1461f`); tester's own replays all EQUAL (E2 4.4 s/144 MiB, CS 2.7 s/584 MiB, E3 18.8 s/216 MiB, L3 9.9 s/542 MiB). The `replay` subcommand in `conductor.py` is committed with 1.9 (same file). Later: core reservation for concurrent replays; reference read from working tree vs inputs from HEAD (no check required by plan).
2g. Step 1.9 DONE (`reports/tests/011-m1-step-1-9-coverage.md`, `f3eca3d`, incl. conductor replay/coverage/lookup). Step 1.9b DONE (`reports/tests/013-m1-step-1-9b-coverage-fixes.md`, `9cb12fa`; 2x3 furthest 9 → 13; `conductor.py evidence`). Step 1.9c BUILT (uncommitted; builder: 15 coverage, 246 unit; stage-10 evidence 2x2 1→7, 2x3 77→82, 2x4 113→117; no case state changed). 1.9c DONE + GATE STEP 1 PASS (`reports/tests/014-m1-gate-full.md`, `2a96910`): 145/145 acceptance (237 s wall, 139 s CPU — 2.4× the plan's wall estimate, flagged), 247 unit, 11 guard, acceptance-check PASS, ledger verifies. GATE STEP 2: auditor FAIL (`reports/audits/001-m1-milestone-audit.md`): B1 L3 registered with no seeds but uses `seed_transpiler=7` at optimization level 3. FIXER: FIXED (`reports/fixes/001-m1-audit-b1-seeds.md`, uncommitted): L3 `seed_transpiler` 7, CV baseline seeds 23..222 recorded; L3 (seq 8) and CV (seq 9) replayed EQUAL+Exact; ledger head seq 9 `68e7e03d14373bfe8b742ea1063add98955acc4176799a899afe76988860be46`; evidence latest-per-task, external anchor, gate-exit column; regression test `tests/unit/test_registry_seeds.py`. Tester RUNNING. Planner later: METHODS §2.1 seed-range convention + library default seeds count; E3 eigensolver start vector unseeded (source repo change, owner). Attempts: fixer 1. Then tester → auditor re-check → benchmark. For planner (later): N2 reference from working tree, N3 volatile key may hide nested verdict, N4 stage 6 "runnable" over-claims (E2/CS/E3 do not check compressed circuits; use `five_encodings_skqd_v1/results/verify/`), N5 rishon/fuzzy are different theories (gate table `comparable_with: []`), N7 provenance gaps (rules hash, conductor commit, thread settings in ledger). Was: GATE STEP 2 RUNNING: auditor on `git diff 2bb5077..2a96910`. PUSH BLOCKER for owner: login name and home paths in `reports/tests/009`, `012`, `results/tests/006`, `008`, `tests/guard/test_confine.py:128` (and in 43 commits of history); first name in `docs/design.md`, `prompts/000-kickoff.md`, `results/coverage/` — ask owner (clean history before first push = rewrite, needs owner OK). Was: MILESTONE 1 GATE step 1 RUNNING: tester `full` (part A verifies 1.9c; part B all 145 acceptance via wrapper incl. memory-kill tests once, all unit + guard, acceptance-check, ledger verify, hygiene grep for push). Then auditor → benchmark → tag `milestone-1` → ask owner public/private → push. Brief was: F1 noise index sizes (2x3 stage 10), F2 fuzzy archive folders, F3 coupling inheritance, F4/F5 request validation, F6 highest_stored_stage in lookup, static placement table, 2x7+ stop reason, `conductor.py evidence`, regenerate results/coverage. Interim coordinator decisions (owner may change): strict furthest_stage + highest_stored_stage shown; 2x7+ "covered, furthest 0" with reason "built from 2x4 pieces in milestone 2". Earlier text: Step 1.9 BUILT (was uncommitted: `engine/coverage.py`, `projects/su2qc-skqd/coverage_rules.json`, `projects/su2qc-encoding/coverage_rules.json`, `conductor.py coverage|lookup` (+ replay), `tests/unit/test_coverage.py` (24), `results/coverage/coverage.{json,md}`); builder: 15/15 coverage, 225 unit. Furthest stage: 2x2 12, 2x3 9 (highest stored 13), 2x3-static 0 (stored 9), 2x4 10, 2x5 0 (stored 9), 2x6 0 (stored 9), plaquette j=1/2 and j=1: 5. Tester RUNNING (fresh). DECISION NEEDED (planner/owner): "furthest stage" requires stages 0..n all present, and stage 1 (encoding tables) exists only for 2x2–2x4 — so 2x5/2x6 show 0 though 3, 5, 6, 7 are stored; also whether 2x7+ is "covered, furthest 0" or "not covered yet".
2h. Step 1.10 DONE (`reports/tests/012-m1-step-1-10-replay-evidence.md`, `707e46a`): ledger head seq 7 `b7c76627…dd`, verify OK, 8/8 EQUAL; record a new head after any later replay (tester N1). Notes for later: H0_model Aer sample seeds 11/2011/4011/6011 only in notes (N2); unit test should also check RAYON pin (N3); `conductor.py evidence` needs a unit test (N4, asked of 1.9b). Earlier text: Step 1.10 BUILT (was uncommitted: `projects/su2qc-skqd/registry/m1_gates_more.json` (L2, CV_2x2_info, H0_dryrun, H0_model), `engine/evidence.py` + `tests/unit/test_evidence.py` (8), `ledger/runs.jsonl` (8 entries, head seq 7 `b7c76627de85e4b5fd3cd06064ff04706d32993291bef081774782db7dc217dd`, verify OK — re-checked by coordinator), `results/replay/m1-replay.{md,json}`; coordinator updated the expected task list in `tests/unit/test_project_registry.py` 4 → 8). All 8 replays EQUAL (E2, L3, L2, CV, H0_dryrun, H0_model also Exact; CS and E3 Equal-not-Exact by round-off). Tester RUNNING (fresh). TODO after 1.9 commit: add `conductor.py evidence [--ledger F] [--out DIR]` calling `engine.evidence.generate` (exit 0 only if verify ok and all EQUAL).
3. Then 1.11 milestone gate (tester full → auditor → benchmark → tag `milestone-1`; plan 001 §5); 1.5b inline-code check fix; planner: METHODS additions above + coverage decision.
Builder agent to continue: the one that did 1.0–1.2 (if the harness offers it); else a fresh builder briefed from plan 001 §4–§5, METHODS, reports/tests/001–002 and this file. Attempts: builder 0, tester 0. OOM-noise rule (owner worried by ~84 kernel OOM messages 11:50–12:05, all our deliberate memory-cap tests; no real work killed): memory-kill tests run once per step, only when `engine/limits.py` changes and at milestone gates; next builder task (with step 1.2): name every runner scope `su2qc-agentic-<job id>.scope` via `systemd-run --unit` so the kernel log shows the owner; no adversarial probes that trigger the kernel OOM killer. Builder flags for later: over-budget-but-exited jobs reported KILLED_*; nested runners double-count memory; discovery must run without `-t .`.

Done on Day 1 by the planner: survey `reports/research/002-survey-existing-pipeline-coverage.md` (10 differences from design §3), plan 001, `docs/METHODS.md`, m1 tests (52 deliberate bugs in a prototype: 51 caught, the last is numerically the same rule). Planner disclosures: ran tests once below the 4 GiB floor; ran `ssh-keygen -h` by mistake (`~/.ssh` checked unchanged, newest file 2026-12-07); L5 replay touched the GPU ≈0.5 s; early replays on cores 4–7.

Owner decisions pending: plan 001 §11 (signature key; untracked source content; L5 CPU target; 4 GiB admission rule; coverage gaps; L3 two threads; §8 long runs).

## Open questions for the owner

1. May the untracked `explain/` pages/generators and `explain/data/hw_2x2_runs.*` in su2qc-skqd be copied into the clone like the study folders? (report 001)
2. su2qc-encoding has untracked `tests/acceptance/m19/`, `m20/` — ignore them (current assumption) or copy?

## Open failures (attempt counters; reset at plan 001)

None. Step 1.0–1.1: builder attempts 0, tester rounds 0.

## Limits in force (kickoff rules 4, 5)

Tests ≤ 2 min CPU each, enforced by a wrapper (to be built). ≤ 4 idle cores, never cores 18–19; jobs < 6 GiB total; wait if free memory < 4 GiB. Other sessions' jobs are running in both source repositories — never disturb them.
