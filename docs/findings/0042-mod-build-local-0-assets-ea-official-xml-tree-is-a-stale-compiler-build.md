# 0042 — `mod build-local` "0 local assets" against the EA-official `--with-xml` tree is a STALE compiler build (not a code bug)

**Status:** ROOT-CAUSED + guarded (2026-11-29). **The compiler fix already exists in HEAD and works.** The user-facing
failure ("`mod build-local`/`bake` collects 0 local assets, only with EA's official `fetch-sdk --with-xml` XML tree") is
reproduced **exactly** by running a `BinaryAssetBuilder` build *without* the case-insensitive `<Include>` resolution
(commit `ee07a16`) — i.e. a **stale / incremental compiler build**. No new compiler change was needed; this finding adds
a **loud, actionable diagnostic** (the silent 0 is now an explicit "rebuild the compiler" error) + a regression test +
the WSL doc note.

## Symptom (the user's `--debug` log, after the manifest fix)

```
compiling MammothTankShellWarhead.xml (1 overrides: MammothTankShellWarhead)
Loading 'file:///.../mammothpunch/src/mammothtankshellwarhead.xml'.     <- source path LOWER-CASED
Generating stream: mammothtankshellwarhead                              <- 0 entries, no assets dir
```

Tells: (a) paths are **lower-cased** in the log; (b) there is **no line loading `GlobalData/Weapon.xml`** — the
override's `<Include type="instance" source="DATA:GlobalData/Weapon.xml">` never loaded, so the `inheritFrom`-self base
is absent → nothing to override → 0 local assets. It fails **only** with EA's official `Kanes Wrath/Xml` tree; the
community `KanesWrathXMLFiles` tree builds `1 replaced`.

## Root cause (byte-/build-decided, not theorised)

The SAGE compiler **lower-cases every path** (a Windows case-insensitive-filesystem assumption) before `File.Exists`.
On a **case-sensitive** filesystem the lower-cased `DATA:GlobalData/Weapon.xml` → `.../globaldata/weapon.xml` does **not
match** EA's **mixed-case** `GlobalData/Weapon.xml`, so:

- `LoadXml` falls back to an **empty** `<AssetDeclaration/>` (no error) for the include, and
- `ProcessIncludedDocuments` finds the include "not found" and (at the default `ErrorLevel 0`) **treats it as empty**.

The base `MammothTankShellWarhead` is therefore never present, the `inheritFrom="MammothTankShellWarhead"` self-override
merges onto nothing, and the compile emits **0 entries** — silently.

**Why only the EA tree, only on that box:** the community `KanesWrathXMLFiles` tree a user already had may be
lower-cased (or they're on a different FS), so the lower-cased lookup matches it directly and never exercises the
case-resolver. EA's official tree is mixed-case (`GlobalData/`, `AptUI/`, …), so it *requires* the case-insensitive
resolver to be active.

### The fix already exists — and is proven load-bearing

`CaseInsensitivePath.Resolve` (used by `SessionCache.TryGetFileItem`, `FileNameResolver.SearchPaths`,
`AssetDeclarationDocument.LoadXml`) resolves a lower-cased path back to its real on-disk casing segment-by-segment
(commits `ee07a16`, and the schema-side `d03c8d5`). Both are in HEAD.

**Decisive experiment (this box, native Linux = case-sensitive FS, EA official `Kanes Wrath/Xml` as `sdk`):**

| compiler build | `mod build-local` on a `MammothTankShellWarhead` override |
|---|---|
| **fix active** (HEAD, rebuilt) | `Loading '.../GlobalData/Weapon.xml'` (real casing) → **1 replaced** ✓ |
| **fix disabled** (`CaseInsensitivePath.Resolve` → passthrough, rebuilt) | `Loading '.../src/mammothtankshellwarhead.xml'`, **no** Weapon.xml load, `Generating stream: mammothtankshellwarhead` **0 entries**, assets dir absent — **the user's exact symptom** |

So the cause is definitively the case-sensitive include lookup, and the current code fixes it. The community tree also
builds `1 replaced` with the fix active — **both trees work on a correctly-built compiler.** The user's box differs only
in that its compiled `Debug/BinaryAssetBuilder*.dll` do **not** carry `ee07a16` (a stale clone, or an incremental
`dotnet build` that didn't propagate the `Core` change). `Debug/` is git-ignored — users build it themselves — so a
stale build is the likely state after a `git pull` without a rebuild.

## What this finding changes (no compiler change)

The silent 0 was the real defect: a missing base `<Include>` produced **no visible error** (the compiler swallowed it;
`build-local` only reported the downstream "did not collect"). Now the modkit **names the cause and the remedy**:

- `modkit/openwrath` — when a declared self-override collects **0** assets, `_diagnose_base_includes(src, sdk)` checks
  each `<Include>` base against the SDK tree and appends a precise line to the (already-loud) `build-local`/`bake`
  error:
  - base file exists but only at a **different case** than the compiler's lower-cased lookup → *"your
    BinaryAssetBuilder build is NOT resolving includes case-insensitively — the signature of a stale/incremental
    compiler build. REBUILD: `tools/setup.sh` …"*;
  - base file **absent** from the tree → *"point `sdk` at a COMPLETE tree — the community KanesWrathXMLFiles, or
    `openwrath fetch-sdk --with-xml`."*
  - `_ci_resolve_disk` is the Python mirror of the compiler's `CaseInsensitivePath.Resolve` (invariant 3: same rule);
    `_include_target_path` factors the include→path mapping shared with the existing define-harvester.
- Guarded so it **only** runs on the already-failing (0-collected) path and **never false-fires** on a lower-case tree
  (where the compiler is fine). Verified: the community-tree build stays `1 replaced` with no nag.

## Tests

- `modkit/tests/test_openwrath.py` — `test_ci_resolve_disk_mirrors_compiler_case_resolution`,
  `test_diagnose_base_includes_names_stale_build_on_mixed_case_tree`,
  `test_diagnose_base_includes_silent_on_lowercase_tree`,
  `test_diagnose_base_includes_names_missing_base_on_incomplete_tree` (103 passed, 0 failed).
- `tools/schema-overlay-gate.sh` — PASS (already guards the **schema**-include case resolution; the asset-include
  resolver has no direct C# unit test — it is covered by the Python mirror + the end-to-end build-local above; this gap
  is stated honestly).

## What the user should do RIGHT NOW

**Rebuild the compiler**, then retry:

```bash
cd ~/cnc-kw-bab && git pull
tools/setup.sh            # or: dotnet build source/BinaryAssetBuilder.sln -c Debug -p:Platform=x64
openwrath mod build-local <project>
```

With a rebuilt compiler, **both** the EA-official `fetch-sdk --with-xml` tree and the community `KanesWrathXMLFiles`
tree build the override to a local asset. (A lower-cased SDK tree would also sidestep the trap, but a rebuild is the
correct fix — don't rename the BYO SDK tree; invariant 1.)
