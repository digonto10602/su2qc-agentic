"""Unit tests of engine/guards.py (step 1.6): protected paths, locked thresholds, paid and long tasks.

Beyond the acceptance tests: path-text traps, lock-file defects, approval matching on kind/subject/digest, and
odd cost statements.  Throw-away keys live in the test's temporary folder.
"""
import json
import os
import subprocess
import unittest
from pathlib import Path

from _util import tmpdir
from engine import guards as G
from engine import registry
from engine.limits import TEST_CPU_SECONDS


def keygen(directory, name):
    key = directory / name
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "unit", "-f", str(key)], check=True,
                   capture_output=True, stdin=subprocess.DEVNULL, timeout=30)
    return key


def sign(key, path):
    subprocess.run(["ssh-keygen", "-Y", "sign", "-f", str(key), "-n", "su2qc-agentic", str(path)], check=True,
                   capture_output=True, stdin=subprocess.DEVNULL, timeout=30)


class Project(unittest.TestCase):
    def setUp(self):
        base = tmpdir(self)
        self.root = base / "proj"
        for sub in ("runs", "owner/approvals", "registry", "work", "tests/acceptance"):
            (self.root / sub).mkdir(parents=True)
        self.base = base
        self.owner = keygen(base, "owner")
        self.other = keygen(base, "other")
        kind, blob = Path(str(self.owner) + ".pub").read_text().split()[:2]
        self.signers = str(self.root / "owner" / "allowed_signers")
        Path(self.signers).write_text(f"owner {kind} {blob}\n")
        self.approvals = str(self.root / "owner" / "approvals")

    def approve(self, kind, subject, sha, key=None, name=None):
        p = os.path.join(self.approvals, name or f"{kind}-{len(os.listdir(self.approvals))}.json")
        with open(p, "w") as fh:
            json.dump({"kind": kind, "subject": subject, "sha256": sha, "note": "unit", "date": "2026-12-10"}, fh)
        sign(key or self.owner, p)
        return p


class TestCheckWrite(Project):
    def refused(self, path):
        with self.assertRaises(G.ProtectedPathError, msg=str(path)):
            G.check_write(path, str(self.root))

    def test_prefix_without_separator_is_not_protected(self):
        for rel in ("tests/acceptance-extra/x.py", "owner2/x", "ledger-copy/x", "configs/x", ".gitignore",
                    "prompts/000-kickoff.md.bak", "prompts/001-plan.md", "work/su2qc-skqd2/x", "work/replay/x"):
            G.check_write(rel, str(self.root))

    def test_normalisation_and_odd_text(self):
        self.refused("runs/../owner/allowed_signers")
        self.refused(str(self.root) + "//owner///approvals/./a.json")
        self.refused("./tests/../tests/acceptance/m1/t.py")
        for bad in ("", "   ", "runs/\0x"):
            self.refused(bad)
        self.refused(None)
        self.refused(str(self.root))                         # the project folder itself
        self.refused("owner")                                # a protected folder itself
        G.check_write(self.root / "runs" / "x.json", str(self.root))   # PathLike

    def test_symlinks(self):
        os.symlink(str(self.root / "owner"), str(self.root / "runs" / "o"))
        self.refused("runs/o/allowed_signers")
        os.symlink("o", str(self.root / "runs" / "o2"))      # a link to a link
        self.refused("runs/o2/x")
        os.symlink("loop", str(self.root / "runs" / "loop"))                             # self-loop: no exception
        G.check_write("runs/loop/x", str(self.root))      # stays inside the project; the OS itself refuses the write
        os.symlink(str(self.root / "runs"), str(self.root / "runs" / "back"))            # harmless link inside
        G.check_write("runs/back/x.json", str(self.root))
        # a dangling link pointing outside, as a write target itself
        os.symlink(str(self.base / "new-outside-file"), str(self.root / "runs" / "dangling"))
        self.refused("runs/dangling")

    def test_project_root_given_as_link_or_relative(self):
        link = self.base / "proj-link"
        os.symlink(str(self.root), str(link))
        G.check_write(str(link / "runs" / "x"), str(self.root))
        G.check_write(str(self.root / "runs" / "x"), str(link))
        with self.assertRaises(G.ProtectedPathError):
            G.check_write(str(link / "owner" / "x"), str(self.root))

    def test_all_protected_entries(self):
        for rel in G.PROTECTED:
            self.refused(rel)
            self.refused(rel + "/deeper/file")

    def test_changeset_names_first_offender(self):
        with self.assertRaises(G.ProtectedPathError) as ctx:
            G.check_changeset(["runs/a", "ledger/l.jsonl", "owner/z"], str(self.root))
        self.assertIn("ledger/l.jsonl", str(ctx.exception))
        self.assertNotIn("owner/z", str(ctx.exception))
        G.check_changeset([], str(self.root))


class TestThresholds(Project):
    def setUp(self):
        super().setUp()
        self.f = self.root / "registry" / "t.json"
        self.f.write_text('{"tol": 1e-9}')
        self.lock = self.root / "owner" / "thresholds.lock.json"
        self.write_lock(G.thresholds_manifest(["registry/t.json"], str(self.root)))

    def write_lock(self, files):
        self.lock.write_text(json.dumps({"files": files}))

    def check(self):
        G.check_thresholds(str(self.lock), str(self.root), self.approvals, self.signers)

    def digest(self):
        return G.thresholds_manifest(["registry/t.json"], str(self.root))["registry/t.json"]

    def test_manifest_forms_and_errors(self):
        m = G.thresholds_manifest(["./registry/../registry/t.json"], str(self.root))
        self.assertEqual(list(m), ["registry/t.json"])
        self.assertEqual(G.thresholds_manifest([str(self.f)], str(self.root)), m)
        self.assertEqual(G.thresholds_manifest([], str(self.root)), {})
        for bad in ("registry/missing.json", "registry", "../outside.json", "/etc/hosts"):
            with self.assertRaises(G.ThresholdChangeError, msg=bad):
                G.thresholds_manifest([bad], str(self.root))

    def test_lock_file_defects_are_refused(self):
        for text in ("", "not json", "[]", "{}", '{"files": []}', '{"files": {"registry/t.json": 5}}'):
            self.lock.write_text(text)
            with self.assertRaises(G.ThresholdChangeError, msg=text):
                self.check()
        self.lock.unlink()
        with self.assertRaises(G.ThresholdChangeError):
            self.check()

    def test_lock_entries_must_stay_inside_and_normalised(self):
        for rel in ("../x.json", "/etc/hosts", "registry/../registry/t.json"):
            self.write_lock({rel: self.digest()})
            with self.assertRaises(G.ThresholdChangeError, msg=rel):
                self.check()

    def test_empty_lock_passes_and_directory_counts_as_gone(self):
        self.write_lock({})
        self.check()
        self.write_lock({"registry": "0" * 64})
        with self.assertRaises(G.ThresholdChangeError):
            self.check()

    def test_approval_must_match_kind_subject_digest_and_signer(self):
        self.f.write_text('{"tol": 1e-6}')
        new = self.digest()
        self.approve("threshold-change", "registry/t.json", "0" * 64)
        self.approve("long-run", "registry/t.json", new)
        self.approve("threshold-change", "./registry/t.json", new)
        self.approve("threshold-change", "registry/t.json", new, key=self.other)
        self.approve("threshold-change", "registry/t.json", new.upper())
        with self.assertRaises(G.ThresholdChangeError):
            self.check()
        self.approve("threshold-change", "registry/t.json", new)
        self.check()

    def test_unreadable_approvals_are_ignored(self):
        self.f.write_text('{"tol": 1}')
        Path(self.approvals, "junk.json").write_text("not json")
        Path(self.approvals, "list.json").write_text("[1, 2]")
        os.mkdir(os.path.join(self.approvals, "dir.json"))
        with self.assertRaises(G.ThresholdChangeError):
            self.check()
        os.rmdir(os.path.join(self.approvals, "dir.json"))
        with self.assertRaises(G.ThresholdChangeError) as ctx:
            G.check_thresholds(str(self.lock), str(self.root), str(self.root / "no-such-dir"), self.signers)
        self.assertIn("registry/t.json", str(ctx.exception))


class TestTasks(Project):
    def task(self, **cost):
        c = {"kind": "none", "cpu_seconds": 30, "mem_bytes": 1 << 30, "cores": 1}
        c.update(cost)
        return {"name": "demo", "stage": 1, "repo": "r", "command": ["{python}", "x.py"], "environment": "e",
                "inputs": ["x.py"], "outputs": [], "seeds": [], "cost": c, "check": {"type": "verifier"}}

    def check(self, task):
        G.check_task(task, self.approvals, self.signers)

    def test_boundary_is_the_limit_itself(self):
        self.check(self.task(cpu_seconds=TEST_CPU_SECONDS))
        with self.assertRaises(G.LongRunError):
            self.check(self.task(cpu_seconds=TEST_CPU_SECONDS + 0.001))

    def test_unusable_cost_statements_are_refused(self):
        for cost in (None, [], "none", {}, {"cpu_seconds": 3}, {"kind": None, "cpu_seconds": 3},
                     {"kind": "none"}, {"kind": "none", "cpu_seconds": "3"}, {"kind": "none", "cpu_seconds": 0},
                     {"kind": "none", "cpu_seconds": -5}, {"kind": "none", "cpu_seconds": float("nan")},
                     {"kind": "none", "cpu_seconds": float("inf")}, {"kind": "none", "cpu_seconds": True}):
            t = self.task()
            t["cost"] = cost
            with self.assertRaises(G.GuardError, msg=repr(cost)):
                self.check(t)
        for bad in (None, [], {}, {"cost": {"kind": "none", "cpu_seconds": 3}}):
            with self.assertRaises(G.GuardError, msg=repr(bad)):
                self.check(bad)

    def test_only_exact_none_is_free(self):
        for kind in ("None", "NONE", " none", "none ", "free", "0", "gpu-hours"):
            with self.assertRaises(G.PaidTaskError, msg=kind):
                self.check(self.task(kind=kind))
        with self.assertRaises(G.GuardError):
            self.check(self.task(kind=5))

    def test_spend_cap_on_a_free_task_needs_approval(self):
        self.check(self.task(max_spend=0))
        with self.assertRaises(G.PaidTaskError):
            self.check(self.task(max_spend=5))

    def test_approval_binds_to_the_whole_task(self):
        t = self.task(kind="usd", max_spend=10)
        h = registry.task_sha256(t)
        self.approve("paid-task", "other-name", h)
        self.approve("paid-task", "demo", "1" * 64)
        self.approve("long-run", "demo", h)
        with self.assertRaises(G.PaidTaskError):
            self.check(t)
        self.approve("paid-task", "demo", h)
        self.check(t)
        t["command"] = ["{python}", "y.py"]                 # any change voids it
        with self.assertRaises(G.PaidTaskError):
            self.check(t)

    def test_paid_and_long_needs_both(self):
        t = self.task(kind="usd", max_spend=10, cpu_seconds=500)
        h = registry.task_sha256(t)
        self.approve("paid-task", "demo", h)
        with self.assertRaises(G.LongRunError):
            self.check(t)
        self.approve("long-run", "demo", h)
        self.check(t)

    def test_missing_approvals_folder_means_not_approved(self):
        with self.assertRaises(G.PaidTaskError):
            G.check_task(self.task(kind="usd"), str(self.root / "nowhere"), self.signers)


if __name__ == "__main__":
    unittest.main()
