"""M3 acceptance, step 3.3: stage 10, the noisy simulation with seeds and a fixed call size
(engine/stages/simulate.py).  NEEDS THE PHYSICS ENVIRONMENT `coding` (read-only); CPU only, one thread.

The simulation is the sampling path of scripts/gate_H0_model.py of the clone: the first step circuit of the 2x2
set on the Aer simulator with the noise of the stored calibration record.  One task makes three calls: the whole
sample (seed s, N shots) and its two halves (seed s, N/2 shots; seed s + N/2, N/2 shots).

Rules tested (docs/METHODS.md section 16):
 * EXACT on one machine: the same seed and call size give the same counts, whole number for whole number.
 * CALL-SIZE IDENTITY: counts(s, N) = counts(s, N/2) + counts(s + N/2, N/2).  Aer gives shot j of a call the
   seed (seed of the call + j); this is observed (planner probes of 2026-12-14: 200 + 200 = 400 shots exactly),
   not documented by Aer, which is why it is tested and why the call size is part of the record.
 * NEIGHBOURING SEEDS share all shots but one: the count tables of seeds s and s + 1 differ by at most one shot
   moved (distance <= 2).
 * ACROSS MACHINES the counts are NOT bit-identical (measured: about 4 % of the shots differ between this desktop
   and the stored laptop sample), so the comparison with the stored sample is a statistical one, stated below.

Cost (corrected 2026-12-14, amendment A2 of prompts/003-m3-plan.md; the first version of this file said
"5.5 s + 0.065 s per shot", which left out the cost of setting up each of the three calls): one task costs about
23 s + 0.05 s per shot drawn of CPU, and 2 N shots are drawn (N for the whole call, N/2 for each half).  Each call
builds the simulator from the calibration record (2.8 s) and prepares the noisy circuit (4.8 s) before its first
shot.  Planner probe scratch/planner/m3a2/aer_cost_probe.py on a core whose twin was busy; on the shared machine
Builder A's runs were up to 1.5 times slower.  Peak memory of the child 825 MiB at N = 20, 880 to 920 MiB at
N = 200.

Amendment A2 changes two things here and loosens nothing: (1) TestStage10.test_ibm_request passes sim_shots =
N_SMALL to the pipeline (whose default became 20, tested in test_m3_pipeline) and checks that this call size
reached the task and the ledger; (2) the 200-shot test now also asserts the call-size identity at 200 shots,
so that the identity stays locked at the larger size when the pipeline's default sample is small.
"""
import unittest
from collections import Counter

import _m3util as u
from _m3util import CLONE_SKQD, api, load, m2, sha256_file, tmpdir, vendor_request

N_SMALL = 60          # exactness and identity: any N tests the logic; one task at 60 costs about 30 s of CPU
N_STAT = 200          # comparison with the stored sample: see TestStoredSample


def sample(test, shots, **kw):
    tmp = tmpdir(test)
    _, envs, _ = u.registry()
    out = api("stages.simulate").sample_check(shots=shots, project_root=str(u.ROOT), environments=envs,
                                               runs_dir=str(tmp / "runs"), ledger_path=str(tmp / "ledger.jsonl"), **kw)
    m2.not_busy(test, out)
    test.assertNotEqual(out["status"], "REFUSED", out.get("reason"))
    return out, load(out["output"]), tmp


def counts(call):
    return Counter({key: int(n) for key, n in call["counts"].items()})


class TestSeedsAndCallSize(unittest.TestCase):
    def test_same_seed_same_counts_and_the_halves_add_up(self):
        stored = u.stored_aer_sample()
        out, doc, tmp = sample(self, N_SMALL)
        whole, first, second = doc["calls"]
        seed = stored["seed_base"]
        self.assertEqual((out["seed"], out["shots"], doc["seed"], doc["shots"]), (seed, N_SMALL, seed, N_SMALL))
        self.assertEqual([(c["seed_simulator"], c["shots"]) for c in doc["calls"]],
                         [(seed, N_SMALL), (seed, N_SMALL // 2), (seed + N_SMALL // 2, N_SMALL // 2)])
        for call in doc["calls"]:
            self.assertEqual(sum(counts(call).values()), call["shots"])
        self.assertEqual(counts(first) + counts(second), counts(whole))          # the identity, computed here
        self.assertNotEqual(counts(first), counts(second))                       # different shots, different table
        self.assertEqual((out["status"], out["identity"]), ("EQUAL", {"holds": True, "distance": 0}))
        again, doc2, _ = sample(self, N_SMALL)
        self.assertEqual(doc2["calls"], doc["calls"])                            # Exact: every count equal
        self.assertEqual(again["status"], "EQUAL")
        self.assertEqual((doc["device"], doc["threads"]), ("CPU", 1))
        record = u.ledger_records(tmp / "ledger.jsonl")[out["ledger_seq"]]
        self.assertEqual(record["parameters"], {"seed": seed, "shots": N_SMALL})
        self.assertIn(stored["record"], record["inputs"])
        self.assertEqual(record["inputs"][stored["record"]], sha256_file(CLONE_SKQD / stored["record"]))

    def test_neighbouring_seed_moves_at_most_one_shot(self):
        seed = u.stored_aer_sample()["seed_base"]
        _, a, _ = sample(self, N_SMALL, seed=seed)
        _, b, _ = sample(self, N_SMALL, seed=seed + 1)
        self.assertLessEqual(u.counter_distance(counts(a["calls"][0]), counts(b["calls"][0])), 2)
        self.assertGreaterEqual(u.counter_overlap(counts(a["calls"][0]), counts(b["calls"][0])), N_SMALL - 1)
        self.assertEqual(b["calls"][0]["seed_simulator"], seed + 1)

    def test_identity_rule_itself(self):
        S = api("stages.simulate")
        whole = {"00": 3, "01": 2, "11": 1}
        self.assertEqual(S.split_identity(whole, [{"00": 1, "01": 2}, {"00": 2, "11": 1}]), {"holds": True, "distance": 0})
        self.assertEqual(S.split_identity(whole, [{"00": 1, "01": 2}, {"00": 2, "10": 1}]), {"holds": False, "distance": 2})
        self.assertEqual(S.split_identity(whole, [{"00": 1, "01": 2}, {"00": 1, "11": 1}]), {"holds": False, "distance": 1})

    def test_odd_or_tiny_call_sizes_are_refused(self):
        S = api("stages.simulate")
        _, envs, _ = u.registry()
        tmp = tmpdir(self)
        for shots in (0, 1, 61, -2, 2.0, "60", True, S.MAX_SHOTS + 2):
            with self.assertRaises(ValueError, msg=repr(shots)):
                S.sample_check(shots=shots, project_root=str(u.ROOT), environments=envs, runs_dir=str(tmp / "runs"),
                               ledger_path=str(tmp / "ledger.jsonl"))


class TestStoredSample(unittest.TestCase):
    def test_settings_equal_the_stored_sample(self):
        stored = u.stored_aer_sample()
        _, doc, _ = sample(self, N_SMALL)
        for key in ("circuit", "record", "record_fingerprint", "seed_transpiler", "backend_from_record", "schedule"):
            self.assertEqual(doc[key], stored[key], key)

    def test_counts_agree_with_the_stored_sample_statistically(self):
        """The stored sample (2000 shots, seed 11, made on the laptop) and N_STAT shots at the same seed here.
        Shared shots = sum over keys of the smaller count.  Bound: at least 0.8 * N_STAT.
        Why 0.8: if the two machines draw the same shots except a fraction e, the shared number is about
        (1 - e) N; measured e = 0.04 (8 of 200, 15 of 400, 2 of 60), so 0.8 N lies 11 standard deviations
        (sqrt(N e (1 - e)) = 2.8 shots) below the expectation 192.  Two independent samples of this circuit
        share 115, 117 and 132 of 200 shots (the three other stored chunks, measured; binomial standard deviation
        about 7), so 0.8 N = 160 lies 4 standard deviations above the largest of them.  The bound separates
        "same simulation" from "another simulation" from both sides; it is not tuned to pass."""
        stored = u.stored_aer_sample()
        out, doc, _ = sample(self, N_STAT)
        whole, first, second = doc["calls"]
        self.assertEqual(counts(first) + counts(second), counts(whole))          # A2: the identity at 200 shots too
        self.assertEqual((out["status"], out["shots"], out["identity"]), ("EQUAL", N_STAT, {"holds": True, "distance": 0}))
        mine = counts(whole)
        shared = u.counter_overlap(mine, Counter(stored["counts"]))
        self.assertGreaterEqual(shared, 0.8 * N_STAT, shared)
        others = [u.counter_overlap(mine, Counter(u.stored_aer_sample(chunk)["counts"])) for chunk in (1, 2, 3)]
        self.assertGreater(shared, max(others), (shared, others))    # the same seed is closer than any other seed


class TestStage10(unittest.TestCase):
    def test_ibm_request(self):
        out, tmp = u.run_pipeline(self, vendor_request("ibm"), first_stage=9, stop_after=10, sim_shots=N_SMALL)
        nine, ten = out["stages"]
        self.assertEqual([(s["stage"], s["status"]) for s in out["stages"]], [(9, "DONE"), (10, "DONE")], ten["why"])
        result = ten["result"]
        self.assertEqual(result["noise_file"], {"path": nine["result"]["path"], "sha256": nine["result"]["sha256"]})
        self.assertEqual([t["status"] for t in result["tasks"]], ["EQUAL"] * len(result["tasks"]))
        self.assertIn("skqd.gate.H0_model", [t["task"] for t in result["tasks"]])
        self.assertEqual((result["sample"]["status"], result["sample"]["identity"]["holds"]), ("EQUAL", True))
        noise = load(nine["result"]["path"])
        record = u.ledger_records(tmp / "ledger.jsonl")[result["sample"]["ledger_seq"]]
        for frozen in noise["simulation_records"]:   # the simulation read the record the noise file froze
            self.assertEqual(record["inputs"][frozen["path"]], frozen["sha256"])
        self.assertEqual(record["request_sha256"], out["request_sha256"])
        # A2: the call size asked of the pipeline is the one the task ran with, and it is written down
        self.assertEqual(out["checks"]["sim_shots"], N_SMALL)
        self.assertEqual(result["sample"]["shots"], N_SMALL)
        self.assertEqual(record["parameters"], {"seed": u.stored_aer_sample()["seed_base"], "shots": N_SMALL})
        self.assertEqual(u.ledger_records(tmp / "ledger.jsonl")[out["ledger_seq"]]["parameters"]["sim_shots"], N_SMALL)

    def test_quantinuum_request_stops_cleanly(self):
        out, _ = u.run_pipeline(self, vendor_request("quantinuum"), first_stage=9, stop_after=10)
        self.assertEqual([(s["stage"], s["status"]) for s in out["stages"]], [(9, "DONE"), (10, "STOPPED")])
        self.assertIn("not built for this case", out["stages"][-1]["why"])


if __name__ == "__main__":
    unittest.main()
