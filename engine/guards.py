"""Guards: protected paths, thresholds, paid and long tasks (docs/METHODS.md section 6).

STUB (step 1.0): the checks raise NotImplementedError until step 1.6.
"""


class GuardError(Exception):
    """A guard refused the action."""


class ProtectedPathError(GuardError):
    """A write outside the project or into a protected place."""


class ThresholdChangeError(GuardError):
    """A locked threshold file changed without a signed approval."""


class PaidTaskError(GuardError):
    """A task that costs money without a signed approval."""


class LongRunError(GuardError):
    """A task over the CPU-time limit without a signed approval."""


def check_write(path, project_root):
    raise NotImplementedError("engine.guards.check_write: step 1.6")


def check_changeset(paths, project_root):
    raise NotImplementedError("engine.guards.check_changeset: step 1.6")


def thresholds_manifest(paths, project_root):
    raise NotImplementedError("engine.guards.thresholds_manifest: step 1.6")


def check_thresholds(lock_file, project_root, approvals_dir, allowed_signers):
    raise NotImplementedError("engine.guards.check_thresholds: step 1.6")


def check_task(task, approvals_dir, allowed_signers):
    raise NotImplementedError("engine.guards.check_task: step 1.6")
