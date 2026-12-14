"""M3 acceptance, step 3.1: stage 8, the circuits of one vendor (engine/stages/vendor.py).

Two checks, both against the stored circuit sets of the clone (the reference; nothing is typed here):

1. STORED FILES (standard library, all circuits): every file of the set has the SHA-256 that its manifest and the
   index of the set state, and - for the Quantinuum QASM text - the gates counted from the text equal the counts
   of the manifest.  Sets: data/hardware/H0_2x2_prep (IBM, 28 step circuits + 2 readout circuits) and
   data/quantinuum/circuits_2x2 (28 + 2).
2. REBUILD (read-only `coding` environment, in a scratch copy): the circuits are compiled again with the stored
   compiler seed and the result is compared with the stored manifests - whole numbers and lists exactly, decimal
   numbers by the Equal rule.  IBM: the full route of scripts/h0_2x2_circuits.py.  Quantinuum: the Qiskit
   compile step of scripts/quantinuum_build_circuits.py only; the pytket step that follows it cannot be run here
   (pytket is not installed; owner decision D3 of the plan), which the result must say.

Measured by the planner on 2026-12-14 (reports/research/004, cores of this project, nice 10): IBM one circuit
3.2 s of CPU, all 28 64 s (equal at 1 and 2 compiler threads), 228 MiB; Quantinuum all 28 2 s, 199 MiB, equal at
1, 2 and 3 compiler threads and at compiler seeds 7, 8, 123, different at optimisation level 1 and 2.  So the negative control is the optimisation
level; the thread count is expected NOT to matter at this size (plan 001 row 3.1 said otherwise: corrected).
"""
import copy
import unittest

import _m3util as u
from _m3util import CLONE_SKQD, IBM_PREP, Q_DIR, api, load, m2, sha256_file, tmpdir, vendor_request

LX = 2


def close(a, b):
    """The Equal rule of docs/METHODS.md section 1: |a-b| <= 1e-12 or <= 1e-9 * max(|a|, |b|)."""
    return abs(a - b) <= 1e-12 or abs(a - b) <= 1e-9 * max(abs(a), abs(b))


def rebuild(test, vendor, **kw):
    tmp = tmpdir(test)
    R, envs, _ = u.registry()
    out = api("stages.vendor").rebuild_check(vendor, LX, project_root=str(u.ROOT), environments=envs,
                                              runs_dir=str(tmp / "runs"), ledger_path=str(tmp / "ledger.jsonl"), **kw)
    m2.not_busy(test, out)
    return out, tmp


class TestStoredFiles(unittest.TestCase):
    def test_every_stored_file_has_the_hash_its_manifest_states(self):
        V = api("stages.vendor")
        for vendor, ids in (("ibm", [c["id"] for c in u.ibm_index()["circuits"]]), ("quantinuum", u.quantinuum_ids(LX))):
            out = V.verify_stored(str(CLONE_SKQD), vendor, LX)
            self.assertEqual(out["vendor"], vendor)
            self.assertEqual(sorted(c["id"] for c in out["circuits"]), sorted(ids))
            self.assertEqual((out["n_circuits"], out["n_ok"], out["ok"]), (len(ids), len(ids), True))
            for c in out["circuits"]:
                self.assertEqual(c["problems"], [], c["id"])
        # the tests' own reading of the two sets (premise of the comparison above)
        qi = u.quantinuum_index(LX)
        for cid in u.quantinuum_ids(LX):
            man = u.quantinuum_manifest(cid, LX)
            folder = Q_DIR / f"circuits_2x{LX}"
            self.assertEqual(sha256_file(folder / f"{cid}.qasm"), man["qasm_sha256"])
            self.assertEqual(qi["files"][cid]["qasm_sha256"], man["qasm_sha256"])
            counted = u.qasm_counts((folder / f"{cid}.qasm").read_text())
            self.assertEqual(counted, {k: man["counts"][k] for k in counted}, cid)
        for c in u.ibm_index()["circuits"]:
            self.assertEqual(sha256_file(IBM_PREP / "circuits" / c["qpy"]), c["qpy_gz_sha256"])

    def test_files_named_in_the_result_are_the_stored_ones(self):
        out = api("stages.vendor").verify_stored(str(CLONE_SKQD), "quantinuum", LX)
        for c in out["circuits"]:
            man = u.quantinuum_manifest(c["id"], LX)
            self.assertEqual({c["files"][man["files"]["qasm"]], c["files"][man["files"]["json"]]},
                             {man["qasm_sha256"], man["json_sha256"]})
        self.assertNotIn(u.HOME_PREFIX, repr(out))        # the index holds an absolute path of the laptop: never copied

    def test_a_changed_circuit_file_is_found(self):
        V = api("stages.vendor")
        cid = u.quantinuum_ids(LX)[0]
        rel_path = f"data/quantinuum/circuits_2x{LX}/{cid}.qasm"
        lines = (CLONE_SKQD / rel_path).read_text().splitlines(keepends=True)
        victim = next(i for i, line in enumerate(lines) if line.startswith("RZZ"))
        fake = u.link_clone(self, replace={rel_path: "".join(lines[:victim] + lines[victim + 1:]).encode()})
        out = V.verify_stored(fake["su2qc-skqd"], "quantinuum", LX)
        self.assertFalse(out["ok"])
        self.assertEqual(out["n_ok"], out["n_circuits"] - 1)
        bad = [c for c in out["circuits"] if c["problems"]]
        self.assertEqual([c["id"] for c in bad], [cid])
        text = " ".join(bad[0]["problems"])
        self.assertIn("sha256", text)
        self.assertIn("n_zz", text)

    def test_a_missing_set_is_an_error_not_an_empty_success(self):
        V = api("stages.vendor")
        for vendor, Lx in (("ionq", LX), ("ibm", 7), ("quantinuum", 7), ("nobody", LX)):
            with self.assertRaises(V.VendorError, msg=(vendor, Lx)):
                V.verify_stored(str(CLONE_SKQD), vendor, Lx)


class TestCompareRule(unittest.TestCase):
    def test_whole_numbers_exactly_decimal_numbers_by_the_equal_rule(self):
        V = api("stages.vendor")
        man = u.ibm_manifest(u.ibm_index()["circuits"][0]["id"])
        rebuilt = {f: copy.deepcopy(man[f]) for f in u.IBM_INT_FIELDS + u.IBM_FLOAT_FIELDS}
        self.assertEqual(V.compare_rebuild("ibm", rebuilt, man), {"equal": True, "differences": []})
        more = dict(rebuilt, cz=man["cz"] + 1)
        out = V.compare_rebuild("ibm", more, man)
        self.assertFalse(out["equal"])
        self.assertEqual([(d["field"], d["rebuilt"], d["stored"]) for d in out["differences"]],
                         [("cz", man["cz"] + 1, man["cz"])])
        swapped = dict(rebuilt, physical_qubits=list(reversed(man["physical_qubits"])))
        self.assertEqual([d["field"] for d in V.compare_rebuild("ibm", swapped, man)["differences"]], ["physical_qubits"])
        self.assertTrue(V.compare_rebuild("ibm", dict(rebuilt, T_s=man["T_s"] * (1 + 1e-13)), man)["equal"])
        self.assertFalse(V.compare_rebuild("ibm", dict(rebuilt, T_s=man["T_s"] * (1 + 1e-6)), man)["equal"])
        missing = {k: v for k, v in rebuilt.items() if k != "depth"}
        self.assertEqual([d["field"] for d in V.compare_rebuild("ibm", missing, man)["differences"]], ["depth"])
        qman = u.quantinuum_manifest(u.quantinuum_ids(LX)[0], LX)
        ops = copy.deepcopy(qman["transpile"]["ops"])
        self.assertTrue(V.compare_rebuild("quantinuum", {"ops": ops}, qman)["equal"])
        gate = sorted(ops)[0]
        self.assertFalse(V.compare_rebuild("quantinuum", {"ops": dict(ops, **{gate: ops[gate] + 1})}, qman)["equal"])


class TestRebuild(unittest.TestCase):
    """NEEDS THE PHYSICS ENVIRONMENT `coding` (read-only)."""

    def test_quantinuum_compile_step_reproduces_every_stored_circuit(self):
        out, tmp = rebuild(self, "quantinuum")
        steps = list(u.quantinuum_index(LX)["circuits"])
        self.assertEqual(out["status"], "EQUAL", out.get("reason"))
        self.assertEqual((out["n_compared"], out["n_equal"], out["differences"]), (len(steps), len(steps), []))
        produced = load(out["output"])["circuits"]
        for cid in steps:                            # the test's own comparison, not the conductor's verdict
            self.assertEqual(produced[cid]["ops"], u.quantinuum_manifest(cid, LX)["transpile"]["ops"], cid)
        stored = u.quantinuum_index(LX)["transpile"]
        self.assertEqual(out["compiler"]["seed_transpiler"], stored["seed_transpiler"])
        self.assertEqual(out["compiler"]["optimization_level"], stored["optimization_level"])
        self.assertIn("pytket", out["not_checked"])  # the vendor's own compile step was not re-run: said, not hidden
        record = u.ledger_records(tmp / "ledger.jsonl")[out["ledger_seq"]]
        self.assertEqual(record["parameters"]["seed_transpiler"], stored["seed_transpiler"])
        self.assertEqual(record["threads"]["RAYON_NUM_THREADS"], str(out["compiler"]["threads"]))

    def test_another_optimisation_level_is_found_different(self):
        """Negative control with a real compile: two levels below the stored one (measured: the first step circuit
        then has 288 instead of 252 two-qubit gates)."""
        level = u.quantinuum_index(LX)["transpile"]["optimization_level"] - 2
        self.assertGreaterEqual(level, 0)
        out, _ = rebuild(self, "quantinuum", optimization_level=level)
        self.assertEqual(out["status"], "DIFFERENT")
        self.assertLess(out["n_equal"], out["n_compared"])
        self.assertTrue(out["differences"])
        self.assertEqual(out["compiler"]["optimization_level"], level)

    def test_thread_count_does_not_change_the_compiled_circuits(self):
        """Qiskit documents that a fixed seed gives the same output for any number of threads (transpiler
        reference, "Reproducibility of the preset pipelines"); measured equal here at 1, 2 and 3 threads."""
        if len(m2.configured_cores()) < 2:
            self.skipTest("config/resources.json gives this project fewer than two cores")
        one, _ = rebuild(self, "quantinuum", threads=1)
        two, _ = rebuild(self, "quantinuum", threads=2)
        self.assertEqual((one["status"], two["status"]), ("EQUAL", "EQUAL"))
        self.assertEqual((one["compiler"]["threads"], two["compiler"]["threads"]), (1, 2))
        self.assertEqual(load(one["output"])["circuits"], load(two["output"])["circuits"])

    def test_ibm_route_reproduces_a_stored_circuit(self):
        cid = next(c["id"] for c in u.ibm_index()["circuits"] if c["kind"] == "coarse_step")
        out, tmp = rebuild(self, "ibm", ids=[cid])
        self.assertEqual(out["status"], "EQUAL", out.get("reason") or out["differences"])
        self.assertEqual((out["ids"], out["n_compared"], out["n_equal"]), ([cid], 1, 1))
        man, got = u.ibm_manifest(cid), load(out["output"])["circuits"][cid]
        for field in u.IBM_INT_FIELDS:
            self.assertEqual(got[field], man[field], field)
        for field in u.IBM_FLOAT_FIELDS:
            self.assertTrue(close(got[field], man[field]), (field, got[field], man[field]))
        self.assertEqual(got["source_qpy_sha256"], man["source_qpy_sha256"])
        self.assertEqual(out["compiler"]["seed_transpiler"], man["schedule_info"]["seed_transpiler"])
        self.assertEqual(out["compiler"]["family_seed"], man["seed"])
        record = u.ledger_records(tmp / "ledger.jsonl")[out["ledger_seq"]]
        self.assertFalse([p for p in record["inputs"] if "account_check" in p], "an account file was read")

    def test_ibm_route_reproduces_all_28_stored_circuits(self):
        """The whole set: about 64 s of CPU (the slowest test of the milestone; one process, one core)."""
        steps = [c["id"] for c in u.ibm_index()["circuits"] if c["kind"] == "coarse_step"]
        out, _ = rebuild(self, "ibm", ids=steps)
        self.assertEqual(out["status"], "EQUAL", out.get("reason") or out["differences"][:3])
        self.assertEqual((out["n_compared"], out["n_equal"]), (len(steps), len(steps)))
        produced = load(out["output"])["circuits"]
        for cid in steps:
            man = u.ibm_manifest(cid)
            self.assertEqual([produced[cid][f] for f in u.IBM_INT_FIELDS], [man[f] for f in u.IBM_INT_FIELDS], cid)


class TestStage8(unittest.TestCase):
    def test_ibm_request(self):
        out, tmp = u.run_pipeline(self, vendor_request("ibm"), first_stage=8, stop_after=8)
        stage = out["stages"][-1]
        self.assertEqual((stage["stage"], stage["status"]), (8, "DONE"), stage["why"])
        result = stage["result"]
        self.assertEqual(result["vendor"], "ibm")
        self.assertTrue(result["stored"]["ok"])
        self.assertEqual(result["stored"]["n_circuits"], len(u.ibm_index()["circuits"]))
        self.assertEqual(result["rebuild"]["status"], "EQUAL")
        self.assertGreaterEqual(result["rebuild"]["n_compared"], 1)
        # which circuits these are, in the words of the stored set: the structured circuits of the device run,
        # not the compressed family that stage 3 fetched (plan 003 section 7, deferred item C1)
        self.assertEqual(result["source_circuits"], u.ibm_manifest(result["rebuild"]["ids"][0])["circuit_family"])
        self.assertIs(result["is_family_of_stage_3"], False)
        self.assertIs(out["partial"], True)          # stages 0-7 were not run in this call: the report says so
        self.assertEqual(out["first_stage"], 8)
        self.assertFalse([e for e in out["coverage"]["stages"]["8"]["evidence"] if "quantinuum" in e["path"]])

    def test_quantinuum_request(self):
        out, _ = u.run_pipeline(self, vendor_request("quantinuum"), first_stage=8, stop_after=8)
        stage = out["stages"][-1]
        self.assertEqual((stage["stage"], stage["status"]), (8, "DONE"), stage["why"])
        self.assertEqual(stage["result"]["stored"]["n_circuits"], len(u.quantinuum_ids(LX)))
        self.assertEqual(stage["result"]["rebuild"]["status"], "EQUAL")
        self.assertIn("pytket", stage["result"]["rebuild"]["not_checked"])
        self.assertFalse([e for e in out["coverage"]["stages"]["8"]["evidence"] if "data/hardware" in e["path"]])

    def test_ionq_is_not_covered_yet(self):
        out, _ = u.run_pipeline(self, vendor_request("ionq"), first_stage=8, stop_after=8)
        self.assertEqual(out["coverage"]["stages"]["8"]["state"], "missing")
        self.assertIn("not covered yet", out["stopped_because"])
        self.assertEqual([s["status"] for s in out["stages"]], ["STOPPED"])
        self.assertIsNone(out["furthest_stage_done"])

    def test_a_request_without_a_vendor_stops_before_stage_8(self):
        out, _ = u.run_pipeline(self, u.ladder_request(LX), first_stage=8)
        self.assertEqual(out["stages"], [])
        self.assertIn("stage 8", out["stopped_because"])
        self.assertIn("vendor", out["stopped_because"])


if __name__ == "__main__":
    unittest.main()
