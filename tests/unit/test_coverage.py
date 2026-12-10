"""Unit tests of engine/coverage.py (step 1.9) on a tiny made-up project and clone, plus the shipped rule files.

The made-up project has its own rules (a few stages with evidence, the rest fallbacks), so each behaviour of the
generator and of ``lookup`` is shown on a handful of files.  The real table is tested by the acceptance tests.
"""
import copy
import gzip
import json
import subprocess
import unittest
from pathlib import Path

from _util import PY, ROOT, tmpdir
from engine import coverage as C

STAGE_NUMBERS = [str(i) for i in range(14)]


def stage_defaults():
    stages = {n: {"title": f"stage {n}", "fallbacks": [{"state": "missing", "why": f"nothing for stage {n}"}]}
              for n in STAGE_NUMBERS}
    stages["0"] = {"title": "machine", "fixed": {"state": "runnable", "why": "computed at request time"}}
    stages["4"] = {"title": "search", "fixed": {"state": "optional", "why": "optional"}}
    return stages


def ladder_rules():
    stages = stage_defaults()
    stages["1"].update(coupling=True, evidence=[
        {"id": "counts", "kind": "files", "glob": "counts/*_2x*.json", "case": {"from": "path", "regex": "_2x(?P<Lx>\\d+)\\.json$"},
         "params": {"g2": ["/p/g2"], "m": ["/p/m"]}}])
    stages["2"]["evidence"] = [{"id": "manual", "kind": "files", "glob": "MANUAL.md", "case": "any"}]
    stages["3"].update(coupling=True, evidence=[
        {"id": "families", "kind": "files", "glob": "fam/*.json.gz", "gzip": True, "discovers": True,
         "case": {"from": "header", "pointer": "/lattice", "regex": "^2x(?P<Lx>\\d+)$"},
         "params": {"g2": ["/g2", {"file": "exact_2x{Lx}.json", "pointer": "/g2"}], "m": ["/m"]}}])
    for n in ("6", "8", "10", "11", "13"):
        stages[n]["coupling"] = True
        stages[n]["inherit_coupling_from"] = "3"
    stages["8"]["evidence"] = [{"id": "circuits", "kind": "files", "glob": "circ/*_2x*/index.json",
                                "case": {"from": "path", "regex": "_2x(?P<Lx>\\d+)/index"}}]
    stages["13"]["evidence"] = [{"id": "pages", "kind": "files", "glob": "ex/*_2x*.html",
                                 "case": {"from": "path", "regex": "_2x(?P<Lx>\\d+)\\.html$"}}]
    stages["10"]["evidence"] = [
        {"id": "noise-items", "kind": "json-items", "glob": "noise/index.json", "object": "/items",
         "item_case": {"pointer": "/lattice", "regex": "^2x(?P<Lx>\\d+)$"}, "file_pointer": "/path",
         "result_nonempty": [""]}]
    stages["6"]["fallbacks"] = [
        {"when": {"max_Lx": 3, "task_registered": "t.small"}, "state": "runnable", "why": "small gate"},
        {"when": {"min_Lx": 5}, "state": "needs-owner", "why": "hours of CPU"},
        {"state": "missing", "why": "no full check"}]
    stages["7"].update(coupling=True, evidence=[
        {"id": "refs", "kind": "json-keys", "glob": "references.json", "object": "/references", "discovers": True,
         "key_regex": "^2x(?P<Lx>\\d+)(?P<static>\\+static[^|]*)?\\|", "params": {"g2": ["/g2"], "m": ["/m"]},
         "static_note": "placements are not matched"}])
    stages["7"]["fallbacks"] = [{"when": {"min_Lx": 5}, "state": "needs-owner", "why": "too big"},
                                {"state": "missing", "why": "no reference"}]
    stages["11"]["evidence"] = [{"id": "hw", "kind": "files", "glob": "hw/*/counts/*.json",
                                 "case": {"from": "path", "regex": "hw/[^/]*_2x(?P<Lx>\\d+)_ibm"}}]
    return {"schema": 1, "repo": "toy", "never_evidence": ["*account_check*"], "ladder": {
        "jmax": [0.5], "legs": 2, "min_Lx": 2, "boundary": "open",
        "not_covered": {"boundary": "B", "legs": "L", "Lx": "X", "jmax": "J", "quarks": "Q"},
        "beyond_stored_note": "BEYOND-NOTE",
        "static": {"allowed_stages": ["2", "7"], "default": {"state": "missing", "why": "no static result"},
                   "why": {"3": "no charged circuits"},
                   "placements": [
                       {"Lx": 3, "sites": [0, 2], "key_contains": "static r=1|",
                        "source": {"file": "scripts/g.py", "contains": ["(3, (0, 2))"], "matches": [
                            'r1 = models\\["2x3\\+static\\(0, 2\\)"\\]\\.reference',
                            'refs\\[f"2x3\\+static r=1\\|[^\\n]*\\n[^\\n]*energies=r1\\.']}},
                       {"Lx": 3, "sites": [0, 4], "key_contains": "static r=2|",
                        "source": {"file": "scripts/g.py", "contains": "(3, (0, 4))"}}]},
        "stages": stages}, "not_covered_other": {"lattice": "only ladders and plaquettes"}}


def plaquette_rules():
    stages = stage_defaults()
    stages["1"]["evidence"] = [{"id": "table", "kind": "files", "glob": "{gate_table}", "case": "any"}]
    stages["2"]["evidence"] = [{"id": "archive", "kind": "files", "glob": "archive/{folder}/*.json",
                                "for_each": "encoding", "case": "any"}]
    return {"schema": 1, "repo": "toyenc", "plaquette": {
        "cases": [{"jmax": 0.5, "gate_table": "gt/half.json"}, {"jmax": 1.0, "gate_table": "gt/missing.json"}],
        "rows": "/rows", "archive_folders_field": "units", "name_field": "encoding", "model_field": "model", "status_field": "status",
        "final_status": "final", "not_covered": {"jmax": "no such j_max", "quarks": "pure gauge only"},
        "stages": stages}}


def write(path, doc, gz=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    if gz:
        with gzip.open(path, "wt") as fh:
            json.dump(doc, fh)
    else:
        path.write_text(doc if isinstance(doc, str) else json.dumps(doc))
    return path


def make_project(test, with_task=True):
    """A project root with rules for two toy repositories and a clone of each; returns (root, clones)."""
    root = tmpdir(test)
    write(root / "projects" / "toy" / "coverage_rules.json", ladder_rules())
    write(root / "projects" / "toyenc" / "coverage_rules.json", plaquette_rules())
    if with_task:
        write(root / "projects" / "toy" / "registry" / "t.json", {"tasks": [{"name": "t.small"}]})
    skqd, enc = root / "work" / "toy", root / "work" / "toyenc"
    write(skqd / "MANUAL.md", "manual")
    for Lx in (2, 3):
        write(skqd / "counts" / f"enc_2x{Lx}.json", {"p": {"g2": 4.0, "m": 0.75}})
    write(skqd / "exact_2x2.json", {"g2": 4.0})
    write(skqd / "fam" / "a.json.gz", {"lattice": "2x2", "g2": 4.0, "m": 0.75}, gz=True)
    write(skqd / "fam" / "b.json.gz", {"lattice": "2x4"}, gz=True)       # no coupling in the header
    write(skqd / "exact_2x4.json", {"g2": 2.0})                           # ... read from the study's exact file
    write(skqd / "references.json", {"references": {
        "2x2|g2=4.0|2B=0": {"g2": 4.0, "m": 0.75}, "2x3|g2=4.0|2B=0": {"g2": 4.0, "m": 0.75},
        "2x3|g2=2.0|2B=0": {"g2": 2.0, "m": 0.375}, "2x3+static r=1|g2=4.0|2B=0": {"g2": 4.0, "m": 0.75},
        "weird key": {"g2": 1.0}}})
    write(skqd / "scripts" / "g.py", G_PY)                           # only the first placement is quoted here
    for page in ("ex/p_2x2.html", "ex/p_2x3.html"):
        write(skqd / page, "<html></html>")
    write(skqd / "circ" / "x_2x2" / "index.json", {})
    write(skqd / "circ" / "x_2x4" / "index.json", {})
    write(skqd / "noise" / "r" / "2x3" / "a.json", {"noise": {"k": 1}})
    write(skqd / "noise" / "r" / "2x3" / "b.json", {"noise": {"k": 2}})       # n_rows = 0 but a real result
    write(skqd / "noise" / "r" / "2x3" / "c.json", [])                         # parses, but empty
    write(skqd / "noise" / "r" / "2x2" / "e.json", {})
    write(skqd / "noise" / "index.json", {"items": [
        {"lattice": "2x3", "path": "noise/r/2x3/a.json", "n_rows": 7},
        {"lattice": "2x3", "path": "noise/r/2x3/a.json", "n_rows": 7},          # listed twice: one evidence file
        {"lattice": "2x3", "path": "noise/r/2x3/gone.json", "n_rows": 7},       # file does not exist
        {"lattice": "2x3", "path": "noise/r/2x3/b.json", "n_rows": 0},          # no row table by design
        {"lattice": "2x3", "path": "noise/r/2x3/c.json", "n_rows": 9},          # empty content: not stored
        {"lattice": "2x2", "path": "noise/r/2x2/e.json", "n_rows": 4},          # empty content, rows claimed
        {"lattice": "2x4", "path": "noise/index.json", "n_rows": 0}, {"lattice": 5}]})
    write(skqd / "hw" / "H0_2x2_ibm_x" / "counts" / "c1.json", {})
    write(skqd / "hw" / "H0_2x2_ibm_x" / "account_check_after.json", {})
    write(skqd / "hw" / "H0_2x2_ibm_x" / "counts" / "account_check_counts.json", {})   # must never be evidence
    write(enc / "gt" / "half.json", {"rows": [
        {"encoding": "a", "model": "KS", "status": "final"},
        {"encoding": "b", "model": "QLM", "status": "final", "units": {"x": {}, "y": {}}},
        {"encoding": "c", "model": "other", "status": "not applicable"}]})
    write(enc / "archive" / "a" / "e1.json", {})
    write(enc / "archive" / "a" / "e2.json", {})
    for name in ("x/f1", "x/f2", "y/f3", "b/not-used"):             # encoding b lives in folders x and y
        write(enc / "archive" / f"{name}.json", {})
    return root, {"toy": str(skqd), "toyenc": str(enc)}


def case(table, Lx, static=False):
    return next(c for c in table["cases"] if c["lattice"] == "ladder" and c["Lx"] == Lx and c["static"] == static)


G_PY = ('for Lx, st in ((3, (0, 2)),):\n'
        '    r1 = models["2x3+static(0, 2)"].reference(g2, 0, k=3)\n'
        '    refs[f"2x3+static r=1|g2={g2}|2B=0"] = dict(lattice="2x3+static r=1", g2=g2,\n'
        '                                               energies=r1.energies.tolist())\n')


class TestGenerate(unittest.TestCase):
    def setUp(self):
        self.root, self.clones = make_project(self)
        self.table = C.generate(self.root, clones=self.clones)

    def test_json_items_rule_reads_sizes_from_the_items(self):
        # one index file lists items of several sizes; only existing, non-empty result files count, each once
        e3 = case(self.table, 3)["stages"]["10"]
        self.assertEqual(e3["state"], "stored")
        # b.json has n_rows = 0 and counts (the criterion is the content); c.json is empty and does not
        self.assertEqual([e["path"] for e in e3["evidence"]], ["work/toy/noise/r/2x3/a.json", "work/toy/noise/r/2x3/b.json"])
        self.assertEqual(case(self.table, 2)["stages"]["10"]["state"], "missing")      # e.json is {}
        self.assertEqual(case(self.table, 4)["stages"]["10"]["evidence"][0]["path"], "work/toy/noise/index.json")

    def test_a_result_file_that_does_not_parse_is_an_error(self):
        write(Path(self.clones["toy"]) / "noise" / "r" / "2x3" / "a.json", "{broken")
        with self.assertRaises(ValueError) as cm:
            C.generate(self.root, clones=self.clones)
        self.assertIn("a.json", str(cm.exception))

    def test_a_placement_needs_the_quotes_that_tie_the_pair_to_its_label(self):
        script = Path(self.clones["toy"]) / "scripts" / "g.py"
        for broken in (G_PY.replace("energies=r1.", "energies=r2."),                      # key r=1 filled from r2
                       G_PY.replace('r1 = models["2x3+static(0, 2)"]', 'r1 = models["2x3+static(0, 4)"]'),
                       G_PY.replace("(3, (0, 2))", "(3, (0, 3))")):
            write(script, broken)
            table = C.generate(self.root, clones=self.clones)
            self.assertEqual(case(table, 3, static=True)["static_placements"], [], broken)
            self.assertEqual(table["generic"]["ladder-static"]["placements"], [])
        write(script, G_PY)
        self.assertEqual(len(case(C.generate(self.root, clones=self.clones), 3, static=True)["static_placements"]), 1)

    def test_only_placements_quoted_by_their_source_file_are_kept(self):
        c = case(self.table, 3, static=True)
        self.assertEqual([p["sites"] for p in c["static_placements"]], [[0, 2]])
        self.assertEqual(self.table["generic"]["ladder-static"]["placements"], [{"Lx": 3, "sites": [0, 2]}])
        self.assertEqual(c["stored_beyond_gap"], [2, 7])
        self.assertEqual(case(self.table, 2)["stored_beyond_gap"], [7, 8, 11, 13])

    def test_cases_are_discovered_from_the_files(self):
        ids = [c["id"] for c in self.table["cases"]]
        self.assertEqual(ids, ["ladder-2x2", "ladder-2x3", "ladder-2x3-static", "ladder-2x4", "plaquette-jmax0.5"])

    def test_rules_are_data_not_code(self):
        # the same files with a rule that matches no counts: stage 1 is no longer stored anywhere
        rules = ladder_rules()
        rules["ladder"]["stages"]["1"]["evidence"][0]["glob"] = "counts/none_*.json"
        write(self.root / "projects" / "toy" / "coverage_rules.json", rules)
        other = C.generate(self.root, clones=self.clones)
        self.assertEqual(case(self.table, 2)["stages"]["1"]["state"], "stored")
        self.assertEqual(case(other, 2)["stages"]["1"]["state"], "missing")
        self.assertEqual(case(other, 2)["stages"]["1"]["why"], "nothing for stage 1")

    def test_evidence_has_path_hash_and_couplings_read_from_files(self):
        ev = case(self.table, 2)["stages"]["1"]["evidence"]
        self.assertEqual([e["path"] for e in ev], ["work/toy/counts/enc_2x2.json"])
        self.assertEqual(ev[0]["params"], {"g2": 4.0, "m": 0.75})
        self.assertEqual(len(ev[0]["sha256"]), 64)
        fam4 = case(self.table, 4)["stages"]["3"]["evidence"][0]
        self.assertEqual(fam4["params"]["g2"], 2.0)                      # from exact_2x4.json (header has none)
        self.assertNotIn("m", fam4["params"])
        self.assertEqual([c["g2"] for c in case(self.table, 3)["couplings"]], [2.0, 4.0])

    def test_static_case_keeps_only_the_allowed_stages(self):
        s = case(self.table, 3, static=True)["stages"]
        self.assertEqual(s["7"]["state"], "stored")
        self.assertEqual([e["key"] for e in s["7"]["evidence"]], ["2x3+static r=1|g2=4.0|2B=0"])
        self.assertIn("not matched", s["7"]["note"])
        self.assertEqual(s["2"]["state"], "stored")                      # a stage that is not case-specific
        self.assertEqual(s["3"]["why"], "no charged circuits")
        self.assertEqual(s["1"]["why"], "no static result")
        plain = case(self.table, 3)["stages"]["7"]["evidence"]
        self.assertTrue(all("static" not in e["key"] for e in plain))

    def test_fallbacks_depend_on_the_size_and_the_registered_tasks(self):
        self.assertEqual(case(self.table, 2)["stages"]["6"]["state"], "runnable")
        self.assertEqual(case(self.table, 4)["stages"]["6"]["state"], "missing")        # above max_Lx
        root, clones = make_project(self, with_task=False)
        no_task = C.generate(root, clones=clones)
        self.assertEqual(case(no_task, 2)["stages"]["6"]["state"], "missing")

    def test_account_files_are_never_evidence(self):
        paths = [e["path"] for e in case(self.table, 2)["stages"]["11"]["evidence"]]
        self.assertEqual(paths, ["work/toy/hw/H0_2x2_ibm_x/counts/c1.json"])

    def test_furthest_stage_stops_at_the_first_gap_and_says_why(self):
        c = case(self.table, 2)                                         # 0 runnable, 1-3 stored, 4 optional, 5 missing
        self.assertEqual(c["furthest_stage"], 4)
        self.assertEqual(c["stopped_because"], "stage 5: missing - nothing for stage 5")
        self.assertEqual(c["highest_stored_stage"], 13)
        self.assertEqual(case(self.table, 3, static=True)["furthest_stage"], 0)    # stage 1 missing for static charges
        self.assertEqual(case(self.table, 3, static=True)["highest_stored_stage"], 7)

    def test_every_stage_that_is_not_stored_has_a_reason(self):
        for c in self.table["cases"]:
            for n, s in c["stages"].items():
                self.assertEqual(sorted(c["stages"], key=int), STAGE_NUMBERS)
                self.assertTrue(s["evidence"] if s["state"] == "stored" else s["why"], (c["id"], n))

    def test_plaquette_case_comes_from_the_gate_table(self):
        plaq = [c for c in self.table["cases"] if c["lattice"] == "plaquette"]
        self.assertEqual(len(plaq), 1)                                   # the second table is not in the clone
        p = plaq[0]
        self.assertEqual([(e["name"], e["model"]) for e in p["encodings"]], [("a", "KS"), ("b", "QLM")])
        self.assertEqual([(e["name"], e["status"]) for e in p["other_rows"]], [("c", "not applicable")])
        self.assertEqual(p["stages"]["1"]["evidence"][0]["path"], "work/toyenc/gt/half.json")
        self.assertEqual(p["stages"]["2"]["n_files"], 5)                 # 2 entries of a, 3 in the folders x, y of b
        self.assertEqual(p["encodings"][0]["archive_folders"], ["a"])
        self.assertEqual(p["encodings"][1]["archive_folders"], ["x", "y"])   # taken from the gate-table row
        self.assertEqual(p["encodings"][0]["evidence_counts"], {"stage2:archive": 2})
        self.assertEqual(p["encodings"][1]["evidence_counts"], {"stage2:archive": 3})

    def test_sources_and_determinism(self):
        self.assertEqual(set(self.table["sources"]), {"toy", "toyenc"})
        self.assertIsNone(self.table["sources"]["toy"]["commit"])        # not a git repository
        again = C.generate(self.root, clones=self.clones)
        self.assertEqual(json.dumps(again, sort_keys=True), json.dumps(self.table, sort_keys=True))
        self.assertEqual(C.render_markdown(again), C.render_markdown(self.table))

    def test_malformed_files_and_rules_are_errors_not_silence(self):
        write(Path(self.clones["toy"]) / "references.json", "{not json")
        with self.assertRaises(ValueError):
            C.generate(self.root, clones=self.clones)
        rules = ladder_rules()
        rules["ladder"]["stages"]["1"]["evidence"][0]["kind"] = "carrier-pigeon"
        write(self.root / "projects" / "toy" / "coverage_rules.json", rules)
        write(Path(self.clones["toy"]) / "references.json", {"references": {}})
        with self.assertRaises(C.RulesError):
            C.generate(self.root, clones=self.clones)
        rules = ladder_rules()
        rules["schema"] = 2
        write(self.root / "projects" / "toy" / "coverage_rules.json", rules)
        with self.assertRaises(C.RulesError):
            C.generate(self.root, clones=self.clones)

    def test_no_rule_files_is_an_error(self):
        with self.assertRaises(C.RulesError):
            C.generate(tmpdir(self), clones={})


class TestLookup(unittest.TestCase):
    def setUp(self):
        root, clones = make_project(self)
        self.table = C.generate(root, clones=clones)

    def ask(self, **req):
        req.setdefault("jmax", 0.5)
        return C.lookup(self.table, req)

    def test_covered_ladder_answers_furthest_stage_and_missing(self):
        r = self.ask(lattice="ladder", Lx=2, g2=4.0)
        self.assertTrue(r["covered"])
        self.assertEqual(r["answer"], "covered")
        self.assertEqual(r["furthest_stage"], 4)                         # stage 4 optional, 5 missing
        self.assertIn("stage 5", r["stopped_because"])
        self.assertEqual([m["stage"] for m in r["missing"]][:1], [5])
        self.assertTrue(r["evidence"])

    def test_other_coupling_turns_stored_stages_into_missing_with_the_stored_value(self):
        r = self.ask(lattice="ladder", Lx=2, g2=4.5)
        self.assertEqual(r["stages"]["3"]["state"], "missing")
        self.assertIn("4.0", r["stages"]["3"]["why"])
        self.assertEqual(r["stages"]["6"]["state"], "missing")           # the registered gate is at the stored coupling
        self.assertEqual(r["furthest_stage"], 0)
        self.assertEqual(self.ask(lattice="ladder", Lx=2, g2=4.0, m=0.75)["stages"]["1"]["state"], "stored")
        self.assertEqual(self.ask(lattice="ladder", Lx=2, g2=4.0, m=0.5)["stages"]["1"]["state"], "missing")

    def test_untagged_evidence_inherits_the_coupling_of_the_stage_3_circuits(self):
        r = self.ask(lattice="ladder", Lx=2, g2=4.0)
        self.assertEqual(r["stages"]["11"]["state"], "stored")
        self.assertIn("inherited", r["stages"]["11"]["coupling_note"])
        self.assertEqual(r["stages"]["8"]["state"], "stored")
        away = self.ask(lattice="ladder", Lx=2, g2=3.0)
        for n in ("6", "8", "11", "13"):
            self.assertEqual(away["stages"][n]["state"], "missing", n)
            self.assertIn("stage 3", away["stages"][n]["why"])
            self.assertIn("4.0", away["stages"][n]["why"])
        self.assertEqual(away["stages"]["2"]["state"], "stored")                      # not coupling-dependent
        # a size whose stage 3 has no circuits at all is not filtered (nothing to inherit from)
        self.assertEqual(self.ask(lattice="ladder", Lx=3, g2=3.0)["stages"]["10"]["state"], "stored")

    def test_stored_beyond_the_gap_is_in_every_answer(self):
        r = self.ask(lattice="ladder", Lx=5, g2=4.0)
        self.assertEqual(r["furthest_stage"], 0)
        self.assertEqual(r["highest_stored_stage"], 2)
        self.assertEqual(r["stored_beyond_gap"], [2])
        self.assertEqual(r["stored_beyond_gap_text"], "stored beyond the gap: stages 2")
        full = self.ask(lattice="ladder", Lx=2, g2=4.0)
        self.assertEqual(full["stored_beyond_gap"], [7, 8, 11, 13])
        self.assertEqual(self.ask(lattice="ladder", Lx=2, g2=3.0)["stored_beyond_gap"], [2])      # 13 no longer counted
        self.assertEqual(self.ask(lattice="plaquette")["stored_beyond_gap_text"], "stored beyond the gap: none")

    def test_sizes_beyond_the_stored_ones_say_so_plainly(self):
        r = self.ask(lattice="ladder", Lx=7, g2=4.0)
        self.assertTrue(r["covered"])
        self.assertTrue(r["stopped_because"].startswith("BEYOND-NOTE stage 5") or "BEYOND-NOTE" in r["stopped_because"])
        self.assertNotIn("BEYOND-NOTE", self.ask(lattice="ladder", Lx=2, g2=4.0)["stopped_because"])    # a stored size
        self.assertNotIn("BEYOND-NOTE", self.ask(lattice="ladder", Lx=7, g2=4.0, static_sites=[0])["stopped_because"])

    def test_size_without_a_case_uses_the_generic_row_with_the_real_size(self):
        r7 = self.ask(lattice="ladder", Lx=7, g2=4.0)
        self.assertEqual(r7["stages"]["7"]["state"], "needs-owner")
        self.assertEqual(r7["stages"]["6"]["state"], "needs-owner")
        r5 = self.ask(lattice="ladder", Lx=5, g2=4.0)
        self.assertEqual(r5["stages"]["7"]["state"], "needs-owner")
        # Lx = 3 has a case; a toy size below max_Lx without a case still gets "runnable" from the fallback
        self.assertEqual(case(self.table, 3)["stages"]["6"]["state"], "runnable")
        self.assertEqual(self.ask(lattice="ladder", Lx=6, g2=4.0)["stages"]["2"]["state"], "stored")

    def test_static_sites_are_matched_against_the_stored_placements(self):
        r = self.ask(lattice="ladder", Lx=3, g2=4.0, static_sites=[2, 0])           # order does not matter
        self.assertEqual(r["stages"]["7"]["state"], "stored")
        self.assertEqual([e["key"] for e in r["stages"]["7"]["evidence"]], ["2x3+static r=1|g2=4.0|2B=0"])
        other = self.ask(lattice="ladder", Lx=3, g2=4.0, static_sites=[0, 5])
        self.assertEqual(other["stages"]["7"]["state"], "missing")
        self.assertIn("[0, 2]", other["stages"]["7"]["why"])                          # names the stored placement
        self.assertIn("[0, 5]", other["stages"]["7"]["why"])
        none = self.ask(lattice="ladder", Lx=6, g2=4.0, static_sites=[0, 2])         # no static case at this size
        self.assertEqual(none["stages"]["7"]["state"], "needs-owner")
        self.assertIn("2x3 sites [0, 2]", none["stages"]["7"]["why"])

    def test_static_sites_select_the_static_case(self):
        r = self.ask(lattice="ladder", Lx=3, g2=4.0, static_sites=[0, 2])
        self.assertEqual(r["stages"]["7"]["state"], "stored")
        self.assertEqual(r["stages"]["3"]["state"], "missing")
        self.assertIn(3, [m["stage"] for m in r["missing"]])
        self.assertEqual(self.ask(lattice="ladder", Lx=3, g2=2.0, static_sites=[0, 2])["stages"]["7"]["state"], "missing")

    def test_plaquette(self):
        r = self.ask(lattice="plaquette")
        self.assertEqual(r["answer"], "covered")
        self.assertEqual([e["name"] for e in r["encodings"]], ["a", "b"])
        self.assertEqual(r["furthest_stage"], 2)                         # stage 3 (adopted circuits) is missing
        far = self.ask(lattice="plaquette", jmax=1.0)
        self.assertEqual(far["answer"], "not covered yet")               # the gate table of j_max = 1 is absent here
        self.assertIn("0.5", far["missing"][0]["what"])

    def test_not_covered_names_the_missing_piece(self):
        cases = {"B": dict(lattice="ladder", Lx=3, g2=4.0, boundary="periodic"),
                 "L": dict(lattice="ladder", Lx=3, g2=4.0, Ly=3),
                 "X": dict(lattice="ladder", Lx=1, g2=4.0),
                 "J": dict(lattice="ladder", Lx=3, g2=4.0, jmax=1.0),
                 "Q": dict(lattice="ladder", Lx=3, g2=4.0, quarks=False)}
        for text, req in cases.items():
            r = self.ask(**req)
            self.assertEqual(r["answer"], "not covered yet", req)
            self.assertEqual(r["missing"][0]["what"], text)
            self.assertIsNone(r["furthest_stage"])
        self.assertIn("only ladders", self.ask(lattice="cube")["missing"][0]["what"])
        self.assertEqual(self.ask(lattice="plaquette", quarks=True)["missing"][0]["what"], "pure gauge only")
        self.assertEqual(self.ask(lattice="plaquette", jmax=1.5)["answer"], "not covered yet")

    def test_malformed_requests_raise_request_error(self):
        bad = [{}, {"lattice": "ladder"}, {"lattice": "ladder", "jmax": True}, {"lattice": 3, "jmax": 0.5},
               {"lattice": "ladder", "jmax": 0.5, "Lx": 3}, {"lattice": "ladder", "jmax": 0.5, "Lx": 3.0, "g2": 4},
               {"lattice": "ladder", "jmax": 0.5, "Lx": True, "g2": 4},
               {"lattice": "ladder", "jmax": 0.5, "Lx": 3, "g2": "4"},
               {"lattice": "ladder", "jmax": 0.5, "Lx": 3, "g2": 4, "static_sites": [0, 0]},
               {"lattice": "ladder", "jmax": 0.5, "Lx": 3, "g2": 4, "static_sites": ["0"]},
               {"lattice": "ladder", "jmax": 0.5, "Lx": 3, "g2": 4, "static_sites": [6]},       # only 0..5 exist
               {"lattice": "ladder", "jmax": 0.5, "Lx": 3, "g2": 4, "quarks": "yes"},
               {"lattice": "ladder", "jmax": 0.5, "Lx": 3, "g2": 4, "colour": 1}, [1, 2], "ladder",
               {"lattice": "ladder", "jmax": 0.5, "Lx": 3, "g2": 0}, {"lattice": "ladder", "jmax": 0.5, "Lx": 3, "g2": -4.0},
               {"lattice": "ladder", "jmax": 0.5, "Lx": 3, "g2": float("nan")},
               {"lattice": "ladder", "jmax": 0.5, "Lx": 3, "g2": float("inf")},
               {"lattice": "ladder", "jmax": 0.5, "Lx": 3, "g2": 4, "m": float("nan")},
               {"lattice": "ladder", "jmax": float("nan"), "Lx": 3, "g2": 4},
               {"lattice": "ladder", "jmax": 0.5, "Lx": 10 ** 30, "g2": 4},
               {"lattice": "ladder", "jmax": 0.5, "Lx": 1001, "g2": 4},
               {"lattice": "ladder", "jmax": 0.5, "Lx": 3, "Ly": 5000, "g2": 4}]
        for req in bad:
            with self.assertRaises(C.RequestError, msg=repr(req)):
                C.lookup(self.table, req)

    def test_the_field_is_named_in_the_error(self):
        for field, req in (("g2", {"lattice": "ladder", "jmax": 0.5, "Lx": 3, "g2": -1}),
                           ("Lx", {"lattice": "ladder", "jmax": 0.5, "Lx": 5000, "g2": 4}),
                           ("m", {"lattice": "ladder", "jmax": 0.5, "Lx": 3, "g2": 4, "m": float("inf")})):
            with self.assertRaises(C.RequestError) as cm:
                C.lookup(self.table, req)
            self.assertIn(field, str(cm.exception))

    def test_lookup_does_not_change_the_table(self):
        before = json.dumps(self.table, sort_keys=True)
        self.ask(lattice="ladder", Lx=2, g2=9.0)
        self.ask(lattice="ladder", Lx=7, g2=4.0, static_sites=[1])
        self.assertEqual(json.dumps(self.table, sort_keys=True), before)


class TestOutputs(unittest.TestCase):
    def test_write_outputs_and_markdown(self):
        root, clones = make_project(self)
        table = C.generate(root, clones=clones)
        out = tmpdir(self) / "cov"
        paths = C.write_outputs(table, str(out))
        self.assertEqual(json.loads(Path(paths["coverage.json"]).read_text()), json.loads(json.dumps(table)))
        md = Path(paths["coverage.md"]).read_text()
        self.assertIn("| ladder-2x3-static |", md)
        self.assertIn("work/toy/counts/", md)
        self.assertIn("## Not covered yet", md)
        self.assertIn("- stored beyond the gap: stages 2, 7", md)                       # ladder-2x3-static
        self.assertIn("archive folders x, y", md)
        self.assertIn("- stored static-charge placements: [0, 2]", md)
        self.assertEqual(md, C.render_markdown(table))


class TestLoadRequest(unittest.TestCase):
    def test_repeated_keys_are_refused_with_the_key_named(self):
        folder = tmpdir(self)
        write(folder / "a.json", '{"lattice": "ladder", "lattice": "plaquette", "jmax": 0.5}')
        with self.assertRaises(C.RequestError) as cm:
            C.load_request(folder / "a.json")
        self.assertIn("'lattice'", str(cm.exception))
        write(folder / "b.json", '{"lattice": "ladder", "static_sites": [1], "jmax": 0.5, "Lx": 2, "g2": 4}')
        self.assertEqual(C.load_request(folder / "b.json")["static_sites"], [1])
        write(folder / "c.json", '{"lattice": "ladder", "x": {"k": 1, "k": 2}}')                # nested repeats too
        with self.assertRaises(C.RequestError):
            C.load_request(folder / "c.json")
        write(folder / "d.json", "{broken")
        with self.assertRaises(ValueError):
            C.load_request(folder / "d.json")


class TestShippedRules(unittest.TestCase):
    def test_rules_files_are_valid_json_with_all_stages(self):
        for repo, section in (("su2qc-skqd", "ladder"), ("su2qc-encoding", "plaquette")):
            rules = json.loads((ROOT / "projects" / repo / "coverage_rules.json").read_text())
            self.assertEqual((rules["schema"], rules["repo"]), (1, repo))
            self.assertEqual(sorted(rules[section]["stages"], key=int), STAGE_NUMBERS)
            for number, spec in rules[section]["stages"].items():
                self.assertTrue("fixed" in spec or spec.get("fallbacks"), (repo, number))
            self.assertIn("*account_check*", rules["never_evidence"])


class TestCommandLine(unittest.TestCase):
    def run_conductor(self, *args):
        return subprocess.run([PY, "-I", "-B", str(ROOT / "conductor.py"), *args], capture_output=True, text=True,
                              timeout=100, cwd=str(tmpdir(self)))

    def test_lookup_exit_codes_and_coverage_files(self):
        if not (ROOT / "work" / "su2qc-skqd").is_dir():
            self.skipTest("the clones are not present")
        folder = tmpdir(self)
        good, bad, malformed = folder / "g.json", folder / "b.json", folder / "m.json"
        write(good, {"lattice": "ladder", "Lx": 2, "jmax": 0.5, "g2": 4.0})
        write(bad, {"lattice": "cube", "jmax": 0.5})
        write(malformed, {"lattice": "ladder", "jmax": 0.5})
        r = self.run_conductor("lookup", str(good))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["answer"], "covered")
        r = self.run_conductor("lookup", str(bad))
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertEqual(json.loads(r.stdout)["answer"], "not covered yet")
        r = self.run_conductor("lookup", str(malformed))
        self.assertEqual(r.returncode, 2)
        self.assertIn("RequestError", r.stderr)
        r = self.run_conductor("coverage", "--out", str(folder / "out"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((folder / "out" / "coverage.json").is_file())
        self.assertTrue((folder / "out" / "coverage.md").is_file())


def ledger_record(task, status="EQUAL"):
    return {"task": task, "task_sha256": "d" * 64, "commit": "33fed93dc8543448e7dc5d28ce0146eb65421cb0",
            "environment": {"name": "coding", "python": "~/py", "python_version": "3.12.16"},
            "inputs": {"a.py": "a" * 64}, "outputs": {"v.json": "c" * 64}, "references": {"v.json": "e" * 64},
            "seeds": [], "harness": "none", "model": "none", "status": status, "refused_by": None, "reason": "",
            "limits": {"cpu_seconds": 30, "mem_bytes": 1 << 30, "cores": 1},
            "run": {"status": "OK", "returncode": 0, "cpu_seconds": 1.5, "peak_rss_bytes": 1 << 20,
                    "wall_seconds": 2.0, "cores": [8]},
            "comparisons": [{"output": "v.json", "equal": status == "EQUAL", "exact": False, "byte_identical": False}]}


class TestEvidenceCommand(unittest.TestCase):
    """Exit codes of ``conductor.py evidence`` on a tiny scratch ledger (the report itself: test_evidence.py)."""

    def run_evidence(self, ledger, out):
        return subprocess.run([PY, "-I", "-B", str(ROOT / "conductor.py"), "evidence", "--ledger", str(ledger),
                               "--out", str(out)], capture_output=True, text=True, timeout=60, cwd=str(tmpdir(self)))

    def make(self, *statuses):
        from engine import ledger as L
        folder = tmpdir(self)
        led = L.Ledger(folder / "ledger" / "runs.jsonl")
        for i, status in enumerate(statuses):
            led.append(ledger_record(f"t.{i}", status))
        return folder, folder / "ledger" / "runs.jsonl"

    def test_all_equal_is_exit_0_and_writes_the_report(self):
        folder, path = self.make("EQUAL", "EQUAL")
        r = self.run_evidence(path, folder / "out")
        self.assertEqual(r.returncode, 0, r.stderr)
        answer = json.loads(r.stdout)
        self.assertTrue(answer["verify"]["ok"] and answer["all_equal"])
        self.assertEqual((answer["n_entries"], answer["n_equal"]), (2, 2))
        self.assertEqual(answer["head"]["seq"], 1)
        self.assertTrue((folder / "out" / "m1-replay.md").is_file())
        self.assertTrue((folder / "out" / "m1-replay.json").is_file())
        report = json.loads((folder / "out" / "m1-replay.json").read_text())
        self.assertFalse(report["ledger"].startswith("/"))                  # the path in the report is project-relative

    def test_a_row_that_is_not_equal_is_exit_1(self):
        folder, path = self.make("EQUAL", "DIFFERENT")
        r = self.run_evidence(path, folder / "out")
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertFalse(json.loads(r.stdout)["all_equal"])
        self.assertTrue((folder / "out" / "m1-replay.md").is_file())       # the report is still written

    def test_a_damaged_chain_is_exit_1(self):
        folder, path = self.make("EQUAL", "EQUAL")
        path.write_text(path.read_text().replace("t.0", "t.9", 1))
        r = self.run_evidence(path, folder / "out")
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertFalse(json.loads(r.stdout)["verify"]["ok"])

    def test_missing_ledger_is_exit_2_with_the_message_on_standard_error(self):
        folder = tmpdir(self)
        r = self.run_evidence(folder / "nope.jsonl", folder / "out")
        self.assertEqual(r.returncode, 2)
        self.assertIn("EvidenceError", r.stderr)


if __name__ == "__main__":
    unittest.main()
