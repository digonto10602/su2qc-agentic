# 000 — Kickoff: build su2qc-agentic (version 1)

- Date: 2026-12-10
- Written in chat with Claude; approved by Digonto.

## What I want

Build an agent, in this folder only, that takes a physics request (coupling $g^2$, quark mass, truncation $j_{\max}$, a lattice, optional static charges, and an observable) and carries the whole study: choose the qubit encoding, build compressed circuits, test them, prepare them for quantum-computer vendors, simulate with noise, run on HPC and hardware when I approve, analyse, and produce interactive HTML reports.

The work it produces must not depend on which language model or which agent program (harness) drives it. You, Claude Code, are the builder and the teacher. Hermes, already installed on this machine, driving a small NVIDIA NIM model, is the student that proves the independence.

All the physics already exists in my two repositories. Your job is to join it into one system, not to redo it. This file, `prompts/000-kickoff.md`, is the starter plan. Background and reasons are in `docs/design.md`; this file wins wherever the two differ. Follow my global rules and the physics loop from here.

## Hard rules

1. **Write only inside `~/Projects/su2qc-agentic`.** Never create, edit, move, rename or delete anything in any other folder, including `~/Projects/su2qc-skqd`, `~/Projects/su2qc-encoding`, `~/.claude`, Hermes's own folders, and existing Python environments. In those places you may only read.
2. **No git command that changes state outside this folder.** For read-only git commands on my repositories, set `GIT_OPTIONAL_LOCKS=0`.
3. **Use my repositories through your own copies.** Clone each into `work/` with `git clone --no-hardlinks` and record the commit. Three study folders in `su2qc-skqd` are untracked (`ladder_2x5_2x6_v1`, `compressed_noiseless_v1`, `gpu_env_v1`): copy their code, plans, reports and summary results into `work/`, not their raw results. List any uncommitted changes you see in my repositories; do not apply them without asking.
4. **Tests are small.** Every test you write or run uses at most 2 minutes of CPU time, enforced by a wrapper, and is a small edge case chosen so that a wrong implementation fails it. Reuse the stored references and results in my repositories instead of recomputing them. If something can only be checked with a longer run, do not run it: write a request saying what it would show, the CPU time and memory it needs, and what cheaper check you already tried, then ask me. I can raise the limit.
5. **Do not disturb the machine.** Check what is already running first. Use at most 4 idle cores and never cores 18–19; keep total memory for your jobs under 6 GiB; wait if free memory is below 4 GiB.
6. **No spending and no outside systems.** No submission to IBM, Quantinuum or IonQ; no Perlmutter requests; no push to any remote; no new GitHub repository. Network use is allowed for package downloads into this folder, documentation, and NIM model calls.
7. **Secrets.** Never print, log or copy an access key into this folder. Hermes's existing NIM key is used in place; if a separate Hermes profile needs it, pass it by environment variable. If that is not possible, ask me.
8. **Hermes's own set-up is not to be changed.** Do not edit its configuration, skills or memory. Use a separate profile or home directory inside this folder if Hermes supports one (check its help and documentation); if it does not, stop and ask.
9. **Existing environments are read-only.** Run the physics code with the interpreters already installed (for example the `coding` environment), with `PYTHONDONTWRITEBYTECODE=1`, and install nothing into them. Put anything new in a virtual environment inside this folder.
10. **Never weaken a test, loosen a tolerance or type a number by hand.** Every reported number comes from a result file, with the command that produced it.

**First step, before any other work:** install a project-level hook in this folder that blocks any file edit or shell command writing outside `~/Projects/su2qc-agentic`, and test that it blocks. If it needs a restart to take effect, say so and stop.

## What already exists (read these first)

- `su2qc-skqd`: Hamiltonian, exact references, encodings, circuits and compressed circuits for open ladders 2x2, 2x3, 2x4 with quarks and static charges at $j_{\max}=\tfrac12$; vendor circuits (IBM, Quantinuum, IonQ); noisy simulation; hardware results for 2x2; analysis; `explain/` HTML pages; the inventory at `agentic/000-inventory.md` if present.
- `su2qc-encoding`: one pure-gauge plaquette with eight outer links, five encodings at $j_{\max}=\tfrac12$ and three at $1$, with compression archives and Lean-proved rules.
- Agent memory notes: `su2qc-skqd/.claude/agent-memory/`, the matching folder in `su2qc-encoding`, and my project notes under `~/.claude/projects/`. Turn all of them into playbooks recording what went wrong and what went right. Screen each for account names, machine paths and credentials first.

## What to build

**A. The conductor** (plain Python, standard library only, no model inside):
- one command that accepts the physics request and runs the pipeline as far as the request allows;
- a registry of every task: command, environment, inputs, outputs, seeds, time and memory cost, and its check;
- a runner that enforces the CPU, memory and core limits;
- a comparison tool. Two results are **Equal** when every text, integer, criterion and PASS flag is identical and every decimal number agrees to relative $10^{-9}$ or absolute $10^{-12}$. Record also whether they are byte-identical;
- an append-only record of every run: task, commit, environment, input and output hashes, harness and model;
- guards in code: protected paths, thresholds that cannot change without a file signed by me, refusal of anything that costs money without my signature.

**B. The pipeline stages**, each wrapping existing scripts in `work/`:
0. survey the machine, read my resource file, plan parallel jobs within memory;
1. recommend an encoding from measured tables;
2. list the compression rules and adopted circuits already learned;
3. apply them to the requested circuits;
4. search for further compression with a model, each proposal verified exactly before adoption;
5. gate counts against the best known in the repositories;
6. run tests locally and prepare HPC jobs (CUDA-Q or Qiskit);
7. correctness by the existing physics tests;
8. circuits for each vendor, with fixed compiler seeds;
9. device-noise lookup, frozen in a dated file with sources;
10. noisy simulation with fixed seeds;
11. hardware submission, prepared as a dry run that waits for my signature;
12. analysis of counts;
13. interactive HTML of every test, result and explanation.

**C. Coverage.** Accept any open $2\times L_x$ ladder with quarks and static charges at $j_{\max}=\tfrac12$, and the single plaquette at $j_{\max}=\tfrac12$ and $1$. Build longer ladders by placing the pieces that already exist at 2x4. For every request, report the furthest stage reached and why it stopped. For anything not covered, answer "not covered yet" and name what is missing. Generate the coverage table from the files; do not trust my summary.

**D. Model and harness independence.**
- The frozen pipeline runs with no model and no harness.
- Tools are offered as commands and through an MCP server. A model's output is always a choice from a fixed list, checked against a schema.
- Adapters: Hermes; a fallback loop inside the conductor that talks to any OpenAI-compatible endpoint; Claude. You may use the Claude Agent SDK (the Claude Code SDK), MCP and hooks to build these, but the conductor must run without any of them.
- Nothing the pipeline needs may live in a harness's memory, sub-agents, scheduler or permission settings.
- Hermes sessions run sealed: write access only to a scratch copy inside this folder.

**E. Teaching and the independence check.**
1. Run each stage once yourself through the conductor and keep the records as the reference.
2. Write one playbook per stage from those records and from the memory notes.
3. Find out which NIM models Hermes can reach. Target the smallest Nemotron model.
4. Have each of these do the same set of requests, three times each:
   - (a) the conductor alone;
   - (b) Claude;
   - (c) Hermes with the smallest Nemotron;
   - (d) the fallback loop with the same Nemotron;
   - (e) Hermes with a larger NIM model, only if (c) fails, to tell a weak model from a weak playbook.
5. Pass means every result file is Equal to (a). Where a run fails, read its transcript and repair the cause: a missing tool, an unclear playbook, or a decision that belongs in the conductor. Never repair by loosening a check.
6. **Compression search is allowed to differ and must still be checked.** Give each model the same small search budget. Confirm that every circuit it adopts passes exact verification, report the gate counts each model reached against the known best, and confirm that the noiseless observables computed from each model's circuits are Equal.
7. Write a generated qualification table: one row per harness-and-model pair, one column per stage.

**F. Last, only after A–E pass:** for long ladders, matrix elements generated only for the sampled states, a time-step bound that does not need the exact spectrum, and a tensor-network simulator if one is available in the installed CUDA-Q or Qiskit. Test each on 2x2 and 2x3 against the existing full results.

## Order of work (target: 7 days)

- Day 1: hook, clones, survey of both repositories and the memory notes, coverage table, plan and locked acceptance tests.
- Day 2: conductor core; replay small existing gates and show they are Equal.
- Day 3: stages 0–3, 5–7 on 2x2; ladder construction and counts for any $L_x$.
- Day 4: stages 8, 10, 12, 13 on small cases, using stored hardware counts for the analysis.
- Day 5: tools, MCP server, fallback loop, Hermes adapter, playbooks.
- Day 6: the independence check and first repairs.
- Day 7: second repairs, compression-search check, qualification table, HTML report, documentation.
- Part F only if ahead of this.

## Stop and ask me when

- a check needs more than 2 minutes of CPU time;
- anything would write outside this folder, or change Hermes's set-up;
- an acceptance test or tolerance looks wrong;
- a result contradicts the stored references and you find no bug;
- you would need a key, a login, money, or a push.

While waiting for my answer, continue with work that does not depend on it.

## Done means

- One command runs a 2x2 request through every stage, with hardware as a signed-off dry run.
- Every stage has a test under 2 minutes that a wrong implementation fails.
- The qualification table exists and states plainly which pairs passed which stages, including any the smallest Nemotron failed.
- The compression-search check is reported for each model.
- A list of the longer runs that would be needed to prove each larger case, with their cost, waiting for my approval.
- A final check showing that nothing outside this folder was written by you.
- A report to me in my usual order: what was asked, what was done, what it means, problems and assumptions.
