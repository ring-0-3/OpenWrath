# 0045 — Blender skeleton STRUCTURAL edits: rename + simple reparent faithful; add/remove/order-inverting refused loudly (Phase 2b)

**Status:** DONE (2026-12-15). `readback_hierarchy` used to match live bones to stash pivots **by
name**, so a renamed or deleted bone silently kept its stale stashed pivot and an added bone was
dropped (the finding-0040 gap). The importer now stamps each bone with its **pivot index** (a stable
id surviving a rename; `scene_builder.PIVOT_INDEX_KEY`) and the exporter rebuilds from it: **rename**
and **simple reparent** export faithfully, while **add / remove / order-inverting reparent** are
refused **loudly by name**. A new gate (`blender/tests/test_skeleton_structural_edit.py`, run_tests.sh
gate 17, 12 checks) proves it. Full suite **17/17** green on Blender 5.2.0 LTS; modkit **105/105**.

> §4 **frontier** (`docs/design/verification-blind-spots.md`): a structural skeleton edit has no byte
> oracle. The decidable anchors here are that a reparent **preserves the bone's world rest**, that no
> pivot **renumbers** (so every mesh `BoneIndex` / skin bone id stays valid), and that the refusal
> **names the exact offending bone** (so it is never a vacuous raise — the no-op does not raise).

## Why it matters

This is a step toward the round-trip north star — *import a model, edit mesh/bones/textures, export a
working, correct-looking model*. Editing a bone's **transform** already round-trips (0040); editing
the skeleton's **structure** (rename / reparent / add / remove a bone) did not, and worse did it
**silently wrong**.

## Root cause — matching by name, and a rewrite that ignored Name/Parent

Two coupled defects:

1. **`readback_hierarchy` keyed pivots by `bone_name_map` name.** A renamed/deleted bone failed the
   name lookup and the code `continue`d, carrying the **stash** pivot unchanged — a silent stale
   value. Added bones were never looked at (the loop ran over stash pivots only).
2. **`rewrite_hierarchy` only rewrote `<Translation>`/`<Rotation>`,** carrying `Name`/`Parent`
   through from the stash. So even once the readback produced a correct renamed/reparented pivot, the
   emitted XML kept the **old** `Name`/`Parent` — and for a reparent that left the recomputed local
   transform referring to the *wrong* parent, i.e. an **inconsistent world** (measured: a reparented
   bone's world rest off by 3.0 before the fix, 6e-8 after).

## The fix — a stable per-bone pivot-index stamp + honest boundary

* **Stamp (`scene_builder.build_armature`):** `bone[PIVOT_INDEX_KEY] = i` for every pivot. An
  ID-property on the Bone, so it survives a `.blend` save/reload; **not** hashed by
  `fingerprint_hierarchy` (name/parent/matrix), so stamping causes no false "edited".
* **Rebuild (`scene_reader.readback_hierarchy`):** index the live bones by stamp (stable under
  rename). Then:
  - **rename** → emit the live name (a bone still carrying the importer's own, possibly `.NNN`-deduped,
    name emits its *original* stash name, so a dedup suffix is never mistaken for a rename);
  - **reparent** keeping parent index `< child` → emit the live parent's index + the transform
    recomputed relative to it (the bone's **world rest is preserved**; no pivot renumbers, so mesh
    `BoneIndex` / skin bone ids stay valid);
  - **add / remove / order-inverting reparent** → collect a precise, named error and **raise**. These
    renumber pivots, and W3D references bones **by index** (`SubObject BoneIndex`, skin `<I Bone=…>`),
    so a renumber would ripple into every mesh — refused rather than silently corrupt the model.
* **Emit (`w3x_xml.rewrite_hierarchy`):** write `Name` and `Parent` from the readback pivot (a no-op
  for a transform-only / unedited pivot, since those equal the stash).

Thin front-end throughout — the W3DHierarchy format authority stays CLI-side; the add-on only maps
Blender armature ↔ authoring XML (invariant 3).

## The gate

`blender/tests/test_skeleton_structural_edit.py` (fixtures `ow_test_rich_skel` chain
`ROOT<-SPINE<-ARM`, and new `ow_test_branch_skel` `ROOT->{LEFT,RIGHT}` — a chain cannot be
order-inverted without a cycle, which Blender refuses). Save+reload anti-bypass (the stamp must
survive). Asserts: the stamp survives reload and the no-op does **not** raise (so the refusals are not
vacuous); a **rename** updates the pivot name with topology intact; a **reparent** updates the parent
index, keeps the pivot's index identity, and **preserves the bone's world rest** (|Δ|max 6e-8, the
float32 floor); and **add / remove / order-inverting reparent** each raise a refusal that **names** the
offending bone.

## Honest tiers — what this proves and does NOT prove

- **Verified (decidable):** rename + simple reparent export faithfully (world preserved, no renumber);
  add/remove/order-inverting reparent are refused loudly and precisely. The no-op skeleton round-trip
  (0040, gate 15) and the mesh↔skeleton coupling (0044, gate 16) are unregressed.
- **NOT proven / deferred:** *automating* add/remove/order-inverting reparent (renumber pivots **and**
  remap every referencing `BoneIndex` / skin id in the container + meshes — a bounded follow-on); that
  a structurally-edited skeleton deforms correctly **in-game** (Phase 3, human eyes, no byte oracle).
  `<FixupMatrix>` is still carried through verbatim (not reconstructed).

Verified independently of the change: full suite 17/17; modkit 105/105; the gate's no-op self-proof
confirms the refusals are not vacuous.
