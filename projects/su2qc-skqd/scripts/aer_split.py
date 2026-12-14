#!/usr/bin/env python3
"""Verifier script of stage 10 (docs/METHODS.md section 16): the sampling path of ``scripts/gate_H0_model.py``, run
three times.

Run by ``engine.stages.simulate.sample_check`` in the environment ``coding``, in a scratch copy of the clone, as
``aer_split.py --seed S --shots N``.  The circuit is the canary ``B0_ref06_k1_rep1`` of the stored set
``data/hardware/H0_prep``, scheduled as the source does (``gate_H0P.schedule_circuit``, ASAP, schedule seed from
``gate_H0P.SCHEDULE_SEED``), simulated on ``AerSimulator.from_backend(backend_from_record(<stored calibration
record>), seed_simulator=...)`` on the CPU.  Three calls, in this order: ``(S, N)``, ``(S, N/2)``, ``(S + N/2, N/2)``.
The script only writes the three count tables and the settings it used to ``aer_split.json``; the identity of the
tables and every verdict is decided by the conductor.  No network, no account file, no vendor client.
"""
import argparse
import json
import os
import sys
import time

OUTPUT = "aer_split.json"


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, required=True, help="seed_simulator of the whole call")
    parser.add_argument("--shots", type=int, required=True, help="shots of the whole call (even, at least 2)")
    args = parser.parse_args(argv[1:])
    if args.shots < 2 or args.shots % 2:
        raise SystemExit(f"shots must be an even number of at least 2, got {args.shots}")
    root = os.getcwd()
    sys.path.insert(0, os.path.join(root, "scripts"))
    sys.path.insert(0, os.path.join(root, "src"))
    import gate_H0_model as source               # the source's own helpers: manifest, record, backend, schedule
    from qiskit_aer import AerSimulator

    prep = os.path.join(root, source.DEFAULT_PREP)
    manifest, _index = source.canary_manifest(prep, source.DEFAULT_CIRCUIT)
    with open(os.path.join(root, source.DEFAULT_RECORD), encoding="utf-8") as handle:
        record = json.load(handle)
    t0 = time.process_time()
    backend, info = source.backend_from_record(json.loads(json.dumps(record)))
    circuit = source.load_circuit(prep, manifest)
    scheduled, schedule_info = source.schedule_circuit(circuit, backend)
    half = args.shots // 2
    plan = [(args.seed, args.shots), (args.seed, half), (args.seed + half, half)]
    calls = []
    for seed, shots in plan:
        simulator = AerSimulator.from_backend(backend, seed_simulator=seed)
        counts = simulator.run(scheduled, shots=shots).result().get_counts()
        calls.append({"seed_simulator": seed, "shots": shots, "counts": {str(k): int(v) for k, v in counts.items()}})
        print(f"seed {seed}, {shots} shots: {len(counts)} different strings ({time.process_time() - t0:.1f} s CPU)",
              flush=True)
    document = {"circuit": manifest["id"], "shots": args.shots, "seed": args.seed, "calls": calls,
                "record": source.DEFAULT_RECORD, "record_fingerprint": record.get("fingerprint"),
                "seed_transpiler": source.SCHEDULE_SEED, "backend_from_record": info, "schedule": "asap",
                "schedule_info": schedule_info, "device": str(simulator.options.device),
                "threads": int(os.environ.get("OMP_NUM_THREADS", "0")), "cpu_seconds": time.process_time() - t0}
    with open(os.path.join(root, OUTPUT), "w", encoding="utf-8") as handle:
        json.dump(document, handle, indent=1)
        handle.write("\n")
    print(f"wrote {OUTPUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
