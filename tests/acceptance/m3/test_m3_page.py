"""M3 acceptance, step 3.6: stage 13, the interactive page of a run (engine/stages/page.py).

Rule (docs/METHODS.md section 19): EVERY NUMBER OF THE PAGE IS FOUND IN A RESULT FILE NAMED BESIDE IT.
 * a number is written only as  <span class="n" data-src="FILE" data-ptr="JSON POINTER" [data-fmt=".3e"]>TEXT</span>
   FILE is a path relative to the project folder (a JSON or JSON-lines file); TEXT is the value found there,
   written as Python writes it (whole numbers as they are, decimal numbers by repr) or with the stated format
   (only .<1-2 digits>e / f / g);
 * a text copied from a result file is written as <span class="t" data-src data-ptr>TEXT</span>, equal to it;
 * outside those elements the page has no decimal number and no free-standing whole number, except in names
   (code, links, headings, table headers, summaries, dates in <time>);
 * the page is one file: no script, style sheet, font or picture is loaded from anywhere.

The checker of this file (_m3util.check_page) is the tests' own, written with html.parser of the standard
library; it does not call the production verifier, whose verdict is compared with it.
Stage 12 before it NEEDS THE PHYSICS ENVIRONMENT `coding` (about 7 s of CPU); the page itself is standard
library only.

Added 2026-12-14 (owner decision, prompts/003-m3-plan.md section 3.2, locked as acceptance-v4): the page of a run
that froze a noise file (stage 9) names every source of `not_fetched` - the sources that were not read directly -
and quotes what the source file says about it.  Both are copied texts of the rule above (<span class="t">), so
nothing of the rule changes; no other test of this file is changed.
"""
import re
import unittest
from pathlib import Path

import _m3util as u
from _m3util import ROOT, api, rel, sha256_file, tmpdir, vendor_request


def run_to_page(test):
    out, tmp = u.run_pipeline(test, vendor_request("ibm"), first_stage=11, stop_after=13)
    stage = out["stages"][-1]
    test.assertEqual((stage["stage"], stage["status"]), (13, "DONE"), stage["why"])
    return out, tmp, Path(stage["result"]["path"])


class TestPage(unittest.TestCase):
    def test_every_number_is_found_in_the_file_named_beside_it(self):
        out, tmp, path = run_to_page(self)
        self.assertEqual((path.name, str(path.parent)), ("report.html", out["run_dir"]))
        page, problems = u.check_page(path)
        self.assertEqual(problems, [])
        self.assertGreaterEqual(len(page.numbers), len(out["stages"]))
        sources = {n["src"] for n in page.numbers}
        self.assertIn(rel(out["report_path"]), sources)              # numbers of the run itself
        self.assertTrue([s for s in sources if s.startswith("work/su2qc-skqd/validation/")], sources)  # physics results
        for src in sources:
            self.assertFalse(src.startswith("/") or ".." in Path(src).parts, src)
        verdict = api("stages.page").verify(str(path), project_root=str(ROOT))
        self.assertEqual((verdict["ok"], verdict["n_numbers"], verdict["problems"]), (True, len(page.numbers), []))
        record = u.ledger_records(tmp / "ledger.jsonl")[out["ledger_seq"]]
        self.assertIn(sha256_file(path), record["outputs"].values())

    def test_headlines_of_the_analysis_are_on_the_page(self):
        out, _, path = run_to_page(self)
        page, _ = u.check_page(path)
        shown = {(n["src"], n["ptr"]) for n in page.numbers}
        headlines = next(s for s in out["stages"] if s["stage"] == 12)["result"]["headlines"]
        for h in headlines:
            self.assertIn(("work/su2qc-skqd/" + h["file"], h["pointer"]), shown, h["label"])

    def test_page_is_one_file_that_can_be_explored(self):
        out, _, path = run_to_page(self)
        text = path.read_text(encoding="utf-8")
        page = u.read_page(path)
        self.assertEqual(page.external, [])
        self.assertFalse([s for s in page.scripts if s.get("src")], "a script is loaded from a file")
        self.assertTrue(page.scripts, "no script: the page cannot sort or filter")
        self.assertFalse(re.search(r"(?i)@import|url\(\s*['\"]?(https?:)?//", text))
        for word in ("fetch(", "XMLHttpRequest", "WebSocket", "sendBeacon", "import("):
            self.assertNotIn(word, text)
        self.assertIn("<details", text)                              # sections that open and close
        self.assertIn("<table", text)
        for stage in out["stages"]:
            self.assertIn(f"stage-{stage['stage']}", page.ids)
        self.assertNotIn(u.HOME_PREFIX, text)
        self.assertTrue([q for q in page.quotes if q["text"] == out["stopped_because"]], "why the run ended is not quoted")
        self.assertIn("PREPARED, NOT SUBMITTED", text)               # stage 11 of this run
        prose = " ".join(t for stack, t in page.texts if "p" in stack)
        self.assertGreater(len(prose.split()), 12 * len(out["stages"]), "the page explains nothing in words")

    def test_same_run_same_page(self):
        P = api("stages.page")
        out, _, path = run_to_page(self)
        again = tmpdir(self) / "again.html"
        made = P.write(out["report_path"], str(again), project_root=str(ROOT))
        self.assertEqual((made["sha256"], sha256_file(again)), (sha256_file(path), sha256_file(path)))


class TestNoiseSourcesOnThePage(unittest.TestCase):
    """Stage 9 and the page writer only: standard library, no physics environment, a few seconds."""

    def test_sources_that_were_not_read_directly_are_named(self):
        P = api("stages.page")
        out, _ = u.run_pipeline(self, vendor_request("ibm"), first_stage=9, stop_after=9)
        stage = out["stages"][-1]
        self.assertEqual((stage["stage"], stage["status"]), (9, "DONE"), stage["why"])
        noise = u.load(stage["result"]["path"])
        listed = noise["not_fetched"]
        self.assertTrue(listed, "premise: the IBM noise file has a source that was not read directly")
        path = tmpdir(self) / "report.html"
        P.write(out["report_path"], str(path), project_root=str(ROOT))
        page, problems = u.check_page(path)
        self.assertEqual(problems, [])
        verdict = P.verify(str(path), project_root=str(ROOT))
        self.assertEqual((verdict["ok"], verdict["problems"]), (True, []))
        self.assertIn("stage-9", page.ids)
        quoted = {(q["src"], q["ptr"]): q["text"] for q in page.quotes}
        src = rel(stage["result"]["path"])
        prefix = "/" + "not_fetched" + "/"

        def token(key):                                              # RFC 6901
            return key.replace("~", "~0").replace("/", "~1")

        for i, key in enumerate(listed):
            self.assertEqual(quoted.get((src, f"{prefix}{i}")), key, "a source that was not read is not named")
            remark = noise["sources"][key]["accessed"]
            self.assertNotRegex(remark, r"^\d{4}-\d{2}-\d{2}$", "premise: a listed source carries a remark")
            self.assertEqual(quoted.get((src, f"/sources/{token(key)}/accessed")), remark, key)
        for (q_src, ptr), text in quoted.items():                    # and no other source is called not fetched
            if q_src == src and ptr.startswith(prefix):
                self.assertIn(text, listed)


class TestVerifier(unittest.TestCase):
    """A changed or untraceable number is found - by the production verifier and by the tests' own checker."""

    def variants(self, path):
        text = path.read_text(encoding="utf-8")
        page = u.read_page(path)
        plain = re.compile(r"^[A-Za-z0-9_./=-]+$")                    # attribute text that needs no escaping
        target = next(n for n in page.numbers if n["text"].isdigit() and not n["fmt"]
                      and plain.match(n["src"]) and plain.match(n["ptr"]))
        old = f'>{target["text"]}</span>'
        self.assertIn(old, text)
        changed = str(int(target["text"]) + 1)
        yield "a digit changed", text.replace(old, f">{changed}</span>", 1)
        yield "a bare decimal number", text.replace("</body>", "<p>measured value 0.125</p></body>")
        yield "a bare whole number", text.replace("</body>", "<p>about 17 circuits</p></body>")
        yield "a missing file", text.replace(f'data-src="{target["src"]}"', 'data-src="runs/no-such-file.json"', 1)
        yield "a file outside the project", text.replace(f'data-src="{target["src"]}"', 'data-src="../outside.json"', 1)
        yield "a pointer to nothing", text.replace(f'data-ptr="{target["ptr"]}"', 'data-ptr="/no/such/key"', 1)
        yield "a format that hides digits", text.replace(old, f'>{target["text"]}</span><span class="n" data-src="'
                                                         f'{target["src"]}" data-ptr="{target["ptr"]}" data-fmt=".0f">'
                                                         f'{target["text"]}</span>', 1)

    def test_bad_pages_are_refused(self):
        P = api("stages.page")
        _, _, path = run_to_page(self)
        self.assertTrue(P.verify(str(path), project_root=str(ROOT))["ok"])
        tmp = tmpdir(self)
        for i, (label, text) in enumerate(self.variants(path)):
            self.assertNotEqual(text, path.read_text(encoding="utf-8"), f"premise: variant '{label}' changed nothing")
            bad = tmp / f"bad{i}.html"
            bad.write_text(text, encoding="utf-8")
            verdict = P.verify(str(bad), project_root=str(ROOT))
            self.assertFalse(verdict["ok"], label)
            self.assertTrue(verdict["problems"], label)
            self.assertTrue(u.check_page(bad)[1], f"the tests' own checker missed: {label}")


class TestOwnChecker(unittest.TestCase):
    """The checker of the tests, on pages written here (standard library; passes before anything is built)."""

    def page(self, body):
        tmp = tmpdir(self)
        u.dump({"a": {"n": 28, "x": 0.1 + 0.2, "s": "every stage of the pipeline is done"}}, tmp / "r.json")
        src = rel(tmp / "r.json")
        path = tmp / "p.html"
        path.write_text(f"<html><body>{body.replace('SRC', src)}</body></html>")
        return u.check_page(path)[1]

    def test_good_and_bad_pages(self):
        good = ('<h2>stage 12</h2><p>circuits: <span class="n" data-src="SRC" data-ptr="/a/n">28</span>, value '
                '<span class="n" data-src="SRC" data-ptr="/a/x">0.30000000000000004</span> or '
                '<span class="n" data-src="SRC" data-ptr="/a/x" data-fmt=".3f">0.300</span>; lattice 2x2, gate E2, '
                '<code>sha256 54390bdc</code>, <time>2026-10-02</time>, '
                '<span class="t" data-src="SRC" data-ptr="/a/s">every stage of the pipeline is done</span></p>')
        self.assertEqual(self.page(good), [])
        for label, body in (
                ("wrong value", '<span class="n" data-src="SRC" data-ptr="/a/n">29</span>'),
                ("rounded without a format", '<span class="n" data-src="SRC" data-ptr="/a/x">0.3</span>'),
                ("format not allowed", '<span class="n" data-src="SRC" data-ptr="/a/x" data-fmt=".0f">0</span>'),
                ("no source", '<span class="n">28</span>'),
                ("bare decimal", "<p>about 0.3</p>"),
                ("bare whole number", "<p>about 28 circuits</p>"),
                ("text is not the file's", '<span class="t" data-src="SRC" data-ptr="/a/s">all done</span>'),
                ("a text where a number is claimed", '<span class="n" data-src="SRC" data-ptr="/a/s">1</span>')):
            self.assertTrue(self.page(body), label)

    def test_format_rule(self):
        self.assertEqual(u.format_number(28, ""), "28")
        self.assertEqual(u.format_number(0.1 + 0.2, ""), repr(0.1 + 0.2))
        self.assertEqual(u.format_number(1234.5678, ".3e"), format(1234.5678, ".3e"))
        for bad in (".0f", "d", ".3", "e", ".123f", "{:.2f}"):
            with self.assertRaises(ValueError, msg=bad):
                u.format_number(1.5, bad)
        with self.assertRaises(ValueError):
            u.format_number(True, "")


if __name__ == "__main__":
    unittest.main()
