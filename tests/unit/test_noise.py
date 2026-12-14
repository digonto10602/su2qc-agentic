"""Unit tests of engine/stages/noise.py (step 3.2) on made-up device files (tiny; the acceptance tests use the real ones)."""
import copy
import json
import unittest
from pathlib import Path

from _util import ROOT, tmpdir
from engine.stages import noise as N

SPEC_DIR = Path(N.SPEC_DIR)


def good_spec():
    return {"vendor": "toy", "access_date": "2026-01-02",
            "sources": {"s1": {"url": "https://example.org/a", "accessed": "2026-01-02"},
                        "s2": {"url": "https://example.org/b", "accessed": "2026-01-03"}},
            "devices": {"dev": {"p2": {"value": 0.01, "source": "s1"}, "T1": {"value": 1e-4, "source": None},
                                "list": [{"value": 1, "source": "s2"}, {"value": 2, "source": None}]}},
            "model_inputs": {"_note": "x", "dev": {"p2": 0.01, "T1": 1e-4}}}


class TestFreeze(unittest.TestCase):
    def clone(self, spec, vendor="toy"):
        root = tmpdir(self) / "skqd"
        folder = root / SPEC_DIR
        folder.mkdir(parents=True)
        (folder / f"device_specs_{vendor}.json").write_text(json.dumps(spec, indent=1))
        return str(root)

    def refused(self, spec):
        out = tmpdir(self) / "out"
        out.mkdir()
        with self.assertRaises(N.NoiseError):
            N.freeze(self.clone(spec), "toy", str(out))
        self.assertEqual(list(out.iterdir()), [])

    def test_a_good_file_is_a_dated_copy_and_repeatable(self):
        clone = self.clone(good_spec())
        a, b = tmpdir(self), tmpdir(self)
        first, second = N.freeze(clone, "toy", str(a)), N.freeze(clone, "toy", str(b))
        self.assertTrue(first["path"].endswith("noise_toy_20260102.json"))
        self.assertEqual((first["vendor"], first["date"]), ("toy", "2026-01-02"))
        self.assertEqual(Path(first["path"]).read_bytes(), Path(second["path"]).read_bytes())
        self.assertEqual(first["sha256"], second["sha256"])
        doc = json.loads(Path(first["path"]).read_text())
        spec = good_spec()
        self.assertEqual(doc["model_inputs"], {"dev": spec["model_inputs"]["dev"]})        # "_note" is not a device
        self.assertEqual((doc["devices"], doc["sources"]), (spec["devices"], spec["sources"]))
        self.assertEqual(doc["unsourced"], ["/dev/T1", "/dev/list/1"])
        self.assertNotIn("simulation_records", doc)                                          # only IBM has one
        self.assertEqual(len(doc["frozen_from"]), 1)

    def test_refusals(self):
        spec = good_spec()
        cases = []
        for key in ("sources", "access_date", "model_inputs", "devices"):
            doc = copy.deepcopy(spec)
            del doc[key]
            cases.append(doc)
        for edit in (lambda d: d["sources"].update(s1={"accessed": "2026-01-02"}),
                     lambda d: d["sources"].update(s1={"url": "https://example.org/a"}),
                     lambda d: d["sources"].update(s1={"url": "http://example.org/a", "accessed": "2026-01-02"}),
                     lambda d: d.update(access_date="today"),
                     lambda d: d.update(sources={}),
                     lambda d: d.update(model_inputs={"_note": "only"}),
                     lambda d: d["sources"].pop("s2")):
            doc = copy.deepcopy(spec)
            edit(doc)
            cases.append(doc)
        for doc in cases:
            self.refused(doc)

    def test_a_date_with_a_remark_is_copied_as_it_stands(self):
        spec = good_spec()
        spec["sources"]["s1"]["accessed"] = "2026-01-02 (search result; not fetched)"
        out = N.freeze(self.clone(spec), "toy", str(tmpdir(self)))
        doc = json.loads(Path(out["path"]).read_text())
        self.assertEqual(doc["sources"], spec["sources"])
        self.assertEqual(doc["not_fetched"], ["s1"])

    def test_not_fetched_is_every_remark_sorted_and_only_remarks(self):
        spec = good_spec()
        self.assertEqual(self.frozen(spec)["not_fetched"], [])
        spec["sources"]["s2"]["accessed"] = "2026-01-03\tsaw only a snippet"        # tab as separator, any wording
        spec["sources"]["s1"]["accessed"] = "2026-01-02  (x)  "                    # blanks around the remark
        spec["sources"]["s0"] = {"url": "https://example.org/z", "accessed": "2026-01-04   "}   # blanks only: no remark
        doc = self.frozen(spec)
        self.assertEqual(doc["not_fetched"], ["s1", "s2"])
        self.assertEqual(doc["sources"], spec["sources"])                              # copied, never trimmed

    def test_an_accessed_text_that_does_not_start_with_a_date_is_refused(self):
        for text in ("", "   ", "(2026-01-02)", "see 2026-01-02", "02-01-2026", "2026-1-2", "2026-01-021",
                     "2026-01-02x", "20260102", 20260102, None, ["2026-01-02"]):
            spec = good_spec()
            spec["sources"]["s1"]["accessed"] = text
            self.refused(spec)

    def frozen(self, spec):
        return json.loads(Path(N.freeze(self.clone(spec), "toy", str(tmpdir(self)))["path"]).read_text())

    def test_unknown_or_unsafe_vendor_is_refused(self):
        clone = self.clone(good_spec())
        for vendor in ("nobody", "../toy", "", None):
            with self.assertRaises(N.NoiseError):
                N.freeze(clone, vendor, str(tmpdir(self)))

    def test_ibm_needs_its_calibration_record(self):
        root = tmpdir(self) / "skqd"
        (root / SPEC_DIR).mkdir(parents=True)
        (root / SPEC_DIR / "device_specs_ibm.json").write_text(json.dumps(good_spec()))
        with self.assertRaises(N.NoiseError):                     # no stored sample names a record
            N.freeze(str(root), "ibm", str(tmpdir(self)))
        samples = root / N.SAMPLE_DIR
        samples.mkdir(parents=True)
        (samples / "aer_echo_chunk0_seed1_10shots.json").write_text(json.dumps({"record": "rec/cal.json"}))
        with self.assertRaises(N.NoiseError):                     # the named record is not there
            N.freeze(str(root), "ibm", str(tmpdir(self)))
        (root / "rec").mkdir()
        (root / "rec" / "cal.json").write_text("{}")
        out = N.freeze(str(root), "ibm", str(tmpdir(self)))
        doc = json.loads(Path(out["path"]).read_text())
        self.assertEqual([r["path"] for r in doc["simulation_records"]], ["rec/cal.json"])

    def test_handler_reports_done_and_failed(self):
        clone = self.clone(good_spec())
        run = tmpdir(self)
        context = {"request": {"vendor": "toy"}, "clones": {"su2qc-skqd": clone}, "project_root": str(ROOT),
                   "run_dir": str(run)}
        out = N.handler_stage9(context)
        self.assertEqual(out["status"], "DONE")
        self.assertTrue(out["result"]["path"].startswith(str(run)))
        self.assertEqual(N.handler_stage9(dict(context, request={}))["status"], "FAILED")
        self.assertEqual(N.handler_stage9(dict(context, request={"vendor": "nobody"}))["status"], "FAILED")


if __name__ == "__main__":
    unittest.main()
