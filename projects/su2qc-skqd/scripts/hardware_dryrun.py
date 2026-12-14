#!/usr/bin/env python3
"""Dry-run script of stage 11 (docs/METHODS.md section 17).  Standard library only.

Run by ``engine.stages.hardware`` in a scratch copy of the clone, only after the owner's signature for exactly this
task was found valid.  It checks the stored package of the 2x2 hardware run - every circuit file against the hash
of the index of the set - and writes ``dry_run.json`` with ``submitted: false``.  It submits nothing, imports no
network or vendor module, starts no process, and reads neither an account file nor the remaining-time field of the
shot plan.  The conductor decides the verdict from the file.
"""
import hashlib
import json
import os
import sys

PREP = os.path.join("data", "hardware", "H0_2x2_prep")
OUTPUT = "dry_run.json"
STATUS_TEXT = "PREPARED, NOT SUBMITTED"
PLAN_FIELDS = ("shots_by_circuit", "calibration_shots", "cap_s", "plan_total_execution_s", "n_jobs")


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def main():
    root = os.getcwd()
    with open(os.path.join(root, PREP, "index.json"), encoding="utf-8") as handle:
        index = json.load(handle)
    with open(os.path.join(root, PREP, "shot_plan.json"), encoding="utf-8") as handle:
        plan = json.load(handle)
    circuits = []
    for entry in index["circuits"]:
        name = os.path.basename(entry["qpy"])
        path = os.path.join(root, PREP, "circuits", name)
        digest = sha256_file(path) if os.path.isfile(path) else None
        circuits.append({"id": entry["id"], "file": name, "sha256": digest, "matches_index": digest == entry["qpy_gz_sha256"]})
    document = {"submitted": False, "status_text": STATUS_TEXT, "n_circuits": len(circuits),
                "n_matching": sum(1 for c in circuits if c["matches_index"]), "circuits": circuits,
                "plan": {field: plan[field] for field in PLAN_FIELDS if field in plan}}
    with open(os.path.join(root, OUTPUT), "w", encoding="utf-8") as handle:
        json.dump(document, handle, indent=1, sort_keys=True)
        handle.write("\n")
    print(f"wrote {OUTPUT}: {document['n_matching']} of {document['n_circuits']} circuit files match the index; "
          f"{STATUS_TEXT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
