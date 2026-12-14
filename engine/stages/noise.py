"""Stage 9: the frozen noise file (docs/METHODS.md section 15).  Standard library only; no network, no subprocess.

``freeze(clone, vendor, out_dir)`` copies the public device-noise numbers of one vendor from the noise study of the
``su2qc-skqd`` clone (``2x4_compression_using_ai_v1/noise/data/device_specs_<vendor>.json``, read from the vendors'
pages by the source project on the date the file states) into ``noise_<vendor>_<YYYYMMDD>.json``.  The date is the
``access_date`` of the source file, never the day of the run, and the text is canonical JSON, so freezing twice gives
the same bytes.  This stage copies; it never fetches and never invents a number.

File content: ``schema``, ``vendor``, ``date``, ``frozen_from`` (path and SHA-256 of the source file),
``model_inputs`` (the device entries of the source, copied), ``devices`` (the table with ``value`` and ``source`` per
entry, copied), ``sources`` (copied word for word, remarks included), ``unsourced`` (JSON pointers of the table
entries whose source is null), ``not_fetched`` (the sorted keys of the sources whose ``accessed`` holds a remark, see
below) and, for IBM, ``simulation_records`` (path and SHA-256 of the calibration record that the stored Aer samples were made
with, i.e. the one stage 10 reads).

Refused with ``NoiseError`` and nothing written: no ``sources`` (or none listed), no ``access_date``, no
``model_inputs``, no device table, a source without ``url`` starting ``https://`` or without ``accessed`` (a date,
possibly followed by a remark, as two real sources have), an entry that names a source which is not listed, an
unknown vendor, a calibration record that is missing.

``accessed`` of a source is ``YYYY-MM-DD`` (the first ten characters), then either nothing or white space and a
*remark* (this project's own word for the text after the date; plan 003 amendment A1).  The remark of a source is
``accessed[10:]`` with the outer blanks removed.  ``not_fetched`` lists, sorted, the keys of the sources whose remark
is not empty ("not read directly"); it is worked out from ``accessed`` alone, never from names or words.  An
``accessed`` that is not a text, or does not start with a date (date not first, another order, empty, ten date
characters run into a further digit), is refused.
"""
import glob
import hashlib
import json
import os
import re

SCHEMA = "su2qc-noise-file-v1"
SPEC_DIR = os.path.join("2x4_compression_using_ai_v1", "noise", "data")
SAMPLE_DIR = os.path.join("data", "hardware", "H0_model")        # stored seeded Aer samples; each names its record
SAMPLE_GLOB = "aer_*_chunk*_seed*_*shots.json"
SIMULATED_VENDORS = ("ibm",)                                     # vendors whose noisy simulation uses a stored record
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DATE_FIRST = re.compile(r"^\d{4}-\d{2}-\d{2}(?:\s|$)")
_VENDOR = re.compile(r"^[a-z][a-z0-9_]*$")


class NoiseError(Exception):
    """A noise file cannot be frozen (missing or malformed source numbers); nothing is written."""


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _read_json(path, what):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError) as exc:
        raise NoiseError(f"noise: cannot read {what} ({os.path.basename(path)}): {exc}") from exc


def _source_references(node, pointer=""):
    """``(source keys named, JSON pointers of the entries whose source is null)`` anywhere below ``node``."""
    named, unsourced = [], []
    if isinstance(node, dict):
        if "source" in node:
            if node["source"] is None:
                unsourced.append(pointer)
            elif isinstance(node["source"], str):
                named.append(node["source"])
            else:
                raise NoiseError(f"noise: the source of {pointer or '/'} is neither a name nor null")
        for key in sorted(node):
            more = _source_references(node[key], f"{pointer}/{key}")
            named += more[0]
            unsourced += more[1]
    elif isinstance(node, list):
        for index, value in enumerate(node):
            more = _source_references(value, f"{pointer}/{index}")
            named += more[0]
            unsourced += more[1]
    return named, unsourced


def _check(spec, vendor):
    """Validate a parsed source file; returns ``(date, model_inputs, devices, sources, unsourced, not_fetched)``."""
    if not isinstance(spec, dict):
        raise NoiseError(f"noise: the source file of {vendor!r} is not a JSON object")
    date = spec.get("access_date")
    if not isinstance(date, str) or not _DATE.match(date):
        raise NoiseError(f"noise: the source file of {vendor!r} has no access_date of the form YYYY-MM-DD "
                         f"(got {date!r})")
    sources = spec.get("sources")
    if not isinstance(sources, dict) or not sources:
        raise NoiseError(f"noise: the source file of {vendor!r} lists no sources")
    for key in sorted(sources):
        source = sources[key]
        if not isinstance(source, dict):
            raise NoiseError(f"noise: source {key!r} of {vendor!r} is not an object")
        url = source.get("url")
        if not isinstance(url, str) or not url.startswith("https://") or len(url) <= len("https://"):
            raise NoiseError(f"noise: source {key!r} of {vendor!r} has no web address starting with https:// "
                             f"(got {url!r})")
        accessed = source.get("accessed")             # a date, possibly followed by a remark (copied as it stands)
        if not isinstance(accessed, str) or not _DATE_FIRST.match(accessed):
            raise NoiseError(f"noise: source {key!r} of {vendor!r} has no access date starting YYYY-MM-DD "
                             f"(got {accessed!r})")
    inputs = spec.get("model_inputs")
    if not isinstance(inputs, dict) or not inputs:
        raise NoiseError(f"noise: the source file of {vendor!r} has no model_inputs")
    entries = {key: value for key, value in inputs.items() if not key.startswith("_") and isinstance(value, dict)}
    if not entries:
        raise NoiseError(f"noise: model_inputs of {vendor!r} holds no device entry")
    devices = spec.get("devices")
    if not isinstance(devices, dict) or not devices:
        raise NoiseError(f"noise: the source file of {vendor!r} has no device table")
    named, unsourced = _source_references(devices)
    more_named, more_unsourced = _source_references(entries, "/model_inputs")
    unknown = sorted(set(named + more_named) - set(sources))
    if unknown:
        raise NoiseError(f"noise: the device table of {vendor!r} names the sources {unknown} which are not listed")
    not_fetched = sorted(key for key in sources if sources[key]["accessed"][len("YYYY-MM-DD"):].strip())
    return date, entries, devices, sources, sorted(unsourced + more_unsourced), not_fetched


def _simulation_records(clone):
    """``[{path, sha256}]`` of the calibration records named by the stored Aer samples (sorted by path)."""
    paths = set()
    for sample in sorted(glob.glob(os.path.join(clone, SAMPLE_DIR, SAMPLE_GLOB))):
        record = _read_json(sample, "a stored Aer sample").get("record")
        if isinstance(record, str):
            paths.add(record)
    if not paths:
        raise NoiseError(f"noise: no stored Aer sample under {SAMPLE_DIR} names a calibration record")
    found = []
    for rel in sorted(paths):
        full = os.path.join(clone, rel)
        if not os.path.isfile(full):
            raise NoiseError(f"noise: the calibration record {rel} named by a stored sample is not in the clone")
        found.append({"path": rel, "sha256": _sha256(full)})
    return found


def freeze(clone, vendor, out_dir):
    """Write ``noise_<vendor>_<YYYYMMDD>.json`` into ``out_dir``; returns ``{"path", "sha256", "vendor", "date"}``."""
    clone = os.path.abspath(str(clone))
    if not isinstance(vendor, str) or not _VENDOR.match(vendor):
        raise NoiseError(f"noise: {vendor!r} is not a vendor name")
    rel = os.path.join(SPEC_DIR, f"device_specs_{vendor}.json").replace(os.sep, "/")
    path = os.path.join(clone, rel)
    if not os.path.isfile(path):
        raise NoiseError(f"noise: no device file for the vendor {vendor!r} ({rel} is not in the clone)")
    spec = _read_json(path, f"the device file of {vendor!r}")
    date, entries, devices, sources, unsourced, not_fetched = _check(spec, vendor)
    document = {"schema": SCHEMA, "vendor": vendor, "date": date,
                "frozen_from": [{"path": rel, "sha256": _sha256(path)}],
                "model_inputs": entries, "devices": devices, "sources": sources, "unsourced": unsourced,
                "not_fetched": not_fetched}
    if vendor in SIMULATED_VENDORS:
        document["simulation_records"] = _simulation_records(clone)
    try:
        text = json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False) + "\n"
    except ValueError as exc:
        raise NoiseError(f"noise: the numbers of {vendor!r} are not plain JSON: {exc}") from exc
    data = text.encode("ascii")
    os.makedirs(str(out_dir), exist_ok=True)
    target = os.path.join(os.path.abspath(str(out_dir)), f"noise_{vendor}_{date.replace('-', '')}.json")
    partial = target + ".part"
    with open(partial, "wb") as handle:
        handle.write(data)
    os.replace(partial, target)
    return {"path": target, "sha256": hashlib.sha256(data).hexdigest(), "vendor": vendor, "date": date}


def handler_stage9(context):
    """Pipeline handler of stage 9: freeze the noise numbers of the vendor of the request into the run folder."""
    vendor = context["request"].get("vendor")
    if not vendor:
        return {"status": "FAILED", "why": "the request names no vendor: there is no noise file to freeze",
                "result": None}
    clone = os.path.abspath(str((context.get("clones") or {}).get(
        "su2qc-skqd", os.path.join(context["project_root"], "work", "su2qc-skqd"))))
    try:
        result = freeze(clone, vendor, context["run_dir"])
    except NoiseError as exc:
        return {"status": "FAILED", "why": str(exc), "result": None}
    return {"status": "DONE", "why": f"frozen the {vendor} noise numbers of {result['date']} into "
                                     f"{os.path.basename(result['path'])}", "result": result}
