#!/usr/bin/env python3
"""Uniform model-space scale of a decompiled W3D unit, about the ORIGIN.

Why this and not a Blender mesh edit: resizing a RIGGED unit is a whole-graph operation.
Skin/rigid deformation is degree-1 HOMOGENEOUS in positions (a deformed world vertex is a
weighted sum of bone-world * fixup * stored-vertex; the weights, rotations and FixupMatrix are
degree-0 coefficients). So multiplying EVERY positional quantity by S (and leaving every
direction / rotation / weight / fixup alone) scales the whole deformed model by S EXACTLY,
without needing the skinning equation. Scaling about the ORIGIN (not a bbox centre) is what
keeps the commute clean through the pure-linear FixupMatrix -> each wheel stays centred on its
own tyre bone and ROLLS instead of swivelling (the bbox-centre scale injected a constant
bone-local offset = the swivel).

Positional (x S): Pivot <Translation>, mesh <Vertices><V>, <BoundingBox> <Min>/<Max>,
<BoundingSphere Radius> + its <Center>, triangle <Dist>, collision <Center>/<Extent>.
Untouched: <Rotation>, <FixupMatrix> (its translation column is 0 here), <Normals>, <Tangents>,
<Binormals>, triangle <Nrm>, <TexCoords>, <VertexColors>, <BoneInfluences>, triangle index <V>.
"""
import sys, os, glob
import xml.etree.ElementTree as ET

S = float(os.environ.get("SCALE", "1.3"))
NS = "uri:ea.com:eala:asset"
SRC = sys.argv[1]
DST = sys.argv[2]
os.makedirs(DST, exist_ok=True)

# local tag -> which attributes to scale ("_text" means scale element text)
SCALE_XYZ = {"Translation", "Min", "Max", "Center", "Extent", "V"}

def local(tag):
    return tag.rsplit("}", 1)[-1]

def scale_attr(el, name):
    if name in el.attrib:
        el.set(name, repr(float(el.attrib[name]) * S))

def walk(el):
    t = local(el.tag)
    if t in SCALE_XYZ:
        # a positional <V>/<Center>/... carries X/Y/Z; a triangle index <V> carries none -> skipped
        for a in ("X", "Y", "Z"):
            scale_attr(el, a)
    elif t == "BoundingSphere":
        scale_attr(el, "Radius")          # its child <Center> is handled by the walk
    elif t == "Dist":
        if el.text and el.text.strip():
            el.text = repr(float(el.text) * S)
    for c in el:
        walk(c)

ET.register_namespace("", NS)
changed = []
for path in sorted(glob.glob(os.path.join(SRC, "*.xml"))):
    name = os.path.basename(path)
    if name.startswith("Texture.") or name.startswith("W3DContainer."):
        continue  # textures carry no geometry; the container is pure bindings (ids unchanged)
    tree = ET.parse(path)
    walk(tree.getroot())
    out = os.path.join(DST, name)
    tree.write(out, encoding="utf-8", xml_declaration=True)
    changed.append(name)

print(f"scaled {len(changed)} assets x{S} about origin -> {DST}")
for n in changed:
    print("  ", n)
