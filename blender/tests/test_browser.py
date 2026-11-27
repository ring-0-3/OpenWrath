#!/usr/bin/env python3
"""Pure-Python asset-browser tests — run OUTSIDE Blender (no bpy needed).

    python3 blender/tests/test_browser.py

Guards the browser's THIN-front-end contract (blender-integration.md §3) without a game install:
  1. parse_model_json extracts the CLI's `blender model --json` seam from mixed chatter + JSON output,
     and fails loudly on absent/garbage output (never silently imports the wrong thing).
  2. the browser module forks NO big/manifest/.version/RefPack parsing — it only shells out to `openwrath`.
  3. import_decoded routes through the existing import_file (no second import path).

The Blender-side self-consistency gate (browser import == plain import_file, same scene) is
test_browser_selfconsistency.py.
"""

import os
import re
import sys

THIS = os.path.dirname(os.path.abspath(__file__))
ADDON_ROOT = os.path.dirname(THIS)        # blender/
sys.path.insert(0, ADDON_ROOT)

from openwrath_import import browser  # noqa: E402

_fail = []


def check(cond, msg):
    if not cond:
        _fail.append(msg)
        print(f"  FAIL: {msg}")
    else:
        print(f"  ok: {msg}")


def test_parse_model_json_extracts_record_after_chatter():
    # Real shape: _decode_model prints progress lines, then cmd_blender_model prints the JSON on its own line.
    stdout = (
        "decoding container 'NUREDEEMER_SKN' from stream 'static_common' ...\n"
        "  + NUREDEEMER_SKL\n"
        "  tex nureednbody\n"
        '\n{"container_xml": "/tmp/ow/W3DContainer.NUREDEEMER_SKN.xml", '
        '"outdir": "/tmp/ow", "refs": 7}\n'
    )
    out = browser.parse_model_json(stdout)
    check(out["container_xml"].endswith("W3DContainer.NUREDEEMER_SKN.xml"), "container_xml extracted")
    check(out["outdir"] == "/tmp/ow" and out["refs"] == 7, "outdir + refs extracted")


def test_parse_model_json_ignores_non_record_json_lines():
    # A stray JSON-looking line (no container_xml) must not be mistaken for the record.
    stdout = '{"progress": 50}\n{"container_xml": "/a/C.xml", "outdir": "/a", "refs": 1}\n{"note": "done"}\n'
    out = browser.parse_model_json(stdout)
    check(out["container_xml"] == "/a/C.xml", "picks the record, not the stray {progress}/{note} lines")


def test_parse_model_json_raises_on_missing_record():
    for bad in ("", "no json here\njust chatter\n", "{not valid json}\n"):
        try:
            browser.parse_model_json(bad)
            check(False, f"expected BrowserError for output {bad!r}")
        except browser.BrowserError:
            check(True, f"raised on missing/garbage record ({bad!r})")


def test_import_decoded_delegates_to_import_file():
    # No bpy here, so just assert the seam calls import_file (the existing path), not a forked importer.
    import inspect
    src = inspect.getsource(browser.import_decoded)
    check("import_file(" in src, "import_decoded routes through import_file (no new import logic)")


def test_thin_front_end_no_forked_format_knowledge():
    """The add-on must not parse a .big / .manifest / .version / RefPack itself — all such knowledge lives
    in the CLI (blender-integration.md §3). Allow the words only in comments/docstrings and the JSON 'big'
    field name; forbid any actual parsing (struct/unpack/open of those, a manifest reader, etc.)."""
    src_path = os.path.join(ADDON_ROOT, "openwrath_import", "browser.py")
    with open(src_path, encoding="utf-8") as fh:
        lines = fh.readlines()
    forbidden = re.compile(r"\b(struct\.(un)?pack|RefPack|refpack|bigextract|parse_manifest|"
                           r"MANIFEST_|read_bytes|\.big['\"]|open\([^)]*\.(big|manifest|version))")
    bad = []
    in_doc = False                                 # inside a triple-quoted string block
    for i, ln in enumerate(lines, 1):
        triples = ln.count('"""') + ln.count("'''")
        was_doc = in_doc
        if triples % 2 == 1:
            in_doc = not in_doc
        if was_doc or in_doc or triples:
            continue                               # skip docstring/comment-prose lines
        code = ln.split("#", 1)[0]                 # ignore trailing comments
        if forbidden.search(code):
            bad.append((i, ln.rstrip()))
    check(not bad, "no forked big/manifest/.version/RefPack parsing in browser.py" +
          ("" if not bad else " :: " + "; ".join(f"L{i}:{t}" for i, t in bad)))


def _run():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        print(f"== {t.__name__} ==")
        t()
    if _fail:
        print(f"\n{len(_fail)} FAILED")
        return 1
    print(f"\nall {len(tests)} browser tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(_run())
