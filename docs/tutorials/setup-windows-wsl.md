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
| **KW Mod SDK schemas** (`CnC3Types.xsd` + its `xsd/` includes) | the **Kane's Wrath Mod SDK** (see below) | the decoder walks records by schema — **required** |

**Where the KW Mod SDK comes from — and how you get it.** EA published their own modding support (schemas, XML asset
tree, shaders, map source) on their **official GitHub**:

> **https://github.com/electronicarts/CnC_Modding_Support** → the **`Kanes Wrath/`** folder (GPL v3, archived for
> preservation).

**You do not have to download or copy this by hand.** After you build OpenWrath (steps 1–3), **one command** fetches
the schema from EA's official repo, places it where the decoder expects it, and **verifies it against OpenWrath's
pinned baseline**:

```bash
openwrath fetch-sdk          # fetch EA-official Kanes Wrath/Schemas/ -> schemas/kw/xsd/ -> verify
```

That's step 4 below. (The manual download/copy is kept only as an **offline fallback**.) What the fetch covers:
- `Kanes Wrath/Schemas/` — the `.xsd` tree (**contains `CnC3Types.xsd`**) → `schemas/kw/xsd/`. **This is the default
  fetch**, and all you need for extraction / `ui-gallery`.
- `Kanes Wrath/Xml/` — the authoring XML tree (the `sdk` path, only if you also want to **compile**) → `openwrath
  fetch-sdk --with-xml`.

> ⚠ **KW, not Tiberium Wars.** They are different games on the same SAGE engine and their schemas **differ** — KW's
> `CnC3Types.xsd` is not TW's (finding 0020's TW-vs-KW trap). `fetch-sdk` pins EA's **Kanes Wrath** schema and refuses
> if the fetched bytes don't match the baseline, so you can't silently get the wrong one.
>
> *(Community repackages exist too — e.g. "KanesWrath-MODSDK-2020", or WrathEd on ModDB — same KW assets; but EA's own
> repo is the authoritative source `fetch-sdk` uses. The 2 authorable elements EA's published schema happens to omit
> are supplied by OpenWrath's own tracked `schemas/kw/overlay/`, applied automatically at schema-load.)*

The base-stream manifests and (optional) StringHashes are **generated for you** by the CLI from the inputs above
(steps 5c/5d) — you don't hand-extract them.

---

## 0. Install WSL + Ubuntu (the only Windows-side step)

In **Windows PowerShell as Administrator**, install WSL **with the Ubuntu distro named explicitly**:

```powershell
wsl --install -d Ubuntu
```

**Reboot** when it asks, then open **Ubuntu** from the Start menu and create your Linux username/password. Everything
from here on is in that Ubuntu terminal.

> **Why `-d Ubuntu` and not just `wsl --install`?** Plain `wsl --install` auto-installs Ubuntu **only if WSL isn't
> already present**. If your machine already has WSL (common on Windows 11), `wsl --install` just prints the help text
> and installs **no distro** — which is how you end up with WSL but no Ubuntu. `-d Ubuntu` installs it explicitly
> either way. To list the available distros: `wsl --list --online` (`wsl -l -o`). If the download hangs at 0.0%, use
> `wsl --install --web-download -d Ubuntu`.
>
> On older Windows, if `wsl` isn't recognized at all, update Windows (10 version 2004+ / 11) first. Afterward confirm
> with `wsl -l -v` — it should list **Ubuntu**, VERSION **2**.

---

## 1. Install the toolchain prerequisites (in the Ubuntu terminal)

**a. git + Python (3.11 or newer is required** — the `openwrath` CLI uses `tomllib`; the current `wsl --install`
Ubuntu ships Python 3.12, which is fine):
```bash
sudo apt-get update
sudo apt-get install -y git python3
python3 --version        # must be 3.11+
```

**b. .NET SDK 8.** Your Ubuntu's feed may not carry `dotnet-sdk-8.0` (newer Ubuntus offer .NET 10 instead). The
reliable, version-pinned way is Microsoft's official install script — it matches OpenWrath's target (`net8.0`):
```bash
wget https://dot.net/v1/dotnet-install.sh -O /tmp/dotnet-install.sh
bash /tmp/dotnet-install.sh --channel 8.0
echo 'export PATH="$HOME/.dotnet:$PATH"' >> ~/.bashrc && source ~/.bashrc
```
> If `sudo apt-get install -y dotnet-sdk-8.0` *does* work on your Ubuntu, that's fine too and pulls ICU automatically
> (skip step c). A newer SDK (e.g. the `dotnet-sdk` snap, ≈.NET 10) also works if you add
> `export DOTNET_ROLL_FORWARD=LatestMajor` — but the script route above is the least surprising.

**c. ICU (required for the script-installed .NET).** The install script only drops binaries — it does **not** pull
system dependencies — so a minimal WSL Ubuntu is missing ICU (the Unicode library .NET needs). Without it you get
*"Couldn't find a valid ICU package installed on the system."* Install it:
```bash
sudo apt-get install -y libicu-dev
dotnet --version         # should now print 8.x cleanly
```

**d. Blender is OPTIONAL** — only needed to turn *compressed* (DXT/BC) textures into PNGs, and for the model
viewer / mesh+texture editing add-on. The **menu / UI art is uncompressed**, so the gallery converts it with a
pure-stdlib path and **no Blender**. Install it only if you want PNGs of the compressed in-game textures *or* the
Blender add-on:

```bash
# RECOMMENDED on WSL: the blender.org tarball (no snapd/systemd — the reliable route on WSL).
cd ~
wget https://download.blender.org/release/Blender5.3/blender-5.3.0-linux-x64.tar.xz   # match the current version at blender.org/download
tar -xf blender-5.3.0-linux-x64.tar.xz
echo 'export PATH="$HOME/blender-5.3.0-linux-x64:$PATH"' >> ~/.bashrc && source ~/.bashrc
# minimal WSL Ubuntu lacks the X11/GL libs the tarball links (needed even for --background):
sudo apt-get install -y libsm6 libxext6 libxrender1 libxfixes3 libxxf86vm1 libxi6 libxkbcommon0 libgl1 libglu1-mesa libglib2.0-0
blender --version          # must print the version cleanly before you install the add-on
# alternative: sudo apt install blender   (older build, but fine for headless use)
# AVOID `snap install blender` on WSL: snapd is flaky under WSL — the snap can report "installed" yet fail to mount,
#   so `blender` errors with `cannot find installed snap "blender" ... missing file .../meta/snap.yaml`.
```

Then install the OpenWrath add-on with **one command** (no "launch Blender once" first — it asks Blender where its
add-ons dir is, creates it, installs, and verifies the add-on loads):

```bash
openwrath blender install
# -> installed: .../scripts/addons/openwrath_import -> <repo>/blender/openwrath_import (symlink)
# -> verified: add-on imports + enables in headless Blender (OWADDON_OK).
```

See the **"Blender on WSL"** section below for the headless-vs-GUI details.

---

## 2. Clone and build OpenWrath

**Clone into the Linux home (`~`), not under `/mnt/c`** — building on the Windows-mounted filesystem is slow.

```bash
cd ~
git clone https://github.com/ring-0-3/OpenWrath.git cnc-kw-bab
cd cnc-kw-bab/source
dotnet build BinaryAssetBuilder.sln -c Debug -p:Platform=x64
```

`-p:Platform=x64` matters (it enables the unsafe-code build). Outputs land in `Debug/`. (If the repo is private,
you'll need access / to authenticate to GitHub first.)

> Using a .NET newer than 8 (the snap route)? Prefix the build with
> `export DOTNET_ROLL_FORWARD=LatestMajor DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1` and rebuild. With the
> script-installed .NET 8 (step 1b) you don't need this.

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

## 4. Get the KW schema (one command) + find your game

**a. Fetch the schema from EA's official repo — the primary path:**
```bash
cd ~/cnc-kw-bab
openwrath fetch-sdk
```
This downloads **only** `Kanes Wrath/Schemas/` from EA's official repo at a **pinned commit**, places it into
`schemas/kw/xsd/` (the gitignored BYO location — it is never committed), and **verifies it against OpenWrath's baseline
(`inputs.sha256`)**, refusing if a single byte drifts (wrong commit, changed repo, corrupted download). On success it
sets your `schema` config for you and prints the EA source + commit + license. It needs `git` (already installed in
step 1) and network access. **Re-running it when `schemas/kw/xsd/` already exists?** Add `--force` to replace the
existing tree: `openwrath fetch-sdk --force`.

Also want to **compile** (not just extract/view)? Add EA's authoring XML tree too:
```bash
openwrath fetch-sdk --with-xml      # also fetches Kanes Wrath/Xml/ -> schemas/kw/xml/, sets `sdk`
```
(`--with-xml` is honestly flagged as **not** baseline-verified — the XML tree has no pinned baseline yet.)

**b. Find your game install.** Your Windows `C:` drive is `/mnt/c` inside WSL. The game folder holds `CNC3EP1.exe`, e.g.
`/mnt/c/Program Files (x86)/Steam/steamapps/common/CommandAndConquer3KanesWrath` — yours may differ (EA App / disc
installs live elsewhere). `openwrath init`/`detect` (step 5) usually finds it; to locate it yourself:
```bash
ls "/mnt/c/Program Files (x86)/"*/**/CNC3EP1.exe 2>/dev/null
```

> **Tip:** `openwrath init --fetch-sdk` runs the fetch above **and** the guided setup in one go. (Plain `init`/`detect`
> never touch the network.)

### Fallback — fetch is unavailable (offline / air-gapped / you already have the SDK)

If you can't reach GitHub from WSL, or you already unzipped the Mod SDK (or a community repackage) on Windows, point
`fetch-sdk` at that **local** copy — it still places + verifies, just without downloading:
```bash
openwrath fetch-sdk --from "/mnt/c/kw-mod-sdk"     # a dir containing 'Kanes Wrath/Schemas/' (or the Schemas dir itself)
```
Or do it fully by hand (last resort), then set `schema` in step 5:
```bash
mkdir -p ~/cnc-kw-bab/schemas/kw/xsd
find /mnt/c/kw-mod-sdk -iname CnC3Types.xsd 2>/dev/null          # locate the schema in your unzipped SDK
cp -r "/mnt/c/kw-mod-sdk/<path-to>/xsd/." ~/cnc-kw-bab/schemas/kw/xsd/
ls ~/cnc-kw-bab/schemas/kw/xsd/CnC3Types.xsd                     # must exist
```
(You can verify a hand-placed tree afterward with `python3 tools/verify-inputs.py --root schema`.)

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

> **On WSL, `init` is quick and does not crawl your Windows drive** — it auto-detects `game_install`/`openwrath` and
> points you at the targeted resolvers (`fetch-sdk` for the schema, `extract-manifests` for base_manifests) rather than
> walking `/mnt/c`. (If `init` instead *hangs* for you, you're on an older build — `git pull` + rebuild step 2.) It's
> normal for `prefix`, `mods_dir`, `sdk`, `stringhashes` to stay blank — none are needed for extraction.

**b. Fill in anything it missed — edit the config directly:**
```bash
openwrath show                             # view the current config + which paths resolve
nano ~/.config/openwrath/config.toml       # plain TOML; set the missing paths
```
Make sure `game_install` points at your `/mnt/c/...` game folder. `schema` is already set if you ran `openwrath
fetch-sdk` in step 4 — only set it by hand if you took the manual fallback and left the SDK on the Windows side.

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
You need exactly these **four** as `ok`: `game_install`, `openwrath`, `schema`, `base_manifests`. If one is blank or
`MISSING-ON-DISK`, fix it (`schema` → `fetch-sdk`; `base_manifests` → `extract-manifests`; `game_install` → the
`/mnt/c/...` path) and re-run.

**Everything else can stay blank/missing — that's expected and harmless for extraction:** `prefix` (Linux-Steam/Proton
only — empty on a native-Windows install), `mods_dir`, `sdk`, `stringhashes`, and `projects_dir [MISSING-ON-DISK]` (a
default path that just doesn't exist yet). Those only matter for *mod authoring*, not extraction.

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

## Blender on WSL

Blender powers two things on WSL: the **DXT/BC → PNG** decode the gallery uses for compressed textures, and the
**OpenWrath model add-on** (import/export models, the viewer, the mesh/texture edit → in-game loop).

**Install** (any one):

```bash
# RECOMMENDED on WSL: the blender.org tarball — no snapd/systemd, the reliable route on WSL.
cd ~
wget https://download.blender.org/release/Blender5.3/blender-5.3.0-linux-x64.tar.xz   # match the current version at blender.org/download
tar -xf blender-5.3.0-linux-x64.tar.xz
echo 'export PATH="$HOME/blender-5.3.0-linux-x64:$PATH"' >> ~/.bashrc && source ~/.bashrc
# a minimal WSL Ubuntu lacks the X11/GL libs the tarball links (needed even for --background):
sudo apt-get install -y libsm6 libxext6 libxrender1 libxfixes3 libxxf86vm1 libxi6 libxkbcommon0 libgl1 libglu1-mesa libglib2.0-0
blender --version          # must print the version cleanly before installing the add-on
# still "error while loading shared libraries: libFoo.so.N"? list the gaps:  ldd "$(command -v blender)" | grep 'not found'
# alternative: sudo apt install blender   (older build, headless-fine)
# AVOID `snap install blender` on WSL: snapd is flaky under WSL — the snap can report "installed" yet fail to mount,
#   so `blender` errors with `cannot find installed snap "blender" ... missing file .../meta/snap.yaml`.
```

**Install the add-on — one command, no "launch Blender once" first:**

```bash
openwrath blender install
```

This resolves Blender's own add-ons dir by **asking the `blender` binary** (so it is correct for snap / flatpak /
tarball / apt and any Blender version, and it creates the dir if it doesn't exist yet), symlinks the add-on in, and
then **verifies it actually imports + enables in a headless Blender** — printing `verified: ... (OWADDON_OK)` on
success, or failing loud with Blender's own error if it can't load. Once installed it is auto-enabled; just use
**File > Import > OpenWrath Model (.xml)**.

> **If you do use snap anyway (not recommended on WSL — see Install above): why `--classic`.** A snap installed
> *classic* has full filesystem access, so the add-on symlink into the
> snap's config (pointing back at the repo) is readable — you keep **live edits** (edit the add-on, restart Blender,
> changes are picked up). A *strict* snap (or flatpak) is sandboxed and can't read the repo outside its sandbox; in
> that case `openwrath blender install` detects the confined add-ons dir, sees the symlink fail the headless load
> check, and **copies** the add-on into the sandbox instead (no live edits — re-run `openwrath blender install` after
> editing the add-on to refresh the copy).

**Headless vs GUI on WSL — the honest split:**

- **Headless** (`blender --background`, no display needed). This covers the gallery's compressed-texture DXT→PNG
  decode, the `openwrath blender install` load check, and all the model/mesh gates. **Works on any WSL**, including a
  terminal-only setup, and is verified here.
- **Interactive GUI** (the actual Blender window — the model viewer, hands-on mesh/texture editing) needs **WSLg**,
  the Linux-GUI layer built into **Windows 11** and recent **Windows 10** builds, where GUI Linux apps "just work"
  (older Windows needs a third-party X server). Whether the Blender window opens is a property of *your Windows*, not
  of OpenWrath — this guide can't verify it for you. If `blender` launches a window, you're set; if it errors about a
  display/X connection, your Windows lacks WSLg (update Windows, or install an X server). The headless paths above do
  **not** need any of this.

---

## Troubleshooting

- **`openwrath: command not found`** — `~/.local/bin` isn't on PATH; re-run step 3's `export`/`source` (or restart the
  terminal).
- **`show` says `game_install` MISSING** — the `/mnt/c/...` path is wrong or quoted badly; paths with spaces need
  quotes. Confirm with `ls "<path>/CNC3EP1.exe"`.
- **`schema` MISSING** — run `openwrath fetch-sdk` (step 4a); it fetches EA's official `CnC3Types.xsd`, places it, and
  sets the config. OpenWrath can't decode without it. (Offline? `openwrath fetch-sdk --from <local-sdk>`.)
- **`fetch-sdk` says "DRIFT … refusing"** — the downloaded schema didn't match OpenWrath's pinned baseline: you fetched
  a different commit/repo, or the download corrupted. The files were placed but not trusted; re-run `fetch-sdk`
  (optionally `--force`). Don't work around it — a drifted schema means a wrong/incomplete decode.
- **`Couldn't find a valid ICU package installed on the system`** (when running `dotnet`) — the script-installed
  .NET didn't pull system deps; install ICU: `sudo apt-get install -y libicu-dev` (step 1c). As a last-resort
  fallback without ICU: `export DOTNET_SYSTEM_GLOBALIZATION_INVARIANT=1` — but `libicu-dev` is the proper fix.
- **`dotnet: command not found` after the script install** — `~/.dotnet` isn't on PATH; re-run step 1b's
  `export`/`source` (or restart the terminal).
- **`python3` is older than 3.11** — the CLI needs `tomllib` (3.11+); use the current `wsl --install` Ubuntu (ships
  3.12), or install a newer Python.
- **Build errors about unsafe code** — you dropped `-p:Platform=x64`; rebuild with it.
- **A gallery tile has no PNG, only a `.dds`** — that texture is compressed and Blender wasn't found; the `.dds` is
  still the byte-exact asset (open it directly), or install Blender for the preview.
- **`openwrath blender install` fails "the add-on did NOT load in headless Blender"** — a strict-confined Blender
  (snap strict / flatpak) that can't read the symlinked repo *and* couldn't be served by the copy fallback. Install
  the **classic** snap (`sudo snap install blender --classic`) or the blender.org tarball, then re-run. (See
  "Blender on WSL" for why `--classic` matters.)
- **`openwrath blender install` says 'blender' is not on PATH** — install Blender (above) so the command can ask it
  for its add-ons dir; without Blender it falls back to `~/.config/blender/<ver>` only if that already exists.
- **`openwrath blender install` says "could not get Blender's add-ons dir from the binary"** — `blender` is on PATH
  but won't actually run (the command tried to ask it and got nothing back). Check `blender --version` directly. On
  WSL this is almost always a **broken snap Blender** (next entry) — use the tarball instead.
- **`blender` errors `cannot find installed snap "blender" ... missing file /snap/blender/<rev>/meta/snap.yaml`** —
  the snap "installed" but snapd never mounted it (snapd is unreliable on WSL). Remove it and switch to the tarball:
  `sudo snap remove blender`, then install the blender.org tarball (see "Blender on WSL"). This is a snap/WSL issue,
  not OpenWrath.
- **`blender: error while loading shared libraries: libSM.so.6` (or another `lib*.so`)** — the tarball Blender runs but
  a minimal WSL Ubuntu is missing the X11/GL libs it links (needed even for `--background`). Install them:
  `sudo apt-get install -y libsm6 libxext6 libxrender1 libxfixes3 libxxf86vm1 libxi6 libxkbcommon0 libgl1 libglu1-mesa
  libglib2.0-0`. If another lib is still reported missing, `ldd "$(command -v blender)" | grep 'not found'` lists every
  gap (each `libFoo.so.N` → an apt `libfoo` package).
- **`--all` is slow** — it sweeps every UI/apt stream; stick to the default scope or `--stream` for a quick look.
- **`init` seems to hang on "bring-your-own"** — an older build crawled `/mnt/c` over the slow WSL mount. Fixed:
  `git pull` + rebuild (step 2). You can also just skip `init` — run `fetch-sdk` + `extract-manifests` directly.
- **`fetch-sdk --with-xml` fails with "DRIFT … refusing"** — an older build mistook the opt-in authoring XML for schema
  drift. Fixed: `git pull` + rebuild. (You don't need `--with-xml` for extraction anyway — it's only for compiling.)
- **`mod build-local`/`mod bake` says "0 local assets" / "did not collect to a compiled asset" — with the EA-official
  `fetch-sdk --with-xml` tree** — your `BinaryAssetBuilder` build is **stale**: it predates the case-insensitive
  `<Include>` fix, so a lower-cased `DATA:GlobalData/Weapon.xml` lookup can't find EA's **mixed-case** `GlobalData/`
  tree on a case-sensitive filesystem, the base include loads empty, and an `inheritFrom` override has nothing to
  merge (finding 0042). **The command now says this out loud** (it names the exact include and the remedy). Fix:
  **rebuild the compiler** — `tools/setup.sh` (or `dotnet build source/BinaryAssetBuilder.sln -c Debug -p:Platform=x64`)
  — then retry. (The community `KanesWrathXMLFiles` tree happens to avoid the trap; the fix makes **both** trees work.)
- **`mods_dir` MISSING (no Mods folder yet)** — a fresh user has no `Mods\` dir. `openwrath detect` prints the exact
  path to create (it checks both plain `Documents` and **OneDrive-redirected** `Documents`); `mkdir -p "<that path>"`
  and re-run `detect`. Needed before `mod activate` has somewhere to install.
- **An activated mod doesn't load in-game (Windows)** — check the `add-config` line your activate wrote into the master
  SkuDef (`openwrath show` → `install_skudef`). On Windows it must name your **real** user's Documents
  (`C:\Users\<you>\...` or `...\OneDrive\Documents\...`), **not** `C:\users\steamuser\...` — the native game has no
  `steamuser` account. OpenWrath picks the right form from your `mods_dir`; a `steamuser` line means `mods_dir` wasn't
  the real `/mnt/...` Mods dir when you activated. Full authoring flow: [Author a mod on Windows (via WSL)](author-a-mod-on-wsl.md).

---

## Appendix — every `openwrath show` field, and how to make it green

`openwrath show` lists **11** fields. For *extraction* you only need the four from §6; the rest are for *mod
authoring*. Here's every field and exactly how to turn it `ok` on WSL. **One field (`prefix`) is Linux-Proton-only and
stays blank on a native-Windows install by design** — so a fully-set WSL box is **10/11 green**, and that's correct.

| Field | Kind | Needed for | How to make it `ok` on WSL (native Windows) |
|---|---|---|---|
| `steam_root` | auto | context | Auto-detected for a Steam install (`/mnt/c/Program Files (x86)/Steam`). EA App / disc install: may stay blank — not required. |
| `game_install` | auto | **extraction + authoring** | `openwrath init` detects it; otherwise set the `/mnt/c/...` folder that holds `CNC3EP1.exe`. |
| `prefix` | auto | — | **Leave blank — not applicable.** It's the Linux Steam/Proton Wine prefix; a native-Windows game has none. Blank here is *correct*, not a failure. |
| `mods_dir` | auto | **authoring** (installing mods) | Create the folder, then re-run `openwrath detect`: `mkdir -p "/mnt/c/Users/<WindowsUser>/Documents/Command & Conquer 3 Kane's Wrath/Mods"` (or your **OneDrive** Documents). `detect` now prints the exact path to create when it's missing. |
| `install_skudef` | auto | context | Auto-detected with the install (e.g. `CNC3EP1_english_1.3.SkuDef`). |
| `openwrath` | auto | **everything** | Auto — the repo you cloned; green once `init`/`detect` runs from it. |
| `projects_dir` | managed | **authoring** | Has a default but shows `MISSING-ON-DISK` until the dir exists. Create the path `show` lists (on WSL that's `~/OpenWrath/projects`): `mkdir -p ~/OpenWrath/projects`. |
| `sdk` | byo | **compiling** | `openwrath fetch-sdk --with-xml` — fetches EA's `Kanes Wrath/Xml/` and sets `sdk`. |
| `base_manifests` | byo | **extraction + authoring** | `openwrath extract-manifests`. |
| `schema` | byo | **extraction + authoring** | `openwrath fetch-sdk`. |
| `stringhashes` | byo | authoring (id recovery) | `openwrath gen-stringhashes` (needs `sdk` + `base_manifests` first). |

**The fully-green WSL sequence** (everything except `prefix`, for full mod authoring). Replace `<WindowsUser>` with
your Windows account name (use the OneDrive Documents path instead if your Documents is redirected there):
```bash
openwrath init                  # steam_root, game_install, install_skudef, openwrath (+ mods_dir if it already exists)
openwrath fetch-sdk --with-xml  # schema + sdk
openwrath extract-manifests     # base_manifests
openwrath gen-stringhashes      # stringhashes
mkdir -p "/mnt/c/Users/<WindowsUser>/Documents/Command & Conquer 3 Kane's Wrath/Mods"   # mods_dir
mkdir -p ~/OpenWrath/projects   # projects_dir
openwrath detect                # re-detect mods_dir now that the folder exists
openwrath show                  # all ok EXCEPT prefix (blank = correct on native Windows)
```

**Bottom line:** on a native-Windows (WSL) setup, **10 of 11 fields go green**; `prefix` is intentionally blank. For
extraction alone you only need `game_install`, `openwrath`, `schema`, `base_manifests`.

---

> **Reminder:** everything the gallery writes is **EA's bytes** — git-ignored and local-only by design. Share the
> guide and the tool, never the extracted files.
