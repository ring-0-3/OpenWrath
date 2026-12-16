"""clone_model — mint a brand-NEW W3D model asset graph by cloning a donor's graph to all-new ids.

Why this exists: OpenWrath can author new *geometry*, but only by replacing a shipped model's
geometry under that model's EXISTING asset id (finding 0049 §1) — which changes the donor unit too.
There was no way to mint a model with a NEW id, so a genuinely new unit could not have its own art
without monkey-patching an existing asset. This module is that missing rung.

What it does: given a donor model graph (W3DContainer + W3DHierarchy + its W3DMesh / W3DCollisionBox
sub-objects, and optionally W3DAnimation), it rewrites every asset's own id and every INTERNAL
cross-reference to a new stem, while leaving SHARED external references (FXShader files, texture
bindings) untouched. The result inserts as NEW assets (ids not in the base stream → the build's
insert path) and never overrides the donor.

Design (invariant 2 — encode the rule, don't guess; invariant 3 — reuse, don't re-derive):
  * It operates on w3x_xml's lossless ``AssetCapture`` / ``Node`` trees — the same structures the
    Blender exporter stashes and ``serialize_capture`` renders back to compiler-ready XML. No new
    XML writer, no second structural parser.
  * The rename is an EXPLICIT id-map (old_id -> new_id), built by replacing a leading ``old_base``
    stem with ``new_base`` and keeping the suffix (``NUATKBIKE_SKN`` -> ``NUPROWLER_SKN``,
    ``NUATKBIKE_SKN.NEWSKIN`` -> ``NUPROWLER_SKN.NEWSKIN``, ``NUATKBIKE_SKL`` -> ``NUPROWLER_SKL``).
    A cross-reference is remapped ONLY when its value is in that map — a ref to a shared asset
    (a different stem) is never in the map, so it is left alone. An id that does not start with
    ``old_base`` is refused loudly rather than mis-cloned (it signals a shared asset the caller must
    decide about).

The cross-reference fields, by asset type (the complete set, verified against decompiled bytes):
  W3DContainer : ``Hierarchy`` attr; each ``<Mesh>`` / ``<CollisionBox>`` leaf under its SubObjects.
  W3DAnimation : ``Hierarchy`` attr.
  W3DMesh / W3DHierarchy / W3DCollisionBox : only their own ``id`` (no outward id refs).
"""

import copy


# Leaf tags whose text is a reference to another model asset's id.
_REF_LEAF_TAGS = ("Mesh", "CollisionBox")
# Attributes whose value is a reference to another model asset's id.
_REF_ATTRS = ("Hierarchy",)


def build_id_map(asset_ids, old_base: str, new_base: str) -> dict:
    """old_id -> new_id for every id in the clone set, by swapping the leading ``old_base`` stem for
    ``new_base`` (the suffix is preserved verbatim). Matching is case-insensitive on the stem, but the
    suffix keeps its original case. Refuses an id that does not begin with ``old_base`` — that id is not
    part of this graph's stem (likely a SHARED asset), and silently renaming it would corrupt the ref
    or orphan another unit, so the caller must decide explicitly."""
    if not old_base or not new_base:
        raise ValueError("old_base and new_base must both be non-empty")
    ob = old_base.lower()
    m = {}
    for aid in asset_ids:
        if not aid.lower().startswith(ob):
            raise ValueError(
                f"asset id {aid!r} does not start with the stem {old_base!r}; it is not part of this "
                f"model's own graph (it looks like a SHARED asset). Refusing to guess — clone only a "
                f"graph whose assets share one stem, or pass the stem they actually share.")
        m[aid] = new_base + aid[len(old_base):]
    return m


def _remap_node(node, id_map: dict, is_root: bool) -> None:
    """In place: rewrite this node's id-bearing fields that point into ``id_map``, then recurse.
    Only the ROOT element's ``id`` is an asset id (sub-elements' ``id``/``SubObjectID`` are not asset
    references); reference attrs and ref-leaf text are remapped at any depth, but only when their exact
    value is a key in ``id_map`` (so shared refs — a different stem — pass through untouched)."""
    if is_root:
        rid = node.attrib.get("id")
        if rid in id_map:
            node.attrib["id"] = id_map[rid]
    for a in _REF_ATTRS:
        v = node.attrib.get(a)
        if v is not None and v in id_map:
            node.attrib[a] = id_map[v]
    if node.tag in _REF_LEAF_TAGS and node.text is not None and node.text in id_map:
        node.text = id_map[node.text]
    for c in node.children:
        _remap_node(c, id_map, False)


def clone_capture(cap, id_map: dict):
    """Return a NEW AssetCapture: a deep copy of ``cap`` with its id + internal refs remapped via
    ``id_map``. Pure — the input capture is not mutated. ``cap`` must expose ``asset_type``,
    ``asset_id`` and ``node`` (a w3x_xml AssetCapture; duck-typed so this stays dependency-light)."""
    new = copy.deepcopy(cap)
    _remap_node(new.node, id_map, is_root=True)
    new.asset_id = new.node.attrib.get("id", new.asset_id)
    return new


def clone_graph(captures, old_base: str, new_base: str):
    """Clone a whole model graph: build the id-map from every capture's id, then return the remapped
    captures (same order). The graph must be COMPLETE and internally consistent — every id a capture
    references (its Hierarchy / Mesh / CollisionBox) that belongs to this model should itself be among
    ``captures``, or that reference will be left pointing at the donor id (a dangling-ref check is the
    caller's job via :func:`dangling_internal_refs`)."""
    id_map = build_id_map([c.asset_id for c in captures], old_base, new_base)
    return [clone_capture(c, id_map) for c in captures], id_map


def referenced_ids(cap) -> set:
    """Every asset id this capture references outward (Hierarchy attrs + Mesh/CollisionBox leaves),
    at any depth. Used to find the graph's members and to check for dangling refs after a clone."""
    out = set()

    def walk(node):
        for a in _REF_ATTRS:
            if node.attrib.get(a):
                out.add(node.attrib[a])
        if node.tag in _REF_LEAF_TAGS and node.text:
            out.add(node.text)
        for c in node.children:
            walk(c)

    walk(cap.node)
    return out


def dangling_internal_refs(captures) -> set:
    """Refs that point to an id not present among ``captures`` — i.e. unresolved within this set.
    For a cloned graph this must contain only genuinely SHARED/external ids (shaders are not ids, so
    not here); a *new-stem* id showing up here means the graph was captured incompletely."""
    present = {c.asset_id for c in captures}
    out = set()
    for c in captures:
        out |= (referenced_ids(c) - present)
    return out
