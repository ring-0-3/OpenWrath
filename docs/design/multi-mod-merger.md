# The multi-mod merger — stacking an OpenWrath overlay on top of another overlay (e.g. the 4K addon)

**Status:** design + foundation (2026-12-17). Motivated by finding
[0056](../findings/0056-community-and-openwrath-mods-coexist-in-one-skudef-add-config-chain-on-steam.md) UPDATE
(the deployed R25n 4K addon is a `static_mod` overlay) and
[0017](../findings/0017-overlay-mod-overrides-base-gameplay-the-complete-recipe.md) (one overlay owns a family).

## The problem (decided by bytes, not asserted)

The engine loads **one** `_mod` overlay per stream family (first-in-chain wins — 0056). Two overlays that both
ship `data\<family>.version = _mod` + a `<family>_mod` stream are therefore **mutually exclusive**: whichever
mounts first owns the family and shadows the other.

On the live retail install this is now concrete and verified read-only:
- **4K addon** — `add-config 4KMod\config.txt` at chain **position 3**, provides a *loose* `static_mod` overlay in
  `4KMod/4KTextureMod/data/` (sparse differential: 23,132 entries, **24% real-data** = the 4K textures, 75%
  deferred to the base chain) + `Static.version=_mod` + replaced `.fxo` shaders. Being first, **it is the live top
  overlay.**
- **`nod-strider.big`** — also ships `static.version=_mod` + its own `static_mod.*` (the new unit).

Prepend `nod-strider` → it shadows the 4K (lose the remaster). Append it → the 4K shadows it (lose the Strider).
To run both you must **merge the diffs into ONE overlay.**

## The mechanism (reuse the existing pipeline — invariant 3)

`mod build-local`/`bake` already builds an overlay by:

```
top-overlay  +  base chain (static_common_2/1/0)  --assemble_complete_stream.py-->  COMPLETE stream
COMPLETE stream  +  your edits  --splice (REPLACE existing iid / INSERT new)-->  your overlay
```

`assemble_complete_stream.py` fills every deferred entry **from the highest-precedence chain source that has it**.
So the merge is *not* new machinery — it is **making `build-local` assemble onto the LIVE top overlay** (which may
be a loose `add-search-path` overlay like the 4K) **instead of only the largest BIG**:

```
4K overlay (real: 4K textures)  +  base chain  --assemble-->  COMPLETE (4K textures + base)
COMPLETE  +  Strider edits  --splice-->  ONE overlay carrying 4K textures AND the Strider
```

That overlay, prepended, wins the family and carries both. The 4K's own overlay is then harmlessly shadowed (ours
holds its content).

## The gap to close

`_install_overlay_stream` / `_live_streams` scan **BIGs only** (`_iter_bigs` + `_scan_big`). The live 4K overlay is
*loose files* in an `add-search-path` dir, so it is **invisible** to them → `build-local` wrongly assembles onto
`102texturefix.big` and the result shadows the 4K.

**Fix:** a **chain resolver** that walks the master SkuDef the way the engine does — follow `add-config`
recursively, root `add-big`/`add-search-path` **relative to the including config's own directory** (verified:
`add-search-path 4KTextureMod/` inside `4KMod/config.txt` → `4KMod/4KTextureMod/`) — and surface, per family, the
**first-in-chain** mount (big *or* loose dir) that provides `<family>_mod.*`. That first mount is the live top
overlay to assemble onto.

## Reuse map (do NOT re-derive)

- `_scan_big` — the one big scanner (archived names / manifests / `.version` bytes).
- `assemble_complete_stream.py` — the fill engine (highest-precedence source per asset). Unchanged.
- `_STREAM_EXTS` / `_VERSION_POSTFIX` / `_STATIC_CHAIN` / `_version_postfix` / `_postfix_rank` — constants + decoders.
- `find_install_skudef` / `_active_mod_dirs` — SkuDef location + reading.
- The splice + checksum + package path in `cmd_mod_bake`/`build-local` — unchanged; only the *overlay base* it
  assembles onto changes.

## Boundaries (invariant 1 / 2 / honest coverage)

- **The 4K overlay (and every BYO/EA stream) is READ ONLY.** It is extracted/copied to a work dir and assembled
  *from*; never modified in place.
- **No overfit / no comparator widening.** The resolver encodes the *rule* (first-in-chain mount that provides the
  family), never `if "4KMod"`. It must work for any community overlay in any `add-search-path`/`add-big` slot.
- **Stated-tier for new/authored content.** The Strider's own records are authored (stated-tier). The merge does
  not make them byte-exact; it preserves the 4K's shipped bytes verbatim (pass-through) and the base's verbatim.
- **Case.** The 4K ships `Static_mod.*`/`Static.version` (capital); OpenWrath ships lowercase. Resolution matches
  case-insensitively (as `_install_overlay_stream` already does); repack keeps our lowercase convention (0016).

## The decidable gate (verify, don't assert)

1. **CI-safe synthetic unit test** (no EA bytes): build two tiny overlays A (changes entry *x*) and B (changes
   entry *y*) over a tiny synthetic base; assemble [A, B, base]; assert the merged complete stream carries A's *x*
   bytes **and** B's *y* bytes, every other entry = base. This proves the merge primitive composes two overlays'
   diffs. Lives in the mesh/stream gate suite.
2. **Structural** — the merged stream passes the existing `build-local` gates (manifest/bin/relo/imp consistency,
   forward-ref order, per-stream checksum).
3. **In-game acceptance** (no byte oracle — stated-tier): with the merged overlay active, **both** the 4K textures
   **and** the Strider render in a skirmish. This is the finish line for the 4K + nod-strider case.

## Conflict resolution — the merge plan (git-merge-like, but per RECORD)

An overlay is a sparse differential, so its **diff = its real-data entries** (`InstanceDataSize > 0`); every other
entry defers to base. Two overlays **conflict** only where both carry real data for the same `(TypeId, InstanceId)`
— the same record edited twice. (`modkit/lib/overlay_diff.py`: `changed_set`, `diff_overlays`, `summarize`.)

- **Disjoint changes auto-merge.** 4K-textures + a new unit have **zero** overlap → nothing to resolve. (Observed:
  the 4K overlay changes 5,682 records spanning textures/meshes/GameObjects/AI; a new-unit mod only *adds* ids.)
- **A conflict needs a per-asset winner** — a **merge plan**: a small editable list of the conflicting records,
  each with a default winner (first overlay in precedence order) the user can flip — like resolving a merge
  conflict, but per *record* not per text line. The plan is data (TOML/JSON), versionable, re-appliable.
- **The assembler honours it.** `assemble_complete_stream.py` already fills each asset from a chosen source; the
  merge plan supplies the per-record precedence override. No new stream machinery.

The record-level diff is also a **semantic diff between two versions of one mod** (what git's binary diff cannot
show): "v2 changed these 3 GameObjects vs v1."

## Version control for mods — real Git, source not artifacts

Version the mod **source**; never the derived bytes.

- **Tracked:** XML overrides, Blender exports, the merge plan, project config — small, text, git-diffable;
  branch-per-experiment; `revert` = checkout + rebuild (decidable, reproducible from source + pinned toolchain).
- **git-ignored:** built `.big`/overlay streams (405 MB–2 GB, derived — rebuild, don't store; Git-LFS only if a
  built snapshot is truly wanted) **and all EA/BYO bytes** (invariant 1, zero-EA — the ignore enforces it).
- **Convenience layer:** thin `mod snapshot`/`mod history`/`mod revert` over plain git (convenience wraps the CLI,
  stays inspectable). Complemented by `overlay_diff` for the record-level "what changed between versions".

## Build order

1. ✅ Design + reuse map (this doc).
2. ✅ Chain resolver + loose-overlay discovery (`skudef_chain.py`, 6/6 synthetic + resolves the real 4K overlay).
3. ✅ Diff / conflict layer (`overlay_diff.py` + `linked_stream.manifest_entries` SSOT reader, 5/5 synthetic +
   real 4K summary: 5,682 changed records).
4. Wire into `build-local`/`bake`: assemble onto the live top overlay; announce loudly when it is a loose/community
   overlay; `--onto <dir|big>` to force, `--no-merge` to keep the legacy largest-BIG behavior. Auto-apply the merge
   plan for conflicts (default winner = precedence; `--merge-plan <file>` to override).
5. In-game acceptance gate on 4K + nod-strider (both the 4K content and the Strider render).
6. `mod snapshot`/`history`/`revert` — thin git wrapper for mod-source version control (separate, parallel track).
7. Generalize beyond `static` (worldbuilder/static_l families) as needed.
