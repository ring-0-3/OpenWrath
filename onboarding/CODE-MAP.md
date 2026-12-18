# Code map — reading & navigating the OpenWrath codebase

This is the companion to [`onboarding/README.md`](README.md). That one gets you *doing* (drive the tool, make a
tiny mod). This one gets you *reading the code* — the languages, the source tree, the two pipelines, and the
handful of abstractions you'll keep meeting — so you can eventually maintain OpenWrath without AI help.

**One rule first: the code is the ground truth.** Diagrams, this doc, and any AI explanation are *schematic* —
representative, not authoritative. Every file/class/method named here was real when this was written, but code
moves: before you rely on a name, open it (`git grep`). If a name here is stale, that's a bug in this doc — fix it.

---

## 1. The 10,000-ft architecture

Two languages, each with a clear job:

- **C# — the engine.** The byte-faithful **compiler** (`BinaryAssetBuilder`) and the lossless **decompiler**
  (`bab-decompile`). This is where the format knowledge lives.
- **Python — the modkit + gates.** Archive/stream utilities (`pytools/`), the mod-authoring CLI (`modkit/`), and
  the correctness gates (`tools/`). Thin orchestration over the engine, never a fork of the format logic.

```
authoring XML  --[ BinaryAssetBuilder (C#, compiler) ]-->  compiled stream (.bin/.manifest/.relo/.imp [+RefPack, .big])
compiled stream  --[ bab-decompile (C#, decompiler) ]-->  authoring XML        (the structural inverse)
                 the gate: decompile -> recompile -> byte-compare vs shipped   (tools/roundtrip.sh)
```

Two entry points to open first:

- Compiler: [`source/BinaryAssetBuilder/BinaryAssetBuilder/Program.cs`](../source/BinaryAssetBuilder/BinaryAssetBuilder/Program.cs)
- Decompiler: [`source/bab-decompile/Program.cs`](../source/bab-decompile/Program.cs)

---

## 2. C# you need — just enough to *read* the engine

You need reading fluency, not advanced C#. There's no async/web/UI here. Focus on:

- **Binary I/O**: `BinaryReader`/`BinaryWriter`, `Stream`, `byte[]`, `Span<T>`, `BitConverter`, endianness, and
  struct layout (`[StructLayout]`). This is the whole game — records are structs serialized at offsets.
- **Classes, properties, methods, `enum`s, `interface`s** and simple **generics** — the per-type marshalers are
  dispatched through interfaces/plugins (`IAssetBuilderPlugin`).
- **Pattern matching**, **nullable reference types**, and **LINQ** (walking collections of records/fields).
- **`System.Xml` / `XmlSchemaSet`** — the schema layer is built on this (`SchemaSet`).
- **Hashing + bit ops** — `FastHash`, the StringHash machinery, and the RefPack tell (`byte[1] == 0xFB`).

Good way in: read one small, self-contained asset end to end — e.g. `ArmorTemplate`
([struct](../source/SageBinaryData/SageBinaryData/ArmorTemplate.cs) /
[marshaler](../source/BinaryAssetBuilder.XmlCompiler/)) — before touching the W3D art types.

## 3. Python you need — for the modkit & pytools

- **The `struct` module** (`pack`/`unpack`) — the heart of every binary tool here.
- **`bytes`/`bytearray`**, slicing, offsets, `int.from_bytes`/`to_bytes`; **binary file I/O** (`open(..., 'rb'/'wb')`), `pathlib`.
- **`argparse`** (every CLI tool), `dataclasses`, dict/list comprehensions.
- **`hashlib`** / small custom hashing, and **`subprocess`** (the modkit orchestrates the C# tools).

Again: reading scripts, not frameworks.

---

## 4. The source tree (C#)

The solution is [`source/BinaryAssetBuilder.sln`](../source/BinaryAssetBuilder.sln). Projects:

| Project | What it is |
|---|---|
| **`SageBinaryData/`** (446 files) | The **typed record definitions** — one C# class per asset Type (`ArmorTemplate.cs`, `BaseAssetType.cs`, `VertexDeclaration.cs`, …). This is "the structs." |
| **`BinaryAssetBuilder.XmlCompiler/`** | The **compiler plugin**: [`Plugin.cs`](../source/BinaryAssetBuilder.XmlCompiler/BinaryAssetBuilder/XmlCompiler/Plugin.cs) + ~hundreds of `Marshaler.<Type>.cs` — the per-type XML→bytes marshalers. Note `Marshaler.DataBlob.cs` and `Marshaler.AssetReference.cs`. |
| **`BinaryAssetBuilder.W3XCompiler/`** | The **W3D / art compiler**: `Marshaler.W3D.cs`, `Marshaler.W3DMeshRuntime.cs`, and `W3DMeshProcessor.cs` (the vertex **packer**). |
| **`BinaryAssetBuilder.Decompiler/`** | The **decompiler** (see §6). |
| **`BinaryAssetBuilder.Core/`** | Shared infra: `SageXml/SchemaSet.cs`, `FastHash.cs`, `HashProvider.cs`, `StringHashBin.cs`, `Marshaler.cs` (base), `InstanceDeclaration.cs`, `BinaryStream.cs`, `DocumentProcessor.cs`, `OutputManager.cs`, the plugin interfaces. |
| **`BinaryAssetBuilder/`** | The compiler **executable** (`Program.cs`, `BinaryAssetBuilder.cs`). |
| **`bab-decompile/`** | The decompiler **executable** (`Program.cs`). |
| `BinaryAssetBuilder.Utility`, `.AudioCompiler`, `.TextureCompiler`, `.GameDataVerifier`, `schema-selftest` | Supporting tools/plugins. |

## 5. The core abstractions → where they live

| Abstraction | What it is | Where |
|---|---|---|
| **The stream quartet** | `.bin` (data) / `.manifest` (TOC) / `.relo` (internal refs) / `.imp` (external refs) | written by the compiler's `BinaryStream`/`OutputManager`; read by the decompiler's `Containers/Manifest.cs`, `LinkedStreamReader.cs` |
| **`Type:Instance` + ids** | the asset key; `TypeId = FastHash(name)` | `Core/FastHash.cs`, `Core/InstanceDeclaration.cs`, `InstanceHandle.cs` |
| **StringHash table** | name↔hash harvesting (the GameObject residual) | `Core/StringHashBin.cs`, decompiler `StringHashTable.cs`, `tools/build-stringhashes.sh` |
| **Schema layer** | the XSD type authority (marshal/layout) | compiler `Core/SageXml/SchemaSet.cs`; decompiler `SchemaIndex.cs` |
| **Per-type marshal** | XML↔bytes for each Type | `XmlCompiler/Marshaler.<Type>.cs` (+ the struct in `SageBinaryData/`) |
| **Decompiler read/render** | bytes→XML walk + value rendering | `StructReader.cs`, `ValueRender.cs`, `Containers/AssetInput.cs` (e.g. `ReadBlobBase64`, `RenderUShortList`) |
| **Reference resolution** | relo/imp → names at decompile | `ReferenceResolver.cs`, `TypeRegistry.cs` |
| **Pass-through / DataBlob** | lossy blobs emitted verbatim (DDS, VertexData, anim) | compiler `Marshaler.DataBlob.cs`; decompiler `AssetInput.ReadBlobBase64` |
| **RefPack** | EA's LZ77 (de)compression (`byte[1]==0xFB`) | decompiler `Containers/RefPack.cs`; python `pytools/`, `modkit/lib/refpack.py` |
| **Vertex semantic (un)pack** | the editable-geometry decode/repack | decompiler `StructReader.ReadSemanticVertexData`; `W3XCompiler/W3DMeshProcessor.cs`; `SageBinaryData/VertexDeclaration.cs` |

---

## 6. The two pipelines, traced through real files

**Compile** (`Program.cs` → …):
`Core/DocumentProcessor` loads + validates the XML against `SchemaSet` → dispatches each asset to its
`XmlCompiler/Marshaler.<Type>.cs` (art types via `W3XCompiler`) → `BinaryStream`/`OutputManager` lay out the
record bytes, the manifest entry, and the relo/imp fixups → stream files (optionally RefPack'd, packed into `.big`).

**Decompile** ([`AssetDecompiler.cs`](../source/BinaryAssetBuilder.Decompiler/AssetDecompiler.cs) → …):
`LinkedStreamReader` + `Containers/Manifest` + `Containers/RefPack` read the stream → for each manifest entry,
`SchemaIndex` + `StructReader` walk the record per schema and `ValueRender`/`AssetInput` render values →
`ReferenceResolver` turns relo/imp slots back into `Type:Instance` names → authoring XML. Lossy blocks go out as
base64 `<Payload>` (pass-through), so a recompile is byte-identical.

---

## 7. The Python side

| Dir | What's there |
|---|---|
| **`pytools/`** | BIG4 + stream primitives: `bigextract.py`, `biglist.py`, `pack_big.py`, `big_replace.py`, `extract_asset.py`, `splice_asset.py`, `manifest_names.py`, `manifest_refs.py`, `verify_packer.py`, `clean_decompiled.py`. |
| **`modkit/`** | `openwrath` (the developer CLI) + `lib/`: `build_overlay.py` (sparse `static_mod`), `linked_stream.py`, `insert_asset.py`, `clone_model.py`, `hardpoint.py`, `overlay_diff.py`, `retag_checksum.py`, `skudef_chain.py`, `assemble_complete_stream.py`, `reorder_stream.py`, `refpack.py`. Tests in `modkit/tests/`. |
| **`tools/`** (the gates) | `roundtrip.sh` / `corpus-roundtrip.sh` (the correctness gate), `compare-stream.py` (the comparator), `verify-inputs.py` (input-integrity preflight), `coverage-report.py`, `mesh-repack-gate.*` / `blender-roundtrip-gate.*`, `build-stringhashes.sh`, `scale-model.py`. |

---

## 8. A concrete reading path

1. `CLAUDE.md` (the working agreement + invariants) and the concept chapters:
   [`docs/01-the-big-picture`](../docs/01-the-big-picture/README.md) → `02-asset-streams` → `03-the-authoring-xml`
   → `04-references-and-the-import-graph`.
2. Round-trip **one** simple type and read the output: `tools/roundtrip.sh --from-binary` (see
   [`docs/reference/COVERAGE.md`](../docs/reference/COVERAGE.md) for what's proven).
3. Follow **one asset** both ways: open its `SageBinaryData/<Type>.cs` struct + `XmlCompiler/Marshaler.<Type>.cs`,
   then watch the decompiler read it in `StructReader.cs`.
4. Read the gate: `tools/compare-stream.py` (the match-key vs compare-set, and the wildcarded header hashes).
5. Then the deeper docs: `docs/design/verification-blind-spots.md`, `docs/findings/` (dated hard-won truths),
   `docs/reference/COVERAGE.md`, `ROADMAP.md`.

## 9. The five invariants (these govern every change)

From `CLAUDE.md` — maintenance is mostly *keeping these true*:

1. **BYO / EA files are read-only.** Additions live in owned files or in code, never as silent edits.
2. **Never overfit the oracle.** Encode the *rule*, not this instance's answer; never widen the comparator.
3. **Single sources of truth.** Grep for the existing authority and reuse it; don't re-derive format knowledge.
4. **Verify inputs, not just outputs.** Baseline from a verified-clean, correctly-versioned set (`inputs.sha256`).
5. **Honest coverage.** Report what was *sampled*; publish the gaps. "Byte-exact" is only on the compared subset.

The proof is the round-trip harness and the test suite — not assertion. Keep docs honest about known vs. inferred.
