# METHODS — su2qc-agentic

Every method the conductor uses, with its definition, conventions and source. Updated by the planner only.
Last change: 2026-12-14, amendment A2 of `prompts/003-m3-plan.md` (sizes of the two costly checks of a pipeline run: §8, §14, §16, one rule of §19; the cost of the simulator task corrected in §16). Before: 2026-12-14, amendment A1 of `prompts/003-m3-plan.md` (owner decision: sources that were not read directly, §15 and one paragraph of §19). Before: 2026-12-14, with `prompts/003-m3-plan.md` (milestone 3: additions to §2, §7, §8, §10, §13; new §14–§20; numbers from `reports/research/004-m3-plan.md`). Before: 2026-12-11, with `prompts/002-m2-plan.md` (milestone 2: additions to §1, §2, §3, §5, §7; new §8–§13). Before: 2026-12-10, with `prompts/001-v1-build-plan.md` (milestone 1). Checked numbers in this file come from `reports/research/002-survey-existing-pipeline-coverage.md` §3.

Words: the **conductor** is the plain-Python program (standard library only, no model inside) that runs the pipeline. A **task** is one registered command with its environment, inputs, outputs, seeds, cost and check. A **gate** is a script of the source repositories that writes a result file `validation/<name>.json`. A **clone** is the read-only copy of a source repository under `work/`. A **JSON Pointer** is the standard way to name one place inside a JSON document, e.g. `/criteria/3/passed` (RFC 6901, https://www.rfc-editor.org/rfc/rfc6901).

## 1. Comparing two results: Equal, Exact, byte-identical

Source of the definition: `prompts/000-kickoff.md` part A ("Two results are **Equal** when every text, integer, criterion and PASS flag is identical and every decimal number agrees to relative $10^{-9}$ or absolute $10^{-12}$. Record also whether they are byte-identical") and `docs/design.md` (Exact). Module: `engine/compare.py`. Tests: `tests/acceptance/m1/test_m1_compare.py`.

### 1.1 Values

A result file is parsed as JSON into values of seven kinds: object, list, text, integer, decimal number, flag (true/false), null. Two values are compared only if they are of the same kind; a kind mismatch is a difference. In particular (these are the traps of a Python implementation):

- an integer is not a decimal number: `1` and `1.0` differ (the kind is what the file says: a number written without `.`, `e` or `E` is an integer);
- a flag is not an integer: `true` and `1` differ (in Python `True == 1`);
- null equals only null.

Reading a file (added 2026-12-11; behaviour of milestone 1, noted by tester report 004): a result or request file must be one JSON document in UTF-8. Refused, never repaired: an object with a **repeated key** (Python's parser would silently keep the last one), a **byte-order mark** at the start, bytes that are **not UTF-8**, and text after the document. `engine/compare.py` raises `ValueError`, `engine/request.py` raises `RequestError`. Reason: two files that a lenient parser reads as equal can differ in exactly the key that was dropped.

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

**Check against the stored reference (added 2026-12-11, audit 001 N3).** The name of a pointer does not show what lies below it (`/meta` may hold `/meta/ok`). Before a replay runs, every pointer of a JSON output is applied to the stored reference, and the replay is refused (`REFUSED`, `refused_by: "volatile"`) if anything it would remove contains, at any depth,

- a flag (true or false; the integers 0 and 1 are not flags),
- a text that is a verdict word as a whole, after trimming blanks and ignoring case: `PASS`, `FAIL`, `PASSED`, `FAILED`, `STOP`,
- a key named `status`, `gate`, `criteria` or `passed`.

`engine.registry.volatile_offenders(pointers, document)` returns the sorted list of the offending places as JSON Pointers. Checked on 2026-12-11 (planner): none of the 20 pointer/reference pairs registered in milestone 1 is hit. The rule can refuse a harmless key (a text `"pass"` inside a machine description); the cure is then a narrower pointer, not an exception.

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
   Added 2026-12-11 (audit 001 B1 and N1, audit 002 note 3, fix report 001 §6): (a) a run of consecutive seeds is written `{name, first, count, where}` with integers and `count` $\ge2$; it stands for `first, first+1, …, first+count-1` (`engine.registry.seed_values`). A seed has either `value` or `first` and `count`, never both. This replaces the milestone-1 habit of writing the range into the name. Non-consecutive seeds are listed one by one. (b) A **default seed of a library** that a task reaches through a call (gate L3: `seed_transpiler=7` set in `src/skqd/circuits_qiskit.py`, not in the gate script) is a seed of the task; `where` names the line that fixes the value. `"seeds": []` therefore means "no random number is drawn anywhere under this command", which has to be checked by reading the import closure or tracing a run, not only the script.
2. The number of threads belongs to the task. The runner sets `OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, `MKL_NUM_THREADS`, `NUMEXPR_NUM_THREADS` and `RAYON_NUM_THREADS` to `1` unless the task's `env` says otherwise, so a result never depends on how many cores happened to be idle. Measured reason: the stored result of gate L3 (Qiskit 2.5.2 transpiler, which uses the Rayon thread pool) is reproduced with 2 or 4 transpiler threads and **not** with 1 (16 integers differ); the linear-algebra thread count changes the order of nearly degenerate eigenvectors (memory-note lesson).
3. The simulation engine belongs to the task. A sampling task names its target (CUDA-Q `qpp-cpu` or `nvidia`; Aer method and device) in its command or `env`. Measured reason: gate L5 picks the graphics card when one exists and is then not Equal to the stored laptop result.
4. For samplers, the seed alone does not fix the stream: the number of shots per call does too (Aer offsets the seed per shot; neighbouring seeds are correlated). A sampling task fixes seed and call size together.
5. Known non-seeded source of variation: the sparse eigen-solver of `src/skqd/exact.py` starts from a random vector. Observed effect: relative differences up to $1.8\times10^{-14}$ run to run and $4.6\times10^{-13}$ between machines — inside Equal, outside Exact. Such tasks use the check `equal-to-reference`; tasks without decimals or with fully seeded arithmetic may use `exact-to-reference`. Noted by the fixer (report 001 §6): the ARPACK generator behind SciPy's sparse solver cannot be seeded from Python, but it draws nothing when a start vector `v0` is passed. Watch (audit 002 note 4): for gate E3 the measured spread is up to $2.9\times10^{-13}$ absolute, a factor of about 3 below the absolute tolerance; decimals near zero pass on that rule alone.
6. The compression search (stage 4) is the one place where different models may give different results; there the check is exact verification of every adopted circuit, not equality of the search path (kickoff E.6).
7. **Command rule** (added 2026-12-11; replaces the literal test for `-c` of milestone 1, tester report 006 R1/R2). A task command is a list `[ "{python}", option…, script, argument… ]`: the first element is the placeholder of the named environment's interpreter; then zero or more options, each exactly one of `-B`, `-I`, `-u`, `-E`, `-s`; then the script: a relative path without `..`, ending in `.py`, that is a declared input (equal to an entry of `inputs`, `untracked_inputs` or `project_inputs`, or inside a declared input folder, compared by path components). Everything after the script belongs to the script and is not interpreted (a script may have its own `-c`). Consequences: inline code cannot be written in any spelling (`-c`, `-Ic`, `-cCODE`, `-`, `-m module`, another program such as `env`, `perl`, `node`, `uv`, a shell), and the code that runs always has a recorded hash. `{name}` inside an argument is replaced by the value of a declared integer parameter.
8. **Flaky-replay rule** (planner's rule, 2026-12-11; from the owner's rule "never special-case a test to make it pass"). A replay is never repeated until it comes out right. Every replay is in the ledger. `REFUSED` because the machine was busy is not a verdict and may be repeated. If two replays of the same task hash, clone commit and input hashes give different verdicts (`EQUAL` and `DIFFERENT`), the task is **unstable**: the reported verdict is the worse one, the differences are kept, and the cause (an unseeded source of randomness, threads, an engine) is found before the task is used as evidence. In milestone 2 this is a procedure for the tester and the coordinator; no code enforces it yet.

**Additions of milestone 3.** The compiler seed, the optimisation level and the compiler's thread count are task parameters of stage 8 (§14); the simulator seed and the call size are task parameters of stage 10 (§16). A simulator result is repeatable only for a fixed pair (seed, call size), and only on one machine.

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

Two changes of 2026-12-11 (benchmark report 001; tests `tests/acceptance/m2/test_m2_testwrap.py`):

- **Load sample.** Choosing idle cores needs a 0.5 s sample of `/proc/stat`. Milestone 1 took one before every test (measured: 71.6 s of 245.3 s wall for 143 tests, 29 %). Now a sample is reused for tests that start less than `SAMPLE_MAX_AGE_SECONDS` $=5$ s after it was taken; the first test of every call takes a fresh one; a sample that did not show enough idle cores is never reused. Why 5 s keeps kickoff rule 5 ("wait for idle cores"): the jobs of the other sessions last minutes to hours and a wrapped test 0.15 s (median), so the load picture changes on a much longer time scale than the cache; a test that lands on a core that became busy is only slower, and its CPU limit is unchanged.
- **Machine busy.** A test whose output contains the exact text `MACHINE BUSY, NOT A CODE DEFECT` was refused by the shared machine (free memory under the floor, no idle core). The wrapper pauses (`busy_pause_seconds`, default 5 s) and runs it again, at most `busy_retries` more times (default 2, at most 5). The entry reports `attempts` and `busy_attempts`; a test that is busy in every attempt gets the status `BUSY`, which is not PASS and makes the whole call not ok. Any other failure is final at its first attempt. A defect that produced the marker wrongly would therefore show as `BUSY` for ever, never as PASS.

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
   Changed 2026-12-11 (audit 001 N2): the reference is the **committed** file (`git show HEAD:<path>`), like the inputs; the result and the ledger record say `reference_source: "HEAD"` and list in `worktree_differs` every declared input or reference whose file in the clone's folder differs from the commit. Reason: a gate that was once run inside the clone may have overwritten its own reference there (E3 rewrites `data/references.json`); comparing with the folder would then compare a result with itself. Only a reference folder given explicitly (tests, `references_dir`) is read as files (`reference_source: "directory"`). Inputs named in `untracked_inputs` are not in the commit; they are copied from the clone's folder, hashed, and listed as untracked in the record.
   Added 2026-12-11: an output that is also a declared input already lies in the run folder before the command starts. Its modification time is set to a fixed old value before the run; if it still has that value afterwards the command **did not write** it, the comparison says `written: false` with an error text, and the status is `DIFFERENT`.
   Added 2026-12-11: before the run, the volatile pointers are checked against the reference (§1.2); a hit ends the replay as `REFUSED`, `refused_by: "volatile"`.
4. Status: `REFUSED` (a guard said no, or — after waiting the allowed time — free memory stayed below the floor or no core of the share was idle; the result says which in `refused_by`), `KILLED_*` (limit), `FAILED` (exit code differs from the task's `expected_returncode`, default 0), otherwise `EQUAL` or `DIFFERENT`. A gate whose stored verdict is FAIL and whose script exits 1 is replayed with `expected_returncode: 1` and can be `EQUAL`.
5. One ledger entry per replay, whatever the status.
6. Provenance in every record (added 2026-12-11, audit 001 N7): `conductor {commit, dirty}` — the commit of the repository that holds `engine/` and whether it had uncommitted changes; `threads` — the values of the five thread variables of §2.2 as the task saw them; `machine {n_cpus, cpu_model, mem_total_bytes}` (no host name, no user name, no home path: the ledger is public); where they apply `parameters`, `untracked_inputs`, `project_inputs {path: sha256}` and `request_sha256` (§8).
7. A task with the check `verifier` has no stored reference: its script computes a result with per-item numbers, and the conductor recomputes the verdict from those numbers (it does not trust a flag written by the script). Used by the local term check (§13).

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

Added 2026-12-11 (plan 002; tests `tests/acceptance/m2/test_m2_ladder.py`, `test_m2_encoding.py`):

- **Site convention of `static_sites`**: site $s=x_1L_y+x_2$ with $x_1=0..L_x-1$ the column and $x_2=0..L_y-1$ the row, as in `work/su2qc-skqd/src/skqd/lattice.py`; for the ladder $L_y=2$, so $s=2x_1+x_2$.
- **Provenance**: the table names, per repository, the rules file and its SHA-256 (`rules_sha256`) and the generator (`engine/coverage.py`) with its SHA-256; every piece of evidence says whether its file is part of the clone's commit (`tracked`). The three study folders copied into the clone are not.
- **Case-specific**: a stage says `case_specific: false` when its rule points at documents shared by all cases (stages 2 and 9 of the ladders today). `highest_case_specific_stored_stage` of a case ignores those (audit 001 N8).
- **Stage 6 of the ladders 2x2–2x4** (audit 001 N4) is `stored` on the evidence of the stored verifications of the compressed circuits themselves: `five_encodings_skqd_v1/results/verify/compressed_*_2x<Lx>.json` and the `verification_files` named in the family headers. Gates E2, CS, E3 check the Hamiltonian and the basis, not these circuits; they are stage 7.
- **Basis of a stage.** `basis: "extrapolated"`: stage 1 of a ladder size without a count table, when the rule of §10 can extrapolate. `basis: "constructed"`: stages 3 and 5 of a ladder with $L_x\ge7$ at the coupling of the stored pieces, obtained from the term map rule (§12); the answer then carries `constructed: {rule, verified: "not verified by a full check", local_check}`. Such a ladder stops before stage 6: its full circuit check is a long run that needs the owner. These states are `runnable`, never `stored`.
- **Theory.** A request names its theory (default `kogut-susskind`); the plaquette tables also hold a quantum link model (rishon) and a fuzzy gauge theory, which have no $j_{\max}$ and state `comparable_with: []`. Every encoding of a plaquette answer says `same_theory`; requests for the other theories answer "not covered yet" in milestone 2. A coupling in a plaquette request is listed under `ignored_fields`: the plaquette gate tables do not depend on it.

**Additions of milestone 3.** Evidence rules of stages 8, 10, 11 and 12 carry a `vendor` tag. A request that names a vendor keeps only that vendor's evidence (and untagged evidence); a stage left without evidence is `missing` with the words "not covered yet". A request without a vendor is answered as before. The lookup states the mass it used, `mass = {value, source}` with source `request` or `stored` (the single mass of the evidence at the requested coupling); if several stored masses fit, the request is not covered until it names one. The extrapolated stage-1 answer exists only at a coupling at which measured count tables exist. Stage 13 is `stored` where a stored page exists and `runnable` otherwise (§19). The table may be read from a cache (§20).

## 8. Requests and the pipeline

Source: kickoff parts A–C. Modules: `engine/request.py`, `engine/pipeline.py`. Tests: `tests/acceptance/m2/test_m2_request.py`, `test_m2_stage67.py`.

A **request** is a JSON object with a closed set of fields: `lattice` (`ladder` or `plaquette`), `jmax` (the cut-off of the link representation, $1/2$ or $1$), `Lx`, `g2` (the coupling $g^2$), `m` (the mass), `static_sites` (§7), `boundary` (default `open`), `Ly`, `quarks`, `theory` (default `kogut-susskind`), `observable` (default `ground_state_energy`), `stop_after` (a stage number). Defaults are written into the validated request, so two requests that differ only in stated defaults or key order are the same request. Its identity is
$$\texttt{request\_sha256}=\mathrm{SHA256}\big(\mathrm{canon}(\mathrm{validate}(r))\big)$$
with the canonical JSON of §1.3. An unknown field, a wrong type or a missing required field is an error, never a guess.

The theory named `kogut-susskind` is the Hamiltonian lattice gauge theory of Kogut and Susskind, "Hamiltonian formulation of Wilson's lattice gauge theories", Phys. Rev. D 11, 395 (1975), doi:10.1103/PhysRevD.11.395 (bibliographic data taken from a secondary listing; the publisher's page could not be opened from here). The request does not restate the Hamiltonian; its conventions are those of the source repository (`work/su2qc-skqd/src/skqd/`).

The **pipeline** runs stage $n$ only if (a) the coverage lookup (§7) allows every stage $0..n$, (b) stage $n$ has code (milestone 2: 0, 1, 2, 3, 5, 6, 7; stage 4 is optional and reported as skipped), (c) $n\le$ `stop_after`. It stops at the first stage that fails one of these and says which. A request that the table does not cover runs nothing and answers "not covered yet" with what is missing. The report file is the returned result; one ledger record binds the request hash to the report's hash. Every task run for a request carries the request hash in its own ledger record.

Stage 7 runs the registered small physics gates of the case (2x2: E2, CS, E3), stage 6 the local circuit test (2x2: L2) and prepares job files (§9). Which task belongs to which stage and case is data (`projects/su2qc-skqd/stage_tasks.json`). The method checked downstream of these stages is sample-based Krylov diagonalisation (Yu et al., "Quantum-Centric Algorithm for Sample-Based Krylov Diagonalization", arXiv:2501.09702); nothing of it is computed in milestone 2.

**Additions of milestone 3.**

- *Field `vendor`* (optional, no default): `ibm`, `quantinuum`, `ionq`, or other lower-case text (answered "not covered yet"). One vendor per request. Stages 8–13 run only for a request that names one; a request without it ends before stage 8 and says which field to add.
- *Numbers.* `jmax`, `g2`, `m` are stored as decimal numbers and $-0.0$ as $0.0$, so $1$ and $1.0$ give the same `request_sha256`. Errors (exit code 2): $L_x\le0$, $g^2\le0$, $j_{\max}$ not a positive multiple of $\tfrac12$. A well-formed request the table does not cover (for example $L_x=1$) is not an error (exit code 1).
- *Statuses.* `DONE`; `SKIPPED` (stage 4); `PREPARED` (§17: ready, waiting for the owner's signature; the pipeline goes on); `STOPPED` (the table does not allow the stage, or it allows it but no code or registered task exists for the case: "not built for this case", added to `missing`); `WAIT` (machine busy); `FAILED` (a check ran and disagreed, or a stage crashed). Exit code 3 only for `FAILED` or `WAIT`.
- *Partial runs.* `first_stage = n` starts at stage $n$; the report then says `partial: true` and lists the stages not run. A partial run is a tool for re-doing the vendor part; it is never reported as a full run.
- *What was used.* The report names the encoding recommended (stage 1), fetched (stage 3) and counted (stage 5) and says when they differ; the ledger record of the run carries the mass used.
- *Sizes of the two costly checks (amendment A2 of plan 003, 2026-12-14).* Two options of the run, not fields of the request (the request hash does not depend on them): `rebuild` $\in\{$`first_last`, `all`$\}$, default `first_last` — which step circuits stage 8 compiles again (§14); `sim_shots`, an even whole number $2\le N\le$ `MAX_SHOTS`, default $N=20$ — the call size of stage 10 (§16). A value outside these sets is a request error (exit code 2) raised before anything is written. The values used are in the report (`checks`), in the ledger record of the run (`parameters`), in the result of stage 8 (`selection`) and on the page (§19). Reason for small defaults: one run of all stages at the full sizes costs about 190 s of CPU, above the 2-minute rule for a single check; with the defaults 78 s (measured once, planner prototype of 2026-12-14). The full sizes are checked by their own locked tests (`test_m3_vendor`: all 28 circuits of each vendor; `test_m3_sim`: 200 shots).

## 9. Machine survey, job plan and job files (stages 0 and 6)

Source: kickoff B.0 ("survey the machine, read my resource file, plan parallel jobs within memory"), B.6, rules 5 and 6. Modules: `engine/stages/survey.py`, `engine/stages/jobs.py`. Tests: `test_m2_survey.py`, `test_m2_stage67.py`.

**Survey.** From the machine share (§3): the cores of the share, the idle ones (busy fraction $<0.25$ over a 0.5 s sample), available memory, the cap $C$, the floor $F$, and the sum $M_{\rm run}$ of the limits of conductor jobs already running. The part of the cap that is left is $C'=C-M_{\rm run}$.

**Job plan: first-fit decreasing.** A *wave* (my word) is a set of jobs that run at the same time. Jobs $j$ with memory limit $M_j$ and cores $c_j$ are sorted by $M_j$ (largest first; ties by more cores, then by name) and each is put into the first wave $W$ with
$$\sum_{i\in W}M_i+M_j\le C'\qquad\text{and}\qquad\sum_{i\in W}c_i+c_j\le n_{\rm idle},$$
else a new wave is opened. The plan therefore never exceeds the cap or the idle cores, and it does not depend on the order in which jobs were given. For one resource (memory only) this is the first-fit-decreasing rule of bin packing, for which the number of bins is at most $\tfrac{11}{9}\,\mathrm{OPT}+\tfrac{6}{9}$, and this bound is tight (G. Dósa, "The tight bound of first fit decreasing bin-packing algorithm is FFD(I) ≤ 11/9 OPT(I) + 6/9", ESCAPE 2007, LNCS 4614, p. 1, doi:10.1007/978-3-540-74450-4_1; full proof in Dósa, Li, Han, Tuza, Theor. Comput. Sci. 510 (2013) 13, doi:10.1016/j.tcs.2013.09.007). With the second constraint (cores) no such bound is claimed. Compared alternatives: exact packing (optimal, exponential cost, pointless for fewer than 20 jobs of seconds each) and next-fit (simpler, but it opens a new wave as soon as one job does not fit and never looks back, so it leaves memory unused); first-fit decreasing is deterministic, costs $O(n^2)$ comparisons and carries the proven bound above.

Admission of the plan: the stage answers `WAIT` (text starting `MACHINE BUSY`) when no core is idle, when available memory is below $F$, when available memory minus the largest wave is below $F$ (the stricter reading of §3, applied to a wave), or when a job does not fit into $C'$. A job larger than $C$ itself can never run and is an error. In milestone 2 the waves are run one job after another; running a wave in parallel needs a reservation of cores first (two jobs started together would both pick the same idlest core).

**Job files.** For a registered task that declares more than 120 s of CPU the conductor writes a Slurm batch script as text and does nothing else with it. Options used, with their meaning from the Slurm documentation of `sbatch` (https://slurm.schedmd.com/sbatch.html): `--time` (limit on the run time of the job; accepted formats include `hours:minutes:seconds`), `--mem` ("real memory required per node"; default units mebibytes, suffix `M` says so explicitly), `--cpus-per-task`, `--nodes`, `--job-name`. Values:
$$\texttt{--time}=\Big\lceil\frac{T_{\rm CPU}}{60\ \mathrm{s}}\Big\rceil\ \text{minutes, written HH:MM:00},\qquad \texttt{--mem}=\Big\lceil\frac{M}{2^{20}}\Big\rceil\texttt{M},\qquad \texttt{--cpus-per-task}=c,$$
with $T_{\rm CPU}$, $M$, $c$ the task's own limits. The CPU limit is used as the run-time limit: for a task that keeps at least one core busy the run time cannot exceed its CPU time, so this is the larger, safe value. The file holds no account, queue or mail line (these are the owner's), names the interpreter as `"$SU2QC_PYTHON"`, carries the task's SHA-256 (the `long-run` approval of §6 binds to it) and the words `PREPARED, NOT SUBMITTED`; it is written without execute permission and no scheduler command is ever called (kickoff rule 6).

## 10. Encoding recommendation (stage 1)

Source: kickoff B.1 ("recommend an encoding from measured tables"). Module: `engine/stages/encoding.py`. Tests: `test_m2_encoding.py`.

An **encoding** is a way of writing the gauge-field states into qubits. Rule: among the encodings of the requested theory, recommend the one whose best stored circuit has the fewest two-qubit gates; ties go to fewer qubits, then to the name in alphabetical order. With $n_e$ the count and $q_e$ the qubits of the best circuit of encoding $e$: $e^\*=\arg\min_e\,(n_e,\,q_e,\,\text{name}_e)$ in lexicographic order.

- **Ladder $2\times L_x$**: the rows are the entries `steps[i]` of `work/su2qc-skqd/five_encodings_skqd_v1/results/counts/<variant>_<encoding>_2x<Lx>.json`. $n$ = `cz.median`: the number of CZ gates of one whole time step after compilation with all-to-all connectivity, median over the recorded compiler seeds 7, 8, 9. $q$ = `wires`, ancillas included. The best row of an encoding is taken over its variants and steps.
- **Plaquette**: the rows are the `final` rows of the gate table of the requested $j_{\max}$ whose model is Kogut–Susskind. $n$ = `headline.cx` (CX gates of the compressed circuit), $q$ = `headline.qubits`. Rows of other theories are listed under `other_models` with their model and are never ranked (audit 001 N5).
- **A ladder size without a table.** If every measured size has the same winner, that winner is recommended with `basis: "extrapolated"` and the list of measured sizes; otherwise nothing is recommended (`basis: "none"`). This is an extrapolation, not a measurement; the owner may reject it (plan 002 §8 B).

State of the files on 2026-12-11 (clone `33fed93d`): the spin-network encoding has the fewest CZ gates at 2x2, 2x3 and 2x4 in each of the three variants; the answer is computed from the files at every call and changes with them (the tests use made-up tables with another winner).

**Additions of milestone 3.** (i) *Median check*: for every count file read, the stated median, minimum and maximum of the two-qubit gate count are recomputed from the per-seed values; `recommend()` reports `median_check = {n_checked, n_consistent, inconsistent}` and the pipeline fails stage 1 if a file is inconsistent. (ii) *Margins*: an extrapolated answer shows, for each measured size, the gap between the recommended encoding and the next one and the growth per added column of each, so the reader can judge the trend (measured today: gaps 294, 291, 284 two-qubit gates at $L_x=2,3,4$; slopes $+358,+362$ against $+355,+355$; numbers from audit report 003 N6, source `five_encodings_skqd_v1/results/counts/`).

## 11. Compression rules, families and gate counts (stages 2, 3, 5)

Source: kickoff B.2, B.3, B.5. Modules: `engine/stages/families.py`, `engine/stages/counts.py`. Tests: `test_m2_families.py`, `test_m2_counts.py`.

A **family** is a gzipped JSON file `{name, lattice, class, …, circuits: [{gates, metadata}]}`; a gate is `[name, [qubits], parameter]`. As defined by the source (`work/su2qc-skqd/2x4_compression_using_ai_v1/src/c2x4/families.py`, `gates_sha256`):
$$\texttt{content\_sha256}=\mathrm{SHA256}\big(\text{JSON text of the gate list with separators "," and ":", keys and order as stored}\big),$$
and the two-qubit count of a circuit is the number of its gates that act on two qubits. The conductor recomputes both for every circuit and compares them with the circuit's metadata; a family passes only if all agree. This needs no numerical library. Checked on 2026-12-11: all 20 family files of the clone pass (3.3 s CPU in total); the 12 file hashes equal those listed in `2x4_compression_using_ai_v1/notes/009-family-api.md`.

**Stage 2** lists the family files (with file hash, verified counts, whether tracked), the two rule documents (the compression manual and the family note) and the archives of the plaquette compression search. **Stage 3** copies the family of the request into the run folder and verifies it there. Choice among several families of one lattice and class: only those covering the full range of Krylov steps $k$ (no `kmin` in the header, not an `_operator` file); the fewest two-qubit gates of the largest circuit; then the name. Whether a family exists at the request's coupling is decided by the coverage lookup (§7), the single place where couplings are read. Converting a family into a Qiskit circuit is not needed before stage 8 (milestone 3).

**Stage 5** is one generated table with a row per stored count, each with its file, hash and pointer: `family` (recounted from the gate lists; minimum and maximum over the circuits), `encoding-step` (§10), `plaquette-headline` and `plaquette-general`. The best known of a case is the row with the smallest maximal count; ties by qubits, kind, name; plaquette rows of other theories are kept apart. Rows of different kinds count different things — a family row counts the gates of a compressed circuit before compilation, an encoding-step row the CZ gates after compilation, and the variants differ in the number of wires they use — so a request's count is reported against the best of its own kind (families of the same class) and, separately, against the best of any kind, with a note.

## 12. Ladders of any length: the term map rule (stages 3 and 5 for $L_x\ge7$)

Source: kickoff C ("build longer ladders by placing the pieces that already exist at 2x4"); stored results `work/su2qc-skqd/ladder_2x5_2x6_v1/results/m2/term_identity_2x{5,6}.json`; research report 002 §5 and 003. Module: `engine/ladder.py`. Tests: `test_m2_ladder.py`.

**Geometry and names** (`work/su2qc-skqd/src/skqd/lattice.py`). A ladder $2\times L_x$ has columns $c=0..L_x-1$ and rows $r=0,1$; site $s=2c+r$; $2L_x$ sites, $3L_x-2$ links, $L_x-1$ plaquettes, $8L_x-4$ qubits (12, 20, 28, 36, 44 in the stored files for $L_x=2..6$). Links are numbered in the order of their start site: column $c<L_x-1$ holds `hop(3c)` (bottom link to the next column), `hop(3c+1)` (rung), `hop(3c+2)` (top link); the last column holds one rung, `hop(3L_x-3)`. Plaquette `plaq(p)` lies between columns $p$ and $p+1$. Each term $t$ has a *support* (the qubits it acts on) and a *local matrix* $h_t$ on the *local code words* (the bit patterns that code words of the whole ladder show on the support).

**Rule `term-map-v1`** (planner, derived from the stored maps and confirmed by the check of §13). For $L_x\ge3$ every term of the long ladder has the same support size, local code words and local matrix as one term of the 2x4 ladder (in one case of the 2x3 ladder), with sign $+1$:

| Target term | Source term |
|---|---|
| bottom link of column $c$ | $c=0$: 2x4 `hop0`; $1\le c\le L_x-3$: 2x4 `hop3`; $c=L_x-2$: 2x4 `hop6` |
| top link of column $c$ | $c=0$: 2x4 `hop2`; $1\le c\le L_x-3$: 2x4 `hop5`; $c=L_x-2$: 2x4 `hop8` |
| rung of column $c$ | $c=0$: 2x4 `hop1`; $0<c<L_x-1$: 2x4 `hop4` for odd $c$, 2x4 `hop7` for even $c$; $c=L_x-1$: 2x4 `hop9` for even $L_x$, **2x3** `hop6` for odd $L_x$ |
| plaquette $p$ | $p=0$: 2x4 `plaq0`; $0<p<L_x-2$: 2x4 `plaq1`; $p=L_x-2$: 2x4 `plaq2` |

In words: a term is determined by its place relative to the two ends (first column, interior, last column) and, for a rung, by the parity of its column. The two interior rungs of the 2x4 ladder, `hop4` (column 1) and `hop7` (column 2), have the same support and local code words and matrices of opposite sign (the stored results call this relation `negative`); a rung in an even column of the 2x4 ladder that is also its last column does not exist, which is why odd $L_x$ needs the last rung of the 2x3 ladder. Where several source terms match, the choice follows the source script (`ladder_2x5_2x6_v1/scripts/m2_term_identity.py`): identical in 2x4, identical in 2x3, negative in 2x4, negative in 2x3. The rule does not hold at $L_x=2$ (three of its terms match nothing); at $L_x=4$ it is the identity.

What supports the rule: it reproduces the stored maps of 2x5 and 2x6 (made by listing all code words) term by term, and the `term_sources` written in the 2x5 and 2x6 family headers; the local check of §13 confirms it at every $L_x$ from 3 to 8 (planner prototype, research report 003: every term, difference exactly 0). For $L_x\ge9$ it is a rule without a check ("rule only"). It is **not verified by a full check** of the resulting circuits at any $L_x\ge7$, and every output says so.

**Counts.** With $n(t')$ the two-qubit gates of the class A circuit of source term $t'$, read from `2x4_compression_using_ai_v1/data/report004_tables.json` (`per_term_2x4[*].A_it6`, `per_term_2x3[*].A`),
$$N(L_x)=\sum_{t}n\big(\mathrm{source}(t)\big),\qquad N(L_x+1)-N(L_x)=n(\texttt{hop3})+n(\texttt{hop4})+n(\texttt{hop5})+n(\texttt{plaq1})\quad(L_x\ge3),$$
because one more column adds one interior bottom link, one interior rung, one interior top link and one interior plaquette, and `hop4` and `hop7` cost the same. From the stored files on 2026-12-11: $N=896,\ 1530,\ 2164,\ 2798$ at $L_x=3,4,5,6$ and $+634$ per column. What $N$ counts: the two-qubit gates of the term circuits, the diagonal part of the Hamiltonian excluded, before the clean-up pass of the source study. The stored families have fewer (871, 1492, 2113, 2734): the clean-up removes more gates than the diagonal part adds (38 at 2x5). $N$ is therefore neither a bound nor the final count; the observed differences are reported for the sizes that have a family and are not extrapolated.

## 13. The local term check (projected sweep)

Source: plan 001 row 2.8; the full-enumeration check of the source study (`m2_term_identity.py`). Modules: `engine/localcheck.py` and the project script `projects/su2qc-skqd/scripts/local_term_check.py` (task `skqd.check.local_terms`, environment `coding`). Tests: `test_m2_localcheck.py`. Prototype and numbers: research report 003.

**What is checked.** For every term $t$ of the target ladder with source term $t'$ and sign $\sigma$ from a term map: (i) the supports have the same number of qubits; (ii) the sets of local code words are equal; (iii)
$$\max_{a,b}\big|(h_t)_{ab}-\sigma\,(h_{t'})_{ab}\big|\le10^{-12}.$$
The local matrices are built by the existing source code (`l56.sector.local_term`). Tolerance: the source study's own (`TOL` $=10^{-12}$); the elements are of order 0.25 to 0.71 in double precision, the measured differences are exactly 0, and a wrong source differs by $2\max|h|\approx1.41$ or in the support.

**How the local code words are found without listing all code words.** The source code builds the code words site by site: at site $s$ the allowed local configurations depend only on the flux bits of the links that end at $s$. Hence the possible continuations of a partial code word after site $s$ depend only on the flux bits of the links still *open* (started at or before $s$, ending after $s$). The sweep keeps, after each site, only the bits of the term's support and of the open links, and removes duplicates:
$$S_s=\mathrm{unique}\Big\{\,\big(w\,\Vert\,v\big)\big|_{\mathrm{supp}(t)\,\cup\,\mathrm{open}(s)}\ :\ w\in S_{s-1},\ v\ \text{allowed at site } s \text{ given } w\Big\},\qquad \text{local code words}=S_{2L_x-1}\big|_{\mathrm{supp}(t)} .$$
Two partial words that agree on the kept bits have the same continuations and the same contribution to the projection, so nothing is lost: the result is exactly the projection of the full set (induction over the sites). This is the transfer-matrix idea for a quasi-one-dimensional system — only the state of the boundary between the built and the unbuilt part is carried along — applied to a set instead of a sum. The number of kept words is bounded by $2^{|\mathrm{supp}|+|\mathrm{open}|}$, independent of $L_x$ (measured peak: 7 324 at 2x5, 14 648 at 2x6), where the full list grows about 20-fold per column (17.3 million at 2x6).

**Verification of the method itself** (planner prototype, 2026-12-11, clone `33fed93d`, $g^2=4$): at 2x5 the sweep's local code words equal the projection of the full code-word list for all 17 terms; supports, numbers of local code words and source supports equal the stored results at 2x5 and 2x6; CPU time 4.9, 5.9, 7.1, 8.8 s and peak memory 475 MiB at most for $L_x=5,6,7,8$ (the stored full check at 2x6: 92 s, 2.2 GiB).

**Limits.** The source geometry code holds a code word in one 64-bit integer (62 qubits at most), so the check exists for $3\le L_x\le8$; beyond that the answer is `NOT_AVAILABLE`. The check shows that the pieces placed by the rule are the right pieces; it does not run the assembled circuit. A full check of a ladder with $L_x\ge7$ stays a long run for the owner (plan 001 §8).

**Additions of milestone 3 to §13 (audit 003 N10).** The check compares local tables only; the source study's full check also assembled every term over all code words and checked closure. The local check is sufficient under two premises, both true for what the conductor constructs: (1) *locality by construction* — `local_term` uses only the bits of the support; a hopping term touches only its link and the two vertices at its ends; (2) *the parity identity of the fermion ordering* — "$n_z$ is odd iff the number of $j=\tfrac12$ fluxes at $z$ is odd", which holds for $j_{\max}=\tfrac12$ at non-static sites and fails at static sites, which are never constructed. The statement "a wrong source differs by $2\max|h|\approx1.41$" holds for hopping terms; for plaquette terms the difference is $0.5$, still far above $10^{-12}$.

## 14. Vendor circuits (stage 8): stored files, rebuild, compiler seed and threads

Source: plan 003 §3.1; scripts of the clone `scripts/h0_2x2_circuits.py`, `h0_ddtest_circuits.py`, `h0_compare_prep.py` (IBM route) and `scripts/quantinuum_build_circuits.py` (Quantinuum route). Modules: `engine/stages/vendor.py`, project script `projects/su2qc-skqd/scripts/vendor_rebuild.py`. Tests: `tests/acceptance/m3/test_m3_vendor.py`. Numbers: research report 004 §3.

**Request field.** Stages 8–13 belong to one vendor, named by the request field `vendor` (§8). The reference of "correct" is the stored circuit set of the clone: `data/hardware/H0_2x2_prep/` (IBM) and `data/quantinuum/circuits_2x2/` (Quantinuum).

**Check 1, stored files.** For every circuit $c$ of the set, with $h(\cdot)$ the SHA-256 of a file:
$$h(\text{file}_c)=h_c^{\rm manifest}=h_c^{\rm index},$$
and for the Quantinuum QASM text (one statement per line) the numbers of lines starting with `RZZ`, `U1q(`, `rz(`, `measure` equal `n_zz`, `n_phasedx`, `n_rz`, `n_meas` of the manifest.

**Check 2, rebuild.** The circuits are compiled again in a scratch copy with the stored settings and compared with the manifests: whole numbers, gate-count tables, qubit lists and maps exactly; the two durations `T_s` and `scheduled_duration_s` by the Equal rule of §1. Settings: IBM — family seed 2, schedule `seed_transpiler` 7, as stored in each manifest; Quantinuum — `basis_gates = [rz, rx, ry, rzz]`, `coupling_map = None`, `optimization_level = 3`, `seed_transpiler = 7`, as stored in the index. The Quantinuum compiler step that follows (pytket) is not re-run; the result says so under `not_checked`.

**Seed and threads.** The compiler seed, the optimisation level and the thread count (`RAYON_NUM_THREADS`) are parameters of the task and are written to the ledger (§2). Qiskit states that for a fixed seed the output of the preset pipelines must not depend on the number of threads: the same number of layout and routing trials is run whatever the thread count (Qiskit transpiler reference, section "Reproducibility of the preset pipelines", https://quantum.cloud.ibm.com/docs/en/api/qiskit/transpiler ; thread variables: https://quantum.cloud.ibm.com/docs/en/guides/configure-qiskit-local). Measured here (2026-12-14, Qiskit 2.5.2): all 28 circuits equal to the stored manifests at 1, 2 and 3 threads on the Quantinuum route and at 1 and 2 threads on the IBM route; the Quantinuum route also equal at seeds 8 and 123 (all-to-all connectivity leaves nothing for the seeded routing to choose); different at `optimization_level` 1 and 2. The negative control of the acceptance tests is therefore the optimisation level. The thread count stays recorded because the guarantee is the library's, not ours (plan 001 row 3.1 names a thread effect, "the L3 effect", seen in the source project; it was not reproduced at this size).

**Which circuits a pipeline run compiles again (amendment A2).** With the step circuits of the stored set in the order of its index file, $c_1,\dots,c_n$: the rule `all` takes every one, the rule `first_last` (the default of a pipeline run, §8) takes $[c_1,c_n]$, or $[c_1]$ when $n=1$ (`vendor.select_ids`). The list is not sorted and no name is typed. Check 1 always covers every circuit; `rebuild_check` called without a list still compiles every step circuit again. The stage result states `selection = {rule, n_selected, n_available}`, so a reader never takes "2 of 2 equal" for "all equal". With the clone at `33fed93d` the default picks `B0_ref06_k1` and `B1_ref14_k4` (IBM), `B0_ref06_k1` and `B1_ref07_k4` (Quantinuum).

**What these circuits are.** The stored vendor sets hold the *structured* circuits of the device run of 2026-10-02 (manifest field `circuit_family`), not the compressed family fetched at stage 3. The stage result quotes that field and sets `is_family_of_stage_3: false`.

## 15. The frozen noise file (stage 9)

Source: kickoff B.9; the device files of the noise study `2x4_compression_using_ai_v1/noise/data/device_specs_{ibm,quantinuum,ionq}.json` (public numbers read from the vendors' pages on the stated dates, each with its web address). Module: `engine/stages/noise.py`. Tests: `test_m3_noise.py`.

The stage copies; it never fetches. File name `noise_<vendor>_<YYYYMMDD>.json`, where the date is the `access_date` of the source file (the day the numbers were read), never the day of the run. Content: the hash of the source file (`frozen_from`), the model inputs (`p1`, `p2`, readout and coherence numbers, as named in the source), the device table in which every entry is `{value, source}`, the table of sources (`url`, `accessed`), the list `unsourced` of entries whose source is null, and for IBM the calibration record that stage 10 reads (`simulation_records`, path and hash). The text is canonical JSON (§1.3), so
$$\mathrm{freeze}(\text{clone},v)\ \text{twice}\ \Rightarrow\ \text{the same bytes}.$$
Refused (`NoiseError`, nothing written): no `sources`, no `access_date`, no `model_inputs`, a source without a web address starting `https://` or without `accessed`, an entry naming a source that is not listed.

**Sources that were not read directly (amendment A1 of plan 003, owner decision of 2026-12-14).** The first version of this section took `accessed` to be a date and nothing else. Two real sources say more: IBM `gambetta2025` has `"2026-10-21 (via search-engine snippet; the post itself was not fetched)"` and IonQ `aq64_news` has `"2026-10-21 (search result; not fetched)"` (clone at `33fed93d`). The rule is therefore:
$$\texttt{accessed}=\texttt{YYYY-MM-DD}\ \big[\ \text{white space}\ +\ \text{remark}\ \big],\qquad \text{remark}(s)=\mathrm{strip}\big(\texttt{accessed}_s[10{:}]\big),$$
$$\texttt{not\_fetched}=\mathrm{sorted}\,\{\,k\ :\ \text{remark}(\texttt{sources}[k])\neq\text{empty}\,\}.$$
"Remark" is this project's own word for the text after the date. The table of sources is copied word for word, remark included; `not_fetched` is a new field of the frozen file (an empty list when no source has a remark; today `["gambetta2025"]` for IBM, `["aq64_news"]` for IonQ, `[]` for Quantinuum). It is worked out from `accessed` alone — not from source names, not from particular words. Also refused now: an `accessed` that is not a text or does not start with a date (no date, date not at the very start, another order of day–month–year, empty, or the ten characters run into a further digit). `access_date` of the file stays a plain date.
What this does and does not say: a listed source was, by the source project's own note, not opened; the numbers that cite it were taken from a search result. The stage does not judge those numbers and does not fetch the page (it never uses the network); it makes the fact visible in the file and, through §19, on the page. Any remark puts a source on the list, so the list can be too long but not too short.

## 16. Noisy simulation (stage 10): seed, call size, and what is repeatable

Source: `scripts/gate_H0_model.py` of the clone (`chunk_seed`: the seed of chunk $i$ is `seed_base` $+\,i\times$ shots per chunk; stored samples `data/hardware/H0_model/aer_echo_chunk{i}_seed{11+2000i}_2000shots.json`). Modules: `engine/stages/simulate.py`, project script `projects/su2qc-skqd/scripts/aer_split.py`. Tests: `test_m3_sim.py`. Simulator: Qiskit Aer 0.17.2, CPU, one thread; noise from the stored calibration record `data/hardware/H0_ibm_fez/calibration_20260922T1400Z.json`.

Let $c(s,N)$ be the table of counts (bit string → number of shots) of one simulator call with seed $s$ and $N$ shots. **Observed** on this machine (the planner's search of 2026-12-14 found no statement of it in Aer's documentation; it is therefore tested in every run, never assumed): shot $j$ of a call uses the seed $s+j$, so
$$c(s,N)=c(s,N_1)+c(s+N_1,\,N-N_1),\qquad \sum_k\big|c_k(s+1,N)-c_k(s,N)\big|\le2 .$$
Consequences: (i) a result depends on the pair (seed, call size) and both are written to the ledger; (ii) cutting a sample into calls is harmless only with the seed rule of the source script; (iii) seeds that differ by less than $N$ give overlapping samples, so independent samples need seeds at least $N$ apart. The stage runs three calls, $(s,N)$, $(s,N/2)$, $(s+N/2,N/2)$, and the conductor checks the first identity on whole numbers (`split_identity`; distance $=\sum_k|c_k^{\rm whole}-\sum_{\rm parts}c_k|$ must be 0).

**Repeatability.** Same machine, same seed, same call size: every count equal (measured). Across machines the counts are *not* bit-identical: against the stored laptop sample, 8 of 200, 15 of 400 and 2 of 60 shots differ on the desktop (fraction $e\approx0.04$). The cross-machine check is therefore statistical: with $n_{\rm shared}=\sum_k\min(c_k,c_k^{\rm stored})$, require $n_{\rm shared}\ge0.8N$ at $N=200$ — 11 standard deviations ($\sqrt{Ne(1-e)}=2.8$) below the expectation 192 for the same simulation, and 4 standard deviations (about 7) above the largest value measured against independent samples (115, 117, 132). The settings (`record_fingerprint`, `backend_from_record`, `seed_transpiler`, circuit, schedule) are compared exactly.

**Call size of a pipeline run (amendment A2).** The pipeline's stage 10 uses the run option `sim_shots` (§8), default $N=20$. The stage decides one thing, the identity above. Let $p_k$ be the probability of bit string $k$; from the 8000 stored shots (2480 different strings, largest $p_k=0.024$)
$$P(\text{two shots give the same string})=\sum_kp_k^2=0.0021 .$$
If one shot of a call were not the shot the identity expects, the distance would stay 0 only when the two shots gave the same string, so a single wrong shot is seen with probability $0.998$ whatever $N$ is; more shots add nothing to this. What a small call cannot see is a seed rule that breaks only beyond some number of shots: the identity is therefore also locked at $N=60$ and $N=200$ by `test_m3_sim`. The cross-machine bound above needs many shots and is a test at $N=200$, not a part of the stage. (Probe: `scratch/planner/m3a2/chance_match.py`.)

Cost measured (corrected 2026-12-14; the earlier text "5.5 s + 0.065 s per shot, 815 MiB" left out the set-up of each call): about $23\,\mathrm{s}+0.05\,\mathrm{s}\times2N$ of CPU for call size $N$ — each of the three calls builds the simulator from the calibration record (2.8 s) and prepares the noisy circuit (4.8 s) before its first shot, and $2N$ shots are drawn. Peak memory of the child 824 MiB at $N=20$, 880 to 920 MiB at $N=200$. On the shared machine the same task was measured up to a quarter slower from run to run. Not used as a repeatable task: `scripts/laptop_L4_aer_noise.py` (its shot number adapts to the timing).

## 17. Hardware dry run and the status PREPARED (stage 11)

Source: kickoff rules 6 and 7; §6 (signatures and guards); OpenSSH `ssh-keygen(1)`, options `-Y sign`, `-Y verify`. Module: `engine/stages/hardware.py`, project script `projects/su2qc-skqd/scripts/hardware_dryrun.py` (standard library). Tests: `test_m3_dryrun.py`.

The stage writes a package into the run folder — the circuit list with the stored hashes, the shot plan and the cost estimate copied from `data/hardware/H0_2x2_prep/shot_plan.json`, the text of the command the owner would run, the words `PREPARED, NOT SUBMITTED` — and registers the job as a paid task (`cost.kind = "qpu-seconds"`, `max_spend` = the stored cap `cap_s`). The guard of §6 decides:

| Owner signature for exactly this task | Ledger | Stage status | What ran |
|---|---|---|---|
| none or not valid | `REFUSED`, `refused_by: guard` | `PREPARED` | nothing |
| valid | the dry-run record | `DONE` | the standard-library dry-run script: checks the package, writes `submitted: false` |

`PREPARED` means "ready, waiting for the owner"; it is not a failure and does not end the pipeline. The report lists the stage under `prepared_not_run`, and later stages work on stored counts and say so. No code path of the conductor imports a vendor client or a network module, and the vendor submission scripts of the clone are never a task command. Account files (`account_check*`) are never read.

## 18. Analysis re-run (stage 12)

Source: plan 001 row 3.5; gates `scripts/gate_CV.py` and `scripts/gate_H0.py` of the clone. Module: `engine/stages/analysis.py`. Tests: `test_m3_analysis.py`.

The counts are stored files (`data/hardware/H0_2x2_ibm_kingston/counts/`, 30 files of the device run of 2026-10-02, and the dry-run counts of `data/hardware/H0_dryrun/`). The registered tasks `skqd.gate.CV_2x2_info` and `skqd.gate.H0_dryrun` are replayed in a scratch copy with their recorded seeds (§5); the outputs must be Equal and Exact (§1) to `validation/CV_2x2_info.json` and `validation/H0_dryrun.json`. The method inside those gates is the source project's (sample-based Krylov diagonalisation, §8); the conductor adds nothing to it and re-derives nothing. The result names where the counts came from (`counts_source.kind = "stored"`) and lists the headline numbers as (file, JSON Pointer) pairs — never as values.

## 19. The generated page (stage 13): every number is found in a named result file

Source: kickoff B.13. Module: `engine/stages/page.py`. Tests: `test_m3_page.py` (with an independent checker in `_m3util.py`).

One HTML file per run, self-contained (inline script and style; nothing loaded from anywhere), with sections that open and close and tables that sort and filter. Rule:

1. A number is written only as `<span class="n" data-src="F" data-ptr="P" [data-fmt="f"]>T</span>`: $F$ a JSON or JSON-lines file inside the project (path relative to the project folder), $P$ a JSON Pointer (RFC 6901), and
$$T=\begin{cases}\texttt{str}(v) & v \text{ a whole number, no format}\\ \texttt{repr}(v) & v \text{ a decimal number, no format}\\ \texttt{format}(v,f) & \text{a format } f \text{ is stated}\end{cases}\qquad v=F[P].$$
   `repr` gives the shortest text that reads back to the same double. An allowed format is a point, 1 to 19 digits, and one of `e`, `f`, `g` (for example `.3e`).
2. A text copied from a result file is written as `<span class="t" data-src data-ptr>` and equals it.
3. Outside these elements the page holds no decimal number and no free-standing whole number, except inside names: code, links, headings, table headers, summaries and `<time>`.
4. The explanations are prose without numbers of their own.
5. (Amendment A1, 2026-12-14.) When the run froze a noise file (stage 9), the section of stage 9 names every source of its `not_fetched` list (§15) by rule 2: the key as a copied text with pointer `/not_fetched/<i>`, and beside it the `accessed` text of that source with pointer `/sources/<key>/accessed`, both read from the noise file of the run; a sentence in words says these sources were not read directly. No other source is shown under a `/not_fetched/` pointer. The page can be written from the report of any run, also one that ends before stage 13.

6. (Amendment A2, 2026-12-14.) The head of the page shows the two options of the run (§8) by the same rules: the rule name as a copied text with pointer `/checks/rebuild` and the call size as a number with pointer `/checks/sim_shots`, both read from the report; the sections of stages 8 and 10 show `selection/n_selected`, `selection/n_available` and `sample/shots`. A sentence in words says that the default compiles two circuits again and how to ask for all. The sentence introducing stage 10 says what the stage does (identity and settings), not more.

`page.verify` re-reads every $F[P]$ and compares texts; a page that fails is not reported as done. The format `.0f` is refused because it would hide every digit after the point. The rule makes a hand-typed or stale number impossible to show without the verifier noticing; it does not make the *source file* right — that is the job of stages 6–12.

## 20. The coverage cache

Source: benchmark report 002 §5; plan 003 §3.6. Module: `engine/coverage.py` (`cache_key`, `cached`). Tests: `test_m3_cache.py`.

$$\text{key}=\mathrm{SHA256}\Big(\text{rule files}\ \Vert\ \text{generator sources}\ \Vert\ \text{clone commits}\ \Vert\ \big\{(\text{path},\mathrm{SHA256}(\text{file}))\big\}_{\text{every file the rules read}}\Big).$$
The file `coverage-<key>.json` holds `{key, table_sha256, table}`; it is written under a temporary name and renamed, so concurrent callers never read a half-written file. A hit needs the key and the table hash to match; otherwise the table is built again. The build runs in a child process (peak 790 MiB, 2.4 s of CPU, measured) and the caller reads the result (0.3 MB), so the caller's own peak stays far below the build's. `coverage.generate` never reads the cache: it stays the definition, the cache is only a copy with a proof of freshness.
