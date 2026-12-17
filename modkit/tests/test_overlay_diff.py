#!/usr/bin/env python3
"""Tests for the merger's diff layer (modkit/lib/overlay_diff.py) + the SSOT manifest reader
(linked_stream.manifest_entries).

CI-safe: builds minimal real v5 linked manifests by hand in a tmpdir (no EA content). Models the merge-conflict
model of finding 0056 / docs/design/multi-mod-merger.md: a sparse overlay's changed-set = its real-data entries;
a conflict = the same (TypeId, InstanceId) changed by two overlays.

Runs with pytest if available, else as a plain script:  python3 modkit/tests/test_overlay_diff.py
"""
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIB = HERE.parent / "lib"
sys.path.insert(0, str(LIB))

import linked_stream   # noqa: E402
import overlay_diff    # noqa: E402

_EO, _ES = 48, 44


def _mk_manifest(path: Path, entries):
    """Build a minimal v5 linked manifest. entries: [(tid, iid, name_or_None, inst_size)]. Only the fields the
    readers use are populated (refs/relo/imp/src empty); AssetNameBuf holds the NUL-terminated names."""
    name_blob = b""
    noffs = []
    for (_t, _i, name, _n) in entries:
        if name is None:
            noffs.append(-1)
        else:
            noffs.append(len(name_blob))
            name_blob += name.encode("latin1") + b"\x00"
    ac = len(entries)
    hdr = [0] * 11
    hdr[2] = ac                 # asset count
    hdr[7] = 0                  # AssetRefBuf size
    hdr[8] = 0                  # RefManNameBuf size
    hdr[9] = len(name_blob)     # AssetNameBuf size
    hdr[10] = 0                 # SrcNameBuf size
    out = b"\x00\x01\x05\x00" + struct.pack("<11I", *hdr)
    for (tid, iid, _name, inst), noff in zip(entries, noffs):
        out += struct.pack("<11i", tid, iid, 0, 0, 0, 0, noff, -1, inst, 0, 0)
    out += name_blob
    path.write_bytes(out)


def test_manifest_entries_reads_names_and_sizes(tmp_path):
    m = tmp_path / "a.manifest"
    _mk_manifest(m, [(10, 1, "Texture:NODfoo", 2048), (20, 2, None, 0), (30, 3, "Weapon:bar", 64)])
    es = linked_stream.manifest_entries(m)
    assert [(e["tid"], e["iid"], e["name"], e["inst"]) for e in es] == [
        (10, 1, "Texture:NODfoo", 2048), (20, 2, None, 0), (30, 3, "Weapon:bar", 64)]


def test_changed_set_excludes_deferred(tmp_path):
    """Only real-data (inst>0) entries are 'changes'; zero-size deferred entries are not."""
    m = tmp_path / "a.manifest"
    _mk_manifest(m, [(10, 1, "A", 100), (20, 2, "B", 0), (30, 3, "C", 5)])
    cs = overlay_diff.changed_set(m)
    assert set(cs.keys()) == {(10, 1), (30, 3)}
    assert cs[(10, 1)]["name"] == "A" and cs[(10, 1)]["inst"] == 100


def test_diff_detects_conflict_and_default_winner(tmp_path):
    """Two overlays that both carry real data for (2,2) conflict; the first-listed overlay is the default."""
    a = tmp_path / "a.manifest"
    b = tmp_path / "b.manifest"
    _mk_manifest(a, [(1, 1, "unitX", 100), (2, 2, "shared", 100)])          # 4K-like: edits unitX + shared
    _mk_manifest(b, [(2, 2, "shared", 200), (3, 3, "newunit", 200)])        # mod: edits shared + adds newunit
    d = overlay_diff.diff_overlays([("fourk", a), ("mymod", b)])
    assert len(d["conflicts"]) == 1
    c = d["conflicts"][0]
    assert (c["tid"], c["iid"]) == (2, 2) and c["name"] == "shared"
    assert c["providers"] == ["fourk", "mymod"] and c["default"] == "fourk"
    # non-conflicting changes are present in each overlay's set
    assert (1, 1) in d["overlays"]["fourk"] and (3, 3) in d["overlays"]["mymod"]


def test_no_conflict_when_disjoint(tmp_path):
    """The 4K-textures + new-unit case: disjoint changes => zero conflicts => auto-merges."""
    a = tmp_path / "a.manifest"
    b = tmp_path / "b.manifest"
    _mk_manifest(a, [(1, 1, "tex1", 100), (1, 2, "tex2", 100)])
    _mk_manifest(b, [(9, 9, "strider", 100)])
    d = overlay_diff.diff_overlays([("fourk", a), ("strider", b)])
    assert d["conflicts"] == []


def test_summarize_histogram(tmp_path):
    m = tmp_path / "a.manifest"
    _mk_manifest(m, [(1, 1, "Texture:x", 10), (1, 2, "Texture:y", 10), (2, 3, "Weapon:z", 10), (3, 4, None, 0)])
    s = overlay_diff.summarize(m)
    assert s["changed"] == 3                       # the deferred (3,4) is excluded
    assert s["by_type"]["Texture"] == 2 and s["by_type"]["Weapon"] == 1


if __name__ == "__main__":
    import inspect
    import tempfile
    import traceback
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    passed = 0
    for t in tests:
        with tempfile.TemporaryDirectory() as td:
            try:
                t(Path(td)) if "tmp_path" in inspect.signature(t).parameters else t()
                print(f"  PASS {t.__name__}")
                passed += 1
            except Exception:
                print(f"  FAIL {t.__name__}")
                traceback.print_exc()
    print(f"\n{passed}/{len(tests)} passed")
    sys.exit(0 if passed == len(tests) else 1)
