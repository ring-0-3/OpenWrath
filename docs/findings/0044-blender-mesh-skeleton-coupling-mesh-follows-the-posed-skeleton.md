# 0044 — Blender mesh↔skeleton coupling: the mesh now FOLLOWS the posed skeleton (Phase 2a)

**Status:** DONE (2026-12-15). The importer binds each mesh to the armature so posing a bone moves
the mesh — skinned meshes deform by linear-blend skinning through their bone-named vertex groups,
rigid sub-objects follow their bone by bone-parenting. A new decidable gate
(`blender/tests/test_mesh_skeleton_coupling.py`, run_tests.sh gate 16, 18 checks) proves the deform
is real and correct against an **independently computed** oracle **anchored to the source XML**, that
the rest pose is unchanged, and that the byte-exact export path is untouched — the last also verified
at **real-data** scale (the shipped `static_common` graph round-trip, below), not just on fixtures.
Full suite **16/16** green on Blender 5.2.0 LTS.

> This is the §4 **frontier** (`docs/design/verification-blind-spots.md`): the *in-game* deform has
> **no byte oracle** (Phase 3, human eyes). What is decidable — and is what this finding proves — is
> that the Blender binding reproduces a faithful linear-blend-skin / rigid-follow *visualisation*, with
> zero cost to the byte-exact round-trip. The deform is **stated-tier**, never byte-exact.

## Why it matters

Editing a skinned unit's geometry only deforms correctly in-game if the geometry and the skeleton
agree. You cannot author that — or even sanity-check a weight-paint — if moving a bone in Blender
does nothing. Until now it did nothing: `bind_mesh_to_armature` only **object-parented** the mesh to
the armature. The vertex groups the importer wrote were **inert** — the model sat frozen at its bind
pose no matter how you posed the bones. This closes that gap, making the skeleton live, and is the
prerequisite for Phase 2b (edited-skeleton → consistent mesh export) and Phase 3 (in-game deform).

## What changed — one place, scene-assembly only (invariant 3)

`scene_builder.bind_mesh_to_armature`, called per sub-object during a full-model import:

- **Skinned mesh** (the importer gave it bone-named vertex groups): add a Blender **Armature
  modifier** bound to the armature, deforming by those existing groups. Blender normalises the
  per-vertex weights and blends `pose_b @ rest_b⁻¹` linearly (Preserve-Volume off — the default), so
  at the rest pose every bone term is identity → the mesh sits exactly at its baked bind pose; posing
  a bone deforms it by standard LBS.
- **Rigid sub-object** (no influences → no vertex groups): bone-parent it to its single sub-object
  bone via the new `_bone_parent_rigid`. No vertex group, no modifier — so the exporter's skin
  readback (which keys off vertex groups) is left **completely** untouched; a rigid mesh stays rigid
  on export (finding 0036). Blender parents a bone-child to the bone's **tail**, so
  `matrix_parent_inverse` cancels the rest tail transform to avoid a jump; the tail translation
  cancels in the pose *delta* (`posed_tail @ rest_tail⁻¹ == posed_head @ rest_head⁻¹`), so the part
  follows its bone by the exact rigid motion.

No format/byte logic, no schema reach, no touch to the W3D marshalers or the CLI — the add-on only
maps Blender armature↔authoring state (thin front-end, `docs/design/blender-integration.md` §3). The
coupling adds a **modifier / bone parent only**; it never bakes `obj.data`, which is why the
byte-exact export (which reads the *unevaluated* datablock) is unaffected.

## The gate (the deliverable as much as the code)

`blender/tests/test_mesh_skeleton_coupling.py` imports `ow_test_blend_model.xml` (one **rigid** + one
**blended-skin** sub-object — `ow_test_blend_skin` carries **two** `<BoneInfluences>` channels whose
channel-0 is **not** the max-weight bone, so weight normalisation/blending is actually exercised, not
just single-bone weight-1.0 — on the off-root `joint` skeleton, zero EA), save+reloads the `.blend`
(anti-bypass), then asserts:

1. **Binding present** — the skinned mesh has an Armature modifier pointed at the armature; the rigid
   mesh is bone-parented. Survives the reload.
1b. **Groups == source** — each skin vertex's Blender vertex groups equal the fixture's
   `<BoneInfluences>` channels (parsed by the one `w3x_xml` parser). This closes the deform oracle's
   blind spot: `_expected_lbs` reads the *same* groups, so on its own it proves only that the modifier
   is configured right — this check proves the groups carry the **authored** weights.
2. **Rest == bind** — the depsgraph-evaluated (deformed) mesh equals the baked bind pose at the rest
   pose (measured `|Δ|max = 0`). The coupling adds no drift to the static view.
3. **Deform is real + correct** — posing the bones **moves** the mesh (non-vacuous: ~1.95u / 1.71u),
   and the moved vertices match an **independently computed** normalised-LBS formula (skinned,
   `|Δ|max = 1.1e-6`) / the exact single-bone rigid delta (rigid, `9.5e-7`). The oracle is computed
   from the pose/rest bone matrices + the group weights — **not** from the result it checks — so this
   is decidable without the game. (Blender matching a reimplementation of Blender's own LBS confirms
   the **binding** only — it is not an oracle for the game engine's deform; that is Phase 3.)
4. **Byte-exact kept** — the regression guard: both **unmodified** meshes still export **byte-exact**
   after binding *and* after being posed (posing never bakes `obj.data`). Beyond fixture scale, the
   real-data graph round-trip (below) proves real bound models export byte-exact.
5. **Re-parent reported loudly** — re-binding the rigid part to another bone in Blender is **detected
   and reported** on export (`scene_reader.rigid_reparent_warning`); Phase 2a does not yet honour a
   re-bind, so it must never be silent.
- **Self-proof (real non-vacuity)** — with the binding **reverted** (the Armature modifier removed —
  the pre-change object-parent-only state), the **same** pose moves the mesh by `|Δ|max = 0`. So
  step 3's motion is caused by the binding this finding adds, not by anything incidental.

## Real-data byte-exact (not just fixtures)

`tools/blender-roundtrip-gate.sh --from-binary …/static_common.manifest --graph-only --graph-sample
20 --seed 42` → **W3DHierarchy 20/20, W3DCollisionBox 20/20, W3DContainer 20/20 BYTEEXACT** against
the shipped stream. Containers import through `bind_mesh_to_armature` (every sub-object is bound), so
this exercises the new binding on **real** models and proves it leaves the byte-exact export path
untouched at scale — not only on the synthetic fixture.

## Honest tiers — what this proves and does NOT prove

- **Verified (decidable):** the mesh follows the posed skeleton in Blender; the deform reproduces
  normalised linear-blend skinning (skinned) / an exact rigid delta (rigid) to float precision; the
  rest pose is unchanged; the byte-exact export path is untouched by the binding (even after a pose).
- **NOT proven:** that this Blender LBS matches the **game engine's** exact skin deform in-game (Phase
  3 — human eyes, no byte oracle); it is a faithful *visualisation*, stated honestly. In particular,
  the importer places a skinned vertex **rigidly by its channel-0 reference bone** (weights are
  deform-only at the bind pose — finding 0025/0026 bucketed a residual where a genuine soft-blend
  vertex sits a few units off a blended position), so the Blender LBS preview can diverge from the
  engine on **blended** vertices; **Phase 3 should look there first.** An **edited** skeleton exporting
  a mutually-consistent mesh+skeleton is **Phase 2b** (deferred). Keyframe `W3DAnimation` authoring is
  still a compressed-channel byte pass-through.

## Deferred (out of scope here)

- **Phase 2b — the skinned preview + pose bake: DONE** in
  [0046](0046-blender-pose-driven-skeleton-editing-the-pose-bakes-into-the-exported-skeleton.md). A
  skinned mesh only deforms from a **pose** (the edit-mode rest change is inherently stale), so the
  exporter now **bakes the pose** into the exported skeleton (`posed_world` + a pose-aware
  `fingerprint_hierarchy`) — the viewport and the export are the one pose. **Also Phase 2b:**
  *honouring* a rigid part re-bound to a different bone — Phase 2a
  only **reports** it (`rigid_reparent_warning`); the container's `fingerprint_collection` does not yet
  include `parent_bone`, so a re-bind does not flip the container to the stated tier, and the exporter
  still emits the original `BoneIndex`. Honouring it means hashing `parent_bone` into the fingerprint
  and mapping it back to a bone index on export (with its own gate).
- **Phase 2 structural edits:** add/remove/reparent pivots — **DONE** in
  [0045](0045-blender-skeleton-structural-edits-rename-reparent-faithful-add-remove-loud.md) (rename +
  simple reparent faithful; add/remove/order-inverting refused loudly instead of the old silent stash
  carry-through). Automating the add/remove reference-ripple remains deferred.
- **Phase 3:** the edited Redeemer deforming naturally in retail 1.3 (the north star).

Verified independently of the change: full suite **16/16**; the pre-existing byte-exact round-trip and
edited-reconstruction gates (5, 6, 8, 11, 14) unchanged; the new gate's self-proof confirms it is loud.
