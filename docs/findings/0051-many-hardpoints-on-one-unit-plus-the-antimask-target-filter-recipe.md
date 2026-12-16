# 0051 — Many hardpoints on one unit + the `AntiMask` target-filter recipe

**Date:** 2026-12-16
**Status:** SOLVED, proven in-game (the "super-Vertigo": 18 weapons on one airframe)
**Scope:** authoring/retarget tier — arming a unit with many weapons, with per-weapon target filtering

## One-line

A single GameObject can carry **many** weapons (shipped ceiling ~19), each on its own numbered
`WeaponSlotTurret`/`WeaponSlotHardpoint`, firing from its own bone; **which targets a weapon may
engage is set by its `AntiMask`** (KW's mechanism — NOT Generals' `AntiGround="…"` booleans, which KW
weapons don't use). Proven with an 18-weapon build: 2 front anti-ground lasers + 4 wing-tip **air-only**
lasers + 12 wing missile pods (ground+air, 6-rocket bursts).

## The recipe

**Weapon count.** No practical limit for our purposes: the shipped **AlienEradicatorHexapod has 19
`WeaponSlot*` entries**, so 18 is well inside the envelope. Each weapon is a numbered slot:
`<WeaponSlotTurret ID="N">` (aims — yaw/pitch bones) or `<WeaponSlotHardpoint ID="N">` (fixed bone).
A fixed hardpoint + a wide `AcceptableAimDelta="180d"` fires in any direction without a turret.

**Bone routing.** In the (replaced) `ScriptedModelDraw`, map every slot to its bone:
`<WeaponFireFXBone WeaponSlotID="N" WeaponSlotType="PRIMARY_WEAPON" BoneName="…"/>` + the matching
`<WeaponLaunchBone …/>`, and list every new bone in `ExtraPublicBone`. All slots can be
`PRIMARY_WEAPON`; the **`WeaponSlotID` is the distinguishing key**, and the engine fires every slot
whose weapon can engage the current target (so the AA lasers stay silent vs ground, the missiles hit
both — automatic from each weapon's `AntiMask`).

**One template, many slots.** A non-laser weapon template can be **shared** across many slots (our 12
missile pods all reference one `VertigoWingRocket`), each firing from its own bone — 12 independent
clips/bursts from one definition. **Lasers are the exception:** a beam needs a *distinct* `LaserId`
per slot (its own `ActivateLaserNugget LaserId=N` + `LaserDraw LaserStateID=N` + `LaserState LaserId=N`
triad — finding 0050), because the beam state is keyed on `LaserId`. So 6 lasers = 6 LaserIds (1–6),
6 LaserDraws, 6 LaserStates; the 12 missiles share 1 template.

**`AntiMask` target filter** (the mask values, verified against shipped weapons):
`ANTI_GROUND`, `ANTI_STRUCTURE`, `ANTI_AIRBORNE_VEHICLE`, `ANTI_AIRBORNE_INFANTRY` (also
`ANTI_PROJECTILE`, `ANTI_MINE`). Compose them:
- **air-only** (the wing lasers, like the Slingshot / Black Hand AA): `ANTI_AIRBORNE_VEHICLE ANTI_AIRBORNE_INFANTRY`
- **ground-only** (the front lasers): `ANTI_GROUND ANTI_STRUCTURE`
- **ground + air** (the missiles): `ANTI_GROUND ANTI_AIRBORNE_VEHICLE ANTI_AIRBORNE_INFANTRY`

There are already 25 shipped weapons at exactly the air-only mask and 27 ground+air missile weapons —
a wrong `AntiMask` is the usual reason a weapon "won't shoot that thing."

**Burst-fire clip** (6 rockets per burst, short pause): `ClipSize="6"` + `AutoReloadsClip="AUTO"` +
short `FiringDuration` (rounds leave rapidly) + `ClipReloadTime="2s"` (the pause between bursts). Cloned
from `NODStealthTankRocket` keeping its **shipped** `ProjectileTemplate`/`WarheadTemplate`, so there is
**no stream-order trap** (finding 0011 only bites *new* projectiles added in the mod; a shipped one is
already ordered in the base stream).

**Bone placement from geometry, not guesswork.** `scratchpad/map_wings.py` reads the mesh `<Vertices>`
and finds the 4 wing tips as the farthest vertex in each **Y–Z quadrant** (the ship is long in X=nose,
wide in Y=span, tall in Z); 3 inboard missile points per wing are `0.55/0.70/0.85 × (tip.Y, tip.Z)` at
constant wing X. Verified by rendering all 18 markers on the mesh before building (one render beats a
game-relaunch when a bone is wrong).

## Verify

`openwrath footprint laser --check <unit-or-mod-file>` (finding 0050) confirms the laser legs; a quick
`inspect … | grep -c WeaponSlot` / `grep -c LaserDraw` on the built stream confirmed **18 slots / 6
LaserDraws / 6 LaserStates**, and `find VertigoWing` confirmed the new weapons inserted. All six
`LaserId` triads align (weapon `LaserId` = LaserDraw `WeaponSlotID`/`LaserStateID` = `LaserState`, 1–6).

Builder: `scratchpad/build_super_vertigo.py` (generates bones + weapon files + the override + mod.toml;
idempotent — strips prior wing bones, which parent to root 0, before re-appending).

See also: [[finding 0050]] (the laser triad), [[finding 0011]] (projectile stream order),
`convenience-wraps-cli-never-replaces` (candidate helpers: `openwrath unit add-weapon --antimask …`,
a geometry-driven bone placer).
