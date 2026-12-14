"""M3 acceptance, step 3.0: the fixes queued by audit 003 and tester report 020 before any new stage is built
(prompts/003-m3-plan.md section 5, rows 3.0a-3.0e).  Standard library only, except TestStage6Verdicts, which
replays gate L2 once in the read-only `coding` environment (about 5 s of CPU).

What is tested: (a) the request - numbers are stored as decimal numbers so that 1 and 1.0 are one request, values
outside the physics are errors (exit code 2), the new optional field `vendor`; (b) a stage the coverage table
allows but for which no code exists for the case STOPS ("not built for this case"), it does not FAIL (audit N2,
tester 020 N3); (c) the report names the encoding that was recommended, fetched and counted (N1) and the mass
that was used (N3); (d) stage 6 reads the verdict of every stored verification file (N5); (e) a task may not set
variables that change where Python finds code (R2b); (f) no empty run folder is left behind.
"""
import copy
import json
import math
import os
import unittest

import _m3util as u
from _m3util import ROOT, api, ladder_request, load, load_gz, m2, run_pipeline, tmpdir, vendor_request

PLAQUETTE = {"lattice": "plaquette", "jmax": 0.5}


def stored_mass():
    """The mass of the stored 2x2 circuits, read from a family header (as _m2util.stored_g2 reads the coupling)."""
    return next(h["m"] for h in (load_gz(f) for f in m2.family_files()) if h.get("lattice") == "2x2" and "m" in h)


class TestRequestNumbers(unittest.TestCase):
    def test_whole_numbers_and_decimal_numbers_are_one_request(self):
        R = api("request")
        g2 = m2.stored_g2()
        self.assertEqual(g2, int(g2), "premise: the stored coupling is a whole number")
        as_int = ladder_request(2, g2=int(g2), m=int(math.floor(stored_mass())))
        as_float = ladder_request(2, g2=float(g2), m=float(math.floor(stored_mass())))
        v = R.validate(as_int)
        for field in ("jmax", "g2", "m"):
            self.assertIs(type(v[field]), float, field)
        self.assertIs(type(v["Lx"]), int)
        self.assertEqual(R.sha256(as_int), R.sha256(as_float))
        one, one_point = dict(PLAQUETTE, jmax=1), dict(PLAQUETTE, jmax=1.0)
        self.assertEqual(R.sha256(one), R.sha256(one_point))
        S = api("stages.survey")
        self.assertEqual(S.case_id(R.validate(one)), S.case_id(R.validate(one_point)))      # audit N7

    def test_minus_zero_is_zero(self):
        R = api("request")
        v = R.validate(ladder_request(2, m=-0.0))
        self.assertEqual(math.copysign(1.0, v["m"]), 1.0)
        self.assertEqual(R.sha256(ladder_request(2, m=-0.0)), R.sha256(ladder_request(2, m=0.0)))

    def test_values_outside_the_physics_are_errors(self):
        R = api("request")
        bad = [ladder_request(0), ladder_request(-1), ladder_request(2, g2=0.0), ladder_request(2, g2=-m2.stored_g2())]
        bad += [dict(PLAQUETTE, jmax=j) for j in (-0.5, 0.25, 0, 0.75, float("inf"))]
        bad += [dict(ladder_request(2), jmax=j) for j in (-0.5, 0.25)]
        for request in bad:
            with self.assertRaises(R.RequestError, msg=repr(request)):
                R.validate(request)
        R.validate(ladder_request(1))                # a 2x1 ladder is a well-formed request: "not covered yet"
        R.validate(dict(PLAQUETTE, jmax=1.5))        # a positive multiple of 1/2

    def test_command_line_exit_codes(self):
        tmp = tmpdir(self)
        for name, request in (("lx0", ladder_request(0)), ("jquarter", dict(PLAQUETTE, jmax=0.25)),
                              ("jneg", dict(PLAQUETTE, jmax=-0.5))):
            path = tmp / f"{name}.json"
            path.write_text(json.dumps(request))
            for command in (("lookup", path), ("run", path, "--runs-dir", tmp / "runs", "--ledger", tmp / "led.jsonl",
                                               "--stop-after", "0")):
                done = u.cli(*command)
                self.assertEqual(done.returncode, 2, (name, command[0], done.stderr[-300:]))
        self.assertFalse((tmp / "runs").exists() and os.listdir(tmp / "runs"), "a refused request left a run folder")
        self.assertFalse((tmp / "led.jsonl").exists() and (tmp / "led.jsonl").read_text().strip())
        path = tmp / "lx1.json"
        path.write_text(json.dumps(ladder_request(1)))
        self.assertEqual(u.cli("lookup", path).returncode, 1)        # locked in milestone 1: not covered yet


class TestVendorField(unittest.TestCase):
    def test_vendor_is_optional_text_without_a_default(self):
        R = api("request")
        self.assertNotIn("vendor", R.validate(ladder_request(2)))
        for vendor in R.VENDORS:
            self.assertEqual(R.validate(vendor_request(vendor))["vendor"], vendor)
        self.assertEqual(set(R.VENDORS), set(u.VENDOR_OF_SPEC))
        self.assertNotEqual(R.sha256(vendor_request("ibm")), R.sha256(ladder_request(2)))
        self.assertNotEqual(R.sha256(vendor_request("ibm")), R.sha256(vendor_request("quantinuum")))
        for bad in ("", 3, None, ["ibm"], "IBM ", True):
            with self.assertRaises(R.RequestError, msg=repr(bad)):
                R.validate(vendor_request(bad))

    def test_a_vendor_nobody_stored_circuits_for_is_not_covered_yet(self):
        R = api("request")
        R.validate(vendor_request("some-other-vendor"))              # well formed; the table decides
        out, _ = run_pipeline(self, vendor_request("some-other-vendor"), stop_after=0)
        self.assertEqual(out["coverage"]["stages"]["8"]["state"], "missing")
        self.assertIn("not covered yet", out["coverage"]["stages"]["8"]["why"])
        self.assertLess(out["coverage"]["furthest_stage"], 8)


class TestCleanStop(unittest.TestCase):
    """Audit N2: FAILED means "a check ran and disagreed".  Code that does not exist for a case is a STOP."""

    def check(self, request):
        out, _ = run_pipeline(self, request, stop_after=7)
        statuses = [s["status"] for s in out["stages"]]
        self.assertNotIn("FAILED", statuses, out["stopped_because"])
        last = out["stages"][-1]
        self.assertEqual(last["status"], "STOPPED", statuses)
        if last["stage"] <= out["coverage"]["furthest_stage"]:       # the table allowed it: the code is what is missing
            self.assertIn("not built for this case", last["why"])
            self.assertIn("not built for this case", out["stopped_because"])
            self.assertTrue([m for m in out["missing"] if m["stage"] == last["stage"]], out["missing"])
        self.assertEqual(out["furthest_stage_done"], last["stage"] - 1)
        return out

    def test_plaquette(self):
        self.check(PLAQUETTE)

    def test_ladder_without_registered_gates(self):
        self.check(ladder_request(3))

    def test_command_line_exit_code_of_a_clean_stop_is_zero(self):
        tmp = tmpdir(self)
        path = tmp / "plaquette.json"
        path.write_text(json.dumps(PLAQUETTE))
        done = u.cli("run", path, "--runs-dir", tmp / "runs", "--ledger", tmp / "led.jsonl", "--stop-after", "7",
                     "--wait-seconds", "0")
        self.assertEqual(done.returncode, 0, done.stderr[-400:])


class TestReportNamesWhatWasUsed(unittest.TestCase):
    def test_encoding_recommended_fetched_and_counted(self):
        out, _ = run_pipeline(self, ladder_request(2), stop_after=5)
        enc = out["encodings"]
        by_stage = {s["stage"]: s for s in out["stages"]}
        self.assertEqual(enc["recommended"], by_stage[1]["result"]["recommended"])
        for key in ("fetched", "counted"):
            self.assertIsInstance(enc[key], str)
            self.assertTrue(enc[key].strip(), key)
        self.assertEqual(enc["fetched"], by_stage[3]["result"]["encoding"])
        self.assertEqual(enc["counted"], by_stage[5]["result"]["encoding"])
        self.assertIs(enc["same"], enc["recommended"] == enc["fetched"] == enc["counted"])
        if not enc["same"]:                          # the reader must be told, in the answer itself
            for name in {enc["recommended"], enc["fetched"]}:
                self.assertIn(name, enc["note"])
            self.assertIn(enc["note"], out["answer"])

    def test_mass_used_is_recorded(self):
        out, _ = run_pipeline(self, ladder_request(2), stop_after=0)
        self.assertEqual(out["coverage"]["mass"], {"value": stored_mass(), "source": "stored"})
        given, _ = run_pipeline(self, ladder_request(2, m=stored_mass()), stop_after=0)
        self.assertEqual(given["coverage"]["mass"], {"value": stored_mass(), "source": "request"})
        self.assertEqual(given["coverage"]["furthest_stage"], out["coverage"]["furthest_stage"])


class TestStage6Verdicts(unittest.TestCase):
    def test_verdict_rule(self):
        J = api("stages.jobs")
        path = next(p for p in sorted((u.CLONE_SKQD / "2x2_compression_using_ai_v1" / "data" / "c2x2").glob("eval_*.json"))
                    if "summary" in load(p))
        doc = load(path)
        self.assertEqual(doc["summary"]["n_pass"], doc["summary"]["n_circuits"], "premise: the stored file passes")
        self.assertEqual(J.verification_verdict(doc), "PASS")
        failing = copy.deepcopy(doc)
        failing["summary"]["n_pass"] = doc["summary"]["n_circuits"] - 1
        self.assertEqual(J.verification_verdict(failing), "FAIL")
        self.assertEqual(J.verification_verdict({"summary": {"status": "PASS"}}), "PASS")
        self.assertEqual(J.verification_verdict({"summary": {"status": "FAIL"}}), "FAIL")
        for unknown in ({}, {"summary": {}}, {"summary": {"n_circuits": doc["summary"]["n_circuits"]}}, []):
            self.assertEqual(J.verification_verdict(unknown), "UNKNOWN")

    def test_stage_6_states_the_verdict_of_every_file(self):
        out, _ = run_pipeline(self, ladder_request(2), stop_after=6)
        stage6 = out["stages"][-1]
        self.assertEqual((stage6["stage"], stage6["status"]), (6, "DONE"), stage6["why"])
        evidence = stage6["result"]["verification_evidence"]
        self.assertTrue(evidence)
        for item in evidence:
            self.assertEqual(item["verdict"], "PASS", item["path"])
            self.assertTrue([base for base in (ROOT, u.CLONE_SKQD, u.CLONE_ENC) if (base / item["path"]).is_file()],
                            item["path"])
        self.assertEqual(stage6["result"]["unresolved_verifications"], [])


class TestSmallRepairs(unittest.TestCase):
    def test_a_task_may_not_change_where_python_finds_code(self):
        R = api("registry")
        R.validate_task(dict(m2.tiny_task("a"), env={"RAYON_NUM_THREADS": "2"}), environments=m2.TINY_ENVS)
        for name in ("PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "PYTHONUSERBASE", "LD_PRELOAD", "LD_LIBRARY_PATH"):
            with self.assertRaises(R.RegistryError, msg=name):
                R.validate_task(dict(m2.tiny_task("a"), env={name: "x"}), environments=m2.TINY_ENVS)

    def test_no_empty_run_folder_after_a_request_error_in_a_stage(self):
        P, R = api("pipeline"), api("request")
        original = P.HANDLERS[0]

        def refuse(context):
            raise R.RequestError("made-up refusal inside a stage")

        P.register(0, refuse)
        self.addCleanup(P.register, 0, original)
        tmp = tmpdir(self)
        with self.assertRaises(R.RequestError):
            P.run(ladder_request(2), project_root=str(ROOT), runs_dir=str(tmp / "runs"),
                  ledger_path=str(tmp / "ledger.jsonl"), stop_after=0)
        left = [d for d in (tmp / "runs").glob("*") if d.is_dir() and not d.name.startswith("_") and not os.listdir(d)]
        self.assertEqual(left, [])

    def test_lookup_reads_a_table_whose_stage_has_no_evidence_list(self):
        C = api("coverage")
        table = copy.deepcopy(C.generate(str(ROOT)))
        request = api("request").validate(ladder_request(2))
        before = C.lookup(table, request)
        removed = 0

        def strip(node):
            nonlocal removed
            if isinstance(node, dict):
                if "evidence" in node and node["evidence"] == []:
                    del node["evidence"]
                    removed += 1
                for value in node.values():
                    strip(value)
            elif isinstance(node, list):
                for value in node:
                    strip(value)

        strip(table)
        self.assertGreater(removed, 0, "premise: the table holds empty evidence lists")
        after = C.lookup(table, request)
        self.assertEqual(after["furthest_stage"], before["furthest_stage"])
        self.assertEqual({k: v["state"] for k, v in after["stages"].items()},
                         {k: v["state"] for k, v in before["stages"].items()})


if __name__ == "__main__":
    unittest.main()
