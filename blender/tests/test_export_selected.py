#!/usr/bin/env python3
"""Multi-export gate — run INSIDE Blender:

    blender --background --python blender/tests/test_export_selected.py

Proves the "Export selected meshes to a directory" operator path (``openwrath.export_selected``
/ ``openwrath_import.export_selected``): selecting several imported sub-objects and exporting
them in one shot writes ONE ``<Type>.<id>.xml`` per selected stashed mesh — named by the asset
id inside the XML (what binds an override), not the Blender object name — each a valid W3DMesh
authoring XML, with the right tier. It also proves the honesty touches:

  * a non-mesh / non-stashed selection is SKIPPED and reported (never aborts the run);
  * a selected mesh with a non-identity OBJECT transform is WARNED (Object-Mode moves aren't
    exported — local vertex coords are read), and is NOT auto-applied (tier stays byte-exact
    because the local verts are unchanged).

Zero EA: two distinct committed synthetic mesh fixtures (ow_test_cube, ow_compile_rich).
"""
import os
import sys
import tempfile

THIS = os.path.dirname(os.path.abspath(__file__))
ADDON_ROOT = os.path.dirname(THIS)
FIXDIR = os.path.join(THIS, "fixtures")
sys.path.insert(0, ADDON_ROOT)

import bpy  # noqa: E402
import openwrath_import  # noqa: E402
from openwrath_import import w3x_xml as wx  # noqa: E402
from openwrath_import import scene_builder as sb  # noqa: E402

_fail = []
_checks = 0


def check(cond, msg):
    global _checks
    _checks += 1
    if not cond:
        _fail.append(msg)
        print(f"  FAIL: {msg}")
    else:
        print(f"  ok: {msg}")


def _reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def main():
    cube_fix = os.path.join(FIXDIR, "ow_test_cube.xml")       # id = ow_test_cube
    rich_fix = os.path.join(FIXDIR, "ow_compile_rich.xml")    # id = ow_compile_rich
    for p in (cube_fix, rich_fix):
        if not os.path.isfile(p):
            print(f"ERROR: fixture not found: {p}")
            return 2

    with tempfile.TemporaryDirectory() as wd:
        _reset()
        # Two DISTINCT stashed meshes + one plain (non-stashed) mesh in the same scene.
        openwrath_import.import_file(cube_fix, report=lambda m: None)
        openwrath_import.import_file(rich_fix, report=lambda m: None)
        bpy.ops.mesh.primitive_cube_add()
        plain = bpy.context.active_object
        plain.name = "PlainCube"

        stashed = [o for o in bpy.data.objects
                   if o.type == "MESH" and o.data.get(sb.STASH_KEY)]
        check(len(stashed) == 2, f"two stashed meshes imported ({len(stashed)})")

        # Give ONE stashed mesh a non-identity OBJECT transform -> expect a WARNING, but the
        # local verts are untouched so the exported tier must STILL be byte-exact (honesty: an
        # Object-Mode move is not baked into the export).
        stashed[0].location[0] = 3.0
        stashed[0].rotation_euler[2] = 0.5

        # Select all three meshes.
        for o in bpy.data.objects:
            o.select_set(o.type == "MESH")
        selected = [o for o in bpy.data.objects if o.select_get()]
        check(len(selected) == 3, f"three mesh objects selected ({len(selected)})")

        msgs = []
        n, results, skipped = openwrath_import.export_selected(
            wd, selected, report=msgs.append)

        # --- count + files ----------------------------------------------------------------
        check(n == 2, f"exactly 2 stashed meshes exported ({n})")
        ids = {aid for (_t, aid, _tier) in results}
        check(ids == {"ow_test_cube", "ow_compile_rich"},
              f"exported the two expected asset ids ({sorted(ids)})")
        for aid in ("ow_test_cube", "ow_compile_rich"):
            out = os.path.join(wd, f"W3DMesh.{aid}.xml")
            check(os.path.isfile(out), f"wrote <Type>.<id>.xml named by the asset id: {os.path.basename(out)}")
            if os.path.isfile(out):
                # Each file is valid W3DMesh authoring XML with the matching id inside.
                check(wx.asset_type(out) == "W3DMesh", f"{os.path.basename(out)} is a W3DMesh asset")
                cap = wx.capture_asset(out)
                check(cap.asset_id == aid, f"{os.path.basename(out)} carries asset id '{aid}' inside")
                geo = wx.parse_mesh(out)  # parses as authoring geometry
                check(geo.vertex_count > 0, f"{os.path.basename(out)} parses to non-empty geometry")

        # --- tiers: unmodified meshes stay byte-exact (object transform not baked) ---------
        tiers = {aid: tier for (_t, aid, tier) in results}
        check(all(t == "byte-exact" for t in tiers.values()),
              f"unmodified meshes export byte-exact despite the object-mode move ({tiers})")

        # --- skip honesty: the plain cube was skipped + reported --------------------------
        check(len(skipped) == 1 and skipped[0][0] == "PlainCube",
              f"the non-stashed plain cube was skipped (not aborted) ({skipped})")
        check(any("skipped 'PlainCube'" in m for m in msgs),
              "skip of the non-stashed selection was reported")
        # No file written for the plain cube.
        check(not os.path.isfile(os.path.join(wd, "W3DMesh.PlainCube.xml")),
              "no file written for the skipped non-stashed object")

        # --- transform warning fired, scene NOT mutated -----------------------------------
        check(any("non-identity object transform" in m for m in msgs),
              "a WARNING was emitted for the object-mode-moved mesh")
        check(abs(stashed[0].location[0] - 3.0) < 1e-6,
              "the operator did NOT auto-apply the transform (scene left unmutated)")

    print()
    print(f"ran {_checks} checks")
    if _fail:
        print(f"MULTI-EXPORT GATE FAILED ({len(_fail)} failure(s))")
        return 1
    print("MULTI-EXPORT GATE PASSED — one <Type>.<id>.xml per selected stashed mesh; "
          "skips + transform-warn honest.")
    return 0


if __name__ == "__main__":
    rc = main()
    sys.stdout.flush()
    os._exit(rc)
