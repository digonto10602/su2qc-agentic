"""Unit tests of the milestone-3 parts of engine/pipeline.py and conductor.py (plan 003 steps 3.0a and 3.0c) with fake
stage handlers: the coverage cache, the vendor rule for stages 8..13, the clean stop, ``first_stage``, the statuses
PREPARED and STOPPED, the run folder of a refused run, the ledger record.  The coverage table is generated once."""
import io
import json
import os
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest import mock

from _util import ROOT, tmpdir
import conductor
from engine import coverage, ledger, pipeline, replay, request as R

STAGES = [n for n in range(14) if n != 4]


def ladder(Lx=2, **more):
    return {"lattice": "ladder", "Lx": Lx, "jmax": 0.5, "g2": 4.0, **more}


def handler(stage, status="DONE", why=None):
    return lambda context: {"status": status, "why": why or f"stage {stage} fake", "result": {"stage": stage}}


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # the table comes through the cache: it is built in a child process, so this test process never holds the
        # 800 MiB peak of building it (the runner is the parent of the memory-limited replay tests that follow)
        cls.table = coverage.cached(str(ROOT), cache_dir=str(ROOT / "scratch" / "unit-tests" / "_cache"))["table"]

    def setUp(self):
        self.tmp = tmpdir(self)
        self.cached_calls = []

        def cached(project_root, *, cache_dir, clones=None):
            self.cached_calls.append(cache_dir)
            return {"table": self.table, "key": "ab" * 32, "table_sha256": "0" * 64, "hit": len(self.cached_calls) > 1,
                    "path": "none"}

        for patcher in (mock.patch.object(pipeline.coverage, "cached", cached),
                        mock.patch.dict(pipeline.HANDLERS, {n: handler(n) for n in STAGES}, clear=True)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_pipeline(self, request, **kw):
        return pipeline.run(request, project_root=str(ROOT), runs_dir=str(self.tmp / "runs"),
                            ledger_path=str(self.tmp / "ledger.jsonl"), **kw)

    def statuses(self, out):
        return [(s["stage"], s["status"]) for s in out["stages"]]


class TestCacheUse(Base):
    def test_the_default_cache_is_below_the_runs_folder_and_the_report_says_what_happened(self):
        out = self.run_pipeline(ladder(), stop_after=0)
        self.assertEqual(self.cached_calls, [str(self.tmp / "runs" / "_cache")])
        self.assertEqual(out["coverage_cache"], {"key": "ab" * 32, "hit": False})
        self.assertEqual(self.run_pipeline(ladder(), stop_after=0)["coverage_cache"]["hit"], True)

    def test_a_cache_folder_can_be_named_but_not_outside_the_project(self):
        self.run_pipeline(ladder(), stop_after=0, cache_dir=str(self.tmp / "elsewhere"))
        self.assertEqual(self.cached_calls, [str(self.tmp / "elsewhere")])
        with self.assertRaises(Exception):
            self.run_pipeline(ladder(), stop_after=0, cache_dir="/proc/su2qc-not-ours")
        self.assertEqual(len(self.cached_calls), 1)


class TestVendorRule(Base):
    def test_without_a_vendor_the_run_ends_before_stage_8_and_says_what_to_add(self):
        out = self.run_pipeline(ladder())
        self.assertEqual(self.statuses(out), [(n, "SKIPPED" if n == 4 else "DONE") for n in range(8)])
        self.assertIn("stage 8", out["stopped_because"])
        self.assertIn("vendor", out["stopped_because"])
        self.assertEqual(out["furthest_stage_done"], 7)
        self.assertNotIn("vendor", out["request"])

    def test_with_a_vendor_the_run_goes_to_stage_13(self):
        out = self.run_pipeline(ladder(vendor="ibm"))
        self.assertEqual(self.statuses(out), [(n, "SKIPPED" if n == 4 else "DONE") for n in range(14)])
        self.assertEqual((out["furthest_stage_done"], out["stopped_because"]),
                         (13, "every stage of the pipeline is done"))
        self.assertEqual(out["coverage"]["vendor"], "ibm")

    def test_a_vendor_the_table_does_not_know_stops_at_stage_8_as_not_covered_yet(self):
        out = self.run_pipeline(ladder(vendor="ionq"))
        self.assertEqual(self.statuses(out)[-1], (8, "STOPPED"))
        self.assertIn("not covered yet", out["stopped_because"])
        self.assertEqual(out["furthest_stage_done"], 7)

    def test_quantinuum_is_stopped_by_the_table_at_stage_11(self):
        out = self.run_pipeline(ladder(vendor="quantinuum"))
        self.assertEqual(self.statuses(out)[-1], (11, "STOPPED"))
        self.assertEqual(out["furthest_stage_done"], 10)


class TestCleanStop(Base):
    def test_a_handler_that_stops_with_not_built_adds_the_stage_to_missing(self):
        why = "not built for this case: made-up reason"
        pipeline.HANDLERS[3] = handler(3, "STOPPED", why)
        out = self.run_pipeline(ladder())
        self.assertEqual(self.statuses(out)[-1], (3, "STOPPED"))
        self.assertEqual(out["stopped_because"], f"stage 3 STOPPED: {why}")
        self.assertIn({"stage": 3, "what": why}, out["missing"])
        self.assertEqual(out["furthest_stage_done"], 2)
        self.assertEqual(out["coverage"]["missing"], [m for m in out["missing"] if m["what"] != why])

    def test_a_stop_of_another_kind_is_not_called_missing(self):
        pipeline.HANDLERS[3] = handler(3, "STOPPED", "the owner asked for it")
        out = self.run_pipeline(ladder())
        self.assertNotIn(3, [m["stage"] for m in out["missing"]])

    def test_the_command_line_exit_code_of_a_clean_stop_is_zero_and_of_a_failure_three(self):
        pipeline.HANDLERS[3] = handler(3, "STOPPED", "not built for this case: x")
        self.assertEqual(self.call(ladder())[0], 0)
        pipeline.HANDLERS[3] = handler(3, "FAILED", "a check disagreed")
        self.assertEqual(self.call(ladder())[0], 3)

    def call(self, request, **more):
        path = self.tmp / "request.json"
        path.write_text(json.dumps(request))
        args = SimpleNamespace(request=str(path), runs_dir=str(self.tmp / "runs"), ledger=str(self.tmp / "ledger.jsonl"),
                               stop_after=more.get("stop_after"), first_stage=more.get("first_stage", 0),
                               harness="none", model="none", wait_seconds=0,
                               rebuild=more.get("rebuild", "first_last"), sim_shots=more.get("sim_shots"))
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            code = conductor.command_run(args)
        return code, json.loads(buffer.getvalue())

    def test_the_command_line_passes_first_stage_on(self):
        code, report = self.call(ladder(vendor="ibm"), first_stage=12)
        self.assertEqual((code, [s["stage"] for s in report["stages"]], report["partial"]), (0, [12, 13], True))


class TestPrepared(Base):
    def test_prepared_does_not_end_the_run_and_is_listed(self):
        pipeline.HANDLERS[11] = handler(11, "PREPARED", "prepared, waiting for the owner's signature")
        out = self.run_pipeline(ladder(vendor="ibm"))
        self.assertEqual(dict(self.statuses(out))[11], "PREPARED")
        self.assertEqual((out["furthest_stage_done"], out["prepared_not_run"]), (13, [11]))
        self.assertIn("stored", out["answer"])
        self.assertEqual(self.ledger_record(out)["prepared_not_run"], [11])

    def test_a_run_without_a_prepared_stage_has_none(self):
        out = self.run_pipeline(ladder(vendor="ibm"))
        self.assertEqual(out["prepared_not_run"], [])
        self.assertEqual(out["answer"], "covered")

    def ledger_record(self, out):
        led = ledger.Ledger(str(self.tmp / "ledger.jsonl"))
        led.verify()
        return {e["seq"]: e["record"] for e in led.entries()}[out["ledger_seq"]]


class TestFirstStage(Base):
    def test_a_partial_run_says_so(self):
        out = self.run_pipeline(ladder(vendor="ibm"), first_stage=9, stop_after=12)
        self.assertEqual(self.statuses(out), [(9, "DONE"), (10, "DONE"), (11, "DONE"), (12, "DONE")])
        self.assertEqual((out["partial"], out["first_stage"], out["stages_not_run"]), (True, 9, list(range(9))))
        self.assertIn("partial", out["answer"])
        self.assertTrue(out["answer"].startswith("covered"))
        self.assertEqual(self.ledger_record(out)["first_stage"], 9)

    def test_a_full_run_is_not_partial(self):
        out = self.run_pipeline(ladder(), stop_after=2)
        self.assertEqual((out["partial"], out["first_stage"], out["stages_not_run"]), (False, 0, []))
        self.assertEqual(out["answer"], "covered")

    def test_handlers_of_the_skipped_stages_do_not_run(self):
        calls = []
        for n in STAGES:
            pipeline.HANDLERS[n] = lambda context, n=n: calls.append(n) or {"status": "DONE", "why": "x", "result": n}
        self.run_pipeline(ladder(vendor="ibm"), first_stage=12)
        self.assertEqual(calls, [12, 13])

    def test_first_stage_before_stage_4_is_run_through_it(self):
        out = self.run_pipeline(ladder(), first_stage=3, stop_after=5)
        self.assertEqual(self.statuses(out), [(3, "DONE"), (4, "SKIPPED"), (5, "DONE")])

    def test_bad_first_stages_are_request_errors_and_write_nothing(self):
        for bad in (-1, 14, 4, 1.0, "8", True, None, [8]):
            with self.assertRaises(R.RequestError, msg=repr(bad)):
                self.run_pipeline(ladder(vendor="ibm"), first_stage=bad)
        with self.assertRaises(R.RequestError):
            self.run_pipeline(ladder(vendor="ibm"), first_stage=9, stop_after=8)
        with self.assertRaises(R.RequestError):
            self.run_pipeline(ladder(vendor="ibm", stop_after=5), first_stage=6)
        self.assertFalse((self.tmp / "runs").exists())
        self.assertEqual(self.cached_calls, [])

    def test_the_vendor_rule_holds_for_a_partial_run_too(self):
        out = self.run_pipeline(ladder(), first_stage=8)
        self.assertEqual(out["stages"], [])
        self.assertIn("stage 8", out["stopped_because"])
        self.assertIn("vendor", out["stopped_because"])

    def test_a_first_stage_beyond_what_the_table_allows_is_a_stopped_entry_with_a_reason(self):
        out = self.run_pipeline(ladder(vendor="ionq"), first_stage=9, stop_after=9)
        (entry,) = out["stages"]
        self.assertEqual((entry["stage"], entry["status"]), (9, "STOPPED"))
        self.assertTrue(entry["why"])
        self.assertEqual(out["stopped_because"], entry["why"])

    ledger_record = TestPrepared.ledger_record


class TestRunFolder(Base):
    def test_a_refused_request_inside_a_stage_leaves_no_empty_run_folder(self):
        def refuse(context):
            raise R.RequestError("made-up refusal")

        pipeline.HANDLERS[0] = refuse
        with self.assertRaises(R.RequestError):
            self.run_pipeline(ladder(), stop_after=0)
        runs = self.tmp / "runs"
        self.assertEqual([d.name for d in runs.iterdir() if not d.name.startswith("_")], [])
        self.assertFalse((self.tmp / "ledger.jsonl").exists())

    def test_a_folder_with_content_stays(self):
        def write_then_refuse(context):
            with open(os.path.join(context["run_dir"], "evidence.txt"), "w") as handle:
                handle.write("kept")
            raise R.RequestError("made-up refusal")

        pipeline.HANDLERS[0] = write_then_refuse
        with self.assertRaises(R.RequestError):
            self.run_pipeline(ladder(), stop_after=0)
        (folder,) = [d for d in (self.tmp / "runs").iterdir() if not d.name.startswith("_")]
        self.assertEqual(os.listdir(folder), ["evidence.txt"])

    def test_a_keyboard_interrupt_also_cleans_up(self):
        def stop(context):
            raise KeyboardInterrupt

        pipeline.HANDLERS[0] = stop
        with self.assertRaises(KeyboardInterrupt):
            self.run_pipeline(ladder(), stop_after=0)
        self.assertEqual([d for d in (self.tmp / "runs").iterdir() if not d.name.startswith("_")], [])


class TestLedgerRecord(Base):
    def record(self, request):
        out = self.run_pipeline(request, stop_after=0)
        led = ledger.Ledger(str(self.tmp / "ledger.jsonl"))
        led.verify()
        return out, {e["seq"]: e["record"] for e in led.entries()}[out["ledger_seq"]]

    def test_the_mass_used_and_where_it_came_from(self):
        out, record = self.record(ladder())
        self.assertEqual(record["mass_used"], out["coverage"]["mass"])
        self.assertEqual(record["mass_used"]["source"], "stored")
        out, record = self.record(ladder(m=out["coverage"]["mass"]["value"]))
        self.assertEqual(record["mass_used"]["source"], "request")

    def test_a_plaquette_has_no_mass(self):
        _, record = self.record({"lattice": "plaquette", "jmax": 0.5})
        self.assertIsNone(record["mass_used"])

    def test_the_report_hash_uses_the_public_helper(self):
        out, record = self.record(ladder())
        self.assertEqual(record["outputs"], {"report.json": replay.sha256_file(out["report_path"])})


class TestCheckOptions(Base):
    """Amendment A2 (plan 003 section 3.0): ``rebuild`` and ``sim_shots`` are options of the run, checked first."""

    call = TestCleanStop.call

    def capture(self):
        seen = []
        pipeline.HANDLERS[0] = lambda context: seen.append(dict(context["checks"])) or handler(0)(context)
        return seen

    def test_the_defaults_are_recorded_in_the_context_the_report_and_the_ledger(self):
        seen = self.capture()
        out = self.run_pipeline(ladder(), stop_after=0)
        expected = {"rebuild": "first_last", "sim_shots": pipeline._simulate.PIPELINE_SHOTS}
        self.assertEqual(pipeline.REBUILD_RULES, ("first_last", "all"))
        self.assertEqual((out["checks"], seen), (expected, [expected]))
        self.assertEqual(json.loads(open(out["report_path"]).read())["checks"], expected)
        led = ledger.Ledger(str(self.tmp / "ledger.jsonl"))
        record = {e["seq"]: e["record"] for e in led.entries()}[out["ledger_seq"]]
        self.assertEqual(record["parameters"], expected)

    def test_asked_values_are_used_and_do_not_change_the_request_hash(self):
        base = self.run_pipeline(ladder(), stop_after=0)
        more = self.run_pipeline(ladder(), stop_after=0, rebuild="all", sim_shots=60)
        self.assertEqual(more["checks"], {"rebuild": "all", "sim_shots": 60})
        self.assertEqual(base["request_sha256"], more["request_sha256"])
        self.assertNotIn("checks", more["request"])
        top = pipeline._simulate.MAX_SHOTS
        self.assertEqual(self.run_pipeline(ladder(), stop_after=0, sim_shots=top)["checks"]["sim_shots"], top)
        self.assertEqual(self.run_pipeline(ladder(), stop_after=0, sim_shots=2)["checks"]["sim_shots"], 2)

    def test_bad_values_are_request_errors_before_the_cache_the_folder_or_the_ledger(self):
        top = pipeline._simulate.MAX_SHOTS
        for bad in ("ALL", "", "last", "first_last ", None, 1, True, ["all"]):
            with self.assertRaises(R.RequestError, msg=repr(bad)):
                self.run_pipeline(ladder(vendor="ibm"), rebuild=bad, stop_after=0)
        for bad in (0, 1, 21, -2, 2.0, "20", True, top + 2, top + 1, [20]):
            with self.assertRaises(R.RequestError, msg=repr(bad)):
                self.run_pipeline(ladder(vendor="ibm"), sim_shots=bad, stop_after=0)
        self.assertEqual(self.cached_calls, [])
        self.assertFalse((self.tmp / "runs").exists())
        self.assertFalse((self.tmp / "ledger.jsonl").exists())

    def test_the_options_are_checked_even_when_their_stage_is_not_asked_for(self):
        with self.assertRaises(R.RequestError):
            self.run_pipeline(ladder(vendor="ibm"), sim_shots=3, first_stage=9, stop_after=9)
        self.assertEqual(self.cached_calls, [])

    def test_the_command_line_passes_the_options_on(self):
        seen = self.capture()
        code, report = self.call(ladder(), stop_after=0, rebuild="all", sim_shots=60)
        self.assertEqual((code, report["checks"], seen), (0, {"rebuild": "all", "sim_shots": 60}, [report["checks"]]))

    def test_the_parser_has_the_flags_and_their_defaults(self):
        args = conductor.build_parser().parse_args(["run", "r.json"])
        self.assertEqual((args.rebuild, args.sim_shots), ("first_last", None))
        args = conductor.build_parser().parse_args(["run", "r.json", "--rebuild", "all", "--sim-shots", "60"])
        self.assertEqual((args.rebuild, args.sim_shots), ("all", 60))


class TestEncodingWords(unittest.TestCase):
    def test_an_encoding_a_source_does_not_state_is_said_to_be_not_stated(self):
        stated = "not stated in the family header"
        out = pipeline._encodings({1: {"recommended": "spinnet"}, 3: {"encoding": stated}, 5: {"encoding": stated}})
        self.assertEqual(out["kind"], "unstated")
        self.assertIn(stated, out["note"])
        self.assertIn("is not stated for the circuits fetched at stage 3 and for the gates counted at stage 5",
                      out["note"])
        self.assertNotIn("different", out["note"])
        self.assertNotIn("are in not stated", out["note"])
        one = pipeline._encodings({1: {"recommended": "a"}, 3: {"encoding": "b"}, 5: {"encoding": "not stated"}})
        self.assertIn("is not stated for the gates counted at stage 5, so", one["note"])
        self.assertEqual(pipeline._encodings({1: {"recommended": "a"}, 3: {"encoding": "b"},
                                              5: {"encoding": "c"}})["kind"], "differ")
        self.assertEqual(pipeline._encodings({1: {"recommended": "a"}, 3: {"encoding": "a"},
                                              5: {"encoding": "a"}})["kind"], "same")
        self.assertEqual(pipeline._encodings({1: {"recommended": "a"}})["kind"], "incomplete")



class TestEncodingAnswer(Base):
    def test_the_answer_says_not_stated_when_the_header_does_not_state_the_encoding(self):
        pipeline.HANDLERS[1] = lambda c: {"status": "DONE", "why": "x", "result": {"recommended": "spinnet"}}
        pipeline.HANDLERS[3] = lambda c: {"status": "DONE", "why": "x", "result": {"encoding": "not stated in the family header"}}
        pipeline.HANDLERS[5] = lambda c: {"status": "DONE", "why": "x", "result": {"encoding": "not stated"}}
        out = self.run_pipeline(ladder(), stop_after=5)
        self.assertEqual(out["encodings"]["kind"], "unstated")
        self.assertIn(out["encodings"]["note"], out["answer"])
        self.assertIn("not stated", out["answer"])
        self.assertNotIn("different", out["answer"])


if __name__ == "__main__":
    unittest.main()
