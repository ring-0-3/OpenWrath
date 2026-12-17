#!/usr/bin/env python3
"""overlay_diff.py — what a sparse overlay CHANGES, and where two overlays CONFLICT (the merger's diff layer).

A `static_mod`/`*_mod` overlay is a sparse differential: it carries real instance data ONLY for the records it
changes; every other entry is zero-size and defers to the base chain by (TypeId, InstanceId). So:
  * changed_set(overlay) = its entries with InstanceDataSize > 0   — the records it actually edits or adds
  * conflict(A, B)       = changed_set(A) ∩ changed_set(B) by (TypeId, InstanceId)  — both edit the SAME record

Non-conflicting changes auto-merge (take each from its sole provider — the common case; 4K-textures + a new unit
have zero overlap). A conflict needs a per-asset winner — a MERGE PLAN the user edits, like resolving a merge
conflict but per RECORD, not per text line. The assembler then fills each asset from the chosen overlay (base for
untouched). See docs/design/multi-mod-merger.md.

Read-only. Reuses `linked_stream.manifest_entries` (the linked-stream format SSOT — invariant 3).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import linked_stream  # noqa: E402


def changed_set(manifest_path):
    """{(tid, iid): {'name','inst','relo','imp'}} for every record this overlay carries REAL data for."""
    out = {}
    for e in linked_stream.manifest_entries(manifest_path):
        if e["inst"] > 0:
            out[(e["tid"], e["iid"])] = {"name": e["name"], "inst": e["inst"],
                                         "relo": e["relo"], "imp": e["imp"]}
    return out


def diff_overlays(named_manifests):
    """named_manifests: [(label, manifest_path), ...] in PRECEDENCE order (first = default conflict winner).
    Returns {'overlays': {label: changed_set}, 'conflicts': [...]}. A conflict is a (tid, iid) carrying real
    data in >1 overlay: {'tid','iid','name','providers':[labels...],'default':<first provider label>}.
    """
    overlays = {label: changed_set(mp) for label, mp in named_manifests}
    order = [label for label, _ in named_manifests]
    by_key = {}
    for label in order:
        for key, meta in overlays[label].items():
            by_key.setdefault(key, []).append((label, meta))
    conflicts = []
    for (tid, iid), provs in by_key.items():
        if len(provs) > 1:
            name = next((m["name"] for _l, m in provs if m["name"]), None)
            conflicts.append({"tid": tid, "iid": iid, "name": name,
                              "providers": [l for l, _m in provs], "default": provs[0][0]})
    conflicts.sort(key=lambda c: (c["name"] or "~", c["tid"], c["iid"]))
    return {"overlays": overlays, "conflicts": conflicts}


def _type_of(name):
    """The qualified name's type prefix for a histogram ('Texture:Foo' -> 'Texture'); '?' if unknown."""
    if not name:
        return "?"
    return name.split(":", 1)[0] if ":" in name else name.split("/", 1)[0]


def summarize(manifest_path):
    """A human read of one overlay's changes: total changed records + a per-type histogram + sample names."""
    cs = changed_set(manifest_path)
    hist = {}
    for _k, m in cs.items():
        hist.setdefault(_type_of(m["name"]), []).append(m["name"])
    return {"changed": len(cs), "by_type": {t: len(v) for t, v in sorted(hist.items(),
            key=lambda kv: -len(kv[1]))}, "samples": {t: sorted(n for n in v if n)[:4]
            for t, v in hist.items()}}


if __name__ == "__main__":
    import argparse
    import json
    ap = argparse.ArgumentParser(description="Diff sparse overlays / summarize what one changes.")
    ap.add_argument("manifests", nargs="+", help="label=path/to/<stream>.manifest  (1 => summary; 2+ => diff)")
    a = ap.parse_args()
    pairs = []
    for spec in a.manifests:
        label, _, path = spec.partition("=")
        if not path:
            label, path = os.path.basename(os.path.dirname(label)) or "overlay", label
        pairs.append((label, path))
    if len(pairs) == 1:
        s = summarize(pairs[0][1])
        print(f"{pairs[0][0]}: {s['changed']} changed records")
        for t, n in s["by_type"].items():
            ex = ", ".join(s["samples"].get(t, [])[:3])
            print(f"  {n:6}  {t:28} {ex}")
    else:
        d = diff_overlays(pairs)
        for label, cs in d["overlays"].items():
            print(f"{label}: {len(cs)} changed records")
        print(f"\nconflicts (same record changed by >1 overlay): {len(d['conflicts'])}")
        for c in d["conflicts"][:40]:
            label = c["name"] or f"0x{c['tid']:08x}:0x{c['iid']:08x}"
            print(f"  {label}  providers={c['providers']}  default={c['default']}")
