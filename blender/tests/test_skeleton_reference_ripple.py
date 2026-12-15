#!/usr/bin/env python3
"""The SKELETON REFERENCE-RIPPLE gate — run INSIDE Blender:

    blender --background --python blender/tests/test_skeleton_reference_ripple.py

Phase 2b, finding 0047 (the step 0045 deferred). A structural skeleton edit RENUMBERS pivots, and
W3D references bones BY INDEX from two other datablocks: the W3DContainer's ``SubObject BoneIndex``
and a skinned mesh's ``<BoneInfluences>`` bone ids. 0045 refused add/remove/reorder because of this;
now ``scene_builder.plan_pivot_order`` is the ONE authority all three exports consult, so a renumber
ripples CONSISTENTLY:

  * REMOVE an UNREFERENCED bone that sits before a referenced one -> the referenced bone renumbers,
    and BOTH the container BoneIndex and the skin bone id follow it (still point at the SAME bone by
    identity); the container + skinned mesh flip to the STATED tier.
  * REMOVE a bone that STILL HAS GEOMETRY BOUND to it -> refused LOUDLY (a dangling BoneIndex would
    orphan the geometry in-game) — never silently re-pointed.
  * ADD a leaf bone -> existing indices do NOT move, so the container + skinned mesh stay BYTE-EXACT
    (only the skeleton restates, for its new pivot).

Decidable anchor (skeleton authoring is the §4 FRONTIER — no in-game byte oracle): every exported
reference still resolves, by its new index, to the SAME-NAMED bone in the exported skeleton. Zero EA
(ow_test_ripple_model: ROOT, SPARE[unreferenced], HAND; rigid bound to HAND, skin weighted 0+2).
"""
import os
import sys
import tempfile

THIS = os.path.dirname(os.path.abspath(__file__))
ADDON_ROOT = os.path.dirname(THIS)
FIXDIR = os.path.join(THIS, "fixtures")
sys.path.insert(0, ADDON_ROOT)

import bpy  # noqa: E402

import openwrath_import as owi  # noqa: E402
from openwrath_import import scene_builder as sb  # noqa: E402
from openwrath_import import scene_reader as sr  # noqa: E402
from openwrath_import import w3x_xml as wx  # noqa: E402

MODEL = os.path.join(FIXDIR, "ow_test_ripple_model.xml")
_fail = []
_checks = 0


def check(cond, msg):
    global _checks
    _checks += 1
    print(("  ok: " if cond else "  FAIL: ") + msg)
    if not cond:
        _fail.append(msg)


def _import(workdir, name):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    owi.import_file(MODEL, report=lambda m: None)
    blend = os.path.join(workdir, name + ".blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    bpy.ops.wm.open_mainfile(filepath=blend)


def _scene():
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    skin = next(o for o in bpy.data.objects if o.type == "MESH" and o.vertex_groups)
    rigid = next(o for o in bpy.data.objects if o.type == "MESH" and not o.vertex_groups)
    coll = next(c for c in bpy.data.collections if c.get(sb.STASH_KEY))
    return arm, skin, rigid, coll


def _bone_names(arm):
    return sb.bone_name_map(wx.hierarchy_from_capture(sr.read_capture(arm.data)))


def _edit_remove(arm, bone_name):
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    ebs = arm.data.edit_bones
    ebs.remove(ebs[bone_name])
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.context.view_layer.update()


def _subobjects(cap):
    """{render_mesh_name: bone_index} from a W3DContainer capture node. Keyed by the MESH name
    (stable across the byte-exact and stated paths; the SubObjectID is derived differently on the
    stated path, so it is not a reliable key)."""
    out = {}
    for c in cap.node.children:
        if c.tag != "SubObject":
            continue
        bi = int(c.attrib.get("BoneIndex", "0"))
        mesh = None
        for ro in c.children:
            if ro.tag == "RenderObject":
                for m in ro.children:
                    mesh = (m.text or "").strip()
        if mesh:
            out[mesh] = bi
    return out


def _skin_bone_ids(cap):
    """The set of bone ids the skin capture actually references (weight>0), across all vertices."""
    geo = wx.mesh_geometry_from_capture(cap)
    ids = set()
    for v in range(len(geo.influences)):
        ids.update(geo.nonzero_influences(v).keys())
    return ids


def main():
    if not os.path.isfile(MODEL):
        check(False, "fixture present: ow_test_ripple_model.xml")
        return _finish()

    with tempfile.TemporaryDirectory() as wd:
        # ---- [0] baseline: nothing edited -> container + skin export BYTE-EXACT ---------------
        print("[0] baseline (no edit): container + skinned mesh export byte-exact")
        _import(wd, "ripple")
        arm, skin, rigid, coll = _scene()
        nm = _bone_names(arm)      # {0:ROOT, 1:SPARE, 2:HAND}
        _, ctier0, _ = sr.export_stash_datablock(coll, "container")
        _, stier0, _ = sr.export_mesh_object(skin)
        check(ctier0 == "byte-exact", f"container byte-exact at baseline (tier={ctier0!r})")
        check(stier0 == "byte-exact", f"skinned mesh byte-exact at baseline (tier={stier0!r})")
        # confirm the fixture really binds HAND at index 2 + skin references bone 2 (non-vacuity)
        RIG, SKN = "ow_test_offroot_rigid", "ow_test_ripple_skin"
        base_cap, _, _ = sr.export_stash_datablock(coll, "container")
        base_sub = _subobjects(base_cap)
        check(base_sub.get(RIG) == 2,
              f"baseline: the rigid mesh is bound to HAND at BoneIndex 2 ({base_sub})")

        # ---- [1] REMOVE the unreferenced SPARE -> HAND renumbers 2->1, refs FOLLOW -------------
        print("[1] remove SPARE (unreferenced) -> container BoneIndex + skin bone id ripple to HAND's new index")
        _import(wd, "ripple")
        arm, skin, rigid, coll = _scene()
        nm = _bone_names(arm)
        _edit_remove(arm, nm[1])   # remove SPARE (pivot 1)

        hcap, htier, _ = sr.export_stash_datablock(arm.data, "armature")
        hp = wx.hierarchy_from_capture(hcap).pivots
        hand_new = next((i for i, p in enumerate(hp) if p.name == "HAND"), None)
        check(htier == "stated", f"skeleton exports stated after a structural edit (tier={htier!r})")
        check(len(hp) == 2 and hand_new == 1,
              f"HAND renumbered 2->1 in the exported skeleton (pivots={[p.name for p in hp]})")

        ccap, ctier, _ = sr.export_stash_datablock(coll, "container")
        sub = _subobjects(ccap)
        check(ctier == "stated", f"container flips to stated (skeleton renumbered) (tier={ctier!r})")
        check(sub.get(RIG) == hand_new,
              f"rigid BoneIndex remapped to HAND's new index {hand_new} ({sub})")
        rig_resolves = sub.get(RIG) is not None and hp[sub[RIG]].name == "HAND"
        resolved = hp[sub[RIG]].name if sub.get(RIG) is not None else "?"
        check(rig_resolves,
              f"the rigid's exported BoneIndex still resolves to HAND by identity "
              f"(pivot[{sub.get(RIG)}]={resolved!r})")

        scap, stier, _ = sr.export_mesh_object(skin)
        ids = _skin_bone_ids(scap)
        check(stier == "stated", f"skinned mesh flips to stated (skin bone ids renumber) (tier={stier!r})")
        check(ids == {0, hand_new},
              f"skin bone ids remapped to {{ROOT=0, HAND={hand_new}}} — HAND's 2 became {hand_new} ({sorted(ids)})")
        check(all(0 <= i < len(hp) for i in ids) and hp[hand_new].name == "HAND",
              "every skin bone id resolves into the exported skeleton, HAND by identity")

        # ---- [2] REMOVE the REFERENCED HAND -> loud refusal (orphaned geometry) ----------------
        print("[2] remove HAND (still bound by the rigid + skin) -> refused LOUDLY")
        _import(wd, "ripple")
        arm, skin, rigid, coll = _scene()
        nm = _bone_names(arm)
        _edit_remove(arm, nm[2])   # remove HAND (pivot 2) — geometry is bound to it
        try:
            sr.export_stash_datablock(coll, "container")
            check(False, "expected a LOUD refusal removing a referenced bone, but export succeeded")
        except Exception as e:
            msg = str(e).lower()
            check("remov" in msg and ("rig" in msg or "orphan" in msg),
                  f"container refuses + names the orphaned binding (msg: {str(e).splitlines()[0]})")

        # ---- [3] ADD a leaf bone -> existing indices unmoved, refs stay BYTE-EXACT -------------
        print("[3] add a leaf bone -> container + skinned mesh stay byte-exact (no existing index moved)")
        _import(wd, "ripple")
        arm, skin, rigid, coll = _scene()
        nm = _bone_names(arm)
        bpy.context.view_layer.objects.active = arm
        bpy.ops.object.mode_set(mode="EDIT")
        nb = arm.data.edit_bones.new("EXTRA")
        nb.head = (0.0, 0.0, 0.0)
        nb.tail = (0.0, 0.1, 0.0)
        nb.parent = arm.data.edit_bones[nm[0]]
        bpy.ops.object.mode_set(mode="OBJECT")
        bpy.context.view_layer.update()
        hcap2, htier2, _ = sr.export_stash_datablock(arm.data, "armature")
        _, ctier2, _ = sr.export_stash_datablock(coll, "container")
        _, stier2, _ = sr.export_mesh_object(skin)
        names2 = [p.name for p in wx.hierarchy_from_capture(hcap2).pivots]
        check(htier2 == "stated" and "EXTRA" in names2,
              f"skeleton restates with the new EXTRA pivot ({names2})")
        check(ctier2 == "byte-exact",
              f"container stays byte-exact (no existing BoneIndex moved) (tier={ctier2!r})")
        check(stier2 == "byte-exact",
              f"skinned mesh stays byte-exact (no skin bone id moved) (tier={stier2!r})")

    return _finish()


def _finish():
    print()
    print(f"ran {_checks} checks")
    if _fail:
        print(f"REFERENCE-RIPPLE GATE FAILED ({len(_fail)} failure(s))")
        return 1
    print("REFERENCE-RIPPLE GATE PASSED — removing an unreferenced bone ripples the container "
          "BoneIndex + skin bone ids to the renumbered pivot (same bone by identity); removing a "
          "referenced bone is refused loudly; a leaf add keeps referencing datablocks byte-exact.")
    return 0


if __name__ == "__main__":
    rc = main()
    sys.stdout.flush()
    os._exit(rc)
