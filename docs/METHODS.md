# METHODS — su2qc-agentic

Every method the conductor uses, with its definition, conventions and source. Updated by the planner only.
Last change: 2026-12-10, with `prompts/001-v1-build-plan.md` (milestone 1). Checked numbers in this file come from `reports/research/002-survey-existing-pipeline-coverage.md` §3.

Words: the **conductor** is the plain-Python program (standard library only, no model inside) that runs the pipeline. A **task** is one registered command with its environment, inputs, outputs, seeds, cost and check. A **gate** is a script of the source repositories that writes a result file `validation/<name>.json`. A **clone** is the read-only copy of a source repository under `work/`. A **JSON Pointer** is the standard way to name one place inside a JSON document, e.g. `/criteria/3/passed` (RFC 6901, https://www.rfc-editor.org/rfc/rfc6901).

## 1. Comparing two results: Equal, Exact, byte-identical

Source of the definition: `prompts/000-kickoff.md` part A ("Two results are **Equal** when every text, integer, criterion and PASS flag is identical and every decimal number agrees to relative $10^{-9}$ or absolute $10^{-12}$. Record also whether they are byte-identical") and `docs/design.md` (Exact). Module: `engine/compare.py`. Tests: `tests/acceptance/m1/test_m1_compare.py`.

### 1.1 Values

A result file is parsed as JSON into values of seven kinds: object, list, text, integer, decimal number, flag (true/false), null. Two values are compared only if they are of the same kind; a kind mismatch is a difference. In particular (these are the traps of a Python implementation):

- an integer is not a decimal number: `1` and `1.0` differ (the kind is what the file says: a number written without `.`, `e` or `E` is an integer);
- a flag is not an integer: `true` and `1` differ (in Python `True == 1`);
- null equals only null.

Rules per kind:

- **text**: identical character sequences. No trimming, no case folding, no Unicode normalisation. Numbers written inside a text (`"0.242%"`, `"= 38"`) are text.
- **integer**: identical, at any size (no conversion to floating point).
- **flag**: identical.
- **decimal numbers** $a$, $b$ are equal when
  $$|a-b|\le \epsilon_{\rm abs}\quad\text{or}\quad |a-b|\le \epsilon_{\rm rel}\,\max(|a|,|b|),\qquad \epsilon_{\rm rel}=10^{-9},\ \ \epsilon_{\rm abs}=10^{-12}.$$
  Either condition suffices ("or", as the kickoff says). The relative test uses $\max(|a|,|b|)$ so that the rule is symmetric in $a$ and $b$. NaN equals only NaN; $+\infty$ equals only $+\infty$, $-\infty$ only $-\infty$; $-0.0$ equals $0.0$.
- **list**: same length and equal element by element, in order. The order of a list is significant.
- **object**: same set of keys and equal value by value. The order of keys is not significant.

Why both tolerances are needed, from real files: a rerun of gate CS differs from the stored file by $3.1\times10^{-18}$ on a number of size $4\times10^{-16}$ (relative difference $8\times10^{-3}$, pure round-off; only the absolute rule accepts it), and a rerun of gate E3 differs by up to $4.6\times10^{-13}$ relative on energies of order 1–10 (only the relative rule accepts the largest ones). Double precision resolves $2.2\times10^{-16}$ relative, so $10^{-9}$ leaves six orders of magnitude for accumulated round-off and still rejects any physical change.

### 1.2 Volatile keys

Some keys legitimately change from run to run: wall-clock times and the description of the machine. Each task output declares them as a list of JSON Pointers; `*` stands for exactly one segment (`/data/timing/*/1`). A pointer removes the value it names (with everything below it) from both documents before comparison; matching is by whole segments (`/data/build` does not match `/data/build_time_s`). The comparison reports the list of pointers actually removed.

A volatile pointer may never hide a verdict: `/status`, `/gate`, anything under `/criteria`, the whole `/data` block, the whole document and a leading `*` are refused when the registry is loaded. Volatile keys are thresholds in the sense of §6: changing them needs the owner's signature once locked.

Volatile keys found so far in the source gates: `/runtime_s`, `/environment` (every gate), `/data/build_time_s` (E3), `/data/timing/*/1` (L2), `/data/runtimes` (H0_model).

### 1.3 The three levels

For two files A and B and a list of volatile pointers:

- **Equal**: after removing the volatile keys, the documents are equal by §1.1.
- **Exact**: after removing the volatile keys, the canonical forms are identical. Canonical form: JSON with keys sorted, separators `,` and `:`, ASCII escapes, decimal numbers written with Python's shortest round-trip `repr`. Exact implies Equal. (This is the design document's "identical hash of the result file after removing timing and environment keys".)
- **byte-identical**: the SHA-256 digests of the raw files are identical. Recorded always; expected only for files without timing keys.

Output of a comparison: `equal`, `exact`, `byte_identical`, `sha256_a`, `sha256_b`, `volatile_removed`, `n_values` (number of leaf values compared) and `differences`, a list of `{path, kind, a, b}` with `kind` one of `type`, `keys`, `length`, `int`, `float`, `text`, `bool`, `bytes`. Order of differences: objects are walked in sorted key order; a `keys` difference is reported at the object and the common keys are still compared; a `length` difference is reported at the list and the list is not entered.

Other file kinds: `jsonl` (one JSON document per line; compared as a list of documents, volatile pointers applying to each line) and `bytes` (Equal = Exact = byte-identical; no volatile keys).

Measured on 2026-12-10 (clone commit `33fed93d`, report 002 §3): E2 Equal and Exact; CS Equal, not Exact; E3 Equal, not Exact; `data/references.json` Equal, not Exact; CV_2x2_info and H0_dryrun Equal and Exact; L5 not Equal (different simulation engine).

## 2. Seeds, threads and engines: what makes a task repeatable

Policy (sources: kickoff parts A and B "fixed seeds"; inventory `work/su2qc-skqd/agentic/000-inventory.md` §4; report 002 §3 and §7):

1. Every seed belongs to a task and is written in the registry as `{name, value, where}`; the conductor copies the list into the ledger entry of each run. A task without random numbers states `"seeds": []`. Seeds are integers typed in the registry from the source script that uses them (`where` gives file and line); no seed is drawn at run time.
2. The number of threads belongs to the task. The runner sets `OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, `MKL_NUM_THREADS`, `NUMEXPR_NUM_THREADS` and `RAYON_NUM_THREADS` to `1` unless the task's `env` says otherwise, so a result never depends on how many cores happened to be idle. Measured reason: the stored result of gate L3 (Qiskit 2.5.2 transpiler, which uses the Rayon thread pool) is reproduced with 2 or 4 transpiler threads and **not** with 1 (16 integers differ); the linear-algebra thread count changes the order of nearly degenerate eigenvectors (memory-note lesson).
3. The simulation engine belongs to the task. A sampling task names its target (CUDA-Q `qpp-cpu` or `nvidia`; Aer method and device) in its command or `env`. Measured reason: gate L5 picks the graphics card when one exists and is then not Equal to the stored laptop result.
4. For samplers, the seed alone does not fix the stream: the number of shots per call does too (Aer offsets the seed per shot; neighbouring seeds are correlated). A sampling task fixes seed and call size together.
5. Known non-seeded source of variation: the sparse eigen-solver of `src/skqd/exact.py` starts from a random vector. Observed effect: relative differences up to $1.8\times10^{-14}$ run to run and $4.6\times10^{-13}$ between machines — inside Equal, outside Exact. Such tasks use the check `equal-to-reference`; tasks without decimals or with fully seeded arithmetic may use `exact-to-reference`.
6. The compression search (stage 4) is the one place where different models may give different results; there the check is exact verification of every adopted circuit, not equality of the search path (kickoff E.6).

## 3. Running a task under limits

Source of the limits: kickoff rules 4, 5 and 9. Module: `engine/limits.py`. Tests: `tests/acceptance/m1/test_m1_limits.py`.

Limits, two layers:

- **Ceilings of the kickoff, constants in the code**: at most 4 cores, never cores 18–19; at most $6\ \mathrm{GiB}$ for all conductor jobs together; no start while free memory is below $4\ \mathrm{GiB}$; at most 120 s of CPU time per test; existing environments used read-only with `PYTHONDONTWRITEBYTECODE=1`.
- **The machine share, one project file `config/resources.json`** (coordinator, 2026-12-10; the desktop is shared with other sessions and the share is renegotiated from time to time): the set of cores this project may use (`"cores": "7-9"` on 2026-12-10), the memory cap for all its jobs together (`"max_total_mem_gib": 3`), the free-memory floor (`"min_free_mem_gib": 4`) and the niceness (`"nice": 10`). The runner reads this file at every start. The file can only tighten the ceilings: the effective cap is $\min(\text{file}, 6\ \mathrm{GiB})$, the effective floor $\max(\text{file}, 4\ \mathrm{GiB})$, cores 18–19 are removed from the set even if the file lists them, and more than 4 cores per task are refused whatever the file says. A missing or unreadable file refuses every run (fail closed). No core number of the share appears in the code or in the tests.

Method (Linux, standard library only):

- The task starts in its own session (`setsid`), so the task and everything it starts can be found and killed together.
- **CPU time of the whole task** is measured, not of one process: every poll sums, over all processes of that session, user + system time including the time of children that already ended and were collected (fields `utime`, `stime`, `cutime`, `cstime` of `/proc/<pid>/stat`; `man 5 proc`); the running maximum is kept. A per-process limit (`RLIMIT_CPU`) is not used as the method because a task with $p$ workers would get $p$ times the limit.
- **Memory of the whole task** is the sum of resident memory over the same processes (field `rss`). Shared pages of forked workers are counted once per worker, so the sum can only over-estimate: the limit errs on the safe side. Address-space limits (`RLIMIT_AS`) are not used: numerical libraries and CUDA reserve far more address space than they touch.
- Poll interval $\Delta\le0.25$ s. A task with $p$ busy processes can therefore exceed a CPU limit $T$ by at most $p\,\Delta$ plus the time to deliver the kill: $t_{\rm CPU}\le T+p\,\Delta+\delta$. The acceptance tests allow 1.5 s for $p=1$ and 2.5 s for $p=3$ ($\delta$ up to about 1.2–1.7 s on a loaded machine).
- Over a limit, the whole session is killed with SIGKILL and the result is `KILLED_CPU`, `KILLED_MEMORY` or `KILLED_WALL`; nothing of the task may survive it. Reported numbers: `cpu_seconds` and `peak_rss_bytes` are the larger of the polled value and the kernel's accounting returned when the process is collected (`os.wait4`), so a task shorter than one poll is still measured.
- **Cores**: the child is bound to the granted cores (`sched_setaffinity`) and set to the configured niceness before it starts. Granted cores are chosen at run time **inside the configured set only**, as its idlest cores by `/proc/stat` over a sampling window, excluding every core whose busy fraction is $\ge0.25$ ("idle" threshold: a core running one compute job shows about 1.0, background activity below 0.1; 0.25 separates the two with margin). A request for a core outside the set is refused. If fewer idle cores exist in the set than the task needs, the conductor waits.
- **Admission**: with cap $C$ and floor $F$ from the machine share, a job asking for $M$ bytes starts only if (a) available memory (`MemAvailable` of `/proc/meminfo`) is at least $F$, (b) the sum of the limits of running conductor jobs plus $M$ is at most $C$, (c) available memory minus $M$ is at least $F$. Condition (c) is stricter than the kickoff's wording ("wait if free memory is below 4 GiB"): it also refuses a job that would itself push free memory below the floor. Planner's reading; flagged to the owner.
- Environment of the child: the conductor's environment without any variable whose name contains `KEY`, `TOKEN`, `SECRET`, `PASSWORD`, `PASSWD` or `CREDENTIAL` (kickoff rule 7), plus the thread settings of §2, plus the task's own `env`.
- Second barrier named by `config/resources.json` for memory: start the job inside `systemd-run --user --scope -p MemoryMax=<limit> -p MemorySwapMax=0` (the kernel then enforces the memory limit exactly, between polls too; documented in `systemd.resource-control(5)`, https://www.freedesktop.org/software/systemd/man/latest/systemd.resource-control.html). The polling method stays the required one because it also works where no user service manager runs; the acceptance tests pass with either. Core binding cannot be delegated to systemd on this machine (the file says so), hence `sched_setaffinity`.

The 2-minute test wrapper (`engine/testwrap.py`) runs each test id in its own limited process with a CPU limit of at most 120 s and reports PASS / FAIL / KILLED_CPU per test; a larger limit is refused.

## 4. The ledger: an append-only record with a hash chain

Source: kickoff part A ("an append-only record of every run: task, commit, environment, input and output hashes, harness and model"). Module: `engine/ledger.py`. Tests: `tests/acceptance/m1/test_m1_ledger.py`. The construction is the standard hash chain (as in git commits and certificate-transparency logs; Haber and Stornetta, "How to time-stamp a digital document", J. Cryptology 3 (1991) 99, doi:10.1007/BF00196791).

One JSON line per run. Entry $n$ is `{seq: n, prev: h_{n-1}, hash: h_n, record: r_n}` with
$$h_n=\mathrm{SHA256}\big(\mathrm{canon}(\{\texttt{seq}{:}\,n,\ \texttt{prev}{:}\,h_{n-1},\ \texttt{record}{:}\,r_n\})\big),\qquad h_{-1}=\texttt{"0"}\times64,$$
where canon is the canonical JSON of §1.3. Consequences: editing, removing or re-ordering any earlier entry changes a hash and `verify()` fails. Removing the **last** entries cannot be seen from the chain alone; it is detected by `verify(anchor=...)` against a head `{seq, hash}` recorded elsewhere (in the milestone report and in git at each gate).

Writing: the file is opened for appending, an exclusive lock (`flock`) is held while the whole chain is verified and the new line is written, so two conductor processes never interleave or fork the chain and nobody appends to a damaged ledger. The module has no function that changes or removes an entry. A record must contain `task, commit, environment, inputs, outputs, harness, model`; `commit` is the clone's commit read by the conductor (not the value a gate writes about itself, see report 002 §3). A record containing a key name or a value that looks like an access key is refused (kickoff rule 7).

## 5. Replaying a gate without touching the clone

Source: kickoff rules 1–3, 9; report 002 §3. Module: `engine/replay.py`. Tests: `tests/acceptance/m1/test_m1_replay.py`.

1. The task's declared inputs are copied out of the clone at its commit into a fresh run folder inside the project (`git archive HEAD -- <inputs> | tar -x -C <run folder>`, with `GIT_OPTIONAL_LOCKS=0`). Only committed content is used; a gate cannot overwrite a stored reference (gate E3 rewrites `data/references.json`; every gate writes `validation/` and `reports/`).
2. Every input file is hashed (SHA-256); the command runs in the run folder under §3 with the interpreter of the named environment.
3. Each declared output is compared (§1) with its reference file in the untouched clone.
4. Status: `REFUSED` (a guard said no, or — after waiting the allowed time — free memory stayed below the floor or no core of the share was idle; the result says which in `refused_by`), `KILLED_*` (limit), `FAILED` (exit code differs from the task's `expected_returncode`, default 0), otherwise `EQUAL` or `DIFFERENT`. A gate whose stored verdict is FAIL and whose script exits 1 is replayed with `expected_returncode: 1` and can be `EQUAL`.
5. One ledger entry per replay, whatever the status.

## 6. Owner signatures and guards

Source: kickoff part A ("guards in code: protected paths, thresholds that cannot change without a file signed by me, refusal of anything that costs money without my signature"). Modules: `engine/guards.py`, `engine/signing.py`. Tests: `tests/acceptance/m1/test_m1_guards.py`.

Signature method (planner's default; **the owner decides**, see plan §11): OpenSSH file signatures, available on this machine without installing anything. The owner signs a small approval file with
`ssh-keygen -Y sign -f <private key> -n su2qc-agentic <approval.json>` (writes `<approval.json>.sig`), and the conductor verifies with
`ssh-keygen -Y verify -f owner/allowed_signers -I owner -n su2qc-agentic -s <approval.json>.sig < <approval.json>`.
Reference: `ssh-keygen(1)`, options `-Y sign` / `-Y verify` and section ALLOWED SIGNERS (https://man.openbsd.org/ssh-keygen); OpenSSH 8.2 or later. The namespace `su2qc-agentic` prevents a signature made for another purpose (git commits use `git`, files often `file`) from being accepted. The private key never enters the project folder; `owner/allowed_signers` holds only the public key. Anything else — no signature, a stranger's key, wrong namespace, changed file, missing tool, missing or empty allowed-signers file — counts as "not signed" (fail closed).

An approval is a JSON file `{kind, subject, sha256, note, date}` in `owner/approvals/`; `kind` is `threshold-change`, `paid-task`, `long-run` or `limit-raise`; `sha256` binds it to one exact content (a file's digest, or the digest of the canonical JSON of a task), so an approval cannot be reused after the thing approved has changed.

Guards:

- **Protected paths.** A write is refused if its resolved path (after `~`, `..` and symbolic links) lies outside the project, or inside `tests/acceptance/`, `work/su2qc-skqd/`, `work/su2qc-encoding/`, `work/memory-notes/`, `owner/`, `config/`, `.claude/`, `.git/`, `ledger/`, or is `prompts/000-kickoff.md`. Comparison is by path components. (The ledger is written only by `engine/ledger.py`; `config/resources.json` is changed only by the coordinator after agreement with the other sessions.)
- **Thresholds.** `owner/thresholds.lock.json` lists threshold-bearing files with their SHA-256. If a listed file differs from its locked digest (or is gone), the conductor refuses to run unless a signed `threshold-change` approval names that file and its new digest.
- **Money and long runs.** A task whose cost kind is anything but `none` needs a signed `paid-task` approval for exactly that task; a task declaring more than 120 s of CPU needs a signed `long-run` approval. A task without a cost statement is refused.

## 7. The coverage table

Source: kickoff part C. Module: `engine/coverage.py`. Tests: `tests/acceptance/m1/test_m1_coverage.py`. The table is computed from files by rules ("stage $s$ of case $c$ is *stored* if a file matching pattern $p$ exists"); the rules are data in `projects/<repository>/coverage_rules.json`, every piece of evidence is listed with its path and SHA-256, and couplings $(g^2, m)$ are read from the files. State of a stage: `stored`, `runnable` (a registered task within the limits exists), `needs-owner`, `missing`, `optional`, `not-applicable`. The **furthest stage** of a request is the largest $n$ such that every stage $0..n$ is `stored`, `runnable`, `optional` or `not-applicable`; the first other stage and its reason is "why it stopped". The rule list is in plan §6.
