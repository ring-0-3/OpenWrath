# 0055 — Arming a new unit: weapon hardpoint bones on a skinned mesh are BONE-LOCAL, and the flame visual is a ParticleSysBone (not the projectile)

**Status:** SOLVED, proven in-game (2026-12-17). The Nod Strider (the new buildable walker of
[0052](0052-new-gameobject-from-scratch-is-buildable-the-build-menu-forward-ref-crash.md)/[0054](0054-new-units-render-invisible-the-weak-model-reference.md))
now fires its full loadout from the correct spots: **3 obelisk lasers from the nose tip, 2 Specter arcing shells from
the silo tops, 2 flamethrowers from the nozzles** — each weapon on its own hardpoint slot + bone, auto-acquiring
enemies, with visible flame. Two discoveries made it work; **both are new *applications* of already-documented facts,
not new format knowledge** (invariant 3 — cite, don't re-derive).

## Discovery 1 — a new fire/launch bone on a skinned mesh takes the target vertex's RAW coordinate as its LOCAL offset

To mount a weapon at a visible feature (nose tip, silo top, nozzle) you append a leaf pivot to the hierarchy, list it
in `ExtraPublicBone`, and point `WeaponFireFXBone`/`WeaponLaunchBone` at it by name. The trap is **what coordinate to
give the pivot.**

The hull mesh (`NBM031`) is rigidly skinned to the body bone `DUMMY01` (bone index 1), and — per
**[0036](0036-blender-edited-rigid-subobject-export-not-converted-to-bone-local.md)** — **a W3DMesh stores its
vertices in that bone's LOCAL frame**; the engine applies `worlds[DUMMY01]` at load to place them. So the silo-top
vertex read as `(-14.4, 6.4, 40.4)` in the mesh XML is **DUMMY01-local**, and its world position is
`DUMMY01_bind · (-14.4, 6.4, 40.4) = (-40.7, 9.5, 49.9)`.

A fire bone parented to `DUMMY01` renders at `DUMMY01_current · L` (its local offset `L`). For it to sit on the
silo-top vertex (which renders at `DUMMY01_current · v_raw`), you need **`L = v_raw`** — the raw mesh coordinate,
used verbatim as the pivot's local translation.

**The bug:** I first treated `v_raw` as a *world* coordinate and set `L = v_raw − DUMMY01_translation` (the standard
"local = world − parent" reparent math). That subtracted `DUMMY01`'s offset `(−26.3, 3.06, 9.5)` **a second time**,
pushing every weapon **~26 units forward and ~9.5 down** of its feature:

| symptom reported in-game | the ~26-forward / ~9.5-down offset |
|---|---|
| lasers "too far at the front" | nose bone at world X 62 vs real nose X 36 |
| Specter "from the hull centre, in front of the silos" | silo bone 26 forward + 9.5 below the real silo top |
| "same before and after" the DUMMY01 reparent | reparent preserved the wrong *world* position, so nothing moved |

**The rule (one line):** *a new hardpoint pivot on a skinned part uses the feature vertex's raw mesh coordinate as its
LOCAL translation under the skinning bone — the mesh is already bone-local ([0036]); do not convert it.*

### How it was proven — a decidable A/B test, not an assertion about the engine

OpenWrath asserts no closed-engine runtime behaviour ([[no-engine-re-in-openwrath]]). To decide **whether the engine
even honours an appended bone** (vs. silently falling back to the object origin), I raised the laser + silo bones
**+70 in local Z** and rebuilt. In-game the shots moved to ~70 units above the hull → **the engine honours the bone,
so the fault was purely my coordinate.** This is observe-the-bytes-then-observe-the-pixels, the same discipline as the
rest of the toolchain: change one input, read the output, conclude. (The compiled hierarchy was also decompiled
straight back out of the deployed `.big` to confirm all 27 pivots incl. the 5 `FX_*` bones survived with exact names —
`openwrath inspect NUSTRIDER_SKL --type W3DHierarchy`.)

## Discovery 2 — the flamethrower visual is a `ParticleSysBone`, never the projectile

The flame weapon did **damage + sound but drew no flame**. The reflex guess (finding 0011: a `ProjectileNugget` whose
projectile orders after the weapon binds null → no visual) is **wrong here**: `NODBlackHandFlamerProjectile` carries an
**empty `<Model Name="">`** — the projectile is an invisible `BezierProjectile` that only ferries the warhead. The
visible fire comes entirely from **`ParticleSysBone` modules in the draw**, bolted to the fire bones:

- **Pilot flames** (always-on, `PARSE_DEFAULT`): `NODFlameTankPilotFire` + `…PilotGlow` + `…PilotDistortion`.
- **Attack burst** (gated by the firing condition, e.g. `USING_WEAPON_A`): `FlameTankFire/Add/Add02/Start/Distort/Ground`.

All six templates are shipped in `GlobalData/FXParticleSystem.xml`. My Strider's draw had **zero `ParticleSysBone`
modules**, so there was nothing to draw the flame — adding the three pilot systems to each nozzle bone
(`FX_FLAME_L/R`) restores it. (The firing-gated burst is the next refinement; the slot→`USING_WEAPON_x` letter maps
by slot order.)

## The rest of the loadout recipe (reuses [0050]/[0051] — not re-derived)

- **Many weapons, one unit:** per-slot `WeaponSlotHardpoint` + `WeaponFireFXBone`/`WeaponLaunchBone` keyed by
  `WeaponSlotID`, all bones in `ExtraPublicBone` ([0051](0051-many-hardpoints-on-one-unit-plus-the-antimask-target-filter-recipe.md)).
- **Laser beams:** the `ActivateLaserNugget` + `LaserDraw` + `LaserState` triad, distinct `LaserId` per beam
  ([0050](0050-laser-beam-requires-the-laserstate-triad.md)).
- **Arcing artillery:** cloned `NodMobileArtilleryCannon` with the `DEPLOYED` requirement stripped +
  `CanFireWhileMoving`; **remove the inherited `MinimumAttackRange`** (its 250 min is the "only fires at long range"
  dead-zone the user first saw).
- **Auto-attack:** the inherited `AIUpdate` shipped `AutoAcquireEnemiesWhenIdle="NO"` → set
  `"YES ATTACK_BUILDINGS"` (+ `CanPickDynamicTargets`, `RotateToTargetWhenAiming`), else the unit never engages on
  its own.

## How to apply

Placing a weapon on a feature of a **skinned** part: read the feature's vertex coordinate from the mesh XML and use it
**verbatim** as the new pivot's `<Translation>`, with the pivot parented to the part's skinning bone. Do **not** run it
through world↔local reparent math — the mesh is already in that bone's frame ([0036]). Verify with the +N-in-Z A/B
test if unsure the engine honours the bone. For any flame/continuous-spray weapon, the visual is a `ParticleSysBone`
in the draw, not the projectile model — copy the shipped `*Pilot*`/`FlameTank*` systems onto your fire bones.
