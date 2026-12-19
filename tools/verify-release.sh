#!/usr/bin/env bash
# verify-release.sh — prove a prebuilt engine is correct AND self-contained.
#
# It runs the round-trip gate (tools/roundtrip.sh — the decidable byte-exact oracle) against the given
# engine while a tripwire shadows `dotnet`: if the engine reaches for a system .NET, the run fails
# loudly. A pass means both "byte_exact=N fail=0" AND the tripwire never fired, i.e. the released
# binary produces EA-faithful bytes with no .NET installed. This is the acceptance gate for a release.
#
# Usage:  tools/verify-release.sh <engine-dir> [source.xml-relative-to-dataroot] [--only ID]
#   e.g.  tools/verify-release.sh dist/openwrath-<ver>-linux-x64/engine
set -euo pipefail

ENG="${1:?usage: verify-release.sh <engine-dir> [source-xml] [gate args...]}"; shift
SRC="${1:-GlobalData/Armor.xml}"; [ $# -gt 0 ] && shift || true
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENG="$(cd "$ENG" && pwd)"
for b in BinaryAssetBuilder bab-decompile; do
  [ -x "$ENG/$b" ] || { echo "error: $ENG/$b missing or not executable"; exit 1; }
done

# dataroot (the KW SDK) from the modkit config unless the caller overrides it; base-manifests the gate
# resolves from config itself (invariant 3 — config is the one authority).
SDK="${KW_DATAROOT:-$("$ROOT/modkit/openwrath" show --path sdk 2>/dev/null || true)}"
[ -n "$SDK" ] || { echo "error: no dataroot — run \`openwrath init\` or set KW_DATAROOT"; exit 1; }

# Tripwire: a fake `dotnet` that fails if invoked. A self-contained binary must never touch it.
SHADOW="$(mktemp -d)"; trap 'rm -rf "$SHADOW"' EXIT
printf '#!/bin/sh\necho "TRIPWIRE: the engine invoked dotnet — it is NOT self-contained" >&2\nexit 127\n' > "$SHADOW/dotnet"
chmod +x "$SHADOW/dotnet"

echo "verify-release: $ENG"
echo "  dataroot : $SDK"
echo "  dotnet   : shadowed by a tripwire (a self-contained engine must never call it)"
echo
PATH="$SHADOW:$PATH" KW_DATAROOT="$SDK" BAB="$ENG/BinaryAssetBuilder" DEC="$ENG/bab-decompile" \
  bash "$ROOT/tools/roundtrip.sh" "$SRC" "$@"
