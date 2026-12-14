"""Unit tests of the fixes of audit 003 made in plan 003 step 3.0d: N1 (encodings of the report), N5 (stage-6
verdicts, both path bases, unresolved names), N6 (margins and slopes of the extrapolation), N7 (gates on more than
two qubits), N8 (stage 0 plans the local check), N9 (increment as a difference), N12 (generator sources, G2 in the
record), R2b (code-path variables in a task env).  The coverage table comes through the cache, never from an
in-process ``generate`` (see test_m3_coverage)."""
import gzip
import json
import unittest

from _util import ROOT, tmpdir
from engine import coverage, ladder, localcheck, pipeline, registry
from engine.stages import counts, encoding, families, jobs, survey


class TestN1Encodings(unittest.TestCase):
    def test_the_header_names_the_encoding_by_the_rule_of_the_rules_file(self):
        header = {"conventions": "IR qubit k = qiskit qubit k; codec layout of skqd.codec; term order of krylov"}
        self.assertEqual(families.header_encoding(header, str(ROOT)), "skqd.codec")
        for none in ({}, {"conventions": "no layout is named here"}, {"conventions": 3}):
            self.assertEqual(families.header_encoding(none, str(ROOT)), "not stated in the family header")

    def test_without_the_rule_the_encoding_cannot_be_read(self):
        root = tmpdir(self)
        (root / "projects" / "x").mkdir(parents=True)
        (root / "projects" / "x" / "coverage_rules.json").write_text(json.dumps({"schema": 1, "repo": "x"}))
        with self.assertRaises(families.FamilyError):
            families.header_encoding({}, str(root))

    def test_report_names_the_three_encodings_and_says_when_they_differ(self):
        results = {1: {"recommended": "spinnet"}, 3: {"encoding": "skqd.codec"}, 5: {"encoding": "skqd.codec"}}
        out = pipeline._encodings(results)
        self.assertEqual((out["recommended"], out["fetched"], out["counted"], out["same"]),
                         ("spinnet", "skqd.codec", "skqd.codec", False))
        self.assertIn("spinnet", out["note"])
        self.assertIn("skqd.codec", out["note"])
        same = pipeline._encodings({1: {"recommended": "a"}, 3: {"encoding": "a"}, 5: {"encoding": "a"}})
        self.assertIs(same["same"], True)

    def test_a_stage_that_did_not_run_is_none_and_never_same(self):
        out = pipeline._encodings({1: {"recommended": "spinnet"}})
        self.assertEqual((out["fetched"], out["counted"], out["same"]), (None, None, False))
        self.assertIn("not all known", out["note"])
        self.assertEqual(pipeline._encodings({1: None, 3: None})["recommended"], None)


class TestN5Verdicts(unittest.TestCase):
    def test_verdict_rule(self):
        v = jobs.verification_verdict
        self.assertEqual(v({"summary": {"n_circuits": 4, "n_pass": 4}}), "PASS")
        self.assertEqual(v({"summary": {"n_circuits": 4, "n_pass": 3}}), "FAIL")
        self.assertEqual(v({"summary": {"status": "PASS"}}), "PASS")
        self.assertEqual(v({"summary": {"status": "FAIL"}}), "FAIL")
        self.assertEqual(v({"summary": {"status": "PASS", "n_circuits": 4, "n_pass": 3}}), "FAIL")   # one failing indicator
        self.assertEqual(v({"summary": {"status": "FAIL", "n_circuits": 4, "n_pass": 4}}), "FAIL")
        for unknown in ({}, [], None, "PASS", {"summary": 1}, {"summary": {}}, {"summary": {"status": "ERROR"}},
                        {"summary": {"n_circuits": 0, "n_pass": 0}}, {"summary": {"n_circuits": 4}},
                        {"summary": {"n_circuits": True, "n_pass": True}}, {"summary": {"n_circuits": 4.0, "n_pass": 4.0}}):
            self.assertEqual(v(unknown), "UNKNOWN", unknown)

    def clone_with_headers(self):
        clone = tmpdir(self)
        (clone / "study" / "data" / "families").mkdir(parents=True)
        (clone / "study" / "data" / "good.json").write_text(json.dumps({"summary": {"n_circuits": 2, "n_pass": 2}}))
        (clone / "study" / "data" / "bad.json").write_text(json.dumps({"summary": {"n_circuits": 2, "n_pass": 1}}))
        header = {"lattice": "2x2", "verification_files": [
            "data/good.json",                     # relative to the study folder
            "study/data/bad.json",                # relative to the clone (the k5 headers do this)
            "data/missing.json", 7]}
        (clone / "study" / "data" / "families" / "f.json").write_text(json.dumps(header))
        return clone

    def test_names_are_tried_from_the_study_folder_and_from_the_clone_and_the_rest_is_listed(self):
        clone = self.clone_with_headers()
        reader = coverage._Reader(str(clone), str(clone), [])
        rule = {"id": "r", "kind": "header-listed-files", "glob": "study/data/families/*.json",
                "case": {"pointer": "/lattice", "regex": "^2x(?P<Lx>\\d+)$"}, "list_pointer": "/verification_files",
                "relative_to": "../..", "verdict": True}
        hits = coverage._collect(reader, str(clone), rule, {})
        self.assertEqual(sorted((h[2]["path"], h[2]["verdict"]) for h in hits),
                         [("study/data/bad.json", "FAIL"), ("study/data/good.json", "PASS")])
        self.assertEqual(sorted((Lx, item["name"]) for Lx, item in reader.unresolved),
                         [(2, "7"), (2, "data/missing.json")])
        self.assertTrue(all(item["header"] == "study/data/families/f.json" for _, item in reader.unresolved))

    def test_without_the_verdict_flag_the_evidence_has_none(self):
        clone = self.clone_with_headers()
        reader = coverage._Reader(str(clone), str(clone), [])
        rule = {"id": "r", "kind": "files", "glob": "study/data/good.json", "case": "any"}
        self.assertNotIn("verdict", coverage._collect(reader, str(clone), rule, {})[0][2])
        rule["verdict"] = True
        self.assertEqual(coverage._collect(reader, str(clone), rule, {})[0][2]["verdict"], "PASS")

    def test_the_real_stage_6_files_all_have_a_verdict_and_nothing_is_unresolved(self):
        table = coverage.cached(str(ROOT), cache_dir=str(ROOT / "scratch" / "unit-tests" / "_cache"))["table"]
        for case in table["cases"]:
            if case["lattice"] == "ladder" and case["Lx"] in (2, 3, 4) and not case["static"]:
                stage = case["stages"]["6"]
                self.assertTrue(stage["evidence"], case["id"])
                self.assertEqual({e["verdict"] for e in stage["evidence"]}, {"PASS"}, case["id"])
                self.assertNotIn("unresolved", stage, case["id"])


class TestN6Extrapolation(unittest.TestCase):
    def rows(self, **costs):
        return [{"encoding": name, "variant": "v", "step": "s", "n_2q": n, "qubits": 10, "cx": None, "file": "f",
                 "pointer": "/p"} for name, n in costs.items()]

    def test_margins_and_growth_per_column(self):
        by_size = {2: self.rows(a=100, b=130, c=150), 3: self.rows(a=200, b=234, c=290), 4: self.rows(a=300, b=340, c=440)}
        facts = encoding.margins_and_slopes(by_size)
        self.assertEqual(facts["margins"], {"2": {"winner": "a", "runner_up": "b", "margin": 30},
                                            "3": {"winner": "a", "runner_up": "b", "margin": 34},
                                            "4": {"winner": "a", "runner_up": "b", "margin": 40}})
        self.assertEqual(facts["slopes"]["a"], [{"from": 2, "to": 3, "per_column": 100},
                                                {"from": 3, "to": 4, "per_column": 100}])
        self.assertEqual([s["per_column"] for s in facts["slopes"]["b"]], [104, 106])
        text = encoding._extrapolation_text(facts)
        self.assertIn("2x2: 30", text)
        self.assertIn("[104, 106]", text)

    def test_sizes_that_are_not_neighbours_give_a_slope_per_column(self):
        facts = encoding.margins_and_slopes({2: self.rows(a=100, b=150), 4: self.rows(a=300, b=351)})
        self.assertEqual(facts["slopes"]["a"], [{"from": 2, "to": 4, "per_column": 100}])
        self.assertEqual(facts["slopes"]["b"], [{"from": 2, "to": 4, "per_column": 100.5}])

    def test_a_single_encoding_has_no_margin(self):
        self.assertEqual(encoding.margins_and_slopes({2: self.rows(a=1)})["margins"], {})
        self.assertEqual(encoding._extrapolation_text({"margins": {}, "slopes": {}}), "")

    def test_the_real_extrapolated_answer_carries_them(self):
        answer = encoding.recommend({"lattice": "ladder", "Lx": 7, "jmax": 0.5, "g2": 4.0}, project_root=str(ROOT))
        self.assertEqual(answer["basis"], "extrapolated")
        self.assertTrue(answer["margins"])
        self.assertTrue(all(m["margin"] >= 0 for m in answer["margins"].values()))
        self.assertIn("Growth per added column", answer["why"])
        self.assertIn("extrapolation, not by measurement", answer["why"])
        self.assertIn("median_check", answer)                      # the check of the median is still reported


class TestN7ThreeQubitGates(unittest.TestCase):
    def test_a_gate_on_three_qubits_is_an_error_not_a_zero(self):
        self.assertEqual(families.n_two_qubit([["cx", [0, 1]], ["h", [0]], ["cz", [2, 3]]]), 2)
        with self.assertRaises(families.FamilyError) as caught:
            families.n_two_qubit([["cx", [0, 1]], ["ccx", [0, 1, 2]]])
        self.assertIn("ccx", str(caught.exception))

    def test_the_count_tables_refuse_it_too(self):
        folder = tmpdir(self)
        circuit = {"gates": [["ccx", [0, 1, 2]]], "metadata": {"n_2q": 0}}
        path = folder / "f.json.gz"
        with gzip.open(path, "wt") as handle:
            json.dump({"name": "n", "lattice": "2x2", "class": "A", "circuits": [circuit]}, handle)
        with self.assertRaises(families.FamilyError):
            counts._family_facts(str(path))


class TestN8StageZero(unittest.TestCase):
    def test_a_constructed_ladder_with_a_local_check_gets_it_planned(self):
        answer = {"constructed": {"rule": "r", "verified": "v", "local_check": "available"}}
        self.assertEqual(survey.local_check_names(answer, 7), [localcheck.TASK])
        self.assertEqual(survey.local_check_names(answer, 3), [localcheck.TASK])
        self.assertEqual(survey.local_check_names(answer, 2), [])              # the run never reaches stage 3
        self.assertEqual(survey.local_check_names({"constructed": {"local_check": "not available"}}, 7), [])
        self.assertEqual(survey.local_check_names({}, 7), [])

    def test_the_planned_task_is_registered_and_has_a_cost(self):
        envs = registry.load_environments(str(ROOT / "projects" / "environments.json"))
        jobs_ = survey.jobs_for(str(ROOT), [localcheck.TASK], envs)
        self.assertEqual([j["name"] for j in jobs_], [localcheck.TASK])
        self.assertGreater(jobs_[0]["mem_bytes"], 0)

    def test_the_stage_0_handler_plans_it(self):
        seen = {}

        def fake_stage0(jobs_, resources=None):
            seen["names"] = [j["name"] for j in jobs_]
            return {"status": "DONE", "why": "x", "survey": {}, "plan": {}}

        context = {"project_root": str(ROOT), "stop_limit": 13, "environments": None, "resources": None,
                   "wait_seconds": 0, "request": {"lattice": "ladder", "Lx": 7, "jmax": 0.5, "g2": 4.0},
                   "coverage": {"constructed": {"local_check": "available"}}}
        from unittest import mock
        with mock.patch.object(survey, "stage0", fake_stage0):
            survey.handler(context)
        self.assertIn(localcheck.TASK, seen["names"])
        context["coverage"] = {}
        with mock.patch.object(survey, "stage0", fake_stage0):
            survey.handler(context)
        self.assertNotIn(localcheck.TASK, seen["names"])


class TestN9Increment(unittest.TestCase):
    def test_increment_is_the_difference_of_the_totals(self):
        for Lx in (3, 4, 5, 8):
            here = ladder.class_a_counts(Lx, str(ROOT))
            there = ladder.class_a_counts(Lx + 1, str(ROOT))
            self.assertEqual(here["per_column_increment"], there["sum_over_terms"] - here["sum_over_terms"], Lx)


class TestN12Provenance(unittest.TestCase):
    def test_the_table_names_every_source_file_of_the_generator(self):
        import hashlib
        table = coverage.cached(str(ROOT), cache_dir=str(ROOT / "scratch" / "unit-tests" / "_cache"))["table"]
        self.assertEqual({s["path"] for s in table["generator_sources"]}, set(coverage._GENERATOR_SOURCES))
        for source in table["generator_sources"]:
            self.assertEqual(source["sha256"], hashlib.sha256((ROOT / source["path"]).read_bytes()).hexdigest())
        self.assertEqual(table["generator"]["path"], "engine/coverage.py")           # unchanged (locked in m2)

    def test_the_cache_key_follows_every_engine_module_the_generator_imports(self):
        """Audit N-T1: the key must change when ``engine/stages/jobs.py`` (imported inside ``coverage._verdict``) or any
        other module of the build path changes; checked on a scratch copy of ``engine/``, never on the real files."""
        import ast
        import os
        import shutil
        import subprocess
        import sys
        listed = set(coverage._GENERATOR_SOURCES)
        tree = ast.parse((ROOT / "engine" / "coverage.py").read_text())
        wanted = set()
        for node in ast.walk(tree):                           # every relative import of coverage.py, also inside functions
            if isinstance(node, ast.ImportFrom) and node.level == 1:
                for alias in node.names:
                    base = ("engine/" + node.module.replace(".", "/") + "/") if node.module else "engine/"
                    wanted.add(base + alias.name + ".py")
        self.assertEqual(wanted - listed, set())
        self.assertIn("engine/stages/jobs.py", listed)
        self.assertEqual(coverage._GENERATOR_SOURCES[0], "engine/coverage.py")

        project = tmpdir(self)
        (project / "projects" / "x" / "registry").mkdir(parents=True)
        (project / "projects" / "x" / "coverage_rules.json").write_text(json.dumps({"schema": 1, "repo": "x"}))
        copy = tmpdir(self) / "copy"
        shutil.copytree(ROOT / "engine", copy / "engine", ignore=shutil.ignore_patterns("__pycache__"))
        code = ("import sys; sys.path.insert(0, sys.argv[1]); from engine import coverage; "
                "print(coverage.cache_key(sys.argv[2]))")

        def key():
            done = subprocess.run([sys.executable, "-I", "-B", "-c", code, str(copy), str(project)],
                                  capture_output=True, text=True, env={"PATH": os.environ.get("PATH", "")})
            self.assertEqual(done.returncode, 0, done.stderr[-400:])
            return done.stdout.strip()

        base = key()
        self.assertEqual(key(), base)
        for relative in sorted(listed):
            path = copy.joinpath(*relative.split("/"))
            original = path.read_text()
            path.write_text(original + "\n# edited\n")
            self.assertNotEqual(key(), base, relative)
            path.write_text(original)
            self.assertEqual(key(), base, relative)
        other = copy / "engine" / "limits.py"                 # a module the build path does not import: no effect
        other.write_text(other.read_text() + "\n# edited\n")
        self.assertEqual(key(), base)

    def test_a_script_constant_is_read_from_the_script_text(self):
        root = tmpdir(self)
        (root / "s.py").write_text("A = 1\nG2 = 2.5          # the coupling\nG2X = 9\n")
        task = {"name": "t", "project_inputs": ["s.py", "notes.txt"]}
        self.assertEqual(localcheck.script_constant(str(root), task, "G2"), 2.5)
        self.assertEqual(localcheck.script_constant(str(root), task, "A"), 1.0)
        with self.assertRaises(ValueError):
            localcheck.script_constant(str(root), task, "G3")
        with self.assertRaises(ValueError):
            localcheck.script_constant(str(root), {"name": "t"}, "G2")

    def test_the_registered_local_check_script_states_its_coupling(self):
        envs = registry.load_environments(str(ROOT / "projects" / "environments.json"))
        task = registry.load_project_registries(str(ROOT), envs)[localcheck.TASK]
        self.assertGreater(localcheck.script_constant(str(ROOT), task, "G2"), 0)


class TestR2bEnvironmentVariables(unittest.TestCase):
    def check(self, env):
        problems = []

        def bad(text):
            problems.append(text)
            raise registry.RegistryError(text)

        registry._check_env(env, bad)
        return problems

    def test_variables_that_change_where_code_is_found_are_refused(self):
        for name in ("PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "PYTHONUSERBASE", "LD_PRELOAD", "LD_LIBRARY_PATH",
                     "LD_AUDIT", "DYLD_INSERT_LIBRARIES"):
            with self.assertRaises(registry.RegistryError, msg=name):
                self.check({name: "x"})

    def test_ordinary_variables_stay_allowed(self):
        self.assertEqual(self.check({"RAYON_NUM_THREADS": "2", "PYTHONDONTWRITEBYTECODE": "1", "OMP_NUM_THREADS": "1"}), [])


if __name__ == "__main__":
    unittest.main()
