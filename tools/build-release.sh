#!/usr/bin/env bash
# build-release.sh — produce a self-contained OpenWrath release bundle.
#
# The result runs with NO .NET install and NO from-source build: a newcomer downloads, extracts, and
# uses `openwrath` directly. This script is the *reproducible record of how the binary is generated* —
# anyone can run it from a clean checkout of the same commit + the same .NET SDK and get the same
# engine bytes (verify with the printed SHA256SUMS). See docs/release/PROVENANCE.md and
# docs/release/SECURITY.md for the full provenance + what the binary does (spoiler: no network).
#
# What it does, transparently (no hidden steps):
#   1-2. `dotnet publish` the compiler + decompiler SELF-CONTAINED for the target RID.
#   3.   build + copy the runtime-loaded plugins (the host loads them by name, not as references).
#   4.   stage the Python CLI + tools + docs (git-tracked files only — no build junk, no EA content).
#   5.   write SHA256SUMS and a .tar.gz.
#
# CRITICAL build fact (do not "fix" to Release): the engine is built in the **Debug|x64** configuration
# because that is the one that defines **KANESWRATH** (see source/SageBinaryData/SageBinaryData.csproj).
# The stock `Release` config defines WIN32/Tiberium-Wars and does NOT compile for Kane's Wrath.
#
# Usage:   tools/build-release.sh [RID] [VERSION]
#   RID      .NET runtime identifier (default: linux-x64; e.g. win-x64, osx-x64, linux-arm64)
#   VERSION  label for the bundle (default: the short git commit)
#   OUT=<dir>  override the output dir (default: <repo>/dist)
set -euo pipefail

RID="${1:-linux-x64}"
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VERSION="${2:-$(git -C "$REPO" rev-parse --short HEAD 2>/dev/null || echo dev)}"
OUT="${OUT:-$REPO/dist}"
STAGE="$OUT/openwrath-$VERSION-$RID"
ENGINE="$STAGE/engine"
CONFIG=Debug          # == the KANESWRATH configuration (see the banner above)
PLATFORM=x64
# UNVERIFIED=1 marks a bundle that was NOT put through the byte-exact gate (tools/verify-release.sh) on
# this host — e.g. a cross-built win-x64 we can produce on Linux but cannot run the gate against. It adds
# a loud marker file, a BUILDINFO line, and an "-unverified" tarball suffix. Honest by default.
UNVERIFIED="${UNVERIFIED:-}"

command -v dotnet >/dev/null || { echo "error: dotnet SDK not found (need .NET 8+ SDK to BUILD; the result needs no .NET)"; exit 1; }

echo "OpenWrath release build"
echo "  repo:     $REPO"
echo "  commit:   $(git -C "$REPO" rev-parse HEAD 2>/dev/null || echo '(not a git checkout)')"
echo "  dirty:    $(git -C "$REPO" diff --quiet 2>/dev/null && echo no || echo 'YES — not a clean, reproducible build')"
echo "  rid:      $RID"
echo "  dotnet:   $(dotnet --version)"
echo "  config:   $CONFIG|$PLATFORM (defines KANESWRATH)"
echo "  out:      $STAGE"
echo

rm -rf "$STAGE"
mkdir -p "$ENGINE"

# Deterministic-friendly publish: self-contained runtime, no PDBs. (.NET builds are deterministic by
# default; byte-for-byte reproducibility of the engine also requires the SAME .NET SDK version above.)
# InvariantGlobalization=true: the engine only ever asks for the INVARIANT culture (it is a
# deterministic, culture-independent byte compiler), so forcing invariant mode (a) drops the libicu
# system dependency — the binary needs NOTHING but itself — and (b) is proven output-identical by the
# byte-exact gate (tools/verify-release.sh). Do not remove it without re-running that gate.
PUB=(-c "$CONFIG" -p:Platform="$PLATFORM" -r "$RID" --self-contained true
     -p:InvariantGlobalization=true
     -p:ErrorOnDuplicatePublishOutputFiles=false -p:DebugType=none -p:DebugSymbols=false
     -p:Deterministic=true --nologo -v quiet)

echo "[1/5] publish compiler (BinaryAssetBuilder), self-contained ..."
dotnet publish "$REPO/source/BinaryAssetBuilder/BinaryAssetBuilder.csproj" "${PUB[@]}" -o "$ENGINE"

echo "[2/5] publish decompiler (bab-decompile), self-contained ..."
dotnet publish "$REPO/source/bab-decompile/bab-decompile.csproj" "${PUB[@]}" -o "$ENGINE"

echo "[3/5] bundle the runtime-loaded plugins (BinaryAssetBuilder.cfg loads these by name) ..."
# The host does NOT project-reference these, so publish omits them. Build the solution (same KW config)
# and copy the managed plugin DLLs next to the host. They are pure IL (portable across RIDs); the one
# native piece (AudioCompiler's audio.dll) is Windows-only and self-skips on Linux (a benign notice).
dotnet build "$REPO/source/BinaryAssetBuilder.sln" -c "$CONFIG" -p:Platform="$PLATFORM" --nologo -v quiet
for dll in BinaryAssetBuilder.XmlCompiler BinaryAssetBuilder.W3XCompiler \
           BinaryAssetBuilder.AudioCompiler BinaryAssetBuilder.GameDataVerifier; do
  cp -f "$REPO/$CONFIG/$dll.dll" "$ENGINE/"
done
cp -f "$REPO/$CONFIG/BinaryAssetBuilder.cfg" "$ENGINE/"      # the plugin config the host reads from its dir
# Windows targets: bundle the AudioCompiler's native dep (Windows-only; absent/benign-skip on Linux).
case "$RID" in win*) [ -f "$REPO/audio.dll" ] && cp -f "$REPO/audio.dll" "$ENGINE/";; esac

echo "[4/5] stage the Python CLI + tools + docs (git-tracked only; zero EA content) ..."
# Tracked paths, current working-tree content. No source/ (binary release), no BYO xsd (user fetches),
# no build output, no game data.
( cd "$REPO" && git ls-files \
      modkit pytools tools docs onboarding schemas/kw/overlay \
      README.md SETUP.md LICENSE NOTICE.md inputs.sha256 2>/dev/null \
  | tar -cf - -T - ) | tar -xf - -C "$STAGE"

echo "[5/5] checksums + tarball ..."
( cd "$ENGINE" && find . -type f | LC_ALL=C sort | xargs sha256sum > "$STAGE/SHA256SUMS.engine" )
printf '%s\n' "$(git -C "$REPO" rev-parse HEAD 2>/dev/null || echo unknown)  commit" \
             "$RID  rid" "$(dotnet --version)  dotnet-sdk" "$VERSION  version" \
             "$([ -n "$UNVERIFIED" ] && echo no || echo 'pending (run tools/verify-release.sh)')  gate-verified-on-build-host" \
             > "$STAGE/BUILDINFO.txt"
SUFFIX=""
if [ -n "$UNVERIFIED" ]; then
  SUFFIX="-unverified"
  cat > "$STAGE/UNVERIFIED.txt" <<EOF
This $RID bundle was BUILT but NOT verified by the byte-exact round-trip gate
(tools/verify-release.sh) on the build host — that gate needs to RUN the engine,
and this binary targets a different OS than the one it was built on.

The linux-x64 release IS gate-verified byte-exact. This $RID build is provided
for convenience and is UNTESTED: verify it yourself on $RID before relying on it —
  tools/verify-release.sh <this bundle>/engine
EOF
fi
TARBALL="$OUT/openwrath-$VERSION-$RID$SUFFIX.tar.gz"
tar -C "$OUT" -czf "$TARBALL" "openwrath-$VERSION-$RID"
( cd "$OUT" && sha256sum "$(basename "$TARBALL")" > "$(basename "$TARBALL").sha256" )

echo
echo "done."
echo "  bundle:  $STAGE"
echo "  tarball: $TARBALL ($(du -h "$TARBALL" | cut -f1))"
echo "  engine:  $(du -sh "$ENGINE" | cut -f1) ($(ls "$ENGINE"/*.dll 2>/dev/null | wc -l | tr -d ' ') managed dlls + self-contained runtime)"
echo "  sha256:  $(cut -d' ' -f1 "$TARBALL.sha256")"
echo
echo "verify a published engine is byte-identical to a from-source build:  tools/verify-release.sh \"$ENGINE\""
