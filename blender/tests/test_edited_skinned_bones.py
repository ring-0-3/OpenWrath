#!/usr/bin/env python3
"""The EDITED-SKINNED-MESH bone-id gate — run INSIDE Blender:

    blender --background --python blender/tests/test_edited_skinned_bones.py

The decidable anchor finding 0035 demands, and the missing coverage every prior gate lacked.
An edited *skinned* mesh must export with its **correct, varied** per-vertex bone influences —
the bone ids the importer assigned — so it DEFORMS in-game instead of welding rigidly to the
root bone.

**Why the earlier gates missed the bug (the coverage blind spot).** 0028 only exercised the
*unmodified* (byte-exact) path (the verbatim stash, never the readback). 0033/0034's compile
gate asserts the edited export *validates*, and `Bone="0"` is valid XML — a total weight
collapse compiles green. Crucially, that gate imports a STANDALONE skin fixture, whose vertex
groups are named `bone_0`/`bone_1` (the fallback form), so the real-bone-name inversion path was
never exercised. Finding 0035: a full-model import names skin groups after the REAL pivot names
(`root`, `arm`, … — like `ROOTTRANSFORM`/`B_SPINE` on a shipped unit), and the old readback
understood only the `bone_<id>` fallback, collapsing every real name to bone 0.

**This gate closes that hole.** It imports the FULL model (`ow_test_model.xml` →
`ow_test_skel` hierarchy + `ow_test_cube` skin), so the skin's vertex groups are named after the
REAL bones (`root`, `arm`) — exactly the case 0035 breaks on. It then:
  * proves the fixture is adversarial — the groups carry real (non-`bone_`) names, and the OLD
    parse (`startswith('bone_') else 0`) WOULD collapse them all to bone 0 (the bug, reproduced
    in-test so the fixture can never silently stop exercising it);
  * edits the mesh (moves a vertex → the stated reconstruction path);
  * exports, and asserts the exported `<BoneInfluences>` bone ids are VARIED and EQUAL the input
    assignment (NOT all 0).

No compiler needed — it reads the emitted authoring XML directly — so it runs whenever Blender
is present (the same contract the other Blender gates use for a missing `blender`).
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


def _per_vertex_sets(geo):
    """{vertex -> frozenset(bone_id)} over the weight>0 influences of a parsed MeshGeometry."""
    return {v: frozenset(geo.nonzero_influences(v).keys()) for v in range(geo.vertex_count)}


def run():
    model_fix = os.path.join(FIXDIR, "ow_test_model.xml")
    cube_fix = os.path.join(FIXDIR, "ow_test_cube.xml")
    check(os.path.isfile(model_fix), "full-model fixture present (ow_test_model.xml)")
    check(os.path.isfile(cube_fix), "skin fixture present (ow_test_cube.xml)")
    if _fail:
        return

    # Ground truth: the skin's authored per-vertex bone assignment, straight from the XML. The
    # cube is skinned across TWO real bones (pivot 0 'root' @0.75, pivot 1 'arm' @0.25), so the
    # correct export must carry bone ids {0, 1} per vertex — varied, not all 0.
    input_geo = wx.parse_mesh(cube_fix)
    input_sets = _per_vertex_sets(input_geo)
    input_union = frozenset().union(*input_sets.values()) if input_sets else frozenset()
    check(len(input_union) >= 2 and 0 in input_union,
          f"fixture skin references MULTIPLE bones (input bone ids {sorted(input_union)})")

    with tempfile.TemporaryDirectory() as wd:
        # Import the FULL model so the skin's groups are named after REAL bones, then
        # save/reload (anti-bypass: the export sees only the .blend) ------------------------
        bpy.ops.wm.read_factory_settings(use_empty=True)
        resolver = openwrath_import.AssetResolver(FIXDIR)
        openwrath_import.import_file(model_fix, resolver=resolver, report=lambda m: None)
        blend = os.path.join(wd, "skin.blend")
        bpy.ops.wm.save_as_mainfile(filepath=blend)
        bpy.ops.wm.open_mainfile(filepath=blend)

        obj = next((o for o in bpy.data.objects
                    if o.type == "MESH" and o.data.get(sb.STASH_KEY)), None)
        if obj is None:
            check(False, "a stashed skin mesh to edit")
            return

        # The fixture must be ADVERSARIAL: groups named after REAL bones (non-`bone_`). If this
        # ever regresses to `bone_<id>` names the gate stops testing the 0035 path. ----------
        gnames = {g.name for g in obj.vertex_groups}
        check(bool(gnames), "imported skin carries bone-influence vertex groups")
        check(gnames == {"root", "arm"},
              f"skin groups carry REAL bone names (got {sorted(gnames)}, want ['arm','root'])")
        check(all(not n.startswith("bone_") for n in gnames),
              "no group uses the `bone_<id>` fallback (the real-name path IS exercised)")

        # Reproduce the BUG in-test: the OLD readback parse (`startswith('bone_') else 0`) would
        # have collapsed these real names to bone 0 — so this fixture genuinely triggers 0035,
        # and the gate below is proven to catch it. -----------------------------------------
        rb = sb.readback_mesh(obj)
        old_parse_ids = set()
        for v in range(rb["vertex_count"]):
            for name in rb["influences"][v]:
                old_parse_ids.add(int(name.split("_", 1)[1]) if name.startswith("bone_") else 0)
        check(old_parse_ids == {0},
              f"the OLD parse collapses this fixture to bone 0 only (got {sorted(old_parse_ids)}) "
              f"— proof the gate exercises the 0035 bug")

        # EDIT: move a vertex -> force the stated reconstruction path (live_mesh_geometry) ----
        obj.data.vertices[0].co[0] += 2.0
        obj.data.update()

        out_xml = os.path.join(wd, "skin_out.xml")
        summary = openwrath_import.export_file(out_xml, obj=obj, report=lambda m: None)
        check("[stated]" in summary, f"edited skin export is STATED tier ({summary!r})")

        # THE ASSERTION: the exported influences are VARIED and EQUAL the input assignment ----
        out_geo = wx.parse_mesh(out_xml)
        out_sets = _per_vertex_sets(out_geo)
        out_union = frozenset().union(*out_sets.values()) if out_sets else frozenset()

        check(out_union != frozenset({0}),
              f"exported bone ids are NOT all 0 (the 0035 collapse) — got {sorted(out_union)}")
        check(len(out_union) >= 2,
              f"exported bone ids are VARIED across the skeleton (got {sorted(out_union)})")
        check(out_union == input_union,
              f"exported bone-id set equals the input assignment "
              f"(got {sorted(out_union)}, want {sorted(input_union)})")
        check(out_sets == input_sets,
              "every vertex's exported bone set equals its authored bone set (no collapse)")

        # Weights must land on the RIGHT bone, not merely be present on some bone. ------------
        weights_ok = True
        for v in range(min(out_geo.vertex_count, input_geo.vertex_count)):
            exp = input_geo.nonzero_influences(v)
            got = out_geo.nonzero_influences(v)
            if set(exp) != set(got) or any(abs(exp[b] - got[b]) > 1e-3 for b in exp):
                weights_ok = False
                break
        check(weights_ok, "each bone keeps its authored weight on the correct bone id")


def main():
    run()
    print()
    print(f"ran {_checks} checks")
    if _fail:
        print(f"EDITED-SKINNED-MESH BONE-ID GATE FAILED ({len(_fail)} failure(s))")
        return 1
    print("EDITED-SKINNED-MESH BONE-ID GATE PASSED — edited skin keeps its varied, correct bone "
          "ids (not welded to bone 0); the 0035 collapse is caught.")
    return 0


if __name__ == "__main__":
    rc = main()
    sys.stdout.flush()
    os._exit(rc)
