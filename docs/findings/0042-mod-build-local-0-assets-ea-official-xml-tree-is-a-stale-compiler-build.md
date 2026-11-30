# 0042 — `mod build-local` "0 local assets" was a case-insensitive path resolver that didn't backtrack across case-sibling dirs

> **CORRECTION (2026-11-30):** the original diagnosis below — "a stale/incremental compiler build" — was **WRONG.**
> An agent run **on the actual failing Windows/WSL box** proved the `ee07a16` case-insensitive resolver *was* built
> and present, but was itself **buggy**: `CaseInsensitivePath.Resolve` (and its Python twin `_ci_resolve_disk`) walked
> the path **greedily**, taking the first case-insensitive match per segment with **no backtracking**. The real trigger
> is **two directories differing only by case** — on that box, the repo at `~/openwrath` and the mod projects at
> `~/OpenWrath/projects`: the compiler's lower-cased `~/openwrath/projects/…` matched the *repo* dir at `openwrath`,
> found no `projects` inside it, dead-ended, and returned the broken path → the mod's **own source file** loaded empty →
> 0 local assets. Fixed in **`a4c7d1a`** (depth-first over case-variants, exact-case first, backtrack on dead end;
> C# + the Python twin + a regression test). The maintainer's box couldn't reproduce it because it has no case-sibling
> dir pair — which is exactly why the stale-build theory looked plausible. The diagnostic this finding added is still
> useful, but its "rebuild the compiler" message is being corrected to also check the project's own source resolves
> (it was misdirecting). The original (incorrect) analysis is retained below for the record.

**Status:** CORRECTED — real cause was a resolver backtracking bug (fix `a4c7d1a`), not a stale build (2026-11-30).
~~ROOT-CAUSED + guarded (2026-11-29): the user-facing failure is reproduced *exactly* by a build without the
case-insensitive `<Include>` resolution (`ee07a16`) — i.e. a stale/incremental compiler build.~~ **Superseded by the
correction above.** (This finding did add a loud diagnostic + a regression test + the WSL doc note.)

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
