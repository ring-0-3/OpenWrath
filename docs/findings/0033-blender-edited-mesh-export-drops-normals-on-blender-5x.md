# 0033 — Blender edited-mesh export emits schema-invalid W3DMesh (missing per-face `<Nrm>`/`<Dist>`; silently-dropped n-gons)

**Status:** FIXED (2026-11-27). The edited (stated-tier) export now compiles + validates; guarded by a new decidable
gate (`blender/tests/test_edited_export_compiles.py`).

> ⚠️ **Root cause CORRECTED (2026-11-27).** This finding originally blamed `me.corner_normals` *raising* on Blender
> 5.x and a silent `except` dropping the **vertex-normal** channel. That diagnosis was **wrong** — it was never
> reproduced and does not match the compiler error. Verified empirically on **Blender 5.2.0 LTS**: `me.corner_normals`
> reads fine in every state tried (object mode, edit mode, post-edit, with/without custom split normals) and the
> edited export **does** carry its `<Normals>`/`<N>` channel. Moreover, vertex `<Normals>` is `minOccurs="0"` —
> **schema-OPTIONAL** — so dropping it could not cause the validation failure anyway. The actual, compiler-reproduced
> blockers are two **triangle-level / topology** defects below. Kept as a worked example of *verify-don't-assert*: a
> plausible human root cause (vertex normals) survived until someone compiled the artifact and read the schema.

> First real exercise of the Blender exporter's **stated-tier (edited-mesh) reconstruction** against the actual
> compiler — surfaced while running the mesh-edit → in-game experiment (the mesh analogue of the texture loop,
> finding [0031](0031-convenient-texture-edit-to-in-game-loop.md)). The experiment worked as intended: it turned
> "mesh-in-game, unproven" into specific, narrow, fixable blockers.

## Symptom (reproduced, ground truth)

Editing a shipped `W3DMesh` in **Blender 5.2** (extrude/geometry change) and exporting via *File ▸ Export ▸ Export
OpenWrath Asset* produces a `W3DMesh` XML whose **triangles carry no face `<Nrm>`/`<Dist>`**. Compiling it fails XSD
validation:

```
Critical: XML validation error encountered in '.../longredeemer.xml':
   The element 'T' in namespace 'uri:ea.com:eala:asset' has incomplete content.
   List of possible elements expected: 'Nrm' in namespace 'uri:ea.com:eala:asset'.
```

**Read the error carefully — this is the key to the real root cause.** The `'T'` here is **not** a texcoord. The XML
tag `T` is used for *both* `<TexCoords><T X= Y=/>` (a UV) **and** `<Triangles><T>…</T>` (a face). The failing `T` is
the **Triangle**: the schema's `Triangle` type is `V×3, Nrm, Dist` (all required; `schemas/kw/xsd/AssetTypeW3D.xsd`
complexType `Triangle`, lines 65-74), and the exporter emitted each triangle as just `<V><V><V>` — so after the three
`<V>` the parser expected the face normal `<Nrm>` and found none. The "0 `<Nrm>`" originally reported is a
**per-face** count, nothing to do with vertex normals. `mod check` / `build-local` reject it (1 real error); the
compiler rejects it directly too (`--no-check` does **not** help — it's genuinely invalid XML).

## Root cause

The edited (stated-tier) reconstruction rebuilds the `<Triangles>` block in `w3x_xml._mesh_geometry_nodes`, and it
emitted each triangle with its three vertex indices **only** — omitting the schema-required per-face normal `<Nrm>`
and plane distance `<Dist>`:

```python
tri_nodes.append(Node("T", children=[Node("V", text=str(a)),
                                     Node("V", text=str(b)),
                                     Node("V", text=str(c))]))   # <-- no <Nrm>, no <Dist>
```

`<Nrm>`/`<Dist>` are the triangle's **plane** (face normal + distance `D = N·p0`): *derived* from the face geometry,
not editable inputs, which is why they can be regenerated losslessly. They are required by the schema, so omitting
them makes every edited mesh schema-invalid. (For contrast: the vertex `<Normals>`/`<N>` channel *is* emitted
correctly, and is `minOccurs="0"` anyway — it was never the problem.)

**Empirical correction of the original diagnosis (Blender 5.2.0 LTS, background mode):** `me.corner_normals` was
exercised in object mode, edit mode, immediately after a vertex edit, and with/without `normals_split_custom_set_from_
vertices` — it **never raised**; the edited export always contained its `<Normals>`/`<N>`. The "corner_normals raises
on 5.x → vertex normals dropped" story is withdrawn. The silent `except` was still a latent hazard (it would have
masked a genuine failure, e.g. exporting a mesh left in Edit Mode), so it is fixed defensively — but it was not the
cause of the compile failure.

### A SECOND defect in the same path — non-triangle faces are silently dropped

`readback_mesh` builds the triangle list by **filtering `me.polygons` to faces that are already triangles**:

```python
triangles = []
for poly in me.polygons:
    vi = list(poly.vertices)
    if len(vi) == 3:              # <-- quads / ngons are SKIPPED, not triangulated
        triangles.append(tuple(vi))
```

W3DMesh is a triangle format, but the add-on does **not** triangulate — any quad or ngon the user created (e.g. a
box/loop extrude, which produces quads) is **silently discarded**, producing a mesh with **missing faces** and *no
error*. This is arguably worse than the normals bug: the normals omission at least fails XSD validation loudly, while
dropped quads yield a *valid-but-wrong* mesh (holes) that only shows up in-game. **Fix:** triangulate on readback via
`me.loop_triangles` (Blender's own triangulation of all faces, after `calc_loop_triangles()` where required), instead
of filtering to `len==3`. **User workaround until fixed:** triangulate in Blender before export (Edit Mode → `A` →
`Ctrl+T`).

## Why 0028 didn't catch it

The Blender round-trip gate ([0028](0028-blender-exporter-byte-exact-roundtrip-gate.md)) exercises only the
**unmodified** export (the byte-exact verbatim-stash path). The **stated-tier reconstruction**
(`live_mesh_geometry` → `rewrite_mesh_geometry`) — the edited path — was never compiled or validated. This is a
coverage blind spot *inside the exporter* ([verification-blind-spots](../design/verification-blind-spots.md) §1):
"tested what it built (unmodified round-trip) ≠ tested what matters (an actual edit)." The edited path is stated-tier,
but *stated-tier still has a decidable sub-anchor it was never held to: **does the edited export validate + compile?***

## Scope / impact

- Blocked the **edited-mesh → in-game** path entirely (the mesh won't compile — the `<Nrm>` defect — and, when it
  does, silently loses every quad/n-gon — the triangulation defect). Not version-specific: the triangle-emission bug
  affects every Blender version; the n-gon drop likewise.
- Does **not** affect unmodified/byte-exact exports, graph types, or texture edits.
- Tier unchanged: the fix makes the edited path produce **valid, loadable** geometry — still stated-tier, never
  byte-exact.

## Secondary finding — `mod check` truncates the XSD-validation detail (diagnosability)

`mod check` / `build-local` surfaced only `XML validation error encountered in '<file>':` and **truncated** the
actual validator detail (the "incomplete content … expected 'Nrm'" line). The reliability-batch `_compiler_error` /
`_error_lines` surface `Error`/`Critical`/`Exception` lines, but the multi-line XSD-validation block's *detail* isn't
captured. The cause was only visible by compiling the file directly. Fold the full validation message into
`_error_lines`/`_compiler_error`.

## Fix (what shipped, 2026-11-27)

1. **Per-face `<Nrm>`/`<Dist>` (the compile blocker).** `w3x_xml._mesh_geometry_nodes` now computes each triangle's
   plane from its own vertices (unit face normal, winding-consistent; `Dist = N·p0`) via the new `_triangle_plane`
   helper and emits `<Nrm>` + `<Dist>` on every `<T>`. Plain plane geometry, not W3D format logic — the W3D-specific
   knowledge (that a triangle carries a plane) already lived in `w3x_xml`'s reader (invariant 3).
2. **Triangulate on readback (the silent n-gon drop).** `scene_builder.readback_mesh` now builds the triangle list
   from `me.loop_triangles` (after `calc_loop_triangles()`) — Blender's own non-destructive triangulation of *all*
   polygons — instead of filtering `me.polygons` to `len==3`. An already-all-triangle mesh yields exactly its original
   faces; quads/n-gons fan into triangles instead of vanishing.
3. **Honest normals (defensive).** The silent `except (AttributeError, RuntimeError): normals = None` is split:
   `AttributeError` (accessor genuinely absent, pre-4.1) stays a labelled degrade (the channel is schema-optional);
   `RuntimeError` (present but unreadable, e.g. the object is still in Edit Mode) now **raises** a clear error naming
   the mesh instead of silently shipping an under-lit mesh.
4. **Decidable gate (the sub-anchor 0028 omitted).** `blender/tests/test_edited_export_compiles.py` imports a
   schema-complete zero-EA mesh (`ow_compile_cube.xml`), **edits it (moves a vertex + adds a quad)**, exports
   (stated), and **compiles the result through `BinaryAssetBuilder`** — asserting the compile succeeds (rc 0, no
   "incomplete content"/"expected 'Nrm'"), every rebuilt triangle carries `<Nrm>`/`<Dist>`, and the quad's two
   triangles survived. Wired into `blender/tests/run_tests.sh` as gate 8; skips cleanly without `dotnet`/the `Debug/`
   build.
5. **Full validation detail surfaced (D4).** `modkit/openwrath._error_lines` now folds the indented detail of an
   `XML validation error encountered` block into its message (scoped to that header so exception stack traces are
   untouched), so `mod check` / `build-local` show *why* validation failed. Unit-tested against real captured compiler
   output (`modkit/tests/fixtures/compile_fail_xsd_validation.stdout.txt`).

## Gate-fixture coverage gap — CLOSED (2026-11-27)

The gate shipped above used a **plain cube** fixture (`ow_compile_cube.xml`) — no vertex colours, no bone
influences — so it exercised only a *subset* of the W3DMesh channels. That blind spot bit immediately: the very next
real build ([0034](0034-mesh-edit-to-in-game-proven-stated-tier.md)) hit a third defect the gate had *not* caught —
`<VertexColors>` emitted **after** `<TexCoords>` when the schema wants it before (invalid child-element order). Same
"too-simple fixture → coverage blind spot" lesson as the original finding, one layer in
([verification-blind-spots](../design/verification-blind-spots.md) §1): a gate only tests the channels its fixture
carries.

**Closed** by replacing the fixture with a **channel-complete** one (`ow_compile_rich.xml`): a skinned
(`GeometryType="Skin"`) cube carrying **positions, normals, vertex colours (non-white), UVs, and two
`<BoneInfluences>` channels**. The gate now additionally asserts (1) every reconstruction channel is **present** in
the edited export, and (2) the emitted children are in **schema order** — the canonical order read straight from
`AssetTypeW3D.xsd` (`_schema_mesh_order`), never hardcoded — so a mis-ordered *or* dropped channel fails the gate, not
the user's build. Proven to catch the regression class: temporarily emitting `<VertexColors>` after `<TexCoords>`
fails both the order assertion **and** the real compiler (rc 255, "invalid child element"); temporarily dropping the
`<VertexColors>` emission fails the presence assertion (the compiler alone can't catch that — the channel is
`minOccurs="0"`, which is exactly why the presence check is needed). The `<VertexColors>`-after-`<TexCoords>` ordering
fix itself already shipped with 0034; this note records the *gate* now covering it.

## Blender-version coverage

All reproduction and the gate ran on **Blender 5.2.0 LTS** (the add-on's target, per the user's environment). The
triangle `<Nrm>`/`<Dist>` and n-gon defects are version-independent (pure Python in `w3x_xml`/`scene_builder`), and the
normals path was confirmed working on 5.2 — no 4.x-specific API was changed (`me.loop_triangles` /
`me.corner_normals` / `calc_loop_triangles()` are all 4.1+). The unmodified byte-exact path and the graph/texture
gates are untouched and still green (full `run_tests.sh`: gates 1-8 pass).

## Provenance

Original report diagnosed against the real export (`longredeemer.xml`, an edited `NUREDEEMER_SKN.REDEEMER_TOP`) by
compiling it through `Debug/BinaryAssetBuilder.dll`. The **corrected** root cause was reproduced from first principles:
the committed synthetic `ow_test_cube.xml` edited in Blender 5.2 and compiled through the same `BinaryAssetBuilder.dll`
reproduced the **exact** `element 'T' … expected: 'Nrm'` error (rc 255); after the fix the edited export compiles
clean (rc 0). The schema authority is `schemas/kw/xsd/AssetTypeW3D.xsd` (`Triangle` = `V×3, Nrm, Dist`; vertex
`Normals` `minOccurs="0"`), read directly rather than inferred.
