"""M2 acceptance, step 2.4: stage 2 (machine-readable list of compression rules and adopted circuits) and stage 3
(fetch the family of a request into the run folder, verified) - engine/stages/families.py.  Standard library only.

Kickoff B.2-3: "list the compression rules and adopted circuits already learned; apply them to the requested
circuits".  A family is one gzipped JSON file with a 'circuits' list; each circuit carries the SHA-256 of its gate
list (work/su2qc-skqd/2x4_compression_using_ai_v1/src/c2x4/families.py, gates_sha256).  The conductor recomputes
that hash and the number of two-qubit gates of every circuit; nothing is taken from a header on trust.

What a wrong implementation gets wrong here: listing a header value without checking it, accepting a changed gate,
fetching the wrong family for a request, writing into the clone.
"""
import gzip
import json
import os
import re
import unittest

from _m2util import (C2X4, CLONE_ENC, CLONE_SKQD, LADDER_STUDY, ROOT, api, clone_status, family_facts, family_files, is_tracked,
                     ladder_request, load, load_gz, rel, sha256_file, tmpdir)

_LIST = {}


def listing():
    if "v" not in _LIST:
        _LIST["v"] = api("stages.families").list_families(str(ROOT))
    return _LIST["v"]


def by_path():
    return {f["path"]: f for f in listing()["families"]}


class TestList(unittest.TestCase):
    def test_every_family_file_is_listed_with_its_hash(self):
        files = family_files()
        self.assertGreaterEqual(len(files), 12)
        self.assertEqual(sorted(by_path()), sorted(rel(f) for f in files))
        for f in files:
            self.assertEqual(by_path()[rel(f)]["sha256"], sha256_file(f), f)

    def test_file_hashes_are_those_of_the_family_note(self):
        note = (C2X4 / "notes" / "009-family-api.md").read_text()
        noted = dict(re.findall(r"`([A-Za-z0-9_]+\.json\.gz)`: `([0-9a-f]{64})`", note))
        self.assertGreaterEqual(len(noted), 12)                           # premise: the note lists the frozen files
        listed = {os.path.basename(p): f["sha256"] for p, f in by_path().items()}
        for name, digest in noted.items():
            self.assertEqual(listed[name], digest, name)

    def test_contents_are_verified_not_copied_from_headers(self):
        for f in family_files():
            mine = family_facts(f)
            self.assertTrue(mine["hashes_ok"] and mine["counts_ok"], f)   # premise: the stored files are sound
            got = by_path()[rel(f)]
            self.assertIs(got["content_verified"], True, f)
            self.assertEqual((got["name"], got["lattice"], got["class"], got["n_circuits"]),
                             (mine["name"], mine["lattice"], mine["class"], mine["n_circuits"]), f)
            self.assertEqual(got["n_2q"], {"min": mine["n_2q_min"], "max": mine["n_2q_max"]}, f)
            header = mine["header"]
            if "n_2q" in header:                                          # the 2q counts equal the family headers
                self.assertEqual((got["n_2q"]["min"], got["n_2q"]["max"]), (header["n_2q"]["min"], header["n_2q"]["max"]), f)
            for key in ("g2", "m", "n_qubits"):
                self.assertEqual(got.get(key), header.get(key), (f, key))

    def test_ladder_study_families_match_their_build_results(self):
        seen = 0
        for f in family_files():
            m = re.search(r"/(2x(\d+)_class([AB]))\.json\.gz$", f)
            if not m:
                continue
            counts = load(LADDER_STUDY / "results" / "m2" / f"class{m.group(3)}_2x{m.group(2)}.json")["gate_counts"]
            got = by_path()[rel(f)]["n_2q"]
            self.assertEqual((got["min"], got["max"]), (counts["circuit_n2q_after_pp2_min"], counts["circuit_n2q_after_pp2_max"]), f)
            seen += 1
        self.assertGreaterEqual(seen, 4)

    def test_untracked_copies_are_marked(self):
        for f in family_files():
            tracked = is_tracked(CLONE_SKQD, os.path.relpath(f, CLONE_SKQD))
            self.assertIs(by_path()[rel(f)]["tracked"], tracked, f)
        self.assertTrue(any(not x["tracked"] for x in listing()["families"]))     # premise: the ladder study is a copy

    def test_rules_documents_and_plaquette_archives_are_listed(self):
        docs = {d["path"]: d["sha256"] for d in listing()["rules"]}
        for doc in (C2X4 / "MANUAL_lgt_circuit_compression.md", C2X4 / "notes" / "009-family-api.md"):
            self.assertEqual(docs[rel(doc)], sha256_file(doc))
        entries = sorted((CLONE_ENC / "compress" / "archive").glob("*/entries/*.json"))
        self.assertTrue(entries)
        archives = {a["folder"]: a for a in listing()["archives"]}
        folders = sorted({e.parent.parent.name for e in entries})
        self.assertEqual(sorted(archives), folders)
        for folder in folders:
            mine = [e for e in entries if e.parent.parent.name == folder]
            self.assertEqual(archives[folder]["n_entries"], len(mine), folder)
            self.assertEqual(archives[folder]["entries"][0]["sha256"], sha256_file(mine[0]))
            self.assertEqual(archives[folder]["entries"][0]["path"], rel(mine[0]))

    def test_listing_is_deterministic(self):
        again = api("stages.families").list_families(str(ROOT))
        self.assertEqual(json.dumps(again, sort_keys=True), json.dumps(listing(), sort_keys=True))


class TestVerify(unittest.TestCase):
    def altered(self, change):
        src = next(f for f in family_files() if f.endswith("2x2_classA.json.gz"))
        doc = load_gz(src)
        ident = change(doc)
        out = tmpdir(self) / "altered.json.gz"
        with gzip.open(out, "wt") as fh:
            json.dump(doc, fh)
        return str(out), ident

    def test_sound_family_passes(self):
        F = api("stages.families")
        src = next(f for f in family_files() if f.endswith("2x2_classA.json.gz"))
        out = F.verify_family(src)
        mine = family_facts(src)
        self.assertIs(out["ok"], True)
        self.assertEqual(out["bad"], [])
        self.assertEqual((out["n_circuits"], out["n_2q"]), (mine["n_circuits"], {"min": mine["n_2q_min"], "max": mine["n_2q_max"]}))
        self.assertEqual(out["sha256"], sha256_file(src))
        rewritten, _ = self.altered(lambda doc: None)                     # same content, written again: still sound
        self.assertIs(F.verify_family(rewritten)["ok"], True)

    def test_one_changed_gate_is_found(self):
        F = api("stages.families")

        def angle(doc):
            c = doc["circuits"][3]
            g = next(g for g in c["gates"] if isinstance(g[2], float))
            g[2] = g[2] + 1e-9
            return c["metadata"]["circuit_id"]

        def dropped(doc):
            c = doc["circuits"][5]
            del c["gates"][next(i for i, g in enumerate(c["gates"]) if len(g[1]) == 2)]
            return c["metadata"]["circuit_id"]

        def qubit(doc):
            c = doc["circuits"][0]
            g = next(g for g in c["gates"] if len(g[1]) == 2)
            g[1] = [g[1][1], g[1][0]]
            return c["metadata"]["circuit_id"]

        for change in (angle, dropped, qubit):
            path, ident = self.altered(change)
            out = F.verify_family(path)
            self.assertIs(out["ok"], False, change.__name__)
            self.assertEqual(out["bad"], [ident], change.__name__)

    def test_count_that_disagrees_with_the_gates_is_found(self):
        def count(doc):
            c = doc["circuits"][2]
            c["metadata"]["n_2q"] += 1                                    # the hash of the gate list is still right
            return c["metadata"]["circuit_id"]
        path, ident = self.altered(count)
        out = api("stages.families").verify_family(path)
        self.assertIs(out["ok"], False)
        self.assertEqual(out["bad"], [ident])

    def test_unreadable_family_is_an_error(self):
        F = api("stages.families")
        tmp = tmpdir(self)
        (tmp / "junk.json.gz").write_bytes(b"not gzip")
        for bad in (tmp / "junk.json.gz", tmp / "absent.json.gz"):
            with self.assertRaises((F.FamilyError, OSError, ValueError)):
                F.verify_family(str(bad))


class TestFetch(unittest.TestCase):
    def expected_family(self, Lx, cls):
        """The test's own selection: frozen families of this lattice and class that cover the full range of k
        (no 'kmin' in the header, not an '_operator' file); fewest two-qubit gates (largest circuit), then name."""
        cands = []
        for f in family_files():
            facts = family_facts(f)
            h = facts["header"]
            if h["lattice"] == f"2x{Lx}" and h["class"] == cls and "kmin" not in h and not h["name"].endswith("_operator"):
                cands.append((facts["n_2q_max"], h["name"], f, facts))
        self.assertTrue(cands, (Lx, cls))
        return sorted(cands)[0]

    def fetch(self, Lx, cls="A"):
        tmp = tmpdir(self)
        run_dir = tmp / "run"
        run_dir.mkdir()
        before = clone_status()
        out = api("stages.families").fetch(api("request").validate(ladder_request(Lx)), project_root=str(ROOT),
                                           run_dir=str(run_dir), family_class=cls)
        self.assertEqual(clone_status(), before)
        return out, run_dir

    def test_fetch_copies_the_verified_family_into_the_run_folder(self):
        for Lx, cls in ((2, "A"), (2, "B"), (4, "A"), (5, "A")):
            _, name, src, facts = self.expected_family(Lx, cls)
            out, run_dir = self.fetch(Lx, cls)
            self.assertEqual(out["family"], name, (Lx, cls))
            self.assertEqual(out["source_path"], rel(src))
            self.assertEqual(out["sha256"], sha256_file(src))
            self.assertTrue(os.path.realpath(out["path"]).startswith(os.path.realpath(run_dir) + os.sep))
            self.assertEqual(sha256_file(out["path"]), out["sha256"])
            self.assertIs(out["verified"], True)
            self.assertEqual(out["n_circuits"], facts["n_circuits"])
            self.assertEqual(out["n_2q"], {"min": facts["n_2q_min"], "max": facts["n_2q_max"]})
            doc = load_gz(src)
            want = [(c["metadata"]["circuit_id"], c["metadata"]["n_2q"], c["metadata"]["content_sha256"]) for c in doc["circuits"]]
            self.assertEqual([(c["circuit_id"], c["n_2q"], c["content_sha256"]) for c in out["circuits"]], want)

    def test_the_newer_cheaper_2x4_family_is_chosen_by_rule(self):
        n2q, name, _, _ = self.expected_family(4, "A")
        others = [family_facts(f) for f in family_files()]
        rivals = [x for x in others if x["header"]["lattice"] == "2x4" and x["header"]["class"] == "A"]
        self.assertGreaterEqual(len(rivals), 2)                           # premise: there is a choice to make
        self.assertEqual(n2q, min(x["n_2q_max"] for x in rivals))
        self.assertEqual(self.fetch(4, "A")[0]["family"], name)

    def test_no_family_for_a_size_without_a_file(self):
        F = api("stages.families")
        run_dir = tmpdir(self)
        with self.assertRaises(F.FamilyError):
            F.fetch(api("request").validate(ladder_request(9)), project_root=str(ROOT), run_dir=str(run_dir))
        with self.assertRaises(F.FamilyError):
            F.fetch(api("request").validate(ladder_request(2)), project_root=str(ROOT), run_dir=str(run_dir),
                    family_class="C")
        with self.assertRaises(F.FamilyError):                            # circuits exist at one coupling only
            F.fetch(api("request").validate(ladder_request(2, g2=ladder_request(2)["g2"] + 1.5)),
                    project_root=str(ROOT), run_dir=str(run_dir))
        self.assertEqual(os.listdir(run_dir), [])


if __name__ == "__main__":
    unittest.main()
