#!/usr/bin/env python3
"""The EDITED-MESH UV-SEAM gate — run INSIDE Blender:

    blender --background --python blender/tests/test_edited_uv_seam_preserved.py

The decidable anchor finding 0037 demands, and the missing coverage every prior gate lacked.
An edited (stated-tier) mesh that carries a **UV seam** must EXPORT the seam preserved — W3D (like
every GPU vertex format) represents a seam by DUPLICATING the vertex, one copy per distinct UV, so
the exporter must SPLIT the vertex, not collapse its per-corner UVs to a single per-vertex value.

**Why the earlier gates missed it (the coverage blind spot).** 0028 exercised only the *unmodified*
byte-exact path (the verbatim stash, which is already split). 0033/0034 assert the edit
*compiles/validates* — and a collapsed (one-per-vertex) UV set is perfectly valid XML, it just
tears the seam; nothing compared seam preservation. 0035/0036 fixed bone ids and coordinate frames,
not texturing. The old edited path read UVs from ``readback_mesh``, which collapses per-loop UVs to
per-vertex **last-corner-wins** — so a seam vertex kept only ONE of its UVs and the texture
stretched in-game (worst on tiling regions like the extruded Redeemer spine).

**This gate closes that hole.** It imports a UV-mapped mesh, creates a DELIBERATE UV seam (a vertex
whose faces carry distinct UVs), and:
  * proves the bug in-test — the OLD per-vertex readback (``readback_mesh``) COLLAPSES the seam to a
    single UV (so the fixture genuinely exercises 0037 and can never silently stop);
  * asserts the split readback (``readback_mesh_split``) emits >=2 vertices for the seam vertex with
    DISTINCT UVs, and remaps the sharing faces onto those distinct split vertices (no collapse);
  * runs the full export (stated tier) and asserts the emitted W3DMesh carries >=2 vertices at the
    seam position with distinct UVs — the seam survives to the authoring XML the compiler consumes.

No compiler needed — it reads the emitted authoring XML / readback directly — so it runs whenever
Blender is present (the same contract the other Blender gates use).
"""
import os
import sys
import tempfile
import xml.etree.ElementTree as ET

THIS = os.path.dirname(os.path.abspath(__file__))
ADDON_ROOT = os.path.dirname(THIS)
FIXDIR = os.path.join(THIS, "fixtures")
sys.path.insert(0, ADDON_ROOT)

import bpy  # noqa: E402
import openwrath_import  # noqa: E402
from openwrath_import import w3x_xml as wx  # noqa: E402
from openwrath_import import scene_builder as sb  # noqa: E402
from openwrath_import import scene_reader as sr  # noqa: E402

NS = "{uri:ea.com:eala:asset}"

_fail = []
_checks = 0

UV_A = (0.111, 0.222)   # the two distinct UVs we force onto the seam vertex's two face groups
UV_B = (0.777, 0.888)
TOL = 1e-3


def check(cond, msg):
    global _checks
    _checks += 1
    if not cond:
        _fail.append(msg)
        print(f"  FAIL: {msg}")
    else:
        print(f"  ok: {msg}")


def _find_seam_vertex(me):
    """Pick a vertex shared by >=2 polygons (so a UV seam across them is meaningful), returning
    ``(vertex_index, [loop indices])`` with the loops grouped by polygon. None if none qualifies."""
    loops_by_vertex = {}
    polys_by_vertex = {}
    for poly in me.polygons:
        for li in poly.loop_indices:
            vi = me.loops[li].vertex_index
            loops_by_vertex.setdefault(vi, []).append(li)
            polys_by_vertex.setdefault(vi, set()).add(poly.index)
    # Prefer the most-shared vertex (most loops) that spans >=2 polygons.
    best = None
    for vi, lis in loops_by_vertex.items():
        if len(polys_by_vertex[vi]) >= 2 and len(lis) >= 2:
            if best is None or len(lis) > len(loops_by_vertex[best]):
                best = vi
    return (best, loops_by_vertex[best]) if best is not None else (None, None)


def _parse_out(out_xml):
    """(positions, uvs) from an exported W3DMesh authoring XML, index-aligned. <Vertices>/<V> and
    <TexCoords>/<T> both carry X/Y[/Z] attributes (see w3x_xml._vec3_node)."""
    mesh_el = list(ET.parse(out_xml).getroot())[0]

    def _f(el, k):
        return float(el.get(k))

    verts_el = mesh_el.find(NS + "Vertices")
    positions = [(_f(v, "X"), _f(v, "Y"), _f(v, "Z")) for v in verts_el]
    tc = mesh_el.find(NS + "TexCoords")
    uvs = [(_f(t, "X"), _f(t, "Y")) for t in tc] if tc is not None else []
    return positions, uvs


def run():
    fixture = os.path.join(FIXDIR, "ow_test_cube.xml")
    check(os.path.isfile(fixture), "UV-mapped fixture present (ow_test_cube.xml)")
    if _fail:
        return

    with tempfile.TemporaryDirectory() as wd:
        # import -> save/reload (anti-bypass: the export sees only the .blend) -------------------
        bpy.ops.wm.read_factory_settings(use_empty=True)
        openwrath_import.import_file(fixture, report=lambda m: None)
        blend = os.path.join(wd, "seam.blend")
        bpy.ops.wm.save_as_mainfile(filepath=blend)
        bpy.ops.wm.open_mainfile(filepath=blend)

        obj = next((o for o in bpy.data.objects
                    if o.type == "MESH" and o.data.get(sb.STASH_KEY)), None)
        if obj is None:
            check(False, "a stashed mesh to edit")
            return
        me = obj.data
        check(bool(me.uv_layers), "imported mesh carries a UV layer")

        vseam, lis = _find_seam_vertex(me)
        check(vseam is not None, "fixture has a vertex shared by >=2 faces (a seam is meaningful)")
        if vseam is None:
            return
        seam_pos = tuple(me.vertices[vseam].co)

        # Author a DELIBERATE UV seam: split this vertex's face-corners into two groups carrying
        # two DISTINCT UVs (UV_A / UV_B). In Blender the vertex stays single; the seam lives in the
        # differing per-loop UVs — exactly the case the exporter must duplicate, not collapse.
        uvl = me.uv_layers[0]
        half = max(1, len(lis) // 2)
        for n, li in enumerate(lis):
            uvl.data[li].uv = UV_A if n < half else UV_B
        me.update()
        # Confirm we really created >=2 distinct corner UVs on one vertex.
        corner_uvs = {tuple(round(c, 4) for c in uvl.data[li].uv) for li in lis}
        check(len(corner_uvs) >= 2,
              f"authored seam: vertex {vseam} carries {len(corner_uvs)} distinct corner UVs")

        # --- Self-proof the gate catches the bug: the OLD per-vertex readback COLLAPSES the seam.
        rb_old = sb.readback_mesh(obj)
        old_uv = rb_old["uvs"][vseam]
        check(old_uv is not None, "old readback produced a per-vertex UV for the seam vertex")
        old_rounded = tuple(round(c, 4) for c in old_uv)
        check(old_rounded in corner_uvs and len({old_rounded}) == 1,
              f"OLD readback collapses the seam to ONE UV ({old_rounded}) — last-corner-wins, "
              f"dropping the other(s) {sorted(corner_uvs - {old_rounded})}: the 0037 bug reproduced")

        # --- The split readback: the seam vertex becomes >=2 vertices with DISTINCT UVs. --------
        rb = sb.readback_mesh_split(obj)
        splits = [i for i, s in enumerate(rb["source_index"]) if s == vseam]
        check(len(splits) >= 2,
              f"split readback emits >=2 vertices for the seam vertex (got {len(splits)})")
        split_uvs = {tuple(round(c, 4) for c in rb["uvs"][i]) for i in splits}
        check(split_uvs == corner_uvs,
              f"the split vertices carry the DISTINCT seam UVs (got {sorted(split_uvs)}, "
              f"want {sorted(corner_uvs)}) — no last-wins collapse")
        # Every split copy keeps the seam vertex's position (a split changes only per-corner attrs).
        pos_ok = all(all(abs(a - b) <= TOL for a, b in zip(rb["positions"][i], seam_pos))
                     for i in splits)
        check(pos_ok, "every split copy of the seam vertex keeps the source vertex's position")
        # The faces that shared the seam now reference DISTINCT split ids (no two collapse to one
        # UV): the set of split ids actually used by triangles at the seam must be >=2.
        used_at_seam = set()
        for t in rb["triangles"]:
            for idx in t:
                if idx in splits:
                    used_at_seam.add(idx)
        check(len(used_at_seam) >= 2,
              f"sharing faces are remapped onto >=2 distinct seam split vertices (got "
              f"{len(used_at_seam)}) — the seam is not collapsed in the triangle set")

        # --- End-to-end export: the emitted W3DMesh carries the seam (>=2 verts, distinct UVs). --
        out_xml = os.path.join(wd, "seam_out.xml")
        summary = openwrath_import.export_file(out_xml, obj=obj, report=lambda m: None)
        check("[stated]" in summary, f"edited export is STATED tier ({summary!r})")

        positions, uvs = _parse_out(out_xml)
        check(len(uvs) == len(positions),
              f"exported TexCoords align with Vertices ({len(uvs)} == {len(positions)})")
        at_pos = [i for i, p in enumerate(positions)
                  if all(abs(a - b) <= TOL for a, b in zip(p, seam_pos))]
        check(len(at_pos) >= 2,
              f"exported W3DMesh has >=2 vertices at the seam position (got {len(at_pos)}) — "
              f"the seam vertex was duplicated, not collapsed")
        exported_uvs = {tuple(round(c, 3) for c in uvs[i]) for i in at_pos}
        check(len(exported_uvs) >= 2,
              f"exported seam vertices carry DISTINCT UVs (got {sorted(exported_uvs)}) — "
              f"the seam survives to the authoring XML the compiler consumes")


def main():
    run()
    print()
    print(f"ran {_checks} checks")
    if _fail:
        print(f"EDITED-MESH UV-SEAM GATE FAILED ({len(_fail)} failure(s))")
        return 1
    print("EDITED-MESH UV-SEAM GATE PASSED — an edited mesh's UV seam is preserved on export "
          "(the seam vertex is duplicated with distinct UVs); the 0037 collapse is caught.")
    return 0


if __name__ == "__main__":
    rc = main()
    sys.stdout.flush()
    os._exit(rc)
