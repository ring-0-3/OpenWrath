#!/usr/bin/env python3
# Surgically INSERT one NEW asset into a KW v5 LINKED stream (manifest+bin+relo+imp) — the capability a
# mod needs to ship a brand-new weapon / projectile / unit, not just tweak an existing one. Pure append:
# every existing entry keeps its offsets and bytes, so the stream round-trips byte-identical except for
# the added asset.
#
# Thin CLI wrapper over linked_stream.py, the SINGLE source of the manifest/bin/relo/imp format
# (invariant 3) — shared with splice_asset.py and the batched build splice (linked_stream.apply_many).
#
# usage: insert_asset.py <stream_dir> <new.asset> <new_manifest> <out_dir> <stream_name> [source_label]
#        [--type-hash HEX]
# --type-hash: write this TypeHash into the new entry instead of the compiled asset's own — used to ADOPT
#   a target stream's schema fingerprint when it drifted from our compiler's for this type (the engine
#   demands one hash per type across a stream; see docs/findings/0010). Sound only if the on-disk layout
#   is identical and solely the fingerprint drifted — the caller judges that and verifies in-game.
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import linked_stream as L  # noqa: E402


def main():
    argv = sys.argv[1:]
    type_hash = None
    if "--type-hash" in argv:
        i = argv.index("--type-hash")
        type_hash = int(argv[i + 1], 16) & 0xffffffff
        del argv[i:i + 2]
    stream_dir, new_asset, new_mf, out_dir, stream = argv[0:5]
    source_label = argv[5] if len(argv) > 5 else None
    ls = L.LinkedStream.load(stream_dir, stream)
    ls.insert(L._rd(new_asset), L._rd(new_mf), source_label=source_label, type_hash=type_hash)
    ls.save(out_dir, stream)
    print(f"inserted -> {out_dir} (assets -> {len(ls.E)})")


main()
