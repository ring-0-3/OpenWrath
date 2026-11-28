# Tutorial — extract the main-menu / multiplayer-menu UI assets (bring-your-own)

**Goal:** pull the **main-menu and multiplayer-menu UI art + layout files** out of Kane's Wrath with OpenWrath — the
menu backgrounds, button/icon textures, and the Flash-style `.apt` menu modules — so you can study, reskin, or
reimplement the shell.

**This is a bring-your-own recipe, not a bundle.** OpenWrath ships **zero EA content** (invariant 1). Nothing in this
repo contains an extracted menu asset. The commands below read **your own legally-owned install**, read-only, and
write the extracted bytes to a scratch directory **you** choose. Run them on your own copy; hand this guide (not the
output) to anyone else. Do **not** redistribute what comes out — those are EA's bytes.

> **Verified on:** retail **Kane's Wrath 1.3** (Steam), every command in this guide run against a real install on
> 2026-11-28. **Tiberium Wars** is the sibling SAGE game and almost certainly works the same way (same stream + Apt
> layout), but it was **not tested here** — treat TW as *likely-works, unverified*.

---

## 0. Setup (one-time)

You need the OpenWrath toolchain built and pointed at your install:

```sh
openwrath show          # confirm game_install / sdk / schema resolve (all "ok")
```

If they don't, run `openwrath init` once (it auto-detects your Steam/Proton layout). OpenWrath hardcodes no paths and
bundles no game data — every path is on your machine.

Pick a throwaway output directory **outside the repo** and keep it there — never commit extracted bytes:

```sh
export UI=~/kw-ui-extract          # your scratch dir; anything outside the OpenWrath tree
mkdir -p "$UI"
```

---

## 1. How the KW menus are stored (read this first)

In Kane's Wrath the UI is **not** a pile of loose `.apt` files in a `.big`. Each menu screen is a **compiled asset
stream** — 155 of them — stored in `Core/1.0/Apt.big` as a `data\aptui\<name>.bin` + `.imp` + `.manifest` + `.relo`
quartet. `<name>` is the stream you pass to `--stream` (e.g. `mainmenu`, `mpgamesetup`, `lanlobby`).

Decompiling one stream yields a small, regular set of record types:

| record type | what it is | OpenWrath coverage |
|---|---|---|
| `Texture` | the menu **art** — a complete D3D9 **DDS** blob per record | **byte-exact** (payload pass-through, findings [0022](../findings/0022-packedtextureimage-ondemandtextureimage-byte-exact.md)/[0024](../findings/0024-texture-ondemandtexture-byte-exact-shipped-payload-passthrough.md)) |
| `AptAptData` | the **`.apt`** Flash-style bytecode (`"Apt Data:"`) | raw bytes recoverable; **apt format not decoded** |
| `AptConstData` | the **`.const`** constant pool (`"Apt constant file"`) | raw bytes recoverable |
| `AptDatData` | the **`.dat`** import list (plain text, `"; Created by AptToXml"`) | raw bytes recoverable |
| `AptGeometryData` | the vector shapes (lines/fills) drawn by the apt | record-level only; not a standard image/model type |

So "extract the menu assets" is really two jobs: **(A)** pull the `Texture` records out as DDS (clean, byte-exact
where it works), and **(B)** pull the `.apt/.const/.dat` triplet out as raw bytes (OpenWrath does not understand the
apt format — pair it with an apt tool / OpenSAGE to read the layouts).

To see which streams exist:

```sh
openwrath streams --all          # lists all 168 UI/apt stream names
```

---

## 2. List what's in a menu stream

```sh
openwrath find "" --stream mainmenu            # every record in the main menu
openwrath find "" --stream mainmenu --type Texture --json \
  | python3 -c "import sys,json;[print(x['instance']) for x in json.load(sys.stdin)]"
```

Example (main menu): ten `Texture` records — `apt_MainMenu_1 … apt_MainMenu_413` — plus one apt triplet and 107
geometry records.

---

## 3. (A) Extract the menu textures → DDS  *(byte-exact)*

Each `Texture` record wraps a literal DDS in a base64 `<Payload>`. Decompile the record and decode the payload:

```sh
openwrath inspect apt_MainMenu_352 --stream mainmenu --type Texture \
  | python3 -c "import sys,base64,re; m=re.search(r'<Payload>([A-Za-z0-9+/=\s]+)</Payload>',sys.stdin.read()); open('$UI/apt_MainMenu_352.dds','wb').write(base64.b64decode(m.group(1)))"
```

That writes a real `.dds` you can open in GIMP (with the DDS plugin), `nvcompress`-decode, or Blender. The KW menu
textures are **uncompressed ARGB8888** DDS (e.g. 1024×1024 backgrounds, thin gradient strips).

To dump **every** texture in a stream, loop the record list through the same decoder:

```sh
for id in $(openwrath find "" --stream mainmenu --type Texture --json \
             | python3 -c "import sys,json;[print(x['instance']) for x in json.load(sys.stdin)]"); do
  openwrath inspect "$id" --stream mainmenu --type Texture 2>/dev/null \
    | python3 -c "import sys,base64,re; d=sys.stdin.read(); m=re.search(r'<Payload>([A-Za-z0-9+/=\s]+)</Payload>',d);
open('$UI/mainmenu__$id.dds','wb').write(base64.b64decode(m.group(1))) if m else print('SKIP (no payload):','$id')"
done
```

**Why "where it works":** this payload pass-through is byte-exact for every `Texture` record the decompiler reads. A
subset of UI streams used to error out before producing XML — now fixed (see §6 / finding
[0041](../findings/0041-ui-stream-decompile-offset-out-of-bounds-is-undecompressed-bin.md)). A `SKIP` line (on an
older build) tells you exactly which records didn't come out; that's the §6 gap, not a mistake in your command.

---

## ⚡ The one-command way — browse everything as a gallery (`openwrath ui-gallery`)

The loops in §2–§3 are the raw mechanism. If you just want to **see the art to redesign it** (e.g. restyling a
community client to match C&C), one command does the whole stream set at once — enumerate → byte-exact DDS → PNG +
thumbnails → a labeled, scrollable **`index.html` contact sheet**:

```sh
openwrath ui-gallery                       # default scope: the menu + multiplayer shell streams (§5)
openwrath ui-gallery --stream mainmenu     # one (or several) specific streams; repeatable
openwrath ui-gallery --all                 # EVERY UI/apt stream (all 168 — slow)
```

It prints an **honest coverage report** — records *found* / PNGs *produced* / listed-as-*reference* /
*skipped-with-reason* (no silent drops) — and writes everything to a **gitignored local dir** (`blender/tests/
fixtures/local/ui-gallery/`, or pass `--out <dir>`). Open the `index.html` in any browser; each tile is labeled
**name · type · stream · W×H · format** and links the full PNG and the source DDS.

**Two honest DDS→PNG tiers (invariant 3 — one pixel decoder):**
- **Uncompressed ARGB8888** — what the KW **menu/UI** art is (§3) — is converted by a **pure-stdlib rewrap** (a
  format repack of already-uncompressed pixels, *not* a decoder). This needs **no Blender and no Pillow** — it works
  on a bare WSL install. This covers the menu/UI need with zero extra dependencies.
- **Compressed (DXT/BC)** textures are handed to **headless Blender** (the sanctioned DDS pixel decoder;
  `bpy.data.images.load`), one batch for all of them. If `blender` isn't on `PATH`, those are kept as **DDS only** and
  **listed with a reason** (never dropped) — open the `.dds` directly, or install Blender for the PNG preview.

**What the gallery is (and isn't):**
- The **DDS files are the byte-exact asset** (findings [0022](../findings/0022-packedtextureimage-ondemandtextureimage-byte-exact.md)/[0024](../findings/0024-texture-ondemandtexture-byte-exact-shipped-payload-passthrough.md)); each PNG is a **lossy-for-view** convenience. The gallery never re-encodes the asset.
- `OnDemandTexture` records carry **no payload** (their pixels stream / live as a loose file) — they're **listed as
  references**, not failures.
- `PackedTextureImage` / `OnDemandTextureImage` are **named sub-rectangles of an atlas `Texture`** — the atlas is
  extracted above and each sub-image is **catalogued (name → atlas)**; per-crop extraction is a planned v2.
- The 18-stream decode gap is **fixed** (finding [0041](../findings/0041-ui-stream-decompile-offset-out-of-bounds-is-undecompressed-bin.md)) — all 62/62 menu+MP textures convert.
- This is **extract + view only** — edit the PNGs in your own image editor. (Patching *new* textures back into KW is a
  separate, stated-tier capability — see the texture-edit tutorial.)

**Count-reconciliation (verify, don't trust):** the gallery's `Texture` count for a stream equals
`openwrath find "" --stream <stream> --type Texture` — same enumerator, so no record vanishes.

The sections below (§4 raw apt, §5 inventory) remain the way to pull the `.apt` layout and to see the per-stream
counts; the gallery is just the fast path to the **images**.

---

## 4. (B) Extract the `.apt` / `.const` / `.dat` menu layout → raw bytes

The apt triplet lives in the `AptAptData` / `AptConstData` / `AptDatData` records as a base64 `File="…"` blob. Decode
it to recover the original files byte-for-byte:

```sh
decode_apt () {   # decode_apt <stream> <Instance> <AptAptData|AptConstData|AptDatData> <outfile>
  openwrath inspect "$2" --stream "$1" --type "$3" 2>/dev/null \
    | python3 -c "import sys,base64,re; m=re.search(r'File=\"([A-Za-z0-9+/=]+)\"',sys.stdin.read());
open('$4','wb').write(base64.b64decode(m.group(1))) if m else print('no File= blob (raw/err fallback — see §6)')"
}
decode_apt mainmenu MainMenu_apt   AptAptData   "$UI/MainMenu.apt"
decode_apt mainmenu MainMenu_const AptConstData "$UI/MainMenu.const"
decode_apt mainmenu MainMenu_dat   AptDatData   "$UI/MainMenu.dat"
```

You now hold the raw `MainMenu.apt` (`"Apt Data:…"`), `MainMenu.const`, and `MainMenu.dat`. **OpenWrath does not
decode the apt bytecode** — it is EA's ActionScript-derived menu format. To actually read/edit the layouts, feed these
to an apt toolchain (e.g. **OpenSAGE**'s apt tooling). OpenWrath's job here is faithful extraction, not apt authoring.

### Raw fallback — the whole compiled stream

If a stream is in the §6 gap (no clean `File=` / `<Payload>`), or you just want the untouched container, pull the
compiled quartet straight out of `Apt.big` with the BIG extractor. The archive uses backslash paths, so match on a
plain name fragment:

```sh
GI="$(python3 -c "import tomllib;print(tomllib.load(open('$HOME/.config/openwrath/config.toml','rb'))['paths']['game_install'])")"
python3 modkit/lib/bigextract.py "$GI/Core/1.0/Apt.big" "mainmenu." "$UI/raw"
#  -> raw/mainmenu.bin (compiled stream) + .imp + .manifest + .relo
```

(Use `python3 modkit/lib/biglist.py "$GI/Core/1.0/Apt.big" <fragment>` to list before extracting.) The `.bin` is the
same compiled stream OpenWrath reads via `--stream`; it's the honest raw source for anything the typed decompile can't
yet parse.

---

## 5. Inventory — the main-menu + multiplayer-menu UI

The two tables below are the menu/MP shell set (verified counts, this machine's 1.3 install). **`DDS ok` / `DDS fail`
is how many `Texture` records decompiled to a byte-exact DDS vs. hit the former §6 gap (now fixed — finding 0041).**
`apt-triplet`: `clean` = the
`.apt/.const/.dat` decode to clean `File=` bytes; `raw` = they fall back to a recoverable `<RawAsset>` blob; `err` =
the stream's records error before emitting XML. All streams live in `Core/1.0/Apt.big` as `data\aptui\<stream>.bin`.

### Main menu / shell

| stream (`--stream`) | textures | DDS ok | DDS fail | geometry | apt-triplet |
|---|---|---|---|---|---|
| `mainmenu` | 10 | 10 | 0 | 107 | clean |
| `mainmenudemo` | 3 | 3 | 0 | 71 | clean |
| `mainmenuspectator` | 3 | 3 | 0 | 32 | clean |
| `shellcontent` | 1 | 1 | 0 | 31 | clean |
| `shellbuttons` | 1 | 1 | 0 | 14 | clean |
| `menuframeandbg` | 0 | 0 | 0 | 0 | clean |
| `menuexport` | 4 | 4 | 0 | 155 | clean |
| `options` | 4 | 4 | 0 | 40 | clean |
| `profilemanager` | 2 | 2 | 0 | 26 | clean |
| `profilestats` | 3 | 3 | 0 | 23 | clean |
| `saveload` | 2 | 2 | 0 | 17 | clean |
| `rankadvancement` | 3 | 3 | 0 | 22 | clean |
| **totals (12 streams)** | **36** | **36** | **0** | **538** | |

### Multiplayer / online

| stream (`--stream`) | textures | DDS ok | DDS fail | geometry | apt-triplet |
|---|---|---|---|---|---|
| `mpgamesetup` | 2 | 2 | 0 | 99 | clean |
| `mpgamesetup_playerslistmatrix` | 2 | 2 | 0 | 188 | clean |
| `lanlobby` | 1 | 1 | 0 | 5 | clean |
| `lanopenplay` | 1 | 1 | 0 | 3 | clean |
| `skirmish` | 1 | 1 | 0 | 4 | clean |
| `skirmishopenplay` | 1 | 1 | 0 | 2 | clean |
| `onlineshell` | 2 | 2 | 0 | 12 | clean |
| `onlinehome` | 2 | 2 | 0 | 10 | clean |
| `onlinelogin` | 3 | 3 | 0 | 22 | clean |
| `onlineopenplay` | 1 | 1 | 0 | 23 | clean |
| `onlinequickmatch` | 2 | 2 | 0 | 18 | clean |
| `playervoting` | 0 | 0 | 0 | 13 | clean |
| `reputationvoting` | 2 | 2 | 0 | 11 | clean |
| `gamecastrating` | 2 | 2 | 0 | 11 | clean |
| `disconnectscreen` | 1 | 1 | 0 | 7 | clean |
| `connections` | 1 | 1 | 0 | 16 | clean |
| `messenger` | 1 | 1 | 0 | 84 | clean |
| `messengerbutton` | 1 | 1 | 0 | 12 | clean |
| **totals (18 streams)** | **26** | **26** | **0** | **540** | |

> This is a curated **menu + MP** slice. The same recipe works on **all 155** `aptui` streams — e.g. the in-match HUD
> (`tacticalhud*`), the campaign/metagame shells (`metagame*`, `missionselect`), loadscreens (`loadscreen*`). Run
> `openwrath streams --all` and apply §2–§4 to any of them.

---

## 6. Honest coverage — what comes out clean, raw, or not at all

| category | tier | status |
|---|---|---|
| `Texture` records → DDS | **byte-exact** | **62 / 62** menu+MP textures (100%) decode to a byte-exact DDS. (Was 44/62 — the 18-stream gap was fixed; see below.) |
| `.apt` / `.const` / `.dat` | **raw-only** | Clean `File=` bytes for every menu/MP stream now (the gap below also blocked the apt triplet). The **apt format itself is not decoded** by OpenWrath — pair with OpenSAGE / an apt tool. |
| `AptGeometryData` (vector shapes) | **record-only** | Named + enumerated; not a standard image/model export. |
| UI-definition records | **not modeled** | Any pure UI-definition data OpenWrath can name/raw but does not cleanly round-trip. |

**The former §6 gap — FIXED (finding [0041](../findings/0041-ui-stream-decompile-offset-out-of-bounds-is-undecompressed-bin.md)).**
Previously a subset of UI streams failed to decompile *per stream*: the decompiler reported `Offset and length were
out of bounds` (textures) or a `datablob … past instance end` desync (apt), and those streams produced **no XML**.
Root cause: those streams ship a **raw `.manifest` beside a RefPack-compressed `.bin`**, and the extractor only
decompressed the siblings when the *manifest* was compressed — so the still-compressed `.bin` was fed to the
decompiler and its slice overran. The fix decompresses **each** buffer on its own signature, and all 15 streams
(`shellbuttons`, `saveload`, `menuframeandbg`, `playervoting`, `lanlobby`, `lanopenplay`, `skirmish`,
`skirmishopenplay`, `onlineshell`, `onlinehome`, `reputationvoting`, `gamecastrating`, `disconnectscreen`,
`connections`, `messengerbutton`) now decode cleanly — their textures carve to **byte-exact DDS** and their apt
triplets to clean `File=` bytes. If you are on an older build and still see a `SKIP`, the texture bytes are inside the
compiled `.bin` — pull it raw with §4's `bigextract` — but do not treat a `SKIP` as "no asset there."

**Authoring vs. extracting.** Everything above is *extraction* (reading EA's shipped bytes — byte-decidable). Making
*new* menu textures is a separate, **stated-tier** job (EA's DXT compressor isn't bit-reproducible); see
`docs/design/verification-blind-spots.md` §4 and the texture-edit tutorial.

---

## 7. Zero-EA checklist (before you share anything)

- ✅ You are sharing **this guide**, never the extracted files. The `$UI` output is EA's bytes — local-only.
- ✅ The install was read **read-only**; nothing in `game_install` was modified.
- ✅ `git status` in the OpenWrath repo shows **only this doc** (and the tutorials index) — **no `.dds`, `.apt`,
  `.bin`, or other asset bytes**. If you see asset files staged, your `$UI` is inside the repo — move it out.

That's the whole deal: the tooling and the exact steps travel; the assets never do.
