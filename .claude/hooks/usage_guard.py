#!/usr/bin/env python3
"""PreToolUse hook: save work before the Claude usage limits run out (owner instruction 2026-12-10).

Reads runs/usage/usage.json, written by statusline.py from the rate-limit data Claude Code
gives the status line (five-hour window and seven-day window, percent used).

  level >= CHECKPOINT_PCT (90):  once per window and band, snapshot the whole working tree
      (tracked + untracked, .gitignore respected) as a commit under refs/checkpoints/<stamp>,
      WITHOUT touching the working tree, the index or the branch; then tell the session
      (and any agent) to write resume notes in notes/STATUS.md, commit, and wrap up.
  level >= STOP_NEW_PCT (95):    additionally refuse to start new agents or workflows, so no
      work is left half-done when the limit hits; saving and committing stay allowed.

Stale data (older than STALE_S) is ignored. Never blocks anything on its own error.
"""
import json
import os
import subprocess
import sys
import tempfile
import time

CHECKPOINT_PCT = 90.0
STOP_NEW_PCT = 95.0
STALE_S = 30 * 60
RESNAPSHOT_S = 15 * 60          # at >= 95 %, snapshot again at most this often

PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
USAGE_DIR = os.environ.get("SU2QC_USAGE_DIR") or os.path.join(PROJECT, "runs", "usage")
REF_PREFIX = os.environ.get("SU2QC_CHECKPOINT_REF_PREFIX", "refs/checkpoints/")
USAGE = os.path.join(USAGE_DIR, "usage.json")
STATE = os.path.join(USAGE_DIR, "checkpoint-state.json")
NEW_WORK_TOOLS = {"Agent", "Task", "Workflow"}


def git(*args, env=None):
    return subprocess.run(["git", "-C", PROJECT, *args], capture_output=True, text=True,
                          env=env, timeout=60, check=True).stdout.strip()


def snapshot(reason):
    """Commit the whole working tree to refs/checkpoints/<UTC stamp> via a temporary index."""
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    os.makedirs(USAGE_DIR, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=USAGE_DIR) as td:
        env = dict(os.environ, GIT_INDEX_FILE=os.path.join(td, "index"))
        head = git("rev-parse", "--verify", "-q", "HEAD")
        git("read-tree", head, env=env)
        git("add", "-A", env=env)
        tree = git("write-tree", env=env)
        commit = git("commit-tree", tree, "-p", head, "-m",
                     f"checkpoint {stamp}: {reason} (automatic, usage guard; working tree untouched)", env=env)
    ref = f"{REF_PREFIX}{stamp}"
    git("update-ref", ref, commit)
    return ref, commit[:8]


def load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def emit(context=None, deny_reason=None):
    out = {"hookSpecificOutput": {"hookEventName": "PreToolUse"}}
    if deny_reason:
        out["hookSpecificOutput"]["permissionDecision"] = "deny"
        out["hookSpecificOutput"]["permissionDecisionReason"] = deny_reason
    if context:
        out["hookSpecificOutput"]["additionalContext"] = context
        out["systemMessage"] = context
    print(json.dumps(out))


def main():
    data = json.loads(sys.stdin.read() or "{}")
    tool = data.get("tool_name", "")
    u = load(USAGE, None)
    if not u or time.time() - float(u.get("written_at", 0)) > STALE_S:
        return
    levels = {k: u.get(k) for k in ("five_hour_pct", "seven_day_pct")}
    levels = {k: float(v) for k, v in levels.items() if isinstance(v, (int, float))}
    if not levels:
        return
    which, level = max(levels.items(), key=lambda kv: kv[1])
    if level < CHECKPOINT_PCT:
        return
    window = "five-hour" if which == "five_hour_pct" else "seven-day"
    resets = u.get("five_hour_resets_at" if which == "five_hour_pct" else "seven_day_resets_at")
    band = "stop" if level >= STOP_NEW_PCT else "checkpoint"
    key = f"{window}|{resets}|{band}"

    state = load(STATE, {})
    note = ""
    due = key not in state or (band == "stop" and time.time() - state[key].get("t", 0) > RESNAPSHOT_S)
    if due:
        ref, sha = snapshot(f"{window} usage {level:.0f}%")
        state[key] = {"t": time.time(), "ref": ref, "sha": sha}
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        with open(STATE, "w") as f:
            json.dump(state, f, indent=1)
        note = f" Snapshot saved: {ref} ({sha})."
    resume = (f"USAGE GUARD: {window} usage limit at {level:.0f}%.{note} "
              "Coordinator: now write resume notes in notes/STATUS.md (current step, what each running agent "
              "is doing, exact next action, files mid-edit), commit, and report to the owner. "
              "Agents: finish the smallest safe unit, write your report, and stop.")
    if band == "stop" and tool in NEW_WORK_TOOLS:
        emit(resume, deny_reason=f"Usage at {level:.0f}% of the {window} limit (>= {STOP_NEW_PCT:.0f}%): "
                                 "no new agents or workflows; save and checkpoint instead. "
                                 "Resume after the limit resets.")
    elif due or band == "stop":
        emit(resume)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # never block work because the guard itself failed
        print(json.dumps({"systemMessage": f"usage guard error: {type(e).__name__}: {e}"}))
    sys.exit(0)
