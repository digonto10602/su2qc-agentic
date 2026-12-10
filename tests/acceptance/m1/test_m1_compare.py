"""M1 acceptance: the comparison tool (engine/compare.py).  Standard library only; no physics environment.

Definition under test (prompts/000-kickoff.md A, docs/METHODS.md section 1):
two results are Equal when every text, integer, criterion and PASS flag is identical and every decimal number
agrees to relative 1e-9 OR absolute 1e-12; Exact (identical after removing the declared volatile keys) and
byte-identical are recorded separately.

The boundary cases sit 10 % on either side of the tolerance (0.9e-9 / 1.1e-9, 0.9e-12 / 1.1e-12): far outside
double-precision round-off (2.2e-16 relative), so the expected verdict does not depend on how the difference is
rounded, while an implementation with a tolerance wrong by a factor 2 or more fails.
"""
import json
import math
import subprocess
import unittest

from _m1util import (CLONE_SKQD, CONDUCTOR, PY, REPLAY_FIX, VOL_GATE, api, dump, leaves, load, set_pointer, tmpdir)

STORED = CLONE_SKQD / "validation"


def cmp_values(a, b, volatile=()):
    return api("compare").compare_values(a, b, volatile=volatile)


def cmp_files(a, b, volatile=(), kind="json"):
    return api("compare").compare_files(str(a), str(b), volatile=volatile, kind=kind)


class TestNumbers(unittest.TestCase):
    def eq(self, a, b):
        return api("compare").numbers_equal(a, b)

    def test_constants(self):
        c = api("compare")
        self.assertEqual(c.REL_TOL, 1e-9)
        self.assertEqual(c.ABS_TOL, 1e-12)

    def test_relative_boundary(self):
        for s in (1.0, 1e6, 1e-3, 123456.789, 1e300, -1.0, -7.5e4):
            self.assertTrue(self.eq(s, s * (1 + 0.9e-9)), s)
            self.assertFalse(self.eq(s, s * (1 + 1.1e-9)), s)
            self.assertFalse(self.eq(s, s * (1 - 1.1e-9)), s)

    def test_absolute_boundary(self):
        self.assertTrue(self.eq(0.0, 0.9e-12))
        self.assertFalse(self.eq(0.0, 1.1e-12))
        self.assertTrue(self.eq(1e-5, 1e-5 + 0.9e-12))      # relative difference 9e-8: only the absolute rule passes
        self.assertFalse(self.eq(1e-5, 1e-5 + 1.1e-12))
        self.assertTrue(self.eq(-0.0, 0.0))
        self.assertTrue(self.eq(4e-13, -4e-13))             # difference 8e-13
        self.assertFalse(self.eq(6e-13, -6e-13))            # difference 1.2e-12, relative difference 2

    def test_either_rule_is_enough(self):
        self.assertTrue(self.eq(1e6, 1e6 + 5e-4))           # absolute 5e-4 fails, relative 5e-10 passes
        self.assertTrue(self.eq(1e-5, 1e-5 + 5e-13))        # relative 5e-8 fails, absolute 5e-13 passes
        self.assertFalse(self.eq(1.0, 1.0 + 1e-6))          # both fail

    def test_symmetric(self):
        pairs = [(1.0, 1 + 0.9e-9), (1.0, 1 + 1.1e-9), (0.0, 1.1e-12), (1e6, 1e6 + 5e-4), (3.0, -3.0), (1e-300, 0.0)]
        for a, b in pairs:
            self.assertEqual(self.eq(a, b), self.eq(b, a), (a, b))

    def test_nan_and_infinity(self):
        nan, inf = float("nan"), float("inf")
        self.assertTrue(self.eq(nan, nan))
        self.assertFalse(self.eq(nan, 1.0))
        self.assertFalse(self.eq(1.0, nan))
        self.assertTrue(self.eq(inf, inf))
        self.assertFalse(self.eq(inf, -inf))
        self.assertFalse(self.eq(inf, 1.7e308))
        self.assertFalse(self.eq(nan, inf))


class TestTypes(unittest.TestCase):
    def one(self, a, b):
        r = cmp_values({"x": a}, {"x": b})
        return r

    def test_identical_integers(self):
        self.assertTrue(self.one(35606, 35606)["equal"])
        r = self.one(35606, 35607)
        self.assertFalse(r["equal"])
        self.assertEqual(r["differences"][0]["path"], "/x")
        self.assertEqual(r["differences"][0]["kind"], "int")

    def test_integers_get_no_tolerance(self):
        self.assertFalse(self.one(10 ** 12, 10 ** 12 + 1)["equal"])          # relative 1e-12 would pass as a float
        self.assertFalse(self.one(2 ** 63, 2 ** 63 + 1)["equal"])            # equal after a cast to float
        self.assertFalse(self.one(0, 1)["equal"])

    def test_integer_is_not_a_float(self):
        r = self.one(1, 1.0)
        self.assertFalse(r["equal"])
        self.assertEqual(r["differences"][0]["kind"], "type")
        self.assertFalse(self.one(0.0, 0)["equal"])

    def test_bool_is_not_an_integer(self):
        self.assertFalse(self.one(True, 1)["equal"])                         # Python: True == 1
        self.assertFalse(self.one(False, 0)["equal"])
        self.assertFalse(self.one(True, 1.0)["equal"])
        r = self.one(True, False)
        self.assertFalse(r["equal"])
        self.assertEqual(r["differences"][0]["kind"], "bool")
        self.assertTrue(self.one(True, True)["equal"])

    def test_text_identical_only(self):
        self.assertTrue(self.one("PASS", "PASS")["equal"])
        for a, b in (("PASS", "FAIL"), ("PASS", "PASS "), ("PASS", "pass"), ("0.242%", "0.2420%"),
                     ("= 38", "= 38.0"), ("é", "é"), ("1e-9", "1e-09")):
            r = self.one(a, b)
            self.assertFalse(r["equal"], (a, b))
            self.assertEqual(r["differences"][0]["kind"], "text")

    def test_null(self):
        self.assertTrue(self.one(None, None)["equal"])
        for other in (0, 0.0, "", False, [], {}):
            self.assertFalse(self.one(None, other)["equal"], repr(other))

    def test_text_is_not_a_number(self):
        self.assertFalse(self.one("1", 1)["equal"])
        self.assertFalse(self.one("1.0", 1.0)["equal"])

    def test_floats_inside_structures(self):
        a = {"data": {"E0": -3.6408123456789, "levels": [0.5, 1.5, 2.5]}}
        b = {"data": {"E0": -3.6408123456789 * (1 + 0.9e-9), "levels": [0.5, 1.5 + 0.9e-12, 2.5]}}
        r = cmp_values(a, b)
        self.assertTrue(r["equal"])
        self.assertFalse(r["exact"])
        b["data"]["levels"][2] = 2.5 * (1 + 1.1e-9)
        r = cmp_values(a, b)
        self.assertFalse(r["equal"])
        self.assertEqual([d["path"] for d in r["differences"]], ["/data/levels/2"])
        self.assertEqual(r["differences"][0]["kind"], "float")

    def test_key_order_is_not_a_difference(self):
        a = {"gate": "E2", "status": "PASS", "n": 3}
        b = {"n": 3, "status": "PASS", "gate": "E2"}
        r = cmp_values(a, b)
        self.assertTrue(r["equal"])
        self.assertTrue(r["exact"])

    def test_list_order_and_length_are_differences(self):
        self.assertFalse(cmp_values([1, 2, 3], [1, 3, 2])["equal"])
        r = cmp_values({"a": [1, 2, 3]}, {"a": [1, 2]})
        self.assertFalse(r["equal"])
        self.assertEqual(r["differences"][0]["kind"], "length")
        self.assertEqual(r["differences"][0]["path"], "/a")

    def test_missing_and_extra_keys(self):
        r = cmp_values({"a": 1, "b": None}, {"a": 1})
        self.assertFalse(r["equal"])
        self.assertEqual(r["differences"][0]["kind"], "keys")
        self.assertFalse(cmp_values({"a": 1}, {"a": 1, "c": 2})["equal"])
        self.assertFalse(cmp_values({}, [])["equal"])

    def test_pointer_escaping(self):
        r = cmp_values({"a/b": {"c~d": 1}}, {"a/b": {"c~d": 2}})
        self.assertEqual(r["differences"][0]["path"], "/a~1b/c~0d")

    def test_exact_implies_equal_and_identity(self):
        doc = {"s": "x", "i": 3, "f": 0.1, "b": True, "n": None, "l": [1, 2.5, "t"], "nan": float("nan")}
        r = cmp_values(doc, json.loads(json.dumps(doc)))
        self.assertTrue(r["equal"])
        self.assertTrue(r["exact"])


class TestVolatile(unittest.TestCase):
    A = {"status": "PASS", "runtime_s": 14.8, "environment": {"timestamp": "t1"},
         "data": {"build_time_s": {"2x2": 0.17}, "build": 5, "timing": [["transpile", "5.9 s"], ["run", "1.38 s"]],
                  "E0": -3.6408}}
    B = {"status": "PASS", "runtime_s": 4.2, "environment": {"timestamp": "t2"},
         "data": {"build_time_s": {"2x2": 0.05}, "build": 5, "timing": [["transpile", "1.5 s"], ["run", "0.46 s"]],
                  "E0": -3.6408}}

    def test_volatile_keys_are_removed_and_listed(self):
        self.assertFalse(cmp_values(self.A, self.B)["equal"])
        vol = ["/runtime_s", "/environment", "/data/build_time_s", "/data/timing/*/1"]
        r = cmp_values(self.A, self.B, volatile=vol)
        self.assertTrue(r["equal"])
        self.assertTrue(r["exact"])
        self.assertEqual(sorted(r["volatile_removed"]),
                         sorted(["/runtime_s", "/environment", "/data/build_time_s", "/data/timing/0/1",
                                 "/data/timing/1/1"]))

    def test_volatile_matches_whole_segments_only(self):
        b = json.loads(json.dumps(self.B))
        b["data"]["build"] = 6
        vol = ["/runtime_s", "/environment", "/data/build_time_s", "/data/timing"]
        r = cmp_values(self.A, b, volatile=vol)
        self.assertFalse(r["equal"])                       # "/data/build_time_s" must not hide "/data/build"
        self.assertEqual([d["path"] for d in r["differences"]], ["/data/build"])
        r = cmp_values(self.A, self.B, volatile=["/runtime", "/environment", "/data/build_time_s", "/data/timing"])
        self.assertFalse(r["equal"])                       # "/runtime" is not "/runtime_s"
        self.assertEqual([d["path"] for d in r["differences"]], ["/runtime_s"])

    def test_wildcard_is_one_segment(self):
        r = cmp_values(self.A, self.B, volatile=["/runtime_s", "/*/timestamp", "/data/*/2x2", "/data/timing"])
        self.assertTrue(r["equal"])                        # "*" stands for exactly one segment
        self.assertEqual(sorted(r["volatile_removed"]),
                         sorted(["/runtime_s", "/environment/timestamp", "/data/build_time_s/2x2", "/data/timing"]))
        r = cmp_values(self.A, self.B, volatile=["/runtime_s", "/environment", "/*/2x2", "/data/timing"])
        self.assertFalse(r["equal"])                       # "/*/2x2" is two segments deep; the key is three deep
        self.assertEqual([d["path"] for d in r["differences"]], ["/data/build_time_s/2x2"])

    def test_absent_volatile_key_is_harmless(self):
        r = cmp_values({"a": 1}, {"a": 1}, volatile=["/runtime_s", "/nothing/here"])
        self.assertTrue(r["equal"])
        self.assertEqual(r["volatile_removed"], [])

    def test_volatile_cannot_rescue_other_keys(self):
        b = json.loads(json.dumps(self.B))
        b["status"] = "FAIL"
        r = cmp_values(self.A, b, volatile=["/runtime_s", "/environment", "/data/build_time_s", "/data/timing"])
        self.assertFalse(r["equal"])
        self.assertEqual(r["differences"][0]["path"], "/status")


class TestStoredResultFiles(unittest.TestCase):
    """Real result files: the committed gate JSONs of the su2qc-skqd clone against the planner's replay of
    2026-12-10 at the same commit (fixtures/replay_33fed93d/PROVENANCE.md).  No number is typed here."""

    def pair(self, gate):
        return STORED / f"{gate}.json", REPLAY_FIX / f"{gate}.replay.json"

    def test_e2_is_exact_but_not_byte_identical(self):
        a, b = self.pair("E2")
        r = cmp_files(a, b)
        self.assertFalse(r["equal"])
        for d in r["differences"]:
            self.assertTrue(d["path"] == "/runtime_s" or d["path"].startswith("/environment"), d)
        r = cmp_files(a, b, volatile=VOL_GATE)
        self.assertTrue(r["equal"])
        self.assertTrue(r["exact"])
        self.assertFalse(r["byte_identical"])
        self.assertEqual(sorted(r["volatile_removed"]), sorted(VOL_GATE))

    def test_cs_is_equal_but_not_exact(self):
        a, b = self.pair("CS")
        da, db = dict(leaves(load(a))), dict(leaves(load(b)))
        bitwise = [p for p in da if isinstance(da[p], float) and not p.startswith("/environment")
                   and p != "/runtime_s" and da[p] != db[p]]
        self.assertTrue(bitwise, "fixture no longer shows a last-digit difference; choose another gate")
        r = cmp_files(a, b, volatile=VOL_GATE)
        self.assertTrue(r["equal"])
        self.assertFalse(r["exact"])
        self.assertFalse(r["byte_identical"])

    def test_e3_needs_its_nested_timing_key_declared(self):
        a, b = self.pair("E3")
        r = cmp_files(a, b, volatile=VOL_GATE)
        self.assertFalse(r["equal"])
        self.assertTrue(r["differences"])
        for d in r["differences"]:
            self.assertTrue(d["path"].startswith("/data/build_time_s/"), d)
        r = cmp_files(a, b, volatile=VOL_GATE + ["/data/build_time_s"])
        self.assertTrue(r["equal"])
        self.assertFalse(r["exact"])           # Lanczos start vector: last digits differ at 2x4 (inventory section 4)

    def test_references_file_equal_not_exact(self):
        r = cmp_files(CLONE_SKQD / "data" / "references.json", REPLAY_FIX / "references.replay.json")
        self.assertTrue(r["equal"])
        self.assertFalse(r["exact"])
        self.assertFalse(r["byte_identical"])

    def test_l5_other_engine_is_not_equal(self):
        a, b = self.pair("L5")
        self.assertNotEqual(load(a)["data"]["target"], load(b)["data"]["target"])     # fixture premise
        r = cmp_files(a, b, volatile=VOL_GATE)
        self.assertFalse(r["equal"])
        self.assertIn("/data/target", [d["path"] for d in r["differences"]])

    def test_file_against_itself(self):
        a = STORED / "E3.json"
        r = cmp_files(a, a)
        self.assertTrue(r["equal"] and r["exact"] and r["byte_identical"])
        self.assertEqual(r["sha256_a"], r["sha256_b"])

    def test_reformatted_copy_is_exact_not_byte_identical(self):
        a = STORED / "E2.json"
        b = dump(load(a), tmpdir(self) / "E2_indent4.json", indent=4)
        r = cmp_files(a, b)
        self.assertTrue(r["equal"] and r["exact"])
        self.assertFalse(r["byte_identical"])
        self.assertNotEqual(r["sha256_a"], r["sha256_b"])

    def test_one_flipped_pass_flag_is_found(self):
        a = STORED / "E3.json"
        doc = load(a)
        k = len(doc["criteria"]) // 2
        doc["criteria"][k]["passed"] = not doc["criteria"][k]["passed"]
        r = cmp_files(a, dump(doc, tmpdir(self) / "flag.json", indent=1))
        self.assertFalse(r["equal"])
        self.assertEqual([(d["path"], d["kind"]) for d in r["differences"]], [(f"/criteria/{k}/passed", "bool")])

    def test_status_change_is_found(self):
        a = STORED / "L3.json"
        doc = load(a)
        self.assertEqual(doc["status"], "FAIL")              # the stored L3 is an expected FAIL
        doc["status"] = "PASS"
        r = cmp_files(a, dump(doc, tmpdir(self) / "status.json", indent=1))
        self.assertFalse(r["equal"])
        self.assertEqual([(d["path"], d["kind"]) for d in r["differences"]], [("/status", "text")])

    def test_one_integer_off_by_one_is_found(self):
        a = STORED / "E2.json"
        doc = load(a)
        ptr, val = next((p, v) for p, v in leaves(doc["criteria"], "/criteria")
                        if isinstance(v, int) and not isinstance(v, bool) and v > 1)
        set_pointer(doc, ptr, val + 1)
        r = cmp_files(a, dump(doc, tmpdir(self) / "int.json", indent=1))
        self.assertEqual([(d["path"], d["kind"]) for d in r["differences"]], [(ptr, "int")])

    def test_float_perturbation_on_a_stored_reference(self):
        a = CLONE_SKQD / "data" / "references.json"
        doc = load(a)
        ptr, val = next((p, v) for p, v in leaves(doc) if isinstance(v, float) and abs(v) > 1e-3)
        d = tmpdir(self)
        set_pointer(doc, ptr, val * (1 + 0.5e-9))
        r = cmp_files(a, dump(doc, d / "near.json", indent=1))
        self.assertTrue(r["equal"])
        self.assertFalse(r["exact"])
        set_pointer(doc, ptr, val * (1 + 2e-9))
        r = cmp_files(a, dump(doc, d / "far.json", indent=1))
        self.assertFalse(r["equal"])
        self.assertEqual([(x["path"], x["kind"]) for x in r["differences"]], [(ptr, "float")])

    def test_unreadable_inputs_raise(self):
        d = tmpdir(self)
        bad = d / "bad.json"
        bad.write_text('{"status": "PASS", ')
        with self.assertRaises(ValueError):
            cmp_files(STORED / "E2.json", bad)
        with self.assertRaises(OSError):
            cmp_files(STORED / "E2.json", d / "does_not_exist.json")

    def test_bytes_kind(self):
        d = tmpdir(self)
        raw = (STORED / "E2.json").read_bytes()
        (d / "same.bin").write_bytes(raw)
        (d / "other.bin").write_bytes(raw[:-2] + b" \n")
        self.assertTrue(cmp_files(STORED / "E2.json", d / "same.bin", kind="bytes")["equal"])
        r = cmp_files(STORED / "E2.json", d / "other.bin", kind="bytes")
        self.assertFalse(r["equal"])
        self.assertFalse(r["byte_identical"])

    def test_jsonl_kind(self):
        d = tmpdir(self)
        rows = [{"seq": i, "x": 0.1 * (i + 1), "ok": True} for i in range(3)]
        (d / "a.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        rows[1]["x"] *= 1 + 0.5e-9
        (d / "b.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        (d / "c.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows[:2]))
        self.assertTrue(cmp_files(d / "a.jsonl", d / "b.jsonl", kind="jsonl")["equal"])
        self.assertFalse(cmp_files(d / "a.jsonl", d / "c.jsonl", kind="jsonl")["equal"])


class TestCommandLine(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([PY, "-I", "-B", str(CONDUCTOR), "compare", *map(str, args)], capture_output=True,
                              text=True, timeout=60)

    def test_exit_codes_and_json_output(self):
        vol = ["--volatile", "/runtime_s", "--volatile", "/environment"]
        p = self.run_cli(STORED / "E2.json", REPLAY_FIX / "E2.replay.json", *vol)
        self.assertEqual(p.returncode, 0, p.stderr)
        out = json.loads(p.stdout)
        self.assertTrue(out["equal"] and out["exact"])
        self.assertFalse(out["byte_identical"])
        p = self.run_cli(STORED / "L5.json", REPLAY_FIX / "L5.replay.json", *vol)
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertFalse(json.loads(p.stdout)["equal"])
        p = self.run_cli(STORED / "E2.json", STORED / "no_such_gate.json")
        self.assertEqual(p.returncode, 2)


if __name__ == "__main__":
    unittest.main()
