# 0048 — Seamless skinned-mesh edit proven in-game; resizing a rigged unit is a whole-model uniform scale (Phase 3)

**Status:** DONE (2026-12-15). The §4 frontier for a **skinned** unit is closed by human eyes in the
running engine: a Nod Raider Buggy (`NU_BUGGY_SKN`, body `NEWSKIN` skinned to 6 bones) was edited,
exported, compiled into a loadable overlay, and in-game it is **uniformly bigger, correctly lit, and
deforms correctly** — wheels **roll** on their axles (no swivel), no part detaches, no blown-out
shading. This is the north star reached for a skinned mesh: *import a model, edit it, export a working
and correct-looking in-game model.* Retail 1.3, standard skirmish map, verified at 1.3× then 3×.

> §4 **frontier** (`docs/design/verification-blind-spots.md`): an edited model's in-game *deform* and
> *shading* have no byte oracle — the decidable gate is the engine + human eyes. 0034 first got an
> edited skinned mesh in-game but it **smeared** (pre-0035/0036/0037 and the whole 0044–0047 skeleton
> pillar). 0048 is the first skinned edit confirmed to deform **correctly** in-game.

## Two bugs the first attempt exposed, and the one operation that fixed both

The naive attempt — scale **only** the `NEWSKIN` mesh, in Blender, about its **bbox centre** — rendered
but was wrong two ways. Both have exact explanations, and both are fixed by the same corrected
operation.

### 1. Blown-out white lighting = the dropped tangent frame (closes part of 0039)

`NEWSKIN` uses a normal-mapped + specular shader (`ObjectsNOD.fx`: `DiffuseTexture` + `NormalMap` +
`SpecMap`), which lights in a per-vertex **tangent frame** (`<Tangents>`/`<Binormals>`). The stated
mesh rebuild **dropped** that frame (0039's bounded gap), degenerating the tangent basis → the surface
lit blown-out white.

Recon result: EA's tangent frame is **not** a plain UV-derived basis — its binormal is a raw averaged
bitangent, **not** `cross(N,T)` (a from-scratch UV recompute is *uncorrelated* with the shipped
tangents, median dot ≈ 0). So the exporter must **not synthesise** it. Fix (committed, gated 19/19):
`scene_reader._to_bone_local` now **carries the shipped tangent frame through by source vertex**,
exactly as bone influences are carried (0036); `w3x_xml._mesh_geometry_nodes` emits it right after
`<Normals>` (schema order). It is emitted **only when every exported vertex maps to a source frame**
(topology preserved — a uniform scale preserves directions, so the shipped frame stays valid); a mesh
with **added** geometry still drops it (never a partial/invalid frame). A re-exported scale matches the
shipped frame to avg dot **0.997**.

### 2. Wheels swivel instead of rolling = scaling a rigged unit as if it were a mesh

The wheels are skinned to tyre bones (`BONE_TIRE{RF,LR,RR,LF}`) and roll by the bone rotating. Scaling
the mesh about the **bbox centre** pushed each wheel's geometry **off its bone's axis**, so bone
rotation swept a cone — a **swivel**, not a roll ("wheels not centred on the axes").

**Resizing a rigged unit is a whole-*graph* operation, not a mesh edit.** The hierarchy pivots carry a
`FixupMatrix` (here a translation-free **1.25 bone-scale**), and skin deform is **degree-1 homogeneous
in positions**: a deformed world vertex is `Σ wᵢ · boneᵢ · fixupᵢ · vertex`, where the weights,
rotations and fixup are degree-0 **coefficients**. Therefore:

> Multiply **every positional quantity** by `S` **about the origin**, and leave **every
> direction / rotation / weight / fixup** untouched → the whole deformed model scales by `S` exactly,
> **without needing the skinning equation**. Each wheel stays centred on its tyre bone → it rolls.

Why **origin**, not bbox centre: a bbox-centre scale is `S·v + (1−S)c`; through the pure-linear fixup
the `(1−S)c` term becomes a **constant bone-local offset** on every vertex = the swivel. An
origin scale (`S·v`) commutes with the fixup → zero offset.

## The operation (reusable)

`tools/scale-model.py` — a uniform model-space scale over the **decompiled** W3D XMLs (so the shipped
tangent frame rides along for free, fixing bug 1 too):

- **×S (positional):** every pivot `<Translation>` (spreads the bones apart); every mesh `<V>` in every
  `<Vertices>` channel; `<BoundingBox>` `<Min>`/`<Max>`, `<BoundingSphere Radius>` + its `<Center>`;
  each triangle `<Dist>` (a plane distance); collision box `<Center>`/`<Extent>`.
- **unchanged (directional / coefficient):** `<Rotation>`, `<FixupMatrix>` (translation column is 0
  here; in general scale only *its* translation), `<Normals>`, `<Tangents>`, `<Binormals>`, triangle
  `<Nrm>`, `<TexCoords>`, `<VertexColors>`, `<BoneInfluences>` weights + bone ids, triangle index `<V>`.
- Applied to the hierarchy + **all** sub-object meshes + the collision box (all parts must scale, or
  the rigid ones detach from the scaled skeleton). The container is pure bindings — untouched.

Overlay: the 6 scaled assets compile as a `static_mod` (finding 0017) and were merged into the user's
combined `flying-nod` overlay (one overlay owns a family — overlays are mutually exclusive).

## Honest bounds

- **Stated / frontier tier, not byte-exact.** The oracle is the engine + eyes; there is no byte
  comparison for an edited deform. The *input* assets are the shipped decompile, scaled by exact
  rational math — but the output is a deliberately-different model.
- The whole-model scale is a **toolkit/XML-math** operation, **not** Blender authoring. A
  Blender-native rigged resize does **not** round-trip cleanly yet: `readback_hierarchy` writes pivot
  translation+rotation but **drops bone scale** (W3D pivots have no scale), while the mesh disassembly
  uses the full bone world — so scaling an armature in Blender is inconsistent between the two paths.
  Closing that is the next authoring step.
- The tangent-carry fix covers **topology-preserving** edits only; **added** geometry still drops the
  frame (0039 remains open for new vertices — regenerating EA's non-standard frame is unsolved).
- The method scales to any factor (0.5×…5×) by changing `S`; large factors scale the **collision box**
  too (bigger bump radius, possible terrain/structure clipping) — expected, not a deform bug.

See [[0039]] (the tangent/AABTree drop this partly closes), [[0034]] (first in-game skinned edit, which
smeared), [[0036]] (per-source carry pattern reused for the tangent frame), [[0044]]–[[0047]] (the
skeleton pillar), [[0017]] (the overlay recipe).
