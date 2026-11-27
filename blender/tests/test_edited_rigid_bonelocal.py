#!/usr/bin/env python3
"""The EDITED-EXPORT COORDINATE-FRAME gate — run INSIDE Blender:

    blender --background --python blender/tests/test_edited_rigid_bonelocal.py

The decidable anchor finding 0036 demands, and the missing coverage every prior gate lacked.
An edited sub-object must export its ``<Vertices>`` in the sub-object's own **bone-local frame**
(the frame W3DMesh stores) — NOT in the assembled model space the importer baked for display.

**Why the earlier gates missed it (the coverage blind spot).** 0028 exercised only the
*unmodified* (byte-exact) path (the verbatim stash, never the readback). The 0033/0034 compile
gate asserts the edited export *validates* — and model-space coordinates are perfectly valid XML,
just in the wrong frame; nothing compared the edited export's **positions** against the shipped
bone-local frame. 0035 fixed bone *ids*, not coordinates. The importer ASSEMBLES each sub-object
into model space (rigid: ``worlds[bone] @ v``; skinned: ``worlds[channel0] @ v``), and the edited
path read those back raw and wrote them straight out — so the engine applied the bone transform a
SECOND time, flinging rigid parts away and exploding skins into spikes (finding 0036, confirmed
in-game on the Redeemer torso).

**This gate closes that hole**, on a skeleton whose bone is genuinely OFF-ROOT (a translation AND
a 90-deg rotation about Z — ``ow_test_offroot_skel``), so model space and bone-local are far apart
and the double-transform is unmissable. It covers:

  * a pure algebraic proof that ``_disassemble`` is the exact inverse of ``_assemble`` (positions
    AND normals), for both the rigid and the skinned (off-root channel-0) placement rule;
  * the end-to-end no-op reconstruction: import the full model, save/reload, run the stated-tier
    reconstruction (``live_mesh_geometry``) with NO edit, and assert the exported verts equal the
    SHIPPED bone-local verts (origin-centered) within float tolerance — i.e.
    ``decode ∘ (stated reconstruct, no edit) ∘ export ≈ shipped vertices`` — for BOTH a rigid
    sub-object and a skinned off-root sub-object (the strongest check);
  * a self-proof that the gate CATCHES the bug: the raw assembled (model-space) readback is far
    from the bone-local frame (center ≈ (3,5,7), not origin), so disabling the inversion makes the
    assertions FAIL — the fixture can never silently stop exercising 0036;
  * the full pipeline with a real edit: move one vertex, export via ``export_file`` (stated tier),
    and assert the UNEDITED verts land in the bone-local frame, not model space.

No compiler needed — it reads the emitted authoring XML / reconstruction directly — so it runs
whenever Blender is present (the same contract the other Blender gates use).
"""
import os
import sys
import tempfile

THIS = os.path.dirname(os.path.abspath(__file__))
ADDON_ROOT = os.path.dirname(THIS)
FIXDIR = os.path.join(THIS, "fixtures")
sys.path.insert(0, ADDON_ROOT)

import bpy  # noqa: E402
import dataclasses  # noqa: E402
import openwrath_import  # noqa: E402
from openwrath_import import w3x_xml as wx  # noqa: E402
from openwrath_import import scene_builder as sb  # noqa: E402
from openwrath_import import scene_reader as sr  # noqa: E402

_fail = []
_checks = 0

TOL_EXACT = 1e-4    # mathutils is single-precision; a matrix·inverse round-trip carries ~1e-6
TOL_BLENDER = 1e-3  # a full Blender float32 mesh store/reload round-trip is in the loop


def check(cond, msg):
    global _checks
    _checks += 1
    if not cond:
        _fail.append(msg)
        print(f"  FAIL: {msg}")
    else:
        print(f"  ok: {msg}")


def _bbox(points):
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    zs = [p[2] for p in points]
    lo = (min(xs), min(ys), min(zs))
    hi = (max(xs), max(ys), max(zs))
    ctr = ((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2)
    return lo, hi, ctr


def _max_dev(a, b):
    """Largest per-component |a-b| over two equal-length point lists."""
    return max((abs(ac - bc) for pa, pb in zip(a, b) for ac, bc in zip(pa, pb)), default=0.0)


def _near_origin(ctr, tol):
    return all(abs(c) <= tol for c in ctr)


# --------------------------------------------------------------------------- #
# Layer A — pure algebra: _disassemble is the EXACT inverse of _assemble
# --------------------------------------------------------------------------- #

def _layer_a_inverse_algebra():
    skel = wx.parse_hierarchy(os.path.join(FIXDIR, "ow_test_offroot_skel.xml"))
    worlds = sb._pivot_world_matrices(skel)
    check(len(worlds) == 2, "off-root skeleton has 2 pivots (root + joint)")
    # The joint must actually be off-root (a real transform), or the inverse would be trivial.
    jt = worlds[1].translation
    check(abs(jt.x - 3.0) < 1e-9 and abs(jt.y - 5.0) < 1e-9 and abs(jt.z - 7.0) < 1e-9,
          f"joint bone is OFF-ROOT (world translation {tuple(round(c, 3) for c in jt)})")

    for fix, bone_index, label in (
        ("ow_test_offroot_rigid.xml", 1, "rigid"),
        ("ow_test_offroot_skin.xml", 0, "skinned"),
    ):
        geo = wx.parse_mesh(os.path.join(FIXDIR, fix))
        asm_pos, asm_norm = sb._assemble(geo, worlds, bone_index)
        # Bone-local -> model space must MOVE the verts (proves assembly is non-trivial here).
        check(_max_dev([tuple(p) for p in asm_pos], geo.positions) > 1.0,
              f"[{label}] _assemble moves verts off the bone-local frame (off-root placement)")
        g_asm = dataclasses.replace(
            geo,
            position_channels=[[tuple(p) for p in asm_pos]],
            normal_channels=[[tuple(n) for n in asm_norm]] if asm_norm else [],
        )
        back_pos, back_norm = sb._disassemble(g_asm, worlds, bone_index)
        check(_max_dev([tuple(p) for p in back_pos], geo.positions) < TOL_EXACT,
              f"[{label}] _disassemble ∘ _assemble recovers the bone-local POSITIONS exactly")
        if asm_norm:
            check(_max_dev([tuple(n) for n in back_norm], geo.normals) < TOL_EXACT,
                  f"[{label}] _disassemble ∘ _assemble recovers the bone-local NORMALS exactly "
                  "(same frame as positions)")


# --------------------------------------------------------------------------- #
# Layer B/C/D — end-to-end through Blender (import -> save/reload -> reconstruct)
# --------------------------------------------------------------------------- #

def _find_mesh(asset_id):
    return next((o for o in bpy.data.objects
                 if o.type == "MESH" and o.data.get(sb.STASH_ID) == asset_id), None)


def _layer_end_to_end():
    model_fix = os.path.join(FIXDIR, "ow_test_offroot_model.xml")
    check(os.path.isfile(model_fix), "off-root model fixture present (ow_test_offroot_model.xml)")
    if _fail:
        return

    shipped = {
        "ow_test_offroot_rigid": wx.parse_mesh(os.path.join(FIXDIR, "ow_test_offroot_rigid.xml")),
        "ow_test_offroot_skin": wx.parse_mesh(os.path.join(FIXDIR, "ow_test_offroot_skin.xml")),
    }
    # The fixtures are authored origin-centered (bone-local); confirm so the gate's reference
    # is genuinely the stored frame.
    for aid, geo in shipped.items():
        _, _, ctr = _bbox(geo.positions)
        check(_near_origin(ctr, 1e-9), f"shipped '{aid}' is origin-centered (bone-local reference)")

    with tempfile.TemporaryDirectory() as wd:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        resolver = openwrath_import.AssetResolver(FIXDIR)
        openwrath_import.import_file(model_fix, resolver=resolver, report=lambda m: None)
        blend = os.path.join(wd, "offroot.blend")
        bpy.ops.wm.save_as_mainfile(filepath=blend)
        bpy.ops.wm.open_mainfile(filepath=blend)  # anti-bypass: export sees only the .blend

        for aid, label in (("ow_test_offroot_rigid", "rigid"),
                           ("ow_test_offroot_skin", "skinned")):
            obj = _find_mesh(aid)
            if obj is None:
                check(False, f"[{label}] a stashed sub-object '{aid}' to edit")
                continue

            check(bool(obj.get(sb.ASSEMBLED_KEY)),
                  f"[{label}] sub-object was assembled into model space at import")

            # --- Self-proof the gate catches the bug: the RAW assembled readback (what the
            # old exporter wrote) is in MODEL space, far from the bone-local frame. ----------
            raw_model = sb.readback_mesh(obj)["positions"]
            _, _, mctr = _bbox(raw_model)
            check(not _near_origin(mctr, 1.0),
                  f"[{label}] raw assembled readback is MODEL space, NOT origin "
                  f"(center {tuple(round(c, 2) for c in mctr)}) — the bug the gate must catch")
            check(_max_dev(raw_model, shipped[aid].positions) > 1.0,
                  f"[{label}] raw model-space verts differ sharply from bone-local — "
                  "so disabling the inversion WOULD fail the checks below")

            # --- Layer B: no-op stated reconstruction must recover the shipped bone-local
            # coordinates (the strongest check — a no-op edit round-trips coordinates). -------
            recon = sr.live_mesh_geometry(obj)
            dev = _max_dev(recon.positions, shipped[aid].positions)
            check(dev < TOL_BLENDER,
                  f"[{label}] reconstructed verts == shipped bone-local verts "
                  f"(max dev {dev:.2e} < {TOL_BLENDER})")
            _, _, rctr = _bbox(recon.positions)
            check(_near_origin(rctr, TOL_BLENDER),
                  f"[{label}] reconstructed bbox is origin-centered (bone-local), not model space "
                  f"(center {tuple(round(c, 4) for c in rctr)})")

        # --- Layer D: full pipeline with a REAL edit on the RIGID part ---------------------
        rig = _find_mesh("ow_test_offroot_rigid")
        if rig is not None:
            rig.data.vertices[0].co[0] += 2.0   # edit vertex 0 -> forces the stated path
            rig.data.update()
            out_xml = os.path.join(wd, "rig_out.xml")
            summary = openwrath_import.export_file(out_xml, obj=rig, report=lambda m: None)
            check("[stated]" in summary, f"edited rigid export is STATED tier ({summary!r})")

            out_geo = wx.parse_mesh(out_xml)
            exp = shipped["ow_test_offroot_rigid"].positions
            # The unedited verts (1..7) must land in the shipped bone-local frame.
            dev_unedited = _max_dev(out_geo.positions[1:], exp[1:])
            check(dev_unedited < TOL_BLENDER,
                  f"[rigid/edited] unedited verts exported in bone-local frame "
                  f"(max dev {dev_unedited:.2e} < {TOL_BLENDER})")
            _, _, octr = _bbox(out_geo.positions)
            check(_near_origin(octr, 2.0),
                  f"[rigid/edited] exported bbox stays in the bone-local frame, not model space "
                  f"(center {tuple(round(c, 3) for c in octr)})")
            # And it is NOT the model-space frame (double-transform would put center ≈ (3,5,7)).
            check(not _near_origin((octr[0] - 3, octr[1] - 5, octr[2] - 7), 1.0),
                  "[rigid/edited] exported verts are NOT in model space (no double-transform)")


def run():
    print("-- Layer A: _disassemble is the exact inverse of _assemble --")
    _layer_a_inverse_algebra()
    print("-- Layer B/C/D: end-to-end bone-local export through Blender --")
    _layer_end_to_end()


def main():
    run()
    print()
    print(f"ran {_checks} checks")
    if _fail:
        print(f"EDITED-EXPORT COORDINATE-FRAME GATE FAILED ({len(_fail)} failure(s))")
        return 1
    print("EDITED-EXPORT COORDINATE-FRAME GATE PASSED — edited sub-objects export in their "
          "stored bone-local frame (rigid + skinned off-root); the 0036 double-transform is caught.")
    return 0


if __name__ == "__main__":
    rc = main()
    sys.stdout.flush()
    os._exit(rc)
