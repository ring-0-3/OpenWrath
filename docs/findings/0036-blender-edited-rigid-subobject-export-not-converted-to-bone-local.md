# 0036 — Blender edited export writes assembled model-space verts (not bone-relative) → rigid/off-root sub-objects displaced in-game

**Status:** FIXED (2026-11-27). The edited path now re-frames verts to the sub-object's stored bone-local space via
`scene_builder._disassemble` (the algebraic inverse of `_assemble`; rigid + per-vertex skinned reference bone, normals
too), sourced through `scene_reader._to_bone_local` (reference bone taken from the **original stash** influences — live
readback drops weight-0 ghost slots). Guarded by `blender/tests/test_edited_rigid_bonelocal.py` (gate 11/11, 25
checks: algebra inverse + `decode ∘ reconstruct ∘ no-op ≈ shipped bone-local` within 1e-6, with a self-proof the raw
readback is model space). Verified independently (full suite 11/11, no regression). Original diagnosis below.

> Found while planning a multi-part "long Redeemer" edit (shoulders/attachments). Distinct from the bone-id collapse
> ([0035](0035-blender-edited-skinned-mesh-export-collapses-bone-influences-to-zero.md)): this is about vertex
> **coordinates**, not weights.

## Root cause

The importer **assembles** every sub-object into model space for display — rigid: `v_model = worlds[bone_index] @ v`
(scene_builder `_assemble`, ~L248); skinned: `v_model = worlds[channel0] @ v`. The Blender mesh therefore holds
**assembled model-space** vertices.

The **edited-path export** reads those back raw (`readback_mesh` → `v.co`; `live_mesh_geometry` packages them
unchanged) and writes them as the mesh's `<Vertices>` **without inverting the placement transform**. But the W3DMesh
format stores a sub-object's verts in its **own bone-relative frame** (proven: shipped `SHOULDERPADL` bbox is centered
on the origin, ±8/±5/±10 — bone-local — whereas the model-space torso `REDEEMER_TOP` sits at Z 14.7–74.8). So the
exporter writes `worlds[bone] @ v` where the format expects `v`; at load the engine applies `worlds[bone]` **again**
→ the part is double-transformed → **displaced in-game**.

- **Rigid sub-objects** (no influences — shoulders, attachments, guns, kneepads, modules): `worlds[bone]` is a real
  offset/rotation, so the displacement is large.
- **Skinned meshes are affected too — CONFIRMED in-game (2026-11-27).** After the 0035 bone-id fix, the edited
  `REDEEMER_TOP` torso *deforms* but **explodes into spikes** in-game: each vertex is double-transformed by *its own*
  (now-correct, varied) channel-0 bone. Pre-0035 it looked ~static-in-place only because every vertex was welded to
  bone 0 (root ≈ identity), which masked the double-transform. ⚠ The earlier "its bbox matches shipped, so its coords
  are fine" reasoning was **wrong**: the exporter **carries the stash's `<BoundingBox>` through unchanged** (it does
  not recompute it), so a matching bbox says nothing about vertex-coordinate frame. The torso's verts were in model
  space all along; 0035 merely made the error *visible* by letting them deform.

## Impact

- Editing any **rigid** sub-object (most non-torso parts) and overriding it displaces it in-game. Blocks multi-part
  geometry edits (the "long Redeemer").
- **Unaffected:** unmodified/byte-exact export (emits the verbatim stash — correct); the comparison/edit-detection
  path (it assembles both sides consistently); texture edits.

## Why prior gates missed it

0028 = unmodified only (stash). 0033/0034 compile gate = "validates/compiles" — model-space coords are perfectly
*valid* XML, just in the wrong frame; nothing compared the edited export's **positions** against the shipped
bone-local frame. Same blind-spot family as 0035 ("compiles" ≠ "correct coordinates").

## Fix (briefed)

On the edited path, convert each vertex **back to the sub-object's stored frame** before writing — the inverse of
`_assemble`:
- **Rigid:** `v_out = worlds[bone_index]^-1 @ v_blender` (the `bone_index` is already stashed as `BONE_INDEX_KEY` and
  read on export at scene_reader L71/277; `worlds` is already computed there).
- **Skinned:** invert each vertex's channel-0 reference-bone transform (`worlds[channel0]^-1 @ v`), per the same
  `reference_bone` logic the importer used — so it's correct even when the reference bone isn't ~identity.
Reuse `_assemble`'s own matrices/`reference_bone` as the single source (invariant 3); do not hand-roll a second
placement model.

**Gate (the missing coverage):** round-trip an edited **rigid** sub-object whose bone has a non-identity transform
and assert the exported verts equal `worlds[bone]^-1 @ (assembled)` — i.e. the mesh lands in the shipped bone-local
frame (compare bbox to the shipped bone-local bbox), NOT model space. Pair with a skinned off-root case.

Tier unchanged (stated): the fix makes edited parts land in the **right place**, not merely validate.

## Provenance

`SHOULDERPADL` shipped bbox (origin-centered, rigid, `GeometryType="Normal"`, 0 `BoneInfluences`) vs `REDEEMER_TOP`
(model-space, skinned) + importer `_assemble` (forward transform) + export readback (raw `v.co`, no inverse). Airtight
from code path + shipped data. Blender 5.2.0 LTS.
