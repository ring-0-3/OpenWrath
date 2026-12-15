# 0046 — Blender pose-driven skeleton editing: the pose BAKES into the exported skeleton (skinned WYSIWYG, Phase 2b)

**Status:** DONE (2026-12-15). A skinned mesh only visibly deforms in Blender from a **pose** — the
Armature modifier measures the pose *relative to* the rest, so an edit-mode *rest* change just
re-binds and shows nothing (the "stale skinned preview"). So pose-mode is the WYSIWYG way to reshape
a skinned model — and for a pose to be useful it must **export**. The exporter now **bakes the
pose**: each pivot's transform is read from the bone's POSED armature-space world
(`scene_builder.posed_world` = rest · pose), and a pose trips `fingerprint_hierarchy` (which now
hashes each bone's `matrix_basis`) so the export takes the stated/readback path. Gate 18
(`blender/tests/test_skeleton_pose_bake.py`, 10 checks) proves it; full suite **18/18**.

> §4 **frontier**: there is no byte oracle for the in-game deform. The decidable anchor is that the
> exported skeleton reproduces Blender's **posed bone worlds** (so the viewport and the export are
> the one pose), that the idle (unposed) export stays **byte-exact**, and that the **mesh** stays
> byte-exact under the pose (we bake the skeleton, not the geometry). Stated tier; Phase 3 (the model
> deforming correctly in retail 1.3) is human-eyes.

## Why pose, not edit-mode rest

`skinned preview` and `pose→rest bake` turned out to be the *same* feature, which is why the two were
merged. The mechanics (verified, not assumed):

- **Blender's Armature modifier deforms a skinned mesh only from a POSE** — `pose @ rest⁻¹`, which is
  the identity at the rest pose. 0044 proved this matches an independent normalised linear-blend-skin
  oracle to 1e-4.
- **An edit-mode REST change never deforms a skinned mesh** — the modifier re-derives its bind from
  the new rest, so it stays identity. That is the stale preview, and it is *inherent* to Blender
  skinning, not a viewport bug to patch.
- The engine deforms the skin by LBS **relative to the bind** (the W3DHierarchy). A posed Blender
  skeleton exported as the new hierarchy, with the skin verts unchanged, reproduces the posed look
  in-game — the same LBS, the same bind. So the pose the user sees is the skeleton we export.

## The change (thin front-end; the format authority stays CLI-side — invariant 3)

- **`scene_builder.posed_world(arm_data, bone, obj=None)`** — the single authority for the pose→world
  mapping: a bone's POSED armature-space world (`pose_bone.matrix`), falling back to the rest
  (`matrix_local`) when there is no object/pose bone. At the identity pose it equals the rest, so an
  UNPOSED skeleton reads back exactly as finding 0040. (`armature_object_for` resolves the object,
  since the pose lives on the object, not the datablock; OpenWrath imports are 1:1.)
- **`scene_builder.fingerprint_hierarchy`** now also hashes each bone's `matrix_basis` (the pose). A
  pose is thus detected as an edit → the stated/readback path bakes it. The basis is the **identity**
  when unposed, so a clean import→save→reload keeps the SAME fingerprint — **byte-exact preserved**.
- **`scene_reader.readback_hierarchy`** computes each pivot `local = parent_posed_world⁻¹ @
  posed_world`, so a pose bakes into the emitted pivot transforms (reusing the 0045 structural
  machinery; rename/reparent/loud-fail all still hold, now composed with the pose).

The pose IS the edit — there is no destructive Blender "apply pose as rest" step that would snap the
skinned preview back to bind. Keeping the pose live keeps the viewport WYSIWYG *and* exports it.

## The gate

`blender/tests/test_skeleton_pose_bake.py` (fixture `ow_test_blend_model`: armature root←joint, a
blended-skin mesh + a rigid part). Save+reload anti-bypass — the **pose** must survive the `.blend`
reload. Checks: idle unposed == byte-exact; a pose ⇒ stated (survives reload); the reassembled
exported pivot worlds == Blender's live posed bone worlds (|Δ|max 6e-8, the float32 floor), no
renumber; **self-proof** that the bake is non-vacuous (the posed pivot differs from the stash *and*
the same pose visibly deforms the skinned mesh by 1.31 — preview and export are the one pose); the
skinned/rigid **mesh** stays byte-exact under the pose; clearing the pose reverts to byte-exact.

## Honest tiers — proven and NOT proven

- **Verified (decidable, this environment):** pose bakes faithfully into the exported skeleton; idle
  and mesh stay byte-exact; reversible. Full Blender suite 18/18; the fixture-scale byte-exact
  regression (gate 6 unmodified tier, gate 16 mesh-under-pose, gate 18 idle) is green.
- **Real-data byte-exact — CONFIRMED (2026-12-15):** the shipped-`static_common` graph round-trip
  (`tools/blender-roundtrip-gate.sh --from-binary …/static_common.manifest --graph-only --graph-sample
  20 --seed 42`) is **W3DHierarchy 20/20, W3DCollisionBox 20/20, W3DContainer 20/20 BYTEEXACT** with
  the pose-aware fingerprint + posed-world readback live. (This is byte-exact-preserving by
  construction too: `fingerprint_hierarchy` is the same function at import (stored) and export (live),
  and an unposed bone appends an identity `matrix_basis` identically on both sides ⇒ stored == live.)
  Stream prep when `base_manifests` holds only manifests: `modkit/lib/bigextract.py <StaticStream.big>
  "static_common." <dir>` then RefPack-`decompress` the `.manifest`/`.bin`/`.relo` (the `.imp` is
  uncompressed) — the gate reads the DECOMPRESSED stream; `KW_BASEMANIFESTS` points at the clean
  manifest dir for `--rm` + the verify-inputs preflight.
- **NOT proven (frontier):** that the baked skeleton deforms correctly **in-game** (Phase 3). The
  Blender LBS matching the engine's exact skin is the frontier this cannot decide.
