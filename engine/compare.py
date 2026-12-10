"""Comparison of two results: Equal, Exact, byte-identical (docs/METHODS.md section 1).

STUB (step 1.0): the functions raise NotImplementedError until step 1.3.
"""

REL_TOL = 1e-9
ABS_TOL = 1e-12


def numbers_equal(a, b):
    """True when decimal numbers a, b agree to ABS_TOL or REL_TOL (METHODS 1.1)."""
    raise NotImplementedError("engine.compare.numbers_equal: step 1.3")


def compare_values(a, b, volatile=()):
    """Compare two parsed JSON values; dict with equal, exact, differences, volatile_removed, n_values."""
    raise NotImplementedError("engine.compare.compare_values: step 1.3")


def compare_files(path_a, path_b, volatile=(), kind="json"):
    """Compare two files of kind json, jsonl or bytes; adds byte_identical, sha256_a, sha256_b."""
    raise NotImplementedError("engine.compare.compare_files: step 1.3")
