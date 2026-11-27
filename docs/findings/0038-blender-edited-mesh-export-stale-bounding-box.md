# 0038 — Blender edited-mesh export keeps the STALE bounding box/sphere → raised geometry culled (vanishes) in-game

**Status:** FIXED (2026-11-27). The edited path now recomputes model-space `<BoundingBox>` (exact AABB) +
`<BoundingSphere>` (AABB-center, max-vertex-distance radius) from the assembled model-space positions — snapshotted in
`scene_reader._to_bone_local` (new `MeshGeometry.model_space_positions`, captured before 0036's dis-assembly) and
applied by `w3x_xml._bounds_nodes` / `rewrite_mesh_geometry` (replacing the stash bounds, schema order preserved).
Guarded by `blender/tests/test_edited_bbox_recompute.py` (gate 13): a grown edit's box+sphere contain all model-space
verts (tight), differ from the stash, with a self-proof the stale box would NOT contain them. Verified independently:
full suite 13/13, no regression. Part of the edited-path (stated-tier) reconstruction cluster (0033/0035/0036/0037).

## Symptom

After raising geometry on an edited mesh (the Redeemer torso/arms), parts of it **disappear in-game** (the raised
upper arms vanish; forearms — separate stock meshes — remain). Not deleted in Blender; culled at render.

## Root cause

`w3x_xml.rewrite_mesh_geometry` **carries the original `<BoundingBox>`/`<BoundingSphere>` through unchanged** —
"Non-geometry children (BoundingBox/Sphere, FXShader, header attrs) are carried through from the original capture."
So an edit that extends the mesh past its old bounds produces a box that **no longer contains the geometry**, and the
engine frustum/bounds-culls the overflow → it vanishes.

**Confirmed from the exported file:** `<BoundingBox>` Z `14.67 → 74.80` (original **model-space** bounds) while the
exported vertices are Z `-37 → 37.5` (bone-local, post-0036). The box doesn't even describe the same space as the
verts, let alone the raised extent.

## The subtlety — the box must be in MODEL space, computed from assembled verts

The W3D bbox/sphere are **model-space** bounds (the shipped `REDEEMER_TOP` box, Z 14.7–74.8, is its model-space
extent), even though skinned/rigid verts are *stored* bone-local. So the fix is **not** "bbox of the stored verts"
(that would be the bone-local, origin-ish bounds). It is: compute the box/sphere from the **assembled model-space**
vertices — which `readback_mesh` already reads (the Blender mesh is in assembled model space *before* 0036's
`_to_bone_local` dis-assembly). Recompute from those, on the edited path only.

## Impact

Any edit that grows a mesh past its shipped bounds → culled/vanishing geometry in-game. Unaffected: byte-exact /
unmodified (stash box is correct for unchanged geometry); edits that stay within the old bounds (box merely slightly
loose).

## Why prior gates missed it

0033–0037 check compile/validate/coords/weights/UVs — none check the bounding volume vs the geometry. A stale box is
valid XML. No gate asserts "box contains the (model-space) verts."

## Fix (briefed)

On the edited path, **recompute `<BoundingBox>` and `<BoundingSphere>`** from the assembled model-space vertices
(the pre-dis-assembly positions `readback_mesh` has), replacing the carried-through stash box. Keep carrying through
the genuinely non-geometry children (FXShader, header attrs). **Gate:** round-trip an edit that extends a mesh and
assert the exported box/sphere **contain all** the (model-space) verts with a sane fit (and differ from the stash box
when the geometry changed).

Tier unchanged (stated). Note: fit the bounding **sphere** correctly too (center + radius covering the verts), not
just the box.

## Provenance

Exported `longredeemer.xml`: stale model-space box (14.67–74.80) vs bone-local verts (−37–37.5);
`rewrite_mesh_geometry` carries the box through (confirmed in source). Blender 5.2.0 LTS.
