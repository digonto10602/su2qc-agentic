"""M2 acceptance, step 2.1: the request schema and `conductor.py run REQUEST.json` (engine/request.py,
engine/pipeline.py).  Standard library only; no physics environment (every run here stops after stage 3).

Kickoff A: "one command that accepts the physics request and runs the pipeline as far as the request allows";
kickoff C: "For every request, report the furthest stage reached and why it stopped.  For anything not covered,
answer 'not covered yet' and name what is missing."

What a wrong implementation gets wrong here: running stages the coverage table does not allow, a report that does
not round-trip through its file, a request hash that depends on key order, guessing a malformed request.
"""
import json
import subprocess
import unittest

from _m2util import BUSY, CLONE_SKQD, CONDUCTOR, PY, ROOT, api, clone_status, dump, ladder_request, load, sha256_file, tmpdir

BUILT_IN_M2 = (0, 1, 2, 3, 5, 6, 7)          # plan 002 section 3: stages with code in milestone 2 (4 is optional)


def run(test, request, **kw):
    tmp = tmpdir(test)
    before = clone_status()
    out = api("pipeline").run(request, project_root=str(ROOT), runs_dir=str(tmp / "runs"),
                              ledger_path=str(tmp / "ledger.jsonl"), **kw)
    test.assertEqual(clone_status(), before, "the pipeline changed the clone")
    waiting = [s for s in out["stages"] if s["status"] == "WAIT"]
    if waiting:                                  # kickoff rule 5: the shared machine is busy; nothing wrong with the code
        test.fail(f"{BUSY} - wait and run this test again: {waiting[0]['why']}")
    return out, tmp


def coverage_answer(request):
    C = api("coverage")
    return C.lookup(C.generate(str(ROOT)), request)


class TestSchema(unittest.TestCase):
    def test_error_class_is_shared_with_coverage(self):
        self.assertIs(api("request").RequestError, api("coverage").RequestError)

    def test_defaults_are_filled_and_stated(self):
        R = api("request")
        n = R.validate({"lattice": "ladder", "Lx": 2, "jmax": 0.5, "g2": 4.0})
        self.assertEqual(n["boundary"], "open")
        self.assertEqual(n["static_sites"], [])
        self.assertEqual(n["theory"], "kogut-susskind")
        self.assertEqual(n["observable"], "ground_state_energy")
        self.assertEqual((n["lattice"], n["Lx"], n["jmax"], n["g2"]), ("ladder", 2, 0.5, 4.0))
        self.assertIsNot(n, R.validate(n))                               # a new object; validating twice is harmless
        self.assertEqual(R.validate(n), n)

    def test_malformed_request_is_an_error_not_a_guess(self):
        R = api("request")
        good = {"lattice": "ladder", "Lx": 2, "jmax": 0.5, "g2": 4.0}
        for bad in ({}, [], "ladder", {"lattice": "ladder"}, dict(good, Lx="two"), dict(good, Lx=2.0),
                    dict(good, Lx=True), dict(good, jmax="half"), dict(good, g2="4"), dict(good, unknown_field=1),
                    dict(good, static_sites="0,2"), dict(good, static_sites=[0.5]), dict(good, observable=7),
                    dict(good, theory=["kogut-susskind"]), dict(good, stop_after=14), dict(good, stop_after=-1),
                    dict(good, stop_after=2.0), dict(good, stop_after=True), dict(good, g2=float("nan")),
                    {k: v for k, v in good.items() if k != "g2"}):
            with self.assertRaises(R.RequestError, msg=repr(bad)):
                R.validate(bad)

    def test_request_hash_is_canonical(self):
        R = api("request")
        a = {"lattice": "ladder", "Lx": 2, "jmax": 0.5, "g2": 4.0}
        b = {"g2": 4.0, "jmax": 0.5, "Lx": 2, "lattice": "ladder", "boundary": "open", "static_sites": [],
             "theory": "kogut-susskind", "observable": "ground_state_energy"}
        self.assertRegex(R.sha256(a), r"^[0-9a-f]{64}$")
        self.assertEqual(R.sha256(a), R.sha256(b))                       # key order and stated defaults: same request
        self.assertNotEqual(R.sha256(a), R.sha256(dict(a, g2=2.0)))
        self.assertNotEqual(R.sha256(a), R.sha256(dict(a, static_sites=[0, 2])))
        self.assertNotEqual(R.sha256(a), R.sha256(dict(a, Lx=3)))

    def test_request_file_must_be_clean_json(self):
        R = api("request")
        tmp = tmpdir(self)
        good = tmp / "good.json"
        good.write_text('{"lattice": "ladder", "Lx": 2, "jmax": 0.5, "g2": 4.0}')
        self.assertEqual(R.load(str(good))["Lx"], 2)
        cases = {"repeated.json": b'{"lattice": "ladder", "Lx": 2, "Lx": 3, "jmax": 0.5, "g2": 4.0}',
                 "bom.json": b'\xef\xbb\xbf{"lattice": "ladder", "Lx": 2, "jmax": 0.5, "g2": 4.0}',
                 "latin1.json": '{"lattice": "ladder", "Lx": 2, "jmax": 0.5, "g2": 4.0, "observable": "\xe9nergie"}'.encode("latin-1"),
                 "list.json": b'[1, 2]', "broken.json": b'{"lattice": '}
        for name, raw in cases.items():
            (tmp / name).write_bytes(raw)
            with self.assertRaises(R.RequestError, msg=name):
                R.load(str(tmp / name))
        with self.assertRaises((R.RequestError, OSError)):
            R.load(str(tmp / "absent.json"))


class TestRun(unittest.TestCase):
    def test_round_trip_on_2x2(self):
        request = ladder_request(2)
        out, tmp = run(self, request, stop_after=3, harness="none", model="none")
        R = api("request")
        self.assertEqual(out["request"], R.validate(request))
        self.assertEqual(out["request_sha256"], R.sha256(request))
        self.assertEqual((out["answer"], out["covered"]), ("covered", True))
        self.assertEqual([s["stage"] for s in out["stages"]], [0, 1, 2, 3])
        for s in out["stages"]:
            self.assertEqual(s["status"], "DONE", s)
            self.assertIsInstance(s["result"], dict)
        self.assertEqual(out["furthest_stage_done"], 3)
        self.assertIn("stop_after", out["stopped_because"])
        # the report round-trips through its file, and the ledger entry binds request and report
        on_disk = load(out["report_path"])
        self.assertEqual(on_disk, json.loads(json.dumps({k: v for k, v in out.items() if k != "ledger_seq"})))
        self.assertTrue(str(out["report_path"]).startswith(str(tmp)))
        led = api("ledger").Ledger(str(tmp / "ledger.jsonl"))
        led.verify()
        entry = led.entries()[-1]
        self.assertEqual(entry["seq"], out["ledger_seq"])
        rec = entry["record"]
        self.assertEqual(rec["task"], "pipeline.run")
        self.assertEqual(rec["inputs"], {"request": out["request_sha256"]})
        self.assertEqual(rec["outputs"], {"report.json": sha256_file(out["report_path"])})
        self.assertEqual((rec["harness"], rec["model"]), ("none", "none"))
        self.assertEqual(rec["furthest_stage_done"], 3)

    def test_the_coverage_table_decides_how_far_a_request_goes(self):
        request = ladder_request(2)
        cov = coverage_answer(api("request").validate(request))
        out, _ = run(self, request, stop_after=5)
        self.assertEqual(out["coverage"]["furthest_stage"], cov["furthest_stage"])
        self.assertEqual({k: v["state"] for k, v in out["coverage"]["stages"].items()},
                         {k: v["state"] for k, v in cov["stages"].items()})
        by_stage = {s["stage"]: s for s in out["stages"]}
        self.assertEqual(sorted(by_stage), [0, 1, 2, 3, 4, 5])
        self.assertEqual(by_stage[4]["status"], "SKIPPED")              # the model search is optional (kickoff E.6)
        self.assertTrue(by_stage[4]["why"])
        for n in (0, 1, 2, 3, 5):
            self.assertEqual(by_stage[n]["status"], "DONE", n)
            self.assertIn(n, BUILT_IN_M2)

    def test_static_charges_stop_where_the_table_says(self):
        refs = load(CLONE_SKQD / "data" / "references.json")["references"]
        key = next(k for k in refs if k.startswith("2x3+static"))         # premise: a stored static reference
        request = ladder_request(3, g2=refs[key]["g2"], static_sites=[0, 2])
        cov = coverage_answer(api("request").validate(request))
        self.assertEqual(cov["answer"], "covered")
        out, _ = run(self, request)
        self.assertEqual(out["answer"], "covered")
        self.assertEqual(out["coverage"]["furthest_stage"], cov["furthest_stage"])
        done = [s["stage"] for s in out["stages"] if s["status"] in ("DONE", "SKIPPED")]
        self.assertEqual(done, list(range(cov["furthest_stage"] + 1)))    # every allowed stage, and no other
        last = out["stages"][-1]
        self.assertEqual((last["stage"], last["status"]), (cov["furthest_stage"] + 1, "STOPPED"))
        self.assertEqual(last["why"], cov["stages"][str(last["stage"])]["why"])
        self.assertIsNone(last["result"])
        self.assertEqual(out["furthest_stage_done"], cov["furthest_stage"])
        self.assertIn(last["why"], out["stopped_because"])
        self.assertEqual(out["missing"], cov["missing"])

    def test_ladder_at_jmax_one_is_not_covered_yet(self):
        request = ladder_request(2, jmax=1.0)
        cov = coverage_answer(api("request").validate(request))
        self.assertEqual(cov["answer"], "not covered yet")               # premise (milestone 1)
        out, tmp = run(self, request)
        self.assertEqual((out["answer"], out["covered"]), ("not covered yet", False))
        self.assertEqual(out["stages"], [])
        self.assertIsNone(out["furthest_stage_done"])
        self.assertEqual(out["missing"], cov["missing"])
        self.assertTrue(all(m["what"] for m in out["missing"]))
        self.assertTrue(out["stopped_because"])
        self.assertEqual(load(out["report_path"])["answer"], "not covered yet")

    def test_unknown_observable_is_not_covered_yet(self):
        request = ladder_request(2, observable="an_observable_nobody_built")
        out, _ = run(self, request)
        self.assertEqual(out["answer"], "not covered yet")
        self.assertEqual(out["stages"], [])
        self.assertTrue(any("observable" in m["what"] for m in out["missing"]), out["missing"])

    def test_stop_after_in_the_request_and_as_an_argument(self):
        out, _ = run(self, ladder_request(2, stop_after=1))
        self.assertEqual([s["stage"] for s in out["stages"]], [0, 1])
        out, _ = run(self, ladder_request(2, stop_after=2), stop_after=0)   # the smaller one wins
        self.assertEqual([s["stage"] for s in out["stages"]], [0])
        self.assertEqual(out["furthest_stage_done"], 0)


class TestCommandLine(unittest.TestCase):
    def call(self, tmp, request_file, *more):
        return subprocess.run([PY, "-I", "-B", str(CONDUCTOR), "run", str(request_file), "--runs-dir",
                               str(tmp / "runs"), "--ledger", str(tmp / "ledger.jsonl"), *more],
                              capture_output=True, text=True, timeout=300)

    def test_one_command_runs_a_request(self):
        tmp = tmpdir(self)
        before = clone_status()
        dump(ladder_request(2), tmp / "request.json")
        p = self.call(tmp, tmp / "request.json", "--stop-after", "3")
        self.assertEqual(p.returncode, 0, p.stderr)
        out = json.loads(p.stdout)
        self.assertEqual(out["answer"], "covered")
        self.assertEqual(out["furthest_stage_done"], 3)
        self.assertEqual(load(out["report_path"])["request_sha256"], out["request_sha256"])
        self.assertEqual(clone_status(), before)

    def test_exit_codes(self):
        tmp = tmpdir(self)
        dump(dict(ladder_request(2), jmax=1.0), tmp / "not_covered.json")
        p = self.call(tmp, tmp / "not_covered.json")
        self.assertEqual(p.returncode, 1, p.stderr)                      # answered, but "not covered yet"
        self.assertEqual(json.loads(p.stdout)["answer"], "not covered yet")
        dump(dict(ladder_request(2), surprise=1), tmp / "bad.json")
        p = self.call(tmp, tmp / "bad.json")
        self.assertEqual(p.returncode, 2)                                # a malformed request is a tool error
        self.assertIn("RequestError", p.stderr)
        self.assertEqual(p.stdout.strip(), "")


if __name__ == "__main__":
    unittest.main()
