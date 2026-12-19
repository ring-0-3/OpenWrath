# Roadmap

Where OpenWrath is and where it's going. Status is honest: a thing is only "done" if it's **verified**. For
fidelity, that means measured by `tools/roundtrip.sh` — and the strong claim is the **ground-truth** mode
(`--from-binary`), which compares our output to the bytes the game actually ships, not just to our own compiler's
output. Help is welcome on anything below — especially the 🔧 and 📋 items.

Legend: ✅ done & verified · 🔧 in progress · 📋 planned

## Go-forward sequence (priority order)

The per-area sections below hold the detail; this is the **path**. OpenWrath is crossing from an *interop toolchain*
(read/write existing KW assets byte-exact — nearly complete: the data types, the whole W3D model graph, particles,
and the texture records) to a *creation platform* (author new content — the §4 frontier). The ordering is by oracle
strength: finish what's decidable, then validate the keystone, then the frontier.

1. ✅ **`Texture` / `OnDemandTexture` shipped-payload pass-through** (DONE 2026-11-25; finding
   [0024](docs/findings/0024-texture-ondemandtexture-byte-exact-shipped-payload-passthrough.md), spec'd by
   [0023](docs/findings/0023-texture-ondemandtexture-record-layout-recon.md)). Byte-exact for *shipped* textures via
   the 0018 pass-through pattern (the record wraps a literal DDS blob) — whole-stream **1575/1575** + **123/123**,
   closing the texture *records*. Authoring *new* textures stays stated-tier.
2. 📋 **Finish the byte-exact surface** (oracle-strong, cheap). Sweep the remaining "Not modeled" types for
   registration-only wins (as the atlas records / particles turned out to be); **`AudioFile`** (likely a
   records-tractable + encoded-payload-pass-through split, like textures — shipped audio byte-exact, new audio
   stated-tier); widen coverage beyond `static_common`; close the **GameObject residual** (StringHashes coverage);
   generate + commit the `inputs.sha256` baseline (invariant 4). Keep the foundation honest.
3. ✅ **The re-pack equality gate on `W3DMeshProcessor`** — the **keystone, DONE** (2026-11-26, finding
   [0025](docs/findings/0025-w3dmesh-repack-equality-gate.md)). `semantic-decode ∘ W3DMeshProcessor == shipped`
   verified **300/300 byte-exact** (stratified seeded sample, all 20 declaration layouts) via
   `tools/mesh-repack-gate.sh`; the previously-unverified packer is now validated against shipped bytes, and the gate
   exposed+fixed three latent defects. Blender exporter = **GO** for the round-trip tier (unexercised packer paths —
   half-float / Xenon / >2 weights — remain honestly unverified).
4. ✅ **Semantic mesh decode** (packed vertex buffer → positions / normals / UVs / bone influences) — **DONE** (0025):
   `StructReader.ReadSemanticVertexData`, opt-in `bab-decompile --semantic-mesh`; pass-through stays default. Unlocks
   the Blender **viewer**. Next: the Blender add-on proper (item 6), shelling out to this CLI.
5. ✅ **Blender read-only viewer/importer — DONE** (2026-11-26, finding
   [0026](docs/findings/0026-blender-viewer-importer.md)). A thin CLI front-end (`blender/openwrath_import/` +
   `openwrath blender install/model/view`) imports a shipped W3D model into Blender — no forked format logic, all
   bytes via `bab-decompile`. Rigid placement **exact** (`worlds[bone] @ v`); skinned position via the vertex's
   **channel-0** bone (weights are deform-only), restoring 4-fold symmetry with a per-vertex seam-continuity gate.
   **Stated-tier** (scene assembly has no byte oracle), with a reported soft-blend seam residual; the earlier
   centroid-level "verified" was corrected to per-vertex. Verified in-GUI on the NOD Redeemer (quadruped, 99 bones).
   Next on this thread: **textured viewer** (item 6a) → the **exporter + its byte-exact roundtrip gate** (item 6b) +
   semantic `W3DAnimation` decode (keyframes, for live deform / the soft-blend residual).
6. 📋 **Blender round-trip tier — CRITICAL PATH (reliability keystone at the ecosystem edge).** An exporter is a
   *second packer path the oracle can't see* unless its correctness is made decidable; this item keeps the
   byte-exact oracle reaching all the way to Blender, the same discipline that guards the rest of the toolchain.
   - **6a. Textured viewer** (in flight). Resolve each mesh's `<FXShader>` texture refs → decode the referenced
     `Texture` assets → base64-decode their shipped-DDS `<Payload>` (finding 0024) → UV-mapped Blender materials,
     replacing the grey placeholder. Stated-tier display, with the decidable sub-anchors (names parse; each payload is
     a valid DDS). Unblocks the visual half of texture editing. → finding 0027.
   - ✅ **6b. Exporter + the Blender byte-exact roundtrip gate — DONE** (2026-11-26, finding
     [0028](docs/findings/0028-blender-exporter-byte-exact-roundtrip-gate.md)). `tools/blender-roundtrip-gate.sh`
     proves the added delta — `decode ∘ Blender(save+reload) ∘ export ∘ packer == shipped` — **GREEN byte-exact**
     for W3DMesh (incl. the `<FXShader>` block, all 20 vertex-declaration layouts) + W3DContainer / W3DHierarchy /
     W3DCollisionBox on a seed-42 `static_common` sample, and the full **NOD Redeemer 49/49** end to end. It reuses
     the 0025 `mesh-repack-gate` select/compare + `compare-stream.py` **unchanged**, with Blender in the loop. The
     importer **stashes the verbatim decoded authoring attributes** on the datablock (a generic element-tree capture
     that survives a `.blend` save/reload); the exporter re-emits them through the **real** `W3DMeshProcessor` packer.
     **Anti-bypass:** import→save and reload→export run as two separate Blender processes sharing only the `.blend`,
     so the export never sees the decoded XML → a green proves Blender's datablocks carried it. A **live-mesh coupling
     check** (assembly-aware) emits the verbatim stash only when the editable mesh still bit-matches it (byte-exact),
     else rebuilds from live geometry (**stated tier**, edits reported, never byte-exact). The gate bounds the
     exporter to the 0025-verified packer paths (no half-float / Xenon / >2 weights). No compiler/comparator/schema/
     BYO file touched; regressions clean (0025 gate, Armor 207/207, Weapon 456/456, schema-selftest, 0026/0027 tests).
7. ✅ **First visible in-game win — edit a unit texture, see it in KW (DONE, confirmed in-game 2026-11-27).** The loose-file `add-search-path` route
   (0021 milestone 0) was tested and **does NOT work** for record-backed unit skins on retail 1.3
   ([0029](docs/findings/0029-loose-file-texture-override-does-not-shadow-record-backed-unit-textures-on-1.3.md)); the
   reliable route is a **`Texture` record overlay** (EA's own method), **proven in-game**
   ([0030](docs/findings/0030-record-overlay-texture-override-works-on-1.3.md)) and **productized into a convenient
   edit→package→run loop** ([0031](docs/findings/0031-convenient-texture-edit-to-in-game-loop.md)): `openwrath texture
   override` (format-matched DDS encode + `<Texture><Payload>` authoring) → `mod build-local --install` → `mod
   activate`/`deactivate`, plus a Blender **Export ▸ OpenWrath Texture Edit** operator. Stated-tier (new pixels,
   in-game-acceptance gate), LOCAL-ONLY, not online-safe. **Confirmed in-game:** a real Blender-painted *multi-record*
   custom skin (a Hatsune Miku repaint across `NURedeemer`/`NURedeemer2`/`NURedeemer3`, `nvcompress`-encoded) rendered
   on the Nod Redeemer, team-colour intact, no crash — and a tutorial (`docs/tutorials/edit-a-unit-texture-in-blender.md`)
   captures the workflow. **Remaining:** the shareable **zero-EA diff** form; `OnDemandTexture`/file-backed routes.
7.5. ✅ **Seamless in-Blender loop — search → import → (texture) send-to-game (DONE, 2026-11-27).** Closes the gap
   where by-name discovery lived only on the CLI. (a) A **machine-readable `--json` seam** on `openwrath find`,
   `streams`, and `blender model` (stable schemas, human output unchanged; parity-gated). (b) An **in-Blender asset
   browser** (`blender/openwrath_import/browser.py`, VIEW3D ▸ *OpenWrath* panel): search assets by name in a chosen
   live stream, one-click decode-with-textures + import — a **thin front-end**, every list/decode shells out to the
   `--json` seam (grep-clean of big/manifest/.version/RefPack parsing; `test_browser.py`). The import runs the
   **existing** `import_file`; a **background modal** operator keeps Blender responsive during the per-asset dotnet
   decode. **Decidable gate:** `test_browser_selfconsistency.py` proves the browser's import yields the *same scene*
   as the plain CLI import (it routes through the one `import_decoded` → `import_file`). (c) A **"Send to game"** toggle
   on the texture-edit operator chains the proven [0031](docs/findings/0031-convenient-texture-edit-to-in-game-loop.md)
   commands (`mod build-local --install` → `mod activate`) in one click — stated-tier, reuses the existing CLI, no new
   in-game claim (`test_textures.py` covers name-resolution/order/force/abort).
   - ✅ **Mesh-edit → in-game GATE CLEARED ([0034](docs/findings/0034-mesh-edit-to-in-game-proven-stated-tier.md),
     2026-11-27).** An edited `W3DMesh` (`REDEEMER_TOP`) exported → `mod build-local` record overlay → **loads +
     renders on retail 1.3, no crash, team-colour intact** — the mesh analogue of 0031. The one-click mesh **"send to
     game"** is now unblocked **for the stated tier** (build it with the skinned-deformation caveat below, not implying
     clean deformation). **Known limitation (0034):** a *skinned* mesh deforms wrong after a geometry edit unless the
     author weight-paints the edited verts (unweighted verts export as bone 0 → pulled to origin); author's rigging
     job, not a tooling defect — rigid parts deform cleanly. Still 📋: a convenience `mesh override` CLI (analogue of
     `texture override`) now that the manual route is proven.
   - 🩹 **Edited-mesh export blocker FIXED ([0033](docs/findings/0033-blender-edited-mesh-export-drops-normals-on-blender-5x.md), 2026-11-27).**
     The first real exercise of the stated-tier (edited-mesh) reconstruction against the compiler found the edited
     path emitted triangles with **no per-face `<Nrm>`/`<Dist>`** (schema-required) and **silently dropped every
     untriangulated quad/n-gon** — both now fixed, with a new decidable sub-anchor 0028 omitted: an **edited** mesh
     export that **compiles + validates** (`blender/tests/test_edited_export_compiles.py`). This clears the write-path
     blocker; **the mesh-edit→in-game gate above is still open** (compiling ≠ in-game-accepted) — re-run the in-game
     test with a real edited mesh to close it.
   - ✅ **Mesh↔skeleton coupling — the mesh FOLLOWS the posed skeleton ([0044](docs/findings/0044-blender-mesh-skeleton-coupling-mesh-follows-the-posed-skeleton.md), Phase 2a, 2026-12-15).**
     `bind_mesh_to_armature` used to only object-parent the mesh (vertex groups inert); now a skinned mesh gets an
     **Armature modifier** (LBS deform through its bone-named groups) and a rigid sub-object is **bone-parented** to its
     bone — so posing a bone moves the mesh. Scene-assembly only; the byte-exact export path is untouched (reads the
     unevaluated `obj.data`). Decidable gate (`test_mesh_skeleton_coupling.py`, run_tests.sh **16/16**): skin groups ==
     the source `<BoneInfluences>`, rest == bind, the deform matches an **independent** normalised-LBS / rigid-delta
     oracle to 1e-6 (blended-weight fixture), a re-parented rigid part is reported loudly, and an unmodified bound mesh
     (even after a pose) still exports byte-exact — confirmed at real-data scale (shipped `static_common` graph
     round-trip **60/60** BYTEEXACT). §4 frontier — a faithful **visualisation**, stated-tier; the in-game
     deform has no byte oracle.
   - ✅ **Skeleton STRUCTURAL edits — rename/reparent faithful, add/remove loud ([0045](docs/findings/0045-blender-skeleton-structural-edits-rename-reparent-faithful-add-remove-loud.md), Phase 2b, 2026-12-15).**
     The importer stamps each bone with its **pivot index** (stable under rename; survives `.blend` reload, not in the
     fingerprint); the exporter rebuilds from it instead of matching by name. **Rename** + **simple reparent** (parent
     kept at a lower index) export faithfully — world rest preserved (6e-8), no pivot renumber so mesh `BoneIndex`/skin
     ids stay valid; **add/remove/order-inverting reparent** are refused **loudly by name** (they renumber pivots →
     ripple into every reference — automating that ripple is the next step). Also fixed `rewrite_hierarchy` silently
     ignoring `Name`/`Parent`. Gate 17 (`test_skeleton_structural_edit.py`); 17/17 blender + 105/105 modkit.
   - ✅ **Pose-driven skeleton editing — the pose BAKES into the export ([0046](docs/findings/0046-blender-pose-driven-skeleton-editing-the-pose-bakes-into-the-exported-skeleton.md), Phase 2b, 2026-12-15).**
     A skinned mesh only visibly deforms from a **pose** (the Armature modifier is `pose @ rest⁻¹`, identity at rest; an
     edit-mode rest change just re-binds → stale), so pose-mode is the WYSIWYG way to reshape a skinned model — and the
     exporter now bakes it. `scene_builder.posed_world` (rest·pose) feeds `readback_hierarchy`; `fingerprint_hierarchy`
     hashes each bone's `matrix_basis` so a pose is a stated edit (identity basis unposed → byte-exact preserved). This
     **merged** the once-separate *skinned preview* and *pose→rest bake* — they are one feature. Gate 18
     (`test_skeleton_pose_bake.py`): exported pivot worlds == live posed bone worlds (6e-8), idle+mesh byte-exact,
     reversible; 18/18 blender. Real-data shipped-`static_common` graph round-trip **RE-CONFIRMED 60/60 BYTEEXACT**
     (W3DHierarchy/W3DCollisionBox/W3DContainer 20/20 each) with the pose-aware changes live.
   - ✅ **Reference-ripple — add/remove/reorder renumber pivots AND remap every reference ([0047](docs/findings/0047-blender-skeleton-reference-ripple-add-remove-reorder-renumber-pivots-and-remap-every-reference.md), Phase 2b, 2026-12-15).**
     Closes what 0045 deferred. A structural edit renumbers pivots, and W3D references a bone **by index** from three
     places (hierarchy, container `SubObject BoneIndex`, skin `<BoneInfluences>`). One authority — `scene_builder.plan_pivot_order`
     → **`PivotPlan`** — is consulted by `readback_hierarchy` (topo order = the renumber), `readback_container` (remap
     `BoneIndex`; a removed-but-bound bone **refused loudly**) and `_group_name_to_bone_id` (remap skin ids), so the
     indices can't drift apart; a renumber forces container + skinned mesh to **stated** with remapped refs, a pure leaf
     **add** keeps them byte-exact. Fixed two latent bugs the stated-container path had never reached (object-vs-data
     `STASH_ID` read → empty container; un-remapped reference-bone ghost → skin collapse). Gate 19
     (`test_skeleton_reference_ripple.py`); 19/19 blender; shipped `static_common` round-trip **GREEN** (W3DMesh 40 +
     Hierarchy/CollisionBox/Container 20 each byte-exact) with the change live.
   - ✅ **Phase 3 — the North Star REACHED (findings [0048](docs/findings/0048-skinned-mesh-edit-proven-in-game-whole-model-uniform-scale.md) / [0049](docs/findings/0049-new-mesh-authoring-proven-in-game-rigid-and-skinned-plus-appearance-control.md), 2026-12-15, in-game on retail 1.3).**
     *Import a model, edit it, export a working, correct-looking in-game model* — confirmed by human eyes in the running
     engine. **(0048)** A **skinned** Nod Raider Buggy (`NU_BUGGY_SKN`, body skinned to 6 bones) edited → exported →
     overlay → in-game **bigger, correctly lit, deforming correctly** (wheels roll, nothing detaches) at 1.3× then 3×;
     resizing a rigged unit is a **whole-model uniform scale** (positions ×S, directions/weights untouched —
     `tools/scale-model.py`). **(0049)** **Entirely new geometry** for an existing unit — a new rigid mesh and a new
     hand-weighted skinned mesh, authored from scratch → compiled → rendering + deforming in-game, plus the
     appearance-control recipe. **Stated tier** (human-eyes "loads + renders + deforms correctly", no byte oracle past
     the re-pack gate), LOCAL-ONLY. Blender-native *rigged* resize still doesn't round-trip (pivots drop bone scale) →
     the next authoring step.
   - ✅ **An ENTIRELY NEW buildable unit, authored from scratch, proven in-game (findings [0052](docs/findings/0052-new-gameobject-from-scratch-is-buildable-the-build-menu-forward-ref-crash.md) / [0054](docs/findings/0054-new-units-render-invisible-the-weak-model-reference.md) / [0055](docs/findings/0055-weapon-hardpoints-on-a-skinned-mesh-are-bone-local-plus-the-flame-fx-mechanism.md) / [0051](docs/findings/0051-many-hardpoints-on-one-unit-plus-the-antimask-target-filter-recipe.md), 2026-12-16/17).**
     Beyond editing shipped units: a brand-new Nod GameObject (a buildable walker) **builds from the War Factory** on
     retail 1.3 (0052 — wiring it into a build menu surfaced + fixed the build-menu forward-ref *crash*, via the
     dependencies-first order), **renders** (0054 — a new unit is invisible unless its `<Model>` ref carries the
     *concrete* `W3DContainer` type; auto-fixed scoped to new inserts only, so EA cross-stream refs stay untouched), and
     **fires a full loadout from the correct hardpoints** (0055 — fire/launch bones on a skinned mesh take the feature
     vertex's **bone-local** coord, the flame is a `ParticleSysBone`; 0051 — up to ~19 weapons on one unit, each with an
     `AntiMask` target filter). **Stated tier** (in-game acceptance), LOCAL-ONLY. New-content authoring has crossed from
     "planned pillar" to "proven in-game for units, meshes, and weapons"; byte-exact authoring of new *pixels / audio*
     stays the §4 frontier.
8. 📋 **Then the big pillars** (each its own effort — choose by goal, not forced order): **new-content authoring** —
   now proven **in-game (stated tier)** for new units/meshes/weapons (findings 0048/0049/0052/0054/0055); deepen it
   (meshes via the re-pack gate, textures stated-tier, audio); **maps** (greenfield `.map` reader + writer, 96-map
   corpus); **sound** (EALayer3, frontier). (Blender integration's viewer+exporter are now the critical-path item 6.)
   Detail in the Content-pipeline and Platform sections below.

**Tier discipline past the byte-exact surface:** authoring / new content is the §4 frontier — use a *decidable gate*
where one exists (the re-pack equality test), a **stated** weaker tier (in-game acceptance) where it doesn't, and
never report a stated tier as byte-exact ([verification-blind-spots](docs/design/verification-blind-spots.md) §4).

## Compiler (XML → binary)
- ✅ Native-Linux port of BinaryAssetBuilder (runs under `dotnet`, no Wine), byte-faithful to EA's output.
- ✅ Correct x64→32-bit on-disk pointer layout; case-insensitive paths; native XInclude / expressions / RefPack.
  - ⚠ **Case-insensitive include resolution must be in the RUNNING build.** EA's official `fetch-sdk --with-xml` tree
    is **mixed-case** (`GlobalData/`), so a `DATA:GlobalData/Weapon.xml` include only resolves on a case-sensitive FS
    when `CaseInsensitivePath` is active. A **stale/incremental** `BinaryAssetBuilder` build (missing `ee07a16`)
    silently compiles **0 local assets** for an `inheritFrom` override — the base include loads empty (finding 0042).
    `mod build-local`/`bake` now **diagnose this out loud** and prescribe a rebuild. Follow-up (deferred, low priority):
    there are **two** case-resolvers — `SchemaSet.ResolveCaseInsensitivePath` (schema includes) and
    `IO.CaseInsensitivePath` (asset/DATA includes) — a §3 duplication to consolidate into one; and the asset-include
    resolver has **no direct C# unit test** (covered today by the Python mirror + end-to-end build-local).
- ✅ Cross-stream reference typing via reference manifests (`-rm`).
- ✅ **42 asset types registered** (`Plugin.cs` `Initialize()`): the five core gameplay types plus the gameplay
  breadth batch (Upgrade, SpecialPower, OCL, FXList, DamageFX, ExperienceLevel, LogicCommand(Set), Stance,
  RadiusCursor, Weather, Mouse, OnlineChatColors, ConnectionLineManager, PhaseEffect, Road, MultiplayerColor),
  the audio/LOD/environment batch (AmbientStream, MusicTrack, DialogEvent, LargeGroupAudioMap,
  Static/Dynamic GameLOD, GameLODPreset, CrowdResponse, VideoEventList, Environment, AudioEvent, Multisound,
  MiscAudio, AudioSettings, AudioLOD), the first content-pipeline data type (FXParticleSystemTemplate,
  finding 0020), the texture-pillar UI-atlas records (PackedTextureImage, OnDemandTextureImage, finding 0022),
  and the texture records themselves (Texture, OnDemandTexture — shipped-DDS-payload pass-through, finding 0024).
- ✅ Compile-fail bug-class fixes surfaced by the ground-truth gate (field-order error; out-of-schema enum
  values) — see Verification.
- ✅ **MultiplayerColor** recompile fixed — modeled its inline `MetaGameSide` field (8/8 byte-exact). The one
  remaining data-type gap is the **GameObject residual**, tracked under Verification below (StringHashes coverage,
  not a compiler change).

## Decompiler (binary → XML)
- ✅ Generic read-walk over the shared struct layout — one engine reads every type, no per-type decompile code.
- ✅ Full value vocabulary (scalars, units, enums, bit-flags, strings, colors/coords/ranges, data blobs).
- ✅ Reference / import resolution to authored **names** (the lossless win over schema-walking decompilers).
- ✅ Polymorphic module dispatch for GameObjects (incl. construction yards) — closed-loop byte-exact.
- ✅ Module-id / StringHash recovery via a master `StringHashes.xml` built from an SDK compile, so inherited /
  base-object string values decompile to names rather than hex.
- ✅ **Foreign-mod robustness** — decompiles *any* third-party compiled stream end-to-end without crashing
  (exercised on a full large mod stream of tens of thousands of assets, zero crashes): bounds-checked reads,
  graceful degradation (labeled `<RawAsset>` / `<UnknownModule>` blocks), and TypeHash schema-version detection.
  This removes the last reliance on Windows-only decompiling tools.
- 🔧 **Raise data-type coverage**, measured against the game's *shipped* bytes. Method: first-diff offset →
  module → schema → add/fix field → re-verify against shipped bytes. The GameObject tail has had structural bugs
  fixed this way (an `ActiveBody` field-order error; an out-of-schema enum case; the shared draw-module
  `SetAnimsToLastFrameOnConstructionComplete` default), bringing GameObjects to **40/50 byte-exact** vs shipped
  with the residual characterized (see below). Art / W3D are handled by their own pillar (W3DAnimation is already
  byte-exact); particles (`FXParticleSystemTemplate`) are byte-exact (finding 0020); textures → content pipeline.
- ✅ **RefPack detection + single authority** (finding [0012]). RefPack is identified by its **second** byte
  (`0xFB`); the first byte is a flags byte that *varies* (`0x10`/`0x11`/`0x90`/`0x91` — `0x90` ships on
  `static_common.bin`). A first guard matched only `0x10FB`, so other variants misreported as "Xbox360
  big-endian" (overfit to one sampled variant + duplicated-knowledge drift). Fixed: detect on `byte[1] == 0xFB`
  via a single shared authority (`Containers.RefPack.IsRefPack` in C#, `is_refpack()` in the canonical
  `modkit/lib/refpack.py`), corrected the "0x10FB magic" wording, deleted the byte-identical duplicate
  `pytools/refpack.py`, guarded by a variant unit test.
- 🔧 **Transparent RefPack *decompression* in the .NET reader.** The modkit already decompresses (Python
  `refpack.py`); the C# decompiler currently *detects* a compressed manifest and names the fix ("decompress
  first"). Port the decompressor into the reader (or the harness) so a compressed manifest/stream just works
  end to end.

## Verification & reliability
- ✅ `tools/roundtrip.sh` — the correctness gate, two modes:
  - **closed-loop** (`<source.xml>`): compile → decompile → recompile → assert byte-identical. Proves the
    decompiler is a faithful inverse of the compiler. Verified byte-exact e.g. ArmorTemplate 207/207,
    WeaponTemplate 456/456, LocomotorTemplate, AttributeModifier, and GameObjects incl. `GDIConstructionYard`.
  - **ground-truth** (`--from-binary <stream.manifest>`): decompile a *shipped* linked stream, recompile, and
    byte-compare every asset to the **original shipped bytes**, bucketed per type (byte-exact / same-size
    value-diff / size-mismatch / recompile-missing, with first-diff offsets). This proves the output is *what
    the game actually loads*, and it has surfaced real bugs closed-loop alone could not.
- ✅ **Ground-truth results (2026-11-24; FX + textures added 2026-11-25):** of the 42 registered types, **39 reproduce
  EA's shipped bytes byte-exact on sampled instances** (MultiplayerColor joined after modeling its inline `MetaGameSide`
  field; FXParticleSystemTemplate joined via the plain pipeline + a required-null-module decompiler fix, finding 0020;
  PackedTextureImage / OnDemandTextureImage joined via plain registration — whole-stream 870/870 and 123/123, finding 0022;
  Texture / OnDemandTexture joined via a shipped-DDS-payload pass-through — whole-stream 1575/1575 and 123/123, finding 0024);
  GameObject is **40/50** on a *widened* sample, with the residual characterized as module-tag / weak-ref name
  recovery bounded by StringHashes coverage (byte-exact once the name is in the table); Environment is
  structurally exact with one known-lossy weak-ref; Road has no sampled instances. Full matrix, sampled
  instances, and method in **[docs/reference/COVERAGE.md](docs/reference/COVERAGE.md)**.
- ✅ **Master `StringHashes.xml`** harvested from an SDK compile, so module-id / inherited string values resolve
  during decompilation.
- 🔧 **Close the GameObject residual (~20% of the widened sample)** — now characterized: the remaining diffs are
  isolated 4-byte module-id tags (and Environment's one weak-ref) that `FastHash` to names absent from the
  supplied StringHashes — byte-exact once harvested. The fix is a **more complete StringHashes table** (harvested,
  blocked today by a `-scd` whole-tree finalization crash — tracked), **not** a compiler change: hardcoding the
  shipped value would be overfitting ([verification-blind-spots](docs/design/verification-blind-spots.md) §2).
- 🔧 **Tolerant-but-honest validation.** Where the authoring schema is a strict *subset* of what shipped data
  uses (e.g. enum fields holding integer values the schema never names), the compiler reproduces the shipped
  value rather than refusing it — **informational** when attested in shipped data, a loud **warning** when novel.
  Tolerance + a single warning have landed; the info-vs-warning split awaits a harvested attested-value set
  (**harvested from shipped data, never hardcoded**).
- ✅ **CI** — builds the compiler + decompiler on every push/PR (`.github/workflows/`); the data-dependent
  round-trip gate runs locally / self-hosted (game data can't live in CI).
- 📋 **Verify inputs, not just outputs — the input-integrity preflight.** The round-trip gate proves our
  *output* matches shipped bytes, but nothing checks that the *inputs* (schema, base streams, manifests, SDK
  XML) are the pristine ground truth — the oracle silently assumes they are. That assumption is the hole
  **finding [0013]** fell through: an agent edited a bring-your-own schema in place, and a "verified" result then
  quietly depended on the edit. A one-time re-download fixes today; it doesn't stop the next silent edit. Fix,
  symmetric with the output gate:
  1. **Establish a clean set** — verified game install + fresh SDK.
  2. **Commit a checksum manifest** — `inputs.sha256`: SHA-256 of every BYO input (each schema,
     `base-stream/*.{bin,relo,imp,manifest}`, `base-manifests/*`, the dataroot XML). It holds *hashes, not EA
     content*, so it lives in git as our own file.
  3. **`verify-inputs` preflight** — `roundtrip.sh` / the toolchain hash the BYO files first, compare to the
     baseline, and **refuse (or loudly warn) on any drift**. Input integrity becomes "correctness you can run,"
     and a "verified" result can never again silently rest on a mutated input, because the preflight catches it.

  **Built (data-independent):** `tools/verify-inputs.py` (generate `--baseline` from a *verified-clean* set —
  refuses to seed from a dirty tree; verify mode with dedicated exit codes) + `tools/verify-inputs-preflight.sh`
  wired into **both** round-trip gates (`roundtrip.sh`, `corpus-roundtrip.sh`): drift → hard-abort before the
  round-trip, no baseline yet → warn + continue. Enforcement switches on automatically the moment `inputs.sha256`
  is generated from the clean set and committed (step 2). *Remaining:* generate + commit `inputs.sha256`.
  **⚠ Version-blindness (finding [0016](docs/findings/0016-static-mod-stream-is-complete-replacement-not-overlay.md),
  corrected):** the loadable static world is a **base + overlay chain**, not one file — Core/1.0 `static_common`
  (the 195 MB full byte pool) plus the active, version-matched overlay (1.3 = the patch `Static_mod`, a complete
  entry list with 1.3 TypeHashes but sparse data). The baseline must capture the **chain** and record the **patch
  version**. `inputs.sha256` currently records *no* patch version, so a pristine-but-stale (1.0-only) baseline would
  pass every input check and still crash the game on a `0010` TypeHash mismatch (e.g. `DefaultHotKeys`
  `0x692d0b3a`→`0x12cb83dc`, which drifted at 1.1). The baseline step must pin, and record, the patch version.
- 📋 **BYO / EA-sourced inputs are read-only.** Schemas and game data are never modified in place; OpenWrath's
  additions live in owned, tracked files or in code. Encoded in `CLAUDE.md` and the subagent-spec template so it
  can't recur. (finding [0013])
- 📋 **Subagent-spec template = goal + reuse-map + boundaries** (the systemic fix). Every delegated task carries
  three parts, not one: (a) an oracle-backed **bounded goal**, (b) a **reuse map** — the existing
  helpers/authorities it must *not* re-derive (`refpack.py`, `StructReader`'s float-render, the channel
  type-ids, …), and (c) **boundaries** — what's off-limits (BYO/EA files, the comparator/oracle). The RefPack
  overfit (0012) and the schema edit (0013) both trace to specs that had (a) but not (b)/(c); this is the one
  change that attacks the recurring root cause rather than the symptom.

## Developer modkit
- 🔧 **`modkit/openwrath`** — a developer-facing, **config-driven** CLI that turns the hand-run pipeline into a
  few commands. Ships **zero game data**; discovers your own install/SDK and keeps all paths in a per-user config
  outside any repo. Implemented today:
  - ✅ `detect` / `show` / `init` — auto-discover the install / prefix / mods / SDK, confirm bring-your-own
    paths, and write/report the config (Flatpak, native, and WSL / Windows-side).
  - ✅ `gen-stringhashes` / `extract-manifests` — produce the bring-your-own inputs from your own SDK and install.
  - ✅ `mod bake` — compile a mod's XML overrides and splice them into a target stream, repack the big,
    auto-backup, install. (A *mod* is bring-your-own; the modkit is the capability, it bundles no mod or EA data.)
  - ✅ `mod revert` — restore a target's big from the last backup.
  - ✅ `schema` — per-type TypeHash drift detection + a bake-time guard (`--adopt-schema`).
  - ✅ `trace` / `uses` — walk the reference graph (outgoing / incoming) to find what to mod and what depends on it.
  - ✅ `mod new` / `mod add <asset>` — scaffold a project and pull an asset in as an editable override
    (from the SDK source), closing the loop: `trace` → `add` → edit → `bake`.
  - ✅ **Loadable base-game override mod SOLVED (finding
    [0017](docs/findings/0017-overlay-mod-overrides-base-gameplay-the-complete-recipe.md)).** A tiny overlay that
    overrides base gameplay on retail 1.3 was achieved **in-game** (a WeaponTemplate's fire-rate / ClipSize /
    AttackRange all took effect, no crash). The recipe: a **sparse differential** (complete entry list, data only
    for the changed assets, `\x02` defer to `static_common_2`) + a **low-LOD twin** (`static_l_mod` → `static_mod`)
    + the **WorldBuilder companion** (`worldbuilder_mod`) + the **three `.version` redirect files** (`static`,
    `static_l`, `worldbuilder` = `_mod\n`) + the **base's max-chunk header kept** (not recomputed — the final
    crash) + unique per-stream checksum. Builder codified + verified byte-exact: `modkit/lib/build_overlay.py`
    (+ `retag_checksum.py`). 0016's "must be complete data" / checksum-collision theories are withdrawn; 0005 is
    refined (an overlay IS consulted, via the `.version` redirect).
  - 🔧 `mod package` → **the shareable deliverable.** Builds the **zero-EA overlay diff** (only the user's declared
    overrides; hard gate refuses any undeclared/EA asset; sliced `inheritFrom` bases carry their `<Defines>` macro
    context; fsync+integrity-verified — finding
    [0015](docs/findings/0015-standalone-overlay-override-needs-sliced-inheritfrom-base.md)). Go-forward: emit the
    **strict zero-EA diff + a bundled recipient-side assembler** (the project's chosen default — ships *nothing*
    EA-derived; the recipient's own `static_common_2`/`worldbuilder_2` supply the entry-list metadata locally;
    design: **[diff-plus-assemble-at-install](docs/design/diff-plus-assemble-at-install.md)**). A full ~6MB
    **drop-in** is possible but **LOCAL-ONLY** (it carries EA-derived entry-list metadata), so OpenWrath never
    presents it as shareable. Also valid: `mod bake` into an existing complete stream (SI).
  - 📋 **multi-mod merger** — select N mods → bake their diffs into ONE overlay so all features run (one static
    stream owns a family, so overlay mods are otherwise mutually exclusive — 0017). Clash detection/resolution is
    future work. **Motivating case (2026-11-25):** installing two separate `static_mod` overlays (a commando test +
    a conyard-money mod) silently conflicts — only one owns the family — and had to be hand-merged into one project
    (both `<GameObject>` overrides + the weapon) before `build-local`. The merger should do this automatically:
    `openwrath mod merge <modA> <modB> … → one overlay`, with per-asset clash detection.
    **Progress (finding [0057](docs/findings/0057-merging-onto-the-4k-overlay-and-the-refoffset-loader-bug.md), 2026-12-18):**
    merging an OpenWrath edit **onto a community sparse overlay** (the R25n 4K addon) is **SOLVED + proven in-game**
    (Steam/Proton) — a 3×-scaled Raider Buggy rendering in the 4K's remastered skin, both edits live in **one**
    `static_mod`. It root-caused a loader bug: `linked_stream.load()` bound references by a running cursor, not each
    entry's `AssetReferenceOffset` — a no-op on manifest-ordered EA data, but it scrambled all 23,132 of the 4K's
    non-ordered refs (one-site fix; byte-exact preserved on EA, 0/23,132 mismatched on the 4K after round-trip). Still
    📋: the general `mod merge A B …` + clash detection, and the `build-local` **sparse-merge** path (a complete merged
    stream is >2 GiB — keep the base max-chunk header, deploy as the sole overlay).
  - ✅ `mod check` — pre-flight validation: dangling references + unknown fields / schema errors with `file:line`,
    plus per-type schema drift vs the target. Runs **automatically before a bake** (`--no-check` to skip).
  - ✅ **stream explorer — DONE (2026-11-27).** **(a) `openwrath streams`** enumerates the stream families across the
    game's `.big` archives and marks **which stream each one LIVE-loads** — read from the actual
    `data\<family>.version` bytes in the bigs the ACTIVE master SkuDef loads (never the write-time
    `_VERSION_POSTFIX` constant). An ACTIVE overlay mod that ships `<family>.version` wins its family (finding 0017);
    otherwise the highest-ranked base/patch postfix by a grounded order (`_live_rank`): the patch `_mod` overlay over
    the chain (0016/0017), then higher `_common_N` (invariant 4), then bare base — and genuine rank ties (e.g.
    `_common_2` + `_english_2`, language / load-order) are shown as **multiple** live candidates, not one asserted
    winner. The LIVE label **flips correctly across
    `mod activate`/`deactivate`** (verified end-to-end + a CI-safe synthetic mirror,
    `test_live_streams_overlay_wins_and_flips_on_activation`). Two active overlays on one family → reported as a
    CONFLICT (0017 mutual exclusivity), not a silently-asserted winner. **(b) `find`/`inspect`/`uses`/`trace`
    `--stream <name>`** now reach ANY stream — a base stream (`static_common_2`, `global_common_2`) or a live overlay —
    via `_locate_stream_big` (prefers the active overlay on ties), with RefPack-decompression of compressed base
    stream files so inspect decodes them (e.g. `inspect GDIMammoth --stream static_common_2` shows the stock values;
    the default live `static_mod` shows a mod's edits). **§3 reuse:** one `_scan_big` is the single big scanner + the
    only `.version` reader (the duplicated read in `_install_overlay_stream` was folded into it), reusing
    `lib/bigextract.entries` + the shared `refpack` codec.
  - 📋 base-game-target guard — default to mod targets; require an explicit flag + warning to splice base-game
    streams (avoids C&C:Online / replay desync).
  - 📋 installable command — a `pipx`-installable `openwrath` that locates or fetches the compiler binary, so
    setup is "install + init" rather than "clone + build".
  - **GameObject-override robustness — three real bugs hit modding the GDI construction yard (2026-11-25).**
    (a) ✅ **Unnamed stock modules — `mod check` FALSE-failed an override that compiles and runs — FIXED (batch-1 D3b,
    2026-11-27).** When a stock GameObject carries a module with no `id` (every unfolding structure's
    `StructureUnpackUpdate` — all GDI + Nod base buildings), `mod check` reported `has an unnamed module …` as a
    **fatal error**, forcing `--no-check` (which throws out ALL pre-flight validation). The override compiles and
    **runs in-game** (`hitscan-and-money` GDI `fastbuild.xml`; the Nod fast-test overlay, finding
    [0031](docs/findings/0031-convenient-texture-edit-to-in-game-loop.md)). **Fix:** `_check_sources` now
    **attributes the fault** — an `unnamed module`/dangling diagnostic inherited verbatim from the unmodified base of
    an `inheritFrom` override is a **warning** (`_is_base_inherited`), while one the user's OWN source introduces
    still **errors** (negative control). Not a blanket suppression (invariant 2). The hitscan overlay now checks
    **0 errors, 58 warnings** — no `--no-check`.
    (b) ✅ **The `mod package` block-extractor (`_find_toplevel_block`) — ALREADY FIXED.** Block extraction detects
    indent per-file and bounds inline-closed siblings; covered by `test_toplevel_block_tab_and_space_indent` +
    `test_toplevel_block_inline_closed_siblings`. (Earlier framing as an open indent-sensitivity bug was stale.)
    (c) 📋 **`inheritFrom` overrides pull unexpanded base `#define` macros.** The sliced base can contain macro
    values (`CampnessValue="CAMPNESS_CONYARD"`) that fail the package compile (ExpressionEvaluator is off in that
    path); the define-slicer (finding [0015]) doesn't always harvest them. Harvest/expand the base's defines.
    *Workaround used:* a self-contained **decompiled** full override (clean values, no base include) — works once
    its indentation is uniform (bug b).
  - **Diagnosability / signposting papercuts — three hit during the 0011 commando re-investigation (2026-11-25).**
    (a) ✅ **`inspect` desync signposting — FIXED (batch-1 D4a).** `inspect` now prints *which* stream + big it read
    (to stderr, so stdout XML stays pipeable), and on a `<RawAsset … desync>` prints a hint that it is usually the
    installed overlay (not a decompiler bug) and to try `--stream static_common` / `--no-cache`. The `--stream`
    override already existed.
    (b) ✅ **`mod bake` / `build-local` swallowed the compiler's real error — FIXED (batch-1 D1).** All compile/decode
    failure sites now route through ONE shared extractor (`_compiler_error`) that leads with the first non-benign
    Error/Critical/Exception across **both** streams + the asset in flight (Type:Instance + file), falling back to a
    bounded tail only when nothing structured matched — never a truncated mid-path stack tail.
    (c) ✅ **`xai:joinAction="Replace"` signpost — DONE (batch-1 D4b + follow-up).** The `mod add` scaffold comment
    documents `joinAction="Replace"` (swap an inherited module) / `="Remove"` (drop one), and `mod check` now appends
    the same hint to a genuine same-name module collision (`_actionable_hint`, keyed on the verifier's "has 2 modules
    with the same name" message). Note a plain duplicate-*id* module usually **merges** by id rather than erroring
    (finding 0001), so the detector fires only on a real un-mergeable collision — where `joinAction` is the fix.
  - ✅ **Projectile-launch SOLVED + forward-reference tooling (finding
    [0011](docs/findings/0011-hitscan-units-do-not-detonate-launched-projectiles.md), 2026-11-26).** A hitscan unit
    *can* launch a projectile — the gate was **stream load-ORDER**, not "engine coupling": a `ProjectileNugget` binds
    its projectile (GameObject) and warhead (WeaponTemplate) by **forward lookup at load**, so each must appear
    **before** the weapon in the compiled manifest or it silently binds to null (projectile-order→spawn,
    warhead-order→detonation; proven in-game on the GDI Commando *and* NOD Avatar). EA emits a topological
    (dependencies-first) order (only 14/73,928 refs are forward, and all 10 EA ones are benign `→ Texture`). New tools:
    `modkit/lib/reorder_stream.py` (lockstep reorder of manifest + `.bin/.relo/.imp`, relo/imp asset-local so safe;
    then `retag_checksum.py`) and `modkit/lib/check_forward_refs.py` (lints a built stream — FATAL
    `WeaponTemplate → GameObject/WeaponTemplate` forward edges, BENIGN `→ Texture`; exit 1 to gate a build).
  - ✅ **Forward-ref safety wired into the build (2026-11-26).** `mod build-local` now runs an **auto-ordering pass**
    after applying overrides: it detects every FATAL forward edge (shared `check_forward_refs.scan`), reorders so each
    nugget's projectile/warhead precede the weapon (`reorder_stream.py --auto-fix`, lockstep bin/relo/imp), re-checksums,
    and **gates** the build on a clean result — so projectile mods "just work" with zero manual surgery (verified
    end-to-end: a pure-`ProjectileNugget` commando + Avatar build to 0 fatal edges and launch in-game). The forward-ref
    gate lives in the *build* path (order is a compiled-stream property, not a source one, so `mod check` — which is
    source-level — isn't the right home; the stream-level gate in build-local is). Still 📋: (a) apply the same pass to
    `mod bake`; (b) grow the FATAL/BENIGN classifier as more order-sensitive reference kinds are verified in-game
    (today only weapon→projectile/warhead is proven fatal, →Texture proven benign; everything else is SUSPECT, not asserted).
  - ✅ **Two build-local robustness fixes surfaced by the above (2026-11-26).** (a) **Bounded temp:** `_apply_overrides`
    now deletes each intermediate `op{N}` stream dir once the next supersedes it — previously it kept a full ~400 MB
    copy per override (tens of GB for a large mod → **disk-full → silent partial write**), now ~2 copies regardless of
    override count. (b) **Partial-write detection:** each splice/insert step now verifies **all four** stream files
    exist (not just the manifest), so a truncated write (e.g. `ENOSPC`) fails at its source with the producer's real
    error instead of an opaque `FileNotFoundError` in the next step.
  - ✅ **String-table editing — custom unit names / tooltips (2026-11-26).** A `[strings]` table in `mod.toml`
    (`"NAME:GDIPitbull" = "Rift Pet"`, `"DESC:…"`, `"TYPE:…"`) is built by `mod build-local` into a LOCAL-ONLY
    `<name>-strings.big` and `add-big`'d in the mod skudef — custom in-game names and build-button tooltips with **no
    CSF compiler and no edit of the BYO `cnc3.csf`**. `modkit/lib/csf.py` is a reusable reader for the compiled
    `.csf` string table + writer for the plaintext `.str` source the engine also accepts (format reverse-figured +
    verified vs the shipped 7395-label table; the engine loads **one** table, so the complete table is shipped →
    LOCAL-ONLY, embeds EA strings, same posture as the overlay big). Zero-EA-public path (ship only the label diff +
    recipient-side assembler) is future work, mirroring `diff-plus-assemble-at-install`.
  See **[modkit/README.md](modkit/README.md)**. This is the start of the "reliability as a platform" phase:
  make the verified toolchain usable, not just correct.
- 🔧 **Modkit DX / linux-port gaps** (hit while building a record-overlay texture + instant-build test, 2026-11-26):
  - ✅ **`FormatException` on `MG_NOD_DisruptionGenerator` / `MG_NOD_TemplePrime` / `MG_NOD_TiberiumForge` — DIAGNOSED
    (batch-1 D2, finding [0032](docs/findings/0032-formatexception-is-a-verifier-diagnostic-format-string-bug.md)).**
    **Stale framing corrected:** this is **not** an expression-macro failure and **not** the 0015 sliced-`#define`
    class — both hypotheses were refuted by reproducing it. The real cause is a **verifier diagnostic format-string
    bug**: `GameDataVerifier/Plugin.cs:54` `TraceWarning("… {0} … {1} … {3}", go, count, name)` references `{3}` with
    only 3 args → `FormatException`, latent until a GameObject trips the "duplicate default animation states" warning.
    **FIXED** (`{3}`→`{2}`, rebuilt): all three assets now compile and the verifier *prints* the warning. A source-wide
    scan found it was the only such typo; that scan is a standing regression (`test_no_tracer_format_arg_mismatch_in_source`).
    Modkit also **surfaces** any such crash legibly (asset + file, via the shared extractor below).
  - ✅ **Compiler-error reporting hid the real exception — FIXED (batch-1 D1).** All ≥7 `stdout[-N:]`/`stderr[-M:]`
    tail-slice sites (`compile_source`, `inspect`, `verify`, the decode paths, DDS encode) + `_check_sources` now
    route through ONE shared `_compiler_error`/`_error_lines` extractor: the first non-benign Error/Critical/Exception
    across **both** streams, with the asset in flight, benign startup notices filtered, bounded-tail fallback only when
    nothing structured matched. Gated by a committed real-failure fixture.
  - ✅ **`mod check` FALSE dangling-ref errors — FIXED (batch-1 D3a), by a DIFFERENT mechanism than planned.**
    **Stale framing corrected:** the "load the full static chain into the reference scope" remedy was tried and
    **empirically does not resolve these refs** — `AttributeModifier_DoesContainTiberium` is referenced but defined
    *nowhere* (not even in the SDK), and `OCL_NODVeinDetonationTrigger` is defined in an SDK source but absent from
    every shipped static manifest (base source-drift); adding `static_common`/`_1` to `-rm` resolves 0 of them. The
    real fix is **fault attribution** (shared with D3b): a dangling ref inherited from the unmodified base of an
    `inheritFrom` override is a **warning**, one the user's own source introduces still **errors**. The scope-driven
    severity of finding 0015 is kept intact beneath it.
  - ✅ **Opaque XML-parse error on `--` in a comment — FIXED (batch-1 D3c).** `declared_overrides` now parses via a
    shared tolerant `_parse_xml` that, matching the compiler's tolerance, strips comments and retries on a
    `--`-in-comment `ParseError`; a genuinely malformed source still fails but with a named `file:line:col` + hint,
    never a bare stack.
  - 📋 **Gameplay-mod install on a STEAM-packaged KW install (unproven — frontier).** The working in-game install
    routes (`mod bake`, `mod build-local`) require a **`static_mod` overlay stream** in the install to splice/assemble
    into — the layout EA's **standalone 1.3 patch** (`Patch103` / `102texturefix.big`) ships, which is where finding
    0017's overlay-override mechanism was reverse-engineered and verified in-game. A **Steam-packaged** KW install
    packages 1.3 differently: gameplay data lives in `Core/1.2/patch2.big` (etc.) with **no `static_mod` overlay**, so
    `bake`/`build-local` error ("no big provides a complete `static_mod` stream") and have nothing to target.
    `mod package` *builds* an overlay but does **not** apply in-game on its own (confirmed: in all prior in-game tests
    only `bake`/`build-local` applied changes — every one on a `Patch103` install). **Net: OpenWrath's gameplay-mod
    install does not yet work on a Steam-packaged install.** Needs an **on-box** investigation of the Steam install's
    gameplay-stream layout: which big/stream the engine actually loads, whether it honors the `.version`/`static_mod`
    overlay mechanism at all or whether the only route is splicing the base stream it loads (e.g. `static_common_2` in
    `patch2.big`) in place; then make `bake`/`build-local` target that, verified **in-game** (the only oracle — no byte
    test for "the change shows up"). Interim: the CLI should detect "no `static_mod` overlay (Steam-packaged install?)"
    and say so clearly instead of a cryptic error. (Surfaced 2026-11-30 on a fresh Steam install; texture-edit
    in-game — 0030/0031/0034 — was likewise only ever proven on `Patch103`, so it carries the same caveat.)
    **Progress (findings [0056](docs/findings/0056-community-and-openwrath-mods-coexist-in-one-skudef-add-config-chain-on-steam.md) / [0057](docs/findings/0057-merging-onto-the-4k-overlay-and-the-refoffset-loader-bug.md), 2026-12-17/18):**
    on a **Steam/Proton** install that already carries a community `static_mod` overlay (the R25n 4K addon), OpenWrath
    mods **do** apply in-game — by **merging** the edit into that overlay (0057, proven in-game) and chaining installs
    via `add-config` (0056; precedence resolved — **first-in-chain wins**; `add-big`/new-content mods coexist freely,
    while overlay-class mods are single-owner per family → must be merged). So the Steam route now works **when there is
    an overlay to target**; the remaining gap is the **pure/vanilla Steam** install with *no* `static_mod` overlay
    (gameplay in `Core/1.2/patch2.big`, nothing to splice) — still the on-box investigation this item describes.
  - ✅ **One-command mod activate/deactivate (finding [0031](docs/findings/0031-convenient-texture-edit-to-in-game-loop.md)).**
    `openwrath mod activate <name>` / `deactivate [<name> | --all]` back up the pristine master SkuDef
    (`.openwrath-orig`), add/remove exactly the mod's `add-config` line, warn on static-overlay mutual exclusivity
    (0017) + online safety (0030), and refuse while the game is running — closing the edit→build→**run** loop.

## Platform & extensibility
OpenWrath is meant to be *built on*. Each item rests on the same idea as the verification gate: correctness
anyone can *check*, not merely trust.
- 📋 **Structured diagnostics** — stable, machine-readable codes, so tools built on OpenWrath can tell *their*
  bug from ours.
- 📋 **Machine-readable reliability map** — publish the per-type ground-truth bucket matrix as data, so a
  framework can ask *what is proven reliable* before depending on it.
- 📋 **Opt-in strict mode** — escalate the "novel / unverified value" warning to a hard error, giving downstream
  CI a provable guarantee: everything emitted is schema-named or shipped-attested.
- 📋 **Documented extension API** — clean, stable seams for third-party handlers and formats, with the
  round-trip + ground-truth gate as the acceptance test.
- 📋 **Multi-schema interoperability** — read/author data for mods built against a *different schema version* than
  retail (same types, drifted layout). A TypeHash-keyed layout registry + data-driven variant tables + a
  derive-and-verify workflow, so OpenWrath has a default schema and an additive, community-contributed set of
  supported variants — shipping authored descriptions, zero mod/EA content. Groundwork landed: `openwrath schema`
  (drift visibility), a bake-time drift guard, and `--adopt-schema` for hash-only drift. Full design:
  **[docs/design/multi-schema-interop.md](docs/design/multi-schema-interop.md)**. Motivating findings:
  [0009](docs/findings/0009-decompiler-logiccommand-instance-read-desync.md) /
  [0010](docs/findings/0010-insert-must-match-target-stream-type-schema-hash.md).
  - 📋 **Characterize the R23 / R24 / R25 community patches, then support them (later).** The community "R-series"
    patches run the game at a version **past retail 1.3**, and real mods target them (the 4K texture pack targets
    **R25**, not 1.3 — finding [0021](docs/findings/0021-community-mod-texture-geometry-mechanism-recon.md), and that
    version gap is why its loose-file route is *attested-not-tested* on 1.3). To make OpenWrath compatible — read/author
    KW data for R23/24/25 and support mods built against them — first **characterize each patch**, don't guess: diff the
    patch's streams/manifests against retail 1.3 to record (a) which streams/records change, (b) the per-type
    **TypeHash** drift (the [0016](docs/findings/0016-static-mod-stream-is-complete-replacement-not-overlay.md)
    version-blindness class — a wrong TypeHash is byte-exact-green yet crash-in-game), and (c) any new/changed record
    types or schema. Version-stamp the result (invariant 4) and feed it into the **TypeHash-keyed layout registry**
    above (default + an additive, derive-and-verify set of supported versions). Discipline: characterize the
    *mechanism*, reimplement clean, ship zero patch/EA content; each patch → a dated finding version-stamping its
    deltas. **For later** — the retail-1.3 byte-exact surface + the Blender/texture frontier come first.
- 📋 **Native-Windows target — one core, both platforms (near-term, cheap).** OpenWrath does *not* carry two
  codebases: the engine is already platform-agnostic C# (every project is plain `net8.0`, with no `DllImport`, no
  `-windows` target framework, and no `System.Windows`/`Microsoft.Win32`), and the modkit is Python — so ".NET is
  cross-platform" means "one core, built for Linux *and* Windows" is largely the architecture already. Today
  Windows is served by running the Linux toolchain under **WSL** (parity + the filesystem-case-sensitivity class
  already handled). Make **native Windows** (no WSL) a first-class build: a **Linux + Windows CI matrix** gated by
  the same `roundtrip.sh --from-binary` oracle on *both*, with the residual platform quirks closed (path
  separators, filesystem case-sensitivity, line endings). Low-risk, keeps the verified engine intact — this is how
  the "shared core" idea lands in the stack that exists today.
- 📋 **Rust reimplementation — long-horizon, gate-guarded.** A from-scratch Rust OpenWrath, for: a single
  self-contained **static binary** (no .NET runtime to install), one `cargo` codebase → **Linux / Windows / macOS**,
  native **speed**, a codebase that's **solo-maintainable in Rust**, and **interop with the SAGE-Rust ecosystem**
  (the native-Rust RA3 `BinaryAssetBuilder` is prior art that a Rust SAGE compiler works at 1.0 scale). **The
  decidable gate is what makes this safe — rare among rewrites:** port **type-by-type**, and for each type the
  round-trip gate proves the Rust output byte-identical to **both** EA's shipped bytes **and** the existing C#
  engine's output, so the verified C# engine serves as a *second reference oracle* and the migration is incremental
  and provable, never a trust leap. Natural phasing: the **engine** (compiler/decompiler) first — where the perf,
  single-binary and ecosystem-alignment wins concentrate *and* the gate can verify it — while the **Python modkit
  stays** (already cross-platform), with the gate as the contract between them. **Non-goal:** shipping any
  Rust-emitted type the gate has not proven byte-exact. Rust buys a binary and a codebase, never a relaxed oracle.

## Programmable modding environment (Lisp + the behavior layer)
A **power/depth tier**, not an accessibility layer (the Blender add-on is the on-ramp) — the deliberate *opposite* of
the "GUI-first, hidden simple mode" non-goal below. The thesis: **a mod becomes a program.** SAGE's asset tree *is* a
tree, and Lisp is homoiconic (code = tree = data), so one notation edits, queries, and generates the mod. Every item
here is **📋 vision**, and all rest on one rule that keeps them safe: the layer is **thin** — it emits authoring XML
through the existing **verified compiler** (and documented scripting interfaces), so correctness is inherited **by
construction** and the byte-exact gate stays the only oracle. The watch-line (invariant 3): the moment it re-derives
format knowledge instead of calling the CLI/compiler, it has drifted from *layer* into *fork*.
- 📋 **Lisp authoring DSL over the asset graph.** Decompiled assets load as s-expressions; the power user gets
  **bulk & relational edits** ("buff every Nod vehicle 20%", "cost = Σ components ×1.5"), **parametric / generative
  content** (whole tiers of units/variants from a template), **programmable graph queries** (`trace` / `uses` as
  code), and a **reusable modding vocabulary** (macros like `(give-flying …)`, `(make-epic …)` — share *transforms*,
  not just finished mods). The leverage comes from composition; the bespoke logic stays in the verified core.
- 📋 **The behavior layer — Lisp → Lua (a new pillar; recon-first).** KW exposes a **runtime Lua scripting layer**
  (confirmed in the SDK: `Game Files/Data/Scripts/scripts.lua` + `scriptevents.xml`, a `SageLuaScriptSection`). The
  engine fires events (`OnCreated`, `OnDamaged`, `OnBuildingComplete`, …) → named Lua functions → which call back into
  exposed engine functions (`ObjectHideSubObjectPermanently`, `ObjectBroadcastEventToEnemies`, …). That Lua is
  repetitive, generated-looking code (a DSL sweet spot) and Lisp → Lua is a natural transpile (Lua is Lisp-ish:
  first-class functions + tables), so a Lisp behavior DSL could **compile to engine-ready `scripts.lua`**. Discipline:
  OpenWrath doesn't model this layer yet; whether `scripts.lua` is mod-overridable (loose-file vs. stream) needs the
  **decidable in-game test** (don't assume — the 0029 class burned us on "loose-file just works"); and authoring Lua
  is **not engine RE** — it targets a *documented* interface (`scriptevents.xml`, `Documentation/Scripting.html`, the
  exposed engine functions), squarely in OpenWrath's lane. Start with a **dated recon finding**, not a build (the same
  rule as the apt-UI pillar).
- 📋 **One language across data *and* behavior — the unification.** The same Lisp form expresses a unit's stats
  (→ authoring XML) *and* its behavior (→ Lua) — two engine layers that are otherwise entirely separate formats, under
  one authoring surface. No existing SAGE tool does this.
- 📋 **The unified semantic layer — Lisp and a future GUI as two front-ends over it.** The keystone, and how OpenWrath
  *earns* a GUI without betraying the non-goal below. Factor the model + operations (load the asset graph, query,
  transform, emit data + Lua) into the shared API; the **Lisp is one front-end, a GUI is another** — both emit through
  the verified compiler. Building the Lisp first is the point: a DSL *forces* the operation-set to be named cleanly, so
  it becomes the **executable spec of the modding API** the GUI then stands on. The two become **isomorphic** — a GUI
  "armor ×1.2" *is* the Lisp `(scale armor 1.2)` — so the GUI **cannot hide capability** (anything it does is
  expressible in Lisp and vice-versa). That is the clean resolution of *"great docs over a hidden simple mode"*:
  accessibility **and** full depth, neither a reduced version of the other (the Emacs model — the UI as a view over the
  operations).
- 📋 **Reproducible mods-as-code → verifiable multiplayer sync.** If a mod ships as the Lisp **recipe** (small,
  readable, diffable) and compilation is **deterministic**, everyone running it regenerates **byte-identical** game
  data — so a modded cohort stays in sync *with each other*, and a **hash of the regenerated streams becomes a
  decidable "are we running identical data?" check** before a match (verify-don't-assert for multiplayer data; pairs
  with **[diff-plus-assemble-at-install](docs/design/diff-plus-assemble-at-install.md)** — ship the recipe, assemble
  locally). **Honest scope:** the guarantee is the *compiler's* deterministic build (already `-p:Deterministic=true`;
  "reproducible across everyone's machines" is a property to **verify**, not assume); it does **not** make mods
  online-safe against *vanilla* / official C&C:Online — modded streams diverge from retail and are not-online-safe
  (0017/0030); and a service's own version/CRC matching must still *accept* custom data. OpenWrath can guarantee **data
  identity across players**, not that a service **permits** it.

**Discipline (all of the above):** power/depth tier, never the accessibility on-ramp; a **thin** layer over the CLI
(invariant 3 — no re-derived format logic); correctness **by construction** (emit through the verified compiler /
documented interfaces; the byte-exact gate remains the oracle). Relationship to the **Rust reimplementation** above:
the layer targets the **CLI boundary**, so it rides whichever core is underneath (C# today, Rust later) unchanged.
Community-mod discipline holds for the behavior pillar too — characterize the mechanism, reimplement clean, ship
nothing of theirs (**[community-mods-as-frontier-reference](docs/design/community-mods-as-frontier-reference.md)**).

## Interop with metaMod (the community Lua ecosystem) — cooperate, don't compete
**[metaMod](https://github.com/MetaIdea/cnc3-metamod)** (MIT) is the community's incumbent framework: a **runtime
SAGE-Lua gameplay layer** (shops, gamemodes, diplomacy, a `ModScripts` loader for external `.lua`) **plus** an **XML
asset mod** (`MetaMod-KW/Data/Static.xml` — a standard `uri:ea.com:eala:asset` manifest + Weapon/Upgrade/structure XML
+ `.w3x` art). OpenWrath cooperates as an **upstream, authoring-time file producer** — it compiles data and generates
script *text*; metaMod (or the engine's own Lua loader) owns the runtime. That division gives OpenWrath a clear
value-add — **build + verify + ergonomics** — without duplicating metaMod's runtime. *Source-level recon
(2026-12-19); a dated finding to follow — the wedges below are 📋 targets, not yet exercised.*

**The boundary (the engine-RE / injection line, encoded so it can't blur):** OpenWrath only ever **reads documented
formats/APIs and produces files, before the game runs.** Fine: compiling EA's XML asset format; generating `.lua`
against the *published* SAGE command list (`_extras/ALL_SAGE_LUA_COMMANDS.txt`), `scriptevents.xml`, the SDK
`Scripting.html`, and metaMod's published reference; linting against those; reading metaMod's MIT Lua *source* for its
conventions (open code, not the closed engine). **Off-limits:** disassembling the game binary for undocumented calls or
VM internals; and building / shipping / replicating any **loader, injector, hook, or binary patch** — metaMod's own
loader (its `*ModInjection` names) is *its* mechanism; OpenWrath may depend on it being installed but never becomes the
thing that loads into the engine. The oracle split holds: the **XML side is byte-exact**, the **Lua side is in-game
acceptance (stated tier)** — never assert runtime behavior.

- 📋 **Wedge 0 — compile the data half (byte-exact-gated; the most obviously-upstream step).** metaMod's `Data/*.xml`
  + `Static.xml` is exactly the asset format OpenWrath already compiles. First decidable test: round-trip metaMod's
  Data XML through the compiler and bucket per type — a native-Linux, byte-exact build of a real community mod's data
  half (what WrathEd does lossily + Windows-only). No new format work; it exercises the existing gate on community XML.
- 📋 **Wedge 1 — a `.lua` module bundler (the pain the community just voiced).** In a community thread (2026-12-10/19)
  a modder asked for modular `.lua` with includes (like HLSL `#include`); the framework's author noted it works only
  *outside* the `.big` and "complicates the mod install"; another modder's answer was *"just embrace the 30,000
  lines."* A **build-time bundler** — author many small modular `.lua`, compile into the **one install-ready
  `scripts.lua`** that ships inside the `.big` — resolves all three at once (modular authoring, clean single-file
  install, no monolith). Pure text transform; no Lisp, no engine touch. Correctness anchor: faithful include-expansion
  (parses + loads), in-game-equivalent to the sources (stated tier).
- 📋 **Wedge 2 — a Lua linter (verify-don't-assert, for Lua).** Hand-authored scripts call hundreds of string-keyed
  commands with **no checking** — a typo'd `ExecuteAction("CREAT_OBJECT")` or a wrong-arity call just **silently
  no-ops in-game** (the laser-triad / forward-ref silent-failure class). Lint `.lua` against the published command
  list + metaMod's reference: **command-name existence is reliable**; arg-level checks are limited (the list shows
  `...` params, no types/counts). No Lisp, no engine RE; immediately useful.
- 📋 **Wedge 3 — the Lisp DSL emits `script.*.lua` (the behavior pillar, on a real target).** Every metaMod script
  repeats a `do / local ModScriptName / ModScripts["status"] / RegisterRepeatFunction / namespace-table / functions /
  end` scaffold, with config as Lua tables — pure boilerplate over a string-keyed command vocabulary. A Lisp macro
  layer collapses the scaffold and auto-derives builtins **from the command list itself** (the list is the spec); the
  Wedge-2 linter then becomes correct-by-construction. Sits on top of the Wedge-1 bundler. See **Programmable modding
  environment** above.

**Sequencing:** Wedge 0 and the bundler are the cheapest, most-visible, Lisp-free wins (Wedge 0 only exercises the
existing gate); the linter is next; the Lisp DSL lands last, on ground the first three have made solid. Each is gated
by its own oracle (byte-exact for data; in-game acceptance for anything the engine runs). Decidable first steps before
any build: compile metaMod's `Static.xml` on-box, and generate one trivial `script.*.lua` and confirm metaMod loads it
in-game.

## Content pipeline
- ✅ Mod pipeline utilities in `pytools/` (BIG4 archive, RefPack, stream/manifest inspect + splice).
- ✅ **Art — `W3DAnimation` byte-exact vs shipped** (Pillar 2, first milestone). Decompile ↔ recompile via the
  W3X compiler, with lossy time-coded / adaptive-delta channels **passed through** in their shipped compressed
  form (no re-compression — §4 tiered fidelity, done right). Verified from the **pristine** schema: seed-7
  sample **125/125** byte-exact + all four channel-codec cases (mixed / time-coded / adaptive-delta / empty);
  data types regression-clean (Armor 207/207, Weapon 456/456). The runtime channels are bound to EA's own
  `AnimationChannelTimecoded`/`Delta` types **in code** (`SchemaSet.BindRuntimeAnimationChannels`), never by
  editing a BYO schema file (finding 0014); §3 drift-seeds deduped (shared float-render, one channel-typeid
  source, one reader-dispatch helper).
- ✅ **Art — `W3DMesh` byte-exact vs shipped** (Pillar 2, second milestone). Decompile ↔ recompile via the W3X
  compiler, with the packed `W3DMeshVertexData` (interleaved vertex buffer + D3D declaration + bone-remap table)
  **passed through** in its shipped runtime form — a `<VertexData>` element the compiler writes straight back, no
  re-packing (the `W3DMeshProcessor` packer is lossy; §4 tiered fidelity, done right — the mesh analogue of the
  W3DAnimation pass-through). Verified from the pristine schema: seed-7 sample **300/300** byte-exact across plain,
  skinned (bone-remap), and `AABTree` collision meshes; data types regression-clean (Armor 207/207, Weapon
  456/456). Runtime vertex data bound in code (`SchemaSet.AugmentRuntimeMeshVertexData`), never by editing a BYO
  schema (finding [0018](docs/findings/0018-w3dmesh-byte-exact-via-runtime-vertexdata-passthrough.md)); two latent
  AABTree bugs fixed in passing (anon-inline scalar list, `**`-marshaler stack-address push).
- 📋 **Schema-overlay registry** — the permanent home for in-code schema augmentations. There are now **two**
  prototype bindings (W3DAnimation's runtime channels + W3DMesh's runtime `<VertexData>`), both data-shaped and
  both currently accreting in `SchemaSet` — i.e. the "when a second one is needed" trigger has arrived. Migrate
  them into a general registry of owned, declarative overlays (per-type, versioned). (The owned-schema-file /
  `xs:redefine` variant is the documented alternative to evaluate then.)
- ✅ **Art — `W3DContainer` (HLod) / `W3DHierarchy` / `W3DCollisionBox` byte-exact vs shipped** (Pillar 2, third
  milestone). The connective tissue that binds meshes to a skeleton + LODs; plain sequential structs (no lossy
  packed form), so handled by the **ordinary pipeline** — type registration + hand-written marshalers — with **no**
  runtime pass-through and **no** in-code schema binding (deliberately not overfitting the mesh/animation answer).
  The one refinement: `SubObject.RenderObject` is a schema `xas:refType` *choice* (`<Mesh>`/`<CollisionBox>`), so
  the decompiler now picks the wrapper from the **referenced asset's actual type** via a schema-driven index (no
  hardcoded element/type name). Verified against `static_common` seed-7 samples (150 each) all byte-exact; whole
  corpus decompiles clean (finding
  [0019](docs/findings/0019-w3dcontainer-hierarchy-collisionbox-byte-exact-plain-pipeline.md)). Closes the W3D
  model graph.
- ✅ **Particles — `FXParticleSystemTemplate` byte-exact vs shipped** (content pipeline, first *data* type). An
  ordinary data type that was only ever un-registered: the model + full polymorphic-module marshaler suite
  (Physics / Draw / Volume / Velocity / Update / Event) already existed, so it round-trips through the **plain
  pipeline** — one registration line, **no** runtime pass-through, **no** in-code schema binding. KW TypeHash
  `0xA0C56702` harvested from shipped `static_common` (the commented scaffold's `0xA148D511` is the TiberiumWars
  table — 0016 version-trap avoided); comparator-wildcarded, so harvested-not-oracle-verified. One schema-driven
  decompiler fix: a required (`minOccurs=1`) single polymorphic-module element whose binary pointer is null (the
  reworked-laser / Redeemer / beam / railgun family) decompiles to an **empty wrapper** (`<Velocity/>`) — which
  compiles straight back to the null pointer, byte-exact. seed-7 **150/150** + all **35** null-module systems
  byte-exact; whole corpus 1674 decompile clean; regression-clean (Armor 207/207, Weapon 456/456, W3D still exact,
  schema-selftest pass, GameObject inert). Finding
  [0020](docs/findings/0020-fxparticlesystemtemplate-byte-exact-plain-pipeline-plus-required-empty-module.md).
- 🔧 **Art — textures (DDS).** Build order from 0021 (oracle-strongest first).
  - ✅ **UI-atlas records** (`PackedTextureImage` / `OnDemandTextureImage`) — byte-exact via plain registration,
    whole-stream 870/870 + 123/123, finding 0022.
  - 🔎 **`Texture` / `OnDemandTexture` record layout** characterized (finding 0023, Recon): the `Texture` record is
    a 12-byte header + a **literal D3D9 DDS blob** (DXT1/3/5 + uncompressed, full mip chain), relocated by one relo
    entry; `OnDemandTexture` is an 8-byte all-zero lazy placeholder. Next milestone: **shipped-payload pass-through**
    (the W3DMesh/0018 pattern) → byte-exact for *shipped* textures without reimplementing the compressor.
  - 📋 **New/authored textures (the pixel path).** Can't bit-reproduce EA's DXT compressor, so a **stated weaker
    tier**, never reported as byte-exact ([verification-blind-spots](docs/design/verification-blind-spots.md) §4).
  - 📋 **Loose-file `add-search-path` override** (the route the 4K pack rides) — a packaging feature gated on
    in-game acceptance, not a compiler change; separate later phase.
- 📋 **Maps** (greenfield `.map` reader + writer; 96 shipped maps as corpus) and **sound** (native EALayer3
  decode; faithful-not-identical re-encode) — later pillars, each its own dedicated run.
- 📋 **Art / asset compilers** for new-content mods — the big build. Unlocks making *new* assets, not just editing
  existing ones; a separate effort from the data toolchain above.
- 📋 **UI — apt (in-game menu/HUD) decode + recompile** (later pillar, deferred — not now). KW's UI screens are
  compiled **apt** assets (EA's Flash/ActionScript-derived UI system): `AptAptData` (`.apt` layout + ActionScript
  bytecode), `AptConstData` (`.const` constant pool), `AptDatData` (`.dat` import list), and `AptGeometryData` (vector
  shapes) — plus the `Texture` art. **Today:** the art is byte-exact (`ui-gallery` / finding 0024) and the apt triplet
  is **raw-extract-only** (bytes recoverable, not decoded — pair with OpenSAGE to read). **What the decoder unlocks:**
  *editing KW's own in-game UI* — decode a menu/HUD screen's layout + logic + shapes, change it, **recompile → the game
  renders your modified UI** (custom menus, reskinned/rearranged layouts, new buttons, HUD changes; part of the long
  "build a game on SAGE" arc). **Not needed** for extracting or redesigning-the-art-elsewhere (the UI-asset use case —
  `ui-gallery` already covers that); this is specifically for modding the game's UI itself. **Scope:** a big pillar
  (Flash-derived bytecode + const pool + geometry), **recon-first** — characterize the format and confirm a byte-exact
  **round-trip oracle** before building (the `.dat`'s `"; Created by AptToXml"` marker hints EA had an apt↔XML tool;
  that would be the oracle anchor). OpenSAGE's apt tooling is a **mechanism reference** — study it, reimplement clean,
  ship nothing of theirs (community ≠ ground truth; BYO/zero-EA holds). Start with a dated recon finding, not a build.
- ✅ **Blender integration** (viewer → importer → exporter) — **the round-trip tier is DONE.** A Blender
  add-on that is a **thin front-end to the OpenWrath CLI** — scene ⇄ W3X authoring XML — so format knowledge never
  forks into a plugin (§3 at ecosystem scale). The CLI **re-pack equality test** (0025), the **viewer** (0026), the
  **textured viewer** (0027), and now the **exporter + the Blender byte-exact roundtrip gate** (0028) have all shipped.
  The gate `tools/blender-roundtrip-gate.sh` proves `decode ∘ Blender(save+reload) ∘ export ∘ packer == shipped`
  **byte-exact** for unmodified W3DMesh (incl. `<FXShader>`) + the graph types and the full NOD Redeemer (49/49),
  reusing the 0025 oracle with Blender in the loop — the project's reliability keystone reaching the ecosystem edge.
  Authored/**edited** geometry is a **stated tier** ("loads + renders"), never byte-exact (§4); the gate bounds the
  exporter to the 0025-verified packer paths. Design: **[docs/design/blender-integration.md](docs/design/blender-integration.md)**.
  **Still open on this thread:** semantic `W3DAnimation` decode (keyframes, for live deform / the 0026 soft-blend
  residual), `FXShaderMaterial` normal/spec slots, and new-content authoring (the §4 frontier).
  - 📋 **(perf, deferred — not now) Speed up `openwrath blender view` / `model` decode.** `_decode_model` spawns a
    **separate `bab-decompile` (dotnet) process per asset** — container + hierarchy + every mesh + every collision
    box + every texture — so a full model is dozens of cold .NET starts (the NOD Redeemer: ~34 meshes + collision
    boxes + textures), which is the dominant wall-clock cost. Correctness is unaffected; it's just slow. Optimize by
    **batching into far fewer invocations** — e.g. one `decompile-stream` pass per needed type (the verb already
    supports `--type` + `--semantic-mesh`, decoding all instances of a type at once) instead of one `--only <name>`
    per asset, or a single warm/long-lived decode process. Profile first to confirm dotnet-startup is the cost before
    optimizing. Keep the single `build_decode_argv` source of truth (invariant 3).
  - 📋 **(viewer, stated-tier, optional) House/team-color preview.** In-game a player's **house color** recolors the
    masked regions of a unit (the NOD-red accents → blue/green/… per player) at **render time**, via the `Objects*.fx`
    shader + a team-color **mask** (no dedicated mask slot in the shader → the mask rides a channel of an existing
    texture, most likely the diffuse alpha — standard SAGE practice). The colour itself is a **per-player runtime
    constant the engine feeds the shader — NOT stored in the model** (evidence: shaders carry a `HouseColorPulse`
    constant but no stored colour value). The viewer today correctly shows the **default base diffuse** (red for NOD);
    a future option could preview a chosen house colour by implementing the shader's house-colour path in Blender —
    cosmetic, **stated-tier** (full `FXShaderMaterial` semantics don't map cleanly, per the design doc). **Irrelevant
    to the byte-exact exporter:** team colour isn't in the model bytes; only static shader constants like
    `HouseColorPulse` are, and those already round-trip inside the `<FXShader>` block.
  - 📋 **(viewer, stated-tier, optional) Additive/translucent FX-mesh blend.** The effect meshes (muzzle/laser glow,
    flashing lights) are drawn **additive/translucent** in-game but the viewer shows them **solid** — it maps only the
    base-color texture onto an opaque Principled BSDF and sets no blend mode. Cosmetic, same stated-tier class as the
    house-colour / NormalMap gaps. **Unlike house colour, the blend data IS in the decoded bytes** — `DefaultW3D.fx`
    meshes carry `<Int BlendMode>` / `<Int SecondaryTextureBlendMode>` / `<Float Opacity>` / `ColorEmissive` /
    `DepthWriteEnable` constants — so a future viewer option could map `BlendMode`→Blender `blend_method`
    (additive→emission+blend), `Opacity`→alpha, `ColorEmissive`→emission for a faithful preview **without inventing
    data** (still a heuristic approximation of the compiled `.fx`, so stated-tier, not byte-decidable). **Irrelevant to
    the byte-exact exporter:** those blend constants round-trip verbatim inside the `<FXShader>` block, so an exported
    mesh keeps its correct in-engine blend regardless of how Blender previews it.
- 📋 **Community mods as frontier existence-proofs** (research strategy). The KW community has shipped content
  OpenWrath can't yet produce — 4K/HD **texture** add-ons, total-conversion mods with **new geometry**, and
  **particle/FX** patches (e.g. reworked laser effects). Each proves the retail engine *accepts* a kind of non-EA
  content; studying the **mechanism** (not their bytes) turns "frontier, no oracle" into "stated tier + in-game
  acceptance gate." The corpus spans three tiers: particles (`FXParticleSystemTemplate` — likely a **data type →
  byte-exact**, already scaffolded/commented in the XmlCompiler), new geometry (the mesh **re-pack** path), and
  textures (true §4 frontier). **Discipline:** community mods are NOT ground truth (EA bytes / in-game remain the
  oracle); BYO/zero-EA holds — characterize the format, reimplement clean, ship **nothing** of theirs; credit the
  source. Each examined mod → a dated finding that promotes a type in COVERAGE. Design:
  **[docs/design/community-mods-as-frontier-reference.md](docs/design/community-mods-as-frontier-reference.md)**.
- 📋 **Authoring helper tools — from the external-model retarget experience** (replace a KW unit with a user-made
  Blender model onto the Nod Vertigo, incl. new fire bones + a rapid dual laser). Each item is a concrete
  friction point hit end-to-end; the goal is that the **user** can do this in Blender without re-deriving engine
  conventions or guessing coordinates. Ordered by pain × reuse:
  - 📋 **Whole-model uniform resize (one lever, consistent).** Resizing a rigged unit means scaling the mesh **and**
    the skeleton **and** the collision box together (degree-1 homogeneity: positions ×S, directions/weights/rotations
    untouched). `tools/scale-model.py` already does this for a decoded model, but the Blender *retarget* path scaled
    only the mesh — so the fire bones ended up at 1/10 scale near the origin and the collider didn't match. Make
    whole-model scale a **first-class step**: a `openwrath model scale <factor>` and a Blender **operator** that scale
    mesh + hierarchy + collision in lockstep. (The GameObject `Scale` attribute does NOT resize an aircraft's drawable
    — mesh-level scale is the real lever; capture that in the tool so nobody rediscovers it.)
  - 📋 **Model orientation inspector + re-orient/bake.** The nose axis had to be rediscovered by trial (the ship's
    forward was +X, not the assumed +Y). `openwrath model inspect` should report bounds, the **likely forward axis**
    (longest / pointy end), and symmetry; a `--yaw/--pitch` (CLI) or Blender operator should rotate **and bake** so
    the model faces the engine's forward convention. Removes the orientation guesswork + relaunch cycles.
  - 📋 **Bone-placement preview (render-to-place, no game relaunch).** Placing fire/attach bones blind by coordinate
    is the slowest loop. This session hand-built a Blender render of the mesh with marker spheres (top/side/front +
    axis cones) to see where a bone lands — that should be a built-in: `openwrath model preview [--bone x,y,z ...]`.
    For the **user**, the natural flow is placing the bone in Blender's viewport directly; the round-trip for that
    already works (add/move pivots, findings 0040/0047) — so the preview tool mainly serves the headless/CLI path and
    quick iteration.
  - 📋 **"Add weapon fire bone" Blender operator + the routing convention, documented.** Routing a weapon to bones is
    an undocumented engine convention: `WeaponLaunchBone BoneName="FX_X"` resolves as **prefix + 2-digit barrel**
    (`FX_GUN`→`FX_GUN01/02`), falling back to the exact name; **simultaneous** fire needs multiple PRIMARY hardpoints
    each keyed by `WeaponSlotID` to a **specific** bone in the draw module (the Redeemer's trick). An operator that
    creates a correctly-named fire bone at the 3D cursor and (optionally) wires the draw-module `WeaponFireFXBone` /
    `WeaponLaunchBone` mapping would make multi-barrel/simultaneous weapons a few clicks instead of hand-XML.
  - 📋 **GameObject stat/behavior override helper (no hand-wrapped XML).** Every tweak — `MaxHealth`, weapon swap,
    remove intrinsic stealth, stop circling, swap to a hover locomotor — meant hand-writing a `joinAction` override
    **inside the correct wrapper** (`<Draws>`/`<Behaviors>`/`<Body>`/`<AI>`), with "unexpected module in GameObject"
    when the wrapper was wrong. A `openwrath unit set <id> --health N --weapon W --scale S …` that emits the correctly
    wrapped sparse override would remove a whole class of schema errors.
  - 📋 **Weapon/locomotor clone-and-tweak helper.** The rapid laser was a hand-copy of `NODWarmechTriPointLaser1`
    with every timing ÷8 and the aim widened. `openwrath weapon clone <src> --as <name> --fire-rate x8 --aim 180d`
    (scales `PreAttackDelay`/`FiringDuration`/`ClipReloadTime`) — and the same for locomotors (hover/speed) — turns a
    careful manual copy into one command.
  - 📋 **One-shot "make this unit fire a laser" operation + the cross-file triad lint (finding 0050).** A laser
    BEAM needs a 3-part `LaserId`-keyed triad spread across three places — `ActivateLaserNugget` (weapon),
    `LaserDraw` (`<Draws>`), and the easily-missed **`<LaserState>` behavior** (`<Behaviors>`) — and omitting the
    last draws **no beam with no error** (cost ~a dozen rebuilds + two mapping agents this session). A
    `openwrath unit make-laser <unit> --slot N` helper should add all three legs with matching ids atomically;
    and a lint should warn when a `LaserDraw`/`ActivateLaserNugget` `LaserId` has no matching `LaserState`. This
    is the archetype of the broader principle below.
  - 📋 **PRINCIPLE: graduate every solved engine rabbit-hole from "a finding we remember" to "a button that does
    it right."** The seamless modder front-end's core value is that nobody re-derives these undocumented
    cross-file engine semantics (overlay recipe, projectile stream order, texture D-twin, the laser triad, …).
    Map once, bury in one operation; keep it transparent/decomposable (see memory `convenience-wraps-cli-never-replaces`).
  - ✅ **"Element footprint" tool — show every element type a concept touches + how they co-occur (DONE this
    session).** `openwrath footprint <keyword> [--check UNIT|file] [--json]` scans the SDK authoring source and
    reports every element TYPE whose name carries the keyword, how many files each is in, the matching attributes,
    and — the payload — **which types co-occur in the same file** (likely required companions). The core pain this
    session was having no way to SEE that "a laser" spans `ActivateLaserNugget` (weapon) + `LaserDraw` (`<Draws>`)
    + `LaserState` (`<Behaviors>`). `footprint laser` now prints *"a file with LaserDraw also has: LaserState
    (20/33), SweepingLaserState (8/33)"*, and `--check <unit-or-mod-file>` reports *HAS: LaserDraw / NOT IN THIS
    FILE: LaserState* — **verified to flag the exact pre-fix Vertigo bug** (finding 0050). Next (the heavier
    variant): learn co-occurrence from decompiled SHIPPED units (cross-file, so the weapon's nugget counts too)
    and turn the companion check into the lint named above. Generalizes to every required-companion trap.
  - ✅ **Footprint now spans three layers — concept-map + draw→skeleton resolution (DONE this session).** Two gaps
    the retarget exposed: a concept whose controller isn't named after it (the health bar is `<Geometry>`, not a
    draw), and a bone reference that resolves against a *separate* FX model's skeleton, not the unit's main one
    (the contrails live in `W3DHierarchy:NUVERTFXBONES`, attached via `AttachToBoneInAnotherModule`, so editing
    `NUVERT_SKL` did nothing). Added: (a) a `_CONCEPT_MAP` so `footprint health|selection|trail|stealth` prints the
    real controlling element; (b) `footprint <kw> --check UNIT --models --target <mod>` which resolves each draw's
    `<Model>` to its `W3DContainer`/`W3DHierarchy`/`W3DMesh` in the stream index (following container refs when the
    hierarchy name differs, e.g. `NUVert_SKN`→`NUVERT_SKL`) and **flags any draw whose bones resolve against a
    different skeleton than the main draw** — the exact miss behind the contrail retune. CI-safe unit tests cover
    the parser, the concept-map and the cross-skeleton flag (synthetic fixtures, no EA content).
  - ✅ **Three retarget-workflow diagnostics — catch silent authoring traps BEFORE a ~2-min build (DONE this
    session).** All reuse existing authorities (the shared `_parse_xml`; the Blender addon's `w3x_xml` parser,
    imported not re-derived; `cmd_inspect`'s decompile path) and are pure-function-cored + CI-unit-tested on
    synthetic fixtures. (a) `openwrath weapon-audit <paths>` — a source-only lint for two authoring gotchas
    nothing errors on (finding 0052): a weapon fired by `WeaponFireSpecialAbilityUpdate` that relies on
    `PreAttackFX` (EA's shipped special weapons declare `FireFX` — match that pattern), and radius damage whose
    declared affiliation scope / filters leave neutral tiberium in range (the neutral-collateral case). (b)
    `openwrath frames <unit>` — a **render-frame tracer**: shows which pivot each draw is anchored to and flags
    a mesh + an FX draw anchored to *different* pivots, plus every non-unit `FixupMatrix` diagonal (stored
    values). It echoes STRUCTURAL stream facts only — it computes **no** world positions and does not model
    runtime behavior (the pivot-composition math lives in the Blender path; not re-derived). Verified both ways
    on `NODVertigo`: base → ⚠ different pivots, re-anchored source → ✓ one anchor.
  - **`build-local` speed (profiled this session: ~116s = splice 62s + complete-stream assemble 24s + compile
    20s).** The splice runs `splice_asset.py` once per override, each rewriting the whole ~400 MB stream (N full
    copies); the complete-stream assemble is identical every build (pure function of the read-only base bigs); the
    compile is 23 separate `dotnet` BAB startups.
    - ✅ **Complete-stream cache (DONE this session).** The assembled complete stream (patch overlay + base chain,
      no user edits) is cached under `$XDG_CACHE_HOME/openwrath/complete-stream`, keyed on the read-only base/patch
      bigs' (path,size,mtime) + the assembler's content hash, so it self-invalidates on a patch/overlay/assembler
      change. A hit points `comp` straight at the cache (zero-copy — the splice never mutates it). Gated
      byte-identical: cold vs warm builds produced the same output big (sha `1b76ea3c…`); ~122s → ~95s.
      `--no-stream-cache` / `OPENWRATH_NO_STREAM_CACHE` forces a fresh assembly.
    - ✅ **Batched splice (DONE this session).** A new `lib/linked_stream.py` is now the ONE authority for the
      manifest/bin/relo/imp edit format; `splice_asset.py`/`insert_asset.py` are thin wrappers over it, and
      `_apply_overrides` (shared by `bake` + `build-local`) applies all N replaces + inserts in ONE load→save
      pass instead of N subprocesses each rewriting the whole ~400 MB stream. Gated byte-identical both ways
      (cached + fresh-assembly builds produced the same output big, sha `1b76ea3c…`). Combined with the stream
      cache: **~122s → ~32s** warm (and ~62s on a fresh assembly). CI unit-tested on a synthetic stream
      (load→save byte-identical, replace/insert, apply_many==single-op).
    - ⛔ Per-source compile parallelism is **not possible**: BAB holds a single-instance named Mutex (its
      `ResidentInstance`), so two concurrent `dotnet BinaryAssetBuilder` processes crash ("Object
      synchronization method was called from an unsynchronized block of code"). Tried a 16-way ThreadPool;
      it failed exactly this way (the byte-identical gate caught it — nothing shipped). The ~25s compile is
      now the dominant cost in the warm-cache loop; the real fix is 📋 **BAB resident mode** — keep ONE warm
      BAB process and feed it the sources, eliminating the ~1s × N process startup — a larger, separate task.
  - 📋 **Targeted draw-bone override (don't rewrite the whole draw).** Simultaneous per-slot bones required overriding
    the `ScriptedModelDraw` — either copy ~190 lines or risk a minimal replacement. A helper that patches **only** the
    `WeaponFireFXBone`/`WeaponLaunchBone` mappings of a slot (leaving the rest of the draw intact) would be safer.
  - 📋 **Reference-check: register a mod's OWN new assets before validating.** The pre-flight flags a brand-new
    `WeaponTemplate` referenced by a GameObject **in the same mod** as a hard `[error]` (its reference scope doesn't
    know about not-yet-shipped intra-mod assets), forcing `--no-check`. The checker should collect the mod's declared
    asset ids first, so a new weapon/locomotor/bone isn't a false error. (Low effort, removes a confusing gate.)
  - ✅ **Added-bone `FixupMatrix` default (DONE this session).** A bone authored in Blender had no `FixupMatrix`, which
    the schema requires on every pivot → the hierarchy failed to compile. Fixed with a shared `w3x_xml.identity_fixup()`
    used on the add-bone export path, guarded by the skeleton structural-edit gate. Adding fire/attach bones now
    compiles end-to-end.

## Packaging & docs
- 📋 **Nix flake** + reproducible, cross-distro builds (bring-your-own game data; ship no game content).
- 📋 **Native-Windows pillar — adoption (later).** The entire C&C modding community (and C&C:Online) is on Windows;
  today OpenWrath runs there only via **WSL**, whose setup is the #1 friction point real users hit (community
  feedback, 2026-11-28). Removing it is the biggest adoption lever. **Crucially this is NOT a rewrite/migration** —
  OpenWrath *is* a Windows tool (EA's BinaryAssetBuilder) ported **to** Linux, so the core is already cross-platform:
  the **.NET compiler/decompiler runs on Windows natively** (`dotnet`, invoked via argv lists / `_dotnet_env`, no
  `shell=True`), the **Python modkit is ~80% there** (already has `sys.platform`/`is_wsl()`/`%USERPROFILE%`/`.exe`
  branches from the `projects_dir` work), and the **Blender add-on is cross-platform** (shells to the CLI). The 14
  bash scripts (dev/test **gates**, ~1.7k lines) are **not on the end-user path** — they don't block a Windows user.
  **The actual short break-list for a native-Windows *end-user* path:** (a) replace ~3 POSIX shell-outs in the modkit
  — `pgrep` (game-running check), `grep -rlF` (SDK search) — with cross-platform Python; (b) `python3` →
  `sys.executable`/`python` for the lib-script calls; (c) end-to-end Windows-path verification; (d) a **clean
  installer** bundling the dotnet runtime + Python + the CLI (the long pole — and what makes it feel "simple"). Honest
  estimate: a **bounded few-days-to-~2-weeks**, long pole = Windows testing + packaging, not code.
  **Sequencing / discipline:** this is **DX/adoption, not frontier/capability** — it competes with the
  skeleton/shader/content-authoring pillars, so it's deliberately **later**, for when a releasable/adoptable tool is
  the priority. Do it **spike-first** (run the modkit on a Windows VM, enumerate exactly what breaks — turns the
  estimate from a guess into a number; the project's recon-before-building rule). **Cheaper near-term lever meanwhile:**
  a one-command **WSL bootstrap** (installs dotnet + Python + OpenWrath inside WSL, writes the config) kills ~80% of the
  setup friction for ~a day, without a platform port. Keep the CLI the full-power surface on every platform
  (per the "great docs over a hidden simple mode" non-goal below) — Windows gets the *same* tool, not a lesser one.
- 🔧 **Docs & tutorials** — the "Understanding OpenWrath" concept guide (`docs/`) now runs big picture → asset
  streams → authoring XML → references/import graph; next are the decompiler chapter and "your first mod." A
  teaching layer so the format is *understood*, not hoarded.
- 🔧 **Onboarding for contributors** (`onboarding/`) — a doing-first path (understand → use → practice). Planned:
  a sequence of small **practice exercises** (build a pluggable addition against the real tests, with a worked
  solution to check against), and a **practice harness** that reproduces the codebase with one chosen part
  removed, so you can reimplement a real piece (a command, a renderer, a container parser) against the existing
  tests in isolation — one of the fastest ways to truly own a subsystem.

## How we calibrate against prior tooling
The closest reference point, WrathEd, recognizes a wider set of top-level types (~66) but is Windows-only, is
**lossy** (schema-walk decompilation that does not reproduce exact bytes), and crashes on some inputs
(GameObject among them). OpenWrath is deliberately **narrower but deeper**: fewer types, but each one measured
**byte-exact or honestly bucketed against shipped data**, lossless where it claims to be, native-Linux, and
crash-free on arbitrary input. We are **not** at type-count parity and do not claim to be — the goal is a
measured, trustworthy core that widens over time, not a bigger unverified surface.

## Non-goals
- Shipping game content or SDK assets. OpenWrath is interop tooling; you bring your own legally-owned data.
- A GUI-first workflow at the expense of exposed power. Great docs over a hidden "simple mode."
