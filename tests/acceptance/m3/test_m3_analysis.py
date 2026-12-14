"""M3 acceptance, step 3.5: stage 12, the analysis of the stored hardware counts is run again and must give the
stored result (engine/stages/analysis.py).  NEEDS THE PHYSICS ENVIRONMENT `coding` (read-only): two registered
gates of milestone 1 are replayed, about 7 s of CPU together (reports/benchmarks/001: 4.4 s and 2.8 s).

Rule (docs/METHODS.md section 18): the counts are files of the clone (the 2x2 run on the IBM device of
2026-10-02 and the earlier dry run); the analysis scripts of the clone are run on them in a scratch copy with
their recorded seeds; the result must be Equal to the stored result file (|a-b| <= 1e-12 or <= 1e-9 relative)
and Exact (every whole number and text equal).  No count is made here and no device is contacted.
"""
import unittest

import _m3util as u
from _m3util import CLONE_SKQD, IBM_COUNTS, load, vendor_request

ANALYSES = {"skqd.gate.CV_2x2_info", "skqd.gate.H0_dryrun"}          # plan 003 row 3.5


class TestStage12(unittest.TestCase):
    def run12(self):
        out, tmp = u.run_pipeline(self, vendor_request("ibm"), first_stage=12, stop_after=12)
        stage = out["stages"][-1]
        self.assertEqual((stage["stage"], stage["status"]), (12, "DONE"), stage["why"])
        return out, tmp, stage["result"]

    def test_stored_analyses_are_reproduced_equal_and_exact(self):
        out, tmp, result = self.run12()
        self.assertEqual({t["task"] for t in result["tasks"]}, ANALYSES)
        records = u.ledger_records(tmp / "ledger.jsonl")
        _, _, tasks = u.registry()
        for t in result["tasks"]:
            self.assertEqual(t["status"], "EQUAL", t)
            record = records[t["ledger_seq"]]
            self.assertEqual(record["request_sha256"], out["request_sha256"])
            self.assertTrue(record["comparisons"])
            for comparison in record["comparisons"]:
                self.assertTrue(comparison["equal"] and comparison["exact"], (t["task"], comparison))
            self.assertEqual(record["seeds"], tasks[t["task"]]["seeds"])
            for output, digest in record["references"].items():      # the reference is the clone's stored file
                self.assertEqual(digest, u.sha256_file(CLONE_SKQD / output), output)

    def test_the_counts_analysed_are_the_stored_device_counts(self):
        _, tmp, result = self.run12()
        source = result["counts_source"]
        files = sorted(IBM_COUNTS.glob("*.json"))
        self.assertEqual((source["kind"], source["path"], source["n_files"]),
                         ("stored", "data/hardware/H0_2x2_ibm_kingston/counts", len(files)))
        session = load(IBM_COUNTS.parent / "session.json")
        self.assertEqual(source["backend"], session["backend"])
        self.assertEqual(source["run_date"], session["created"])
        seq = next(t["ledger_seq"] for t in result["tasks"] if t["task"] == "skqd.gate.CV_2x2_info")
        inputs = u.ledger_records(tmp / "ledger.jsonl")[seq]["inputs"]
        for f in files:                              # every count file was an input, with its hash
            key = f"data/hardware/H0_2x2_ibm_kingston/counts/{f.name}"
            self.assertEqual(inputs[key], u.sha256_file(f), key)
        self.assertFalse([p for p in inputs if "account_check" in p])

    def test_headline_numbers_point_into_the_result_files(self):
        """What stage 13 shows: each headline is {label, file, pointer} and resolves to a number of the stored
        result file (and, being Equal, of the re-run)."""
        _, _, result = self.run12()
        self.assertTrue(result["headlines"])
        for h in result["headlines"]:
            self.assertTrue(h["label"].strip())
            value = u.resolve_pointer(load(CLONE_SKQD / h["file"]), h["pointer"])
            self.assertIsInstance(value, (int, float))
            self.assertNotIsInstance(value, bool)
            self.assertIn(h["file"], {"validation/CV_2x2_info.json", "validation/H0_dryrun.json"})

    def test_quantinuum_has_no_counts(self):
        out, _ = u.run_pipeline(self, vendor_request("quantinuum"), first_stage=12, stop_after=12)
        self.assertEqual([s["status"] for s in out["stages"]], ["STOPPED"])
        self.assertIsNone(out["furthest_stage_done"])


if __name__ == "__main__":
    unittest.main()
