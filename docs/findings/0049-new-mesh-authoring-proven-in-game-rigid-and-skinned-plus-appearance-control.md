# 0049 — Authoring ENTIRELY NEW meshes for existing units, proven in-game (rigid + skinned) + the appearance-control recipe

**Status:** DONE (2026-12-15). The §4 frontier for *new* geometry is crossed by human eyes in the
running engine. On a Nod Raider Buggy (`NU_BUGGY_SKN`), two brand-new meshes authored from scratch
were exported → compiled → loaded, and in-game: (1) a **new rigid mesh** (a cone replacing the `RIDER`
sub-object) renders bolted to its bone and rides with the unit, correctly lit; (2) a **new skinned
mesh** (a box replacing the `NEWSKIN` body, hand-weighted 100 % to one bone) renders *and deforms
correctly* — "moves as one block, no stretching" when driven. Plus: an authored mesh's **appearance is
fully controllable** two independent ways — override its `Texture` records, or swap its `FXShader`.
Retail 1.3, standard skirmish map.

> §4 **frontier** (`docs/design/verification-blind-spots.md`): new geometry has **no byte oracle** — it
> never shipped, so nothing byte-compares. The decidable gate is the engine + human eyes, exactly as in
> [0048](0048-skinned-mesh-edit-proven-in-game-whole-model-uniform-scale.md). 0048 proved *editing* a
> shipped mesh; 0049 proves *authoring a mesh that never existed*. This is the "import a model, make an
> entirely new mesh for it, export a working in-game model" rung.

## Context — where this bites

The whole Blender exporter was built to *edit* shipped assets (byte-exact when unmodified, stated-tier
when edited). "Can we make an **entirely new** mesh?" is a different question, and the answer has a
sharp shape worth writing down so nobody re-derives it.

## Finding

### 1. "New mesh" = REPLACE an existing sub-object's geometry (the exporter only emits stashed assets)

The exporter (`scene_reader.find_export_targets` → `export_target`) emits an asset **only if the Blender
datablock carries the OpenWrath import stash** (`STASH_KEY`/`STASH_ID`/…). A from-scratch Blender object
has no stash, so it cannot be exported, and there is **no** path yet to mint a brand-new `W3DMesh` asset
id or to *add* a `SubObject` to a `W3DContainer`. Therefore the route to "a new mesh on an existing unit"
is to **import the unit, then replace one sub-object's geometry wholesale** — keeping that asset's id,
its `FXShader`, and the container's bone binding. The engine keeps referencing the same `W3DMesh` id, so
no container surgery is needed. Adding a *genuinely extra* sub-object (not replacing one) is a later rung
that needs new toolchain work.

The replacement rides the normal **stated-tier** path: `compare_mesh_geometry` sees the changed vertex
count → `live_mesh_geometry` rebuilds from the live mesh → `_to_bone_local` reframes the new
model-space verts into the sub-object's bone frame (rigid: `worlds[bone]⁻¹·v`; skinned: against each
vertex's channel-0 reference bone) → bounds recomputed (0038) → compiled. All of it already existed.

### 2. The tangent frame is decided automatically, correctly, for new geometry (closes 0039/0048)

`_carry_or_generate_tangents` (one authority) **drops** a frame the mesh never shipped (a simple rigid
part with no normal map — the cone: `Infantry.fx`, no `<Tangents>` → emitted with none, lit normally),
and **generates** a UV-aligned frame (`w3x_xml.generate_tangent_frame`, commit `a5b94b7`) when the mesh
*did* ship one and geometry was added (the skinned box: `ObjectsNOD.fx` normal-mapped → a fresh frame,
lit without blow-out). No manual choice; both in-game results confirm the decision.

### 3. Authored skin weights deform correctly in-game (single-bone case)

The new box body was hand-weighted **100 % to `BONE_CHASSIS`** (every new vertex → one bone). Export
emitted `<BoneInfluences>` all `Bone=1 Weight=1.0`; in-game the box stays rigidly locked to the chassis
and moves/turns as one piece. This is the *safe* skinning case (a wrong weight can't smear across a
joint because there's only one). The old smear/explosion failure mode (0034, pre-fix) is **absent**.
**Still unproven:** *feathered* weights across 2+ bones (real blend/bend at a joint) — the next rung.

### 4. Appearance control — two independent levers

A unit's look comes from its `Texture` records **and** its shader. Both are authorable:

- **Override the `Texture` records** (the [0030](0030-record-overlay-texture-override-works-on-1.3.md)
  route — a `static_mod` overlay carrying `<Texture><Payload>` records). Gotchas that cost real time:
  - A diffuse is served by **multiple** records, including a **hi-res `D`/`_D` twin shipped by
    `Patch103\102texturefix.big`**. Overriding only the base (`NU_Buggy`) had **zero** visible effect;
    you must also override the twin (`NU_BuggyD`). (Exactly 0030's `NURedeemer` + `NURedeemer_D`.)
  - A **glossy lit shader drowns the diffuse.** `ObjectsNOD.fx` layers a **normal map** (panel detail)
    and a **spec map** (reflection) over the diffuse, so a white diffuse still read grey-purple. Flatten
    them too: `NU_Buggy_NRM` → `8080FF` (flat normal), `NU_Buggy_SPM` → `000000` (no spec). Then the
    surface is flat and the diffuse shows.
  - **Even then the *living* unit renders white-albedo as GREY.** `ObjectsNOD.fx` is ambient-lit with
    **no self-illum / emissive / diffuse-tint constant** (its only constants are `TexCoordTransform`,
    `RecolorMultiplier`, `EnvMult`, `AlphaTestEnable`). Proof the white *did* load: the **destroyed
    wreck** — rendered by a simpler lighting-flat shader — shows the same diffuse **bright white**.

- **Swap the `FXShader`.** To make the *living* unit bright, change the mesh's shader to **`BasicW3D.fx`
  with `ColorEmissive=(1,1,1)`** — self-illuminated, so it ignores scene lighting. **Confirmed in-game:
  bright flat white, and `BasicW3D.fx` also supports skinned geometry** (the box stayed correctly placed
  and deforming). `BasicW3D.fx` is the generic **opaque** material shader (`BlendMode=0`); `DefaultW3D.fx`
  with `ColorEmissive` is **additive glow** (`BlendMode=2`) instead.

## Evidence

- **Decode for Blender:** `openwrath blender model NU_BUGGY_SKN --json` → `blender/tests/fixtures/local/`.
- **New rigid mesh:** headless Blender replaces `RIDER` (303 verts, `Normal`, no frame, `Infantry.fx`)
  with an 18-vert cone (`bmesh`, planar UVs), `owi.export_file(obj=rider)` → stated, "no
  Tangents/Binormals (mesh shipped without a tangent frame)". Standalone overlay (1 replaced), pre-flight
  clean. **In-game: a cone where the driver was, rides with the buggy, lit normally.**
- **New skinned mesh:** replaces `NEWSKIN` (1134 Blender verts, `Skin`, `ObjectsNOD.fx` normal-mapped)
  with an 8-vert box, `vertex_groups.clear()` + one group `BONE_CHASSIS` weight 1.0 on all verts →
  stated, `<BoneInfluences>` all `Bone=1`, **tangent GENERATE path fired**. **In-game: renders as the
  Raider Buggy, "moves as one block, no stretching" when driven.**
- **Appearance:** overriding `NU_Buggy`+`NU_BuggyD`+`NU_Buggy_NRM`(flat)+`NU_Buggy_SPM`(black) → flat grey
  live / white wreck; then shader-swap to `BasicW3D.fx` emissive white → **bright white live unit**,
  still skinned/placed. All via `openwrath mod build-local` (`mod check` clean, 5 replaced).
- A key mechanism: **`bmesh.to_mesh(me)` preserves the datablock's OpenWrath stash ID-properties**, so
  authoring on the imported `obj.data` in place keeps the asset id/shader/binding (a fresh datablock
  would lose the stash and be unexportable).

## How to apply

1. Decode the unit: `openwrath blender model <CONTAINER> --json`.
2. Import the container in Blender; find the sub-object to replace by its `STASH_ID`.
3. Replace its geometry **in place** (`bmesh.to_mesh(obj.data)` — do **not** make a new datablock).
   Author verts in **model space** (read the existing mesh's bbox to place them); add a UV layer if the
   shader samples a texture.
4. **Rigid** target: nothing more. **Skinned** target: `obj.vertex_groups.clear()`, add a group named
   after the bone, weight the verts (start single-bone).
5. `owi.export_file(path, obj=...)` (stated-tier). The tangent frame is handled automatically.
6. Package as a standalone `static_mod` overlay (0017/0030), `mod build-local --install`, `mod activate`.
7. To recolor: override the diffuse **and its `D` twin** + flatten `NRM`/`SPM`; or swap the shader to
   `BasicW3D.fx` with `ColorEmissive=(1,1,1)` for a self-illuminated flat color on the living unit.

## Honesty / scope

- **Stated-tier, in-game is the only oracle.** New geometry + new pixels never byte-compare, by
  definition. One unit (`NU_BUGGY_SKN`), two sub-objects, retail 1.3, standard map, no crash.
- **Proven:** new rigid mesh; new skinned mesh with single-bone authored weights; tangent drop/generate;
  texture-record recolor; shader-swap recolor; `BasicW3D.fx` skins.
- **NOT yet proven / not built:** feathered weights across 2+ bones (real skin blend); adding a *new*
  `SubObject` to a container (the exporter emits only stashed/replaced assets — truly additive geometry
  needs new toolchain work); minting a brand-new `W3DMesh` asset id.

## See also

- [0048](0048-skinned-mesh-edit-proven-in-game-whole-model-uniform-scale.md) — editing a shipped skinned
  mesh in-game; the tangent-carry fix + `generate_tangent_frame` groundwork (`a5b94b7`) this builds on.
- [0030](0030-record-overlay-texture-override-works-on-1.3.md) /
  [0031](0031-convenient-texture-edit-to-in-game-loop.md) — the record-overlay texture route + the
  `D`/`_D` twin pattern.
- [0017](0017-overlay-mod-overrides-base-gameplay-the-complete-recipe.md) — the `static_mod` overlay
  recipe the delivery rides on.
- `docs/design/verification-blind-spots.md` §4 — why in-game acceptance (not a byte compare) is the gate
  for authored geometry/pixels.
