# 0032 — The `FormatException` on certain SDK assets is a verifier diagnostic-format bug, not a macro/expression failure

**Status:** Verified · FIXED 2026-11-27

> About the **C# compiler port's GameDataVerifier**, not the game's data format. Modkit-side *surfacing* done in
> batch 1 (D2); the compiler fix itself (`{3}`→`{2}`) is now **applied and verified** (follow-up, "The compiler
> fix" below). All three named assets compile.

## Symptom (reproduced, ground truth)

Compiling `MG_NOD_DisruptionGenerator`, `MG_NOD_TemplePrime`, or `MG_NOD_TiberiumForge` (the three Nod metagame
structures) fails with a bare, asset-less:

```
Error: System.FormatException: Index (zero based) must be greater than or equal to zero
       and less than the size of the argument list.
   at System.Text.StringBuilder.AppendFormat(...)
   at BinaryAssetBuilder.Core.Diagnostics.Tracer.Output(...)   Tracer.cs:line 119
   at BinaryAssetBuilder.Core.Diagnostics.Tracer.TraceWarning(...)   Tracer.cs:line 183
   at BinaryAssetBuilder.GameDataVerifier.Plugin.GameObjectVerifier
        .VerifyDrawModules_DuplicateDefaultStates(...)   Plugin.cs:line 54
   ...
```

All three fail at the **identical** site (`Plugin.cs:line 54`). Warmech Facility / `NODMetaUnit` / Redeemer and the
rest compile fine.

## Root cause — an off-by-one in a warning's format string

`BinaryAssetBuilder.GameDataVerifier/.../Plugin.cs:54`:

```csharp
_tracer.TraceWarning(
    "GameObject {0} has {1} default animation states in draw element {3}",  // <-- {3}
    gameObjectId, list.Count, draw.Name);                                   // only 3 args: {0},{1},{2}
```

The format string references `{3}` but only **three** arguments are passed (valid indices `{0} {1} {2}`). When this
line executes, `StringBuilder.AppendFormat` throws `FormatException` — the exact "index … less than the size of the
argument list" message. **`{3}` is a typo for `{2}`.** The bug is inherited verbatim from EA's source.

It is *latent*: the line only runs when **both** (1) warnings are enabled in the trace mask (our compile invocation
enables them) **and** (2) a GameObject has **more than one** `AnimationState` with `ParseCondStateType="PARSE_DEFAULT"`
in a single draw element — the "duplicate default animation states" condition the warning exists to report. The three
Nod metagame structures hit that condition (multiple default animation states after their draws/includes are merged);
assets without it never reach line 54, which is why most assets compile cleanly. The warning itself is **advisory** —
the engine runs these assets fine; the defect is purely that *emitting the warning crashes* instead of printing it.

## Classification — NOT either bucket the batch brief hypothesized

The brief asked whether this is (a) the **0015 sliced-`#define` class** (a starved macro → feed the define, fixable
modkit-side) or (b) a **macro form the port mishandles** (a compiler-port gap). **It is neither.** `ExpressionEvaluator`
is present and wired (finding 0015), and no macro/expression is involved at all — the crash is in the
**GameDataVerifier's warning-emission path**, a third class: a **malformed port diagnostic format string**. The
"Expressions are disabled" startup line is the usual red herring (findings 0008/0015). Recording this because the
brief's two hypotheses were both refuted by the reproduction — verify, don't assert.

## What changed (modkit-side, in scope) — D2(a)

The crash is now **legible**. The shared compiler-error extractor (`_compiler_error` / `_error_lines`, batch-1 D1)
leads with the real cause and the asset in flight instead of a bare stack tail. For this failure a user now sees:

```
System.FormatException: Index (zero based) must be … less than the size of the argument list.
  [while compiling GameObject:MG_NOD_DisruptionGenerator in MG_NOD_DisruptionGenerator.xml]
  (internal compiler/verifier error — re-run with -v for the full stack)
```

The captured failing compile is committed as a test fixture
(`modkit/tests/fixtures/compile_fail_formatexception.*`, paths anonymized) and gated by
`test_compiler_error_surfaces_real_cause_and_asset`.

## The compiler fix — applied and verified (follow-up, 2026-11-27)

One character, `source/BinaryAssetBuilder.GameDataVerifier/…/Plugin.cs:54`: `{3}` → `{2}`. The verifier now **prints**
its warning instead of throwing, and all three assets compile `rc=0`:

```
Warning: GameObject MG_NOD_DisruptionGenerator has 3 default animation states in draw element ScriptedModelDraw
```

(They genuinely carry 3 `PARSE_DEFAULT` animation states in one `ScriptedModelDraw` — the warning is real and now
legible; the engine runs them.) Rebuilt with `dotnet build source/BinaryAssetBuilder.sln -c Debug -p:Platform=x64`
(0 errors). **Sweep:** a static scan of every `Tracer` format call across `source/` found this was the **only**
`{N}`-exceeds-argcount site; that scan is now a standing regression —
`test_no_tracer_format_arg_mismatch_in_source` (guards the whole bug class, not this one instance).

## See also

- `docs/design/verification-blind-spots.md` § "present-but-unfed" (why "expressions are disabled" is a red herring).
- finding [0015](0015-standalone-overlay-override-needs-sliced-inheritfrom-base.md) (the sliced-define class this is
  *not*), [0008](0008-xinclude-xpointer-not-honored.md).
- `modkit/openwrath` (`_compiler_error`, `_error_lines`), `modkit/tests/test_openwrath.py`.
