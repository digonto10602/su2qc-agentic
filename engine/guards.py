"""Guards: protected paths, locked thresholds, paid and long tasks (docs/METHODS.md section 6).

Kickoff part A: "guards in code: protected paths, thresholds that cannot change without a file signed by me,
refusal of anything that costs money without my signature".

Every guard fails closed: a value that cannot be understood is refused, never waved through.

Approvals
---------
An approval is a JSON file ``{kind, subject, sha256, note, date}`` in ``owner/approvals/`` with a detached OpenSSH
signature ``<file>.sig`` (see ``engine/signing.py``).  It counts only if the signature is the owner's *and*
``kind``, ``subject`` and ``sha256`` equal what is being approved exactly.  The digest ties the approval to one
exact content (a file's SHA-256, or the SHA-256 of the canonical JSON of a task), so it cannot be reused after the
thing approved has changed.  The approval file is read once to find the candidates and the signature is then
checked on the file on disk; the approvals folder is itself a protected path, so nothing in the project writes
there between the two steps.

Standard library only.
"""
import hashlib
import json
import math
import os

from . import registry, signing
from .limits import TEST_CPU_SECONDS

# Places inside the project that no task or agent may write to, as paths relative to the project root.  A
# protected folder covers everything below it; the one protected file is the kickoff.  Comparison is by path
# components, so ``tests/acceptance-x`` or ``owner2`` are not covered by ``tests/acceptance`` or ``owner``.
PROTECTED = ("tests/acceptance", "work/su2qc-skqd", "work/su2qc-encoding", "work/memory-notes", "owner", "config",
             ".claude", ".git", "ledger", "prompts/000-kickoff.md")

FREE_COST_KIND = "none"                    # the only cost kind that needs no signature
KIND_THRESHOLD = "threshold-change"
KIND_PAID = "paid-task"
KIND_LONG = "long-run"
MAX_APPROVAL_BYTES = 1 << 20               # an approval is a few lines; anything bigger is not read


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


# ------------------------------------------------------------------------------------------ protected paths
def _resolve(path, root_real):
    """Absolute, fully resolved path (``~``, ``..`` and symbolic links followed; a relative path is relative to
    the project root).  Raises ProtectedPathError for text that is not a usable path."""
    try:
        text = os.fspath(path)
    except TypeError:
        raise ProtectedPathError(f"{path!r}: not a path") from None
    if isinstance(text, bytes):
        text = os.fsdecode(text)
    if not text.strip() or "\0" in text:
        raise ProtectedPathError(f"{text!r}: empty or invalid path")
    text = os.path.expanduser(text)
    if not os.path.isabs(text):
        text = os.path.join(root_real, text)
    try:
        return os.path.realpath(text)
    except (OSError, ValueError, RuntimeError) as err:
        raise ProtectedPathError(f"{path}: cannot be resolved ({err})") from None


def _inside(path, base):
    """True if ``path`` is ``base`` or below it (by components, not by text prefix)."""
    return path == base or path.startswith(base.rstrip(os.sep) + os.sep)


def _root_real(project_root):
    try:
        return os.path.realpath(os.path.expanduser(os.fspath(project_root)))
    except (TypeError, ValueError, OSError) as err:
        raise ProtectedPathError(f"project root {project_root!r} is unusable ({err})") from None


def check_write(path, project_root):
    """Raise ProtectedPathError unless a write to ``path`` is allowed: the resolved path must lie inside the
    project (and not be the project folder itself) and outside every entry of ``PROTECTED``."""
    root = _root_real(project_root)
    real = _resolve(path, root)
    if real == root or not _inside(real, root):
        raise ProtectedPathError(f"{path}: outside the project ({root}) or the project folder itself")
    for rel in PROTECTED:
        lexical = os.path.join(root, *rel.split("/"))
        # the protected place as written, and as it resolves (a protected folder may itself be a link)
        if _inside(real, lexical) or _inside(real, os.path.realpath(lexical)):
            raise ProtectedPathError(f"{path}: protected place ({rel})")


def check_changeset(paths, project_root):
    """check_write for every path; the message of the first refusal names the offending path."""
    for path in paths:
        check_write(path, project_root)


# ------------------------------------------------------------------------------------------ approvals
def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _is_approved(kind, subject, sha256, approvals_dir, allowed_signers):
    """True if ``approvals_dir`` holds a file ``*.json`` with exactly this kind, subject and digest whose
    detached signature ``<file>.sig`` the owner made."""
    try:
        names = sorted(n for n in os.listdir(os.fspath(approvals_dir)) if n.endswith(".json"))
    except (OSError, TypeError, ValueError):
        return False                                     # no approvals folder: nothing is approved
    for name in names:
        path = os.path.join(os.fspath(approvals_dir), name)
        try:
            if not os.path.isfile(path) or os.path.getsize(path) > MAX_APPROVAL_BYTES:
                continue
            with open(path, "rb") as fh:
                doc = json.loads(fh.read())
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        if doc.get("kind") != kind or doc.get("subject") != subject or doc.get("sha256") != sha256:
            continue
        if signing.verify(path, path + ".sig", allowed_signers):
            return True
    return False


# ------------------------------------------------------------------------------------------ thresholds
def _relative_key(path, root_real):
    """Key used in the manifest: the path relative to the project root, with ``/`` as separator."""
    real = _resolve(path, root_real)
    if real == root_real or not _inside(real, root_real):
        raise ThresholdChangeError(f"{path}: not a file inside the project")
    return os.path.relpath(real, root_real).replace(os.sep, "/")


def thresholds_manifest(paths, project_root):
    """``{relative path: sha256}`` of the given threshold-bearing files (paths relative to the project root, or
    absolute inside it).  This is what goes into ``owner/thresholds.lock.json`` as ``{"files": manifest}``."""
    root = _root_real(project_root)
    manifest = {}
    for path in paths:
        try:
            key = _relative_key(path, root)
        except ProtectedPathError as err:
            raise ThresholdChangeError(str(err)) from None
        full = os.path.join(root, *key.split("/"))
        if not os.path.isfile(full):
            raise ThresholdChangeError(f"{key}: not a file, cannot lock it")
        manifest[key] = _sha256_file(full)
    return dict(sorted(manifest.items()))


def check_thresholds(lock_file, project_root, approvals_dir, allowed_signers):
    """Raise ThresholdChangeError (naming the file) if a locked file is gone or differs from its locked digest
    and no owner-signed ``threshold-change`` approval names that file and its present digest.  An unreadable or
    malformed lock file is refused too."""
    try:
        with open(os.fspath(lock_file), "rb") as fh:
            files = json.loads(fh.read())["files"]
        if not isinstance(files, dict) or not all(isinstance(k, str) and isinstance(v, str)
                                                  for k, v in files.items()):
            raise ValueError('"files" must map paths to digests')
    except (OSError, ValueError, KeyError, TypeError) as err:
        raise ThresholdChangeError(f"lock file {lock_file}: unreadable or malformed ({err})") from None
    root = _root_real(project_root)
    for rel, locked in sorted(files.items()):
        try:
            key = _relative_key(rel, root)
        except ProtectedPathError as err:
            raise ThresholdChangeError(str(err)) from None
        if key != rel:
            raise ThresholdChangeError(f"{rel}: lock entries must be written as {key!r} (relative, normalised)")
        full = os.path.join(root, *key.split("/"))
        if not os.path.isfile(full):
            raise ThresholdChangeError(f"{rel}: locked file is gone")
        now = _sha256_file(full)
        if now != locked and not _is_approved(KIND_THRESHOLD, rel, now, approvals_dir, allowed_signers):
            raise ThresholdChangeError(
                f"{rel}: changed since it was locked and no owner-signed {KIND_THRESHOLD} approval names "
                f"{rel} with digest {now}")


# ------------------------------------------------------------------------------------------ money, long runs
def check_task(task, approvals_dir, allowed_signers):
    """Refuse a task that costs money (``cost.kind`` other than ``"none"``) without an owner-signed ``paid-task``
    approval, or declares more than ``TEST_CPU_SECONDS`` of CPU without an owner-signed ``long-run`` approval.
    Both approvals bind to the SHA-256 of the canonical JSON of the whole task, so changing the task (a larger
    ``max_spend``, a longer run) voids them.  A task without a usable cost statement raises GuardError."""
    if not isinstance(task, dict):
        raise GuardError("task is not a mapping")
    name = task.get("name")
    cost = task.get("cost")
    if not isinstance(name, str) or not name:
        raise GuardError("task has no name")
    if not isinstance(cost, dict) or not isinstance(cost.get("kind"), str):
        raise GuardError(f"{name}: no cost statement (cost.kind); say 'none' for a free task")
    cpu = cost.get("cpu_seconds")
    if isinstance(cpu, bool) or not isinstance(cpu, (int, float)) or not math.isfinite(cpu) or cpu <= 0:
        raise GuardError(f"{name}: cost.cpu_seconds must be a finite number > 0, got {cpu!r}")
    spend = cost.get("max_spend", 0)
    try:
        digest = registry.task_sha256(task)
    except Exception as err:                              # not JSON-serialisable etc.: cannot be approved either
        raise GuardError(f"{name}: task cannot be hashed ({err})") from None

    # free: kind 'none' and no money cap above zero (a 'none' task that states a spend cap is contradictory)
    free = cost["kind"] == FREE_COST_KIND and spend == 0 and not isinstance(spend, bool)
    if not free and not _is_approved(KIND_PAID, name, digest, approvals_dir, allowed_signers):
        what = f"cost kind {cost['kind']!r}" if cost["kind"] != FREE_COST_KIND else f"max_spend {spend!r}"
        raise PaidTaskError(f"{name}: {what} costs money; needs an owner-signed {KIND_PAID} approval")
    if cpu > TEST_CPU_SECONDS and not _is_approved(KIND_LONG, name, digest, approvals_dir, allowed_signers):
        raise LongRunError(f"{name}: {cpu} s of CPU is over {TEST_CPU_SECONDS} s; needs an owner-signed "
                           f"{KIND_LONG} approval")
