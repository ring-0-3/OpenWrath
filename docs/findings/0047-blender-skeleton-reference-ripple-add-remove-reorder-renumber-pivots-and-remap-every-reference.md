# 0047 — Blender skeleton reference-ripple: add/remove/reorder renumber pivots AND remap every referencing BoneIndex + skin bone id (Phase 2b)

**Status:** DONE (2026-12-15). This closes the item 0045 deferred: *automating* add / remove /
order-inverting reparent by renumbering pivots **and** remapping every reference that points at a
pivot **by index**. 0045 refused those edits loudly because a renumber would ripple into the
W3DContainer's `SubObject BoneIndex` and a skinned mesh's `<BoneInfluences>` bone ids; 0047 makes the
ripple happen, consistently, from **one** authority so the indices cannot drift apart. The whole suite
is **19/19** on Blender 5.2.0 LTS (new gate 19, `test_skeleton_reference_ripple.py`, 15 checks); the
shipped-`static_common` graph round-trip stays byte-exact.

> §4 **frontier** (`docs/design/verification-blind-spots.md`): a structural skeleton edit has no byte
> oracle. The decidable anchor here is **reference identity**: after the renumber, every exported
> reference (container `BoneIndex`, skin bone id) resolves — by its *new* index — to the **same-named
> bone** in the exported skeleton it pointed at before. Plus the honest-boundary anchors: removing a
> bone that still has geometry bound to it is **refused loudly**, and a pure leaf **add** leaves the
> referencing datablocks **byte-exact** (no existing index moved).

## Why it matters

The round-trip north star is *import a model, edit mesh/bones/textures, export a working,
correct-looking model*. 0040 did bone transforms; 0045 did rename + simple reparent and refused the
structural edits that renumber. 0047 removes that last skeleton restriction: an author can now add,
remove, or reorder bones and the exporter keeps the rest of the model pointing at the right bones.

## Root cause — indices referenced from three places, with no shared remap

W3D names a bone by its **pivot index**, and three datablocks depend on that index:

1. the **W3DHierarchy** itself (a pivot's `Parent`, and its position in the list);
2. the **W3DContainer**'s `SubObject BoneIndex` (which bone a sub-object is bound to);
3. a skinned **W3DMesh**'s `<BoneInfluences>` `<I Bone="N">` (which bone a vertex is weighted to),
   *including the weight-0 channel-0 "ghost"* that records the position-reference bone (finding 0025).

0045 reordered (1) but refused when (2)/(3) would move, because nothing kept them in step.

## The fix — one PivotPlan, consulted by every export

`scene_builder.plan_pivot_order(arm_data, stash_count)` returns a **`PivotPlan`** — the single
authority for the renumber:

* **`ordered`** — live bones in a valid parent-before-child order. A **stable** sort keyed
  `(stamp.get(name, +inf), name)` reproduces the original order exactly when nothing structural
  changed, and appends added (unstamped) bones after their stamped siblings.
* **`name_to_new`** — live bone name → new pivot index.
* **`old_to_new`** — original (stash) pivot index → new index (a removed pivot is **absent**).
* **`removed` / `added`**, and two derived flags:
  - **`changed`** — any structural diff (drives the *skeleton's own* stated tier, a pure add included);
  - **`renumbered`** — an **existing** pivot's index moved or was removed (so a reference by index must
    be remapped). A pure leaf add does **not** renumber, so a referencing datablock stays byte-exact.

Every export consults that one plan (`scene_reader._pivot_plan_for` / `_skeleton_renumbered`):

* **`readback_hierarchy`** emits pivots in `plan.ordered`; each parent index is `plan.name_to_new`
  of the live parent; transforms come from `posed_world` (0046). It no longer refuses add/remove/
  reorder — the topological order *is* the renumber.
* **`readback_container`** remaps each sub-object's stored `BONE_INDEX_KEY` through `plan.old_to_new`.
  A binding whose bone was **removed** has no new index → it **raises** a named refusal (the geometry
  would be orphaned in-game — never silently re-pointed).
* **`_group_name_to_bone_id`** composes the importer's `bone_name_map` with `plan.old_to_new` so a
  skinned mesh's vertex-group names resolve to **new** bone ids (removed bones omitted → a skin still
  weighted to one raises in `live_mesh_geometry`, finding 0035); added bones map via `plan.name_to_new`.
* **Stated triggers:** `export_mesh_object` forces a **skinned** mesh to stated (re-encode with
  remapped ids) when `_skeleton_renumbered`; `export_stash_datablock` forces the **container** to
  stated likewise. Both keyed on `plan.renumbered`, so a leaf add keeps them byte-exact.

### Two bugs the ripple exposed (fixed here, not worked around)

* **The stated-container path never ran before** (containers only ever round-tripped byte-exact), and
  it read `STASH_ID`/`STASH_TYPE` from the **object** — but `stash_capture` writes them to a mesh's
  **data** (a collision box keeps them on the object). So `readback_container` found *no* sub-objects
  and emitted an empty container. Fixed with one shared resolver, `scene_builder.sub_object_stash`
  (object-vs-data in **one** place, invariant 3), used by both `readback_container` and
  `fingerprint_collection`.
* **The reference-bone (slot-0 "ghost") id was not remapped.** The disassembly *frame* is driven by
  the **original** stash hierarchy (`read_capture` returns the stash — old-indexed worlds matching the
  old-indexed stash influences), so the frame is correct as-is. But the **emitted** influences carry
  the **renumbered** ids, so the `ref` used to order them (channel 0 first) had to be remapped
  old→new as well — otherwise `_order_reference_first` injected a weight-0 ghost for a bone that no
  longer exists, and the >2-influence reduction then kept that invalid ghost and dropped a real
  influence (the skin collapsed to a single bone at weight 1.0). Fixed in `_to_bone_local` by remapping
  `ref` through `plan.old_to_new` (None if that bone was removed → no ghost).

Thin front-end throughout: the W3D index semantics stay CLI-side; the add-on only maps Blender
armature/collection ↔ authoring XML (invariant 3).

## The gate

`blender/tests/test_skeleton_reference_ripple.py` (run_tests.sh **gate 19**), on a zero-EA full model
(`ow_test_ripple_model`: `ROOT`, `SPARE` [unreferenced], `HAND`; a **rigid** sub-object bound to HAND
at `BoneIndex 2`, a **skinned** sub-object weighted to bones 0 + 2 — deliberately **skipping** SPARE).
Save+reload anti-bypass. Asserts:

* **[0] baseline** (no edit) — container + skinned mesh export **byte-exact** (non-vacuity: the rigid
  really binds HAND at index 2).
* **[1] remove SPARE** (unreferenced) — HAND renumbers 2→1; the container flips to stated and the
  rigid `BoneIndex` becomes 1; the skin flips to stated and its bone ids become `{ROOT=0, HAND=1}`;
  and **every** exported reference still resolves, by its new index, to **HAND by identity** in the
  exported skeleton.
* **[2] remove HAND** (bound by the rigid + skin) — the container **refuses loudly**, naming the
  orphaned binding (never silently re-pointed).
* **[3] add a leaf bone** — the skeleton restates with the new pivot, but the container **and** the
  skinned mesh stay **byte-exact** (no existing index moved).

## Honest tiers — what this proves and does NOT prove

- **Verified (decidable):** add / remove / order-inverting reparent renumber pivots and the container
  `BoneIndex` + skin bone ids ripple **consistently** (same bone by identity); removing a referenced
  bone is refused loudly; a leaf add keeps referencing datablocks byte-exact. The shipped
  `static_common` graph round-trip is unregressed (full suite 19/19).
- **NOT proven / deferred:** that a structurally-edited skeleton deforms correctly **in-game**
  (Phase 3, human eyes, no byte oracle). `<FixupMatrix>` is still carried through verbatim per
  surviving pivot (not reconstructed for a brand-new bone). W3DCollisionBox sub-objects ride the same
  `sub_object_stash` path but are not separately exercised by this gate's fixture.

Verified independently of the change: full suite **19/19** on Blender 5.2.0 LTS; the gate's [0]/[3]
byte-exact baselines and [2] refusal make the remap non-vacuous.
