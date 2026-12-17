#!/usr/bin/env python3
"""Tests for the merger wiring in build-local: `_resolve_build_overlay` (which overlay to assemble ONTO) and
`_resolve_conflicts` (per-record merge-conflict resolution).

CI-safe: a synthetic install (loose 4K-like overlay EARLIER in the SkuDef chain than a patch .big) + hand-built
manifests, in a tmpdir. No EA content, no compile. Covers the selection logic and the conflict/merge-plan logic
around the real compile step (which needs the EA toolchain and is exercised by the in-game gate, not here).

Runs with pytest if available, else as a plain script:  python3 modkit/tests/test_build_overlay_merge.py
"""
import argparse
import contextlib
import importlib.util
import io
import struct
import sys
from importlib.machinery import SourceFileLoader
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIB = HERE.parent / "lib"
PYTOOLS = HERE.parent.parent / "pytools"
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(PYTOOLS))
import pack_big  # noqa: E402

_cli = None


def cli():
    global _cli
    if _cli is None:
        loader = SourceFileLoader("openwrath_cli", str(HERE.parent / "openwrath"))
        spec = importlib.util.spec_from_loader("openwrath_cli", loader)
        _cli = importlib.util.module_from_spec(spec)
        loader.exec_module(_cli)
    return _cli


@contextlib.contextmanager
def _muted():
    with contextlib.redirect_stdout(io.StringIO()):
        yield


EXTS = ("manifest", "bin", "relo", "imp")


def _mk_manifest(path: Path, entries):
    """Minimal v5 linked manifest. entries: [(tid, iid, name_or_None, inst_size)]."""
    name_blob = b""
    noffs = []
    for (_t, _i, name, _n) in entries:
        if name is None:
            noffs.append(-1)
        else:
            noffs.append(len(name_blob)); name_blob += name.encode() + b"\x00"
    hdr = [0] * 11
    hdr[2] = len(entries); hdr[9] = len(name_blob)
    out = b"\x00\x01\x05\x00" + struct.pack("<11I", *hdr)
    for (tid, iid, _n, inst), noff in zip(entries, noffs):
        out += struct.pack("<11i", tid, iid, 0, 0, 0, 0, noff, -1, inst, 0, 0)
    path.write_bytes(out + name_blob)


def _install(tmp: Path):
    """master SkuDef -> add-config A (loose overlay, capital names) then B (add-big patch.big)."""
    gi = tmp / "game"; (gi / "A" / "overlay" / "data").mkdir(parents=True)
    (gi / "B").mkdir()
    (gi / "master_1.3.SkuDef").write_text("set-exe x\nadd-config A\\config.txt\nadd-config B\\config.txt\n")
    (gi / "A" / "config.txt").write_text("add-search-path overlay/\n")
    for ext in EXTS:                                              # loose 4K-like overlay (CAPITAL, as the 4K ships)
        (gi / "A" / "overlay" / "data" / f"Static_mod.{ext}").write_bytes(b"FOURK:" + ext.encode())
    (gi / "A" / "overlay" / "data" / "Static.version").write_bytes(b"_mod\n")
    pack_big.pack(str(gi / "B" / "patch.big"),
                  [(f"data\\static_mod.{ext}", b"PATCH:" + ext.encode()) for ext in EXTS]
                  + [("data\\static.version", b"_mod\n")])
    cfg = {"game_install": str(gi), "install_skudef": str(gi / "master_1.3.SkuDef"), "mods_dir": str(tmp / "mods")}
    return gi, cfg


def _args(**kw):
    base = dict(onto=None, no_merge=False, merge_plan=None)
    base.update(kw)
    return argparse.Namespace(**base)


def test_default_merges_onto_live_loose_overlay(tmp_path):
    gi, cfg = _install(tmp_path)
    work = tmp_path / "w"; work.mkdir()
    with _muted():
        ov = cli()._resolve_build_overlay(cfg, "static_mod", work, [], _args())
    assert ov["is_community"] is True and "community" in ov["label"]
    assert ov["key_path"] == str((gi / "A" / "overlay" / "data" / "Static_mod.manifest").resolve())
    chain = tmp_path / "chain"; chain.mkdir()
    ov["extract"](chain)
    assert (chain / "static_mod.bin").read_bytes() == b"FOURK:bin"   # pulled the LOOSE 4K overlay, normalized name


def test_no_merge_uses_legacy_big(tmp_path):
    gi, cfg = _install(tmp_path)
    work = tmp_path / "w"; work.mkdir()
    with _muted():
        ov = cli()._resolve_build_overlay(cfg, "static_mod", work, [], _args(no_merge=True))
    assert ov["is_community"] is False and ov["label"] == "patch.big"
    assert ov["key_path"] == str((gi / "B" / "patch.big").resolve())
    chain = tmp_path / "chain"; chain.mkdir()
    ov["extract"](chain)
    assert (chain / "static_mod.bin").read_bytes() == b"PATCH:bin"


def test_onto_forces_explicit_loose_dir(tmp_path):
    gi, cfg = _install(tmp_path)
    work = tmp_path / "w"; work.mkdir()
    with _muted():
        ov = cli()._resolve_build_overlay(cfg, "static_mod", work, [], _args(onto=str(gi / "A" / "overlay")))
    assert ov["is_community"] is True
    chain = tmp_path / "chain"; chain.mkdir(); ov["extract"](chain)
    assert (chain / "static_mod.bin").read_bytes() == b"FOURK:bin"


def test_onto_forces_explicit_big(tmp_path):
    gi, cfg = _install(tmp_path)
    work = tmp_path / "w"; work.mkdir()
    with _muted():
        ov = cli()._resolve_build_overlay(cfg, "static_mod", work, [], _args(onto=str(gi / "B" / "patch.big")))
    chain = tmp_path / "chain"; chain.mkdir(); ov["extract"](chain)
    assert (chain / "static_mod.bin").read_bytes() == b"PATCH:bin"


def test_conflict_default_user_wins_and_writes_template(tmp_path):
    om = tmp_path / "overlay.manifest"
    _mk_manifest(om, [(1, 1, "GameObject:Shared", 100), (2, 2, "Texture:Foo", 100)])
    proj = tmp_path / "proj"; proj.mkdir()
    plan = proj / "merge-plan.txt"
    replace = [(1, 1, None, None), (3, 3, None, None)]       # user edits (1,1)=conflict and (3,3)=clean
    with _muted():
        out = cli()._resolve_conflicts(replace, replace, om, "4K", plan, proj)
    assert out == replace                                    # default: your mod wins all -> nothing dropped
    assert plan.exists() and "GameObject:Shared" in plan.read_text()  # template lists the conflict


def test_merge_plan_defers_chosen_record_to_overlay(tmp_path):
    om = tmp_path / "overlay.manifest"
    _mk_manifest(om, [(1, 1, "GameObject:Shared", 100)])
    proj = tmp_path / "proj"; proj.mkdir()
    plan = proj / "merge-plan.txt"
    plan.write_text("GameObject:Shared\n")                   # let the overlay win this record
    replace = [(1, 1, None, None), (3, 3, None, None)]
    with _muted():
        out = cli()._resolve_conflicts(replace, replace, om, "4K", plan, proj)
    assert out == [(3, 3, None, None)]                       # the conflicting (1,1) was deferred to the overlay


def test_merge_plan_accepts_tid_iid_token(tmp_path):
    om = tmp_path / "overlay.manifest"
    _mk_manifest(om, [(0x0A, 0x0B, None, 100)])              # unnamed record -> addressed by tid:iid
    proj = tmp_path / "proj"; proj.mkdir()
    plan = proj / "merge-plan.txt"
    plan.write_text("0000000a:0000000b\n")
    replace = [(0x0A, 0x0B, None, None)]
    with _muted():
        out = cli()._resolve_conflicts(replace, replace, om, "4K", plan, proj)
    assert out == []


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
