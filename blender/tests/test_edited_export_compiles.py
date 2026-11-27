#!/usr/bin/env python3
"""The EDITED-mesh export COMPILE gate — run INSIDE Blender:

    blender --background --python blender/tests/test_edited_export_compiles.py

The decidable sub-anchor finding 0028 omitted and finding 0033 demands: the exporter's
**stated-tier reconstruction** (the edited path — `live_mesh_geometry` →
`rewrite_mesh_geometry`) must produce authoring XML the REAL compiler ACCEPTS. 0028 only ever
compiled the *unmodified* (byte-exact) path, so an edited export that drops schema-required
elements sailed through every gate and only failed at the user's compile (0033: a `W3DMesh`
with triangles missing their `<Nrm>`/`<Dist>`, and a quad left untriangulated silently dropped).

**Channel coverage (findings 0033/0034 gate-fixture gap — CLOSED here).** The first version of
this gate used a plain cube fixture — no vertex colours, no bone influences — so it exercised
only a SUBSET of the W3DMesh channels, and a real user build then hit a bug the gate missed:
`<VertexColors>` emitted AFTER `<TexCoords>` (the schema wants it before), invalid XML caught
only at the user's compile (0034). Same "too-simple fixture → coverage blind spot" lesson, round
two. This gate now imports the CHANNEL-COMPLETE fixture `ow_compile_rich.xml` — positions,
normals, **vertex colours**, UVs, **bone influences (skinned)** — edits it two ways that both
exercise the reconstruction:
  * move a vertex (forces the stated path), and
  * add a QUAD face (must be triangulated, not dropped) —
then exports (asserting the STATED tier), COMPILES the result through BinaryAssetBuilder
(reusing cli.compile_asset — the one compile invocation), AND asserts the emitted channels are
present and **in schema order** (derived from `AssetTypeW3D.xsd`, not hardcoded). A regression in
ANY channel's emission or ordering fails the gate here, not the user's build.

SKIPs (does not fail) when the compiler toolchain is unavailable (no `dotnet`, or the
Debug/ build is absent), the same contract the Blender gates use for a missing `blender`.
"""
import os
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET

THIS = os.path.dirname(os.path.abspath(__file__))
ADDON_ROOT = os.path.dirname(THIS)
REPO_ROOT = os.path.dirname(ADDON_ROOT)
FIXDIR = os.path.join(THIS, "fixtures")
sys.path.insert(0, ADDON_ROOT)

import bpy  # noqa: E402
import bmesh  # noqa: E402
import openwrath_import  # noqa: E402
from openwrath_import import scene_builder as sb  # noqa: E402
from openwrath_import import cli as owcli  # noqa: E402

NS = "{uri:ea.com:eala:asset}"
XS = "{http://www.w3.org/2001/XMLSchema}"
# The channels the stated-tier reconstruction REBUILDS from live geometry (w3x_xml.
# _MESH_GEOMETRY_TAGS minus the derived Tangents/Binormals it drops). These MUST be present
# AND in schema order in an edited export; the enriched fixture carries all of them.
REQUIRED_CHANNELS = ("Vertices", "Normals", "VertexColors", "TexCoords", "BoneInfluences",
                     "Triangles")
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


def _compiler_available():
    """(bab_cmd, schema) if the Debug/ compiler + dotnet are present, else (None, None)."""
    bab = os.path.join(REPO_ROOT, "Debug", "BinaryAssetBuilder.dll")
    schema = os.path.join(REPO_ROOT, "schemas", "kw", "xsd", "CnC3Types.xsd")
    if not os.path.isfile(bab) or not os.path.isfile(schema):
        return None, None
    if shutil.which("dotnet") is None:
        return None, None
    return ["dotnet", bab], schema


def _schema_mesh_order():
    """The canonical child-element order of the W3DMesh complexType, read straight from
    `schemas/kw/xsd/AssetTypeW3D.xsd` — the schema is the authority for element order
    (invariant 3), so the gate NEVER hardcodes a guessed order. Returns the direct-sequence
    element names in document order, e.g.
      BoundingBox, BoundingSphere, Vertices, Normals, Tangents, Binormals, VertexColors,
      TexCoords, BoneInfluences, ShadeIndices, Triangles, FXShader, AABTree.
    The nested inner complexTypes (V/N/T/…) are NOT descended — only the top sequence's own
    elements, which is exactly the order the compiler enforces on a <W3DMesh>."""
    xsd = os.path.join(REPO_ROOT, "schemas", "kw", "xsd", "AssetTypeW3D.xsd")
    root = ET.parse(xsd).getroot()
    ct = next((c for c in root.iter(XS + "complexType") if c.get("name") == "W3DMesh"), None)
    if ct is None:
        return []
    # W3DMesh = complexContent > extension > sequence > element* (the direct children only).
    seq = ct.find(f"{XS}complexContent/{XS}extension/{XS}sequence")
    if seq is None:
        return []
    return [el.get("name") for el in seq.findall(XS + "element") if el.get("name")]


def _mesh_el(xml_path):
    """The (single) W3DMesh element of an authoring XML."""
    return list(ET.parse(xml_path).getroot())[0]


def _local_children(el):
    """Local (namespace-stripped) tag names of ``el``'s direct children, in document order."""
    return [c.tag.rsplit("}", 1)[-1] for c in el]


def _triangles(mesh_el):
    """The <Triangles>/<T> elements of a W3DMesh element."""
    tris = mesh_el.find(NS + "Triangles")
    return list(tris) if tris is not None else []


def run(bab_cmd, schema):
    fixture = os.path.join(FIXDIR, "ow_compile_rich.xml")
    orig_mesh = _mesh_el(fixture)
    orig_tris = len(_triangles(orig_mesh))  # 12 for the cube

    # Sanity: the fixture itself is channel-complete (else the gate would silently under-test,
    # the very blind spot it exists to close — 0033/0034).
    fixture_channels = set(_local_children(orig_mesh))
    for ch in ("VertexColors", "TexCoords", "BoneInfluences"):
        check(ch in fixture_channels, f"fixture carries <{ch}> (channel-complete)")
    check(orig_mesh.get("GeometryType") == "Skin", "fixture is a Skin mesh (bone influences)")

    with tempfile.TemporaryDirectory() as wd:
        # import -> save/reload (anti-bypass: the export sees only the .blend) ------------------
        bpy.ops.wm.read_factory_settings(use_empty=True)
        openwrath_import.import_file(fixture, report=lambda m: None)
        blend = os.path.join(wd, "ec.blend")
        bpy.ops.wm.save_as_mainfile(filepath=blend)
        bpy.ops.wm.open_mainfile(filepath=blend)

        obj = next((o for o in bpy.data.objects
                    if o.type == "MESH" and o.data.get(sb.STASH_KEY)), None)
        if obj is None:
            check(False, "a stashed mesh to edit")
            return

        # Confirm the enriched channels survived import onto the editable datablock, so the
        # readback actually re-emits them (a hollow fixture would pass the compile trivially).
        check(bool(obj.data.color_attributes), "imported mesh carries a vertex-colour layer")
        check(bool(obj.vertex_groups), "imported mesh carries bone-influence vertex groups")
        check(bool(obj.data.uv_layers), "imported mesh carries a UV layer")

        # EDIT 1: move a vertex (forces the stated reconstruction path) ----------------------
        obj.data.vertices[0].co[0] += 2.0
        # EDIT 2: add a QUAD — must be triangulated on export, not silently dropped ----------
        me = obj.data
        bm = bmesh.new()
        bm.from_mesh(me)
        vs = [bm.verts.new((5.0, 0.0, 0.0)), bm.verts.new((6.0, 0.0, 0.0)),
              bm.verts.new((6.0, 1.0, 0.0)), bm.verts.new((5.0, 1.0, 0.0))]
        bm.faces.new(vs)
        bm.to_mesh(me)
        bm.free()
        me.update()

        out_xml = os.path.join(wd, "ec_out.xml")
        summary = openwrath_import.export_file(out_xml, obj=obj, report=lambda m: None)
        check("[stated]" in summary, f"edited export is STATED tier ({summary!r})")

        out_mesh = _mesh_el(out_xml)
        emitted = _local_children(out_mesh)

        # The reconstruction must triangulate the quad (orig + 2), not drop it, and every
        # triangle must carry its face normal <Nrm> + plane <Dist> (schema-required). -------
        tris = _triangles(out_mesh)
        check(len(tris) == orig_tris + 2,
              f"quad triangulated, no face dropped (got {len(tris)}, want {orig_tris + 2})")
        with_nrm = sum(1 for t in tris if t.find(NS + "Nrm") is not None)
        with_dist = sum(1 for t in tris if t.find(NS + "Dist") is not None)
        check(with_nrm == len(tris), f"every triangle carries <Nrm> ({with_nrm}/{len(tris)})")
        check(with_dist == len(tris), f"every triangle carries <Dist> ({with_dist}/{len(tris)})")

        # EVERY reconstruction channel is present in the edited export -----------------------
        for ch in REQUIRED_CHANNELS:
            check(ch in emitted, f"edited export emits <{ch}>")
        # BoneInfluences is maxOccurs=2 — the two-channel fixture must stay within the schema
        # bound (and prove multi-channel emission at all).
        n_bi = emitted.count("BoneInfluences")
        check(1 <= n_bi <= 2, f"BoneInfluences channel count within schema maxOccurs=2 (got {n_bi})")

        # THE KEY ADDITION: channel ORDER matches the schema (0034's bug was order, not
        # presence). Derive the canonical order from AssetTypeW3D.xsd (not a guess), restrict
        # to the elements actually emitted, and assert they appear in that order. This is the
        # assertion that would have caught the <VertexColors>-after-<TexCoords> bug. ---------
        canonical = _schema_mesh_order()
        check("VertexColors" in canonical and canonical.index("VertexColors") <
              canonical.index("TexCoords"),
              "schema places VertexColors before TexCoords (authority read, not assumed)")
        rank = {name: i for i, name in enumerate(canonical)}
        unknown = [t for t in emitted if t not in rank]
        check(not unknown, f"every emitted child is a known W3DMesh element (stray: {unknown})")
        ordered = [t for t in emitted if t in rank]
        in_order = ordered == sorted(ordered, key=lambda t: rank[t])
        check(in_order,
              f"emitted channels are in schema order "
              f"(got {ordered}; schema rank {[rank[t] for t in ordered]})")

        # THE anchor: the real compiler ACCEPTS the edited export (no "expected 'Nrm'"). -----
        od = os.path.join(wd, "od")
        proc = owcli.compile_asset(bab_cmd, out_xml, dataroot=wd, outdir=od, schema=schema)
        blob = (proc.stdout or "") + "\n" + (proc.stderr or "")
        check("expected: 'Nrm'" not in blob,
              "no 'expected Nrm' XSD-validation error (the 0033 blocker)")
        check("incomplete content" not in blob, "no 'incomplete content' validation error")
        check("invalid child element" not in blob,
              "no 'invalid child element' validation error (the 0034 channel-order blocker)")
        check(proc.returncode == 0,
              f"compiler accepted the edited export (rc={proc.returncode}); "
              f"first diag: {next((l for l in blob.splitlines() if 'rror' in l or 'ritical' in l), '')[:160]!r}")
        manifest = os.path.join(od, "ec_out.manifest")
        check(os.path.isfile(manifest), "compiler produced a stream manifest")


def main():
    bab_cmd, schema = _compiler_available()
    if bab_cmd is None:
        print("SKIP: compiler toolchain unavailable (need `dotnet` on PATH + Debug/ build).")
        return 0
    run(bab_cmd, schema)
    print()
    print(f"ran {_checks} checks")
    if _fail:
        print(f"EDITED-EXPORT COMPILE GATE FAILED ({len(_fail)} failure(s))")
        return 1
    print("EDITED-EXPORT COMPILE GATE PASSED — all channels present, in schema order; "
          "edited mesh compiles; quad triangulated; <Nrm> present.")
    return 0


if __name__ == "__main__":
    rc = main()
    sys.stdout.flush()
    os._exit(rc)
