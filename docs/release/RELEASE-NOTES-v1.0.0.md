# OpenWrath v1.0.0

The first stable release of **OpenWrath** — a native-Linux, open modding toolchain for *Command & Conquer 3:
Kane's Wrath* (the SAGE engine): a **byte-faithful asset compiler**, a **lossless decompiler**, the full
BIG4 / RefPack / stream pipeline, a config-driven `openwrath` CLI, and a Blender add-on. It ships **no EA
content** — you bring your own legally-owned game data and EA's official Mod SDK schema.

Correctness here is a *decidable property, not a promise*: the authority is EA's actual shipped bytes.

## Downloads

| Asset | Platform | Status |
|-------|----------|--------|
| `openwrath-1.0.0-linux-x64.tar.gz` | Linux x64 | **Verified** — byte-exact gate passes, runs with no .NET installed |
| `openwrath-1.0.0-win-x64-unverified.tar.gz` | Windows x64 | ⚠ **Untested** — cross-built on Linux, **not** run through the byte-exact gate; verify on Windows before relying on it |

Both are **self-contained**: the .NET runtime is bundled, so the engine runs with **no .NET install** (the
Linux build needs no `libicu` either). The only prerequisite to run the CLI is **Python ≥ 3.11**.

```
sha256  989e9556e19058418ee313d306d423f11f531b38fd86e84f2937da9e88c400c1  openwrath-1.0.0-linux-x64.tar.gz
sha256  f625b40fbd0af5415fd652397c3d75e47482b5376262eacd77554666f901daf3  openwrath-1.0.0-win-x64-unverified.tar.gz
```

> The **Windows build is provided for convenience and is UNTESTED.** It was produced on Linux and could not
> be run through `tools/verify-release.sh` here (that gate must *execute* the engine). It carries an
> `UNVERIFIED.txt` and a `gate-verified-on-build-host: no` line in `BUILDINFO.txt`. Native Windows is a
> tracked roadmap item; until it is gate-verified, treat this artifact as experimental.

## What's verified (byte-exact vs EA's shipped data)

- **Gameplay data:** of **42 registered asset types, 39 reproduce shipped bytes byte-exact** on sampled
  instances (e.g. `ArmorTemplate` 207/207, `WeaponTemplate` 456/456, `GameObject` including a full
  construction yard). The honest, per-type matrix is in [`docs/reference/COVERAGE.md`](../reference/COVERAGE.md).
- **The W3D art pipeline + particles:** the whole model graph — `W3DMesh`, `W3DAnimation`, `W3DContainer`,
  `W3DHierarchy`, `W3DCollisionBox` — plus `FXParticleSystemTemplate` round-trips byte-exact vs shipped.
- **Textures:** the UI-atlas records and the `Texture` / `OnDemandTexture` records are byte-exact (shipped
  DDS payload passed through verbatim).
- **Blender:** an *unmodified* model round-trips **byte-exact** through import → export → recompile;
  *edited* models/textures are stated-tier ("the game loads + renders it") and are **confirmed in-game** on
  retail 1.3.

Claims are tiered and never conflated: byte-exact where proven, honestly bucketed otherwise — see COVERAGE.

## Getting started

```bash
tar xzf openwrath-1.0.0-linux-x64.tar.gz && cd openwrath-1.0.0-linux-x64
export PATH="$PWD/modkit:$PATH"
openwrath setup        # init + fetch EA's official schema + extract base manifests (no build needed — prebuilt)
openwrath show         # confirm the resolved config
openwrath ui-gallery   # or: openwrath inspect GDIMARV
```

Full setup (and the Windows/WSL path) is in [`SETUP.md`](../../SETUP.md).

## Trust: reproducible build + runtime security profile

OpenWrath tools come with their own proof. The binary is not something you take on faith:

- **How it's built, reproducibly** — exact commands, the KANESWRATH build fact, and how to rebuild it
  bit-for-bit and diff the checksums: [`docs/release/PROVENANCE.md`](PROVENANCE.md).
- **What it does over the network and on disk** — the engine makes **zero** outbound connections; the only
  network path in the whole toolchain is `openwrath fetch-sdk` (an explicit `git clone` of EA's *public*
  modding repo, pinned + verified). Audit it yourself: [`docs/release/SECURITY.md`](SECURITY.md).
- **Regenerate the profile from a live trace** (redacted, publishable): `tools/audit-runtime.sh --with-fetch`.

## Credits & license

MIT licensed. OpenWrath is a fork of [Qibbi/BinaryAssetBuilder](https://github.com/Qibbi/BinaryAssetBuilder)
(MIT, © 2020 Jana Mohn) — the compiler is their work; the Linux port and the decompiler are ours. Built with
**AI assistance, stated plainly**, and backed by the byte-exact suite so correctness is verified mechanically
rather than trusted. Command & Conquer and Kane's Wrath are trademarks of Electronic Arts Inc.; OpenWrath is
an independent project, not affiliated with or endorsed by EA.
