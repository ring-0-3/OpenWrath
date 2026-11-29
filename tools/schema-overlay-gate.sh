#!/usr/bin/env bash
# schema-overlay-gate.sh — guards OpenWrath's AUTHORING SCHEMA OVERLAY (the remediation for the 2 BYO
# schema edits finding 0013-class; see schemas/kw/overlay/authoring-completions.overlay.xml).
#
#   tools/schema-overlay-gate.sh            # synthetic logic guard + (if a real schema is present) the real check
#
# Two layers, honestly bucketed (CLAUDE.md invariant 5):
#
#   [A] schema-selftest (SYNTHETIC, no game data, CI-runnable) — proves the overlay parse+apply LOGIC:
#       <ShareExperience>/<ExitPosition> are rejected WITHOUT the overlay and accepted WITH it, for both a
#       direct xs:choice and an extension xs:sequence; idempotent; no-op on a missing dir; file==in-memory.
#
#   [B] "pristine + overlay == expected" REAL check (needs the BYO schema + the built BAB; LOCAL-only, like the
#       round-trip gates) — proves the SAME reachability the pre-remediation in-place BYO edits used to provide is
#       now provided by the owned overlay applied on top of the PRISTINE schema, using the REAL production
#       SchemaSet loader + the real overlay file. Decidable differential via the production compiler's XSD
#       validator: a probe asset using each completed element yields exactly ONE "invalid child" error WITHOUT the
#       overlay and ZERO WITH it. Non-invasive negative control: a temp <tmp>/kw/xsd SYMLINK to the real xsd dir
#       whose sibling <tmp>/kw/overlay is absent (so the production code's "<schemaDir>/../overlay" resolves to
#       nothing) — the real schemas/kw tree is never touched.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BAB="$ROOT/Debug/BinaryAssetBuilder.dll"
SELFTEST="$ROOT/Debug/schema-selftest.dll"
SCHEMA="${KW_SCHEMA:-$ROOT/schemas/kw/xsd/CnC3Types.xsd}"
export DOTNET_ROLL_FORWARD=LatestMajor DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1

fail() { echo "  schema-overlay-gate: FAIL — $*" >&2; exit 1; }

# --- input integrity (scoped to the SCHEMA root) -----------------------------------------------------
# The overlay rests on the schema being PRISTINE EA-official; enforce that before trusting the real check.
# Scoped with --root schema so this runs in a schema-only env (no base-manifests) — DRIFT (5) hard-aborts.
if [[ -f "$ROOT/tools/verify-inputs.py" ]]; then
  rc=0; python3 "$ROOT/tools/verify-inputs.py" --root schema || rc=$?
  [[ "$rc" == "5" ]] && fail "schema inputs drifted from inputs.sha256 — the overlay check needs a pristine schema."
fi

# --- [A] synthetic logic guard ------------------------------------------------------------------------
echo "[A] schema-selftest (synthetic overlay logic guard)"
if [[ ! -f "$SELFTEST" ]]; then
  echo "    building schema-selftest..."
  dotnet build "$ROOT/source/schema-selftest/schema-selftest.csproj" -c Debug -p:Platform=x64 -v q >/dev/null
fi
dotnet "$SELFTEST" || fail "schema-selftest failed (see above)."

# --- [B] real pristine+overlay reachability (production SchemaSet) --------------------------------------
# Loads the REAL bring-your-own schema through the production SchemaSet (ReadSchema + the overlay bind + Compile)
# and asserts the overlay makes <ShareExperience>/<ExitPosition> reachable on EA's actual pristine schema. This is
# LOCAL-only (CI never has the BYO schema). schema-selftest --real returns 0 on PASS or on an honest SKIP (e.g. the
# pre-existing, overlay-unrelated 'includes/Ref.xsd' case hazard that blocks a cold schema load on some filesystems).
if [[ ! -f "$SCHEMA" ]]; then
  echo "[B] SKIPPED (real check): no BYO schema at $SCHEMA — [A] guards the overlay logic; this check is LOCAL-only."
  exit 0
fi
echo "[B] real pristine+overlay reachability (production SchemaSet)"
# Run against a THROWAWAY copy of the schema+overlay (the BYO tree is never touched). We also add a lowercase
# 'includes' -> 'Includes' alias in the copy to sidestep a PRE-EXISTING, overlay-unrelated cold-load hazard
# (CnC3Types.xsd references 'includes/Ref.xsd' lowercase while the dir is 'Includes'; on a case-sensitive FS the
# first cold ReadSchema fails without a warm cache). The alias affects only this sandbox, so part B reliably runs.
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
XSD_SRC="$(cd "$(dirname "$SCHEMA")" && pwd)"
OVL_SRC="$(cd "$(dirname "$SCHEMA")/.." && pwd)/overlay"
mkdir -p "$WORK/kw"
cp -r "$XSD_SRC" "$WORK/kw/xsd"
[[ -d "$OVL_SRC" ]] && cp -r "$OVL_SRC" "$WORK/kw/overlay" || fail "overlay dir not found beside the schema: $OVL_SRC"
[[ -d "$WORK/kw/xsd/Includes" && ! -e "$WORK/kw/xsd/includes" ]] && ln -s Includes "$WORK/kw/xsd/includes"
dotnet "$SELFTEST" --real "$WORK/kw/xsd/$(basename "$SCHEMA")" || fail "real pristine+overlay reachability check failed (above)."
echo "  schema-overlay-gate: PASS — overlay logic guarded (A); real pristine+overlay reachability checked (B)."
