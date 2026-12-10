# Test report 004: milestone 1, step 1.3 (comparison tool and `conductor.py compare`)

- Date: 2026-12-10
- Git commit: fd87ab3 (HEAD; builder changes uncommitted: `engine/compare.py`, `conductor.py`, `tests/unit/test_compare.py`)
- Prompt in force: `prompts/001-v1-build-plan.md` (section 5 row 1.3, interface section 4), `docs/METHODS.md` section 1
- Mode: step. Cores 7-9, `nice -n 10`, MemAvailable 19.9-20.4 GiB before every run (floor 4 GiB).
- Related: `reports/tests/003-m1-step-1-2b-cores.md`
- Raw numbers: `results/tests/004-compare-probes.json` (84 probe records), `results/tests/004-compare-real-files.json`. Scripts: `scratch/tester/cmpprobe.py`, `realprobe.py`, `scan.py`, `filtrun.py`. Seed of the boundary fuzz: 20261210.

## Verdict: PASS

## Commands
All as `nice -n 10 taskset -c 7-9 /usr/bin/python3 -I -B ...` under `ulimit -t 100-115`.
1. `-m unittest discover -s tests/acceptance/m1 -p 'test_m1_compare.py' -v`
2. `scratch/tester/filtrun.py tests/unit 'test_*.py' test_kernel_oom_kill_of_one_process` (all unit tests except the OOM test); `-s tests/guard`
3. `~/.claude/bin/acceptance-check`; `scratch/tester/disc.py` (discovery)
4. `scan.py` (15,147 real JSON files), `cmpprobe.py`, `realprobe.py`, 12 `conductor.py compare` invocations
No memory-kill test was run. Kernel OOM kill lines (`journalctl -k | grep -c 'Killed process'`) before and after: 97 and 97, no new kill.

## Done-checks

| check | expected | got | tolerance | verdict |
|---|---|---|---|---|
| `test_m1_compare.*` | 39 OK | 39 OK, 0.12 s wall, 0.15 s user CPU | - | PASS |
| unit tests without the OOM test | OK | 82 OK (83 = 54 + 29 new, minus 1), 16.4 s wall, 5.3 s user + 0.9 s sys CPU | - | PASS |
| `tests/guard` | OK | 11 OK | - | PASS |
| `acceptance-check` | PASS | `PASS: tests/acceptance matches acceptance-v1` (before and after) | - | PASS |
| discovery | 145, no import failure | 145, 0 failed | exact | PASS |

## Code against METHODS section 1 (read, then probed)

| METHODS rule | in `compare.py` | verdict |
|---|---|---|
| decimals Equal if $|a-b|\le10^{-12}$ or $|a-b|\le10^{-9}\max(|a|,|b|)$, symmetric | `numbers_equal` exactly this, with float arithmetic | OK |
| NaN only NaN, infinities only the same, $-0.0=0.0$ | as written | OK |
| kinds never cross; `bool` tested before `int`; no float conversion of ints | `_kind`; ints compared by `==` in Python | OK |
| text: no trimming, case folding, normalisation | `==` | OK |
| list order significant, length difference not entered | `_walk` | OK |
| object key order not significant, `keys` difference then common keys compared | sorted common keys | OK |
| volatile: whole segments, `*` one segment, listed removed pointers sorted | `_parse_volatile`, `_matches`, `_strip` | OK |
| Exact = canonical forms identical (sorted keys, `,` `:`, ASCII, shortest repr) | `canonical` via `json.dumps` | OK |
| byte-identical = SHA-256 of raw files, always recorded | `compare_files` | OK |

## Probes (every row below is in `results/tests/004-compare-probes.json`; 83 of 83 checks PASS)

| probe | expected | got | verdict |
|---|---|---|---|
| abs boundary: $0$ vs `1e-12`; vs next float above `1e-12` | Equal; not Equal | True; False | PASS |
| abs: $4\times10^{-16}$ vs $+3.1\times10^{-18}$ (METHODS CS case) | Equal | True | PASS |
| abs: `1e-12` vs `2e-12`, vs next float above `2e-12` | Equal; not Equal | True; False | PASS |
| rel: 1 vs $1+0.999\times10^{-9}$ / $1+1.001\times10^{-9}$; $10^6$ at $0.9999$ / $1.0001\times10^{-9}$ | Equal / not Equal | True / False both | PASS |
| exact-rational check, 200,000 pairs within $\pm10^{-6}$ of each boundary (seed 20261210), rule evaluated with `fractions.Fraction` on the exact float values | no disagreement | 0 mismatches | PASS |
| representability: the float `1.0 + 1e-9` is $1+1.000000082740371\times10^{-9}$ and is correctly judged not Equal to 1 by the implemented rule (the tolerance float `1e-9` itself is $1.00000000000000006\times10^{-9}$) | consistent with the float rule | matches the exact rational ground truth | note |
| ints beyond $2^{53}$: $2^{53}$ vs $2^{53}+1$; $10^{30}$ vs $10^{30}+1$; $10^{300}$ identical | differ; differ; Equal | False; False; True | PASS |
| floats `9007199254740993.0` vs `...992.0` | same float, Equal | True | PASS |
| `1` vs `1.0`; $10^{22}$ vs `1e22` | differ (kinds) | False; False | PASS |
| `true` vs `1`, `false` vs `0`, `true` vs `1.0` | differ | False x3 | PASS |
| null vs `0`, `false`, `""`, `[]`, `{}` | differ | all False; null vs null True | PASS |
| `"PASS"` vs `"pass"`, `"a"` vs `"a "`, `"é"` (one code point) vs `"e"+combining acute` | differ | all False | PASS |
| list `[1,2]` vs `[2,1]`; key order of objects | differ; Equal | False; True | PASS |
| $-0.0$ vs $0.0$ | Equal; not Exact (canonical text `-0.0` vs `0.0`) | True; False | PASS |
| NaN vs NaN; vs `0.0`; vs null | Equal and Exact; differ; differ | True, True; False; False | PASS |
| $\infty$ vs $\infty$; vs $-\infty$; vs `1e308`; max float vs $\infty$ | Equal; differ x3 | True; False x3 | PASS |
| `1e308` vs `1.0000000001e308`; `5e-324` vs `0` | Equal | True; True | PASS |
| `numbers_equal(True, 1.0)` | `TypeError` | `TypeError` | PASS |
| E3-like document with declared volatile `/runtime_s`, `/environment`, `/data/build_time_s`, `/data/timing/*/1`, `/data/runtimes` | Equal; list of 6 removed pointers (`/data/timing/x/1`, `/data/timing/y/1` concrete) | True; exactly those 6, sorted | PASS |
| `/data/build` vs `build_time_s` (whole segments) | removes only `/data/build` | `['/data/build']` | PASS |
| change at `/data/timing/x/0` while `/1` volatile | still reported | reported | PASS |
| `/status` changed while other keys volatile | not hidden | reported at `/status` | PASS |
| `*` is one segment: `/*/c` on `a.b.c` | not removed | not Equal | PASS |
| escapes `~0`, `~1`; list index `/l/1`; key `""` via `/`; volatile key present only in A; pointer matching nothing | handled | all as expected, last gives `[]` removed | PASS |
| malformed pointers `data`, `""`, `/a~2`, `/a~`; a bare string instead of a list | `ValueError` | `ValueError` x5 | PASS |
| files: duplicate key, BOM, UTF-16, invalid UTF-8, empty file, trailing garbage, 100,000-deep nesting | `ValueError`, no crash | `ValueError` x7 | PASS |
| missing file | `OSError` | `FileNotFoundError` | PASS |
| same content, other whitespace and key order | Equal, Exact, not byte-identical | `(True, True, False)` | PASS |
| `NaN` and `Infinity` tokens (Python's `json` writes them) | accepted; `1e999` equals `Infinity` | accepted; True | PASS |
| `jsonl`: volatile `/t` per line, blank line ignored, line order significant, CRLF | as stated | all as expected | PASS |
| `bytes` kind; bytes with volatile; bad kind | differ by hash; `ValueError`; `ValueError` | as expected | PASS |

## Real stored result files and perturbed copies (`realprobe.py`; copies in `scratch/tester/real/`)

Source `work/su2qc-skqd/validation/E3.json` (611 leaves, 239 non-volatile non-zero decimals) and `L2.json` (38 leaves), volatile as in METHODS 1.2.

| copy | E3 equal / exact / byte | L2 equal / exact / byte | expected | verdict |
|---|---|---|---|---|
| reformatted re-dump | T / T / T | T / T / T | Equal, Exact (re-dump with 4-space indent gave identical bytes here) | PASS |
| volatile fields changed (runtime, environment, build times / timing rows), volatile declared | T / T / F | T / T / F | Equal, Exact, not byte-identical | PASS |
| same, no volatile declared | F (7 differences) | F (4 differences) | not Equal | PASS |
| all non-volatile decimals times $(1+10^{-13})$ | T / F / F | T / F / F | Equal, not Exact | PASS |
| all non-volatile decimals times $(1+10^{-10})$ | T / F / F | T / F / F | Equal, not Exact | PASS |
| one decimal times $(1+10^{-7})$ | F, 1 difference at the right path | F, `/criteria/3/value` | not Equal | PASS |
| `status` flipped; `criteria/0/passed` flipped | F, 1 difference each | F, 1 difference each | not Equal | PASS |
| title plus one trailing space | F | F | not Equal | PASS |
| one integer plus 1; one integer turned into a decimal | F (`int`; `type`) | F (`int`; `type`) | not Equal | PASS |
| a list's first two items swapped | F (2 differences) | F (2 differences) | not Equal | PASS |
| one key removed (L2: `gate_counts_coarse_k2`) | F, `keys` at `/data` | F | not Equal | PASS |
| (E3: removed key was the volatile `build_time_s`, so it is correctly Equal) | T / T / F | - | by design of my choice | PASS |

CLI (`conductor.py compare`): E3 vs timing-changed copy with volatile: exit 0, JSON with 3 removed pointers; same without volatile: exit 1; $10^{-13}$ copy: exit 0, `exact: false`; self: exit 0, byte-identical; status flip: exit 1; missing file, invalid JSON, malformed volatile, `--kind jsonl` on a JSON file: exit 2, message on standard error, nothing on standard output; `--kind xml`: exit 2 (argparse). `--kind bytes` on the same file: exit 0.

## The builder's extra strictness: does it contradict METHODS or block real files?

I parsed every JSON file up to 3 MB in the two clones with the production parser (`scan.py`): 15,147 files, 5.0 s.

- **15,144 parse and are comparable. 0 refused for a duplicated key, 0 start with a BOM, 0 invalid UTF-8.**
- 3 refused: `five_encodings_skqd_v1/scratch/tester/031/summary.json`, `su2qc-encoding/results/spinnet/tester/4_3b/probe_c.json`, `su2qc-encoding/results/tester/458/code_hash.json`. Plain `json.loads` rejects all three too (extra data; empty or non-JSON content), so they are not valid result files, not an effect of the strictness.
- 212 of the files contain `NaN` or `Infinity` tokens; these are accepted and compared by the METHODS rule.

Judgement: refusing duplicate keys, BOM, UTF-16, invalid UTF-8 and malformed pointers does not contradict METHODS (METHODS does not mention them; silently dropping a duplicated key could hide a difference, so refusing is on the safe side) and does not make any real file uncomparable. Suggestion for the planner (not a defect): add one sentence to METHODS 1.3 or the interface saying "repeated keys, a byte-order mark and non-UTF-8 input are refused with `ValueError`".

## Minor notes (not blocking)

- `numbers_equal(10**400, 1)` raises `OverflowError` (integer converted to float); `compare_values` never calls it for ints, so this is outside the documented use.
- A file with an integer of more than 4,300 digits is refused (`not valid JSON (Exceeds the limit (4300 digits) ...)`), CPython's integer-from-text limit. METHODS says integers are compared "at any size"; no real file comes near this.
- When a difference involves NaN, the printed JSON contains the bare token `NaN` (Python `json.dumps` default). Python reads it back; strict JSON readers would not. Same convention as the stored gate files (212 of them use it).
- `compare_files` adds the key `kind` to the result (not named in the interface; harmless).
- A `runs/_running/1312561-*.json` record belonging to a live process of another agent was present during my runs; not mine, not touched.

## Result

Done-checks all PASS. Probes: 83 of 83, boundary fuzz 0 of 200,000 disagreements, real-file perturbations 24 of 24 as expected. New failures vs. report 003: none.
