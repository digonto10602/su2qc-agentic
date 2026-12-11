"""M2 acceptance, step 2.5: stage 5 - gate counts against the best known in both repositories, as one generated
table (engine/stages/counts.py).  Standard library only.

Kickoff B.5: "gate counts against the best known in the repositories".  Rows of the table (docs/METHODS.md
section 11), each with the file it was read from:
  kind "family"              one per frozen family file: two-qubit gates recounted from the gate lists (min, max);
  kind "encoding-step"       one per (encoding, variant, step) of the five-encodings count files: CZ of the whole
                             step, median over the recorded transpiler seeds; qubits = wires with ancillas;
  kind "plaquette-headline"  one per final row of a plaquette gate table: CX of the compressed (headline) circuit;
  kind "plaquette-general"   the same row's general circuit.
Best known of a case = the row with the smallest n_2q.max; ties by fewer qubits, then kind and name.  Rows of
different kinds count different things (with or without ancillas, before or after compilation), so the best of the
request's own kind is reported next to the best of any kind.
"""
import os
import re
import unittest

from _m2util import (CLONE_ENC, CLONE_SKQD, COUNTS_DIR, GATE_TABLES, LADDER_STUDY, REPORT004, ROOT, api, count_rows, family_facts,
                     clone_head, family_files, ladder_request, load, measured_ladder_sizes, rel, sha256_file, tmpdir)

_T = {}


def table():
    if "v" not in _T:
        _T["v"] = api("stages.counts").best_known(str(ROOT))
    return _T["v"]


def rows(kind=None, case=None):
    return [r for r in table()["rows"] if (kind is None or r["kind"] == kind) and (case is None or r["case"] == case)]


def comparable(rs):
    """Rows that may be compared: ladder rows, and plaquette rows of the Kogut-Susskind theory only (note N5)."""
    return [r for r in rs if not r.get("model") or r["model"].startswith("Kogut-Susskind")]


def best_of(rs):
    return sorted(comparable(rs), key=lambda r: (r["n_2q"]["max"], r["qubits"], r["kind"], r["name"]))[0]


class TestRows(unittest.TestCase):
    def test_family_rows_are_recounted_from_the_gate_lists(self):
        got = {r["source"]["path"]: r for r in rows("family")}
        self.assertEqual(sorted(got), sorted(rel(f) for f in family_files()))
        for f in family_files():
            mine = family_facts(f)
            r = got[rel(f)]
            self.assertEqual(r["case"], "ladder-" + mine["lattice"])
            self.assertEqual((r["name"], r["class"]), (mine["name"], mine["class"]))
            self.assertEqual(r["n_2q"], {"min": mine["n_2q_min"], "max": mine["n_2q_max"]}, f)
            self.assertEqual(r["qubits"], mine["header"]["n_qubits"])
            self.assertEqual(r["source"]["sha256"], sha256_file(f))

    def test_family_counts_equal_the_stored_tables_of_the_compression_study(self):
        """report004_tables.json names, per lattice and class, the verification file of a family and its 2q range;
        the family header names the same verification file."""
        report = load(REPORT004)
        blocks = {os.path.basename(v["file"]): v for lattice in ("2x4", "2x3") for v in report[lattice].values() if v.get("file")}
        self.assertGreaterEqual(len(blocks), 6)
        got = {r["name"]: r for r in rows("family")}
        matched = 0
        for f in family_files():
            header = family_facts(f)["header"]
            for vf in header.get("verification_files", []):
                block = blocks.get(os.path.basename(vf))
                if block:
                    self.assertEqual((got[header["name"]]["n_2q"]["min"], got[header["name"]]["n_2q"]["max"]),
                                     (block["n_2q_min"], block["n_2q_max"]), header["name"])
                    matched += 1
        self.assertEqual(matched, len(blocks))

    def test_ladder_study_counts_equal_its_stored_results(self):
        got = {r["name"]: r for r in rows("family")}
        seen = 0
        for f in sorted((LADDER_STUDY / "results" / "m2").glob("class[AB]_2x*.json")):
            m = re.fullmatch(r"class([AB])_2x(\d+)\.json", f.name)
            counts = load(f)["gate_counts"]
            r = got[f"2x{m.group(2)}_class{m.group(1)}"]
            self.assertEqual((r["n_2q"]["min"], r["n_2q"]["max"]),
                             (counts["circuit_n2q_after_pp2_min"], counts["circuit_n2q_after_pp2_max"]), f.name)
            self.assertEqual(r["case"], f"ladder-2x{m.group(2)}")
            seen += 1
        self.assertGreaterEqual(seen, 4)

    def test_encoding_step_rows_equal_the_count_files(self):
        mine = [r for Lx in measured_ladder_sizes() for r in count_rows(Lx)]
        self.assertEqual(len(mine), sum(len(load(f)["steps"]) for f in COUNTS_DIR.glob("*_2x*.json")))
        key = lambda case, enc, variant, step: (case, enc, variant, step)
        got = {key(r["case"], r["encoding"], r["variant"], r["step"]): r for r in rows("encoding-step")}
        self.assertEqual(len(got), len(mine))
        for m in mine:
            Lx = re.search(r"_2x(\d+)\.json$", m["file"]).group(1)
            r = got[key(f"ladder-2x{Lx}", m["encoding"], m["variant"], m["step"])]
            self.assertEqual(r["n_2q"], {"min": m["n_2q"], "max": m["n_2q"]})
            self.assertEqual(r["qubits"], m["qubits"])
            self.assertEqual((r["source"]["path"], r["source"]["pointer"]), (rel(m["file"]), m["pointer"]))

    def test_plaquette_rows_equal_the_gate_tables(self):
        for jmax, path in GATE_TABLES.items():
            final = [r for r in load(path)["rows"] if r.get("status") == "final"]
            self.assertTrue(final)
            case = f"plaquette-jmax{jmax}"
            head = {r["name"]: r for r in rows("plaquette-headline", case)}
            general = {r["name"]: r for r in rows("plaquette-general", case)}
            self.assertEqual(sorted(head), sorted(r["encoding"] for r in final))
            for r in final:
                self.assertEqual(head[r["encoding"]]["n_2q"]["max"], r["headline"]["cx"])
                self.assertEqual(general[r["encoding"]]["n_2q"]["max"], r["general"]["cx"])
                self.assertEqual(general[r["encoding"]]["qubits"], r["general"]["qubits"])
                self.assertEqual(head[r["encoding"]]["model"], r["model"])
                self.assertEqual(head[r["encoding"]]["source"]["sha256"], sha256_file(path))

    def test_cases_are_those_of_the_coverage_table(self):
        C = api("coverage")
        cases = {c["id"] for c in C.generate(str(ROOT))["cases"]}
        self.assertTrue({r["case"] for r in table()["rows"]} <= cases)


class TestBest(unittest.TestCase):
    def test_best_known_per_case_is_the_smallest_row(self):
        cases = sorted({r["case"] for r in table()["rows"]})
        self.assertEqual(sorted(table()["best"]), cases)
        for case in cases:
            want = best_of(rows(case=case))
            got = table()["best"][case]
            self.assertEqual((got["kind"], got["name"], got["n_2q"], got["qubits"]),
                             (want["kind"], want["name"], want["n_2q"]["max"], want["qubits"]), case)

    def test_plaquette_best_stays_inside_one_theory(self):
        for jmax in GATE_TABLES:
            best = table()["best"][f"plaquette-jmax{jmax}"]
            self.assertTrue(best["model"].startswith("Kogut-Susskind"), best)
        t = table()
        self.assertIn("plaquette-jmax0.5", t["best_other_models"])
        others = {r["model"] for r in rows(case="plaquette-jmax0.5") if not r["model"].startswith("Kogut-Susskind")}
        self.assertEqual(sorted(t["best_other_models"]["plaquette-jmax0.5"]), sorted(others))

    def test_request_counts_against_the_best_known(self):
        F, K = api("stages.families"), api("stages.counts")
        for Lx in (2, 4):
            request = api("request").validate(ladder_request(Lx))
            run_dir = tmpdir(self)
            fetched = F.fetch(request, project_root=str(ROOT), run_dir=str(run_dir))
            out = K.for_request(request, fetched, table())
            case = f"ladder-2x{Lx}"
            self.assertEqual(out["case"], case)
            self.assertEqual(out["request"], {"family": fetched["family"], "kind": "family", "n_2q": fetched["n_2q"]})
            same = best_of([r for r in rows("family", case) if r["class"] == "A"])
            anyk = best_of(rows(case=case))
            self.assertEqual((out["best_same_kind"]["name"], out["best_same_kind"]["n_2q"]), (same["name"], same["n_2q"]["max"]))
            self.assertEqual((out["best_any_kind"]["name"], out["best_any_kind"]["kind"], out["best_any_kind"]["n_2q"]),
                             (anyk["name"], anyk["kind"], anyk["n_2q"]["max"]))
            self.assertEqual(out["is_best_of_its_kind"], fetched["n_2q"]["max"] == same["n_2q"]["max"])
            self.assertEqual(out["gap_to_best_any_kind"], fetched["n_2q"]["max"] - anyk["n_2q"]["max"])
            self.assertTrue(out["note"])                                    # says that kinds count different things

    def test_written_table(self):
        K = api("stages.counts")
        out_dir = tmpdir(self)
        written = K.write_outputs(table(), str(out_dir))
        self.assertEqual(sorted(os.path.basename(p) for p in written), ["best-known.json", "best-known.md"])
        doc = load(out_dir / "best-known.json")
        self.assertEqual(len(doc["rows"]), len(table()["rows"]))
        self.assertEqual(doc["sources"], table()["sources"])
        text = (out_dir / "best-known.md").read_text()
        for case, best in table()["best"].items():
            self.assertIn(case, text)
            self.assertIn(str(best["n_2q"]), text)
        self.assertEqual(table()["sources"]["su2qc-skqd"]["commit"], clone_head(CLONE_SKQD))
        self.assertEqual(table()["sources"]["su2qc-encoding"]["commit"], clone_head(CLONE_ENC))


if __name__ == "__main__":
    unittest.main()
