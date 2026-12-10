"""Tests for .claude/hooks/usage_guard.py (owner instruction: save work before usage limits hit 95 %).

Run: nice -n 10 taskset -c 7-9 /usr/bin/python3 -I -B tests/guard/test_usage_guard.py
Uses its own usage folder (scratch/usage-guard-test/) and its own ref prefix
(refs/checkpoints-test/), both removed afterwards; real checkpoints are not touched.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HOOK = os.path.join(ROOT, ".claude", "hooks", "usage_guard.py")
UDIR = os.path.join(ROOT, "scratch", "usage-guard-test")
PREFIX = "refs/checkpoints-test/"
MARK = os.path.join(ROOT, "tests", "guard", "_usage_guard_untracked_marker.txt")


def git(*a):
    return subprocess.run(["git", "-C", ROOT, *a], capture_output=True, text=True, check=True).stdout.strip()


def test_refs():
    out = git("for-each-ref", "--format=%(refname)", PREFIX)
    return [r for r in out.splitlines() if r]


def index_hash():
    with open(os.path.join(ROOT, ".git", "index"), "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def run(tool, five=None, seven=None, age_s=0, write=True):
    if write:
        os.makedirs(UDIR, exist_ok=True)
        with open(os.path.join(UDIR, "usage.json"), "w") as f:
            json.dump({"written_at": time.time() - age_s, "five_hour_pct": five, "seven_day_pct": seven,
                       "five_hour_resets_at": 111, "seven_day_resets_at": 222}, f)
    env = dict(os.environ, SU2QC_USAGE_DIR=UDIR, SU2QC_CHECKPOINT_REF_PREFIX=PREFIX)
    p = subprocess.run([sys.executable, "-I", "-B", HOOK], input=json.dumps({"tool_name": tool}),
                       capture_output=True, text=True, env=env, timeout=60)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout) if p.stdout.strip() else None


class UsageGuard(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(UDIR, ignore_errors=True)
        for r in test_refs():
            git("update-ref", "-d", r)

    def tearDown(self):
        shutil.rmtree(UDIR, ignore_errors=True)
        for r in test_refs():
            git("update-ref", "-d", r)
        if os.path.exists(MARK):
            os.unlink(MARK)

    def test_quiet_below_threshold_missing_or_stale(self):
        self.assertIsNone(run("Bash", write=False))                   # no usage file at all
        self.assertIsNone(run("Agent", five=50, seven=89.9))
        self.assertIsNone(run("Agent", five=99, seven=99, age_s=3600))  # stale data ignored
        self.assertIsNone(run("Agent", five=None, seven=None))
        self.assertEqual(test_refs(), [])

    def test_checkpoint_at_90_once_and_tree_untouched(self):
        with open(MARK, "w") as f:
            f.write("untracked work in progress\n")
        head, idx = git("rev-parse", "HEAD"), index_hash()
        out = run("Bash", five=91, seven=10)
        self.assertIn("USAGE GUARD", out["hookSpecificOutput"]["additionalContext"])
        self.assertNotIn("permissionDecision", out["hookSpecificOutput"])
        refs = test_refs()
        self.assertEqual(len(refs), 1)
        # snapshot contains the untracked file; branch and real index unchanged
        files = git("ls-tree", "-r", "--name-only", refs[0]).splitlines()
        self.assertIn("tests/guard/_usage_guard_untracked_marker.txt", files)
        self.assertEqual(git("rev-parse", refs[0] + "^"), head)
        self.assertEqual(git("rev-parse", "HEAD"), head)
        self.assertEqual(index_hash(), idx)
        self.assertTrue(os.path.exists(MARK))
        # same window and band: no second snapshot, no repeated message
        self.assertIsNone(run("Agent", five=92, seven=10))
        self.assertEqual(len(test_refs()), 1)

    def test_stop_new_agents_at_95(self):
        out = run("Agent", five=20, seven=96)
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("seven-day", out["hookSpecificOutput"]["permissionDecisionReason"])
        self.assertEqual(len(test_refs()), 1)
        self.assertEqual(run("Workflow", seven=97)["hookSpecificOutput"]["permissionDecision"], "deny")
        # saving stays allowed: Bash/Edit get the reminder but are not denied
        for tool in ("Bash", "Edit", "Write"):
            o = run(tool, seven=97)
            self.assertNotIn("permissionDecision", o["hookSpecificOutput"], tool)
            self.assertIn("USAGE GUARD", o["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(len(test_refs()), 1)                          # re-snapshot only after 15 min


if __name__ == "__main__":
    unittest.main()
