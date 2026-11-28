# 0040 — Blender edited-skeleton (W3DHierarchy) export dropped bone roll → pivot rotations with a Y-twist corrupted up to 90°+

**Status:** FIXED (2026-11-28). The importer now carries each pivot's **full** rest rotation onto its Blender bone by
setting `EditBone.matrix` to the pivot's world matrix (not just head/tail), so `bone.matrix_local == worlds[i]`. The
existing inverse readback (`scene_reader.readback_hierarchy`) then recovers each pivot's `(translation, rotation)`
exactly. A new LOUD per-pivot, per-field gate — `blender/tests/test_skeleton_roundtrip.py` (gate 15/15, 14 checks) —
proves the no-op skeleton round-trip is faithful to float32 and would FAIL, naming the exact pivot + field +
magnitude, if the mapping regressed. Verified: full suite 15/15, no regression. **Scope:** Phase 0 (diagnose + loud
gate) + Phase 1 (close the no-op loss). Real bone edits + mesh coupling (Phase 2) and in-game Redeemer (Phase 3) are
follow-ons.

> This is the §4 **frontier** (`docs/design/verification-blind-spots.md`): a new/edited skeleton has **no byte
> oracle**. Correctness here was bought with systematic measurement + loud failure, not a green checkmark. The one
> decidable anchor is the no-op round-trip; this finding is honest about exactly what it does and does not prove.

## Why it matters

Editing a *skinned* unit's geometry only deforms correctly in-game if the **skeleton matches** the edited geometry.
The edited-export path (`scene_reader.export_stash_datablock` → `readback_hierarchy` → `w3x_xml.rewrite_hierarchy`)
runs on **every** pivot the moment **one** bone is touched (an edit flips the whole hierarchy to the stated tier). So
a lossy readback does not just mangle the bone you edited — it **silently corrupts every untouched pivot too**. That
corruption was the hidden tax behind "the viewer armature is a reduced visualisation" (0028).

## Root cause — bone roll was never set, so the pivot's Y-twist was discarded

A Blender bone does **not** store a full orientation. It stores head, tail, and a scalar **roll**; the bone's local Y
axis is the head→tail direction, and roll is the twist about that Y axis. The importer (`scene_builder.build_armature`)
set only `eb.head` and `eb.tail` (tail along the pivot's world-Y column), leaving **roll at its default 0**. So the
bone captured only the pivot's Y *direction* — the twist about Y (which is exactly the roll) was **dropped on import**
and therefore **unrecoverable on readback**, no matter how correct the inverse math was.

`readback_hierarchy` does the right inverse — `local = parent.matrix_local⁻¹ @ bone.matrix_local`, then
`to_translation()` / `to_quaternion()`. The bug was upstream: `bone.matrix_local` itself had already lost the roll.

### Measured loss (pre-fix), per pivot

Translation round-tripped faithfully everywhere (≤ ~2e-7, float32 noise). Rotation loss depended entirely on **where
the rotation pointed the bone's Y axis**:

| Pivot rotation | Readback error | Why |
|---|---|---|
| Identity / pure about **Z** | ~0.02° (float32 floor) | Blender's roll=0 keeps the bone Z near world +Z — coincides with R_z. The shipped-shaped Z-only fixtures (`ow_test_*_skel.xml`) all survived **even broken** — which is exactly why they could not guard this. |
| Pure about **X** (→ bone Y vertical) | ~0.02° | Happens to land on the roll=0 reference. |
| Pure about **Y** (90°) | **90.0°** (read back as identity) | R_y keeps the Y axis fixed, so the entire rotation is **pure roll** — 100% dropped. The smoking gun. |
| Arbitrary **compound** quaternion | **65.8°–98.8°** | A large Y-twist component → mostly lost. |

## The fix (one place, in code — invariant 3)

`scene_builder.build_armature`, after setting head/tail (which give the bone its display length), set the bone's full
rest orientation:

```python
rest = worlds[i].to_3x3().to_4x4()   # pivots carry no scale → orthonormal rotation, a valid bone orientation
rest.translation = head
eb.matrix = rest                     # bone.matrix_local == worlds[i]; head + length preserved by the setter
```

This makes the import→bone→readback chain the exact inverse it already claimed to be. No change was needed to
`readback_hierarchy`, `rewrite_hierarchy`, or the format marshaler — the W3DHierarchy **format** authority stays in
the CLI/C# side; the add-on only maps Blender armature ↔ authoring XML (thin front-end).

**Post-fix:** every pivot round-trips within ~0.02° (float32 quantisation of a float32-stored bone matrix — the
irreducible floor), including the previously-90°-lost Y-twist and the 65.8°-lost compound rotation.

## The gate (the deliverable as much as the code)

`blender/tests/test_skeleton_roundtrip.py` — the skeleton analogue of 0036's `decode ∘ reconstruct ∘ no-op ≈ shipped`
mesh gate:

- Imports each skeleton → armature → **save+reload** the `.blend` (anti-bypass) → runs `readback_hierarchy` on the
  **unmodified** armature → `diff_pivots` compares **per-pivot, per-field** (name, parent, translation, rotation) and
  reports **every** divergence > tolerance with the exact pivot + field + expected-vs-got + magnitude.
- Tolerances (tight, stated): translation |Δ| < 1e-4; rotation angle < 0.05°. Both are float32 headroom; a real
  regression (dropped roll) is tens of degrees.
- **Self-proof** the gate is loud, not vacuous: perturb one pivot's rotation by 90° and another's translation; assert
  `diff_pivots` reports **both**, naming the field; and that an identical skeleton yields **zero** divergences.
- **Full-flow guard:** edit one bone via the real `export_file` stated path; assert the tier is **stated** (never
  byte-exact), every **untouched** pivot stays faithful, and the edited pivot reflects the move.
- **Fixture that actually catches it:** `ow_test_rot_skel.xml` (zero EA) carries a pure-**Y-twist** and a **compound**
  rotation — the cases a Z-only fixture cannot catch. Confirmed: with the fix reverted, the gate fails loudly on
  `YTWIST` (90°) and `COMPOUND` (98.8°); the Z-only fixtures pass either way.

## Honest tiers — what this proves and does NOT prove

- **Verified (decidable):** the no-op skeleton round-trip is faithful to float32 per pivot. An edit to one bone does
  not corrupt the rest of the skeleton.
- **NOT proven:** that an edited skeleton is byte-exact (it is **never** byte-exact — stated tier; the stated path
  re-emits float32-precision rotations, while the *unmodified* path stays byte-exact via the verbatim stash +
  fingerprint, unchanged here), nor that an edited skeleton **deforms correctly in-game** (Phase 3 — human eyes).

## Deferred (out of scope here — do not presuppose the approach)

- **Phase 2:** real bone edits (add/remove/reparent pivots) + **mesh↔skeleton coupling** (raise the Redeemer arm *and*
  its bones together). `readback_hierarchy` currently **carries the stash value** for a pivot whose bone is missing at
  readback (renamed/deleted) rather than raising — faithful for untouched pivots, but a structural edit (a dropped or
  renamed bone) should fail loud there; that belongs with Phase 2's structural-edit detection.
- **Phase 3:** the edited-mesh **+ edited-skeleton** Redeemer deforming naturally in-game (the north star).
- Pivots carrying a non-identity `<FixupMatrix>` are carried through verbatim (not reconstructed); unexercised by the
  no-op rotation gate — honestly unverified.

## Methodology lesson (for `verification-blind-spots.md`)

The Z-only fixtures passing even with the bug is a textbook **coverage** miss (§1): a gate is only as strong as the
*weirdness* of its corpus. A skeleton gate without a Y-twist / compound rotation is a rubber stamp — the one rotation
family that breaks is the one that keeps the bone's Y axis fixed (pure roll). On a frontier with no byte oracle, the
fixture must be **chosen to break the plausible bug**, and the gate must carry a **self-proof** that it is not
vacuously green.

Verified independently of the change: full suite 15/15, no regression; pre-fix gate fails loudly with the per-pivot
report; post-fix all pivots within tolerance.
