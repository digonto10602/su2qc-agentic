# Test report 005: milestone 1, step 1.4 (ledger with hash chain)

- Date: 2026-12-10
- Git commit: 5b92143 (HEAD; builder changes uncommitted: `engine/ledger.py`, `tests/unit/test_ledger.py`)
- Prompt in force: `prompts/001-v1-build-plan.md` (section 5 row 1.4, interface section 4), `docs/METHODS.md` section 4
- Mode: step. Cores 7-9, `nice -n 10`, MemAvailable 20.5-20.6 GiB before every run (floor 4 GiB).
- Related: `reports/tests/004-m1-step-1-3-compare.md`
- Raw numbers: `results/tests/005-ledger-probes-1.json` (59 records), `results/tests/005-ledger-secret-probes.json` (222 records). Scripts: `scratch/tester/ledprobe1.py` to `ledprobe4.py`, `ledworker.py`. All ledgers written under `scratch/tester/ledgers/`. All "secrets" are obviously fake (`FAKEFAKE...` filler).

## Verdict: PASS (with one recommended hardening, S1, and two false-positive notes)

## Commands
All as `nice -n 10 taskset -c 7-9 /usr/bin/python3 -I -B ...` under `ulimit -t 100-115`.
1. `-m unittest discover -s tests/acceptance/m1 -p 'test_m1_ledger.py' -v`
2. `scratch/tester/filtrun.py tests/unit 'test_*.py' test_kernel_oom_kill_of_one_process` (all unit tests but the OOM one); `-s tests/guard`; `~/.claude/bin/acceptance-check`; discovery.
3. `ledprobe1.py` (chain, tampering, append safety, record checks), `ledprobe2.py` (4 writers + 1 reader), `ledprobe3.py` (secrets), `ledprobe4.py` (real file names).
No memory-kill test was run; kernel "Killed process" count 97 before and 97 after.

## Done-checks

| check | expected | got | tolerance | verdict |
|---|---|---|---|---|
| `test_m1_ledger.TestLedger.*` | 14 OK | 14 OK, 0.8 s wall, 0.12 s user CPU | - | PASS |
| unit tests without the OOM test | OK | 108 OK (109 = 83 + 26 new, minus 1), 19.3 s wall, 6.0 s user + 1.6 s sys CPU | - | PASS |
| `tests/guard` | OK | 11 OK | - | PASS |
| `acceptance-check` | PASS | `PASS: tests/acceptance matches acceptance-v1` | - | PASS |
| discovery | 145, 0 import failures | 145, 0 | exact | PASS |
| public surface | only `append`, `entries`, `head`, `verify` | exactly these four methods; no function that edits or removes | - | PASS |

## Chain construction (independent recomputation)

I recomputed the chain without the module: $h_n=\mathrm{SHA256}(\mathrm{canon}\{\mathtt{seq}{:}n,\ \mathtt{prev}{:}h_{n-1},\ \mathtt{record}{:}r_n\})$ with canon = `json.dumps(sort_keys=True, separators=(',',':'), ensure_ascii=True)`, $h_{-1}=$ 64 zeros, on a 5-entry ledger with non-ASCII text in the records: every `seq`, `prev` and `hash` agrees; `head()` equals the last hash. PASS.

## Tampering (5-entry ledger; each case is a changed copy; `verify()` without anchor unless stated)

| case | expected | got | verdict |
|---|---|---|---|
| one byte of a record value changed | `LedgerError` | `LedgerError` | PASS |
| whitespace only: space after a colon; trailing space; CRLF line ends; extra blank line | `LedgerError` | `LedgerError` x4 | PASS |
| middle line deleted; two lines swapped; a line duplicated | `LedgerError` | `LedgerError` x3 | PASS |
| torn last line (half line; missing final newline; last byte cut) | `LedgerError` | `LedgerError` x3 | PASS |
| BOM in front; invalid UTF-8 byte; upper-case hash; extra key in an entry; `seq` written `1.0`, `true`, `"1"`, `1e0` | `LedgerError` | `LedgerError` x8 (the first `1.0` probe of mine was a typo that changed nothing; redone, refused) | PASS |
| empty file | 0 entries | `ok 0` | PASS |
| last 2 entries cut off at a line boundary, no anchor | not detectable (documented) | `ok` | PASS (as documented) |
| same, with anchor of the 5-entry head | `LedgerError` | `LedgerError` (tail cut) | PASS |
| whole file emptied, with anchor | `LedgerError` | `LedgerError` | PASS |
| self-consistent rewritten chain (entry 1 edited, all later hashes recomputed), no anchor | not detectable (documented) | `ok` | PASS (as documented) |
| same, with anchor | `LedgerError` | `LedgerError` (entry differs from anchor) | PASS |
| anchor of intact ledger; anchor of an older entry; wrong hash; seq beyond end; malformed anchors (`seq` bool, negative, string, missing key, extra key) | ok; ok; error; error; error x5 | as expected | PASS |

## Append safety

| check | expected | got | verdict |
|---|---|---|---|
| `append` on 8 damaged files (edit, whitespace, deleted line, swap, torn x2, BOM, CRLF) | `LedgerError`, bytes unchanged | refused, bytes identical in all 8 | PASS |
| real partial write: `RLIMIT_FSIZE` set 150 bytes above the file size, 2 KB record, SIGXFSZ ignored (in a subprocess with its own CPU and alarm limits) | `LedgerError`, file restored | `LedgerError: could not write the entry (file restored): [Errno 27] File too large`; file byte-identical to before | PASS |
| ledger verifies and accepts a new entry after the failed write | ok 2, seq 2 | `(ok, 2)`, `2` | PASS |
| readers (`entries`, `head`, `verify`) on a missing file inside a missing folder | `[]`, `None`, 0; nothing created | as expected; neither file nor folder exists afterwards | PASS |
| record checks: missing field, non-object, empty task, non-text commit, list as environment, NaN, infinity, bytes value, integer key, set, arbitrary object | `LedgerError` x11 | refused x11; rejected records leave no file | PASS |
| returned entry is a copy (caller changes the record afterwards) | stored value unchanged | unchanged | PASS |
| reader on a directory path | (not specified) | `IsADirectoryError`, not `LedgerError` | note |

## Concurrency

4 writer processes x 40 appends (records 0 to 1,200 padding bytes) plus 1 reader looping `entries()` for 4 s; every process under `nice`, cores 7-9, own `RLIMIT_CPU` 25 s and alarm 60 s. Results: all exit codes 0; 160 entries, `verify()` 160; `seq` contiguous 0..159; the 160 (writer, i) pairs unique and complete; per-writer order kept; every line complete. The reader made 1,221 reads with 0 errors and saw a monotone length up to 160. Total 4.1 s wall, 3.3 s user CPU. No process left. PASS.

## Secret check (222 probes; fake data only)

| group | expected | got |
|---|---|---|
| names refused at top level and inside `environment`: `NVIDIA_API_KEY`, `apiKey`, `IBM-Token`, `API_KEY`, `access_token`, `SECRET`, `password`, `PASSWD`, `credentials`, `x-api-key`, `privateKey`, `authToken`, `ApiKey`, `api key`, `AWS_SECRET_ACCESS_KEY`, `HF_TOKEN`, `githubToken`, `OPENAI_API_KEY`, `secret_key`, `accessKey` | all refused | 40 of 40 refused; also refused when nested in a list of objects or inside an object under `inputs` |
| names allowed: `monkey`, `keyboard`, `tokenizer`, `turkey`, `hockey`, `donkey`, `keyword`, `keynote`, `monkeypatch`, `Keynes`, `passport`, `passenger`, `secretary` | all pass | 13 of 13 pass |
| value shapes (nvapi-, sk-, PEM private key, `ghp_`, `github_pat_`, `AKIA`, `xoxb-`, `hf_`, `AIza`, JWT, `Bearer`) each in 10 places (top-level text, inside a longer sentence, nested list and object, `environment`, as an `inputs` value, as an `inputs` key, as an `outputs` value, in `references`, in `commit`, in `model`) | all refused | 110 of 110 refused (the shape in an `inputs` key is refused although path keys skip the name test) |

### Judgement of the path-key exemption (keys of `inputs`, `outputs`, `references` skip the secret-name test, values are still tested)

- **The exemption itself is sound**: a path such as `config/api_key.txt` or a key named like a secret whose value is a sha256 is accepted; value shapes under such keys are refused (11 of 11 as `inputs` value, `outputs` value and `references` value, and as `inputs` key). A secret-named key nested one level deeper (`inputs: {a.py: {token: ...}}`) is name-checked and refused.
- **S1 (recommended hardening): a secret can still pass through the exempted keys.** Because the exemption disables the name test and the value test only knows well-known prefixes, `inputs: {"API_KEY": "f4k3f4k3f4k3f4k3"}`, `outputs: {"password": ...}`, `references: {"token": ...}` and `inputs: {"a.py": ["f4k3..."]}` were all accepted (5 of 5 passed). The same key and value in any other field is refused by name. The plan says these maps hold `{file: sha256 | null}`; **requiring every value of `inputs`, `outputs`, `references` to be 64 lower-case hex digits or null** would close this completely for those maps and would make the exemption safe. My guess at a fix, for the builder or planner.
- Remaining unavoidable limits of a pattern check (probes that passed, as one would expect): base64 or hex of a key, a key split over two fields or list items, upper-case `NVAPI-`/`SK-`, `bearer` in lower case, a zero-width character inside `nvapi-`, a full-width letter, "Basic" credentials, `password=...` inside text (the word is tested only as a key name), a random string with no known shape. 16 of 17 such evasions passed; this is a known limit and not a defect, but the ledger must not be the only barrier: the runner already scrubs secret variables (report 001) and records only what the conductor builds.
- Name evasion: `pwd`, `passphrase`, `auth`, `authorization`, `bearer`, `cred`, `privkey`, `sshkey`, `clientsecret` pass (not on the word list or not split); `apikey_`, `secrets_`, `private_key_pem`, `ssh-key` are refused.
- **False positives (notes):** (1) generic words are refused as key names: `key`, `keys`, `tokens`, `max_tokens`, `input_tokens`, `n_keys`, `sort_key`, `cache_key`, `primary_key` (9 of 9 refused). A future record that carries token counts of a model run would be rejected. (2) The `sk-` pattern has no word boundary, so ordinary text such as `disk-backup-2`, `task-E3-replay`, `risk-assessment`, `mask-layout-v2`, `desk-calendar` is refused as a value and as a path key (10 of 10). Check on real data: none of the 29,963 tracked file paths in the two clones matches any secret shape, and the planned record fields (plan section 4: `task`, `inputs`, `outputs`, `references`, `seeds`, `limits`, `comparisons`, ...) contain none of the listed words. So the risk is theoretical today; a word boundary before `sk-` (and `hf_`, `AKIA`) would remove (2).

## Result

Done-checks all PASS; 14 of 14 acceptance, 108 unit, 11 guard; tampering 29 of 29 outcomes as specified; append safety 8 of 8 plus a real partial-write rollback; concurrency 160 of 160. No failure. New failures vs. report 004: none. Findings S1 (recommended), plus the two false-positive notes and the `IsADirectoryError` note, are for the coordinator and planner to decide.
