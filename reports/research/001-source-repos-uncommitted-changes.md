# 001 — Uncommitted changes in the source repositories, and what the clones contain

- Date: 2026-12-10
- Commit: `2bb5077` (su2qc-agentic)
- Prompt in force: `prompts/000-kickoff.md` (hard rule 3)
- Related: none yet
- Raw data: `results/survey/source-repos-status.txt` (378 lines), `results/survey/source-repos-diffstat.txt`
- Command: `GIT_OPTIONAL_LOCKS=0 git -C <repo> status --porcelain` and `... diff --stat`, run 2026-12-10 10:47 −05:00

## Clones (kickoff rule 3)

| Repository | Clone | Commit cloned | Method |
|---|---|---|---|
| `~/Projects/su2qc-skqd` | `work/su2qc-skqd` | `33fed93dc8543448e7dc5d28ce0146eb65421cb0` (2026-12-10 09:51, "HC round 5: pause note update") | `git clone --no-hardlinks` |
| `~/Projects/su2qc-encoding` | `work/su2qc-encoding` | `5f4dd14ce49c19a567e07980ecaa7a92e0322381` (2026-12-10 09:29, "Checkpoint before reboot ...") | `git clone --no-hardlinks` |

`docs/design.md` was written against su2qc-skqd `0ec27650`; the clone is newer. Anything the design states about the repository must be re-checked against `33fed93d`.

## Untracked study folders copied into the clone

Copied with `rsync -a` into `work/su2qc-skqd/<folder>/` (same relative place, so the scripts' relative paths still work), excluding `scratch/`, `__pycache__/`, `*.pyc`, `.pytest_cache/` and `*.npz`:

| Folder | Size at source | Size copied | Left out |
|---|---|---|---|
| `ladder_2x5_2x6_v1` | 8.5 GiB | 7.6 MiB | `scratch/` (8.5 GiB; already in that folder's own `.gitignore`) |
| `compressed_noiseless_v1` | 102 MiB | 6.9 MiB | raw `.npz` arrays |
| `gpu_env_v1` | 228 KiB | 228 KiB | nothing |

557 `.npz` files were left out in total (count from `find ... -name '*.npz' | wc -l`). If a stage later needs one, it is copied individually and listed.

## Memory notes copied for screening (not yet screened)

Into `work/memory-notes/` (gitignored, never committed before screening): 98 files, 416 KiB, from
`su2qc-skqd/.claude/agent-memory/` (untracked in git, 4 agents) and `~/.claude/projects/*su2qc*/memory/` for su2qc-skqd, su2qc-encoding, su2qc-skqd-v0-1-0, su2qc-trotter, su2qc-jepa. su2qc-encoding has no `.claude/agent-memory/`.

## Uncommitted changes seen (NOT applied to the clones — kickoff rule 3 says ask first)

**su2qc-encoding:** two untracked folders, `tests/acceptance/m19/` and `tests/acceptance/m20/` (its last commit message says the m19 tests are "untracked/unlocked on disk").

**su2qc-skqd:** 373 entries. Modified tracked files (282 insertions, 41 deletions):

| File | Lines changed |
|---|---|
| `noisy_encodings_skqd_v1/scripts/h_report.py` | 222 |
| `noisy_encodings_skqd_v1/notes/HANDOFF-2026-12-02.md` | 59 |
| `explain/index.html` | 23 |
| `CLAUDE.md`, `prompts/README.md`, `prompts/ROUTING.md` | 4 each |
| `noisy_encodings_skqd_v1/notes/HC-ROUND-LOG.md` | 3 |
| `.claude/agents/planner-fable.md`, `scripts/run_gate.py` | 2 each |

Untracked entries by top folder: `noisy_encodings_skqd_v1` 219, `five_encodings_skqd_v1` 100 (mostly `scratch/`), `explain` 25 (including the HTML pages `results_2x3_2x4.html`, `hw_2x2_runs.html`, `skqd_costs_2x3_2x4.html` and their `explain/data/*.py|json` generators), `scripts` 14, `reports` 3, `aer_readback_bug_v1` 3, `prompts` 2, and one each for `tests`, `ci`, the three study folders above.

Of these, the untracked `explain/` pages and generators look relevant to stage 13 (interactive HTML) and `explain/data/hw_2x2_runs.*` to stage 12 (stored hardware counts). **Question for the owner:** may these be copied into the clone the same way as the three study folders?

## Machine state at the time (kickoff rule 5)

20 cores, 31 GiB memory, 17 GiB available; load average 7.0. Seven `coding`-environment Python jobs from other sessions were running (`hc_evaluate.py` workers, `an3.py 2x4`, `probe_plaq.py`, a planner script in su2qc-encoding, `dump.py`). The copies above were run with `nice -n 10` and are I/O only.
