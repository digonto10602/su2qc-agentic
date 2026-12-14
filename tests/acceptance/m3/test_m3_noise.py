"""M3 acceptance, step 3.2: stage 9, the device-noise numbers of a vendor are frozen into one file
(engine/stages/noise.py).  Standard library only; no network (kickoff rule 6: the public numbers were read from
the vendors' pages by the source project on the dates the files state; this stage copies, it never fetches).

Rule (docs/METHODS.md section 15): `noise_<vendor>_<YYYYMMDD>.json`, where the date is the `access_date` of the
source file (the day the numbers were read), never today's date - so freezing twice gives the same bytes.  Every
number is a copy of the source file; every entry of the device table names its source by a key; every source has
a web address and the date it was read; entries whose source is null are listed under `unsourced`.  A source
file without sources, or naming a source it does not list, is refused.
"""
import copy
import re
import unittest

import _m3util as u
from _m3util import CLONE_SKQD, NOISE_SPECS, ROOT, VENDOR_OF_SPEC, api, load, sha256_file, tmpdir, vendor_request

SPEC_REL = "2x4_compression_using_ai_v1/noise/data/"


def devices_of(spec):
    return {k: v for k, v in spec["model_inputs"].items() if not k.startswith("_") and isinstance(v, dict)}


def source_references(node, pointer=""):
    """(source keys named by the device table, JSON pointers of the entries whose source is null)."""
    named, unsourced = set(), []
    if isinstance(node, dict):
        if "source" in node:
            if node["source"] is None:
                unsourced.append(pointer)
            else:
                named.add(node["source"])
        for key, value in node.items():
            more = source_references(value, f"{pointer}/{key}")
            named |= more[0]
            unsourced += more[1]
    elif isinstance(node, list):
        for i, value in enumerate(node):
            more = source_references(value, f"{pointer}/{i}")
            named |= more[0]
            unsourced += more[1]
    return named, unsourced


class TestFreeze(unittest.TestCase):
    def test_file_is_a_dated_copy_with_sources(self):
        N = api("stages.noise")
        for vendor, name in VENDOR_OF_SPEC.items():
            spec = load(NOISE_SPECS / name)
            out = N.freeze(str(CLONE_SKQD), vendor, str(tmpdir(self)))
            date = spec["access_date"].replace("-", "")
            self.assertRegex(date, r"^\d{8}$")
            self.assertTrue(out["path"].endswith(f"noise_{vendor}_{date}.json"), out["path"])
            self.assertEqual(out["sha256"], sha256_file(out["path"]))
            doc = load(out["path"])
            self.assertEqual((doc["vendor"], doc["date"]), (vendor, spec["access_date"]))
            self.assertIn({"path": SPEC_REL + name, "sha256": sha256_file(NOISE_SPECS / name)}, doc["frozen_from"])
            self.assertEqual(doc["model_inputs"], devices_of(spec))          # the numbers the noise models use
            self.assertEqual(doc["devices"], spec["devices"])                # the device table they come from
            self.assertEqual(doc["sources"], spec["sources"])
            for key, source in doc["sources"].items():
                self.assertRegex(source["url"], r"^https://", (vendor, key))
                self.assertRegex(source["accessed"], r"^\d{4}-\d{2}-\d{2}$", (vendor, key))
            named, unsourced = source_references(spec["devices"])
            self.assertTrue(named)
            self.assertLessEqual(named, set(spec["sources"]), "premise: every named source exists")
            self.assertEqual(sorted(doc["unsourced"]), sorted(unsourced))    # said, not hidden
            self.assertNotIn(u.HOME_PREFIX, open(out["path"]).read())

    def test_freezing_twice_gives_the_same_bytes(self):
        N = api("stages.noise")
        for vendor in VENDOR_OF_SPEC:
            a = N.freeze(str(CLONE_SKQD), vendor, str(tmpdir(self)))
            b = N.freeze(str(CLONE_SKQD), vendor, str(tmpdir(self)))
            self.assertEqual(a["sha256"], b["sha256"])
            self.assertEqual(open(a["path"], "rb").read(), open(b["path"], "rb").read())

    def test_ibm_file_names_the_calibration_record_of_the_simulation(self):
        """Stage 10 simulates with a stored calibration record; the noise file freezes its hash."""
        record = u.stored_aer_sample()["record"]
        doc = load(api("stages.noise").freeze(str(CLONE_SKQD), "ibm", str(tmpdir(self)))["path"])
        self.assertIn({"path": record, "sha256": sha256_file(CLONE_SKQD / record)}, doc["simulation_records"])

    def test_a_file_without_sources_is_refused(self):
        N = api("stages.noise")
        name = VENDOR_OF_SPEC["quantinuum"]
        spec = load(NOISE_SPECS / name)
        first = sorted(spec["sources"])[0]

        def without(*path):
            doc = copy.deepcopy(spec)
            node = doc
            for key in path[:-1]:
                node = node[key]
            del node[path[-1]]
            return doc

        cases = {"no sources": without("sources"), "no web address": without("sources", first, "url"),
                 "no access date of a source": without("sources", first, "accessed"),
                 "no access date": without("access_date"), "no numbers": without("model_inputs")}
        cases["empty sources"] = dict(copy.deepcopy(spec), sources={})
        cases["not a web address"] = copy.deepcopy(spec)
        cases["not a web address"]["sources"][first]["url"] = "see the vendor"
        cases["a source that is named but not listed"] = copy.deepcopy(spec)
        used = sorted(source_references(spec["devices"])[0])[0]
        del cases["a source that is named but not listed"]["sources"][used]
        for label, doc in cases.items():
            fake = u.link_clone(self, replace={SPEC_REL + name: u.as_bytes(doc)})
            target = tmpdir(self)
            with self.assertRaises(N.NoiseError, msg=label):
                N.freeze(fake["su2qc-skqd"], "quantinuum", str(target))
            self.assertEqual(list(target.iterdir()), [], label)
        N.freeze(u.link_clone(self, replace={SPEC_REL + name: u.as_bytes(spec)})["su2qc-skqd"], "quantinuum",
                 str(tmpdir(self)))                  # premise: the made-up clone itself is readable
        with self.assertRaises(N.NoiseError):
            N.freeze(str(CLONE_SKQD), "nobody", str(tmpdir(self)))

    def test_the_stage_cannot_reach_the_network(self):
        used = u.imported_modules(ROOT / "engine" / "stages" / "noise.py")
        self.assertEqual(used & u.NETWORK_MODULES, set())
        self.assertNotIn("subprocess", used)


class TestStage9(unittest.TestCase):
    def test_noise_file_of_the_request_is_frozen_and_recorded(self):
        for vendor in ("ibm", "quantinuum"):
            out, tmp = u.run_pipeline(self, vendor_request(vendor), first_stage=9, stop_after=9)
            stage = out["stages"][-1]
            self.assertEqual((stage["stage"], stage["status"]), (9, "DONE"), stage["why"])
            result = stage["result"]
            self.assertTrue(re.search(rf"noise_{vendor}_\d{{8}}\.json$", result["path"]))
            self.assertTrue(result["path"].startswith(out["run_dir"]))
            expected = api("stages.noise").freeze(str(CLONE_SKQD), vendor, str(tmpdir(self)))["sha256"]
            self.assertEqual((result["sha256"], sha256_file(result["path"])), (expected, expected))
            record = u.ledger_records(tmp / "ledger.jsonl")[out["ledger_seq"]]
            self.assertIn(expected, record["outputs"].values())


if __name__ == "__main__":
    unittest.main()
