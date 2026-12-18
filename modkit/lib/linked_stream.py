#!/usr/bin/env python3
"""linked_stream.py — the ONE in-memory model of a KW v5 LINKED asset stream (manifest+bin+relo+imp)
and the byte-faithful REPLACE / INSERT / SAVE operations over it.

Single source of truth (invariant 3) for the linked-stream edit format. `splice_asset.py` and
`insert_asset.py` are thin CLI wrappers over this, and `openwrath mod build-local`/`bake` apply MANY
overrides in ONE load->save pass through it (via `apply_many`) instead of N subprocesses that each
re-read and rewrite the whole ~400 MB stream. Every field update and byte-layout decision here mirrors
the original splice_asset.py / insert_asset.py exactly; the build's byte-identical gate (the output
.big's sha256) is the standing proof the batched pass and the old chained one still agree.

Linked manifest layout (LE): 4B prefix(isBE,isLinked,version) + 11*4B header + N*44B AssetEntry
  + AssetRefBuf + RefManNameBuf + AssetNameBuf + SrcNameBuf.
AssetEntry(44B, <4I7i>): TypeId,InstanceId,TypeHash,InstanceHash, AssetReferenceOffset,
  AssetReferenceCount, NameOffset,SourceFileNameOffset, InstanceDataSize,RelocationDataSize,ImportsDataSize.
.bin/.relo/.imp = 4B prefix + per-asset chunks concatenated in manifest order (sizes = entry idx 8/9/10).
.asset file = 32B header(TypeId,Inst,TypeHash,InstHash,InstDataSize,ReloSize,ImpSize,Zero)+inst+relo+imp.
AssetReferences = self-contained 8-byte (TypeId,InstanceId) pairs; name/src are NUL-terminated strings.
"""
import os
import struct

_EO, _ES = 48, 44                 # entries start at 48; each AssetEntry is 44 bytes
_EXTS = ("manifest", "bin", "relo", "imp")


def _rd(p):
    with open(p, "rb") as f:
        return f.read()


def manifest_entries(manifest_path):
    """Parse a v5 linked MANIFEST alone (no bin/relo/imp) into per-asset dicts — the cheap reader for
    diff / overlay discovery (loading a 2 GB `.bin` just to list entries would be wasteful). Returns
    [{'tid','iid','th','ih','name','inst','relo','imp'}], ids masked to uint32, name = the qualified
    AssetName or None. Same byte layout as `Stream.load`; this is its manifest-only projection, so the
    format knowledge lives in ONE place (invariant 3). `inst` (InstanceDataSize) > 0 marks a record the
    overlay carries REAL data for — i.e. a change — vs a zero-size entry deferred to the base chain."""
    man = _rd(manifest_path)
    hdr = struct.unpack_from("<11I", man, 4)
    ac = hdr[2]
    aro = _EO + ac * _ES
    arsz, rmsz = hdr[7], hdr[8]
    name_base = aro + arsz + rmsz                        # AssetNameBuf starts after refs + refManNames
    out = []
    for i in range(ac):
        e = struct.unpack_from("<11i", man, _EO + i * _ES)
        noff = e[6]                                      # NameOffset into AssetNameBuf (-1 => none)
        name = None
        if noff >= 0:
            p = name_base + noff
            name = man[p:man.index(b"\x00", p)].decode("latin1", "replace")
        out.append({"tid": e[0] & 0xffffffff, "iid": e[1] & 0xffffffff,
                    "th": e[2] & 0xffffffff, "ih": e[3] & 0xffffffff,
                    "name": name, "inst": e[8], "relo": e[9], "imp": e[10]})
    return out


class LinkedStream:
    """A loaded linked stream, mutated by replace()/insert() and serialized by save(). Fields are kept as
    parallel per-entry lists (chunks + ref bytes), exactly the representation splice/insert sliced into."""

    def __init__(self, prefix4, hdr, E, binC, reloC, impC, refC, pbin, prelo, pimp,
                 ref_man_name_buf, asset_name_buf, src_name_buf):
        self.prefix4 = prefix4
        self.hdr = hdr                      # 11 ints; hdr[0],hdr[1] kept verbatim
        self.E = E                          # list of 11-int entries
        self.binC, self.reloC, self.impC = binC, reloC, impC   # per-entry chunk bytes
        self.refC = refC                    # per-entry AssetReference bytes (arc*8 each)
        self.pbin, self.prelo, self.pimp = pbin, prelo, pimp    # 4B stream prefixes
        self.ref_man_name_buf = ref_man_name_buf
        self.asset_name_buf = bytearray(asset_name_buf)
        self.src_name_buf = bytearray(src_name_buf)

    # ---- load ---------------------------------------------------------------------------------------
    @classmethod
    def load(cls, stream_dir, stream):
        man = bytearray(_rd(os.path.join(stream_dir, f"{stream}.manifest")))
        binf = _rd(os.path.join(stream_dir, f"{stream}.bin"))
        relof = _rd(os.path.join(stream_dir, f"{stream}.relo"))
        impf = _rd(os.path.join(stream_dir, f"{stream}.imp"))
        hdr = list(struct.unpack_from("<11I", man, 4))
        ac = hdr[2]
        E = [list(struct.unpack_from("<11i", man, _EO + i * _ES)) for i in range(ac)]
        aro = _EO + ac * _ES
        arsz, rmsz, ansz, snsz = hdr[7], hdr[8], hdr[9], hdr[10]
        asset_ref_buf = man[aro:aro + arsz]
        ref_man_name_buf = man[aro + arsz:aro + arsz + rmsz]
        asset_name_buf = man[aro + arsz + rmsz:aro + arsz + rmsz + ansz]
        src_name_buf = man[aro + arsz + rmsz + ansz:aro + arsz + rmsz + ansz + snsz]
        if len(src_name_buf) != snsz:
            raise ValueError(f"truncated name buffers: srcNameBuf {len(src_name_buf)} != {snsz}")

        def slices(buf, sizefield):
            want = 4 + sum(e[sizefield] for e in E)
            if len(buf) != want:
                raise ValueError(f"stream buffer (field {sizefield}) is {len(buf)} B, expected {want}")
            off, out = 4, []
            for e in E:
                out.append(bytes(buf[off:off + e[sizefield]])); off += e[sizefield]
            return bytes(buf[:4]), out

        pbin, binC = slices(binf, 8)       # InstanceDataSize
        prelo, reloC = slices(relof, 9)    # RelocationDataSize
        pimp, impC = slices(impf, 10)      # ImportsDataSize
        # Each entry's refs live at its own AssetReferenceOffset (e[4]), NOT at a running cursor. The
        # buffer is not always in manifest order: EA streams happen to be (so refOff == cumulative), but
        # a community sparse overlay (e.g. the 4K addon) is not -- its real refs start partway in. A
        # sequential read there mis-associates every ref (entry N gets entry M's targets) and the engine
        # crashes wiring the asset DB. Slice by refOff; it is a byte offset, and the buffer is packed.
        refC = []
        for e in E:
            off, n = e[4], e[5] * 8         # AssetReferenceOffset, AssetReferenceCount * 8
            if off + n > arsz:
                raise ValueError(f"AssetRefBuf slice out of bounds: refOff {off}+{n} > {arsz}")
            refC.append(bytes(asset_ref_buf[off:off + n]))
        total = sum(e[5] * 8 for e in E)
        if total != arsz:
            raise ValueError(f"AssetRefBuf size mismatch: refs total {total} != {arsz}")
        return cls(bytes(man[0:4]), hdr, E, binC, reloC, impC, refC, pbin, prelo, pimp,
                   bytes(ref_man_name_buf), asset_name_buf, src_name_buf)

    # ---- helpers ------------------------------------------------------------------------------------
    def _indices(self, tid, iid):
        return [i for i, e in enumerate(self.E)
                if (e[0] & 0xffffffff) == tid and (e[1] & 0xffffffff) == iid]

    @staticmethod
    def _parse_asset(asset_bytes):
        at, ai, ath, aih, aids, ards, aimps, _zero = struct.unpack_from("<8I", asset_bytes, 0)
        if len(asset_bytes) != 32 + aids + ards + aimps:
            raise ValueError("asset length does not match its header sizes")
        inst = asset_bytes[32:32 + aids]
        relo = asset_bytes[32 + aids:32 + aids + ards]
        imp = asset_bytes[32 + aids + ards:]
        return at, ai, ath, aih, aids, ards, aimps, inst, relo, imp

    @staticmethod
    def _entry_from_compile_manifest(mf_bytes, tid, iid):
        """(entry_index, refcount, ref_bytes, name_bytes, src_name_bytes) for (tid,iid) in a compile's
        own _mod manifest — the authority for the asset's references + authored name + source name."""
        nhdr = struct.unpack_from("<11I", mf_bytes, 4)
        nac = nhdr[2]
        n_arsz, n_rmsz, n_ansz = nhdr[7], nhdr[8], nhdr[9]
        n_aro = 48 + nac * 44
        name_base = n_aro + n_arsz + n_rmsz
        src_base = name_base + n_ansz
        hits = [i for i in range(nac)
                if struct.unpack_from("<2I", mf_bytes, 48 + i * 44)[0] == tid
                and struct.unpack_from("<2I", mf_bytes, 48 + i * 44)[1] == iid]
        if len(hits) != 1:
            raise ValueError(f"asset {tid:08x}:{iid:08x} not uniquely in its compile manifest ({len(hits)})")
        zi = hits[0]
        nro, nrc = struct.unpack_from("<2i", mf_bytes, 48 + zi * 44 + 16)
        refs = bytes(mf_bytes[n_aro + nro:n_aro + nro + nrc * 8])
        nnoff, nsoff = struct.unpack_from("<2i", mf_bytes, 48 + zi * 44 + 24)

        def cstr(buf, off):
            return bytes(buf[off:buf.index(b"\x00", off)])

        return zi, nrc, refs, cstr(mf_bytes, name_base + nnoff), cstr(mf_bytes, src_base + nsoff)

    # ---- edit ops (mirror splice_asset.py / insert_asset.py exactly) --------------------------------
    def replace(self, tid, iid, asset_bytes, mf_bytes):
        """Swap an EXISTING asset's instance/relo/imp/refs + its entry sizes + InstanceHash. (TypeHash is
        intentionally NOT changed — splice keeps the stream's existing TypeHash for the type.)"""
        at, ai, ath, aih, aids, ards, aimps, inst, relo, imp = self._parse_asset(asset_bytes)
        if at != tid or ai != iid:
            raise ValueError(f"asset id {at:08x}:{ai:08x} != requested {tid:08x}:{iid:08x}")
        zs = self._indices(tid, iid)
        if len(zs) != 1:
            raise ValueError(f"replace target {tid:08x}:{iid:08x} present {len(zs)} times (want 1)")
        z = zs[0]
        _zi, nrc, refs, _nm, _src = self._entry_from_compile_manifest(mf_bytes, tid, iid)
        self.binC[z], self.reloC[z], self.impC[z], self.refC[z] = inst, relo, imp, refs
        self.E[z][8], self.E[z][9], self.E[z][10] = aids, ards, aimps
        self.E[z][5] = nrc           # AssetReferenceCount
        self.E[z][3] = aih           # InstanceHash
        return z

    def insert(self, asset_bytes, mf_bytes, source_label=None, type_hash=None):
        """Append a NEW asset (id must not already exist). Pure append — every existing entry keeps its
        offsets and bytes. NameOffset/SourceFileNameOffset point at the current ends of the name buffers;
        AssetReferenceOffset is finalized in save() (cumulative), which reproduces the appended-at-end value."""
        at, ai, ath, aih, aids, ards, aimps, inst, relo, imp = self._parse_asset(asset_bytes)
        if self._indices(at, ai):
            raise ValueError(f"{at:08x}:{ai:08x} already present — use replace(), not insert()")
        _zi, nrc, refs, name_bytes, raw_src = self._entry_from_compile_manifest(mf_bytes, at, ai)
        if source_label is not None:
            src_bytes = source_label.encode("latin1", "replace")
        else:
            src_bytes = os.path.basename(raw_src.decode("latin1", "replace")).encode("latin1", "replace")
        entry_th = (type_hash if type_hash is not None else ath) & 0xffffffff
        new_entry = [at, ai, entry_th, aih,
                     0,                               # AssetReferenceOffset — recomputed in save()
                     nrc,
                     len(self.asset_name_buf),        # NameOffset = current end
                     len(self.src_name_buf),          # SourceFileNameOffset = current end
                     aids, ards, aimps]
        self.E.append(new_entry)
        self.binC.append(inst); self.reloC.append(relo); self.impC.append(imp)
        self.refC.append(refs)
        self.asset_name_buf += name_bytes + b"\x00"
        self.src_name_buf += src_bytes + b"\x00"
        return len(self.E) - 1

    # ---- save ---------------------------------------------------------------------------------------
    def save(self, out_dir, stream):
        os.makedirs(out_dir, exist_ok=True)
        cum = 0                                       # recompute cumulative AssetReferenceOffset (idx 4)
        for e, rc in zip(self.E, self.refC):
            if len(rc) != e[5] * 8:
                raise ValueError(f"ref chunk/len mismatch for {e[0] & 0xffffffff:08x}:{e[1] & 0xffffffff:08x}")
            e[4] = cum
            cum += len(rc)
        asset_ref_buf = b"".join(self.refC)
        hdr = list(self.hdr)
        hdr[2] = len(self.E)                          # AssetCount
        hdr[3] = sum(e[8] for e in self.E)            # TotalInstanceDataSize
        hdr[4] = max(e[8] for e in self.E)            # MaxBinaryChunkSize
        hdr[5] = max(e[9] for e in self.E)            # MaxRelocationChunkSize
        hdr[6] = max(e[10] for e in self.E)           # MaxImportsChunkSize
        hdr[7] = len(asset_ref_buf)                   # AssetReferenceBufferSize
        hdr[8] = len(self.ref_man_name_buf)           # ReferenceManifestNameBufferSize
        hdr[9] = len(self.asset_name_buf)             # AssetNameBufferSize
        hdr[10] = len(self.src_name_buf)              # SourceFileNameBufferSize
        out = bytearray(self.prefix4)
        out += struct.pack("<11I", *[h & 0xffffffff for h in hdr])
        for e in self.E:
            out += struct.pack("<4I7i", e[0] & 0xffffffff, e[1] & 0xffffffff, e[2] & 0xffffffff,
                               e[3] & 0xffffffff, e[4], e[5], e[6], e[7], e[8], e[9], e[10])
        out += asset_ref_buf
        out += self.ref_man_name_buf
        out += self.asset_name_buf
        out += self.src_name_buf
        with open(os.path.join(out_dir, f"{stream}.manifest"), "wb") as f:
            f.write(out)
        with open(os.path.join(out_dir, f"{stream}.bin"), "wb") as f:
            f.write(self.pbin + b"".join(self.binC))
        with open(os.path.join(out_dir, f"{stream}.relo"), "wb") as f:
            f.write(self.prelo + b"".join(self.reloC))
        with open(os.path.join(out_dir, f"{stream}.imp"), "wb") as f:
            f.write(self.pimp + b"".join(self.impC))

    def complete(self, out_dir, stream):
        """True iff all four linked files exist in out_dir (a partial write fails opaquely downstream)."""
        return all(os.path.exists(os.path.join(out_dir, f"{stream}.{ext}")) for ext in _EXTS)


def apply_many(stream_dir, out_dir, stream, replaces, inserts, source_label=None, type_hashes=None):
    """Apply every REPLACE then every INSERT in ONE load->save pass (the batched build splice).
      replaces: iterable of (tid, iid, asset_path, manifest_path)
      inserts:  iterable of (tid, iid, asset_path, manifest_path)
    Order within each list is preserved, so inserts append names/refs in the same order the old chained
    inserts did -> byte-identical output. `type_hashes` maps tid -> TypeHash to adopt for an inserted type.
    Returns the out_dir."""
    type_hashes = type_hashes or {}
    ls = LinkedStream.load(stream_dir, stream)
    for tid, iid, af, mf in replaces:
        ls.replace(tid, iid, _rd(af), _rd(mf))
    for tid, iid, af, mf in inserts:
        ls.insert(_rd(af), _rd(mf), source_label=source_label, type_hash=type_hashes.get(tid))
    ls.save(out_dir, stream)
    return out_dir
