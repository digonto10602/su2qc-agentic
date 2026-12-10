# Test report 007: milestone 1, step 1.4b (ledger fixes after report 005)

- Date: 2026-12-10
- Git commit: 39b87fe (HEAD; builder changes uncommitted: `engine/ledger.py`, `tests/unit/test_ledger.py`)
- Prompt in force: `prompts/001-v1-build-plan.md` (section 4 `engine/ledger.py`), `docs/METHODS.md` section 4
- Mode: step. Cores 7-9, `nice -n 10`, `ulimit -t` 100-115 on each check; MemAvailable 14.4-16.8 GiB before runs (floor 4 GiB). Kernel "Killed process" count 97 before and 99 at the end: two kills at 15:57:26 (pids 1399796/1399797, python3, about 104 MB, `oom_score_adj` 200, cgroup out-of-memory) while I was only writing reports; they come from a memory-cap test of another session or builder. I ran no memory-kill test (my unit runs skip them), so 0 kills are mine.
- Related: `reports/tests/005-m1-step-1-4-ledger.md` (findings S1 and false positives), `reports/tests/008-m1-step-1-6-signing-guards.md` (the parallel step 1.6, own verdict)
- Raw numbers: `results/tests/007-ledger-probes.json` (368 records). Scripts: `scratch/tester/ledprobe5.py`, `ledprobe6.py`, `ledprobe7.py`, `ledmut.sh`. Mutants under `scratch/tester/mut/led_*`. All "secrets" are obviously fake filler.

## Verdict: PASS (with four notes)

## Commands
1. `nice -n 10 taskset -c 7-9 /usr/bin/python3 -I -B -m unittest discover -s tests/acceptance/m1 -p test_m1_ledger.py`
2. `scratch/builder/run_filtered.py tests/unit 'test_*.py'` (skips the kernel-OOM tests), `-s tests/guard`, `~/.claude/bin/acceptance-check`, registry acceptance (regression)
3. probes and mutants as listed

## Done-checks

| check | expected | got | tolerance | verdict |
|---|---|---|---|---|
| `test_m1_ledger.*` | 14 OK | 14 OK, 0.85 s wall, 0.13 s user CPU | - | PASS |
| whole unit folder (includes steps 1.5, 1.6) | OK | 168 OK, 19.4 s wall, 5.9 s user + 1.2 s sys CPU | - | PASS |
| `tests/guard` | OK | 11 OK | - | PASS |
| `acceptance-check` | PASS | `PASS: tests/acceptance matches acceptance-v1` | - | PASS |
| registry acceptance (regression) | 14 OK | 14 OK | - | PASS |

## S1 (report 005): values under `inputs`, `outputs`, `references` must be SHA-256 or null

| case | expected | got |
|---|---|---|
| the five S1 cases of report 005: `inputs {API_KEY: f4k3...}`, `outputs {password: ...}`, `references {token: ...}`, `inputs {a.py: [plain]}`, `inputs {a.py: {token: ...}}`; plus `inputs {config/api_key.txt: deadbeef}` | refused (6) | refused (6) |
| 17 odd values in each of the three maps (51 probes): 64 lower-case hex and null pass; upper-case hex, 63 and 65 digits, a `g`, empty text, integer, boolean, float, list of a hash, dict, `sha256:` prefix, trailing newline, leading space, 64 Arabic-Indic digits, 64 full-width digits | 2 pass, 15 refused, in all three maps | as expected (51 of 51) |
| `references` as `null` or a list | refused | refused |
| empty maps, `references` absent | pass | pass |
| a path key shaped like a secret value (`nvapi-AAAA...` as a key of `inputs`) | refused | refused |
| a path key named `NVIDIA_API_KEY` with a hash as value (the path-key exemption stays) | pass | pass |
| realistic step-1.8 record (E3-like: two outputs with one null, comparisons with `sha256_a`, `volatile_removed`, `limits`, `run`, `seeds`, `status`) | accepted | accepted |

Mutants: S1 rule removed, upper case allowed, length relaxed to `{8,64}`, path-key value test removed: all four killed by the unit tests; **none is killed by the acceptance tests** (they hold no S1 test), so S1 is protected by the builder's unit tests only.

## Value patterns with word boundaries

| group | expected | got |
|---|---|---|
| `task-E3-replay`, `disk-backup-2`, `risk-free`, `sk-learn-gradient`, `mask-layout-v2`, `desk-calendar`, `task-`+30 characters, `disk-`+40, `risk-`+25, `brisk-`+30, `asterisk-`+25, `sk-short`, `sk-`+19 characters, `xsk-`+30, `9sk-`+30; each as a value and as a path key (26 probes) | pass | pass (26 of 26 as value and path key, plus `xsk-` and `9sk-`, 2 of 2) |
| `sk-`+20 and 24 characters, `sk-proj-...`, in a sentence, after a newline, a quote, `=`, `:`, `/`, `_`; plus `nvapi-`, `ghp_`, `AKIA`, PEM (two forms), `Bearer`, `xoxb-`, `hf_`, JWT, `github_pat_`, `AIza` (21 shapes), each in 5 places (value, nested list, `environment`, key of `inputs`, top-level key name: 105 probes) | refused | refused (105 of 105) |
| note N1 | - | `a-sk-`+30 and `my-sk-`+30 are refused because a hyphen is not a word character; likewise `sk-learn-gradient-boosting-classifier` and `path/to/sk-test-fixture-large-file.json` (20 or more word characters or hyphens after `sk-`) are refused (a false positive, see choice 1) |

Mutants: boundary removed and length lowered to 2: both killed (unit), not by acceptance.

## Name rule

| group | expected | got |
|---|---|---|
| pass list of the coordinator: `max_tokens`, `input_tokens`, `tokens`, `n_keys`, `sort_key`, `key`, `token_count`; mine: `keys`, `cache_key`, `primary_key`, `output_tokens`, `total_tokens`, `num_tokens`, `token_limit`, `token_budget`, `tokens_per_second`, `keyboard`, `monkey`, `tokenizer`, `secretary`, `passport`, `keyword`, `hotkey`, `keyframes`, `KEY`, `Key`, `author`, `authored_by`, `MAX_TOKENS`, `sort_KEY` | pass | pass (all) |
| replay-style field names (`run`, `status`, `cpu_seconds`, `peak_mem_bytes`, `wall_seconds`, `seeds`, `scope`, `returncode`, `comparisons`, `task_sha256`, `refused_by`, `ledger_seq`, `cache_hits`, `keyed_by`, `sorted_keys`, `n_tokens`) | pass | pass (18 of 18) |
| refused list of the coordinator: `password`, `secret`, `api_key`, `access_token`, `HF_TOKEN`, `NVIDIA_API_KEY`, `bearer`, `passphrase`; mine (about 40 more, camel, snake, kebab, dotted and spaced forms, `token`, `Token`, `my_token`, `github_token`, `api_tokens`, `accessTokens`, `AWS_ACCESS_KEY_ID`, `IBM_QUANTUM_KEY`, `openai_api_key`, ...) | refused at top level and inside `environment` | refused (94 of 94; 47 names, two places each) |
| `accesskeyid` (one lower-case word) | not specified | passes (concatenated words cannot be split; same class as `pwd`, `cred` in report 005) |

Mutants: generic `token` rule, `password` removed from the word list, `*_KEY` rule removed: all killed (unit only).

## Directory path

`Ledger(<directory>)`: `append`, `entries`, `verify`, `head` all raise `LedgerError` (4 of 4). Mutant (the `IsADirectoryError` guard in `entries` removed) is killed. Note N3: `append` whose parent path is a regular file (`afile.txt/led.jsonl`) raises `FileExistsError`, not `LedgerError`, whereas `entries` raises `LedgerError`; unspecified, harmless.

## Judgement of the builder's three extra choices

1. **`sk-` needs 20 or more characters after the prefix: acceptable.** All real keys are far longer (`sk-` plus 48, `sk-proj-` plus 100 or more, `sk-ant-api03-` plus 90 or more) and the five required pass cases (`sk-learn-gradient` is 14 characters) pass. Cost: a long hyphenated word beginning with `sk-` (`sk-test-fixture-large-file.json`) is still refused; no field of the planned records is free text of that kind (paths of inputs are keys under the path-key rule and are also tested for value shapes, so a file named `sk-...-long` in a clone would be refused: N1, unlikely in the registered tasks, none of the eight real gates has one). Recommendation: leave, note in METHODS.
2. **`auth` and `authorization` refused: accepted, but the description is narrower than the code.** The code refuses any name that contains the word `auth` (`auth_method` refused, probe), not only the exact names; `authenticated`, `oauth_status`, `author` pass. A record field called `auth_*` would be refused; none of the planned fields is. Note N2 for the planner: say "contains the word `auth`" in METHODS.
3. **All-capitals `*_KEY` refused, including `SORT_KEY`, `CACHE_KEY`, `PRIMARY_KEY`: accepted.** It keeps `NVIDIA_API_KEY` and `IBM_QUANTUM_KEY` out, while `sort_key`, `sort_KEY`, `Sort_Key` pass. The ledger's own field names are lower case; an environment variable table is the only place a capital `*_KEY` appears, and there it is correct to refuse.

## Step 1.8 records (`test_m1_replay.py`)

From the locked test (lines 108-130, 170-195) and plan section 4: `inputs`, `outputs`, `references` are `{relative path: sha256}` (`outputs` and `references` may be `null` for a missing file), computed with `sha256_file` (lower-case hex digest); the other fields are `task`, `task_sha256`, `commit` (40 hex digits), `environment {name, python, python_version}`, `seeds`, `harness`, `model`, `status`, `run {cpu_seconds, ...}`, `limits {cpu_seconds, ...}`. `engine/replay.py` is still the stub (`NotImplementedError`), so I could not run the real record; my record of exactly this shape (with comparisons, `sha256_a`/`sha256_b`, `volatile_removed`, a `refused_by` null, notes mentioning `task-E3-replay` and `disk-backup-2`) is accepted. Rule for the builder of step 1.8: a missing or failed output must be `null`, never a marker text like `"missing"` (that would now be refused); a REFUSED run has no outputs, so `outputs: {}`.

## Mutation summary

10 of 11 mutants of `engine/ledger.py` killed by `tests/unit/test_ledger.py`; 0 of 11 by the acceptance tests (the acceptance file does not cover step 1.4b); the survivor changes the exception of an `open` that cannot occur for a read-only open of a directory (equivalent mutant).

## Result

PASS: 14 of 14 ledger acceptance, 168 of 168 unit tests, 11 of 11 guard tests, `acceptance-check` PASS. New failures against report 005: 0; report-005 recommendation S1 and the false positives are fixed. Notes: N1 (long `sk-` words refused), N2 (`auth` word rule described as exact names), N3 (parent-is-a-file raises `FileExistsError`), `accesskeyid`-style concatenations pass (inherent).
