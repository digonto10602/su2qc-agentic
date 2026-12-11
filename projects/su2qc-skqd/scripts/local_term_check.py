"""Local term check of a term map for the ladder 2 x Lx (docs/METHODS.md section 13, "projected sweep").

Run by the conductor (task ``skqd.check.local_terms``) in a scratch copy, with the interpreter of the physics
environment, from the folder that holds ``src/skqd`` (the package) and ``ladder_2x5_2x6_v1/src/l56`` (the geometry
code of the ladder study).  Nothing here touches the clones.

For every non-diagonal term t of the target ladder, with source term t' and sign s from the term map:
  (i) the supports must have the same number of qubits,
  (ii) the sets of local code words (the bit patterns that the code words of the whole ladder show on the support)
       must be equal,
  (iii) the local matrices must agree: max |h_t - s h_t'| <= TOL.
The local code words of the target are found without listing the code words of the whole ladder: the site-by-site
construction keeps, after each site, only the bits of the support and of the flux bits of the links still open,
and removes duplicates (a transfer-matrix style sweep; exact, since the continuations of a partial code word depend
on those bits only).  The sources are the terms of the small ladders (2x4, 2x3), whose code words are listed in
full.  The script only measures; the verdict (pass) is decided by the conductor from the numbers written here.

Usage: local_term_check.py --lx N [--term-map term_map.json] [--out local_term_check.json]
"""
import argparse
import json
import os
import resource
import sys
import time

TOL = 1e-12
G2 = 4.0                         # the coupling of the stored pieces (the matrices of the terms depend on it)
METHOD = "projected-sweep"


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--lx", type=int, required=True)
    parser.add_argument("--term-map", default="term_map.json")
    parser.add_argument("--out", default="local_term_check.json")
    return parser.parse_args()


def open_masks(geo):
    """``masks[s]``: flux bits (in the block of the start site) of the links that start at or before site ``s`` and
    end after it."""
    lat = geo.lat
    masks = []
    for s in range(lat.n_sites):
        mask = 0
        for link_index, link in enumerate(lat.links):
            start, end = link[0], link[1]
            if start <= s < end:
                position = [ll for ll, _ in geo.ends[start]].index(link_index)
                mask |= 1 << (geo.offsets[start] + position)
        masks.append(mask)
    return masks


def local_states_sweep(np, geo, support, options, masks, pext):
    """Sorted local code words of ``support`` and the largest number of partial code words held at once."""
    lat = geo.lat
    support_mask = 0
    for qubit in support:
        support_mask |= 1 << qubit
    codes = np.zeros(1, dtype=np.int64)
    peak = 1
    for s in range(lat.n_sites):
        incoming = []
        for j, (link_index, role) in enumerate(geo.ends[s]):
            if role == "in":
                start = lat.links[link_index][0]
                position = [ll for ll, _ in geo.ends[start]].index(link_index)
                incoming.append((j, geo.offsets[start] + position))
        key = np.zeros(codes.size, dtype=np.int64)
        for t, (_, qubit) in enumerate(incoming):
            key |= ((codes >> np.int64(qubit)) & 1) << t
        shift = np.int64(geo.offsets[s])
        grown = []
        for value in np.unique(key):
            chosen = codes[key == value]
            for flux, _n, _iota, vbits, _e in options[s]:
                if any(flux[j] != ((int(value) >> t) & 1) for t, (j, _) in enumerate(incoming)):
                    continue
                grown.append(chosen | (np.int64(vbits) << shift))
        codes = np.unique(np.concatenate(grown) & np.int64(support_mask | masks[s]))
        peak = max(peak, codes.size)
    return np.unique(pext(codes, support)), peak


def compare(np, target, source, sign):
    """``(relation, max |h_t - sign h_t'|)``; both None when the supports or the local code words differ."""
    if len(target.support) != len(source.support) or target.states.size != source.states.size \
            or not np.array_equal(target.states, source.states):
        return None, None
    plus = float(np.abs(target.h - source.h).max())
    minus = float(np.abs(target.h + source.h).max())
    relation = "identical" if plus <= TOL else "negative" if minus <= TOL else None
    return relation, float(np.abs(target.h - sign * source.h).max())


def main():
    args = parse_args()
    here = os.getcwd()
    for folder in (os.path.join(here, "src"), os.path.join(here, "ladder_2x5_2x6_v1", "src")):
        sys.path.insert(0, folder)
    import numpy as np
    from l56.sector import Basis56, Geometry, local_term, local_terms, pdep, pext

    with open(args.term_map, encoding="utf-8") as handle:
        term_map = json.load(handle)
    if term_map["Lx"] != args.lx:
        raise SystemExit(f"the term map is for Lx = {term_map['Lx']}, not {args.lx}")
    started = time.process_time()
    geo = Geometry(args.lx)
    names = geo.term_names[1:]                                   # term_names[0] is the diagonal group
    if sorted(term_map["terms"]) != sorted(names):
        raise SystemExit("the term map does not name exactly the terms of the ladder")
    sources = {}
    for lattice in sorted({entry["source_lattice"] for entry in term_map["terms"].values()}):
        size = int(lattice.split("x")[1])
        basis = Basis56(size, sectors=())                        # every code word of the small ladder, no sectors
        sources[lattice] = local_terms(basis.geo, basis.all_codes, G2)
        del basis
    options = [geo.vertex_options(s) for s in range(geo.lat.n_sites)]
    masks = open_masks(geo)
    terms, peak = {}, 0
    for name in names:
        support = geo.support(name)
        states, held = local_states_sweep(np, geo, support, options, masks, pext)
        peak = max(peak, held)
        target = local_term(geo, name, pdep(states, support), G2)
        entry = term_map["terms"][name]
        source = sources[entry["source_lattice"]][entry["source_term"]]
        relation, difference = compare(np, target, source, entry["sign"])
        terms[name] = {"support": [int(q) for q in support], "n_local_states": int(states.size),
                       "source": {"lattice": entry["source_lattice"], "term": entry["source_term"],
                                  "sign": entry["sign"], "source_support": [int(q) for q in source.support]},
                       "relation": relation, "max_abs_diff": difference}
    result = {"Lx": args.lx, "n_qubits": int(geo.n), "method": METHOD, "tolerance": TOL, "g2": G2, "terms": terms,
              "peak_partial_code_words": int(peak), "cpu_seconds_script": round(time.process_time() - started, 2),
              "maxrss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(result, handle, indent=1, allow_nan=False)
        handle.write("\n")


if __name__ == "__main__":
    main()
