"""Comparison of two results: Equal, Exact, byte-identical (docs/METHODS.md section 1).

Standard library only.

Definitions (kickoff part A, METHODS 1.1-1.3):

* **Values.**  A result is a JSON document with seven kinds of value: object, list, text, integer, decimal number
  (``float``), flag (``bool``) and null.  Two values are compared only if they have the same kind.  An integer is
  not a decimal number (``1`` differs from ``1.0``) and a flag is not an integer (``true`` differs from ``1``).
* **Equal.**  Text, integers and flags are identical (no trimming, no case folding, no Unicode normalisation, no
  tolerance, no conversion of integers to floating point); decimal numbers ``a``, ``b`` satisfy
  ``|a-b| <= ABS_TOL`` or ``|a-b| <= REL_TOL * max(|a|, |b|)``; lists agree element by element in order; objects
  have the same keys with equal values (key order does not matter).  NaN equals only NaN, an infinity only the
  same infinity, ``-0.0`` equals ``0.0``.
* **Volatile keys** (wall-clock times, machine description) are removed from both documents first.  They are JSON
  Pointers (RFC 6901); ``*`` stands for exactly one segment; matching is by whole segments.
* **Exact.**  After the same removal, the canonical forms are identical (sorted keys, separators ``,`` and ``:``,
  ASCII escapes, shortest round-trip decimal notation).  Exact implies Equal.
* **byte-identical.**  The SHA-256 digests of the raw files are identical.

A document with a repeated key in one object, invalid UTF-8, or nesting too deep to handle is refused with
``ValueError`` rather than compared on a guess.
"""
import hashlib
import json
import math

REL_TOL = 1e-9
ABS_TOL = 1e-12

KINDS = ("json", "jsonl", "bytes")


# ============================================================================= numbers
def numbers_equal(a, b):
    """True when the decimal numbers ``a`` and ``b`` are Equal: ``|a-b| <= ABS_TOL`` or
    ``|a-b| <= REL_TOL * max(|a|, |b|)`` (either condition suffices; symmetric in ``a`` and ``b``).

    NaN equals only NaN; an infinity equals only the same infinity."""
    for value in (a, b):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise TypeError(f"numbers_equal needs numbers, got {value!r}")
    a, b = float(a), float(b)
    if math.isnan(a) or math.isnan(b):
        return math.isnan(a) and math.isnan(b)
    if math.isinf(a) or math.isinf(b):
        return a == b
    difference = abs(a - b)
    return difference <= ABS_TOL or difference <= REL_TOL * max(abs(a), abs(b))


# ============================================================================= kinds and pointers
def _kind(value):
    """Name of the JSON kind of a parsed value; ``bool`` is tested before ``int`` (``True`` is an ``int`` in Python)."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "float"
    if isinstance(value, str):
        return "text"
    if isinstance(value, list):
        return "list"
    if isinstance(value, dict):
        return "object"
    raise ValueError(f"not a JSON value: {type(value).__name__}")


def _escape(segment):
    """One object key or list index as a JSON Pointer segment (RFC 6901: ``~`` -> ``~0``, ``/`` -> ``~1``)."""
    return segment.replace("~", "~0").replace("/", "~1")


def _parse_volatile(pointer):
    """A volatile JSON Pointer as a list of segments; ``None`` stands for the wildcard ``*``."""
    if not isinstance(pointer, str) or not pointer.startswith("/"):
        raise ValueError(f"volatile pointer must be text starting with '/', got {pointer!r}")
    segments = []
    for raw in pointer.split("/")[1:]:
        if raw == "*":
            segments.append(None)
            continue
        if "~" in raw.replace("~0", "").replace("~1", ""):
            raise ValueError(f"bad escape in volatile pointer {pointer!r}")
        segments.append(raw.replace("~1", "/").replace("~0", "~"))
    return segments


def _matches(patterns, segments):
    """True if some pattern has exactly as many segments as ``segments`` and equals each one (or is ``*``)."""
    return any(len(p) == len(segments) and all(x is None or x == y for x, y in zip(p, segments)) for p in patterns)


def _strip(value, patterns, path, segments, removed):
    """Copy of ``value`` without the volatile places; the concrete pointers removed are added to ``removed``.

    Also checks that ``value`` consists of JSON kinds only and that object keys are text (``ValueError``)."""
    kind = _kind(value)
    if kind == "object":
        kept = {}
        for key, child in value.items():
            if not isinstance(key, str):
                raise ValueError(f"object key {key!r} at {path or '/'} is not text")
            child_path = f"{path}/{_escape(key)}"
            if _matches(patterns, segments + [key]):
                removed.add(child_path)
            else:
                kept[key] = _strip(child, patterns, child_path, segments + [key], removed)
        return kept
    if kind == "list":
        kept = []
        for index, child in enumerate(value):
            child_path = f"{path}/{index}"
            if _matches(patterns, segments + [str(index)]):
                removed.add(child_path)
            else:
                kept.append(_strip(child, patterns, child_path, segments + [str(index)], removed))
        return kept
    return value


# ============================================================================= comparison
def _walk(a, b, path, differences, counter):
    """Compare two stripped values; append differences in the order of METHODS 1.3."""
    kind_a, kind_b = _kind(a), _kind(b)
    if kind_a != kind_b:
        differences.append({"path": path, "kind": "type", "a": kind_a, "b": kind_b})
        return
    if kind_a == "object":
        if a.keys() != b.keys():
            differences.append({"path": path, "kind": "keys", "only_a": sorted(a.keys() - b.keys()),
                                "only_b": sorted(b.keys() - a.keys())})
        for key in sorted(a.keys() & b.keys()):
            _walk(a[key], b[key], f"{path}/{_escape(key)}", differences, counter)
    elif kind_a == "list":
        if len(a) != len(b):
            differences.append({"path": path, "kind": "length", "a": len(a), "b": len(b)})
            return                                       # the list is not entered
        for index, (x, y) in enumerate(zip(a, b)):
            _walk(x, y, f"{path}/{index}", differences, counter)
    else:
        counter[0] += 1
        same = numbers_equal(a, b) if kind_a == "float" else a == b     # same kind, so == is exact for the others
        if not same:
            differences.append({"path": path, "kind": kind_a, "a": a, "b": b})


def canonical(value):
    """Canonical JSON text of a parsed value (METHODS 1.3): sorted keys, no spaces, ASCII escapes."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def compare_values(a, b, volatile=()):
    """Compare two parsed JSON documents.

    ``volatile`` is a list of JSON Pointers to remove from both documents first (``*`` = one segment, whole
    segments only).  Returns ``{"equal", "exact", "differences", "volatile_removed", "n_values"}``: ``differences``
    is a list of ``{"path", "kind", "a", "b"}`` with kind ``type`` (``a`` and ``b`` are then the names of the two
    kinds), ``keys`` (``only_a``, ``only_b``), ``length``, ``int``, ``float``, ``text`` or ``bool``;
    ``volatile_removed`` the sorted concrete pointers removed; ``n_values`` the number of leaf values compared.
    Raises ``ValueError`` for a malformed pointer, a value that is not JSON, or nesting too deep."""
    if isinstance(volatile, (str, bytes)):
        raise ValueError("volatile must be a list of JSON Pointers, not a single text")
    patterns = [_parse_volatile(pointer) for pointer in volatile]
    removed = set()
    differences, counter = [], [0]
    try:
        stripped_a = _strip(a, patterns, "", [], removed)
        stripped_b = _strip(b, patterns, "", [], removed)
        _walk(stripped_a, stripped_b, "", differences, counter)
        exact = canonical(stripped_a) == canonical(stripped_b)
    except RecursionError as exc:
        raise ValueError("document nested too deeply to compare") from exc
    return {"equal": not differences, "exact": exact, "differences": differences,
            "volatile_removed": sorted(removed), "n_values": counter[0]}


# ============================================================================= files
def _sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def _no_repeated_keys(pairs):
    """``object_pairs_hook`` of the JSON parser: a repeated key would silently drop a value, so it is refused."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"repeated key {key!r} in one object")
        result[key] = value
    return result


def _parse_json(text, label):
    try:
        return json.loads(text, object_pairs_hook=_no_repeated_keys)
    except RecursionError as exc:
        raise ValueError(f"{label}: nested too deeply") from exc
    except ValueError as exc:                           # json.JSONDecodeError is a ValueError
        raise ValueError(f"{label}: not valid JSON ({exc})") from exc


def _decode_utf8(raw, label):
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{label}: not valid UTF-8 ({exc})") from exc


def _read(path):
    with open(path, "rb") as handle:
        return handle.read()


def compare_files(path_a, path_b, volatile=(), kind="json"):
    """Compare two result files.  ``kind`` is ``json``, ``jsonl`` (one document per line, lines end at newline
    only, compared as a list of documents, blank lines ignored; a volatile pointer applies to every line) or
    ``bytes`` (Equal = Exact = byte-identical; no volatile keys).

    Returns the keys of ``compare_values`` plus ``byte_identical``, ``sha256_a``, ``sha256_b`` and ``kind``.
    A missing or unreadable file raises ``OSError``; malformed content, an unknown ``kind`` or volatile keys for
    ``bytes`` raise ``ValueError``."""
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}, got {kind!r}")
    if isinstance(volatile, (str, bytes)):
        raise ValueError("volatile must be a list of JSON Pointers, not a single text")
    return compare_raw(_read(path_a), _read(path_b), str(path_a), str(path_b), volatile=volatile, kind=kind)


def compare_raw(raw_a, raw_b, label_a="a", label_b="b", volatile=(), kind="json"):
    """``compare_files`` on the bytes of the two files (``label_a`` and ``label_b`` name them in error messages).
    Used where one side is held in memory so that no job can change it."""
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}, got {kind!r}")
    if isinstance(volatile, (str, bytes)):
        raise ValueError("volatile must be a list of JSON Pointers, not a single text")
    volatile = list(volatile)
    path_a, path_b = label_a, label_b
    base = {"sha256_a": _sha256(raw_a), "sha256_b": _sha256(raw_b), "byte_identical": raw_a == raw_b, "kind": kind}
    if kind == "bytes":
        if volatile:
            raise ValueError("volatile keys make no sense for a bytes comparison")
        differences = [] if raw_a == raw_b else [{"path": "", "kind": "bytes", "a": base["sha256_a"],
                                                  "b": base["sha256_b"]}]
        return {**base, "equal": raw_a == raw_b, "exact": raw_a == raw_b, "differences": differences,
                "volatile_removed": [], "n_values": 1}
    docs = []
    for raw, path in ((raw_a, path_a), (raw_b, path_b)):
        text = _decode_utf8(raw, str(path))
        if kind == "json":
            docs.append(_parse_json(text, str(path)))
        else:
            docs.append([_parse_json(line, f"{path} line {number}")
                         for number, line in enumerate(text.split("\n"), start=1) if line.strip()])
    if kind == "jsonl":
        volatile = [f"/*{pointer}" if isinstance(pointer, str) and pointer.startswith("/") else pointer
                    for pointer in volatile]
    return {**base, **compare_values(docs[0], docs[1], volatile=volatile)}
