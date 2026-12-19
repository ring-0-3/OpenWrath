# How the OpenWrath binary is built — provenance & reproducibility

*"Correctness is a decidable property, not a claim."* — that applies to the binary itself. This page
tells you **exactly** how the prebuilt `engine/` binaries are produced, so you can rebuild them from
source and confirm, byte-for-byte, that the download matches what the public source compiles to. Nothing
here asks you to trust us. Every claim ends in a command you can run.

See also [SECURITY.md](SECURITY.md) — what the binary does (and does not do) over the network and on disk.

---

## 1. What the prebuilt release is

A release bundle (`openwrath-<version>-<rid>.tar.gz`) contains:

| Part | What it is |
|------|------------|
| `engine/` | The C# compiler (`BinaryAssetBuilder`) + decompiler (`bab-decompile`), **self-contained**: the entire .NET runtime is bundled. No .NET install, no build step. |
| `modkit/`, `pytools/`, `tools/` | The Python CLI (`openwrath`) and helper scripts — plain, readable text. |
| `docs/`, `onboarding/`, `README.md`, `SETUP.md`, `LICENSE`, `NOTICE.md` | Documentation and licensing. |
| `SHA256SUMS.engine`, `BUILDINFO.txt` | Checksums of every engine file + the commit/RID/SDK it was built from. |

**It contains ZERO EA / Kane's Wrath content.** No game data, no EA schemas, no streams. You bring your
own legally-owned files; the binary only ever reads the ones you point it at. (`git ls-files` is the
allow-list the build script stages from — it cannot pick up untracked or game files.)

The only remaining prerequisite to *run* the CLI is **Python ≥ 3.11**. The engine itself needs nothing —
not even `libicu` (see §3, InvariantGlobalization).

---

## 2. The one command that builds it

```
tools/build-release.sh [RID] [VERSION]      # e.g. tools/build-release.sh linux-x64
```

That script *is* the provenance: it has no hidden steps, prints everything it does, and refuses to
pretend a dirty tree is reproducible (it prints `dirty: YES` if your checkout has uncommitted changes).
It performs, in order:

1. `dotnet publish source/BinaryAssetBuilder/BinaryAssetBuilder.csproj` — **self-contained** for the RID.
2. `dotnet publish source/bab-decompile/bab-decompile.csproj` — same.
3. `dotnet build source/BinaryAssetBuilder.sln` then copy the four **runtime-loaded plugins**
   (`XmlCompiler`, `W3XCompiler`, `AudioCompiler`, `GameDataVerifier`) next to the host. The host loads
   these *by name* at runtime (via `BinaryAssetBuilder.cfg`), not as references, so a plain publish omits
   them — they must be staged explicitly. They are pure IL (portable across RIDs).
4. Stage the Python CLI + tools + docs — **git-tracked files only**, so no build junk and no EA content.
5. Write `SHA256SUMS.engine` + `BUILDINFO.txt`, then tar it up with a top-level `.sha256`.

---

## 3. The exact build configuration (and *why* each flag)

```
dotnet publish <project> \
  -c Debug -p:Platform=x64 \                 # the KANESWRATH configuration — see below
  -r <rid> --self-contained true \           # bundle the whole .NET runtime: no install needed to run
  -p:InvariantGlobalization=true \           # no ICU dependency; proven output-identical (see the gate)
  -p:DebugType=none -p:DebugSymbols=false \  # no PDBs in the release
  -p:Deterministic=true                      # reproducible IL
```

**`-c Debug` is not a mistake — it is the Kane's Wrath configuration.** In
`source/SageBinaryData/SageBinaryData.csproj`, `Debug|x64` defines **`KANESWRATH`** while the stock
`Release|x64` defines `WIN32` (the Tiberium Wars variant). 50 source files are guarded by
`#if KANESWRATH`; the `Release` config omits them and **does not compile for Kane's Wrath**. Confirm it:

```
grep -c KANESWRATH source/SageBinaryData/SageBinaryData.csproj      # the Debug|x64 define
grep -rl '#if.*KANESWRATH' source --include='*.cs' | wc -l          # ~50 files depend on it
```

**`InvariantGlobalization=true`** is what lets the binary run with *nothing* installed (not even libicu).
It is safe to force because the engine only ever requests the **invariant** culture (it is a
deterministic, culture-independent byte compiler). This is not an assertion — it is proven by the
byte-exact gate in §5: the same assets round-trip identically with it on.

---

## 4. Reproducing it yourself (bit-for-bit)

The managed IL is deterministic, so **the same commit built with the same .NET SDK produces the same
engine bytes.** The release records both:

```
cat BUILDINFO.txt            # commit, rid, dotnet-sdk, version
```

To reproduce and compare:

```
git clone <openwrath repo> && cd cnc-kw-bab
git checkout <commit from BUILDINFO.txt>
dotnet --version                         # must match BUILDINFO.txt's dotnet-sdk line
tools/build-release.sh <rid> <version>
# now diff the checksums:
diff <(sort dist/openwrath-<version>-<rid>/SHA256SUMS.engine) \
     <(sort <the-release-you-downloaded>/SHA256SUMS.engine)
```

The managed assemblies (`*.dll` built from this repo's `source/`) reproduce exactly. The bundled runtime
files are Microsoft's official .NET for that RID, fixed by the SDK version — so pin the SDK to match
`BUILDINFO.txt`. This release was built with **.NET SDK 10.0.302** (targeting `net8.0`).

Verify a download's integrity without rebuilding:

```
cd <release>/engine && sha256sum -c ../SHA256SUMS.engine
```

---

## 5. The acceptance gate — correctness is decidable

A release is not accepted on "it compiled." It must produce **byte-exact** output versus EA's shipped
bytes, run by a binary with **no .NET available**:

```
tools/verify-release.sh dist/openwrath-<version>-<rid>/engine
```

This runs the round-trip oracle (`tools/roundtrip.sh`) against the released engine while a tripwire
shadows `dotnet` — if the engine reaches for a system .NET, the run fails loudly. A pass means both
`byte_exact=N  fail=0` **and** the tripwire never fired. (Reference run, linux-x64: `GlobalData/Armor.xml`
→ `total=207 byte_exact=207 fail=0`, dotnet tripwired.)

---

## 6. What you are trusting, precisely

- **The C# source** — all of it is in `source/` (1,100+ files, ~62k lines) and compiles to the managed
  DLLs in the bundle. You can read every line. Nothing is fetched or generated at build time beyond NuGet
  restore of the pinned .NET runtime packages.
- **Microsoft's .NET runtime** — the self-contained files are the official runtime for your RID, pulled
  by `dotnet` from NuGet and pinned by the SDK version. They are identical to what any .NET app ships.
- **Nothing else.** No post-build fetch, no obfuscation, no native blobs we authored (the one native
  piece, `audio.dll`, is Windows-only and is *not* shipped in linux builds; the AudioCompiler plugin
  self-skips on Linux).

If any of that worries you: build it yourself (§4) and diff the checksums. That is the whole point.
