# 0034 — Mesh-edit → in-game is PROVEN (stated-tier); skinned deformation is the author's rigging job

**Status:** Verified in-game on retail 1.3 (2026-11-27). The mesh analogue of the texture loop
([0031](0031-convenient-texture-edit-to-in-game-loop.md)).

> An edited **`W3DMesh`** — authored in Blender, exported to W3X authoring XML, compiled by OpenWrath, packaged as a
> `static_mod` **record overlay** (the 0017/0030/0031 route), and activated — **loads and renders on retail 1.3,
> no crash, team-colour intact.** This closes the "mesh-edit → in-game, unproven" gap (ROADMAP item 7.5): the whole
> pipeline (Blender exporter → compiler → record overlay → engine) works end-to-end for *new/edited geometry*.

## What was proven (in-game, the only oracle for new geometry)

- Subject: `NUREDEEMER_SKN.REDEEMER_TOP` (the Nod Redeemer chassis mesh), edited in Blender 5.2 (an edge-loop
  extrude of the chassis↔legs collar + UV adjustments), exported via *Export OpenWrath Asset* (stated tier).
- Delivery: added as one more source to an existing overlay project (`hitscan-and-money`, which already carried
  gameplay + `Texture.NURedeemer*` skin overrides), `mod build-local --install`, already-active via the `.version`
  redirect. The override **binds by exact record-id match** (`W3DMesh:NUREDEEMER_SKN.REDEEMER_TOP`, confirmed present
  in shipped `static_common`).
- Result: the Redeemer renders in-game with the edited geometry present, the custom skin, team colour, **no crash**.

**Tier: STATED.** New/edited geometry has no byte oracle (there is nothing shipped to byte-compare against) — the
in-game render is the acceptance, never "byte-exact." LOCAL-ONLY / not online-safe (a record overlay changes stream
identity).

## Three exporter blockers found + fixed en route (finding 0033)

The edited (stated-tier) reconstruction path had never been compiled before this experiment (the 0028 gate only
exercises *unmodified* byte-exact exports). Compiling a real edit surfaced three defects, all fixed (0033):
1. triangles emitted without the schema-required per-face `<Nrm>`/`<Dist>` (recomputed from face geometry);
2. non-triangle faces (quads/n-gons) silently dropped (now triangulated via `me.loop_triangles`);
3. `<VertexColors>` emitted after `<TexCoords>` (schema wants it before) — caught only on this real build because the
   gate fixture (a plain cube) had no vertex colours. That gap is now **CLOSED**: the gate uses a channel-complete
   fixture and asserts schema-order presence of every channel (see 0033's "Gate-fixture coverage gap — CLOSED").

## The one real limitation — skinned deformation (NOT a tooling defect)

The edited mesh **moves wrong in-game** (a visible stretch/smear). Cause, by design:

- `REDEEMER_TOP` is a **skinned** mesh (`GeometryType="Skin"`) — the skeleton deforms it via per-vertex bone weights
  (Blender vertex groups named `bone_<id>`, which the exporter reads back).
- Edited/extruded vertices carry whatever weights Blender gave them; **a vertex with no influence is exported as
  bone 0**, so it is pulled to the model origin — the characteristic vertical "smear."
- The importer's armature is a **reduced visualisation** (0028), so weight-painting against it is approximate.

**This is the author's rigging responsibility, not something OpenWrath can paper over** — it is inherent to editing
rigged geometry. Clean results require weight-managing the edited verts (see the how-to captured with this finding).
**Rigid** sub-objects (placed at a single bone, not skinned) deform perfectly and avoid the problem entirely.

## Proven vs not (honest split)

| Claim | Status |
|-------|--------|
| Edited `W3DMesh` loads + renders in-game, no crash | **Proven** (in-game, retail 1.3) |
| Delivery via record overlay binds by record-id match | **Proven** |
| Edited **skinned** mesh deforms *correctly* | **NOT proven** — author-owned weight-painting; stated-tier |
| Byte-exactness of edited geometry | N/A — no oracle; never claimed |

## Next

- The one-click mesh **"Send to game"** button (Phase 3 of the seamless-Blender brief) is now unblocked **for the
  stated tier** — but must carry the skinned-deformation caveat, not imply clean deformation.
- ~~Enrich the 0033 compile gate's fixture (vertex colours + bone influences) so the channel-ordering class is fully
  covered (0033 gate-fixture gap).~~ **DONE (2026-11-27)** — `ow_compile_rich.xml` (skinned, all channels) + a
  schema-order/presence assertion; see 0033's "Gate-fixture coverage gap — CLOSED".
- A convenience `mesh override` CLI (analogue of `texture override`) is now worth building — the manual
  `add source → build-local` route is proven. **(Still open — deferred follow-up.)**
