# Test report 009: milestone 1, step 1.7 (project registry and environments)

- Date: 2026-12-10
- Git commit: 1d0f049 (HEAD; builder changes uncommitted: `projects/environments.json`, `projects/su2qc-skqd/registry/m1_gates.json`, `tests/unit/test_project_registry.py` (7))
- Prompt in force: `prompts/001-v1-build-plan.md` (section 4 project files, table of the four tasks, section 5 row 1.7, section 11 decisions), `docs/METHODS.md` section 1.2
- Mode: step. Cores 7-9, `nice -n 10`, `ulimit -t` 100-115; MemAvailable 14-21 GiB before runs (floor 4 GiB). Kernel "Killed process" count 99 before and 99 after (the two kills at 15:57:26 reported earlier were the 1.8 builder's).
- Related: `reports/tests/006-m1-step-1-5-registry.md`, `reports/tests/010-m1-step-1-8-replay.md` (same round; its four replays use these tasks)
- Raw numbers: `results/tests/009-volatile-necessity.json`. Scripts: `scratch/tester/volnec.py`.

## Verdict: PASS (one recommendation)

## Commands
`nice -n 10 taskset -c 7-9 /usr/bin/python3 -I -B -m unittest discover -s tests/acceptance/m1 -p test_m1_registry.py -v`; `... -s tests/unit -p test_project_registry.py`; `~/.claude/bin/acceptance-check`; line checks with `sed -n`; `volnec.py` (every declared volatile key dropped in turn from the comparison of a real replay output with the stored file).

## Done-checks

| check | expected | got | verdict |
|---|---|---|---|
| `test_m1_registry.*` (15, including `TestProjectRegistry`) | 15 OK | 15 OK, 0.11 s wall | PASS |
| `tests/unit/test_project_registry.py` | 7 OK | 7 OK, 0.1 s | PASS |
| whole unit folder (via `scratch/builder/run_filtered.py`) | OK | 201 OK (168 + 7 + 26), 24.0 s wall, 8.5 s user + 2.8 s sys CPU | PASS |
| `tests/guard` | OK | 11 OK | PASS |
| `acceptance-check` | PASS | `PASS: tests/acceptance matches acceptance-v1` | PASS |

## Independent checks

| check | expected | got | verdict |
|---|---|---|---|
| every task loads through `registry.load_environments` / `load_registry` | 4 tasks | `skqd.gate.{E2,CS,E3,L3}`; also replayed (report 010), so the tasks validate in use, not only on paper | PASS |
| interpreters exist | `ls` | `~/miniforge3/envs/coding/bin/python` and `/usr/bin/python3` exist and are executable (unit test `os.access(..., X_OK)`) | PASS |
| every input and reference exists in the clone `work/su2qc-skqd` at `33fed93d` | exist | clone `HEAD` is `33fed93d`; unit test passes; and the four replays unpack exactly these inputs with `git archive HEAD` (committed content), 42 to 43 files each | PASS |
| seed E2 | `20260914` at `scripts/gate_E2.py:40` | line 40 is `    rng = np.random.default_rng(20260914)` | PASS |
| seed CS | `3` at `scripts/report_circuit_structure.py:69` | line 69 is `    rng = np.random.default_rng(3)` | PASS |
| no other seeds in the gate scripts | E3 and L3 unseeded | `grep` of `seed|default_rng|RandomState|random.` in the four scripts finds only those two lines; E3 notes the unseeded eigen-solver start; L3 `seeds: []` | PASS |
| values against the plan table (stage, command, inputs, outputs, volatile, cost, `env`, `expected_returncode`) | equal to plan section 4 | all four rows agree (E2/CS 30 s, E3/L3 60 s, 1 GiB, cores 1/1/1/2; stages 7, 7, 7, 5) | PASS |
| thread pins | OMP, OPENBLAS, MKL = 1; L3 `RAYON_NUM_THREADS` = 2, `expected_returncode` 1, "pending owner decision 11.6" | exactly this in all four tasks; the L3 note says "Pending owner decision 11.6"; plan section 11 item 6 is the L3 thread decision | PASS |
| L5 absent | no task with L5 | absent; the file description names decision 11.3 (plan section 11 item 3 is L5) | PASS |
| volatile keys are exactly what Equal needs | each needed, nothing verdict-like | see table below | PASS |

### Volatile keys (real replay outputs against the stored files, each declared pointer removed from the list in turn)

| task, output | declared | pointers that become unequal if dropped (so each is needed) |
|---|---|---|
| E2 `validation/E2.json` | `/runtime_s`, `/environment` | `/runtime_s`; `/environment/{cpu_count, git_commit, numpy, platform}` |
| CS `validation/CS.json` | same two | same |
| E3 `validation/E3.json` | the two + `/data/build_time_s` | the same, and `/data/build_time_s/{2x2, 2x3, ...}` (5 timings) |
| E3 `data/references.json` | none | Equal with an empty list |
| L3 `validation/L3.json` | `/runtime_s`, `/environment` | same two |

All five declared pointer kinds are needed, none is superfluous, and each is accepted by `check_volatile_pointer`. None contains `status`, `gate`, `criteria`, `passed` or the whole `/data`; the comparison keeps `/status`, `/gate`, `/criteria/*` and the rest of `/data` in play (a flipped pass flag and a flipped status in the reference are reported as DIFFERENT, report 010).

## Notes and recommendation

- **R1 (recommendation).** `environments.json` and every ledger record carry the absolute interpreter path `~/miniforge3/envs/coding/bin/python`, i.e. the user name, whereas plan section 4 writes `~/miniforge3/...` and `replay` already expands `~` (`os.path.expanduser`). Both files will be committed (and `ledger/runs.jsonl` records it per run); with `~` the repository is portable and carries no user name. The registry acceptance test accepts either. Not a failure.
- N1: the `environments.json` entries carry extra keys (`env`, `description`, `read_only`); `load_environments` accepts them and `replay` uses `env`. Fine.
- N2: the unit test `test_seeds_match_the_source_lines` checks the value is in the quoted line (not the line number alone), which is what I did by hand.

## Result

PASS: 15 of 15 registry acceptance tests, 7 of 7 new unit tests, 201 of 201 unit tests, 11 of 11 guard tests, `acceptance-check` PASS. 0 new OOM kills.
