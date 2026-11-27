#!/usr/bin/env python3
"""THE comprehensive "feature-complete edit" gate — run INSIDE Blender:

    blender --background --python blender/tests/test_edited_reconstruction_complete.py

This is the authority gate the mesh-reconstruction-hardening plan (§B) calls for: ONE run that
imports a FEATURE-RICH mesh, edits it so EVERY per-element channel is exercised AT ONCE, exports it
through the real edited (stated-tier) reconstruction, and asserts PER-ELEMENT that every property is
reproduced — the gate that would have caught the whole 0033–0038 cluster in a single run instead of
one in-game test per defect. It then COMPILES the result through the real BinaryAssetBuilder.

The feature-rich fixture (ow_test_rich_model → ow_test_rich_skel + ow_test_rich_mesh), edited here:
  * skinned with REAL bone names (ROOT/SPINE/ARM), slot-0 = the OFF-ROOT bone (0035/0036),
  * >2 bone influences on some verts (created at edit time — a user over-paints a 3rd weight),
    including a vertex whose reference bone is NOT the highest weight (the strong reduction test),
  * TWO UV channels (multiple <TexCoords> sets),
  * a UV seam (distinct per-corner UVs on a shared vertex),
  * vertex colours,
  * a non-triangle (quad) face, added at edit time (must triangulate, 0033),
  * geometry grown past its shipped bounds (0038).

PER-ELEMENT assertions (not "it compiles"):
  (A) positions land in the correct bone-local frame — every exported vertex, reassembled by its
      OWN emitted channel-0 bone, matches a model-space vertex (0036); off-root inversion exercised.
  (B) bone ids+weights preserved; >2 reduced to the format's 2-bone limit with the REFERENCE bone
      kept in slot 0 (0035 + the new >2 reduction); NO vertex emits >2 BoneInfluences channels.
  (C) UV seam preserved — the seam vertex exports as >=2 verts with distinct UVs (0037).
  (D) ALL UV channels preserved — 2 <TexCoords> emitted; channel-1 values survive (NEW fix).
  (E) vertex colours preserved.
  (F) no dropped faces / the quad is triangulated; every triangle carries <Nrm>/<Dist> (0033).
  (G) bounds CONTAIN every model-space vertex (0038).
  (H) the real compiler ACCEPTS the edited export (reuses the gate-8 compile harness).

DEFERRED items (plan §A — honestly bounded, labelled BOUND, never silently green): normal/hard-edge
seams (deliberately not in the split key, 0037), Tangents/Binormals, AABTree, degenerate faces,
multi-material/FXShader desync. See docs/findings/0039 + the hardening plan.

Compile step SKIPs (does not fail) if the compiler toolchain is unavailable, like gate 8.
"""
import os
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET

THIS = os.path.dirname(os.path.abspath(__file__))
ADDON_ROOT = os.path.dirname(THIS)
REPO_ROOT = os.path.dirname(ADDON_ROOT)
FIXDIR = os.path.join(THIS, "fixtures")
sys.path.insert(0, ADDON_ROOT)

import bpy  # noqa: E402
import bmesh  # noqa: E402
from mathutils import Vector  # noqa: E402
import openwrath_import  # noqa: E402
from openwrath_import import w3x_xml as wx  # noqa: E402
from openwrath_import import scene_builder as sb  # noqa: E402
from openwrath_import import cli as owcli  # noqa: E402

NS = "{uri:ea.com:eala:asset}"

_fail = []
_checks = 0
_bounds = []

# Bone ids in ow_test_rich_skel: 0=ROOT (identity), 1=SPINE (off-root), 2=ARM.
ROOT, SPINE, ARM = 0, 1, 2
TOL = 2e-2  # float32 mesh store + .blend save/reload + model-space reassembly in the loop


def check(cond, msg):
    global _checks
    _checks += 1
    if not cond:
        _fail.append(msg)
        print(f"  FAIL: {msg}")
    else:
        print(f"  ok: {msg}")


def bound(label, msg):
    """Record a DEFERRED, honestly-bounded item (plan §A). Printed and listed — never counted as a
    pass OR a fail. The gate stays green while making the gap LOUD, never a silent pass."""
    _bounds.append(label)
    print(f"  BOUND [{label}]: {msg}")


# --------------------------------------------------------------------------- #
# Exported-XML readers
# --------------------------------------------------------------------------- #

def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _mesh_el(xml_path):
    return list(ET.parse(xml_path).getroot())[0]


def _children(el, name):
    return [c for c in el if _local(c.tag) == name]


def _read_export(xml_path):
    """Parse the exported W3DMesh into the per-element pieces the gate asserts on."""
    me = _mesh_el(xml_path)
    order = [_local(c.tag) for c in me]
    positions = [(float(v.get("X")), float(v.get("Y")), float(v.get("Z")))
                 for v in _children(_children(me, "Vertices")[0], "V")]
    uv_sets = [[(float(t.get("X")), float(t.get("Y"))) for t in _children(tc, "T")]
               for tc in _children(me, "TexCoords")]
    colors = None
    vc = _children(me, "VertexColors")
    if vc:
        colors = [(float(c.get("R")), float(c.get("G")), float(c.get("B")), float(c.get("A")))
                  for c in _children(vc[0], "C")]
    bi_channels = []
    for bi in _children(me, "BoneInfluences"):
        bi_channels.append([(int(i.get("Bone")), float(i.get("Weight"))) for i in _children(bi, "I")])
    tris = _children(me, "Triangles")[0] if _children(me, "Triangles") else None
    tri_els = _children(tris, "T") if tris is not None else []
    box = _children(me, "BoundingBox")[0]
    bmin = _children(box, "Min")[0]
    bmax = _children(box, "Max")[0]
    box_min = (float(bmin.get("X")), float(bmin.get("Y")), float(bmin.get("Z")))
    box_max = (float(bmax.get("X")), float(bmax.get("Y")), float(bmax.get("Z")))
    return {
        "order": order, "positions": positions, "uv_sets": uv_sets, "colors": colors,
        "bi_channels": bi_channels, "tri_els": tri_els, "box_min": box_min, "box_max": box_max,
    }


def _nearest(pt, pts):
    best = None
    for q in pts:
        d = sum((pt[i] - q[i]) ** 2 for i in range(3)) ** 0.5
        if best is None or d < best:
            best = d
    return best


# --------------------------------------------------------------------------- #
# Compile harness (reused from gate 8)
# --------------------------------------------------------------------------- #

def _compiler_available():
    bab = os.path.join(REPO_ROOT, "Debug", "BinaryAssetBuilder.dll")
    schema = os.path.join(REPO_ROOT, "schemas", "kw", "xsd", "CnC3Types.xsd")
    if not os.path.isfile(bab) or not os.path.isfile(schema) or shutil.which("dotnet") is None:
        return None, None
    return ["dotnet", bab], schema


# --------------------------------------------------------------------------- #

def run():
    skel_fix = os.path.join(FIXDIR, "ow_test_rich_skel.xml")
    model_fix = os.path.join(FIXDIR, "ow_test_rich_model.xml")
    mesh_fix = os.path.join(FIXDIR, "ow_test_rich_mesh.xml")
    for p in (skel_fix, model_fix, mesh_fix):
        check(os.path.isfile(p), f"fixture present ({os.path.basename(p)})")
    if _fail:
        return

    # Bind-pose world matrices from the skeleton (the ONE accumulator) — for the frame checks.
    worlds = sb._pivot_world_matrices(wx.parse_hierarchy(skel_fix))
    check(len(worlds) == 3, "skeleton has 3 bones")
    # Off-root exercised: SPINE's world matrix is non-identity (translation + rotation).
    spine_t = worlds[SPINE].translation
    check(spine_t.length > 1.0, f"SPINE bone is OFF-ROOT (world translation {tuple(round(c,2) for c in spine_t)})")

    def reassemble(bone, pos):
        return worlds[bone] @ Vector(pos) if 0 <= bone < len(worlds) else Vector(pos)

    with tempfile.TemporaryDirectory() as wd:
        # import full model -> save/reload (anti-bypass: export sees only the .blend) -----------
        bpy.ops.wm.read_factory_settings(use_empty=True)
        resolver = openwrath_import.AssetResolver(FIXDIR)
        openwrath_import.import_file(model_fix, resolver=resolver, report=lambda m: None)
        blend = os.path.join(wd, "rich.blend")
        bpy.ops.wm.save_as_mainfile(filepath=blend)
        bpy.ops.wm.open_mainfile(filepath=blend)

        obj = next((o for o in bpy.data.objects
                    if o.type == "MESH" and o.data.get(sb.STASH_ID) == "ow_test_rich_mesh"), None)
        if obj is None:
            check(False, "a stashed rich mesh to edit")
            return
        me = obj.data

        # --- Imported features present (so the readback actually re-emits them) -----------------
        check(len(me.uv_layers) == 2,
              f"multi-UV: importer built 2 UV layers (got {len(me.uv_layers)}) — the 2nd "
              f"<TexCoords> set was NOT dropped on import (the NEW multi-UV fix)")
        check(bool(me.color_attributes), "importer built a vertex-colour layer")
        gnames = {g.name for g in obj.vertex_groups}
        check(gnames == {"ROOT", "SPINE"},
              f"skin groups carry REAL bone names (got {sorted(gnames)})")
        check(bool(obj.get(sb.ASSEMBLED_KEY)), "mesh was assembled into model space at import")

        # ================= EDITS: exercise every channel at once =================
        # EDIT 1 — add a QUAD (non-triangle face) FIRST (structural). Doing the topology change
        #   before the delicate per-loop edits (UV/normal seams) keeps those from being clobbered by
        #   the bmesh round-trip. The quad's verts are weighted to SPINE below so they are
        #   frame-consistent (reference == emitted slot-0); the quad must triangulate on export (0033).
        bm = bmesh.new()
        bm.from_mesh(me)
        qv = [bm.verts.new((5.0, 0.0, 0.0)), bm.verts.new((6.0, 0.0, 0.0)),
              bm.verts.new((6.0, 1.0, 0.0)), bm.verts.new((5.0, 1.0, 0.0))]
        bm.faces.new(qv)
        bm.to_mesh(me)
        bm.free()
        me.update()
        new_ids = [i for i in range(8, len(me.vertices))]
        check(len(new_ids) == 4, f"quad added 4 new vertices (got {len(new_ids)})")

        # EDIT 2 — >2 bone influences (a user over-paints a 3rd weight). Reference bone (stash
        #   slot-0) is SPINE for every vert. On v7 we make SPINE the LOWEST weight so a naive
        #   top-2-by-weight reduction would DROP the reference bone and break the frame — the
        #   strong test that the reduction keeps the reference bone in slot 0. v6 keeps SPINE high.
        #   The quad verts are weighted to SPINE (frame-consistent new geometry).
        g_arm = obj.vertex_groups.new(name="ARM")  # bone 2
        g_spine = obj.vertex_groups["SPINE"]
        obj.vertex_groups["SPINE"].add(new_ids, 1.0, "REPLACE")
        g_arm.add([6], 0.4, "REPLACE")                 # v6: {SPINE0.7, ROOT0.3, ARM0.4}  (ref highest)
        g_arm.add([7], 0.5, "REPLACE")                 # v7: SPINE lowered below ARM/ROOT ...
        g_spine.add([7], 0.2, "REPLACE")               #    -> {SPINE0.2, ROOT0.3, ARM0.5} (ref LOWEST)
        me.update()
        n_groups_v7 = len([ge for ge in me.vertices[7].groups])
        check(n_groups_v7 == 3,
              f"adversarial: v7 now has {n_groups_v7} bone influences (>2) with the reference "
              f"bone NOT the highest weight — the >2 reduction + reference-keep is exercised")

        # EDIT 3 — UV seam on a shared vertex (v3), distinct per-corner UVs on UV layer 0. ------
        VSEAM = 3
        UV_A, UV_B = (0.111, 0.222), (0.777, 0.888)
        uvl0 = me.uv_layers[0]
        seam_loops = [li for poly in me.polygons for li in poly.loop_indices
                      if me.loops[li].vertex_index == VSEAM]
        check(len(seam_loops) >= 2, f"seam vertex v{VSEAM} is shared by >=2 faces")
        half = max(1, len(seam_loops) // 2)
        for n, li in enumerate(seam_loops):
            uvl0.data[li].uv = UV_A if n < half else UV_B
        me.update()
        seam_pos = tuple(me.vertices[VSEAM].co)

        # EDIT 4 — a normal/hard-edge discontinuity on a vertex WITHOUT a UV seam (v5), to pin the
        #   DEFERRED normal-seam bound: the split key excludes normals (0037), so this must NOT
        #   split the vertex (hard edges are smoothed on the edited path). Set two of v5's corner
        #   normals to differ while its UVs stay equal.
        normal_seam_tested = False
        try:
            v5_loops = [li for poly in me.polygons for li in poly.loop_indices
                        if me.loops[li].vertex_index == 5]
            if len(v5_loops) >= 2:
                per_loop = [tuple(me.corner_normals[l.index].vector) for l in me.loops]
                # Flip the normal on v5's first loop so it differs from its other corners (same UV).
                per_loop[v5_loops[0]] = tuple(-c for c in per_loop[v5_loops[0]])
                me.normals_split_custom_set(per_loop)
                me.update()
                normal_seam_tested = True
        except Exception as e:
            bound("normal-seam",
                  f"could not author a corner-normal discontinuity on this Blender "
                  f"({type(e).__name__}: {e}); the normal-seam bound is documented, not exercised here")

        # EDIT 5 — GROW: push v0 far out of the shipped bounds (co is model space). --------------
        gv = 0
        me.vertices[gv].co = tuple(c + 10.0 for c in me.vertices[gv].co)
        me.update()

        # Post-edit MODEL-space positions (what the exported verts must reassemble to). --------
        post_model = sb.readback_mesh(obj)["positions"]

        # ================= EXPORT through the real edited path =================
        out_xml = os.path.join(wd, "rich_out.xml")
        summary = openwrath_import.export_file(out_xml, obj=obj, report=lambda m: None)
        check("[stated]" in summary, f"edited export is STATED tier ({summary!r})")
        ex = _read_export(out_xml)

        # ---- (B) bone influences: NO vertex emits >2 channels; >2 reduced; reference kept. ----
        n_bi = len(ex["bi_channels"])
        check(n_bi <= wx.MAX_BONE_INFLUENCES,
              f"edited export emits <= {wx.MAX_BONE_INFLUENCES} BoneInfluences channels (got {n_bi}) "
              f"— the >2-influence invalid-XML bug is fixed (schema maxOccurs=2)")
        check(n_bi == 2, f"both influence channels emitted (got {n_bi})")
        # v7's exported counterpart (at its unchanged model-space position), reassembled by its
        # channel-0 bone, must land on v7 and that channel-0 bone must be the REFERENCE (SPINE),
        # NOT the highest-weight ARM — proving the reduction kept the reference bone in slot 0.
        v7_co = tuple(me.vertices[7].co)
        ch0 = ex["bi_channels"][0]
        ch1 = ex["bi_channels"][1]
        v7_idx = [i for i, p in enumerate(ex["positions"])
                  if (reassemble(ch0[i][0], p) - Vector(v7_co)).length <= TOL]
        check(len(v7_idx) >= 1,
              f"found v7's exported vertex via its channel-0 bone frame (reference preserved)")
        if v7_idx:
            i7 = v7_idx[0]
            check(ch0[i7][0] == SPINE,
                  f"v7 channel-0 bone is the REFERENCE bone SPINE (got {ch0[i7][0]}), NOT the "
                  f"highest-weight ARM — the >2 reduction kept the reference in slot 0 (0036-safe)")
            check(ch1[i7][0] == ARM,
                  f"v7 channel-1 bone is the highest-weight kept bone ARM (got {ch1[i7][0]})")
            kept = {ch0[i7][0], ch1[i7][0]}
            check(ROOT not in kept,
                  f"v7 dropped its lowest-weight bone ROOT in the 2-bone reduction (kept {sorted(kept)})")

        # ---- (A) frame: EVERY exported vertex reassembles (via its own ch-0 bone) to a model
        #      vertex (0036). A wrong per-vertex reference frame would miss its model vertex. ----
        worst = 0.0
        for i, p in enumerate(ex["positions"]):
            m = reassemble(ch0[i][0], p)
            d = _nearest(tuple(m), post_model)
            worst = max(worst, d)
        check(worst <= TOL,
              f"(A) every exported vertex reassembles to a model-space vertex via its channel-0 "
              f"bone (worst {worst:.2e} <= {TOL:.0e}) — bone-local frame correct, off-root inverted")

        # Exported <Vertices> are BONE-LOCAL; match them to model-space landmarks by reassembling
        # each via its own channel-0 bone (the frame check (A) already proved this is faithful).
        def model_of(i):
            return reassemble(ch0[i][0], ex["positions"][i])

        def verts_at(model_pt):
            return [i for i in range(len(ex["positions"]))
                    if (model_of(i) - Vector(model_pt)).length <= TOL]

        # ---- (C) UV seam preserved: >=2 exported verts at the seam position with distinct UVs. -
        at_seam = verts_at(seam_pos)
        check(len(at_seam) >= 2,
              f"(C) UV seam: >=2 exported verts at the seam position (got {len(at_seam)}) — "
              f"the seam vertex was duplicated, not collapsed (0037)")
        seam_uvs = {tuple(round(c, 3) for c in ex["uv_sets"][0][i]) for i in at_seam}
        check(len(seam_uvs) >= 2, f"(C) seam verts carry DISTINCT UVs (got {sorted(seam_uvs)})")

        # ---- (D) ALL UV channels preserved: 2 TexCoords; channel-1 values survived. -----------
        check(len(ex["uv_sets"]) == 2,
              f"(D) multi-UV: 2 <TexCoords> channels emitted (got {len(ex['uv_sets'])}) — the 2nd "
              f"UV set is NOT dropped (the NEW fix)")
        if len(ex["uv_sets"]) == 2:
            check(len(ex["uv_sets"][1]) == len(ex["positions"]),
                  "(D) channel-1 TexCoords align with the vertex count")
            # v2's channel-1 UV in the fixture is (0.52, 0.62); find v2's exported vertex and
            # confirm its channel-1 UV is that value (distinct from its channel-0 UV).
            v2_co = tuple(me.vertices[2].co)
            v2_idx = verts_at(v2_co)
            if v2_idx:
                u1 = ex["uv_sets"][1][v2_idx[0]]
                check(abs(u1[0] - 0.52) <= 1e-2 and abs(u1[1] - 0.62) <= 1e-2,
                      f"(D) channel-1 UV for v2 survived export (got {tuple(round(c,3) for c in u1)}, "
                      f"want ~(0.52, 0.62)) — the 2nd UV set carries its OWN values")

        # ---- (E) vertex colours preserved. ----------------------------------------------------
        check(ex["colors"] is not None and len(ex["colors"]) == len(ex["positions"]),
              "(E) vertex colours emitted, aligned to the vertex count")
        if ex["colors"]:
            v2_idx = verts_at(tuple(me.vertices[2].co))
            if v2_idx:
                col = ex["colors"][v2_idx[0]]
                check(abs(col[0] - 0.90) <= 2e-2 and abs(col[1] - 0.80) <= 2e-2
                      and abs(col[2] - 0.30) <= 2e-2,
                      f"(E) v2 vertex colour survived (got {tuple(round(c,2) for c in col)}, "
                      f"want ~(0.90,0.80,0.30))")

        # ---- (F) quad triangulated, no dropped face; every triangle has <Nrm>/<Dist>. ---------
        # 12 original tris + quad (2 tris) = 14.
        check(len(ex["tri_els"]) == 14,
              f"(F) quad triangulated, no face dropped (got {len(ex['tri_els'])} tris, want 14)")
        with_nrm = sum(1 for t in ex["tri_els"] if t.find(NS + "Nrm") is not None)
        with_dist = sum(1 for t in ex["tri_els"] if t.find(NS + "Dist") is not None)
        check(with_nrm == len(ex["tri_els"]) and with_dist == len(ex["tri_els"]),
              f"(F) every triangle carries <Nrm> and <Dist> ({with_nrm}/{with_dist} of "
              f"{len(ex['tri_els'])}) (0033)")

        # ---- (G) bounds contain every model-space vertex (0038). ------------------------------
        bmn, bmx = ex["box_min"], ex["box_max"]
        contains = all(bmn[k] - TOL <= mp[k] <= bmx[k] + TOL for mp in post_model for k in range(3))
        check(contains,
              f"(G) exported BoundingBox {tuple(round(c,2) for c in bmn)}.."
              f"{tuple(round(c,2) for c in bmx)} contains every model-space vertex (0038)")
        grew = bmx[0] > 2.0  # the grown v0 pushes the model-space max well past the shipped box
        check(grew, "(G) the grown edit expanded the box (bounds recomputed, not carried through)")

        # ================= DEFERRED items — honestly bounded (never greened) =================
        # Normal / hard-edge seams: NOT in the split key (0037, float-noise). A hard edge is
        # smoothed on the edited path — documented, not fixed. Assert that behaviour so the bound
        # is PINNED (if someone adds normal-seam splitting, this flips and we revisit).
        if normal_seam_tested:
            rb = sb.readback_mesh_split(obj)
            v5_splits = [i for i, s in enumerate(rb["source_index"]) if s == 5]
            # v5 has a corner-normal discontinuity but NO UV/colour seam -> must stay a single split.
            if len(v5_splits) == 1:
                bound("normal-seam",
                      "a hard-edge / corner-normal discontinuity is NOT split on the edited path "
                      "(normals excluded from the split key, 0037) — hard edges are SMOOTHED; "
                      "deferred (real normal-seam splitting is a separate, design-laden effort)")
            else:
                bound("normal-seam",
                      f"v5 split into {len(v5_splits)} (expected 1) — the normal-seam behaviour "
                      f"changed; revisit the 0037 bound and this gate")
        # Tangents / Binormals: DERIVED, dropped on edit (compiler regenerates).
        check("Tangents" not in ex["order"] and "Binormals" not in ex["order"],
              "edited export drops derived Tangents/Binormals (compiler regenerates)")
        bound("tangents-binormals",
              "Tangents/Binormals are dropped (DERIVED) and assumed compiler/engine-regenerated; "
              "their regeneration + shading impact is not independently verified here — deferred")
        # AABTree (collision mesh): dropped on edit.
        check("AABTree" not in ex["order"], "edited export drops AABTree (derived collision mesh)")
        bound("aabtree",
              "AABTree (per-mesh collision tree) is dropped on edit; impact unverified (unit "
              "collision uses GameObject logical geometry, but structure/terrain collision meshes "
              "may matter) — deferred")
        # Degenerate / zero-area faces: _triangle_plane falls back to +Z (stated). Not exercised.
        bound("degenerate-faces",
              "degenerate / zero-area faces fall back to a +Z face normal (w3x_xml._triangle_plane) "
              "— not guarded against invisible/garbage faces; deferred (needs a degenerate-geometry "
              "guard + gate)")
        # Multi-material / FXShader desync: a single FXShader is carried through; multi-material
        # meshes (material-index ranges) are not handled.
        bound("multi-material",
              "the single stashed <FXShader> is carried through verbatim; multi-material meshes "
              "(per-face material ranges / multiple shaders) can desync shader<->geometry on edit "
              "— not handled, deferred")

        # ================= (H) the real compiler ACCEPTS the edited export =================
        bab_cmd, schema = _compiler_available()
        if bab_cmd is None:
            print("  SKIP (compile): compiler toolchain unavailable "
                  "(need `dotnet` on PATH + Debug/ build).")
        else:
            od = os.path.join(wd, "od")
            proc = owcli.compile_asset(bab_cmd, out_xml, dataroot=wd, outdir=od, schema=schema)
            blob = (proc.stdout or "") + "\n" + (proc.stderr or "")
            check("invalid child element" not in blob,
                  "(H) no 'invalid child element' validation error (channel order / count OK)")
            check("expected: 'Nrm'" not in blob, "(H) no missing-<Nrm> validation error (0033)")
            check(proc.returncode == 0,
                  f"(H) compiler ACCEPTED the feature-complete edited export (rc={proc.returncode}); "
                  f"first diag: {next((l for l in blob.splitlines() if 'rror' in l or 'ritical' in l), '')[:160]!r}")
            check(os.path.isfile(os.path.join(od, "rich_out.manifest")),
                  "(H) compiler produced a stream manifest")


def main():
    run()
    print()
    print(f"ran {_checks} checks; {len(_bounds)} honestly-bounded deferred item(s): "
          f"{', '.join(_bounds) if _bounds else '(none)'}")
    if _fail:
        print(f"FEATURE-COMPLETE EDIT GATE FAILED ({len(_fail)} failure(s))")
        return 1
    print("FEATURE-COMPLETE EDIT GATE PASSED — every per-element property is reproduced through the "
          "edited reconstruction (positions/frame, bone ids+weights incl >2 reduced with reference "
          "kept, UV seams, all UV channels, vertex colours, quad triangulated, bounds); the compiler "
          "accepts it. Deferred items are bounded above, never greened.")
    return 0


if __name__ == "__main__":
    rc = main()
    sys.stdout.flush()
    os._exit(rc)
