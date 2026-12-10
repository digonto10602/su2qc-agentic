# Provenance of the replay fixtures

- Made by: planner, 2026-12-10, su2qc-agentic commit `b570d37`.
- Source: `work/su2qc-skqd` at commit `33fed93dc8543448e7dc5d28ce0146eb65421cb0` (clean for `src/` and `scripts/`).
- Method: the declared inputs were copied out of the clone with `git archive HEAD <paths> | tar -x -C <sandbox>`
  into `scratch/planner/replay_probe1/tree` (E2, CS: `src`, the one script) and `scratch/planner/replay_probe2/tree`
  (E3, L5: `src`, `scripts`, `data/references.json`); each gate was run inside its sandbox, so the clone was not written.
- Command per gate (from the sandbox root):
  `PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 nice -n 10 taskset -c 4-7 timeout 110 ~/miniforge3/envs/coding/bin/python scripts/<script>.py`
- Environment: conda env `coding` (Python 3.12.16, numpy 2.5.4, scipy 1.18.1, as recorded inside each file under `environment`).

| fixture | script | CPU time (bash `time`, user) | compared with the stored `validation/<G>.json` (volatile `/runtime_s`, `/environment`) |
|---|---|---|---|
| `E2.replay.json` | `scripts/gate_E2.py` | 4.2 s | Equal and Exact; not byte-identical |
| `CS.replay.json` | `scripts/report_circuit_structure.py` | 1.5 s | Equal, not Exact (2 of 10 decimal numbers differ, largest absolute difference 3.1e-18) |
| `E3.replay.json` | `scripts/gate_E3.py` | 10.3 s | Equal only when `/data/build_time_s` is also declared volatile; not Exact (119 of 244 decimal numbers differ) |
| `references.replay.json` | side output `data/references.json` of `gate_E3.py` | (same run) | Equal, not Exact (largest relative difference 4.6e-13) |
| `L5.replay.json` | `scripts/laptop_L5_cudaq_check.py` | 1.3 s | NOT Equal: the desktop run chose the CUDA-Q target `nvidia`, the stored laptop run `qpp-cpu`; sampled values differ |

The numbers in the last column were produced by `scratch/planner/equal_proto.py` (planner prototype of the comparison).
The files contain no account name, machine path or credential (checked with `grep -l "/home/"`: no match); the
`environment.git_commit` field shows `b570d37` because `git rev-parse` inside the sandbox found the su2qc-agentic
repository, not the clone - one reason that key is volatile and the ledger records the clone commit itself.
