# Setup — OpenWrath on Windows from scratch (via WSL)

This gets you from a **fresh Kane's Wrath install on Windows, no OpenWrath yet** to a working toolchain that can
extract the game's UI art (`openwrath ui-gallery`) and run the rest of the CLI.

OpenWrath is **Linux-native** (no Wine, no Windows build). On Windows it runs inside **WSL** (Windows Subsystem for
Linux). The good news for day-to-day use: **after one setup command in Windows PowerShell, you live entirely in the
Ubuntu terminal** — you do *not* bounce between a Windows app and a Linux app. Your game stays on the Windows drive and
is read straight through `/mnt/c/...`; when you want to *look* at extracted images you pop them into Windows with one
command (`explorer.exe .`). That's the only Windows↔Linux crossing in the normal workflow.

> **Zero-EA, read-only.** OpenWrath ships **no** game content. It reads **your own** legally-owned install, read-only,
> and writes extracted bytes to a **local, git-ignored** scratch dir. Those bytes are EA's — keep them local; never
> commit or redistribute them. The tool and these steps travel; the assets never do.

---

## What you must supply (OpenWrath ships none of it)

| Thing | You have / get it from | Needed for |
|---|---|---|
| **Kane's Wrath** (installed on Windows) | your own copy | reading the streams |
| **KW Mod SDK schemas** (`CnC3Types.xsd` + its `xsd/` includes) | your own licensed **Kane's Wrath Mod SDK** | the decoder walks records by schema — **required** |

The base-stream manifests and (optional) StringHashes are **generated for you** by the CLI from the two inputs above
(steps 5c/5d) — you don't hand-extract them.

---

## 0. Install WSL (the only Windows-side step)

In **Windows PowerShell as Administrator**:

```powershell
wsl --install
```

This installs WSL2 + Ubuntu by default. **Reboot** when it asks, then open **Ubuntu** from the Start menu and create
your Linux username/password. Everything from here on is in that Ubuntu terminal.

> On older Windows, if `wsl --install` isn't recognized, update Windows (10 version 2004+ / 11) or follow Microsoft's
> "manual install" steps, then re-run it.

---

## 1. Install the toolchain prerequisites (in the Ubuntu terminal)

```bash
sudo apt-get update
sudo apt-get install -y git python3 dotnet-sdk-8.0
```

- **.NET SDK 8.0+** builds the compiler/decompiler. If your Ubuntu's feed doesn't carry `dotnet-sdk-8.0`, install it
  from Microsoft's package feed or the official `dotnet-install.sh` — any `dotnet --version` ≥ 8 is fine.
- **Blender is OPTIONAL** — only needed to turn *compressed* (DXT/BC) textures into PNGs. The **menu / UI art is
  uncompressed**, so the gallery converts it with a pure-stdlib path and **no Blender**. Install it (`sudo apt-get
  install -y blender`, or newer from blender.org) only if you also want PNGs of the compressed in-game textures.

Check: `dotnet --version` prints 8.x or newer.

---

## 2. Clone and build OpenWrath

**Clone into the Linux home (`~`), not under `/mnt/c`** — building on the Windows-mounted filesystem is slow.

```bash
cd ~
git clone <the OpenWrath repo URL> cnc-kw-bab
cd cnc-kw-bab/source
dotnet build BinaryAssetBuilder.sln -c Debug -p:Platform=x64
```

`-p:Platform=x64` matters (it enables the unsafe-code build). Outputs land in `Debug/`.

> Newer .NET installed than the target? Prefix with
> `export DOTNET_ROLL_FORWARD=LatestMajor DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1` and rebuild.

---

## 3. Put the `openwrath` CLI on your PATH

```bash
mkdir -p ~/.local/bin
ln -sf ~/cnc-kw-bab/modkit/openwrath ~/.local/bin/openwrath
# ensure ~/.local/bin is on PATH (most Ubuntu shells add it automatically):
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc && source ~/.bashrc
openwrath --help        # should print the command list
```

---

## 4. Find your Windows game + SDK from WSL

Your Windows `C:` drive is `/mnt/c` inside WSL. Locate the two inputs:

- **Game install** (the folder with `CNC3EP1.exe`), e.g.
  `/mnt/c/Program Files (x86)/Steam/steamapps/common/CommandAndConquer3KanesWrath` — yours may differ (EA App /
  disc installs live elsewhere). Find it with, e.g.:
  ```bash
  ls "/mnt/c/Program Files (x86)/"*/**/CNC3EP1.exe 2>/dev/null
  ```
- **Mod SDK schemas** — copy the SDK's `xsd` tree into the repo at `schemas/kw/xsd/` (so `schemas/kw/xsd/CnC3Types.xsd`
  exists), **or** note the full path to your `CnC3Types.xsd` to set as the `schema` config value below. (The SDK can
  stay on the Windows side under `/mnt/c/...`.)

---

## 5. Configure OpenWrath

The config lives at `~/.config/openwrath/config.toml`. The gallery needs exactly four keys resolved:
**`game_install`, `openwrath`, `schema`, `base_manifests`** (`stringhashes` is optional; `sdk`/`mods_dir` are only for
mod authoring, not extraction).

**a. Auto-detect what it can:**
```bash
openwrath init          # guided auto-detect; writes ~/.config/openwrath/config.toml
```
`init` (and the non-interactive `openwrath detect`) discover what they can and write the config, keeping anything you
already set. It will fill in `openwrath` (the repo) and often more; it prints each key as `ok` / `--` (bring-your-own)
/ `!!` (should-have-auto-detected). Whatever it couldn't find, you set by hand next.

**b. Fill in anything it missed — edit the config directly:**
```bash
openwrath show                             # view the current config + which paths resolve
nano ~/.config/openwrath/config.toml       # plain TOML; set the missing paths
```
Make sure `game_install` points at your `/mnt/c/...` game folder, and `schema` at your `CnC3Types.xsd` (only needed
here if you did **not** copy the SDK `xsd` tree into `schemas/kw/xsd/` in step 4).

**c. Generate the base manifests (from your own install):**
```bash
openwrath extract-manifests
```
This pulls + RefPack-decompresses `global_common_2` / `static_common_2` / `global_english_2` manifests out of your
install and sets `base_manifests` for you.

**d. (Optional) Generate StringHashes** — only needed to recover id-strings elsewhere; **not** needed for the gallery:
```bash
openwrath gen-stringhashes
```

---

## 6. Verify the setup

```bash
openwrath show
```
Every path prints `ok`. For the gallery you specifically need these four as `ok`:
`game_install`, `openwrath`, `schema`, `base_manifests`. If one is `MISSING-ON-DISK` or blank, fix that path in the
config and re-run.

---

## 7. Extract the UI images

```bash
openwrath ui-gallery                 # the menu + multiplayer shell streams (the usual target)
openwrath ui-gallery --all           # EVERY UI/apt stream (slower)
openwrath ui-gallery --stream mainmenu   # one or more specific streams
```

It writes a git-ignored local folder containing the byte-exact `.dds` files, `.png` previews, and a labeled,
scrollable **`index.html`** contact sheet, plus an honest coverage report (found / produced / referenced /
skipped-with-reason).

**View it in Windows without leaving the terminal** — open the output folder (or the page) with the Windows GUI:
```bash
cd ~/cnc-kw-bab/blender/tests/fixtures/local/ui-gallery
explorer.exe .            # opens this folder in Windows Explorer
explorer.exe index.html   # opens the contact sheet in your Windows browser
```
(`explorer.exe` is the Windows app launched *from* WSL — no manual OS switching. If you installed `wslu`,
`wslview index.html` does the same.)

For the raw step-by-step mechanism (single textures, the `.apt` layout files), see
[extract-ui-menu-assets.md](extract-ui-menu-assets.md).

---

## Troubleshooting

- **`openwrath: command not found`** — `~/.local/bin` isn't on PATH; re-run step 3's `export`/`source` (or restart the
  terminal).
- **`show` says `game_install` MISSING** — the `/mnt/c/...` path is wrong or quoted badly; paths with spaces need
  quotes. Confirm with `ls "<path>/CNC3EP1.exe"`.
- **`schema` MISSING** — you haven't placed the Mod SDK `CnC3Types.xsd` (step 4); OpenWrath can't decode without it.
- **Build errors about unsafe code** — you dropped `-p:Platform=x64`; rebuild with it.
- **A gallery tile has no PNG, only a `.dds`** — that texture is compressed and Blender wasn't found; the `.dds` is
  still the byte-exact asset (open it directly), or install Blender for the preview.
- **`--all` is slow** — it sweeps every UI/apt stream; stick to the default scope or `--stream` for a quick look.

> **Reminder:** everything the gallery writes is **EA's bytes** — git-ignored and local-only by design. Share the
> guide and the tool, never the extracted files.
