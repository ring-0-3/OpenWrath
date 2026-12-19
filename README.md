<p align="center">
  <img src="docs/assets/banner.png" alt="OpenWrath — native-Linux Kane's Wrath modding, byte-exact and proven in-game" width="100%">
</p>

# OpenWrath

**Mod *Command & Conquer 3: Kane's Wrath* on Linux — natively, with tools that prove they're correct.**

![License: MIT](https://img.shields.io/badge/License-MIT-green)
![Platform: Linux | WSL](https://img.shields.io/badge/Platform-Linux%20%7C%20WSL-blue)
![Runtime: no .NET needed](https://img.shields.io/badge/Prebuilt-no%20.NET%20needed-informational)
![Correctness: byte-exact vs EA](https://img.shields.io/badge/Correctness-byte--exact%20vs%20EA-brightgreen)

OpenWrath is an open toolchain for modding *Kane's Wrath* (the SAGE engine) on Linux: a byte-faithful asset
**compiler**, a lossless **decompiler**, the archive/stream tools, a config-driven `openwrath` CLI, and a
Blender add-on. **No Wine, no Windows VM** — and Windows users run the exact same toolchain under WSL. It ships
**no game content**; you bring your own legally-owned copy of the game and EA's official Mod SDK.

The goal is to make working with Kane's Wrath's data **open, native, reproducible, and learnable** — tools that
come with their own proof that they work.

## Get started in a minute

No .NET and no building required — grab the prebuilt release, point it at your game, and go. All you need is
**Python ≥ 3.11** and your own installed copy of Kane's Wrath.

```bash
# download the self-contained release from the GitHub Releases page, then:
tar xzf openwrath-1.0.0-linux-x64.tar.gz && cd openwrath-1.0.0-linux-x64
export PATH="$PWD/modkit:$PATH"
openwrath setup          # detects your game, fetches EA's schema, extracts manifests — zero to ready
openwrath show           # confirm everything resolved
```

→ **[Make your first mod](docs/tutorials/author-a-mod-on-wsl.md)** · prefer to build from source, or on
Windows? Full setup is in **[SETUP.md](SETUP.md)** (and the **[Windows/WSL guide](docs/tutorials/setup-windows-wsl.md)**).

## What you can do

- **Compile & decompile** SAGE asset streams losslessly — authoring XML ⇄ the game's binary format.
- **Browse the game's art** — `openwrath ui-gallery` pulls the UI/menu images out to a browsable contact sheet.
- **Edit models & textures in Blender** and get them into the game — a Blender-painted skin or an edited mesh,
  confirmed in-game on retail 1.3.
- **Make loadable mods** that override base gameplay, built and installed locally with `openwrath mod`.
- **Trust what you run** — a prebuilt binary that needs no .NET, with a reproducible build and a published
  security profile (the engine makes no network connections).

## What's here

| Piece | What it does |
|-------|--------------|
| **`BinaryAssetBuilder`** (compiler) | authoring XML → compiled SAGE asset streams, byte-faithful to EA's output. A Linux port of [Qibbi/BinaryAssetBuilder](https://github.com/Qibbi/BinaryAssetBuilder). |
| **`bab-decompile`** (decompiler) | compiled asset streams → authoring XML. The structural *inverse* of the compiler, so its output recompiles **byte-identically**. |
| **`pytools/`** | BIG4 archive pack/extract, RefPack (de)compression, and stream/manifest inspect + splice utilities — the rest of the mod pipeline. |
| **`modkit/`** | `openwrath` — a config-driven CLI that drives the whole pipeline: set up (`detect`/`init`, `fetch-sdk`, `extract-manifests`), explore (`trace`/`uses`, `ui-gallery`), author (`mod new`/`add`/`check`), build & install (`mod bake`/`build-local`/`package`), toggle (`mod activate`/`deactivate`), and **edit unit textures** (`texture override`/`encode`). Ships no game data. |
| **`blender/`** | A Blender add-on — a *thin front-end to the CLI* (no forked format logic). Import a shipped W3D model, see its real textures, edit it, and **export it back byte-exact** (unmodified) or stated-tier (edited). `openwrath blender install` / `model` / `view`. |
| **`tools/`** | `roundtrip.sh` / `corpus-roundtrip.sh` (the correctness gate), the Blender byte-exact gates, `verify-inputs.py` (input-integrity preflight), and the release tooling — `build-release.sh` (self-contained prebuilt build), `verify-release.sh` (byte-exact + no-.NET gate), `audit-runtime.sh` (redacted runtime security profile). |

## Reliability is measured, not claimed

Correctness here is a **decidable property, not a promise.** The authority is EA's actual shipped bytes: a change
is correct *only if* the asset round-trips **byte-exact** against the game's own data (`tools/roundtrip.sh`).
OpenWrath reproduces shipped bytes for the gameplay data types **and** the whole W3D art pipeline + particles +
textures — and where it *can't* be exact (brand-new content, EA's lossy compressors), it says so plainly rather
than pretend. Claims are tiered and never conflated: byte-exact where proven, honestly bucketed otherwise.

<details>
<summary><b>The numbers — sampled, honestly bucketed (click to expand)</b></summary>

`tools/roundtrip.sh` has two modes, and the project is careful not to conflate them:

- **Closed-loop (lossless):** decompile an asset, recompile it, and assert the bytes are **identical** to what
  our compiler produced. Proves the decompiler is a faithful inverse of the compiler. Verified e.g.
  **ArmorTemplate** 207/207 · **WeaponTemplate** 456/456 · **LocomotorTemplate** · **AttributeModifier** · and
  **GameObjects** including a full construction yard (`GDIConstructionYard`), the asset class other tools choke on.
- **Ground-truth (byte-exact vs EA):** decompile a *shipped* stream, recompile, and byte-compare to the bytes the
  **game itself ships** (`tools/roundtrip.sh --from-binary`). This is the stronger claim. As of 2026-11-25, of
  the **42 registered asset types, 39 reproduce shipped bytes byte-exact** on sampled instances; **GameObject is
  40/50 (80%)**, with the residual fully characterized as `StringHashes`-table coverage — not a model defect
  (feeding the missing module-id tags makes those byte-exact too); Environment is structurally exact with one
  known-lossy reference; one type (Road) has no instances in the sampled streams to measure. The honest, per-type
  matrix — with the exact instances sampled — is in **[docs/reference/COVERAGE.md](docs/reference/COVERAGE.md)**.

Beyond the gameplay data types, the **art / content pipeline** reproduces the whole **W3D model graph** byte-exact
vs shipped bytes — **`W3DAnimation`** (seed-7 **125/125**, every channel codec), **`W3DMesh`** (**300/300**), and
the connective tissue **`W3DContainer` / `W3DHierarchy` / `W3DCollisionBox`** (**150/150** each) — plus
**particles** (**`FXParticleSystemTemplate`**, **150/150** + all 35 null-module edge cases) and the
**texture-pillar** records: the UI atlases (**`PackedTextureImage`** / **`OnDemandTextureImage`**, whole-stream
**870/870** and **123/123**) and the texture records themselves (**`Texture`** / **`OnDemandTexture`**, whole-stream
**1575/1575** and **123/123** — the shipped DDS payload passed through verbatim). Where an asset ships in a lossy
*compiled* form (animation's time-coded / adaptive-delta channels, the mesh's packed vertex buffer, a texture's
DXT-compressed DDS), OpenWrath **passes those bytes through** in their shipped form rather than re-encoding
— byte-exact where a re-encoder never could be. (Sample-verified against shipped `static_common`, honestly
bucketed — see COVERAGE.)

Because those texture records round-trip, you can also just **pull the game's UI art out to look at it**:
`openwrath ui-gallery` decompiles the menu / multiplayer streams' image records to DDS + PNG and emits a browsable
`index.html` contact sheet — no game running, no EA bytes redistributed. See the
**[extract-UI-assets tutorial](docs/tutorials/extract-ui-menu-assets.md)**.

**You can edit models and textures in Blender — reaching the game, with the oracle kept honest.** The add-on
imports a shipped W3D model with its real textures and **exports it back**. The claim is tiered: an *unmodified*
model round-trips **byte-exact** (proven by `tools/blender-roundtrip-gate.sh`; the packer itself is validated by
`tools/mesh-repack-gate.sh`), while an *edited* model or texture is **stated-tier** ("the game loads + renders it")
— new pixels/geometry have no shipped bytes to be exact against, so they are never reported byte-exact. Both an
edited **texture** and edited **geometry** reach retail 1.3 and are confirmed in-game (team-colour intact, no
crash), delivered as a `Texture` / `W3DMesh` **record overlay** — EA's own method (findings
[0031](docs/findings/0031-convenient-texture-edit-to-in-game-loop.md) /
[0034](docs/findings/0034-mesh-edit-to-in-game-proven-stated-tier.md)). See the
**[edit-a-unit-texture tutorial](docs/tutorials/edit-a-unit-texture-in-blender.md)**.

**Inputs are verified too, not just outputs.** A committable `inputs.sha256` baseline + a `verify-inputs`
preflight make the round-trip gate **refuse to run on a drifted bring-your-own input**, so a "verified" result can
never silently rest on a mutated schema or stream. The frontier now is **new-content authoring** and **wider
per-type coverage** — see **[ROADMAP.md](ROADMAP.md)**.
</details>

## License, attribution, and provenance

MIT licensed. **OpenWrath is a fork of [Qibbi/BinaryAssetBuilder](https://github.com/Qibbi/BinaryAssetBuilder)
(MIT, © 2020 Jana Mohn)** — the upstream `LICENSE` is retained in full; the compiler is their work, the Linux
port and the decompiler are ours. It contains **no EA game assets or SDK schemas**; those are interoperability
targets you bring yourself.

This toolchain was built with **AI assistance**, stated plainly — and backed by the byte-exact test suite above
so correctness is verified mechanically rather than taken on trust. Audits, scrutiny, and contributions are
welcome. Full details in **[NOTICE.md](NOTICE.md)**.

**Prebuilt, reproducible, and inspectable.** The toolchain can be built as a **self-contained binary that runs
with no .NET install** (`tools/build-release.sh`). How that binary is generated — and how to reproduce it
bit-for-bit and diff the checksums — is in **[docs/release/PROVENANCE.md](docs/release/PROVENANCE.md)**. What it
does over the network and on disk (the engine makes **no** outbound connections; the one network path is
`fetch-sdk`'s `git clone` of EA's public repo) is laid out, with commands you can run yourself, in
**[docs/release/SECURITY.md](docs/release/SECURITY.md)** — and `tools/audit-runtime.sh` regenerates that profile
from a live, redacted trace.

**Interoperability & third-party mods.** OpenWrath studies file *formats* to build compatible tooling — the
reverse-engineering-for-interoperability that every format tool and emulator relies on. Where it learns from
community work (texture add-ons, new-unit mods, FX patches), it takes the **mechanism**, verified independently,
and reimplements it in its own code — **never** another project's content or bytes, which stay their authors'.
OpenWrath ships **no EA and no third-party mod content**; you bring your own legally-owned game data and any mods
you legally have. Mechanisms learned from community mods are credited. This is a description of the project's
posture, not legal advice — respect the game's EULA and the licenses of any mods you work with.

Command & Conquer and Kane's Wrath are trademarks of Electronic Arts Inc. OpenWrath is an independent,
fan-made interoperability project — not affiliated with, endorsed by, or sponsored by EA. Game and engine
names are used nominatively, only to describe what the tools interoperate with.
