#!/usr/bin/env python3
"""Tests for the openwrath modkit CLI.

CI-safe: uses ONLY synthetic fixtures (fake directory trees + hand-built byte blobs in a tmpdir).
No EA/game content, no real install, no machine-specific path. Where a real end-to-end check would
need the EA SDK / game data (the .NET compiler, a real .big), we test the LOGIC AROUND that step
and say so in the test docstring.

Runs with pytest if available, else as a plain script:  python3 modkit/tests/test_openwrath.py
(The CLI file is named `openwrath` with no .py extension, so it is loaded by path via importlib.)
"""
import argparse
import contextlib
import importlib.util
import io
import os
import re
import struct
import sys
import tempfile
from pathlib import Path


@contextlib.contextmanager
def _muted():
    """Silence a command's stdout chatter so the test log stays readable."""
    with contextlib.redirect_stdout(io.StringIO()):
        yield

HERE = Path(__file__).resolve().parent
OPENWRATH = HERE.parent / "openwrath"


def _load_module():
    # The CLI file has no .py extension, so give importlib an explicit source loader.
    from importlib.machinery import SourceFileLoader
    loader = SourceFileLoader("openwrath_cli", str(OPENWRATH))
    spec = importlib.util.spec_from_loader("openwrath_cli", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


ow = _load_module()

# Game facts (mirror the CLI constants so fixtures build the paths detection expects).
GAME_DIR_NAME = ow.GAME_DIR_NAME
WINE_DOCS_NAME = ow.WINE_DOCS_NAME


# --- tiny env sandbox --------------------------------------------------------------------
class Sandbox:
    """A tmp HOME + redirected config/XDG + overridable WSL mount, restored on exit."""

    def __init__(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="openwrath-test-"))
        self.home = self.tmp / "home"
        self.home.mkdir(parents=True)
        self._saved_env = {k: os.environ.get(k) for k in
                           ("HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME")}
        self._saved_attr = {k: getattr(ow, k) for k in ("CONFIG_PATH", "WSL_MNT", "is_wsl")}
        os.environ["HOME"] = str(self.home)
        os.environ["XDG_CONFIG_HOME"] = str(self.tmp / "config")
        os.environ["XDG_DATA_HOME"] = str(self.tmp / "data")
        os.environ["XDG_CACHE_HOME"] = str(self.tmp / "cache")
        # CONFIG_PATH is computed at import time; redirect it to this sandbox.
        ow.CONFIG_PATH = self.tmp / "config" / "openwrath" / "config.toml"
        ow.is_wsl = lambda: False            # default: native Linux; WSL tests opt in

    def set_wsl(self, mnt: Path):
        ow.is_wsl = lambda: True
        ow.WSL_MNT = mnt

    def close(self):
        for k, v in self._saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        for k, v in self._saved_attr.items():
            setattr(ow, k, v)
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)


# --- fixture builders --------------------------------------------------------------------
def make_native_steam(root: Path, *, with_mods=True) -> dict:
    """A fake native-Linux Steam/Proton layout: install + prefix + mods."""
    steam = root / ".local/share/Steam"
    install = steam / "steamapps/common" / GAME_DIR_NAME
    install.mkdir(parents=True)
    (install / "CNC3EP1.exe").write_text("stub")
    (install / "CNC3EP1_english_1.3.SkuDef").write_text("stub")
    pfx = steam / "steamapps/compatdata/24810/pfx"
    mods = pfx / "drive_c/users/steamuser/Documents" / WINE_DOCS_NAME / "Mods"
    if with_mods:
        mods.mkdir(parents=True)
    else:
        pfx.mkdir(parents=True)
    return {"steam": steam, "install": install, "pfx": pfx, "mods": mods}


def make_wsl_tree(mnt: Path, *, library_vdf=False) -> dict:
    """A fake WSL /mnt tree: Windows Steam + game + a Windows-user Mods dir. Optionally a
    libraryfolders.vdf that points the install onto another (translated) drive."""
    steam = mnt / "c/Program Files (x86)/Steam"
    steam.mkdir(parents=True)
    if library_vdf:
        # Install lives on D: -> /mnt/d. The .vdf stores a Windows path with escaped backslashes.
        (steam / "steamapps").mkdir(parents=True)
        (steam / "steamapps/libraryfolders.vdf").write_text(
            '"libraryfolders"\n{\n\t"0"\n\t{\n\t\t"path"\t\t"D:\\\\SteamLibrary"\n\t}\n}\n')
        install = mnt / "d/SteamLibrary/steamapps/common" / GAME_DIR_NAME
    else:
        install = steam / "steamapps/common" / GAME_DIR_NAME
    install.mkdir(parents=True)
    (install / "CNC3EP1.exe").write_text("stub")
    (install / "CNC3EP1_english_1.3.SkuDef").write_text("stub")
    mods = (mnt / "c/Users/Gamer/Documents" / WINE_DOCS_NAME / "Mods")
    mods.mkdir(parents=True)
    # Built-in accounts that must be skipped:
    (mnt / "c/Users/Public/Documents" / WINE_DOCS_NAME / "Mods").mkdir(parents=True)
    return {"steam": steam, "install": install, "mods": mods}


def make_byo_fixtures(root: Path) -> dict:
    """Fake bring-your-own material under a base dir, so init's auto-search finds it."""
    sdk = root / "kw-mod-sdk/KanesWrathXMLFiles"
    sdk.mkdir(parents=True)
    (sdk / "GlobalData").mkdir()
    (sdk / "GlobalData/Armor.xml").write_text(
        '<?xml version="1.0"?><AssetDeclaration/>')
    schema = root / "kw-mod-sdk/xsd/CnC3Types.xsd"
    schema.parent.mkdir(parents=True)
    schema.write_text('<?xml version="1.0"?><xs:schema/>')
    bm = root / "kw-mod-sdk/base-manifests"
    bm.mkdir(parents=True)
    (bm / "static_common_2.manifest").write_bytes(b"\x00" * 48)
    (bm / "global_common_2.manifest").write_bytes(b"\x00" * 48)
    sh = root / "kw-mod-sdk/StringHashes.xml"
    sh.write_text('<AssetDeclaration xmlns="uri:ea.com:eala:asset">'
                  '<StringHashTable id="TheStringTable">'
                  '<StringAndHash Hash="1" Text="Foo" /></StringHashTable></AssetDeclaration>')
    return {"sdk": sdk, "schema": schema, "base_manifests": bm, "stringhashes": sh}


# --- RefPack literal encoder (no compressor ships in lib/refpack.py; build a valid stream) ---
def refpack_encode_literal(data: bytes) -> bytes:
    """Encode `data` as a VALID RefPack stream using only literal runs + a terminator. Exercises
    the real lib/refpack.decompress against a byte-faithful stream (lib ships no compressor)."""
    out = bytearray([0x10, 0xFB])               # flags(no 0x80 -> 3-byte size), magic
    n = len(data)
    out += bytes([(n >> 16) & 0xFF, (n >> 8) & 0xFF, n & 0xFF])
    rem = n % 4
    bulk = n - rem
    i = 0
    while i < bulk:
        chunk = min(112, bulk - i)              # literal-run opcode max is 112 (ctrl<=0xFB)
        out.append(0xE0 | (((chunk - 4) // 4) & 0x1F))
        out += data[i:i + chunk]
        i += chunk
    out.append(0xFC | rem)                       # terminator carrying the last 0..3 bytes
    out += data[bulk:bulk + rem]
    return bytes(out)


def make_big(members: dict) -> bytes:
    """Build a minimal BIG4 archive (same layout bigextract/biglist read): members = {name: bytes}."""
    names = list(members)
    hdr = 16 + sum(8 + len(n.encode("latin1")) + 1 for n in names)
    table = bytearray()
    data = bytearray()
    for n in names:
        foff = hdr + len(data)
        payload = members[n]
        table += struct.pack(">II", foff, len(payload))
        table += n.encode("latin1") + b"\x00"
        data += payload
    out = bytearray(b"BIG4")
    out += struct.pack("<I", 16 + len(table) + len(data))   # archive size (LE)
    out += struct.pack(">I", len(names))                    # entry count (BE)
    out += struct.pack(">I", hdr)                           # header size (BE)
    out += table + data
    return bytes(out)


# --- tests -------------------------------------------------------------------------------
def test_config_roundtrip():
    sb = Sandbox()
    try:
        cfg = {"steam_root": "/x/steam", "sdk": "/x/sdk", "schema": "/x/CnC3Types.xsd"}
        ow.write_config(cfg)
        back = ow.read_config()
        assert back["steam_root"] == "/x/steam"
        assert back["sdk"] == "/x/sdk"
        assert back["schema"] == "/x/CnC3Types.xsd"
        # keys not set come back empty, never missing
        assert back.get("prefix", "") == ""
    finally:
        sb.close()


def test_setup_dry_run_plans_without_side_effects():
    """`openwrath setup --dry-run` prints the full zero->ready plan and runs NOTHING / writes no
    config — the safe preview a newcomer (and this test) can rely on. Pure orchestration: the plan
    echoes the exact sub-commands, honours the skip flags, and leaves no config behind. (The live
    flow shells out to init/fetch-sdk/... which need the real SDK + game; dry-run is the CI-safe
    slice that exercises the planning + flag-threading logic around that step.)"""
    sb = Sandbox()
    try:
        ns = argparse.Namespace(dry_run=True, no_build=True, with_xml=True,
                                skip_stringhashes=True, quick=False, skip_blender=True,
                                yes=False, non_interactive=False, verbose=False, no_progress=False)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = ow.cmd_setup(ns)
        out = buf.getvalue()
        assert rc == 0
        assert "dry run" in out and "no config is written" in out
        assert "[1/6] build toolchain : skip (--no-build)" in out   # --no-build honoured
        assert "openwrath init" in out
        assert "openwrath fetch-sdk --with-xml" in out              # --with-xml threaded through
        assert "openwrath extract-manifests" in out
        assert "skip (--quick/--skip-stringhashes)" in out          # step 5 skip honoured
        assert "skip (--skip-blender)" in out                       # step 6 skip honoured
        assert not ow.CONFIG_PATH.exists()                          # dry run touches nothing
    finally:
        sb.close()


def test_show_path_accessor():
    """`openwrath show --path KEY` is the single machine-readable config accessor the gates /
    dev-env.sh rely on (invariant 3). It must emit ONLY the value on stdout, and exit non-zero
    (never print a value) for an unknown or unset key."""
    sb = Sandbox()
    try:
        ow.write_config({"base_manifests": "/x/base-manifests", "sdk": "/x/sdk"})

        # a set key -> exactly its value on stdout, rc 0
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = ow.cmd_show(argparse.Namespace(path="base_manifests"))
        assert rc == 0
        assert buf.getvalue() == "/x/base-manifests\n"  # ONLY the value, no status column

        # an unset key -> rc 1, nothing on stdout
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = ow.cmd_show(argparse.Namespace(path="stringhashes"))
        assert rc == 1 and buf.getvalue() == ""

        # an unknown key -> rc 2, nothing on stdout
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = ow.cmd_show(argparse.Namespace(path="no_such_key"))
        assert rc == 2 and buf.getvalue() == ""

        # no --path -> the human table still prints (regression guard)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = ow.cmd_show(argparse.Namespace(path=None))
        assert rc == 0 and "base_manifests" in buf.getvalue() and "/x/base-manifests" in buf.getvalue()
    finally:
        sb.close()


def test_detect_native():
    sb = Sandbox()
    try:
        lay = make_native_steam(sb.home)
        root, install, prefix = ow.find_install_and_prefix()
        assert install == lay["install"], (install, lay["install"])
        assert prefix == lay["pfx"]
        assert ow.find_mods_dir(prefix) == lay["mods"]
        assert ow.find_install_skudef(install).name == "CNC3EP1_english_1.3.SkuDef"
    finally:
        sb.close()


def test_detect_wsl():
    sb = Sandbox()
    try:
        mnt = sb.tmp / "mnt"
        mnt.mkdir()
        lay = make_wsl_tree(mnt)
        sb.set_wsl(mnt)
        root, install, prefix = ow.find_install_and_prefix()
        assert install == lay["install"], (install, lay["install"])
        assert prefix is None                 # no Proton prefix on WSL
        assert ow.find_mods_dir_wsl() == lay["mods"]
    finally:
        sb.close()


def test_detect_wsl_libraryfolders_translation():
    sb = Sandbox()
    try:
        mnt = sb.tmp / "mnt"
        mnt.mkdir()
        lay = make_wsl_tree(mnt, library_vdf=True)
        sb.set_wsl(mnt)
        # The install lives on D:\SteamLibrary; detection must translate that to /mnt/d.
        root, install, prefix = ow.find_install_and_prefix()
        assert install == lay["install"], (install, lay["install"])
        assert str(install).startswith(str(mnt / "d"))
    finally:
        sb.close()


# --- projects_dir: standard, overridable mod-project location ----------------------------
# The default must be VISIBLE (in the user's home), per-OS, and overridable; `mod new` consumes it.
# The platform (sys.platform + is_wsl + %USERPROFILE%) is MOCKED so the contract is asserted, not
# "what this machine happens to print". Provenance = the pinned Decision-2/3 location contract.

@contextlib.contextmanager
def _platform(platform, *, wsl=False, userprofile=None):
    """Mock exactly the OS signals default_projects_dir reads, restored on exit."""
    saved_plat, saved_wsl = ow.sys.platform, ow.is_wsl
    saved_up = os.environ.get("USERPROFILE")
    ow.sys.platform = platform
    ow.is_wsl = (lambda: True) if wsl else (lambda: False)
    if userprofile is not None:
        os.environ["USERPROFILE"] = userprofile
    try:
        yield
    finally:
        ow.sys.platform = saved_plat
        ow.is_wsl = saved_wsl
        if saved_up is None:
            os.environ.pop("USERPROFILE", None)
        else:
            os.environ["USERPROFILE"] = saved_up


def test_projects_dir_default_is_visible_per_platform():
    """Gate 1: the default resolves to a VISIBLE per-OS home path and is NEVER hidden under
    .config/.local/.cache. Linux/macOS/WSL -> ~/OpenWrath/projects; native Windows ->
    %USERPROFILE%\\Documents\\OpenWrath\\projects."""
    sb = Sandbox()
    try:
        with _platform("linux"):
            assert ow.default_projects_dir() == sb.home / "OpenWrath" / "projects"
        with _platform("darwin"):
            assert ow.default_projects_dir() == sb.home / "OpenWrath" / "projects"
        # WSL: a Linux platform flagged WSL still uses the Linux home (source is authored Linux-side).
        with _platform("linux", wsl=True):
            assert ow.default_projects_dir() == sb.home / "OpenWrath" / "projects"
        # native Windows: under Documents, rooted at %USERPROFILE%.
        up = str(sb.tmp / "winuser")
        with _platform("win32", userprofile=up):
            assert ow.default_projects_dir() == Path(up) / "Documents" / "OpenWrath" / "projects"
        # NEVER hidden, on any platform.
        for plat, kw in (("linux", {}), ("darwin", {}), ("linux", {"wsl": True}),
                         ("win32", {"userprofile": str(sb.tmp / "w")})):
            with _platform(plat, **kw):
                s = str(ow.default_projects_dir())
                assert "/.config" not in s and "/.local" not in s and "/.cache" not in s, s
    finally:
        sb.close()


def test_mod_new_no_path_uses_projects_dir():
    """Gate 2: `mod new` with NO path creates <projects_dir>/<name> with mod.toml + src/."""
    sb = Sandbox()
    try:
        with _platform("linux"):
            with _muted():
                rc = ow.cmd_mod_new(argparse.Namespace(
                    project=None, name="MyMod", target=None, stream="static_mod"))
            assert rc == 0
            proj = sb.home / "OpenWrath" / "projects" / "MyMod"
            assert (proj / "mod.toml").exists(), proj
            assert (proj / "src").is_dir()
            import tomllib
            spec = tomllib.loads((proj / "mod.toml").read_text())["mod"]
            assert spec["name"] == "MyMod" and spec["stream"] == "static_mod"
    finally:
        sb.close()


def test_mod_new_explicit_path_is_honored():
    """Gate 3 (negative control): an explicit path is used verbatim — the arg is NOT hijacked by the
    new default, so existing projects at arbitrary paths keep working."""
    sb = Sandbox()
    try:
        custom = sb.tmp / "somewhere" / "Custom"
        with _platform("linux"):
            with _muted():
                ow.cmd_mod_new(argparse.Namespace(
                    project=str(custom), name=None, target=None, stream="static_mod"))
        assert (custom / "mod.toml").exists()
        assert not (sb.home / "OpenWrath" / "projects" / "Custom").exists()   # did NOT use the default
    finally:
        sb.close()


def test_mod_new_no_path_no_name_errors_cleanly():
    """`mod new` with neither a path nor --name has no leaf to create — a clean SystemExit, not a crash."""
    sb = Sandbox()
    try:
        with _platform("linux"):
            try:
                with _muted():
                    ow.cmd_mod_new(argparse.Namespace(
                        project=None, name=None, target=None, stream="static_mod"))
                assert False, "expected SystemExit when neither path nor --name is given"
            except SystemExit as e:
                assert "--name" in str(e)
    finally:
        sb.close()


def test_projects_dir_backcompat_missing_key():
    """Gate 4: a config written WITHOUT a projects_dir value (an older config) still resolves the
    default at read time; an explicit config override wins."""
    sb = Sandbox()
    try:
        with _platform("linux"):
            # key entirely absent from the dict:
            assert ow.projects_dir({"steam_root": "/x"}) == sb.home / "OpenWrath" / "projects"
            # written config: the row is emitted empty (not missing), still resolves the default:
            ow.write_config({"steam_root": "/x"})
            cfg = ow.read_config()
            assert cfg.get("projects_dir", "") == ""
            assert ow.projects_dir(cfg) == sb.home / "OpenWrath" / "projects"
            # an explicit override wins over the default:
            assert ow.projects_dir({"projects_dir": "/my/place"}) == Path("/my/place")
    finally:
        sb.close()


def test_init_non_interactive():
    sb = Sandbox()
    try:
        make_native_steam(sb.home)
        byo = make_byo_fixtures(sb.home)
        with _muted():
            rc = ow.cmd_init(argparse.Namespace(non_interactive=True, yes=False))
        assert rc == 0
        cfg = ow.read_config()
        assert cfg["game_install"].endswith(GAME_DIR_NAME)
        assert cfg["mods_dir"].endswith("Mods")
        assert cfg["sdk"] == str(byo["sdk"])
        assert cfg["base_manifests"] == str(byo["base_manifests"])
        assert cfg["stringhashes"] == str(byo["stringhashes"])
        # schema may come from the fixture OR (via probe_byo) the repo's own schemas/ tree;
        # either way it must be a valid, on-disk CnC3Types.xsd.
        assert cfg["schema"].endswith("CnC3Types.xsd") and Path(cfg["schema"]).exists()
    finally:
        sb.close()


def test_init_idempotent():
    sb = Sandbox()
    try:
        make_native_steam(sb.home)
        make_byo_fixtures(sb.home)
        with _muted():
            ow.cmd_init(argparse.Namespace(non_interactive=True, yes=False))
        first = ow.read_config()
        with _muted():
            ow.cmd_init(argparse.Namespace(non_interactive=True, yes=False))
        second = ow.read_config()
        assert first == second, "re-running init changed a good config"
    finally:
        sb.close()


def test_stringhashes_merge_collect_write():
    """gen-stringhashes LOGIC: compiling needs the real EA SDK, so test the collection/merge/write
    around the compiler call using synthetic per-file cache/StringHashes.xml fixtures."""
    sb = Sandbox()
    try:
        caches = sb.tmp / "caches"
        (caches / "c0").mkdir(parents=True)
        (caches / "c1").mkdir(parents=True)
        tbl = ('<AssetDeclaration xmlns="uri:ea.com:eala:asset">'
               '<StringHashTable id="TheStringTable">{rows}</StringHashTable></AssetDeclaration>')
        (caches / "c0/StringHashes.xml").write_text(tbl.format(rows=(
            '<StringAndHash Hash="10" Text="Alpha" />'
            '<StringAndHash Hash="20" Text="Beta" />')))
        (caches / "c1/StringHashes.xml").write_text(tbl.format(rows=(
            '<StringAndHash Hash="20" Text="Beta" />'       # duplicate, same text
            '<StringAndHash Hash="20" Text="COLLIDE" />'    # collision -> first wins
            '<StringAndHash Hash="5" Text="Gamma" />')))    # unique
        merged = ow._collect_stringhashes(caches)
        assert merged == {5: "Gamma", 10: "Alpha", 20: "Beta"}, merged
        out = sb.tmp / "data/openwrath/StringHashes.xml"
        ow._write_stringhashes(out, merged)
        assert out.exists()
        # Reparse and confirm sorted-by-hash placement + content survive the write.
        reparsed = ow._merge_stringhashes([out])
        assert reparsed == merged
        text = out.read_text()
        assert text.index('Hash="5"') < text.index('Hash="10"') < text.index('Hash="20"')
    finally:
        sb.close()


def test_gen_stringhashes_errors_without_sdk():
    """No traceback when prerequisites are missing — a clean error pointing at init."""
    sb = Sandbox()
    try:
        ow.write_config({})            # empty config: no sdk/schema
        raised = False
        try:
            ow.cmd_gen_stringhashes(argparse.Namespace(out=None, source=None))
        except SystemExit as e:
            raised = True
            assert "init" in str(e)
        assert raised, "expected a clean SystemExit, not a traceback"
    finally:
        sb.close()


def test_refpack_roundtrip():
    """RefPack decompress against a byte-faithful literal-encoded stream (lib ships no compressor)."""
    sys.path.insert(0, str(ow.LIB))
    import refpack
    for blob in (b"", b"abc", b"abcd", os.urandom(300), bytes(range(256)) * 3):
        enc = refpack_encode_literal(blob)
        out, unsize = refpack.decompress(enc)
        assert out == blob, (len(out), len(blob))
        assert unsize == len(blob)


def test_is_refpack_all_variants():
    """is_refpack discriminates on the 0xFB signature byte, NOT the flags byte — so every lawful flags
    variant (0x10/0x11/0x90/0x91) is recognized and non-RefPack input is rejected. Guards finding 0012:
    the overfit-to-sampled-flags bug (a 0x91 stream must not slip through)."""
    sys.path.insert(0, str(ow.LIB))
    import refpack
    for flags in (0x10, 0x11, 0x90, 0x91):
        assert refpack.is_refpack(bytes([flags, 0xFB, 0, 0, 0, 0])), f"flags {flags:#x} not recognized"
    for not_rp in (b"", b"\xfb", b"\x00\x00manifest", b"\x10\xfa", b"\x90\x00"):
        assert not refpack.is_refpack(not_rp), f"false positive on {not_rp!r}"


def test_decompress_stream_buffers_handles_mixed_compression():
    """A stream's four buffers are INDEPENDENTLY compressed — a RAW .manifest can ship beside a COMPRESSED
    .bin (the shellbuttons/saveload UI streams; finding 0041). decompress_stream_buffers must expand each
    buffer on its OWN signature, never gate the whole set on one buffer (the old inspect bug keyed off the
    manifest, so a raw manifest left the compressed .bin un-expanded -> LinkedStreamReader slice overran it
    -> ".NET Offset and length were out of bounds" -> no XML for the whole stream)."""
    man_raw = b"\x00\x01\x05\x00" + b"MANIFEST-raw-bytes"          # v5 linked header, NOT refpack
    bin_payload = os.urandom(5000)                                 # the real (decompressed) instance bytes
    relo_payload = b"\xff\xff\xff\xff"
    imp_payload = b"\xff\xff\xff\xff"
    bufs = {
        "manifest": man_raw,                                      # raw
        "bin": refpack_encode_literal(bin_payload),               # compressed
        "relo": relo_payload,                                     # raw
        "imp": refpack_encode_literal(imp_payload),               # compressed
    }
    sys.path.insert(0, str(ow.LIB))
    import refpack
    assert not refpack.is_refpack(bufs["manifest"]), "test setup: manifest must be raw"
    assert refpack.is_refpack(bufs["bin"]), "test setup: bin must be compressed"
    out = ow.decompress_stream_buffers(bufs)
    # every buffer is raw afterwards, and the compressed ones expanded to their exact original bytes
    assert out["manifest"] == man_raw                              # raw passthrough, untouched
    assert out["relo"] == relo_payload
    assert out["bin"] == bin_payload, "compressed .bin beside a raw manifest must still be expanded"
    assert out["imp"] == imp_payload
    for b in out.values():
        assert not refpack.is_refpack(b), "output buffer still compressed"


def test_extract_manifests():
    """extract-manifests: finding the base-stream member in a .big, RefPack-decompressing it, and
    placing it under base_manifests + updating the config. Uses a synthetic BIG4 + literal RefPack
    stream (no real game data)."""
    sb = Sandbox()
    try:
        lay = make_native_steam(sb.home)
        ow.write_config({"game_install": str(lay["install"])})
        # Put a compressed static_common_2.manifest and a STORED global_common_2.manifest in a .big.
        payload_sc = b"STATIC-COMMON-MANIFEST-BYTES" * 10
        payload_gc = b"\x00GLOBAL-COMMON-RAW" * 5         # does not start with a refpack magic
        big_bytes = make_big({
            "data\\static_common_2.manifest": refpack_encode_literal(payload_sc),
            "data\\global_common_2.manifest": payload_gc,
        })
        (lay["install"] / "KANEWRATH.big").write_bytes(big_bytes)
        out_dir = sb.tmp / "data/openwrath/base-manifests"
        with _muted():
            rc = ow.cmd_extract_manifests(argparse.Namespace(out=None))
        assert rc == 0
        assert (out_dir / "static_common_2.manifest").read_bytes() == payload_sc
        assert (out_dir / "global_common_2.manifest").read_bytes() == payload_gc
        cfg = ow.read_config()
        assert cfg["base_manifests"] == str(out_dir)
    finally:
        sb.close()


def test_extract_manifests_errors_without_install():
    sb = Sandbox()
    try:
        ow.write_config({})
        raised = False
        try:
            ow.cmd_extract_manifests(argparse.Namespace(out=None))
        except SystemExit as e:
            raised = True
            assert "init" in str(e) or "detect" in str(e)
        assert raised
    finally:
        sb.close()


def _fake_manifest_with_refs(path, *, patch_bases=(), refs=()):
    """A minimal v5 manifest carrying ONLY a referenced-manifest table (no assets): each `patch_bases`
    name is written with flag byte 2 (a patch base the compiler's `-bps` must find), each `refs` name
    with flag byte 1 (an ordinary cross-stream reference). Mirrors the on-disk layout Manifest.cs reads
    (header + N*44 entries + arsz + REFMAN-name-buf + ...); exercises _manifest_patch_bases and the
    base-chain preflight with no EA data."""
    rmbuf = bytearray()
    for nm in patch_bases:
        rmbuf += bytes([2]) + nm.encode("latin1") + b"\x00"
    for nm in refs:
        rmbuf += bytes([1]) + nm.encode("latin1") + b"\x00"
    h = [0] * 11
    h[8] = len(rmbuf)                                      # ReferenceManifestNameBufferSize (rmsz)
    out = bytearray(b"\x00\x01\x05\x00") + struct.pack("<11I", *h)   # n=0 -> entries/arsz empty
    out += rmbuf                                           # refman-name buffer starts at offset 48
    Path(path).write_bytes(bytes(out))
    return path


def test_manifest_patch_bases_reads_patch_flag_only():
    """_manifest_patch_bases returns the PATCH-flagged (flag==2) referenced manifests only — those are
    exactly what `-bps` recursively requires — and ignores ordinary (flag==1) refs. The RULE is read
    from the manifest bytes, so it holds for any base stream, not just the sampled ones (invariant 2)."""
    tmp = Path(tempfile.mkdtemp(prefix="ow-refman-"))
    mf = _fake_manifest_with_refs(tmp / "static_common_2.manifest",
                                  patch_bases=["static_common.manifest"], refs=["global.manifest"])
    assert ow._manifest_patch_bases(str(mf)) == ["static_common.manifest"]
    # a manifest with no patch base (e.g. an unversioned base itself) -> empty
    base = _fake_manifest_with_refs(tmp / "static_common.manifest", refs=["global.manifest"])
    assert ow._manifest_patch_bases(str(base)) == []
    # unreadable / absent -> [] (never raises)
    assert ow._manifest_patch_bases(str(tmp / "does-not-exist.manifest")) == []


def test_base_patch_chain_preflight_catches_missing_base():
    """finding 0016: a base_manifests dir holding only the `_2` patch tops (as `extract-manifests` used
    to produce) makes authoring's `-bps` fail and the build silently emit 0 local assets. The preflight
    must FAIL LEGIBLY — naming the missing unversioned base(s) and pointing at extract-manifests — and
    must pass once the base-patch chain is present. Game-data-free (synthetic manifests)."""
    bm = Path(tempfile.mkdtemp(prefix="ow-chain-"))
    _fake_manifest_with_refs(bm / "static_common_2.manifest", patch_bases=["static_common.manifest"])
    _fake_manifest_with_refs(bm / "global_common_2.manifest", patch_bases=["global_common.manifest"])
    # _2 tops only -> the two unversioned bases are the required-but-missing chain
    assert sorted(ow._required_base_chain(bm, ["static_common_2.manifest", "global_common_2.manifest"])) \
        == ["global_common.manifest", "static_common.manifest"]
    raised = False
    try:
        ow._check_base_patch_chain(bm)
    except SystemExit as e:
        raised = True
        msg = str(e)
        assert "static_common.manifest" in msg and "global_common.manifest" in msg
        assert "extract-manifests" in msg                 # the fix hint, so the user isn't stuck
    assert raised, "preflight must refuse when the base-patch chain is absent"
    # add the bases -> preflight passes (no SystemExit)
    _fake_manifest_with_refs(bm / "static_common.manifest")
    _fake_manifest_with_refs(bm / "global_common.manifest")
    ow._check_base_patch_chain(bm)                         # must not raise


def test_extract_manifests_pulls_base_patch_chain():
    """extract-manifests must extract the base-patch CHAIN (the unversioned bases the `_2` streams patch
    onto), not just the `_2` tops — otherwise `-bps` can't resolve the base (finding 0016). Synthetic
    BIG4 holding a `_2` manifest that references a patch base + that base; assert BOTH land in the out
    dir and the preflight on that dir then passes."""
    sb = Sandbox()
    try:
        lay = make_native_steam(sb.home)
        ow.write_config({"game_install": str(lay["install"])})
        sc2 = _bytes_of(_fake_manifest_with_refs, patch_bases=["static_common.manifest"],
                        refs=["global.manifest"])
        gc2 = _bytes_of(_fake_manifest_with_refs, patch_bases=["global_common.manifest"])
        ge2 = _bytes_of(_fake_manifest_with_refs, patch_bases=["global_english.manifest"])
        base_sc = _bytes_of(_fake_manifest_with_refs)     # unversioned base: no further patch base
        base_gc = _bytes_of(_fake_manifest_with_refs)
        base_ge = _bytes_of(_fake_manifest_with_refs)
        big_bytes = make_big({
            "data\\static_common_2.manifest": refpack_encode_literal(sc2),  # patch top (compressed)
            "data\\global_common_2.manifest": gc2,
            "data\\global_english_2.manifest": ge2,
            "data\\static_common.manifest": base_sc,                        # the base-patch chain
            "data\\global_common.manifest": base_gc,
            "data\\global_english.manifest": base_ge,
        })
        (lay["install"] / "KANEWRATH.big").write_bytes(big_bytes)
        out_dir = sb.tmp / "data/openwrath/base-manifests"
        with _muted():
            rc = ow.cmd_extract_manifests(argparse.Namespace(out=None))
        assert rc == 0
        for m in ("static_common_2.manifest", "global_common_2.manifest", "global_english_2.manifest",
                  "static_common.manifest", "global_common.manifest", "global_english.manifest"):
            assert (out_dir / m).exists(), f"extract-manifests did not pull {m}"
        assert (out_dir / "static_common_2.manifest").read_bytes() == sc2   # refpack round-trip
        ow._check_base_patch_chain(out_dir)               # the extracted dir satisfies `-bps`
    finally:
        sb.close()


def _bytes_of(builder, **kw):
    """Run a path-writing fixture builder into a throwaway file and return the bytes it wrote."""
    import tempfile as _tf
    p = Path(_tf.mkdtemp(prefix="ow-mbytes-")) / "m.manifest"
    builder(p, **kw)
    return p.read_bytes()


def test_default_stringhashes_no_personal_path():
    """The removed baked-in personal path must not reappear: fall back only to the XDG default."""
    sb = Sandbox()
    try:
        assert ow._default_stringhashes({}) is None     # nothing configured, nothing produced yet
        xdg = Path(os.environ["XDG_DATA_HOME"]) / "openwrath" / "StringHashes.xml"
        xdg.parent.mkdir(parents=True, exist_ok=True)
        xdg.write_text("<x/>")
        assert ow._default_stringhashes({}) == str(xdg)
        import inspect
        assert "cnc-kw-godmod" not in inspect.getsource(ow._default_stringhashes)
    finally:
        sb.close()


# --- mod package / mod check (logic around the compiler) ---------------------------------
# These exercise the CI-safe LOGIC of `mod package` / `mod check` — block extraction, inheritFrom
# slicing, macro context, path rewriting, the zero-EA gate, and the generated SkuDef/README. The
# compiler-dependent end-to-end (actually emitting an overlay) needs the EA SDK + .NET compiler, so it
# is proven by hand against real data and recorded in docs/findings/0015, not here (same split as the
# gen-stringhashes / extract-manifests tests).

_SDK_WEAPON = """\
<?xml version="1.0" encoding="utf-8"?>
<AssetDeclaration xmlns="uri:ea.com:eala:asset">
\t<Tags />
\t<Includes>
\t\t<Include type="all" source="DATA:GlobalData/GlobalDefines.xml" />
\t</Includes>
\t<Defines>
\t\t<Define name="MY_AFFECTS" value="SELF ALLIES ENEMIES NEUTRALS" />
\t</Defines>
\t<WeaponTemplate id="BaseGun" Name="BaseGun" RadiusDamageAffects="=$MY_AFFECTS">
\t\t<Nuggets><ProjectileNugget WarheadTemplate="BaseWarhead" /></Nuggets>
\t</WeaponTemplate>
\t<WeaponTemplate id="BaseWarhead" Name="BaseWarhead" />
</AssetDeclaration>
"""


def _write_sdk(root: Path) -> Path:
    sdk = root / "sdk/KanesWrathXMLFiles"
    (sdk / "GlobalData").mkdir(parents=True)
    (sdk / "GlobalData/Weapon.xml").write_text(_SDK_WEAPON, encoding="utf-8")
    (sdk / "GlobalData/GlobalDefines.xml").write_text(
        '<?xml version="1.0"?>\n<AssetDeclaration xmlns="uri:ea.com:eala:asset">\n'
        '\t<Defines>\n\t\t<Define name="GLOBAL_THING" value="7" />\n\t</Defines>\n'
        '</AssetDeclaration>\n', encoding="utf-8")
    return sdk


def test_toplevel_block_tab_and_space_indent():
    """_find_toplevel_block must handle both the SDK's tab indent and hand-authored space indent."""
    tabbed = _SDK_WEAPON.splitlines()
    got = ow._find_toplevel_block(tabbed, "BaseGun", None)
    assert got and got[0] == "WeaponTemplate"
    spaced = ('<?xml version="1.0"?>\n<AssetDeclaration xmlns="uri:ea.com:eala:asset">\n'
              '  <Tags/>\n  <WeaponTemplate id="Foo" inheritFrom="Foo">\n'
              '    <FiringDuration MinSeconds="1s" MaxSeconds="1s"/>\n  </WeaponTemplate>\n'
              '</AssetDeclaration>\n').splitlines()
    got = ow._find_toplevel_block(spaced, "Foo", None)
    assert got and got[0] == "WeaponTemplate", got
    tag, s, e = got
    block = "\n".join(spaced[s:e + 1])
    assert "FiringDuration" in block and block.strip().endswith("</WeaponTemplate>")


def test_toplevel_block_inline_closed_siblings():
    """An element that opens AND closes on one line (`<Tag ...></Tag>`, e.g. a bare ArmorTemplate) must be
    bounded to that line — otherwise its 'block' runs to the next MULTILINE close and swallows every
    inline-closed sibling in between (the HeavyArmor bug). Tab-indented like the SDK."""
    lines = ('<?xml version="1.0"?>\n<AssetDeclaration xmlns="uri:ea.com:eala:asset">\n'
             '\t<Tags />\n'
             '\t<ArmorTemplate\n\t\tid="NoArmor"\n\t\tDefault="100"></ArmorTemplate>\n'
             '\t<ArmorTemplate\n\t\tid="HeavyArmor"\n\t\tDefault="50"></ArmorTemplate>\n'
             '\t<ArmorTemplate\n\t\tid="EliteArmor"\n\t\tDefault="50">\n\t\t<Armor Damage="GUN" Percent="60" />\n\t</ArmorTemplate>\n'
             '</AssetDeclaration>\n').splitlines()
    # The inline-closed middle sibling must be found and bounded to its own 3 lines (not swallowed).
    got = ow._find_toplevel_block(lines, "HeavyArmor", None)
    assert got is not None, "inline-closed HeavyArmor was swallowed / not found"
    tag, s, e = got
    block = lines[s:e + 1]
    assert tag == "ArmorTemplate" and len(block) == 3, block
    assert 'id="HeavyArmor"' in "\n".join(block) and "EliteArmor" not in "\n".join(block)
    # The multiline sibling still bounds correctly (through its own </ArmorTemplate>).
    tag2, s2, e2 = ow._find_toplevel_block(lines, "EliteArmor", None)
    assert "<Armor " in "\n".join(lines[s2:e2 + 1]) and lines[e2].strip() == "</ArmorTemplate>"


def test_inherit_of():
    assert ow._inherit_of(['\t<WeaponTemplate id="A" inheritFrom="B">', "\t</WeaponTemplate>"]) == "B"
    assert ow._inherit_of(['\t<WeaponTemplate id="A"', '\t\tinheritFrom="B" Name="A">']) == "B"
    assert ow._inherit_of(['\t<WeaponTemplate id="A" />']) is None


def test_rewrite_rel_paths():
    base = Path("/sdk/GDI/Units")
    out = ow._rewrite_rel_paths(
        ['<xi:include href="../../Includes/Cap.xml" />',
         '<Include source="DATA:GlobalData/Weapon.xml" />',
         '<Include source="ART:Model.w3x" />',
         '<Include source="/abs/already.xml" />'], base)
    assert 'href="/sdk/Includes/Cap.xml"' in out[0], out[0]      # relative -> absolute
    assert 'source="DATA:GlobalData/Weapon.xml"' in out[1]        # DATA: alias untouched
    assert 'source="ART:Model.w3x"' in out[2]                     # ART: alias untouched
    assert 'source="/abs/already.xml"' in out[3]                  # absolute untouched


def test_collect_defines_recursive():
    """_collect_defines inlines the file's own <Define> rows AND, transitively, those in the files it
    <Include>s (GlobalDefines.xml) — so a sliced asset's =$MACRO values resolve. ART:/asset includes
    contribute nothing (no embedding)."""
    sdk = _write_sdk(Path(tempfile.mkdtemp(prefix="ow-sdk-")))
    defs = ow._collect_defines(str(sdk / "GlobalData/Weapon.xml"), sdk)
    assert any('name="MY_AFFECTS"' in d for d in defs)          # file-local define
    assert any('name="GLOBAL_THING"' in d for d in defs)        # define pulled transitively from the include
    assert all("<Include" not in d and "ART:" not in d for d in defs)   # rows only, no include/art lines


def test_zero_ea_gate():
    assert ow._zero_ea_gate({"A", "B"}, {"A", "B"}) == (set(), set())     # clean
    extra, missing = ow._zero_ea_gate({"A", "EABase"}, {"A"})             # EA asset leaked in
    assert extra == {"EABase"} and missing == set()
    extra, missing = ow._zero_ea_gate({"A"}, {"A", "B"})                  # a declared asset dropped
    assert extra == set() and missing == {"B"}


def test_collect_inherit_bases_self_override_and_chain():
    """A self-override (inheritFrom==id) must slice the BASE from the SDK; a base referenced only as a
    sibling must NOT be sliced (stays an import); macro context must ride along."""
    tmp = Path(tempfile.mkdtemp(prefix="ow-bases-"))
    sdk = _write_sdk(tmp)
    cfg = {"sdk": str(sdk)}
    declared = [{"tag": "WeaponTemplate", "id": "BaseGun", "inherit": "BaseGun",
                 "lines": ['\t<WeaponTemplate id="BaseGun" inheritFrom="BaseGun" />'],
                 "src": str(sdk / "GlobalData/Weapon.xml")}]
    out = ow._collect_inherit_bases(cfg, declared, tmp)
    assert out is not None and out.exists()
    text = out.read_text()
    assert 'id="BaseGun"' in text                 # the self-override base WAS sliced
    assert 'id="BaseWarhead"' not in text         # the sibling dep was NOT (stays an import)
    assert 'name="MY_AFFECTS"' in text            # file-local macro inlined so =$MY_AFFECTS resolves
    assert 'name="GLOBAL_THING"' in text          # transitively-included define inlined too
    assert "<Include" not in text                 # defines are inlined, no file re-include (no embedding)


def test_collect_inherit_bases_none_when_all_declared():
    """If every inheritFrom target is itself declared in the mod, there is no SDK base to slice."""
    tmp = Path(tempfile.mkdtemp(prefix="ow-bases2-"))
    sdk = _write_sdk(tmp)
    declared = [{"tag": "WeaponTemplate", "id": "NewA", "inherit": "NewB", "lines": [], "src": "x"},
                {"tag": "WeaponTemplate", "id": "NewB", "inherit": None, "lines": [], "src": "x"}]
    assert ow._collect_inherit_bases({"sdk": str(sdk)}, declared, tmp) is None


def test_assemble_package_source():
    tmp = Path(tempfile.mkdtemp(prefix="ow-asm-"))
    declared = [{"tag": "WeaponTemplate", "id": "Foo", "inherit": "Foo",
                 "lines": ['\t<WeaponTemplate id="Foo" inheritFrom="Foo" />'], "src": str(tmp / "s.xml")}]
    bases = tmp / "_bases.xml"
    bases.write_text("<x/>")
    src = ow._assemble_package_source(tmp, "static", declared, bases)
    assert src.name == "static.xml"                         # stem -> <stem>_mod stream on compile
    body = src.read_text()
    assert 'source="_bases.xml"' in body                    # scoped base include wired in
    assert 'id="Foo"' in body                               # declared body carried verbatim
    assert "<Includes>" in body


def test_ref_severity_two_condition_scope():
    """ERROR requires the caller's `verifiable` set — types that are BOTH modeled AND in the loaded
    reference scope. A ref to such a type is a real dangling ref; anything else is an unverifiable
    warning (never a false abort). The self-heal is honest: an art type promotes to error only once it is
    in `verifiable`, i.e. modeled AND its stream loaded — modeling alone (without loading its stream)
    must NOT promote it, or it would be a false positive (reviewer note, finding 0015)."""
    verifiable = {"WeaponTemplate", "FXList", "GameObject"}
    assert ow._ref_severity("FXList", verifiable) == "error"          # modeled + in-scope -> real dangling
    assert ow._ref_severity("Texture", verifiable) == "warn"          # not verifiable -> never a false abort
    assert ow._ref_severity("BaseRenderAssetType", verifiable) == "warn"
    # Texture modeled but its stream NOT loaded -> caller's intersection excludes it -> still a warning.
    modeled_only = {"WeaponTemplate", "FXList", "GameObject", "Texture"}
    loaded_scope = {"WeaponTemplate", "FXList", "GameObject"}          # art stream NOT in scope
    assert ow._ref_severity("Texture", modeled_only & loaded_scope) == "warn"
    # Only when BOTH hold (modeled AND stream loaded) does it promote:
    assert ow._ref_severity("Texture", modeled_only & (loaded_scope | {"Texture"})) == "error"


def test_skudef_and_registration_line():
    assert ow._win_mods_skudef_line("MyMod") == (
        "add-config C:\\users\\steamuser\\Documents\\"
        + ow.WINE_DOCS_NAME + "\\Mods\\MyMod\\MyMod.skudef")
    # README names the add-config line + the add-big skudef form
    tmp = Path(tempfile.mkdtemp(prefix="ow-readme-"))
    ow._write_pkg_readme(tmp, "MyMod", {}, "static_mod", ["AssetA", "AssetB"])
    readme = (tmp / "README.txt").read_text()
    assert "MyMod.skudef" in readme and "AssetA" in readme and "static_mod" in readme


def _fake_manifest(path, type_hashes):
    """Hand-build a minimal v5 linked manifest (header + entries, no name/ref buffers) carrying the given
    [(tid, th)] entries, enough for parse_manifest / the drift guard. No EA content."""
    n = len(type_hashes)
    hdr = bytearray(b"\x00\x01\x05\x00")                  # isBE,isLinked,version
    h = [0] * 11
    h[2] = n                                              # asset count; arsz/rmsz/ansz (7,8,9) stay 0
    hdr += struct.pack("<11I", *h)
    for i, (tid, th) in enumerate(type_hashes):
        e = bytearray(44)
        struct.pack_into("<4I", e, 0, tid & 0xffffffff, (0x1000 + i), th & 0xffffffff, 0)
        struct.pack_into("<i", e, 24, -1)                 # NameOffset < 0 -> name=None
        hdr += e
    Path(path).write_bytes(bytes(hdr))
    return path


def test_insert_drift_guard():
    """finding 0010: an INSERT whose TypeHash differs from the stream's hash for that type must ABORT
    (default) and ADOPT the stream hash only with adopt_schema=True. REPLACE never reaches here. The
    asset's own hash is read from its filename (tid.th.iid.ih.asset), the stream's from its manifest —
    both the single-source format readers, shared by `mod bake` and `mod build-local`."""
    tmp = Path(tempfile.mkdtemp(prefix="ow-guard-"))
    mf = _fake_manifest(tmp / "static_mod.manifest", [(0xAAAA, 0x1111), (0xBBBB, 0x2222)])
    af = lambda tid, th: (tid, 0x1, Path(f"{tid:08x}.{th:08x}.00000001.00000002.asset"), tmp / "x.manifest")
    # no inserts -> no work
    assert ow._insert_drift_guard([], Path(mf), False) == {}
    # matching hash -> no drift
    assert ow._insert_drift_guard([af(0xAAAA, 0x1111)], Path(mf), False) == {}
    # a type the stream doesn't have -> not drift (brand-new type, fine to insert)
    assert ow._insert_drift_guard([af(0xCCCC, 0x9999)], Path(mf), False) == {}
    # drifted hash, no adopt -> abort
    try:
        ow._insert_drift_guard([af(0xAAAA, 0xDEAD)], Path(mf), False)
        assert False, "expected SystemExit on drift without --adopt-schema"
    except SystemExit:
        pass
    # drifted hash, adopt -> returns {tid: stream_hash}
    assert ow._insert_drift_guard([af(0xAAAA, 0xDEAD)], Path(mf), True) == {0xAAAA: 0x1111}


def _write_asset(dirpath: Path, tid, iid, th, ih, *, name=None, body=b"\x00" * 8):
    """Write a minimal per-asset `.asset` file: 32B header (TypeId,Inst,TypeHash,InstHash,
    InstDataSize,ReloSize,ImpSize,Zero) + body. Mirrors what BAB emits + what splice_asset reads.
    `name` overrides the filename so a test can simulate a divergent (e.g. uppercase-hex) filename."""
    dirpath.mkdir(parents=True, exist_ok=True)
    hdr = struct.pack("<8I", tid & 0xffffffff, iid & 0xffffffff, th & 0xffffffff, ih & 0xffffffff,
                      len(body), 0, 0, 0)
    fn = name or f"{tid:08x}.{th:08x}.{iid:08x}.{ih:08x}.asset"
    (dirpath / fn).write_bytes(hdr + body)
    return dirpath / fn


def _fake_named_manifest(path, rows):
    """A v5 linked manifest carrying names, enough for parse_manifest. rows = [(tid,iid,th,ih,name)].
    Layout parse_manifest expects: 48B header + N*44 entries + arsz + rmsz + AssetNameBuf; each entry's
    NameOffset@+24 indexes into AssetNameBuf (arsz=rmsz=0 here, so name_base = 48 + N*44)."""
    n = len(rows)
    namebuf = bytearray()
    noffs = []
    for *_ids, nm in rows:
        noffs.append(len(namebuf))
        namebuf += nm.encode("latin1") + b"\x00"
    h = [0] * 11
    h[2] = n
    h[9] = len(namebuf)                                    # AssetNameBufSize (ansz)
    out = bytearray(b"\x00\x01\x05\x00") + struct.pack("<11I", *h)
    for (tid, iid, th, ih, _nm), noff in zip(rows, noffs):
        e = bytearray(44)
        struct.pack_into("<4I", e, 0, tid & 0xffffffff, iid & 0xffffffff, th & 0xffffffff, ih & 0xffffffff)
        struct.pack_into("<i", e, 24, noff)
        out += e
    out += namebuf                                          # arsz=rmsz=0 -> name_base = 48 + n*44
    Path(path).write_bytes(bytes(out))
    return path


def test_find_compiled_asset_header_authoritative():
    """build-local/bake locate the override's `.asset` by its 32B HEADER identity, not
    its filename — so a divergent filename (uppercase hex on a case-sensitive FS, a different BAB
    build) still resolves to the CORRECT bytes, and an inheritFrom-self override (two files per
    (tid,iid), base + override differing only in InstanceHash) picks the one the manifest names."""
    d = Path(tempfile.mkdtemp(prefix="ow-afind-"))
    TID, TH, IID = 0x94d4d96e, 0x90aeab74, 0x626b33cd
    OV, BASE = 0xaa048733, 0x761ca59e                       # override ih vs base ih
    # exact hash-named path (the common/fast case)
    ovf = _write_asset(d, TID, IID, TH, OV, body=b"OVER")
    _write_asset(d, TID, IID, TH, BASE, body=b"BASE")       # the sibling base body
    assert ow._find_compiled_asset(d, TID, TH, IID, OV) == ovf
    # header fallback: rename BOTH files to UPPERCASE hex (filename no longer matches the computed name)
    d2 = Path(tempfile.mkdtemp(prefix="ow-afind2-"))
    _write_asset(d2, TID, IID, TH, OV, name=f"{TID:08X}.{TH:08X}.{IID:08X}.{OV:08X}.asset", body=b"OVER")
    _write_asset(d2, TID, IID, TH, BASE, name=f"{TID:08X}.{TH:08X}.{IID:08X}.{BASE:08X}.asset", body=b"BASE")
    got = ow._find_compiled_asset(d2, TID, TH, IID, OV)      # must still find the OVERRIDE, not the base
    assert got is not None and got.read_bytes().endswith(b"OVER")
    assert ow._find_compiled_asset(d2, TID, TH, IID, BASE).read_bytes().endswith(b"BASE")  # disambiguates
    # misses
    assert ow._find_compiled_asset(d2, TID, TH, IID, 0xdeadbeef) is None
    assert ow._find_compiled_asset(Path("/no/such/dir"), TID, TH, IID, OV) is None


def test_collect_override_assets_collects_and_disambiguates():
    """_collect_override_assets maps each DECLARED id -> its compiled `.asset` via the SAME
    declared-id↔manifest-name identity `mod package` uses, then the header-authoritative lookup.
    Stubs the compile (no game data) so the collection/identity logic is exercised directly."""
    tmp = Path(tempfile.mkdtemp(prefix="ow-collect-"))
    assets = tmp / "assets"
    TID, TH, IID, OV, BASE = 0xAAAA1111, 0x1111, 0x2222BBBB, 0xCAFE0001, 0xCAFE0002
    _write_asset(assets, TID, IID, TH, OV, body=b"OVER")
    _write_asset(assets, TID, IID, TH, BASE, body=b"BASE")   # base sibling (import), must NOT be chosen
    mf = _fake_named_manifest(tmp / "x_mod.manifest", [(TID, IID, TH, OV, "WeaponTemplate:MyGun")])
    src = tmp / "MyGun.xml"; src.write_text("<x/>")

    orig_do, orig_cs = ow.declared_overrides, ow.compile_source
    ow.declared_overrides = lambda s: ["MyGun"]
    ow.compile_source = lambda cfg, s, out: (Path(mf), assets)
    try:
        with _muted():
            to_splice, all_iids = ow._collect_override_assets({}, [src], tmp)
        assert all_iids == {IID}
        assert len(to_splice) == 1
        t, i, af, m = to_splice[0]
        assert (t, i) == (TID, IID)
        assert af.read_bytes().endswith(b"OVER")            # the override body, never the base
    finally:
        ow.declared_overrides, ow.compile_source = orig_do, orig_cs


def test_collect_override_assets_precise_error_when_asset_missing():
    """The old opaque 'none of the declared overrides compiled to an asset' hid WHY. Now: if the
    manifest names the override but no `.asset` carries its header (the reported env), the error
    names the override, says the entry was present, and shows where it looked — distinct from a
    name-miss."""
    tmp = Path(tempfile.mkdtemp(prefix="ow-collect-err-"))
    assets = tmp / "assets"; assets.mkdir()
    TID, TH, IID, IH = 0xAAAA1111, 0x1111, 0x2222BBBB, 0xCAFE0001
    # manifest names MyGun but NO matching .asset on disk (only an unrelated file)
    _write_asset(assets, 0xDEAD, 0xBEEF, 0x1, 0x2, body=b"x")
    mf = _fake_named_manifest(tmp / "x_mod.manifest", [(TID, IID, TH, IH, "WeaponTemplate:MyGun")])
    src = tmp / "MyGun.xml"; src.write_text("<x/>")
    orig_do, orig_cs = ow.declared_overrides, ow.compile_source
    ow.declared_overrides = lambda s: ["MyGun"]
    ow.compile_source = lambda cfg, s, out: (Path(mf), assets)
    try:
        with _muted():
            ow._collect_override_assets({}, [src], tmp)
        assert False, "expected SystemExit"
    except SystemExit as e:
        msg = str(e)
        assert "MyGun" in msg and "manifest entry is present" in msg, msg
    finally:
        ow.declared_overrides, ow.compile_source = orig_do, orig_cs
    # name-miss case: manifest names something else -> different, precise reason
    mf2 = _fake_named_manifest(tmp / "y_mod.manifest", [(TID, IID, TH, IH, "WeaponTemplate:Other")])
    ow.declared_overrides = lambda s: ["MyGun"]
    ow.compile_source = lambda cfg, s, out: (Path(mf2), assets)
    try:
        with _muted():
            ow._collect_override_assets({}, [src], tmp)
        assert False, "expected SystemExit"
    except SystemExit as e:
        assert "no local manifest entry" in str(e), str(e)
    finally:
        ow.declared_overrides, ow.compile_source = orig_do, orig_cs


def _mk_weapon_tree(root: Path, rel: str) -> Path:
    """Write a stub GlobalData/Weapon.xml-like base at `root/rel` (case AS GIVEN in `rel`)."""
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text('<?xml version="1.0"?>\n<AssetDeclaration xmlns="uri:ea.com:eala:asset">\n'
                 '<WeaponTemplate id="MammothTankShellWarhead"/>\n</AssetDeclaration>\n')
    return p


def _mk_override_src(tmp: Path) -> Path:
    src = tmp / "MammothTankShellWarhead.xml"
    src.write_text(
        '<?xml version="1.0"?>\n<AssetDeclaration xmlns="uri:ea.com:eala:asset">\n'
        '  <Includes>\n    <Include type="instance" source="DATA:GlobalData/Weapon.xml" />\n'
        '  </Includes>\n'
        '  <WeaponTemplate id="MammothTankShellWarhead" inheritFrom="MammothTankShellWarhead"/>\n'
        '</AssetDeclaration>\n')
    return src


def test_ci_resolve_disk_mirrors_compiler_case_resolution():
    """`_ci_resolve_disk` finds a mixed-case file from a lower-cased path (the Python mirror of the
    compiler's CaseInsensitivePath.Resolve), returns the path unchanged when it already exists, and
    None when no case-variant exists."""
    tmp = Path(tempfile.mkdtemp(prefix="ow-ci-resolve-"))
    real = _mk_weapon_tree(tmp, "GlobalData/Weapon.xml")
    # exact-case: returned unchanged
    assert ow._ci_resolve_disk(real) == real
    # lower-cased lookup resolves to the real mixed-case path
    got = ow._ci_resolve_disk(tmp / "globaldata/weapon.xml")
    assert got is not None and got.resolve() == real.resolve(), got
    # genuinely-absent: None
    assert ow._ci_resolve_disk(tmp / "globaldata/missing.xml") is None


def test_ci_resolve_disk_backtracks_across_case_sibling_dirs():
    """Two dirs differing only by case (the WSL box: `~/openwrath` = repo, `~/OpenWrath/projects` =
    projects). The compiler lower-cases the source path to `~/openwrath/projects/...`; a greedy walk
    commits to the repo dir and misses (→ the source loads EMPTY → 0 local assets). The resolver must
    backtrack to the `OpenWrath` sibling. Mirrors CaseInsensitivePath.Resolve."""
    tmp = Path(tempfile.mkdtemp(prefix="ow-ci-sibling-"))
    (tmp / "openwrath" / "Debug").mkdir(parents=True)               # the repo (no projects/)
    real = tmp / "OpenWrath" / "projects" / "MammothPunch" / "src" / "MammothTankShellWarhead.xml"
    real.parent.mkdir(parents=True)
    real.write_text("<AssetDeclaration/>")
    lowered = Path(str(real).replace(str(tmp) + "/", "").lower())
    got = ow._ci_resolve_disk(tmp / lowered)
    assert got is not None and got.resolve() == real.resolve(), got
    # exact-case sibling still preferred when it resolves fully
    (tmp / "openwrath" / "projects").mkdir()
    assert ow._ci_resolve_disk(tmp / "openwrath" / "projects") == tmp / "openwrath" / "projects"


def test_diagnose_base_includes_names_stale_build_on_mixed_case_tree():
    """A mixed-case SDK tree whose base file exists ONLY at a different case than the compiler's
    lower-cased lookup is the finding-0042 'silent 0 local assets' trap: `_diagnose_base_includes`
    must name it as a STALE compiler build and prescribe a rebuild (not silence it)."""
    tmp = Path(tempfile.mkdtemp(prefix="ow-diag-mixed-"))
    sdk = tmp / "sdk"; _mk_weapon_tree(sdk, "GlobalData/Weapon.xml")       # mixed-case on disk
    src = _mk_override_src(tmp)
    msgs = ow._diagnose_base_includes(src, sdk)
    assert len(msgs) == 1, msgs
    assert "REBUILD" in msgs[0] and "case-insensitively" in msgs[0], msgs[0]


def test_diagnose_base_includes_silent_on_lowercase_tree():
    """A lower-case SDK tree resolves the compiler's lower-cased lookup directly — the compiler is
    fine, so the diagnosis must stay EMPTY (no false 'rebuild' nag on the working community-tree path)."""
    tmp = Path(tempfile.mkdtemp(prefix="ow-diag-lower-"))
    sdk = tmp / "sdk"; _mk_weapon_tree(sdk, "globaldata/weapon.xml")       # all-lowercase on disk
    src = _mk_override_src(tmp)
    assert ow._diagnose_base_includes(src, sdk) == []


def test_diagnose_base_includes_names_missing_base_on_incomplete_tree():
    """When the base file is ABSENT from the SDK tree entirely, the diagnosis must say the tree is
    incomplete and point at a complete tree / fetch-sdk — distinct from the stale-build case."""
    tmp = Path(tempfile.mkdtemp(prefix="ow-diag-missing-"))
    sdk = tmp / "sdk"; sdk.mkdir()                                         # no Weapon.xml at all
    src = _mk_override_src(tmp)
    msgs = ow._diagnose_base_includes(src, sdk)
    assert len(msgs) == 1 and "does not resolve" in msgs[0], msgs
    assert "fetch-sdk" in msgs[0] or "KanesWrathXMLFiles" in msgs[0], msgs[0]


def test_debug_dumps_metadata_to_stderr_and_stays_silent_by_default():
    """`--debug` (ow._DEBUG) makes the shared build helpers dump the full intermediate state —
    the per-override match decision, the compiled manifest entries + each .asset's own header,
    and the collected (tid,iid,file) set — to STDERR as metadata (ids/names/hashes/filenames),
    never to stdout and never any asset body. Default (ow._DEBUG False) is byte-for-byte silent."""
    tmp = Path(tempfile.mkdtemp(prefix="ow-debug-"))
    assets = tmp / "assets"
    TID, TH, IID, OV, BASE = 0xAAAA1111, 0x1111, 0x2222BBBB, 0xCAFE0001, 0xCAFE0002
    _write_asset(assets, TID, IID, TH, OV, body=b"OVER")
    _write_asset(assets, TID, IID, TH, BASE, body=b"BASE")
    mf = _fake_named_manifest(tmp / "x_mod.manifest", [(TID, IID, TH, OV, "WeaponTemplate:MyGun")])
    src = tmp / "MyGun.xml"; src.write_text("<x/>")

    orig_do, orig_cs, orig_dbg = ow.declared_overrides, ow.compile_source, ow._DEBUG
    ow.declared_overrides = lambda s: ["MyGun"]
    ow.compile_source = lambda cfg, s, out: (Path(mf), assets)
    try:
        # --- default OFF: not a single debug byte on stderr ---
        ow._DEBUG = False
        out0, err0 = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out0), contextlib.redirect_stderr(err0):
            ow._collect_override_assets({}, [src], tmp / "a")
        assert "[debug]" not in err0.getvalue(), "default (no --debug) must emit nothing to stderr"

        # --- ON: the key sections land on STDERR, and nothing debug-tagged on STDOUT ---
        ow._DEBUG = True
        out1, err1 = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out1), contextlib.redirect_stderr(err1):
            ow._collect_override_assets({}, [src], tmp / "b")
        e, o = err1.getvalue(), out1.getvalue()
        # (2a) declared overrides   (2b) a compiled manifest entry with name + hashes
        assert "declared_overrides = [MyGun]" in e, e
        assert "entry name='WeaponTemplate:MyGun'" in e and f"tid={TID:08x}" in e, e
        # (3) the assets-dir listing with each .asset's own 32-byte header
        assert "assets dir:" in e and f"header tid={TID:08x} iid={IID:08x}" in e, e
        # (4) the per-override MATCH decision + _find_compiled_asset's path (exact fast-path here)
        assert "override MyGun: matched manifest entry" in e, e
        assert "_find_compiled_asset" in e and "EXACT fast-path" in e, e
        # (4 summary) the collected (tid,iid,file) set
        assert "collected 1 override asset(s)" in e, e
        # STDERR only — stdout carries no debug tag, and NO asset body bytes leak anywhere
        assert "[debug]" not in o, "debug output must go to stderr, not stdout"
        assert "OVER" not in e and "BASE" not in e, "debug is metadata only — never asset bodies"
    finally:
        ow.declared_overrides, ow.compile_source, ow._DEBUG = orig_do, orig_cs, orig_dbg


def test_debug_compile_source_dumps_argv_and_compiler_output():
    """Step 1 of the trace: compile_source dumps the exact `dotnet …` argv + the compiler's own
    stdout/stderr to STDERR under --debug (so a WSL-only compile failure is diagnosable), and stays
    silent by default. Mocks _compile_cmd + _run so no .NET/game data is needed (CI-safe)."""
    tmp = Path(tempfile.mkdtemp(prefix="ow-debug-cs-"))
    outdir = tmp / "out"; outdir.mkdir()
    (outdir / "x_mod.manifest").write_bytes(b"")              # so the glob finds a stream

    class _Proc:
        returncode = 0
        stdout = "Compiling WeaponTemplate:MyGun\nDone."
        stderr = "benign note"

    orig_cmd, orig_run, orig_dbg = ow._compile_cmd, ow._run, ow._DEBUG
    ow._compile_cmd = lambda cfg, src, od: ["dotnet", "BinaryAssetBuilder.dll", str(src), "-cpf:_mod"]
    ow._run = lambda cmd, **kw: _Proc()
    try:
        ow._DEBUG = False
        err0 = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err0):
            ow.compile_source({}, tmp / "MyGun.xml", outdir)
        assert "[debug]" not in err0.getvalue()

        ow._DEBUG = True
        err1 = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err1):
            ow.compile_source({}, tmp / "MyGun.xml", outdir)
        e = err1.getvalue()
        assert "argv: dotnet BinaryAssetBuilder.dll" in e and "-cpf:_mod" in e, e
        assert "compiler stdout" in e and "Compiling WeaponTemplate:MyGun" in e, e
        assert "compiler stderr" in e and "benign note" in e, e
    finally:
        ow._compile_cmd, ow._run, ow._DEBUG = orig_cmd, orig_run, orig_dbg


def test_local_readme_is_loud_about_sharing():
    """build-local output is EA-derived; its README must shout LOCAL-ONLY and point at the zero-EA path."""
    tmp = Path(tempfile.mkdtemp(prefix="ow-lreadme-"))
    ow._write_local_readme(tmp, "MyLocal", {}, "static_mod", "102texturefix.big")
    r = (tmp / "README.txt").read_text()
    assert "LOCAL-ONLY" in r and "DO NOT SHARE" in r
    assert "mod package" in r and "static_mod" in r


# --- texture edit→in-game loop (finding 0030 route) — decidable sub-anchors --------------
# These run WITHOUT the game: the in-game render is the only acceptance for the pixels (§4,
# stated-tier), but the DDS format-match, the payload round-trip, the project scaffold, and the
# SkuDef activate/deactivate swap are all byte/structure-decidable and tested here.

import base64 as _b64  # noqa: E402

# The add-on's DDS probe is the shared validity authority (invariant 3); load it off the repo.
sys.path.insert(0, str(OPENWRATH.parent.parent / "blender"))
from openwrath_import import dds as _dds  # noqa: E402


def _src_info(fourcc, w, h, mips, *, uncompressed=False, bit_count=0):
    return _dds.DdsInfo(True, width=w, height=h, mip_count=mips,
                        fourcc=fourcc, uncompressed=uncompressed, bit_count=bit_count)


def test_synth_solid_dds_matches_its_spec_and_probes_valid():
    """A synthetic solid DDS must probe VALID and MATCH the requested format/dims/mips — this is
    the decidable drop-in gate the real-image path shares. Covers DXT1/DXT5/A8R8G8B8."""
    cases = [("DXT1", 512, 512, 10, False, 0),
             ("DXT5", 256, 256, 9, False, 0),
             ("", 64, 64, 7, True, 32)]
    for fcc, w, h, mips, unc, bpp in cases:
        data = ow._synth_solid_dds(fcc, w, h, mips, (255, 0, 255))
        info = _dds.probe(data)
        assert info.valid, f"{fcc}: {info.reason}"
        src = _src_info(fcc, w, h, mips, uncompressed=unc, bit_count=bpp)
        assert ow._dds_match_reason(info, src) is None, f"{fcc}: should match its own spec"


def test_synth_dxt1_solid_reproduces_0030_magenta_block():
    """The DXT1 solid-magenta block must equal finding 0030's confirmed-in-game color0=0xF81F
    (this is the exact control that changed the Redeemer skin) — proves it's the trivial
    constant-block encoding, not a drifting re-derivation."""
    import struct
    d = ow._synth_solid_dds("DXT1", 4, 4, 1, (255, 0, 255))
    assert struct.unpack_from("<H", d, 128)[0] == 0xF81F


def test_dds_match_reason_rejects_each_mismatch_axis():
    """A wrong FourCC / dims / mip count / compression class must be REJECTED — a mismatch is the
    likely in-game-fail mode, so the gate must catch every axis."""
    data = ow._synth_solid_dds("DXT1", 128, 128, 8, (0, 255, 0))
    info = _dds.probe(data)
    assert ow._dds_match_reason(info, _src_info("DXT5", 128, 128, 8)) is not None   # fourcc
    assert ow._dds_match_reason(info, _src_info("DXT1", 256, 128, 8)) is not None   # width
    assert ow._dds_match_reason(info, _src_info("DXT1", 128, 128, 7)) is not None   # mips
    assert ow._dds_match_reason(info, _src_info("", 128, 128, 8, uncompressed=True,
                                                bit_count=32)) is not None          # class
    assert ow._dds_match_reason(info, _src_info("DXT1", 128, 128, 8)) is None       # exact match


def test_texture_override_xml_payload_roundtrips():
    """The authored <Texture><Payload> must base64-round-trip to the SAME DDS bytes (the payload
    integrity anchor) and carry the record id + the asset-declaration namespace (0024 shape)."""
    data = ow._synth_solid_dds("DXT1", 32, 32, 6, (10, 20, 30))
    xml = ow._texture_override_xml("NURedeemer", data)
    assert '<Texture id="NURedeemer">' in xml
    assert 'uri:ea.com:eala:asset' in xml
    b64 = xml.split("<Payload>")[1].split("</Payload>")[0]
    assert _b64.b64decode(b64) == data


def test_gallery_dds_png_rewrap_roundtrips_no_deps():
    """The uncompressed DDS->PNG tier is a pure-stdlib REWRAP (no Blender, no Pillow) — the common
    menu-UI need (menu/UI art is A8R8G8B8) must work on bare WSL. A synth uncompressed DDS must
    rewrap to a valid PNG whose pixels round-trip (mask-driven channel order), with a smaller
    thumbnail. No game data, no image library."""
    import struct, zlib
    dds = ow._synth_solid_dds("", 8, 4, 1, (255, 0, 255))      # A8R8G8B8 solid magenta
    w, h, rgba = ow._dds_uncompressed_to_rgba(dds)
    assert (w, h) == (8, 4)
    assert list(rgba[:4]) == [255, 0, 255, 255]                # R,G,B,A — channel order from masks
    full, thumb = ow._dds_uncompressed_png_pair(dds, 256)
    assert full[:8] == b"\x89PNG\r\n\x1a\n"
    pw, ph, bd, ct = struct.unpack_from(">IIBB", full, 16)     # IHDR: width,height,bitdepth,colortype
    assert (pw, ph, bd, ct) == (8, 4, 8, 6)                    # 8-bit RGBA
    # Decode the IDAT and confirm the first pixel survived the round-trip.
    off, idat = 8, b""
    while off < len(full):
        ln = struct.unpack_from(">I", full, off)[0]
        if full[off + 4:off + 8] == b"IDAT":
            idat = full[off + 8:off + 8 + ln]
        off += 12 + ln
    raw = zlib.decompress(idat)
    assert raw[0] == 0 and list(raw[1:5]) == [255, 0, 255, 255]
    # A big image gets a genuinely smaller thumbnail (not just CSS-scaled).
    big = ow._synth_solid_dds("", 512, 512, 1, (10, 20, 30))
    _f, tn = ow._dds_uncompressed_png_pair(big, 64)
    tw, th = struct.unpack_from(">II", tn, 16)
    assert max(tw, th) == 64


def test_gallery_rewrap_rejects_compressed_and_is_not_a_decoder():
    """The stdlib rewrap handles ONLY uncompressed pixels — a compressed (DXT) DDS must be REFUSED
    with a reason (it routes to Blender), proving no DXT/BC decoder was forked into the CLI
    (invariant 3)."""
    dxt = ow._synth_solid_dds("DXT1", 8, 8, 1, (255, 0, 255))
    try:
        ow._dds_uncompressed_to_rgba(dxt)
        assert False, "expected a skip for a compressed DDS"
    except ow._TexSkip as sk:
        assert sk.kind == "invalid"


def test_gallery_classify_buckets_and_count_reconciliation():
    """Enumerate->bucket must reconcile with `openwrath find --type <T>` (same `_find_hits` filter,
    invariant 3): the Texture bucket == the Texture-typed entries; an OnDemandTexture is bucketed as
    a reference (not a texture, not a failure); a sub-image resolves its atlas from the manifest
    refs. No record is dropped."""
    entries = [
        {"inst": "TexA", "type": "Texture", "name": "Texture:TexA", "iid": 1, "refs": []},
        {"inst": "TexB", "type": "Texture", "name": "Texture:TexB", "iid": 2, "refs": []},
        {"inst": "OdC", "type": "OnDemandTexture", "name": "OnDemandTexture:OdC", "iid": 3, "refs": []},
        {"inst": "SubD", "type": "PackedTextureImage", "name": "PackedTextureImage:SubD",
         "iid": 4, "refs": [(0, 1)]},                          # -> atlas TexA (iid 1)
        {"inst": "Other", "type": "GameObject", "name": "GameObject:Other", "iid": 5, "refs": []},
    ]
    idx = {"entries": entries, "by_iid": {e["iid"]: e for e in entries}}
    b = ow._gallery_classify(idx)
    assert [e["inst"] for e in b["textures"]] == ["TexA", "TexB"]
    assert len(b["textures"]) == len(ow._find_hits(idx, "", "Texture"))     # reconciles with `find`
    assert [e["inst"] for e in b["ondemand"]] == ["OdC"]                    # reference, not failure
    assert b["subimages"][0][0]["inst"] == "SubD" and b["subimages"][0][1] == "TexA"


def test_gallery_index_html_has_every_section_no_silent_drop():
    """The contact sheet must surface EVERY bucket (produced / sub-image / reference / skipped) with
    honest counts — invariant 5: no record silently absent."""
    entries = [
        {"name": "TexA", "type": "Texture", "stream": "mainmenu", "width": 64, "height": 64,
         "fourcc": "", "uncompressed": True, "bitcount": 32,
         "dds_rel": "mainmenu__TexA.dds", "png_rel": "mainmenu__TexA.png",
         "thumb_rel": "mainmenu__TexA.thumb.png", "status": "png"},
        {"name": "TexZ", "type": "Texture", "stream": "mainmenu", "width": 32, "height": 32,
         "fourcc": "DXT1", "uncompressed": False, "bitcount": 0,
         "dds_rel": "mainmenu__TexZ.dds", "png_rel": None, "thumb_rel": None, "status": "dds-only"},
    ]
    subimages = [({"inst": "SubD", "type": "PackedTextureImage"}, "TexA", "mainmenu")]
    references = [("OdC", "mainmenu")]
    skips = [("TexZ", "mainmenu", "compressed DXT/BC — Blender not on PATH")]
    counts = {"found": 4, "png": 1, "dds_only": 1, "subimages": 1, "references": 1, "skipped": 1}
    html = ow._gallery_index_html(Path("/x"), ["mainmenu"], entries, subimages, references, skips, counts)
    assert html.startswith("<!doctype html>")
    for token in ("TexA", "mainmenu__TexA.png", "mainmenu__TexA.dds",   # produced tile + links
                  "SubD", "TexA",                                       # atlas sub-image + its atlas
                  "OdC", "streamed",                                    # reference
                  "TexZ", "Blender not on PATH"):                       # skipped-with-reason
        assert token in html, f"missing from gallery HTML: {token!r}"


def test_gallery_rawasset_fallback_is_a_clean_skip_not_a_crash():
    """Regression: a record typed `Texture` in the manifest can decode to a `<RawAsset>` fallback
    (the decompiler raw-dumped it — hit on the `map` stream's AUGarArmor). `parse_texture` rejects it;
    the gallery must bucket that as skip-with-reason, never let the ValueError abort the whole sweep.
    Guards (a) the trigger (parse_texture raises on a non-Texture root) and (b) the reason-cleaning
    that strips the tmp path so the skip line reads cleanly."""
    sys.path.insert(0, str(OPENWRATH.parent.parent / "blender"))
    from openwrath_import import w3x_xml as wx
    tmp = Path(tempfile.mkdtemp(prefix="ow-rawasset-")) / "Texture.AUGarArmor.xml"
    tmp.write_text('<?xml version="1.0"?>\n'
                   '<AssetDeclaration xmlns="uri:ea.com:eala:asset">\n'
                   '  <RawAsset id="AUGarArmor"><Data>deadbeef</Data></RawAsset>\n'
                   '</AssetDeclaration>\n', encoding="utf-8")
    try:
        wx.parse_texture(str(tmp))
        assert False, "parse_texture must reject a <RawAsset> root (the trigger)"
    except ValueError as e:
        assert "RawAsset" in str(e)
        reason = str(e).split(": ", 1)[-1]          # the gallery's reason-cleaning
        assert reason.startswith("not a Texture") and str(tmp) not in reason   # tmp path stripped


def test_gallery_blender_batch_skips_when_absent_or_empty():
    """The compressed tier is skip-if-absent: with no jobs (or no Blender) the batch is a no-op that
    returns the empty produced-set — the caller keeps those as DDS-only, never fails."""
    assert ow._blender_png_batch({"openwrath": "/x"}, [], print) == set()


def test_ensure_texture_project_scaffolds_toml_and_gitignore():
    """A new project is scaffolded with a static_mod mod.toml and a .gitignore that keeps the
    user's edited DDS / overlay local (boundary: zero-EA, no edited pixels in git)."""
    tmp = Path(tempfile.mkdtemp(prefix="ow-texproj-"))
    proj = tmp / "RedeemerSkin"
    with _muted():
        got = ow._ensure_texture_project(str(proj), "static_mod")
    assert got == proj.resolve()
    toml = (proj / "mod.toml").read_text()
    assert 'stream = "static_mod"' in toml and 'name = "RedeemerSkin"' in toml
    gi = (proj / ".gitignore").read_text()
    assert "dist-local/" in gi and "*.dds" in gi


def test_add_source_line_preserves_other_toml_content():
    """Adding a source must PRESERVE a [strings] table (and not duplicate) — `_write_mod_spec`
    would have dropped it, so the override authoring uses a careful in-place edit instead."""
    tmp = Path(tempfile.mkdtemp(prefix="ow-texsrc-"))
    proj = tmp
    (proj / "mod.toml").write_text(
        '[mod]\nname = "m"\nstream = "static_mod"\nsources = ["src/a.xml"]\n\n'
        '[strings]\n"UNIT:Foo" = "Bar"\n', encoding="utf-8")
    ow._add_source_line(proj, "src/Texture.NURedeemer.xml")
    ow._add_source_line(proj, "src/Texture.NURedeemer.xml")   # idempotent
    import tomllib
    doc = tomllib.loads((proj / "mod.toml").read_text())
    assert doc["mod"]["sources"] == ["src/a.xml", "src/Texture.NURedeemer.xml"]
    assert doc["strings"]["UNIT:Foo"] == "Bar"   # [strings] survived


def test_encode_image_fails_clearly_without_an_encoder(monkeypatch=None):
    """With no external encoder on PATH, the image path must exit with an ACTIONABLE message
    (name the tool + the --solid fallback) — the encoder is an external dependency (boundary)."""
    saved = ow._detect_dds_encoder
    ow._detect_dds_encoder = lambda: None
    try:
        ow._encode_image_to_dds("/nonexistent.png", "/tmp/out.dds",
                                fourcc="DXT1", mips=10, width=512, height=512)
        assert False, "expected SystemExit when no encoder is present"
    except SystemExit as e:
        msg = str(e)
        assert "nvcompress" in msg and "--solid" in msg
    finally:
        ow._detect_dds_encoder = saved


def _fake_cfg_with_skudef(tmp):
    install = tmp / "install"
    install.mkdir(parents=True, exist_ok=True)
    sku = install / "CNC3EP1_english_1.09.SkuDef"
    sku.write_text("mod-game CNC3\nadd-big CNC3EP1.big\nadd-config Core\\config.txt\n",
                   encoding="utf-8")
    return {"install_skudef": str(sku), "game_install": str(install)}, sku


def test_mod_activate_then_deactivate_swaps_the_skudef():
    """activate must back up the pristine SkuDef and ADD exactly our add-config line; deactivate
    must REMOVE exactly that line (the papercut the 0030 test did by hand, now reversible)."""
    tmp = Path(tempfile.mkdtemp(prefix="ow-activate-"))
    cfg, sku = _fake_cfg_with_skudef(tmp)
    saved_rc, saved_gr = ow.read_config, ow.game_running
    ow.read_config = lambda: cfg
    ow.game_running = lambda: False
    try:
        line = ow._win_mods_skudef_line("RedeemerSkin")
        with _muted():
            ow.cmd_mod_activate(argparse.Namespace(name="RedeemerSkin", force=False))
        text = sku.read_text()
        assert line in text, "activate added the add-config line"
        assert (sku.with_name(sku.name + ".openwrath-orig")).exists(), "pristine backup made"
        # idempotent: second activate does not duplicate
        with _muted():
            ow.cmd_mod_activate(argparse.Namespace(name="RedeemerSkin", force=False))
        assert sku.read_text().count(line) == 1
        with _muted():
            ow.cmd_mod_deactivate(argparse.Namespace(name="RedeemerSkin", all=False, force=False))
        assert line not in sku.read_text(), "deactivate removed the line"
        # original content intact (add-big line still present)
        assert "add-big CNC3EP1.big" in sku.read_text()
    finally:
        ow.read_config, ow.game_running = saved_rc, saved_gr


def test_mod_deactivate_all_restores_pristine_skudef():
    """`deactivate --all` restores the pristine pre-OpenWrath SkuDef backup verbatim."""
    tmp = Path(tempfile.mkdtemp(prefix="ow-deall-"))
    cfg, sku = _fake_cfg_with_skudef(tmp)
    pristine = sku.read_text()
    saved_rc, saved_gr = ow.read_config, ow.game_running
    ow.read_config = lambda: cfg
    ow.game_running = lambda: False
    try:
        with _muted():
            ow.cmd_mod_activate(argparse.Namespace(name="A", force=False))
            ow.cmd_mod_activate(argparse.Namespace(name="B", force=False))
        assert sku.read_text() != pristine
        with _muted():
            ow.cmd_mod_deactivate(argparse.Namespace(name=None, all=True, force=False))
        assert sku.read_text() == pristine
    finally:
        ow.read_config, ow.game_running = saved_rc, saved_gr


# A REALISTIC retail SkuDef: Windows CRLF line endings, a `set-exe`, Core + Patch `add-config`s, and
# a trailing `add-search-path`. Written as raw bytes so the CRLF is exact (read_text would hide it).
_REALISTIC_SKUDEF = (
    "mod-game CNC3\r\n"
    "set-exe RetailExe\\CNC3EP1.exe\r\n"
    "add-bigs-from GameFilesPathEP1\r\n"
    "add-config Core\\1.0\\CommandAndConquer3.SkuDef\r\n"
    "add-config Patch\\1.3\\CNC3EP1_1.3.SkuDef\r\n"
    "add-search-path .\r\n"
)


def _fake_cfg_with_crlf_skudef(tmp):
    install = tmp / "install"
    install.mkdir(parents=True, exist_ok=True)
    sku = install / "CNC3EP1_english_1.3.SkuDef"
    sku.write_bytes(_REALISTIC_SKUDEF.encode("utf-8"))      # exact CRLF bytes
    return {"install_skudef": str(sku), "game_install": str(install)}, sku


def _rows(sku):
    """Decode without newline translation, split on the file's own CRLF, drop the trailing empty."""
    text = sku.read_bytes().decode("utf-8")
    rows = text.split("\r\n")
    return [r for r in rows if r != ""]


def test_mod_activate_preserves_crlf_and_places_above_core():
    """activate on a REAL CRLF SkuDef must (a) insert the overlay add-config right AFTER set-exe and
    ABOVE every Core/Patch add-config (finding 0017 — a line below Core is silently ignored), and
    (b) PRESERVE the file's CRLF line endings — a silent CRLF→LF rewrite breaks the pristine backup
    and `deactivate --all` restore (invariant 1). Also: a STALE line left at the bottom by an older
    append-style activate is REPOSITIONED to the top, not left where the engine ignores it."""
    tmp = Path(tempfile.mkdtemp(prefix="ow-crlf-"))
    cfg, sku = _fake_cfg_with_crlf_skudef(tmp)
    saved_rc, saved_gr = ow.read_config, ow.game_running
    ow.read_config = lambda: cfg
    ow.game_running = lambda: False
    try:
        line = ow._win_mods_skudef_line("CRLFMod")
        with _muted():
            ow.cmd_mod_activate(argparse.Namespace(name="CRLFMod", force=False))

        raw = sku.read_bytes()
        # (b) CRLF preserved: there is no bare LF that is not part of a CRLF.
        assert b"\r\n" in raw, "CRLF present"
        assert raw.replace(b"\r\n", b"") .count(b"\n") == 0, \
            "a bare LF leaked in — EA's CRLF was silently rewritten to LF"

        rows = _rows(sku)
        assert rows.count(line) == 1, ("exactly one overlay line", rows)
        i_line = rows.index(line)
        i_exe = next(i for i, r in enumerate(rows) if r.strip().lower().startswith("set-exe"))
        cores = [i for i, r in enumerate(rows)
                 if r.strip().lower().startswith("add-config") and i != i_line]
        # (a) right after set-exe, and above EVERY Core/Patch add-config
        assert i_line == i_exe + 1, (i_line, i_exe, rows)
        assert all(i_line < c for c in cores), (i_line, cores, rows)

        # stale bottom line: simulate an older append-style activate, then re-activate.
        with _muted():
            ow.cmd_mod_deactivate(argparse.Namespace(name="CRLFMod", all=False, force=False))
        stale = sku.read_bytes().decode("utf-8")
        sku.write_bytes((stale + line + "\r\n").encode("utf-8"))   # append at the very bottom
        assert _rows(sku)[-1] == line, "stale line is at the bottom before re-activate"
        with _muted():
            ow.cmd_mod_activate(argparse.Namespace(name="CRLFMod", force=False))
        rows2 = _rows(sku)
        assert rows2.count(line) == 1, ("repositioned, not duplicated", rows2)
        i_exe2 = next(i for i, r in enumerate(rows2) if r.strip().lower().startswith("set-exe"))
        assert rows2.index(line) == i_exe2 + 1, ("stale bottom line moved to the top", rows2)

        # deactivate also preserves CRLF.
        with _muted():
            ow.cmd_mod_deactivate(argparse.Namespace(name="CRLFMod", all=False, force=False))
        raw2 = sku.read_bytes()
        assert line not in sku.read_bytes().decode("utf-8"), "deactivate removed the line"
        assert raw2.replace(b"\r\n", b"").count(b"\n") == 0, "deactivate preserved CRLF"
    finally:
        ow.read_config, ow.game_running = saved_rc, saved_gr


# --- Priority A/B: host-aware install path + WSL mods_dir resolution ----------------------
# The make-or-break parity item: an activated mod's add-config line must point where the GAME
# PROCESS reads its Documents. Linux+Proton runs the game in Wine as `steamuser`; WSL runs it
# NATIVELY on Windows as the REAL user (steamuser does not exist there). is_wsl()/WSL_MNT and the
# filesystem are mocked — no real WSL, no game. (In-game load stays a human-checklist item.)

def test_mnt_to_winpath_is_inverse_and_rejects_non_mnt():
    """mnt_to_winpath turns a /mnt mount back into the Windows path the native game resolves, and
    returns None for anything NOT under the mount (e.g. a Proton-prefix path) — so callers detect
    the host FROM the resolved path instead of blanket-replacing. Round-trips winpath_to_mnt."""
    sb = Sandbox()
    try:
        mnt = sb.tmp / "mnt"
        sb.set_wsl(mnt)
        assert ow.mnt_to_winpath(mnt / "c/Users/Gamer/Documents") == "C:\\Users\\Gamer\\Documents"
        assert ow.mnt_to_winpath(mnt / "d/SteamLibrary") == "D:\\SteamLibrary"
        assert ow.mnt_to_winpath(mnt / "c") == "C:\\"                      # drive root
        win = "C:\\Users\\Gamer\\OneDrive\\Documents"
        assert ow.mnt_to_winpath(ow.winpath_to_mnt(win)) == win           # inverse of the forward map
        # a Proton-prefix path is NOT under /mnt -> None (keep the steamuser form):
        assert ow.mnt_to_winpath(
            Path("/home/u/.steam/pfx/drive_c/users/steamuser/Documents")) is None
    finally:
        sb.close()


def test_skudef_line_is_host_aware_proton_vs_native_windows():
    """Priority A: the add-config line targets where the GAME reads its Documents.
      * Proton: mods_dir is a prefix path (not /mnt) -> the steamuser form, UNCHANGED.
      * WSL native Windows: mods_dir is a /mnt mount -> the REAL user's Windows Documents, with a
        OneDrive redirect carried through automatically (derived from the actual install target)."""
    sb = Sandbox()
    try:
        mnt = sb.tmp / "mnt"
        sb.set_wsl(mnt)
        steamuser = ("add-config C:\\users\\steamuser\\Documents\\" + WINE_DOCS_NAME
                     + "\\Mods\\M\\M.skudef")
        # no cfg (legacy) and a Proton prefix mods_dir both keep the steamuser form:
        assert ow._win_mods_skudef_line("M") == steamuser
        proton_cfg = {"mods_dir": "/x/pfx/drive_c/users/steamuser/Documents/"
                      + WINE_DOCS_NAME + "/Mods"}
        assert ow._win_mods_skudef_line("M", proton_cfg) == steamuser
        # WSL plain Documents -> the real user, NOT steamuser:
        wsl_cfg = {"mods_dir": str(mnt / "c/Users/Gamer/Documents" / WINE_DOCS_NAME / "Mods")}
        assert ow._win_mods_skudef_line("M", wsl_cfg) == (
            "add-config C:\\Users\\Gamer\\Documents\\" + WINE_DOCS_NAME + "\\Mods\\M\\M.skudef")
        assert "steamuser" not in ow._win_mods_skudef_line("M", wsl_cfg)
        # WSL OneDrive-redirected Documents -> carried through:
        od_cfg = {"mods_dir": str(mnt / "c/Users/Gamer/OneDrive/Documents"
                                  / WINE_DOCS_NAME / "Mods")}
        assert ow._win_mods_skudef_line("M", od_cfg) == (
            "add-config C:\\Users\\Gamer\\OneDrive\\Documents\\" + WINE_DOCS_NAME
            + "\\Mods\\M\\M.skudef")
    finally:
        sb.close()


def test_find_mods_dir_wsl_resolves_plain_and_onedrive():
    """Priority B: find_mods_dir_wsl finds Mods under plain Documents AND under OneDrive-redirected
    Documents (the common modern-Windows layout the old scan missed). Plain is preferred when both
    exist (the classic location)."""
    sb = Sandbox()
    try:
        mnt = sb.tmp / "mnt"
        sb.set_wsl(mnt)
        # OneDrive-only user resolves via the OneDrive branch:
        od = mnt / "c/Users/Gamer/OneDrive/Documents" / WINE_DOCS_NAME / "Mods"
        od.mkdir(parents=True)
        assert ow.find_mods_dir_wsl() == od
        # add a plain-Documents Mods too -> plain is preferred (listed first):
        plain = mnt / "c/Users/Gamer/Documents" / WINE_DOCS_NAME / "Mods"
        plain.mkdir(parents=True)
        assert ow.find_mods_dir_wsl() == plain
    finally:
        sb.close()


def test_ensure_mods_dir_wsl_creates_when_missing():
    """Priority B: a fresh user has no Mods/ — ensure_mods_dir_wsl(create=True) makes it at the best
    candidate (a Documents root that already holds the game folder) so `mod activate` has a target.
    Without create it stays None; it never invents a dir when no Windows user is visible."""
    sb = Sandbox()
    try:
        mnt = sb.tmp / "mnt"
        sb.set_wsl(mnt)
        assert ow.ensure_mods_dir_wsl(create=True) is None       # no drives mounted -> nothing to do
        game = mnt / "c/Users/Gamer/Documents" / WINE_DOCS_NAME   # game folder exists, no Mods/ yet
        game.mkdir(parents=True)
        assert ow.find_mods_dir_wsl() is None                     # not resolved yet
        assert ow.ensure_mods_dir_wsl(create=False) is None       # detect-only never creates
        made = ow.ensure_mods_dir_wsl(create=True)
        assert made == game / "Mods" and made.is_dir()            # created at the game folder
        assert ow.find_mods_dir_wsl() == made                     # now resolves
    finally:
        sb.close()


def test_detect_wsl_hints_mods_dir_creation_when_absent():
    """Priority B: when no Mods/ exists yet under WSL, `detect` leaves mods_dir unset but prints a
    concrete 'create it here' hint (the candidate path) so the user can give `mod activate` a target."""
    sb = Sandbox()
    try:
        mnt = sb.tmp / "mnt"
        lay = make_wsl_tree(mnt)
        import shutil as _sh
        _sh.rmtree(lay["mods"])                                   # remove the Mods/, keep the game folder
        sb.set_wsl(mnt)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            ow.cmd_detect(argparse.Namespace())
        out = buf.getvalue()
        assert "no Mods folder found yet" in out
        assert str(mnt / "c/Users/Gamer/Documents" / WINE_DOCS_NAME / "Mods") in out
        assert ow.read_config().get("mods_dir", "") == ""         # left unset (not fabricated)
    finally:
        sb.close()


def test_mod_activate_wsl_targets_real_user_documents_and_reverses():
    """Priority A end-to-end (mocked): under WSL the activate line names the REAL user's Documents
    (never steamuser), and deactivate removes exactly that line — the two agree because both derive
    from the resolved /mnt mods_dir via the single _win_mods_skudef_line (invariant 3)."""
    tmp = Path(tempfile.mkdtemp(prefix="ow-wsl-activate-"))
    sb = Sandbox()
    try:
        mnt = sb.tmp / "mnt"
        sb.set_wsl(mnt)
        mods = mnt / "c/Users/Gamer/Documents" / WINE_DOCS_NAME / "Mods"
        cfg, sku = _fake_cfg_with_skudef(tmp)
        cfg["mods_dir"] = str(mods)
        saved_rc, saved_gr = ow.read_config, ow.game_running
        ow.read_config = lambda: cfg
        ow.game_running = lambda: False
        try:
            with _muted():
                ow.cmd_mod_activate(argparse.Namespace(name="WSLMod", force=False))
            text = sku.read_text()
            assert "C:\\Users\\Gamer\\Documents" in text and "steamuser" not in text
            with _muted():
                ow.cmd_mod_deactivate(argparse.Namespace(name="WSLMod", all=False, force=False))
            assert "WSLMod" not in sku.read_text()                # deactivate matched + removed it
            assert "add-big CNC3EP1.big" in sku.read_text()       # untouched content preserved
        finally:
            ow.read_config, ow.game_running = saved_rc, saved_gr
    finally:
        sb.close()


# --- modkit reliability batch 1: legible errors + correct mod check (D1/D2/D3) -----------
# Provenance: the compiler-failure expected values come from a REAL failing compile captured once
# (modkit/tests/fixtures/compile_fail_formatexception.*, a BinaryAssetBuilder run on an EA SDK asset,
# paths anonymized) — ground truth, not "what the code prints". The severity rule is tested against the
# format + the proven-working override structure (the hitscan/fastbuild overlay, which builds and runs
# in-game per findings 0017/0031), with a negative control for each downgrade.

FIXTURES = HERE / "fixtures"


class _FakeProc:
    """A stand-in for a completed subprocess result (what _compiler_error consumes)."""
    def __init__(self, stdout="", stderr=""):
        self.stdout, self.stderr = stdout, stderr


def _load_compile_fixture():
    out = (FIXTURES / "compile_fail_formatexception.stdout.txt").read_text(encoding="utf-8")
    err = (FIXTURES / "compile_fail_formatexception.stderr.txt").read_text(encoding="utf-8")
    return out, err


def test_compiler_error_surfaces_real_cause_and_asset():
    """D1(i): the shared extractor leads with the REAL cause (the FormatException), not the benign Mvp.Xml/
    ExpressionEvaluator startup notices or the art 'Treating it as empty' lines, and names the asset in
    flight (Type:Instance + file). Expected substrings are ground truth from the captured compile."""
    out, err = _load_compile_fixture()
    msg = ow._compiler_error(_FakeProc(out, err))
    assert "System.FormatException" in msg                       # the real cause leads
    assert "GameObject:MG_NOD_DisruptionGenerator" in msg        # the asset in flight is named
    assert "MG_NOD_DisruptionGenerator.xml" in msg               # and its source file
    # benign startup noise must NOT be surfaced as the cause:
    assert "XIncludingReader" not in msg and "Could not load ExpressionEvaluator" not in msg
    assert "Treating it as empty" not in msg


def test_error_lines_filters_benign_and_skips_dangling_warnings():
    """D1(ii): benign-only output yields NO error. And a dangling-ref line (emitted by the compiler as a
    *Warning:*, verified in AssetDeclarationDocument.TraceWarning) is NOT captured by _error_lines — so the
    scope-driven dangling-ref severity (finding 0015) is never bypassed by the generic error path."""
    out, _ = _load_compile_fixture()
    benign = "\n".join(l for l in out.splitlines()
                       if any(b in l for b in ow._BENIGN_DIAG) or "started" in l or "Loading" in l)
    assert ow._error_lines(benign) == []                         # benign-only -> no error
    # a real dangling-ref warning line must not be mistaken for an error:
    dang = "[00:00:01.0] Warning: Unknown asset 'AttributeModifier:Foo' referenced from 'GameObject:Bar'"
    assert ow._error_lines(dang) == []
    # exactly one real error in the whole captured compile (the FormatException):
    assert len(ow._error_lines(out)) == 1


def test_error_lines_folds_xsd_validation_detail():
    """D4 (finding 0033): an XSD-validation failure prints a `Critical: XML validation error
    encountered in '<file>':` HEADER with the real cause on the following INDENTED, un-timestamped
    lines. _error_lines must FOLD that detail into the message, so the user sees WHAT was wrong
    ('incomplete content … expected Nrm') instead of just the useless header. Provenance: the
    fixture is real BinaryAssetBuilder output from compiling a W3DMesh whose triangles lacked the
    schema-required <Nrm> (the exact 0033 blocker)."""
    out = (FIXTURES / "compile_fail_xsd_validation.stdout.txt").read_text(encoding="utf-8")
    lines = ow._error_lines(out)
    joined = "\n".join(lines)
    # the detail is surfaced, not just the header:
    assert "incomplete content" in joined
    assert "expected: 'Nrm'" in joined
    # the detail rides on the SAME message as its header (one folded diagnostic, not two):
    folded = next(l for l in lines if l.startswith("XML validation error encountered"))
    assert "incomplete content" in folded and "expected: 'Nrm'" in folded
    # benign Linux startup notices are still filtered out:
    assert not any("XIncludingReader" in l for l in lines)
    assert not any("ExpressionEvaluator" in l for l in lines)
    # _compiler_error leads with the folded cause (the user's one legible message):
    msg = ow._compiler_error(_FakeProc(out, ""))
    assert "expected: 'Nrm'" in msg


def test_error_lines_does_not_fold_exception_stack_trace():
    """The fold is scoped to the XSD-validation header ONLY: a framework exception is also
    followed by indented lines (its stack trace), and those must stay OUT of the message —
    the cause is the exception line itself. Guards the D4 fold against swallowing stacks."""
    out, _ = _load_compile_fixture()
    lines = ow._error_lines(out)
    assert len(lines) == 1                                   # still exactly one real error
    assert lines[0].startswith("System.FormatException")     # the exception line, unadorned
    assert "at System.Text.StringBuilder" not in lines[0]    # NOT the stack-trace continuation
    assert "Tracer.cs:line" not in lines[0]


def test_compiler_error_unstructured_falls_back_to_nonempty_tail():
    """D1(iii): output with no structured error line still returns a non-empty bounded tail — output is
    never silently hidden, we just can't lead with a cause."""
    noise = "progress... " * 400
    msg = ow._compiler_error(_FakeProc(noise, ""))
    assert msg and msg.strip()                                   # never empty
    assert ow._compiler_error(_FakeProc("", "")) == "(subprocess produced no output)"


def test_base_inherited_downgrade_rule_with_negative_controls():
    """D3a/D3b: the fault-attribution rule that kills the false positives WITHOUT loosening the check.
    POSITIVE (false positives that must become warnings): an inheritFrom override whose body does not name
    the flagged thing — an EA base unnamed module, or a dangling ref inherited from the base.
    NEGATIVE CONTROLS (must still be errors): a fresh/REPLACE declaration (no inheritFrom) with its own
    unnamed module; an inheritFrom override that itself authors the module/ref; a user's own dangling ref.
    Provenance: the real fastbuild override shape + the rule (format)."""
    fastbuild = '<GameObject id="GDIPowerPlant" inheritFrom="GDIPowerPlant" BuildTime="1" BuildCost="0" />'
    # false positives -> inherited (downgrade to warn):
    assert ow._is_base_inherited(fastbuild, "StructureUnpackUpdate") is True
    assert ow._is_base_inherited(fastbuild, "OCL_NODVeinDetonationTrigger") is True
    # a GameObject the user doesn't declare at all -> not the user's fault -> inherited:
    assert ow._is_base_inherited(None, "StructureUnpackUpdate") is True
    # NEGATIVE CONTROL 1: fresh (REPLACE) asset with its OWN unnamed module -> real error:
    fresh = '<GameObject id="New"><Behaviors><StructureUnpackUpdate TimeToUnpack="1"/></Behaviors></GameObject>'
    assert ow._is_base_inherited(fresh, "StructureUnpackUpdate") is False
    # NEGATIVE CONTROL 2: inheritFrom override that itself authors the module -> real error:
    authored = '<GameObject id="X" inheritFrom="X"><Behaviors><StructureUnpackUpdate/></Behaviors></GameObject>'
    assert ow._is_base_inherited(authored, "StructureUnpackUpdate") is False
    # NEGATIVE CONTROL 3: a user's own dangling reference in a fresh asset -> real error:
    usermade = '<GameObject id="X"><WeaponSet Weapon="TotallyFakeWeapon"/></GameObject>'
    assert ow._is_base_inherited(usermade, "TotallyFakeWeapon") is False


def test_declared_block_text_reuses_toplevel_extractor():
    """_declared_block_text returns the user's own block for an id (via the shared _find_toplevel_block),
    and None when the id isn't declared here — the input to the fault-attribution rule above."""
    tmp = Path(tempfile.mkdtemp(prefix="ow-blk-"))
    src = tmp / "s.xml"
    src.write_text('<?xml version="1.0"?>\n<AssetDeclaration xmlns="uri:ea.com:eala:asset">\n'
                   '\t<GameObject id="GDIPowerPlant" inheritFrom="GDIPowerPlant" BuildTime="1" />\n'
                   '</AssetDeclaration>\n', encoding="utf-8")
    blk = ow._declared_block_text(src, "GDIPowerPlant")
    assert blk and "inheritFrom=" in blk and "BuildTime" in blk
    assert ow._declared_block_text(src, "NotDeclaredHere") is None


def test_parse_xml_tolerates_double_dash_comment_and_names_malformed():
    """D3c: a '--' inside an XML comment — which the compiler tolerates — must NOT abort the modkit with a
    bare ParseError. _parse_xml tolerates it (strips comments and retries); a GENUINELY malformed file
    still fails, but with a named, actionable error (file:line:col + hint), never a bare stack."""
    tmp = Path(tempfile.mkdtemp(prefix="ow-xml-"))
    dashed = tmp / "dashed.xml"
    dashed.write_text('<?xml version="1.0"?>\n<AssetDeclaration xmlns="uri:ea.com:eala:asset">\n'
                      '  <!-- fastbuild -- lowers cost -- test -->\n'
                      '  <WeaponTemplate id="Foo" inheritFrom="Foo" />\n</AssetDeclaration>\n',
                      encoding="utf-8")
    assert ow.declared_overrides(dashed) == ["Foo"]              # tolerated, not aborted
    bad = tmp / "bad.xml"
    bad.write_text('<?xml version="1.0"?>\n<AssetDeclaration><Unclosed></AssetDeclaration>\n', encoding="utf-8")
    try:
        ow.declared_overrides(bad)
        assert False, "expected SystemExit on genuinely malformed XML"
    except SystemExit as e:
        text = str(e)
        assert "bad.xml" in text and ":2:" in text               # named file + position
        assert "hint" in text.lower()                            # actionable hint, not a bare stack


def test_actionable_hint_suggests_joinaction_for_duplicate_module():
    """A genuine same-name module collision ('has 2 modules with the same name', from GameObjectVerifier) gets
    an appended, actionable `xai:joinAction` hint; unrelated errors get nothing. Provenance: the compiler
    source's message string. The hint is purely additive — _check_sources appends it to the error, never
    changing severity. (A plain duplicate *id* usually merges by id — finding 0001 — so this fires only on a
    real collision the joiner can't merge, where joinAction is exactly the fix.)"""
    collide = "GameObject GDIFoo has 2 modules with the same name ModuleTag_Draw in file src/Foo.xml"
    hint = ow._actionable_hint(collide)
    assert 'joinAction="Replace"' in hint and '"Remove"' in hint
    assert ow._actionable_hint("Some unrelated schema error: bad field") == ""


def test_parse_xml_non_strict_returns_none_instead_of_aborting():
    """strict=False (optional/unreadable files, e.g. a StringHashes table) returns None rather than SystemExit,
    while still tolerating `--`-in-comment; strict=True (the default) aborts with a named error. Both policies
    share ONE parser + message (invariant 3)."""
    tmp = Path(tempfile.mkdtemp(prefix="ow-xmlns-"))
    bad = tmp / "bad.xml"
    bad.write_text("<Open><Unclosed></Open>", encoding="utf-8")
    assert ow._parse_xml(bad, strict=False) is None          # skip, don't abort
    assert ow._parse_xml(tmp / "does-not-exist.xml", strict=False) is None
    dashed = tmp / "d.xml"
    dashed.write_text("<r><!-- a -- b --><k Hash='1' Text='x'/></r>", encoding="utf-8")
    root = ow._parse_xml(dashed, strict=False)               # --in-comment tolerated even when non-strict
    assert root is not None and root.tag == "r"


# --- stream explorer (live streams + find in a specific stream) --------------------------
# Synthetic bigs (make_big) stand in for the game's archives; no EA content. The real end-to-end
# oracle (streams LIVE flips across `mod activate`/`deactivate`) was run against the install; here we
# reproduce the SAME flip decidably from synthetic .version bytes — LIVE is READ, never assumed.

def _fake_stream_world(root: Path, *, mod_active: bool):
    """A fake install: a base/patch big (static→_common_2, global→_common_2) + an installed mod big
    (static→_mod). The master SkuDef includes the mod's add-config only when mod_active. Returns cfg."""
    gi = root / "install" / "Core" / "1.2"
    gi.mkdir(parents=True)
    (gi / "patch2.big").write_bytes(make_big({
        "data\\static.version": b"_common_2\n",
        "data\\static_common_2.manifest": b"basemanifest",
        "data\\global.version": b"_common_2\n",
        "data\\global_common_2.manifest": b"g",
        "data\\maps\\official\\m\\map.version": b"_2\n",      # NESTED — must be ignored by the scanner
    }))
    mods = root / "mods"
    mdir = mods / "mymod"
    mdir.mkdir(parents=True)
    (mdir / "mymod.big").write_bytes(make_big({
        "data\\static.version": b"_mod\n",
        "data\\static_mod.manifest": b"overlaymanifest",
    }))
    sku = root / "CNC3EP1_english_1.3.SkuDef"
    lines = ["set-exe RetailExe\\1.3\\cnc3ep1.dat"]
    if mod_active:
        lines.append("add-config C:\\users\\steamuser\\Documents\\"
                     "Command & Conquer 3 Kane's Wrath\\Mods\\mymod\\mymod.skudef")
    lines.append("add-config Core\\1.2\\config.txt")
    sku.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"game_install": str(root / "install"), "mods_dir": str(mods), "install_skudef": str(sku)}


def test_scan_big_reads_top_level_versions_and_manifests():
    """_scan_big reads a big's stream manifests + TOP-LEVEL data\\<family>.version (raw bytes), and ignores
    nested per-map/UI .version files. One scanner, read straight from the archive (no extract chatter)."""
    tmp = Path(tempfile.mkdtemp(prefix="ow-scan-"))
    big = tmp / "p.big"
    big.write_bytes(make_big({
        "data\\static.version": b"_mod\n",
        "data\\static_mod.manifest": b"M",
        "data\\maps\\x\\map.version": b"_2\n",
    }))
    sc = ow._scan_big(big)
    assert sc["versions"] == {"static": b"_mod\n"}          # top-level only
    assert "static_mod" in sc["manifests"] and sc["manifests"]["static_mod"] == 1
    assert "map" not in sc["versions"]                       # nested .version excluded
    assert ow._scan_big(tmp / "nonexistent.big") is None


def test_version_postfix_and_live_rank():
    """LIVE postfix is decoded from raw .version bytes; an overlay (_mod) outranks the patch chain, and a
    higher _common_N outranks a lower one (running patch, invariant 4)."""
    assert ow._version_postfix(b"_mod\n") == "_mod"
    assert ow._version_postfix(b"_common_2\r\n") == "_common_2"
    assert ow._version_postfix(b"") == "" and ow._version_postfix(None) == ""
    assert ow._live_rank("_mod") > ow._live_rank("_common_2") > ow._live_rank("_common_1") > ow._live_rank("_common")


def test_active_mod_dirs_reads_live_skudef():
    """Active mods come from the live master SkuDef's add-config \\Mods\\<name>\\ lines — present only when
    activated. This is why the LIVE label flips on activate/deactivate."""
    tmp = Path(tempfile.mkdtemp(prefix="ow-amd-"))
    cfg_on = _fake_stream_world(tmp / "on", mod_active=True)
    cfg_off = _fake_stream_world(tmp / "off", mod_active=False)
    assert [n for n, _ in ow._active_mod_dirs(cfg_on)] == ["mymod"]
    assert ow._active_mod_dirs(cfg_off) == []


def test_live_streams_overlay_wins_and_flips_on_activation():
    """THE decidable flip (CI-safe mirror of the activate/deactivate oracle): with the mod ACTIVE, the
    static family LIVE is static_mod attributed to the overlay (finding 0017); with it inactive, LIVE falls
    back to the base static_common_2 — read from .version bytes, not the _VERSION_POSTFIX constant. A family
    the mod doesn't touch (global) stays on the base either way."""
    tmp = Path(tempfile.mkdtemp(prefix="ow-live-"))
    on = ow._live_streams(_fake_stream_world(tmp / "on", mod_active=True))
    off = ow._live_streams(_fake_stream_world(tmp / "off", mod_active=False))
    assert on["active_mods"] == ["mymod"]
    assert on["families"]["static"]["live_stream"] == "static_mod"
    assert on["families"]["static"]["via"] == "overlay:mymod"
    assert off["active_mods"] == []
    assert off["families"]["static"]["live_stream"] == "static_common_2"
    assert off["families"]["static"]["via"] == "base"
    # a family the overlay doesn't touch is the base in both states:
    assert on["families"]["global"]["live_stream"] == "global_common_2"
    assert off["families"]["global"]["live_stream"] == "global_common_2"


def test_locate_stream_big_reaches_base_and_prefers_active_overlay():
    """find/inspect can target a BASE stream (located in the install), and when a stream is provided by both
    an active overlay mod and elsewhere, the active overlay (the live one) is chosen."""
    tmp = Path(tempfile.mkdtemp(prefix="ow-loc-"))
    cfg = _fake_stream_world(tmp, mod_active=True)
    base_big, label = ow._locate_stream_big(cfg, "static_common_2", None)
    assert base_big.name == "patch2.big" and label == "install"
    ovl_big, ovl_label = ow._locate_stream_big(cfg, "static_mod", None)
    assert ovl_big.name == "mymod.big" and ovl_label == "mod:mymod"
    try:
        ow._locate_stream_big(cfg, "no_such_stream", None)
        assert False, "expected SystemExit for an absent stream"
    except SystemExit:
        pass


# --- Phase 0: the machine-readable --json seam (the add-on's clean backend) ---------------
# The Blender asset browser consumes STRUCTURED CLI output, never scraped human text
# (blender-integration.md §3). These gates fix the JSON schema so the add-on can rely on it,
# and prove `find --json` returns the SAME asset set as `find` (they share _find_hits — parity
# by construction, asserted here so a future refactor can't silently diverge them).

class _FakeBig:
    def __init__(self, name): self.name = name


def _mk_idx(stream, big_name, rows):
    """A minimal load_stream_index-shaped idx from (name, type, inst) rows — enough for _find_hits/
    _find_hit_json without needing a real V5 manifest (mirrors how _compiler_error is unit-tested
    with a _FakeProc). The name split matches load_stream_index's own ('Type:Instance')."""
    entries = []
    for name, typ, inst in rows:
        entries.append({"name": name, "type": typ, "inst": inst,
                        "tid": 0, "iid": 0, "th": 0, "ih": 0, "refs": []})
    return {"entries": entries, "big": _FakeBig(big_name), "stream": stream, "target": "install"}


def test_find_hits_filters_dedupes_and_sorts():
    """_find_hits: case-insensitive substring on the INSTANCE, optional type restriction, one hit per unique
    full name, name-sorted. The single source both find paths use (invariant 3)."""
    idx = _mk_idx("static_common", "s.big", [
        ("GameObject:NODAvatar", "GameObject", "NODAvatar"),
        ("W3DContainer:NODAvatar", "W3DContainer", "NODAvatar"),   # same inst, different type -> distinct name
        ("GameObject:GDIAvatarDummy", "GameObject", "GDIAvatarDummy"),
        ("GameObject:GDIMARV", "GameObject", "GDIMARV"),
        ("OnDemandTexture:avatar_body", "OnDemandTexture", "avatar_body"),  # 'avatar' substring, lowercase
    ])
    names = [e["name"] for e in ow._find_hits(idx, "avatar", None)]
    assert names == ["GameObject:GDIAvatarDummy", "GameObject:NODAvatar",
                     "OnDemandTexture:avatar_body", "W3DContainer:NODAvatar"]   # sorted, all 'avatar' hits
    typed = [e["name"] for e in ow._find_hits(idx, "avatar", "GameObject")]
    assert typed == ["GameObject:GDIAvatarDummy", "GameObject:NODAvatar"]       # type restriction honored
    assert ow._find_hits(idx, "zzz-nomatch", None) == []


def test_find_json_schema_is_stable_and_matches_human_set():
    """find --json emits exactly {name, type, instance, stream, big}, round-trips json.loads, and returns the
    SAME asset set as the human path (both over _find_hits) — the Phase-0 parity gate."""
    import json
    idx = _mk_idx("static_common_2", "patch2.big", [
        ("GameObject:NODAvatar", "GameObject", "NODAvatar"),
        ("W3DMesh:NODAvatar_SKN", "W3DMesh", "NODAvatar_SKN"),
    ])
    hits = ow._find_hits(idx, "avatar", None)
    doc = [ow._find_hit_json(idx, e) for e in hits]
    rt = json.loads(json.dumps(doc))                 # must round-trip as plain JSON
    assert rt == doc
    assert all(set(o) == {"name", "type", "instance", "stream", "big"} for o in rt)   # exact key set
    assert rt[0] == {"name": "GameObject:NODAvatar", "type": "GameObject", "instance": "NODAvatar",
                     "stream": "static_common_2", "big": "patch2.big"}
    # parity: the json asset set is the human asset set (both from _find_hits — can't diverge)
    assert [o["name"] for o in rt] == [e["name"] for e in hits]


def test_streams_json_schema_and_overlay_flag_flip():
    """streams --json: stable {family, live_stream, is_overlay_active, bigs}; is_overlay_active flips with
    activation — run through the REAL _live_streams on synthetic .version bytes (genuine provenance, the same
    oracle-mirror as test_live_streams_overlay_wins_and_flips_on_activation)."""
    import json
    tmp = Path(tempfile.mkdtemp(prefix="ow-strm-json-"))
    on = ow._streams_json(ow._live_streams(_fake_stream_world(tmp / "on", mod_active=True)))
    off = ow._streams_json(ow._live_streams(_fake_stream_world(tmp / "off", mod_active=False)))
    assert json.loads(json.dumps(on)) == on                        # round-trips as plain JSON
    assert all(set(o) == {"family", "live_stream", "is_overlay_active", "bigs"} for o in on)
    byfam_on = {o["family"]: o for o in on}
    byfam_off = {o["family"]: o for o in off}
    assert byfam_on["static"]["live_stream"] == "static_mod" and byfam_on["static"]["is_overlay_active"] is True
    assert byfam_off["static"]["live_stream"] == "static_common_2" and byfam_off["static"]["is_overlay_active"] is False
    assert byfam_on["static"]["bigs"] == ["mymod.big"]             # the live overlay's big provides it
    assert byfam_on["global"]["is_overlay_active"] is False        # untouched family stays base in both


def _scan_trace_format_mismatches(src_root: Path):
    """Yield (file, line, max_index, argcount, fmt) for every Tracer/format call in the C# source whose
    highest `{N}` placeholder index is >= the number of value args — the FormatException-at-runtime class
    (finding 0032). Only literal-string formats are checked (concatenations/variables are skipped, as their
    arg count isn't statically known). CI-safe: reads OpenWrath's OWN source, no EA content."""
    call = re.compile(r'\b(?:_tracer|tracer|Tracer\.\w+)\.'
                      r'(TraceError|TraceWarning|TraceInfo|TraceNote|TraceData|Message|TraceException)\s*\(')

    def split_args(s):
        depth = 0; cur = ''; out = []; instr = False; esc = False; q = ''
        for ch in s:
            if instr:
                cur += ch
                if esc: esc = False
                elif ch == '\\': esc = True
                elif ch == q: instr = False
                continue
            if ch in '"\'':
                instr = True; q = ch; cur += ch
            elif ch in '([{':
                depth += 1; cur += ch
            elif ch in ')]}':
                depth -= 1; cur += ch
            elif ch == ',' and depth == 0:
                out.append(cur); cur = ''
            else:
                cur += ch
        if cur.strip():
            out.append(cur)
        return out

    for f in sorted(src_root.rglob("*.cs")):
        txt = f.read_text(encoding="utf-8", errors="replace")
        for m in call.finditer(txt):
            i = m.end(); depth = 1; j = i; instr = False; esc = False; q = ''
            while j < len(txt) and depth > 0:
                ch = txt[j]
                if instr:
                    if esc: esc = False
                    elif ch == '\\': esc = True
                    elif ch == q: instr = False
                else:
                    if ch in '"\'': instr = True; q = ch
                    elif ch == '(': depth += 1
                    elif ch == ')': depth -= 1
                j += 1
            args = split_args(txt[i:j - 1])
            if not args:
                continue
            sm = re.match(r'^"((?:[^"\\]|\\.)*)"$', args[0].strip())
            if not sm:
                continue
            fmt = sm.group(1).replace("{{", "").replace("}}", "")
            idxs = [int(x) for x in re.findall(r'\{(\d+)[,:}]', fmt)]
            if idxs and max(idxs) >= len(args) - 1:
                yield (str(f), txt[:m.start()].count("\n") + 1, max(idxs), len(args) - 1, sm.group(1)[:70])


def test_no_tracer_format_arg_mismatch_in_source():
    """Regression for finding 0032 (generalized): NO Tracer format call in the C# source may reference a
    `{N}` placeholder beyond its argument count — that throws FormatException at runtime and aborts a
    compile (it was `{3}` with 3 args in GameDataVerifier/Plugin.cs). This guards the whole bug class, not
    the one instance. Provenance: the .NET String.Format contract (placeholder index must be < arg count)."""
    src_root = OPENWRATH.parent.parent / "source"
    if not src_root.is_dir():
        return  # source tree not present (e.g. packaged modkit only) — nothing to lint
    bad = list(_scan_trace_format_mismatches(src_root))
    assert not bad, "format-string arg-count mismatch(es) (FormatException at runtime):\n" + "\n".join(
        f"  {Path(f).name}:{ln}  max{{{mx}}} but {n} args :: {fmt}" for f, ln, mx, n, fmt in bad)


# --- fetch-sdk (EA official schema fetch -> place -> verify) -----------------------------
def _make_fetchsdk_repo(tmp: Path) -> Path:
    """A minimal sandbox 'repo' for fetch-sdk: the REAL verify-inputs.py + a tracked overlay + empty schemas/kw.
    openwrath_dir() is redirected here so nothing touches the actual repo tree."""
    import shutil
    repo = tmp / "repo"
    (repo / "tools").mkdir(parents=True)
    shutil.copy2(OPENWRATH.parent.parent / "tools" / "verify-inputs.py", repo / "tools" / "verify-inputs.py")
    (repo / "schemas/kw/overlay").mkdir(parents=True)
    (repo / "schemas/kw/overlay" / "x.overlay.xml").write_text("<SchemaOverlay/>")
    return repo


def make_ea_schema_fixture(base: Path) -> Path:
    """A tiny stand-in for EA's 'Kanes Wrath/Schemas/' subtree (the clone layout fetch-sdk reads)."""
    sch = base / "Kanes Wrath" / "Schemas"
    (sch / "Sub").mkdir(parents=True)
    (sch / "CnC3Types.xsd").write_text("<?xml version='1.0'?><xs:schema/>")
    (sch / "Sub" / "Other.xsd").write_text("<?xml version='1.0'?><xs:schema/>")
    return base


def _seed_schema_baseline(repo: Path):
    """Seed repo/inputs.sha256 from the already-placed schema tree (what a maintainer does once vs a clean set)."""
    import subprocess
    xsd = repo / "schemas/kw/xsd" / "CnC3Types.xsd"
    env = dict(os.environ, KW_SCHEMA=str(xsd))
    r = subprocess.run(["python3", str(repo / "tools" / "verify-inputs.py"),
                        "--baseline", "--root", "schema", "--i-verified-this-set-is-clean"],
                       env=env, capture_output=True, text=True)
    assert r.returncode == 0, f"baseline seed failed: {r.stderr or r.stdout}"


def test_fetch_sdk_places_tree_and_sets_config():
    """fetch-sdk --from <local fixture> places the xsd tree under schemas/kw/xsd/ (preserving layout) and
    points the schema config at the placed CnC3Types.xsd. No network."""
    sb = Sandbox()
    saved = ow.openwrath_dir
    try:
        repo = _make_fetchsdk_repo(sb.tmp)
        ow.openwrath_dir = lambda: repo
        fix = make_ea_schema_fixture(sb.tmp / "ea")
        with _muted():
            rc = ow.cmd_fetch_sdk(argparse.Namespace(with_xml=False, force=False, from_dir=str(fix)))
        assert rc == 0
        assert (repo / "schemas/kw/xsd/CnC3Types.xsd").exists()
        assert (repo / "schemas/kw/xsd/Sub/Other.xsd").exists(), "subfolder layout must be preserved"
        assert ow.read_config().get("schema") == str(repo / "schemas/kw/xsd/CnC3Types.xsd")
    finally:
        ow.openwrath_dir = saved
        sb.close()


def test_fetch_sdk_verifies_green_when_matching_baseline():
    """When the placed tree matches inputs.sha256, fetch-sdk re-verifies clean (exit 0)."""
    sb = Sandbox()
    saved = ow.openwrath_dir
    try:
        repo = _make_fetchsdk_repo(sb.tmp)
        ow.openwrath_dir = lambda: repo
        fix = make_ea_schema_fixture(sb.tmp / "ea")
        with _muted():
            ow.cmd_fetch_sdk(argparse.Namespace(with_xml=False, force=False, from_dir=str(fix)))
        _seed_schema_baseline(repo)                 # baseline now matches the fixture bytes
        with _muted():                              # re-fetch identical bytes -> verify GREEN
            rc = ow.cmd_fetch_sdk(argparse.Namespace(with_xml=False, force=True, from_dir=str(fix)))
        assert rc == 0
    finally:
        ow.openwrath_dir = saved
        sb.close()


def test_fetch_sdk_refuses_on_drift():
    """A single flipped byte vs the baseline makes fetch-sdk REFUSE (loud SystemExit) — never auto-accept
    (CLAUDE.md invariant 4; it must not re-baseline to silence drift)."""
    sb = Sandbox()
    saved = ow.openwrath_dir
    try:
        repo = _make_fetchsdk_repo(sb.tmp)
        ow.openwrath_dir = lambda: repo
        fix = make_ea_schema_fixture(sb.tmp / "ea")
        with _muted():
            ow.cmd_fetch_sdk(argparse.Namespace(with_xml=False, force=False, from_dir=str(fix)))
        _seed_schema_baseline(repo)
        # Drift the fixture (as if a wrong commit / corrupted download), then re-fetch.
        (fix / "Kanes Wrath/Schemas/CnC3Types.xsd").write_text("<?xml version='1.0'?><xs:schema >TAMPERED</xs:schema>")
        raised = False
        try:
            with _muted():
                ow.cmd_fetch_sdk(argparse.Namespace(with_xml=False, force=True, from_dir=str(fix)))
        except SystemExit as e:
            raised = True
            assert "DRIFT" in str(e) or "drift" in str(e).lower()
        assert raised, "fetch-sdk must refuse (SystemExit) when the fetched schema drifts from the baseline"
    finally:
        ow.openwrath_dir = saved
        sb.close()


def test_fetch_sdk_no_clobber_without_force():
    """With an existing non-empty schemas/kw/xsd/, fetch-sdk refuses unless --force (and does not re-download)."""
    sb = Sandbox()
    saved = ow.openwrath_dir
    try:
        repo = _make_fetchsdk_repo(sb.tmp)
        ow.openwrath_dir = lambda: repo
        fix = make_ea_schema_fixture(sb.tmp / "ea")
        with _muted():
            ow.cmd_fetch_sdk(argparse.Namespace(with_xml=False, force=False, from_dir=str(fix)))
        raised = False
        try:
            with _muted():
                ow.cmd_fetch_sdk(argparse.Namespace(with_xml=False, force=False, from_dir=str(fix)))
        except SystemExit as e:
            raised = True
            assert "already exists" in str(e)
        assert raised, "fetch-sdk must refuse to clobber an existing schema tree without --force"
        # --force re-places cleanly.
        with _muted():
            rc = ow.cmd_fetch_sdk(argparse.Namespace(with_xml=False, force=True, from_dir=str(fix)))
        assert rc == 0
    finally:
        ow.openwrath_dir = saved
        sb.close()


def test_fetch_sdk_byo_path_gitignored_overlay_tracked():
    """The staging guarantee: the REAL repo gitignores the BYO schema path (so a fetch never stages EA bytes),
    while the OpenWrath-owned overlay IS trackable. Encodes the zero-EA + invariant-1 contract directly."""
    import subprocess
    repo = OPENWRATH.parent.parent
    if not (repo / ".git").exists():
        return  # not a git checkout (e.g. packaged modkit) — nothing to assert
    ign = subprocess.run(["git", "-C", str(repo), "check-ignore", "schemas/kw/xsd/CnC3Types.xsd"],
                         capture_output=True, text=True)
    assert ign.returncode == 0, "schemas/kw/xsd/ must be gitignored (BYO; EA bytes never committed)"
    trk = subprocess.run(["git", "-C", str(repo), "check-ignore", "schemas/kw/overlay/authoring-completions.overlay.xml"],
                         capture_output=True, text=True)
    assert trk.returncode != 0, "schemas/kw/overlay/ must be trackable (owned schema overlay, not ignored)"


# --- WSL setup-path hardening (Bug A: init must not crawl the slow /mnt Windows drive) ----
def test_init_wsl_skips_mnt_crawl_and_already_resolved_keys():
    """Bug A: under WSL, `init`'s BYO phase must (a) NOT os.walk the big Windows roots (/mnt/.../Program
    Files, /mnt/.../Users) — the 9p crawl that hangs — nor any /mnt install root, and (b) skip the candidate
    walk entirely for a key already resolved in config. is_wsl()/WSL_MNT are mocked; no real WSL needed."""
    sb = Sandbox()
    try:
        mnt = sb.tmp / "mnt"
        make_wsl_tree(mnt)                       # game install on /mnt + c/Users/* already exist
        for d in (mnt / "c/Program Files", mnt / "c/Program Files (x86)"):
            d.mkdir(parents=True, exist_ok=True)
        sb.set_wsl(mnt)
        # Pre-resolve `schema` in config (as `fetch-sdk` does) so init must NOT walk for it.
        schema = sb.home / "placed/xsd/CnC3Types.xsd"
        schema.parent.mkdir(parents=True)
        schema.write_text("<?xml version='1.0'?><xs:schema/>")
        ow.write_config({"schema": str(schema)})
        # Spy the BYO candidate search: record which keys trigger it and with which roots.
        seen_keys, seen_roots = [], []
        orig = ow._byo_candidates
        def spy(key, roots):
            seen_keys.append(key)
            seen_roots.append([str(Path(r)) for r in roots])
            return []
        ow._byo_candidates = spy
        try:
            with _muted():
                rc = ow.cmd_init(argparse.Namespace(non_interactive=True, yes=False))
        finally:
            ow._byo_candidates = orig
        assert rc == 0
        # (b) an already-resolved key is never walked.
        assert "schema" not in seen_keys, f"init walked for an already-set key: {seen_keys}"
        # (a) no search root is on the slow /mnt mount (Program Files / Users / the /mnt game install).
        flat = [r for roots in seen_roots for r in roots]
        assert flat, "expected init to still search for the unresolved BYO keys"
        assert not any(str(mnt) in r for r in flat), f"init searched a slow /mnt root: {flat}"
        for bad in ("Program Files", "Users"):
            assert not any(bad in r for r in flat), f"init searched a slow Windows dir ({bad}): {flat}"
    finally:
        sb.close()


def test_init_native_still_searches_install_and_prefix():
    """Native Linux is unchanged: install/prefix (local, fast) stay in the BYO search roots."""
    sb = Sandbox()
    try:
        t = make_native_steam(sb.home)
        seen_roots = []
        orig = ow._byo_candidates
        def spy(key, roots):
            seen_roots.append([str(Path(r)) for r in roots])
            return []
        ow._byo_candidates = spy
        try:
            with _muted():
                rc = ow.cmd_init(argparse.Namespace(non_interactive=True, yes=False))
        finally:
            ow._byo_candidates = orig
        assert rc == 0
        flat = [r for roots in seen_roots for r in roots]
        assert any(str(t["install"]) == r for r in flat), f"native install must stay a search root: {flat}"
    finally:
        sb.close()


# --- Bug B: the opt-in authoring XML must not read as schema-baseline drift ---------------
def test_verify_inputs_excludes_overlay_and_xml_from_schema_root():
    """Bug B core: `verify-inputs --root schema` must exclude BOTH the owned overlay/ AND the opt-in xml/
    (the `sdk` input, not part of the pinned schema baseline), while a genuine xsd mismatch STILL refuses."""
    import subprocess
    sb = Sandbox()
    try:
        repo = _make_fetchsdk_repo(sb.tmp)        # ships tools/verify-inputs.py + a tracked overlay/
        xsd = repo / "schemas/kw/xsd"; xsd.mkdir(parents=True)
        (xsd / "CnC3Types.xsd").write_text("<?xml version='1.0'?><xs:schema/>")
        xml = repo / "schemas/kw/xml"; xml.mkdir(parents=True)
        (xml / "GlobalData").mkdir()
        (xml / "GlobalData/Armor.xml").write_text("<AssetDeclaration/>")   # un-baselined authoring XML
        vi = repo / "tools/verify-inputs.py"
        env = dict(os.environ, KW_SCHEMA=str(xsd / "CnC3Types.xsd"))
        def run():
            return subprocess.run(["python3", str(vi), "--root", "schema"],
                                  env=env, capture_output=True, text=True)
        # Seed the baseline (xsd only) with overlay/ + xml/ already on disk.
        r = subprocess.run(["python3", str(vi), "--baseline", "--root", "schema",
                            "--i-verified-this-set-is-clean"], env=env, capture_output=True, text=True)
        assert r.returncode == 0, r.stderr or r.stdout
        baseline = (repo / "inputs.sha256").read_text()
        assert "schema:xsd/CnC3Types.xsd" in baseline, baseline
        assert "schema:overlay" not in baseline, "overlay/ must NOT be baselined as BYO"
        assert "schema:xml" not in baseline, "xml/ must NOT be baselined as the schema BYO"
        # Verify is GREEN with overlay/ + xml/ present (both excluded from the schema-root walk).
        assert run().returncode == 0, "verify must ignore overlay/ and xml/ under the schema root"
        # A real xsd mismatch MUST still refuse (drift code 5) — detection not weakened.
        (xsd / "CnC3Types.xsd").write_text("TAMPERED")
        assert run().returncode == 5, "a genuine xsd drift must still refuse (exit 5)"
    finally:
        sb.close()


def test_fetch_sdk_with_xml_green_places_warns_and_sets_both_keys():
    """Bug B end-to-end: `fetch-sdk --with-xml` verifies the xsd GREEN, places the XML, WARNS it is not
    baseline-verified, exits 0, and sets BOTH config keys (schema + sdk). No network (local --from)."""
    sb = Sandbox()
    saved = ow.openwrath_dir
    try:
        repo = _make_fetchsdk_repo(sb.tmp)
        ow.openwrath_dir = lambda: repo
        fix = make_ea_schema_fixture(sb.tmp / "ea")
        xmlsub = fix / "Kanes Wrath" / "Xml"
        (xmlsub / "GlobalData").mkdir(parents=True)
        (xmlsub / "GlobalData/Armor.xml").write_text("<AssetDeclaration/>")
        # First place xsd-only + seed the baseline from it (what a maintainer does once).
        with _muted():
            ow.cmd_fetch_sdk(argparse.Namespace(with_xml=False, force=False, from_dir=str(fix)))
        _seed_schema_baseline(repo)
        # Now fetch WITH xml: this used to refuse (xml read as drift). It must now succeed.
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = ow.cmd_fetch_sdk(argparse.Namespace(with_xml=True, force=True, from_dir=str(fix)))
        out = buf.getvalue()
        assert rc == 0, out
        assert (repo / "schemas/kw/xml/GlobalData/Armor.xml").exists(), "XML must be placed"
        cfg = ow.read_config()
        assert cfg["schema"] == str(repo / "schemas/kw/xsd/CnC3Types.xsd")
        assert cfg["sdk"] == str(repo / "schemas/kw/xml")
        assert "NOT baseline-verified" in out, "must honestly warn the XML is not baseline-verified"
        assert "DRIFT" not in out and "drift" not in out, "the opt-in XML must not trip drift"
    finally:
        ow.openwrath_dir = saved
        sb.close()


# --- blender-install: install-method-agnostic add-on dir resolution ----------------------
# These mock shutil.which / subprocess.run so no real Blender runs (CI-safe). They assert the
# three behaviors the WSL fix turns on: (1) the add-ons dir is asked of the `blender` binary and
# parsed, (2) with no Blender we fall back to the ~/.config glob, (3) a snap/flatpak-confined
# target whose symlink fails the headless load check is re-installed as a copy.
class _FakeProc:
    def __init__(self, stdout="", stderr=""):
        self.stdout, self.stderr, self.returncode = stdout, stderr, 0


def _patch_blender(addons_path, *, have_blender=True, verify_results=None):
    """Patch shutil.which + subprocess.run to simulate a Blender that reports `addons_path` as its
    add-ons dir and returns `verify_results` (a list of bools, popped per headless load check;
    default: always OK). Returns (restore_fn, calls_dict)."""
    import shutil as _sh, subprocess as _sp
    saved = (_sh.which, _sp.run)
    calls = {"ask": 0, "verify": 0}
    pending = list(verify_results or [])

    def fake_which(name):
        return "/usr/bin/blender" if (have_blender and name == "blender") else None

    def fake_run(cmd, *a, **k):
        expr = cmd[-1]
        if "OWADDONS" in expr:
            calls["ask"] += 1
            return _FakeProc(stdout=f"Blender 5.2.0\nRead prefs\nOWADDONS={addons_path}\n")
        calls["verify"] += 1
        ok = pending.pop(0) if pending else True
        return _FakeProc(stdout=("OWADDON_OK\n" if ok else "Traceback: no module\n"))

    _sh.which, _sp.run = fake_which, fake_run

    def restore():
        _sh.which, _sp.run = saved
    return restore, calls


def test_blender_install_asks_blender_for_the_addons_dir():
    """With Blender on PATH the target add-ons dir is RESOLVED BY ASKING THE BINARY (not the
    ~/.config glob), the add-on is symlinked there, and the headless load check runs — this is the
    install-method-agnostic path that fixes snap/flatpak/tarball/not-yet-created."""
    sb = Sandbox()
    repo = OPENWRATH.parent.parent
    saved_cfg = ow.read_config
    ow.read_config = lambda: {"openwrath": str(repo)}
    addons = sb.home / "some" / "blender" / "addons"   # an arbitrary binary-reported path
    restore, calls = _patch_blender(addons)
    try:
        with _muted():
            rc = ow.cmd_blender_install(argparse.Namespace())
        link = addons / "openwrath_import"
        assert rc == 0
        assert calls["ask"] == 1, "must ask the binary for its add-ons dir"
        assert calls["verify"] >= 1, "must verify the add-on loads headless"
        assert link.is_symlink() and link.resolve() == (repo / "blender" / "openwrath_import"), \
            "symlink the repo add-on into the asked dir (live edits)"
    finally:
        restore()
        ow.read_config = saved_cfg
        sb.close()


def test_blender_install_falls_back_to_glob_without_blender():
    """No `blender` on PATH -> fall back to the ~/.config/blender/<ver>/scripts/addons glob and
    install there, skipping (not failing) the headless load check with a clear note."""
    sb = Sandbox()
    repo = OPENWRATH.parent.parent
    saved_cfg = ow.read_config
    ow.read_config = lambda: {"openwrath": str(repo)}
    # Sandbox points XDG_CONFIG_HOME at tmp/config; create a versioned Blender config there.
    glob_base = Path(os.environ["XDG_CONFIG_HOME"]) / "blender" / "5.2"
    glob_base.mkdir(parents=True)
    restore, calls = _patch_blender(sb.home / "unused", have_blender=False)
    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = ow.cmd_blender_install(argparse.Namespace())
        out = buf.getvalue()
        link = glob_base / "scripts" / "addons" / "openwrath_import"
        assert rc == 0
        assert calls["ask"] == 0 and calls["verify"] == 0, "no Blender -> never shells out"
        assert link.is_symlink(), "install into the glob fallback dir"
        assert "not on PATH" in out, "honest note that the load check was skipped"
    finally:
        restore()
        ow.read_config = saved_cfg
        sb.close()


def test_blender_install_copies_for_strict_snap_confinement():
    """A snap/flatpak-confined add-ons dir whose SYMLINK fails the headless load check (strict
    confinement can't read the repo outside the sandbox) must be re-installed as a COPY and
    re-verified — not left broken."""
    sb = Sandbox()
    repo = OPENWRATH.parent.parent
    saved_cfg = ow.read_config
    ow.read_config = lambda: {"openwrath": str(repo)}
    # A target under ~/snap/... => _is_confined_addons_dir is True. First verify (symlink) FAILS,
    # second verify (copy) succeeds.
    addons = sb.home / "snap" / "blender" / "123" / ".config" / "blender" / "5.2" / "scripts" / "addons"
    restore, calls = _patch_blender(addons, verify_results=[False, True])
    try:
        with _muted():
            rc = ow.cmd_blender_install(argparse.Namespace())
        link = addons / "openwrath_import"
        assert rc == 0
        assert calls["verify"] == 2, "verify symlink, then verify the copy fallback"
        assert not link.is_symlink() and link.is_dir(), "confined target -> real copy, not a symlink"
        assert (link / "__init__.py").is_file(), "the copy carries the add-on package"
    finally:
        restore()
        ow.read_config = saved_cfg
        sb.close()


# --- progress indicator (the one reusable stderr, TTY-aware, no-dep helper) --------------
class _FakeStream:
    """A stand-in for sys.stderr/stdout: records every write + answers isatty() as told."""

    def __init__(self, tty: bool):
        self._tty = tty
        self.buf: list[str] = []

    def write(self, s):
        self.buf.append(s)
        return len(s)

    def flush(self):
        pass

    def isatty(self):
        return self._tty

    @property
    def text(self) -> str:
        return "".join(self.buf)


@contextlib.contextmanager
def _patched_std(err_tty: bool, out_tty: bool = True, progress: bool = True):
    """Swap sys.stderr/stdout for fakes and set the master progress switch, restoring all three.
    Progress writes to the module's `sys`, which is THE sys module — so patching sys.* here is what
    the helper sees. stdout is a fake too so a test can PROVE nothing leaks to it."""
    ferr, fout = _FakeStream(err_tty), _FakeStream(out_tty)
    saved_err, saved_out, saved_prog = sys.stderr, sys.stdout, ow._PROGRESS
    sys.stderr, sys.stdout, ow._PROGRESS = ferr, fout, progress
    try:
        yield ferr, fout
    finally:
        sys.stderr, sys.stdout, ow._PROGRESS = saved_err, saved_out, saved_prog


def test_progress_tty_draws_live_bar_on_stderr_only():
    """On a TTY the helper draws a live single-line '\\r' bar with '[i/N] (pct%)' to STDERR, and
    writes NOTHING to stdout (stdout carries --json / payloads / piped output)."""
    with _patched_std(err_tty=True) as (ferr, fout):
        with ow.Progress("job", total=4, unit="x") as p:
            p.set(1, suffix="a")
            p.set(2, suffix="b")
    t = ferr.text
    assert "\r" in t, "TTY -> a carriage-return live line"
    assert "1/4" in t and "2/4" in t, "known total -> [i/N]"
    assert "25.0%" in t and "50.0%" in t, "1-decimal percentage on a known total"
    assert "[" in t and "]" in t, "a real bar with brackets"
    assert "a" in t and "b" in t and "x" in t, "suffix + unit shown"
    assert fout.text == "", "progress must NEVER touch stdout"


def test_progress_nontty_is_silent_no_cr_spam():
    """On a non-TTY (pipe / redirect / CI) the helper emits NO '\\r' spam — it stays fully silent so
    piped/scripted output is never corrupted."""
    with _patched_std(err_tty=False) as (ferr, fout):
        with ow.Progress("job", total=10, unit="x") as p:
            for i in range(1, 11):
                p.set(i, suffix=f"item{i}")
    assert ferr.text == "", "non-TTY -> silent (no \\r spam, no partial output)"
    assert fout.text == "", "and nothing on stdout either"


def test_progress_no_progress_switch_silences_even_on_a_tty():
    """--no-progress / the master switch off means silence even on an interactive terminal."""
    with _patched_std(err_tty=True, progress=False) as (ferr, fout):
        with ow.Progress("job", total=5) as p:
            p.set(3, suffix="mid")
    assert ferr.text == "", "switch off -> no progress even on a TTY"
    assert fout.text == ""


def test_progress_unknown_total_counts_up_without_a_fake_percentage():
    """An unknown total (an rglob generator) shows an honest count-up spinner — never a bar and
    never a percentage that could falsely imply completion (invariant 5)."""
    with _patched_std(err_tty=True) as (ferr, _fout):
        with ow.Progress("scan", unit="bigs") as p:   # total omitted -> count-up
            p.step(suffix="a.big")
            p.step(suffix="b.big")
    t = ferr.text
    assert "%" not in t, "no fake percentage on a count-up"
    assert "[" not in t and "]" not in t, "no bar on an unknown total"
    assert "1" in t and "2" in t, "the running count is shown"
    assert any(c in t for c in "|/-\\"), "a spinner advances"


def test_progress_close_clears_the_line_and_is_idempotent():
    """Completion erases the live line cleanly (ends by returning the cursor to column 0) and a
    second close() is a harmless no-op."""
    with _patched_std(err_tty=True) as (ferr, _fout):
        p = ow.Progress("job", total=2)
        p.set(1)
        p.close()
        n_after_first = len(ferr.buf)
        p.close()
    assert ferr.text.endswith("\r"), "the clear sequence returns to column 0"
    assert len(ferr.buf) == n_after_first, "second close() writes nothing (idempotent)"


def test_progress_is_failure_safe_and_never_crashes_the_work():
    """A broken stderr must not take the real work down — the helper swallows the error and disables
    itself (the task matters, the bar doesn't)."""
    class _BoomStream:
        def isatty(self):
            return True

        def write(self, s):
            raise IOError("boom")

        def flush(self):
            pass

    saved_err, saved_prog = sys.stderr, ow._PROGRESS
    sys.stderr, ow._PROGRESS = _BoomStream(), True
    try:
        p = ow.Progress("job", total=3)
        p.set(1)            # must not raise
        p.step(suffix="x")  # must not raise
        p.close()           # must not raise
        assert p.active is False, "a render failure disables further attempts"
    finally:
        sys.stderr, ow._PROGRESS = saved_err, saved_prog


def test_progress_bar_never_paints_a_false_hundred_percent_before_done():
    """An early break (count < total) must NOT show a full bar or 100% — the honest-bar rule."""
    with _patched_std(err_tty=True) as (ferr, _fout):
        with ow.Progress("scan", total=100) as p:
            p.set(3, suffix="found-early")   # stopped at 3/100
    t = ferr.text
    assert "3/100" in t and "3.0%" in t, "reflects items actually done"
    assert "100.0%" not in t, "no false completion before the work is done"


# --- runner (used when pytest is absent) -------------------------------------------------
def test_footprint_concept_hint():
    """The concept-map points a VISIBLE property at its off-name controller (health bar -> Geometry),
    and returns None for a concept with no special controller."""
    assert "Geometry" in ow._concept_hint("health")[0]
    assert "Geometry" in ow._concept_hint("healthbar")[0]   # alias
    assert "ParticleSysBone" in ow._concept_hint("contrail")[0]  # alias -> trail
    assert ow._concept_hint("laser") is None


def test_footprint_parse_draw_modules():
    """A draw's <Model>, bone references (single + space-separated list) and AttachToBoneInAnotherModule
    are pulled out per draw, sibling-sliced, tolerating multiline tags."""
    xml = (
        '<Draws>\n'
        '  <ScriptedModelDraw id="ModuleTag_01">\n'
        '    <ModelConditionState><Model\n Name="Main_SKN" /></ModelConditionState>\n'
        '    <WeaponFireFXBone BoneName="FX_GUN" />\n'
        '  </ScriptedModelDraw>\n'
        '  <ScriptedModelDraw id="ModuleTag_FX"\n'
        '      AttachToBoneInAnotherModule="Bone_Main01"\n'
        '      ExtraPublicBone="B_L1 B_R1">\n'
        '    <ModelConditionState><Model Name="FXBones" />\n'
        '      <ParticleSysBone BoneName="B_L1" FXParticleSystemTemplate="Contrail" />\n'
        '      <ParticleSysBone BoneName="B_R1" FXParticleSystemTemplate="Contrail" />\n'
        '    </ModelConditionState>\n'
        '  </ScriptedModelDraw>\n'
        '</Draws>\n'
    )
    draws = ow._parse_draw_modules(xml)
    assert [d["id"] for d in draws] == ["ModuleTag_01", "ModuleTag_FX"]
    main, fx = draws
    assert main["models"] == ["Main_SKN"] and main["bones"] == ["FX_GUN"]
    assert fx["models"] == ["FXBones"]
    assert fx["bones"] == ["B_L1", "B_R1"]        # ParticleSysBone BoneName + ExtraPublicBone list, de-duped
    assert fx["attach"] == ["Bone_Main01"]


def test_footprint_resolve_draws_flags_cross_skeleton():
    """The payload: a draw whose bones live in a SEPARATE model's hierarchy is flagged cross_skeleton, and
    a model whose container references a differently-named hierarchy (SKN->SKL) still resolves via refs."""
    entries = [
        {"name": "W3DContainer:MAIN_SKN", "iid": 1, "refs": [(0, 10)]},   # -> hierarchy iid 10
        {"name": "W3DHierarchy:MAIN_SKL", "iid": 10, "refs": []},
        {"name": "W3DMesh:MAIN_SKN.MESH", "iid": 2, "refs": []},
        {"name": "W3DContainer:FXBONES", "iid": 3, "refs": [(0, 30)]},
        {"name": "W3DHierarchy:FXBONES", "iid": 30, "refs": []},
        {"name": "W3DMesh:FXBONES.PLANE", "iid": 4, "refs": []},
    ]
    idx = {"entries": entries, "by_iid": {e["iid"]: e for e in entries}}
    # name-differing hierarchy resolves through the container's refs
    assert ow._resolve_model_assets(idx, "Main_SKN")["hierarchy"] == ["W3DHierarchy:MAIN_SKL"]

    xml = (
        '<Draws>\n'
        '  <ScriptedModelDraw id="ModuleTag_01"><Model Name="Main_SKN" />\n'
        '    <WeaponFireFXBone BoneName="FX_GUN" /></ScriptedModelDraw>\n'
        '  <ScriptedModelDraw id="ModuleTag_FX" AttachToBoneInAnotherModule="Bone_Main01">\n'
        '    <Model Name="FXBones" />\n'
        '    <ParticleSysBone BoneName="B_L1" /><ParticleSysBone BoneName="B_R1" />\n'
        '  </ScriptedModelDraw>\n'
        '</Draws>\n'
    )
    graph = ow._resolve_unit_draws(idx, xml)
    assert graph["primary_hierarchy"] == "W3DHierarchy:MAIN_SKL"
    by_id = {d["id"]: d for d in graph["draws"]}
    assert by_id["ModuleTag_01"]["bone_hierarchy"] == "W3DHierarchy:MAIN_SKL"
    assert by_id["ModuleTag_01"]["cross_skeleton"] is False
    assert by_id["ModuleTag_FX"]["bone_hierarchy"] == "W3DHierarchy:FXBONES"
    assert by_id["ModuleTag_FX"]["cross_skeleton"] is True   # the trap: bones in a different skeleton


def _roots(*fragments):
    """Parse synthetic AssetDeclaration fragments to ElementTree roots (what the audit functions consume).
    Tests the pure audit LOGIC; the real CLI reaches these via the shared ow._parse_xml."""
    import xml.etree.ElementTree as ET
    ns = 'xmlns="uri:ea.com:eala:asset"'
    return [ET.fromstring(f"<AssetDeclaration {ns}>{frag}</AssetDeclaration>") for frag in fragments]


def test_weapon_audit_special_fx_flags_preattackfx():
    """#3 (finding 0052): a weapon fired by WeaponFireSpecialAbilityUpdate that relies on PreAttackFX is
    WARNed (EA's shipped special weapons declare FireFX); FireFX is OK; both is a NOTE; an undeclared weapon
    is INFO. Cross-file: the updater and the weapon can be in different roots."""
    roots = _roots(
        '<GameObject id="U"><Behaviors>'
        '<WeaponFireSpecialAbilityUpdate id="Upd_Bad" SpecialWeapon="WBad"/>'
        '<WeaponFireSpecialAbilityUpdate id="Upd_Good" SpecialWeapon="WGood"/>'
        '<WeaponFireSpecialAbilityUpdate id="Upd_Both" SpecialWeapon="WBoth"/>'
        '<WeaponFireSpecialAbilityUpdate id="Upd_Miss" SpecialWeapon="WAbsent"/>'
        '</Behaviors></GameObject>',
        '<WeaponTemplate id="WBad" PreAttackFX="FX_X"/>'
        '<WeaponTemplate id="WGood" FireFX="FX_Y"/>'
        '<WeaponTemplate id="WBoth" PreAttackFX="FX_X" FireFX="FX_Y"/>',
    )
    weapons, special = ow._weapons_and_special_fires(roots)
    assert set(special) == {"WBad", "WGood", "WBoth", "WAbsent"}
    lvl = {f["weapon"]: f["level"] for f in ow._audit_special_fx(weapons, special)}
    assert lvl == {"WBad": "warn", "WGood": "ok", "WBoth": "note", "WAbsent": "info"}


def test_weapon_audit_radius_hits_flags_neutral_collateral():
    """#4 (finding 0052): a radius weapon whose affiliation scope includes NEUTRALS (or is unset) and whose
    nuggets neither Exclude nor 0%-scale the neutral kinds is cautioned; ENEMIES scope, an Exclude, or a
    0%-scalar each clear it. Non-radius weapons are never cautioned."""
    def caution_of(frag):
        weapons, _ = ow._weapons_and_special_fires(_roots(frag))
        return ow._audit_radius_hits(weapons)[0]["caution"]

    assert caution_of('<WeaponTemplate id="W"><Nuggets>'
                      '<DamageNugget Damage="5" Radius="100" DamageType="EXPLOSION"/>'
                      '</Nuggets></WeaponTemplate>') is not None           # unset scope -> caution
    assert caution_of('<WeaponTemplate id="W" RadiusDamageAffects="ENEMIES"><Nuggets>'
                      '<DamageNugget Damage="5" Radius="100"/></Nuggets></WeaponTemplate>') is None  # ENEMIES
    assert caution_of('<WeaponTemplate id="W" RadiusDamageAffects="ALLIES ENEMIES NEUTRALS"><Nuggets>'
                      '<DamageNugget Damage="5" Radius="100">'
                      '<SpecialObjectFilter Exclude="TIBERIUM TIBERIUM_FIELD CRYSTALS"/>'
                      '</DamageNugget></Nuggets></WeaponTemplate>') is None  # excluded
    assert caution_of('<WeaponTemplate id="W"><Nuggets>'
                      '<DamageNugget Damage="5" Radius="100">'
                      '<DamageScalarDetails Scalar="0%">'
                      '<Filter Include="TIBERIUM TIBERIUM_FIELD CRYSTALS"/>'
                      '</DamageScalarDetails></DamageNugget></Nuggets></WeaponTemplate>') is None  # 0%-scaled
    assert caution_of('<WeaponTemplate id="W"><Nuggets>'
                      '<DamageNugget Damage="5" DamageType="BULLET"/>'
                      '</Nuggets></WeaponTemplate>') is None               # no Radius -> not a radius weapon


def _wx():
    """The shared art-asset parser module (the same one the CLI's frames tracer imports). Imported by name
    so Python registers it in sys.modules — @dataclass needs that (3.14) — exactly as the CLI's _w3x does."""
    import importlib
    p = str(OPENWRATH.parent.parent / "blender" / "openwrath_import")
    if p not in sys.path:
        sys.path.insert(0, p)
    return importlib.import_module("w3x_xml")


def test_frames_fixup_diag_reads_stored_scale():
    """_fixup_diag echoes (M00,M11,M22) from a pivot's FixupMatrix verbatim; (1,1,1) when absent."""
    wx = _wx()
    scaled = wx.Pivot(name="B1", parent=0, rotation=(0, 0, 0, 1), translation=(0, 0, 0),
                      fixup=[1.25, 0, 0, 0, 0, 1.25, 0, 0, 0, 0, 1.25, 0, 0, 0, 0, 0])
    plain = wx.Pivot(name="ROOT", parent=-1, rotation=(0, 0, 0, 1), translation=(0, 0, 0), fixup=None)
    assert ow._fixup_diag(scaled) == (1.25, 1.25, 1.25)
    assert ow._fixup_diag(plain) == (1.0, 1.0, 1.0)
    h = wx.Hierarchy(name="H", pivots=[plain, scaled])
    nu = ow._nonunit_fixups(h)
    assert [(f["index"], f["pivot"]) for f in nu] == [(1, "B1")]   # only the scaled pivot is reported


def test_frames_anchors_flag_decoupled_and_coupled():
    """_frame_anchors (finding 0052): a draw that attaches to a non-root bone while the mesh draw rides
    ROOT is DECOUPLED; drop the attach and both ride root -> coupled. A no-attach draw on its OWN skeleton
    falls back to the drawable root (pivot 0), never mis-compared against the primary skeleton."""
    wx = _wx()
    pivots = [wx.Pivot("ROOT", -1, (0, 0, 0), (0, 0, 0, 1)),
              wx.Pivot("BONE01", 0, (0, 0, 4.0), (0, 0, 0, 1))]
    hier = wx.Hierarchy(name="SKL", pivots=pivots)
    container = wx.Container(name="MAIN", hierarchy="SKL",
                             sub_objects=[wx.SubObject(bone_index=0, sub_object_id="SKIN",
                                                       render_kind="Mesh", render_name="MAIN")])
    # the main mesh draw (same skeleton) + an FX draw attaching to BONE01 (note the attr's different case)
    base_graph = {"primary_hierarchy": "SKL", "draws": [
        {"tag": "ScriptedModelDraw", "id": "Main", "attach": [], "models": ["MAIN"], "bone_hierarchy": "SKL"},
        {"tag": "ScriptedModelDraw", "id": "FX", "attach": ["Bone01"], "models": ["FXB"],
         "bone_hierarchy": "FXBONES"},
    ]}
    dec = ow._frame_anchors(base_graph, hier, {"MAIN": container})
    assert dec["decoupled"] is True and dec["distinct_anchor_pivots"] == [0, 1]
    fx_row = next(r for r in dec["rows"] if r["id"] == "FX")
    assert fx_row["anchors"][0]["index"] == 1 and fx_row["anchors"][0]["pivot"] == "BONE01"

    # drop the attach (re-anchored): the FX draw now rides the drawable root like the mesh -> coupled
    fixed_graph = {"primary_hierarchy": "SKL", "draws": [
        base_graph["draws"][0],
        {"tag": "ScriptedModelDraw", "id": "FX", "attach": [], "models": ["FXB"], "bone_hierarchy": "FXBONES"},
    ]}
    cpl = ow._frame_anchors(fixed_graph, hier, {"MAIN": container})
    assert cpl["decoupled"] is False and cpl["distinct_anchor_pivots"] == [0]
    assert next(r for r in cpl["rows"] if r["id"] == "FX")["anchors"][0]["via"] == "drawable root (no attach)"


def _linked_stream():
    """The shared linked-stream format core (lib/linked_stream.py), imported by name."""
    import importlib
    p = str(OPENWRATH.parent / "lib")
    if p not in sys.path:
        sys.path.insert(0, p)
    return importlib.import_module("linked_stream")


def _build_linked_stream(d, stream, assets):
    """Write a minimal but VALID synthetic linked stream (manifest+bin+relo+imp) from a list of asset
    dicts {tid,iid,th,ih,inst,relo,imp,refs:[(tid,iid)],name,src}. Pure synthetic bytes — no EA content.
    Same layout _entry_from_compile_manifest reads, so a one-asset build doubles as a 'compile manifest'."""
    name_buf, src_buf, ref_buf, entries = bytearray(), bytearray(), bytearray(), []
    for a in assets:
        refs = b"".join(struct.pack("<2I", t, i) for t, i in a["refs"])
        entries.append([a["tid"], a["iid"], a["th"], a["ih"], len(ref_buf), len(a["refs"]),
                        len(name_buf), len(src_buf), len(a["inst"]), len(a["relo"]), len(a["imp"])])
        ref_buf += refs
        name_buf += a["name"].encode() + b"\x00"
        src_buf += a["src"].encode() + b"\x00"
    hdr = [0, 0, len(assets),
           sum(len(a["inst"]) for a in assets),
           max(len(a["inst"]) for a in assets),
           max(len(a["relo"]) for a in assets),
           max(len(a["imp"]) for a in assets),
           len(ref_buf), 0, len(name_buf), len(src_buf)]
    man = b"\x00\x01\x05\x00" + struct.pack("<11I", *hdr)
    for e in entries:
        man += struct.pack("<4I7i", *e)
    man += ref_buf + b"" + name_buf + src_buf          # refManNameBuf empty
    Path(d).mkdir(parents=True, exist_ok=True)
    (Path(d) / f"{stream}.manifest").write_bytes(man)
    (Path(d) / f"{stream}.bin").write_bytes(b"BIN0" + b"".join(a["inst"] for a in assets))
    (Path(d) / f"{stream}.relo").write_bytes(b"REL0" + b"".join(a["relo"] for a in assets))
    (Path(d) / f"{stream}.imp").write_bytes(b"IMP0" + b"".join(a["imp"] for a in assets))


def _asset_bytes(a):
    return (struct.pack("<8I", a["tid"], a["iid"], a["th"], a["ih"],
                        len(a["inst"]), len(a["relo"]), len(a["imp"]), 0)
            + a["inst"] + a["relo"] + a["imp"])


def test_linked_stream_roundtrip_replace_insert():
    """lib/linked_stream.py (the ONE linked-stream format authority behind splice/insert + the batched
    build splice): (1) load->save is BYTE-IDENTICAL on arbitrary valid input (faithful parser+serializer);
    (2) replace swaps only the target chunk, leaving siblings intact; (3) insert appends a new asset and
    bumps the count; (4) apply_many([one]) == the single op. Pure synthetic bytes — no EA content."""
    L = _linked_stream()
    A = dict(tid=0x11, iid=0xA1, th=0x100, ih=0x200, inst=b"AAAA", relo=b"ar", imp=b"ai", refs=[(0x11, 0xB1)], name="T:A", src="a.xml")
    B = dict(tid=0x12, iid=0xB1, th=0x101, ih=0x201, inst=b"BBBBBB", relo=b"br", imp=b"", refs=[], name="T:B", src="b.xml")
    C = dict(tid=0x13, iid=0xC1, th=0x102, ih=0x202, inst=b"CC", relo=b"", imp=b"ci", refs=[(0x11, 0xA1), (0x12, 0xB1)], name="T:C", src="c.xml")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        src = tmp / "src"
        _build_linked_stream(src, "static_mod", [A, B, C])
        orig = {ext: (src / f"static_mod.{ext}").read_bytes() for ext in ("manifest", "bin", "relo", "imp")}

        # (1) no-op load->save is byte-identical
        out0 = tmp / "out0"
        L.LinkedStream.load(str(src), "static_mod").save(str(out0), "static_mod")
        for ext in ("manifest", "bin", "relo", "imp"):
            assert (out0 / f"static_mod.{ext}").read_bytes() == orig[ext], f"load->save changed .{ext}"

        # (2) replace B with a bigger instance + different refcount; A and C chunks must be untouched
        Bn = dict(B, inst=b"NEWBINST", ih=0x999, refs=[(0x13, 0xC1)])
        Bmf = tmp / "bmf"
        _build_linked_stream(Bmf, "m", [Bn])
        out1 = tmp / "out1"
        s = L.LinkedStream.load(str(src), "static_mod")
        s.replace(0x12, 0xB1, _asset_bytes(Bn), (Bmf / "m.manifest").read_bytes())
        s.save(str(out1), "static_mod")
        r = L.LinkedStream.load(str(out1), "static_mod")
        bidx = {(e[0], e[1]): i for i, e in enumerate(r.E)}
        assert r.binC[bidx[(0x12, 0xB1)]] == b"NEWBINST"          # target swapped
        assert r.binC[bidx[(0x11, 0xA1)]] == b"AAAA"              # sibling intact
        assert r.binC[bidx[(0x13, 0xC1)]] == b"CC"
        assert r.E[bidx[(0x12, 0xB1)]][3] == 0x999                # InstanceHash updated
        assert r.E[bidx[(0x12, 0xB1)]][5] == 1                    # AssetReferenceCount updated

        # (3) insert a brand-new asset D
        D = dict(tid=0x14, iid=0xD1, th=0x103, ih=0x203, inst=b"DD", relo=b"dr", imp=b"di", refs=[], name="T:D", src="d.xml")
        Dmf = tmp / "dmf"
        _build_linked_stream(Dmf, "m", [D])
        out2 = tmp / "out2"
        s2 = L.LinkedStream.load(str(src), "static_mod")
        s2.insert(_asset_bytes(D), (Dmf / "m.manifest").read_bytes(), source_label="openwrath:test")
        s2.save(str(out2), "static_mod")
        r2 = L.LinkedStream.load(str(out2), "static_mod")
        assert len(r2.E) == 4 and (0x14, 0xD1) in {(e[0], e[1]) for e in r2.E}

        # (4) apply_many of a single replace == the single replace above (byte-identical)
        out3 = tmp / "out3"
        (tmp / "bn.asset").write_bytes(_asset_bytes(Bn))
        L.apply_many(str(src), str(out3), "static_mod",
                     [(0x12, 0xB1, str(tmp / "bn.asset"), str(Bmf / "m.manifest"))], [])
        for ext in ("manifest", "bin", "relo", "imp"):
            assert (out3 / f"static_mod.{ext}").read_bytes() == (out1 / f"static_mod.{ext}").read_bytes()


def _run_all():
    tests = [v for k, v in sorted(globals().items())
             if k.startswith("test_") and callable(v)]
    passed = failed = 0
    for t in tests:
        try:
            t()
            print(f"PASS  {t.__name__}")
            passed += 1
        except Exception as e:
            import traceback
            print(f"FAIL  {t.__name__}: {e}")
            traceback.print_exc()
            failed += 1
    print(f"\n{passed} passed, {failed} failed")
    return 1 if failed else 0


def _clone_model():
    """The mint-new-model clone core (lib/clone_model.py), imported by name."""
    import importlib
    p = str(OPENWRATH.parent / "lib")
    if p not in sys.path:
        sys.path.insert(0, p)
    return importlib.import_module("clone_model")


def _mk_model_graph(wx):
    """A synthetic donor model graph (stem NUATKBIKE), mirroring the real decompiled shape:
    W3DContainer -> Hierarchy + SubObjects -> Mesh/CollisionBox; the mesh carries a SHARED FXShader
    reference (ObjectsNOD.fx) that a clone must NOT rename. No EA content — hand-built nodes."""
    def leaf(tag, text):
        return wx.Node(tag=tag, attrib={}, text=text, children=[])
    def cap(typ, aid, attrib=None, children=None):
        at = dict(attrib or {}); at["id"] = aid
        return wx.AssetCapture(asset_type=typ, asset_id=aid,
                               node=wx.Node(tag=typ, attrib=at, text=None, children=children or []))
    mesh_ro = wx.Node("RenderObject", {}, None, [leaf("Mesh", "NUATKBIKE_SKN.NEWSKIN")])
    so_mesh = wx.Node("SubObject", {"BoneIndex": "0", "SubObjectID": "NEWSKIN"}, None, [mesh_ro])
    cbox_ro = wx.Node("RenderObject", {}, None, [leaf("CollisionBox", "NUATKBIKE_SKN.OBBOX")])
    so_cbox = wx.Node("SubObject", {"BoneIndex": "0", "SubObjectID": "OBBOX"}, None, [cbox_ro])
    container = cap("W3DContainer", "NUATKBIKE_SKN", {"Hierarchy": "NUATKBIKE_SKL"}, [so_mesh, so_cbox])
    hier = cap("W3DHierarchy", "NUATKBIKE_SKL")
    shader = wx.Node("FXShader", {"ShaderName": "ObjectsNOD.fx"}, None, [])  # SHARED — keep verbatim
    mesh = cap("W3DMesh", "NUATKBIKE_SKN.NEWSKIN", None, [shader])
    cbox = cap("W3DCollisionBox", "NUATKBIKE_SKN.OBBOX")
    anim = cap("W3DAnimation", "NUATKBIKE_IDLA", {"Hierarchy": "NUATKBIKE_SKL"})
    return [container, hier, mesh, cbox, anim]


def test_clone_model_remaps_ids_and_internal_refs():
    """clone_graph renames every asset id AND every internal cross-ref (Container.Hierarchy, SubObject
    Mesh/CollisionBox, Animation.Hierarchy) to the new stem, leaves SHARED refs (FXShader) verbatim,
    and leaves NO donor-stem id anywhere. The resulting graph has no dangling internal refs."""
    wx, cm = _wx(), _clone_model()
    graph = _mk_model_graph(wx)
    cloned, id_map = cm.clone_graph(graph, "NUATKBIKE", "NUPROWLER")
    by_type = {c.asset_type: c for c in cloned}
    assert by_type["W3DContainer"].asset_id == "NUPROWLER_SKN"
    assert by_type["W3DContainer"].node.attrib["Hierarchy"] == "NUPROWLER_SKL"
    assert by_type["W3DHierarchy"].asset_id == "NUPROWLER_SKL"
    assert by_type["W3DMesh"].asset_id == "NUPROWLER_SKN.NEWSKIN"
    assert by_type["W3DCollisionBox"].asset_id == "NUPROWLER_SKN.OBBOX"
    assert by_type["W3DAnimation"].asset_id == "NUPROWLER_IDLA"
    assert by_type["W3DAnimation"].node.attrib["Hierarchy"] == "NUPROWLER_SKL"
    # the SubObject leaf refs followed the rename
    refs = cm.referenced_ids(by_type["W3DContainer"])
    assert "NUPROWLER_SKN.NEWSKIN" in refs and "NUPROWLER_SKN.OBBOX" in refs
    # the SHARED shader reference was NOT touched
    shname = by_type["W3DMesh"].node.children[0].attrib["ShaderName"]
    assert shname == "ObjectsNOD.fx"
    # no donor-stem id survives anywhere in the serialized clone
    from io import StringIO  # noqa: F401  (illustrative — we scan the node trees)
    def all_ids(cap):
        out = []
        def w(n):
            if "id" in n.attrib: out.append(n.attrib["id"])
            if n.attrib.get("Hierarchy"): out.append(n.attrib["Hierarchy"])
            if n.text: out.append(n.text)
            for c in n.children: w(c)
        w(cap.node); return out
    assert not any("NUATKBIKE" in v for c in cloned for v in all_ids(c))
    assert cm.dangling_internal_refs(cloned) == set()


def test_clone_model_is_pure_and_refuses_foreign_stem():
    """The input captures are not mutated (deep copy), and build_id_map refuses an id that does not
    begin with the stem — a SHARED asset must not be silently renamed."""
    wx, cm = _wx(), _clone_model()
    graph = _mk_model_graph(wx)
    before = graph[0].node.attrib["id"]
    cm.clone_graph(graph, "NUATKBIKE", "NUPROWLER")
    assert graph[0].node.attrib["id"] == before == "NUATKBIKE_SKN"   # donor capture untouched
    try:
        cm.build_id_map(["NUATKBIKE_SKN", "GENERICSKL_SHARED"], "NUATKBIKE", "NUPROWLER")
        assert False, "expected refusal on a foreign-stem id"
    except ValueError as e:
        assert "SHARED" in str(e) or "stem" in str(e)


def test_clone_model_flags_incomplete_graph():
    """If a referenced member is missing from the captured set, its ref can't remap and stays a donor
    id — dangling_internal_refs surfaces it (so the caller knows the capture was incomplete)."""
    wx, cm = _wx(), _clone_model()
    graph = _mk_model_graph(wx)
    partial = [c for c in graph if c.asset_type != "W3DMesh"]   # drop the mesh
    cloned, _ = cm.clone_graph(partial, "NUATKBIKE", "NUPROWLER")
    assert "NUATKBIKE_SKN.NEWSKIN" in cm.dangling_internal_refs(cloned)


# ==========================================================================================
# hardpoint placement (lib/hardpoint.py) — CI-safe, synthetic only.
#
# The RULE under test (finding 0055/0036): a new fire/launch pivot at a mesh feature is a CHILD
# of the feature vertex's position-reference bone, with a LOCAL translation EQUAL to the vertex's
# RAW stored coordinate — never world-minus-bone-offset. The fixture gives the reference bone a
# NONZERO translation so the correct answer (raw coord) differs sharply from the 0055 BUG answer
# (coord - bone.translation); the anti-overfit test asserts the tool returns the former.
# ==========================================================================================

def _hardpoint():
    import importlib
    p = str(OPENWRATH.parent / "lib")
    if p not in sys.path:
        sys.path.insert(0, p)
    return importlib.import_module("hardpoint")


_HP_NS = 'xmlns="uri:ea.com:eala:asset"'


def _mk_hp_src(tmp, rigid=False):
    """Write a synthetic mod src/ (container + hierarchy + one mesh) to ``tmp`` and return the Path.

    Hierarchy: ROOT(0) -> BODY(1, T=(10,20,30)) -> LEG(2, T=(5,0,0)). The mesh's three vertices are
    bound (channel-0) to BODY, BODY, LEG respectively — so a nose point resolves to BODY and a foot
    point to LEG. ``rigid=True`` instead writes a mesh with NO BoneInfluences hung off SubObject
    BoneIndex=2 (LEG), exercising the rigid fallback."""
    d = Path(tmp)
    (d / f"W3DHierarchy.NUTEST_SKL.xml").write_text(
        f'<AssetDeclaration {_HP_NS}>\n  <W3DHierarchy id="NUTEST_SKL">\n'
        '    <Pivot Name="ROOT" Parent="-1"><Translation X="0" Y="0" Z="0" /><Rotation X="0" Y="0" Z="0" W="1" /></Pivot>\n'
        '    <Pivot Name="BODY" Parent="0"><Translation X="10" Y="20" Z="30" /><Rotation X="0" Y="0" Z="0" W="1" /></Pivot>\n'
        '    <Pivot Name="LEG" Parent="1"><Translation X="5" Y="0" Z="0" /><Rotation X="0" Y="0" Z="0" W="1" /></Pivot>\n'
        '  </W3DHierarchy>\n</AssetDeclaration>\n', encoding="utf-8")
    bone_idx = "2" if rigid else "0"
    (d / f"W3DContainer.NUTEST_SKN.xml").write_text(
        f'<AssetDeclaration {_HP_NS}>\n  <W3DContainer id="NUTEST_SKN" Hierarchy="NUTEST_SKL">\n'
        f'    <SubObject BoneIndex="{bone_idx}" SubObjectID="BODY">\n'
        '      <RenderObject><Mesh>NUTEST_SKN.BODY</Mesh></RenderObject>\n'
        '    </SubObject>\n  </W3DContainer>\n</AssetDeclaration>\n', encoding="utf-8")
    verts = ('    <Vertices>\n'
             '      <V X="100" Y="0" Z="0" />\n'      # v0 nose (ref BODY)
             '      <V X="0" Y="0" Z="50" />\n'       # v1 top  (ref BODY)
             '      <V X="3" Y="0" Z="0" />\n'        # v2 foot (ref LEG)
             '    </Vertices>\n')
    infl = ('') if rigid else (
             '    <BoneInfluences>\n'
             '      <I Bone="1" Weight="1" />\n'
             '      <I Bone="1" Weight="1" />\n'
             '      <I Bone="2" Weight="1" />\n'
             '    </BoneInfluences>\n')
    (d / f"W3DMesh.NUTEST_SKN.BODY.xml").write_text(
        f'<AssetDeclaration {_HP_NS}>\n  <W3DMesh id="NUTEST_SKN.BODY">\n{verts}{infl}'
        '  </W3DMesh>\n</AssetDeclaration>\n', encoding="utf-8")
    return d


def test_hardpoint_local_translation_is_raw_vertex_coord_not_world_minus_offset():
    """THE anti-overfit test (finding 0055's bug): the computed LOCAL translation must equal the
    snapped vertex's RAW coordinate, NOT coord - reference-bone.translation. BODY sits at (10,20,30),
    so the buggy answer for the nose vertex (100,0,0) would be (90,-20,-30); the correct one is
    (100,0,0)."""
    hp = _hardpoint()
    with tempfile.TemporaryDirectory() as tmp:
        m = hp.load_model(_mk_hp_src(tmp))
        p = hp.resolve(m, (99.0, 1.0, 0.0), "FX_NOSE")
        assert p.parent_name == "BODY" and p.parent_index == 1, (p.parent_name, p.parent_index)
        assert p.local_translation == (100.0, 0.0, 0.0), p.local_translation
        # the 0055 bug would have produced this — assert we did NOT:
        body_t = m.hierarchy.pivots[1].translation
        buggy = tuple(p.vertex_coord[i] - body_t[i] for i in range(3))
        assert p.local_translation != buggy, "regressed to world-minus-offset (finding 0055 bug)"


def test_hardpoint_resolves_each_feature_to_its_own_reference_bone():
    """A feature on the LEG must parent to LEG (not blindly to the hull bone) — the tool reads the
    per-vertex channel-0 influence, so a leg-mounted weapon rides the leg."""
    hp = _hardpoint()
    with tempfile.TemporaryDirectory() as tmp:
        m = hp.load_model(_mk_hp_src(tmp))
        foot = hp.resolve(m, (3.0, 0.0, 0.0), "FX_FOOT")
        assert foot.parent_name == "LEG" and foot.parent_index == 2, (foot.parent_name, foot.parent_index)
        assert foot.local_translation == (3.0, 0.0, 0.0)
        assert foot.ref_via == "channel-0 bone influence"


def test_hardpoint_rigid_mesh_uses_subobject_bone_index():
    """A mesh with NO BoneInfluences is rigid: its reference frame is the W3DContainer SubObject's
    BoneIndex (here LEG=2), not an influence."""
    hp = _hardpoint()
    with tempfile.TemporaryDirectory() as tmp:
        m = hp.load_model(_mk_hp_src(tmp, rigid=True))
        p = hp.resolve(m, (100.0, 0.0, 0.0), "FX_X")
        assert p.parent_index == 2 and p.parent_name == "LEG"
        assert p.ref_via == "rigid SubObject BoneIndex"
        assert p.local_translation == (100.0, 0.0, 0.0)


def test_hardpoint_insert_is_append_only_and_refuses_duplicate_name():
    """insert_pivot appends the new pivot as the LAST one (existing indices untouched) and the result
    re-parses with the shared reader; a second insert of the same NAME is refused."""
    hp = _hardpoint()
    wx = _wx()
    with tempfile.TemporaryDirectory() as tmp:
        m = hp.load_model(_mk_hp_src(tmp))
        p = hp.resolve(m, (0.0, 0.0, 50.0), "FX_TOP")
        assert hp.new_pivot_index(m) == 3
        text = m.hierarchy_path.read_text()
        new_text = hp.insert_pivot(text, p)
        m.hierarchy_path.write_text(new_text)
        h2 = wx.parse_hierarchy(str(m.hierarchy_path))
        assert len(h2.pivots) == 4
        assert h2.pivots[0].name == "ROOT" and h2.pivots[1].name == "BODY"   # untouched order
        assert h2.pivots[-1].name == "FX_TOP" and h2.pivots[-1].parent == 1
        assert h2.pivots[-1].translation == (0.0, 0.0, 50.0)
        try:
            hp.insert_pivot(new_text, p)
            assert False, "expected refusal of duplicate pivot name"
        except ValueError as e:
            assert "already exists" in str(e)


def test_hardpoint_list_flags_unbound_attach_bones():
    """list_hardpoints marks a pivot no mesh rides as a free attach/FX bone. In the fixture ROOT(0)
    carries no geometry; BODY(1) and LEG(2) do."""
    hp = _hardpoint()
    with tempfile.TemporaryDirectory() as tmp:
        m = hp.load_model(_mk_hp_src(tmp))
        rows = {r.name: r for r in hp.list_hardpoints(m)}
        assert rows["BODY"].geometry_bound and rows["LEG"].geometry_bound
        assert not rows["ROOT"].geometry_bound


def test_hardpoint_snap_distance_reported():
    """The snap distance is the true Euclidean gap to the nearest vertex (so a caller can flag a
    point that missed the feature)."""
    hp = _hardpoint()
    with tempfile.TemporaryDirectory() as tmp:
        m = hp.load_model(_mk_hp_src(tmp))
        p = hp.resolve(m, (100.0, 0.0, 3.0), "FX")   # 3 away from v0 (100,0,0) in Z
        assert abs(p.snap_distance - 3.0) < 1e-6, p.snap_distance


# ==========================================================================================
# condition catalog (cmd_conditions) — CI-safe, synthetic schema + SDK.
# ==========================================================================================

_XSD_NS = 'xmlns:xs="http://www.w3.org/2001/XMLSchema"'


def _mk_condition_xsd(tmp):
    """A synthetic ModelState.xsd with a ModelConditionFlagType enum (plus a DECOY simpleType whose
    values must NOT leak in). Order + a duplicate exercise the parser's order-preserving de-dup."""
    p = Path(tmp) / "ModelState.xsd"
    p.write_text(
        f'<xs:schema {_XSD_NS}>\n'
        '  <xs:simpleType name="ModelConditionFlagType"><xs:restriction base="xs:string">\n'
        '    <xs:enumeration value="MOVING" />\n'
        '    <xs:enumeration value="ATTACKING" />\n'
        '    <xs:enumeration value="USING_WEAPON_A" />\n'
        '    <xs:enumeration value="USING_WEAPON_D" />\n'
        '    <xs:enumeration value="MOVING" />\n'                 # duplicate -> collapsed
        '  </xs:restriction></xs:simpleType>\n'
        '  <xs:simpleType name="DecoyType"><xs:restriction base="xs:string">\n'
        '    <xs:enumeration value="NOT_A_CONDITION" />\n'
        '  </xs:restriction></xs:simpleType>\n'
        '</xs:schema>\n', encoding="utf-8")
    return p


def test_conditions_flags_come_from_the_schema_enum_in_order_without_decoys():
    """_model_condition_flags reads ONLY ModelConditionFlagType, in schema order, de-duplicated — it
    does not leak values from a sibling simpleType, and does not guess from usage."""
    with tempfile.TemporaryDirectory() as tmp:
        flags = ow._model_condition_flags(_mk_condition_xsd(tmp))
    assert flags == ["MOVING", "ATTACKING", "USING_WEAPON_A", "USING_WEAPON_D"], flags
    assert "NOT_A_CONDITION" not in flags


def test_conditions_usage_counts_whole_word_occurrences_and_reports_zero_for_unused():
    """_condition_usage counts whole-word hits in SDK *.xml. The schema-valid-but-unused flag
    (USING_WEAPON_D) reports 0 — the exact signal that would have informed the Strider flame gating."""
    with tempfile.TemporaryDirectory() as tmp:
        sdk = Path(tmp) / "sdk"; sdk.mkdir()
        (sdk / "Unit.xml").write_text(
            '<AnimationState ConditionsYes="MOVING USING_WEAPON_A">\n'
            '<ModelConditionState ConditionsYes="ATTACKING" />\n'
            '<X note="USING_WEAPON_ANOTHER" />\n', encoding="utf-8")   # must NOT match USING_WEAPON_A
        flags = ["MOVING", "ATTACKING", "USING_WEAPON_A", "USING_WEAPON_D"]
        counts = ow._condition_usage(str(sdk), flags)
    assert counts.get("MOVING", 0) == 1
    assert counts.get("ATTACKING", 0) == 1
    assert counts.get("USING_WEAPON_A", 0) == 1   # word boundary: USING_WEAPON_ANOTHER excluded
    assert counts.get("USING_WEAPON_D", 0) == 0


# ==========================================================================================
# fx-map capability explainer (_fx_map) — CI-safe, synthetic unit source.
# ==========================================================================================

def _mk_fx_unit(tmp):
    """A synthetic unit mirroring the flame-tank shape: an always-on pilot particle under a plain
    ModelConditionState, and a firing-gated burst in a SEPARATE draw module that attaches to the
    first module's bone (the exact structure the Strider session had to discover by hand)."""
    p = Path(tmp) / "TestUnit.xml"
    p.write_text(
        '<AssetDeclaration xmlns="uri:ea.com:eala:asset">\n'
        ' <GameObjectType id="TestUnit">\n'
        '  <Draws>\n'
        '   <ScriptedModelDraw id="ModuleTag_Draw">\n'
        '     <ModelConditionState>\n'
        '       <Model Name="TESTMODEL" />\n'
        '       <ParticleSysBone BoneName="FXFireL" FXParticleSystemTemplate="PilotFire" FollowBone="true" />\n'
        '     </ModelConditionState>\n'
        '   </ScriptedModelDraw>\n'
        '   <ScriptedModelDraw id="ModuleTag_DrawFX" AttachToBoneInAnotherModule="FXFIREL">\n'
        '     <ModelConditionState><Model Name="FXInvisBone" /></ModelConditionState>\n'
        '     <AnimationState ConditionsYes="USING_WEAPON_A">\n'
        '       <ParticleSysBone BoneName="INVISBONE01" FXParticleSystemTemplate="AttackFire" FollowBone="true" />\n'
        '     </AnimationState>\n'
        '   </ScriptedModelDraw>\n'
        '  </Draws>\n'
        ' </GameObjectType>\n'
        '</AssetDeclaration>\n', encoding="utf-8")
    return p


def test_fx_map_groups_particles_by_draw_module_with_bone_and_gating_condition():
    """_fx_map attributes each ParticleSysBone to its draw module (model + attach), the bone it rides,
    the template it plays, and the condition that gates it — the whole 'where does the flame come from'
    recipe in one structure."""
    with tempfile.TemporaryDirectory() as tmp:
        draws, other, includes = ow._fx_map(str(_mk_fx_unit(tmp)))
    assert len(draws) == 2, [d["id"] for d in draws]
    d0, d1 = draws
    assert d0["id"] == "ModuleTag_Draw" and d0["model"] == "TESTMODEL" and d0["attach"] is None
    assert d0["psbs"] == [{"bone": "FXFireL", "template": "PilotFire", "follow": True, "gate": "DEFAULT"}]
    assert d1["id"] == "ModuleTag_DrawFX" and d1["model"] == "FXInvisBone" and d1["attach"] == "FXFIREL"
    assert d1["psbs"] == [{"bone": "INVISBONE01", "template": "AttackFire",
                           "follow": True, "gate": "USING_WEAPON_A"}]


def test_fx_map_capability_filter_is_in_the_command_not_the_core():
    """The core returns everything; the CLI filters. Verify the core is unfiltered so a caller can
    slice by template OR bone."""
    with tempfile.TemporaryDirectory() as tmp:
        draws, _, _ = ow._fx_map(str(_mk_fx_unit(tmp)))
    templates = {p["template"] for d in draws for p in d["psbs"]}
    assert templates == {"PilotFire", "AttackFire"}


# ==========================================================================================
# loadout lint (_loadout_lint) — CI-safe, synthetic ET roots (pure function).
# ==========================================================================================

def _et(xml):
    import xml.etree.ElementTree as ET
    return ET.fromstring(xml)


def test_loadout_lint_flags_missing_laserstate_the_silent_no_beam_trap():
    """A weapon activates LaserId=1 but no LaserState declares it → warn (damage fires, beam doesn't).
    This is the headline silent failure (laser triad, finding 0050)."""
    w = _et('<WeaponTemplate id="W"><ActivateLaserNugget LaserId="1" /></WeaponTemplate>')
    u = _et('<GameObjectType id="U"><Draws><LaserDraw id="d" /></Draws></GameObjectType>')
    codes = {f["code"] for f in ow._loadout_lint([("Weapon.xml", w), ("Unit.xml", u)])}
    assert "laser-no-state" in codes
    assert "laser-no-draw" not in codes          # a LaserDraw IS present


def test_loadout_lint_complete_triad_is_clean():
    """ActivateLaserNugget + matching LaserState + a LaserDraw → no laser findings."""
    w = _et('<WeaponTemplate id="W"><ActivateLaserNugget LaserId="1" /></WeaponTemplate>')
    u = _et('<GameObjectType id="U"><LaserState LaserId="1" /><LaserDraw id="d" /></GameObjectType>')
    fs = ow._loadout_lint([("W.xml", w), ("U.xml", u)])
    assert not [f for f in fs if f["code"].startswith("laser")]


def test_loadout_lint_flags_weapon_bone_missing_from_skeleton():
    """A WeaponFireFXBone naming a bone absent from the hierarchy → warn (fires from origin); a real
    pivot is fine."""
    h = _et('<W3DHierarchy id="H"><Pivot Name="ROOT" Parent="-1" /><Pivot Name="DUMMY01" Parent="0" /></W3DHierarchy>')
    u = _et('<GameObjectType id="U"><WeaponFireFXBone BoneName="FX_GHOST" />'
            '<WeaponLaunchBone BoneName="DUMMY01" /></GameObjectType>')
    ghost = [f for f in ow._loadout_lint([("H.xml", h), ("U.xml", u)]) if f["code"] == "bone-not-in-skeleton"]
    assert len(ghost) == 1 and "FX_GHOST" in ghost[0]["msg"]


def test_loadout_lint_bone_check_is_skipped_without_a_hierarchy_in_scope():
    """Honest coverage: with no hierarchy among the inputs the tool can't decide whether a bone is
    real, so it emits NO bone finding rather than a false positive."""
    u = _et('<GameObjectType id="U"><WeaponFireFXBone BoneName="FX_GHOST" /></GameObjectType>')
    assert not [f for f in ow._loadout_lint([("U.xml", u)]) if f["code"] == "bone-not-in-skeleton"]


def test_loadout_lint_notes_min_range_and_auto_acquire_off():
    w = _et('<WeaponTemplate id="Arty" MinimumAttackRange="250.0" />')
    u = _et('<GameObjectType id="U"><AIUpdate id="ai" AutoAcquireEnemiesWhenIdle="NO" /></GameObjectType>')
    codes = {f["code"] for f in ow._loadout_lint([("W.xml", w), ("U.xml", u)])}
    assert "min-attack-range" in codes and "auto-acquire-off" in codes


# --------------------------------------------------------------------------- #
# unit new — the from-scratch GameObject scaffolder (findings 0052/0054/0055).
# Pure core (lib/unit_scaffold) only, exercised with synthetic fixtures.
# --------------------------------------------------------------------------- #

def _scaffold():
    import importlib
    p = str(OPENWRATH.parent / "lib")
    if p not in sys.path:
        sys.path.insert(0, p)
    return importlib.import_module("unit_scaffold")


def _donor_block(draw_tag="ScriptedModelDraw"):
    """A synthetic donor GameObject block in the shipped SHAPE that bit the first cut: the element tag
    name sits ALONE on its opening line with attributes wrapped onto the lines below, and a <Body> is
    nested inside <Behaviors> (so a direct-child query for Body must NOT return it). Tab-indented, the
    GameObject at one tab — exactly what _find_toplevel_block hands the pure functions."""
    return (
        '\t<GameObject\n'
        '\t\tid="NODDonor"\n'
        '\t\tinheritFrom="BaseVehicle"\n'
        '\t\tSide="NOD">\n'
        '\t\t<ArmorSet\n'
        '\t\t\tArmor="NODDonorArmor"\n'
        '\t\t\tDamageFX="VehicleDamageFX" />\n'
        '\t\t<LocomotorSet Locomotor="NODDonorLocomotor" Condition="NORMAL" Speed="40.0" />\n'
        '\t\t<Draws>\n'
        f'\t\t\t<{draw_tag} id="ModuleTag_Draw">\n'
        '\t\t\t\t<ModelConditionState ParseCondStateType="PARSE_DEFAULT">\n'
        '\t\t\t\t\t<Model Name="NUDONOR_SKN" />\n'
        '\t\t\t\t</ModelConditionState>\n'
        '\t\t\t\t<AnimationState ParseCondStateType="PARSE_DEFAULT">\n'
        '\t\t\t\t\t<Animation AnimationName="NUDONOR_IDLA" AnimationMode="LOOP" />\n'
        '\t\t\t\t</AnimationState>\n'
        '\t\t\t\t<AnimationState ParseCondStateType="PARSE_NORMAL" ConditionsYes="MOVING">\n'
        '\t\t\t\t\t<Animation AnimationName="NUDONOR_WLKA" AnimationMode="LOOP" />\n'
        f'\t\t\t\t</AnimationState>\n'
        f'\t\t\t</{draw_tag}>\n'
        '\t\t</Draws>\n'
        '\t\t<Behaviors>\n'
        '\t\t\t<Body>\n'
        '\t\t\t\t<ActiveBody id="b" MaxHealth="100" />\n'
        '\t\t\t</Body>\n'
        '\t\t</Behaviors>\n'
        '\t\t<Geometry IsSmall="false">\n'
        '\t\t\t<Shape Type="BOX" MajorRadius="10" MinorRadius="10" Height="10"></Shape>\n'
        '\t\t</Geometry>\n'
        '\t</GameObject>'
    )


def test_scaffold_find_child_handles_tag_name_alone_on_its_line():
    """The bug the first cut hit on real SDK data: ArmorSet's opening line is just `<ArmorSet` with the
    attributes wrapped below, so the open-tag match must allow end-of-line after the tag name."""
    us = _scaffold()
    block = _donor_block()
    armor = us.find_child(block, "ArmorSet")
    assert armor is not None and 'Armor="NODDonorArmor"' in armor
    loco = us.find_child(block, "LocomotorSet")                 # inline/self-closing on one line
    assert loco is not None and 'Locomotor="NODDonorLocomotor"' in loco


def test_scaffold_find_child_is_direct_child_only():
    """A <Body> nested inside <Behaviors> is NOT a direct child of the GameObject, so a top-level Body
    query returns None (prevents pulling a deeply-nested element as if it were chassis)."""
    us = _scaffold()
    block = _donor_block()
    assert us.find_child(block, "Body") is None
    assert us.find_child(block, "Geometry") is not None         # Geometry IS a direct child


def test_scaffold_find_draw_module_by_suffix():
    """The draw module is found by its `*Draw` suffix, so a wheeled TruckDraw and a ScriptedModelDraw
    are both located (the AttackBike-vs-MCV difference that the chassis-borrow must respect)."""
    us = _scaffold()
    for tag in ("ScriptedModelDraw", "TruckDraw", "W3DModelDraw"):
        draws = us.find_child(_donor_block(tag), "Draws")
        got = us.find_draw_module(draws)
        assert got is not None and got[0] == tag


def test_scaffold_swap_stem_hits_model_name_not_animationname():
    """THE semantic rule: the art stem is swapped inside a <Model Name="..."> ref (the model WAS
    cloned), but NEVER inside AnimationName (model clone does not clone anims — the shipped names must
    survive to drive the new skeleton, as the proven Strider reused NBMCV_*). `AnimationName` ends in
    `Name` yet must not match."""
    us = _scaffold()
    draws = us.find_child(_donor_block(), "Draws")
    swapped = us.swap_model_stem(draws, "NUDONOR", "NUNEW")
    assert '<Model Name="NUNEW_SKN"' in swapped
    assert 'AnimationName="NUDONOR_IDLA"' in swapped            # shipped anim name preserved
    assert 'AnimationName="NUDONOR_WLKA"' in swapped
    assert "NUNEW_IDLA" not in swapped


def test_scaffold_swap_stem_whole_token_only():
    """The stem swap matches a leading whole-token stem (like clone_model.build_id_map), not a
    substring of a longer id."""
    us = _scaffold()
    assert us.swap_model_stem('<Model Name="NUDONOR_SKN" />', "NUDONOR", "NUNEW") == '<Model Name="NUNEW_SKN" />'
    # a longer token that merely starts with the stem letters is left alone
    assert us.swap_model_stem('<Model Name="NUDONORX_SKN" />', "NUDONOR", "NUNEW") == '<Model Name="NUDONORX_SKN" />'


def test_scaffold_extract_and_insert_cmds():
    """The menu-join core (0052): reproduce every shipped <Cmd>, splice the new one after an anchor or
    at the end, and refuse the two silent-drop traps (duplicate, unknown anchor)."""
    us = _scaffold()
    cs = ('<LogicCommandSet id="M"><Cmd>Command_A</Cmd><Cmd>Command_B</Cmd>'
          '<Cmd>Command_RepairVehicle</Cmd></LogicCommandSet>')
    cmds = us.extract_cmds(cs)
    assert cmds == ["Command_A", "Command_B", "Command_RepairVehicle"]
    assert us.insert_cmd(cmds, "Command_New", after="Command_A") == \
        ["Command_A", "Command_New", "Command_B", "Command_RepairVehicle"]
    assert us.insert_cmd(cmds, "Command_New")[-1] == "Command_New"        # appended
    try:
        us.insert_cmd(cmds, "Command_A")                                  # duplicate
        assert False, "expected duplicate to raise"
    except ValueError:
        pass
    try:
        us.insert_cmd(cmds, "Command_New", after="Command_Nope")          # unknown anchor
        assert False, "expected unknown anchor to raise"
    except ValueError:
        pass


def test_scaffold_gameobject_source_is_wellformed_and_wires_the_essentials():
    """The emitted GameObject parses, inheritFrom the base, renders the NEW model, and labels its
    DisplayName — the 0054 reference + the string-key wiring, by construction."""
    us = _scaffold()
    spec = us.UnitSpec(unit_id="NODProwler", model="NUPROWLER_SKN", menu="NODDropZoneCommandSet",
                       display_name="Prowler")
    xml = us.gameobject_source(spec)
    root = _et(xml)                                  # well-formed or this raises
    assert 'inheritFrom="BaseVehicle"' in xml
    assert '<Model Name="NUPROWLER_SKN"' in xml
    assert 'CommandSet="NODDropZoneCommandSet"' in xml
    assert ">Name:NODProwler</DisplayName>" in xml
    assert "WeaponSlotHardpoint" not in xml          # weaponless by design (weapons via `hardpoint`)


def test_scaffold_gameobject_source_borrows_chassis_blocks_verbatim():
    """Chassis blocks passed in (as the CLI pulls them from --like) appear in the output, re-indented
    and well-formed."""
    us = _scaffold()
    spec = us.UnitSpec(unit_id="U", model="NUNEW_SKN", menu="M",
                       armor_set='\t\t<ArmorSet Armor="NODDonorArmor" DamageFX="VehicleDamageFX" />',
                       locomotor_set='\t\t<LocomotorSet Locomotor="NODDonorLocomotor" Condition="NORMAL" Speed="40.0" />')
    xml = us.gameobject_source(spec)
    _et(xml)
    assert 'Armor="NODDonorArmor"' in xml and 'Locomotor="NODDonorLocomotor"' in xml
    assert "TODO" not in xml                          # placeholders replaced by the borrowed blocks


def test_scaffold_build_source_reproduces_all_shipped_plus_new():
    """The build file carries the UNIT_BUILD command and a menu override with EVERY shipped entry plus
    the new button (a dropped <Cmd> crashes at match start — 0052)."""
    us = _scaffold()
    spec = us.UnitSpec(unit_id="NODProwler", model="NUPROWLER_SKN", menu="NODDropZoneCommandSet")
    shipped = ["Command_ConstructNODAttackBike", "Command_RepairVehicle"]
    cmds = us.insert_cmd(shipped, us.command_id("NODProwler"), after="Command_ConstructNODAttackBike")
    xml = us.build_commands_source(spec, cmds)
    _et(xml)
    assert 'Type="UNIT_BUILD"' in xml and "<Object>NODProwler</Object>" in xml
    assert 'id="Command_ConstructNODProwler"' in xml
    got = us.extract_cmds(xml)
    assert got == ["Command_ConstructNODAttackBike", "Command_ConstructNODProwler", "Command_RepairVehicle"]


def test_scaffold_string_labels_default_to_the_id_and_display_name():
    us = _scaffold()
    labels = us.string_labels(us.UnitSpec(unit_id="NODProwler", model="m", menu="M",
                                          display_name="Prowler"))
    assert labels == {"Name:NODProwler": "Prowler", "Desc:NODProwler": "Prowler",
                      "Type:NODProwler": "Prowler"}


def test_write_mod_spec_preserves_strings_table_roundtrip():
    """The latent bug the scaffolder would hit: _write_mod_spec must emit [strings] so a rewrite does
    not silently drop a unit's custom name/tooltip. Round-trips through _read_mod_spec."""
    with tempfile.TemporaryDirectory() as td:
        proj = Path(td)
        (proj / "src").mkdir()
        ow._write_mod_spec(proj, {"name": "m", "stream": "static_mod", "sources": ["src/a.xml"],
                                  "strings": {"Name:NODProwler": 'The "Prowler"'}})
        back = ow._read_mod_spec(proj)
        assert back["strings"]["Name:NODProwler"] == 'The "Prowler"'   # quote survives escaping
        assert back["sources"] == ["src/a.xml"]


if __name__ == "__main__":
    sys.exit(_run_all())
