#!/usr/bin/env python3
"""The SKELETON STRUCTURAL-EDIT gate — run INSIDE Blender:

    blender --background --python blender/tests/test_skeleton_structural_edit.py

Phase 2b: editing a bone's *transform* round-trips faithfully (gate 15); this gate proves a
STRUCTURAL edit of the SKELETON ITSELF round-trips too. The importer stamps each bone with its
PIVOT INDEX (a stable id surviving a rename; ``scene_builder.PIVOT_INDEX_KEY``), and the exporter
rebuilds the pivot order from ``scene_builder.plan_pivot_order``:

  * RENAME                         -> faithful (emit the live name)
  * REPARENT keeping parent<child  -> faithful (new parent index + recomputed local; world preserved)
  * ADD                            -> faithful (a new pivot appended after its stamped siblings)
  * REMOVE (unreferenced)          -> faithful (the pivot is dropped, indices compact)
  * ORDER-INVERTING reparent       -> faithful (the pivots are topologically RE-ORDERED so the new
                                      parent precedes its child — W3D's parent-before-child rule)

Add / remove / reorder RENUMBER pivots, which ripples into every mesh ``BoneIndex`` and skin bone id
— that cross-datablock remap (and the loud refusal for removing a bone that still has geometry
bound) is the sibling gate ``test_skeleton_reference_ripple.py`` (finding 0047). This gate is the
SKELETON-only half. Skeleton authoring is the §4 FRONTIER (no byte oracle); the decidable anchors
are the reparent's preserved world rest and the correct new pivot order/parents. Zero EA
(ow_test_rich_skel: ROOT<-SPINE<-ARM; ow_test_branch_skel: ROOT->{LEFT,RIGHT}).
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

import openwrath_import as owi  # noqa: E402
from openwrath_import import scene_builder as sb  # noqa: E402
from openwrath_import import scene_reader as sr  # noqa: E402
from openwrath_import import w3x_xml as wx  # noqa: E402

SKEL = os.path.join(FIXDIR, "ow_test_rich_skel.xml")        # chain: ROOT<-SPINE<-ARM
BRANCH = os.path.join(FIXDIR, "ow_test_branch_skel.xml")    # branch: ROOT -> {LEFT, RIGHT}
_fail = []
_checks = 0


def check(cond, msg):
    global _checks
    _checks += 1
    print(("  ok: " if cond else "  FAIL: ") + msg)
    if not cond:
        _fail.append(msg)


def _fresh(workdir, name, fixture=SKEL):
    """Import the skeleton and SAVE+RELOAD the .blend (anti-bypass: the PIVOT_INDEX stamp must
    survive Blender's own serialisation to drive the readback). Returns the armature object."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    owi.import_file(fixture, report=lambda m: None)
    blend = os.path.join(workdir, name + ".blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    bpy.ops.wm.open_mainfile(filepath=blend)
    return next(o for o in bpy.data.objects if o.type == "ARMATURE")


def _names(arm):
    return sb.bone_name_map(wx.hierarchy_from_capture(sr.read_capture(arm.data)))


def _worlds(pivots):
    w = []
    for i, p in enumerate(pivots):
        x, y, z, ww = p.rotation
        loc = Matrix.Translation(Vector(p.translation)) @ Quaternion((ww, x, y, z)).to_matrix().to_4x4()
        w.append(loc if (p.parent < 0 or p.parent >= i) else w[p.parent] @ loc)
    return w


def _edit(arm, fn):
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    try:
        fn(arm.data.edit_bones)
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")
    bpy.context.view_layer.update()


def _export_pivots(workdir, tag):
    out = os.path.join(workdir, tag + ".xml")
    owi.export_file(out, asset_type="W3DHierarchy", report=lambda m: None)
    return wx.parse_hierarchy(out).pivots


def gate_stamp_survives(wd):
    print("[0] the pivot-index stamp survives the .blend reload (drives the whole gate)")
    arm = _fresh(wd, "stamp")
    stamped = {b.name: b.get(sb.PIVOT_INDEX_KEY) for b in arm.data.bones}
    check(all(v is not None for v in stamped.values()) and len(set(stamped.values())) == 3,
          f"every bone carries a distinct pivot-index stamp after reload ({stamped})")
    # no-op must NOT raise (so the loud-fails below are not vacuous)
    try:
        sr.readback_hierarchy(arm.data, sr.read_capture(arm.data))
        check(True, "no-op readback does NOT raise (loud-fail is not vacuous)")
    except Exception as e:
        check(False, f"no-op readback unexpectedly raised: {e}")


def gate_rename(wd):
    print("[1] RENAME a bone -> faithful (live name emitted, topology intact)")
    arm = _fresh(wd, "rename")
    arm_name = _names(arm)[2]  # ARM
    arm.data.bones[arm_name].name = "WEAPON_ARM"
    piv = _export_pivots(wd, "rename")
    check(len(piv) == 3, f"pivot count unchanged ({len(piv)})")
    check(piv[2].name == "WEAPON_ARM", f"pivot[2] name reflects the rename ({piv[2].name!r})")
    check(piv[2].parent == 1 and piv[1].name == "SPINE" and piv[0].name == "ROOT",
          "topology + other pivots untouched by a rename")


def gate_reparent_valid(wd):
    print("[2] REPARENT ARM from SPINE(1) to ROOT(0) [parent<child] -> faithful, world preserved")
    arm = _fresh(wd, "reparent")
    nm = _names(arm)
    world_before = arm.data.bones[nm[2]].matrix_local.copy()
    _edit(arm, lambda ebs: setattr(ebs[nm[2]], "parent", ebs[nm[0]]))
    piv = _export_pivots(wd, "reparent")
    check(len(piv) == 3, f"pivot count unchanged — no renumber ({len(piv)})")
    check(piv[2].parent == 0, f"pivot[2] parent is now 0 (ROOT), was 1 ({piv[2].parent})")
    check(piv[2].name == "ARM", "the reparented pivot keeps its index identity (still pivot[2]=ARM)")
    # decidable: the bone's WORLD rest is unchanged by the reparent (only its parent + local frame).
    w = _worlds(piv)
    dworld = max((w[2][r][c] - world_before[r][c]) for r in range(4) for c in range(4))
    check(abs(dworld) < 1e-4,
          f"ARM's world rest is preserved through the reparent (|Δ|max={abs(dworld):.3g})")


def gate_add(wd):
    print("[3] ADD a bone -> faithful (new pivot appended after its stamped siblings, parent valid)")
    arm = _fresh(wd, "add")
    nm = _names(arm)   # {0:ROOT, 1:SPINE, 2:ARM}
    def fn(ebs):
        nb = ebs.new("EXTRA_BONE")
        nb.head = (0.0, 0.0, 0.0)
        nb.tail = (0.0, 0.1, 0.0)
        nb.parent = ebs[nm[0]]   # parent the new bone to ROOT
    _edit(arm, fn)
    piv = _export_pivots(wd, "add")
    names = [p.name for p in piv]
    check(len(piv) == 4, f"pivot count grew to 4 ({names})")
    check("EXTRA_BONE" in names, f"the added bone is a NEW pivot ({names})")
    ei = names.index("EXTRA_BONE")
    check(piv[ei].parent == 0 and piv[ei].parent < ei,
          f"added pivot is parented to ROOT(0), parent<child (parent={piv[ei].parent}, idx={ei})")
    check(names[:3] == ["ROOT", "SPINE", "ARM"] and [piv[i].parent for i in range(3)] == [-1, 0, 1],
          "the original three pivots keep their order + parents (added bone didn't disturb them)")
    # The schema requires a <FixupMatrix> on EVERY pivot, so an ADDED bone must carry one or the
    # hierarchy fails to compile (a fire/attach bone authored in Blender). Default is identity.
    check(piv[ei].fixup == wx.identity_fixup(),
          f"the added pivot carries the identity FixupMatrix (schema-required) (fixup={piv[ei].fixup})")


def gate_remove(wd):
    print("[4] REMOVE an unreferenced bone -> faithful (pivot dropped, indices compact)")
    arm = _fresh(wd, "remove")
    nm = _names(arm)
    _edit(arm, lambda ebs: ebs.remove(ebs[nm[2]]))   # delete ARM (a leaf, nothing bound to it)
    piv = _export_pivots(wd, "remove")
    names = [p.name for p in piv]
    check(len(piv) == 2, f"pivot count dropped to 2 ({names})")
    check(names == ["ROOT", "SPINE"], f"ARM removed; ROOT/SPINE remain, in order ({names})")
    check([p.parent for p in piv] == [-1, 0], f"parents stay compact + valid ({[p.parent for p in piv]})")


def gate_reparent_inverting(wd):
    print("[5] ORDER-INVERTING reparent (LEFT under RIGHT, branched skel) -> faithful topo reorder")
    # A chain can't be order-inverted without forming a cycle (Blender refuses); the branched fixture
    # has two SIBLINGS, so parenting LEFT under RIGHT is legal in Blender yet needs the exporter to
    # RE-ORDER the pivots (RIGHT before its new child LEFT) to keep W3D's parent-before-child rule.
    arm = _fresh(wd, "invert", BRANCH)
    nm = _names(arm)   # {0:ROOT, 1:LEFT, 2:RIGHT}
    _edit(arm, lambda ebs: setattr(ebs[nm[1]], "parent", ebs[nm[2]]))
    piv = _export_pivots(wd, "invert")
    names = [p.name for p in piv]
    check(len(piv) == 3, f"pivot count unchanged ({names})")
    check(names.index("RIGHT") < names.index("LEFT"),
          f"RIGHT was reordered BEFORE its new child LEFT ({names})")
    li, ri = names.index("LEFT"), names.index("RIGHT")
    check(piv[li].parent == ri and piv[li].parent < li,
          f"LEFT is parented to RIGHT, parent<child (parent={piv[li].parent}, idx={li})")
    check(all(p.parent == -1 or 0 <= p.parent < i for i, p in enumerate(piv)),
          "every exported pivot keeps parent-before-child")


def main():
    if not os.path.isfile(SKEL):
        check(False, f"fixture present: {os.path.basename(SKEL)}")
        return _finish()
    with tempfile.TemporaryDirectory() as wd:
        gate_stamp_survives(wd)
        gate_rename(wd)
        gate_reparent_valid(wd)
        gate_add(wd)
        gate_remove(wd)
        gate_reparent_inverting(wd)
    return _finish()


def _finish():
    print()
    print(f"ran {_checks} checks")
    if _fail:
        print(f"SKELETON STRUCTURAL-EDIT GATE FAILED ({len(_fail)} failure(s))")
        return 1
    print("SKELETON STRUCTURAL-EDIT GATE PASSED — rename, reparent, add, remove, and "
          "order-inverting reparent all round-trip the SKELETON faithfully (correct new pivot "
          "order + parents; reparent preserves world rest). Reference ripple: see gate 19.")
    return 0


if __name__ == "__main__":
    rc = main()
    sys.stdout.flush()
    os._exit(rc)
