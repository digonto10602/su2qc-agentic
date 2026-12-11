"""M2 acceptance, fixes folded in from the milestone-1 audit (reports/audits/001): N2 (the reference is the committed
file, not whatever lies in the clone's folder), the related "output that is also an input" case, N3 (a volatile key
may not hide a verdict in the stored reference), N7 (what a ledger record must say about the conductor and threads).

All but the last class use a tiny made-up project with its own small git repository under scratch/ and the system
Python (standard library only, a fraction of a second per replay); the real clones are not touched.
TestRecordProvenance.test_real_gate_record replays gate E2 once in the `coding` environment (about 5 s of CPU).
"""
import os
import unittest

from _m2util import (CLONE_SKQD, ROOT, api, clone_head, clone_status, dump, git, last_record, load, make_tiny_project,
                     not_busy, sha256_bytes, tiny_reference, tiny_replay, tiny_task, tmpdir)


def head_blob_sha(clone, path):
    import subprocess
    raw = subprocess.run(["git", "-C", str(clone), "show", f"HEAD:{path}"], capture_output=True, check=True,
                         env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"}).stdout
    return sha256_bytes(raw)


class TestReferenceIsTheCommittedFile(unittest.TestCase):
    def test_edited_reference_in_the_folder_is_not_used(self):
        proj, clone = make_tiny_project(self)
        committed = head_blob_sha(clone, "validation/A.json")
        dump(tiny_reference(2), clone / "validation" / "A.json", indent=1)      # an uncommitted edit: value 1 -> 2
        out = tiny_replay(self, proj, tiny_task("a", args=("1",), output="validation/A.json"))
        self.assertEqual(out["status"], "EQUAL", out)                           # the gate still gives the committed value
        self.assertEqual(out["reference_source"], "HEAD")
        self.assertEqual(out["worktree_differs"], ["validation/A.json"])
        rec = last_record(proj / "ledger.jsonl")
        self.assertEqual(rec["reference_source"], "HEAD")
        self.assertEqual(rec["worktree_differs"], ["validation/A.json"])
        self.assertEqual(rec["references"]["validation/A.json"], committed)
        self.assertEqual(rec["commit"], clone_head(clone))

    def test_reference_overwritten_by_the_gate_itself_cannot_make_it_pass(self):
        """The case of gate E3 run inside a clone: it rewrites its own reference; a later comparison against the
        folder would compare the result with itself."""
        proj, clone = make_tiny_project(self)
        dump(tiny_reference(2), clone / "validation" / "B.json", indent=1)      # folder says 2, the commit says 1
        out = tiny_replay(self, proj, tiny_task("b", args=("2",), output="validation/B.json"))
        self.assertEqual(out["status"], "DIFFERENT", out)
        paths = sorted(d["path"] for d in out["comparisons"][0]["differences"])
        self.assertEqual(paths, ["/criteria/0/value", "/data/value"])
        self.assertEqual(last_record(proj / "ledger.jsonl")["status"], "DIFFERENT")

    def test_clean_clone_reports_nothing_unusual(self):
        proj, clone = make_tiny_project(self)
        out = tiny_replay(self, proj, tiny_task("a", args=("1",), output="validation/A.json"))
        self.assertEqual((out["status"], out["reference_source"], out["worktree_differs"]), ("EQUAL", "HEAD", []))
        self.assertEqual(git(clone, "status", "--porcelain"), "")               # the replay left the clone alone

    def test_explicit_reference_folder_is_named_as_such(self):
        proj, clone = make_tiny_project(self)
        refs = proj / "other_refs"
        (refs / "validation").mkdir(parents=True)
        dump(tiny_reference(5), refs / "validation" / "A.json")
        out = tiny_replay(self, proj, tiny_task("a", args=("5",), output="validation/A.json"), references_dir=str(refs))
        self.assertEqual((out["status"], out["reference_source"]), ("EQUAL", "directory"))
        self.assertEqual(last_record(proj / "ledger.jsonl")["reference_source"], "directory")


class TestOutputThatIsAlsoAnInput(unittest.TestCase):
    def test_output_not_written_by_the_command_is_not_equal(self):
        proj, clone = make_tiny_project(self)
        task = tiny_task("c", script="noop.py", args=(), output="validation/C.json", inputs=["noop.py", "validation/C.json"])
        out = tiny_replay(self, proj, task)                                     # the copy of the input is still there
        self.assertEqual(out["status"], "DIFFERENT", out)
        comparison = out["comparisons"][0]
        self.assertIs(comparison["written"], False)
        self.assertIn("did not write", comparison["error"])
        self.assertEqual(last_record(proj / "ledger.jsonl")["status"], "DIFFERENT")

    def test_output_rewritten_with_the_same_content_is_equal(self):
        proj, clone = make_tiny_project(self)
        task = tiny_task("d", args=("1",), output="validation/D.json", inputs=["gate.py", "validation/D.json"])
        out = tiny_replay(self, proj, task)
        self.assertEqual(out["status"], "EQUAL", out)
        self.assertIs(out["comparisons"][0]["written"], True)


class TestVolatileAgainstTheReference(unittest.TestCase):
    def test_pointer_whose_subtree_holds_a_flag_is_refused_before_the_run(self):
        proj, clone = make_tiny_project(self)
        task = tiny_task("a", args=("1",), output="validation/A.json", volatile=["/runtime_s", "/environment", "/meta"])
        api("registry").validate_task(task, environments={"system": {"python": "/usr/bin/python3"}})   # the name alone is fine
        out = tiny_replay(self, proj, task)
        self.assertEqual(out["status"], "REFUSED", out)
        self.assertEqual(out["refused_by"], "volatile")
        self.assertIn("/meta/ok", out["reason"])
        self.assertIsNone(out["run"])
        self.assertEqual(out["comparisons"], [])
        rec = last_record(proj / "ledger.jsonl")
        self.assertEqual((rec["status"], rec["refused_by"]), ("REFUSED", "volatile"))
        runs = proj / "runs"
        self.assertFalse(runs.exists() and any((d / "validation").exists() for d in runs.iterdir()))

    def test_harmless_volatile_keys_still_pass(self):
        proj, clone = make_tiny_project(self)
        out = tiny_replay(self, proj, tiny_task("a", args=("1",), output="validation/A.json",
                                               volatile=["/runtime_s", "/environment", "/meta/host"]))
        self.assertEqual((out["status"], out["reference_source"]), ("EQUAL", "HEAD"), out)


class TestRecordProvenance(unittest.TestCase):
    def test_tiny_record_names_conductor_threads_and_machine(self):
        proj, clone = make_tiny_project(self)
        task = dict(tiny_task("a", args=("1",), output="validation/A.json"), env={"RAYON_NUM_THREADS": "2"})
        tiny_replay(self, proj, task)
        rec = last_record(proj / "ledger.jsonl")
        self.assertEqual(rec["conductor"]["commit"], clone_head(ROOT))          # this project's commit, not the clone's
        self.assertIsInstance(rec["conductor"]["dirty"], bool)
        self.assertEqual(rec["threads"], {"OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1",
                                          "NUMEXPR_NUM_THREADS": "1", "RAYON_NUM_THREADS": "2"})
        self.assertEqual(rec["machine"]["n_cpus"], os.cpu_count())
        self.assertIsInstance(rec["machine"]["cpu_model"], str)
        self.assertGreater(rec["machine"]["mem_total_bytes"], 0)
        text = open(proj / "ledger.jsonl").read()
        home = os.path.expanduser("~")
        self.assertNotIn(home, text)                                            # no home path and no login name
        self.assertNotIn(os.path.basename(home), text.replace(str(proj), ""))

    def test_real_gate_record(self):
        R = api("registry")
        envs = R.load_environments(str(ROOT / "projects" / "environments.json"))
        task = R.load_registry(str(ROOT / "projects" / "su2qc-skqd" / "registry"), environments=envs)["skqd.gate.E2"]
        tmp = tmpdir(self)
        before = clone_status()
        out = not_busy(self, api("replay").replay(task, project_root=str(ROOT), environments=envs,
                                                  runs_dir=str(tmp / "runs"), ledger_path=str(tmp / "ledger.jsonl"),
                                                  wait_seconds=60))
        self.assertEqual(clone_status(), before)
        self.assertEqual((out["status"], out["reference_source"], out["worktree_differs"]), ("EQUAL", "HEAD", []))
        rec = last_record(tmp / "ledger.jsonl")
        self.assertEqual(rec["conductor"]["commit"], clone_head(ROOT))
        self.assertEqual(rec["threads"]["OMP_NUM_THREADS"], task["env"]["OMP_NUM_THREADS"])
        self.assertEqual(sorted(rec["threads"]), ["MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS", "OMP_NUM_THREADS",
                                                  "OPENBLAS_NUM_THREADS", "RAYON_NUM_THREADS"])
        self.assertEqual(rec["references"]["validation/E2.json"], head_blob_sha(CLONE_SKQD, "validation/E2.json"))
        self.assertEqual(load(os.path.join(out["run_dir"], "validation", "E2.json"))["status"], "PASS")


if __name__ == "__main__":
    unittest.main()
