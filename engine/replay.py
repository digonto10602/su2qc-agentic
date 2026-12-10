"""Replay of a registered gate in a scratch copy, compared with the stored result (docs/METHODS.md section 5).

STUB (step 1.0): replay raises NotImplementedError until step 1.8.
"""


def replay(task, *, project_root, environments, runs_dir, ledger_path, harness="none", model="none",
           approvals_dir=None, allowed_signers=None, references_dir=None, cores=None, resources=None,
           wait_seconds=0):
    """Replay one task; returns the dict described in plan section 4."""
    raise NotImplementedError("engine.replay.replay: step 1.8")
