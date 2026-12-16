#!/usr/bin/env python3
# Surgically REPLACE one asset in a KW v5 LINKED stream (manifest+bin+relo+imp) with a freshly-compiled
# per-asset .asset (+ its AssetReferences from that compile's manifest).
#
# Thin CLI wrapper over linked_stream.py, which is the SINGLE source of the manifest/bin/relo/imp format
# (invariant 3) — shared with insert_asset.py and with the batched build splice (linked_stream.apply_many).
#
# usage: splice_asset.py <si_dir> <new.asset> <new_manifest> <out_dir> <TypeId_hex> <InstanceId_hex>
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import linked_stream as L  # noqa: E402


def main():
    si_dir, new_asset, new_mf, out_dir, tid_hex, iid_hex = sys.argv[1:7]
    tid, iid = int(tid_hex, 16), int(iid_hex, 16)
    ls = L.LinkedStream.load(si_dir, "static_mod")
    z = ls.replace(tid, iid, L._rd(new_asset), L._rd(new_mf))
    ls.save(out_dir, "static_mod")
    print(f"spliced {tid:08x}:{iid:08x} at index {z} -> {out_dir}")


main()
