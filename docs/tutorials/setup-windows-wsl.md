# Setup — OpenWrath on Windows (via WSL)

OpenWrath is **Linux-native**, and on Windows it runs inside **WSL** (Windows Subsystem for Linux). Don't let
that scare you off: after a one-time WSL install you live entirely in the Ubuntu terminal — you don't bounce
between apps. Your game stays on the Windows drive and OpenWrath reads it straight through `/mnt/c/...`; when you
want to *look* at extracted images, one command (`explorer.exe .`) opens them in Windows.

This page has a **quick path** (the easy way — a prebuilt binary, no .NET, no compiling) and, below it,
collapsible **reference** sections (building from source, Blender, troubleshooting, the field-by-field appendix)
for when you want them. Start at the top; dip into reference only if you need it.

> **Zero-EA, read-only.** OpenWrath ships **no** game content. It reads **your own** legally-owned install,
> read-only, and writes extracted bytes to a **local, git-ignored** scratch dir. Those bytes are EA's — keep them
> local; never commit or redistribute them. The tool and these steps travel; the assets never do.

---

## The quick path — from a fresh Windows to the game's art

You need **Windows 10 or 11** and your **own installed copy of Kane's Wrath**. Six short steps, no .NET, no build.

### 1. Install WSL + Ubuntu  (one time, in **Windows PowerShell as Administrator**)

```powershell
wsl --install -d Ubuntu
```

**Reboot** if it asks, then open **Ubuntu** from the Start menu and create a Linux username + password. Everything
from here on is typed in that Ubuntu terminal.

<details><summary>If <code>wsl --install</code> seemed to do nothing (click)</summary>

Plain `wsl --install` installs Ubuntu **only if WSL isn't already present**. If your machine already has WSL
(common on Windows 11), it just prints help and installs **no distro** — which is why we pass `-d Ubuntu` to
install it explicitly either way. List available distros with `wsl -l -o`; if a download hangs at 0.0%, use
`wsl --install --web-download -d Ubuntu`. On older Windows, update to Windows 10 (2004+) or 11 first. Confirm with
`wsl -l -v` — it should list **Ubuntu**, VERSION **2**.
</details>

### 2. Install the few things the CLI needs

```bash
sudo apt-get update
sudo apt-get install -y python3 git wget
python3 --version        # need 3.11+ (the current Ubuntu ships 3.12 — you're already fine)
```

That's **all** — no .NET SDK, no compilers. The prebuilt OpenWrath binary bundles its own runtime.

### 3. Download the prebuilt OpenWrath release

Grab the latest **`openwrath-<version>-linux-x64.tar.gz`** from the project's GitHub **Releases** page — use the
**linux-x64** build (WSL *is* Linux). Then, in the Ubuntu terminal:

```bash
cd ~
wget <paste-the-release-download-URL>      # right-click the asset on the Releases page → Copy link
tar xzf openwrath-*-linux-x64.tar.gz
cd openwrath-*-linux-x64
export PATH="$PWD/modkit:$PATH"            # put the CLI on your PATH for this terminal
openwrath --help                           # should print the command list
```

> Prefer to download it in Windows? It then lives at `/mnt/c/Users/<you>/Downloads/` — `cd` there in WSL and run
> the same `tar`/`cd`/`export` lines.
> To keep the CLI on PATH in every new terminal: `echo 'export PATH="'"$PWD"'/modkit:$PATH"' >> ~/.bashrc`

### 4. Set it up — one command

```bash
openwrath setup --quick
```

This detects your game on the Windows drive, fetches EA's **official** schema (a one-time download, verified
against a pinned baseline), and extracts the base data from your own install. `--quick` skips the slow optional
StringHashes step you don't need for extraction. (If it mentions Blender isn't installed, that's fine — Blender is
an optional extra, covered in the reference below.)

### 5. Check that everything resolved

```bash
openwrath show
```

You want these **four** as `ok`: `game_install`, `openwrath`, `schema`, `base_manifests`. Everything else can stay
blank — the rest is only for mod authoring. (Stuck on one? Jump to the **Troubleshooting** section below.)

### 6. Extract the game's UI art — and view it in Windows

```bash
openwrath ui-gallery         # the menu + multiplayer art (the usual target)
explorer.exe .               # opens the output folder in Windows Explorer
```

`ui-gallery` writes the byte-exact `.dds` files, `.png` previews, and a scrollable **`index.html`** contact sheet.
`explorer.exe` is the Windows app launched *from* WSL — no manual OS switching (`explorer.exe index.html` opens the
contact sheet in your Windows browser).

**That's the whole happy path.** Ready to make something? → **[Author your first mod](author-a-mod-on-wsl.md)**.

---

## Reference — open what you need

<details>
<summary><b>What you must supply (OpenWrath ships none of it)</b></summary>

| Thing | You get it from | Needed for |
|---|---|---|
| **Kane's Wrath** (installed on Windows) | your own copy | reading the streams |
| **KW Mod SDK schemas** (`CnC3Types.xsd` + its `xsd/` includes) | EA's official repo, fetched for you by `openwrath fetch-sdk` | the decoder walks records by schema — **required** |

**Where the schema comes from.** EA published their own modding support (schemas, XML, shaders, map source) on
their official GitHub: **https://github.com/electronicarts/CnC_Modding_Support** → the **`Kanes Wrath/`** folder
(GPL v3, archived for preservation). **You don't download it by hand** — `openwrath setup` / `openwrath fetch-sdk`
pulls `Kanes Wrath/Schemas/` at a **pinned commit**, places it in `schemas/kw/xsd/`, and **verifies it against
OpenWrath's baseline** (`inputs.sha256`), refusing if a byte drifts.

> ⚠ **KW, not Tiberium Wars.** They're different games on the same SAGE engine and their schemas differ; `fetch-sdk`
> pins EA's **Kanes Wrath** schema so you can't silently get the wrong one. The 2 authorable elements EA's published
> schema omits are supplied by OpenWrath's own tracked `schemas/kw/overlay/`, applied automatically at schema-load.

The base-stream manifests (and optional StringHashes) are **generated for you** by the CLI from your install — you
don't hand-extract them.
</details>

<details>
<summary><b>Build from source instead (for contributors, or to build your own binary)</b></summary>

*(This from-source flow is the one validated end-to-end on real **Windows 11 WSL**.)* If you'd rather build
OpenWrath yourself than use the prebuilt release, do steps 1–2 of the quick path (WSL + `git`/`python3`), then:

**a. .NET SDK 8.** Your Ubuntu's feed may not carry `dotnet-sdk-8.0`. The reliable, version-pinned way is
Microsoft's official install script (it matches OpenWrath's `net8.0` target):
```bash
wget https://dot.net/v1/dotnet-install.sh -O /tmp/dotnet-install.sh
bash /tmp/dotnet-install.sh --channel 8.0
echo 'export PATH="$HOME/.dotnet:$PATH"' >> ~/.bashrc && source ~/.bashrc
```
> If `sudo apt-get install -y dotnet-sdk-8.0` works on your Ubuntu, that's fine too and pulls ICU automatically
> (skip step b). A newer SDK (≈.NET 10) also works if you add `export DOTNET_ROLL_FORWARD=LatestMajor`.

**b. ICU (required for the script-installed .NET).** The install script drops only binaries — no system deps — so a
minimal WSL Ubuntu lacks ICU and .NET aborts with *"Couldn't find a valid ICU package…"*:
```bash
sudo apt-get install -y libicu-dev
dotnet --version         # should now print 8.x cleanly
```

**c. Clone and build** (into the Linux home `~`, **not** under `/mnt/c` — building on the Windows mount is slow):
```bash
cd ~
git clone https://github.com/ring-0-3/OpenWrath.git cnc-kw-bab
cd cnc-kw-bab/source
dotnet build BinaryAssetBuilder.sln -c Debug -p:Platform=x64
```
`-p:Platform=x64` matters (it enables the unsafe-code build). Outputs land in `Debug/`.

**d. Put the CLI on PATH:**
```bash
mkdir -p ~/.local/bin
ln -sf ~/cnc-kw-bab/modkit/openwrath ~/.local/bin/openwrath
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc && source ~/.bashrc
openwrath --help
```

Then continue from **step 4** of the quick path (`openwrath setup`). `setup` sees your from-source build and skips
the build step automatically.
</details>

<details>
<summary><b>Get the schema offline / by hand, or also fetch the compile XML</b></summary>

**Also want to compile** (not just extract/view)? Add EA's authoring XML tree:
```bash
openwrath fetch-sdk --with-xml      # also fetches Kanes Wrath/Xml/ -> schemas/kw/xml/, sets `sdk`
```
(`--with-xml` is honestly flagged as **not** baseline-verified — the XML tree has no pinned baseline yet.)

**Offline / air-gapped**, or already have the SDK unzipped on Windows? Point `fetch-sdk` at the local copy — it
still places + verifies, just without downloading:
```bash
openwrath fetch-sdk --from "/mnt/c/kw-mod-sdk"   # a dir containing 'Kanes Wrath/Schemas/' (or the Schemas dir itself)
```
Fully by hand (last resort), then set `schema` in your config:
```bash
mkdir -p ~/cnc-kw-bab/schemas/kw/xsd
find /mnt/c/kw-mod-sdk -iname CnC3Types.xsd 2>/dev/null          # locate the schema in your unzipped SDK
cp -r "/mnt/c/kw-mod-sdk/<path-to>/xsd/." ~/cnc-kw-bab/schemas/kw/xsd/
ls ~/cnc-kw-bab/schemas/kw/xsd/CnC3Types.xsd                     # must exist
```
(Verify a hand-placed tree with `python3 tools/verify-inputs.py --root schema`.)

**Finding your game yourself.** Your Windows `C:` is `/mnt/c` in WSL; the game folder holds `CNC3EP1.exe`:
```bash
ls "/mnt/c/Program Files (x86)/"*/**/CNC3EP1.exe 2>/dev/null
```
Set it as `game_install` in `~/.config/openwrath/config.toml` (or let `openwrath init` find it).
</details>

<details>
<summary><b>Blender on WSL (optional — compressed-texture PNGs + the model add-on)</b></summary>

Blender powers two optional things: the **DXT/BC → PNG** decode the gallery uses for *compressed* textures (the
menu/UI art is uncompressed, so the gallery needs no Blender for it), and the **OpenWrath model add-on**
(import/export models, the viewer, the mesh/texture edit → in-game loop).

**Install (the reliable route on WSL — the blender.org tarball; no snapd/systemd):**
```bash
cd ~
wget https://download.blender.org/release/Blender5.3/blender-5.3.0-linux-x64.tar.xz   # match the current version at blender.org/download
tar -xf blender-5.3.0-linux-x64.tar.xz
echo 'export PATH="$HOME/blender-5.3.0-linux-x64:$PATH"' >> ~/.bashrc && source ~/.bashrc
# a minimal WSL Ubuntu lacks the X11/GL libs the tarball links (needed even for --background):
sudo apt-get install -y libsm6 libxext6 libxrender1 libxfixes3 libxxf86vm1 libxi6 libxkbcommon0 libgl1 libglu1-mesa libglib2.0-0
blender --version          # must print the version cleanly before installing the add-on
# still "error while loading shared libraries: libFoo.so.N"? list the gaps:  ldd "$(command -v blender)" | grep 'not found'
# alternative: sudo apt install blender   (older build, headless-fine)
# AVOID `snap install blender` on WSL: snapd is flaky under WSL — the snap can report "installed" yet fail to mount.
```

**Install the add-on — one command (no "launch Blender once" first):**
```bash
openwrath blender install
```
This asks the `blender` binary where its add-ons dir is (correct for snap/flatpak/tarball/apt), symlinks the add-on
in, and **verifies it imports + enables in a headless Blender** (`OWADDON_OK`). Once installed it's auto-enabled:
**File > Import > OpenWrath Model (.xml)**.

**Headless vs GUI on WSL:**
- **Headless** (`blender --background`): the gallery's DXT→PNG decode, the add-on load check, and all the model/mesh
  gates. **Works on any WSL**, terminal-only included — verified here.
- **Interactive GUI** (the Blender window — viewer, hands-on editing) needs **WSLg**, built into Windows 11 and
  recent Windows 10. Whether the window opens is a property of *your Windows*, not OpenWrath. If `blender` errors
  about a display/X connection, update Windows or install an X server; the headless paths don't need any of this.

> **If you insist on snap (not recommended on WSL):** use `--classic` — a classic snap keeps the add-on symlink
> readable (live edits). A strict snap / flatpak is sandboxed; `openwrath blender install` then **copies** the
> add-on in instead (re-run it after editing the add-on to refresh).
</details>

<details>
<summary><b>Troubleshooting</b></summary>

- **`openwrath: command not found`** — the CLI isn't on PATH; re-run the `export PATH=…/modkit:$PATH` line (quick
  path step 3) or step d of the from-source build (or restart the terminal).
- **`show` says `game_install` MISSING** — the `/mnt/c/...` path is wrong or quoted badly; paths with spaces need
  quotes. Confirm with `ls "<path>/CNC3EP1.exe"`.
- **`schema` MISSING** — run `openwrath fetch-sdk`; it fetches EA's official `CnC3Types.xsd`, places it, and sets
  the config. OpenWrath can't decode without it. (Offline? `openwrath fetch-sdk --from <local-sdk>`.)
- **`fetch-sdk` says "DRIFT … refusing"** — the downloaded schema didn't match OpenWrath's pinned baseline (wrong
  commit/repo, or a corrupted download). The files were placed but not trusted; re-run `fetch-sdk` (optionally
  `--force`). Don't work around it — a drifted schema means a wrong/incomplete decode.
- **`Couldn't find a valid ICU package installed on the system`** (from-source builds, running `dotnet`) — the
  script-installed .NET didn't pull system deps; `sudo apt-get install -y libicu-dev`. (The *prebuilt* binary needs
  no ICU.) Last-resort fallback without ICU: `export DOTNET_SYSTEM_GLOBALIZATION_INVARIANT=1`.
- **`dotnet: command not found` after the script install** — `~/.dotnet` isn't on PATH; re-run the from-source
  step a `export`/`source` (or restart the terminal).
- **`python3` is older than 3.11** — the CLI needs `tomllib` (3.11+); use the current `wsl --install` Ubuntu (ships
  3.12) or install a newer Python.
- **Build errors about unsafe code** (from source) — you dropped `-p:Platform=x64`; rebuild with it.
- **A gallery tile has no PNG, only a `.dds`** — that texture is compressed and Blender wasn't found; the `.dds` is
  still the byte-exact asset (open it directly), or install Blender for the preview.
- **`openwrath blender install` fails "the add-on did NOT load in headless Blender"** — a strict-confined Blender
  (snap strict / flatpak) that can't read the symlinked repo and couldn't be served by the copy fallback. Use the
  **classic** snap (`sudo snap install blender --classic`) or the blender.org tarball, then re-run.
- **`openwrath blender install` says 'blender' is not on PATH** — install Blender (above) so the command can ask it
  for its add-ons dir.
- **`blender` errors `cannot find installed snap "blender" … missing file …/meta/snap.yaml`** — the snap
  "installed" but snapd never mounted it (unreliable on WSL). `sudo snap remove blender`, then use the tarball.
- **`blender: error while loading shared libraries: libSM.so.6` (or another `lib*.so`)** — the tarball Blender needs
  X11/GL libs a minimal WSL Ubuntu lacks. Install them:
  `sudo apt-get install -y libsm6 libxext6 libxrender1 libxfixes3 libxxf86vm1 libxi6 libxkbcommon0 libgl1 libglu1-mesa libglib2.0-0`.
  Still missing one? `ldd "$(command -v blender)" | grep 'not found'` lists every gap.
- **`--all` is slow** — it sweeps every UI/apt stream; stick to the default scope or `--stream` for a quick look.
- **`init` seems to hang on "bring-your-own"** — an older build crawled `/mnt/c` over the slow WSL mount. Fixed:
  `git pull` + rebuild (from-source), or use the prebuilt release. You can also skip `init` and run `fetch-sdk` +
  `extract-manifests` directly.
- **`mod build-local`/`mod bake` says "0 local assets" with the `fetch-sdk --with-xml` tree** — a **stale**
  `BinaryAssetBuilder` build predating the case-insensitive `<Include>` fix (finding 0042). The command now says so
  out loud. Fix: rebuild the compiler, or use the prebuilt release.
- **`mods_dir` MISSING (no Mods folder yet)** — a fresh user has no `Mods\` dir. `openwrath detect` prints the exact
  path to create (it checks plain **and** OneDrive-redirected `Documents`); `mkdir -p "<that path>"` and re-run.
- **An activated mod doesn't load in-game (Windows)** — check the `add-config` line activate wrote into the master
  SkuDef (`openwrath show` → `install_skudef`). It must name your **real** user's Documents
  (`C:\Users\<you>\...` or `…\OneDrive\Documents\…`), not `C:\users\steamuser\...`. Full flow:
  [Author a mod on Windows (via WSL)](author-a-mod-on-wsl.md).
</details>

<details>
<summary><b>Appendix — every <code>openwrath show</code> field, and how to make it green</b></summary>

`openwrath show` lists **11** fields. For *extraction* you only need the four from quick-path step 5; the rest are
for *mod authoring*. **One field (`prefix`) is Linux-Proton-only and stays blank on native Windows by design** — so
a fully-set WSL box is **10/11 green**, and that's correct.

| Field | Kind | Needed for | How to make it `ok` on WSL (native Windows) |
|---|---|---|---|
| `steam_root` | auto | context | Auto-detected for a Steam install. EA App / disc install: may stay blank — not required. |
| `game_install` | auto | **extraction + authoring** | `openwrath init` detects it; otherwise set the `/mnt/c/...` folder with `CNC3EP1.exe`. |
| `prefix` | auto | — | **Leave blank — not applicable.** It's the Linux Steam/Proton Wine prefix; a native-Windows game has none. |
| `mods_dir` | auto | **authoring** | `mkdir -p "/mnt/c/Users/<WindowsUser>/Documents/Command & Conquer 3 Kane's Wrath/Mods"` (or your OneDrive Documents), then re-run `openwrath detect`. |
| `install_skudef` | auto | context | Auto-detected (e.g. `CNC3EP1_english_1.3.SkuDef`). |
| `openwrath` | auto | **everything** | Auto — the release dir or repo you ran from. |
| `projects_dir` | managed | **authoring** | Has a default; shows `MISSING-ON-DISK` until it exists. `mkdir -p ~/OpenWrath/projects`. |
| `sdk` | byo | **compiling** | `openwrath fetch-sdk --with-xml`. |
| `base_manifests` | byo | **extraction + authoring** | `openwrath extract-manifests`. |
| `schema` | byo | **extraction + authoring** | `openwrath fetch-sdk`. |
| `stringhashes` | byo | authoring (id recovery) | `openwrath gen-stringhashes` (needs `sdk` + `base_manifests` first). |

**Fully-green WSL sequence** (everything except `prefix`, for full mod authoring). Replace `<WindowsUser>`:
```bash
openwrath init                  # steam_root, game_install, install_skudef, openwrath (+ mods_dir if it exists)
openwrath fetch-sdk --with-xml  # schema + sdk
openwrath extract-manifests     # base_manifests
openwrath gen-stringhashes      # stringhashes
mkdir -p "/mnt/c/Users/<WindowsUser>/Documents/Command & Conquer 3 Kane's Wrath/Mods"   # mods_dir
mkdir -p ~/OpenWrath/projects   # projects_dir
openwrath detect                # re-detect mods_dir now that the folder exists
openwrath show                  # all ok EXCEPT prefix (blank = correct on native Windows)
```
On a native-Windows (WSL) setup, **10 of 11 fields go green**; `prefix` is intentionally blank.
</details>

---

> **Reminder:** everything the gallery writes is **EA's bytes** — git-ignored and local-only by design. Share the
> guide and the tool, never the extracted files.
