"""Unit tests of engine/compare.py (step 1.3): the traps of a Python implementation, on small documents."""
import json
import subprocess
import unittest

from _util import PY, ROOT, tmpdir
from engine import compare as C


def values(a, b, **kw):
    return C.compare_values({"x": a}, {"x": b}, **kw)


class TestNumbers(unittest.TestCase):
    def test_tolerance_edges_at_both_scales(self):
        # relative: 1e-9 of max(|a|, |b|); absolute: 1e-12; each tested just inside and just outside
        for a in (1.0, 123.456, 1e9, -2.5e3):
            self.assertTrue(C.numbers_equal(a, a * (1 + 0.99e-9)), a)
            self.assertFalse(C.numbers_equal(a, a * (1 + 1.01e-9)), a)
        self.assertTrue(C.numbers_equal(0.0, 0.99e-12))
        self.assertFalse(C.numbers_equal(0.0, 1.01e-12))
        self.assertFalse(C.numbers_equal(1e-6, 1e-6 + 1e-9))       # relative 1e-3, absolute 1e-9: both fail

    def test_relative_rule_uses_the_larger_magnitude(self):
        # |a-b| = 1.5e-9 * 1 for a = 1, b = 1 + 1.5e-9 fails; with max(|a|,|b|) the bound is 1e-9 * (1 + 1.5e-9)
        self.assertFalse(C.numbers_equal(1.0, 1.0 + 1.5e-9))
        self.assertTrue(C.numbers_equal(-1e6, -1e6 * (1 + 0.5e-9)))

    def test_special_values(self):
        nan, inf = float("nan"), float("inf")
        self.assertTrue(C.numbers_equal(nan, nan))
        self.assertFalse(C.numbers_equal(nan, 0.0))
        self.assertTrue(C.numbers_equal(inf, inf))
        self.assertTrue(C.numbers_equal(-inf, -inf))
        self.assertFalse(C.numbers_equal(inf, -inf))
        self.assertFalse(C.numbers_equal(inf, 1e308))
        self.assertTrue(C.numbers_equal(-0.0, 0.0))
        self.assertFalse(C.numbers_equal(1.7e308, -1.7e308))        # |a-b| overflows to infinity: still a clean "no"

    def test_symmetric_on_random_looking_pairs(self):
        import random
        rng = random.Random(20261210)
        for _ in range(500):
            a = rng.uniform(-10, 10) * 10 ** rng.randint(-14, 4)
            b = a * (1 + rng.uniform(-3e-9, 3e-9)) + rng.uniform(-3e-12, 3e-12)
            self.assertEqual(C.numbers_equal(a, b), C.numbers_equal(b, a))

    def test_only_numbers_are_accepted(self):
        for bad in ("1.0", None, True, [1.0]):
            with self.assertRaises(TypeError):
                C.numbers_equal(bad, 1.0)


class TestKinds(unittest.TestCase):
    def test_kind_mismatches_are_type_differences(self):
        for a, b, kinds in ((1, 1.0, ("int", "float")), (True, 1, ("bool", "int")), (False, 0.0, ("bool", "float")),
                            ("1", 1, ("text", "int")), (None, 0, ("null", "int")), ([], {}, ("list", "object")),
                            (None, [], ("null", "list")), ("", None, ("text", "null"))):
            r = values(a, b)
            self.assertFalse(r["equal"], (a, b))
            self.assertEqual(r["differences"], [{"path": "/x", "kind": "type", "a": kinds[0], "b": kinds[1]}])

    def test_same_kind_leaves(self):
        self.assertTrue(values(None, None)["equal"])
        self.assertTrue(values(True, True)["equal"])
        self.assertTrue(values("\u00e9", "\u00e9")["equal"])
        self.assertFalse(values("\u00e9", "e\u0301")["equal"])    # composed against decomposed: no normalisation
        self.assertFalse(values(1, 2)["equal"])

    def test_big_integers_are_compared_exactly(self):
        self.assertTrue(values(2 ** 200, 2 ** 200)["equal"])
        self.assertFalse(values(2 ** 200, 2 ** 200 + 1)["equal"])
        self.assertFalse(values(10 ** 400, 10 ** 400 + 1)["equal"])         # beyond float range: no OverflowError

    def test_non_json_values_are_refused(self):
        for bad in ((1, 2), {1, 2}, b"x", object(), complex(1, 2)):
            with self.assertRaises(ValueError, msg=repr(bad)):
                C.compare_values({"x": bad}, {"x": bad})
        with self.assertRaises(ValueError):
            C.compare_values({1: "a"}, {1: "a"})                              # keys must be text

    def test_deep_nesting_is_an_error_not_a_crash(self):
        deep = cur = []
        for _ in range(5000):
            nxt = []
            cur.append(nxt)
            cur = nxt
        with self.assertRaises(ValueError):
            C.compare_values(deep, deep)


class TestOrderAndShape(unittest.TestCase):
    def test_object_walk_order_and_keys_difference(self):
        a = {"b": 1, "a": {"z": 1, "y": 2}, "only_a": 0}
        b = {"a": {"y": 3, "z": 9}, "b": 2, "only_b": 0}
        r = C.compare_values(a, b)
        self.assertEqual([(d["path"], d["kind"]) for d in r["differences"]],
                         [("", "keys"), ("/a/y", "int"), ("/a/z", "int"), ("/b", "int")])
        self.assertEqual(r["differences"][0]["only_a"], ["only_a"])
        self.assertEqual(r["differences"][0]["only_b"], ["only_b"])

    def test_length_difference_does_not_enter_the_list(self):
        r = C.compare_values({"l": [1, 2, 3]}, {"l": [9, 2]})
        self.assertEqual(r["differences"], [{"path": "/l", "kind": "length", "a": 3, "b": 2}])

    def test_n_values_counts_leaves(self):
        doc = {"a": [1, 2.0, "t", None, True], "b": {"c": {}}, "d": []}
        self.assertEqual(C.compare_values(doc, doc)["n_values"], 5)

    def test_exact_means_same_canonical_form(self):
        self.assertTrue(C.compare_values({"a": 1.0, "b": [1, 2]}, {"b": [1, 2], "a": 1.0})["exact"])
        r = C.compare_values({"a": 1.0}, {"a": 1.0 + 1e-13})
        self.assertTrue(r["equal"])
        self.assertFalse(r["exact"])
        r = C.compare_values({"a": 0.0}, {"a": -0.0})
        self.assertTrue(r["equal"])
        self.assertFalse(r["exact"])
        r = C.compare_values({"a": float("nan")}, {"a": float("nan")})
        self.assertTrue(r["equal"] and r["exact"])
        self.assertTrue(C.compare_values({"s": "é "}, {"s": "é "})["exact"])

    def test_pointer_escaping_of_awkward_keys(self):
        r = C.compare_values({"a/b": 1, "c~d": 1, "": 1, "0": 1}, {"a/b": 2, "c~d": 2, "": 2, "0": 2})
        self.assertEqual([d["path"] for d in r["differences"]], ["/", "/0", "/a~1b", "/c~0d"])


class TestVolatile(unittest.TestCase):
    A = {"t": 1.0, "run": {"t": 2.0, "n": 5}, "list": [[1, 10], [2, 20]], "keep": {"t_total": 3, "t": 4}}
    B = {"t": 9.0, "run": {"t": 8.0, "n": 5}, "list": [[1, 11], [2, 21]], "keep": {"t_total": 3, "t": 7}}

    def test_wildcard_matches_list_indices_and_object_keys(self):
        r = C.compare_values(self.A, self.B, volatile=["/t", "/run/t", "/list/*/1", "/keep/t"])
        self.assertTrue(r["equal"] and r["exact"])
        self.assertEqual(r["volatile_removed"], ["/keep/t", "/list/0/1", "/list/1/1", "/run/t", "/t"])

    def test_whole_segments_depth_and_no_prefix_matching(self):
        r = C.compare_values(self.A, self.B, volatile=["/t", "/run", "/list", "/keep/t_tot"])
        self.assertEqual([d["path"] for d in r["differences"]], ["/keep/t"])        # "/keep/t_tot" matches nothing
        r = C.compare_values(self.A, self.B, volatile=["/*/t", "/list", "/t"])
        self.assertEqual([d["path"] for d in r["differences"]], [])
        r = C.compare_values(self.A, self.B, volatile=["/*", "/*/*/*"])              # depth 1 removes everything
        self.assertTrue(r["equal"])
        self.assertEqual(r["volatile_removed"], ["/keep", "/list", "/run", "/t"])

    def test_removed_pointers_are_listed_from_both_documents_once(self):
        r = C.compare_values({"t": 1, "a": 1}, {"t": 2}, volatile=["/t", "/a"])
        self.assertEqual(r["volatile_removed"], ["/a", "/t"])
        self.assertTrue(r["equal"])

    def test_escaped_pointer_segments(self):
        r = C.compare_values({"a/b": 1, "c~d": 1, "k": 1}, {"a/b": 2, "c~d": 2, "k": 1}, volatile=["/a~1b", "/c~0d"])
        self.assertTrue(r["equal"])
        self.assertEqual(r["volatile_removed"], ["/a~1b", "/c~0d"])

    def test_bad_pointers_are_refused(self):
        for bad in ("", "t", "/a~2", "/a~", None, 5, "~0"):
            with self.assertRaises(ValueError, msg=repr(bad)):
                C.compare_values({}, {}, volatile=[bad])
        with self.assertRaises(ValueError):
            C.compare_values({}, {}, volatile="/runtime_s")        # a single text would be read as characters


class TestFiles(unittest.TestCase):
    def setUp(self):
        self.dir = tmpdir(self)

    def write(self, name, content, binary=False):
        path = self.dir / name
        path.write_bytes(content) if binary else path.write_text(content)
        return path

    def test_repeated_key_is_refused(self):
        a = self.write("a.json", '{"x": 1}')
        b = self.write("b.json", '{"x": 1, "x": 2}')
        with self.assertRaises(ValueError) as caught:
            C.compare_files(a, b)
        self.assertIn("b.json", str(caught.exception))

    def test_invalid_utf8_bom_and_utf16_are_refused(self):
        a = self.write("a.json", '{"x": 1}')
        for name, raw in (("latin.json", b'{"x": "\xe9"}'), ("bom.json", b'\xef\xbb\xbf{"x": 1}'),
                          ("utf16.json", '{"x": 1}'.encode("utf-16"))):
            with self.assertRaises(ValueError, msg=name):
                C.compare_files(a, self.write(name, raw, binary=True))

    def test_not_json_and_deep_files_are_value_errors(self):
        a = self.write("a.json", '{"x": 1}')
        for name, text in (("trunc.json", '{"x": '), ("empty.json", ""), ("deep.json", "[" * 100000 + "]" * 100000)):
            with self.assertRaises(ValueError, msg=name):
                C.compare_files(a, self.write(name, text))

    def test_missing_file_is_oserror_and_bad_kind_is_valueerror(self):
        a = self.write("a.json", "{}")
        with self.assertRaises(OSError):
            C.compare_files(a, self.dir / "nope.json")
        with self.assertRaises(ValueError):
            C.compare_files(a, a, kind="yaml")
        with self.assertRaises(ValueError):
            C.compare_files(a, a, kind="bytes", volatile=["/x"])

    def test_nan_infinity_tokens_and_number_kinds_in_files(self):
        a = self.write("a.json", '{"n": NaN, "i": Infinity, "f": 1e2, "k": 100, "m": -0.0}')
        b = self.write("b.json", '{"m": 0.0, "k": 100, "f": 100.0, "i": Infinity, "n": NaN}')
        r = C.compare_files(a, b)
        self.assertTrue(r["equal"])
        self.assertFalse(r["exact"])                      # -0.0 against 0.0 in canonical form
        c = self.write("c.json", '{"n": NaN, "i": Infinity, "f": 100, "k": 100, "m": 0.0}')
        r = C.compare_files(a, c)
        self.assertEqual([(d["path"], d["kind"]) for d in r["differences"]], [("/f", "type")])

    def test_hashes_and_byte_identity(self):
        a = self.write("a.json", '{"x": 1}')
        b = self.write("b.json", '{"x":1}')
        r = C.compare_files(a, b)
        self.assertTrue(r["equal"] and r["exact"])
        self.assertFalse(r["byte_identical"])
        import hashlib
        self.assertEqual(r["sha256_a"], hashlib.sha256(b'{"x": 1}').hexdigest())
        r = C.compare_files(a, a)
        self.assertTrue(r["byte_identical"])
        self.assertEqual(r["sha256_a"], r["sha256_b"])

    def test_bytes_kind(self):
        a = self.write("a.bin", b"abc\x00", binary=True)
        b = self.write("b.bin", b"abc\x01", binary=True)
        r = C.compare_files(a, b, kind="bytes")
        self.assertEqual((r["equal"], r["exact"], r["byte_identical"]), (False, False, False))
        self.assertEqual(r["differences"][0]["kind"], "bytes")
        self.assertTrue(C.compare_files(a, a, kind="bytes")["equal"])

    def test_jsonl_lines_volatile_blank_lines_and_unicode_separators(self):
        a = self.write("a.jsonl", '{"t": 1, "s": "a b", "v": 1}\n\n{"t": 2, "s": "c", "v": 2}\n')
        b = self.write("b.jsonl", '{"t": 7, "s": "a b", "v": 1}\r\n{"t": 8, "s": "c", "v": 2}')
        self.assertFalse(C.compare_files(a, b, kind="jsonl")["equal"])
        r = C.compare_files(a, b, kind="jsonl", volatile=["/t"])
        self.assertTrue(r["equal"])
        self.assertEqual(r["volatile_removed"], ["/0/t", "/1/t"])
        c = self.write("c.jsonl", '{"t": 7, "s": "a b", "v": 1}\n{"t": 8, "s": "c", "v": 3}\n')
        r = C.compare_files(a, c, kind="jsonl", volatile=["/t"])
        self.assertEqual([(d["path"], d["kind"]) for d in r["differences"]], [("/1/v", "int")])
        bad = self.write("bad.jsonl", '{"t": 1}\n{oops}\n')
        with self.assertRaises(ValueError) as caught:
            C.compare_files(a, bad, kind="jsonl")
        self.assertIn("line 2", str(caught.exception))


class TestConductorCompare(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([PY, "-I", "-B", str(ROOT / "conductor.py"), "compare", *map(str, args)],
                              capture_output=True, text=True, timeout=60)

    def test_exit_codes_volatile_option_and_errors(self):
        d = tmpdir(self)
        (d / "a.json").write_text('{"t": 1, "v": 1}')
        (d / "b.json").write_text('{"t": 2, "v": 1}')
        (d / "c.json").write_text('{"t": 2, "v": 2}')
        (d / "bad.json").write_text("{")
        p = self.run_cli(d / "a.json", d / "b.json", "--volatile", "/t")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout)["volatile_removed"], ["/t"])
        p = self.run_cli(d / "a.json", d / "b.json")
        self.assertEqual(p.returncode, 1)
        self.assertEqual(json.loads(p.stdout)["differences"][0]["path"], "/t")
        p = self.run_cli(d / "a.json", d / "c.json", "--volatile", "/t")
        self.assertEqual((p.returncode, json.loads(p.stdout)["differences"][0]["path"]), (1, "/v"))
        for args in ((d / "a.json", d / "bad.json"), (d / "a.json", d / "missing.json"),
                     (d / "a.json", d / "b.json", "--volatile", "t"), (d / "a.json", d / "a.json", "--kind", "xml")):
            p = self.run_cli(*args)
            self.assertEqual(p.returncode, 2, args)
            self.assertEqual(p.stdout, "")
            self.assertTrue(p.stderr.strip(), args)


class TestRaw(unittest.TestCase):
    """``compare_raw`` (bytes in memory) gives what ``compare_files`` gives for the same bytes."""

    def test_same_result_as_files(self):
        d = tmpdir(self)
        a, b = b'{"x": 1.0, "t": 5}', b'{"x": 1.0000000001, "t": 6}'
        (d / "a.json").write_bytes(a)
        (d / "b.json").write_bytes(b)
        for volatile in ([], ["/t"]):
            self.assertEqual(C.compare_raw(a, b, "a", "b", volatile=volatile),
                             C.compare_files(d / "a.json", d / "b.json", volatile=volatile))

    def test_errors_and_kinds(self):
        with self.assertRaises(ValueError):
            C.compare_raw(b"{", b"{}", "left", "right")
        with self.assertRaises(ValueError):
            C.compare_raw(b"{}", b"{}", kind="xml")
        with self.assertRaises(ValueError):
            C.compare_raw(b"{}", b"{}", volatile="/t")
        self.assertTrue(C.compare_raw(b'{"a":1}\n{"a":2}\n', b'{"a":1}\n{"a":2}', kind="jsonl")["equal"])
        self.assertFalse(C.compare_raw(b"ab", b"ac", kind="bytes")["equal"])


if __name__ == "__main__":
    unittest.main()
