"""hardpoint.py — resolve where a weapon fire/launch bone must sit on a skinned W3D model.

THE RULE (finding 0055, which cites 0036 — single source of truth, do NOT re-derive):

    A W3DMesh stores every vertex in its POSITION-REFERENCE bone's LOCAL frame — the bone named
    by the vertex's channel-0 ``<BoneInfluences>`` entry (finding 0036). (A sub-object with no
    influences is rigid: its reference is the ``<SubObject BoneIndex=...>`` it hangs off in the
    W3DContainer.) Therefore a NEW fire/launch pivot placed at a mesh FEATURE must be

        * PARENTED to that same position-reference bone, and
        * given a LOCAL ``<Translation>`` equal to the feature vertex's RAW stored coordinate.

    There is NO world<->local conversion and NO subtracting the reference bone's own offset.
    Subtracting it is the exact bug that cost finding 0055 a day: it double-displaces every
    weapon (~26 forward + ~9.5 down for the Strider hull, DUMMY01's own translation).

Because the feature is snapped to a REAL vertex, this holds for ANY reference bone regardless of
its rotation: the stored coordinate is already expressed in that bone's frame, so it IS the child
pivot's local translation. The caller never needs the bone's world matrix (that composition lives,
verified, in the Blender import path and is deliberately not re-derived here — invariant 3).

This module is PURE (stdlib + the shared ``w3x_xml`` reader). It computes the placement and emits
XML text; it never reaches a network, a stream, or the game install. The CLI wrapper does the
surgical hierarchy insert and prints the draw wiring.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

Vec3 = tuple[float, float, float]


def _load_wx():
    """Import the shared art parser (blender/openwrath_import/w3x_xml) — the ONE pivot/mesh/container
    reader (invariant 3). Located relative to this file so the module works from a plain checkout and
    under the CLI alike. It is pure-stdlib and Blender-free, so importing it here pulls in no bpy."""
    repo = Path(__file__).resolve().parents[2]          # modkit/lib -> modkit -> repo root
    p = str(repo / "blender" / "openwrath_import")
    if p not in sys.path:
        sys.path.insert(0, p)
    import w3x_xml as wx
    return wx


# --------------------------------------------------------------------------- #
# Model resolution
# --------------------------------------------------------------------------- #

@dataclass
class LoadedMesh:
    render_name: str            # e.g. "NUSTRIDER_SKN.NBM031"
    path: Path
    geo: object                 # w3x_xml.MeshGeometry
    rigid_bone_index: int       # the SubObject BoneIndex it hangs off (rigid fallback frame)


@dataclass
class Model:
    srcdir: Path
    container: object           # w3x_xml.Container
    container_path: Path
    hierarchy: object           # w3x_xml.Hierarchy
    hierarchy_path: Path
    meshes: list[LoadedMesh]


def find_container(srcdir: Path) -> Path:
    """The single ``W3DContainer.*.xml`` in a mod src dir. Raises if there is not exactly one
    (pass an explicit path to the loader to disambiguate)."""
    cands = sorted(srcdir.glob("W3DContainer.*.xml"))
    if not cands:
        raise FileNotFoundError(f"no W3DContainer.*.xml in {srcdir}")
    if len(cands) > 1:
        names = ", ".join(c.name for c in cands)
        raise ValueError(f"{srcdir} has {len(cands)} W3DContainers ({names}); "
                         f"pass one explicitly with --container")
    return cands[0]


def load_model(srcdir: Path, container_path: Optional[Path] = None) -> Model:
    """Load a mod's model graph from its decompiled src/ XML: the W3DContainer, its W3DHierarchy, and
    every Mesh sub-object that is present on disk. Reuses the shared reader for all parsing."""
    wx = _load_wx()
    srcdir = Path(srcdir)
    cpath = Path(container_path) if container_path else find_container(srcdir)
    container = wx.parse_container(str(cpath))
    if not container.hierarchy:
        raise ValueError(f"{cpath.name} declares no Hierarchy=")
    hpath = srcdir / f"W3DHierarchy.{container.hierarchy}.xml"
    if not hpath.is_file():
        raise FileNotFoundError(f"hierarchy {hpath.name} not found in {srcdir}")
    hierarchy = wx.parse_hierarchy(str(hpath))

    meshes: list[LoadedMesh] = []
    for so in container.sub_objects:
        if so.render_kind != "Mesh" or not so.render_name:
            continue
        mpath = srcdir / f"W3DMesh.{so.render_name}.xml"
        if not mpath.is_file():
            continue
        geo = wx.parse_mesh(str(mpath))
        meshes.append(LoadedMesh(render_name=so.render_name, path=mpath,
                                 geo=geo, rigid_bone_index=so.bone_index))
    if not meshes:
        raise ValueError(f"{cpath.name} references no Mesh sub-object present in {srcdir} "
                         f"(cannot snap a hardpoint without geometry)")
    return Model(srcdir=srcdir, container=container, container_path=cpath,
                 hierarchy=hierarchy, hierarchy_path=hpath, meshes=meshes)


# --------------------------------------------------------------------------- #
# The rule
# --------------------------------------------------------------------------- #

def vertex_ref_bone(mesh: LoadedMesh, v: int) -> tuple[int, str]:
    """The position-reference pivot index for vertex ``v`` of ``mesh`` (finding 0036):

      * the channel-0 ``<BoneInfluences>`` bone when the mesh is skinned, else
      * the container ``<SubObject BoneIndex>`` when the mesh is rigid (no influences).

    Channel 0 is authoritative even when later channels are the inert weight-0 'ghost' channel
    (finding 0025); we read the raw first slot, not ``nonzero_influences``, because it is the
    frame the vertex coordinate is literally stored in."""
    slots = mesh.geo.influences[v] if v < len(mesh.geo.influences) else []
    if slots:
        return slots[0][0], "channel-0 bone influence"
    return mesh.rigid_bone_index, "rigid SubObject BoneIndex"


@dataclass
class Placement:
    name: str
    point: Vec3                 # the requested feature point
    mesh_name: str
    vertex_index: int
    vertex_coord: Vec3          # the snapped vertex's RAW stored coordinate
    snap_distance: float        # |point - vertex_coord|
    parent_index: int           # pivot index to parent the new bone to
    parent_name: str
    ref_via: str
    local_translation: Vec3     # == vertex_coord (THE RULE)


def resolve(model: Model, point: Vec3, name: str,
            mesh_filter: Optional[str] = None) -> Placement:
    """Snap ``point`` to the nearest vertex across the model's meshes (optionally only ``mesh_filter``)
    and return the correct :class:`Placement`. The local translation IS the snapped vertex's raw
    coordinate; the parent IS that vertex's position-reference bone — no coordinate math."""
    best: Optional[tuple[float, LoadedMesh, int, Vec3]] = None
    for m in model.meshes:
        if mesh_filter and m.render_name != mesh_filter and m.render_name.split(".")[-1] != mesh_filter:
            continue
        for i, co in enumerate(m.geo.positions):
            d2 = (co[0] - point[0]) ** 2 + (co[1] - point[1]) ** 2 + (co[2] - point[2]) ** 2
            if best is None or d2 < best[0]:
                best = (d2, m, i, co)
    if best is None:
        raise ValueError(f"no vertices to snap to (mesh_filter={mesh_filter!r} matched nothing)")
    d2, m, vi, co = best
    bone_idx, via = vertex_ref_bone(m, vi)
    if bone_idx < 0 or bone_idx >= len(model.hierarchy.pivots):
        raise ValueError(f"vertex {vi} of {m.render_name} references bone index {bone_idx}, "
                         f"out of range for {len(model.hierarchy.pivots)} pivots")
    parent = model.hierarchy.pivots[bone_idx]
    return Placement(
        name=name, point=tuple(float(x) for x in point), mesh_name=m.render_name,
        vertex_index=vi, vertex_coord=co, snap_distance=d2 ** 0.5,
        parent_index=bone_idx, parent_name=parent.name, ref_via=via,
        local_translation=co,
    )


# --------------------------------------------------------------------------- #
# Emit: the pivot block + the surgical hierarchy insert + the draw wiring
# --------------------------------------------------------------------------- #

# Identity FixupMatrix row-major (M00=M11=M22=1, M33=0 — EA stores a 4x3 in a 4x4; see
# w3x_xml.identity_fixup, the single authority for the default). Attribute ORDER is cosmetic
# (XML attributes are unordered); we emit row-major for readability.
_FIX_KEYS = [f"M{r}{c}" for r in range(4) for c in range(4)]


def _fnum(x: float) -> str:
    """Render a float for stated-tier authoring XML (a NEW attach bone is never byte-compared).
    Integers print without a trailing ``.0`` to match the decompiler's look."""
    f = float(x)
    if f == int(f) and abs(f) < 1e15:
        return str(int(f))
    return repr(f)


def pivot_xml_block(p: Placement, indent: str = "    ") -> str:
    """The ``<Pivot>`` element for the placement — identity Rotation + identity FixupMatrix, matching
    the exact shape a decompiled KW hierarchy carries (verified against the shipped-in-game Strider FX
    bones). ``indent`` is the leading whitespace of a ``<Pivot>`` line in the target file."""
    wx = _load_wx()
    fix = wx.identity_fixup()
    ci = indent + "  "
    t = p.local_translation
    fix_attrs = " ".join(f'{k}="{_fnum(v)}"' for k, v in zip(_FIX_KEYS, fix))
    return (
        f'{indent}<Pivot Name="{p.name}" Parent="{p.parent_index}">\n'
        f'{ci}<Translation X="{_fnum(t[0])}" Y="{_fnum(t[1])}" Z="{_fnum(t[2])}" />\n'
        f'{ci}<Rotation X="0" Y="0" Z="0" W="1" />\n'
        f'{ci}<FixupMatrix {fix_attrs} />\n'
        f'{indent}</Pivot>\n'
    )


def _detect_pivot_indent(text: str) -> str:
    """The leading whitespace of the first ``<Pivot`` line, so an inserted pivot matches the file."""
    for line in text.splitlines():
        s = line.lstrip()
        if s.startswith("<Pivot "):
            return line[: len(line) - len(s)]
    return "    "


def insert_pivot(hierarchy_text: str, p: Placement) -> str:
    """Return ``hierarchy_text`` with the placement's ``<Pivot>`` appended as the LAST pivot (just
    before ``</W3DHierarchy>``). Append-only, so every existing pivot index — and therefore every
    mesh BoneInfluence and container BoneIndex that references one — is untouched (finding 0047's
    reference ripple only bites on insert-in-middle / remove / reorder, never on append). Raises if a
    pivot of the same name already exists (idempotency guard)."""
    if f'Name="{p.name}"' in hierarchy_text:
        raise ValueError(f'a pivot named "{p.name}" already exists in the hierarchy')
    close = "</W3DHierarchy>"
    idx = hierarchy_text.rfind(close)
    if idx == -1:
        raise ValueError("no </W3DHierarchy> close tag found")
    block = pivot_xml_block(p, _detect_pivot_indent(hierarchy_text))
    return hierarchy_text[:idx] + block + hierarchy_text[idx:]


def new_pivot_index(model: Model) -> int:
    """The index the appended pivot will take (== current pivot count)."""
    return len(model.hierarchy.pivots)


def wiring_snippet(name: str, slot: Optional[int], kind: str = "both",
                   slot_type: str = "PRIMARY_WEAPON") -> str:
    """The draw-module lines to add so weapon ``slot`` fires/launches from bone ``name``:
    the ``ExtraPublicBone`` entry (so the bone is addressable) plus the WeaponFireFXBone /
    WeaponLaunchBone pair. ``kind`` is 'fire', 'launch' or 'both'."""
    lines = [f'ExtraPublicBone — add "{name}" to the main ScriptedModelDraw\'s ExtraPublicBone list.']
    if slot is not None:
        if kind in ("fire", "both"):
            lines.append(f'<WeaponFireFXBone WeaponSlotID="{slot}" WeaponSlotType="{slot_type}" BoneName="{name}" />')
        if kind in ("launch", "both"):
            lines.append(f'<WeaponLaunchBone WeaponSlotID="{slot}" WeaponSlotType="{slot_type}" BoneName="{name}" />')
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Audit existing hardpoints
# --------------------------------------------------------------------------- #

@dataclass
class HardpointRow:
    index: int
    name: str
    parent_index: int
    parent_name: str
    translation: Vec3
    geometry_bound: bool        # does any mesh ride this pivot? (False => a pure attach/FX bone)


def list_hardpoints(model: Model) -> list[HardpointRow]:
    """Every pivot, flagged by whether mesh geometry rides it. A pivot NO mesh references is a pure
    attach / fire / FX bone (what a hardpoint is); a referenced one carries hull/part geometry."""
    bound: set[int] = set()
    for m in model.meshes:
        has_infl = any(m.geo.influences)
        if has_infl:
            for slots in m.geo.influences:
                for (b, w) in slots:
                    bound.add(b)
        else:
            bound.add(m.rigid_bone_index)
    rows = []
    for i, piv in enumerate(model.hierarchy.pivots):
        pn = model.hierarchy.pivots[piv.parent].name if 0 <= piv.parent < len(model.hierarchy.pivots) else "-"
        rows.append(HardpointRow(index=i, name=piv.name, parent_index=piv.parent,
                                 parent_name=pn, translation=piv.translation,
                                 geometry_bound=(i in bound)))
    return rows
