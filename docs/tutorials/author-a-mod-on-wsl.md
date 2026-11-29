# Author a mod on Windows (via WSL) — build it in Linux, run it on Windows

This is the **authoring** companion to [Set up OpenWrath on Windows (via WSL)](setup-windows-wsl.md). Setup gets you a
toolchain that *reads* your game; this gets you from an idea to a **built, installed, activated mod** — and is honest
about the one step OpenWrath can't do for you: **launching the native-Windows game**.

> **The host split that matters.** On Windows, OpenWrath runs inside **WSL** (Linux), but **Kane's Wrath runs
> NATIVELY on Windows** — there is no Wine, no Proton, no `steamuser` account. Everything up to and including
> `mod activate` happens in the WSL terminal; the **launch happens on the Windows side**. Keep that in mind: the two
> worlds share the one filesystem (`/mnt/c/...` in Linux is `C:\...` in Windows), but they run the game differently
> from a Linux+Proton box. OpenWrath handles that difference for you (see *How activate targets the right path*).

> **Zero-EA, read-only.** OpenWrath ships **no** game content. The **shareable** mod package (`mod package`) contains
> **only your own edits** — zero EA bytes. The **complete-stream** build (`mod build-local`) carries EA-derived base
> data and is **LOCAL-ONLY** — never share it. Both are called out below.

---

## 0. Before you start

Finish [setup-windows-wsl.md](setup-windows-wsl.md) first. Then in the WSL terminal:

```bash
openwrath show
```

For **authoring** (not just extraction) you need these rows resolved:

| Row | Needed for | How |
|---|---|---|
| `game_install` | reading base data | setup (auto-detected) |
| `schema` (`CnC3Types.xsd`) | the compiler validates against it | `openwrath fetch-sdk` (setup) |
| `base_manifests` | resolving cross-stream references at compile | `openwrath extract-manifests` |
| `sdk` (authoring XML) | pulling assets in as editable overrides + compiling | `openwrath fetch-sdk --with-xml` |
| `mods_dir` | where the built mod installs + where the game reads it | auto-detected (see step 4) |

> **Honesty note on `--with-xml`.** `fetch-sdk --with-xml` places EA's authoring XML tree and sets `sdk`. The XML is
> **not** part of OpenWrath's pinned schema baseline (only `CnC3Types.xsd` is), so the tool **warns** that the XML is
> *not baseline-verified* — that is expected, not an error. The schema itself is still drift-checked.

Optional but recommended once:

```bash
openwrath gen-stringhashes        # builds a StringHashes.xml table from your SDK (needs the built compiler)
```

`gen-stringhashes` compiles the SDK sources through the real `BinaryAssetBuilder` to harvest the engine's string→hash
table. It is **platform-independent** (it runs the same in WSL as on native Linux) — verified on native Linux as part
of OpenWrath's own gates. It can be slow the first time because it walks the whole SDK; scope it with
`--source <a-single-file-or-dir>` while you're trying things out.

---

## 1. Create a mod project

```bash
openwrath mod new --name MyArmorTweak --stream static_mod
```

This scaffolds `~/OpenWrath/projects/MyArmorTweak/` with a `mod.toml` and an empty `src/`. Mod **source** lives in your
Linux home (it's your authored work — back it up, put it in git); only the **built output** crosses to the Windows Mods
dir later.

> `static_mod` is the gameplay overlay stream (unit/structure/weapon/armor stats, finding 0017). Textures use a
> different flow — see [Edit a unit's texture in Blender](edit-a-unit-texture-in-blender.md).

## 2. Pull in an asset to edit (or hand-author one)

```bash
openwrath mod add MyArmorTweak GDIBarracksArmor
```

`mod add` finds the asset in the SDK source and drops an **editable override** into `src/`, registered in `mod.toml`.
Edit it — e.g. change a `<Armor Damage="GUN" Percent="25" />` to `Percent="10"`. The override uses
`inheritFrom="GDIBarracksArmor"`, so you only write the fields you change; OpenWrath slices the base in at build time.

You can also hand-author a file in `src/` and add it to `sources` in `mod.toml` directly.

## 3. Build the mod

**Shareable, zero-EA (recommended):**

```bash
openwrath mod package ~/OpenWrath/projects/MyArmorTweak
```

This compiles your edits into an overlay through the real overlay builder, runs the **zero-EA gate** (refuses if any
EA/base asset you didn't declare leaked in), and writes `dist/MyArmorTweak/` with `MyArmorTweak.big`,
`MyArmorTweak.skudef`, and a `README.txt`. This package contains **only your assets** — it is safe to share, and the
recipient needs only their own game.

**Complete local build (LOCAL-ONLY):**

```bash
openwrath mod build-local ~/OpenWrath/projects/MyArmorTweak
```

This assembles a complete stream (base data + your edits spliced in). It carries **EA-derived bytes** → **never
share it**; it's for proving the change on your own machine.

> Both routes are the same on WSL as on native Linux — the compile is platform-independent. If a build fails,
> `openwrath mod check <project>` surfaces the real cause (dangling refs, schema drift) legibly.

## 4. Install + activate

If the game folder exists but you have no `Mods\` dir yet, `openwrath detect` tells you exactly where to create it (it
checks both plain `Documents` and **OneDrive-redirected** `Documents`). Create it and re-run `detect`, or:

```bash
# copy the built package into the Windows Mods dir (mods_dir from `openwrath show`)
cp -r ~/OpenWrath/projects/MyArmorTweak/dist/MyArmorTweak "<mods_dir>/"
openwrath mod activate MyArmorTweak
```

`mod activate` backs up your master SkuDef (once) and adds the `add-config` line that loads the mod. Turn it off with
`openwrath mod deactivate MyArmorTweak` (or `--all` to restore the pristine SkuDef).

### How activate targets the right path (the WSL fix)

The `add-config` line must name the Documents path **the game process actually reads**, and that differs by host:

- **Linux + Proton** — the game runs in Wine as `steamuser`, so the line is
  `add-config C:\users\steamuser\Documents\...` (and `mods_dir` is a Proton-prefix path).
- **WSL / native Windows** — the game runs as the **real Windows user**; `steamuser` doesn't exist. OpenWrath detects
  this from your resolved `mods_dir` (a `/mnt/<drive>/...` mount) and writes the **real** path, e.g.
  `add-config C:\Users\<You>\Documents\...` — including a **OneDrive** redirect if your Documents live there.

You don't choose; OpenWrath picks the correct form from `mods_dir`. If activate ever writes a `steamuser` path on
Windows, your `mods_dir` isn't set to the real `/mnt/...` Mods dir — fix that first (`openwrath show` / `detect`).

## 5. Launch — **on Windows** (the human step)

**OpenWrath cannot launch or verify the native-Windows game for you.** This is the one step that leaves the terminal:

1. Close any running Kane's Wrath.
2. Launch Kane's Wrath the normal Windows way (Steam, or the game's launcher) — **not** from WSL.
3. Load a **standard** skirmish map (not an R23/tournament map — those can crash at match start on their own,
   finding 0017) and confirm your change in-game.

If it doesn't show up, work the [human-validation checklist](#human-validation-checklist) below.

---

## Human-validation checklist

OpenWrath proves the *build* is correct and the *install path* is resolved; **only you, on real Windows, can prove the
mod loads and renders.** Walk this on the Windows box:

- [ ] **Mods dir is the real one.** `openwrath show` → `mods_dir` is a `/mnt/<drive>/Users/<you>/.../Mods` path (plain
      **or** OneDrive Documents), and that folder exists. In Windows Explorer it's `C:\Users\<you>\...\Mods`.
- [ ] **The package is in place.** `<mods_dir>/MyArmorTweak/MyArmorTweak.big` and `...MyArmorTweak.skudef` both exist.
- [ ] **The activate line is correct for native Windows.** Open the master SkuDef (`openwrath show` → `install_skudef`)
      and confirm the added line reads `add-config C:\Users\<you>\...\Mods\MyArmorTweak\MyArmorTweak.skudef`
      — your **real** user (or OneDrive) path, **not** `steamuser`. A `steamuser` line here is the bug this fix
      prevents; if you see it, your `mods_dir` was wrong when you activated.
- [ ] **Only one static overlay is active.** `static_mod` overlays are **mutually exclusive** (finding 0017) — if you
      have another mod's `add-config …\Mods\…` line, only one wins. Deactivate the others.
- [ ] **Game fully closed before activate/deactivate.** The SkuDef is read at launch; edits while it's running don't
      take.
- [ ] **Launch from Windows, standard map.** Game starts, reaches a skirmish match on a standard map without crashing.
- [ ] **The change is visible.** Your edit is observable in-game (e.g. the armor/stat behaves as edited). This is the
      acceptance test — *"it compiled"* and *"the path resolved"* are necessary but **not** sufficient.
- [ ] **Deactivate restores vanilla.** `openwrath mod deactivate MyArmorTweak` (or `--all`) and relaunch → the game is
      back to stock.

> **Report back what the launch did.** If the build and paths check out but the mod doesn't load in-game, that's new
> ground-truth for the maintainer — note whether it was a *launch crash*, a *match-start crash*, or *loaded-but-ignored*
> (the three distinct failure modes from finding 0017), and on which map.

---

## What's verified vs. what's on you

| Step | Status |
|---|---|
| `mod new` → author → `mod package` / `build-local` compiles + packages | **Verified** (platform-independent; runs identically on native Linux, covered by OpenWrath's gates) |
| Zero-EA gate on the shareable package | **Verified** |
| `gen-stringhashes` / `fetch-sdk --with-xml` chain | **Verified on native Linux** (platform-independent); `--with-xml` XML is honestly *not baseline-verified* |
| `mod activate` writes the **real-user** (or OneDrive) Documents path on WSL, `steamuser` on Proton | **Verified** by mocked host-kind tests; the path resolution is decided, not assumed |
| The native-Windows game **loads and renders** the mod | **Human step** — only you can confirm it on real Windows (the checklist above) |

OpenWrath is Linux-native and cannot run the Windows game, so the final in-game acceptance is yours. Everything leading
to it — the build, the zero-EA guarantee, and the correct install path for your host — is decided by the tool.
