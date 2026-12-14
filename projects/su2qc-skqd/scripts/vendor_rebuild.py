#!/usr/bin/env python3
"""Verifier script of stage 8 (docs/METHODS.md section 14): compile the circuits of one vendor again.

Run by ``engine.stages.vendor.rebuild_check`` in the environment ``coding`` (qiskit), in a scratch copy of the
clone, as ``vendor_rebuild.py <vendor>``.  It reads ``vendor_rebuild_request.json`` (written next to it by the
conductor: vendor, Lx, ids, optimization_level, seed_transpiler, threads), compiles the circuits with the code of the
source project and writes ``vendor_rebuild.json`` with the fields that the conductor compares with the stored
manifests.  It never decides a verdict, never reads a stored manifest of the set it rebuilds, and never touches the
network, an account file or a vendor client.

IBM route (the code path of ``scripts/h0_2x2_circuits.py --stage build``): the stored compiled circuit of the
family (seed 2) is placed on the stored patch and scheduled (schedule seed 7) by ``h0_ddtest_circuits.prepare_build``
and ``build_coarse``; the fields are those of ``scripts/h0_compare_prep.py`` plus ``ops``, ``n_delays``, ``T_s``,
``scheduled_duration_s``.

Quantinuum route (the Qiskit step of ``scripts/quantinuum_build_circuits.py``): ``qiskit.transpile(basis_gates=
[rz, rx, ry, rzz], coupling_map=None, optimization_level=<given>, seed_transpiler=<given>)`` of the exact structured
circuit ``gate_S2D.circuit_set``; the field is the gate-count table.  The pytket step that follows it is not run here
(pytket is not installed).

Standard output: one line per circuit.  Exit code 0 when the file was written.
"""
import json
import os
import re
import shutil
import sys
import time

REQUEST = "vendor_rebuild_request.json"
OUTPUT = "vendor_rebuild.json"
STORED_IBM = os.path.join("data", "hardware", "H0_2x2_prep")
STORED_DDTEST = os.path.join("validation", "H0_ddtest.json")
SCRATCH_IBM = os.path.join("out", "H0_2x2_prep_rebuild")
IBM_FIELDS = ("cz", "depth", "n_delays", "ops", "physical_qubits", "logical_to_physical",
              "measurement_map_clbit_to_physical", "T_s", "scheduled_duration_s")
ID_PATTERN = re.compile(r"^B(\d+)_ref(\d+)_k(\d+)$")
TRANSPILE_BASIS = ["rz", "rx", "ry", "rzz"]


def jsonable(value):
    """The value as it reads back from a JSON file (dictionary keys become text)."""
    return json.loads(json.dumps(value))


def settings_seen(request):
    return {"vendor": request["vendor"], "optimization_level": request["optimization_level"],
            "seed_transpiler": request["seed_transpiler"], "threads": request["threads"],
            "rayon_num_threads": os.environ.get("RAYON_NUM_THREADS")}


def rebuild_ibm(root, request):
    import h0_2x2_circuits as R

    DC = R.DC
    os.makedirs(os.path.join(root, SCRATCH_IBM), exist_ok=True)
    for name in ("live.json", "select.json"):          # the two files prepare_build reads from the prep folder
        shutil.copyfile(os.path.join(root, STORED_IBM, name), os.path.join(root, SCRATCH_IBM, name))
    adopted, _decision = R.adopted_cell(STORED_DDTEST)
    rec, _info, sel, base, _binfo, mp, patch, cdir, _n = DC.prepare_build(SCRATCH_IBM, True)
    common = DC.common_block(rec)
    circuits = {}
    for cid in request["ids"]:                         # one at a time: the memory of one circuit at a time
        t0 = time.process_time()
        mans = DC.build_coarse(SCRATCH_IBM, rec, base, [cid], (adopted,), cdir, common, sel, mp, patch,
                               force_reuse=None, id_suffix=False, log=lambda *a, **k: None)
        man = mans[0]
        entry = {field: jsonable(man.get(field)) for field in IBM_FIELDS}
        entry["source_qpy_sha256"] = man["source_qpy_sha256"]
        entry["seed"] = man["seed"]
        entry["seed_transpiler"] = man["schedule_info"]["seed_transpiler"]
        circuits[man["id"]] = entry
        print(f"{man['id']}: cz {entry['cz']}, depth {entry['depth']} ({time.process_time() - t0:.1f} s CPU)",
              flush=True)
    seeds = sorted({c["seed_transpiler"] for c in circuits.values()})
    families = sorted({c["seed"] for c in circuits.values()})
    return circuits, {"seed_transpiler": seeds[0] if len(seeds) == 1 else seeds,
                      "family_seed": families[0] if len(families) == 1 else families}


def rebuild_quantinuum(root, request):
    from qiskit import transpile
    from skqd import circuits_qiskit as cq
    from skqd.reference_sim import CodewordEmbedding

    from gate_S2D import circuit_set

    wanted = {}
    for cid in request["ids"]:
        found = ID_PATTERN.match(cid)
        if not found:
            raise SystemExit(f"{cid!r} is not the name of a step circuit")
        wanted[cid] = int(found.group(3))
    model, _factory, cset = circuit_set(request["Lx"], ks=tuple(sorted(set(wanted.values()))))
    n = int(CodewordEmbedding(model).n)
    options = {"basis_gates": TRANSPILE_BASIS, "coupling_map": None,
               "optimization_level": request["optimization_level"], "seed_transpiler": request["seed_transpiler"]}
    circuits = {}
    for two_b, ref, k, gates in cset:
        cid = f"B{two_b // 2}_ref{int(ref):02d}_k{int(k)}"
        if cid not in wanted:
            continue
        t0 = time.process_time()
        transpiled = transpile(cq.ir_to_qiskit(gates, n, measure=False), **options)
        ops = {name: int(count) for name, count in transpiled.count_ops().items()}
        circuits[cid] = {"ops": ops, "rzz": ops.get("rzz", 0), "depth": int(transpiled.depth())}
        print(f"{cid}: {ops} ({time.process_time() - t0:.1f} s CPU)", flush=True)
    missing = sorted(set(wanted) - set(circuits))
    if missing:
        raise SystemExit(f"the circuit set of 2x{request['Lx']} has no circuit {missing}")
    return circuits, {"basis_gates": TRANSPILE_BASIS, "coupling_map": None}


def main(argv):
    if len(argv) != 2 or argv[1] not in ("ibm", "quantinuum"):
        raise SystemExit("usage: vendor_rebuild.py ibm|quantinuum   (the request is read from " + REQUEST + ")")
    root = os.getcwd()
    with open(os.path.join(root, REQUEST), encoding="utf-8") as handle:
        request = json.load(handle)
    if request["vendor"] != argv[1]:
        raise SystemExit(f"the request names {request['vendor']!r}, the command {argv[1]!r}")
    sys.path.insert(0, os.path.join(root, "scripts"))
    sys.path.insert(0, os.path.join(root, "src"))
    t0 = time.process_time()
    if argv[1] == "ibm":
        circuits, compiler = rebuild_ibm(root, request)
    else:
        circuits, compiler = rebuild_quantinuum(root, request)
    document = {"vendor": argv[1], "settings": settings_seen(request), "compiler": compiler, "circuits": circuits,
                "cpu_seconds": time.process_time() - t0}
    with open(os.path.join(root, OUTPUT), "w", encoding="utf-8") as handle:
        json.dump(document, handle, indent=1, sort_keys=True)
        handle.write("\n")
    print(f"wrote {OUTPUT}: {len(circuits)} circuit(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
