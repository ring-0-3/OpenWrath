# 0039 — The feature-complete edited-reconstruction gate + two fixes it revealed (multi-UV channels, >2 bone influences)

**Status:** DONE (2026-11-27). Executes the mesh-reconstruction-hardening plan §A (audit) + §B (one comprehensive
gate). A single new authority gate, `blender/tests/test_edited_reconstruction_complete.py` (run_tests.sh gate 14),
round-trips a FEATURE-RICH edited mesh through the real stated-tier reconstruction and asserts **every per-element
property** — the gate that would have caught the whole 0033–0038 cluster in one run. It revealed two real,
previously-undetected gaps, both now **FIXED**; five deeper items are **honestly bounded** (labelled `BOUND`, never
greened). Full suite 14/14 green on Blender 5.2.0 LTS; the new gate's compile step is accepted by the real
BinaryAssetBuilder.

## The gate (plan §B)

ONE fixture family (zero-EA, synthetic): `ow_test_rich_model` → `ow_test_rich_skel` (3 bones, one **off-root**:
SPINE = translation + 90° Z) + `ow_test_rich_mesh` (skin cube, slot-0 = the off-root bone, **two `<TexCoords>`
channels**, vertex colours, FXShader). Imported as a full model (so skin groups get the **real bone names**
ROOT/SPINE/ARM and verts assemble to model space), saved+reloaded (anti-bypass), then edited to exercise, **at once**:
a **quad** (non-triangle face), **>2 bone influences** over-painted on two verts (incl. one where the reference bone
is the *lowest* weight), a **UV seam**, a **hard-edge/normal discontinuity**, and a vertex **grown** past the shipped
bounds. It then exports through `live_mesh_geometry` → `rewrite_mesh_geometry` and asserts **per-element**:

- (A) every exported vertex, reassembled by its **own emitted channel-0 bone**, lands on a model-space vertex → the
  bone-local re-frame is correct per vertex, off-root inversion included (0036);
- (B) bone ids+weights preserved; **no vertex emits >2 `<BoneInfluences>` channels**; a >2 vertex is reduced to the
  2-bone limit with the **reference bone kept in slot 0** (the lowest-weight-reference vertex proves it is not a naive
  top-2-by-weight drop) (0035 + new);
- (C) the UV seam survives (≥2 exported verts at the seam position with distinct UVs) (0037);
- (D) **all** UV channels survive (2 `<TexCoords>` emitted; channel-1 carries its own values) (new);
- (E) vertex colours preserved; (F) quad triangulated / no face dropped / every triangle carries `<Nrm>`+`<Dist>`
  (0033); (G) bounds contain every model-space vertex (0038);
- (H) the **real compiler** accepts the result (reuses the gate-8 compile harness).

**Proven to catch regressions** (not a tautology): reverting the >2-reduction makes the gate fail with *3*
BoneInfluences channels and the compiler rejecting it (rc=255, "invalid child element"); reverting multi-UV emission
makes it fail with only 1 `<TexCoords>`.

## Gaps it revealed → FIXED (plan §A)

1. **Multiple UV channels were dropped.** The importer built only `uv_layers[0]` and the edited readback read only
   `uv_layers[0]`, so a mesh with >1 UV set lost every secondary set (import *and* export). Fix: `build_mesh` builds
   one Blender UV layer per `<TexCoords>` channel; `readback_mesh_split` reads **all** layers (and includes every layer
   in the seam-split key, so a seam in a secondary UV also duplicates the vertex); `live_mesh_geometry` emits one
   `<TexCoords>` per channel. (`W3DMesh` TexCoords maxOccurs=unbounded.)

2. **>2 bone influences produced invalid XML.** `BoneInfluences` is maxOccurs=2 (a vertex references at most 2 bones) —
   but a user over-painting a 3rd weight in Blender made the exporter emit 3+ `<BoneInfluences>` channels, which the
   compiler **rejects**. Fix (`w3x_xml._reduce_influences`, guarded by the new `MAX_BONE_INFLUENCES` = the schema
   authority, invariant 3): reduce a >2-weight vertex to the reference bone (slot 0, **preserved** — the 0036 frame)
   plus the highest-weight other bone, renormalized to the original total weight. STATED-TIER, never byte-exact.

   This fix required making the emitted **channel-0 bone == the position-reference bone** (so the reduction keeps the
   right bone and the engine re-places the vertex in the frame it was disassembled against). `scene_reader` now orders
   each vertex's emitted influences **reference-first** (`_order_reference_first`), reproducing a weight-0 "ghost"
   reference (the Redeemer-foot pattern) when the live readback dropped it. **Collateral fix:** `_to_bone_local` now
   recovers the stash reference frame **per source vertex (bounds-checked)** instead of all-or-nothing — so **adding**
   geometry (a quad) no longer disables stash-based framing for *every existing vertex* (the former
   `stash_count == blender_count` guard would have re-broken 0036 on any add-geometry edit).

## Honestly bounded — NOT fixed (plan §A; labelled `BOUND`, never greened)

- **normal / hard-edge seams** — deliberately excluded from the split key (0037, to avoid Blender's ~1e-4 corner-normal
  noise over-splitting every smooth vertex). Hard edges are **smoothed** on the edited path. The gate authors a
  corner-normal discontinuity and confirms it is *not* split — pinning the bound so a future change is noticed. Real
  normal-seam splitting (a noise-thresholded or explicit-sharp-edge split) is a separate, design-laden effort.
- **Tangents / Binormals** — dropped (DERIVED); assumed compiler/engine-regenerated. Their regeneration + shading
  impact is not independently verified here.
- **AABTree** (per-mesh collision tree) — dropped on edit. Impact unverified (unit collision uses GameObject logical
  geometry, but structure/terrain collision meshes may matter).
- **Degenerate / zero-area faces** — `_triangle_plane` falls back to a +Z face normal; no guard against
  invisible/garbage faces. Needs a degenerate-geometry guard + gate.
- **Multi-material / FXShader desync** — the single stashed `<FXShader>` is carried through verbatim; multi-material
  meshes (per-face material ranges / multiple shaders) can desync shader↔geometry on edit.

## Reuse / boundaries

Thin front-end: no new format logic beyond the schema-authoritative `MAX_BONE_INFLUENCES` + the lossy reduction, both
in the one format module (`w3x_xml`). Reuses the existing split/readback/`_disassemble`/`reference_bone`/
`_pivot_world_matrices`/compile-harness machinery. The byte-exact/unmodified stash path is untouched; edited meshes
stay stated-tier (never reported byte-exact). All prior gates (0028/0033/0035/0036/0037/0038) remain green. Changed
files: `blender/openwrath_import/{w3x_xml,scene_builder,scene_reader}.py`, `blender/tests/` (the gate + 3 fixtures +
run_tests.sh). Blender 5.2.0 LTS; new geometry/skin still needs a human eye on real in-game output (no byte oracle).
