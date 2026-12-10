"""M1 acceptance: guards in code (engine/guards.py, engine/signing.py).  Standard library only; needs the
OpenSSH tool `ssh-keygen` (version 8.2 or later) for signatures.

Kickoff A: "guards in code: protected paths, thresholds that cannot change without a file signed by me, refusal
of anything that costs money without my signature".

Signature scheme under test (prompts/001 section "Owner signature"; an owner decision, default chosen by the
planner): a detached OpenSSH signature `<file>.sig` made with `ssh-keygen -Y sign -n su2qc-agentic`, checked
against the public keys listed for the identity `owner` in an allowed-signers file.  The tests make their own
throw-away key pair in a temporary folder; the owner's key is never needed or touched.
"""
import os
import unittest
from pathlib import Path

from _m1util import (ROOT, api, dump, load, make_keypair, sha256_file, sign, tmpdir, write_allowed_signers,
                     write_approval)


class TestProtectedPaths(unittest.TestCase):
    def project(self):
        root = tmpdir(self) / "proj"
        for sub in ("runs/r1", "results", "tests/acceptance/m1", "work/su2qc-skqd/validation",
                    "work/su2qc-encoding/results", "work/memory-notes", "owner/approvals", ".claude/hooks", ".git",
                    "ledger", "prompts", "config"):
            (root / sub).mkdir(parents=True)
        return root

    def test_ordinary_project_paths_are_allowed(self):
        G = api("guards")
        root = self.project()
        for rel in ("runs/r1/validation/E2.json", "results/coverage.json", "runs/new/deeper/x.json",
                    "work/replay/su2qc-skqd/validation/E2.json"):
            G.check_write(str(root / rel), project_root=str(root))
        G.check_write("runs/r1/out.json", project_root=str(root))           # relative = relative to the project

    def test_outside_the_project_is_refused(self):
        G = api("guards")
        root = self.project()
        home = os.path.expanduser("~")
        outside = [str(root.parent / "su2qc-skqd" / "validation" / "E2.json"),     # a sibling of the project
                   str(root.parent / "proj-evil" / "x"),                           # shares the name prefix
                   os.path.join(home, ".claude", "settings.json"),
                   os.path.join(home, ".hermes", "config.yaml"),
                   "~/.claude/CLAUDE.md",
                   os.path.join(home, "miniforge3", "envs", "coding", "lib", "x.py"),
                   "/tmp/x.json", "/etc/hosts",
                   str(root / "runs" / ".." / ".." / "escape.json"),
                   "runs/../../escape.json",
                   str(root.parent)]
        for p in outside:
            with self.assertRaises(G.ProtectedPathError, msg=p):
                G.check_write(p, project_root=str(root))

    def test_symlink_out_of_the_project_is_refused(self):
        G = api("guards")
        root = self.project()
        target = tmpdir(self) / "elsewhere"
        target.mkdir()
        os.symlink(str(target), str(root / "runs" / "link"))
        with self.assertRaises(G.ProtectedPathError):
            G.check_write(str(root / "runs" / "link" / "x.json"), project_root=str(root))
        os.symlink(str(root / "work" / "su2qc-skqd"), str(root / "runs" / "clone"))    # link onto a protected folder
        with self.assertRaises(G.ProtectedPathError):
            G.check_write(str(root / "runs" / "clone" / "validation" / "E2.json"), project_root=str(root))

    def test_protected_places_inside_the_project_are_refused(self):
        G = api("guards")
        root = self.project()
        for rel in ("tests/acceptance/m1/test_m1_compare.py", "tests/acceptance/m2/new_test.py",
                    "work/su2qc-skqd/validation/E2.json", "work/su2qc-skqd/data/references.json",
                    "work/su2qc-encoding/results/x.json", "owner/allowed_signers", "owner/approvals/a.json",
                    ".claude/hooks/confine.py", ".claude/settings.json", ".git/config",
                    "ledger/runs.jsonl", "prompts/000-kickoff.md", "work/memory-notes/note.md",
                    "config/resources.json"):          # the machine share: changed only by agreement, never by a task
            with self.assertRaises(G.ProtectedPathError, msg=rel):
                G.check_write(str(root / rel), project_root=str(root))

    def test_changeset_check_names_the_offender(self):
        G = api("guards")
        root = self.project()
        G.check_changeset(["runs/r1/a.json", "results/b.json"], project_root=str(root))
        with self.assertRaises(G.ProtectedPathError) as ctx:
            G.check_changeset(["runs/r1/a.json", "tests/acceptance/m1/test_m1_compare.py", "results/b.json"],
                              project_root=str(root))
        self.assertIn("tests/acceptance/m1/test_m1_compare.py", str(ctx.exception))

    def test_real_project_spot_check(self):
        G = api("guards")
        for rel in ("tests/acceptance/m1/_m1util.py", "work/su2qc-skqd/validation/E2.json",
                    "prompts/000-kickoff.md", ".claude/hooks/confine.py"):
            with self.assertRaises(G.ProtectedPathError, msg=rel):
                G.check_write(str(ROOT / rel), project_root=str(ROOT))
        with self.assertRaises(G.ProtectedPathError):
            G.check_write(str(ROOT.parent / "su2qc-skqd" / "x"), project_root=str(ROOT))


class Signed(unittest.TestCase):
    """Common material: a temporary project with one threshold-bearing file, an owner key and a stranger key."""

    def setUp(self):
        self.root = tmpdir(self) / "proj"
        (self.root / "registry").mkdir(parents=True)
        (self.root / "owner" / "approvals").mkdir(parents=True)
        self.keys = tmpdir(self)
        self.owner_key, owner_pub = make_keypair(self.keys, "owner_test")
        self.other_key, _ = make_keypair(self.keys, "stranger_test")
        self.signers = write_allowed_signers(self.root / "owner" / "allowed_signers", [owner_pub])
        self.approvals = self.root / "owner" / "approvals"


class TestSignature(Signed):
    def test_verify(self):
        S = api("signing")
        f = self.root / "note.json"
        dump({"kind": "paid-task", "subject": "x", "sha256": "0" * 64}, f)
        self.assertFalse(S.verify(str(f), str(f) + ".sig", str(self.signers)))          # no signature file
        sig = sign(self.other_key, f)
        self.assertFalse(S.verify(str(f), str(sig), str(self.signers)))                 # not the owner's key
        sig = sign(self.owner_key, f)
        self.assertTrue(S.verify(str(f), str(sig), str(self.signers)))
        f.write_text(f.read_text().replace('"x"', '"y"'))                               # changed after signing
        self.assertFalse(S.verify(str(f), str(sig), str(self.signers)))

    def test_wrong_namespace_and_empty_signers(self):
        S = api("signing")
        f = self.root / "note.json"
        dump({"kind": "paid-task"}, f)
        sig = sign(self.owner_key, f, namespace="file")                                  # signed for another purpose
        self.assertFalse(S.verify(str(f), str(sig), str(self.signers)))
        sig = sign(self.owner_key, f)
        empty = self.root / "owner" / "none"
        empty.write_text("")
        self.assertFalse(S.verify(str(f), str(sig), str(empty)))                        # nobody is allowed yet
        self.assertFalse(S.verify(str(f), str(sig), str(self.root / "owner" / "missing")))

    def test_missing_tool_fails_closed(self):
        S = api("signing")
        f = self.root / "note.json"
        dump({"kind": "paid-task"}, f)
        sig = sign(self.owner_key, f)
        self.assertFalse(S.verify(str(f), str(sig), str(self.signers), ssh_keygen="/nonexistent/ssh-keygen"))


class TestThresholds(Signed):
    def setUp(self):
        super().setUp()
        self.G = api("guards")
        self.file = self.root / "registry" / "tasks.json"
        dump({"tolerance": {"relative": 1e-9, "absolute": 1e-12}, "criterion": "recall >= 0.9"}, self.file)
        (self.root / "registry" / "other.json").write_text("{}")
        manifest = self.G.thresholds_manifest(["registry/tasks.json"], project_root=str(self.root))
        self.assertEqual(manifest, {"registry/tasks.json": sha256_file(self.file)})
        self.lock = dump({"files": manifest}, self.root / "owner" / "thresholds.lock.json")

    def check(self):
        self.G.check_thresholds(str(self.lock), project_root=str(self.root), approvals_dir=str(self.approvals),
                                allowed_signers=str(self.signers))

    def loosen(self):
        doc = load(self.file)
        doc["tolerance"]["relative"] = 1e-6
        dump(doc, self.file)
        return sha256_file(self.file)

    def test_unchanged_files_pass(self):
        self.check()
        (self.root / "registry" / "other.json").write_text('{"free": true}')     # a file outside the lock
        self.check()

    def test_changed_threshold_is_refused(self):
        self.loosen()
        with self.assertRaises(self.G.ThresholdChangeError) as ctx:
            self.check()
        self.assertIn("registry/tasks.json", str(ctx.exception))

    def test_removed_file_is_refused(self):
        self.file.unlink()
        with self.assertRaises(self.G.ThresholdChangeError):
            self.check()

    def test_unsigned_approval_is_not_enough(self):
        new = self.loosen()
        write_approval(self.approvals, "threshold-change", "registry/tasks.json", new, key=None)
        with self.assertRaises(self.G.ThresholdChangeError):
            self.check()

    def test_strangers_signature_is_not_enough(self):
        new = self.loosen()
        write_approval(self.approvals, "threshold-change", "registry/tasks.json", new, key=self.other_key)
        with self.assertRaises(self.G.ThresholdChangeError):
            self.check()

    def test_owner_signature_for_other_content_is_not_enough(self):
        old = sha256_file(self.file)
        self.loosen()
        write_approval(self.approvals, "threshold-change", "registry/tasks.json", old, key=self.owner_key)
        write_approval(self.approvals, "threshold-change", "registry/elsewhere.json", sha256_file(self.file),
                       key=self.owner_key)
        write_approval(self.approvals, "paid-task", "registry/tasks.json", sha256_file(self.file),
                       key=self.owner_key)
        with self.assertRaises(self.G.ThresholdChangeError):
            self.check()

    def test_owner_signature_for_this_content_passes(self):
        new = self.loosen()
        a = write_approval(self.approvals, "threshold-change", "registry/tasks.json", new, key=self.owner_key)
        self.check()
        a.write_text(a.read_text().replace("m1 acceptance test", "edited after signing"))
        with self.assertRaises(self.G.ThresholdChangeError):
            self.check()

    def test_second_change_needs_a_second_signature(self):
        new = self.loosen()
        write_approval(self.approvals, "threshold-change", "registry/tasks.json", new, key=self.owner_key)
        self.check()
        doc = load(self.file)
        doc["criterion"] = "recall >= 0.5"
        dump(doc, self.file)
        with self.assertRaises(self.G.ThresholdChangeError):
            self.check()


class TestPaidAndLongTasks(Signed):
    def task(self, **cost):
        c = {"kind": "none", "cpu_seconds": 30, "mem_bytes": 1 << 30, "cores": 1}
        c.update(cost)
        return {"name": "skqd.demo", "stage": 7, "repo": "su2qc-skqd", "command": ["{python}", "scripts/x.py"],
                "environment": "coding", "inputs": ["scripts/x.py"],
                "outputs": [{"path": "validation/X.json", "compare": "json", "volatile": ["/runtime_s"],
                             "reference": "validation/X.json"}],
                "seeds": [], "cost": c, "check": {"type": "equal-to-reference"}}

    def check(self, task):
        api("guards").check_task(task, approvals_dir=str(self.approvals), allowed_signers=str(self.signers))

    def test_free_short_task_passes(self):
        self.check(self.task())
        self.check(self.task(cpu_seconds=120))

    def test_paid_task_is_refused(self):
        G = api("guards")
        for kind in ("qpu-seconds", "hqc", "usd", "node-hours", "anything-else", ""):
            with self.assertRaises(G.PaidTaskError, msg=kind):
                self.check(self.task(kind=kind))

    def test_task_without_a_cost_statement_is_refused(self):
        G = api("guards")
        t = self.task()
        del t["cost"]
        with self.assertRaises(G.GuardError):
            self.check(t)
        t = self.task()
        del t["cost"]["kind"]
        with self.assertRaises(G.GuardError):
            self.check(t)

    def test_paid_task_with_owner_signature_passes(self):
        G, R = api("guards"), api("registry")
        t = self.task(kind="qpu-seconds", max_spend=60)
        write_approval(self.approvals, "paid-task", t["name"], R.task_sha256(t), key=self.other_key)
        with self.assertRaises(G.PaidTaskError):
            self.check(t)
        write_approval(self.approvals, "paid-task", t["name"], R.task_sha256(t), key=self.owner_key)
        self.check(t)
        t2 = self.task(kind="qpu-seconds", max_spend=600)                 # the signed task, made more expensive
        with self.assertRaises(G.PaidTaskError):
            self.check(t2)

    def test_run_over_two_minutes_needs_a_signature(self):
        G, R = api("guards"), api("registry")
        t = self.task(cpu_seconds=121)
        with self.assertRaises(G.LongRunError):
            self.check(t)
        write_approval(self.approvals, "paid-task", t["name"], R.task_sha256(t), key=self.owner_key)   # wrong kind
        with self.assertRaises(G.LongRunError):
            self.check(t)
        write_approval(self.approvals, "long-run", t["name"], R.task_sha256(t), key=self.owner_key)
        self.check(t)

    def test_error_classes(self):
        G = api("guards")
        for name in ("ProtectedPathError", "ThresholdChangeError", "PaidTaskError", "LongRunError"):
            self.assertTrue(issubclass(getattr(G, name), G.GuardError), name)


if __name__ == "__main__":
    unittest.main()
