# 0056 — Community mods (4K addon, R-series patch) and OpenWrath mods coexist in one SkuDef `add-config` chain (Steam/Proton)

**Status:** Verified by deployed-state inspection + coexistence diff · **precedence RESOLVED — first-in-chain wins (in-game A/B)** · 2026-12-17
· **UPDATE (same day): R25n 4K installed & verified in-game — it is a `static_mod` OVERLAY (not loose DDS); overlay-class mods are single-owner per family → mutually exclusive (need a MERGE); `add-big`/new-content mods coexist freely. See the UPDATE section.**

> **Mechanism only — no mod content.** Nothing of the community mods is copied or reproduced here: only *install
> directives* (SkuDef lines) and *file placement* are recorded — the same data-class finding
> [0021](0021-community-mod-texture-geometry-mechanism-recon.md) already established is fair game. The format
> mechanism (loose DDS via `add-search-path`; records via `add-big`+`add-config`) is **0021's** authority and is
> **not re-derived** here (invariant 3). This finding adds only what 0021 could not see from a quarantine: the
> **live, deployed state on a retail Steam/Proton install**, and that **OpenWrath mods already stack with the
> community chain there**.

## Context

The playable target is **Steam (Flatpak) Kane's Wrath under Proton** (appid 24810). The install was read **read-only**
(BYO/EA files, invariant 1). The standing memory note said gameplay-mod install on Steam-packaged KW was an open
blocker "no `static_mod` overlay" — this finding **refines** that: Steam *does* have a working mod route; it is
simply the SkuDef `add-config` chain, not the 0017 `.version` overlay.

## The whole mechanism: one SkuDef, three primitives

The engine loads one master `.SkuDef` (e.g. `CNC3EP1_english_1.3.SkuDef`) — an ordered list of directives. **Three
primitives do everything:**

- `add-config <path>` — include another config/skudef (this is how mods *chain*).
- `add-big <name>.big` — mount a `.big` archive into the virtual filesystem.
- `add-search-path <dir>` — mount a **loose-file** directory into the VFS.

Every community source and every OpenWrath mod is a combination of these, composed via `add-config`:

| Source | Hook (verified from the live config) | Deployed state on this install |
|---|---|---|
| **4K addon** | `add-config 4KMod\config.txt` → `add-search-path 4KTextureMod/` (+ `tgaoverride/`) | **Was** empty (half-installed, magenta placeholder); **after the R25n install → deployed: 2.1 GB.** ⚠ The payload is **not** loose DDS — it is a `static_mod` **overlay** (`Static_mod.bin` 2.0 GB + `Static.version=_mod` + 15 replaced `.fxo` shaders). See the UPDATE section — this corrects the "loose DDS" expectation for the R25n generation. |
| **Community patch + maps (R-series)** | `add-config Patch103\config.txt` → `add-big 102Scripts.big` (global exploit/crash/logic fixes) + `102texturefix.big` + `add-big <…>Maps.big` | **Present** — `102Scripts.big`, `102texturefix.big`, and the R23z map bigs (~4.8 GB) are on disk and wired. Competitive **balance is baked into the map scripts**, delivered as map bigs — the Steam-safe way to change gameplay without a global overlay. |
| **OpenWrath mod** | `add-big <mod>.big` wired via `add-config …\Documents\…\Mods\<name>\<name>.skudef` | Present and **at the top of the chain** |

## The coexistence result (verified)

Diffing the live master SkuDef against the `.openwrath-orig` snapshot (taken before OpenWrath first touched it):
`mod activate` had **prepended** the OpenWrath mod's `add-config` line and left **every** base/community entry
(`4KMod`, `Patch103`, `Core`, `Meta`, …) **untouched**. So:

- **`add-big` / new-content mods and OpenWrath mods are NOT mutually exclusive on Steam** — they live side-by-side in
  one chain, resolved first-in-chain-wins. ⚠ **This holds for the `add-big` class only.** The deployed R25n 4K addon
  turned out to be an **overlay** (`static_mod` + `.version`), and overlay-class mods **are** mutually exclusive — see
  the UPDATE section. The earlier belief that "the Steam install does not use the `static_mod` route" was based on the
  (then-undeployed, assumed loose-DDS) 4K addon; the deployed R25n **does** use it.
- OpenWrath's activation is already a **good citizen** of the chain: additive insert, no clobber, reversible (it
  leaves `.openwrath-orig` / timestamped `.bak` files).

## RESOLVED: asset precedence in the chain — FIRST-in-chain wins (in-game A/B, 2026-12-17)

When two chain entries provide the *same* asset, the **earlier** `add-config` line in the master SkuDef wins;
later mounts do **not** override it. Proven by a decidable in-game A/B (observe, don't assert,
[[no-engine-re-in-openwrath]]): two `add-big` string tables each defining `Name:NODStrider` — the Strider's own
mod at chain position 1 (value `"Strider"`) and a throwaway probe at position 12 (value `"ZZPROBEWINS"`), both
mounting `data\cnc3.str`. In-game the Strider showed **`"Strider"`** → the first/top mount won (probe reverted
after). So the engine resolves a same-path VFS entry **first-registered-wins**, by chain order.

**Consequence:** OpenWrath's habit of *prepending* a mod's `add-config` line is **vindicated** — a prepended
OpenWrath mod sits above the community `4KMod`/`Patch103` lines and therefore **wins any asset clash with the 4K
addon or R25 by default**. Load-order control is then simply *where to insert*: prepend to win, append to yield.
(Scope note: this A/B settles **file-level VFS resolution** by chain order. Record-level base *overrides* are a
separate layer — the single-owner `static_mod` overlay, [0017](0017-overlay-mod-overrides-base-gameplay-the-complete-recipe.md).)

## What it means for OpenWrath

1. **Activation is already chain-correct** — no change needed to coexist with 4K / the community patch.
2. **Load-order control** in `mod activate` (choose a mod's position in the chain): now that precedence is known
   (first-wins), this is just *prepend to win, append to yield* — default prepend already wins against 4K/R25.
3. **Loose-file `add-search-path` texture-mod emitter** ([0021](0021-community-mod-texture-geometry-mechanism-recon.md)
   milestone 0) would make OpenWrath texture mods first-class citizens of the exact route the 4K ecosystem rides.
4. **Deploy** (obtaining the actual R25/4K *files*) requires unpacking the NSIS installer — 0021 did this in
   quarantine by decompressing the LZMA blocks with Python stdlib (data read, not execution). The *wiring* is known
   from this finding; only the bytes need extracting, gated on an **in-game acceptance** test.

## UPDATE (2026-12-17, same day): R25n 4K deployed — it IS a `static_mod` overlay, and overlay-level mods ARE mutually exclusive

The user ran the **R25n** installers (4K Edition Standard + All-in-One Map Pack) via Wine against the Steam install,
then verified in-game: the main-menu placeholder resolved to the **"4K ADD ON"** logo, textures/lighting improved,
and R25n maps are present. So the 4K addon now **works** — the earlier "does not work" was purely
**art-not-deployed** (empty `4KTextureMod/`), exactly what the magenta missing-texture placeholder indicated. The
patch also flipped to R25n (`Patch103/config.txt` now loads `R25n*Maps.big`; `102Scripts.big`/`102texturefix.big`
grew); the unreferenced R23z map bigs (~4.6 GB) were then deleted.

Inspecting the now-deployed payload (read-only) **corrects two claims above:**

1. **The R25n 4K addon is a `static_mod` OVERLAY, not loose DDS.** `4KMod/4KTextureMod/data/` holds `Static_mod.bin`
   (**2.0 GB**), `Static.version`/`Static_l.version`/`Worldbuilder.version` = `_mod`, a low-LOD twin, a WorldBuilder
   companion, and **15 replaced compiled `.fxo` object shaders** (`ObjectsNOD/GDI/Alien`, `SelfIllumination`,
   `Tread`, `IonHull`…) — the shaders are the most visible change ("lighting looks better"; texture-res bumps are
   subtle at RTS zoom). This is the **record-overlay route of
   [0017](0017-overlay-mod-overrides-base-gameplay-the-complete-recipe.md)** (which *works* on 1.3 — 0030), **not**
   0021's loose-DDS "Mod 3" (which *fails* on 1.3 — 0029). The R25n generation switched the 4K addon to the overlay
   mechanism. (0021's loose-DDS note stands for what it inspected in quarantine; the *deployed R25n* uses the overlay
   route — flagged on 0021.)

2. **Overlay-level mods ARE mutually exclusive.** `nod-strider.big` also ships `static.version = _mod` + its own
   `static_mod.*` (405 MB). Both the 4K addon and `nod-strider` **claim the same base family**; by 0017 only one
   overlay owns a family, and by this finding's first-wins precedence whichever mounts first provides the family and
   **shadows the other**. Prepend `nod-strider` → lose the 4K overlay; append it → lose the Strider. They **cannot
   both load via plain chaining.** OpenWrath's own `_live_streams` already detects exactly this (it reports a
   `conflict` when two active overlays claim one family).

**Refined coexistence rule — two classes stack differently:**
- **New-content / `add-big` mods** (strings, a self-contained new unit as a separate big, loose `add-search-path`
  textures): coexist freely, **first-in-chain-wins**.
- **Overlay mods** (anything shipping `<family>.version = _mod` + a `<family>_mod` stream — the 4K addon, the patch's
  `102texturefix`, every OpenWrath `build-local`/`package` overlay): **single-owner per family → mutually
  exclusive.** To combine them you must **merge the diffs into one overlay** (0017's planned **multi-mod merger**):
  rebuild the OpenWrath edits with the *other* overlay included in the assembly chain — `assemble_complete_stream.py`
  already fills each asset from the highest-precedence chain source, so one overlay can carry the 4K textures **and**
  the Strider. This is now the active build (see ROADMAP).

## Honesty line

- **Verified:** the live SkuDef chain + every `config.txt` it includes (read directly); which bigs/dirs are actually
  on disk; the coexistence (live-vs-`.openwrath-orig` diff); that the 4K art is absent.
- **Reused, not re-derived:** the loose-DDS / record format mechanism — authority is **0021**.
- **Resolved (in-game A/B, 2026-12-17):** chain asset-precedence is **first-in-chain-wins** (file-level VFS
  resolution; two same-label string tables, the top one won).
- **Verified in-game (R25n install, 2026-12-17):** the 4K addon renders once its art is deployed (menu logo,
  improved shading); R25n maps present. **Read-only payload inspection:** the deployed R25n 4K is a `static_mod`
  overlay (`Static_mod.bin` 2.0 GB + `Static.version=_mod` + replaced `.fxo` shaders), and `nod-strider.big` carries
  the same family — hence the overlay-class mutual exclusivity. **Not asserted:** no engine internals; the shadowing
  is deduced from first-wins VFS precedence (0056) + single-owner-per-family (0017), both separately verified.
