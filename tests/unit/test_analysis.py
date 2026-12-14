"""Unit tests of engine/stages/analysis.py (step 3.5).  The replays themselves (physics environment) are replaced by a
fake; the real run of both gates is in tests/acceptance/m3/test_m3_analysis.py."""
import json
import unittest
from unittest import mock

from _util import ROOT, tmpdir
from engine.stages import analysis as A
from engine.stages import survey

CLONE = ROOT / "work" / "su2qc-skqd"
REQUEST = {"lattice": "ladder", "Lx": 2, "static_sites": [], "vendor": "ibm"}


def outcome(status="EQUAL", exact=True, seq=1, refused_by=None):
    return {"status": status, "ledger_seq": seq, "refused_by": refused_by, "reason": "",
            "comparisons": [{"equal": True, "exact": exact}]}


def context(request=REQUEST, root=None):
    return {"request": request, "request_sha256": "0" * 64, "project_root": str(ROOT), "run_dir": str(root),
            "ledger_path": str(root / "ledger.jsonl"), "environments": None, "resources": None, "wait_seconds": 0,
            "harness": "none", "model": "none", "clones": None}


class TestPointers(unittest.TestCase):
    def test_pointer_rules(self):
        doc = {"a/b": {"~x": [10, 20]}, "": 1}
        self.assertEqual(A.resolve_pointer(doc, "/a~1b/~0x/1"), 20)
        self.assertEqual(A.resolve_pointer(doc, ""), doc)
        for bad in ("a", "/nope", "/a~1b/~0x/5"):
            with self.assertRaises((ValueError, KeyError, IndexError), msg=bad):
                A.resolve_pointer(doc, bad)


class TestCountsSource(unittest.TestCase):
    def make(self, session):
        root = tmpdir(self)
        counts = root / "data" / "hardware" / "H0_2x2_ibm_kingston" / "counts"
        counts.mkdir(parents=True)
        for name in ("a.json", "b.json", "c.txt"):
            (counts / name).write_text("{}")
        if session is not None:
            (counts.parent / "session.json").write_text(json.dumps(session))
        return str(root)

    def test_counts_are_the_json_files_of_the_folder(self):
        source = A.counts_source(self.make({"backend": "dev", "created": "2026-10-02 21:05:55 UTC"}))
        self.assertEqual((source["kind"], source["path"], source["n_files"]), ("stored", A.COUNTS_DIR, 2))
        self.assertEqual((source["backend"], source["run_date"]), ("dev", "2026-10-02 21:05:55 UTC"))
        self.assertIn("not a new hardware result", source["note"])

    def test_missing_pieces_are_errors(self):
        with self.assertRaises(A.AnalysisError):
            A.counts_source(self.make(None))
        with self.assertRaises(A.AnalysisError):
            A.counts_source(self.make({"backend": "dev"}))
        with self.assertRaises(A.AnalysisError):
            A.counts_source(str(tmpdir(self)))

    def test_the_real_clone(self):
        source = A.counts_source(str(CLONE))
        self.assertEqual(source["kind"], "stored")
        self.assertEqual(source["n_files"], len(list((CLONE / A.COUNTS_DIR).glob("*.json"))))


class TestHeadlines(unittest.TestCase):
    def test_every_headline_is_a_number_of_the_stored_file(self):
        found = A.headlines(str(CLONE))
        self.assertEqual(len(found), len(A.HEADLINES))
        for h in found:
            self.assertEqual(set(h), {"label", "file", "pointer"})

    def test_a_pointer_that_does_not_resolve_is_an_error(self):
        with mock.patch.object(A, "HEADLINES", (("x", "validation/CV_2x2_info.json", "/data/nothing"),)):
            with self.assertRaises(A.AnalysisError):
                A.headlines(str(CLONE))

    def test_a_text_is_not_a_headline(self):
        with mock.patch.object(A, "HEADLINES", (("x", "validation/CV_2x2_info.json", "/gate"),)):
            with self.assertRaises(A.AnalysisError):
                A.headlines(str(CLONE))


class TestStageTasks(unittest.TestCase):
    def test_the_real_file_lists_both_analyses_for_2x2_only(self):
        self.assertEqual(survey.tasks_at(str(ROOT), REQUEST, 12), ["skqd.gate.CV_2x2_info", "skqd.gate.H0_dryrun"])
        self.assertEqual(survey.tasks_at(str(ROOT), dict(REQUEST, Lx=3), 12), [])


class TestHandler(unittest.TestCase):
    def run12(self, outcomes, request=REQUEST):
        root = tmpdir(self)
        fake = mock.Mock(side_effect=outcomes)
        with mock.patch.object(A.replay, "replay", fake):
            return A.handler_stage12(context(request, root)), fake

    def test_both_equal_and_exact_is_done_with_counts_source_and_headlines(self):
        out, fake = self.run12([outcome(seq=3), outcome(seq=4)])
        self.assertEqual(out["status"], "DONE", out["why"])
        self.assertEqual([t["ledger_seq"] for t in out["result"]["tasks"]], [3, 4])
        self.assertEqual(out["result"]["counts_source"]["kind"], "stored")
        self.assertTrue(out["result"]["headlines"])
        self.assertIn("stored", out["why"])
        self.assertEqual(fake.call_count, 2)

    def test_equal_but_not_exact_fails(self):
        out, _ = self.run12([outcome(exact=False), outcome()])
        self.assertEqual(out["status"], "FAILED")
        self.assertEqual(out["result"]["headlines"], [])

    def test_a_different_task_stops_the_next(self):
        out, fake = self.run12([outcome("DIFFERENT"), outcome()])
        self.assertEqual(out["status"], "FAILED")
        self.assertEqual(fake.call_count, 1)
        self.assertEqual(out["result"]["tasks"][1]["status"], "NOT_RUN")

    def test_a_busy_machine_waits(self):
        out, _ = self.run12([outcome("REFUSED", refused_by="memory")])
        self.assertEqual(out["status"], "WAIT")

    def test_other_vendors_and_sizes_are_not_built(self):
        for request in (dict(REQUEST, vendor="quantinuum"), dict(REQUEST, Lx=3)):
            out, fake = self.run12([], request)
            self.assertEqual(out["status"], "STOPPED")
            self.assertTrue(out["why"].startswith("not built for this case"))
            fake.assert_not_called()

    def test_no_vendor_fails(self):
        out, _ = self.run12([], {k: v for k, v in REQUEST.items() if k != "vendor"})
        self.assertEqual(out["status"], "FAILED")


if __name__ == "__main__":
    unittest.main()
