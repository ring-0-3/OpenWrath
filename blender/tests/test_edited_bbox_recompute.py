#!/usr/bin/env python3
"""The EDITED-EXPORT BOUNDING-VOLUME gate — run INSIDE Blender:

    blender --background --python blender/tests/test_edited_bbox_recompute.py

The decidable anchor finding 0038 demands. When an edit GROWS a mesh past its shipped bounds,
the edited exporter must RECOMPUTE the ``<BoundingBox>``/``<BoundingSphere>`` from the assembled
MODEL-space verts — NOT carry the stale stash box through. A stale box no longer contains the
geometry, so the engine frustum/bounds-CULLS the overflow and the raised geometry VANISHES
in-game (confirmed: the Redeemer's raised upper arms disappeared).

**The subtlety this gate pins down.** The W3D bounds are MODEL-space, even though skinned/rigid
verts are STORED bone-local. So the box is NOT the AABB of the written ``<Vertices>`` (bone-local,
origin-ish) — it is the AABB of the ASSEMBLED model-space verts. The fixture binds a unit cube
rigidly onto an OFF-ROOT bone (``ow_test_offroot_skel`` joint at translation (3,5,7) + 90° Z), so
model space (center ≈ (3,5,7)) and bone-local (center ≈ origin) are far apart and a box in the
wrong space is unmissable.

Covers, on a GROWN edit (one vertex pushed +10 on each axis, well past the shipped box):
  * (a) the exported ``<BoundingBox>`` CONTAINS every model-space vert (min ≤ v ≤ max), tight-ish;
  * (b) the exported ``<BoundingSphere>`` CONTAINS every model-space vert (dist(center,v) ≤ radius);
  * (c) the recomputed box DIFFERS from the stash box (it was not carried through);
  * (d) the box is in MODEL space (contains the model-space verts) while the written ``<Vertices>``
        are bone-local (centered near origin) — the exact 0038 signature (box ≠ verts' frame);
  * a SELF-PROOF the gate catches the bug: the original stash box does NOT contain the grown
    model-space verts, so carrying it through (the old behaviour) WOULD fail (a) — the fixture can
    never silently stop exercising 0038.

No compiler needed — it reads the emitted authoring XML directly — so it runs whenever Blender is
present (the same contract the other Blender gates use).
"""
import os
import sys
import tempfile
import xml.etree.ElementTree as ET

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

TOL = 1e-3  # a full Blender float32 mesh store/reload round-trip is in the loop


def check(cond, msg):
    global _checks
    _checks += 1
    if not cond:
        _fail.append(msg)
        print(f"  FAIL: {msg}")
    else:
        print(f"  ok: {msg}")


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _read_bounds(xml_path):
    """(box_min, box_max, sphere_center, sphere_radius) parsed from an exported W3DMesh XML."""
    root = ET.parse(xml_path).getroot()
    mesh = list(root)[0]
    box = next(c for c in mesh if _local(c.tag) == "BoundingBox")
    mn = next(c for c in box if _local(c.tag) == "Min")
    mx = next(c for c in box if _local(c.tag) == "Max")
    sph = next(c for c in mesh if _local(c.tag) == "BoundingSphere")
    ctr = next(c for c in sph if _local(c.tag) == "Center")

    def v3(e):
        return (float(e.get("X")), float(e.get("Y")), float(e.get("Z")))

    return v3(mn), v3(mx), v3(ctr), float(sph.get("Radius"))


def _box_contains_all(bmin, bmax, pts, tol=TOL):
    return all(bmin[i] - tol <= p[i] <= bmax[i] + tol for p in pts for i in range(3))


def _sphere_contains_all(center, radius, pts, tol=TOL):
    for p in pts:
        d = sum((p[i] - center[i]) ** 2 for i in range(3)) ** 0.5
        if d > radius + tol:
            return False
    return True


def _aabb(pts):
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]; zs = [p[2] for p in pts]
    return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))


def _center(pts):
    lo, hi = _aabb(pts)
    return tuple((lo[i] + hi[i]) * 0.5 for i in range(3))


def _find_mesh(asset_id):
    return next((o for o in bpy.data.objects
                 if o.type == "MESH" and o.data.get(sb.STASH_ID) == asset_id), None)


def run():
    model_fix = os.path.join(FIXDIR, "ow_test_grow_model.xml")
    check(os.path.isfile(model_fix), "grow model fixture present (ow_test_grow_model.xml)")
    if _fail:
        return

    # The shipped box is MODEL-space (center ≈ (3,5,7)); the stored verts are bone-local (±1).
    shipped = wx.parse_mesh(os.path.join(FIXDIR, "ow_test_grow_mesh.xml"))
    stash_min, stash_max = None, None
    stash_box_el = None
    # Read the stash box straight from the fixture capture.
    scap = wx.capture_asset(os.path.join(FIXDIR, "ow_test_grow_mesh.xml"))
    for c in scap.node.children:
        if c.tag == "BoundingBox":
            stash_box_el = c
    assert stash_box_el is not None
    smn = next(c for c in stash_box_el.children if c.tag == "Min")
    smx = next(c for c in stash_box_el.children if c.tag == "Max")
    stash_min = (float(smn.attrib["X"]), float(smn.attrib["Y"]), float(smn.attrib["Z"]))
    stash_max = (float(smx.attrib["X"]), float(smx.attrib["Y"]), float(smx.attrib["Z"]))
    check(abs(stash_min[0] - 2.0) < 1e-6 and abs(stash_max[2] - 8.0) < 1e-6,
          f"stash box is the MODEL-space extent {stash_min}..{stash_max} (not bone-local ±1)")
    # The stored verts are bone-local (centered at origin), so the stash box is in a DIFFERENT
    # frame than the verts — exactly the 0038 setup.
    vctr = _center(shipped.positions)
    check(all(abs(c) < 1e-6 for c in vctr),
          f"stored <Vertices> are bone-local (center {tuple(round(c,3) for c in vctr)})")

    with tempfile.TemporaryDirectory() as wd:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        resolver = openwrath_import.AssetResolver(FIXDIR)
        openwrath_import.import_file(model_fix, resolver=resolver, report=lambda m: None)
        blend = os.path.join(wd, "grow.blend")
        bpy.ops.wm.save_as_mainfile(filepath=blend)
        bpy.ops.wm.open_mainfile(filepath=blend)  # anti-bypass: export sees only the .blend

        obj = _find_mesh("ow_test_grow_mesh")
        if obj is None:
            check(False, "a stashed sub-object 'ow_test_grow_mesh' to edit")
            return
        check(bool(obj.get(sb.ASSEMBLED_KEY)),
              "sub-object was assembled into model space at import")

        # --- GROW the mesh: push one vertex +10 on each axis (model space, since co is model
        #     space for an assembled mesh) — well past the shipped box Max (4,6,8). -----------
        gv = 6  # the bone-local (1,1,1) corner
        before = tuple(obj.data.vertices[gv].co)
        obj.data.vertices[gv].co = (before[0] + 10.0, before[1] + 10.0, before[2] + 10.0)
        obj.data.update()

        model_pts = sb.readback_mesh(obj)["positions"]  # post-edit MODEL-space verts
        grown = max(model_pts, key=lambda p: p[0] + p[1] + p[2])
        check(grown[0] > stash_max[0] + 1.0,
              f"grown vertex {tuple(round(c,2) for c in grown)} is OUTSIDE the stash box max {stash_max}")

        # --- SELF-PROOF the gate catches the bug: carrying the STASH box would NOT contain the
        #     grown model-space verts (the old behaviour → culled/vanishing geometry). ---------
        check(not _box_contains_all(stash_min, stash_max, model_pts),
              "SELF-PROOF: the stale stash box does NOT contain the grown verts — carrying it "
              "through (the 0038 bug) would cull them in-game; the gate would FAIL")

        # --- Export via the real edited path and read the recomputed bounds. ----------------
        out_xml = os.path.join(wd, "grow_out.xml")
        summary = openwrath_import.export_file(out_xml, obj=obj, report=lambda m: None)
        check("[stated]" in summary, f"edited export is STATED tier ({summary!r})")

        ex_min, ex_max, ex_ctr, ex_r = _read_bounds(out_xml)

        # (a) box contains every model-space vert.
        check(_box_contains_all(ex_min, ex_max, model_pts),
              f"(a) exported BoundingBox {tuple(round(c,2) for c in ex_min)}.."
              f"{tuple(round(c,2) for c in ex_max)} contains all model-space verts")
        # ...and it is a tight fit (equals the model-space AABB).
        tmn, tmx = _aabb(model_pts)
        tight = (all(abs(ex_min[i] - tmn[i]) < TOL for i in range(3))
                 and all(abs(ex_max[i] - tmx[i]) < TOL for i in range(3)))
        check(tight, "(a) exported BoundingBox is a tight fit (== the model-space AABB)")

        # (b) sphere contains every model-space vert.
        check(_sphere_contains_all(ex_ctr, ex_r, model_pts),
              f"(b) exported BoundingSphere (center {tuple(round(c,2) for c in ex_ctr)}, "
              f"r {ex_r:.3f}) contains all model-space verts")

        # (c) the recomputed box DIFFERS from the stash box (it was not carried through).
        differs = (any(abs(ex_min[i] - stash_min[i]) > TOL for i in range(3))
                   or any(abs(ex_max[i] - stash_max[i]) > TOL for i in range(3)))
        check(differs, "(c) recomputed box DIFFERS from the stash box (not carried through)")

        # (d) the box is in MODEL space, a DIFFERENT frame than the stored <Vertices> (bone-local):
        #     its center equals the model-space verts' center, and the written bone-local verts do
        #     NOT all fall inside it — the exact 0038 signature (box describes the model-space mesh,
        #     not the frame the <Vertices> are written in), now handled correctly.
        out_geo = wx.parse_mesh(out_xml)
        mctr = _center(model_pts)
        check(all(abs(ex_ctr[i] - mctr[i]) < TOL for i in range(3)),
              f"(d) BoundingBox center {tuple(round(c,2) for c in ex_ctr)} == the MODEL-space "
              f"verts' center {tuple(round(c,2) for c in mctr)} (model-space bounds)")
        check(not _box_contains_all(ex_min, ex_max, out_geo.positions),
              "(d) the written bone-local <Vertices> do NOT all fall inside the model-space box "
              "— box and verts live in different frames (the 0038 signature), now consistent")


def main():
    run()
    print()
    print(f"ran {_checks} checks")
    if _fail:
        print(f"EDITED-EXPORT BOUNDING-VOLUME GATE FAILED ({len(_fail)} failure(s))")
        return 1
    print("EDITED-EXPORT BOUNDING-VOLUME GATE PASSED — a grown edit recomputes model-space "
          "BoundingBox/Sphere that contain the geometry; the stale box (0038 cull) is caught.")
    return 0


if __name__ == "__main__":
    rc = main()
    sys.stdout.flush()
    os._exit(rc)
