"""Append-only run ledger with a hash chain (docs/METHODS.md section 4; kickoff part A).

One JSON line per run.  Entry ``n`` is ``{"seq": n, "prev": h(n-1), "hash": h(n), "record": r(n)}`` with

    h(n) = SHA256(canon({"seq": n, "prev": h(n-1), "record": r(n)})),      h(-1) = "0" * 64,

where ``canon`` is canonical JSON (sorted keys, separators ``,`` and ``:``, ASCII escapes, no NaN or infinity).
The text of every line is exactly ``canon(entry)``, so not even a change of white space goes unnoticed.

Guarantees:
* Editing, removing, inserting or re-ordering any entry breaks a hash or a link; ``entries``, ``verify`` and
  ``append`` then raise ``LedgerError`` and ``append`` writes nothing onto a damaged file.
* Removing the *last* entries cannot be seen from the chain alone; ``verify(anchor=...)`` compares with a head
  ``{"seq", "hash"}`` recorded elsewhere (milestone reports, git).
* An exclusive lock (``flock``) is held while the whole chain is verified and the new line is written, so two
  writers never interleave or fork the chain; readers take a shared lock and never see a half-written line.
* The class has no method that changes or removes an entry; the file is only ever appended to.
* A record containing a key name or a value that looks like an access key is refused (kickoff rule 7).

Standard library only, POSIX file locking.
"""
import fcntl
import hashlib
import json
import os
import re
from pathlib import Path

REQUIRED_FIELDS = ("task", "commit", "environment", "inputs", "outputs", "harness", "model")
TEXT_FIELDS = ("task", "commit", "harness", "model")              # required fields that must be non-empty text
MAPPING_FIELDS = ("environment", "inputs", "outputs")             # required fields that must be objects
PATH_MAP_FIELDS = ("inputs", "outputs", "references")             # objects whose keys are file paths, not variable names
GENESIS = "0" * 64
ENTRY_KEYS = {"seq", "prev", "hash", "record"}

# Words that make a key name look like an access key (checked per word, so "monkey" and "keyboard" pass).
SECRET_WORDS = frozenset({"key", "keys", "token", "tokens", "secret", "secrets", "password", "passwords", "passwd",
                          "credential", "credentials", "apikey", "apikeys", "accesskey", "privatekey", "secretkey",
                          "authtoken", "accesstoken"})
# Value shapes of well-known access keys.
SECRET_VALUE = re.compile(
    r"nvapi-[A-Za-z0-9_\-]{8,}|sk-[A-Za-z0-9_\-]{8,}|-----BEGIN [A-Z ]*PRIVATE KEY|"
    r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16}|xox[abprs]-[A-Za-z0-9\-]{10,}|"
    r"hf_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_\-]{30,}|eyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]+|"
    r"Bearer\s+[A-Za-z0-9._\-]{20,}")


class LedgerError(Exception):
    """The ledger file is damaged, or a record or anchor is refused."""


# ============================================================================= canonical form and hash
def canonical(value):
    """Canonical JSON text; refuses NaN and infinity (they have no portable JSON form)."""
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise LedgerError(f"cannot be written as JSON: {exc}") from exc


def entry_hash(seq, prev, record):
    """The hash of an entry: SHA-256 of the canonical JSON of ``{"seq", "prev", "record"}``."""
    return hashlib.sha256(canonical({"seq": seq, "prev": prev, "record": record}).encode("ascii")).hexdigest()


# ============================================================================= record checks
def _words(name):
    """Lower-case words of a key name: split at punctuation, digits and camelCase (``IBM_Token`` -> ibm, token)."""
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name)
    return [w.lower() for w in re.split(r"[^A-Za-z]+", spaced) if w]


def find_secret(value, path="", *, path_keys=False):
    """JSON Pointer of the first key name or value that looks like an access key, or None.

    ``path_keys=True`` says that the keys of this object are file paths (``inputs``, ``outputs``): their names are
    not tested as variable names, but they and every value are still tested for the shape of a key."""
    if isinstance(value, dict):
        for key, child in value.items():
            key = str(key)
            where = f"{path}/{key}"
            if SECRET_VALUE.search(key) or (not path_keys and SECRET_WORDS & set(_words(key))):
                return where
            found = find_secret(child, where)
            if found:
                return found
    elif isinstance(value, (list, tuple)):
        for index, child in enumerate(value):
            found = find_secret(child, f"{path}/{index}")
            if found:
                return found
    elif isinstance(value, str) and SECRET_VALUE.search(value):
        return path or "/"
    return None


def _check_json_value(value, path):
    """Only what JSON can carry unchanged: objects with text keys, lists, text, integers, finite floats, flags, null."""
    if value is None or isinstance(value, (bool, str, int)):
        return
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise LedgerError(f"record has NaN or infinity at {path or '/'}")
        return
    if isinstance(value, list):
        for index, child in enumerate(value):
            _check_json_value(child, f"{path}/{index}")
        return
    if isinstance(value, dict):
        for key, child in value.items():
            if not isinstance(key, str):
                raise LedgerError(f"record has a non-text key {key!r} at {path or '/'}")
            _check_json_value(child, f"{path}/{key}")
        return
    raise LedgerError(f"record has a value of type {type(value).__name__} at {path or '/'} that JSON cannot hold")


def check_record(record):
    """Refuse a record that lacks a required field, has a wrong type, cannot be written as JSON, or looks like it
    holds an access key.  Raises ``LedgerError``."""
    if not isinstance(record, dict):
        raise LedgerError(f"a record is an object, got {type(record).__name__}")
    missing = [name for name in REQUIRED_FIELDS if name not in record]
    if missing:
        raise LedgerError(f"record lacks required field(s) {missing}")
    for name in TEXT_FIELDS:
        if not isinstance(record[name], str) or not record[name]:
            raise LedgerError(f"field {name!r} must be non-empty text, got {record[name]!r}")
    for name in MAPPING_FIELDS:
        if not isinstance(record[name], dict):
            raise LedgerError(f"field {name!r} must be an object, got {type(record[name]).__name__}")
    _check_json_value(record, "")
    for name, value in record.items():
        if SECRET_VALUE.search(name) or SECRET_WORDS & set(_words(name)):
            found = f"/{name}"
        else:
            found = find_secret(value, f"/{name}", path_keys=name in PATH_MAP_FIELDS)
        if found:
            raise LedgerError(f"record seems to hold an access key at {found}; it is never written to the ledger")


# ============================================================================= reading and checking a file
def _no_repeated_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"repeated key {key!r}")
        result[key] = value
    return result


def _parse_chain(data):
    """Entries of a ledger file's bytes, every link and hash checked; ``LedgerError`` on the first defect."""
    if not data:
        return []
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise LedgerError(f"ledger is not valid UTF-8: {exc}") from exc
    if not text.endswith("\n"):
        raise LedgerError("ledger ends in the middle of a line (a torn write)")
    entries, prev = [], GENESIS
    for number, line in enumerate(text[:-1].split("\n"), start=1):
        where = f"ledger line {number}"
        try:
            entry = json.loads(line, object_pairs_hook=_no_repeated_keys)
        except (ValueError, RecursionError) as exc:
            raise LedgerError(f"{where}: not valid JSON ({exc})") from exc
        if not isinstance(entry, dict) or set(entry) != ENTRY_KEYS:
            raise LedgerError(f"{where}: not an entry with exactly the keys {sorted(ENTRY_KEYS)}")
        seq = entry["seq"]
        if isinstance(seq, bool) or not isinstance(seq, int) or seq != number - 1:
            raise LedgerError(f"{where}: seq is {seq!r}, expected {number - 1} (an entry is missing, added or moved)")
        if entry["prev"] != prev:
            raise LedgerError(f"{where}: prev does not match the hash of the entry before (chain broken)")
        if not isinstance(entry["hash"], str) or not re.fullmatch(r"[0-9a-f]{64}", entry["hash"]):
            raise LedgerError(f"{where}: hash is not 64 lower-case hex digits")
        try:
            expected = entry_hash(seq, prev, entry["record"])
        except LedgerError as exc:
            raise LedgerError(f"{where}: {exc}") from exc
        if entry["hash"] != expected:
            raise LedgerError(f"{where}: hash does not match the content (entry edited)")
        if line != canonical(entry):
            raise LedgerError(f"{where}: text is not the canonical form of the entry (entry edited)")
        prev = entry["hash"]
        entries.append(entry)
    return entries


def _read_all(fd):
    os.lseek(fd, 0, os.SEEK_SET)
    chunks = []
    while True:
        chunk = os.read(fd, 1 << 20)
        if not chunk:
            return b"".join(chunks)
        chunks.append(chunk)


class Ledger:
    """The ledger file at ``path``.  Public methods: ``append``, ``entries``, ``verify``, ``head``."""

    def __init__(self, path):
        self.path = str(path)

    # ---------------------------------------------------------------- reading
    def entries(self):
        """All entries, oldest first, after checking the whole chain; ``[]`` if the file does not exist yet."""
        try:
            fd = os.open(self.path, os.O_RDONLY)
        except FileNotFoundError:
            return []
        try:
            fcntl.flock(fd, fcntl.LOCK_SH)               # a writer in the middle of a line is waited for
            return _parse_chain(_read_all(fd))
        finally:
            os.close(fd)

    def verify(self, anchor=None):
        """Check the whole chain; returns the number of entries.  ``LedgerError`` on any defect.

        With ``anchor={"seq", "hash"}`` (a head recorded earlier) also requires that this entry is still in its
        place, which reveals removed or replaced tail entries."""
        entries = self.entries()
        if anchor is not None:
            if (not isinstance(anchor, dict) or set(anchor) != {"seq", "hash"} or isinstance(anchor["seq"], bool)
                    or not isinstance(anchor["seq"], int) or anchor["seq"] < 0):
                raise LedgerError(f"anchor must be {{'seq': int >= 0, 'hash': text}}, got {anchor!r}")
            if anchor["seq"] >= len(entries):
                raise LedgerError(f"ledger has {len(entries)} entries but the anchor is entry {anchor['seq']}: "
                                  "the tail was cut")
            if entries[anchor["seq"]]["hash"] != anchor["hash"]:
                raise LedgerError(f"entry {anchor['seq']} differs from the anchor (replaced or re-written)")
        return len(entries)

    def head(self):
        """``{"seq", "hash"}`` of the last entry after checking the chain, or None for an empty ledger."""
        entries = self.entries()
        return {"seq": entries[-1]["seq"], "hash": entries[-1]["hash"]} if entries else None

    # ---------------------------------------------------------------- writing
    def append(self, record):
        """Append one run record and return its entry ``{"seq", "prev", "hash", "record"}``.

        The record is checked first (``check_record``); then, under an exclusive lock, the whole existing chain is
        verified and one line is written and flushed to disk.  A damaged ledger is never appended to."""
        check_record(record)
        directory = Path(self.path).resolve().parent
        directory.mkdir(parents=True, exist_ok=True)
        existed = os.path.exists(self.path)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            data = _read_all(fd)
            entries = _parse_chain(data)
            seq = len(entries)
            prev = entries[-1]["hash"] if entries else GENESIS
            entry = {"seq": seq, "prev": prev, "hash": entry_hash(seq, prev, record), "record": record}
            line = (canonical(entry) + "\n").encode("ascii")
            try:
                view = memoryview(line)
                while view:
                    view = view[os.write(fd, view):]
                os.fsync(fd)
            except OSError as exc:
                os.ftruncate(fd, len(data))              # never leave half a line behind
                raise LedgerError(f"could not write the entry (file restored): {exc}") from exc
            if not existed:                              # make the new file's directory entry durable too
                dir_fd = os.open(directory, os.O_RDONLY)
                try:
                    os.fsync(dir_fd)
                finally:
                    os.close(dir_fd)
        finally:
            os.close(fd)
        return json.loads(line.decode("ascii"))          # a copy: later changes to ``record`` cannot alter the entry
