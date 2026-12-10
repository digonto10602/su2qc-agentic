"""The 2-minute test wrapper (kickoff rule 4; docs/METHODS.md section 3).

STUB (step 1.0): run_tests raises NotImplementedError until step 1.2.
"""
from .limits import TEST_CPU_SECONDS


def run_tests(test_ids, *, start_dir, cpu_seconds=TEST_CPU_SECONDS, mem_bytes=2 ** 30, cores=None, resources=None):
    """Run each test id (module.Class.method) in its own limited process; see plan section 4."""
    raise NotImplementedError("engine.testwrap.run_tests: step 1.2")
