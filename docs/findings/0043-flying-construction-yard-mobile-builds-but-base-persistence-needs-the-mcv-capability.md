# 0043 — Flying construction yard: a conyard CAN be made mobile and its build-radius follows, but base-persistence requires the MCV's real "build-conyard" capability

**Status:** SOLVED in-game (2026-12-03) as a **buildable hovering MCV** (`modkit` overlay `flying-nod`). A mobile object
that both **builds a base** and **survives as your only object** must be built on the **MCV**, not the conyard. Making
the *deployed conyard itself* fly is possible for movement + building, but it cannot satisfy the skirmish defeat check
without effectively becoming an MCV. All claims below were verified **in-game** on retail KW 1.3 (Steam+Patch103), via
the overlay `build-local` path (findings 0016/0017); there is **no engine source** in this repo, so the defeat/persistence
rule is **inferred from observed behavior**, not read from code.

## Goal

A "flying construction yard": the deployed base-builder physically moves/flies, you can **build while it moves**, and the
**build area moves with it**.

## What works (verified in-game)

1. **A construction yard CAN be made mobile** — but only as a **non-`STRUCTURE`** object. Give it a `LocomotorSet`
   (e.g. `AlienMCVLocomotor`, the all-surface hover the MARV uses — finding 0004) + a `Physics` module, drop `IMMOBILE`.
2. **The build radius FOLLOWS a moving object.** `ProjectedBuildabilityInfo` (the `Radius` module every base-extending
   structure carries — ConYard 450, Refinery/Tech 250, Crane 150, Outpost 240, defenses/power/silo 0) is evaluated from
   the object's **live position**, not baked at spawn. You build within the bubble around wherever the builder currently
   is. (An earlier "the radius is anchored at spawn" guess was **wrong** — that test was confounded by the unit dying the
   instant it moved; see below.)
3. **You can build while mobile** — a mobile builder with `CONSTRUCTION_YARD` + `ProductionUpdate` + `ProjectedBuildabilityInfo`
   places structures normally.

## Movement input (verified)

- A `KindOf="… STRUCTURE …"` object **cannot be given a move order** — the cursor shows the red null symbol. This holds
  **even with `VEHICLE` added** (`STRUCTURE` + `VEHICLE` together: still immovable). You must **remove `STRUCTURE`**.
- `AUTO_RALLYPOINT` makes a right-click on the selected object set a **production rally point**, not a move. Remove it (or
  add an explicit `Command_AttackMove`); with it gone a non-`STRUCTURE` builder takes normal move orders.

## The death — it is the skirmish DEFEAT CHECK, not damage (verified)

A mobile, non-`STRUCTURE` conyard **dies with no visible damage** shortly after the match starts **even if it never moves**
— the engine eliminates the *player* ("you have been defeated") and removes their objects. Movement was a **red herring**.

**The rule (inferred, consistent with every test): a player is eliminated when they own neither (a) a non-defense building
nor (b) a genuine base-rebuilder (an MCV).**

- **(a) counts = `KindOf STRUCTURE` and NOT `FS_BASE_DEFENSE`.** Differential: Power Plant / Refinery / Hand of Nod
  (`STRUCTURE … FS_POWER|FS_MONEY_STORAGE|FS_FACTORY`) keep you alive; Laser Cannon / Obelisk / Rocket Bunker / Shredder
  (`STRUCTURE … FS_BASE_DEFENSE`) do **not**.
- **(b) counts = an MCV with a REAL, functional "unpack into a construction yard" capability** (see next section).

A non-`STRUCTURE` conyard is neither → eliminated. The rule is **not data-configurable** — there is no GameData/PlayerTemplate
knob in the SDK (Global Conquest's "1 unit = alive" is a separate, engine-hardcoded mode).

## What does NOT satisfy persistence (all tried, all still died)

- KindOf flags `MCV`, `EXPANSION_UNIT`, `MP_COUNT_FOR_VICTORY` (singly or together) — none are used by any shipped object
  and the engine does not honor them for the defeat check.
- `STRUCTURE` + `VEHICLE` together — satisfies persistence but is **immovable** (null cursor), so it's a dead end.
- **Inert** `SpecialPower` / `AISpecialPowerUpdate(SPECIAL_POWER_BUILD_CONYARD)` modules — a *label with nothing behind it*.
- A **pack-direction** `ReplaceSelfUpgrade(Upgrade_Pack → NODConstructionYard)` + `AISpecialPowerUpdate(BUILD_CONYARD)` bolted
  onto a conyard-based flyer — still died, because the underlying special power was the conyard's inherited
  `SpecialPower_GrantPackUpgrade` ("pack down"), **not** the MCV's `SpecialPower_GrantUnpackUpgrade` ("build a conyard").

## What the MCV has (the thing that actually works)

The real MCV (`NODMCV`) survives as a lone unit because it carries a **genuine, functional build-conyard chain**:

```
SpecialPower            SpecialPowerTemplate="SpecialPower_GrantUnpackUpgrade"   (THE Build-Conyard power)
GenericUnpackUpdate     (grants Upgrade_UnPack when that power fires)
ReplaceSelfUpgrade      <TriggeredBy>Upgrade_UnPack</TriggeredBy> → NODConstructionYard   (a real STRUCTURE)
AISpecialPowerUpdate    SpecialPowerAIType="SPECIAL_POWER_BUILD_CONYARD"
KindOf                  … VEHICLE EXPANSION_UNIT MCV …
```

The defeat check keys on this real capability ("owns a thing that can actually become a construction yard"), not on a
label. Replicating it faithfully on a conyard is, by definition, turning the conyard into an MCV.

## SOLVED recipe — a buildable hovering MCV (`flying-nod/src/NODMCV.xml`)

Don't fight the conyard; **add the conyard's build capability to the MCV**, which the engine already treats as a valid
mobile persistence object:

- KindOf: keep the MCV's own flags, **add `CONSTRUCTION_YARD` + `PROJECT_BUILDABILITY_FOR_ALLIES`**.
- `ProductionUpdate` MAIN_STRUCTURE + OTHER_STRUCTURE + `ProductionUpdateInfo` + `QueueProductionExitUpdate` (copied from the
  conyard).
- `ProjectedBuildabilityInfo Radius="450"` — the build radius, which follows the MCV.
- A hover `LocomotorSet` (`AlienMCVLocomotor`) **appended last** so it flies/goes-anywhere (finding 0004).
- A command set with the Nod base-build buttons + `Command_UnPackNODMCV` (optional land) + `Command_AttackMove`/`Command_Stop`.
- **`<EquivalentTo>NODConstructionYard</EquivalentTo>`** — REQUIRED. Every Nod structure's `<GameDependency>` requires owning
  a `NODConstructionYard` (or `NODCrane`) **by thing-name, not KindOf**; packing the conyard away greys out every build
  button. `EquivalentTo` makes the MCV *count as* a conyard for that dependency (the same mechanism veteran units use to
  count as their base unit). It fixed the greyed-out menu in one line.

Play loop: start with the normal (reverted-to-stationary) conyard → pack it into the MCV → hover anywhere and build; the
MCV keeps its real deploy-into-conyard, so it persists and you can set down a permanent base anytime.

## The conyard-model-flies variant (attempted, does not persist)

`NODFlyingConstructionYard` (a new inserted GameObject, `inheritFrom NODConstructionYard`, made a mobile `VEHICLE` with
`EquivalentTo` + a pack→conyard "land") **dies on launch** — it inherits the conyard's *pack* power, never the MCV's real
`SpecialPower_GrantUnpackUpgrade` build-conyard power, so it fails the persistence check. Giving it that power faithfully =
rebuilding an MCV. **Conclusion: a persisting flying base-builder must be MCV-based; "it looks like a conyard" is therefore
a cosmetic Draw/model swap on the MCV, not a conyard that persists.**

## Reuse map / authority

- Build radius = `ProjectedBuildabilityInfo.Radius` (+ `PROJECT_BUILDABILITY_FOR_ALLIES` KindOf) — per-GameObject, live-position.
- Mobility on any object = `LocomotorSet` (append-last wins, [0004](0004-locomotorset-resolution-is-per-condition.md)) + `Physics`;
  must not be `STRUCTURE`.
- Prerequisite = `<GameDependency><ObjectFilter><IncludeThing>…` (by thing-name); cross-count via `<EquivalentTo>`.
- Defeat persistence = non-defense `STRUCTURE`, or an MCV's real `SpecialPower_GrantUnpackUpgrade` build-conyard chain.

## See also

- [0004](0004-locomotorset-resolution-is-per-condition.md) — append-last locomotor (hover/fly without editing shared templates).
- [0017](0017-overlay-mod-overrides-base-gameplay-the-complete-recipe.md) — the overlay the `flying-nod` mod rides.
