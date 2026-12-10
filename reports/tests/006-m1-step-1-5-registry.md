# Test report 006: milestone 1, step 1.5 (task registry)

- Date: 2026-12-10
- Git commit: b7461ca (HEAD; builder changes uncommitted: `engine/registry.py`, `tests/unit/test_registry.py`)
- Prompt in force: `prompts/001-v1-build-plan.md` (section 4 `engine/registry.py`, section 5 row 1.5), `docs/METHODS.md` section 1.2 (volatile keys)
- Mode: step. Cores 7-9, `nice -n 10`, `ulimit -t` 100-115 on every check; MemAvailable 16.3-18.7 GiB before runs (floor 4 GiB). Kernel "Killed process" count 97 before and 97 after (no memory-kill test run).
- Related: `reports/tests/004-m1-step-1-3-compare.md`, `reports/tests/005-m1-step-1-4-ledger.md`, `reports/research/002-survey-existing-pipeline-coverage.md` section 3 (real volatile keys; report 002 of tests has none, they are in research 002)
- Raw numbers: `results/tests/006-registry-probes-1.json` (168 records), `results/tests/006-registry-probes-2.json` (61 records), `results/tests/006-registry-realgate-scan.json`. Scripts: `scratch/tester/regprobe1.py`, `regprobe2.py`, `regprobe3.py`, `regmut.sh` (mutants under `scratch/tester/mut/`).

## Verdict: PASS (three recommendations, none blocks steps 1.7 to 1.10)

## Commands
1. `nice -n 10 taskset -c 7-9 /usr/bin/python3 -I -B -m unittest discover -s tests/acceptance/m1 -p test_m1_registry.py -k TestValidation -k TestLoading -v` (no `-t .`)
2. same with `-k TestProjectRegistry`
3. `scratch/tester/filtrun.py tests/unit 'test_*.py' test_kernel_oom_kill_of_one_process` (all unit tests but the kernel-OOM one); `-m unittest discover -s tests/guard`; `~/.claude/bin/acceptance-check`
4. probes `regprobe1.py` (schema, types, paths, command, volatile), `regprobe2.py` (real gate files), `regprobe3.py` (hash, loaders, environments, the eight real gates of steps 1.7/1.10); mutants with `regmut.sh`

## Done-checks

| check | expected | got | tolerance | verdict |
|---|---|---|---|---|
| `TestValidation.*` (12) + `TestLoading.*` (2) | 14 OK | 14 OK; 0.05 s wall, 0.05 s user CPU | - | PASS |
| `TestProjectRegistry` (step 1.7) | fails only because `projects/environments.json` is missing | `RegistryError: .../projects/environments.json: cannot be read as JSON: FileNotFoundError` at line 164 (the first statement of the test); 1 error, nothing else | - | PASS (expected pending) |
| unit tests without the OOM test | OK | 136 OK (108 + 28 registry), 18.8 s wall, 5.6 s user + 1.1 s sys CPU | - | PASS |
| `tests/unit/test_registry.py` alone | OK | 28 OK, 0.06 s | - | PASS |
| `tests/guard` | OK | 11 OK, 2.6 s wall | - | PASS |
| `acceptance-check` | PASS | `PASS: tests/acceptance matches acceptance-v1` | - | PASS |

## Independent probes (`regprobe1.py`, `regprobe3.py`)

| group | what | expected | got | verdict |
|---|---|---|---|---|
| closed schema | unknown key at top level (`tolerance`, `skip_check`, `timeout`, `approved`, `Name`, `check_command`), in `cost`, in `check`, in an output, in a seed | refused (9) | refused (9) | PASS |
| strict types | `True`/`False` as `stage`, `cores`, `mem_bytes`, seed `value`, `cpu_seconds`, `expected_returncode`; NaN and infinity as `cpu_seconds` | refused (14) | refused (14) | PASS |
| numbers | `cpu_seconds` 0.5, `cores` 4, `mem_bytes` 6 GiB, `max_spend` 0, seed -1 and $2^{70}$ | accepted | accepted | PASS |
| names | `name`/`repo`: int, empty, space, trailing newline, slash, `../x` | refused (6) | refused (6) | PASS |
| env | boolean value, name `1A`, secret-like name `NVIDIA_API_KEY` | refused (3) | refused (3) | PASS |
| paths | inputs: `/abs`, `~/x`, `~`, `a/../b`, `..`, `../x`, `a//b`, `a/`, empty, `a\b`, NUL, `-rf`, `C:\x`, `src/skqd/`; output `path` and `reference`: `/abs`, `~/x`, `../x`, `a\b`, NUL; duplicate input; duplicate output | refused (30) | refused (30) | PASS |
| paths (note) | `./x` and `a/./b` | not specified | accepted (so `x` and `./x` could both be listed as inputs; the duplicate test compares text) | note N1 |
| shell | `env bash -c`, `busybox sh -c`, `/bin/bash`, `/usr/bin/env sh`, `nice -n 5 bash x.sh`, `dash`, `zsh -c`, a later argument `sh`, a later argument `dir/sh` | refused (9) | refused (9) | PASS |
| shell, command shape | string, tuple, empty list, `[""]`, element with NUL, non-text element | refused | refused | PASS |
| shell (not refused, as expected of a name list) | `BASH` upper case, `scripts/run.sh`, `xargs`, `env -S "bash -c x"`, `;` inside an argument (no shell, so it is just text) | informational | accepted | note N2 |
| inline code | `{python} -c`, `python3 -c`, `/usr/bin/python3 -c`, `python3.12 -c`, `pythonw -c`, `{python} -I -c` | refused (6) | refused (6) | PASS |
| inline code evasions | `{python} -Ic CODE`, `-Bc`, `-Sc`, `-cCODE` (attached), `env python -c`, `uv run python -c`, `perl -e`, `node -e` | not specified; the rule is meant to stop inline code | **all accepted** (8 of 8) | finding R1 |
| inline code false positives | `{python} scripts/x.py -c cfg.json` (a script option named `-c`), `{python} -m mod -c x` | accepted if the intent is "no code on the command line" | **refused** | finding R2 |
| volatile accepted | `/runtime_s`, `/environment`, `/data/build_time_s`, `/data/timing/*/1`, `/data/runtimes`, `/data/runtimes/analysis_s`, `/environment/timestamp`, `/data/timing`, `/data/x/y/z`, `~0`/`~1` escapes | accepted (12) | accepted (12) | PASS |
| volatile refused | `""`, `/`, `//`, `/status`, `/gate`, `/criteria`, `/criteria/*`, `/criteria/0/passed`, `/passed`, `/data`, `/data/`, `/data/*`, `/data/*/*`, `/*`, `/*/status`, `/*/x`, `/data/status`, `/data/gate`, `/data/criteria/x`, `/data/a/passed`, `/a/status/b`, no leading slash (`status`, `runtime_s`, `data/x`), trailing slash, `/data//x`, bad escapes (`/data/~`, `/data/~2`, `/data/a~`), NUL, non-text (5, None), duplicate pointer, any pointer with `compare: bytes` | refused (34) | refused (34) | PASS |
| volatile (not refused) | `/Status`, `/status ` (trailing space), `/ data`, `/**`, `/sta*`, `/data/*/value` | informational (they name different keys: matching is by whole segment, case-sensitive) | accepted | note N3 |
| hash | independent recomputation (sorted keys, `,` `:`, ASCII escapes, SHA-256) | equal | equal | PASS |
| hash | key order reversed at every nesting level | same hash | same hash | PASS |
| hash | changes with: input order, command, stage, nested volatile list, nested check type, seed value, int 30 vs float 30.0, bool vs int, added `env`, non-ASCII note, added `expected_returncode` | different (11) | different (11) | PASS |
| hash | NaN, a bare `object()`, a `set` in a task | `RegistryError` | `RegistryError` (3) | PASS |
| load registry | missing directory; path is a file; duplicate name in one file; in two files; repeated JSON key (task and top level); malformed JSON; empty file; BOM; invalid UTF-8; `NaN` literal; `tasks` not a list; top-level list; missing `tasks`; extra top-level key; task is a string / null; unknown environment; one bad task in the second file; 5,000-deep nesting; a 5,000-digit integer; a directory named `b.json`; a dangling symlink `a.json`; unreadable file | `RegistryError` (24) | `RegistryError` (24, none a bare crash) | PASS |
| load registry | empty directory; `tasks: []`; a good load (3 tasks over 2 files, extra top-level `description` key allowed); returned task equals input | ok | ok | PASS |
| load registry (silent skipping) | `b.JSON`, `c.json.bak`, `readme.txt`, a sub-directory with a bad `.json`; a dotfile `.hidden.json` | non-`*.json` names ignored; dotfile read | ignored / ignored / ignored / ignored; `.hidden.json` is read and refused (garbage content) | note N4 |
| load environments | missing key, empty table, entry without `python`, `python` not text or empty, bad name, extra key, list, entry not an object, BOM, repeated key, missing file | `RegistryError` (12) | `RegistryError` (12) | PASS |
| step 1.7 dry run | the eight real gate tasks (E2, CS, E3 with two outputs, L3 with `expected_returncode 1`, `env` thread variables and `seeds: []`, L2 with `/data/timing/*/1`, CV_2x2_info with its arguments, H0_dryrun, H0_model with `/data/runtimes`), written as in the plan, loaded with `load_environments` / `load_registry` | loads | loads (8 tasks) | PASS |

Totals: probe 1, 168 records, 143 as expected, 20 informational (shape not specified), 5 differences from my expectation: R1 (4 evasions) and one wrong expectation of mine (`/ data` is a legal pointer to the key " data"). Probe 3: 61 of 61.

## Real volatile keys (`regprobe2.py`, 8 gate files of `work/su2qc-skqd/validation/`)

- The five pointers of the survey (`/runtime_s`, `/environment`, `/data/build_time_s` (E3), `/data/timing/*/1` (L2), `/data/runtimes` (H0_model)) all pass `check_volatile_pointer`.
- In all eight gates (E2, CS, E3, L3, L2, CV_2x2_info, H0_dryrun, H0_model) no key named `status`, `gate`, `criteria` or `passed` occurs anywhere under `/data`; every timing-like key outside `/criteria` is accepted as a pointer. So the stricter "any depth" rule refuses nothing these gates need.
- Over all 189 `validation/*.json` files, 40 have verdict-named keys under `/data` (for example `/data/k4/status`, `/data/frun/cv/criteria`, `/data/cv3/status`): there the stricter rule is correct, a pointer through such a key would hide a verdict.

## Mutations (my own, on a copy under `scratch/tester/mut/`; acceptance registry tests + `tests/unit/test_registry.py`)

| mutant | acceptance (TestValidation + TestLoading) | unit |
|---|---|---|
| unknown-field check removed | killed | killed |
| shell-name check removed | killed | killed |
| `sort_keys=False` in the hash | killed | killed |
| `criteria` dropped from the verdict segments | killed | killed |
| bool accepted as int | killed | killed |
| `..` segment check removed | killed | killed |
| duplicate-name check removed | killed | killed |
| whole `/data/*` check removed | killed | killed |
| leading-`*` check removed | killed | killed |
| empty-segment check removed | killed | killed |
| `check` allowed extra keys | killed | killed |
| inline `-c` check removed | **survives** (acceptance has no such test) | killed |
| repeated-JSON-key check removed | **survives** (acceptance has no such test) | killed |

13 of 13 killed by the unit tests, 11 of 13 by the acceptance tests; the two survivors are the builder's additions (the choices below), covered by its unit tests.

## Judgement of the three builder choices

1. **Inline `-c` refused for an interpreter: acceptable, but weak (R1, R2).** The plan (section 4) and METHODS ask only "never through a shell"; the refusal is an addition. It matches the intent of plan section 12 item 12 (code lives in a file under the project, whose hash is recorded) and the real gates need no `-c` (all eight commands in my dry run load). Weaknesses: (R1) it is a literal `"-c" in command[1:]` test, so `-Ic CODE`, `-Bc`, `-Sc`, `-cCODE`, `env python -c`, `perl -e`, `node -e` pass; (R2) `{python} scripts/x.py -c cfg.json` and `-m mod -c x` are refused although the `-c` belongs to the script. As a guard against an honest mistake it works; as a barrier it does not, and the real barrier is the owner's approval bound to the task hash and the guard of step 1.6. Recommendation: either test only the arguments before the first non-option argument (the script), and treat attached forms `-[A-Za-z]*c`, or keep it as it is and write down in METHODS that it is a courtesy check. Does not block 1.7 to 1.10.
2. **Volatile rule stricter than METHODS: accepted.** `status`, `gate`, `criteria`, `passed` refused as any segment and `/data/*` refused: this is a closed superset of what METHODS 1.2 lists, `/data/*` removes every child of `/data` and is the whole block in effect, and a verdict nested under `/data` really exists in the repository (40 files). All declared volatile keys of the real gates are accepted (table above). Remaining holes of the pattern rule (mid-path `*` such as `/data/*/value`, other keys carrying a verdict such as `decision`, `verdict`, `ok`) are inherent to a name rule; they do not weaken the Equal check of the planned tasks. Recommendation: add the stricter reading to METHODS 1.2 so the planner's text matches the code.
3. **`check` allows only `type`: accepted.** It is exactly the plan's `{"type": "equal-to-reference"|"exact-to-reference"|"verifier"}` and the acceptance test refuses `{}` and an unknown type. Extra keys (a tolerance next to the type) are refused, which is the point of a closed schema. No task of steps 1.7 to 1.10 needs a parameter in `check`.

**Will any of these block a task of steps 1.7 to 1.10?** No. I loaded the eight tasks of plan section 5 rows 1.7 and 1.10 in the form the plan describes (including E3's second output `data/references.json`, L3's `expected_returncode` 1 and thread variables, L2/E3/H0_model nested volatile keys) and all validate; `TestProjectRegistry` then needs only `projects/environments.json` and the registry file.

## Notes and recommendations (none a failure)

- R1 / R2: see choice 1.
- N1: `./x` and `a/./b` are accepted; two spellings of one file can be listed twice. Harmless for hashing; a normalisation would make the duplicate check exact.
- N2: the shell list is a name list (`BASH`, `xargs`, `env -S`, scripts named `*.sh` pass); this matches the plan's "`sh`, `bash`, ..." and the real barrier is approval by hash.
- N3: volatile matching is case-sensitive and whole-segment, so `/Status` is a different key; correct for JSON.
- N4: `load_registry` reads every `*.json` including dotfiles and refuses on bad content; other file names and sub-directories are ignored without a message. A stray `tasks.json.bak` or a registry in a sub-folder is therefore not loaded and not reported. If "never skip silently" should cover this, ask the builder to list ignored names in an exception only if the directory contains no `*.json` at all, or leave as is. The step 1.7 acceptance test uses one folder and plain names, so no effect now.
- N5: the unit test module lives in `tests/unit/` and its file name `test_registry.py` is not clashing with acceptance `test_m1_registry.py`.

## Result

PASS: 14 of 14 named done-checks, 136 of 136 unit tests (OOM test skipped as ordered), 11 of 11 guard tests, `acceptance-check` PASS, 0 new kernel OOM kills. `TestProjectRegistry` (step 1.7) fails only because `projects/environments.json` does not exist. Pending: step 1.7 (1 test), 1.8, 1.9, plus the guard tests of step 1.6 owned by another builder (not judged). Total wall about 25 s of test runs, user CPU about 8 s plus probes under 3 s.
