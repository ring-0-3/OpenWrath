# Author a mod on Windows (via WSL) — find a stat, change it, see it in-game

This is the **authoring** companion to [Set up OpenWrath on Windows (via WSL)](setup-windows-wsl.md). Setup gets you a
toolchain that *reads* your game; this gets you from an idea to a **built, installed, activated mod** by way of a
concrete worked example — **buff the GDI Mammoth Tank's cannon so it one-shots enemy armor** — and is honest about the
one step OpenWrath can't do for you: **launching the native-Windows game**.

You'll learn the **discovery loop** every real edit starts with — `find` → `inspect` → `trace` — because the number you
want to change almost never lives where you'd first guess (the Mammoth's *damage* isn't on the Mammoth). Then you'll
pull that one asset in, change a single field, build, activate, and play.

> **The host split that matters.** On Windows, OpenWrath runs inside **WSL** (Linux), but **Kane's Wrath runs
> NATIVELY on Windows** — there is no Wine, no Proton, no `steamuser` account. Everything up to and including
> `mod activate` happens in the WSL terminal; the **launch happens on the Windows side**. The two worlds share the one
> filesystem (`/mnt/c/...` in Linux is `C:\...` in Windows) but run the game differently from a Linux+Proton box;
> OpenWrath handles that difference for you (see *How activate targets the right path*).

> **Zero-EA, read-only.** OpenWrath ships **no** game content, and this tutorial shows you **commands**, not EA data —
> you run them against **your own** install and see your own output. The **shareable** mod package (`mod package`)
> contains **only your own edits** — zero EA bytes. The **complete-stream** build (`mod build-local`) carries
> EA-derived base data and is **LOCAL-ONLY** — never share it. Both are called out below.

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
| `sdk` (authoring XML) | the discovery loop + pulling assets in as editable overrides | `openwrath fetch-sdk --with-xml` |
| `mods_dir` | where the built mod installs + where the game reads it | auto-detected (see step 5) |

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

## 1. The discovery loop — where does the number actually live?

We want "the Mammoth Tank hits much harder." The mistake a beginner makes is to open the `GDIMammoth` GameObject and
hunt for a `Damage=` on it. **It isn't there.** In SAGE, a unit *references* its weapons, a weapon *references* a
warhead, and the **damage lives on the warhead**. OpenWrath gives you three read-only commands to walk that chain on
**your own** install. (All three take `--stream`; `openwrath streams` lists the streams, and marks which one the engine
is actually loading.)

### `find` — locate the thing by name

```bash
openwrath find Mammoth --stream static_common_2
```

`static_common_2` is the base gameplay stream (the always-present 1.2 Core set; schema-identical to 1.3 — finding
0017). The output is a flat `Type:InstanceName` list; filter it the usual shell way (`| grep GameObject`). Add
`--json` for a stable machine-readable list (`[{name,type,instance,stream,big}]`) if you're scripting. You'll spot the
unit's GameObject — **`GDIMammoth`** — among armor templates, FX, experience levels, and so on.

> Note `find` (and the others) default to `--stream static_mod`, which is the *overlay* the engine loads once a mod is
> active — searching `static_common_2` searches the **base** game. Use `openwrath streams` when you're unsure which is
> which.

### `trace` — follow the references to the real target

```bash
openwrath trace GDIMammoth --stream static_common_2 --depth 2
```

`trace` prints the outgoing reference tree. Filtering it to the weapons (`| grep -iE 'Weapon|Warhead|Armor'`) shows the
spine that matters — your output will look like:

```
GameObject:GDIMammoth
  ArmorTemplate:GDIMammothTankArmor
  WeaponTemplate:GDIMammothTankGun
    WeaponTemplate:MammothTankShellWarhead   ← the main cannon's warhead
```

So the chain is **GDIMammoth → GDIMammothTankGun (the weapon) → MammothTankShellWarhead (the warhead)**. That last one
is where the damage number lives. (The reverse question — *"what references this warhead?"* — is `openwrath uses
MammothTankShellWarhead --stream static_common_2`; it prints `GDIMammothTankGun`, confirming you're on the right
cannon.)

### `inspect` — read the fields so you know which one to change

```bash
openwrath inspect MammothTankShellWarhead --source
```

`inspect --source` prints the asset's **authoring XML from the SDK tree** — the cleanest way to read it, and the same
form you'll edit. (Plain `openwrath inspect <asset> --stream <stream>` decompiles the installed *binary* instead;
handy, but a stream with an active overlay can report an asset as `DESYNCED`/`RawAsset` — that's the overlay, not a
bug, and `--source` sidesteps it.) In the warhead you'll see a `<DamageNugget>` with a single load-bearing attribute:

```xml
<DamageNugget Damage="500.0" DamageType="CANNON" ... />
```

**`Damage="500.0"` is the field we're going to change.** That's the whole discovery loop: `find` the unit, `trace` to
the asset that owns the behavior, `inspect` to read the exact field.

> **Zero-EA reminder.** The command *output* above is EA-derived — it's decoded from your game. That's why this page
> shows you the **commands** and only the **one field** we touch, not full dumps. Run the commands against your own
> install; your screen will show the rest.

---

## 2. Create a mod project

```bash
openwrath mod new --name MammothPunch --stream static_mod
```

With just `--name`, the project is created under your projects dir as `~/OpenWrath/projects/MammothPunch/` (a
`mod.toml` + an empty `src/`). Mod **source** lives in your Linux home — it's your authored work, so back it up / put it
in git; only the **built output** crosses to the Windows Mods dir later. To keep the commands below unambiguous, set:

```bash
PROJ=~/OpenWrath/projects/MammothPunch
```

> `static_mod` is the gameplay overlay stream (unit/structure/weapon/armor stats, finding 0017). Textures use a
> different flow — see [Edit a unit's texture in Blender](edit-a-unit-texture-in-blender.md).

## 3. Pull the asset in and change one field

```bash
openwrath mod add "$PROJ" MammothTankShellWarhead
```

`mod add` finds the warhead in the **SDK source** (not the installed binary — the SDK form always reads cleanly and
sidesteps decompiler read-gaps), drops an **editable override** into `src/MammothTankShellWarhead.xml`, registers it in
`mod.toml`, and reprints the current definition so you can see what you're changing. The override uses
`inheritFrom="MammothTankShellWarhead"`, so you only write the fields you change — OpenWrath slices the base in at build
time. (`--type <Type>` disambiguates if a name is shared across asset types; `--force` overwrites an existing override.)

The scaffolded `<WeaponTemplate … inheritFrom=…>` body is empty, with a comment explaining module merges. The
`<DamageNugget>` is a **module inside `<Nuggets>`**, and inheritance *appends* modules by default — so to change the
existing one (rather than add a second, conflicting nugget) we **replace the whole `<Nuggets>` block** with
`xai:joinAction="Replace"`. Edit the body to:

```xml
<WeaponTemplate id="MammothTankShellWarhead" inheritFrom="MammothTankShellWarhead">
    <Nuggets xai:joinAction="Replace">
        <DamageNugget Damage="5000.0" DelayTimeSeconds="0.0s"
                      DamageType="CANNON" DamageFXType="GDI_CANNON" DeathType="NORMAL" />
    </Nuggets>
</WeaponTemplate>
```

The only real change is the one number:

```
Damage="500.0"   →   Damage="5000.0"     # 10× — a Mammoth shell now one-shots most armor
```

(Everything else in that `<DamageNugget>` is copied verbatim from what `inspect` showed you, because `joinAction=
"Replace"` means you're defining the whole nugget, not inheriting it.) You can also hand-author a file in `src/` and
add it to `sources` in `mod.toml` directly.

## 4. Build the mod

First, a legibility pass (optional but recommended — it surfaces dangling refs / unknown fields before the compile):

```bash
openwrath mod check "$PROJ"
```

**Shareable, zero-EA (recommended):**

```bash
openwrath mod package "$PROJ"
```

This compiles your edit into an overlay through the real overlay builder, runs the **zero-EA gate** (refuses if any
EA/base asset you didn't declare leaked in), and writes `dist/MammothPunch/` with `MammothPunch.big`,
`MammothPunch.skudef`, and a `README.txt`. The gate prints `✓ packaged 1 asset(s) — zero EA content`. This package
contains **only your asset** — it's safe to share, and the recipient needs only their own game. (Under the hood it's
the finding-0017 overlay: a sparse-differential `static_mod` + its low-LOD twin + the WorldBuilder companion + the
three `.version` redirects, all in the one `.big`.)

**Complete local build (LOCAL-ONLY):**

```bash
openwrath mod build-local "$PROJ"
```

This assembles a complete stream (base data + your edit spliced in). It carries **EA-derived bytes** → **never share
it**; it's for proving the change on your own machine.

> **If `build-local`/`bake` reports "0 local assets" / "did not collect to a compiled asset"** (most likely when your
> `sdk` is EA's official `fetch-sdk --with-xml` tree): your compiler build is **stale** — it predates the
> case-insensitive `<Include>` fix, so it can't resolve the lower-cased `DATA:GlobalData/Weapon.xml` lookup against EA's
> mixed-case `GlobalData/` on a case-sensitive filesystem, the base include loads empty, and your `inheritFrom` override
> has nothing to merge (finding 0042). The command now **names this out loud** and tells you to **rebuild the compiler**
> (`tools/setup.sh`, or `dotnet build source/BinaryAssetBuilder.sln -c Debug -p:Platform=x64`). Rebuild and retry — the
> fix makes both the EA-official and the community `KanesWrathXMLFiles` trees work.

> Both routes are the same on WSL as on native Linux — the compile is platform-independent. If a build fails,
> `openwrath mod check "$PROJ"` surfaces the real cause (dangling refs, schema drift) legibly.

## 5. Install + activate

If the game folder exists but you have no `Mods\` dir yet, `openwrath detect` tells you exactly where to create it (it
checks both plain `Documents` and **OneDrive-redirected** `Documents`). Create it and re-run `detect`.

Then let the CLI do the install — **no manual copy:**

```bash
openwrath mod package "$PROJ" --install   # build the overlay AND copy it into your Mods/ dir
openwrath mod activate MammothPunch        # add the master-SkuDef line that loads it
```

`--install` copies the `.big` + `.skudef` into your resolved `mods_dir` for you (it needs `mods_dir` set — see step 5's
`detect`). `mod activate` then backs up your master SkuDef (once) and adds the `add-config` line that loads the mod;
turn it off with `openwrath mod deactivate MammothPunch` (or `--all` to restore the pristine SkuDef). `openwrath mod
build-local "$PROJ" --install` does the same install from the complete-stream build instead of the overlay. (If you
ever *do* want to place it by hand, the built package is under `"$PROJ/dist/"`.)

### How activate targets the right path (the WSL fix)

The `add-config` line must name the Documents path **the game process actually reads**, and that differs by host:

- **Linux + Proton** — the game runs in Wine as `steamuser`, so the line is
  `add-config C:\users\steamuser\Documents\...` (and `mods_dir` is a Proton-prefix path).
- **WSL / native Windows** — the game runs as the **real Windows user**; `steamuser` doesn't exist. OpenWrath detects
  this from your resolved `mods_dir` (a `/mnt/<drive>/...` mount) and writes the **real** path, e.g.
  `add-config C:\Users\<You>\Documents\...` — including a **OneDrive** redirect if your Documents live there.

You don't choose; OpenWrath picks the correct form from `mods_dir`. If activate ever writes a `steamuser` path on
Windows, your `mods_dir` isn't set to the real `/mnt/...` Mods dir — fix that first (`openwrath show` / `detect`).

## 6. Launch — **on Windows** (the human step)

**OpenWrath cannot launch or verify the native-Windows game for you.** This is the one step that leaves the terminal:

1. Close any running Kane's Wrath.
2. Launch Kane's Wrath the normal Windows way (Steam, or the game's launcher) — **not** from WSL.
3. Load a **standard** skirmish map (not an R23/tournament map — those can crash at match start on their own,
   finding 0017), build a Mammoth Tank, and shoot an enemy vehicle: with the buff it should die in **one cannon
   shell** instead of several.

If it doesn't show up, work the [human-validation checklist](#human-validation-checklist) below.

## 7. Revert

```bash
openwrath mod deactivate MammothPunch      # or `--all` to restore the pristine SkuDef
```

Relaunch → the Mammoth is back to its stock 500-damage shell. Your `src/` project is untouched, so you can re-activate
any time.

---

## Human-validation checklist

OpenWrath proves the *build* is correct and the *install path* is resolved; **only you, on real Windows, can prove the
mod loads and renders.** Walk this on the Windows box:

- [ ] **Mods dir is the real one.** `openwrath show` → `mods_dir` is a `/mnt/<drive>/Users/<you>/.../Mods` path (plain
      **or** OneDrive Documents), and that folder exists. In Windows Explorer it's `C:\Users\<you>\...\Mods`.
- [ ] **The package is in place.** `<mods_dir>/MammothPunch/MammothPunch.big` and `...MammothPunch.skudef` both exist.
- [ ] **The activate line is correct for native Windows.** Open the master SkuDef (`openwrath show` → `install_skudef`)
      and confirm the added line reads `add-config C:\Users\<you>\...\Mods\MammothPunch\MammothPunch.skudef`
      — your **real** user (or OneDrive) path, **not** `steamuser`. A `steamuser` line here is the bug this fix
      prevents; if you see it, your `mods_dir` was wrong when you activated.
- [ ] **Only one static overlay is active.** `static_mod` overlays are **mutually exclusive** (finding 0017) — if you
      have another mod's `add-config …\Mods\…` line, only one wins. Deactivate the others.
- [ ] **Game fully closed before activate/deactivate.** The SkuDef is read at launch; edits while it's running don't
      take.
- [ ] **Launch from Windows, standard map.** Game starts, reaches a skirmish match on a standard map without crashing.
- [ ] **The change is visible.** A Mammoth Tank's cannon one-shots an enemy vehicle it used to take several hits to
      kill. This is the acceptance test — *"it compiled"* and *"the path resolved"* are necessary but **not**
      sufficient.
- [ ] **Deactivate restores vanilla.** `openwrath mod deactivate MammothPunch` (or `--all`) and relaunch → the Mammoth
      is back to stock.

> **Report back what the launch did.** If the build and paths check out but the mod doesn't load in-game, that's new
> ground-truth for the maintainer — note whether it was a *launch crash*, a *match-start crash*, or *loaded-but-ignored*
> (the three distinct failure modes from finding 0017), and on which map.

---

## What's verified vs. what's on you

| Step | Status |
|---|---|
| `find` / `inspect` / `trace` read your install's real assets | **Verified** (platform-independent; the discovery commands run identically on native Linux) |
| `mod new` → `mod add` → edit → `mod check` → `mod package` / `build-local` compiles + packages | **Verified** (platform-independent; runs identically on native Linux, covered by OpenWrath's gates) |
| Zero-EA gate on the shareable package | **Verified** (the package refuses to include any base asset you didn't declare) |
| `gen-stringhashes` / `fetch-sdk --with-xml` chain | **Verified on native Linux** (platform-independent); `--with-xml` XML is honestly *not baseline-verified* |
| `mod activate` writes the **real-user** (or OneDrive) Documents path on WSL, `steamuser` on Proton | **Verified** by mocked host-kind tests; the path resolution is decided, not assumed |
| The native-Windows game **loads and renders** the damage buff | **Human step** — only you can confirm it on real Windows (the checklist above) |

OpenWrath is Linux-native and cannot run the Windows game, so the final in-game acceptance is yours. Everything leading
to it — the discovery, the build, the zero-EA guarantee, and the correct install path for your host — is decided by the
tool.

---

*Next: try the same loop on a different number — a unit's build cost/time (spam a tank) or an `ArmorTemplate`'s
`<Armor>` coefficient (make a unit tankier). The loop is always `find` → `trace` → `inspect` → `mod add` → change one
field → `package` → `activate`.*
