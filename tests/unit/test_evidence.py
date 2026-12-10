"""Unit tests of engine/evidence.py (step 1.10): the replay report is a view of the ledger and nothing else."""
import json
import os
import unittest

from _util import tmpdir
from engine import evidence as E
from engine import ledger as L

COMMIT = "33fed93dc8543448e7dc5d28ce0146eb65421cb0"


def record(task, status="EQUAL", cpu=2.5, peak=3 * (1 << 20), wall=3.25, comparisons=None, run=True,
           returncode=0, task_sha="d" * 64):
    comparisons = comparisons if comparisons is not None else [
        {"output": "validation/x.json", "equal": status == "EQUAL", "exact": False, "byte_identical": False}]
    return {"task": task, "task_sha256": task_sha, "commit": COMMIT,
            "environment": {"name": "coding", "python": "~/miniforge3/envs/coding/bin/python",
                            "python_version": "3.12.16"},
            "inputs": {"src/a.py": "a" * 64, "scripts/s.py": "b" * 64},
            "outputs": {"validation/x.json": "c" * 64}, "references": {"validation/x.json": "e" * 64},
            "seeds": [], "harness": "none", "model": "none", "status": status, "refused_by": None, "reason": "",
            "limits": {"cpu_seconds": 30, "mem_bytes": 1 << 30, "cores": 1},
            "run": ({"status": "OK", "returncode": returncode, "cpu_seconds": cpu, "peak_rss_bytes": peak,
                     "wall_seconds": wall, "cores": [8]} if run else None),
            "comparisons": comparisons}


class LedgerFixture(unittest.TestCase):
    """A fresh ledger in a temporary folder; no tests of its own."""

    def setUp(self):
        self.dir = tmpdir(self)
        self.path = self.dir / "ledger" / "runs.jsonl"
        self.led = L.Ledger(self.path)

    def fill(self):
        self.led.append(record("t.a", cpu=1.234, peak=5 * (1 << 20)))
        self.led.append(record("t.b", cpu=10.0, peak=1 << 20, comparisons=[
            {"output": "validation/b.json", "equal": True, "exact": True, "byte_identical": False},
            {"output": "data/side.json", "equal": True, "exact": False, "byte_identical": False}]))


class EvidenceCase(LedgerFixture):
    def test_rows_and_head_come_from_the_ledger(self):
        self.fill()
        report = E.build(self.path)
        self.assertEqual(report["head"], self.led.head())
        self.assertEqual(report["verify"], {"ok": True, "entries": 2, "error": None})
        self.assertEqual([r["seq"] for r in report["rows"]], [0, 1])
        entries = self.led.entries()
        for row, entry in zip(report["rows"], entries):
            self.assertEqual(row["hash"], entry["hash"])
            self.assertEqual(row["prev"], entry["prev"])
            self.assertEqual(row["task"], entry["record"]["task"])
            self.assertEqual(row["commit"], COMMIT)
            self.assertEqual(row["cpu_seconds"], entry["record"]["run"]["cpu_seconds"])
            self.assertEqual(row["peak_rss_bytes"], entry["record"]["run"]["peak_rss_bytes"])
            self.assertEqual(row["n_inputs"], 2)
        self.assertEqual(report["rows"][1]["comparisons"][1]["exact"], False)
        self.assertEqual(len(report["rows"][1]["comparisons"]), 2)
        self.assertTrue(report["all_equal"])
        self.assertEqual((report["n_entries"], report["n_equal"]), (2, 2))

    def test_a_row_that_is_not_equal_is_named_and_breaks_all_equal(self):
        self.fill()
        self.led.append(record("t.c", status="DIFFERENT"))
        self.led.append(record("t.d", status="REFUSED", run=False, comparisons=[]))
        report = E.build(self.path)
        self.assertFalse(report["all_equal"])
        self.assertEqual((report["n_entries"], report["n_equal"]), (4, 2))
        refused = report["rows"][3]
        self.assertIsNone(refused["cpu_seconds"])
        self.assertIsNone(refused["peak_rss_bytes"])
        text = E.to_markdown(report)
        self.assertIn("all EQUAL over the latest rows: NO", text)
        self.assertIn("## Rows that are not EQUAL", text)
        self.assertIn("`t.c`: DIFFERENT", text)
        self.assertIn("`t.d`: REFUSED", text)

    def test_markdown_quotes_head_verify_and_numbers(self):
        self.fill()
        report = E.build(self.path)
        head = self.led.head()
        text = E.to_markdown(report)
        self.assertIn(f"`seq` = {head['seq']}, `hash` = `{head['hash']}`", text)
        self.assertIn("PASS, 2 entries", text)
        self.assertIn("all EQUAL over the latest rows: yes", text)
        self.assertIn("| 0 | `t.a` | `33fed93dc854` | EQUAL | 0 | 1.23 | 5.0 | 3.25 |", text)
        self.assertIn("| 1 | `t.b` | `33fed93dc854` | EQUAL | 0 | 10.00 | 1.0 |", text)
        self.assertIn("| 1 | `t.b` | `data/side.json` | yes | no | no |", text)
        self.assertIn("| 1 | `t.b` | `validation/b.json` | yes | yes | no |", text)

    def test_a_damaged_chain_gives_no_rows(self):
        self.fill()
        text = self.path.read_text()
        self.path.write_text(text.replace("t.a", "t.z", 1))
        report = E.build(self.path)
        self.assertFalse(report["verify"]["ok"])
        self.assertIn("FAIL", E.to_markdown(report))
        self.assertEqual(report["rows"], [])
        self.assertIsNone(report["head"])
        self.assertFalse(report["all_equal"])

    def test_a_cut_tail_is_not_hidden_by_the_report(self):
        self.fill()
        lines = self.path.read_text().split("\n")[:-2]       # drop the last entry: the chain is still valid
        self.path.write_text("\n".join(lines) + "\n")
        report = E.build(self.path)
        self.assertEqual(report["n_entries"], 1)
        self.assertEqual(report["head"]["seq"], 0)
        # without an external anchor the chain is still valid: the report must not claim more than that (N6)
        self.assertTrue(report["verify"]["ok"])
        self.assertIsNone(report["anchor"])
        text = E.to_markdown(report)
        self.assertNotIn("with the head as anchor", text)
        self.assertIn("no external anchor", text)
        self.assertIn("detectable only against a head recorded outside this ledger", text)


class TestSupersededAndAnchor(LedgerFixture):
    """Audit 001 N6 (external anchor), N8 (gate exit column) and superseded entries (fix report 001)."""

    def test_the_latest_entry_of_a_task_is_its_row_and_earlier_ones_are_superseded(self):
        self.led.append(record("t.a", status="DIFFERENT", task_sha="1" * 64))    # seq 0, replaced below
        self.led.append(record("t.b"))                                           # seq 1
        self.led.append(record("t.a", task_sha="2" * 64, cpu=7.0))               # seq 2, latest of t.a
        report = E.build(self.path)
        self.assertEqual([(r["seq"], r["task"]) for r in report["rows"]], [(1, "t.b"), (2, "t.a")])
        self.assertEqual(report["superseded"], [{"seq": 0, "task": "t.a", "task_sha256": "1" * 64,
                                                 "status": "DIFFERENT", "hash": self.led.entries()[0]["hash"],
                                                 "superseded_by": 2}])
        self.assertEqual((report["n_entries"], report["n_tasks"], report["n_equal"]), (3, 2, 2))
        self.assertTrue(report["all_equal"])                   # over the latest rows only
        self.assertEqual(report["not_reproducible"], [])       # seq 0 had another task definition
        text = E.to_markdown(report)
        self.assertIn("2 tasks, 2 with status EQUAL; all EQUAL over the latest rows: yes", text)
        self.assertIn("Ledger entries: 3, of which 1 superseded", text)
        self.assertIn("## Superseded entries", text)
        self.assertIn(f"| 0 | `t.a` | `{'1' * 16}` | DIFFERENT |", text)
        self.assertNotIn("## Rows that are not EQUAL", text)
        self.assertNotIn("| 0 | `t.a` | `33fed93dc854`", text)  # the superseded entry is not a row

    def test_a_latest_entry_that_is_not_equal_breaks_all_equal(self):
        self.led.append(record("t.a"))
        self.led.append(record("t.a", status="DIFFERENT"))
        report = E.build(self.path)
        self.assertFalse(report["all_equal"])
        self.assertEqual([r["seq"] for r in report["rows"]], [1])
        self.assertIn("all EQUAL over the latest rows: NO", E.to_markdown(report))

    def test_an_external_anchor_detects_a_cut_tail(self):
        self.fill()
        anchor = self.led.head()                              # recorded outside, e.g. in a gate report
        report = E.build(self.path, anchor=anchor, anchor_source="reports/tests/999")
        self.assertTrue(report["verify"]["ok"])
        self.assertEqual(report["anchor"], {**anchor, "source": "reports/tests/999"})
        text = E.to_markdown(report)
        self.assertIn(f"with the external anchor `seq` = {anchor['seq']}, `hash` = `{anchor['hash']}`", text)
        self.assertIn("recorded outside this ledger in reports/tests/999", text)
        lines = self.path.read_text().split("\n")[:-2]
        self.path.write_text("\n".join(lines) + "\n")         # cut the last entry: still a valid chain
        report = E.build(self.path, anchor=anchor, anchor_source="reports/tests/999")
        self.assertFalse(report["verify"]["ok"])
        self.assertIn("tail was cut", report["verify"]["error"])
        self.assertEqual(report["rows"], [])
        self.assertFalse(report["all_equal"])
        self.assertIn("FAIL", E.to_markdown(report))

    def test_a_replaced_anchor_entry_is_detected(self):
        self.fill()
        report = E.build(self.path, anchor={"seq": 0, "hash": "f" * 64})
        self.assertFalse(report["verify"]["ok"])
        self.assertIn("differs from the anchor", report["verify"]["error"])

    def test_a_malformed_anchor_is_refused(self):
        self.fill()
        for bad in ({"seq": 0}, {"seq": -1, "hash": "a" * 64}, {"seq": True, "hash": "a" * 64},
                    {"seq": 0, "hash": "A" * 64}, {"seq": 0, "hash": "a" * 63}, "0:abc"):
            with self.assertRaises(E.EvidenceError, msg=repr(bad)):
                E.build(self.path, anchor=bad)

    def test_the_gate_exit_column_marks_a_gate_whose_own_verdict_is_failure(self):
        self.led.append(record("t.ok"))
        self.led.append(record("t.fail_as_stored", returncode=1))     # EQUAL: expected exit 1 reproduced
        self.led.append(record("t.refused", status="REFUSED", run=False, comparisons=[]))
        text = E.to_markdown(E.build(self.path))
        self.assertIn("| 0 | `t.ok` | `33fed93dc854` | EQUAL | 0 |", text)
        self.assertIn("| 1 | `t.fail_as_stored` | `33fed93dc854` | EQUAL | **1 (gate's own verdict: failure)** |",
                      text)
        self.assertIn("| 2 | `t.refused` | `33fed93dc854` | REFUSED | - |", text)
        self.assertIn("EQUAL means that the replay reproduced the stored result, **not** that the gate passed", text)


class TestOutcomeTexts(LedgerFixture):
    """Fix 001 follow-up N-a: the explanation of the ledger check follows its outcome."""

    def edit_first_entry(self):
        text = self.path.read_text()
        self.path.write_text(text.replace("t.a", "t.z", 1))

    def test_anchor_mismatch_is_not_explained_as_a_pass(self):
        self.fill()
        text = E.to_markdown(E.build(self.path, anchor={"seq": 1, "hash": "f" * 64}, anchor_source="report X"))
        self.assertIn("recorded outside this ledger in report X): FAIL, entry 1 differs from the anchor", text)
        self.assertIn("does not match the external anchor or its hash chain is broken", text)
        self.assertNotIn("still in its place", text)
        self.assertIn("**Rows**: none, because the ledger check failed; all EQUAL over the latest rows: NO.", text)
        self.assertNotIn("Ledger entries: 0", text)

    def test_a_cut_tail_against_the_anchor_is_not_explained_as_a_pass(self):
        self.fill()
        anchor = self.led.head()
        lines = self.path.read_text().split("\n")[:-2]
        self.path.write_text("\n".join(lines) + "\n")
        text = E.to_markdown(E.build(self.path, anchor=anchor, anchor_source="report X"))
        self.assertIn("FAIL", text)
        self.assertIn("tail was cut", text)
        self.assertNotIn("still in its place", text)

    def test_an_edited_chain_without_anchor_is_not_explained_as_a_pass(self):
        self.fill()
        self.edit_first_entry()
        text = E.to_markdown(E.build(self.path))
        self.assertIn("no external anchor): FAIL, ledger line 1", text)
        self.assertIn("The hash chain is broken", text)
        self.assertNotIn("The chain shows that no entry was edited", text)
        self.assertNotIn("the head below is quoted", text)

    def test_an_edited_chain_with_anchor_is_not_explained_as_a_pass(self):
        self.fill()
        anchor = self.led.head()
        self.edit_first_entry()
        text = E.to_markdown(E.build(self.path, anchor=anchor, anchor_source="report X"))
        self.assertIn("FAIL", text)
        self.assertNotIn("still in its place", text)

    def test_an_anchor_without_source_says_so(self):
        self.fill()
        report = E.build(self.path, anchor=self.led.head())
        self.assertIsNone(report["anchor"]["source"])
        text = E.to_markdown(report)
        self.assertIn("recorded outside this ledger (where it was recorded is not stated)): PASS", text)
        self.assertNotIn("given by the caller", text)
        self.assertNotIn(" in None", text)


class TestSameDefinitionNotEqual(LedgerFixture):
    """Re-audit 002 note 2: a non-EQUAL replay of the same task definition is not hidden by a later EQUAL."""

    def test_an_earlier_different_with_the_same_task_hash_breaks_all_equal(self):
        self.led.append(record("t.a", status="DIFFERENT"))         # seq 0, same task_sha256 ("d" * 64)
        self.led.append(record("t.b"))
        self.led.append(record("t.a"))                             # seq 2: EQUAL, same definition
        report = E.build(self.path)
        self.assertEqual((report["n_tasks"], report["n_equal"]), (2, 2))
        self.assertFalse(report["all_equal"])
        self.assertEqual([(c["seq"], c["task"], c["status"]) for c in report["not_reproducible"]],
                         [(0, "t.a", "DIFFERENT")])
        text = E.to_markdown(report)
        self.assertIn("all EQUAL over the latest rows: NO (`t.a` has a non-EQUAL replay of the same task "
                      "definition at seq 0 (DIFFERENT))", text)
        self.assertIn("## Tasks not reproduced: non-EQUAL replays of the same task definition", text)
        self.assertIn(f"| 0 | `t.a` | `{'d' * 16}` | DIFFERENT |", text)

    def test_failed_counts_and_refused_does_not(self):
        self.led.append(record("t.a", status="FAILED"))
        self.led.append(record("t.b", status="REFUSED", run=False, comparisons=[]))
        self.led.append(record("t.a"))
        self.led.append(record("t.b"))
        report = E.build(self.path)
        self.assertEqual([(c["seq"], c["status"]) for c in report["not_reproducible"]], [(0, "FAILED")])
        self.assertFalse(report["all_equal"])

    def test_a_changed_definition_does_not_count_against_the_task(self):
        self.led.append(record("t.a", status="DIFFERENT", task_sha="1" * 64))
        self.led.append(record("t.a", status="FAILED", task_sha="1" * 64))
        self.led.append(record("t.a", task_sha="2" * 64))
        report = E.build(self.path)
        self.assertEqual(report["not_reproducible"], [])
        self.assertTrue(report["all_equal"])
        self.assertEqual(len(report["superseded"]), 2)
        self.assertNotIn("## Tasks not reproduced", E.to_markdown(report))


class TestEvidenceCommandLine(LedgerFixture):
    def run_conductor(self, *args):
        import subprocess
        from _util import PY, ROOT
        return subprocess.run([PY, "-I", "-B", str(ROOT / "conductor.py"), "evidence", "--ledger", str(self.path),
                               "--out", str(self.dir / "out"), *args], capture_output=True, text=True, timeout=60)

    def test_anchor_options(self):
        self.fill()
        head = self.led.head()
        good = self.run_conductor("--anchor-seq", str(head["seq"]), "--anchor-hash", head["hash"],
                                  "--anchor-source", "reports/tests/999")
        self.assertEqual(good.returncode, 0, good.stderr)
        self.assertEqual(json.loads(good.stdout)["anchor"], {**head, "source": "reports/tests/999"})
        self.assertIn("recorded outside this ledger in reports/tests/999", (self.dir / "out" / "m1-replay.md").read_text())
        wrong = self.run_conductor("--anchor-seq", "5", "--anchor-hash", head["hash"])
        self.assertEqual(wrong.returncode, 1)                  # the tail is shorter than the anchor says
        self.assertFalse(json.loads(wrong.stdout)["verify"]["ok"])
        for half in (("--anchor-seq", "1"), ("--anchor-hash", head["hash"]), ("--anchor-source", "x")):
            p = self.run_conductor(*half)
            self.assertEqual(p.returncode, 2, half)
            self.assertIn("anchor", p.stderr)
        plain = self.run_conductor()
        self.assertEqual(plain.returncode, 0, plain.stderr)
        self.assertIsNone(json.loads(plain.stdout)["anchor"])

    def test_a_same_definition_non_equal_replay_is_exit_1(self):
        self.led.append(record("t.a", status="DIFFERENT"))
        self.led.append(record("t.a"))
        p = self.run_conductor()
        self.assertEqual(p.returncode, 1, p.stderr)
        out = json.loads(p.stdout)
        self.assertFalse(out["all_equal"])
        self.assertEqual(out["not_reproducible"], [[0, "t.a", "DIFFERENT"]])

    def test_missing_and_empty_ledger(self):
        with self.assertRaises(E.EvidenceError):
            E.build(self.dir / "none.jsonl")
        self.path.parent.mkdir(parents=True)
        self.path.write_text("")
        report = E.build(self.path)
        self.assertEqual(report["n_entries"], 0)
        self.assertIsNone(report["head"])
        self.assertFalse(report["all_equal"])          # no row is no evidence
        self.assertIn("all EQUAL over the latest rows: NO", E.to_markdown(report))

    def test_write_outputs_is_deterministic_and_the_json_twin_matches(self):
        self.fill()
        out = self.dir / "out"
        report, paths = E.generate(self.path, out)
        self.assertEqual([os.path.basename(p) for p in paths], ["m1-replay.md", "m1-replay.json"])
        first = [open(p, "rb").read() for p in paths]
        E.generate(self.path, out)
        self.assertEqual(first, [open(p, "rb").read() for p in paths])
        with open(paths[1], encoding="utf-8") as fh:
            self.assertEqual(json.load(fh), report)
        self.assertEqual(first[0].decode("utf-8"), E.to_markdown(report))

    def test_the_report_adds_no_path_of_the_machine(self):
        self.fill()
        report = E.build(self.path)
        text = E.to_markdown(report) + json.dumps(report)
        self.assertNotIn(os.path.expanduser("~"), text.replace(str(self.path), ""))


if __name__ == "__main__":
    unittest.main()
