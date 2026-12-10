"""Unit tests of engine/ledger.py (step 1.4): the chain, its defects, locking, and the secret check."""
import fcntl
import hashlib
import json
import os
import subprocess
import time
import unittest
from unittest import mock

from _util import CHILD_GUARD, PY, ROOT, mark_children, tmpdir
from engine import ledger as G


def rec(i=0, **over):
    r = {"task": f"t{i}", "commit": "c" * 40, "environment": {"name": "coding", "python": "3.12"},
         "inputs": {"src/a.py": "a" * 64}, "outputs": {"validation/x.json": "b" * 64}, "harness": "none",
         "model": "none", "status": "EQUAL"}
    r.update(over)
    return r


class LedgerCase(unittest.TestCase):
    def setUp(self):
        self.dir = tmpdir(self)
        self.path = self.dir / "sub" / "ledger.jsonl"
        self.led = G.Ledger(self.path)

    def lines(self):
        return self.path.read_text().split("\n")[:-1]

    def fill(self, n):
        for i in range(n):
            self.led.append(rec(i))

    def put(self, lines):
        self.path.write_text("".join(line + "\n" for line in lines))

    def assertBroken(self, why=""):
        with self.assertRaises(G.LedgerError, msg=why):
            G.Ledger(self.path).verify()
        with self.assertRaises(G.LedgerError, msg=why):
            G.Ledger(self.path).entries()
        with self.assertRaises(G.LedgerError, msg=why):
            G.Ledger(self.path).head()
        before = self.path.read_bytes()
        with self.assertRaises(G.LedgerError, msg=why):
            G.Ledger(self.path).append(rec(99))
        self.assertEqual(self.path.read_bytes(), before, "append wrote onto a damaged ledger")


class TestChain(LedgerCase):
    def test_format_hash_and_genesis(self):
        e0 = self.led.append(rec(0))
        e1 = self.led.append(rec(1))
        self.assertEqual((e0["seq"], e1["seq"]), (0, 1))
        self.assertEqual(e0["prev"], "0" * 64)
        self.assertEqual(e1["prev"], e0["hash"])
        body = json.dumps({"seq": 0, "prev": "0" * 64, "record": rec(0)}, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=True)
        self.assertEqual(e0["hash"], hashlib.sha256(body.encode()).hexdigest())      # METHODS section 4, written out
        self.assertEqual(self.lines()[0], json.dumps(e0, sort_keys=True, separators=(",", ":"), ensure_ascii=True))
        self.assertTrue(self.path.read_bytes().endswith(b"\n"))
        self.assertEqual(self.led.verify(), 2)
        self.assertEqual(self.led.head(), {"seq": 1, "hash": e1["hash"]})

    def test_empty_and_missing_ledger(self):
        self.assertEqual(self.led.entries(), [])
        self.assertIsNone(self.led.head())
        self.assertEqual(self.led.verify(), 0)
        self.assertFalse(self.path.exists() or self.path.parent.exists())          # reading creates nothing
        self.path.parent.mkdir()
        self.path.write_bytes(b"")
        self.assertEqual((self.led.verify(), self.led.head()), (0, None))
        self.led.append(rec())                                                     # an empty file is a fresh ledger
        self.assertEqual(self.led.verify(), 1)

    def test_unicode_and_non_ascii_content_round_trips(self):
        e = self.led.append(rec(0, note="Zürich   \U0001F600", environment={"name": "käse"}))
        self.assertEqual(self.led.entries()[0]["record"]["note"], "Zürich   \U0001F600")
        self.assertTrue(all(ord(c) < 128 for c in self.path.read_text()))
        self.assertEqual(self.led.verify(), 1)
        self.assertEqual(e["record"]["environment"]["name"], "käse")

    def test_returned_entry_and_stored_record_are_copies(self):
        r = rec(0)
        e = self.led.append(r)
        r["status"] = "changed later"
        e["record"]["status"] = "changed later too"
        self.assertEqual(self.led.entries()[0]["record"]["status"], "EQUAL")
        self.assertEqual(self.led.verify(), 1)

    def test_every_single_byte_edit_of_a_line_is_detected(self):
        self.fill(2)
        original = self.path.read_bytes()
        first_line = original.split(b"\n")[0]
        for position in range(0, len(first_line), 7):               # a sample over the whole line
            damaged = bytearray(original)
            damaged[position] = damaged[position] ^ 0x01
            self.path.write_bytes(bytes(damaged))
            with self.assertRaises(G.LedgerError, msg=position):
                G.Ledger(self.path).verify()
        self.path.write_bytes(original)
        self.assertEqual(G.Ledger(self.path).verify(), 2)


class TestDefects(LedgerCase):
    def setUp(self):
        super().setUp()
        self.fill(4)
        self.good = self.lines()

    def test_whitespace_only_change_is_detected(self):
        entry = json.loads(self.good[1])
        self.put([self.good[0], json.dumps(entry, indent=1).replace("\n", " ")] + self.good[2:])
        self.assertBroken("re-formatted line")
        self.put(self.good[:1] + [self.good[1].replace('"hash":', '"hash" :')] + self.good[2:])
        self.assertBroken("space before colon")

    def test_torn_tail_blank_line_and_garbage(self):
        self.path.write_text("\n".join(self.good))                  # last line without its newline
        self.assertBroken("torn tail")
        self.put(self.good[:2] + [""] + self.good[2:])
        self.assertBroken("blank line")
        self.put(self.good + ["not json"])
        self.assertBroken("garbage")
        self.path.write_bytes(("\n".join(self.good) + "\n").encode() + b"\xff\n")
        self.assertBroken("invalid UTF-8")

    def test_entry_shape(self):
        entry = json.loads(self.good[-1])
        for mutate in (lambda e: e.update(extra=1), lambda e: e.pop("hash"), lambda e: e.update(seq=str(e["seq"])),
                       lambda e: e.update(seq=True if e["seq"] == 1 else e["seq"] + 0.0), lambda e: e.update(hash="A" * 64),
                       lambda e: e.update(hash=e["hash"][:-1]), lambda e: e.update(prev=None)):
            damaged = json.loads(self.good[-1])
            mutate(damaged)
            self.put(self.good[:-1] + [G.canonical(damaged)])
            self.assertBroken(str(damaged)[:60])
        self.put(self.good[:-1] + [json.dumps([entry])])
        self.assertBroken("a list, not an object")

    def test_repeated_key_in_a_line(self):
        line = self.good[-1]
        self.put(self.good[:-1] + [line[:-1] + ',"seq":3}'])
        self.assertBroken("repeated key")

    def test_replaced_record_with_recomputed_hash_breaks_the_next_link(self):
        entry = json.loads(self.good[1])
        entry["record"]["status"] = "DIFFERENT"
        entry["hash"] = G.entry_hash(entry["seq"], entry["prev"], entry["record"])
        self.put(self.good[:1] + [G.canonical(entry)] + self.good[2:])
        self.assertBroken("self-consistent forgery in the middle")

    def test_rewriting_the_whole_chain_is_only_visible_through_an_anchor(self):
        head = self.led.head()
        other = G.Ledger(self.dir / "other.jsonl")
        for i in range(4):
            other.append(rec(i, status="FORGED"))
        self.put([line for line in (self.dir / "other.jsonl").read_text().split("\n") if line])
        self.assertEqual(G.Ledger(self.path).verify(), 4)                   # a valid chain by itself ...
        with self.assertRaises(G.LedgerError):
            G.Ledger(self.path).verify(anchor=head)                         # ... but not the one that was anchored

    def test_anchor_checks(self):
        head = self.led.head()
        self.assertEqual(self.led.verify(anchor=head), 4)
        self.assertEqual(self.led.verify(anchor={"seq": 0, "hash": json.loads(self.good[0])["hash"]}), 4)
        for bad in ({"seq": 3, "hash": "0" * 64}, {"seq": 4, "hash": head["hash"]}, {"seq": 3}, {"hash": "x"},
                    {"seq": -1, "hash": head["hash"]}, {"seq": True, "hash": head["hash"]}, [3, head["hash"]],
                    "x", {"seq": 3, "hash": head["hash"], "extra": 1}):
            with self.assertRaises(G.LedgerError, msg=str(bad)):
                self.led.verify(anchor=bad)
        self.put(self.good[:3])
        with self.assertRaises(G.LedgerError):
            G.Ledger(self.path).verify(anchor=head)


class TestRecords(LedgerCase):
    def refused(self, record, why=""):
        with self.assertRaises(G.LedgerError, msg=why):
            self.led.append(record)
        self.assertFalse(self.path.exists(), why)

    def test_types_of_required_fields(self):
        for field in ("task", "commit", "harness", "model"):
            self.refused(rec(**{field: ""}), field)
            self.refused(rec(**{field: 5}), field)
            self.refused(rec(**{field: None}), field)
        for field in ("environment", "inputs", "outputs"):
            self.refused(rec(**{field: []}), field)
            self.refused(rec(**{field: "x"}), field)
        self.refused([1, 2], "list")
        self.refused(None, "None")

    def test_values_json_cannot_hold(self):
        self.refused(rec(x=float("nan")), "nan")
        self.refused(rec(x=[1, float("inf")]), "inf")
        self.refused(rec(x=(1, 2)), "tuple")
        self.refused(rec(x={1: "a"}), "int key")
        self.refused(rec(x=b"bytes"), "bytes")
        self.refused(rec(x={"a": {1, 2}}), "set")
        self.refused(rec(x=object()), "object")

    def test_integers_floats_flags_and_null_are_kept_as_they_are(self):
        self.led.append(rec(x=[1, 1.0, True, None, 2 ** 70, -0.0, 1e-300]))
        got = self.led.entries()[0]["record"]["x"]
        self.assertEqual([type(v) for v in got], [int, float, bool, type(None), int, float, float])
        self.assertEqual(got[4], 2 ** 70)

    def test_secret_names_in_any_spelling(self):
        for env in ({"NVIDIA_API_KEY": "v"}, {"apiKey": "v"}, {"IBM-Token": "v"}, {"x": {"db.password": "v"}},
                    {"x": [{"client_secret": "v"}]}, {"AccessKey": "v"}, {"credentials": {}}, {"SSH_PRIVATE_KEY": "v"},
                    {"MyToken2": "v"}, {"APIKEY": "v"}):
            self.refused(rec(environment=env), str(env))
        self.refused(rec(**{"api_key": "v"}), "top-level field name")
        self.refused(rec(extra={"GITHUB_TOKEN": "v"}), "nested under another field")

    def test_secret_values_of_known_shapes(self):
        shapes = ["nvapi-AbCdEf0123456789", "sk-abcdefgh12345678ABCDEFGH", "-----BEGIN OPENSSH PRIVATE KEY-----",
                  "ghp_" + "a" * 36, "AKIA" + "A" * 16, "xoxb-1234567890-abcdef", "hf_" + "a" * 30,
                  "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abc-DEF", "Bearer abcdefghijklmnopqrstu"]
        for value in shapes:
            self.refused(rec(environment={"name": value}), value)
            self.refused(rec(notes=[value]), value)
            self.refused(rec(outputs={"x.json": value}), "value in a path map")
            self.refused(rec(inputs={value: "a" * 64}), "key that is a secret shape")

    def test_ordinary_content_is_not_mistaken_for_a_secret(self):
        record = rec(0, environment={"name": "coding", "monkey": 1, "keyboard": "us", "tokenizer": "bpe",
                                     "python": "3.12.16"},
                     inputs={"src/skqd/token_ring.py": "a" * 64, "data/api_key_notes.md": "b" * 64},
                     outputs={"validation/E2.json": "c" * 64}, references={"validation/E2.json": None},
                     seeds=[{"name": "rng", "value": 20260914, "where": "scripts/gate_E2.py:40"}],
                     note="sk-learn style names are fine: sk-x; hash " + "f" * 64 + " commit " + "0" * 40)
        self.led.append(record)
        self.assertEqual(self.led.entries()[0]["record"], record)

    def test_path_maps_hold_only_sha256_or_null(self):
        fake = "f4k3f4k3f4k3f4k3"
        for field, bad in (("inputs", {"API_KEY": fake}), ("outputs", {"password": fake}),
                           ("references", {"token": fake}), ("inputs", {"a.py": [fake]}),
                           ("inputs", {"a.py": "A" * 64}), ("inputs", {"a.py": "a" * 63}),
                           ("outputs", {"a.py": "a" * 65}), ("outputs", {"a.py": 5}), ("outputs", {"a.py": ""}),
                           ("references", {"a.py": {"x": None}}), ("references", {"a.py": True}),
                           ("references", ["a" * 64]), ("references", "a" * 64)):
            with self.assertRaises(G.LedgerError, msg=f"{field} {bad}") as ctx:
                self.led.append(rec(**{field: bad}))
            self.assertIn(field, str(ctx.exception))
            self.assertNotIn(fake, str(ctx.exception))          # the value is never echoed
        self.assertFalse(self.path.exists())
        good = rec(inputs={"a.py": "0123456789abcdef" * 4, "b/c.txt": "a" * 64}, outputs={"o.json": None},
                   references={"o.json": "b" * 64, "p.json": None})
        self.led.append(good)
        self.assertEqual(self.led.entries()[0]["record"], good)

    def test_generic_names_are_not_refused(self):
        for name in ("max_tokens", "input_tokens", "output_tokens", "tokens", "n_keys", "sort_key", "keys", "key",
                     "cache_key", "primary_key", "sortKey", "token_count", "token_limit", "prompt_token_count",
                     "tokenizer", "monkey", "keyboard", "secretary", "author", "passport", "KEY", "Keys"):
            self.assertFalse(G.secret_name(name), name)
            self.led.append(rec(environment={name: 1}, usage={name: 123}))
        self.led.append(rec(max_tokens=1000, input_tokens=5, n_keys=3, sort_key="x", key=1, keys=[1]))
        self.assertEqual(len(self.led.entries()), 23)

    def test_credential_names_are_refused(self):
        for name in ("password", "PASSWD", "passphrase", "secret", "client_secret", "credential", "credentials",
                     "api_key", "apikey", "apiKey", "api-key", "API_KEY", "access_key", "AccessKey", "private_key",
                     "SSH_PRIVATE_KEY", "auth", "Authorization", "access_token", "auth_token", "api_token",
                     "bearer_token", "refresh_token", "token", "Token", "HF_TOKEN", "GITHUB_TOKEN", "IBM-Token",
                     "NVIDIA_API_KEY", "IBM_QUANTUM_KEY", "OPENAI_API_KEY", "AWS_SECRET_ACCESS_KEY", "x-api-key",
                     "api_tokens", "access_keys", "ssh_key", "api token", "MyToken2"):
            self.assertTrue(G.secret_name(name), name)
            self.refused(rec(environment={name: "v"}), name)
            self.refused(rec(**{name: "v"}), name)

    def test_names_inside_a_path_map_are_file_paths(self):
        self.led.append(rec(inputs={"config/api_key.txt": "a" * 64, "token": None}))        # a path, not a variable
        self.refused_after(rec(inputs={"a.py": None, "x": {"token": None}}))

    def test_ordinary_text_is_not_mistaken_for_a_key_value(self):
        for text in ("task-E3-replay", "disk-backup-2", "risk-free", "risk-assessment-of-the-new-layout",
                     "mask-layout-v2", "desk-calendar-2026", "sk-learn-x", "ask-me-anything-about-lattices"):
            self.assertFalse(G.find_secret({"k": text}), text)
            self.assertFalse(G.find_secret({"k": f"run {text} done"}), text)
        for text in ("sk-" + "A1b2C3d4" * 3, "key=sk-" + "A1b2C3d4" * 3, "x sk-proj-" + "a" * 30,
                     "nvapi-" + "Zz9" * 10, "AKIA" + "B" * 16, "(hf_" + "a" * 30 + ")"):
            self.assertTrue(G.find_secret({"k": text}), text)
        self.led.append(rec(task="task-E3-replay", environment={"name": "disk-backup-2"}, note="risk-free"))
        self.refused_after(rec(note="sk-" + "A1b2C3d4" * 3))
        self.refused_after(rec(note="prefix_sk-" + "A1b2C3d4" * 3))

    def test_a_directory_is_not_a_ledger(self):
        folder = self.dir / "folder"
        folder.mkdir()
        led = G.Ledger(folder)
        for call in (led.entries, led.verify, led.head, lambda: led.append(rec(0))):
            with self.assertRaises(G.LedgerError):
                call()
        plain = self.dir / "plain.txt"
        plain.write_text("")
        with self.assertRaises(G.LedgerError):                   # a file where a folder should be
            G.Ledger(plain / "ledger.jsonl").entries()

    def test_nothing_of_a_refused_record_reaches_the_file(self):
        self.led.append(rec(0))
        before = self.path.read_bytes()
        self.refused_after(rec(1, environment={"X_TOKEN": "dummy-value-not-a-key"}))
        self.assertEqual(self.path.read_bytes(), before)
        self.assertNotIn(b"dummy-value-not-a-key", before)

    def refused_after(self, record):
        with self.assertRaises(G.LedgerError):
            self.led.append(record)


class TestWriting(LedgerCase):
    def test_failed_write_leaves_the_file_as_it_was(self):
        self.fill(2)
        before = self.path.read_bytes()
        real_write = os.write
        calls = []

        def broken_write(fd, data):
            calls.append(len(data))
            if len(calls) == 1:
                return real_write(fd, bytes(data[:10]))        # a short write, then the disk is full
            raise OSError(28, "No space left on device")

        with mock.patch.object(G.os, "write", broken_write):
            with self.assertRaises(G.LedgerError):
                self.led.append(rec(2))
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.led.verify(), 2)
        self.led.append(rec(2))                                # and the ledger is usable afterwards
        self.assertEqual(self.led.verify(), 3)

    def test_short_writes_are_completed(self):
        real_write = os.write

        def trickle(fd, data):
            return real_write(fd, bytes(data[:7]))

        with mock.patch.object(G.os, "write", trickle):
            self.led.append(rec(0))
        self.assertEqual(self.led.verify(), 1)

    def test_parent_directories_are_created(self):
        deep = G.Ledger(self.dir / "a" / "b" / "c.jsonl")
        deep.append(rec())
        self.assertEqual(deep.verify(), 1)


class TestConcurrency(LedgerCase):
    WRITER = ("import sys\n"
              f"sys.path.insert(0, {str(ROOT)!r})\n"
              "from engine.ledger import Ledger\n"
              "led = Ledger(sys.argv[1])\n"
              "for i in range(int(sys.argv[3])):\n"
              "    led.append({'task': sys.argv[2] + str(i), 'commit': 'c' * 40, 'environment': {}, 'inputs': {},\n"
              "                'outputs': {}, 'harness': 'none', 'model': 'none'})\n")

    def start(self, *args):
        return subprocess.Popen([PY, "-I", "-B", "-c", CHILD_GUARD + self.WRITER, str(self.path), *args],
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

    def setUp(self):
        super().setUp()
        mark_children(self)

    def test_three_writers_keep_one_unbroken_chain(self):
        self.led.append(rec(0))
        procs = [self.start(name, "20") for name in ("a", "b", "c")]
        errors = [p.communicate(timeout=60)[1] for p in procs]
        self.assertEqual([p.returncode for p in procs], [0, 0, 0], errors)
        entries = G.Ledger(self.path).entries()
        self.assertEqual(len(entries), 61)
        for name in "abc":
            mine = [e["record"]["task"] for e in entries if e["record"]["task"].startswith(name)]
            self.assertEqual(mine, [f"{name}{i}" for i in range(20)])

    def test_a_writer_waits_for_the_lock_and_a_reader_waits_for_a_writer(self):
        self.led.append(rec(0))
        fd = os.open(self.path, os.O_RDONLY)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX)                           # somebody else is in the middle of a write
        proc = self.start("w", "1")
        time.sleep(0.6)
        self.assertIsNone(proc.poll(), "the writer did not wait for the lock")
        fcntl.flock(fd, fcntl.LOCK_UN)
        self.assertEqual((proc.communicate(timeout=30)[1], proc.returncode), (b"", 0))
        self.assertEqual(self.led.verify(), 2)
        fcntl.flock(fd, fcntl.LOCK_SH)                           # readers share the lock with each other ...
        self.assertEqual(self.led.verify(), 2)
        proc = self.start("x", "1")                              # ... but a writer waits for them
        time.sleep(0.6)
        self.assertIsNone(proc.poll())
        fcntl.flock(fd, fcntl.LOCK_UN)
        self.assertEqual((proc.communicate(timeout=30)[1], proc.returncode), (b"", 0))
        self.assertEqual(self.led.verify(), 3)


class TestInterface(unittest.TestCase):
    def test_public_methods_cannot_change_an_entry(self):
        public = {n for n in dir(G.Ledger) if not n.startswith("_") and callable(getattr(G.Ledger, n))}
        self.assertEqual(public, {"append", "entries", "verify", "head"})

    def test_constants(self):
        self.assertEqual(G.REQUIRED_FIELDS, ("task", "commit", "environment", "inputs", "outputs", "harness", "model"))
        self.assertTrue(issubclass(G.LedgerError, Exception))


if __name__ == "__main__":
    unittest.main()
