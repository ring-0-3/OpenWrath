#!/usr/bin/env python3
"""The DECIDABLE browser self-consistency gate — run INSIDE Blender:

    blender --background --python blender/tests/test_browser_selfconsistency.py

What it proves (builder brief, Phase-1 gate): a model imported *via the browser path* yields the SAME scene
as the plain CLI import path. The CLI path is `openwrath blender model` → import_file; the browser path is
the same decode → browser.import_decoded. Since import_decoded is the browser's ONLY bridge from a decoded
model to Blender data, importing the same decoded container both ways must produce an identical scene — if it
doesn't, the browser forked import logic it shouldn't have (blender-integration.md §3).

It also smoke-tests that the browser REGISTERS cleanly (panel, operators, scene properties) — a decidable
check that the new UI layer loads without error, no game install needed.

Fixture: the committed synthetic W3DContainer (ow_test_model.xml + its sibling mesh/skel/box) — zero EA
content. Point it at your own locally-decoded container with:
    OW_CONTAINER_FIXTURE=/path/W3DContainer.NAME.xml blender -b --python this.py
"""

import os
import sys

THIS = os.path.dirname(os.path.abspath(__file__))
ADDON_ROOT = os.path.dirname(THIS)        # blender/
FIX = os.path.join(THIS, "fixtures")
sys.path.insert(0, ADDON_ROOT)

import bpy  # noqa: E402

import openwrath_import  # noqa: E402
from openwrath_import import browser  # noqa: E402

_fail = []


def check(cond, msg):
    if not cond:
        _fail.append(msg)
        print(f"  FAIL: {msg}")
    else:
        print(f"  ok: {msg}")


def _clear():
    """Empty the scene and purge orphan datablocks so a second import starts clean (no .001 name drift)."""
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _scene_signature():
    """A structural fingerprint of the current scene, independent of datablock *naming* (which Blender may
    suffix): per object, its type, parent presence, mesh vertex/poly counts, and armature bone count.
    Sorted so order of creation doesn't matter."""
    sig = []
    for ob in bpy.data.objects:
        row = [ob.type, ob.parent is not None]
        if ob.type == "MESH" and ob.data:
            row += ["v", len(ob.data.vertices), "p", len(ob.data.polygons)]
        elif ob.type == "ARMATURE" and ob.data:
            row += ["b", len(ob.data.bones)]
        elif ob.type == "EMPTY":
            row += ["empty"]
        sig.append(tuple(row))
    return sorted(sig)


def main():
    # 1. registration smoke test — the whole add-on (incl. the browser) must register without error.
    # Blender may have auto-enabled the installed add-on at startup; unregister first for a clean re-register.
    try:
        openwrath_import.unregister()
    except Exception:
        pass
    try:
        openwrath_import.register()
        check(True, "add-on (incl. browser panel/operators/props) registered")
    except Exception as e:
        check(False, f"add-on registration raised: {e}")
        return

    # The browser's scene properties must exist after registration.
    for prop in ("openwrath_query", "openwrath_stream", "openwrath_results", "openwrath_import_collision"):
        check(hasattr(bpy.types.Scene, prop), f"scene property '{prop}' registered")

    fixture = os.environ.get("OW_CONTAINER_FIXTURE", os.path.join(FIX, "ow_test_model.xml"))
    check(os.path.isfile(fixture), f"container fixture present: {fixture}")
    if not os.path.isfile(fixture):
        return

    # 2. CLI path: plain import_file (what `openwrath blender model` → cmd_blender_view does).
    _clear()
    openwrath_import.import_file(fixture, report=lambda m: None)
    sig_cli = _scene_signature()
    check(len(sig_cli) >= 1, f"CLI path imported {len(sig_cli)} object(s)")

    # 3. Browser path: the exact post-decode import the modal operator runs.
    _clear()
    browser.import_decoded({"container_xml": fixture}, report=lambda m: None)
    sig_browser = _scene_signature()

    check(sig_cli == sig_browser,
          f"browser scene == CLI scene\n    CLI    : {sig_cli}\n    browser: {sig_browser}")


main()
print()
if _fail:
    print(f"{len(_fail)} CHECK(S) FAILED")
    sys.exit(1)
print("browser self-consistency gate PASSED")
sys.exit(0)
