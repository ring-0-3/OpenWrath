"""OpenWrath model importer — a read-only Blender front-end to the OpenWrath CLI.

Imports a shipped Kane's Wrath model (``W3DContainer`` + its ``W3DHierarchy`` and
``W3DMesh`` assets) into Blender. All byte/format work is delegated to
``bab-decompile``; this add-on only translates its XML <-> Blender datablocks
(``docs/design/blender-integration.md``). Read-only; no exporter in this milestone.

v1 limitations (stated, not byte-exact): no animation, placeholder materials,
no textures, no export. See ``blender/README.md``.
"""

bl_info = {
    "name": "OpenWrath Model Importer/Exporter (Kane's Wrath)",
    "author": "OpenWrath",
    "version": (0, 2, 0),
    "blender": (4, 1, 0),
    "location": "File > Import / Export > OpenWrath (.xml)",
    "description": "Import and export Kane's Wrath W3D models. Unmodified round-trips are "
                   "byte-exact vs shipped (finding 0028); edited geometry is stated-tier.",
    "category": "Import-Export",
}

import importlib
import os
import tempfile

# w3x_xml and cli are pure-Python (no bpy) so they import anywhere, incl. headless
# tests. scene_builder imports bpy and is pulled in lazily (see _sb()) so the parser
# is usable outside Blender.
if "w3x_xml" in locals():  # support Blender's "Reload Scripts"
    importlib.reload(w3x_xml)  # noqa: F821
    importlib.reload(cli)      # noqa: F821
    importlib.reload(dds)      # noqa: F821
else:
    from . import w3x_xml, cli, dds


def _sb():
    """Lazy-import the bpy-dependent scene builder (and reload under Blender)."""
    from . import scene_builder
    importlib.reload(scene_builder)
    return scene_builder


def _sr():
    """Lazy-import the bpy-dependent scene reader / exporter (and reload under Blender)."""
    from . import scene_reader
    importlib.reload(scene_reader)
    return scene_reader


# --------------------------------------------------------------------------- #
# Reference resolution: sibling .xml first, CLI decompile on demand
# --------------------------------------------------------------------------- #

class AssetResolver:
    def __init__(self, base_dir, cfg=None, cache_dir=None, semantic_mesh=True):
        self.base_dir = base_dir
        self.cfg = cfg
        self.cache_dir = cache_dir
        self.semantic_mesh = semantic_mesh

    def resolve(self, asset_name, type_hint=None):
        """Locate a referenced asset's XML next to the import file.

        Handles both output naming conventions: ``decompile --only`` writes
        ``<name>.xml``, while ``decompile-stream`` writes the type-qualified
        ``<TypeName>.<name>.xml`` (because instance names are unique only per type).
        Falls back to a glob, then to on-demand CLI decompile if configured.
        """
        import glob

        candidates = [asset_name + ".xml"]
        if type_hint:
            candidates.append(f"{type_hint}.{asset_name}.xml")
        for c in candidates:
            p = os.path.join(self.base_dir, c)
            if os.path.isfile(p):
                return p

        hits = sorted(glob.glob(os.path.join(self.base_dir, f"*.{asset_name}.xml")))
        if type_hint:
            typed = [h for h in hits if os.path.basename(h).startswith(type_hint + ".")]
            if typed:
                return typed[0]
        if len(hits) == 1:
            return hits[0]

        if self.cfg is not None:
            outdir = self.cache_dir or tempfile.mkdtemp(prefix="openwrath_dec_")
            self.cache_dir = outdir
            return cli.decompile_asset(self.cfg, asset_name, outdir,
                                       semantic_mesh=self.semantic_mesh)
        raise cli.DecompileError(
            f"referenced asset '{asset_name}' not found next to the import file "
            f"(tried {candidates} and *.{asset_name}.xml in {self.base_dir}) and no "
            f"CLI manifest was configured to decompile it on demand."
        )


# --------------------------------------------------------------------------- #
# Base-color texture resolution (finding 0024 pass-through + the DDS decidable anchor)
# --------------------------------------------------------------------------- #

def _resolve_texture(resolver, name):
    """Resolve a texture asset NAME to a parsed :class:`w3x_xml.TextureAsset`, or None.

    One ``resolver.resolve`` call finds whichever record type exists next to the import
    file — ``Texture.<name>.xml`` directly, or ``OnDemandTexture.<name>.xml`` via the
    resolver's ``*.<name>.xml`` glob — and :func:`w3x_xml.parse_texture` detects which it
    is. Never raises: a missing/undecodable texture returns None (→ placeholder + report),
    so one bad slot never aborts the import."""
    try:
        path = resolver.resolve(name, type_hint="Texture")
    except Exception:
        return None
    try:
        return w3x_xml.parse_texture(path)
    except Exception:
        return None


def _base_color_material_for(sb, mesh, resolver, out_dir, report):
    """Return ``(material_or_None, status)`` for a mesh's **base-color** texture slot.

    The slot is chosen by :data:`w3x_xml.BASE_COLOR_SLOTS` precedence (``DiffuseTexture``
    for object shaders, ``Texture_0`` for the effect/muzzle shaders) — never a per-shader
    special-case. ``status`` is one of ``textured`` / ``no_shader`` (no ``<FXShader>`` at
    all) / ``no_basemap`` (an ``<FXShader>`` whose constants expose no base-color slot —
    correctly left on the placeholder) / ``ondemand`` / ``unresolved`` /
    ``invalid`` — the honest bucket, reported and counted, never a silent drop. The DDS
    payload is byte-exact (finding 0024), so "decodes to a valid DDS" is a byte-DECIDABLE
    gate (:mod:`openwrath_import.dds`); only a slot that passes it gets a real material.
    """
    import os

    sh = getattr(mesh, "shader", None)
    if not sh:
        return None, "no_shader"
    slot, name = sh.base_color()
    if not name:
        # Has an <FXShader> but no base-color slot (its constants expose only numeric params
        # / non-base-color maps). Textureless BY DESIGN, not a miss — keep the placeholder,
        # report accurately. (Shader name is NOT a proxy for this: a DefaultW3D.fx mesh may
        # or may not carry a Texture_0 base map — decided per mesh by base_color(), not by .fx.)
        report(f"note: shader '{sh.shader_name}' has no base-color texture slot "
               f"(base-color slots: {', '.join(w3x_xml.BASE_COLOR_SLOTS)}) — using placeholder.")
        return None, "no_basemap"

    tex = _resolve_texture(resolver, name)
    if tex is None:
        report(f"note: base-color texture '{name}' (<{slot}>) did not resolve in the sampled "
               f"stream — using placeholder.")
        return None, "unresolved"
    if tex.is_ondemand or not tex.payload_b64:
        report(f"note: base-color texture '{name}' (<{slot}>) is an OnDemandTexture (pixels "
               f"streamed on demand / loose file — no payload in the stream) — using placeholder.")
        return None, "ondemand"

    data, info = dds.decode_and_probe(tex.payload_b64)
    if data is None or not info.valid:
        report(f"WARNING: base-color texture '{name}' (<{slot}>) payload is not a valid DDS "
               f"({info.reason}) — using placeholder.")
        return None, "invalid"

    dds_path = os.path.join(out_dir, name + ".dds")
    try:
        with open(dds_path, "wb") as fh:
            fh.write(data)
    except OSError as e:
        report(f"WARNING: could not write decoded DDS for '{name}' ({e}) — using placeholder.")
        return None, "invalid"

    fmt = info.fourcc or (f"{info.bit_count}bpp" if info.uncompressed else "?")
    report(f"textured: '{name}' via <{slot}> ({info.width}x{info.height} {fmt}, "
           f"{info.mip_count} mip(s)) -> Base Color.")
    return sb.image_material(name, dds_path), "textured"


# --------------------------------------------------------------------------- #
# Orchestration (pure; no bpy operator state)
# --------------------------------------------------------------------------- #

def import_file(filepath, *, resolver=None, import_collision=False, report=print):
    """Import an asset XML into the current scene. Dispatches on asset type.

    Returns a short human summary string.
    """
    sb = _sb()  # lazy bpy import — keeps this module importable headless

    atype = w3x_xml.asset_type(filepath)
    base_dir = os.path.dirname(os.path.abspath(filepath))
    if resolver is None:
        resolver = AssetResolver(base_dir)

    if atype == "W3DMesh":
        mesh = w3x_xml.parse_mesh(filepath)
        cap = w3x_xml.capture_asset(filepath)
        mat, status = _base_color_material_for(sb, mesh, resolver, resolver.base_dir, report)
        sb.build_mesh(mesh, material=mat, capture=cap)
        tex_note = "textured" if status == "textured" else f"untextured ({status})"
        return (f"Imported W3DMesh '{mesh.name}' ({mesh.vertex_count} verts, "
                f"{len(mesh.triangles)} tris) — {tex_note}.")

    if atype == "W3DHierarchy":
        hier = w3x_xml.parse_hierarchy(filepath)
        sb.build_armature(hier, capture=w3x_xml.capture_asset(filepath))
        return f"Imported W3DHierarchy '{hier.name}' ({len(hier.pivots)} bones)."

    if atype == "W3DCollisionBox":
        box = w3x_xml.parse_collision_box(filepath)
        sub = w3x_xml.SubObject(bone_index=0, sub_object_id=box.name,
                                render_kind="CollisionBox", render_name=box.name)
        sb.build_collision_box(sub, box=box, capture=w3x_xml.capture_asset(filepath))
        return f"Imported W3DCollisionBox '{box.name}'."

    if atype == "W3DContainer":
        return _import_container(filepath, resolver, import_collision, report)

    raise ValueError(f"Unsupported asset type for import: {atype}")


def _import_container(filepath, resolver, import_collision, report):
    import bpy
    sb = _sb()

    cont = w3x_xml.parse_container(filepath)
    coll = bpy.data.collections.new(cont.name)
    bpy.context.scene.collection.children.link(coll)
    # Stash the container capture on the collection datablock (survives .blend reload).
    sb.stash_capture(coll, w3x_xml.capture_asset(filepath))

    arm_obj = None
    bone_names = {}
    worlds = None
    if cont.hierarchy:
        try:
            hpath = resolver.resolve(cont.hierarchy, type_hint="W3DHierarchy")
            hier = w3x_xml.parse_hierarchy(hpath)
            arm_obj, bone_names, worlds = sb.build_armature(
                hier, collection=coll, capture=w3x_xml.capture_asset(hpath))
        except Exception as e:  # hierarchy optional for a bare view
            report(f"WARNING: could not import hierarchy '{cont.hierarchy}': {e}")

    # Collision boxes live in their OWN child collection so they can be hidden in one click
    # and never clutter the model (they are limb-sized wire cubes once real extents are applied).
    box_coll = None
    n_mesh = n_box = n_box_sized = 0
    tex_status: dict[str, int] = {}
    for sub in cont.sub_objects:
        if sub.render_kind == "CollisionBox":
            if import_collision:
                if box_coll is None:
                    box_coll = bpy.data.collections.new(f"{cont.name}_Collision")
                    coll.children.link(box_coll)
                box = None
                box_cap = None
                if sub.render_name:
                    try:  # the box asset is a modeled type — resolve + decode like any ref
                        bpath = resolver.resolve(sub.render_name, type_hint="W3DCollisionBox")
                        box = w3x_xml.parse_collision_box(bpath)
                        box_cap = w3x_xml.capture_asset(bpath)
                        n_box_sized += 1
                    except Exception as e:
                        report(f"note: collision box '{sub.render_name}' extents unavailable "
                               f"(drawing unit cube): {e}")
                sb.build_collision_box(sub, box=box, arm_obj=arm_obj,
                                       worlds=worlds, collection=box_coll, capture=box_cap)
                n_box += 1
            continue
        if not sub.render_name:
            continue
        try:
            mpath = resolver.resolve(sub.render_name, type_hint="W3DMesh")
            mesh = w3x_xml.parse_mesh(mpath)
            mcap = w3x_xml.capture_asset(mpath)
            mat, status = _base_color_material_for(sb, mesh, resolver, resolver.base_dir, report)
            tex_status[status] = tex_status.get(status, 0) + 1
            mobj = sb.build_mesh(mesh, collection=coll, bone_names=bone_names,
                                 worlds=worlds, bone_index=sub.bone_index, material=mat,
                                 capture=mcap)
            if arm_obj is not None:
                sb.bind_mesh_to_armature(mobj, arm_obj, sub, bone_names, worlds)
            n_mesh += 1
        except Exception as e:
            report(f"WARNING: could not import mesh '{sub.render_name}': {e}")

    # Honest texture coverage: how many meshes got a real diffuse vs fell back, bucketed.
    n_tex = tex_status.get("textured", 0)
    n_placeholder = n_mesh - n_tex
    buckets = ", ".join(f"{k}={v}" for k, v in sorted(tex_status.items()) if k != "textured")
    report(f"textures: {n_tex}/{n_mesh} mesh(es) got a real base-color texture; "
           f"{n_placeholder} on the grey placeholder"
           + (f" ({buckets})" if buckets else "")
           + ". Material/scene display is stated-tier (no byte oracle); only the DDS payload "
             "validity is byte-decidable.")
    # Fingerprint the assembled container (membership + sub-object bindings) now that every
    # mesh/box is built, so the exporter can tell an unmodified reload (byte-exact) from an
    # edited (regrouped/rebound) container (stated).
    sb.stash_fingerprint(coll, "W3DContainer")

    box_note = f"{n_box} collision box(es)"
    if n_box:
        box_note += f" ({n_box_sized} with real extents)"
    return (f"Imported W3DContainer '{cont.name}': {n_mesh} mesh(es) "
            f"({n_tex} textured, {n_placeholder} placeholder), "
            f"{len(bone_names)} bone(s), {box_note}.")


# --------------------------------------------------------------------------- #
# Export (scene -> W3X authoring XML). The mirror of import_file; headless-drivable
# by the round-trip gate via `blender --background --python`.
# --------------------------------------------------------------------------- #

def _select_target(targets, asset_id, asset_type, obj):
    if obj is not None:
        for t in targets:
            if t["obj"] is obj or t["idblock"] is getattr(obj, "data", None) or t["idblock"] is obj:
                return t
        raise ValueError(f"object '{getattr(obj, 'name', obj)}' carries no OpenWrath stash.")
    chosen = targets
    if asset_id is not None:
        chosen = [t for t in chosen if t["asset_id"] == asset_id]
    if asset_type is not None:
        chosen = [t for t in chosen if t["asset_type"] == asset_type]
    if not chosen:
        raise ValueError(f"no stashed asset matched asset_id={asset_id!r}, asset_type={asset_type!r}.")
    if len(chosen) > 1:
        # A full model import leaves many stashed assets; prefer the single container.
        conts = [t for t in chosen if t["kind"] == "container"]
        if len(conts) == 1:
            return conts[0]
        ids = ", ".join(sorted(t["asset_id"] for t in chosen))
        raise ValueError(f"{len(chosen)} stashed assets in the scene; disambiguate with "
                         f"asset_id=/asset_type= (found: {ids}).")
    return chosen[0]


def export_file(filepath, *, asset_id=None, asset_type=None, obj=None, report=print):
    """Export ONE stashed asset from the current scene to authoring XML at ``filepath``.

    Mirrors :func:`import_file`. Selects the target by ``obj`` (the active object), else by
    ``asset_id`` / ``asset_type``, else the unique stashed asset (or the single container of
    a full-model import). Returns a short summary string. The tier (``byte-exact`` for an
    unmodified mesh, ``stated`` for an edited one) is decided in :mod:`scene_reader` and
    reported — never silently claimed byte-exact."""
    sr = _sr()
    targets = sr.find_export_targets()
    if not targets:
        raise ValueError("no OpenWrath-imported asset found in the scene to export "
                         "(nothing carries the import stash — import a model first).")
    target = _select_target(targets, asset_id, asset_type, obj)
    cap, tier, note = sr.export_target(target)
    xml = w3x_xml.serialize_capture(cap)
    with open(filepath, "w", encoding="utf-8") as fh:
        fh.write(xml)
    report(f"Exported {cap.asset_type} '{cap.asset_id}' [{tier}] {note}")
    return f"Exported {cap.asset_type} '{cap.asset_id}' -> {os.path.basename(filepath)} [{tier}]."


def export_all(dirpath, *, report=print):
    """Export EVERY stashed asset in the scene to ``dirpath`` as ``<Type>.<id>.xml`` (the
    decompile-stream naming). Used for a whole-model round-trip (import container → reload →
    export all → recompile → compare). Returns ``(count, [(type,id,tier), ...])``."""
    sr = _sr()
    targets = sr.find_export_targets()
    results = []
    for t in targets:
        cap, tier, note = sr.export_target(t)
        out = os.path.join(dirpath, f"{cap.asset_type}.{cap.asset_id}.xml")
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(w3x_xml.serialize_capture(cap))
        report(f"  exported {cap.asset_type} '{cap.asset_id}' [{tier}]")
        results.append((cap.asset_type, cap.asset_id, tier))
    return len(results), results


def _is_identity(m, tol=1e-6) -> bool:
    """True if a 4x4 Blender matrix is the identity (within ``tol``) — no bpy/mathutils import."""
    for i in range(4):
        for j in range(4):
            if abs(m[i][j] - (1.0 if i == j else 0.0)) > tol:
                return False
    return True


def _warn_if_transformed(obj, report) -> None:
    """WARN (never auto-apply) if an object carries a non-identity OBJECT transform.

    The exporter reads a mesh's LOCAL vertex coords (scene_reader), so an Object-Mode
    move/rotate/scale is NOT baked into the export — a real, recurring user confusion. We
    surface it honestly and tell them to apply it first; we never silently mutate the scene."""
    if not _is_identity(obj.matrix_basis):
        report(f"WARNING: '{obj.name}' has a non-identity object transform "
               f"(location/rotation/scale). An Object-Mode move is NOT exported — the exporter "
               f"reads local vertex coords. Apply it first (Ctrl+A -> All Transforms) to bake "
               f"it into the geometry.")


def export_selected(dirpath, objs, *, report=print):
    """Export every SELECTED object that is a stashed OpenWrath MESH to ``dirpath`` as
    ``<Type>.<id>.xml`` (the same decompile-stream naming :func:`export_all` uses — the asset
    **id inside** the XML, not the Blender object name, is what binds an override).

    A thin iteration layer: each mesh goes through the existing
    :func:`scene_reader.export_mesh_object` (tier decided + reported there — ``byte-exact`` for
    an unmodified mesh, ``stated`` for an edited one, never silently upgraded). A selected object
    that is not a mesh, or a mesh that carries no OpenWrath import stash, is SKIPPED and reported
    — one bad selection never aborts the run. A non-identity object transform is WARNED (see
    :func:`_warn_if_transformed`). Returns ``(count, [(type,id,tier), ...], [(name,reason), ...])``.
    """
    sr = _sr()
    stash_key = sr.sb.STASH_KEY
    results: list[tuple[str, str, str]] = []
    skipped: list[tuple[str, str]] = []
    for obj in objs:
        if obj.type != "MESH" or obj.data is None:
            report(f"skipped '{obj.name}': not a mesh object (only imported W3DMesh objects export).")
            skipped.append((obj.name, "not a mesh"))
            continue
        if not obj.data.get(stash_key):
            report(f"skipped '{obj.name}': carries no OpenWrath import stash "
                   f"(it was not imported by this add-on — nothing to export).")
            skipped.append((obj.name, "no OpenWrath stash"))
            continue
        _warn_if_transformed(obj, report)
        cap, tier, note = sr.export_mesh_object(obj)
        out = os.path.join(dirpath, f"{cap.asset_type}.{cap.asset_id}.xml")
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(w3x_xml.serialize_capture(cap))
        report(f"exported {cap.asset_type} '{cap.asset_id}' [{tier}] {note} -> {os.path.basename(out)}")
        results.append((cap.asset_type, cap.asset_id, tier))
    report(f"Exported {len(results)} mesh(es) to {dirpath}"
           + (f"; skipped {len(skipped)} selection(s)." if skipped else "."))
    return len(results), results, skipped


# --------------------------------------------------------------------------- #
# Texture export (scene image edits -> the openwrath CLI -> a record overlay).
#
# The §4 frontier (finding 0030): editing a shipped unit texture. This is a THIN front-end —
# it saves the edited IMAGE(s) and shells out to `openwrath texture override`, which owns every
# byte of DDS encode / Texture-record / overlay packaging (invariant 3). Stated-tier: new pixels
# have no byte oracle, the in-game render is the only acceptance.
# --------------------------------------------------------------------------- #

def _texture_edit_targets(materials):
    """Map OpenWrath base-color materials -> ``{record_name: image}``.

    The importer tags each Image Texture node with the ``Texture`` asset NAME on its ``.label``
    (:func:`scene_builder.image_material`), so that label IS the record id to override. Only
    ``OW_`` node materials with a labelled image datablock are returned (the grey placeholder
    carries no image, so it is naturally skipped)."""
    targets = {}
    for mat in materials:
        if not mat or not getattr(mat, "name", "").startswith("OW_") or not mat.use_nodes:
            continue
        for node in mat.node_tree.nodes:
            if node.type == "TEX_IMAGE" and node.image is not None and node.label:
                targets[node.label] = node.image
    return targets


def _save_image_png(img, path):
    """Save a Blender image's CURRENT pixels (edits included) to ``path`` as PNG, restoring the
    datablock's prior format/filepath. The record overlay's DDS is re-encoded from this PNG by the
    CLI — Blender never writes the DDS (no pixel/format logic in the add-on)."""
    prev_fmt = img.file_format
    prev_fp = img.filepath_raw
    try:
        img.file_format = "PNG"
        img.filepath_raw = path
        img.save()
    finally:
        # Restore the originals. A DDS-loaded image reports file_format == "" (not a valid
        # enum value to assign back), so only restore a non-empty format and never let the
        # restore itself raise (we already saved what we needed).
        try:
            if prev_fmt:
                img.file_format = prev_fmt
        except Exception:
            pass
        img.filepath_raw = prev_fp


def export_textures(project, materials, *, ow_cmd, stream=None, solid=None, out_dir=None,
                    report=print):
    """Save every OpenWrath base-color image found in ``materials`` and invoke
    ``openwrath texture override`` to author a record overlay. Returns a summary string.

    With ``solid`` (RRGGBB) the images are not saved — a synthetic control is authored for each
    record (the 0029/0030 route, no encoder needed). ``out_dir`` defaults to a temp dir."""
    targets = _texture_edit_targets(materials)
    if not targets:
        raise ValueError(
            "no OpenWrath textured material found to export (an imported mesh's base-color image "
            "carries the record name on its Image Texture node label). Import a model, make sure "
            "it imported 'textured', edit the image, then export.")
    record_to_image = {}
    if not solid:
        out_dir = out_dir or tempfile.mkdtemp(prefix="openwrath_texedit_")
        for rec, img in sorted(targets.items()):
            png = os.path.join(out_dir, rec + ".png")
            _save_image_png(img, png)
            record_to_image[rec] = png
            report(f"saved edited image for '{rec}' -> {os.path.basename(png)}")
    else:
        record_to_image = {rec: None for rec in sorted(targets)}

    report(f"authoring {len(record_to_image)} texture override(s) into {project} "
           + (f"(solid {solid})" if solid else "(via external DDS encoder)"))
    proc = cli.run_texture_override(ow_cmd, project, record_to_image, stream=stream, solid=solid)
    tail = ((proc.stdout or "") + (proc.stderr or "")).strip()
    for ln in tail.splitlines():
        report(ln)
    if proc.returncode != 0:
        raise cli.DecompileError(
            f"`openwrath texture override` failed (rc={proc.returncode}). See the log above. "
            f"(No DDS encoder? install nvcompress, or use the Solid control option.)")
    return (f"Authored {len(record_to_image)} texture override(s) [{', '.join(sorted(targets))}] "
            f"into {os.path.basename(str(project))}. Next: build-local + activate (see log). "
            f"Stated-tier — in-game render is the only acceptance.")


def _project_mod_name(project) -> str:
    """The mod's activate-name — its ``[mod] name`` from the project's own mod.toml (the manifest the
    texture-override scaffold writes), falling back to the dir basename. Reading the project's OWN toml
    is not forking EA/stream knowledge; it's how ``mod activate`` identifies the installed Mods/<name>."""
    import tomllib
    name = os.path.basename(os.path.normpath(str(project)))
    toml = os.path.join(str(project), "mod.toml")
    try:
        with open(toml, "rb") as fh:
            return tomllib.load(fh).get("mod", {}).get("name", name) or name
    except (OSError, ValueError):            # missing/unparseable toml -> dir-name fallback
        return name


def send_texture_to_game(project, *, ow_cmd, force=False, report=print) -> str:
    """Package + activate an authored texture-override project IN ONE STEP — the proven 0031 chain:
    ``openwrath mod build-local <project> --install`` then ``openwrath mod activate <name>``. The CLI owns
    all overlay/SkuDef work (invariant 3); this only sequences the two EXISTING commands and relays each
    step's output. STATED-TIER (finding 0030/0031): a record overlay changes stream identity — the in-game
    render is the only acceptance, and it is NOT inherently C&C-Online/replay-safe. Close Kane's Wrath
    first (the CLI refuses while it is running unless ``force``)."""
    name = _project_mod_name(project)
    steps = [(["mod", "build-local", str(project), "--install"], "build-local --install"),
             (["mod", "activate", name], f"activate {name}")]
    if force:
        steps[0][0].append("--force")
        steps[1][0].append("--force")
    for args, label in steps:
        report(f"→ openwrath {label} …")
        proc = cli.run_openwrath(ow_cmd, args)
        for ln in ((proc.stdout or "") + (proc.stderr or "")).strip().splitlines():
            report(ln)
        if proc.returncode != 0:
            raise cli.DecompileError(
                f"`openwrath {label}` failed (rc={proc.returncode}). See the log above. "
                f"(Is Kane's Wrath running? Close it, or enable Force.)")
    return (f"Sent to game: built + installed + activated '{name}'. STATED-TIER — launch KW on a STANDARD "
            f"map to accept it; the render is the only oracle. Turn off: openwrath mod deactivate {name}.")


# --------------------------------------------------------------------------- #
# Blender operator + menu
# --------------------------------------------------------------------------- #

def _register_operator():
    import bpy
    from bpy.props import BoolProperty, StringProperty
    from bpy_extras.io_utils import ImportHelper, ExportHelper

    class OPENWRATH_OT_import_model(bpy.types.Operator, ImportHelper):
        """Import a decompiled Kane's Wrath model (W3DContainer / Hierarchy / Mesh)"""
        bl_idname = "openwrath.import_model"
        bl_label = "Import OpenWrath Model"
        bl_options = {"REGISTER", "UNDO"}

        filename_ext = ".xml"
        filter_glob: StringProperty(default="*.xml", options={"HIDDEN"})

        import_collision: BoolProperty(
            name="Import collision boxes",
            description="Add collision boxes (real extents) as wire empties in a separate, "
                        "hideable '<model>_Collision' collection. Off by default — they are "
                        "limb-sized and clutter the model; enable to inspect the hit volumes.",
            default=False,
        )
        # Optional on-demand decompile — only used when a referenced asset is not
        # already present as a sibling .xml next to the chosen file.
        bab_cmd: StringProperty(
            name="bab-decompile command",
            description="Launcher for bab-decompile (e.g. 'bab-decompile' or "
                        "'dotnet /path/Debug/bab-decompile.dll'). Blank = auto-detect.",
            default="",
        )
        manifest: StringProperty(
            name="Stream manifest",
            description="Stream .manifest to decompile referenced assets from "
                        "(only needed if they are not sibling .xml files)",
            default="", subtype="FILE_PATH",
        )
        schema: StringProperty(name="Schema (.xsd)", default="", subtype="FILE_PATH")
        ref_manifests: StringProperty(
            name="Reference manifests",
            description="';'-separated reference .manifest paths", default="",
        )
        stringhashes: StringProperty(name="String hashes (.xml)", default="", subtype="FILE_PATH")

        def execute(self, context):
            base_dir = os.path.dirname(os.path.abspath(self.filepath))
            cfg = None
            if self.manifest:
                bab = cli.resolve_bab_cmd(self.bab_cmd)
                cfg = cli.CliConfig.from_env_or_fields(
                    bab, self.manifest, self.schema, self.ref_manifests, self.stringhashes
                )
            resolver = AssetResolver(base_dir, cfg=cfg)
            try:
                summary = import_file(
                    self.filepath, resolver=resolver,
                    import_collision=self.import_collision,
                    report=lambda m: self.report({"WARNING"}, m),
                )
            except Exception as e:
                self.report({"ERROR"}, f"OpenWrath import failed: {e}")
                return {"CANCELLED"}
            self.report({"INFO"}, summary)
            return {"FINISHED"}

    class OPENWRATH_OT_export_model(bpy.types.Operator, ExportHelper):
        """Export the OpenWrath asset back to W3X authoring XML.

        An *unmodified* imported mesh round-trips BYTE-EXACT (the stash the importer wrote
        onto the datablock recompiles to the shipped bytes); an *edited* mesh is exported as
        a stated-tier ("loads + renders") reconstruction, never claimed byte-exact. The
        exporter reports which tier it used.

        DELIBERATELY NO "Send to game" chain here (unlike the texture operator): a mesh edit's
        WRITE path is verified (0025 packer + 0028 round-trip gate), but in-game acceptance of an
        edited/new mesh has NEVER been proven — there is no mesh analogue of finding 0031. A
        one-click mesh→in-game button would ship an unverified capability and imply parity with the
        texture loop. GATE: prove the mesh-edit→in-game loop decidably and write it up as a finding
        first; only then wire a button (EXPERIMENTAL-labelled until that finding lands). See ROADMAP
        item 7.5."""
        bl_idname = "openwrath.export_model"
        bl_label = "Export OpenWrath Asset"
        bl_options = {"REGISTER"}

        filename_ext = ".xml"
        filter_glob: StringProperty(default="*.xml", options={"HIDDEN"})

        use_active: BoolProperty(
            name="Export active object only",
            description="Export the asset of the active object (default). Off: export the "
                        "unique stashed asset, or the single container of a full-model import.",
            default=True,
        )

        def execute(self, context):
            obj = context.active_object if self.use_active else None
            try:
                summary = export_file(
                    self.filepath, obj=obj,
                    report=lambda m: self.report({"INFO"}, m),
                )
            except Exception as e:
                self.report({"ERROR"}, f"OpenWrath export failed: {e}")
                return {"CANCELLED"}
            self.report({"INFO"}, summary)
            return {"FINISHED"}

    class OPENWRATH_OT_export_selected(bpy.types.Operator):
        """Export EVERY selected imported mesh at once to a chosen directory — one
        ``<Type>.<id>.xml`` per mesh. For editing several sub-objects of a model (e.g. the
        Redeemer's torso + shoulders + attachments) without exporting them one at a time.

        Thin iteration over the existing per-mesh exporter: each unmodified mesh is BYTE-EXACT,
        each edited mesh is STATED (never upgraded). Non-mesh / non-stashed selections are skipped
        and reported; a non-identity object transform is warned (Object-Mode moves aren't exported
        — the exporter reads local vertex coords — apply with Ctrl+A to bake them in)."""
        bl_idname = "openwrath.export_selected"
        bl_label = "Export OpenWrath Asset(s) — Selected"
        bl_options = {"REGISTER"}

        # Directory-select file browser (not ExportHelper's single-file picker — this writes many
        # files into one folder). fileselect_add with filter_folder gives a folder-oriented dialog.
        directory: StringProperty(subtype="DIR_PATH")
        filter_folder: BoolProperty(default=True, options={"HIDDEN"})

        def invoke(self, context, event):
            context.window_manager.fileselect_add(self)
            return {"RUNNING_MODAL"}

        def execute(self, context):
            if not self.directory:
                self.report({"ERROR"}, "Choose a target directory to export the selected meshes into.")
                return {"CANCELLED"}
            objs = list(context.selected_objects)
            if not objs:
                self.report({"ERROR"}, "No objects selected — select the imported meshes to export.")
                return {"CANCELLED"}
            dirpath = bpy.path.abspath(self.directory)
            try:
                n, results, skipped = export_selected(
                    dirpath, objs, report=lambda m: self.report({"INFO"}, m),
                )
            except Exception as e:
                self.report({"ERROR"}, f"OpenWrath multi-export failed: {e}")
                return {"CANCELLED"}
            if n == 0:
                self.report({"WARNING"},
                            "No selected object carried an OpenWrath import stash — nothing exported "
                            "(import a model first, then select its meshes).")
                return {"CANCELLED"}
            tiers = ", ".join(f"{aid} [{tier}]" for (_t, aid, tier) in results)
            self.report({"INFO"}, f"Exported {n} mesh(es) to {dirpath}"
                        + (f"; skipped {len(skipped)} selection(s)" if skipped else "")
                        + f". {tiers}")
            return {"FINISHED"}

    class OPENWRATH_OT_export_texture(bpy.types.Operator):
        """Edit a unit's texture in-game: save the edited base-color image(s) and author a
        LOCAL-ONLY `static_mod` record overlay via the openwrath CLI (finding 0030 route).

        STATED-TIER: new pixels have no byte oracle — the in-game render is the only acceptance,
        NOT a byte compare. A record overlay changes stream identity → NOT inherently
        C&C-Online/replay-safe. The CLI owns all DDS/record/overlay work; this operator only
        saves the image and shells out (invariant 3)."""
        bl_idname = "openwrath.export_texture"
        bl_label = "Export OpenWrath Texture Edit"
        bl_options = {"REGISTER"}

        project: StringProperty(
            name="Mod project dir",
            description="Folder to author the Texture overrides into (scaffolded if new). "
                        "Then: openwrath mod build-local <project> --install; mod activate.",
            default="", subtype="DIR_PATH",
        )
        openwrath_cmd: StringProperty(
            name="openwrath CLI",
            description="Launcher for the openwrath modkit CLI. Blank = auto-detect "
                        "(<repo>/modkit/openwrath).",
            default="",
        )
        stream: StringProperty(
            name="Source stream",
            description="Base stream to read each record's shipped format from",
            default="static_common",
        )
        active_only: BoolProperty(
            name="Active object only",
            description="Export only the active object's textures (default). Off: every "
                        "OpenWrath-textured material in the scene.",
            default=True,
        )
        solid: StringProperty(
            name="Solid control (RRGGBB)",
            description="Optional: author a synthetic SOLID-color DDS for each record instead of "
                        "the edited image (the proven 0029/0030 control; needs no DDS encoder). "
                        "Blank = encode the real edited image.",
            default="",
        )
        send_to_game: BoolProperty(
            name="Send to game (build + activate)",
            description="After authoring the override, run the proven 0031 chain: mod build-local "
                        "--install, then mod activate — so the edit is live in-game in one click. "
                        "STATED-TIER: the in-game render is the only acceptance, and a record overlay "
                        "is NOT inherently C&C-Online/replay-safe. Close Kane's Wrath first.",
            default=False,
        )
        force: BoolProperty(
            name="Force (game running)",
            description="Pass --force to build/activate even if Kane's Wrath appears to be running "
                        "(normally refused). Only when Send to game is on.",
            default=False,
        )

        def invoke(self, context, event):
            return context.window_manager.invoke_props_dialog(self, width=480)

        def execute(self, context):
            if not self.project:
                self.report({"ERROR"}, "Set a mod project directory first.")
                return {"CANCELLED"}
            ow_cmd = cli.resolve_openwrath_cmd(self.openwrath_cmd)
            if self.active_only and context.active_object is not None:
                mats = [s.material for s in context.active_object.material_slots]
            else:
                import bpy as _bpy
                mats = list(_bpy.data.materials)
            project = bpy.path.abspath(self.project)
            try:
                summary = export_textures(
                    project, mats, ow_cmd=ow_cmd,
                    stream=self.stream or None, solid=self.solid or None,
                    report=lambda m: self.report({"INFO"}, m),
                )
            except Exception as e:
                self.report({"ERROR"}, f"OpenWrath texture export failed: {e}")
                return {"CANCELLED"}
            self.report({"INFO"}, summary)
            if self.send_to_game:
                try:
                    sent = send_texture_to_game(
                        project, ow_cmd=ow_cmd, force=self.force,
                        report=lambda m: self.report({"INFO"}, m),
                    )
                except Exception as e:
                    self.report({"ERROR"}, f"Send to game failed: {e}")
                    return {"CANCELLED"}
                self.report({"INFO"}, sent)
            return {"FINISHED"}

    def menu_func_import(self, context):
        self.layout.operator(OPENWRATH_OT_import_model.bl_idname,
                             text="OpenWrath Model (.xml)")

    def menu_func_export(self, context):
        self.layout.operator(OPENWRATH_OT_export_model.bl_idname,
                             text="OpenWrath Asset (.xml)")
        self.layout.operator(OPENWRATH_OT_export_selected.bl_idname,
                             text="OpenWrath Asset(s) — Selected (dir)")
        self.layout.operator(OPENWRATH_OT_export_texture.bl_idname,
                             text="OpenWrath Texture Edit (→ in-game)")

    return (OPENWRATH_OT_import_model, menu_func_import,
            OPENWRATH_OT_export_model, menu_func_export,
            OPENWRATH_OT_export_texture, OPENWRATH_OT_export_selected)


_classes = []
_menu_func_import = None
_menu_func_export = None


def register():
    import bpy
    global _classes, _menu_func_import, _menu_func_export
    (imp_op, _menu_func_import, exp_op, _menu_func_export,
     tex_op, exp_sel_op) = _register_operator()
    _classes = [imp_op, exp_op, exp_sel_op, tex_op]
    for c in _classes:
        bpy.utils.register_class(c)
    bpy.types.TOPBAR_MT_file_import.append(_menu_func_import)
    bpy.types.TOPBAR_MT_file_export.append(_menu_func_export)
    # The in-Blender asset browser (search → one-click import) — a thin front-end over the CLI --json seam.
    from . import browser
    browser.register()


def unregister():
    import bpy
    global _classes, _menu_func_import, _menu_func_export
    from . import browser
    browser.unregister()
    if _menu_func_import is not None:
        bpy.types.TOPBAR_MT_file_import.remove(_menu_func_import)
    if _menu_func_export is not None:
        bpy.types.TOPBAR_MT_file_export.remove(_menu_func_export)
    for c in reversed(_classes):
        bpy.utils.unregister_class(c)
    _classes = []


if __name__ == "__main__":
    register()
