#!/usr/bin/env python3
"""The SKELETON (W3DHierarchy) no-op round-trip gate — run INSIDE Blender:

    blender --background --python blender/tests/test_skeleton_roundtrip.py

Skeleton authoring is the §4 FRONTIER (docs/design/verification-blind-spots.md): a new/edited
skeleton has NO byte oracle. So correctness here is bought with systematic testing + LOUD failure,
not a green checkmark. This gate is the skeleton analogue of finding 0036's
``decode ∘ reconstruct ∘ no-op ≈ shipped`` mesh gate, and the one decidable anchor we have:

  * import a shipped-shaped W3DHierarchy -> armature -> SAVE+RELOAD the .blend (anti-bypass) ->
    run ``scene_reader.readback_hierarchy`` on the UNMODIFIED armature -> compare EACH resulting
    ``Pivot`` to the ORIGINAL stash pivot, PER-PIVOT, PER-FIELD (name, parent, translation,
    rotation). EVERY divergence beyond a tight tolerance is reported with the exact pivot + field +
    magnitude, and FAILS the gate. (finding 0040)

What it PROVES: a no-op edit (the stated/edited export path runs on ALL pivots the moment ONE bone
is touched) carries every UNtouched pivot's transform back faithfully to float32 — so an edit to one
bone does not silently corrupt the rest of the skeleton. What it does NOT prove: that an edited
skeleton is byte-exact (it never is — stated tier) or that the deform is right in-game (human eyes,
Phase 3). Honesty about that boundary is the point.

Tolerances (tight, stated): translation |Δ| < 1e-4 absolute; rotation angle < 0.05°. Both are
float32-quantisation headroom — Blender stores bone matrices as float32, so a ~0.02° residual is
the irreducible floor, not a modelling loss. A regression (e.g. dropping bone roll, as the
pre-0040 head/tail-only import did) produces tens of degrees and trips the gate loudly.

Zero EA content — synthetic fixtures (ow_test_*_skel.xml), incl. the rotation-rich
ow_test_rot_skel.xml whose pure-Y-twist + compound rotations are exactly what a Z-only fixture
CANNOT catch.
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
import openwrath_import  # noqa: E402
from openwrath_import import w3x_xml as wx  # noqa: E402
from openwrath_import import scene_builder as sb  # noqa: E402
from openwrath_import import scene_reader as sr  # noqa: E402

TOL_TRANS = 1e-4       # absolute, per translation component
TOL_ROT_DEG = 0.05     # orientation angle between the two quaternions

_fail = []
_checks = 0


def check(cond, msg):
    global _checks
    _checks += 1
    if cond:
        print(f"  ok: {msg}")
    else:
        _fail.append(msg)
        print(f"  FAIL: {msg}")


def _quat_angle_deg(qa, qb):
    """Orientation angle (deg) between two quaternions given as (x, y, z, w). Sign-invariant
    (q and -q are the same orientation), so a negated readback is not a false divergence."""
    dot = abs(sum(a * b for a, b in zip(qa, qb)))
    dot = max(-1.0, min(1.0, dot))
    return math.degrees(2.0 * math.acos(dot))


def diff_pivots(orig, got, tol_trans=TOL_TRANS, tol_rot_deg=TOL_ROT_DEG):
    """The LOUD per-pivot, per-field comparator. Returns a list of human-readable divergence
    strings (empty == faithful). Each string names the pivot index + name, the field, expected vs
    got, and the magnitude — so a human knows EXACTLY what regressed. This is the function the
    gate asserts on AND the self-proof perturbs, so the gate can never be vacuously green."""
    out = []
    if len(orig) != len(got):
        out.append(f"PIVOT COUNT: expected {len(orig)}, got {len(got)}")
        return out
    for i, (op, gp) in enumerate(zip(orig, got)):
        tag = f"pivot[{i}] {op.name!r}"
        if gp.name != op.name:
            out.append(f"{tag}: NAME expected {op.name!r}, got {gp.name!r}")
        if gp.parent != op.parent:
            out.append(f"{tag}: PARENT expected {op.parent}, got {gp.parent}")
        dmax = max(abs(g - o) for g, o in zip(gp.translation, op.translation))
        if dmax > tol_trans:
            out.append(f"{tag}: TRANSLATION |Δ|={dmax:.6g} > {tol_trans:g} "
                       f"(expected {op.translation}, got {gp.translation})")
        ang = _quat_angle_deg(op.rotation, gp.rotation)
        if ang > tol_rot_deg:
            out.append(f"{tag}: ROTATION angle={ang:.4f}° > {tol_rot_deg:g}° "
                       f"(expected {op.rotation}, got {gp.rotation})")
    return out


def _import_reload(xml_path, workdir, name):
    openwrath_import.import_file(xml_path, report=lambda m: None)
    blend = os.path.join(workdir, name + ".blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    bpy.ops.wm.open_mainfile(filepath=blend)


def gate_noop(xml_path, workdir):
    """The core gate: unmodified skeleton -> readback must equal the stash, per-pivot per-field."""
    name = os.path.splitext(os.path.basename(xml_path))[0]
    print(f"[no-op skeleton round-trip] {os.path.basename(xml_path)}")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _import_reload(xml_path, workdir, name)

    arm = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
    if arm is None:
        check(False, f"{name}: an armature was imported")
        return
    check(arm.data.get(sb.STASH_KEY) is not None, f"{name}: stash survived the .blend reload")

    cap = sr.read_capture(arm.data)
    orig = wx.hierarchy_from_capture(cap).pivots
    got = sr.readback_hierarchy(arm.data, cap)

    divergences = diff_pivots(orig, got)
    if divergences:
        print(f"    {len(divergences)} per-pivot divergence(s):")
        for d in divergences:
            print(f"      - {d}")
    check(not divergences,
          f"{name}: all {len(orig)} pivots round-trip within tol "
          f"(|Δt|<{TOL_TRANS:g}, Δrot<{TOL_ROT_DEG:g}°)")


def gate_self_proof():
    """Prove the comparator is LOUD, not vacuous: perturb one pivot's rotation by ~90° and one
    pivot's translation, and assert ``diff_pivots`` reports BOTH, naming the field + magnitude.
    If this ever returns empty, the gate above would be a rubber stamp."""
    print("[self-proof: the comparator catches a regression loudly]")
    from dataclasses import replace
    hier = wx.parse_hierarchy(os.path.join(FIXDIR, "ow_test_rot_skel.xml"))
    orig = hier.pivots
    got = list(orig)
    # Inject a 90°-about-Y rotation error on pivot 2 (the YTWIST case the old import dropped)...
    got[2] = replace(got[2], rotation=(0.0, 0.0, 0.0, 1.0))
    # ...and a translation error on pivot 4.
    t = got[4].translation
    got[4] = replace(got[4], translation=(t[0] + 5.0, t[1], t[2]))

    report = diff_pivots(orig, got)
    rot_hit = any("pivot[2]" in d and "ROTATION" in d for d in report)
    trans_hit = any("pivot[4]" in d and "TRANSLATION" in d for d in report)
    if report:
        print("    comparator reported (as it must):")
        for d in report:
            print(f"      - {d}")
    check(rot_hit, "self-proof: a 90° rotation regression on pivot[2] is reported (field named)")
    check(trans_hit, "self-proof: a translation regression on pivot[4] is reported (field named)")
    # And: an UNperturbed compare must be silent, or the gate would false-positive forever.
    check(not diff_pivots(orig, list(orig)),
          "self-proof: an identical skeleton produces ZERO divergences (not a false alarm)")


def gate_edit_preserves_rest(workdir):
    """Full export-flow regression guard: edit ONE bone of the rotation-rich skeleton, export via
    the real stated path, and assert (a) the tier is STATED not byte-exact, (b) every UNtouched
    pivot still round-trips within tolerance (the no-op faithfulness that Phase 1 bought), and
    (c) the edited pivot reflects the edit. This is the Phase-1 property under the live exporter,
    not just the readback function."""
    print("[edit one bone -> untouched pivots stay faithful (stated tier)]")
    skel = os.path.join(FIXDIR, "ow_test_rot_skel.xml")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _import_reload(skel, workdir, "rot_edit")

    orig = wx.parse_hierarchy(skel).pivots
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    names = sb.bone_name_map(wx.hierarchy_from_capture(sr.read_capture(arm.data)))
    edit_idx = 4  # TAG — a leaf; move its head so only its own local translation changes
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm.data.edit_bones[names[edit_idx]]
    eb.head = (eb.head[0] + 6.0, eb.head[1], eb.head[2])
    eb.tail = (eb.tail[0] + 6.0, eb.tail[1], eb.tail[2])
    bpy.ops.object.mode_set(mode="OBJECT")

    out_xml = os.path.join(workdir, "rot_edit_out.xml")
    summary = openwrath_import.export_file(out_xml, asset_type="W3DHierarchy", report=lambda m: None)
    check("[stated]" in summary and "[byte-exact]" not in summary,
          f"edited skeleton -> STATED tier, never byte-exact ({summary!r})")

    emitted = wx.parse_hierarchy(out_xml).pivots
    # Every pivot EXCEPT the edited one must stay within tolerance of the original.
    untouched = [p for i, p in enumerate(orig) if i != edit_idx]
    got_untouched = [p for i, p in enumerate(emitted) if i != edit_idx]
    divergences = diff_pivots(untouched, got_untouched)
    if divergences:
        print(f"    {len(divergences)} divergence(s) on UNtouched pivots after a 1-bone edit:")
        for d in divergences:
            print(f"      - {d}")
    check(not divergences,
          "a 1-bone edit leaves every OTHER pivot's transform faithful (no collateral corruption)")
    # The edited pivot reflects the move (its local translation shifted by +6 on X).
    dx = emitted[edit_idx].translation[0] - orig[edit_idx].translation[0]
    check(abs(dx - 6.0) < 1e-3,
          f"the edited pivot reflects the +6 move (Δx={dx:.4f})")


def main():
    fixtures = [
        "ow_test_skel.xml",          # trivial 2-bone (identity rots)
        "ow_test_offroot_skel.xml",  # off-root translation + Z rotation
        "ow_test_rich_skel.xml",     # 3-bone chain, Z rotations
        "ow_test_rot_skel.xml",      # THE roll-exposing fixture: Y-twist + compound + off-root
    ]
    with tempfile.TemporaryDirectory() as wd:
        for fx in fixtures:
            path = os.path.join(FIXDIR, fx)
            if os.path.isfile(path):
                gate_noop(path, wd)
            else:
                check(False, f"fixture present: {fx}")
        gate_self_proof()
        gate_edit_preserves_rest(wd)

    print()
    print(f"ran {_checks} checks")
    if _fail:
        print(f"SKELETON ROUND-TRIP GATE FAILED ({len(_fail)} failure(s))")
        return 1
    print("SKELETON ROUND-TRIP GATE PASSED — no-op skeleton round-trips faithful to float32 "
          "(stated tier; not byte-exact, not in-game-proven).")
    return 0


if __name__ == "__main__":
    rc = main()
    sys.stdout.flush()
    os._exit(rc)
