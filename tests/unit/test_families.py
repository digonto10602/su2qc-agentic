"""Unit tests of engine/stages/families.py (plan 002 step 2.4) on a made-up project with tiny family files and tiny
git clones under scratch/unit-tests/; the locked acceptance tests use the real files."""
import gzip
import json
import os
import subprocess
import unittest
from unittest import mock

from _util import tmpdir
from engine.stages import families as F


def git(folder, *args):
    subprocess.run(["git", "-C", str(folder), "-c", "user.name=unit", "-c", "user.email=unit@example.invalid",
                    "-c", "commit.gpgsign=false", *args], check=True, capture_output=True, text=True)


def circuit(ident, n2q, extra=0):
    gates = [["cx", [0, 1], None]] * n2q + [["rz", [0], 0.25 + extra], ["unitary", [1], {"u": [[1.0, 0.0], [0.0, 1.0]]}]]
    return {"gates": gates, "metadata": {"circuit_id": ident, "n_2q": n2q, "content_sha256": F.gates_sha256(gates)}}


def write_family(path, name, lattice, cls, counts, **header):
    document = {"name": name, "lattice": lattice, "class": cls,
                "circuits": [circuit(f"{name}-{i}", n) for i, n in enumerate(counts)], **header}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with gzip.open(path, "wt") as handle:
        json.dump(document, handle)
    return document


class Project(unittest.TestCase):
    def setUp(self):
        self.root = tmpdir(self)
        # the made-up project has no coverage rules; the real rule that reads the encoding is tested in test_m3_audit_fixes
        patcher = mock.patch.object(F, "header_encoding", return_value="made-up-codec")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.skqd = self.root / "work" / "su2qc-skqd"
        self.enc = self.root / "work" / "su2qc-encoding"
        fam = self.skqd / "2x2_compression_using_ai_v1" / "data" / "families"
        write_family(fam / "cc_2x2_classA.json.gz", "cc_2x2_classA", "2x2", "A", [5, 5], g2=4.0, m=0.75, n_qubits=12)
        write_family(fam / "cc_2x2_classA_v2.json.gz", "cc_2x2_classA_v2", "2x2", "A", [3, 4], g2=4.0, m=0.75, n_qubits=12)
        write_family(fam / "cc_2x2_classA_k5.json.gz", "cc_2x2_classA_k5", "2x2", "A", [1], kmin=5, addon_of={"family": "x"})
        write_family(fam / "cc_2x2_classB.json.gz", "cc_2x2_classB", "2x2", "B", [2, 6])
        notes = self.skqd / "2x4_compression_using_ai_v1" / "notes"
        notes.mkdir(parents=True)
        (self.skqd / "2x4_compression_using_ai_v1" / "MANUAL_lgt_circuit_compression.md").write_text("manual\n")
        (notes / "009-family-api.md").write_text("api\n")
        git(self.skqd, "init", "-q")
        git(self.skqd, "add", "-A")
        git(self.skqd, "commit", "-q", "-m", "c")
        # a study folder copied into the clone and not committed
        write_family(self.skqd / "ladder_2x5_2x6_v1" / "families" / "2x5_classA.json.gz", "2x5_classA", "2x5", "A", [7, 9],
                     n_qubits=36)
        write_family(self.skqd / "ladder_2x5_2x6_v1" / "families" / "2x5_classA_operator.json.gz", "2x5_classA_operator",
                     "2x5", "A", [1])
        for folder, names in (("b_folder", ["e2.json", "e1.json"]), ("a_folder", ["z.json"])):
            (self.enc / "compress" / "archive" / folder / "entries").mkdir(parents=True)
            for name in names:
                (self.enc / "compress" / "archive" / folder / "entries" / name).write_text("{}")
        git(self.enc, "init", "-q")
        git(self.enc, "add", "-A")
        git(self.enc, "commit", "-q", "-m", "c")


class TestVerify(Project):
    def path(self, name="cc_2x2_classA.json.gz"):
        return str(self.skqd / "2x2_compression_using_ai_v1" / "data" / "families" / name)

    def rewrite(self, change):
        document = json.load(gzip.open(self.path(), "rt"))
        change(document)
        out = str(self.root / "changed.json.gz")
        with gzip.open(out, "wt") as handle:
            json.dump(document, handle)
        return out

    def test_sound(self):
        out = F.verify_family(self.path())
        self.assertEqual((out["ok"], out["bad"], out["n_circuits"], out["n_2q"]), (True, [], 2, {"min": 5, "max": 5}))

    def test_each_kind_of_disagreement_is_found_once_and_in_file_order(self):
        def change(document):
            document["circuits"][1]["gates"][-2][2] += 1e-12            # hash differs
            document["circuits"][0]["metadata"]["n_2q"] = 9             # count differs
        out = F.verify_family(self.rewrite(change))
        self.assertEqual((out["ok"], out["bad"]), (False, ["cc_2x2_classA-0", "cc_2x2_classA-1"]))
        self.assertEqual(out["n_2q"], {"min": 5, "max": 5})             # recounted from the gates, not the metadata

    def test_missing_metadata_counts_as_a_disagreement(self):
        out = F.verify_family(self.rewrite(lambda d: d["circuits"][0]["metadata"].pop("content_sha256")))
        self.assertEqual(out["bad"], ["cc_2x2_classA-0"])

    def test_a_circuit_without_an_id_is_named_by_its_position(self):
        def change(document):
            del document["circuits"][1]["metadata"]["circuit_id"]
            document["circuits"][1]["metadata"]["n_2q"] = 0
        self.assertEqual(F.verify_family(self.rewrite(change))["bad"], ["#1"])

    def test_malformed_files_are_errors_not_verdicts(self):
        for change in (lambda d: d.update(circuits=[]), lambda d: d.update(circuits="x"),
                       lambda d: d["circuits"][0].pop("gates"), lambda d: d["circuits"].__setitem__(0, 3),
                       lambda d: d["circuits"][0].update(metadata=None)):
            with self.assertRaises(F.FamilyError):
                F.verify_family(self.rewrite(change))
        (self.root / "text.json.gz").write_bytes(gzip.compress(b"[1, 2]"))
        (self.root / "cut.json.gz").write_bytes(gzip.compress(b'{"circuits": [')[:-5])
        for name in ("text.json.gz", "cut.json.gz", "absent.json.gz"):
            with self.assertRaises(F.FamilyError):
                F.verify_family(str(self.root / name))


class TestList(Project):
    def test_listing(self):
        out = F.list_families(str(self.root))
        names = [f["path"] for f in out["families"]]
        self.assertEqual(names, sorted(names))
        self.assertEqual(len(names), 6)
        entry = {os.path.basename(f["path"]): f for f in out["families"]}
        a = entry["cc_2x2_classA.json.gz"]
        self.assertEqual((a["name"], a["lattice"], a["class"], a["n_circuits"], a["n_2q"], a["g2"], a["m"], a["n_qubits"]),
                         ("cc_2x2_classA", "2x2", "A", 2, {"min": 5, "max": 5}, 4.0, 0.75, 12))
        self.assertTrue(a["tracked"] and a["content_verified"])
        self.assertEqual(entry["cc_2x2_classA_k5.json.gz"]["kmin"], 5)
        self.assertEqual(entry["cc_2x2_classA_k5.json.gz"]["addon_of"], {"family": "x"})
        self.assertNotIn("kmin", a)
        self.assertNotIn("g2", entry["cc_2x2_classB.json.gz"])
        self.assertFalse(entry["2x5_classA.json.gz"]["tracked"])
        self.assertEqual(entry["2x5_classA.json.gz"]["path"], os.path.join("work", "su2qc-skqd", "ladder_2x5_2x6_v1",
                                                                          "families", "2x5_classA.json.gz"))
        self.assertEqual([r["path"] for r in out["rules"]], [os.path.join("work", "su2qc-skqd", "2x4_compression_using_ai_v1", p)
                                                             for p in ("MANUAL_lgt_circuit_compression.md",
                                                                       os.path.join("notes", "009-family-api.md"))])
        self.assertEqual([(a["folder"], a["n_entries"]) for a in out["archives"]], [("a_folder", 1), ("b_folder", 2)])
        self.assertEqual([e["path"].rsplit("/", 1)[1] for e in out["archives"][1]["entries"]], ["e1.json", "e2.json"])
        self.assertEqual(sorted(out["sources"]), ["su2qc-encoding", "su2qc-skqd"])
        self.assertRegex(out["sources"]["su2qc-skqd"]["commit"], r"^[0-9a-f]{40}$")
        json.dumps(out)

    def test_a_changed_file_is_flagged_not_hidden(self):
        path = self.skqd / "2x2_compression_using_ai_v1" / "data" / "families" / "cc_2x2_classB.json.gz"
        document = json.load(gzip.open(path, "rt"))
        document["circuits"][0]["metadata"]["n_2q"] = 99
        with gzip.open(path, "wt") as handle:
            json.dump(document, handle)
        entry = next(f for f in F.list_families(str(self.root))["families"] if f["name"] == "cc_2x2_classB")
        self.assertIs(entry["content_verified"], False)
        self.assertEqual(entry["n_2q"], {"min": 2, "max": 6})           # recounted from the gates

    def test_missing_rule_document_is_an_error(self):
        os.unlink(self.skqd / "2x4_compression_using_ai_v1" / "notes" / "009-family-api.md")
        with self.assertRaises(F.FamilyError):
            F.list_families(str(self.root))

    def test_clones_argument_overrides_the_default_place(self):
        moved = self.root / "elsewhere"
        os.rename(self.skqd, moved)
        out = F.list_families(str(self.root), clones={"su2qc-skqd": str(moved)})
        self.assertEqual(len(out["families"]), 6)
        self.assertTrue(out["families"][0]["path"].startswith("elsewhere"))


def stored(state="stored", root=None, record=None):
    """A made-up coverage answer; ``root``: its stage-3 evidence lists every family file of the made-up clone with the
    hash it has now (``record``: path -> hash overrides, a ``None`` hash leaves the file out)."""
    stage = {"state": state, "why": "no circuits at this coupling"}
    if root is not None:
        evidence = {F._rel(path, root): F._sha256_file(path) for path in F._family_files(F._clone(root, F.SKQD, None))}
        evidence.update(record or {})
        stage["evidence"] = [{"path": path, "sha256": digest} for path, digest in sorted(evidence.items())
                             if digest is not None]
    return {"covered": True, "stopped_because": "x", "stages": {"3": stage}}


class TestFetch(Project):
    def fetch(self, Lx=2, cls="A", state="stored", record=None, **more):
        self.run_dir = self.root / "run"
        request = {"lattice": "ladder", "Lx": Lx, "jmax": 0.5, "g2": 4.0}
        with mock.patch.object(F.coverage, "lookup", return_value=stored(state, str(self.root), record)):
            return F.fetch(request, project_root=str(self.root), run_dir=str(self.run_dir), family_class=cls,
                           table={}, **more)

    def test_rule_excludes_add_ons_and_operator_files_and_prefers_fewer_gates(self):
        out = self.fetch(2, "A")
        self.assertEqual(out["family"], "cc_2x2_classA_v2")             # max 4 beats max 5; the k5 add-on (1) is excluded
        self.assertEqual(out["n_2q"], {"min": 3, "max": 4})
        self.assertEqual(self.fetch(2, "B")["family"], "cc_2x2_classB")
        self.assertEqual(self.fetch(5, "A")["family"], "2x5_classA")    # the operator file (1 gate) is excluded
        self.assertEqual(sorted(os.listdir(self.run_dir)),                 # the three fetches of this test
                         ["2x5_classA.json.gz", "cc_2x2_classA_v2.json.gz", "cc_2x2_classB.json.gz"])

    def test_tie_goes_to_the_name(self):
        fam = self.skqd / "2x2_compression_using_ai_v1" / "data" / "families"
        write_family(fam / "cc_2x2_classA_a.json.gz", "cc_2x2_classA_a", "2x2", "A", [4])
        self.assertEqual(self.fetch(2, "A")["family"], "cc_2x2_classA_a")

    def test_result_fields_and_the_copy(self):
        out = self.fetch(2, "A")
        self.assertTrue(out["verified"])
        self.assertEqual(out["path"], str(self.run_dir / "cc_2x2_classA_v2.json.gz"))
        with open(out["path"], "rb") as copy, open(self.root / out["source_path"], "rb") as source:
            self.assertEqual(copy.read(), source.read())
        self.assertEqual([c["circuit_id"] for c in out["circuits"]], ["cc_2x2_classA_v2-0", "cc_2x2_classA_v2-1"])
        self.assertEqual([c["n_2q"] for c in out["circuits"]], [3, 4])
        self.assertEqual(out["sha256"], F.verify_family(out["path"])["sha256"])

    def test_a_family_that_fails_verification_is_not_fetched_and_leaves_nothing(self):
        path = self.skqd / "2x2_compression_using_ai_v1" / "data" / "families" / "cc_2x2_classA_v2.json.gz"
        document = json.load(gzip.open(path, "rt"))
        document["circuits"][1]["metadata"]["n_2q"] = 9
        with gzip.open(path, "wt") as handle:
            json.dump(document, handle)
        with self.assertRaises(F.FamilyError) as caught:
            self.fetch(2, "A")
        self.assertIn("cc_2x2_classA_v2-1", str(caught.exception))
        self.assertFalse(self.run_dir.exists())

    def test_a_file_that_differs_from_the_hash_in_the_coverage_table_is_not_fetched(self):
        """N6: a family rewritten consistently (its own hashes and counts agree) is still not the frozen file."""
        rel = "work/su2qc-skqd/2x2_compression_using_ai_v1/data/families/cc_2x2_classA_v2.json.gz"
        path = self.root / rel
        recorded = F._sha256_file(str(path))
        document = json.load(gzip.open(path, "rt"))
        document["circuits"][0]["gates"][-2][2] = 0.5                 # an angle changed ...
        document["circuits"][0]["metadata"]["content_sha256"] = F.gates_sha256(document["circuits"][0]["gates"])
        with gzip.open(path, "wt") as handle:                         # ... and the file kept consistent
            json.dump(document, handle)
        self.assertTrue(F.verify_family(str(path))["ok"])
        with self.assertRaises(F.FamilyError) as caught:
            self.fetch(2, "A", record={rel: recorded})
        self.assertIn("not the frozen file", str(caught.exception))
        self.assertIn(rel, str(caught.exception))
        self.assertFalse(self.run_dir.exists())

    def test_a_file_the_table_does_not_record_is_not_fetched(self):
        rel = "work/su2qc-skqd/2x2_compression_using_ai_v1/data/families/cc_2x2_classA_v2.json.gz"
        with self.assertRaises(F.FamilyError) as caught:
            self.fetch(2, "A", record={rel: None})
        self.assertIn("records no hash", str(caught.exception))
        self.assertFalse(self.run_dir.exists())
        with self.assertRaises(F.FamilyError):                       # a stage without evidence at all
            with mock.patch.object(F.coverage, "lookup", return_value=stored()):
                F.fetch({"lattice": "ladder", "Lx": 2, "jmax": 0.5, "g2": 4.0}, project_root=str(self.root),
                        run_dir=str(self.run_dir), table={})
        self.assertFalse(self.run_dir.exists())

    def test_a_matching_hash_fetches(self):
        self.assertTrue(self.fetch(2, "A")["verified"])

    def test_refusals(self):
        for kwargs in (dict(state="missing"), dict(state="runnable"), dict(cls="C"), dict(Lx=3)):
            with self.assertRaises(F.FamilyError, msg=repr(kwargs)):
                self.fetch(**kwargs)
            self.assertFalse(self.run_dir.exists(), kwargs)
        with self.assertRaises(F.FamilyError):
            F.fetch({"lattice": "plaquette", "jmax": 1}, project_root=str(self.root), run_dir=str(self.root / "r2"),
                    table={})
        with mock.patch.object(F.coverage, "lookup", return_value={"covered": False, "stopped_because": "no", "stages": {}}):
            with self.assertRaises(F.FamilyError):
                F.fetch({"lattice": "ladder", "Lx": 2, "jmax": 1.0, "g2": 4.0}, project_root=str(self.root),
                        run_dir=str(self.root / "r3"), table={})

    def test_an_existing_copy_is_not_overwritten(self):
        self.fetch(2, "A")
        with self.assertRaises(F.FamilyError):
            self.fetch(2, "A")
        self.assertEqual(os.listdir(self.run_dir), ["cc_2x2_classA_v2.json.gz"])

    def test_the_clone_is_left_alone(self):
        before = subprocess.run(["git", "-C", str(self.skqd), "status", "--porcelain"], capture_output=True, text=True).stdout
        self.fetch(2, "A")
        F.list_families(str(self.root))
        after = subprocess.run(["git", "-C", str(self.skqd), "status", "--porcelain"], capture_output=True, text=True).stdout
        self.assertEqual(before, after)


class TestHandlers(Project):
    def context(self):
        return {"project_root": str(self.root), "clones": None, "run_dir": str(self.root / "run"), "table": {},
                "request": {"lattice": "ladder", "Lx": 2, "jmax": 0.5, "g2": 4.0}}

    def test_stage_2(self):
        out = F.handler_stage2(self.context())
        self.assertEqual(out["status"], "DONE")
        self.assertEqual(len(out["result"]["families"]), 6)
        json.dumps(out)

    def test_stage_3_copies_into_a_family_folder_of_the_run_folder(self):
        with mock.patch.object(F.coverage, "lookup", return_value=stored(root=str(self.root))):
            out = F.handler_stage3(self.context())
        self.assertEqual(out["status"], "DONE")
        self.assertEqual(out["result"]["path"], str(self.root / "run" / "family" / "cc_2x2_classA_v2.json.gz"))
        json.dumps(out)

    def test_both_are_registered(self):
        from engine import pipeline
        self.assertIs(pipeline.HANDLERS[2], F.handler_stage2)
        self.assertIs(pipeline.HANDLERS[3], F.handler_stage3)


if __name__ == "__main__":
    unittest.main()
