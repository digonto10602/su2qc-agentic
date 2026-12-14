"""Unit tests of engine/stages/page.py (step 3.6) on a made-up project folder.  The page of a real run is checked by
tests/acceptance/m3/test_m3_page.py."""
import json
import os
import unittest

from _util import tmpdir
from engine.stages import page as P

NOT_FETCHED = ["alpha", "a/b~c"]


def make_project(root, with_noise=True, stages=None, answer="ok, every stage is done", why="the stage is done"):
    run = root / "runs" / "r1"
    run.mkdir(parents=True)
    noise = {"date": "2026-10-21", "not_fetched": NOT_FETCHED if with_noise else [],
             "sources": {"alpha": {"accessed": "2026-10-21 (not read directly)"},
                         "a/b~c": {"accessed": "2026-10-22 (via a snippet)"},
                         "read": {"accessed": "2026-10-21"}}}
    (run / "noise.json").write_text(json.dumps(noise, sort_keys=True))
    (root / "data").mkdir()
    (root / "data" / "ledger.jsonl").write_text('{"n": 1}\n{"n": 2.5}\n')
    stages = stages if stages is not None else [
        {"stage": 9, "status": "DONE", "why": why,
         "result": {"path": str(run / "noise.json"), "sha256": None, "count": 28, "x": 0.1 + 0.2, "ok": True}},
        {"stage": 11, "status": "PREPARED", "why": "nothing submitted",
         "result": {"status_text": "PREPARED, NOT SUBMITTED", "submitted": False, "dir": str(run)}},
        {"stage": 13, "status": "DONE", "why": "written later", "result": {"path": str(run / "report.html")}}]
    report = {"answer": answer, "stopped_because": "every stage of the pipeline is done", "covered": True,
              "partial": False, "furthest_stage_done": 13, "prepared_not_run": [11],
              "request": {"lattice": "ladder", "Lx": 2, "coupling": 0.30000000000000004}, "stages": stages}
    (run / "report.json").write_text(json.dumps(report, sort_keys=True, indent=1))
    return run


class TestWriteVerify(unittest.TestCase):
    def setUp(self):
        self.root = tmpdir(self)
        self.run = make_project(self.root)
        self.report = self.run / "report.json"

    def write(self, name="p.html"):
        out = self.run / name
        made = P.write(str(self.report), str(out), project_root=str(self.root))
        return made, out

    def test_written_page_verifies_and_counts_its_numbers(self):
        made, out = self.write()
        verdict = P.verify(str(out), project_root=str(self.root))
        self.assertEqual((verdict["ok"], verdict["problems"]), (True, []), verdict)
        self.assertEqual(verdict["n_numbers"], made["n_numbers"])
        self.assertIn("runs/r1/report.json", made["sources"])
        for src in made["sources"]:
            self.assertFalse(os.path.isabs(src))

    def test_same_report_same_bytes(self):
        a, _ = self.write("a.html")
        b, _ = self.write("b.html")
        self.assertEqual(a["sha256"], b["sha256"])

    def test_no_path_of_this_machine_and_no_outside_loading(self):
        _, out = self.write()
        text = out.read_text(encoding="utf-8")
        self.assertNotIn(str(self.root), text)
        self.assertNotIn(P.HOME, text)
        for word in ("http://", "https://", "fetch(", "import(", "@import", "url("):
            self.assertNotIn(word, text)
        self.assertIn("PREPARED, NOT SUBMITTED", text)
        self.assertIn('id="stage-9"', text)

    def test_every_not_fetched_source_is_named_with_its_remark(self):
        _, out = self.write()
        text = out.read_text(encoding="utf-8")
        noise = "runs/r1/noise.json"
        for i, key in enumerate(NOT_FETCHED):
            self.assertIn(f'data-src="{noise}" data-ptr="/not_fetched/{i}">', text)
        self.assertIn('data-ptr="/sources/a~1b~0c/accessed"', text)
        self.assertNotIn('data-ptr="/sources/read/accessed"', text)
        self.assertIn("not read directly", text)

    def test_no_not_fetched_section_when_the_list_is_empty(self):
        root = tmpdir(self)
        run = make_project(root, with_noise=False)
        out = run / "p.html"
        P.write(str(run / "report.json"), str(out), project_root=str(root))
        text = out.read_text(encoding="utf-8")
        self.assertNotIn("/not_fetched/", text)
        self.assertIn("Every source of the noise file was read directly", text)

    def test_a_report_that_ends_early_is_written(self):
        root = tmpdir(self)
        run = make_project(root, stages=[{"stage": 0, "status": "DONE", "why": "x", "result": None}])
        made = P.write(str(run / "report.json"), str(run / "p.html"), project_root=str(root))
        self.assertTrue(P.verify(made["path"], project_root=str(root))["ok"])

    def test_a_path_in_a_text_is_not_shown(self):
        root = tmpdir(self)
        run = make_project(root, why="see " + P.HOME + "someone/x")
        out = run / "p.html"
        P.write(str(run / "report.json"), str(out), project_root=str(root))
        self.assertNotIn(P.HOME, out.read_text(encoding="utf-8"))

    def test_the_noise_file_must_be_the_one_in_the_report(self):
        report = json.loads(self.report.read_text())
        report["stages"][0]["result"]["sha256"] = "0" * 64
        self.report.write_text(json.dumps(report))
        with self.assertRaises(P.PageError):
            self.write()

    def test_outside_the_project_is_refused(self):
        other = tmpdir(self)
        with self.assertRaises(P.PageError):
            P.write(str(self.report), str(other / "p.html"), project_root=str(other / "x"))

    def test_finish_writes_beside_the_report_and_removes_a_page_that_fails(self):
        made = P.finish(str(self.report), project_root=str(self.root))
        self.assertEqual(made["path"], str(self.run / "report.html"))
        self.assertTrue(made["verified"])
        original = P.verify
        P.verify = lambda *a, **k: {"ok": False, "n_numbers": 0, "problems": ["forced"]}
        try:
            with self.assertRaises(P.PageError):
                P.finish(str(self.report), project_root=str(self.root))
        finally:
            P.verify = original
        self.assertFalse((self.run / "report.html").exists())


class TestChecksOnThePage(unittest.TestCase):
    def make(self, checks=True):
        root = tmpdir(self)
        run = make_project(root, stages=[
            {"stage": 8, "status": "DONE", "why": "rule first_last",
             "result": {"selection": {"rule": "first_last", "n_selected": 2, "n_available": 28}}},
            {"stage": 10, "status": "DONE", "why": "identity holds", "result": {"sample": {"shots": 20}}}])
        report = json.loads((run / "report.json").read_text())
        if checks:
            report["checks"] = {"rebuild": "first_last", "sim_shots": 20}
        (run / "report.json").write_text(json.dumps(report, sort_keys=True))
        out = run / "p.html"
        made = P.write(str(run / "report.json"), str(out), project_root=str(root))
        return made, out.read_text(encoding="utf-8"), root

    def test_head_stage_8_and_stage_10_show_the_options_as_traced_elements(self):
        made, text, root = self.make()
        self.assertTrue(P.verify(str(root / "runs" / "r1" / "p.html"), project_root=str(root))["ok"])
        src = "runs/r1/report.json"
        for needle in (f'<span class="t" data-src="{src}" data-ptr="/checks/rebuild">first_last</span>',
                       f'<span class="n" data-src="{src}" data-ptr="/checks/sim_shots">20</span>',
                       f'data-ptr="/stages/0/result/selection/n_selected">2</span>',
                       f'data-ptr="/stages/0/result/selection/n_available">28</span>',
                       f'data-ptr="/stages/1/result/sample/shots">20</span>'):
            self.assertIn(needle, text)

    def test_no_head_sentence_without_checks_in_the_report(self):
        _, text, _ = self.make(checks=False)
        self.assertNotIn("/checks/", text)

    def test_stage_ten_does_not_claim_a_comparison_with_the_stored_sample(self):
        prose = P.STAGE_TEXT[10][1]
        self.assertIn("does not compare", prose)
        self.assertNotIn("compares it with the stored sample", prose)


class TestVerifierCatches(unittest.TestCase):
    def setUp(self):
        self.root = tmpdir(self)
        self.run = make_project(self.root)
        self.out = self.run / "p.html"
        P.write(str(self.run / "report.json"), str(self.out), project_root=str(self.root))
        self.text = self.out.read_text(encoding="utf-8")

    def verdict(self, text):
        bad = self.run / "bad.html"
        bad.write_text(text, encoding="utf-8")
        return P.verify(str(bad), project_root=str(self.root))

    def test_the_good_page(self):
        self.assertTrue(self.verdict(self.text)["ok"])

    def test_changes(self):
        target = '<span class="n" data-src="runs/r1/report.json" data-ptr="/stages/0/stage">9</span>'
        self.assertIn(target, self.text)
        variants = {
            "digit changed": self.text.replace(target, target.replace(">9<", ">8<"), 1),
            "bare decimal": self.text.replace("</body>", "<p>about 0.125</p></body>"),
            "bare whole number": self.text.replace("</body>", "<p>about 17 things</p></body>"),
            "missing file": self.text.replace("runs/r1/report.json", "runs/none.json", 1),
            "outside": self.text.replace("runs/r1/report.json", "../x.json", 1),
            "pointer to nothing": self.text.replace("/stages/0/stage", "/nothing", 1),
            "format hiding digits": self.text.replace(target, target.replace(">9<", ' data-fmt=".0f">9<'), 1),
            "script from a file": self.text.replace("<script>", '<script src="x.js"></script><script>', 1),
            "loaded from the web": self.text.replace("</body>", '<img src="https://example.org/a.png"></body>'),
            "style import": self.text.replace("<style>", "<style>@import 'a.css';", 1),
            "text changed": self.text.replace("PREPARED, NOT SUBMITTED</span>", "SUBMITTED</span>", 1),
            "a number where a text is": self.text.replace(
                'data-ptr="/stages/0/status">DONE', 'data-ptr="/stages/0/stage">DONE', 1),
        }
        for label, text in variants.items():
            self.assertNotEqual(text, self.text, f"premise: {label}")
            result = self.verdict(text)
            self.assertFalse(result["ok"], label)
            self.assertTrue(result["problems"], label)

    def test_digits_in_names_are_not_numbers(self):
        extra = "<p>lattice <code>2x2</code> and E2, <time>2026-10-02</time>, sha256 54390bdc</p>"
        self.assertTrue(self.verdict(self.text.replace("</body>", extra + "</body>"))["ok"])


class TestNumberFormat(unittest.TestCase):
    def test_rules(self):
        self.assertEqual(P.format_number(28), "28")
        self.assertEqual(P.format_number(0.1 + 0.2), repr(0.1 + 0.2))
        self.assertEqual(P.format_number(1234.5678, ".3e"), format(1234.5678, ".3e"))
        for bad in (".0f", "d", ".3", ".123f"):
            with self.assertRaises(ValueError, msg=bad):
                P.format_number(1.5, bad)
        for bad in (True, "1", None):
            with self.assertRaises(ValueError):
                P.format_number(bad)

    def test_pointer_tokens(self):
        self.assertEqual(P.pointer("a/b", "~", 3), "/a~1b/~0/3")
        self.assertEqual(P.resolve_pointer({"a/b": {"~": [0, 1, 2, 7]}}, P.pointer("a/b", "~", 3)), 7)


class TestHandler(unittest.TestCase):
    def test_announces_the_page_beside_the_report(self):
        out = P.handler_stage13({"run_dir": "/x/run"})
        self.assertEqual(out["status"], "DONE")
        self.assertEqual(out["result"]["path"], os.path.join("/x/run", "report.html"))


if __name__ == "__main__":
    unittest.main()
