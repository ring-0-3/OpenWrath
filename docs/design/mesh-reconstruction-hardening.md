# Plan: harden the Blender edited-mesh (stated-tier) reconstruction

**Status:** Plan · 2026-11-27. §A (audit) + §B (one comprehensive gate) **EXECUTED** — see finding
**[0039](../findings/0039-blender-edited-mesh-feature-complete-gate-plus-multi-uv-and-over2-influence-fixes.md)**.
The authority gate is `blender/tests/test_edited_reconstruction_complete.py` (run_tests.sh gate 14). It revealed and
**FIXED** two previously-undetected gaps — **multiple UV channels** (import + export dropped all but `uv_layers[0]`)
and **>2 bone influences** (emitted invalid >2-channel XML the compiler rejects; now reduced to the 2-bone format
limit with the reference bone kept in slot 0). The audit's deeper items (normal/hard-edge seams, Tangents/Binormals,
AABTree, degenerate faces, multi-material/FXShader desync) are **honestly bounded** in the gate (labelled `BOUND`,
never greened) and in 0039. Full suite 14/14 green on Blender 5.2.0 LTS. The §C discipline and the "separate larger
effort" (skeleton authoring) remain future work. (Original plan text below, kept for provenance.)

The goal of this plan is to **stop the whack-a-mole** and make the reconstruction correct by *systematic audit*,
not by waiting for the next in-game test to reveal the next gap.

## What happened (context)

The Blender exporter has two tiers. The **byte-exact** tier (unmodified import → export) emits the verbatim import
**stash** and is proven byte-exact (finding 0028). The **stated-tier reconstruction** (`live_mesh_geometry` →
`rewrite_mesh_geometry` → `_mesh_geometry_nodes`) rebuilds a W3DMesh from the *live, edited* Blender mesh — and until
2026-11-27 it had **never been exercised on a real edit through to the game.** The first real attempt (editing the Nod
Redeemer, finding 0034) flushed out a cluster of latent defects, each found by a separate in-game test:

| # | Finding | Defect in the reconstruction | Status |
|---|---------|------------------------------|--------|
| 1 | 0033 | triangles missing per-face `<Nrm>`/`<Dist>`; n-gons silently dropped; `<VertexColors>` out of schema order | Fixed |
| 2 | 0035 | all bone influences collapsed to bone 0 (vertex-group name not inverted → skin welds to root, renders static) | Fixed |
| 3 | 0036 | verts written in assembled model space, not the sub-object's bone-local frame → rigid parts flung, skins explode | Fixed |
| 4 | 0037 | per-corner UVs collapsed to per-vertex (last-wins) → UV seams torn, textures stretch | Fixed |
| 5 | 0038 | stale `<BoundingBox>`/`<BoundingSphere>` carried through → grown geometry culled (vanishes) | Fixed |

Each is real and now gated. **The through-line:** the reconstruction was written for the simple/unmodified case and
guarded only by "it compiles/validates" — which is blind to coordinates, weights, seams, bounds, and anything else
that is *valid XML but wrong*. That is the exact blind-spot class in `verification-blind-spots.md` §1 ("tested what it
built ≠ tested what matters") and §"aggregate checks miss local defects."

## The systematic problem

There is no **comprehensive** gate that round-trips a *feature-complete* edited mesh and asserts the reconstruction
reproduces **every** per-element property. Each fix added a narrow gate for its own bug. A complex real mesh exercises
many features at once; the narrow gates + the simple fixtures (plain cube, `bone_0`-named skeletons) missed the
interactions. We keep discovering the next gap in-game.

## The fix: a proactive full-format audit + one comprehensive gate

### A. Audit the reconstruction against the full W3DMesh feature set

Go through every W3DMesh per-element/structural property and verify the reconstruction handles it (fixed, or
honestly-bounded):

- **Positions** — bone-local re-frame (0036 ✓). Verify skinned *and* rigid, off-root bones.
- **Per-face normals `<Nrm>`/`<Dist>`** — recomputed (0033 ✓).
- **Vertex normals** — carried per split vertex (0037); **normal *seams* (hard edges / flat shading) are smoothed**
  because normals are not in the split key (deliberate, to avoid float-noise over-split). *Honestly bounded;* decide
  if hard-edge meshes need a real normal-seam split later.
- **UVs + UV seams** — vertex-split on UV (0037 ✓). **Multiple UV channels** (meshes with >1 UV set) — **UNTESTED**;
  the reconstruction likely emits only `uv_layers[0]`. Audit + fix or bound.
- **Vertex colours** — split on colour (0037 ✓).
- **Bone influences** — real-bone-name → id (0035 ✓); bone-local via original-stash slot-0 (0036 ✓). **>2 influences
  per vertex** — **UNVERIFIED** (0025 notes the packer's >2-weight path is unverified; the reconstruction's influence
  emission for >2 weights is untested). Audit.
- **Bounding box + sphere** — recompute from model-space verts (0038 ✓). Verify the **sphere** fit, not just the box.
- **Tangents / Binormals** — DERIVED, dropped on edit (compiler/engine expected to regenerate). **Verify** they are
  actually regenerated and their absence doesn't degrade shading, or document the bound.
- **AABTree (collision mesh)** — dropped on edit. Verify impact (collision uses GameObject logical geometry, not this,
  for units — but collision meshes for rocks/structures may matter). Document.
- **Degenerate / zero-area faces** — `_triangle_plane` falls back to +Z; guard against degenerate geometry producing
  invisible/garbage faces.
- **FXShader / multi-pass materials** — carried through; verify an edit doesn't desync shader↔geometry (e.g. material
  index ranges) on a multi-material mesh.
- **Vertex-count / index width** — ensure split-induced growth stays within format limits.

### B. One comprehensive "feature-complete edit" gate

Build a single gate that imports a **feature-rich** fixture — skinned (real bone names, off-root, >2 influences on
some verts), multiple UV channels, a UV seam, vertex colours, a non-triangle face, and geometry that grows past its
bounds — edits it, and asserts the reconstruction reproduces **every** property (not just "it compiles"):
coordinates in frame, bone ids/weights preserved, seams preserved, bounds contain the verts, no dropped faces. This
replaces the pile of narrow gates as the authority and would have caught the whole night's cluster in one run.
(Keep the narrow gates as fast per-defect regressions.)

### C. Per-element / shape-fidelity discipline

Per `verification-blind-spots.md` (finding 0026): aggregate/"it compiles" checks are blind to local defects. The
comprehensive gate must assert **per-element** (per-vertex coords/weights/UVs), and the stated tier still needs a
**human eye on real in-game output** — it has no byte oracle. Keep stated-tier honesty: never report an edited mesh
as byte-exact.

## Separate, larger effort: skeleton editing (NOT an export bug)

The Redeemer's **arm-limb stretch** is not a reconstruction defect — it is the **skeleton not matching the raised
geometry**. Editing *skinned* geometry to change proportions requires editing the **bones** (`W3DHierarchy`) to
match, which is the **lossy graph-edit frontier** (0028: skeleton edits are stated-tier, lossy). Options, each its own
effort:
1. **Rigid-ify** the edited parts (weight to one bone) — no deformation, no stretch, but no articulation.
2. **Author the skeleton** — edit + override the `W3DHierarchy` so bones match the new proportions. This is the real
   "reshape a unit" capability and a dedicated pillar (graph-type authoring, currently stated-tier/lossy).
Scope this as its own finding/plan; do not fold it into the reconstruction audit.

## Payoff milestone

Once A+B land, the **free-model unit-replacement** (import a new model + textures, replace a simple unit) becomes the
validating target — it is pure stated-tier reconstruction with no stash, so a hardened reconstruction is exactly its
prerequisite. Start with a **rigid** new model on a simple unit (avoids the skeleton frontier), then skinned.

## Checkpoint

All of tonight's work (findings 0032–0038 + the multi-export operator + the reliability/stream-explorer batch) is
**verified green and uncommitted** on the branch. Commit it as the "edited-mesh → in-game, hardened" milestone before
the audit starts, so the audit has a clean baseline.

## Sequence

1. Commit the current verified-green batch (checkpoint).
2. Build the comprehensive feature-complete-edit gate (B) — it will likely reveal the remaining audit items (A) as
   real failures (multi-UV, >2 influences, normal seams) rather than guesses.
3. Fix what it reveals; bound what can't be fixed yet (honestly, never greened).
4. Then: the free-model rigid unit-replacement (payoff); skeleton authoring as a separate pillar.
