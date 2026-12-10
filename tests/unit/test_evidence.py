"""Unit tests of engine/evidence.py (step 1.10): the replay report is a view of the ledger and nothing else."""
import json
import os
import unittest

from _util import tmpdir
from engine import evidence as E
from engine import ledger as L

COMMIT = "33fed93dc8543448e7dc5d28ce0146eb65421cb0"


def record(task, status="EQUAL", cpu=2.5, peak=3 * (1 << 20), wall=3.25, comparisons=None, run=True):
    comparisons = comparisons if comparisons is not None else [
        {"output": "validation/x.json", "equal": status == "EQUAL", "exact": False, "byte_identical": False}]
    return {"task": task, "task_sha256": "d" * 64, "commit": COMMIT,
            "environment": {"name": "coding", "python": "~/miniforge3/envs/coding/bin/python",
                            "python_version": "3.12.16"},
            "inputs": {"src/a.py": "a" * 64, "scripts/s.py": "b" * 64},
            "outputs": {"validation/x.json": "c" * 64}, "references": {"validation/x.json": "e" * 64},
            "seeds": [], "harness": "none", "model": "none", "status": status, "refused_by": None, "reason": "",
            "limits": {"cpu_seconds": 30, "mem_bytes": 1 << 30, "cores": 1},
            "run": ({"status": "OK", "returncode": 0, "cpu_seconds": cpu, "peak_rss_bytes": peak,
                     "wall_seconds": wall, "cores": [8]} if run else None),
            "comparisons": comparisons}


class EvidenceCase(unittest.TestCase):
    def setUp(self):
        self.dir = tmpdir(self)
        self.path = self.dir / "ledger" / "runs.jsonl"
        self.led = L.Ledger(self.path)

    def fill(self):
        self.led.append(record("t.a", cpu=1.234, peak=5 * (1 << 20)))
        self.led.append(record("t.b", cpu=10.0, peak=1 << 20, comparisons=[
            {"output": "validation/b.json", "equal": True, "exact": True, "byte_identical": False},
            {"output": "data/side.json", "equal": True, "exact": False, "byte_identical": False}]))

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
        self.assertIn("every row EQUAL: NO", text)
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
        self.assertIn("every row EQUAL: yes", text)
        self.assertIn("| 0 | `t.a` | `33fed93dc854` | EQUAL | 1.23 | 5.0 | 3.25 |", text)
        self.assertIn("| 1 | `t.b` | `33fed93dc854` | EQUAL | 10.00 | 1.0 |", text)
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

    def test_missing_and_empty_ledger(self):
        with self.assertRaises(E.EvidenceError):
            E.build(self.dir / "none.jsonl")
        self.path.parent.mkdir(parents=True)
        self.path.write_text("")
        report = E.build(self.path)
        self.assertEqual(report["n_entries"], 0)
        self.assertIsNone(report["head"])
        self.assertFalse(report["all_equal"])          # no row is no evidence
        self.assertIn("every row EQUAL: NO", E.to_markdown(report))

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
