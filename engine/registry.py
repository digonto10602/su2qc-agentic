"""Task registry: validation, hash, loading (plan section 4; docs/METHODS.md sections 1.2 and 2).

STUB (step 1.0): the functions raise NotImplementedError until step 1.5.
"""

REQUIRED_TASK_FIELDS = ("name", "stage", "repo", "command", "environment", "inputs", "outputs", "seeds", "cost",
                        "check")


class RegistryError(Exception):
    """A task or registry file is invalid."""


def validate_task(task, environments):
    raise NotImplementedError("engine.registry.validate_task: step 1.5")


def task_sha256(task):
    raise NotImplementedError("engine.registry.task_sha256: step 1.5")


def load_environments(path):
    raise NotImplementedError("engine.registry.load_environments: step 1.5")


def load_registry(directory, environments):
    raise NotImplementedError("engine.registry.load_registry: step 1.5")
