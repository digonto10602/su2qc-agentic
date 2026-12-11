"""Unit tests of two follow-ups of step 2.5 (reports/tests/019): the family files of the count table come from the same
rules as the coverage table's stage-3 evidence, and the stored CZ median of a count file is recomputed from its
per-seed table (made-up files; the real clones are read only for the family-source test)."""
import copy
import glob
import json
import os
import unittest

from _util import ROOT, tmpdir
from engine import coverage
from engine.stages import counts as K
from engine.stages import encoding as E

CLONE = os.path.join(str(ROOT), "work", "su2qc-skqd")


def skqd_rules():
    with open(os.path.join(str(ROOT), "projects", "su2qc-skqd", "coverage_rules.json"), encoding="utf-8") as fh:
        return json.load(fh)


def write_count_file(skqd, name, median, seeds, steps=1):
    folder = skqd / "five_encodings_skqd_v1" / "results" / "counts"
    folder.mkdir(parents=True, exist_ok=True)
    step = {"label": "step", "wires": 12, "cz": {"median": median, "per_seed": {str(i): {"cz": v} for i, v in
                                                                              enumerate(seeds)}},
            "logical_whole_step": {"cx": 1}}
    path = folder / name
    path.write_text(json.dumps({"encoding": "spinnet", "variant": "compressed", "steps": [step] * steps}))
    return path


class TestFamilySources(unittest.TestCase):
    def test_count_table_and_stage_3_evidence_find_the_same_family_files(self):
        rules = skqd_rules()
        found = [os.path.relpath(p, ROOT) for p in K.family_paths(CLONE, rules)]
        table = coverage.generate(str(ROOT))
        evidence = {entry["path"] for case in table["cases"] if "stages" in case and "3" in case["stages"]
                    for entry in case["stages"]["3"]["evidence"] if entry["rule"].startswith("frozen-families")}
        operator = {path for path in found if path.endswith("_operator.json.gz")}
        # the plan's twenty family files: sixteen offered by stage 3, plus the four operator families
        self.assertEqual(len(found), 20)
        self.assertEqual(len(operator), 4)
        self.assertEqual(set(found) - operator, evidence)
        # and the table of counts has exactly one family row per file
        rows = K.best_known(str(ROOT))["rows"]
        self.assertEqual(sorted(r["source"]["path"] for r in rows if r["kind"] == "family"), sorted(found))

    def test_the_patterns_are_those_of_the_stage_3_evidence_rules(self):
        rules = skqd_rules()
        evidence = {rule["id"]: rule["glob"] for rule in rules["ladder"]["stages"]["3"]["evidence"]}
        patterns = K.family_globs(rules)
        self.assertEqual(patterns[:2], [evidence["frozen-families-study-folders"],
                                        evidence["frozen-families-ladder-study"]])
        self.assertEqual(patterns[2:], [entry["glob"] for entry in rules["families"]["also"]])
        # changing the evidence rule changes the count table's pattern with it
        changed = copy.deepcopy(rules)
        for rule in changed["ladder"]["stages"]["3"]["evidence"]:
            if rule["id"] == "frozen-families-ladder-study":
                rule["glob"] = "elsewhere/*.json.gz"
        self.assertIn("elsewhere/*.json.gz", K.family_globs(changed))

    def test_a_named_rule_that_does_not_exist_is_an_error(self):
        rules = skqd_rules()
        rules["families"]["stage3_evidence"].append("no-such-rule")
        with self.assertRaises(ValueError):
            K.family_globs(rules)

    def test_a_file_matched_twice_is_listed_once(self):
        rules = skqd_rules()
        rules["families"]["also"].append({"glob": "ladder_2x5_2x6_v1/families/*_class[AB].json.gz", "why": "overlap"})
        self.assertEqual(K.family_paths(CLONE, rules), K.family_paths(CLONE, skqd_rules()))


class TestCheckedMedian(unittest.TestCase):
    def test_a_median_that_agrees_is_used(self):
        tmp = tmpdir(self)
        path = write_count_file(tmp, "compressed_spinnet_2x2.json", 310, [300, 310, 320])
        rows = E.ladder_rows(str(tmp), "five_encodings_skqd_v1/results/counts/*.json", r"_2x(?P<Lx>\d+)\.json$", str(tmp))
        self.assertEqual(rows[2][0]["n_2q"], 310)
        self.assertEqual(rows[2][0]["file"], str(path))

    def test_even_number_of_seeds_uses_the_mean_of_the_middle_two(self):
        step = {"cz": {"median": 305, "per_seed": {"1": {"cz": 300}, "2": {"cz": 310}}}}
        self.assertEqual(E.checked_cz_median(step, "f.json", 0), 305)

    def test_a_stored_median_that_disagrees_is_refused_naming_the_file(self):
        tmp = tmpdir(self)
        path = write_count_file(tmp, "compressed_spinnet_2x2.json", 305, [300, 310, 320])
        with self.assertRaises(ValueError) as ctx:
            E.ladder_rows(str(tmp), "five_encodings_skqd_v1/results/counts/*.json", r"_2x(?P<Lx>\d+)\.json$", str(tmp),
                          check_median=True)
        self.assertIn(str(path), str(ctx.exception))
        self.assertIn("305", str(ctx.exception))
        self.assertIn("310", str(ctx.exception))

    def test_stage_1_reads_the_stored_median_unchecked_for_now(self):
        # the locked acceptance tests of stage 1 (test_m2_encoding) write made-up medians next to the real per-seed
        # tables; refusing them there needs a change of those tests (the planner's), see the step 2.5 follow-up report
        tmp = tmpdir(self)
        write_count_file(tmp, "compressed_spinnet_2x2.json", 305, [300, 310, 320])
        rows = E.ladder_rows(str(tmp), "five_encodings_skqd_v1/results/counts/*.json", r"_2x(?P<Lx>\d+)\.json$", str(tmp))
        self.assertEqual(rows[2][0]["n_2q"], 305)

    def test_the_count_table_refuses_it_too(self):
        tmp = tmpdir(self)
        write_count_file(tmp, "compressed_spinnet_2x2.json", 305, [300, 310, 320])
        enc = tmpdir(self)
        with self.assertRaises(ValueError) as ctx:
            K.best_known(str(ROOT), clones={"su2qc-skqd": str(tmp), "su2qc-encoding": str(enc)})
        self.assertIn("compressed_spinnet_2x2.json", str(ctx.exception))

    def test_a_missing_or_malformed_per_seed_table_is_refused(self):
        bad = [{"cz": {"median": 1}}, {"cz": {"median": 1, "per_seed": {}}}, {"cz": {"median": 1, "per_seed": [1]}},
               {"cz": {"median": 1, "per_seed": {"1": {"depth": 3}}}}, {"cz": {"median": 1, "per_seed": {"1": {"cz": "1"}}}},
               {"cz": {"per_seed": {"1": {"cz": 1}}}}, {"cz": {"median": True, "per_seed": {"1": {"cz": 1}}}}, {}]
        for step in bad:
            with self.assertRaises(ValueError, msg=json.dumps(step)):
                E.checked_cz_median(step, "f.json", 3)


if __name__ == "__main__":
    unittest.main()
