"""Scene reading: Blender datablocks -> OpenWrath authoring XML (the exporter).

The mirror of :mod:`scene_builder`. It reads the lossless authoring **stash** that the
importer wrote onto the Blender datablocks (``scene_builder.stash_capture``) and turns a
scene back into W3X authoring XML for the compiler. Like the rest of the add-on it holds
**no** W3D byte/format logic — the stash came from, and the emitted XML goes back through,
the OpenWrath CLI (CLAUDE.md invariant 3 / ``docs/design/blender-integration.md`` §3).

Two tiers, kept honest (``docs/design/verification-blind-spots.md`` §4):

* **byte-exact (unmodified):** the live Blender mesh still equals the stashed authoring
  geometry (verified by :func:`compare_mesh_geometry`), so the exporter re-emits the
  verbatim capture → recompiles to the shipped bytes (the 0025 re-pack result, now with
  Blender in the loop — the round-trip gate). The stash was read back from a possibly
  reloaded ``.blend`` (not the decoded XML), so a green proves Blender preserved it.
* **stated ("loads + renders"):** the mesh was edited, so the exporter rebuilds the
  geometry nodes from Blender's live mesh (:func:`live_mesh_geometry` +
  :func:`w3x_xml.rewrite_mesh_geometry`). Derived structures (AABTree / tangents /
  binormals) are dropped. This is **never** reported as byte-exact.
"""

from __future__ import annotations

import struct
from typing import Optional

import bpy

from . import w3x_xml as wx
from . import scene_builder as sb


# --------------------------------------------------------------------------- #
# Reading the stash back off a datablock
# --------------------------------------------------------------------------- #

def read_capture(idblock) -> Optional[wx.AssetCapture]:
    """Read the verbatim :class:`w3x_xml.AssetCapture` stashed on a Blender ID datablock,
    or ``None`` if it carries none."""
    js = idblock.get(sb.STASH_KEY) if idblock is not None else None
    if not js:
        return None
    return wx.capture_from_json(js)


# --------------------------------------------------------------------------- #
# The decidable coupling: does the live mesh still equal the stashed geometry?
# --------------------------------------------------------------------------- #

def _f32(x) -> bytes:
    """float32 bit pattern — the same exact-match basis the self-consistency gate uses."""
    return struct.pack("<f", float(x))


def _expected_positions(obj: bpy.types.Object, geo: wx.MeshGeometry):
    """The positions the importer PUT INTO Blender for this mesh.

    For a standalone import that is the decoded geometry verbatim. For a mesh imported as
    part of a full model the importer baked bind-pose assembly into the verts, so here we
    reproduce that EXACT transform (same :func:`scene_builder._assemble`, same world matrices
    rebuilt from the parent armature's stashed hierarchy) — so an unmodified assembled mesh
    still compares bit-exact, while a genuine edit still shows up. Returns the position list,
    or ``geo.positions`` when the mesh was not assembled / the armature can't be found."""
    if not obj.get(sb.ASSEMBLED_KEY):
        return geo.positions
    arm = obj.parent if (obj.parent is not None and obj.parent.type == "ARMATURE") else None
    hcap = read_capture(arm.data) if arm is not None else None
    if hcap is None or hcap.asset_type != "W3DHierarchy":
        return geo.positions  # can't reproduce assembly → fall back (may read as edited)
    worlds = sb._pivot_world_matrices(wx.hierarchy_from_capture(hcap))
    bone_index = int(obj.get(sb.BONE_INDEX_KEY, 0))
    positions, _ = sb._assemble(geo, worlds, bone_index)
    return [tuple(p) for p in positions]


def _pivot_plan_for(arm_data):
    """The ``scene_builder.PivotPlan`` for an armature datablock's stashed hierarchy, or None if it
    carries no W3DHierarchy stash. The one place the stash pivot count is read, so every reference
    remap (skin bone ids, container ``BoneIndex``) and the stated-tier triggers share ONE plan."""
    hcap = read_capture(arm_data)
    if hcap is None or hcap.asset_type != "W3DHierarchy":
        return None
    return sb.plan_pivot_order(arm_data, len(wx.hierarchy_from_capture(hcap).pivots))


def _skeleton_renumbered(arm_data) -> bool:
    """True when the armature's EXPORTED pivot order differs from the original (a bone was added /
    removed / reordered). A container's ``BoneIndex`` and a skinned mesh's bone ids reference pivots
    by index, so a renumber forces those datablocks to the STATED tier with remapped references
    (finding 0047) even when their own geometry/membership is unchanged."""
    plan = _pivot_plan_for(arm_data)
    return plan is not None and plan.renumbered


def _group_name_to_bone_id(obj: bpy.types.Object) -> dict:
    """Map each vertex-group NAME back to its bone id in the EXPORTED pivot order.

    A standalone mesh import names groups ``bone_<id>`` (parsed directly). A full-model import names
    them after the armature's pivots (``scene_builder.bone_name_map``). We rebuild that same map and
    compose it with ``plan_pivot_order`` so a structural skeleton edit remaps each skin bone id to
    the NEW pivot index (finding 0047); a group whose original bone was REMOVED is omitted here, so
    the caller's "neither a hierarchy bone name…" check refuses it loudly. Reusing the ONE naming
    function + the ONE plan means the inversion can't drift from how the groups were created."""
    out: dict = {}
    arm = obj.parent if (obj.parent is not None and obj.parent.type == "ARMATURE") else None
    if arm is None:
        return out
    plan = _pivot_plan_for(arm.data)
    hcap = read_capture(arm.data)
    if plan is not None and hcap is not None and hcap.asset_type == "W3DHierarchy":
        for idx, name in sb.bone_name_map(wx.hierarchy_from_capture(hcap)).items():
            new = plan.old_to_new.get(idx)
            if new is not None:            # original pivot name -> its NEW index (removed -> omitted)
                out[name] = new
        for name, new in plan.name_to_new.items():
            out.setdefault(name, new)      # a bone the user ADDED (live name); never overrides above
    return out


def compare_mesh_geometry(obj: bpy.types.Object, geo: wx.MeshGeometry) -> tuple[bool, str]:
    """Return ``(unmodified, reason)``: is Blender's live mesh still bit-identical to the
    geometry the importer built from the stash, on every channel Blender stores losslessly?

    This is what makes the round-trip *coupled to the live mesh* rather than a blind stash
    dump: the exporter emits the verbatim capture ONLY when the editable Blender mesh still
    agrees with it (vertex count, every position, triangle set, UVs, colours, bone id+weight)
    — the exact comparison the self-consistency gate performs. Positions are compared against
    :func:`_expected_positions` (which reproduces any bind-pose assembly the importer applied).
    Normals/tangents/binormals are not compared here (Blender can't store them bit-exact; they
    ride verbatim in the stash)."""
    rb = sb.readback_mesh(obj)
    if rb["vertex_count"] != geo.vertex_count:
        return False, f"vertex count changed ({rb['vertex_count']} != {geo.vertex_count})"

    expected_pos = _expected_positions(obj, geo)
    for a, b in zip(rb["positions"], expected_pos):
        if tuple(_f32(c) for c in a) != tuple(_f32(c) for c in b):
            return False, "a vertex position changed"

    got_tris = sorted(tuple(sorted(t)) for t in rb["triangles"])
    exp_tris = sorted(tuple(sorted(t)) for t in geo.triangles)
    if got_tris != exp_tris:
        return False, "the triangle set changed"

    referenced = set()
    for t in geo.triangles:
        referenced.update(t)

    if geo.uvs:
        if rb["uvs"] is None:
            return False, "UV layer removed"
        for v in referenced:
            a, b = rb["uvs"][v], geo.uvs[v]
            if a is None or (_f32(a[0]), _f32(a[1])) != (_f32(b[0]), _f32(b[1])):
                return False, "a UV changed"

    if geo.colors:
        if rb["colors"] is None:
            return False, "vertex colours removed"
        for a, b in zip(rb["colors"], geo.colors):
            if tuple(_f32(c) for c in a[:4]) != tuple(_f32(c) for c in b[:4]):
                return False, "a vertex colour changed"

    if any(geo.influences):
        name_to_id = _group_name_to_bone_id(obj)
        for v in range(geo.vertex_count):
            expected = geo.nonzero_influences(v)
            got: dict = {}
            for name, w in rb["influences"][v].items():
                if name in name_to_id:
                    got[name_to_id[name]] = w
                elif name.startswith("bone_"):
                    got[int(name.split("_", 1)[1])] = w
                else:
                    got[name] = w
            if set(got.keys()) != set(expected.keys()):
                return False, "a vertex's bone set changed"
            for k in expected:
                if _f32(got[k]) != _f32(expected[k]):
                    return False, "a bone weight changed"

    return True, "unmodified"


# --------------------------------------------------------------------------- #
# Edited-path reconstruction (stated tier)
# --------------------------------------------------------------------------- #

def _order_reference_first(infl: list, ref: Optional[int]) -> list:
    """Order one vertex's ``(bone, weight)`` influences so the POSITION-REFERENCE bone (``ref``,
    channel 0 — the frame the position is disassembled against, finding 0036) comes first, then the
    rest by descending weight.

    Why: the engine re-places a skinned vertex via its channel-0 bone, so the emitted slot-0 MUST be
    the same bone the exporter disassembled the vertex against, or the vertex lands in the wrong
    frame (the 0036 class). Blender's vertex-group order does NOT guarantee that, and the >2-influence
    reduction (:func:`w3x_xml._reduce_influences`) keeps channel 0 — so a wrong channel-0 would also
    drop/displace the reference bone.

    If ``ref`` is absent from the live influences — a weight-0 "ghost" slot-0 that the live readback
    drops (the Redeemer foot stores its position in a weight-0 bone) — it is reproduced as a weight-0
    channel-0, so the emitted frame still matches the disassembly and the live deform bone keeps its
    weight in a later slot. This mirrors the shipped ghost-reference pattern. ``ref is None`` (no
    reference known / unskinned) falls back to weight-descending order."""
    if ref is None:
        return sorted(infl, key=lambda bw: -bw[1])
    head = [bw for bw in infl if bw[0] == ref]
    tail = sorted((bw for bw in infl if bw[0] != ref), key=lambda bw: -bw[1])
    if not head:
        head = [(ref, 0.0)]
    return head + tail


def _carry_or_generate_tangents(orig_geo, positions, normals, uv_channels, triangles, source_index):
    """The per-vertex tangent frame (``tangents``, ``binormals``) for a STATED mesh export, in the
    SAME frame as ``positions``/``normals``. The single authority for the carry-vs-generate-vs-drop
    decision, shared by the assembled and standalone export paths (invariant 3). Returns
    ``(None, None)`` to drop.

    * A mesh that **shipped no** tangent frame gets **none** — we never invent one the shader did not
      want.
    * **Topology preserved** (every exported vertex maps to a source) → **carry** the shipped frame by
      source vertex: EA's frame is not UV-derivable, so reuse is more faithful than recompute
      (finding 0048).
    * **Geometry added** (a vertex has no source) → **generate** a valid UV-aligned frame
      (``w3x_xml.generate_tangent_frame``), so authored geometry lights correctly instead of blowing
      out (finding 0039's open half)."""
    if orig_geo is None or not orig_geo.tangents or not orig_geo.binormals:
        return None, None
    n = len(positions)
    if source_index is not None:
        ft = [None] * n
        fb = [None] * n
        all_sourced = True
        for i in range(n):
            src = source_index[i]
            if src is not None and 0 <= src < len(orig_geo.tangents):
                ft[i] = orig_geo.tangents[src]
                fb[i] = orig_geo.binormals[src]
            else:
                all_sourced = False
                break
        if all_sourced:
            return ft, fb
    elif len(orig_geo.tangents) == n and len(orig_geo.binormals) == n:
        return list(orig_geo.tangents), list(orig_geo.binormals)  # legacy (non-split) index-aligned
    if normals is not None and uv_channels:
        return wx.generate_tangent_frame(positions, normals, uv_channels[0], triangles)
    return None, None


def _to_bone_local(obj: bpy.types.Object, live_geo: wx.MeshGeometry,
                   source_index: Optional[list] = None,
                   blender_vcount: Optional[int] = None) -> wx.MeshGeometry:
    """Bring the LIVE (model-space) verts + normals back into the sub-object's stored
    bone-local frame — the inverse of the importer's bind-pose assembly (finding 0036).

    When a mesh is imported as part of a full model its verts are BAKED into model space
    (``scene_builder._assemble``: rigid → ``worlds[bone] @ v``; skinned → ``worlds[channel0] @ v``).
    The edited path reads those back raw, but W3DMesh stores verts in the sub-object's OWN
    bone-relative frame; writing model-space verts makes the engine apply the bone transform a
    second time (rigid parts fling away, skins explode into spikes). This undoes the assembly so
    the edited ``<Vertices>`` land exactly where the format expects them.

    The placement frame per vertex (rigid bone index / skinned channel-0 reference bone) is taken
    from the ORIGINAL stashed geometry — the EXACT frames the importer passed to ``_assemble`` —
    so an unmodified (no-op) edit recovers the shipped bone-local coordinates bit-for-bit, and it
    stays correct when the reference bone is off-root or a weight-0 "ghost" (the Redeemer foot;
    the live readback drops weight-0 groups, so the live influences cannot be trusted to name the
    original slot-0 bone). Reuses ``scene_builder._disassemble`` / ``_pivot_world_matrices`` /
    ``reference_bone`` as the single placement authority (invariant 3). Returns ``live_geo``
    unchanged when the mesh was never assembled (standalone import — already bone-local) or the
    parent armature/hierarchy can't be recovered (honest fallback — cannot invert without it)."""
    from dataclasses import replace

    if not obj.get(sb.ASSEMBLED_KEY):
        # standalone import: verts are the decoded bone-local coords already — but still carry or
        # generate the tangent frame (findings 0048/0039), the same as the assembled path below.
        scap = read_capture(obj.data)
        sgeo = wx.mesh_geometry_from_capture(scap) if scap is not None else None
        t, b = _carry_or_generate_tangents(sgeo, live_geo.positions, live_geo.normals,
                                           live_geo.uv_channels, live_geo.triangles, source_index)
        return replace(live_geo, tangents=t, binormals=b) if t is not None else live_geo
    arm = obj.parent if (obj.parent is not None and obj.parent.type == "ARMATURE") else None
    hcap = read_capture(arm.data) if arm is not None else None
    if hcap is None or hcap.asset_type != "W3DHierarchy":
        return live_geo  # no skeleton to invert against → leave as-is (cannot reproduce frames)

    worlds = sb._pivot_world_matrices(wx.hierarchy_from_capture(hcap))
    bone_index = int(obj.get(sb.BONE_INDEX_KEY, 0))

    # Drive the inverse by the frames the IMPORTER placed by (the ORIGINAL stashed influences,
    # which carry the weight-0 slot-0 "ghost" the live readback drops). The edited reconstruction
    # SPLITS vertices at UV/colour seams (finding 0037), so the output vertex count no longer
    # matches the stash 1:1; ``source_index`` maps each split vertex back to its original Blender
    # (== original W3D) vertex, so we look up its original influences by source index — PER VERTEX,
    # bounds-checked: each ORIGINAL vertex (``src < stash count``) uses its stashed influences, so the
    # 0036 re-framing stays exact per split vertex even when the edit ADDED geometry (new vertices,
    # ``src >= stash count``, fall back to their live influences — stated tier). This per-source
    # alignment replaces a former all-or-nothing ``count == count`` guard that disabled stash framing
    # for the WHOLE mesh the moment one vertex was added — which would have re-broken 0036 for every
    # existing vertex of any add-geometry edit.
    orig_cap = read_capture(obj.data)
    orig_geo = wx.mesh_geometry_from_capture(orig_cap) if orig_cap is not None else None
    plan = _pivot_plan_for(arm.data)
    renumber = plan.old_to_new if (plan is not None and plan.renumbered) else None
    framed_infl = list(live_geo.influences)
    if orig_geo is not None and source_index is not None:
        for i in range(live_geo.vertex_count):
            src = source_index[i]
            if src is None or not (0 <= src < orig_geo.vertex_count):
                continue
            # Preserve the ORIGINAL framing (incl. its weight-0 slot-0 "ghost") ONLY when this
            # vertex's weighting is UNCHANGED — the byte-exact 0036 case (an unedited or geometry-
            # only edit). When the author RE-WEIGHTED a wholesale-REPLACED vertex to different
            # bone(s) than the original vertex that merely shares this index (a NEW skinned mesh
            # on a reused rig — finding 0049's multi-bone rung), the stash is NOT this vertex's
            # frame: keep the LIVE influence so the engine anchors it to the bone the author
            # actually skinned it to (else every new vertex frames against the stash's slot-0 and
            # the mesh stays locked at bind pose). Gated to the no-renumber case so a skeleton edit
            # (0047 — live ids already renumbered) is untouched.
            if renumber is None:
                live_bones = {b for b, w in live_geo.influences[i] if w > 0}
                stash_bones = {b for b, w in orig_geo.influences[src] if w > 0}
                if live_bones and live_bones != stash_bones:
                    continue  # re-weighted vertex -> keep its live framing
            framed_infl[i] = orig_geo.influences[src]
    elif (orig_geo is not None and source_index is None
          and orig_geo.vertex_count == live_geo.vertex_count):
        framed_infl = list(orig_geo.influences)  # legacy (non-split) caller: index-aligned
    framed = replace(live_geo, influences=framed_infl)

    # Emit each vertex's influences with its position-reference bone (slot 0) FIRST, matching the
    # frame the position is disassembled against below — see :func:`_order_reference_first`.
    skinned = any(framed.influences)
    # The disassembly FRAME above is driven by the ORIGINAL stash (``framed``/``worlds`` both old-
    # indexed), so it is correct as-is. But the EMITTED influences (``live_geo.influences``) carry
    # the RENUMBERED bone ids (``_group_name_to_bone_id`` already remapped them through the plan),
    # so the reference bone used to order them must be remapped old->new too — otherwise a renumber
    # leaves ``ref`` naming a stale index, and ``_order_reference_first`` injects a bogus weight-0
    # ghost for a bone that no longer exists (finding 0047).  (``plan``/``renumber`` computed above.)
    reordered = []
    for i in range(live_geo.vertex_count):
        ref = (sb.reference_bone(framed, i, bone_index)
               if (skinned and framed.influences[i]) else None)
        if ref is not None and renumber is not None:
            ref = renumber.get(ref)  # None if that bone was removed -> no reference-first ghost
        reordered.append(_order_reference_first(list(live_geo.influences[i]), ref))

    # Capture the assembled MODEL-space positions BEFORE disassembly — the W3D bounding
    # box/sphere are model-space bounds and must be recomputed from these, not from the
    # bone-local <Vertices> the exporter writes below (finding 0038). `live_geo.positions`
    # (channel 0) is exactly the model-space snapshot the readback read off the Blender mesh.
    model_space = [tuple(p) for p in live_geo.positions]

    positions, normals = sb._disassemble(framed, worlds, bone_index)
    new_pos = [tuple(p) for p in positions]
    new_norm = [tuple(n) for n in normals] if normals is not None else None
    # The tangent frame, in the exported bone-local frame: carry the shipped one where the topology
    # was preserved, generate a UV frame where geometry was added, drop it where the mesh never had
    # one (findings 0048 / 0039). One authority: _carry_or_generate_tangents.
    framed_tan, framed_bin = _carry_or_generate_tangents(
        orig_geo, new_pos, new_norm, live_geo.uv_channels, live_geo.triangles, source_index)
    return replace(
        live_geo,
        position_channels=[new_pos] + list(live_geo.position_channels[1:]),
        normal_channels=(([new_norm] + list(live_geo.normal_channels[1:]))
                         if new_norm is not None else live_geo.normal_channels),
        influences=reordered,
        tangents=framed_tan,
        binormals=framed_bin,
        model_space_positions=model_space,
    )


def live_mesh_geometry(obj: bpy.types.Object) -> wx.MeshGeometry:
    """Build a :class:`w3x_xml.MeshGeometry` from Blender's LIVE mesh — the edited (stated)
    path. Normals come from Blender's corner normals (int16-quantised); each bone influence's
    id is recovered from its vertex-group NAME by inverting the importer's own
    ``bone_name_map`` (via :func:`_group_name_to_bone_id`), with the ``bone_<id>`` parse only
    as the fallback-named case. Not byte-exact by construction; it only needs to load + render.

    Finding 0035: a full-model import names skin groups after the REAL bone/pivot names
    (``ROOTTRANSFORM``, ``B_SPINE``, …), not ``bone_<id>``. The old readback parsed only the
    ``bone_<id>`` fallback, so every real name fell to ``else 0`` — the whole skin collapsed to
    bone 0 and rendered welded to the root. Inverting the SAME map the importer built (invariant
    3: one source of truth) resolves real names correctly; a name that matches neither the map
    nor the fallback is raised, never silently zeroed.

    Finding 0037: the readback SPLITS vertices at per-corner UV/normal/colour seams
    (:func:`scene_builder.readback_mesh_split`) — one W3D vertex per distinct corner tuple, with
    the triangles remapped — so UV seams survive export (W3D represents a seam by duplicating the
    vertex). Positions and bone influences of each split vertex come from its source Blender
    vertex, so the 0035 bone-id and 0036 bone-local paths still key off the source vertex."""
    rb = sb.readback_mesh_split(obj)
    vcount = rb["vertex_count"]
    positions = [tuple(p) for p in rb["positions"]]
    normals = None
    if rb["normals"] is not None:
        normals = [tuple(n) if n is not None else (0.0, 0.0, 1.0) for n in rb["normals"]]
    # Every UV channel (a W3DMesh may carry >1 <TexCoords> set — schema maxOccurs=unbounded); the
    # split readback returns one per-vertex list per Blender UV layer, so a secondary UV set is no
    # longer dropped (previously only uv_layers[0] was read and emitted).
    uv_channels = []
    for chan in (rb.get("uv_channels") or []):
        uv_channels.append([tuple(u) if u is not None else (0.0, 0.0) for u in chan])
    colors = rb["colors"]
    name_to_id = _group_name_to_bone_id(obj)  # real bone name -> id (importer's own map)
    influences: list[list[tuple[int, float]]] = [[] for _ in range(vcount)]
    for v in range(vcount):
        for name, w in rb["influences"][v].items():
            if name in name_to_id:
                bone = name_to_id[name]
            elif name.startswith("bone_"):
                bone = int(name.split("_", 1)[1])
            else:
                raise ValueError(
                    f"mesh '{obj.name}': skin vertex group '{name}' resolves to no bone id — "
                    f"it is neither a hierarchy bone name (importer's bone_name_map) nor a "
                    f"'bone_<id>' fallback name. Refusing to silently weld it to bone 0 "
                    f"(finding 0035). Keep the importer's group names, or rename to 'bone_<id>'."
                )
            influences[v].append((bone, w))
    geo = wx.MeshGeometry(
        name=obj.data.name,
        vertex_count=vcount,
        position_channels=[positions],
        normal_channels=[normals] if normals else [],
        uv_channels=uv_channels,
        colors=colors,
        influences=influences,
        triangles=[tuple(t) for t in rb["triangles"]],
    )
    # The Blender mesh holds assembled MODEL-space verts; convert them back to the sub-object's
    # stored bone-local frame before they are written as <Vertices> (finding 0036). No-op for a
    # standalone (unassembled) import. Triangle <Nrm>/<Dist> are recomputed by the writer from
    # these re-framed positions, so face planes follow into the same frame automatically. Pass the
    # split->source map so the re-framing uses each split vertex's SOURCE bone frame (0037).
    return _to_bone_local(obj, geo, source_index=rb["source_index"],
                          blender_vcount=rb["blender_vertex_count"])


# --------------------------------------------------------------------------- #
# Per-target export: datablock -> (capture, tier, note)
# --------------------------------------------------------------------------- #

def rigid_reparent_warning(obj: bpy.types.Object) -> Optional[str]:
    """Loud, non-silent detection of a rigid sub-object re-bound to a different bone in Blender
    (finding 0044, Phase 2a). Rigid parts are bone-parented for live coupling, so an author can
    drag one onto another bone — the viewport follows, but the exporter still emits the ORIGINAL
    binding (the bone↔sub-object binding lives in the W3DContainer's ``BoneIndex``, carried by the
    stashed ``BONE_INDEX_KEY``, not in the mesh capture). Honouring a re-bind is Phase 2b; until
    then this returns a warning string (never silently ignored) when the live ``parent_bone``
    differs from the binding the importer created. ``None`` when there is no divergence."""
    if obj.parent_type != "BONE" or not obj.parent_bone:
        return None
    arm = obj.parent if (obj.parent is not None and obj.parent.type == "ARMATURE") else None
    hcap = read_capture(arm.data) if arm is not None else None
    if hcap is None or hcap.asset_type != "W3DHierarchy":
        return None
    names = sb.bone_name_map(wx.hierarchy_from_capture(hcap))  # the importer's own map (invariant 3)
    idx = int(obj.get(sb.BONE_INDEX_KEY, -1))
    expected = names.get(idx)
    if expected is not None and obj.parent_bone != expected:
        return (f"rigid sub-object '{obj.name}' was re-parented in Blender to bone "
                f"'{obj.parent_bone}', but it exports with its ORIGINAL binding "
                f"(BoneIndex {idx} = '{expected}'): re-binding a rigid part to a different bone is "
                f"NOT YET honoured on export (Phase 2b). The viewport follows the new bone; the "
                f"exported model does NOT.")
    return None


def export_mesh_object(obj: bpy.types.Object) -> tuple[wx.AssetCapture, str, str]:
    """Export a Blender mesh object to a W3DMesh capture. Returns ``(capture, tier, note)``
    where ``tier`` is ``"byte-exact"`` (unmodified — verbatim stash) or ``"stated"`` (edited —
    reconstructed from live geometry)."""
    cap = read_capture(obj.data)
    if cap is None:
        raise ValueError(f"mesh '{obj.name}' has no OpenWrath stash — it was not imported "
                         f"by this add-on (nothing to export byte-exact).")
    warn = rigid_reparent_warning(obj)
    suffix = f" ⚠ {warn}" if warn else ""
    geo = wx.mesh_geometry_from_capture(cap)
    unmodified, reason = compare_mesh_geometry(obj, geo)
    if unmodified:
        # A SKINNED mesh must still go STATED when its skeleton was restructured — its skin
        # <BoneInfluences> reference pivots by index, which renumber (finding 0047). A RIGID mesh
        # carries no bone id (its binding is the container's BoneIndex), so it stays byte-exact.
        arm = obj.parent if (obj.parent is not None and obj.parent.type == "ARMATURE") else None
        if obj.vertex_groups and arm is not None and _skeleton_renumbered(arm.data):
            edited = wx.rewrite_mesh_geometry(cap, live_mesh_geometry(obj))
            return (edited, "stated",
                    "skeleton restructured: skin bone ids remapped to the new pivot order "
                    "(finding 0047) — NOT byte-exact." + suffix)
        return cap, "byte-exact", "unmodified (verbatim authoring stash)" + suffix
    geo = live_mesh_geometry(obj)
    edited = wx.rewrite_mesh_geometry(cap, geo)
    tan_note = ("Tangents/Binormals present (shipped frame carried where topology preserved, "
                "generated from UVs for added geometry)"
                if geo.tangents else "no Tangents/Binormals (mesh shipped without a tangent frame)")
    return (edited, "stated",
            f"edited: {reason} — geometry rebuilt from live mesh (AABTree dropped; {tan_note}); "
            f"NOT byte-exact." + suffix)


def readback_collision_box(empty: bpy.types.Object) -> tuple:
    """(center, extent) from a live collision-box empty — the edited path (stated). The importer
    placed a standalone box at ``matrix_world = Translation(center)`` with ``scale = extent``, so
    its local translation + scale read those straight back."""
    center = tuple(empty.matrix_basis.translation)
    extent = tuple(empty.matrix_basis.to_scale())
    return center, extent


def readback_hierarchy(arm_data, cap: wx.AssetCapture) -> list:
    """Live armature bones → ``list[w3x_xml.Pivot]`` (the edited path — stated tier, float32; never
    byte-exact). The exported order comes from ``scene_builder.plan_pivot_order`` — the single
    authority that topologically re-orders the live bones (parent before child) and assigns new
    indices, so a STRUCTURAL edit (add / remove / reorder / order-inverting reparent) is handled and
    ripples consistently into the container ``BoneIndex`` and skin bone ids (finding 0047). An
    unchanged skeleton reproduces its original order exactly (no-op → byte-exact).

    Per-pivot transforms are taken from each bone's POSED armature-space world (``sb.posed_world``:
    rest · pose), so POSING a bone BAKES into the exported skeleton (finding 0046); at the identity
    pose this equals the rest (finding 0040). The per-bone PIVOT_INDEX stamp keys a bone's IDENTITY
    across a rename, so a renamed bone emits its new name while a bone still carrying the importer's
    own (possibly ``.NNN``-deduped) name emits its ORIGINAL stash name (a dedup suffix is never a
    rename); an ADDED bone (no stamp) emits its live name. Guards:
    ``tests/test_skeleton_roundtrip.py`` (no-op), ``tests/test_skeleton_pose_bake.py`` (pose bake),
    ``tests/test_skeleton_structural_edit.py`` (rename/reparent/add/remove/reorder of the skeleton),
    ``tests/test_skeleton_reference_ripple.py`` (the cross-datablock reference ripple).
    """
    hier = wx.hierarchy_from_capture(cap)
    stash = list(hier.pivots)
    expected = sb.bone_name_map(hier)   # original pivot index -> the importer's (deduped) bone name
    arm_obj = sb.armature_object_for(arm_data)  # resolve once; pose lives on the object
    plan = sb.plan_pivot_order(arm_data, len(stash))

    out = []
    for i, b in enumerate(plan.ordered):
        raw = b.get(sb.PIVOT_INDEX_KEY)
        stamp = int(raw) if raw is not None else None
        pidx = -1 if b.parent is None else plan.name_to_new[b.parent.name]  # topo ⇒ pidx < i
        wb = sb.posed_world(arm_data, b, arm_obj)
        local = (sb.posed_world(arm_data, b.parent, arm_obj).inverted() @ wb) if b.parent else wb
        t = local.to_translation()
        q = local.to_quaternion()  # (w, x, y, z)
        if stamp is not None and 0 <= stamp < len(stash):
            # Known bone: keep the ORIGINAL stash name unless genuinely renamed; carry its FixupMatrix.
            name = stash[stamp].name if b.name == expected.get(stamp) else b.name
            fixup = stash[stamp].fixup
        else:
            # a bone the user ADDED: it has no stashed fixup, but the schema requires a FixupMatrix
            # on every pivot, so give it the identity default (shared authority — never hand-rolled).
            name, fixup = b.name, wx.identity_fixup()
        out.append(wx.Pivot(name=name, parent=pidx,
                            translation=(t.x, t.y, t.z),
                            rotation=(q.x, q.y, q.z, q.w),
                            fixup=fixup))
    return out


def readback_container(coll, cap: wx.AssetCapture) -> list:
    """Live collection membership + bindings → ``list[w3x_xml.SubObject]`` (the edited path —
    stated). Only objects that carry an OpenWrath stash (an imported mesh/box) become sub-objects;
    their render kind comes from the stash type and the bone index from the importer's binding."""
    arm = next((o for o in coll.all_objects
                if o.type == "ARMATURE" and o.data is not None and o.data.get(sb.STASH_KEY)), None)
    plan = _pivot_plan_for(arm.data) if arm is not None else None

    subs = []
    errors = []
    for o in coll.all_objects:
        sid = sb.sub_object_stash(o, sb.STASH_ID)      # a mesh keeps it on its DATA, a box on the obj
        atype = sb.sub_object_stash(o, sb.STASH_TYPE)
        if not sid or atype not in ("W3DMesh", "W3DCollisionBox"):
            continue
        kind = "Mesh" if atype == "W3DMesh" else "CollisionBox"
        old_bi = int(o.get(sb.BONE_INDEX_KEY, 0))
        # Remap the sub-object's BoneIndex into the EXPORTED pivot order (finding 0047). A binding to
        # a REMOVED bone would orphan the geometry (a dangling BoneIndex the engine can't resolve) —
        # refused loudly rather than silently re-pointed.
        if plan is not None:
            bone_index = plan.old_to_new.get(old_bi)
            if bone_index is None:
                errors.append(f"sub-object '{sid}' is bound (BoneIndex {old_bi}) to a bone that was "
                              f"REMOVED from the skeleton — removing a bone that still has geometry "
                              f"bound to it would orphan that geometry. Re-bind '{sid}' to a surviving "
                              f"bone, or keep the bone.")
                continue
        else:
            bone_index = old_bi
        # SubObjectID: the trailing segment of the asset id (e.g. "NU_BUGGY_SKN.EMP" -> "EMP").
        sub_id = sid.split(".", 1)[1] if "." in sid else sid
        subs.append(wx.SubObject(bone_index=bone_index, sub_object_id=sub_id,
                                 render_kind=kind, render_name=sid))
    if errors:
        raise ValueError("container cannot be exported faithfully (finding 0047 reference ripple):\n  - "
                         + "\n  - ".join(errors))
    return subs


def export_stash_datablock(idblock, kind: str) -> tuple[wx.AssetCapture, str, str]:
    """Export a non-mesh asset (W3DHierarchy / W3DContainer / W3DCollisionBox).

    Mirrors the mesh coupling: compare the datablock's import-time fingerprint to a fresh one.
    **Match ⇒ byte-exact** (re-emit the verbatim stash — the unmodified round-trip gate's case).
    **Differ ⇒ stated** (the datablock was edited): rebuild the authoring XML from the live
    datablock and NEVER report byte-exact (verification-blind-spots §4). The fingerprint is
    bit-exact by construction, so a clean import→save→reload stays byte-exact (no false edit)."""
    cap = read_capture(idblock)
    if cap is None:
        raise ValueError(f"{kind} datablock has no OpenWrath stash.")

    stored = idblock.get(sb.STASH_FINGERPRINT)
    live = sb.fingerprint_for(cap.asset_type, idblock)
    unchanged = stored is not None and live is not None and live == stored
    # A W3DContainer must also go STATED when its skeleton was RESTRUCTURED (add/remove/reorder) —
    # its sub-objects' BoneIndex references renumber (finding 0047) — even if its own membership and
    # bindings are unchanged.
    if unchanged and cap.asset_type == "W3DContainer":
        arm = next((o for o in idblock.all_objects
                    if o.type == "ARMATURE" and o.data is not None and o.data.get(sb.STASH_KEY)), None)
        if arm is not None and _skeleton_renumbered(arm.data):
            unchanged = False
    if unchanged:
        return cap, "byte-exact", "unmodified (verbatim authoring stash)"

    # Edited — rebuild from the live datablock, stated tier (no byte oracle; never byte-exact).
    if cap.asset_type == "W3DCollisionBox":
        center, extent = readback_collision_box(idblock)
        return (wx.rewrite_collision_box(cap, center, extent), "stated",
                "edited collision box (center/extent from live empty) — NOT byte-exact")
    if cap.asset_type == "W3DHierarchy":
        return (wx.rewrite_hierarchy(cap, readback_hierarchy(idblock, cap)), "stated",
                "edited skeleton (rebuilt from live armature; per-pivot transforms faithful to "
                "float32 — finding 0040) — NOT byte-exact")
    if cap.asset_type == "W3DContainer":
        return (wx.rewrite_container(cap, readback_container(idblock, cap)), "stated",
                "edited container (membership/bindings from live collection) — NOT byte-exact")
    return cap, "stated", "edited graph datablock — NOT byte-exact"


# --------------------------------------------------------------------------- #
# Scene discovery
# --------------------------------------------------------------------------- #

def find_export_targets() -> list[dict]:
    """Enumerate every datablock in the current .blend that carries an OpenWrath stash.

    Each entry: ``{kind, asset_type, asset_id, obj, idblock}`` where ``kind`` is
    ``"mesh"`` / ``"armature"`` / ``"collisionbox"`` / ``"container"``. ``obj`` is the Blender
    object to export from (needed for a mesh's live-geometry coupling); ``idblock`` is the ID
    the stash lives on."""
    targets: list[dict] = []
    for obj in bpy.data.objects:
        if obj.type == "MESH" and obj.data is not None and obj.data.get(sb.STASH_KEY):
            targets.append({"kind": "mesh", "asset_type": obj.data.get(sb.STASH_TYPE, "W3DMesh"),
                            "asset_id": obj.data.get(sb.STASH_ID, ""), "obj": obj, "idblock": obj.data})
        elif obj.type == "ARMATURE" and obj.data is not None and obj.data.get(sb.STASH_KEY):
            targets.append({"kind": "armature", "asset_type": obj.data.get(sb.STASH_TYPE, "W3DHierarchy"),
                            "asset_id": obj.data.get(sb.STASH_ID, ""), "obj": obj, "idblock": obj.data})
        elif obj.type == "EMPTY" and obj.get(sb.STASH_KEY):
            targets.append({"kind": "collisionbox", "asset_type": obj.get(sb.STASH_TYPE, "W3DCollisionBox"),
                            "asset_id": obj.get(sb.STASH_ID, ""), "obj": obj, "idblock": obj})
    for coll in bpy.data.collections:
        if coll.get(sb.STASH_KEY):
            targets.append({"kind": "container", "asset_type": coll.get(sb.STASH_TYPE, "W3DContainer"),
                            "asset_id": coll.get(sb.STASH_ID, ""), "obj": None, "idblock": coll})
    return targets


def export_target(target: dict) -> tuple[wx.AssetCapture, str, str]:
    """Produce the capture + tier + note for one discovered target."""
    if target["kind"] == "mesh":
        return export_mesh_object(target["obj"])
    return export_stash_datablock(target["idblock"], target["asset_type"])
