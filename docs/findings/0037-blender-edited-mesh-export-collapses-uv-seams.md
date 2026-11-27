# 0037 — Blender edited-mesh export collapses per-corner UVs to per-vertex (last-wins) → UV seams torn, textures stretch in-game

**Status:** FIXED (2026-11-27). The edited readback now splits one vertex per unique `(source_vertex, UV, colour)`
corner (`scene_builder.readback_mesh_split`) and remaps triangles, reproducing W3D's duplicate-vertex seam
representation; split copies carry the source vertex's position/normal/bone-influences (so 0035/0036 linkage holds via
`source_index`). Normals deliberately NOT in the split key (Blender `corner_normals` carry ~1e-4 per-corner noise that
would spuriously split every smooth vertex). Guarded by `blender/tests/test_edited_uv_seam_preserved.py` (gate 12),
which authors a seam and asserts ≥2 exported verts with distinct UVs end-to-end (+ self-proof the old readback
collapses it). Verified independently: full suite 12/12, no regression (0028/0035/0036 still green). Diagnosis below.

> Found after 0035/0036: the edited Redeemer torso now deforms correctly, but its textures — **clean in Blender** —
> render **stretched in-game**, most visibly on the tiling spine the user extruded. Confirmed it is an exporter
> seam-collapse, not an authoring UV problem (the user's UVs are clean in the UV editor).

## Symptom

An edited mesh whose UVs are clean in Blender shows **stretched/smeared textures in-game**, worst on tiling/seamed
regions (the extruded spine). Positions + skinning are right; only texture coordinates are wrong.

## Root cause — per-corner → per-vertex UV collapse (no seam split)

Blender stores a **UV seam** as a *single vertex* carrying **different UVs on its different face-corners (loops)**.
W3D — like every GPU vertex format — represents a seam by **duplicating the vertex** (one copy per distinct UV).

The edited (stated-tier) reconstruction emits **one W3D vertex per Blender vertex**, taking UVs from
`scene_builder.readback_mesh`, which **collapses per-loop UVs to per-vertex, last-corner-wins**
(`scene_builder.py:432-435`: `per_vertex[loop.vertex_index] = tuple(uvl.data[loop.index].uv)`). So every seam vertex
keeps only **one** of its UVs → the texture tears/stretches across the seam in-game. (The same collapse applies to
per-corner **normal** and **vertex-color** discontinuities.)

The **byte-exact path** is unaffected: it emits the original stash, whose vertices are already split at seams. Only
the *reconstruction* (an edit) loses them, because it never splits.

**Why "mostly the extruded spine":** the whole edited mesh's seams collapse, but a **tiling** texture (the ridged
spine column) is the most seam-sensitive, so the tear is most visible there; flatter-mapped panels hide it.

## Impact

Edited meshes with UV seams (i.e. nearly all real meshes) texture incorrectly in-game. Unaffected: byte-exact /
unmodified exports; seamless/flat-mapped regions.

## Why prior gates missed it

0033/0034 assert the edit **compiles/validates** — collapsed (one-per-vertex) UVs are perfectly valid. No gate
compared textured appearance or **seam preservation**; the compile fixture likely had no UV seam.

## Fix (briefed)

The reconstruction must **split vertices at per-corner attribute discontinuities** — emit one W3D vertex per unique
`(position, uv[, normal, color, bone-influences])` combination seen across face-corners, and **remap the triangle
indices** to the split vertices. This mirrors what the real packer does for the byte-exact path. Minimum: split on
**UV**; ideally also on normal/color for completeness. The triangle list (built from `me.loop_triangles`, 0033) must
be rebuilt against the new per-corner vertex set.

**Gate (the missing coverage):** round-trip an edited mesh **with a deliberate UV seam** and assert the export
preserves it — the seam vertex appears as ≥2 exported vertices with **distinct** UVs; no two faces sharing a seam
collapse to the same UV. (A fixture whose UVs form a seam, exported, must not reduce the seam's two UVs to one.)

Tier unchanged (stated): makes edited meshes **texture correctly**, not merely validate.

## Provenance

User's clean Blender UVs + in-game stretch on the extruded spine; `readback_mesh` UV collapse (scene_builder:432-435,
per-loop → per-vertex last-wins) vs W3D's duplicate-vertex seam representation. The arms (part of the same
`REDEEMER_TOP` mesh) are affected by the same collapse. Blender 5.2.0 LTS.
