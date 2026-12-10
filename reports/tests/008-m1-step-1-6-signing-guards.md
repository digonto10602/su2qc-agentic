# Test report 008: milestone 1, step 1.6 (owner signatures and guards)

- Date: 2026-12-10
- Git commit: 39b87fe (HEAD; builder changes uncommitted: `engine/signing.py`, `engine/guards.py`, `tests/unit/test_signing.py` (7), `tests/unit/test_guards.py` (19))
- Prompt in force: `prompts/001-v1-build-plan.md` (section 4 `engine/guards.py`, `engine/signing.py`; section 5 row 1.6), `docs/METHODS.md` section 6
- Mode: step. Cores 7-9, `nice -n 10`, `ulimit -t` 100-115; MemAvailable 14.4-16.8 GiB before runs. Kernel "Killed process" count 97 before and 99 at the end: two kills at 15:57:26 (pids 1399796/1399797, python3, about 104 MB, `oom_score_adj` 200) while I was writing reports; a memory-cap test of another session or builder, not mine (I ran no memory-kill test), so 0 kills are mine.
- Related: `reports/tests/007-m1-step-1-4b-ledger-fixes.md` (parallel step, own verdict), `reports/tests/006-m1-step-1-5-registry.md`
- Raw numbers: `results/tests/008-guards-signing-probes.json` (234 records, 232 as expected, 2 explained below). Scripts: `scratch/tester/guardprobe1.py`, `gmut.sh`, `mutate.py`. Throw-away keys: `scratch/tester/gp/keys/{owner,stranger}` (made with `ssh-keygen -q -t ed25519 -N "" -f <that file>`).
- Disclosure: at the start I ran `ssh-keygen -?` once without `-f` to see the usage text; it only printed the usage and exited. `~/.ssh` (directory and six files, mtime and ctime) is identical before and after all my runs (checked with `stat`).

## Verdict: PASS (two recommendations, no failure)

## Commands
1. `nice -n 10 taskset -c 7-9 /usr/bin/python3 -I -B -m unittest discover -s tests/acceptance/m1 -p test_m1_guards.py -v`
2. `scratch/builder/run_filtered.py tests/unit 'test_*.py'`, `-s tests/guard`, `~/.claude/bin/acceptance-check`
3. `scratch/tester/guardprobe1.py` under `ulimit -t 110` (about 2.3 s wall, 0.3 s CPU), mutants with `gmut.sh`

## Done-checks

| check | expected | got | tolerance | verdict |
|---|---|---|---|---|
| `test_m1_guards.*` | 23 OK | 23 OK, 0.2 s wall, 0.14 s user CPU | - | PASS |
| whole unit folder | OK | 168 OK, 19.4 s wall, 5.9 s user + 1.2 s sys CPU | - | PASS |
| `tests/guard` | OK | 11 OK | - | PASS |
| `acceptance-check` | PASS | `PASS: tests/acceptance matches acceptance-v1` | - | PASS |

## ssh-keygen usage (independent)

- Code: the only place `ssh-keygen` is started is `engine/signing.py` line 46, `subprocess.run(argv, stdin=<the approval file>, capture_output=True, timeout=30, env=...)` with `argv = [ssh_keygen, "-Y", "verify", "-f", <allowed_signers>, "-I", identity, "-n", namespace, "-s", <sig>]`. `guards.py` only calls `signing.verify`. No code under `engine/` signs, generates keys or reads a key folder; `expanduser` appears only for path text of the protected-path check.
- Dynamic: I wrapped `subprocess.run` and recorded every call the engine made during all probes (HOME pointed at an empty fake home): **41 calls, every one `-Y verify`, every one with `-f <signers file>`, `-n su2qc-agentic`, stdin set to the file, timeout 30 s** (0 without `-f`, 0 other modes). `~/.ssh` unchanged (above).
- Tests of the builder start `ssh-keygen` only with `-f <temp file>` and `stdin=DEVNULL`, `timeout=30` (`tests/unit/test_signing.py` lines 17-24, `test_guards.py` lines 20-27).

## Signature verification (`signing.verify`)

| case | expected | got |
|---|---|---|
| owner signature, list `owner <key>`; list with `namespaces="su2qc-agentic"` | True | True (2) |
| list restricted to `namespaces="git"`; key listed under another identity; list holds only the stranger's key under `owner`; stranger's signature; owner signed with `-n git`; owner signed with `-n file`; caller asks identity `mallory`; caller asks namespace `git` | False | False (8 of 8) |
| signature of `doc.json` used for another file `doc2.json`; file changed by one trailing space; file restored | False, False, True | as expected |
| missing signature; missing file; missing, empty and garbage signer list; garbage signature; empty signature; one block of the signature altered; a directory as file | False | False (8 of 8) |
| fake tools: nonexistent path, `/bin/false`, `/bin/true` (rc 0, no text), empty text, a directory, python (rc 2) | False | False (6 of 6) |
| fake tool prints `Good` but exits 1; exits 0 but prints `Bad`; exits 0 with `Good` only on stderr | False | False (3 of 3) |
| fake tool that sleeps 300 s, timeout patched to 2 s | False within the timeout | False after under 5 s |
| bad arguments: NUL in a path, `None` file, `None` signers, integers | False, no exception | False (4 of 4) |

Missing or failing `ssh-keygen` therefore always gives False and never an exception. The real `ssh-keygen -Y sign` did not hang in my runs (every call under a 20 s timeout, `stdin=/dev/null`).

## Approvals (kind, subject, digest, signer)

| case | expected | got |
|---|---|---|
| paid task with a signed `paid-task` approval of its `registry.task_sha256`; same with the task dict's keys reversed | passes | passes (2) |
| the same task with `max_spend` changed, name changed, command changed, a note added | refused (approval void) | `PaidTaskError` (4 of 4) |
| `approvals_dir` None or missing; `allowed_signers` None, empty, or only the stranger | refused | refused (5 of 5) |
| stranger's signature; signed in namespace `git`; `.sig` missing; approval edited after signing | refused | refused (4 of 4) |
| approval of the wrong kind: `long-run`, `threshold-change`, `Paid-Task` (case); wrong subject; digest `0...0`; digest in upper case | refused | refused (6 of 6) |
| junk, list and 2 MiB files beside a good approval; an approval with an extra key; a directory named `dir.json` | passes, passes, refused | as expected |
| long task (600 s) without approval; with `long-run` approval; 601 s with the 600 s approval; with a `paid-task` approval | refused, passes, refused, refused | as expected (`LongRunError` x3) |
| paid and long (600 s): only paid approval; only long approval; both | `LongRunError`, `PaidTaskError`, passes | as expected |

## Tasks (paid and long)

`cost.kind` must be exactly `"none"`: `paid`, `Paid`, `quantum`, `NONE`, `None`, ` none`, `none ` (trailing space), `none` + newline, a Cyrillic look-alike `non` + U+0435, empty, `free`, `gpu-hours`, `hardware` all give `PaidTaskError` (13 of 13). Kind not text (`None`, `0`, `True`, list, dict) gives `GuardError` (5 of 5). `max_spend` 0 and 0.0 with kind `none` pass; 1, 0.01, `True`, `False`, -1, `"0"` give `PaidTaskError` (a `none` task with a spend cap is contradictory); NaN gives `GuardError` (the task cannot be hashed, still refused). `cpu_seconds` exactly 120 passes, 120.0001, 121 and $10^9$ give `LongRunError`; `True`, `False`, NaN, infinity, -1, 0, `"30"`, `None`, a list give `GuardError` (9 of 9). No cost, no name, cost a list, task a list, task `None`, an unhashable `set` in the task: `GuardError` (5 of 5).

## Thresholds

| case | expected | got |
|---|---|---|
| `thresholds_manifest`: keys relative, sorted; digest equals `hashlib.sha256` of the bytes | equal | equal |
| unchanged; changed without approval; signed approval of this content; changed again with the old approval; approval naming another file; approval of kind `paid-task`; stranger's approval; subject written `./thr/a.json`; good approval again; `allowed_signers=None`; file restored to the locked content | pass, refuse, pass, refuse, refuse, refuse, refuse, refuse, pass, refuse, pass | as expected (11 of 11) |
| locked file removed; locked file replaced by a symlink to another file | refused | refused (2) |
| lock file: malformed JSON, no `files`, `files` a list, digest not text, empty file, entry `./thr/a.json`, `../x`, absolute path, `.`, a directory, missing lock file, top-level list | `ThresholdChangeError` | `ThresholdChangeError` (12 of 12) |
| lock file `{"files": {}}` | passes (nothing locked) | passes (note R2) |
| `thresholds_manifest` of `/etc/passwd`, `../x`, a directory, a missing file | `ThresholdChangeError` | as expected (4 of 4) |

## Protected paths (throw-away project tree `scratch/tester/gp/w/q`; sibling `q-evil` and `q2`)

| group | expected | got |
|---|---|---|
| allowed: `src/x.py`, `results/new.json`, a deep new file, `tests/acceptance-x/foo`, `tests/test_x.py`, `owner2/x`, `configs/x`, `prompts/000-kickoff.md.bak`, `prompts/001-plan.md`, `ledger2/x`, `.github/x`, `.claude-x/y`, `work/su2qc-skqd-extra/x`, `work/other/x`, a path with a space; an alias of the project folder as root | allowed (16) | allowed (16 of 16) |
| refused: every entry of `PROTECTED` (`tests/acceptance` itself and below, with `..` and `.` segments, `owner`, `config`, `.claude`, `.git`, `ledger`, the kickoff file, `work/su2qc-skqd`, `work/su2qc-encoding`, `work/memory-notes`) | refused | refused |
| symlinks: a link to `owner`, a link to `tests/acceptance`, a link to a folder outside, a relative link to `owner/approvals`, a dangling link whose target is a new file in `tests/acceptance`, a link to the kickoff file | refused | refused (all) |
| outside: `../outside/x`, `..`, `.`, empty, blanks, the project root with and without a slash, `/etc/passwd`, `/tmp/x`, `~`, `~/x`, `~root/x`, `../q-evil/x`, `src/../../q-evil/x` | refused | refused (all) |
| text-prefix traps: `q-evil/x`, `q-evil/owner/x` and a sibling `q2/src/x` with root `q`; root `q-evil` with a path in `q` | refused | refused (4 of 4) |
| odd types: `bytes` path to a protected place, `None`, integer, a NUL, root `None`, root with NUL; a project root given as a symlink or with a trailing slash; the changeset check names the offender | refused / correct | as expected |
| a symlink loop (`loopa` to `loopb` to `loopa`) | informational | allowed (a write through it fails anyway) |

One probe row differed from my expectation: a write to `qlink/src/x`, where `qlink` is a link to the project, is allowed (it is an ordinary path inside the project) and I had labelled it "refused"; `qlink/tests/acceptance/x` is refused. A second row, "at least 50 engine ssh-keygen calls", failed only because the engine made 41 (my threshold was a guess).

## Mutations (my own, copy under `scratch/tester/mut/g_*`; acceptance guards + unit signing/guards)

| mutant | acceptance | unit |
|---|---|---|
| path prefix without separator (`startswith(base)`) | killed | killed |
| `realpath` replaced by `abspath` | killed | killed |
| `expanduser` removed | killed | **survives** |
| approval `kind` ignored; `subject` ignored; `sha256` ignored | killed (all) | killed (all) |
| long limit multiplied by 10 | killed | killed |
| any `cost.kind == "none"` free regardless of `max_spend` | **survives** | killed |
| paid check bypassed; threshold signature check bypassed; threshold digest bound to the locked (old) digest | killed (all) | killed (all) |
| signature check without `returncode == 0` | **survives** | **survives** (equivalent: the tool prints `Good` only on success; my fake-tool probe is the only check) |
| signature check without the `Good ` text | **survives** | killed |
| namespace fixed to `git` | killed | killed |
| empty signer-list check removed | **survives** | **survives** (defence in depth; the tool itself rejects an empty list) |
| `subprocess.SubprocessError` not caught (time-out would raise) | **survives** | killed |
| protected entry `tests/acceptance` removed; "project folder itself" check removed | killed | killed |

15 of 18 mutants are killed by the acceptance tests, 16 of 18 by the unit tests, 17 of 18 by both together; only the two defence-in-depth mutants survive everything (equivalent in effect).

## Judgement and recommendations

- **R1.** The acceptance tests do not check a task with a spend cap on kind `none`, nor the time-out path; both are covered by the builder's unit tests. No action.
- **R2.** `check_thresholds` accepts `{"files": {}}` and does not itself require the lock file to exist in `owner/` (the caller passes the path). If step 1.8 or the conductor treats "no lock file given" as "no check", thresholds are not enforced; make the conductor fail when `owner/thresholds.lock.json` is missing. (Guess at where the gap is; not part of this step's done-check.)
- **R3.** `signing.verify` takes `ssh_keygen` from `PATH` by name (default `"ssh-keygen"`). A task that can change `PATH` inside the project could substitute the tool; the runner already scrubs the environment of tasks, but the conductor process itself should call it with the absolute path `/usr/bin/ssh-keygen` (pass `ssh_keygen=` in `replay`). Not a failure of this step.
- Known by design: the approval file is read once and the signature then checked on the file on disk, with `owner/approvals` a protected path (documented in the module).

## Result

PASS: 23 of 23 guard acceptance tests, 168 of 168 unit tests, 11 of 11 guard hook tests, `acceptance-check` PASS, 0 kernel OOM kills caused by my runs (2 from another source at 15:57:26), `~/.ssh` untouched. 232 of 234 probes as expected, the two others being my own wrong expectations.
