# 000 — su2qc-agentic: design, revision 3.1 (draft for approval)

- Date: 2026-12-09
- Status: APPROVED by Digonto on 2026-12-10, with the changes below. The kickoff prompt (`claude/su2qc-agentic-kickoff-prompt.md`) is the instruction Claude Code builds from and wins wherever the two differ.
- Changes on approval (2026-12-10): version 1 accepts any open 2xLx ladder and reports the stage reached; tests are limited to 2 minutes of CPU time each, longer runs need the owner's approval; the independence check uses Hermes with the smallest Nemotron model on NVIDIA NIM; the build may use the Claude Agent SDK, MCP and hooks; target build time is one week, which replaces the schedule in section 9.
- Replaces revisions 1 and 2 (same day), which covered only running the existing gates.
- Sources: `su2qc-skqd` at commit `0ec27650`, `su2qc-encoding` at its 2026-12-07 head, and the read-only inventory `agentic/000-inventory.md` (cited as "inv. §N").
- Intended place: `~/Projects/su2qc-agentic/prompts/000-su2qc-agentic-design.md` (the starter plan from chat).

**Words used.** *Model*: the language model. *Harness*: the program that lets a model use tools (Hermes, Claude Code, Codex). *Conductor*: a plain Python program, with no model inside, that owns the task list, runs commands, schedules work, checks outputs and keeps the records. *Stage*: one step of the research pipeline. *Skill*: a written playbook a harness loads. *Gate*: a script that writes a PASS or FAIL result file. *Registry*: the machine-readable list of every task and how to run it. *Ledger*: an append-only record of every run. *Exam*: the fixed set of test cases a harness-and-model pair must pass before it is trusted.

## 1. Intent (as stated by the owner)

An agent that takes a coupling $g^2$, a truncation $j_{\max}$ and a lattice, and carries the whole research pipeline from encoding choice to a measured answer. It must run under an open-weight model (hosted locally or through NVIDIA NIM), under Hermes or any other harness, and produce results as if Claude Fable had run everything. Version 1 uses only what the existing repos can already do.

## 2. The pipeline

| # | Stage | Same for any model and harness? |
|---|---|---|
| 0 | Survey the machine, read the owner's resource file, install missing environments, measure task cost, schedule in parallel | Yes |
| 1 | Recommend an encoding for $(g^2, j_{\max}, \text{lattice})$ from measured tables | Yes |
| 2 | List the compression structures already learned | Yes |
| 3 | Apply them to the requested circuits | Yes |
| 4 | Search for further compression with a model | No. Every circuit is verified; the best one found differs by model |
| 5 | Gate counts, compared with what the repos hold | Yes |
| 6 | Tests on the local machine and in parallel on HPC | Yes, with fixed seeds |
| 7 | Correctness by the physics tests already in the repos | Yes |
| 8 | Circuits for each vendor | Yes, with seeded compilation |
| 9 | Look up device noise on the web | Only after the numbers are frozen in a dated file with sources |
| 10 | Noisy simulation | Yes, with fixed seeds |
| 11 | Submit to a QPU and collect | Never identical: hardware shots do not repeat |
| 12 | Analyse the counts into the answer | Yes, given the counts |
| 13 | Interactive HTML of every test, with analysis and explanation | Yes |

The model's freedom is limited to stage 4 and the search in stage 9. Once a compressed circuit is verified and frozen, and device numbers are frozen, everything after is identical under any model.

## 3. Version 1 scope: what the repos already cover

My reading of the repos; the first build step regenerates this table from the files (section 9, M1).

| Input | Covered today | Furthest stage in version 1 |
|---|---|---|
| 2x2 open ladder, quarks and static charges, $j_{\max}=\tfrac12$ | Exact reference, several encodings, compressed circuits, IBM / Quantinuum / IonQ circuits, noisy simulation, a real run on `ibm_kingston` | 13, including hardware |
| 2x3 ladder, same physics | The same, except no hardware run | 10 and 12–13 on simulated counts; hardware needs a trapped-ion budget |
| 2x4 ladder, same physics | Exact reference, circuits, compression, sampling on Perlmutter | 8, plus analytic noise estimates |
| Single plaquette with 8 outer links, pure gauge, $j_{\max}=\tfrac12$ and $1$ | Five encodings at $\tfrac12$, three at $1$; verified and compressed circuits; gate counts | 5 and 7 (circuits, counts, exact checks) |

Any $g^2$ is accepted on these lattices: the circuits take the angle as a parameter and the exact reference is quick to recompute (to be confirmed per encoding).

For any other input, version 1 answers "not covered yet" and names what is missing. It does not guess.

**Version 2 (after version 1 works):** a physics library for any 2D square-lattice region with up to four links per site, quarks and static charges, $j_{\max}\le 1$, link-local encoding first. Its proposed home is a new repo `su2qc-lattice`; new local circuit blocks are built in `su2qc-encoding`.

## 4. Non-goals and failures

**Not in version 1:**
- New physics code (four-link sites with quarks, $j_{\max}=1$ on ladders, general lattices).
- Lattices other than 2D square.
- Fine-tuning a model on Claude's records.
- Windows or macOS.
- Cleaning the existing repos.

**Failures even if it runs:**
- A number in any result file that a model typed or altered.
- A model passing by loosening a threshold, skipping a test or editing a reference.
- A claim of "same results" for stage 4 or for hardware shots.
- Any write into `~/Projects/su2qc-skqd` or `~/Projects/su2qc-encoding`, or any disturbance to jobs running there.
- Anything the pipeline depends on being stored only in a harness's memory.

## 5. Constraints found

- Results already come from scripts, not models. Two runs of gates E2 and CS are byte-identical; E3 differs in the last digits at 2x4 (relative $1.8\times10^{-14}$ between runs, $4.6\times10^{-13}$ across machines) because `src/skqd/exact.py:74,77` start the eigen-solver from a random vector (inv. §4).
- The guard hook is inactive at the root of `su2qc-skqd`; most of the 51 rules are prose or Claude Code settings (inv. §1.4, §6).
- The desktop (20 cores, 31 GiB memory, one 8 GB GPU) fails on memory, not on cores (handoff of 2026-12-02; inv. §11).
- No pinned lock file exists; four scripts hard-code a Python path absent on the desktop; several environments named in the docs are missing there (inv. §5).
- Three study folders are untracked and so invisible to a clone: `ladder_2x5_2x6_v1`, `compressed_noiseless_v1`, `gpu_env_v1` (inv. §12).
- No model other than Claude and no harness other than Claude Code has ever run on these repos (inv. §14).
- An 8 GB GPU holds only a small local model, and the same GPU is needed for simulations.

## 6. Approaches

| | Approach | Trade-off |
|---|---|---|
| A | Write playbooks for Hermes and let the model drive the existing scripts directly | Fast to start, but results then depend on the model's skill and on Hermes |
| **B** | **Conductor does the work; model and harness are replaceable parts (picked)** | More to build; the only one where "same results" can be measured and where a small model is enough |
| C | Fine-tune an open model on Claude's records | Needs far more GPU than available; Anthropic's terms restrict training other models on Claude's outputs; still gives no guarantee |

## 7. Design

**Home.** Everything in `~/Projects/su2qc-agentic` (its own git repo):

```
su2qc-agentic/
  engine/                conductor, scheduler, comparison, ledger, guards, fallback model loop
  stages/                one module per pipeline stage, wrapping the existing scripts
  projects/su2qc-skqd/   registry, coverage table, exam cases, ledger, qualification table
  projects/su2qc-encoding/
  skills/                the playbooks, in a neutral format
  adapters/              one small file per harness (hermes, claude-code, codex)
  work/                  the conductor's own clones of the source repos (gitignored)
  prompts/ reports/ notes/ tests/
```

**Source repos are read through clones at pinned commits.** The conductor never touches the real folders. Results come back as branches the owner fetches when he chooses.

**Stages wrap, they do not rewrite.** Each stage calls the existing scripts in the clone and declares its inputs, outputs, environment, seeds, cost in time and memory, and its check.

**What "same" means.** *Exact*: identical hash of the result file after removing timing and environment keys. *Equal*: every text, integer, criterion and PASS flag identical, every decimal number within relative $10^{-9}$ or absolute $10^{-12}$. Equal is the standard the owner accepted; Exact is recorded when it happens.

**Stage 0, resources.**
- Survey: cores, memory, GPU and its memory, free disk, environments, tools, jobs already running. Output: a machine profile file.
- The owner's resource file lists HPC accounts and QPU vendors with limits and budgets.
- Missing environments are built from pinned lists under the agent's own names; existing environments are never modified; nothing needing administrator rights is installed without asking.
- A short probe measures time and peak memory per task type.
- The scheduler packs tasks under a memory cap first and a core count second, leaves reserved cores alone, counts existing load, and resumes from finished chunks.
- Seeds are tied to the task, never to the worker or the order; merges are sorted.

**Tokens.** Held by the conductor only. The model never sees one. Every QPU job needs the owner's signature on a dry-run record before submission. Perlmutter stays on the existing pull-based queue, whose limits are enforced on the cluster's side.

**Guards in code.** Protected paths cannot appear in a model's changes; existing criteria and thresholds cannot change without a signed file; paid tasks are refused without a signature; time and memory limits per machine; model workers run in a sealed copy with `~/.ssh`, `~/.qiskit` and `~/.qnx` hidden; only the conductor commits.

**Model and harness independence.**
- The frozen pipeline runs from one command with no model at all.
- Tools are offered two ways: as commands and through MCP (an open tool protocol).
- Model outputs come from fixed lists (task names, failure labels), enforced by a schema where the server supports it.
- A fallback loop inside the engine talks to any OpenAI-compatible endpoint, so no outside harness is required.
- Harness memory, sub-agents, schedulers and permission settings are not used for anything the pipeline needs.
- A local model is pinned by file hash, zero temperature and fixed seed.

**Teaching.**
1. Claude runs each stage once through the conductor, producing gold records.
2. Claude Code writes one skill per stage from them.
3. The harness-and-model pair takes the exam, several times.
4. Claude Code reads the failures and repairs the cause: a missing tool, an unclear skill, or a decision moved into code or marked "stop and escalate".
5. What passes is frozen as a qualified configuration and re-examined when the model changes.

**Escalation.** New physics code, rulings on a blocked test and unexpected failures are not handed to an unqualified model. The conductor writes a packet and stops for the owner or a Claude session.

**Exam.** Replays of 15 past CPU tasks (inv. §13); about 30 written requests with the expected plan; 16 past failures with known cause (inv. §8); 5 to 8 past fixes replayed; one end-to-end pipeline run on the 2x2. Output: a generated qualification table with one row per harness-and-model pair.

## 8. Decisions made by the owner (2026-12-09)

1. **Equal within tolerance is the standard.** `src/skqd/exact.py` is not changed.
2. **The three untracked study folders are to be tracked** (`ladder_2x5_2x6_v1`, `compressed_noiseless_v1`, `gpu_env_v1`). My reading, to confirm: code, plans, reports and summary results go into git; raw results stay out, as the existing "only summaries into git" rule says (`ladder_2x5_2x6_v1` is 8.5 GiB on disk).
3. **All agent memory becomes playbooks**, recording what went wrong and what went right. Claude Code screens each note for account names, paths and credentials before it enters the public repo.

## 9. Milestones and estimate

Estimates are mine, for Claude Code building at the pace of the earlier studies and Digonto reviewing.

**First usable version: about 2–3 weeks.**

| | Deliverable | Elapsed |
|---|---|---|
| M0 | Engine skeleton, comparison, ledger, stage 0 (survey, probe, scheduler) | 2–4 days |
| M1 | Three folders tracked, environment lists, path fixes, registry and coverage table, replays on two machines | 3–5 days |
| M2a | Pipeline end to end on the 2x2 with no model (stages 1–3, 5–8, 10, 12, 13) | 4–7 days |
| M3a | Fallback loop, Hermes adapter, skills (memory notes included), exam on one NIM model | 4–6 days |

**Rest of version 1: about 3–5 more weeks, mostly machine and queue time.**

| | Deliverable | Elapsed |
|---|---|---|
| M2b | 2x3 and 2x4 through HPC | 1–2 weeks |
| M3b | Local model, Claude Code adapter, exam repeated | 3–5 days |
| M4 | Stage 4 with any model, stage 9 with frozen sources, stage 11 with signature (2x2 on IBM) | 1–2 weeks |

Largest risks: M2a, because the stages live in several study folders with different conventions and no single entry point; M3, because no open model has been tried on this work.

## 10. Calls I made (correct any)

- Version 1 covers only inputs the repos already handle; anything else gets "not covered yet".
- Clones, not git worktrees.
- Pull-based queue for Perlmutter; signature on every QPU job.
- Memory-first scheduling.
- Qualify on a large NIM model first, then a small local one, to separate weak playbooks from a weak model.
- Version 2 physics goes in a new `su2qc-lattice` repo, with new local blocks built in `su2qc-encoding`.
- The engine is built with the existing physics loop (`/kickoff` in the new repo).

## 11. Left to the builder

- The coverage table, generated from the files and checked against section 3.
- Hermes, Claude Code and Codex details (unattended mode, skill location, tool restriction), checked against current documentation.
- The sealing mechanism for model workers, checked on Omarchy.
- Whether IQM has a working compile path or only mentions.
- Candidate local models that fit 8 GB, and whether the model should share the GPU with simulations.
- Environment lock files and the four hard-coded paths.
