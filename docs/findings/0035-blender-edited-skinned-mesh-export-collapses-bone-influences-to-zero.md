# 0035 — Blender edited skinned-mesh export collapses ALL bone influences to bone 0 → mesh renders static in-game

**Status:** FIXED (2026-11-27). Readback now inverts vertex-group name → bone id via `bone_name_map`
(`scene_reader._group_name_to_bone_id`), raising on an unresolvable name instead of silently zeroing; guarded by a
new decidable gate (`blender/tests/test_edited_skinned_bones.py`, gate 10/10) that uses a REAL-bone-name fixture and
asserts varied, authored-equal bone ids (and bakes in a self-proof that the old parse collapsed to `{0}`). Verified
independently (13/13). Original diagnosis below.

> Found while editing a skinned sub-object (`NUREDEEMER_SKN.REDEEMER_TOP`) and overriding it in-game (the 0034
> loop). The edited mesh renders **static** (undeformed) while the skeleton animates — a "phantom" at the bind
> position carries the attached parts, but the visible edited torso never moves. This is the single biggest blocker
> for editing *skinned* geometry, and it is an **exporter** defect, not the author's weight-painting.

## Symptom (reproduced, ground truth)

An edited `GeometryType="Skin"` W3DMesh, overridden via the record overlay, renders **rigidly stuck to the root
bone** in-game: static mesh, animating skeleton around it. The exported XML confirms it directly — the mesh declares
`Skin`, yet **every `<I>` influence is `Bone="0"`** (observed: 4350/4350 influences `Weight="1.0" Bone="0"`).

## Root cause — importer/readback vertex-group **name mismatch**

The importer and the edited-path readback disagree on how a skin vertex group is named:

- **Import (write):** `scene_builder._bone_name_for` names each group with the **actual bone name** from
  `bone_name_map(hier)` (e.g. `ROOTTRANSFORM`, `B_SPINE`, `B_FOOT1`); `bone_<id>` is only a **fallback** used when no
  hierarchy names are available.
- **Edited export (read):** `scene_reader.live_mesh_geometry` recovers the bone id with
  `int(name.split("_", 1)[1]) if name.startswith("bone_") else 0` — it only understands the `bone_<id>` *fallback*
  form. A **real** bone name (no `bone_` prefix) falls to `else 0`.

So for **any real model** — which always has a hierarchy, hence real bone names — **every influence collapses to
bone 0.** The importer's own docstring (`bone_name_map`, scene_builder ~L204) states the intended contract — "so the
exporter can invert it (vertex-group name → bone id) exactly as the importer built it" — but that inversion was never
wired into the readback; it uses the naive string parse instead.

## Impact

- **Skinned-mesh editing is broken end-to-end:** any edited skinned mesh renders static (welded to root) in-game.
- **Unaffected:** unmodified/byte-exact export (emits the verbatim stash, never the readback); **rigid** sub-objects
  (no influences — they are placed by their bone via the hierarchy); texture edits; graph types.

## Why prior gates missed it

- **0028** byte-exact gate: unmodified path only (stash, not readback).
- **0033/0034** compile gate: asserts the edited export **validates**. `Bone="0"` is valid XML, so a total
  weight-collapse passes. The rich fixture is skinned but (apparently) uses `bone_<id>`-style names, so the
  real-bone-name inversion path was never exercised. Coverage blind spot: *"compiles" ≠ "correct bone ids."*

## Fix (briefed)

1. The edited-path readback must invert **vertex-group name → bone id** via the hierarchy's **`bone_name_map`** (the
   same deterministic map the importer used), not the `bone_<id>` string parse. Source the map from the armature in
   the scene (recompute `bone_name_map`), or stash the name→id map on the mesh datablock at import so the exporter is
   self-contained. Fall back to the `bone_<id>` parse only when a group name isn't in the map.
2. **Gate (the missing coverage):** assert that an edited **skinned** export preserves **varied, correct** bone ids
   (NOT all 0), using a fixture whose bones have **real** (non-`bone_`) names — otherwise this class re-ships.

Tier unchanged (stated): the fix makes the edited skinned mesh actually **deform**, not merely validate.

## Provenance

Diagnosed by reading the exported `longredeemer.xml` (all influences `Bone="0"`) against the importer's group-naming
(`_bone_name_for` → `bone_name_map`) and the readback's `startswith("bone_") else 0` parse. Airtight: write names real
bones, read only understands the fallback → collapse to 0. Blender 5.2.0 LTS.
