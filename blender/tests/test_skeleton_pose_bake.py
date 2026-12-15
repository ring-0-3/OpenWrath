#!/usr/bin/env python3
"""The POSE→SKELETON BAKE gate — run INSIDE Blender:

    blender --background --python blender/tests/test_skeleton_pose_bake.py

Phase 2b, the skinned-preview keystone. A skinned mesh only visibly deforms in Blender from a
**pose** (the Armature modifier measures pose relative to rest; an edit-mode *rest* change just
re-binds and shows nothing). So pose-driven editing is the WYSIWYG way to reshape a skinned model —
and for a pose to be useful it must **export**. This gate proves the exporter now BAKES the pose:
each pivot's transform is read from the bone's POSED armature-space world (``sb.posed_world`` =
rest · pose), and a pose trips ``fingerprint_hierarchy`` (which now hashes ``matrix_basis``) so the
export takes the stated/readback path.

Decidable anchors (skeleton editing is the §4 frontier — no byte oracle for the in-game deform):
  * **idle == byte-exact** — unposed, the armature still exports byte-exact (the pose machinery is
    transparent when the pose is the identity; the 49/49 round-trip is unharmed);
  * **pose ⇒ stated** — posing a bone is detected as an edit (not silently byte-exact-dropped);
  * **bake is faithful** — reassembling the exported pivots' worlds reproduces Blender's POSED bone
    worlds (so what the viewport shows and what we export share the same skeleton), float32;
  * **mesh stays byte-exact** — the skinned/rigid MESH still exports byte-exact under the pose (we
    bake the SKELETON, not the geometry; the base verts are untouched);
  * **reversible** — clearing the pose returns the export to byte-exact == the stash.
Self-proof: the posed export DIFFERS from the stash by a real amount (not a vacuous no-op), and the
skinned mesh actually deforms in the viewport under that same pose. Zero EA (ow_test_blend_model).

NOT proven (honest): that the baked skeleton deforms correctly IN-GAME (Phase 3, human eyes). The
Blender deform matching the engine's exact linear-blend skin is the frontier this cannot decide.
"""
import math
import os
import sys
import tempfile

THIS = os.path.dirname(os.path.abspath(__file__))
ADDON_ROOT = os.path.dirname(THIS)
FIXDIR = os.path.join(THIS, "fixtures")
sys.path.insert(0, ADDON_ROOT)

import bpy  # noqa: E402
from mathutils import Matrix, Quaternion, Vector  # noqa: E402

import openwrath_import as owi  # noqa: E402
from openwrath_import import scene_builder as sb  # noqa: E402
from openwrath_import import scene_reader as sr  # noqa: E402
from openwrath_import import w3x_xml as wx  # noqa: E402

MODEL = os.path.join(FIXDIR, "ow_test_blend_model.xml")
TOL = 1e-4          # float32 matrix-accumulation headroom
MIN_MOVE = 0.05     # a real skinned deform must move the farthest vertex at least this far
_fail = []
_checks = 0


def check(cond, msg):
    global _checks
    _checks += 1
    print(("  ok: " if cond else "  FAIL: ") + msg)
    if not cond:
        _fail.append(msg)


def _reload(workdir, name):
    blend = os.path.join(workdir, name + ".blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    bpy.ops.wm.open_mainfile(filepath=blend)


def _arm():
    return next(o for o in bpy.data.objects if o.type == "ARMATURE")


def _nonroot_bone(arm):
    return next(b.name for b in arm.data.bones if b.parent is not None)


def _eval_world_verts(obj):
    dg = bpy.context.evaluated_depsgraph_get()
    eo = obj.evaluated_get(dg)
    return [eo.matrix_world @ v.co.copy() for v in eo.data.vertices]


def _baked_world_verts(obj):
    return [obj.matrix_world @ v.co.copy() for v in obj.data.vertices]


def _max_delta(a, b):
    return max((p - q).length for p, q in zip(a, b)) if a and b else float("inf")


def _reassemble_worlds(pivots):
    """Accumulate exported pivots (parent-before-child) back into armature-space world matrices —
    the inverse of readback, to compare against Blender's live posed bone worlds."""
    w = []
    for i, p in enumerate(pivots):
        x, y, z, ww = p.rotation
        loc = Matrix.Translation(Vector(p.translation)) @ Quaternion((ww, x, y, z)).to_matrix().to_4x4()
        w.append(loc if (p.parent < 0 or p.parent >= i) else w[p.parent] @ loc)
    return w


def main():
    if not os.path.isfile(MODEL):
        check(False, "fixture present: ow_test_blend_model.xml")
        return _finish()

    with tempfile.TemporaryDirectory() as wd:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        owi.import_file(MODEL, report=lambda m: None)
        _reload(wd, "bake")
        arm = _arm()
        skinned = next((o for o in bpy.data.objects if o.type == "MESH" and o.vertex_groups), None)
        rigid = next((o for o in bpy.data.objects if o.type == "MESH" and not o.vertex_groups), None)
        check(arm is not None and skinned is not None, "armature + skinned mesh imported")
        if not (arm and skinned):
            return _finish()
        bone = _nonroot_bone(arm)
        names = sb.bone_name_map(wx.hierarchy_from_capture(sr.read_capture(arm.data)))

        # ---- [0] IDLE == byte-exact (the pose machinery is transparent when unposed) ----------
        print("[0] unposed: the armature still exports BYTE-EXACT (idle machinery is transparent)")
        _, tier0, note0 = sr.export_stash_datablock(arm.data, "armature")
        check(tier0 == "byte-exact", f"unposed armature exports byte-exact (tier={tier0!r})")
        stash = wx.hierarchy_from_capture(sr.read_capture(arm.data)).pivots
        pidx = next(i for i, nm in names.items() if nm == bone)

        # ---- POSE a non-root bone (rotation + translation, NO scale) and SAVE/RELOAD ----------
        bpy.context.view_layer.objects.active = arm
        bpy.ops.object.mode_set(mode="POSE")
        pb = arm.pose.bones[bone]
        pb.rotation_mode = "QUATERNION"
        pb.rotation_quaternion = Quaternion(Vector((0.0, 0.0, 1.0)), math.radians(30.0))
        pb.location = Vector((0.0, 0.4, 0.0))
        bpy.ops.object.mode_set(mode="OBJECT")
        bpy.context.view_layer.update()
        _reload(wd, "bake")  # anti-bypass: the POSE must survive the .blend reload
        arm = _arm()
        skinned = next(o for o in bpy.data.objects if o.type == "MESH" and o.vertex_groups)
        rigid = next((o for o in bpy.data.objects if o.type == "MESH" and not o.vertex_groups), None)

        # ---- [1] POSE ⇒ stated (detected as an edit, not silently byte-exact) -----------------
        print("[1] posing a bone is detected as an edit (stated), not byte-exact-dropped")
        cap, tier1, _ = sr.export_stash_datablock(arm.data, "armature")
        check(tier1 == "stated", f"posed armature exports STATED (tier={tier1!r}) — pose survived reload")
        piv = wx.hierarchy_from_capture(cap).pivots  # the rewritten (baked) pivots

        # ---- [2] BAKE IS FAITHFUL: exported worlds == Blender's posed bone worlds --------------
        print("[2] the exported skeleton reproduces Blender's POSED bone worlds (the bake)")
        worlds = _reassemble_worlds(piv)
        dmax = 0.0
        for i, nm in names.items():
            live = arm.pose.bones[nm].matrix       # armature-space posed world (arm at identity)
            dmax = max(dmax, max(abs(worlds[i][r][c] - live[r][c]) for r in range(4) for c in range(4)))
        check(dmax < TOL, f"every exported pivot world == its live POSED bone world (|Δ|max={dmax:.3g} < {TOL:g})")
        check(len(piv) == len(stash), f"pivot count unchanged — no renumber ({len(piv)})")

        # ---- [3] SELF-PROOF: the bake is non-vacuous (posed pivot differs from the stash) ------
        print("[3] self-proof: the posed pivot DIFFERS from the stash (the bake did something)")
        dt = (Vector(piv[pidx].translation) - Vector(stash[pidx].translation)).length
        dq = (Vector(piv[pidx].rotation) - Vector(stash[pidx].rotation)).length
        check(dt > 1e-3 or dq > 1e-3,
              f"pivot[{pidx}] '{bone}' moved by the pose (|Δt|={dt:.3g}, |Δq|={dq:.3g}) — not a no-op")
        moved = _max_delta(_eval_world_verts(skinned), _baked_world_verts(skinned))
        check(moved > MIN_MOVE,
              f"the SAME pose visibly deforms the skinned mesh (farthest vertex {moved:.3g} > {MIN_MOVE:g}) "
              f"— the viewport preview and the exported skeleton are the one pose")

        # ---- [4] MESH STAYS BYTE-EXACT under the pose (we bake the skeleton, not geometry) -----
        print("[4] the skinned/rigid MESH still exports byte-exact under the pose (base verts untouched)")
        _, mtier, mnote = sr.export_mesh_object(skinned)
        check(mtier == "byte-exact", f"skinned mesh byte-exact under pose (tier={mtier!r}; {mnote})")
        if rigid is not None:
            _, rtier, _ = sr.export_mesh_object(rigid)
            check(rtier == "byte-exact", f"rigid mesh byte-exact under pose (tier={rtier!r})")

        # ---- [5] REVERSIBLE: clearing the pose returns the export to byte-exact == stash -------
        print("[5] clearing the pose returns the armature export to byte-exact (reversible)")
        bpy.context.view_layer.objects.active = arm
        bpy.ops.object.mode_set(mode="POSE")
        for pbz in arm.pose.bones:
            pbz.matrix_basis = Matrix.Identity(4)
        bpy.ops.object.mode_set(mode="OBJECT")
        bpy.context.view_layer.update()
        _, tier5, _ = sr.export_stash_datablock(arm.data, "armature")
        check(tier5 == "byte-exact", f"cleared pose -> byte-exact again (tier={tier5!r})")

    return _finish()


def _finish():
    print()
    print(f"ran {_checks} checks")
    if _fail:
        print(f"POSE-BAKE GATE FAILED ({len(_fail)} failure(s))")
        return 1
    print("POSE-BAKE GATE PASSED — a pose bakes into the exported skeleton (exported worlds == the "
          "posed bone worlds); idle is byte-exact, the mesh stays byte-exact, and clearing the pose "
          "reverts. Stated tier; the in-game deform is the frontier (not proven here).")
    return 0


if __name__ == "__main__":
    rc = main()
    sys.stdout.flush()
    os._exit(rc)
