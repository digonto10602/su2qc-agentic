#!/usr/bin/env python3
"""Status line for this project: shows usage limits and records them for the usage guard.

Claude Code runs this script whenever the status line refreshes and passes session data as
JSON on standard input. We keep only the rate-limit part (five-hour and seven-day windows)
in runs/usage/usage.json (inside the project, gitignored) so that the PreToolUse hook
`usage_guard.py` can tell when to checkpoint. The raw payload's top-level keys are recorded
too (names only), to verify the format of this Claude Code version.
Standard library only; never fails loudly (a broken status line must not disturb the session).
"""
import json
import os
import sys
import time

PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(PROJECT, "runs", "usage", "usage.json")


def pct(window):
    if not isinstance(window, dict):
        return None
    for k in ("used_percentage", "utilization", "used_percent"):
        v = window.get(k)
        if isinstance(v, (int, float)):
            return float(v)
    return None


def main():
    data = json.loads(sys.stdin.read() or "{}")
    rl = data.get("rate_limits") or {}
    rec = {
        "written_at": time.time(),
        "five_hour_pct": pct(rl.get("five_hour")),
        "seven_day_pct": pct(rl.get("seven_day")),
        "five_hour_resets_at": (rl.get("five_hour") or {}).get("resets_at"),
        "seven_day_resets_at": (rl.get("seven_day") or {}).get("resets_at"),
        "rate_limits_raw": rl,
        "payload_keys": sorted(data.keys()),
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    tmp = OUT + ".tmp"
    with open(tmp, "w") as f:
        json.dump(rec, f, indent=1)
    os.replace(tmp, OUT)

    def show(name, p):
        return f"{name} {p:.0f}%" if p is not None else f"{name} ?"
    model = (data.get("model") or {}).get("display_name", "")
    print(f"su2qc-agentic | {model} | {show('5h', rec['five_hour_pct'])} | {show('7d', rec['seven_day_pct'])}")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # status line must never break the session
        print(f"su2qc-agentic | statusline error: {type(e).__name__}")
