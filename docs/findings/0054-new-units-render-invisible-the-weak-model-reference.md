# 0054 — A new unit renders INVISIBLE unless its `<Model>` reference carries the *concrete* type

**Status:** Verified (in-game, retail 1.3) · 2026-12-17

## Context

Where it bites: building a **brand-new unit** from scratch (finding 0052) and giving it a **new model graph**
(`model clone` → `W3DContainer`/`W3DMesh`/`W3DHierarchy` under a new id stem). The unit builds from the menu,
spawns, selects, moves, and shows its name — **but the model is invisible**. Nothing is logged; no crash. Every
structural check passes, which is exactly what makes this one so expensive to chase.

This is the last gate between "new GameObject is buildable" (0052) and "new unit is *playable*". It cost most of
a session and a long list of disproven hypotheses before the real cause surfaced.

## Finding

**The engine resolves every asset reference by the exact pair `(TypeId, InstanceId)`.** A GameObject points at
its render model (`<Model Name="…">`) through such a reference. When OpenWrath compiles a mod source in **overlay
mode**, the compiler resolves that reference's *type* by looking the model id up in the base manifests it was
given (`-bps static_common_2`). For a **new** model id — one that doesn't exist in the base — the lookup fails,
so the compiler stores the reference under the **abstract base type** `BaseRenderAssetType` (`0xb22f87c9`)
instead of the concrete `W3DContainer` type (`0xf0f08712`).

At load the engine looks for `(0xb22f87c9, iid)`. The container entry is stored under `(0xf0f08712, iid)`. The
pair never matches, so the model is **never bound** — the drawable has no render object and the unit is
invisible. The *gameplay* loader reads the GameObject fine (it doesn't need the model to resolve), which is why
the unit is fully functional except for its appearance.

Every shipped unit and every working community mod stores this reference **concretely**:

```
GameObject:NODMCV        --(0xf0f08712 W3DContainer)--> W3DContainer:NBMCV_SKN
GameObject:NODAttackBike --(0xf0f08712 W3DContainer)--> W3DContainer:NUATKBIKE_SKN
(SecondIsomer) GameObject:AlienStormrider --(0xf0f08712)--> W3DContainer:FXSHLDSTORMRIDER
```

Our broken new unit was the lone outlier:

```
GameObject:NODStrider    --(0xb22f87c9 BaseRenderAssetType)--> W3DContainer:NUSTRIDER_SKN   ← never binds
```

### What this is NOT (hypotheses disproven, so nobody re-walks them)

New render ids are **not** the problem, and the overlay stream is **not** a render-blind "override-only"
mechanism. SecondIsomer, a known-working mod shipped as a complete linked `static_mod` exactly like ours, adds
**426 new `W3DContainer`s, 1831 new `W3DMesh`es, 625 new `W3DHierarchy`s** — 424 of its new containers use a
**new** hierarchy (a fully-new model graph, like ours) and they render. So a new model graph in a complete
`static_mod` renders fine. Also ruled out, each by test or byte-comparison: wrong `TypeHash` (all four render
TypeHashes match shipped *and* SecondIsomer exactly), wrong `InstanceHash` (BAB-authoritative), forward-reference
order (fixed; still invisible), asset position in the stream (reordered into the render block; still invisible),
malformed container/hierarchy (byte-identical to shipped apart from the id), bounds/shader culling, the edited
mesh (a pure unedited clone was equally invisible), the skeleton choice, and the load mechanism (`add-config` of
a nested `.skudef` that `add-big`s the mod — the same `add-big` SecondIsomer uses). The cloned container's
instance bytes are **byte-identical** to the shipped `NBMCV_SKN`'s (the sub-object binding is carried by the
manifest references, not the chunk). The single remaining difference was the reference's **type field**.

## Evidence

- **Byte comparison.** Across the shipped `NODMCV`/`NODAttackBike`, every SecondIsomer new unit, and ours, the
  GameObject→model reference's stored type is `0xf0f08712` everywhere *except* ours, which was `0xb22f87c9`.
  `0xf0f08712 == FastHash("W3DContainer")`; `0xb22f87c9` decodes to no concrete type (it is the render base).
- **In-game, decidable.** Retyping that one 4-byte field `0xb22f87c9 → 0xf0f08712` in the deployed stream (and
  changing nothing else) flipped the unit from invisible to **visibly rendered** on retail 1.3. Reverting it
  returns to invisible. The field is not part of the stream checksum, so no re-tag was needed.
- **Mechanism.** The reference is self-contained `(TypeId, InstanceId)` with no hash (see 0052); the engine's
  lookup is an exact pair match, so a base-typed ref cannot resolve to a concrete-typed entry.

## How to apply

`mod build-local` and `mod bake` now run `_resolve_weak_render_refs` after the forward-ref auto-order: it finds
references whose `(type, id)` matches no entry but whose **instance id uniquely matches one in-stream entry**
(`check_forward_refs.weak_refs()` — the single authority) and retypes them to that entry's concrete type.

**The scope is deliberately narrow and must stay that way:** it only ever retypes a reference whose target is
one of **this build's newly-inserted assets**. A type-mismatch on a reference to a *base* asset is a **genuine
cross-stream reference**, not a bug — e.g. a shipped structure's build-animation ref (concrete `W3DAnimation`
`0x2448ae30`) whose instance id coincidentally equals a same-stemmed in-stream `W3DContainer`'s (they share a
name → share `FastHash(lowercase)`). Retyping those by iid-coincidence would **corrupt EA's shipped references**
(violating the BYO/EA-read-only invariant). An unscoped first cut retyped 21 refs, 20 of them EA's and wrong;
scoping to new inserts leaves exactly the one correct retype. Only the 4-byte type field changes.

If you are hand-building a stream (not via the CLI), the rule is simply: **a reference to your new model must
carry the concrete render type** (`W3DContainer` `0xf0f08712`, or `Texture` `0x21e727da`, etc.), never the
`BaseRenderAssetType` placeholder `0xb22f87c9`.

## See also

- `0052` — new GameObject is buildable (the forward-ref build-menu crash); this finding is its visual counterpart.
- `0017` — the overlay `static_mod` recipe; the overlay-mode compile is what produces the weak reference.
- `0011` — the other "silent bind-to-null" trap (ProjectileNugget order); same shape, different field.
- `docs/design/community-mods-as-frontier-reference.md` — SecondIsomer studied for *mechanism* (new render ids
  do render), re-derived clean; community ≠ ground truth.
