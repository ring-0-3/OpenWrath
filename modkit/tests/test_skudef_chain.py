#!/usr/bin/env python3
"""Tests for the multi-mod merger's chain resolver (modkit/lib/skudef_chain.py).

CI-safe: ONLY synthetic fixtures (a fake game-install tree + hand-built tiny BIGs in a tmpdir). No EA/game
content, no real install. Models the real retail scenario (finding 0056): a loose `add-search-path` overlay (the
4K addon) sits EARLIER in the SkuDef chain than a later `add-big` overlay (the patch), so the loose one is the
LIVE top overlay by first-wins — the thing `build-local` must assemble onto.

Runs with pytest if available, else as a plain script:  python3 modkit/tests/test_skudef_chain.py
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIB = HERE.parent / "lib"
PYTOOLS = HERE.parent.parent / "pytools"
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(PYTOOLS))

import skudef_chain  # noqa: E402
import pack_big      # noqa: E402

EXTS = skudef_chain.STREAM_EXTS


def _write(p: Path, data=b""):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data if isinstance(data, bytes) else data.encode())


def _loose_overlay(dir_: Path, stream: str, tag: bytes, caps=False):
    """Make a loose overlay: <dir>/data/<Stream>.{manifest,bin,relo,imp}. `caps` mimics the 4K's `Static_mod.*`."""
    name = stream.capitalize() if caps else stream
    for ext in EXTS:
        _write(dir_ / "data" / f"{name}.{ext}", tag + b":" + ext.encode())


def _big_overlay(path: Path, stream: str, tag: bytes):
    """Make a BIG carrying data\\<stream>.{manifest,bin,relo,imp} with `tag` bytes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    pack_big.pack(str(path), [(f"data\\{stream}.{ext}", tag + b":" + ext.encode()) for ext in EXTS])


def _install(tmp: Path):
    """A synthetic install: master SkuDef -> add-config A (loose 4K-like overlay, caps) then B (big patch)."""
    gi = tmp / "game"
    gi.mkdir(parents=True, exist_ok=True)
    (gi / "master_1.3.SkuDef").write_text(
        "set-exe foo\nadd-config A\\config.txt\nadd-config B\\config.txt\nadd-search-path big:\n")
    (gi / "A").mkdir()
    (gi / "A" / "config.txt").write_text("add-search-path overlay/\nadd-search-path tgaoverride/\n")
    _loose_overlay(gi / "A" / "overlay", "static_mod", b"FOURK", caps=True)   # the 4K-like loose overlay (capital)
    (gi / "B").mkdir()
    (gi / "B" / "config.txt").write_text("add-big patch.big\n")
    _big_overlay(gi / "B" / "patch.big", "static_mod", b"PATCH")             # a later big overlay (shadowed)
    return gi, gi / "master_1.3.SkuDef"


def test_loose_overlay_wins_over_later_big(tmp_path):
    """First-in-chain wins: the loose 4K-like overlay (config A) beats the later big overlay (config B)."""
    gi, sk = _install(tmp_path)
    r = skudef_chain.resolve_live_overlay(sk, "static_mod")
    assert r is not None and r["kind"] == "search", r
    assert Path(r["source"]) == gi / "A" / "overlay"
    # case-insensitive: it found the CAPITAL `Static_mod.*` the 4K ships
    assert r["files"]["bin"].name == "Static_mod.bin"
    assert r["files"]["bin"].read_bytes().startswith(b"FOURK")


def test_chain_mount_order(tmp_path):
    """Mounts come back in true engine order: A's search-paths, then B's big, then the master's `big:` (skipped)."""
    gi, sk = _install(tmp_path)
    mounts = skudef_chain.chain_mounts(sk)
    kinds = [k for k, _ in mounts]
    paths = [Path(p).name for _, p in mounts]
    assert kinds == ["search", "search", "big"], mounts         # `add-search-path big:` is a pseudo-root -> dropped
    assert paths == ["overlay", "tgaoverride", "patch.big"], mounts


def test_exclude_dirs_skips_the_mod_being_built(tmp_path):
    """Excluding config A's tree makes the resolver fall through to the later big overlay (config B)."""
    gi, sk = _install(tmp_path)
    r = skudef_chain.resolve_live_overlay(sk, "static_mod", exclude_dirs=[gi / "A"])
    assert r is not None and r["kind"] == "big", r
    assert Path(r["source"]) == gi / "B" / "patch.big"
    assert r["archived"]["static_mod.bin"] == "data\\static_mod.bin"


def test_big_only_chain_resolves_the_big(tmp_path):
    """With no loose overlay, a big overlay is resolved (the pre-4K/base-patch situation)."""
    gi = tmp_path / "g"
    gi.mkdir()
    (gi / "master_1.3.SkuDef").write_text("add-config P\\config.txt\n")
    (gi / "P").mkdir()
    (gi / "P" / "config.txt").write_text("add-big tex.big\n")
    _big_overlay(gi / "P" / "tex.big", "static_mod", b"ONLY")
    r = skudef_chain.resolve_live_overlay(gi / "master_1.3.SkuDef", "static_mod")
    assert r is not None and r["kind"] == "big" and Path(r["source"]).name == "tex.big"


def test_proton_mods_absolute_is_rerooted(tmp_path):
    """A `C:\\users\\steamuser\\Documents\\<docs>\\Mods\\<mod>\\<mod>.skudef` add-config re-roots at mods_dir
    and recurses — so an active user mod's own mounts are seen (and can be excluded)."""
    gi = tmp_path / "g"
    gi.mkdir()
    mods = tmp_path / "prefix" / "Documents" / "KW" / "Mods"
    mymod = mods / "mymod"
    mymod.mkdir(parents=True)
    (mymod / "mymod.skudef").write_text("add-big mymod.big\n")
    _big_overlay(mymod / "mymod.big", "static_mod", b"USER")
    (gi / "master_1.3.SkuDef").write_text(
        "add-config C:\\users\\steamuser\\Documents\\KW\\Mods\\mymod\\mymod.skudef\n")
    mounts = skudef_chain.chain_mounts(gi / "master_1.3.SkuDef", mods_dir=str(mods))
    assert [Path(p).name for _, p in mounts] == ["mymod.big"], mounts
    # and excluding the mod's own dir yields no overlay (it was the only provider)
    r = skudef_chain.resolve_live_overlay(gi / "master_1.3.SkuDef", "static_mod",
                                          mods_dir=str(mods), exclude_dirs=[mymod])
    assert r is None


def test_stream_exts_match_cli():
    """Drift guard (invariant 3): the format constant must equal the CLI's `_STREAM_EXTS`."""
    from importlib.machinery import SourceFileLoader
    import importlib.util
    cli_path = HERE.parent / "openwrath"
    loader = SourceFileLoader("openwrath_cli", str(cli_path))
    spec = importlib.util.spec_from_loader("openwrath_cli", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    assert tuple(mod._STREAM_EXTS) == tuple(skudef_chain.STREAM_EXTS)


if __name__ == "__main__":
    import tempfile
    import traceback
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    passed = 0
    for t in tests:
        with tempfile.TemporaryDirectory() as td:
            try:
                import inspect
                if "tmp_path" in inspect.signature(t).parameters:
                    t(Path(td))
                else:
                    t()
                print(f"  PASS {t.__name__}")
                passed += 1
            except Exception:
                print(f"  FAIL {t.__name__}")
                traceback.print_exc()
    print(f"\n{passed}/{len(tests)} passed")
    sys.exit(0 if passed == len(tests) else 1)
