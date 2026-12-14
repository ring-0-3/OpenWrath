#!/usr/bin/env python3
"""The MESH↔SKELETON COUPLING gate — run INSIDE Blender:

    blender --background --python blender/tests/test_mesh_skeleton_coupling.py

Phase 2a (finding 0044): the importer now BINDS each mesh to the armature so it FOLLOWS the
skeleton when the bones are posed — skinned meshes via an Armature modifier on their bone-named
vertex groups, rigid sub-objects via bone-parenting. Before this, ``bind_mesh_to_armature`` only
object-parented the mesh, so moving a bone did nothing (the vertex groups were inert).

Live coupling is the §4 FRONTIER (docs/design/verification-blind-spots.md): the *in-game* deform
has no byte oracle (Phase 3, human eyes). So the binding is proven here with the decidable anchors
it DOES have, and the gate is LOUD + carries a self-proof it is not vacuous:

  1.  BINDING PRESENT  — the skinned mesh has an Armature modifier pointed at the armature; the
                         rigid mesh is bone-parented to its sub-object bone. Survives a .blend
                         save/reload (anti-bypass, like the other gates).
  1b. GROUPS == SOURCE — each skin vertex's Blender groups equal the fixture's <BoneInfluences>
                         (parsed by the one w3x_xml parser). Closes the deform oracle's blind spot:
                         it reads the same groups, so without this it would only prove the modifier
                         is configured right, not that the groups carry the authored weights.
  2.  REST == BIND     — at the rest pose the binding is IDENTITY: the depsgraph-evaluated
                         (deformed) mesh equals the baked bind-pose geometry bit-for-float. The
                         coupling adds no drift to the static view.
  3.  DEFORM IS REAL   — posing a bone MOVES the mesh (non-vacuous), and the moved vertices match
      + CORRECT          an INDEPENDENTLY computed normalised linear-blend-skin formula
                         (skinned) / the exact single-bone rigid delta (rigid). Decidable; no
                         in-game needed. This is a faithful VISUALISATION of the skin, not the
                         engine's exact deform (stated honestly — Phase 3 is human-eyes).
  4.  BYTE-EXACT KEPT  — the 49/49 regression guard at fixture scale: an UNMODIFIED bound mesh
                         (even after it has been posed) still exports BYTE-EXACT. The coupling
                         must not flip an unedited mesh to the stated tier (it reads the
                         unevaluated obj.data, which a modifier / bone-parent never bakes).
  5.  RE-PARENT LOUD   — re-binding a rigid part to a different bone in Blender is DETECTED and
                         reported on export (Phase 2a does not yet honour it — never silent).
  SELF-PROOF           — with the binding REVERTED (modifier removed), the SAME pose moves NOTHING,
                         so step 3's motion is the binding's doing (the real non-vacuity proof).

What it PROVES: the mesh follows the skeleton in Blender, faithfully, with zero cost to the
byte-exact export path. What it does NOT prove: that the deform matches the game engine in-game
(Phase 3). Honesty about that boundary is the point.

Zero EA content — synthetic fixtures: ow_test_blend_model.xml binds one RIGID + one BLENDED-SKIN
sub-object (ow_test_blend_skin — two <BoneInfluences> channels, channel-0 NOT the max weight, so
weight normalisation/blending is exercised) onto the off-root 'joint' skeleton.
"""
import os
import sys
import tempfile

THIS = os.path.dirname(os.path.abspath(__file__))
ADDON_ROOT = os.path.dirname(THIS)
FIXDIR = os.path.join(THIS, "fixtures")
sys.path.insert(0, ADDON_ROOT)

import bpy  # noqa: E402
from mathutils import Matrix, Quaternion, Vector  # noqa: E402

import openwrath_import  # noqa: E402
from openwrath_import import scene_builder as sb  # noqa: E402
from openwrath_import import scene_reader as sr  # noqa: E402
from openwrath_import import w3x_xml as wx  # noqa: E402

TOL_REST = 1e-5    # rest-pose identity: baked vs evaluated, per component (float32 headroom)
TOL_LBS = 1e-4     # posed vs independently-computed LBS/rigid-delta, per component
MIN_MOVE = 0.05    # a real deform must move the farthest vertex at least this far (non-vacuous)

_fail = []
_checks = 0


def check(cond, msg):
    global _checks
    _checks += 1
    print(("  ok: " if cond else "  FAIL: ") + msg)
    if not cond:
        _fail.append(msg)


def _import_reload(xml_path, workdir, name):
    """Import, then SAVE + RELOAD the .blend (anti-bypass): the binding must survive the round
    trip through Blender's own serialisation, proving it is real datablock state, not a transient."""
    openwrath_import.import_file(xml_path, report=lambda m: None)
    blend = os.path.join(workdir, name + ".blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    bpy.ops.wm.open_mainfile(filepath=blend)


def _eval_world_verts(obj):
    """Depsgraph-evaluated (modifiers + parent applied) world-space vertex positions."""
    dg = bpy.context.evaluated_depsgraph_get()
    eo = obj.evaluated_get(dg)
    me = eo.to_mesh()
    try:
        return [eo.matrix_world @ v.co.copy() for v in me.vertices]
    finally:
        eo.to_mesh_clear()


def _baked_world_verts(obj):
    """The baked bind-pose world verts straight off the UNevaluated datablock (what the importer
    put there). At the rest pose this is what the binding must reproduce exactly."""
    return [obj.matrix_world @ v.co.copy() for v in obj.data.vertices]


def _max_delta(a, b):
    return max((va - vb).length for va, vb in zip(a, b)) if a else 0.0


def _classify(coll_name):
    """Find the SKINNED mesh (has vertex groups), the RIGID mesh (mesh, no vertex groups), and the
    armature in the imported model."""
    arm = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
    skinned = rigid = None
    for o in bpy.data.objects:
        if o.type != "MESH" or o.data is None or not o.data.get(sb.STASH_KEY):
            continue
        if o.vertex_groups:
            skinned = o
        else:
            rigid = o
    return arm, skinned, rigid


def _pose_bone(arm, bone_name, quat):
    """Rotate one pose bone by ``quat`` (in its own space) and push the change through the
    depsgraph. Returns to Object Mode. Posing (not editing) is what a user does to check deform."""
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="POSE")
    pb = arm.pose.bones[bone_name]
    pb.rotation_mode = "QUATERNION"
    pb.rotation_quaternion = quat
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.context.view_layer.update()


def _clear_pose(arm):
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="POSE")
    for pb in arm.pose.bones:
        pb.matrix_basis = Matrix.Identity(4)
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.context.view_layer.update()


def _expected_lbs(obj, arm):
    """Independently compute the normalised linear-blend-skin deform for every vertex, from the
    pose/rest bone matrices + the vertex-group weights — NOT from the result we are checking. This
    is the decidable oracle for the skinned deform (Blender's Armature modifier normalises per-vertex
    weights and blends ``pose_b @ rest_b⁻¹`` linearly with Preserve-Volume off — the default)."""
    gname = {g.index: g.name for g in obj.vertex_groups}
    rest = {b.name: b.matrix_local.copy() for b in arm.data.bones}
    pose = {pb.name: pb.matrix.copy() for pb in arm.pose.bones}
    out = []
    for v in obj.data.vertices:
        co = obj.matrix_world @ v.co.copy()  # bind-pose world (object at identity)
        terms = []
        wsum = 0.0
        for ge in v.groups:
            name = gname.get(ge.group)
            if name in rest and name in pose and ge.weight > 0.0:
                terms.append((ge.weight, pose[name] @ rest[name].inverted()))
                wsum += ge.weight
        if wsum <= 0.0:
            out.append(co)
            continue
        acc = Vector((0.0, 0.0, 0.0))
        for w, m in terms:
            acc += (w / wsum) * (m @ co)
        out.append(acc)
    return out


def _rigid_delta(arm, bone_name):
    """The exact rigid pose delta of one bone: ``pose @ rest⁻¹`` (armature space, arm at identity).
    The bone-tail parent origin cancels in this delta, so it is the pure rigid motion."""
    rest = arm.data.bones[bone_name].matrix_local
    pose = arm.pose.bones[bone_name].matrix
    return pose @ rest.inverted()


def main():
    model = os.path.join(FIXDIR, "ow_test_blend_model.xml")
    skin_xml = os.path.join(FIXDIR, "ow_test_blend_skin.xml")
    if not (os.path.isfile(model) and os.path.isfile(skin_xml)):
        check(False, "fixtures present: ow_test_blend_model.xml + ow_test_blend_skin.xml")
        return _finish()

    with tempfile.TemporaryDirectory() as wd:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        _import_reload(model, wd, "coupling")
        arm, skinned, rigid = _classify("ow_test_blend_model")

        check(arm is not None, "an armature was imported")
        check(skinned is not None, "a SKINNED mesh (with vertex groups) was imported")
        check(rigid is not None, "a RIGID mesh (no vertex groups) was imported")
        if not (arm and skinned and rigid):
            return _finish()

        # ---- 1. BINDING PRESENT (survived the .blend reload) -----------------------------
        print("[1] binding present after save/reload")
        armmods = [m for m in skinned.modifiers if m.type == "ARMATURE" and m.object == arm]
        check(bool(armmods), "skinned mesh has an Armature modifier bound to the armature")
        check(rigid.parent == arm and rigid.parent_type == "BONE" and rigid.parent_bone,
              f"rigid mesh is bone-parented to a bone (parent_bone={rigid.parent_bone!r})")

        # ---- 1b. THE GROUPS MATCH THE SOURCE (close the oracle's blind spot) ---------------
        # _expected_lbs reads the SAME vertex groups the modifier reads, so by itself it only proves
        # the modifier is configured right — NOT that those groups carry the fixture's real weights.
        # Parse the source W3DMesh XML (the one parser, invariant 3) and assert each vertex's
        # Blender group {bone_id: weight} equals its <BoneInfluences> channels. Now the deform oracle
        # is anchored to the authored data, not to itself.
        print("[1b] skin vertex groups == the source <BoneInfluences> (weights + bones)")
        src = wx.parse_mesh(skin_xml)
        name_to_id = sr._group_name_to_bone_id(skinned)
        gname = {g.index: g.name for g in skinned.vertex_groups}
        mismatch = None
        for vi, v in enumerate(skinned.data.vertices):
            got = {}
            for ge in v.groups:
                bid = name_to_id.get(gname[ge.group])
                if bid is None:
                    mismatch = f"vertex {vi}: group {gname[ge.group]!r} maps to no bone id"
                    break
                got[bid] = round(ge.weight, 6)
            want = {b: round(w, 6) for b, w in src.nonzero_influences(vi).items()}
            if mismatch or got != want:
                mismatch = mismatch or f"vertex {vi}: groups {got} != source influences {want}"
                break
        check(mismatch is None,
              "every skin vertex's groups equal the source <BoneInfluences> (bones + weights)"
              + (f" — {mismatch}" if mismatch else ""))

        # ---- 2. REST == BIND (binding is identity at the rest pose) -----------------------
        print("[2] rest pose == baked bind pose (coupling adds no drift)")
        _clear_pose(arm)
        d_skin = _max_delta(_eval_world_verts(skinned), _baked_world_verts(skinned))
        check(d_skin < TOL_REST,
              f"skinned: evaluated rest verts == baked bind pose (|Δ|max={d_skin:.3g} < {TOL_REST:g})")
        d_rig = _max_delta(_eval_world_verts(rigid), _baked_world_verts(rigid))
        check(d_rig < TOL_REST,
              f"rigid: evaluated rest verts == baked bind pose (|Δ|max={d_rig:.3g} < {TOL_REST:g})")

        # ---- 3. DEFORM IS REAL + CORRECT --------------------------------------------------
        print("[3] posing a bone deforms the mesh, matching an independent formula")
        # Skinned: pose the skin's bone(s). Rotate every non-root bone ~35° about X so a skinned
        # vertex that is weighted to a posed bone actually moves.
        baked_skin = _baked_world_verts(skinned)
        rot = Quaternion(Vector((1.0, 0.0, 0.0)), 0.6109)  # ~35°
        posed_any = False
        for b in arm.data.bones:
            if b.parent is not None:  # leave the root at identity
                _pose_bone(arm, b.name, rot)
                posed_any = True
        check(posed_any, "the skeleton has at least one non-root bone to pose")

        got_skin = _eval_world_verts(skinned)
        moved = _max_delta(got_skin, baked_skin)
        check(moved > MIN_MOVE,
              f"skinned deform is NON-VACUOUS (farthest vertex moved {moved:.3g} > {MIN_MOVE:g}) "
              f"— the mesh actually follows the posed bones")
        exp_skin = _expected_lbs(skinned, arm)
        err_skin = _max_delta(got_skin, exp_skin)
        check(err_skin < TOL_LBS,
              f"skinned deform matches independent normalised-LBS formula (|Δ|max={err_skin:.3g} "
              f"< {TOL_LBS:g})")

        # Rigid: pose its own bone and check the exact single-bone rigid delta.
        _clear_pose(arm)
        baked_rig = _baked_world_verts(rigid)
        rb = rigid.parent_bone
        _pose_bone(arm, rb, Quaternion(Vector((0.0, 0.0, 1.0)), 0.7854))  # 45° about Z
        got_rig = _eval_world_verts(rigid)
        moved_r = _max_delta(got_rig, baked_rig)
        check(moved_r > MIN_MOVE,
              f"rigid part is NON-VACUOUS when its bone is posed (moved {moved_r:.3g} > {MIN_MOVE:g})")
        delta = _rigid_delta(arm, rb)
        exp_rig = [delta @ w for w in baked_rig]
        err_rig = _max_delta(got_rig, exp_rig)
        check(err_rig < TOL_LBS,
              f"rigid follow matches the exact bone pose delta (|Δ|max={err_rig:.3g} < {TOL_LBS:g})")

        # ---- 4. BYTE-EXACT KEPT (the 49/49 regression guard, at fixture scale) ------------
        print("[4] an unmodified bound mesh still exports BYTE-EXACT (even after being posed)")
        # Both meshes are still UNEDITED geometry (we only posed bones / added a modifier). The
        # byte-exact path reads the unevaluated obj.data, so the coupling must not flip the tier.
        _clear_pose(arm)
        for name, o in (("skinned", skinned), ("rigid", rigid)):
            _, tier, note = sr.export_mesh_object(o)
            check(tier == "byte-exact",
                  f"{name} mesh exports byte-exact after binding+pose (tier={tier!r}; {note})")

        # ---- 5. RE-PARENT DIVERGENCE IS REPORTED LOUDLY (never silent) --------------------
        print("[5] re-binding a rigid part to another bone is caught + reported on export")
        other = next((b.name for b in arm.data.bones if b.name != rigid.parent_bone), None)
        check(other is not None, "the skeleton has a second bone to re-parent the rigid part onto")
        if other is not None:
            was = rigid.parent_bone
            rigid.parent_bone = other
            _, _, note = sr.export_mesh_object(rigid)
            check("re-parented" in note and other in note,
                  f"a rigid re-parent ({was!r} -> {other!r}) is reported loudly on export "
                  f"(note: {note})")
            rigid.parent_bone = was  # restore

        # ---- SELF-PROOF: with the binding REVERTED, posing does NOTHING -------------------
        # The real non-vacuity proof (0040 discipline): strip the Armature modifier (the state
        # before this change — object-parent only), pose the SAME bones, and assert the mesh does
        # NOT move. So the step-3 deform is caused by the binding this finding added, not by
        # anything incidental. ("Cleared pose returns to bind" is not that proof — this is.)
        print("[self-proof] revert the binding (remove the modifier) -> posing moves NOTHING")
        _clear_pose(arm)
        for m in list(skinned.modifiers):
            skinned.modifiers.remove(m)
        for b in arm.data.bones:
            if b.parent is not None:
                _pose_bone(arm, b.name, rot)
        dead = _max_delta(_eval_world_verts(skinned), baked_skin)
        check(dead < TOL_REST,
              f"with the Armature modifier removed, the SAME pose leaves the mesh at bind "
              f"(|Δ|max={dead:.3g} < {TOL_REST:g}) — so step 3's {moved:.3g} move is the binding's "
              f"doing, not a pre-existing offset (the gate is not vacuous)")

    return _finish()


def _finish():
    print()
    print(f"ran {_checks} checks")
    if _fail:
        print(f"MESH↔SKELETON COUPLING GATE FAILED ({len(_fail)} failure(s))")
        return 1
    print("MESH↔SKELETON COUPLING GATE PASSED — the mesh follows the skeleton faithfully in "
          "Blender, byte-exact export unaffected (stated tier for the deform; not in-game-proven).")
    return 0


if __name__ == "__main__":
    rc = main()
    sys.stdout.flush()
    os._exit(rc)
