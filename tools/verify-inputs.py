#!/usr/bin/env python3
"""Input-integrity preflight for OpenWrath's bring-your-own (BYO) data.

The round-trip harness proves our OUTPUT matches shipped bytes, but nothing checks that the INPUTS
(schemas, base-stream manifests) are the pristine ground truth the oracle silently assumes. That
assumption is the hole finding 0013 fell through: a BYO schema was edited in place and a "verified"
result then quietly rested on the edit. This tool closes it, symmetric with the output gate.

  tools/verify-inputs.py --baseline     # (re)generate inputs.sha256 from the resolved BYO set
  tools/verify-inputs.py                 # verify the BYO set against inputs.sha256; nonzero on drift

inputs.sha256 holds HASHES ONLY (no EA content), so it lives in git as our own file. The baseline is
only as trustworthy as the set it is generated from -- generate it ONLY against a verified-clean set
(official SDK for shared SAGE types; Steam-verified game data for KW-specific truth), NEVER from a tree
you have been editing. --baseline refuses unless you pass --i-verified-this-set-is-clean, so it can't
seed silently from a dirty tree (CLAUDE.md invariant 4).

Roots are resolved from the same environment tools/dev-env.sh exports (KW_SCHEMA / KW_BASEMANIFESTS),
plus the in-repo base-stream/ if present; nothing about any one machine is baked in.
"""
import argparse
import hashlib
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BASELINE = REPO / "inputs.sha256"
# Lines in the manifest: "<sha256>  <label>:<relative-path>" (two spaces, label-namespaced path).
SEP = "  "

# Exit codes — stable, so the round-trip gates can wire this in unambiguously. DRIFT is deliberately
# NOT 1 or 2 (argparse itself exits 2 on a bad flag; an uncaught error exits 1), so a preflight that
# hard-aborts ONLY on DRIFT can never be tricked into aborting by an unrelated failure.
EXIT_OK = 0          # baseline present and every input matches
EXIT_NO_BASELINE = 3  # no inputs.sha256 yet -> caller should warn and continue (pre-clean-set)
EXIT_NO_ROOTS = 4     # no BYO roots resolved -> caller should warn and continue
EXIT_DRIFT = 5        # baseline present and an input differs -> caller should HARD-ABORT


def _config_base_manifests():
    """The modkit config's resolved `base_manifests`, via the ONE accessor (`openwrath show --path`,
    invariant 3) — never by re-parsing the TOML here. None if the CLI/config is unavailable."""
    import subprocess
    ow = REPO / "modkit" / "openwrath"
    if not ow.exists():
        return None
    try:
        r = subprocess.run([str(ow), "show", "--path", "base_manifests"],
                           capture_output=True, text=True, timeout=30)
    except Exception:
        return None
    val = r.stdout.strip()
    return val if (r.returncode == 0 and val) else None


def _resolve_roots():
    """(label, base_dir) for each BYO input tree, resolved from env + repo layout. Missing ones are
    skipped with a note -- a partial clean set still gets a partial, honest baseline."""
    roots = []
    # Schema tree: KW_SCHEMA points at .../kw/xsd/CnC3Types.xsd; hash the whole kw schema dir.
    schema = os.environ.get("KW_SCHEMA")
    schema_dir = None
    if schema:
        p = Path(schema)
        # walk up to the 'kw' directory (…/schemas/kw/xsd/CnC3Types.xsd -> …/schemas/kw)
        for anc in p.parents:
            if anc.name == "kw":
                schema_dir = anc
                break
    if schema_dir is None:
        cand = REPO / "schemas" / "kw"
        if cand.exists():
            schema_dir = cand
    if schema_dir and schema_dir.exists():
        roots.append(("schema", schema_dir.resolve()))
    # Base-stream manifests (RefPack-decompressed), the -rm ground truth. Resolve the SAME way the
    # round-trip gates resolve their `-rm`: an explicit KW_BASEMANIFESTS override wins, else the modkit
    # config's own `base_manifests` (the single authority — and what the compiler itself uses). Falling
    # back to the config is what stops a spurious "INPUT DRIFT / all MISSING" when the env isn't exported.
    bm = os.environ.get("KW_BASEMANIFESTS") or _config_base_manifests()
    if bm and Path(bm).exists():
        roots.append(("base-manifests", Path(bm).resolve()))
    # In-repo base-stream fixtures, if the user keeps them here.
    bs = REPO / "base-stream"
    if bs.exists():
        roots.append(("base-stream", bs.resolve()))
    return roots


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _hash_tree(label, base):
    """{"<label>:<relpath>": "<sha256>"} for every regular file under base (symlinks resolved,
    deterministic order). Skips nothing -- coverage is honest."""
    out = {}
    for dirpath, dirnames, filenames in os.walk(base, followlinks=True):
        dirnames.sort()
        # The schema root is schemas/kw, whose xsd/ subtree is BYO (gitignored) and IS the pinned baseline.
        # Two siblings under it are NOT part of that baseline and must be skipped here:
        #   overlay/ -- OpenWrath's OWN, tracked schema-overlay content (not a BYO input);
        #   xml/     -- EA's OPT-IN authoring XML (the `sdk` input, placed by `fetch-sdk --with-xml`), which is
        #               needed only to COMPILE and is deliberately NOT in the schema baseline (it has no pinned
        #               source and may be a community repackage). Excluding it keeps the schema verify about the
        #               xsd tree alone, so --with-xml stops reading as drift. (invariant 4: a genuine xsd mismatch
        #               still refuses; only these two owned/opt-in siblings are excluded.)
        if label == "schema" and Path(dirpath) == Path(base):
            for sib in ("overlay", "xml"):
                if sib in dirnames:
                    dirnames.remove(sib)
        for name in sorted(filenames):
            full = Path(dirpath) / name
            if not full.is_file():
                continue
            rel = full.resolve().relative_to(base).as_posix()
            out[f"{label}:{rel}"] = _sha256(full)
    return out


def _collect(roots):
    collected = {}
    for label, base in roots:
        collected.update(_hash_tree(label, base))
    return collected


def _read_baseline():
    entries = {}
    with open(BASELINE, "r", encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            if not line or line.startswith("#"):
                continue
            digest, _, key = line.partition(SEP)
            if not key:
                raise ValueError(f"malformed baseline line: {line!r}")
            entries[key] = digest
    return entries


def _label_of(key):
    """The root label of a baseline key ('schema:xsd/Foo.xsd' -> 'schema')."""
    return key.split(":", 1)[0]


def _write_baseline(entries):
    labels = sorted({_label_of(k) for k in entries})
    lines = [
        "# inputs.sha256 -- OpenWrath bring-your-own input baseline. Hashes only, no EA content.",
        "# Generated by tools/verify-inputs.py --baseline against a VERIFIED-CLEAN set.",
        "# Format: <sha256>  <label>:<relative-path>. Roots: " + ", ".join(labels) + ".",
    ]
    if "schema" in labels:
        # The `schema` root is baselined from EA's OFFICIAL, PUBLISHED KW Mod SDK schema (pristine; the 2
        # authoring completions EA omits live in the tracked schemas/kw/overlay/, applied at schema-load, so the
        # BYO xsd tree stays byte-identical to EA-official). The authoritative pinned commit is in `openwrath
        # fetch-sdk` (modkit/openwrath) -- that command fetches this exact source and verifies against this file.
        lines.append("# schema root source: EA-official electronicarts/CnC_Modding_Support 'Kanes Wrath/Schemas/' "
                     "(GPL v3, archived); pinned commit in `openwrath fetch-sdk`.")
    for key in sorted(entries):
        lines.append(f"{entries[key]}{SEP}{key}")
    BASELINE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def cmd_baseline(args):
    if not args.i_verified_this_set_is_clean:
        sys.exit(
            "refusing to generate a baseline without --i-verified-this-set-is-clean.\n"
            "The baseline is only as trustworthy as the set it is generated from. Point this at a\n"
            "freshly re-downloaded SDK / Steam-verified game data -- NOT a tree you have been editing\n"
            "(CLAUDE.md invariant 4). Then re-run with the flag.")
    roots = _resolve_roots()
    if args.root:
        roots = [r for r in roots if r[0] in args.root]
    if not roots:
        sys.exit("no BYO input roots resolved"
                 + (f" for --root {','.join(args.root)}" if args.root else "")
                 + " (set KW_SCHEMA / KW_BASEMANIFESTS; see tools/dev-env.sh).")
    entries = _collect(roots)
    if args.root:
        # PARTIAL reseed: regenerate ONLY the requested root(s), and PRESERVE every existing baseline entry
        # for the other labels (e.g. reseed `schema` from pristine EA without touching `base-manifests`, which
        # can only be regenerated from an installed game). Never seed the preserved labels from the current tree.
        regen = set(args.root)
        preserved = {}
        if BASELINE.exists():
            preserved = {k: v for k, v in _read_baseline().items() if _label_of(k) not in regen}
        entries = {**preserved, **entries}
    _write_baseline(entries)
    regen_labels = sorted(set(args.root)) if args.root else sorted({l for l, _ in roots})
    print(f"wrote {BASELINE.relative_to(REPO)} : {len(entries)} files"
          + (f" (regenerated root(s): {', '.join(regen_labels)}; other roots preserved)" if args.root else
             f" across {len(roots)} root(s) [{', '.join(l for l, _ in roots)}]") + ".")
    print("Commit it. From now on `tools/verify-inputs.py` refuses on any drift from this set.")
    return 0


def cmd_verify(args):
    if not BASELINE.exists():
        print(f"no {BASELINE.relative_to(REPO)} yet -- input integrity is NOT being enforced. Generate it "
              f"against a clean set:\n  tools/verify-inputs.py --baseline --i-verified-this-set-is-clean",
              file=sys.stderr)
        return EXIT_NO_BASELINE
    roots = _resolve_roots()
    if args.root:
        roots = [r for r in roots if r[0] in args.root]
    if not roots:
        print("no BYO input roots resolved"
              + (f" for --root {','.join(args.root)}" if args.root else "")
              + " (set KW_SCHEMA / KW_BASEMANIFESTS; see tools/dev-env.sh).", file=sys.stderr)
        return EXIT_NO_ROOTS
    expected = _read_baseline()
    if args.root:
        # Scope the check to the requested root(s): only compare baseline entries for those labels, so a
        # schema-only env (no base-manifests resolved) can verify `schema` alone without false MISSINGs.
        expected = {k: v for k, v in expected.items() if _label_of(k) in args.root}
    actual = _collect(roots)
    exp_keys, act_keys = set(expected), set(actual)
    missing = sorted(exp_keys - act_keys)          # in baseline, gone from disk
    added = sorted(act_keys - exp_keys)             # on disk, not in baseline
    changed = sorted(k for k in (exp_keys & act_keys) if expected[k] != actual[k])

    if not (missing or added or changed):
        print(f"inputs OK: {len(actual)} files match {BASELINE.relative_to(REPO)}.")
        return EXIT_OK

    print(f"INPUT DRIFT vs {BASELINE.relative_to(REPO)} -- a BYO input differs from the verified-clean "
          f"baseline.", file=sys.stderr)
    for k in changed:
        print(f"  CHANGED  {k}", file=sys.stderr)
    for k in missing:
        print(f"  MISSING  {k}", file=sys.stderr)
    for k in added:
        print(f"  ADDED    {k}", file=sys.stderr)
    print("\nA 'verified' result must not rest on a mutated input (finding 0013/0014). Restore the "
          "pristine file, or -- if this drift is intended (a genuine KW schema update) -- re-baseline "
          "against the clean set.", file=sys.stderr)
    return EXIT_DRIFT


def main(argv=None):
    ap = argparse.ArgumentParser(description="OpenWrath BYO input-integrity preflight.")
    ap.add_argument("--baseline", action="store_true",
                    help="(re)generate inputs.sha256 from the resolved BYO set (requires the clean-set flag).")
    ap.add_argument("--i-verified-this-set-is-clean", action="store_true",
                    help="affirm the resolved set is a freshly verified-clean source; required by --baseline.")
    ap.add_argument("--root", action="append", metavar="LABEL",
                    help="limit to this BYO root label (repeatable), e.g. --root schema. On verify, only that "
                         "label's baseline entries are compared; on --baseline, only that label is regenerated "
                         "and the other labels' entries are preserved. Omit to cover all resolved roots.")
    args = ap.parse_args(argv)
    return cmd_baseline(args) if args.baseline else cmd_verify(args)


if __name__ == "__main__":
    sys.exit(main())
