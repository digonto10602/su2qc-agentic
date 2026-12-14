"""M3 acceptance, step 3.0f: the coverage table is kept on disk between calls (engine.coverage.cached).

Standard library only.  Why it exists (reports/benchmarks/002 section 5, reports/research/004): building the
table costs about 2.4 s of CPU and a peak of about 790 MiB in the process that builds it, and every pipeline run
builds it again.  The rule (docs/METHODS.md section 20): the key is a SHA-256 over the content of everything the
table is made from; the table is built in a child process, so the caller never holds the peak; `generate` itself
never reads the cache.

The memory bound of the last test: the caller's own peak must stay below 256 MiB.  Measured without the cache:
790 MiB peak while building, about 100 MiB afterwards (scratch/planner/m3/cov_rss.py, 2026-12-14); a caller that
only reads the 0.3 MB table file needs a few tens of MiB.  256 MiB separates "built here" (790) from "read
here" by a factor of 3 on one side and more than 2 on the other; it is not tuned to a measured value.
"""
import json
import os
import subprocess
import sys
import unittest

import _m3util as u
from _m3util import CLONE_SKQD, ROOT, api, dump, load, sha256_file, tmpdir

PEAK_LIMIT_BYTES = 256 * (1 << 20)

CHILD = r"""
import json, resource, sys
sys.path.insert(0, sys.argv[1])
from engine import coverage
first = coverage.cached(sys.argv[1], cache_dir=sys.argv[2])
second = coverage.cached(sys.argv[1], cache_dir=sys.argv[2])
print(json.dumps({"hits": [first["hit"], second["hit"]], "same": first["table"] == second["table"],
                  "key": second["key"], "table_sha256": second["table_sha256"], "path": second["path"],
                  "peak_bytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024}))
"""


def fake_clones(test, drop_last=False):
    """The made-up clones of the milestone-1 test: only the 2x2 references exist."""
    tmp = tmpdir(test)
    skqd, enc = tmp / "skqd", tmp / "enc"
    (skqd / "data").mkdir(parents=True)
    enc.mkdir()
    refs = {k: v for k, v in load(CLONE_SKQD / "data" / "references.json")["references"].items() if k.startswith("2x2|")}
    if drop_last:
        refs.pop(sorted(refs)[-1])
    dump({"references": refs, "derived": {}}, skqd / "data" / "references.json")
    return {"su2qc-skqd": str(skqd), "su2qc-encoding": str(enc)}, skqd / "data" / "references.json"


class TestCoverageCache(unittest.TestCase):
    def test_a_hit_returns_the_table_that_generate_builds(self):
        C = api("coverage")
        clones, _ = fake_clones(self)
        cache = tmpdir(self) / "cache"
        first = C.cached(str(ROOT), cache_dir=str(cache), clones=clones)
        second = C.cached(str(ROOT), cache_dir=str(cache), clones=clones)
        self.assertEqual((first["hit"], second["hit"]), (False, True))
        built = C.generate(str(ROOT), clones=clones)
        self.assertEqual(first["table"], built)
        self.assertEqual(second["table"], built)
        self.assertEqual(first["key"], C.cache_key(str(ROOT), clones=clones))
        self.assertRegex(first["key"], r"^[0-9a-f]{64}$")
        stored = load(second["path"])
        self.assertEqual(stored["key"], first["key"])
        self.assertEqual(stored["table"], built)
        self.assertTrue(os.path.realpath(second["path"]).startswith(os.path.realpath(str(cache)) + os.sep))

    def test_a_changed_input_file_changes_the_key(self):
        C = api("coverage")
        clones, references = fake_clones(self)
        cache = tmpdir(self) / "cache"
        first = C.cached(str(ROOT), cache_dir=str(cache), clones=clones)
        doc = load(references)
        doc["references"].pop(sorted(doc["references"])[-1])
        dump(doc, references)
        self.assertNotEqual(C.cache_key(str(ROOT), clones=clones), first["key"])
        second = C.cached(str(ROOT), cache_dir=str(cache), clones=clones)
        self.assertFalse(second["hit"])
        self.assertEqual(second["table"], C.generate(str(ROOT), clones=clones))

    def test_a_damaged_cache_file_is_not_trusted(self):
        C = api("coverage")
        clones, _ = fake_clones(self)
        cache = tmpdir(self) / "cache"
        first = C.cached(str(ROOT), cache_dir=str(cache), clones=clones)
        stored = load(first["path"])
        case = next(c for c in stored["table"]["cases"] if c["lattice"] == "ladder")
        case["stages"]["7"]["state"] = "missing" if case["stages"]["7"]["state"] != "missing" else "stored"
        dump(stored, first["path"])                                  # the content no longer matches table_sha256
        again = C.cached(str(ROOT), cache_dir=str(cache), clones=clones)
        self.assertFalse(again["hit"])
        self.assertEqual(again["table"], first["table"])
        with open(first["path"], "w") as handle:
            handle.write("{not json")
        self.assertEqual(C.cached(str(ROOT), cache_dir=str(cache), clones=clones)["table"], first["table"])

    def test_generate_never_reads_the_cache(self):
        C = api("coverage")
        clones, references = fake_clones(self)
        cache = tmpdir(self) / "cache"
        first = C.cached(str(ROOT), cache_dir=str(cache), clones=clones)
        before = {p: sha256_file(p) for p in cache.rglob("*") if p.is_file()}
        self.assertTrue(before)
        doc = load(references)
        doc["references"].pop(sorted(doc["references"])[-1])
        dump(doc, references)
        fresh = C.generate(str(ROOT), clones=clones)
        self.assertEqual({p: sha256_file(p) for p in cache.rglob("*") if p.is_file()}, before)
        self.assertNotEqual(fresh, first["table"], "generate returned the cached table of the old files")

    def test_the_caller_never_holds_the_build_peak(self):
        """The real clones: a miss and a hit in a fresh interpreter; its own peak memory is read from the kernel."""
        cache = tmpdir(self) / "cache"
        done = subprocess.run([u.PY, "-I", "-B", "-c", CHILD, str(ROOT), str(cache)], capture_output=True, text=True,
                              timeout=110)
        self.assertEqual(done.returncode, 0, done.stderr[-600:])
        out = json.loads(done.stdout)
        self.assertEqual(out["hits"], [False, True])
        self.assertTrue(out["same"])
        self.assertLess(out["peak_bytes"], PEAK_LIMIT_BYTES)

    def test_the_pipeline_uses_the_cache(self):
        out, tmp = u.run_pipeline(self, u.ladder_request(2), stop_after=0, cache_dir=None)
        cache_files = [p for p in (tmp / "runs" / "_cache").rglob("*.json")]
        self.assertTrue(cache_files, "pipeline.run wrote no cache below <runs_dir>/_cache")
        self.assertEqual(out["coverage_cache"]["key"], load(cache_files[0])["key"])
        self.assertIn(out["coverage_cache"]["hit"], (True, False))


if __name__ == "__main__":
    unittest.main()
