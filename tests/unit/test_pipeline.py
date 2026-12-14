"""Unit tests of engine/pipeline.py (plan 002 step 2.1): the stop rules, the report, the ledger record and the exit
codes of ``conductor.py run``, with fake stage handlers (the real ones are built in steps 2.2 to 2.6).  The coverage
table is generated once for the whole class."""
import io
import json
import os
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest import mock

from _util import ROOT, tmpdir
import conductor
from engine import coverage, ledger, pipeline, request as R

CLONE = ROOT / "work" / "su2qc-skqd"


def ladder(Lx, **more):
    return {"lattice": "ladder", "Lx": Lx, "jmax": 0.5, "g2": 4.0, **more}


def done(stage):
    return lambda context: {"status": "DONE", "why": f"stage {stage} fake", "result": {"stage": stage}}


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.table = coverage.generate(str(ROOT))
        cls.stored_g2 = json.loads((CLONE / "data" / "references.json").read_text())["references"]

    def setUp(self):
        self.tmp = tmpdir(self)
        patcher = mock.patch.object(pipeline.coverage, "cached", return_value={
            "table": self.table, "key": "0" * 64, "table_sha256": "0" * 64, "hit": True, "path": "none"})
        patcher.start()
        self.addCleanup(patcher.stop)
        handlers = mock.patch.dict(pipeline.HANDLERS, {n: done(n) for n in (0, 1, 2, 3, 5, 6, 7)}, clear=True)
        handlers.start()
        self.addCleanup(handlers.stop)

    def run_pipeline(self, request, **kw):
        return pipeline.run(request, project_root=str(ROOT), runs_dir=str(self.tmp / "runs"),
                            ledger_path=str(self.tmp / "ledger.jsonl"), **kw)


class TestStopRules(Base):
    def test_every_allowed_stage_runs_and_stage_4_is_skipped(self):
        out = self.run_pipeline(ladder(2))
        status = {s["stage"]: s["status"] for s in out["stages"]}
        far = out["coverage"]["furthest_stage"]
        built = {0, 1, 2, 3, 5, 6, 7}
        expected_last = max(n for n in range(far + 1) if all(m in built or m == 4 for m in range(n + 1)))
        self.assertEqual(sorted(status), list(range(expected_last + 1)))
        self.assertEqual(status[4], "SKIPPED")
        self.assertTrue(all(status[n] == "DONE" for n in status if n != 4))
        self.assertEqual(out["furthest_stage_done"], expected_last)
        self.assertEqual(expected_last, 7)
        self.assertIn("stage 8", out["stopped_because"])
        self.assertIn("vendor", out["stopped_because"])             # stages 8..13 need the request field vendor

    def test_stop_after_is_the_smaller_of_argument_and_request(self):
        for request, argument, last in ((ladder(2, stop_after=1), None, 1), (ladder(2, stop_after=2), 0, 0),
                                        (ladder(2), 3, 3), (ladder(2, stop_after=1), 6, 1)):
            out = self.run_pipeline(request, stop_after=argument)
            self.assertEqual([s["stage"] for s in out["stages"]], list(range(last + 1)), (request, argument))
            self.assertIn("stop_after", out["stopped_because"])
            self.assertEqual(out["furthest_stage_done"], last)

    def test_a_stage_the_table_does_not_allow_is_a_stopped_entry_and_the_last(self):
        key = next(k for k in self.stored_g2 if k.startswith("2x3+static"))
        out = self.run_pipeline(ladder(3, g2=self.stored_g2[key]["g2"], static_sites=[0, 2]))
        far = out["coverage"]["furthest_stage"]
        self.assertLess(far, 7)
        last = out["stages"][-1]
        self.assertEqual((last["stage"], last["status"], last["result"]), (far + 1, "STOPPED", None))
        self.assertEqual(last["why"], out["coverage"]["stages"][str(far + 1)]["why"])
        self.assertIn(last["why"], out["stopped_because"])
        self.assertEqual([s["stage"] for s in out["stages"][:-1]], list(range(far + 1)))
        self.assertEqual(out["furthest_stage_done"], far)

    def test_a_stage_without_code_stops_the_run_without_an_entry(self):
        with mock.patch.dict(pipeline.HANDLERS, {}, clear=False):
            del pipeline.HANDLERS[2]
            out = self.run_pipeline(ladder(2))
        self.assertEqual([s["stage"] for s in out["stages"]], [0, 1])
        self.assertIn("stage 2 is not built", out["stopped_because"])
        self.assertEqual(out["furthest_stage_done"], 1)

    def test_nothing_runs_for_a_request_that_is_not_covered(self):
        calls = []
        with mock.patch.dict(pipeline.HANDLERS, {0: lambda c: calls.append(1)}):
            out = self.run_pipeline(ladder(2, jmax=1.0))
        self.assertEqual((out["covered"], out["stages"], out["furthest_stage_done"], calls), (False, [], None, []))
        self.assertTrue(out["stopped_because"])

    def test_a_failing_stage_is_reported_and_ends_the_run(self):
        def boom(context):
            raise RuntimeError("boom")
        with mock.patch.dict(pipeline.HANDLERS, {2: boom}):
            out = self.run_pipeline(ladder(2))
        last = out["stages"][-1]
        self.assertEqual((last["stage"], last["status"], last["why"], last["result"]), (2, "FAILED", "RuntimeError: boom", None))
        self.assertEqual(out["furthest_stage_done"], 1)
        self.assertIn("stage 2 FAILED", out["stopped_because"])

    def test_a_waiting_stage_ends_the_run(self):
        wait = lambda context: {"status": "WAIT", "why": "MACHINE BUSY: no idle core", "result": None}
        with mock.patch.dict(pipeline.HANDLERS, {0: wait}):
            out = self.run_pipeline(ladder(2))
        self.assertEqual([(s["stage"], s["status"]) for s in out["stages"]], [(0, "WAIT")])
        self.assertIsNone(out["furthest_stage_done"])

    def test_handlers_see_the_context_and_earlier_results(self):
        seen = {}

        def probe(context):
            seen.update(results=dict(context["results"]), keys=sorted(context), request=context["request"])
            return {"status": "DONE", "why": "probe", "result": {"ok": True}}
        with mock.patch.dict(pipeline.HANDLERS, {2: probe}):
            self.run_pipeline(ladder(2), stop_after=2)
        self.assertEqual(seen["results"], {0: {"stage": 0}, 1: {"stage": 1}})
        self.assertEqual(seen["request"], R.validate(ladder(2)))
        for key in ("project_root", "run_dir", "ledger_path", "coverage", "resources", "wait_seconds", "clones"):
            self.assertIn(key, seen["keys"])

    def test_register_follows_the_handler_table(self):
        before = dict(pipeline.HANDLERS)
        try:
            pipeline.register(7, done(7))
            self.assertEqual(pipeline.STAGES_BUILT, pipeline.built_stages())
            self.assertIn(7, pipeline.STAGES_BUILT)
            for bad in (4, -1, 14, "0"):
                with self.assertRaises(ValueError):
                    pipeline.register(bad, done(0))
        finally:
            pipeline.HANDLERS.clear()
            pipeline.HANDLERS.update(before)
            pipeline.STAGES_BUILT = pipeline.built_stages()

    def test_a_bad_stop_after_argument_is_a_request_error(self):
        for bad in (14, -1, True, 2.0):
            with self.assertRaises(R.RequestError, msg=repr(bad)):
                self.run_pipeline(ladder(2), stop_after=bad)


class TestReportAndLedger(Base):
    def test_report_file_is_the_returned_dictionary_and_the_ledger_binds_it(self):
        out = self.run_pipeline(ladder(2), stop_after=3, harness="unit", model="m")
        with open(out["report_path"], "rb") as handle:
            raw = handle.read()
        on_disk = json.loads(raw)
        self.assertEqual(on_disk, json.loads(json.dumps({k: v for k, v in out.items() if k != "ledger_seq"})))
        self.assertTrue(out["report_path"].startswith(str(self.tmp / "runs")))
        self.assertTrue(os.path.samefile(os.path.dirname(out["report_path"]), out["run_dir"]))
        led = ledger.Ledger(str(self.tmp / "ledger.jsonl"))
        led.verify()
        entry = led.entries()[-1]
        rec = entry["record"]
        self.assertEqual((entry["seq"], rec["task"]), (out["ledger_seq"], "pipeline.run"))
        self.assertEqual(rec["inputs"], {"request": out["request_sha256"]})
        import hashlib
        self.assertEqual(rec["outputs"], {"report.json": hashlib.sha256(raw).hexdigest()})
        self.assertEqual((rec["harness"], rec["model"], rec["furthest_stage_done"]), ("unit", "m", 3))
        self.assertEqual(sorted(rec["conductor"]), ["commit", "dirty"])
        self.assertEqual(rec["commit"], rec["conductor"]["commit"])
        self.assertNotIn(str(ROOT), json.dumps(rec))

    def test_every_call_makes_a_new_run_folder_and_one_ledger_entry(self):
        a = self.run_pipeline(ladder(2), stop_after=0)
        b = self.run_pipeline(ladder(2), stop_after=0)
        self.assertNotEqual(a["run_dir"], b["run_dir"])
        self.assertEqual(a["request_sha256"], b["request_sha256"])
        self.assertEqual((a["ledger_seq"], b["ledger_seq"]), (0, 1))

    def test_a_malformed_request_writes_nothing(self):
        with self.assertRaises(R.RequestError):
            self.run_pipeline(dict(ladder(2), surprise=1))
        self.assertFalse((self.tmp / "runs").exists())
        self.assertFalse((self.tmp / "ledger.jsonl").exists())

    def test_a_run_folder_outside_the_project_is_refused(self):
        with self.assertRaises(Exception):
            pipeline.run(ladder(2), project_root=str(ROOT), runs_dir="/tmp/su2qc-agentic-not-ours",
                         ledger_path=str(self.tmp / "ledger.jsonl"))
        self.assertFalse(os.path.exists("/tmp/su2qc-agentic-not-ours"))


class TestCommandExitCodes(Base):
    def call(self, request, **more):
        path = self.tmp / "request.json"
        path.write_text(json.dumps(request))
        args = SimpleNamespace(request=str(path), runs_dir=str(self.tmp / "runs"), ledger=str(self.tmp / "ledger.jsonl"),
                               stop_after=more.get("stop_after"), first_stage=more.get("first_stage", 0), harness="none",
                               model="none", wait_seconds=0, rebuild="first_last", sim_shots=None)
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            code = conductor.command_run(args)
        return code, json.loads(buffer.getvalue())

    def test_codes(self):
        self.assertEqual(self.call(ladder(2), stop_after=1)[0], 0)
        self.assertEqual(self.call(ladder(2, jmax=1.0))[0], 1)
        with mock.patch.dict(pipeline.HANDLERS, {1: lambda c: {"status": "WAIT", "why": "MACHINE BUSY", "result": None}}):
            self.assertEqual(self.call(ladder(2))[0], 3)
        with mock.patch.dict(pipeline.HANDLERS, {1: lambda c: 1 / 0}):
            code, out = self.call(ladder(2))
        self.assertEqual((code, out["stages"][-1]["status"]), (3, "FAILED"))

    def test_a_malformed_request_file_is_an_error_and_prints_nothing(self):
        path = self.tmp / "bad.json"
        path.write_text(json.dumps(dict(ladder(2), surprise=1)))
        args = SimpleNamespace(request=str(path), runs_dir=str(self.tmp / "runs"), ledger=str(self.tmp / "ledger.jsonl"),
                               stop_after=None, first_stage=0, harness="none", model="none", wait_seconds=0,
                               rebuild="first_last", sim_shots=None)
        buffer = io.StringIO()
        with redirect_stdout(buffer), self.assertRaises(R.RequestError):
            conductor.command_run(args)
        self.assertEqual(buffer.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
