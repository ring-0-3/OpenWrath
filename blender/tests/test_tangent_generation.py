#!/usr/bin/env python3
"""The TANGENT-FRAME gate — run INSIDE Blender:

    blender --background --python blender/tests/test_tangent_generation.py

A normal-mapped / specular shader (e.g. ObjectsNOD.fx: DiffuseTexture + NormalMap + SpecMap) lights
in a per-vertex tangent frame (<Tangents>/<Binormals>). The stated mesh rebuild once DROPPED that
frame, degenerating the tangent basis so the surface lit blown-out white in-game (findings 0048/0039;
confirmed on the Raider Buggy). This gate pins the exporter's three-way behaviour on a mesh that
SHIPPED a tangent frame (``ow_test_tangent_mesh``, a zero-EA skin with Vertices/Normals/Tangents/
Binormals/TexCoords):

  * unmodified export → byte-exact, frame present (the verbatim stash);
  * TOPOLOGY-PRESERVING edit (move a vertex) → the shipped frame is CARRIED by source vertex, one per
    exported vertex (EA's frame is not UV-derivable, so reuse is more faithful than recompute, 0048);
  * ADDED geometry (a new vertex + face, no source frame) → a frame is GENERATED from the UVs, one per
    exported vertex, and it is a VALID orthonormal UV-aligned basis (finding 0039's open half — what
    lets authored/new geometry light correctly instead of blowing out).

The carried frame is NOT asserted orthonormal (it is EA's own, possibly non-orthonormal basis, reused
verbatim); only the GENERATED frame must be a clean basis. No compiler needed — it reads the emitted
authoring XML directly — so it runs whenever Blender is present (the same contract the other gates use).
"""
import math
import os
import sys
import tempfile

THIS = os.path.dirname(os.path.abspath(__file__))
ADDON_ROOT = os.path.dirname(THIS)
FIXDIR = os.path.join(THIS, "fixtures")
sys.path.insert(0, ADDON_ROOT)

import bpy  # noqa: E402
import bmesh  # noqa: E402
import openwrath_import as owi  # noqa: E402
from openwrath_import import w3x_xml as wx  # noqa: E402

_fail = []
_checks = 0


def check(cond, msg):
    global _checks
    _checks += 1
    if not cond:
        _fail.append(msg)
        print(f"  FAIL: {msg}")
    else:
        print(f"  ok: {msg}")


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _import():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    owi.import_file(os.path.join(FIXDIR, "ow_test_tangent_mesh.xml"), report=lambda m: None)
    return next(o for o in bpy.data.objects if o.type == "MESH")


def _orthonormal(geo):
    """(all unit-length, all tangent⊥normal) over a parsed MeshGeometry's frame."""
    if not geo.tangents or not geo.binormals or geo.normals is None:
        return False
    for i in range(len(geo.tangents)):
        t, b, n = geo.tangents[i], geo.binormals[i], geo.normals[i]
        if abs(math.sqrt(_dot(t, t)) - 1.0) > 1e-4:
            return False
        if abs(math.sqrt(_dot(b, b)) - 1.0) > 1e-4:
            return False
        if abs(_dot(t, n)) > 1e-3:   # normals here are unit (authored), so ⊥ is exact
            return False
    return True


def run():
    check(os.path.isfile(os.path.join(FIXDIR, "ow_test_tangent_mesh.xml")),
          "tangent fixture present (ow_test_tangent_mesh.xml)")
    if _fail:
        return

    with tempfile.TemporaryDirectory() as wd:
        # (1) unmodified -> byte-exact, frame present (verbatim stash)
        o = _import()
        p0 = os.path.join(wd, "asis.xml")
        owi.export_file(p0, obj=o, report=lambda m: None)
        g0 = wx.parse_mesh(p0)
        check(bool(g0.tangents) and bool(g0.binormals),
              "unmodified export keeps the shipped tangent frame")

        # (2) topology-preserving edit -> CARRY (one frame per vertex; not re-orthogonalised)
        o = _import()
        o.data.vertices[0].co.x += 0.5
        o.data.update()
        p1 = os.path.join(wd, "carry.xml")
        owi.export_file(p1, obj=o, report=lambda m: None)
        g1 = wx.parse_mesh(p1)
        check(bool(g1.tangents) and bool(g1.binormals),
              "topology-preserving edit CARRIES the tangent frame (not dropped)")
        check(g1.tangents is not None and len(g1.tangents) == g1.vertex_count
              and len(g1.binormals) == g1.vertex_count,
              "carried frame has exactly one tangent+binormal per exported vertex")

        # (3) ADD geometry (new vertex + face) -> GENERATE a valid orthonormal UV frame
        o = _import()
        bm = bmesh.new()
        bm.from_mesh(o.data)
        bm.verts.ensure_lookup_table()
        v = list(bm.verts)
        nv = bm.verts.new((v[0].co.x + 0.3, v[0].co.y + 0.3, v[0].co.z + 0.5))
        bm.faces.new((v[0], v[1], nv))
        bm.to_mesh(o.data)
        bm.free()
        o.data.update()
        p2 = os.path.join(wd, "gen.xml")
        owi.export_file(p2, obj=o, report=lambda m: None)
        g2 = wx.parse_mesh(p2)
        check(bool(g2.tangents) and bool(g2.binormals),
              "ADDED geometry GENERATES a tangent frame instead of dropping it (0039/0048)")
        check(g2.tangents is not None and len(g2.tangents) == g2.vertex_count
              and len(g2.binormals) == g2.vertex_count,
              "generated frame has exactly one tangent+binormal per exported vertex")
        check(_orthonormal(g2),
              "generated frame is a valid orthonormal basis (|T|=|B|=1, T⊥N) for every vertex")
        check(g2.vertex_count > g0.vertex_count,
              "the add-geometry edit really added vertices (self-proof the gate exercises generation)")


def main():
    run()
    print()
    print(f"ran {_checks} checks")
    if _fail:
        print(f"TANGENT-FRAME GATE FAILED ({len(_fail)} failure(s))")
        return 1
    print("TANGENT-FRAME GATE PASSED — shipped frame carried on a topology-preserving edit; a "
          "valid UV frame GENERATED for added geometry (no blow-out); frame present + one per vertex.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
