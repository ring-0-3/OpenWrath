# Setup — getting OpenWrath running

**New here? The one thing to know:** OpenWrath ships only code — no game files — so you point it at your own
legally-owned copy of Kane's Wrath and EA's official Mod SDK, and `openwrath setup` wires everything together
for you. If a term on this page is unfamiliar (*base manifests*, *StringHashes*, *schema*…), feel free to skip
past it — `setup` fetches and places all of it automatically; the explanations are here for when you want them.

**Two ways to run it:**

- **Prebuilt (easiest).** Download the self-contained release — **no .NET, no building**. You need only
  **Python ≥ 3.11** and your installed game. Jump to [§1](#1-quick-start--the-openwrath-cli).
- **From source.** Clone and build with the **.NET 8 SDK** — for contributors, or to produce your own binary.
  See [Prerequisites](#2-prerequisites) and [Build](#4-build).

The primary interface is the **`openwrath` CLI** (`modkit/openwrath`): it detects your install, fetches and
verifies the schema, extracts the base manifests, and drives the inspect / mod / Blender / texture flows. The
raw `dotnet`-level compiler/decompiler and the correctness gate sit underneath it, for contributors — see
[Lower level](#6-lower-level--contributor-raw-compile-decompile-and-the-correctness-gate).

> **Windows users:** everything runs under WSL exactly like native Linux. Follow
> **[docs/tutorials/setup-windows-wsl.md](docs/tutorials/setup-windows-wsl.md)** (the .NET SDK / `libicu` /
> python lessons are there) and then come back here.

---

## 1. Quick start — the `openwrath` CLI

New here? The fastest way in needs **no .NET and no building** — just the prebuilt release, **Python ≥ 3.11**,
and your own installed, legally-owned copy of Kane's Wrath.

**Fastest start — the prebuilt release (no .NET, no build).** Download the self-contained bundle from the
project's GitHub **Releases** page, extract it, and run `setup`:

```bash
tar xzf openwrath-1.0.0-linux-x64.tar.gz && cd openwrath-1.0.0-linux-x64
export PATH="$PWD/modkit:$PATH"      # put the CLI on your PATH (or call it as ./modkit/openwrath)
openwrath setup                      # detect your game, fetch EA's schema, extract manifests — zero to ready
openwrath show                       # confirm everything resolved (it flags anything still missing)
```

Then go make something: **[author your first mod](docs/tutorials/author-a-mod-on-wsl.md)**. That's the whole
happy path — the rest of this page is detail you can reach for when you need it.

**From a source checkout (for building / contributing).** If you cloned the repo instead, `openwrath setup`
builds the toolchain first (needs the .NET 8 SDK — see [Prerequisites](#2-prerequisites)), then runs the same
zero-to-ready pass: detect your game, fetch + verify EA's schema, extract the base manifests, generate
StringHashes, install the Blender add-on. Preview it with `--dry-run` (runs nothing, writes no config):

```bash
export PATH="$PWD/modkit:$PATH"      # or call the CLI as ./modkit/openwrath
openwrath setup --dry-run            # show exactly what it will do
openwrath setup                      # zero -> ready  (add --quick to skip the slow StringHashes step)
```

**Or, step by step** — the same actions `setup` runs for you:

```bash
# 1. clone + build the toolchain (see Prerequisites for .NET 8)
cd source && dotnet build BinaryAssetBuilder.sln -c Debug -p:Platform=x64 && cd ..

# 2. put the CLI on your PATH (or call it as ./modkit/openwrath)
export PATH="$PWD/modkit:$PATH"

# 3. detect your game + write the config (interactive; confirms your BYO paths)
openwrath init

# 4. fetch EA's OFFICIAL Mod SDK schema (pinned commit, verified vs inputs.sha256)
openwrath fetch-sdk

# 5. extract + decompress the base-stream manifests from your installed game
openwrath extract-manifests

# 6. see what's resolved (and what's still missing)
openwrath show

# 7. do something: browse the UI art, inspect an asset, or author a mod
openwrath ui-gallery
openwrath inspect GDIMARV
```

`openwrath show` prints the resolved config (`$XDG_CONFIG_HOME/openwrath/config.toml`, typically
`~/.config/openwrath/config.toml`) and flags any missing path. `init` writes that config for you; everything
below is BYO and is recorded there.

> `openwrath init --fetch-sdk` folds step 4 into step 3. Plain `init` never touches the network.

---

## 2. Prerequisites

- **Linux** (or **WSL** on Windows — see the tutorial linked above). No Wine / VM needed.
- **.NET SDK 8.0.** The projects target `net8.0`. If you don't have it from your package manager, the portable
  installer works well:
  ```bash
  curl -sSL https://dot.net/v1/dotnet-install.sh | bash -s -- --channel 8.0
  ```
  On the script-installed runtime you also need **`libicu`** (`sudo apt install libicu-dev` on Debian/Ubuntu),
  or .NET aborts at startup. If your installed .NET *major* is newer than 8 (e.g. .NET 10), run with
  `DOTNET_ROLL_FORWARD=LatestMajor` (shown in [Build](#4-build)) — no downgrade needed.
- **python3 ≥ 3.11.** The `openwrath` CLI is Python and uses `tomllib` (stdlib since 3.11).

Check: `dotnet --version` and `python3 --version`.

---

## 3. Data you must supply (BYO / zero-EA)

These are **EA / Mod-SDK material** — we do not ship them. The CLI pulls them from your own licensed sources
and records the resolved paths in `config.toml`:

| What | How to get it (CLI) | Needed for |
|------|---------------------|------------|
| **XSD schema tree** (`CnC3Types.xsd` + includes) → `schemas/kw/xsd/` | `openwrath fetch-sdk` (EA's official `CnC_Modding_Support`, pinned commit, verified vs `inputs.sha256`) | compile **and** decompile (field shape, enums, refType) |
| **SDK authoring XML** (`KanesWrathXMLFiles/`) | `openwrath fetch-sdk --with-xml` (EA's `Kanes Wrath/Xml/` tree; flagged NOT baseline-verified) | compiling the game's source XML; the round-trip harness |
| **Base-stream manifests** | `openwrath extract-manifests` (decompresses them from your installed game) | resolving cross-stream references (audio/art) |
| **Master `StringHashes.xml`** | `openwrath gen-stringhashes` (compiles your SDK with `-scd` and merges) | recovering module-tag / id strings when decompiling |

`fetch-sdk --from DIR` uses a local clone of EA's repo instead of the network (offline / air-gapped); `--force`
re-fetches over an existing `schemas/kw/xsd/` (re-verified either way).

### Input integrity (verify inputs, not just outputs)

The schema baseline is pinned in the committed **`inputs.sha256`** and enforced by **`tools/verify-inputs.py`**:
`fetch-sdk` verifies what it downloads against it and **refuses on drift**, so a "verified" result can never
silently rest on a mutated schema. The 2 authoring completions EA omits from the shipped schema live in the
tracked **`schemas/kw/overlay/authoring-completions.overlay.xml`** (an owned, tracked addition — never an
in-place edit to the BYO `.xsd`, per invariant 1).

### Manual / env-var fallback

If you'd rather place files by hand (or script the setup), the tools also honor these env vars — the same flow
the CLI automates:

| What | Default location | Override with |
|------|------------------|---------------|
| XSD schema tree | `schemas/kw/xsd/` | `KW_SCHEMA` (path to `CnC3Types.xsd`) |
| SDK asset XML | `~/kw-mod-sdk/KanesWrathXMLFiles` | `KW_DATAROOT` |
| Base-stream manifests | `~/kw-mod-sdk/base-manifests/` | `KW_BASEMANIFESTS` |

`tools/setup.sh` (`--non-interactive` for CI) is the older guided variant: it auto-detects the three inputs
under `$HOME` (and `/mnt/*` on WSL), validates them, and records them in the git-ignored `tools/dev-env.local`.
Source `tools/dev-env.sh` to export the vars into a shell.

> None of the above is required just to **build** the code — only to **run** a compile/decompile/inspect
> against real assets.

---

## 4. Build

```bash
cd source
dotnet build BinaryAssetBuilder.sln -c Debug -p:Platform=x64
# or just the pieces you need:
dotnet build BinaryAssetBuilder/BinaryAssetBuilder.csproj   -c Debug -p:Platform=x64   # compiler
dotnet build bab-decompile/bab-decompile.csproj            -c Debug -p:Platform=x64   # decompiler CLI
```

Outputs land in `source/Debug/` (`BinaryAssetBuilder.dll`, `bab-decompile.dll`, …).

### Prebuilt / self-contained (no .NET needed to run)

Prefer not to install the .NET SDK at all? `tools/build-release.sh [rid] [version]` publishes a
**self-contained** bundle — the compiler + decompiler with the .NET runtime bundled in, so it runs with **no
.NET install** (and, via invariant globalization, no `libicu` either; only Python ≥3.11 to run the CLI). A
prebuilt release is on the project's GitHub **Releases** page. Verify any bundle is byte-exact *and*
self-contained with `tools/verify-release.sh <engine-dir>`. How the binary is generated and reproduced
bit-for-bit: **[docs/release/PROVENANCE.md](docs/release/PROVENANCE.md)**; what it does over the network and on
disk: **[docs/release/SECURITY.md](docs/release/SECURITY.md)**.

If your installed .NET major is newer than the target, prefix runtime commands with:
```bash
export DOTNET_ROLL_FORWARD=LatestMajor DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1
```

---

## 5. The CLI at a glance

Run `openwrath <cmd> -h` for the full flag set. Worked, end-to-end flows live in the tutorials
([extract UI assets](docs/tutorials/extract-ui-menu-assets.md),
[author a mod](docs/tutorials/author-a-mod-on-wsl.md),
[edit a unit texture in Blender](docs/tutorials/edit-a-unit-texture-in-blender.md)).

| Command | What it does |
|---------|--------------|
| `setup` | **zero-to-ready in one command**: build + `init` + `fetch-sdk` + `extract-manifests` + `gen-stringhashes` + `blender install` (preview with `--dry-run`, skip the slow step with `--quick`) |
| `init` | guided setup: detect + confirm BYO paths + write `config.toml` |
| `detect` | auto-discover install / prefix / mods / SDK and write config |
| `show` | print the resolved config and flag missing paths |
| `fetch-sdk` | download + verify EA's official schema into `schemas/kw/xsd/` (`--with-xml`, `--from`, `--force`) |
| `extract-manifests` | extract + decompress the base-stream manifests from the game |
| `gen-stringhashes` | build the master `StringHashes.xml` from your SDK |
| `find` | list assets whose name contains TEXT |
| `inspect` | decompile + print ONE asset from the installed stream |
| `uses` / `trace` | reverse refs to an asset / outgoing reference tree |
| `streams` | list stream families + which stream each engine loads (LIVE) |
| `schema` | per-type schema hashes for a stream + where they DRIFT from our compiler |
| `ui-gallery` | extract UI image records → DDS + PNG + a browsable `index.html` |
| `texture` | edit a shipped unit texture: format-matched DDS + a Texture record override (stated-tier, LOCAL-ONLY) |
| `mod …` | `new` / `add` / `check` / `bake` / `build-local` / `package` / `activate` / `deactivate` / `revert` |
| `blender …` | `install` the add-on · `model` (decode for import) · `view` (decode + launch) |
| `verify` | byte-exact check of an asset against the GAME'S OWN shipped bytes |

---

## 6. Lower level / contributor: raw compile, decompile, and the correctness gate

The CLI above orchestrates the `dotnet`-level tools below. You rarely need them directly, but this is how
reliability is **proven** rather than asserted — read this section if you're contributing.

**Note:** the compiler resolves its input path *relative to the data root* (`-dr`). Pass the source as a
dataroot-relative path (e.g. `GlobalData/Armor.xml`), not an absolute path. Commands below assume `cwd` is
`source/` (so `Debug/…` resolves).

### Compile (authoring XML → binary asset stream)
```bash
dotnet Debug/BinaryAssetBuilder.dll GlobalData/Armor.xml \
  -dr:"$KW_DATAROOT" -od:/tmp/out \
  -sp:"$KW_SCHEMA" \
  -rm:"$KW_BASEMANIFESTS/global_common_2.manifest;$KW_BASEMANIFESTS/static_common_2.manifest;$KW_BASEMANIFESTS/global_english_2.manifest" \
  -sc:false -bc:false
# produces a .manifest + per-asset .asset files under /tmp/out
```

### Decompile (binary asset stream → authoring XML)
```bash
dotnet Debug/bab-decompile.dll decompile /tmp/out/<path>/<name>.manifest \
  --assets /tmp/out/<path>/<name>/assets \
  --schema "$KW_SCHEMA" \
  --rm "$KW_BASEMANIFESTS/global_common_2.manifest;$KW_BASEMANIFESTS/static_common_2.manifest;$KW_BASEMANIFESTS/global_english_2.manifest" \
  --stringhashes /path/to/StringHashes.xml \
  --combined decompiled.xml
# --stringhashes is optional but needed to recover module-tag / id strings (see the roundtrip harness for how
#   the compiler is asked to emit it, via -scd:<cachedir>)
```

### Verify losslessness (the correctness gate)
`tools/roundtrip.sh` compiles a source file, decompiles it, recompiles the decompiled XML, and asserts the
instance/relocation/import bytes are **identical** — per asset, keyed off the manifest. It runs the
`verify-inputs` preflight first and **refuses on a drifted BYO input**:
```bash
export KW_DATAROOT=~/kw-mod-sdk/KanesWrathXMLFiles
export KW_BASEMANIFESTS=~/kw-mod-sdk/base-manifests
export KW_SCHEMA=.../schemas/kw/xsd/CnC3Types.xsd   # or leave default if schemas/ is populated

tools/roundtrip.sh GlobalData/Armor.xml       # -> total=207 byte_exact=207 fail=0 missing=0
tools/roundtrip.sh GlobalData/Weapon.xml      # -> 456/456
tools/roundtrip.sh GDI/Structures/GDIConstructionYard.xml   # -> 1/1 (a GameObject)
```
A type is "byte-exact" only if it prints `fail=0 missing=0`.

### Reproducing our reported results

With the data inputs above in place, the following **closed-loop** round-trips should be byte-exact (our
decompile → recompile reproduces our own compiled bytes):
`GlobalData/Armor.xml` (207), `GlobalData/Locomotor.xml` (79), `GlobalData/AttributeModifier.xml` (78),
`GlobalData/Weapon.xml` (456), and GameObjects such as `GDI/Structures/GDIConstructionYard.xml`,
`GDI/Structures/GDIWallHub.xml`.

The stronger **ground-truth** measure — fidelity to the bytes the game actually ships — uses `--from-binary`
against a decompressed linked stream you supply (the same check `openwrath verify` wraps):
```bash
tools/roundtrip.sh --from-binary /path/to/static_common.manifest \
  --only AlienAssimilatorArmor --stringhashes /path/to/StringHashes.xml
# -> BYTEEXACT  ArmorTemplate:AlienAssimilatorArmor
```
The authoritative per-type fidelity matrix, the exact instances sampled, and the method/date are in
[docs/reference/COVERAGE.md](docs/reference/COVERAGE.md). Broader closed-loop per-type coverage is tracked by the
corpus sweep (`tools/corpus-roundtrip.sh` across the `KanesWrathXMLFiles` tree).
