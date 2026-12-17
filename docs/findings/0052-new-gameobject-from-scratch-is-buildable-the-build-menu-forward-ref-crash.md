# 0052 — A new GameObject built from scratch is buildable in-game: the build-menu forward-ref crash

**Date:** 2026-12-16
**Status:** SOLVED, proven in-game (a brand-new Nod unit, `NODProwler`, built from the War Factory on retail 1.3)
**Scope:** authoring tier — adding a *new* GameObject (not replacing/monkey-patching a shipped one) and wiring it
into a build menu, via the local-overlay mod path (0017)

## One-line

A **new** GameObject can be *inserted* into the stream (nothing shipped is overwritten), given a new model via
`model clone`, and made **buildable** from a shipped structure's menu — but the three assets that wire it up
(`GameObject`, its `LogicCommand`, the `LogicCommandSet` it joins) must be **ordered dependencies-first** in the
manifest, or the match **crashes at start**. This is a *different* failure mode from the projectile forward-ref of
finding 0011 (which was a *silent* no-launch): the build-menu reference is **not null-tolerant**.

## What was proven

`NODProwler` — a from-scratch `GameObject` (inherits `BaseVehicle`), carrying a **new** model graph minted by
`openwrath model clone` (new id stem `NUPROWLER_*`; the donor Attack Bike art is untouched) — was:

1. **inserted** into `static_mod` (0 replaced for the object itself; it is new, appended, never overwriting EA),
2. given a **new build command** `Command_ConstructNODProwler` (`UNIT_BUILD` → `<Object>NODProwler</Object>`),
3. added as a `<Cmd>` to the War Factory's command set (`NODDropZoneCommandSet` — the internal name of the Nod
   vehicle factory, which uses `GameObject:NODDropZone`), keeping all shipped entries,
4. **built in-game** from the War Factory menu, on a standard skirmish map, retail 1.3.

## The crash, and the rule behind it

The build began crashing at match-start the moment the command was wired into a *used* menu. Binary isolation
(the user as the in-game oracle) cleared every other suspect in turn — the model clone, the GameObject's own
bytes, the command, the command set, the low-LOD packaging, string lookups — until the residue was exactly one
thing: **stream order**.

A linked stream's assets are instantiated in **manifest order** (a byte-level fact — the engine locates asset *i*
by summing the sizes of all preceding entries; see `reorder_stream.py`). The wiring assets formed a chain:

```
NODDropZoneCommandSet  ──refs──▶  Command_ConstructNODProwler  ──refs──▶  NODProwler
   (index 20283,                     (index 21748,                          (index 21747,
    a REPLACE, mid-stream)            an INSERT, appended)                   an INSERT, appended)
```

The command set (spliced in place, mid-stream) referenced a command appended *later* — a **forward reference**.
Observed behaviour: the match crashes at start (when the command set / build menu is constructed), rather than
loading with a dead button. That is the contrast with 0011: a `ProjectileNugget`'s forward reference binds to
null and the weapon *silently* fires nothing; a build-menu reference that binds to null is **not tolerated** —
it crashes. (Observed from the two behaviours, not asserted about engine internals — OpenWrath reverses no
engine; it records what shipped/authored *data* does.)

EA's shipped data is ~99.98% dependencies-first (topological); the only forward edges EA ships are to textures,
which are resolved by name through an order-independent store (benign — 0011). So **flagging a forward
`LogicCommandSet→LogicCommand` or `LogicCommand→GameObject` edge has no false positives on shipped data**, and
fixing it reproduces EA's own ordering.

## The fix (in code — reused, not re-derived)

Single source of truth for forward-edge classification is `check_forward_refs.classify()` (invariant 3). Two
edges were promoted from `SUSPECT` to `FATAL`, with the rule encoded (not the instance):

```python
if src_type == "LogicCommandSet" and tgt_type == "LogicCommand":  return "FATAL"
if src_type == "LogicCommand"    and tgt_type == "GameObject":     return "FATAL"
```

The existing auto-orderer (`_autoorder_forward_refs`, which **iterates to a fixpoint** — finding 0011) then does
the rest with no new machinery: pass 1 pulls the command ahead of the command set; that *exposes* the
command→object edge (now forward); pass 2 pulls the object ahead of the command; converges to
`NODProwler < Command < NODDropZoneCommandSet` (verified contiguous at 20283/20284/20285), and the build gate
reports **0 fatal forward references remain**. Any future new buildable unit now "just works" through
`mod build-local`.

## The second requirement: all three stream families (0017)

A new unit must exist not only in `static_mod` but in the **low-LOD twin** and the **WorldBuilder** stream too —
GameObjects live in `static_l_common` as well. `mod build-local` previously emitted only `static_mod` +
`static.version`; it now also emits the `static_l_mod` low-LOD twin and the `worldbuilder_mod` companion (both
all-deferred shells per 0017) plus their `.version` redirects, so a from-scratch unit is present in every family
(`openwrath streams` shows all three redirecting to the overlay).

## Honesty / scope

- **Buildable, proven in-game** on a standard skirmish map (default Nod, retail 1.3), 2026-12-16.
- The inserted command adopts the stream's harvested `TypeHash` (`--adopt-schema`, 0010) — identity harvested
  from the shipped manifest, not the wrong-game scaffold.
- A from-scratch unit needs its own string-table keys (`Name:`/`Desc:`/`Type:`). The strings builder
  (`csf.to_str_bytes`) was extended to **append new labels** (not only rewrite EA's), so a mod's `[strings]`
  table can name a brand-new unit. Missing string keys on a menu button crash at match start — same
  not-null-tolerant surface.
- `model clone` mints a new model id but, on its own, the **geometry is the donor's** — a *new model*, not yet
  *new art*. Distinct geometry is the Blender authoring tier (new/edited mesh, scale, finding 0048/phase-3).

## See also

- `docs/findings/0011-*` — the projectile forward-ref (silent no-launch); the auto-orderer this builds on.
- `docs/findings/0017-*` — the loadable local-overlay recipe (the three stream families + `.version` redirects).
- `docs/findings/0047-*` — skeleton reference-ripple (leaf-add bones, for new hardpoints).
- `modkit/lib/check_forward_refs.py`, `modkit/lib/reorder_stream.py`, `modkit/openwrath` (`_autoorder_forward_refs`,
  `cmd_mod_build_local`), `modkit/lib/csf.py`.
