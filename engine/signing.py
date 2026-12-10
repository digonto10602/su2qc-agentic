"""Owner signatures checked with OpenSSH file signatures (docs/METHODS.md section 6).

The owner signs a small approval file with

    ssh-keygen -Y sign -f <private key> -n su2qc-agentic <approval.json>        (writes <approval.json>.sig)

and :func:`verify` runs the matching check

    ssh-keygen -Y verify -f <allowed_signers> -I owner -n su2qc-agentic -s <approval.json>.sig  < <approval.json>

The namespace ``su2qc-agentic`` keeps a signature made for another purpose (``git``, ``file``) from being
accepted here.  ``allowed_signers`` lists the public key of the owner under the name ``owner``; the private key
never enters the project.

Everything fails closed: *anything* other than a clean "good signature" answer of the tool counts as "not
signed".  That includes a missing signature, a stranger's key, the wrong namespace, a changed file, a missing or
empty allowed-signers file, a missing or broken ``ssh-keygen`` and a time-out.

``ssh-keygen`` is always called with ``-f <allowed_signers file>``: the tool is never started without a file
argument, so it cannot act on the key folder of the user running it.  Standard library only.
"""
import os
import subprocess

VERIFY_TIMEOUT_SECONDS = 30


def verify(file_path, sig_path, allowed_signers_path, *, identity="owner", namespace="su2qc-agentic",
           ssh_keygen="ssh-keygen"):
    """True only for a valid signature of ``file_path`` by a key that ``allowed_signers_path`` lists for
    ``identity`` in the given ``namespace``; False on every failure, never an exception."""
    try:
        file_path, sig_path, signers = os.fspath(file_path), os.fspath(sig_path), os.fspath(allowed_signers_path)
        ssh_keygen = os.fspath(ssh_keygen)
        if not (isinstance(identity, str) and identity and isinstance(namespace, str) and namespace):
            return False
        if not ssh_keygen or "\0" in (file_path + sig_path + signers + identity + namespace + ssh_keygen):
            return False
        if not (os.path.isfile(file_path) and os.path.isfile(sig_path)):
            return False
        # An empty or unreadable signer list means "nobody may sign": say so here instead of trusting the tool.
        if not os.path.isfile(signers) or os.path.getsize(signers) == 0:
            return False
        argv = [ssh_keygen, "-Y", "verify", "-f", signers, "-I", identity, "-n", namespace, "-s", sig_path]
        with open(file_path, "rb") as signed:
            done = subprocess.run(argv, stdin=signed, capture_output=True, timeout=VERIFY_TIMEOUT_SECONDS,
                                  env={**os.environ, "LC_ALL": "C"})
        return done.returncode == 0 and done.stdout.startswith(b"Good ")
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        return False
