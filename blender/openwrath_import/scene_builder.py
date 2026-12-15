"""Scene building: OpenWrath dataclasses -> Blender datablocks.

This is the only module that touches ``bpy``. It translates the parsed geometry /
hierarchy / container (from :mod:`w3x_xml`) into Blender meshes, an armature, and
the mesh↔bone bindings. It performs **no** format/byte logic.

It also exposes :func:`readback_mesh`, which reads a built Blender mesh back into
the same plain-Python shape — the basis of the decidable self-consistency gate
(``tests/test_self_consistency.py``): *XML values == Blender datablock values*.
"""

from __future__ import annotations

from typing import Optional

import bpy
from mathutils import Matrix, Quaternion, Vector

from . import w3x_xml as wx


# --------------------------------------------------------------------------- #
# Lossless authoring stash (the exporter's byte-exact round-trip foundation)
# --------------------------------------------------------------------------- #

# Custom-property keys written onto Blender datablocks. These are ID-properties, so they
# are SAVED INTO THE .blend and survive a save/reload — which is exactly what makes the
# round-trip gate meaningful: the exporter reads the stash back from a freshly-reloaded
# scene (never the decoded XML file), so a green proves Blender itself preserved the
# authoring attributes losslessly (docs/design/blender-integration.md, staging step 3).
STASH_KEY = "openwrath_capture"      # JSON of the verbatim wx.AssetCapture
STASH_TYPE = "openwrath_asset_type"  # "W3DMesh" / "W3DHierarchy" / ...
STASH_ID = "openwrath_asset_id"      # the asset's id attribute
# Import-time fingerprint of a GRAPH datablock's canonical editable state (armature bones /
# collision-box transform / container membership+bindings). Hashed right after the importer
# builds the datablock and stashed beside the capture; the exporter recomputes it from the
# (reloaded) datablock and compares — match ⇒ unmodified (emit verbatim stash, byte-exact),
# differ ⇒ edited (drop to stated, never byte-exact). This gives the graph types the same
# edit-detection discipline meshes already have via compare_mesh_geometry — the honesty rule
# (verification-blind-spots §4: never report a stated tier as byte-exact). It is bit-exact by
# construction: the same function reads the SAME float32 properties at import and at export,
# and a .blend save/reload preserves them exactly, so a clean reload CANNOT read as edited.
STASH_FINGERPRINT = "openwrath_fingerprint"
# When a mesh is imported as part of a full model its vertices are BAKED into model space
# (bind-pose assembly, _assemble); these object props let the exporter reproduce that same
# transform so it can tell "unmodified (assembled)" from a genuine user edit.
ASSEMBLED_KEY = "openwrath_assembled"    # 1 if build_mesh baked bind-pose assembly into verts
BONE_INDEX_KEY = "openwrath_bone_index"  # the sub-object's bone index used for rigid placement
# Stamped on each armature BONE: its W3DHierarchy pivot index. A STABLE id that survives a bone
# rename, so the exporter (scene_reader.readback_hierarchy) can tell a rename / reparent / add /
# remove apart — matching by NAME silently carried a stale pivot for a renamed/deleted bone
# (finding 0040 gap, Phase 2b). Not part of fingerprint_hierarchy (which hashes name/parent/matrix),
# so stamping causes no false 'edited'.
PIVOT_INDEX_KEY = "openwrath_pivot_index"


def stash_capture(idblock, cap) -> None:
    """Write a verbatim asset capture onto a Blender ID datablock (mesh data / armature
    data / object / collection). Pure scene bookkeeping — no byte/format logic; the capture
    was produced by the one XML reader (:mod:`w3x_xml`)."""
    if cap is None:
        return
    idblock[STASH_KEY] = wx.capture_to_json(cap)
    idblock[STASH_TYPE] = cap.asset_type
    idblock[STASH_ID] = cap.asset_id


# --------------------------------------------------------------------------- #
# Graph-type edit-detection fingerprints (hashed at import, re-checked at export)
# --------------------------------------------------------------------------- #

def _fingerprint(parts) -> str:
    """Hash a canonical sequence of floats / ints / strings. Floats are hashed by their exact
    float32 bit pattern (the same basis `scene_reader._f32` uses), so a .blend reload — which
    preserves float32 — reproduces the hash exactly (no false 'edited')."""
    import hashlib
    import struct
    h = hashlib.sha256()
    for p in parts:
        if isinstance(p, bool):
            h.update(b"\x01" if p else b"\x00")
        elif isinstance(p, float):
            h.update(struct.pack("<f", p))
        elif isinstance(p, int):
            h.update(struct.pack("<q", p))
        else:
            h.update(str(p).encode("utf-8"))
        h.update(b"\x1f")  # field separator
    return h.hexdigest()


def armature_object_for(arm_data):
    """The armature OBJECT whose ``.data`` is this armature datablock — the POSE lives on the
    object (``pose.bones[...].matrix`` / ``.matrix_basis``), not on the datablock. OpenWrath imports
    are 1:1 (one object per imported armature); if the data is shared by several objects the first
    is used (a §4 frontier, stated-tier path). Returns None if no object uses this data."""
    for o in bpy.data.objects:
        if o.type == "ARMATURE" and o.data is arm_data:
            return o
    return None


def posed_world(arm_data, bone, obj=None) -> Matrix:
    """A bone's POSED armature-space world matrix (rest · pose) — what the skeleton EDIT currently
    *is*, so a pose BAKES into the exported hierarchy (pose-driven skeleton editing; the single
    authority for the pose→world mapping, invariant 3). Falls back to the rest matrix
    (``matrix_local``) when there is no object/pose bone. At the identity pose ``pose_bone.matrix``
    equals the rest, so an UNPOSED skeleton reads back exactly as before. Pass ``obj`` to avoid the
    per-bone object lookup."""
    if obj is None:
        obj = armature_object_for(arm_data)
    if obj is not None:
        pb = obj.pose.bones.get(bone.name)
        if pb is not None:
            return pb.matrix.copy()
    return bone.matrix_local.copy()


def fingerprint_hierarchy(arm_data) -> str:
    """Canonical state of an armature datablock: each bone's name, parent name, rest matrix
    (``matrix_local``, 16 float32), AND its POSE (``matrix_basis``, 16 float32). A moved / renamed /
    re-parented bone changes it; so does POSING a bone — so a pose is detected as an edit to BAKE
    into the exported hierarchy (pose-driven editing). The pose basis is the identity when unposed,
    so a clean import→save→reload keeps the SAME fingerprint (byte-exact preserved)."""
    parts = []
    obj = armature_object_for(arm_data)
    for b in arm_data.bones:
        parts.append(b.name)
        parts.append(b.parent.name if b.parent else "")
        for row in b.matrix_local:
            parts.extend(float(x) for x in row)
        pb = obj.pose.bones.get(b.name) if obj is not None else None
        basis = pb.matrix_basis if pb is not None else Matrix.Identity(4)
        for row in basis:
            parts.extend(float(x) for x in row)
    return _fingerprint(parts)


def fingerprint_collision_box(empty) -> str:
    """Canonical state of a collision-box empty: its local matrix (``matrix_basis``, 16
    float32) and parent name. A moved/resized empty changes it."""
    parts = [empty.parent.name if empty.parent else ""]
    for row in empty.matrix_basis:
        parts.extend(float(x) for x in row)
    return _fingerprint(parts)


def sub_object_stash(o, key):
    """Read a sub-object's stash value by key. A MESH keeps STASH_ID / STASH_TYPE on its DATA
    (``stash_capture`` writes to the mesh datablock), an EMPTY/collision box on the OBJECT itself;
    the bone index is always on the object. The one place this object-vs-data split is resolved, so
    the container fingerprint and readback read the SAME value (invariant 3)."""
    data = getattr(o, "data", None)
    if data is not None and data.get(key) is not None:
        return data.get(key)
    return o.get(key)


def fingerprint_collection(coll) -> str:
    """Canonical state of a container collection: its membership + per-object binding
    (object name, OpenWrath bone index, stashed asset id), order-independent. Adding/removing
    an object or rebinding a sub-object changes it."""
    items = sorted(
        (o.name, int(o.get(BONE_INDEX_KEY, -1)), str(sub_object_stash(o, STASH_ID) or ""))
        for o in coll.all_objects
    )
    parts = []
    for name, bi, sid in items:
        parts += [name, bi, sid]
    return _fingerprint(parts)


def fingerprint_for(asset_type, idblock):
    """Recompute the fingerprint for a graph datablock by type (``idblock`` is the armature
    DATA / the empty OBJECT / the collection — the same handle the importer hashed). Returns
    None for types without a fingerprint (e.g. W3DMesh, which uses the semantic coupling)."""
    if asset_type == "W3DHierarchy":
        return fingerprint_hierarchy(idblock)
    if asset_type == "W3DCollisionBox":
        return fingerprint_collision_box(idblock)
    if asset_type == "W3DContainer":
        return fingerprint_collection(idblock)
    return None


def stash_fingerprint(idblock, asset_type) -> None:
    """Compute + store the import-time fingerprint for a graph datablock (no-op otherwise)."""
    fp = fingerprint_for(asset_type, idblock)
    if fp is not None:
        idblock[STASH_FINGERPRINT] = fp


# --------------------------------------------------------------------------- #
# Mesh
# --------------------------------------------------------------------------- #

_PLACEHOLDER_MAT = "OpenWrath_Untextured"


def _placeholder_material() -> bpy.types.Material:
    """One shared, neutral mid-grey material for all imported meshes. It does NOT
    attempt to reproduce the game's real textures (v1 has none) — it only makes the
    untextured state unambiguous and gives faces a lit surface instead of flat shading.
    A single shared material keeps the no-material limitation obvious."""
    mat = bpy.data.materials.get(_PLACEHOLDER_MAT)
    if mat is None:
        mat = bpy.data.materials.new(_PLACEHOLDER_MAT)
        mat.diffuse_color = (0.5, 0.5, 0.5, 1.0)
    return mat


def image_material(tex_name: str, image_path: str) -> bpy.types.Material:
    """A node material with ``image_path`` (a decoded DDS) on Base Color, UV-mapped.

    **Blender's native loader decodes the DDS** (``bpy.data.images.load``) — no pixel
    decoder is forked into the add-on (``docs/design/blender-integration.md`` / invariant 3
    at ecosystem scale). The Image Texture node samples the mesh's active UV map (already
    built in :func:`build_mesh`), so the diffuse lands UV-mapped without an explicit UV node.

    Keyed on the *texture asset name* (``OW_<name>``) and ``check_existing`` on the image, so
    meshes sharing a texture (common — a unit's parts all use one atlas) share one material
    and one image datablock instead of re-loading per mesh. This is pure scene assembly over
    an already-decoded DDS; no byte/format logic."""
    matname = f"OW_{tex_name}"
    existing = bpy.data.materials.get(matname)
    if existing is not None and existing.use_nodes:
        return existing

    mat = bpy.data.materials.new(matname)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    if bsdf is None:
        bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)

    img = bpy.data.images.load(image_path, check_existing=True)
    tex_node = nt.nodes.new("ShaderNodeTexImage")
    tex_node.image = img
    tex_node.label = tex_name
    tex_node.location = (-400.0, 300.0)
    if bsdf is not None:
        nt.links.new(tex_node.outputs["Color"], bsdf.inputs["Base Color"])
    return mat


def _bone_name_for(bone_id: int, bone_names: Optional[dict[int, str]]) -> str:
    if bone_names and bone_id in bone_names:
        return bone_names[bone_id]
    return f"bone_{bone_id}"


def bone_name_map(hier: wx.Hierarchy) -> dict[int, str]:
    """Deterministic ``{pivot_index: unique_bone_name}`` from a hierarchy — the names the
    armature's bones (and therefore the meshes' vertex groups) get. Collisions on the raw
    pivot name are disambiguated with a ``.NNN`` suffix. The ONE source of this mapping, so
    the exporter can invert it (vertex-group name → bone id) exactly as the importer built it."""
    names: dict[int, str] = {}
    used: set[str] = set()
    for i, p in enumerate(hier.pivots):
        base = p.name or f"pivot_{i}"
        name = base
        n = 1
        while name in used:
            name = f"{base}.{n:03d}"
            n += 1
        used.add(name)
        names[i] = name
    return names


class PivotPlan:
    """The plan for the EXPORTED pivot order — the single authority (invariant 3) that lets a
    STRUCTURAL skeleton edit (add / remove / reorder a bone) ripple consistently into every
    reference. The skeleton readback, the container ``BoneIndex`` remap, and the skin bone-id remap
    all consult ONE plan, so they cannot drift into an inconsistent graph.

    Fields:
      * ``ordered``      — live ``Bone``s in new-index order (parent strictly before child);
      * ``name_to_new``  — live bone name → its new pivot index;
      * ``old_to_new``   — original ``PIVOT_INDEX_KEY`` stamp → new index (stamped bones only);
      * ``removed``      — original stamps with no live bone (a reference to one is refused);
      * ``added``        — names of live bones with no stamp (new pivots, no inbound references yet);
      * ``changed``      — the exported order differs from the original (identity) stash order.
    """
    __slots__ = ("ordered", "name_to_new", "old_to_new", "removed", "added", "changed", "renumbered")

    def __init__(self, ordered, name_to_new, old_to_new, removed, added):
        self.ordered = ordered
        self.name_to_new = name_to_new
        self.old_to_new = old_to_new
        self.removed = removed
        self.added = added
        # changed: ANY structural diff (drives the skeleton's own stated tier, incl. a pure add).
        self.changed = bool(removed) or bool(added) or any(o != n for o, n in old_to_new.items())
        # renumbered: an EXISTING pivot's index moved or was removed — i.e. a reference by index
        # (container BoneIndex / skin bone id) must be remapped. A pure leaf ADD does NOT renumber
        # existing pivots (the new bone appends last), so a referencing datablock stays byte-exact.
        self.renumbered = bool(removed) or any(o != n for o, n in old_to_new.items())


def plan_pivot_order(arm_data, stash_count: int) -> "PivotPlan":
    """Topologically order the LIVE armature bones (parent strictly before child — W3D's rule) and
    assign new pivot indices. A STABLE sort keyed on (original stamp, name) reproduces an unchanged
    skeleton's original order EXACTLY (so a no-op export stays byte-exact) and places an ADDED bone
    (no stamp → +inf) right after its stamped siblings. ``stash_count`` is the original pivot count
    (so a removed highest-index bone is still detected). Blender forbids a bone cycle, so a valid
    topological order always exists."""
    bones = list(arm_data.bones)
    stamp: dict[str, int] = {}
    added: list[str] = []
    for b in bones:
        raw = b.get(PIVOT_INDEX_KEY)
        if raw is None:
            added.append(b.name)
        else:
            stamp[b.name] = int(raw)

    emitted: set[str] = set()
    ordered = []
    remaining = list(bones)
    while remaining:
        avail = [b for b in remaining if (b.parent is None or b.parent.name in emitted)]
        if not avail:
            break  # only if a cycle (impossible in Blender); leftover appended defensively below
        avail.sort(key=lambda b: (stamp.get(b.name, float("inf")), b.name))
        b = avail[0]
        ordered.append(b)
        emitted.add(b.name)
        remaining.remove(b)
    ordered.extend(remaining)

    name_to_new = {b.name: i for i, b in enumerate(ordered)}
    old_to_new: dict[int, int] = {}
    present: set[int] = set()
    for i, b in enumerate(ordered):
        s = stamp.get(b.name)
        if s is not None:
            old_to_new[s] = i
            present.add(s)
    removed = set(range(stash_count)) - present
    return PivotPlan(ordered, name_to_new, old_to_new, removed, added)


def reference_bone(mesh: wx.MeshGeometry, vi: int, default: int) -> int:
    """The bone a skinned vertex's position is stored RELATIVE TO: its CHANNEL-0 influence
    (the first ``<BoneInfluences>`` slot), regardless of weight.

    A W3D skinned vertex position is authored in ONE bone's local frame — slot 0 — and the
    influence weights drive *deformation* away from the bind pose, not the bind position.
    So at the bind pose the vertex sits rigidly at ``worlds[channel0] @ v`` and does NOT
    move with the weights.

    This is NOT the max-weight bone. On the Redeemer, leg-1 foot vertices like
    ``[(87, 0.0), (88, 1.0)]`` store their position in slot-0 bone **87** (weight 0 — the
    deform happens via bone 88), so the max-weight rule placed them in bone 88's frame and
    tore the 87↔88 seam (11.96u) while the symmetric legs 2–4 stayed clean (5.31u). Reading
    the position from channel 0 drops that seam to 4.89u and restores 4-fold symmetry — the
    decidable proof the model was authored symmetric. (Verified: worst parent-child foot
    seam symmetric across all four legs; see tests. Falls back to ``default`` when unbound.)
    """
    infl = mesh.influences[vi]
    if infl:
        return infl[0][0]
    return default


def _assemble(mesh: wx.MeshGeometry, worlds: list, bone_index: int):
    """Transform decoded geometry from its authored (bone-local) space into MODEL space
    using the skeleton's bind pose. Returns (positions, normals) model-space lists.

    A W3D sub-mesh's vertices are NOT in model space — they are authored relative to a
    bone, and the engine assembles them with the bind pose:
      * RIGID  (no influences): v_model = worlds[bone_index] @ v.
      * SKINNED: v_model = worlds[channel-0 bone] @ v — the vertex's position-reference
        (slot-0) bone, placed rigidly. Reduces to the rigid case at one influence.

    Why not linear-blend skinning (Σ w_b worlds[b] @ v), and why channel-0 not max-weight?
    The stored vertex lives in ONE bone's local frame (slot 0). Blending it through *other*
    bones' matrices — or placing it by the max-weight bone when that differs from slot 0 —
    moves it out of its authored frame and tears shared edges at bone seams (the Redeemer
    foot-prong tears). At the BIND pose the weights do not move a vertex, so the rigid
    channel-0 placement is exact and seams stay continuous. (Live skeletal deformation,
    where the weights matter, is a later tier; v1 is the static bind pose.) This is scene
    assembly (bind-pose application), not format/byte logic — decode stays in the CLI.
    """
    def wm(b):
        return worlds[b] if 0 <= b < len(worlds) else None

    skinned = any(mesh.influences)
    positions, normals = [], ([] if mesh.normals else None)
    for vi in range(mesh.vertex_count):
        p = Vector(mesh.positions[vi])
        n = Vector(mesh.normals[vi]) if mesh.normals else None
        b = reference_bone(mesh, vi, bone_index) if skinned else bone_index
        m = wm(b)
        positions.append((m @ p) if m is not None else p)
        if n is not None:
            normals.append((m.to_3x3() @ n).normalized() if m is not None else n)
    return positions, normals


def _disassemble(mesh: wx.MeshGeometry, worlds: list, bone_index: int):
    """Inverse of :func:`_assemble`: transform MODEL-space geometry back into the sub-object's
    authored (bone-local) frame — the exact frame W3DMesh stores vertices in. Returns
    (positions, normals) bone-local lists.

    This mirrors :func:`_assemble` term-for-term — same rigid-vs-skinned rule, same per-vertex
    bone via :func:`reference_bone` — applying each placement matrix's INVERSE instead of the
    matrix:
      * RIGID  (no influences): v = worlds[bone_index]^-1 @ v_model.
      * SKINNED: v = worlds[channel-0 bone]^-1 @ v_model — the same slot-0 reference bone the
        importer placed the vertex by, so the inverse is exact even when that bone is off-root
        (a real offset/rotation) and even when slot 0 is a weight-0 "ghost" (the Redeemer foot).
    Normals use the inverse's 3x3 (rotation), mirroring _assemble's ``m.to_3x3() @ n``, so the
    normals land in the SAME frame as the positions. The ONE placement model is
    _assemble/reference_bone (invariant 3); this is its algebraic inverse, not a second model.

    Finding 0036: the edited-export path previously wrote the raw assembled (model-space) verts
    as <Vertices>, so the engine applied the bone transform a SECOND time → parts displaced /
    skins exploded. This undoes the assembly so edited verts land in the stored bone-local frame.
    """
    def wm(b):
        return worlds[b] if 0 <= b < len(worlds) else None

    skinned = any(mesh.influences)
    positions, normals = [], ([] if mesh.normals else None)
    for vi in range(mesh.vertex_count):
        p = Vector(mesh.positions[vi])
        n = Vector(mesh.normals[vi]) if mesh.normals else None
        b = reference_bone(mesh, vi, bone_index) if skinned else bone_index
        m = wm(b)
        inv = m.inverted() if m is not None else None
        positions.append((inv @ p) if inv is not None else p)
        if n is not None:
            normals.append((inv.to_3x3() @ n).normalized() if inv is not None else n)
    return positions, normals


def build_mesh(mesh: wx.MeshGeometry,
               collection: Optional[bpy.types.Collection] = None,
               bone_names: Optional[dict[int, str]] = None,
               worlds: Optional[list] = None,
               bone_index: int = 0,
               material: Optional[bpy.types.Material] = None,
               capture=None) -> bpy.types.Object:
    """Build a Blender object from decoded geometry. Returns the object (unlinked
    scene-side if ``collection`` is None — caller links it).

    When ``worlds`` (pivot bind matrices) is supplied, geometry is assembled into MODEL
    space via :func:`_assemble` (rigid → its bone; skinned → blended) so the sub-objects
    form the whole model. Without it (single-asset import / the geometry gate) positions
    stay exactly as decoded — bit-exact to the XML.

    ``material`` (e.g. from :func:`image_material`) is applied when given; otherwise the
    shared grey placeholder is used — the honest fallback for an OnDemand/unresolved slot.

    ``capture`` (a :class:`w3x_xml.AssetCapture` of this W3DMesh) is stashed on the mesh
    datablock so the exporter can re-emit it byte-exact after a .blend save/reload."""
    if worlds is not None:
        positions, normals = _assemble(mesh, worlds, bone_index)
    else:
        positions, normals = mesh.positions, mesh.normals

    me = bpy.data.meshes.new(mesh.name)
    me.from_pydata([list(p) for p in positions], [], [list(t) for t in mesh.triangles])
    me.update()

    # Stash the verbatim authoring capture on the mesh datablock (survives .blend reload).
    stash_capture(me, capture)

    # --- UVs (ALL channels; feed Y straight — the decoder already undid the V-flip) ---
    # W3DMesh may carry >1 TexCoords set (schema maxOccurs=unbounded); build one Blender UV
    # layer per channel so a multi-UV mesh round-trips (the exporter re-reads every layer in
    # readback_mesh_split). The first layer keeps the name "UVMap" (the active/base-colour layer
    # the self-consistency gate + materials sample); extra layers are "UVMap.NNN".
    for ci, chan in enumerate(mesh.uv_channels):
        uvl = me.uv_layers.new(name="UVMap" if ci == 0 else f"UVMap.{ci:03d}")
        for loop in me.loops:
            uvl.data[loop.index].uv = chan[loop.vertex_index]

    # --- vertex colours (per-vertex POINT domain) ---
    if mesh.colors:
        col = me.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="POINT")
        for v, rgba in enumerate(mesh.colors):
            col.data[v].color = rgba

    # --- custom split normals (Blender normalises these) ---
    if normals:
        me.normals_split_custom_set_from_vertices([Vector(n) for n in normals])

    # --- material: the real diffuse image when resolved, else the grey placeholder ---
    me.materials.append(material or _placeholder_material())

    me.update()
    obj = bpy.data.objects.new(mesh.name, me)

    # Record whether geometry was baked into model space, so the exporter's coupling check
    # can reproduce the same assembly and still recognise an UNMODIFIED mesh (vs a user edit).
    if worlds is not None:
        obj[ASSEMBLED_KEY] = 1
        obj[BONE_INDEX_KEY] = int(bone_index)

    # --- bone influences -> vertex groups (named to match armature bones) ---
    if any(mesh.influences):
        groups: dict[int, bpy.types.VertexGroup] = {}
        for v in range(mesh.vertex_count):
            for bone, weight in mesh.nonzero_influences(v).items():
                g = groups.get(bone)
                if g is None:
                    g = obj.vertex_groups.new(name=_bone_name_for(bone, bone_names))
                    groups[bone] = g
                g.add([v], weight, "REPLACE")

    (collection or bpy.context.scene.collection).objects.link(obj)
    return obj


def _corner_normals_accessor(obj: bpy.types.Object):
    """Blender's per-corner custom-normal accessor (``mesh.corner_normals``), or ``None`` when
    the accessor is genuinely absent (a Blender older than 4.1 — a real, labelled degrade so the
    caller omits the schema-OPTIONAL <Normals> channel).

    Honest failure (finding 0033): the old code swallowed BOTH ``AttributeError`` and
    ``RuntimeError`` into "no normals", so a mesh whose corner normals could not be read was
    exported silently without saying so. We distinguish them:
      * ``AttributeError`` — accessor absent (pre-4.1): return ``None`` (labelled degrade).
      * ``RuntimeError`` — the accessor exists but the mesh state won't yield normals (e.g. the
        object is still in Edit Mode): raise a clear, named error so the user fixes the state
        instead of shipping a lit-wrong mesh — NEVER silently dropped.
    The ONE place both readbacks acquire corner normals (invariant 3 — no re-derivation)."""
    try:
        return obj.data.corner_normals  # Blender 4.1+/5.x
    except AttributeError:
        return None                     # accessor absent (pre-4.1) — labelled degrade
    except RuntimeError as e:           # present but unreadable in this state — never swallow it
        raise RuntimeError(
            f"mesh '{obj.name}': corner normals are unavailable in the current mesh state "
            f"({e}). Switch the object to Object Mode before exporting."
        ) from e


def readback_mesh(obj: bpy.types.Object) -> dict:
    """Read a built mesh back into plain Python, for the self-consistency gate.

    Returns per-vertex positions / normals / uvs / colors / influences and the
    triangle list, exactly as the importer represented them in Blender.

    This is the PER-VERTEX readback: per-corner attributes (normals, UVs) are collapsed to one
    value per Blender vertex. It is the basis of the byte-exact *edit-detection* coupling
    (:func:`scene_reader.compare_mesh_geometry`), which compares index-aligned against the stash,
    so it must stay one-entry-per-Blender-vertex. The EDITED reconstruction instead uses
    :func:`readback_mesh_split`, which preserves per-corner seams (finding 0037).
    """
    me = obj.data
    positions = [tuple(v.co) for v in me.vertices]

    # normals: per-corner custom normals, collapsed to per-vertex (all corners of a
    # vertex share its custom normal). A vertex not referenced by any face has no
    # corner and therefore no stored custom normal — its entry stays None. We keep
    # those Nones in the list (rather than discarding the whole readback) so the gate
    # can compare only the vertices that actually carry a normal and report the rest
    # honestly.
    normals = None
    cn = _corner_normals_accessor(obj)
    if cn is not None:
        per_vertex = [None] * len(me.vertices)
        for loop in me.loops:
            per_vertex[loop.vertex_index] = tuple(cn[loop.index].vector)
        normals = per_vertex

    uvs = None
    if me.uv_layers:
        uvl = me.uv_layers[0]
        per_vertex = [None] * len(me.vertices)
        for loop in me.loops:
            per_vertex[loop.vertex_index] = tuple(uvl.data[loop.index].uv)
        uvs = per_vertex

    colors = None
    if me.color_attributes:
        ca = me.color_attributes[0]
        colors = [tuple(ca.data[v].color) for v in range(len(me.vertices))]

    # influences: vertex group index -> name; gather per vertex {name: weight}
    gname = {g.index: g.name for g in obj.vertex_groups}
    influences = []
    for v in me.vertices:
        influences.append({gname[ge.group]: ge.weight for ge in v.groups})

    # Triangles: W3DMesh is a triangle-only format, but a user may leave quads / n-gons in an
    # edited mesh. The old code kept ONLY faces that already had exactly 3 vertices and silently
    # DROPPED every quad/n-gon — a mesh edited without triangulating exported with missing faces
    # (finding 0033). Read Blender's own loop-triangulation instead, which fans every polygon
    # (incl. quads/n-gons) into triangles non-destructively, so no authored face is lost. For a
    # mesh that is already all-triangles this yields exactly the original faces.
    me.calc_loop_triangles()
    triangles = [tuple(int(v) for v in lt.vertices) for lt in me.loop_triangles]

    return {
        "vertex_count": len(me.vertices),
        "positions": positions,
        "normals": normals,
        "uvs": uvs,
        "colors": colors,
        "influences": influences,   # per vertex: {group_name: weight}
        "triangles": triangles,
    }


def readback_mesh_split(obj: bpy.types.Object) -> dict:
    """Readback for the EDITED (stated) path: SPLIT vertices at per-corner attribute
    discontinuities — one output vertex per unique ``(source_vertex, uv, colour)`` tuple seen
    across the face-corners — and remap the triangles to the split set (finding 0037).

    Why this and not :func:`readback_mesh`'s per-vertex collapse: Blender stores a UV **seam** as a
    SINGLE vertex carrying *different* UVs on its different face-corners (loops). W3D — like every
    GPU vertex format — stores a seam by **duplicating the vertex** (one copy per distinct UV). The
    per-vertex collapse keeps only one UV per seam vertex (last-corner-wins), tearing the seam → the
    texture stretches in-game (worst on tiling regions like the extruded Redeemer spine).
    Re-splitting here reproduces the format's own seam representation. The byte-exact path is
    unaffected (it emits the already-split stash); only this reconstruction must re-split.

    **Split key = UV and colour — NOT normal.** Those are the per-corner attributes Blender stores
    LOSSLESSLY, exactly as authored (a UV/colour seam is an exact per-loop value difference). Corner
    NORMALS are deliberately excluded from the key: Blender recomputes ``corner_normals`` with
    sub-float noise (~1e-4) that differs corner-to-corner even on a perfectly SMOOTH vertex, so
    splitting on the exact normal tuple would spuriously duplicate every vertex (a plain cube: 8 ->
    36) with no real seam — bloating the mesh and breaking the index alignment the 0035/0036 gates
    rely on. Instead each split copy simply CARRIES the normal of its first face-corner (the same
    per-vertex normal handling the proven byte-exact-detection readback uses); this keeps normals
    correct for the common case without inventing an arbitrary noise threshold.

    **Multiple UV channels.** The split key spans EVERY ``me.uv_layers`` layer (not just layer 0),
    so a seam in a *secondary* UV set also duplicates the vertex, and ``uv_channels`` returns one
    per-split-vertex list per layer — the exporter emits one ``<TexCoords>`` per channel. ``uvs``
    (channel 0 only) is kept for the per-vertex callers that predate multi-channel support.

    Returns the same per-vertex shape as :func:`readback_mesh`, but indexed by SPLIT vertex, plus:
      * ``source_index`` — split vertex -> original Blender vertex index. Positions and bone
        influences are carried from the SOURCE vertex (a split changes only the per-corner
        UV/normal/colour, never the position or the skin weights), so the 0035 bone-id mapping and
        the 0036 bone-local re-framing still key off the source vertex's bone/reference per split
        vertex.
      * ``blender_vertex_count`` — ``len(me.vertices)`` (the pre-split count), for the caller's
        original-stash alignment check.

    Ordering: split vertices are emitted in SOURCE-vertex-index order, then by first-encountered
    corner tuple within each source vertex, with every vertex contributing at least one entry
    (unreferenced vertices included, position only). So a mesh with NO per-corner discontinuities
    — exactly what the importer builds, since it assigns one UV/normal per vertex to every loop —
    yields one split vertex per source vertex with ``id == source index``: the seamless/unedited
    case is byte-for-byte the old per-vertex layout, and the 0035/0036 gates keep their alignment.
    Pure scene readback — no format/byte logic."""
    me = obj.data
    me.calc_loop_triangles()

    # ALL UV layers (a W3DMesh may carry >1 TexCoords set; the importer builds one layer per
    # channel). The split key spans EVERY layer so a seam in any channel duplicates the vertex,
    # and the exporter re-emits one <TexCoords> per layer (finding: multi-UV channels preserved).
    uvls = list(me.uv_layers)
    cn = _corner_normals_accessor(obj)
    # Colours are POINT (per-vertex — the importer's domain) or CORNER (per-loop) domain; read
    # per-corner only in the CORNER case so a user-authored corner-colour seam also splits.
    ca = me.color_attributes[0] if me.color_attributes else None
    color_is_corner = ca is not None and ca.domain == "CORNER"

    def corner_uvs(li):
        """Per-layer (u, v) tuple for one loop — the full multi-channel UV key / value."""
        return tuple(tuple(uvl.data[li].uv) for uvl in uvls) if uvls else None

    def corner_normal(li):
        return tuple(cn[li].vector) if cn is not None else None

    def corner_color(li, vi):
        if ca is None:
            return None
        return tuple(ca.data[li if color_is_corner else vi].color)

    # Group each source vertex's loops so ids are assigned in vertex-index order (the no-seam
    # case then reproduces the old 1:1 layout — see the ordering note above).
    loops_by_vertex: list[list[int]] = [[] for _ in range(len(me.vertices))]
    for lt in me.loop_triangles:
        for li, vi in zip(lt.loops, lt.vertices):
            loops_by_vertex[vi].append(li)

    key_to_new: dict = {}
    source_index: list[int] = []
    positions: list = []
    # One output list per UV layer (channel-aligned to me.uv_layers), each a per-split-vertex (u,v).
    uv_channels_out: list[list] = [[] for _ in uvls] if uvls else []
    normals_out = [] if cn is not None else None
    colors_out = [] if ca is not None else None

    def emit(vi, uvk, col, nrm):
        """Register a split vertex for the (source vertex, multi-UV, colour) key; the NORMAL is not
        part of the key — the first corner to create this split sets its carried normal."""
        key = (vi, uvk, col)
        nv = key_to_new.get(key)
        if nv is None:
            nv = len(source_index)
            key_to_new[key] = nv
            source_index.append(vi)
            positions.append(tuple(me.vertices[vi].co))
            for ci in range(len(uv_channels_out)):
                uv_channels_out[ci].append(uvk[ci] if uvk is not None else None)
            if colors_out is not None:
                colors_out.append(col)
            if normals_out is not None:
                normals_out.append(nrm)
        return nv

    for vi in range(len(me.vertices)):
        lis = loops_by_vertex[vi]
        if not lis:
            # Unreferenced vertex (no face-corner): keep it (position only), matching the old
            # readback's inclusion of every vertex and preserving index alignment.
            emit(vi, None, None, None)
            continue
        for li in lis:
            emit(vi, corner_uvs(li), corner_color(li, vi), corner_normal(li))

    triangles: list = []
    for lt in me.loop_triangles:
        tri = []
        for li, vi in zip(lt.loops, lt.vertices):
            tri.append(key_to_new[(vi, corner_uvs(li), corner_color(li, vi))])
        triangles.append(tuple(tri))

    # Bone influences per SOURCE vertex (group name -> weight), then carried onto each split copy.
    gname = {g.index: g.name for g in obj.vertex_groups}
    src_infl = [{gname[ge.group]: ge.weight for ge in v.groups} for v in me.vertices]
    influences = [src_infl[src] for src in source_index]

    return {
        "vertex_count": len(source_index),
        "blender_vertex_count": len(me.vertices),
        "source_index": source_index,
        "positions": positions,
        "normals": normals_out,
        # uv_channels: one list per UV layer (channel-aligned); uvs: channel 0 only, kept for
        # the per-vertex callers (the UV-seam gate) that predate multi-channel support.
        "uv_channels": uv_channels_out,
        "uvs": uv_channels_out[0] if uv_channels_out else None,
        "colors": colors_out,
        "influences": influences,   # per split vertex: {group_name: weight}
        "triangles": triangles,
    }


# --------------------------------------------------------------------------- #
# Armature (W3DHierarchy)
# --------------------------------------------------------------------------- #

_BONE_LEN = 0.05  # display length for leaf/standalone bones (viewer cosmetics only)


def _pivot_world_matrices(hier: wx.Hierarchy) -> list[Matrix]:
    """Accumulate each pivot's local (translation, rotation) into world matrices.
    Pivots are stored parent-before-child (parent index < own index), so a single
    forward pass suffices."""
    world: list[Matrix] = []
    for i, p in enumerate(hier.pivots):
        x, y, z, w = p.rotation
        local = Matrix.Translation(Vector(p.translation)) @ Quaternion((w, x, y, z)).to_matrix().to_4x4()
        if p.parent < 0 or p.parent >= i:
            world.append(local)
        else:
            world.append(world[p.parent] @ local)
    return world


def build_armature(hier: wx.Hierarchy,
                   collection: Optional[bpy.types.Collection] = None,
                   capture=None
                   ) -> tuple[bpy.types.Object, dict[int, str], list[Matrix]]:
    """Build an armature from the hierarchy. Returns (object, {pivot_index: bone_name},
    pivot_world_matrices).

    Bone names are the pivot names (deduped on collision) so mesh vertex groups
    and the Armature modifier bind by name. The pivot world matrices are returned
    (not discarded) because a RIGID sub-object's geometry is authored in its bone's
    local space and must be drawn at that bone's WORLD matrix — the binder needs
    them to place rigid parts (otherwise every rigid part scatters to its bone tail).
    """
    arm = bpy.data.armatures.new(hier.name)
    obj = bpy.data.objects.new(hier.name, arm)
    (collection or bpy.context.scene.collection).objects.link(obj)
    stash_capture(arm, capture)  # W3DHierarchy capture on the armature datablock

    worlds = _pivot_world_matrices(hier)

    bone_names = bone_name_map(hier)

    prev_active = bpy.context.view_layer.objects.active
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode="EDIT")
    try:
        ebs = arm.edit_bones
        created = []
        for i, p in enumerate(hier.pivots):
            eb = ebs.new(bone_names[i])
            head = worlds[i].translation
            # Orient the bone along its own local Y so rotation is visible and give it a
            # non-zero display length (_BONE_LEN). This sets head + length; the FULL
            # orientation (including the twist/roll about Y) is applied next.
            direction = worlds[i].to_3x3() @ Vector((0.0, 1.0, 0.0))
            if direction.length < 1e-8:
                direction = Vector((0.0, 1.0, 0.0))
            eb.head = head
            eb.tail = head + direction.normalized() * _BONE_LEN
            # Carry the pivot's FULL rest rotation onto the bone (finding 0040). A Blender bone
            # stored by head/tail alone keeps only its Y direction; the twist about that Y axis
            # is the bone ROLL, which defaults to 0 — so a pivot rotation with a Y-twist component
            # (e.g. a pure rotation about Y, a compound rotation) was SILENTLY DROPPED on import
            # and unrecoverable on readback (measured: a 90-deg-about-Y pivot read back as identity;
            # a compound rotation lost 65.8 deg). Setting ``eb.matrix`` to the pivot's world
            # rotation makes ``bone.matrix_local == worlds[i]`` (full rotation, head preserved,
            # display length preserved by the setter), so the inverse readback recovers the exact
            # (translation, rotation) per pivot — the no-op skeleton round-trip is now faithful to
            # float32 (verification-blind-spots §4: the one decidable anchor on this frontier).
            # worlds[i] is translation+rotation only (hierarchy pivots carry no scale), so its 3x3
            # is an orthonormal rotation — a valid bone orientation, not a shear.
            rest = worlds[i].to_3x3().to_4x4()
            rest.translation = head
            eb.matrix = rest
            created.append(eb)
        for i, p in enumerate(hier.pivots):
            if 0 <= p.parent < len(created):
                created[i].parent = created[p.parent]
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")
        bpy.context.view_layer.objects.active = prev_active

    # Stamp each bone with its pivot INDEX — a stable id that survives a bone rename, so the
    # exporter can detect add/remove/reparent instead of matching by name and silently carrying a
    # stale pivot for a renamed/deleted bone (finding 0040 gap, Phase 2b). An ID-property on the
    # Bone, so it survives a .blend save/reload; not hashed by fingerprint_hierarchy (no false edit).
    for i in range(len(hier.pivots)):
        b = arm.bones.get(bone_names[i])
        if b is not None:
            b[PIVOT_INDEX_KEY] = i

    # Fingerprint the rest skeleton now (bones are populated once edit mode exits), so the
    # exporter can tell an unmodified reload (byte-exact) from an edited armature (stated).
    if capture is not None:
        stash_fingerprint(arm, "W3DHierarchy")

    return obj, bone_names, worlds


# --------------------------------------------------------------------------- #
# Container (HLod) — ties meshes to the armature
# --------------------------------------------------------------------------- #

def _bone_parent_rigid(mesh_obj: bpy.types.Object,
                       arm_obj: bpy.types.Object,
                       bone_name: str) -> bool:
    """Make a RIGID sub-object rigidly FOLLOW one bone via Blender bone-parenting — no vertex
    group, no modifier, so the exporter's readback (which keys skin off vertex groups) is left
    completely untouched (a rigid mesh stays rigid on export; finding 0036). Returns True on
    success, False (object-parent only) if the bone can't be resolved — an honest degrade.

    Blender parents a bone-parented child to the bone's **tail** in the armature's space, so the
    naive parent would make the part jump. ``matrix_parent_inverse`` cancels the rest bone-tail
    transform so the object stays exactly where :func:`_assemble` baked it (model space) at the
    rest pose. When the bone is **posed**, the tail translation cancels in the pose delta
    (``posed_tail @ rest_tail⁻¹ == posed_head @ rest_head⁻¹``), so the part follows its bone by
    the exact rigid delta — the rigid analogue of the skinned Armature-modifier deform. Pure scene
    assembly (bind-pose placement), no format/byte logic — mirrors :func:`build_collision_box`'s
    bone placement (invariant 3: one placement idea)."""
    bone = arm_obj.data.bones.get(bone_name)
    if bone is None:
        return False
    world = mesh_obj.matrix_world.copy()
    mesh_obj.parent = arm_obj
    mesh_obj.parent_type = "BONE"
    mesh_obj.parent_bone = bone_name
    # bone.matrix_local == the pivot's rest world matrix (head origin, finding 0040); the bone-parent
    # origin is the TAIL, i.e. + bone.length along the bone's own local Y.
    tail = bone.matrix_local @ Matrix.Translation(Vector((0.0, bone.length, 0.0)))
    mesh_obj.matrix_parent_inverse = (arm_obj.matrix_world @ tail).inverted() @ world
    mesh_obj.matrix_basis = Matrix.Identity(4)
    return True


def bind_mesh_to_armature(mesh_obj: bpy.types.Object,
                          arm_obj: bpy.types.Object,
                          sub: wx.SubObject,
                          bone_names: dict[int, str],
                          worlds: Optional[list[Matrix]] = None) -> None:
    """Bind an already-assembled mesh to the armature so it **follows the skeleton** when the
    bones are posed — the live mesh↔skeleton coupling (finding 0044, Phase 2a). The geometry is
    baked into MODEL space at build time (:func:`_assemble`) and the rest pose equals the bind
    pose, so this binding is identity at rest (the bind pose is unchanged — the byte-exact export
    path, which reads the unevaluated ``obj.data``, is not touched by a modifier or a bone parent)
    and only moves vertices once a bone is actually posed.

    Two kinds, each the correct Blender idiom for its case:

    * **Skinned** (the importer gave it bone-named vertex groups): an **Armature modifier** bound by
      vertex group. Blender normalises the per-vertex weights, so at the rest pose every bone term
      is identity → the mesh sits exactly at its baked bind pose; posing a bone deforms it by
      standard linear-blend skinning. This is a faithful **visualisation** of the skin, not the
      engine's exact deform (that is Phase 3, human-eyes, no byte oracle) — stated honestly.
    * **Rigid** (no influences → no vertex groups): bone-parented to its single sub-object bone via
      :func:`_bone_parent_rigid`, so it follows that bone rigidly without any vertex group (leaving
      the exporter's skin readback untouched).

    The mesh object is OBJECT-parented to the armature for scene tidiness in the skinned case; the
    rigid case uses a BONE parent instead (which implies the object parent)."""
    if mesh_obj.vertex_groups:
        # Skinned: real armature deform through the bone-named groups the importer already built.
        mesh_obj.parent = arm_obj
        mod = mesh_obj.modifiers.new(name="OpenWrath Armature", type="ARMATURE")
        mod.object = arm_obj
        mod.use_vertex_groups = True
        mod.use_bone_envelopes = False
        return
    # Rigid: follow the single sub-object bone by bone-parenting (no groups → export untouched).
    bone_name = bone_names.get(sub.bone_index)
    if not (bone_name and _bone_parent_rigid(mesh_obj, arm_obj, bone_name)):
        mesh_obj.parent = arm_obj  # honest degrade: at least keep the scene parent


def build_collision_box(sub: wx.SubObject,
                        box: Optional[wx.CollisionBox] = None,
                        arm_obj: Optional[bpy.types.Object] = None,
                        worlds: Optional[list[Matrix]] = None,
                        collection: Optional[bpy.types.Collection] = None,
                        capture=None
                        ) -> bpy.types.Object:
    """Collision boxes are not render geometry — represent as a wire CUBE empty, kept
    clearly separate from imported meshes.

    When the referenced ``W3DCollisionBox`` asset is resolved (``box``), the empty is
    sized to its real half-extents and positioned at its centre, placed at the same
    bone world matrix as a rigid sub-object (``worlds[sub.bone_index]``) — so the box
    sits on the model instead of being a unit cube at the origin. Blender's CUBE empty
    draws edges at ±``empty_display_size`` per axis; with size 1 and object scale set to
    the half-extent, the wireframe spans ±extent exactly.
    """
    empty = bpy.data.objects.new(f"COLLISION_{sub.render_name or sub.sub_object_id}", None)
    empty.empty_display_type = "CUBE"
    empty.empty_display_size = 1.0
    (collection or bpy.context.scene.collection).objects.link(empty)
    stash_capture(empty, capture)  # W3DCollisionBox capture on the empty object
    if arm_obj is not None:
        empty.parent = arm_obj
    if box is not None:
        world = Matrix.Identity(4)
        if worlds is not None and 0 <= sub.bone_index < len(worlds):
            world = worlds[sub.bone_index]
        # centre is in the bone's local space; place, then scale to the half-extents.
        empty.matrix_world = world @ Matrix.Translation(Vector(box.center))
        empty.scale = Vector(box.extent)
    # Fingerprint the placed empty, so the exporter can tell an unmodified reload (byte-exact)
    # from a moved/resized box (stated). Only when a capture (and thus real extents) is present.
    if capture is not None:
        stash_fingerprint(empty, "W3DCollisionBox")
    return empty
