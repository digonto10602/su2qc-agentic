"""M1 acceptance: the append-only record of every run (engine/ledger.py).  Standard library only.

Kickoff A: "an append-only record of every run: task, commit, environment, input and output hashes, harness and
model".  The ledger is a JSON-lines file with a hash chain (docs/METHODS.md section 4): any edit, removal or
re-ordering of an earlier entry must make verify() fail, and the code must offer no way to change an entry.
"""
import json
import subprocess
import unittest

from _m1util import PY, ROOT, api, tmpdir


def record(i=0, **over):
    r = {"task": f"skqd.gate.T{i}", "commit": "0" * 40, "environment": {"name": "coding", "python": "3.12.16"},
         "inputs": {"scripts/gate_T.py": "a" * 64}, "outputs": {"validation/T.json": "b" * 64},
         "harness": "none", "model": "none", "seeds": [{"name": "rng", "value": 20260914}], "status": "EQUAL"}
    r.update(over)
    return r


class TestLedger(unittest.TestCase):
    def new(self, n=0):
        L = api("ledger")
        path = tmpdir(self) / "ledger.jsonl"
        led = L.Ledger(str(path))
        for i in range(n):
            led.append(record(i))
        return L, led, path

    def test_append_and_read_back(self):
        L, led, path = self.new()
        e0 = led.append(record(0))
        e1 = led.append(record(1, harness="hermes", model="nemotron-test"))
        self.assertEqual([e0["seq"] + 1, e1["record"]["harness"]], [e1["seq"], "hermes"])
        got = L.Ledger(str(path)).entries()                      # a fresh object reads the same file
        self.assertEqual([e["record"]["task"] for e in got], ["skqd.gate.T0", "skqd.gate.T1"])
        self.assertEqual(got[1]["record"], record(1, harness="hermes", model="nemotron-test"))
        self.assertEqual(len(path.read_text().splitlines()), 2)  # one line per entry
        for line in path.read_text().splitlines():
            json.loads(line)
        led.verify()

    def test_required_fields(self):
        L, led, path = self.new()
        for field in ("task", "commit", "environment", "inputs", "outputs", "harness", "model"):
            bad = record()
            del bad[field]
            with self.assertRaises(L.LedgerError, msg=field):
                led.append(bad)
        self.assertEqual(led.entries(), [])
        self.assertFalse(path.exists() and path.read_text().strip())

    def test_earlier_bytes_never_change(self):
        L, led, path = self.new(3)
        before = path.read_bytes()
        led.append(record(3))
        L.Ledger(str(path)).append(record(4))
        after = path.read_bytes()
        self.assertTrue(after.startswith(before))
        self.assertEqual(len(after.splitlines()), 5)

    def test_no_method_changes_an_entry(self):
        L, led, path = self.new(1)
        public = {n for n in dir(led) if not n.startswith("_") and callable(getattr(led, n))}
        self.assertTrue({"append", "entries", "verify", "head"} <= public)
        for word in ("update", "delete", "remove", "truncate", "clear", "rewrite", "pop", "edit", "replace"):
            self.assertFalse([n for n in public if word in n.lower()], word)

    def tamper(self, fn, n=4):
        L, led, path = self.new(n)
        led.verify()
        lines = path.read_text().splitlines(keepends=True)
        path.write_text("".join(fn(lines)))
        return L, L.Ledger(str(path))

    def test_edited_entry_is_detected(self):
        def edit(lines):
            self.assertIn('"EQUAL"', lines[1])
            lines[1] = lines[1].replace('"EQUAL"', '"DIFFERENT"')
            return lines
        L, led = self.tamper(edit)
        with self.assertRaises(L.LedgerError):
            led.verify()

    def test_replaced_entry_with_a_valid_hash_is_detected(self):
        # An entry that is consistent in itself (written by the ledger code into another file) is put in the place
        # of entry 0: only the link from entry 1 back to entry 0 can reveal it.
        L = api("ledger")
        other = tmpdir(self) / "other.jsonl"
        L.Ledger(str(other)).append(record(0, status="DIFFERENT"))
        forged_first = other.read_text().splitlines(keepends=True)[0]
        L, led = self.tamper(lambda lines: [forged_first] + lines[1:])
        with self.assertRaises(L.LedgerError):
            led.verify()
        with self.assertRaises(L.LedgerError):
            led.append(record(9))

    def test_removed_middle_entry_is_detected(self):
        L, led = self.tamper(lambda lines: lines[:1] + lines[2:])
        with self.assertRaises(L.LedgerError):
            led.verify()

    def test_removed_first_entry_is_detected(self):
        L, led = self.tamper(lambda lines: lines[1:])
        with self.assertRaises(L.LedgerError):
            led.verify()

    def test_swapped_entries_are_detected(self):
        L, led = self.tamper(lambda lines: [lines[0], lines[2], lines[1], lines[3]])
        with self.assertRaises(L.LedgerError):
            led.verify()

    def test_forged_line_is_detected(self):
        def forge(lines):
            fake = json.loads(lines[-1])
            fake["seq"] = fake["seq"] + 1
            fake["record"]["task"] = "forged"
            return lines + [json.dumps(fake) + "\n"]
        L, led = self.tamper(forge)
        with self.assertRaises(L.LedgerError):
            led.verify()

    def test_no_append_onto_a_broken_ledger(self):
        L, led = self.tamper(lambda lines: lines[:1] + lines[2:])
        with self.assertRaises(L.LedgerError):
            led.append(record(9))

    def test_cut_tail_is_detected_with_an_anchor(self):
        L, led, path = self.new(3)
        head = led.head()
        self.assertEqual(head["seq"], led.entries()[-1]["seq"])
        led.verify(anchor=head)
        lines = path.read_text().splitlines(keepends=True)
        path.write_text("".join(lines[:-1]))                     # the last entry disappears
        cut = L.Ledger(str(path))
        cut.verify()                                             # a bare chain cannot see a missing tail ...
        with self.assertRaises(L.LedgerError):
            cut.verify(anchor=head)                              # ... the recorded head can
        cut.append(record(7))                                    # re-grown with other content
        with self.assertRaises(L.LedgerError):
            cut.verify(anchor=head)

    def test_secret_values_are_refused(self):
        L, led, path = self.new(1)
        for env in ({"name": "coding", "NVIDIA_API_KEY": "dummy-value-not-a-key"},
                    {"name": "coding", "vars": {"IBM_TOKEN": "dummy-value-not-a-key"}}):
            with self.assertRaises(L.LedgerError):
                led.append(record(1, environment=env))
        self.assertNotIn("dummy-value-not-a-key", path.read_text())
        self.assertEqual(len(led.entries()), 1)

    def test_two_writers_at_once(self):
        L, led, path = self.new(1)
        code = (
            "from engine.ledger import Ledger\n"
            "led = Ledger(sys.argv[1])\n"
            "for i in range(25):\n"
            "    led.append({'task': 'w' + sys.argv[2] + '.' + str(i), 'commit': '0' * 40,\n"
            "                'environment': {'name': 'system'}, 'inputs': {}, 'outputs': {},\n"
            "                'harness': 'none', 'model': 'none'})\n")
        pre = f"import sys; sys.path.insert(0, {str(ROOT)!r})\n"
        procs = [subprocess.Popen([PY, "-I", "-B", "-c", pre + code, str(path), w], stderr=subprocess.PIPE)
                 for w in ("a", "b")]
        errs = [p.communicate(timeout=60)[1] for p in procs]
        self.assertEqual([p.returncode for p in procs], [0, 0], errs)
        fresh = L.Ledger(str(path))
        fresh.verify()
        entries = fresh.entries()
        self.assertEqual(len(entries), 51)
        seqs = [e["seq"] for e in entries]
        self.assertEqual(seqs, list(range(seqs[0], seqs[0] + 51)))
        tasks = [e["record"]["task"] for e in entries]
        for w in ("a", "b"):                                     # each writer's own order is kept
            mine = [t for t in tasks if t.startswith("w" + w)]
            self.assertEqual(mine, [f"w{w}.{i}" for i in range(25)])


if __name__ == "__main__":
    unittest.main()
