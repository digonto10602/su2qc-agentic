# STATUS — su2qc-agentic

- Updated: 2026-12-10 (Day 1)
- Plan in force: `prompts/001-v1-build-plan.md` (under `prompts/000-kickoff.md`, which wins). Acceptance: `tests/acceptance/m1/` locked as `acceptance-v1` (145 tests).
- Design background: `docs/design.md` (revision 3.1; the kickoff wins where they differ)
- Coordinator: main Claude Code session. Only the coordinator edits this file, commits and tags.

## Owner decisions (durable; the pipeline must not depend on harness memory for these)

| Date | Decision |
|---|---|
| 2026-12-10 | No push now. After each milestone gate passes, the coordinator may push **su2qc-agentic only** to the owner's GitHub. Visibility of the GitHub repository (public/private) to be confirmed with the owner at the first push. Kickoff rule 6 still applies to everything else. |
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
2b. Step 1.4 DONE: tester PASS `reports/tests/005-m1-step-1-4-ledger.md`, commit `b8dbeb4`. Step 1.4b BUILT (uncommitted: `engine/ledger.py`, `tests/unit/test_ledger.py`; 14/14 ledger + 32 unit): S1 (inputs/outputs/references values must be sha256 or null), `sk-` word boundary, token-count key names allowed, directory path -> LedgerError. Extra choices to judge: `sk-` needs 20+ chars after the prefix; added passphrase/bearer/sshkey and merged forms; `auth`/`authorization` refused as exact field names. Tester after 1.5.
2c. Step 1.5 DONE: tester PASS `reports/tests/006-m1-step-1-5-registry.md`, commit `12cc60c`. Follow-up 1.5b (later, small): inline-code check is literal `-c` only — evadable (`-Ic`, `perl -e`) and refuses a script's own `-c cfg.json` (R1/R2); for the planner: add the stricter volatile rule (verdict words at any depth) and the refusal of repeated keys/BOM/non-UTF-8 to METHODS.
2d. Step 1.6 BUILT (uncommitted: `engine/signing.py`, `engine/guards.py`, `tests/unit/test_signing.py`, `tests/unit/test_guards.py`; builder: 23/23 guards + 26 unit). Tester RUNNING on 1.4b + 1.6 together.
2e. Step 1.7 BUILT (uncommitted: `projects/environments.json` (coding, system), `projects/su2qc-skqd/registry/m1_gates.json` (E2, CS, E3+references.json, L3 with 2 threads + expected_returncode 1, marked pending §11.6; L5 not registered, pending §11.3), `tests/unit/test_project_registry.py` (7)); builder: 15/15 registry tests. Tester after 1.4b/1.6. Note for 1.10: L2, CV_2x2_info, H0_dryrun, H0_model to be registered in step 1.10.
2f. Step 1.8 RUNNING (fresh builder): `engine/replay.py`, `conductor.py replay`; done-check `test_m1_replay.*` (13); uses the coding env read-only, scratch copies only.
3. Then 1.4 ledger, 1.5 registry, 1.6 signing/guards, 1.7 project registry, 1.8 replay, 1.9 coverage, 1.10 replay evidence, 1.11 gate (plan 001 §5).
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
