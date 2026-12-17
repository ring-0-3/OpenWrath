#!/usr/bin/env python3
"""Resolve the engine's stream VFS chain from the live master SkuDef — the multi-mod MERGER foundation.

The engine builds one virtual filesystem by executing the master `.SkuDef` top-to-bottom: `add-config <file>`
recurses into another config, `add-big <name>` mounts a BIG, `add-search-path <dir>` mounts a loose folder.
Paths are rooted at the INCLUDING config file's OWN directory (verified on a retail install:
`add-search-path 4KTextureMod/` inside `4KMod/config.txt` -> `4KMod/4KTextureMod/`). A same-path asset resolves
FIRST-in-chain-wins (finding 0056), so the FIRST mount that provides a `<family>_mod` overlay stream is the LIVE
top overlay the engine loads.

`build-local`/`bake` must assemble ONTO that live overlay so its result carries that overlay's content (e.g. a
community 4K addon's textures) PLUS the user's edits (finding 0056 UPDATE; docs/design/multi-mod-merger.md). The
CLI's existing big-only scan (`_install_overlay_stream`) misses a loose `add-search-path` overlay like the 4K;
this module closes that gap — it sees loose and BIG overlays the same way the engine does.

Read-only. stdlib + bigextract only. `STREAM_EXTS` mirrors `openwrath._STREAM_EXTS` (a format constant; the
CLI/test asserts they stay equal — invariant 3). See docs/design/multi-mod-merger.md.
"""
import os
import re
from pathlib import Path

STREAM_EXTS = ("manifest", "bin", "relo", "imp")   # a complete linked-stream set (== openwrath._STREAM_EXTS)


def _token(line: str) -> str:
    """The argument of a directive line (`add-config 4KMod\\config.txt` -> `4KMod\\config.txt`), or ''."""
    parts = line.strip().split(None, 1)
    return parts[1].strip().strip('"') if len(parts) == 2 else ""


def _host_of(token: str, base: Path, mods_dir=None):
    """Map a SkuDef path token to a host Path, rooted at `base` (the including config's own dir). Handles `\\`
    separators and a Proton-prefix absolute `C:\\users\\steamuser\\Documents\\...\\Mods\\<...>` by re-rooting at
    `mods_dir`. Returns None for an absolute / pseudo-root we can't map (e.g. `big:`)."""
    t = token.replace("\\", "/").strip()
    if not t:
        return None
    low = t.lower()
    if "/mods/" in low and mods_dir:                       # a .../Documents/<docs>/Mods/<...> absolute path
        after = t[low.index("/mods/") + len("/mods/"):]
        return Path(mods_dir) / after
    head = t.split("/", 1)[0]
    if ":" in head:                                        # `C:`, `big:`, any drive/pseudo-root we don't map
        return None
    return base / t


def chain_mounts(skudef_path, mods_dir=None):
    """Walk the master SkuDef the way the engine builds its VFS. Returns an ORDERED list of (kind, Path),
    kind in {'big','search'}, earliest-first (= highest precedence, first-wins). `add-config` recurses
    depth-first in line order; cycle-guarded on resolved path. Read-only."""
    sk = Path(skudef_path)
    if not sk.exists():
        return []
    mounts = []
    seen = set()

    def walk(cfgfile: Path):
        try:
            rc = cfgfile.resolve()
        except OSError:
            return
        if rc in seen:
            return
        seen.add(rc)
        try:
            lines = cfgfile.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return
        base = cfgfile.parent
        for raw in lines:
            low = raw.strip().lower()
            if low.startswith("add-config"):
                p = _host_of(_token(raw), base, mods_dir)
                if p is not None and p.is_file():
                    walk(p)
            elif low.startswith("add-big"):
                p = _host_of(_token(raw), base, mods_dir)
                if p is not None:
                    mounts.append(("big", p))
            elif low.startswith("add-search-path"):
                p = _host_of(_token(raw), base, mods_dir)
                if p is not None:
                    mounts.append(("search", p))

    walk(sk)
    return mounts


def _ci_find(directory, name: str):
    """Case-insensitive file lookup (the 4K ships `Static_mod.*`; the SDK ships `static_mod.*`)."""
    d = Path(directory)
    if not d.is_dir():
        return None
    low = name.lower()
    for child in d.iterdir():
        if child.is_file() and child.name.lower() == low:
            return child
    return None


def _within(path, root) -> bool:
    try:
        Path(path).resolve().relative_to(Path(root).resolve())
        return True
    except (ValueError, OSError):
        return False


def _big_archived(big_path):
    """{basename_lower: exact-archived-name} for a BIG, or None if unreadable. Reuses bigextract (invariant 3)."""
    try:
        import bigextract
    except ImportError:
        import sys
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import bigextract
    try:
        ents = bigextract.entries(str(big_path))
    except Exception:
        return None
    return {nm.replace("\\", "/").split("/")[-1].lower(): nm for nm, _o, _s in ents}


def resolve_live_overlay(skudef_path, stream, mods_dir=None, exclude_dirs=()):
    """The LIVE top overlay the engine loads for `stream` (e.g. 'static_mod'): the FIRST mount in SkuDef order
    that provides a complete `<stream>.{manifest,bin,relo,imp}` set — a loose `add-search-path` dir OR a `.big`.
    This is what `build-local` must assemble ONTO. `exclude_dirs`: host dirs to skip (never treat the mod being
    built as its own base). Returns a dict or None:
      search -> {'kind':'search','source':<dir>,'data_dir':<dir>/data,'files':{ext:Path}}
      big    -> {'kind':'big','source':<big>,'big':Path,'archived':{base_lower:exact_name}}
    Read-only.
    """
    excl = [Path(e) for e in exclude_dirs]
    for kind, path in chain_mounts(skudef_path, mods_dir):
        if any(_within(path, e) for e in excl):
            continue
        if kind == "search":
            data = Path(path) / "data"
            files = {ext: _ci_find(data, f"{stream}.{ext}") for ext in STREAM_EXTS}
            if all(files[ext] is not None for ext in STREAM_EXTS):
                return {"kind": "search", "source": str(path), "data_dir": str(data), "files": files}
        else:  # big
            if not Path(path).is_file():
                continue
            archived = _big_archived(path)
            if archived and all(f"{stream}.{ext}" in archived for ext in STREAM_EXTS):
                return {"kind": "big", "source": str(path), "big": Path(path), "archived": archived}
    return None


if __name__ == "__main__":   # tiny CLI: print the resolved live overlay for a family
    import argparse
    import json
    ap = argparse.ArgumentParser(description="Resolve the live top overlay for a stream from a master SkuDef.")
    ap.add_argument("skudef")
    ap.add_argument("stream", nargs="?", default="static_mod")
    ap.add_argument("--mods-dir", default=None)
    a = ap.parse_args()
    print("chain mounts (first-wins):")
    for kind, p in chain_mounts(a.skudef, a.mods_dir):
        print(f"  {kind:7} {p}")
    r = resolve_live_overlay(a.skudef, a.stream, a.mods_dir)
    print(f"\nlive '{a.stream}' overlay: " + (json.dumps({k: (str(v) if not isinstance(v, dict) else
          {kk: str(vv) for kk, vv in v.items()}) for k, v in r.items() if k != 'archived'}, indent=2)
          if r else "none"))
