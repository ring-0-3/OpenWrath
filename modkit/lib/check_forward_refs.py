#!/usr/bin/env python3
# Lint a LINKED SAGE/KW stream for FORWARD asset references — a reference whose target appears LATER in the
# manifest than the referencing asset.
#
# WHY (finding 0011, SOLVED 2026-11-26): the engine instantiates a linked stream's assets in MANIFEST ORDER, and
# some reference kinds are bound eagerly to a direct pointer AT LOAD, in order. A target ordered AFTER its
# referrer isn't registered yet -> the pointer binds to NULL, SILENTLY. The proven fatal case: a WeaponTemplate's
# ProjectileNugget -> its projectile (GameObject) and warhead (WeaponTemplate). Forward => the weapon fires FX +
# weapon-local nuggets but spawns/detonates nothing. EA's compiler emits a topological (dependencies-first) order,
# so shipped data is ~99.98% backward-only; the handful of EA forward edges are all to TEXTURES, which are bound
# through an order-INDEPENDENT managed store (benign). Mods that put a ProjectileNugget on a weapon pointing at a
# projectile/warhead placed later in the stream introduce the fatal kind. Fix with modkit/lib/reorder_stream.py.
#
# Classification (honest — only two cases are empirically settled):
#   BENIGN  : target is a Texture/OnDemandTexture        (EA ships forward ones; verified harmless)
#   FATAL   : WeaponTemplate -> GameObject or WeaponTemplate (ProjectileNugget projectile/warhead) -> silent no-launch
#           : LogicCommandSet -> LogicCommand, LogicCommand -> GameObject (build menu) -> CRASH at match start
#   SUSPECT : any other forward edge                      (not tested; flagged for investigation, not asserted fatal)
#
# usage: check_forward_refs.py <manifest-or-prefix>        (exit 1 if any FATAL forward edge is found)
import sys, os, struct

M = 0xffffffff
EO, ES = 48, 44


def fast_hash(s):
    b = s.encode('ascii'); L = len(b)
    if L == 0: return 0x1337C0DE
    h = L & M; extra = L & 3; n = L >> 2; i = 0
    u16 = lambda j: b[j] | (b[j + 1] << 8)
    while n > 0:
        h = (h + u16(i)) & M
        h = (h ^ (((u16(i + 2) ^ ((h << 5) & M)) << 11) & M)) & M
        h = (h + (h >> 11)) & M
        i += 4; n -= 1
    if extra == 1:
        h = (h + b[i]) & M; h = (h ^ ((h << 10) & M)) & M; h = (h + (h >> 1)) & M
    elif extra == 2:
        h = (h + u16(i)) & M; h = (h ^ ((h << 11) & M)) & M; h = (h + (h >> 17)) & M
    elif extra == 3:
        h = (h + u16(i)) & M; h = (h ^ ((h << 16) & M)) & M
        h = (h ^ ((b[i + 2] << 18) & M)) & M; h = (h + (h >> 11)) & M
    h = (h ^ ((h << 3) & M)) & M; h = (h + (h >> 5)) & M
    h = (h ^ ((h << 2) & M)) & M; h = (h + (h >> 15)) & M; h = (h ^ ((h << 10) & M)) & M
    return h & M


# Known type names -> hashed id, for readable type labels + classification.
KNOWN_TYPES = [
    "WeaponTemplate", "GameObject", "Texture", "OnDemandTexture", "PackedTextureImage",
    "OnDemandTextureImage", "W3DMesh", "W3DContainer", "W3DHierarchy", "W3DAnimation",
    "W3DCollisionBox", "FXParticleSystemTemplate", "ObjectCreationList", "FXList", "ArmorTemplate",
    "LocomotorTemplate", "UpgradeTemplate", "SpecialPowerTemplate", "DamageFX", "LogicCommand",
    "LogicCommandSet",
]
TYPE_BY_ID = {fast_hash(t): t for t in KNOWN_TYPES}
BENIGN_TARGET_TYPES = {"Texture", "OnDemandTexture", "PackedTextureImage", "OnDemandTextureImage"}


def load(path):
    if not path.endswith(".manifest"):
        path = path + ".manifest"
    d = open(path, "rb").read()
    H = list(struct.unpack_from("<11I", d, 4)); n = H[2]
    arbuf_sz, refman_sz = H[7], H[8]
    arbuf_off = EO + n * ES
    name_off = arbuf_off + arbuf_sz + refman_sz

    def cstr(o):
        e = o
        while e < len(d) and d[e] != 0:
            e += 1
        return d[o:e].decode("ascii", "replace")

    ent = []; names = []
    for i in range(n):
        b = EO + i * ES
        tid, iid = struct.unpack_from("<2I", d, b)
        arOff = struct.unpack_from("<i", d, b + 16)[0]
        arCnt = struct.unpack_from("<i", d, b + 20)[0]
        nmOff = struct.unpack_from("<i", d, b + 24)[0]
        ent.append((tid, iid, arOff, arCnt))
        names.append(cstr(name_off + nmOff))
    return d, ent, names, arbuf_off


def tname(tid):
    return TYPE_BY_ID.get(tid, f"0x{tid:08x}")


def classify(src_type, tgt_type):
    if tgt_type in BENIGN_TARGET_TYPES:
        return "BENIGN"
    if src_type == "WeaponTemplate" and tgt_type in ("GameObject", "WeaponTemplate"):
        return "FATAL"
    # Build-menu binding (settled 2026-12-16, the first from-scratch buildable unit): a LogicCommandSet binds
    # its LogicCommand entries, and a UNIT_BUILD LogicCommand binds its <Object> GameObject, EAGERLY when the
    # command set / build menu is constructed at match start. A forward target binds to null and the engine
    # CRASHES building the menu (NOT the projectile case's silent no-launch). EA ships these backward
    # (topological), so flagging forward ones is safe — no false positives on shipped data.
    if src_type == "LogicCommandSet" and tgt_type == "LogicCommand":
        return "FATAL"
    if src_type == "LogicCommand" and tgt_type == "GameObject":
        return "FATAL"
    # Render binding (2026-12-17, the first NEW unit with a NEW model inserted into the gameplay stream):
    # a GameObject's Draw binds its <Model> W3DContainer, and a W3DContainer binds its Hierarchy +
    # Mesh/CollisionBox sub-objects, EAGERLY when the drawable is constructed. A forward target binds to
    # null and the model renders INVISIBLE — the logical object still works (selectable, moves, named),
    # the silent-null case (0011), NOT a crash. This bites precisely when 0052's auto-order drags the
    # GameObject up to precede its build LogicCommand, pushing it ahead of its own (appended-insert) model.
    # EA ships these backward (render assets precede referrers), so flagging forward ones is safe — and in
    # the gameplay stream a shipped GameObject's model lives in the render stream (cross-stream, not an
    # in-manifest edge), so only a mod's own inserted model graph is ever flagged.
    if src_type == "GameObject" and tgt_type == "W3DContainer":
        return "FATAL"
    if src_type == "W3DContainer" and tgt_type in ("W3DMesh", "W3DHierarchy", "W3DCollisionBox"):
        return "FATAL"
    return "SUSPECT"


def scan(path):
    """Scan a manifest for forward references. Returns (buckets, total_refs, n_assets) where buckets is
    {verdict: [(src_idx, src_name, src_type, tgt_idx, tgt_name, tgt_type), ...]}. Shared by the lint (main)
    and the auto-fixer (reorder_stream) so classification + graph-walk live in ONE place (invariant 3)."""
    d, ent, names, arbuf_off = load(path)
    pos = {(e[0], e[1]): i for i, e in enumerate(ent)}
    # Some references store a BASE asset type, not the concrete type the target entry is stored under — a
    # GameObject's <Model> points at the render base type 0xb22f87c9, while the W3DContainer entry is stored
    # under the W3DContainer id — so the exact (type, instance) match misses. Fall back to the instance id,
    # which IS the concrete asset's id, but ONLY when it resolves to a single entry (an ambiguous id is left
    # unresolved, never guessed). Classification always uses the TARGET's concrete stored type. Without this
    # the GameObject->model edge is invisible to the orderer, so a new unit's model lands after the GameObject
    # and binds to null -> the unit works but renders INVISIBLE (2026-12-17). Shipped gameplay-stream objects
    # point at models in the render stream (no in-stream entry), so only a mod's own inserted model resolves.
    by_iid = {}
    for i, e in enumerate(ent):
        by_iid.setdefault(e[1], []).append(i)
    buckets = {"FATAL": [], "SUSPECT": [], "BENIGN": []}
    total_refs = 0
    for i, (tid, iid, arOff, arCnt) in enumerate(ent):
        st = tname(tid)
        for k in range(arCnt):
            rt, ri = struct.unpack_from("<2I", d, arbuf_off + arOff + k * 8)
            total_refs += 1
            j = pos.get((rt, ri))
            if j is None:
                cand = by_iid.get(ri)
                j = cand[0] if cand and len(cand) == 1 else None
            if j is not None and j > i:
                tt = tname(ent[j][0])   # the target's concrete stored type (not the ref's base type)
                v = classify(st, tt)
                buckets[v].append((i, names[i], st, j, names[j], tt))
    return buckets, total_refs, len(ent)


def weak_refs(path):
    """References the compiler could not bind to a CONCRETE type, so stored under a BASE/abstract type id
    that no entry carries. The engine resolves a reference by exact (TypeId, InstanceId); a base-typed ref
    never matches its target's concrete entry, so the target loads but its referrer never finds it — a new
    unit's <Model> stored under the render base type 0xb22f87c9 (not the W3DContainer type 0xf0f08712) leaves
    the GameObject working for logic yet rendering INVISIBLE (finding 0054, 2026-12-17). Shipped/SDK-compiled
    objects are always concrete (compiled in a complete context where the target was known); only a mod's own
    OVERLAY-compiled insert, whose target wasn't in the base manifests at compile time, carries a weak ref.

    Returns [(src_idx, ref_k, byte_off, old_type, concrete_type, tgt_idx)] for every ref whose (type, id)
    matches no entry but whose INSTANCE id uniquely matches one in-stream entry — the caller retypes it to
    that entry's concrete type. A ref whose id matches no entry (genuine cross-stream, e.g. a gameplay object
    pointing at a model in the render stream) or matches several (ambiguous — never guessed) is left alone.
    byte_off is the file offset of the ref's 4-byte type field in the manifest (load() reads the whole file)."""
    d, ent, names, arbuf_off = load(path)
    pos = {(e[0], e[1]): i for i, e in enumerate(ent)}
    by_iid = {}
    for i, e in enumerate(ent):
        by_iid.setdefault(e[1], []).append(i)
    out = []
    for i, (tid, iid, arOff, arCnt) in enumerate(ent):
        for k in range(arCnt):
            boff = arbuf_off + arOff + k * 8
            rt, ri = struct.unpack_from("<2I", d, boff)
            if (rt, ri) in pos:
                continue                        # already concrete / resolvable — leave it
            cand = by_iid.get(ri)
            if cand and len(cand) == 1 and ent[cand[0]][0] != rt:
                out.append((i, k, boff, rt, ent[cand[0]][0], cand[0]))
    return out


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: check_forward_refs.py <manifest-or-prefix>")
    buckets, total_refs, n_assets = scan(sys.argv[1])
    nf, ns, nb = len(buckets["FATAL"]), len(buckets["SUSPECT"]), len(buckets["BENIGN"])
    print(f"forward-reference lint: {nf} FATAL, {ns} SUSPECT, {nb} BENIGN "
          f"(of {total_refs} refs across {n_assets} assets)")
    for v in ("FATAL", "SUSPECT", "BENIGN"):
        if not buckets[v]:
            continue
        print(f"\n== {v} ==")
        for (i, sn, st, j, tn, tt) in buckets[v]:
            print(f"  [{i:5d}] {sn}")
            print(f"        --> [{j:5d}] {tn}   (target is LATER by {j - i})")
    if nf:
        print(f"\nFAIL: {nf} fatal forward reference(s) — these will SILENTLY not launch/detonate in-game.")
        print("Fix: reorder so each target precedes its referrer (modkit/lib/reorder_stream.py), then retag_checksum.py.")
    sys.exit(1 if nf else 0)


if __name__ == "__main__":
    main()
