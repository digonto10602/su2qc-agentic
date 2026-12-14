"""M3 acceptance, step 3.7: one request, all stages (engine/pipeline.py, conductor.py).

test_ibm_request_from_stage_0_to_13 is the slowest pipeline test of the milestone: about 70 s of CPU in one test
(stages 0-7 35 s as in milestone 2; stage 8 one IBM circuit 7 s; stage 10 14 s at 60 shots; stage 12 7 s; the
rest below 1 s - planner estimate from the measured parts, reports/research/004).  It NEEDS THE PHYSICS
ENVIRONMENT `coding` (read-only).  The other tests are standard library only.

What "all stages" means in milestone 3, and what it does not: the request names the vendor IBM; stage 11 is
PREPARED and REFUSED (no owner signature exists); stages 12 and 13 work on the stored counts of the device run of
2026-10-02 and say so.  Nothing is submitted, no network is used, no long run of plan 001 section 8 is started.
"""
import unittest

import _m3util as u
from _m3util import ROOT, api, ladder_request, vendor_request


class TestWholePipeline(unittest.TestCase):
    def test_ibm_request_from_stage_0_to_13(self):
        tmp0 = u.tmpdir(self)
        (tmp0 / "approvals").mkdir()
        (tmp0 / "allowed_signers").write_text("")
        out, tmp = u.run_pipeline(self, vendor_request("ibm"), approvals_dir=str(tmp0 / "approvals"),
                                  allowed_signers=str(tmp0 / "allowed_signers"))
        statuses = {s["stage"]: s["status"] for s in out["stages"]}
        expected = {n: "DONE" for n in range(14)}
        expected.update({4: "SKIPPED", 11: "PREPARED"})
        self.assertEqual(statuses, expected, out["stopped_because"])
        self.assertEqual((out["furthest_stage_done"], out["prepared_not_run"], out["partial"], out["first_stage"]),
                         (13, [11], False, 0))
        self.assertEqual(out["coverage"]["furthest_stage"], 13)
        self.assertEqual(out["coverage"]["stages"]["13"]["state"], "runnable")
        self.assertEqual(out["coverage"]["vendor"], "ibm")
        page, problems = u.check_page(out["stages"][-1]["result"]["path"])
        self.assertEqual(problems, [])
        self.assertEqual({f"stage-{n}" for n in range(14)} - page.ids, set())
        records = u.ledger_records(tmp / "ledger.jsonl")
        mine = [r for r in records.values() if r.get("request_sha256") == out["request_sha256"]]
        self.assertGreaterEqual(len(mine), 8)        # L2, E2, CS, E3, rebuild, H0_model, sample, 2 analyses, dry run, run
        self.assertFalse([r for r in mine if r.get("status") in ("DIFFERENT", "FAILED")])
        self.assertEqual([r["task"] for r in mine if r.get("status") == "REFUSED"],
                         [out["stages"][11]["result"]["task"]["task"]])
        last = records[out["ledger_seq"]]
        self.assertEqual((last["task"], last["furthest_stage_done"]), ("pipeline.run", 13))
        self.assertEqual(last["prepared_not_run"], [11])

    def test_request_without_a_vendor_ends_as_in_milestone_2_and_says_what_to_add(self):
        P = api("pipeline")
        self.assertEqual(P.built_stages(), tuple(n for n in range(14) if n != P.OPTIONAL_STAGE))
        out, _ = u.run_pipeline(self, ladder_request(2), stop_after=5)
        self.assertEqual(out["partial"], False)
        self.assertNotIn("vendor", out["request"])
        self.assertEqual(out["coverage"]["furthest_stage"], 13)      # stage 13 is made at request time now

    def test_first_stage_rules(self):
        P, R = api("pipeline"), api("request")
        tmp = u.tmpdir(self)
        common = dict(project_root=str(ROOT), runs_dir=str(tmp / "runs"), ledger_path=str(tmp / "ledger.jsonl"))
        for bad in (-1, 14, 4, 1.0, "8", True):      # stage 4 has no code; text and decimals are not stage numbers
            with self.assertRaises(R.RequestError, msg=repr(bad)):
                P.run(vendor_request("ibm"), first_stage=bad, **common)
        with self.assertRaises(R.RequestError):
            P.run(vendor_request("ibm"), first_stage=9, stop_after=8, **common)
        out, _ = u.run_pipeline(self, vendor_request("ibm"), first_stage=13, stop_after=13)
        self.assertEqual((out["partial"], out["first_stage"], out["stages_not_run"]), (True, 13, list(range(13))))
        self.assertIn("partial", out["answer"])
        self.assertEqual(u.check_page(out["stages"][-1]["result"]["path"])[1], [])

    def test_command_line(self):
        tmp = u.tmpdir(self)
        path = tmp / "request.json"
        u.dump(vendor_request("ibm"), path)
        done = u.cli("run", path, "--runs-dir", tmp / "runs", "--ledger", tmp / "ledger.jsonl", "--first-stage", "9",
                     "--stop-after", "9", "--wait-seconds", "0")
        self.assertEqual(done.returncode, 0, done.stderr[-400:])
        report = u.json.loads(done.stdout)
        self.assertEqual([(s["stage"], s["status"]) for s in report["stages"]], [(9, "DONE")])
        u.dump(vendor_request("ionq"), path)
        done = u.cli("run", path, "--runs-dir", tmp / "runs", "--ledger", tmp / "ledger.jsonl", "--first-stage", "8",
                     "--stop-after", "8")
        self.assertEqual(done.returncode, 0, done.stderr[-400:])     # a clean stop, not an error
        self.assertIn("not covered yet", u.json.loads(done.stdout)["stopped_because"])


if __name__ == "__main__":
    unittest.main()
