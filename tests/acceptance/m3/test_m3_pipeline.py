"""M3 acceptance, step 3.7: one request, all stages (engine/pipeline.py, conductor.py).

Amended 2026-12-14 (amendment A2 of prompts/003-m3-plan.md).  The first version of
test_ibm_request_from_stage_0_to_13 was killed at the 2-minute CPU limit although every stage ended correctly:
the plan had not said HOW MUCH the pipeline's stages 8 and 10 check, the built code checked everything (all 28 IBM
circuits compiled again, a 200-shot sample), and one run cost about 190 s of CPU.  The limit is not raised.
Amendment A2 states the sizes of the two costly checks as OPTIONS OF THE RUN with small defaults:

 * rebuild = "first_last" (default) | "all": which step circuits stage 8 compiles again - the first and the last
   of the stored set in the order of its index, or every one.
 * sim_shots = 20 (default) | an even whole number up to simulate.MAX_SHOTS: the call size N of the three seeded
   calls of stage 10.

Both are recorded: in the report ("checks"), in the ledger record of the run ("parameters"), in the ledger
records of the two tasks (which circuits, which seed and call size), and on the page.  They are not fields of the
request: the same request with a larger check has the same hash.

Nothing that was checked is dropped.  The full sizes keep their own locked tests, unchanged:
 * all 28 IBM circuits:        test_m3_vendor.TestRebuild.test_ibm_route_reproduces_all_28_stored_circuits
 * all 28 Quantinuum circuits: test_m3_vendor.TestRebuild.test_quantinuum_compile_step_reproduces_every_stored_circuit
 * 200 shots against the stored sample, and the call-size identity at 200 shots:
                               test_m3_sim.TestStoredSample.test_counts_agree_with_the_stored_sample_statistically
and this file checks that the pipeline hands the options on: "all" really compiles every circuit again (shown with
the Quantinuum set, 2 s instead of 75 s; the choice of circuits is one rule for every vendor, tested by itself on
made-up names), and test_m3_sim.TestStage10 runs stage 10 through the pipeline with a call size that is not the
default.

Why 20 shots lose nothing: the stage's own verdict is the call-size identity, a statement about whole numbers
that either holds for every shot or fails.  If the three calls did not share their shots, the two halves would
have to hit the same bit strings by chance; two shots of this circuit give the same string with probability
0.0021 (sum of p^2 over the 8000 stored shots, scratch/planner/m3a2/chance_match.py), so already one differing
shot is seen with probability 0.998, whatever N is.  The comparison with the stored sample, which does need many
shots, was never part of the stage; it is the locked 200-shot test named above.

CPU of test_ibm_request_from_stage_0_to_13 with the defaults, from the per-stage CPU that Builder A measured on
the shared machine (scratch/builder/m3a/stage_times.py) and the planner's Aer probe
(scratch/planner/m3a2/aer_cost_probe2.py): stages 0-7 29 s, stage 8 7-10 s (two circuits), stage 10 30-40 s
(three calls cost about 23 s before the first shot), stages 9, 11, 12, 13 9 s: 75 to 88 s; measured once against
the planner's prototype of the amended interface: 78 s.  It NEEDS THE PHYSICS ENVIRONMENT `coding` (read-only).  The other tests are standard library only, except that the Quantinuum check of
test_check_sizes_are_options_of_the_run_and_are_recorded uses `coding` for about 5 s.

What "all stages" means in milestone 3, and what it does not: the request names the vendor IBM; stage 11 is
PREPARED and REFUSED (no owner signature exists); stages 12 and 13 work on the stored counts of the device run of
2026-10-02 and say so.  Nothing is submitted, no network is used, no long run of plan 001 section 8 is started.
"""
import unittest
from pathlib import Path

import _m3util as u
from _m3util import ROOT, api, ladder_request, load, rel, vendor_request

PIPELINE_SHOTS = 20          # plan 003 section 3.3 (A2): the pipeline's default call size; justified above


def shown_on(page):
    """{(file, pointer): text} of the numbers and of the copied texts of a page that _m3util.check_page read."""
    numbers = {(n["src"], n["ptr"]): n["text"].strip() for n in page.numbers}
    texts = {(q["src"], q["ptr"]): q["text"] for q in page.quotes}
    return numbers, texts


class TestWholePipeline(unittest.TestCase):
    def test_ibm_request_from_stage_0_to_13(self):
        S = api("stages.simulate")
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

        # ---- amendment A2: how much the two costly stages checked, by default, and where that is written
        self.assertEqual(S.PIPELINE_SHOTS, PIPELINE_SHOTS)
        checks = {"rebuild": "first_last", "sim_shots": PIPELINE_SHOTS}
        self.assertEqual(out["checks"], checks)
        self.assertEqual(last["parameters"], checks)
        steps = [c["id"] for c in u.ibm_index()["circuits"] if c["kind"] == "coarse_step"]
        self.assertGreater(len(steps), 2)                             # premise: "first and last" is a real choice
        eight, ten = out["stages"][8], out["stages"][10]
        self.assertEqual((eight["stage"], ten["stage"]), (8, 10))
        rebuild = eight["result"]["rebuild"]
        self.assertEqual(rebuild["ids"], [steps[0], steps[-1]])
        self.assertEqual((rebuild["status"], rebuild["n_compared"], rebuild["n_equal"]), ("EQUAL", 2, 2))
        self.assertEqual(eight["result"]["selection"],
                         {"rule": "first_last", "n_selected": 2, "n_available": len(steps)})
        self.assertIn("first_last", eight["why"])                     # the reason does not read as "all rebuilt"
        self.assertEqual(records[rebuild["ledger_seq"]]["parameters"]["ids"], [steps[0], steps[-1]])
        sample = ten["result"]["sample"]
        self.assertEqual((sample["status"], sample["shots"], sample["identity"]),
                         ("EQUAL", PIPELINE_SHOTS, {"holds": True, "distance": 0}))
        self.assertEqual(records[sample["ledger_seq"]]["parameters"],
                         {"seed": u.stored_aer_sample()["seed_base"], "shots": PIPELINE_SHOTS})
        # ... and the reader of the page sees it: each value is a traced element of the page
        numbers, texts = shown_on(page)
        report = rel(out["report_path"])
        self.assertEqual(texts.get((report, "/checks/rebuild")), "first_last")
        self.assertEqual(numbers.get((report, "/checks/sim_shots")), str(PIPELINE_SHOTS))
        self.assertEqual(numbers.get((report, "/stages/8/result/selection/n_selected")), "2")
        self.assertEqual(numbers.get((report, "/stages/8/result/selection/n_available")), str(len(steps)))
        self.assertEqual(numbers.get((report, "/stages/10/result/sample/shots")), str(PIPELINE_SHOTS))

    def test_check_sizes_are_options_of_the_run_and_are_recorded(self):
        """Amendment A2.  The rule that chooses the circuits, on made-up names; then stage 8 of a Quantinuum request
        through the pipeline with the default and with rebuild="all" (all 28 circuits, about 2 s of CPU each run)."""
        P, V, S = api("pipeline"), api("stages.vendor"), api("stages.simulate")
        self.assertEqual(P.REBUILD_RULES, ("first_last", "all"))
        self.assertEqual(V.select_ids(["a", "b", "c", "d"], "first_last"), ["a", "d"])
        self.assertEqual(V.select_ids(["d", "c", "b", "a"], "first_last"), ["d", "a"])      # the given order, not sorted
        self.assertEqual(V.select_ids(["a", "b"], "first_last"), ["a", "b"])
        self.assertEqual(V.select_ids(["a"], "first_last"), ["a"])                          # one circuit: once
        self.assertEqual(V.select_ids(["b", "c", "a"], "all"), ["b", "c", "a"])
        for ids, rule in (([], "first_last"), ([], "all"), (["a", "b"], "last"), (["a", "b"], None)):
            with self.assertRaises(V.VendorError, msg=repr((ids, rule))):
                V.select_ids(ids, rule)
        self.assertEqual(S.PIPELINE_SHOTS, PIPELINE_SHOTS)
        self.assertLessEqual(S.PIPELINE_SHOTS, S.MAX_SHOTS)

        steps = list(u.quantinuum_index(2)["circuits"])
        self.assertGreater(len(steps), 2)
        self.assertNotEqual(steps, sorted(steps))                     # premise: index order is not alphabetical order
        request = vendor_request("quantinuum")
        cases = (({}, "first_last", [steps[0], steps[-1]], PIPELINE_SHOTS),
                 ({"rebuild": "all", "sim_shots": 60}, "all", steps, 60))
        hashes = []
        for options, rule, ids, shots in cases:
            out, tmp = u.run_pipeline(self, request, first_stage=8, stop_after=8, **options)
            stage = out["stages"][-1]
            self.assertEqual((stage["stage"], stage["status"]), (8, "DONE"), stage["why"])
            checks = {"rebuild": rule, "sim_shots": shots}
            self.assertEqual(out["checks"], checks)
            self.assertEqual(load(out["report_path"])["checks"], checks)
            rebuild = stage["result"]["rebuild"]
            self.assertEqual(rebuild["ids"], ids)
            self.assertEqual((rebuild["status"], rebuild["n_compared"], rebuild["n_equal"]),
                             ("EQUAL", len(ids), len(ids)))
            self.assertEqual(stage["result"]["selection"],
                             {"rule": rule, "n_selected": len(ids), "n_available": len(steps)})
            self.assertIn(rule, stage["why"])
            records = u.ledger_records(tmp / "ledger.jsonl")
            self.assertEqual(records[rebuild["ledger_seq"]]["parameters"]["ids"], ids)
            self.assertEqual(sorted(load(rebuild["output"])["circuits"]), sorted(ids))
            self.assertEqual(records[out["ledger_seq"]]["parameters"], checks)
            for name in ("rebuild", "sim_shots", "checks"):
                self.assertNotIn(name, out["request"])
            hashes.append(out["request_sha256"])
        self.assertEqual(hashes[0], hashes[1])       # a larger check is the same request

    def test_bad_check_sizes_are_refused_before_anything_is_written(self):
        P, R, S = api("pipeline"), api("request"), api("stages.simulate")
        tmp = u.tmpdir(self)
        common = dict(project_root=str(ROOT), runs_dir=str(tmp / "runs"), ledger_path=str(tmp / "ledger.jsonl"))
        for bad in ("ALL", "", "subset", "first_last ", None, 1, True, ["all"]):
            with self.assertRaises(R.RequestError, msg=repr(bad)):
                P.run(vendor_request("quantinuum"), rebuild=bad, first_stage=8, stop_after=8, **common)
        # refused also when stage 10 is not among the stages asked for: the options are checked first, as a whole
        for bad in (0, 1, 21, -2, 2.0, "20", True, S.MAX_SHOTS + 2):
            with self.assertRaises(R.RequestError, msg=repr(bad)):
                P.run(vendor_request("ibm"), sim_shots=bad, first_stage=9, stop_after=9, **common)
        self.assertFalse((tmp / "runs").exists(), "a refused run left files behind")
        self.assertFalse((tmp / "ledger.jsonl").exists(), "a refused run wrote to the ledger")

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
        self.assertEqual(report["checks"], {"rebuild": "first_last", "sim_shots": PIPELINE_SHOTS})   # A2: the defaults
        u.dump(vendor_request("ionq"), path)
        done = u.cli("run", path, "--runs-dir", tmp / "runs", "--ledger", tmp / "ledger.jsonl", "--first-stage", "8",
                     "--stop-after", "8")
        self.assertEqual(done.returncode, 0, done.stderr[-400:])     # a clean stop, not an error
        self.assertIn("not covered yet", u.json.loads(done.stdout)["stopped_because"])
        # ---- amendment A2: the two options on the command line
        u.dump(vendor_request("quantinuum"), path)
        done = u.cli("run", path, "--runs-dir", tmp / "runs", "--ledger", tmp / "ledger.jsonl", "--first-stage", "8",
                     "--stop-after", "8", "--wait-seconds", "0", "--rebuild", "all", "--sim-shots", "60")
        self.assertEqual(done.returncode, 0, done.stderr[-400:])
        report = u.json.loads(done.stdout)
        self.assertEqual(report["checks"], {"rebuild": "all", "sim_shots": 60})
        steps = list(u.quantinuum_index(2)["circuits"])
        self.assertEqual(report["stages"][-1]["result"]["rebuild"]["ids"], steps)
        self.assertEqual(report["stages"][-1]["result"]["rebuild"]["n_equal"], len(steps))
        runs_before = sorted(p.name for p in Path(tmp / "runs").iterdir())
        for flags in (("--rebuild", "some"), ("--sim-shots", "21"), ("--sim-shots", "0")):
            done = u.cli("run", path, "--runs-dir", tmp / "runs", "--ledger", tmp / "ledger.jsonl", "--first-stage",
                         "8", "--stop-after", "8", *flags)
            self.assertEqual(done.returncode, 2, (flags, done.stderr[-200:]))    # a malformed request: exit code 2
        self.assertEqual(sorted(p.name for p in Path(tmp / "runs").iterdir()), runs_before)


if __name__ == "__main__":
    unittest.main()
