# 0041 — the UI-stream "Offset and length were out of bounds" is an un-decompressed `.bin` (FIXED, byte-exact)

**Status:** FIXED (2026-11-28). **Bucket A** (real, fixable to byte-exact): the texture bytes are physically present
and decode correctly — the failure was that the compiler was handed a still-**RefPack-compressed** `.bin`. ~18 of the
62 menu/MP UI streams failed to yield any XML; all now decompile, and the carved textures are **byte-exact** vs the
shipped bytes. No decode/offset math was changed and no regression: the whole `Texture` corpus still round-trips
**1575/1575** byte-exact.

## Symptom (reproduced, decidable)

```
$ openwrath inspect apt_ShellButtons_1 --stream shellbuttons --type Texture
inspect: reading 'apt_ShellButtons_1' from stream 'shellbuttons' in Apt.big
error: decompile produced no XML for 'apt_ShellButtons_1'.
stream: 18 assets  (writing: /tmp/openwrath-inspect-…)
error: Offset and length were out of bounds for the array or count is greater than
       the number of elements from index to the end of the source collection.
```

The error is **per stream, all-or-nothing**: a stream is either fully clean or fully affected, and the message is a
raw .NET `ArgumentException` (`Buffer.BlockCopy`), **not** our `DesyncException`. The reporter's companion symptom —
apt records showing `datablob … past instance end` on the same streams — is the **same** cause (see below), not a
separate apt desync.

## Root cause (byte-decided, not theorised)

Each of a stream's four buffers (`.manifest` / `.bin` / `.relo` / `.imp`) is **independently** RefPack-compressed-or-not
inside `Apt.big`. The affected UI streams ship a **RAW `.manifest` beside a COMPRESSED `.bin`**:

| stream | `.manifest` first 4 | `.bin` first 4 | manifest ΣInstanceDataSize+4 | `.bin` compressed | `.bin` decompressed |
|---|---|---|---|---|---|
| shellbuttons (affected) | `00 01 05 00` (raw v5) | `10 FB 08 B1` (RefPack) | 569620 | 88950 | **569620** |
| saveload (affected)     | `00 01 05 00` (raw v5) | `10 FB 60 AB` (RefPack) | 6335428 | 108016 | **6335428** |
| mainmenu (clean)        | `10 FB 00 22` (RefPack) | `90 FB 01 0A` (RefPack) | 17435044 | 4901966 | **17435044** |

The manifest's summed `InstanceDataSize` (+4 prefix) equals the **decompressed** `.bin` size, never the compressed one.

The CLI `cmd_inspect` preflight decompressed the sibling buffers **only when the *manifest* was RefPack**
(`modkit/openwrath`, the `if refpack.is_refpack(man.read_bytes()):` gate). For a clean stream (compressed manifest)
all four got decompressed and everything worked. For an affected stream (raw manifest) the gate was false, so the
still-**compressed** `.bin` was handed to the decompiler. `LinkedStreamReader.Read` then sliced the manifest-declared
sizes (totalling the *decompressed* length, 569620) out of the 88950-byte compressed buffer — `Buffer.BlockCopy`
overran it and threw.

### Where the throw escaped the per-asset contract

`AssetDecompiler.DecompileElement` catches `DesyncException` **and** `Exception` per asset → `<RawAsset>`
(`AssetDecompiler.cs:111-120`), so "one bad asset" can never abort a stream. But `LinkedStreamReader.Read` is a
**lazy iterator**: its `Slice` runs inside the `foreach` `MoveNext()` in `DecompileStream` (`Program.cs`), **outside**
`DecompileElement`'s try/catch. The overrun propagated past the per-asset guard, up through `DecompileStream` (no loop
guard), to `Main`'s top-level `catch` → the whole stream produced no XML. That is why it was whole-stream, not
per-asset — exactly the localisation the brief predicted (throw at stream framing, not per-asset).

## Bucket verdict — A (real bug, fixable to byte-exact)

The discriminator from the brief: is a valid DDS physically present in the raw `.bin`? **Yes.** After decompressing
`shellbuttons.bin`, the `Texture` record's `<Payload>` decodes to a **524416-byte blob whose first 4 bytes are
`DDS `**, and that exact blob is present verbatim in the decompressed `.bin` at offset 45204 (and, as expected, is
**absent** from the compressed `.bin`). The bytes exist and the existing 0024 pass-through decodes them correctly —
the only defect was feeding the reader compressed input. This is **not** Bucket B (foreign/variant layout): the record
shape is the standard shipped `Texture` (`{BaseAssetType Base; DataBlob Payload}`, finding 0024).

## Fix

1. **Primary (the user-facing bug) — `modkit/openwrath`:** decompress **each** stream buffer on its **own** RefPack
   signature, never gate the set on one buffer. Extracted the per-buffer rule into one testable helper
   `decompress_stream_buffers(bufs)` (single source, invariant 3 — the same per-buffer rule `cmd_verify` and
   `_decompress_base_stream` already used); `cmd_inspect` creates its raw work-dir when **any** buffer is compressed.
2. **Defensive (never let the cryptic crash recur) — `source/bab-decompile/Program.cs`:** `DecompileStream` now
   sniffs the first 2 bytes of `.bin/.relo/.imp` and, if any is RefPack, **fails with a clear, actionable message**
   ("stream buffer … is RefPack-compressed … decompress first; see finding 0041"), mirroring `Manifest.Load`'s
   existing RefPack refusal. This converts a mystery `Buffer.BlockCopy` overrun into the real cause; it **never**
   silences a desync (invariant 2 — the bounds authority / comparator were not touched).

No decode offset math, no schema, no BYO file, and no comparator was changed.

## Verification (decidable gate — green)

- **All 15 reported affected streams now decompile via the real CLI** (`openwrath inspect`): the 13 with textures emit
  a `<Payload>` beginning `RERTI…` (base64 `DDS `); the 2 zero-texture "err" streams (`menuframeandbg`,
  `playervoting`) decode their apt records cleanly. The apt `datablob … past instance end` desync is **gone** — it was
  the same compressed-buffer bug.
- **Affected carves are valid + byte-exact:** every `Texture` across `shellbuttons` (1), `saveload` (2),
  `onlineshell` (2) carves to a `DDS `-magic blob found **verbatim** in the independently decompressed `.bin`
  (payloads 192 B – 4.19 MB).
- **No regression (decode):** `decompile-stream --type 21e727da` on shipped `static_common` still reports
  **1575 ok, raw=0** (single TypeHash `0xb30f14db`) — identical to 0024.
- **No regression (recompile):** full `tools/roundtrip.sh --from-binary` on sampled shipped textures
  (`ABBHive_D` / `ABBHive_NRM` / `ABBHive_SPM`) = **BYTEEXACT** (`exact=1 … sizediff=0 missing=0` each); `inputs.sha256`
  preflight clean (632/632).
- **`schema-selftest` 3/3 PASS** (incl. the Texture `<Payload>` guard + its negative control); clean `dotnet build`
  (0 errors).
- **CLI tests:** `modkit/tests/test_openwrath.py` **60/60** (adds
  `test_decompress_stream_buffers_handles_mixed_compression`, a synthetic raw-manifest + compressed-`.bin` regression
  test — no EA bytes).

## Scope / honesty

- **Sampled vs assumed:** the 15 affected streams were each re-run end-to-end (not assumed). Byte-exact-in-`.bin` was
  spot-checked on 3 streams / 5 textures spanning 192 B–4.19 MB; the carve mechanism is the unchanged 0024
  pass-through, so the remainder inherit its proof. The no-regression `Texture` round-trip is whole-corpus (1575) on
  `static_common` only — not a whole-*game* guarantee.
- This fix is about **supplying the correct (decompressed) bytes**, not new format knowledge. TypeHash remains
  harvested-not-oracle-verified (the comparator wildcards it — see `verification-blind-spots.md`).
- Authoring *new* textures stays **stated-tier** (EA's DXT compressor isn't bit-reproducible) — unchanged by this.

## Credit

Bytes are the reader's own retail KW 1.3 install, read-only; no EA content is committed (zero-EA `git status`
verified). No community content used.
