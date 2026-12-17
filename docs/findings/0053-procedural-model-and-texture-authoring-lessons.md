# 0053 — Procedural model + texture authoring: generalized lessons

**Date:** 2026-12-17
**Status:** Reference (distilled from building the "Nod Strider" — a procedural 4-legged walker on the stolen
`NBMCV_SKL` MCV rig, with code-generated Nod-palette textures, iterated sketch-by-sketch against in-game renders)
**Scope:** authoring tier — advice for anyone generating geometry *and* its textures in code and driving them
through the Blender round-trip into the game. These are **format/authoring facts and OBSERVED in-game behavior**,
not engine-internal claims (invariant: OpenWrath does no engine RE — see [[no-engine-re-in-openwrath]]).

## Why this exists

A full session of procedural-model iteration kept re-hitting the *same classes* of bug, each of which cost a
deploy + a round of sketch feedback to catch. None were engine mysteries; all were authoring-discipline misses.
Writing them down so the next model doesn't re-pay the tax.

---

## 1. Paint where the engine SAMPLES, not where you think "up" is (the V-flip)

The single most expensive bug. When you generate both the mesh UVs **and** the texture image in code, the two
must agree on the sample convention or every feature lands mirrored.

- KW/D3D samples texture **V with v=0 at the BOTTOM** (OpenGL-style). So a mesh vertex at `v` reads image row
  `(1 - v) * height`, **not** `v * height`.
- Encode this **once**, as a named helper the texture generator uses everywhere: `iy = lambda v: int((1-v)*S)`.
  Painting top-down while the mesh samples bottom-up put vents on legs and bands on the nozzle — exactly inverted.
- **Rule:** fix the sample convention FIRST, make the texture generator mirror the mesh's UV layout vertex-for-
  vertex, and write a one-line comment at every paint site naming the mesh-V it targets.

## 2. A face that needs its OWN art needs its OWN UV region

Greebles/boxes mapped into a *shared* atlas texel get the shared material — fine for uniform panelling, fatal when
you want a detail on *one specific face*. The "energy lines on the spine" request failed three times because every
greeble box shared one hull texel: there was no surface in UV space that belonged only to the spine, so there was
nowhere to paint the lines.

- **Rule:** keep a small **UV-region registry** (U/V band per feature) and reserve a dedicated strip for any face
  that must carry unique art. Route that face's loops into the strip (here: `box(..., sides_uv=(u0,u1,v0,v1))`
  remapped the spine's two vertical sides into a free gap — mesh V0.44–0.54, between the legs below and the
  flamethrower above). Reserve from a **known-free** gap; grep the generator for what already occupies the band.

## 3. Painted detail on a surface OCCLUDED by other geometry never shows

The energy lines first went on the hull top **ridge** (the mesh V≈0.167 seam) — which is exactly where the dorsal-
spine greeble sits *on top*. Byte-perfect texture, invisible unit. "I'm not seeing it" was geometry, not texture.

- **Rule:** before painting a detail, confirm its target surface is *visible* — not under an overlying greeble,
  not on a near-vertical back face, not inside a recess. **Render-verify the actual mesh+texture** (4 angles) and
  look for the detail before deploying; don't deploy to "check in game."

## 4. House/team-color glow is shader-gated and channel-specific — know the mechanism before fighting it

Reading the shipped Nod object shader (`Objects.fxh`, a data/HLSL file — reading it is reading format, not engine
RE) showed the house-color recolor is driven by the **spec texture BLUE channel** × a hardcoded multiplier,
**gated by a scrolling mask** (`ScrollTest`). That mask is **shared across many Nod units**, so it cannot be
globally overridden to make a glow steady — and a scrolling gate is why "5 glow bands" showed as "one band".

- **Rule:** for a steady, non-scrolling glow, **bake it into the diffuse**; reserve the spec-B team-glow for
  details you *want* to pulse/scroll. Never override a texture that `openwrath uses <name>` shows is shared — you
  change every unit that samples it. Confirm the glow channel/gate from the shader source first.

## 5. A multi-map texture set must be regenerated AND re-encoded together, every iteration

A whole tuning round (recess depth, band placement) silently didn't reach the game because the deploy re-encoded
only the **diffuse** record and left stale **normal/spec** records. The normal map depends on the window mask; the
spec map carries every glow — both change when the diffuse does.

- **Rule:** one loop re-overrides **all** maps (`for rec in diffuse,nrm,spm: texture override …`) each deploy.
  When a visible tweak "doesn't show", suspect a stale sibling map before re-tuning the value.

## 6. Translating part of a rigged mesh re-anchor its attachments, or it tears

Raising the walker body (a `LIFT` to make it taller, feet grounded) opened a visible **gap between hull and legs**
— "is this a bone issue?" It wasn't the skeleton; the leg **hip rings** were pinned a *fixed* distance from the
leg's shoulder joint, which no longer reached the moved hull.

- **Rule:** anchor moved-part attachments by a **fraction of the way to the moved target** (`hip = joint +
  (body_center - joint) * k`), so they track the translation, not by a fixed offset. (Resizing a whole rigged unit
  is the related degree-1 rule already banked: uniform scale about origin — see [[phase3-skinned-mesh-edit-ingame]].)

## 7. The render is for geometry/layout; the USER is the oracle for engine-runtime effects

The offline Blender render verifies polygon placement, UV mapping, occlusion, and baked color. It **cannot** show
shader-gated team-color glow, the engine's blinking nav-light bulbs, scrolling masks, or the walk gait. Those need
the in-game pass.

- **Rule:** render-verify everything the render *can* show (so you never deploy a UV/occlusion bug), and hand the
  user a tight "check these N things in-game" list for what it can't. Keep the loop: **render → fix → deploy →
  in-game sketch → repeat.** Sketch annotations on in-game screenshots are an excellent, high-bandwidth spec — the
  precise fix is usually "which polygons map to which texels", so re-derive the UV math rather than guessing.

## 8. Reuse the ONE import/export path and the shared helpers

Everything above rode the single Blender add-on import/export and the existing `texture override`/`model clone`/
`scale-model.py` tools — no forked packer, no in-place BYO edits (invariant 1 & 3). New capability (the `sides_uv`
face remap) was added **in the generator**, in code, not by special-casing the oracle. Keep it that way:
the convenience generator is thin orchestration over the CLI (see [[convenience-wraps-cli-never-replaces]]).

---

**Pointers:** [[external-blend-model-onto-kw-unit]] (arbitrary authored mesh onto a KW unit),
[[phase3-skinned-mesh-edit-ingame]] (rigged resize), [[blender-exporter-roundtrip]] (the round-trip gate),
`docs/design/blender-integration.md`.
