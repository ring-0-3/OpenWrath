# 0057 — Merging an OpenWrath edit onto a community sparse overlay (4K addon): the ref-offset loader bug + the sparse-merge recipe

**Status:** SOLVED & **verified in-game on retail 1.3 (Steam/Proton), 2026-12-18** — a 3×-scaled Raider Buggy rendering
in the 4K addon's remastered skin, both edits live in **one** `static_mod` overlay. The root-cause fix is a one-site
correction to `linked_stream.load()`; it is a **proven no-op on EA data** (byte-exact preserved) and a **full
correction on the 4K** (0/23,132 refs mismatched after round-trip).

> **Mechanism + our own toolchain only — no mod content.** Nothing of the 4K addon is copied here. What is recorded
> is (a) a bug in *our* loader, (b) *our* merge recipe, and (c) structural/observed facts about the 4K's stream
> layout of the same data-class [0021](0021-community-mod-texture-geometry-mechanism-recon.md)/[0056](0056-community-and-openwrath-mods-coexist-in-one-skudef-add-config-chain-on-steam.md)
> already established as fair game. BYO/EA files stayed **read-only** (invariant 1): the 4K's own stream was moved
> aside intact and is restorable; all edits live in owned/loose files and in code.

## The headline: `load()` read references by a running cursor, not by `refOff`

`modkit/lib/linked_stream.py :: LinkedStream.load()` sliced each asset's references out of the
`AssetReferenceBuffer` with a **sequential cursor**, ignoring the per-entry **`AssetReferenceOffset`** (`e[4]`):

```python
# BEFORE (latent bug)
refC, o = [], 0
for e in E:
    n = e[5] * 8                    # AssetReferenceCount * 8
    refC.append(bytes(asset_ref_buf[o:o + n])); o += n
```

That is correct **only if the ref buffer is laid out in manifest order** (so cursor == `refOff` for every entry).

- **EA's shipped streams are manifest-ordered** (`static_common`, `static_common_2`: `refOff == manifest-cumulative`
  for all entries, verified). So the cursor and the true offset coincided — the bug was invisible — **and because our
  round-trip gates have only ever run on EA data, nothing caught it** (this is a textbook
  `docs/design/verification-blind-spots.md` case: the oracle never exercised a non-manifest-order buffer).
- **The 4K addon's ref buffer is NOT manifest-ordered.** Its real entries' refs begin at byte **354,520**; the
  `[0, 354520)` region belongs to other entries in a different order. The cursor therefore handed **every one of its
  14,922 real assets someone else's references.** Decidable proof: entry `ConnectionLineManager` has `refOff=354520`
  → its true ref is `Texture:FXBeam`; the sequential read instead returned `SkirmishOpeningMove:Alien_EASY`. The
  engine crashed a few seconds into startup **while wiring the asset database** — after a clean parse, before the
  splash (exactly the observed failure timing).

### The fix (encodes the rule, not the instance — invariant 2)

```python
# AFTER: each entry's refs live at its own AssetReferenceOffset; the buffer is packed but not always ordered.
refC = []
for e in E:
    off, n = e[4], e[5] * 8
    if off + n > arsz:
        raise ValueError(f"AssetRefBuf slice out of bounds: refOff {off}+{n} > {arsz}")
    refC.append(bytes(asset_ref_buf[off:off + n]))
total = sum(e[5] * 8 for e in E)
if total != arsz:
    raise ValueError(f"AssetRefBuf size mismatch: refs total {total} != {arsz}")
```

Why this is safe and general:
- **No-op on EA** — where `refOff == cumulative`, slicing at `refOff` is byte-identical to the old cursor, so EA
  round-trips stay byte-exact (both EA statics are fully packed, `sum(refCnt*8) == arsz`, confirmed).
- **Corrects the 4K** — a no-change load→save of the 4K stream now preserves **0/23,132** entries' refs incorrectly
  (was 14,922 wrong). `save()` re-emits the buffer in manifest order with a consistent `refOff` — the same layout EA
  ships — so the engine reads it fine.
- It is a single shared authority (invariant 3): every caller (`replace`, `insert`, `apply_many`, `build-local`)
  inherits the fix; nothing else re-derives ref layout.

## The sparse-merge recipe (merge an OpenWrath edit INTO the 4K overlay)

Only **one** `static_mod` overlay may own the static family (0017); the 4K *is* that overlay, so a second overlay
can't coexist — the edit must be merged **into** the 4K's stream. The working recipe, each step verified decidably
before launch:

1. **Base = the 4K's own sparse stream, not an assembled complete one.** `assemble_complete_stream` fills all 17,450
   deferred entries → **2.286 GB**, which **crosses 2³¹ and silently crashes at startup** (observed; likely a 32-bit
   signed offset). The 4K stays sparse at **2.122 GB** on purpose. So splice onto the sparse 4K directly:
   `linked_stream.apply_many(<4K stream dir>, out, "static_mod", replaces=<compiled edits>, inserts=[])`.
2. **Splice with the real primitive** (`apply_many` → `replace()`), refs taken from each edit's **compile manifest** —
   never a hand-rolled raw-chunk copy (an early hand-splice mis-wired NEWSKIN to a building-door container; the
   compiler output is ground truth).
3. **Keep the base's max-chunk header** (`hdr[4..6] = max(recomputed, 4K base)`). The assembled stream includes the
   base's deferred chunks, so the engine sizes its buffers from these; `save()` recomputes them from only the chunks
   we physically hold and **understated `MaxRelocationChunkSize` (36,596 vs the 4K's 46,572)** → the 0017 "final
   crash" at end of load. (These fields are **not** part of the StreamChecksum, so patching them needs no retag.)
4. **Retag** the StreamChecksum across all four locations (`retag_checksum.py`) — manifest `hdr[0]` + `.bin/.relo/.imp`
   first dword — or the engine aborts with *"Imports file is not in synch with manifest!"*.
5. **Rebuild the low-LOD twin** (`static_l_mod`, all-deferred → `static_mod.manifest`) with **`hdr[3]` equal to the
   high-LOD total** and the **same kept max-chunk header** (0017). A twin carrying the *complete* total (2.286 GB)
   while the stream is sparse is itself a crash.
6. **Deploy LOOSE as the sole static overlay.** Move the 4K's `Static_mod.*`/`Static_l_mod.*`/`Worldbuilder_mod.*`
   + three `.version` files aside (kept, restorable), **keep its `cdata/`, `stringhashes.*`, shaders, `tgaoverride/`**,
   drop our `static_mod.*` + twin + companions + three `_mod` `.version` files into our `add-search-path` dir, and put
   our `add-config` **above** the 4K's in the master SkuDef. A loose file out-prioritizes a big-archived file at the
   same VFS path, and two overlays declaring the static family collide → launch crash (0017).

### Import closure for a sparse merge

A spliced edit's refs may resolve **real-local** or **deferred→base**. Both are fine **iff the deferred target is
real in the base chain** (checked decidably: our buggy's `Texture:ScrollTest`/`NUBuggyEMPNRM` are real in
`static_common`). All our edit's refs are *texture* refs, so they resolve like the 4K's own meshes' deferred refs —
no complete-assembly needed. (The complete-assembly theory is thus doubly wrong here: it crosses 2 GiB **and** is
unnecessary.)

## Failure catalog (the crash marched later with each fix — honest provenance)

| Symptom | Real cause | Fix |
|---|---|---|
| Buggy not bigger | our `add-big` overlay shadowed by the 4K's loose overlay | deploy loose |
| Launch crash, window never opens | two loose static overlays collide | 4K static moved aside (sole owner) |
| Launch crash, window never opens | complete merge = 2.286 GB > 2³¹ | sparse merge (2.122 GB) |
| Engine dialog: *imports not in synch* | StreamChecksum set in manifest only, not data files | `retag_checksum.py` (all four) |
| Window opens, instant crash | hand-splice wrote wrong/dangling refs | compile → `replace()` |
| Window opens, **few seconds**, crash before splash | **loader read every asset's refs by cursor, not `refOff`** → 14,922 scrambled | **the `load()` fix** |
| (would-be next) end-of-load crash | `MaxRelocationChunkSize` understated | keep base max-chunk |

## Verification

- **Round-trip the 4K's own bytes** (the check that exposed it — a user suggestion): no-change load→save, **0/23,132**
  entries with changed refs after the fix (14,922 before).
- **Comprehensive merge check:** every untouched 4K record's refs == the 4K original (0 changed); only our edited
  records differ, as intended.
- **Artifact gates:** < 2³¹, checksum synced, twin `hdr[3]` + max-chunk matched, 3× bounding-box floats present.
- **In-game, retail 1.3 / Steam-Proton, standard map:** loads to menu, skirmish, Raider Buggy builds and renders at
  3× in the 4K skin. (Test on a **standard** map — R23/tournament maps crash at match-start on their own, 0017.)

## Landed in the toolchain

- **The `load()` refOff fix is committed** (`b7588be`) with the **EA gates green** — a full-stream `static_common`
  load→save is **byte-exact** on all four files, and the mesh-repack gate is **50/50 byte-exact**, as discipline for
  a core SSOT edit (it is a proven no-op on manifest-ordered EA data).
- **`mod build-local` now does the sparse merge automatically.** `cmd_mod_build_local` detects a sparse community
  overlay (`_overlay_is_sparse`) and, for one, splices onto the overlay's OWN sparse stream (not
  `assemble_complete_stream`), then `_keep_base_maxchunk` (hdr[4..6] ≥ base) + `_retag_stream` + the same keep on
  the low-LOD twin, and emits a **loose overlay** dir with an `add-search-path` skudef (a big would be shadowed).
  A non-sparse / non-community base keeps the tested complete-assembly path unchanged (`--no-merge` still builds a
  valid big). **Verified: the build-local loose output is byte-exact (all 12 files) to the deployed, in-game-proven
  artifact**, and the complete path still builds.

## Still open

- **`build-local --install` is not wired for the sparse-merge deploy** (it prints the loose artifact path + the
  recipe instead). The deploy makes our overlay the SOLE static owner, which means moving the community overlay's
  static family aside — a change to community files not yet automated. For now, deploy the emitted `loose/` per the
  recipe above (move the community static family aside, mount `add-search-path loose/` above the community config).

## Reuse map (do NOT re-derive — invariant 3)

`linked_stream` is the SSOT for stream layout; `apply_many`/`replace` are the splice; `retag_checksum.py` is the
checksum authority; `build_overlay.py NONE …` builds the deferred twin and **keeps base max-chunk**; the 2 GiB
boundary + `.version`/sole-overlay rules are **0017**; the `add-config` chain + loose-beats-big precedence are
**0056**; the data-class pass-through for the buggy's textures is **0024**.
