"""Owner signatures checked with OpenSSH file signatures (docs/METHODS.md section 6).

STUB (step 1.0): verify raises NotImplementedError until step 1.6.
"""


def verify(file_path, sig_path, allowed_signers_path, *, identity="owner", namespace="su2qc-agentic",
           ssh_keygen="ssh-keygen"):
    """True only for a valid signature; False on every failure, never an exception."""
    raise NotImplementedError("engine.signing.verify: step 1.6")
