"""The physics request: a closed schema, defaults, identity (docs/METHODS.md section 8).

A request is a JSON object with a closed set of fields.  ``validate`` returns a new object with the defaults written
in; the identity of a request is the SHA-256 of the canonical JSON of the validated object, so two requests that
differ only in key order or in stated defaults are the same request.  An unknown field, a wrong type or a missing
required field raises ``RequestError`` (the class of ``engine.coverage``): nothing is guessed.

Fields: ``lattice``, ``jmax`` (required), ``Lx`` and ``g2`` (required for a ladder), ``m``, ``static_sites``,
``boundary``, ``Ly``, ``quarks`` (as in milestone 1) and ``theory``, ``observable``, ``stop_after``, ``vendor``
(milestone 3: the company whose quantum computer stages 8-13 are about; optional text, no default).
``jmax``, ``g2`` and ``m`` are stored as decimal numbers (``float``) and minus zero as zero, so ``1`` and ``1.0`` are one
request; ``Lx`` not above 0, ``g2`` not above 0 and a ``jmax`` that is not a positive multiple of 1/2 are errors.
Defaults: ``boundary`` ``"open"``, ``static_sites`` ``[]``, ``theory`` ``"kogut-susskind"``, ``observable``
``"ground_state_energy"``.  Standard library only.
"""
import copy
import hashlib

from . import compare
from .coverage import DEFAULT_OBSERVABLE, DEFAULT_THEORY, REQUEST_FIELDS, RequestError
from .coverage import _validate as _validate_milestone1

THEORIES = ("kogut-susskind", "quantum-link", "fuzzy")      # the three models of the source gate tables
VENDORS = ("ibm", "quantinuum", "ionq")                     # vendors with a name in the project; others are well formed
NUMBER_FIELDS = ("jmax", "g2", "m")                         # stored as decimal numbers
FIELDS = REQUEST_FIELDS

__all__ = ["RequestError", "THEORIES", "VENDORS", "FIELDS", "validate", "sha256", "load"]


def validate(request):
    """A new, validated request with the defaults filled in; ``RequestError`` for anything else."""
    if not isinstance(request, dict):
        raise RequestError("a request is a JSON object")
    checked = copy.deepcopy(request)
    _validate_milestone1(checked)
    for name in NUMBER_FIELDS:
        if name in checked:
            checked[name] = float(checked[name]) + 0.0           # a decimal number; minus zero becomes zero
    if "theory" in checked and checked["theory"] not in THEORIES:
        raise RequestError(f"field 'theory' must be one of {list(THEORIES)}, got {checked['theory']!r}")
    checked.setdefault("boundary", "open")
    checked.setdefault("static_sites", [])
    checked["static_sites"] = sorted(checked["static_sites"])
    checked.setdefault("theory", DEFAULT_THEORY)
    checked.setdefault("observable", DEFAULT_OBSERVABLE)
    return checked


def sha256(request):
    """SHA-256 of the canonical JSON (METHODS 1.3) of ``validate(request)``."""
    return hashlib.sha256(compare.canonical(validate(request)).encode("ascii")).hexdigest()


def load(path):
    """Read a request file and validate it.  A repeated key, a byte-order mark, bytes that are not UTF-8, broken
    JSON or a document that is not an object raise ``RequestError``."""
    try:
        with open(path, "rb") as handle:
            raw = handle.read()
    except OSError as exc:
        raise RequestError(f"{path}: cannot be read ({type(exc).__name__}: {exc})") from exc
    if raw.startswith(b"\xef\xbb\xbf"):
        raise RequestError(f"{path}: starts with a byte-order mark; write plain UTF-8")
    try:
        document = compare._parse_json(compare._decode_utf8(raw, str(path)), str(path))
    except ValueError as exc:
        raise RequestError(str(exc)) from exc
    return validate(document)
