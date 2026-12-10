"""Append-only run ledger with a hash chain (docs/METHODS.md section 4).

STUB (step 1.0): the methods raise NotImplementedError until step 1.4.
"""

REQUIRED_FIELDS = ("task", "commit", "environment", "inputs", "outputs", "harness", "model")


class LedgerError(Exception):
    """The ledger file is damaged, or a record is refused."""


class Ledger:
    """One JSON line per run; entry {seq, prev, hash, record}."""

    def __init__(self, path):
        self.path = path

    def append(self, record):
        raise NotImplementedError("engine.ledger.Ledger.append: step 1.4")

    def entries(self):
        raise NotImplementedError("engine.ledger.Ledger.entries: step 1.4")

    def verify(self, anchor=None):
        raise NotImplementedError("engine.ledger.Ledger.verify: step 1.4")

    def head(self):
        raise NotImplementedError("engine.ledger.Ledger.head: step 1.4")
