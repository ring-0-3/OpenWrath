#!/usr/bin/env bash
# Development environment wiring for the Kane's Wrath toolchain.
#
#   source tools/dev-env.sh
#
# This repo ships only our MIT code and git-ignores all EA / Mod-SDK data (schemas, SDK XML, base-game
# manifests) — see SETUP.md. This script re-connects a working tree to YOUR LOCAL copy of that data so the
# compiler, decompiler, and tools/roundtrip.sh "just work" during development. It:
#   1. loads machine-specific paths from tools/dev-env.local (git-ignored) if present, else uses the defaults
#      below (override any of them via dev-env.local or by exporting before sourcing);
#   2. symlinks schemas/ into the repo from your schema source if the repo copy is absent (e.g. a fresh clone);
#   3. exports KW_DATAROOT / KW_BASEMANIFESTS / KW_SCHEMA (consumed by tools/roundtrip.sh and documented in
#      SETUP.md) plus the dotnet roll-forward flags;
#   4. validates each path and prints a status line.
#
# It contains NO EA content — only paths pointing at data you already own. Safe to commit.

# Resolve repo root whether sourced from bash or zsh.
_dev_src="${BASH_SOURCE[0]:-${(%):-%x}}"
KWT_ROOT="$(cd "$(dirname "$_dev_src")/.." && pwd)"

# 1) machine-specific overrides (git-ignored)
[ -f "$KWT_ROOT/tools/dev-env.local" ] && . "$KWT_ROOT/tools/dev-env.local"

# 1b) WSL: on WSL the SDK / game data often lives on the Windows drive, reachable under /mnt/<drive>. dotnet
#     still runs INSIDE WSL (Linux) as normal — we only READ the Windows-side files over /mnt. This is an
#     ADDITIONAL fallback: it fills ONLY values you have not set (in dev-env.local or the environment) and
#     only when the native-Linux default isn't present, so native behavior is unchanged.
case "$(uname -r 2>/dev/null)" in
    *[Mm]icrosoft*|*[Ww][Ss][Ll]*) _dev_wsl=1 ;;
    *) _dev_wsl=0 ;;
esac
[ "$_dev_wsl" = 0 ] && grep -qiE 'microsoft|wsl' /proc/version 2>/dev/null && _dev_wsl=1
if [ "$_dev_wsl" = 1 ]; then
    for _drv in c d e f g h; do
        _m="/mnt/$_drv"
        [ -d "$_m" ] || continue
        if [ -z "${KW_SDK:-}" ] && [ ! -e "$HOME/kw-mod-sdk/KanesWrathXMLFiles" ]; then
            for _sub in kw-mod-sdk cnc-kw-sdk; do
                [ -e "$_m/$_sub/KanesWrathXMLFiles" ] && { KW_SDK="$_m/$_sub"; break; }
            done
        fi
        if [ -z "${KW_BASEMANIFESTS:-}" ] && [ ! -e "$HOME/kw-mod-sdk/base-manifests" ]; then
            for _sub in kw-mod-sdk/base-manifests cnc-kw-sdk/base-manifests; do
                [ -e "$_m/$_sub" ] && { KW_BASEMANIFESTS="$_m/$_sub"; break; }
            done
        fi
        if [ -z "${KW_SCHEMA_SRC:-}" ] && [ ! -e "$KWT_ROOT/schemas/kw/xsd/CnC3Types.xsd" ]; then
            for _sub in kw-mod-sdk/schemas cnc-kw-sdk/schemas; do
                [ -e "$_m/$_sub/kw/xsd/CnC3Types.xsd" ] && { KW_SCHEMA_SRC="$_m/$_sub"; break; }
            done
        fi
    done
fi

# Defaults — override in tools/dev-env.local
: "${KW_SDK:=$HOME/kw-mod-sdk}"                              # the Kane's Wrath Mod SDK checkout
: "${KW_DATAROOT:=$KW_SDK/KanesWrathXMLFiles}"              # SDK asset XML (compiler data root)
# KW_BASEMANIFESTS: pick the first NON-EMPTY base-manifests dir among known locations. An empty
# leftover dir (e.g. a half-finished `extract-manifests`) must NOT shadow the real one: an empty
# default silently resolves `-rm` to missing files, which makes the round-trip gates hard-abort
# with a spurious "INPUT DRIFT" (verify-inputs reports every baselined manifest MISSING) that reads
# like corruption but is only a path problem.
# FIRST authority: the modkit config's own resolved `base_manifests` (where `extract-manifests` writes
# and `openwrath` reads it) — the single source of truth (invariant 3), so dev + CLI never disagree.
if [ -z "${KW_BASEMANIFESTS:-}" ]; then
    _cfg_bm="$("$KWT_ROOT/modkit/openwrath" show --path base_manifests 2>/dev/null || true)"
    if [ -n "$_cfg_bm" ] && [ -d "$_cfg_bm" ] && [ -n "$(ls -A "$_cfg_bm" 2>/dev/null)" ]; then
        KW_BASEMANIFESTS="$_cfg_bm"
    fi
fi
# Fallback probe (fresh clone / no config yet): known non-empty locations, incl. the extract-manifests
# default under XDG data. An empty leftover dir must NOT shadow a real one (see note above).
if [ -z "${KW_BASEMANIFESTS:-}" ]; then
    for _bm in "${XDG_DATA_HOME:-$HOME/.local/share}/openwrath/base-manifests" \
               "$HOME/kw-mod-sdk/base-manifests" "$HOME/cnc-kw-sdk/base-manifests" \
               "$HOME/cnc-kw-godmod/base-manifests"; do
        if [ -d "$_bm" ] && [ -n "$(ls -A "$_bm" 2>/dev/null)" ]; then KW_BASEMANIFESTS="$_bm"; break; fi
    done
fi
: "${KW_BASEMANIFESTS:=$HOME/kw-mod-sdk/base-manifests}" # RefPack-decompressed base-stream manifests (-rm)
unset _cfg_bm 2>/dev/null || true
: "${KW_SCHEMA_SRC:=}"                                       # dir that CONTAINS kw/xsd/CnC3Types.xsd (for symlink)

# 2) ensure schemas/ exists in the repo (it is git-ignored, so a fresh clone won't have it)
if [ ! -e "$KWT_ROOT/schemas/kw/xsd/CnC3Types.xsd" ]; then
    if [ -n "$KW_SCHEMA_SRC" ] && [ -e "$KW_SCHEMA_SRC/kw/xsd/CnC3Types.xsd" ]; then
        ln -sfn "$KW_SCHEMA_SRC" "$KWT_ROOT/schemas"
        echo "dev-env: linked schemas/ -> $KW_SCHEMA_SRC"
    fi
fi
: "${KW_SCHEMA:=$KWT_ROOT/schemas/kw/xsd/CnC3Types.xsd}"     # root XSD passed as -sp / --schema

# 3) export for the toolchain + harness
export KW_DATAROOT KW_BASEMANIFESTS KW_SCHEMA
export DOTNET_ROLL_FORWARD=LatestMajor DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1

# 4) validate + report
_dev_ok=1
_chk() {
    if [ ! -e "$2" ]; then echo "  [MISS] $1 = $2"; _dev_ok=0
    elif [ -d "$2" ] && [ -z "$(ls -A "$2" 2>/dev/null)" ]; then echo "  [MISS] $1 = $2  (empty dir)"; _dev_ok=0
    else echo "  [ok]   $1 = $2"; fi
}
echo "dev-env: Kane's Wrath toolchain ($KWT_ROOT)"
_chk "KW_SCHEMA      " "$KW_SCHEMA"
_chk "KW_DATAROOT    " "$KW_DATAROOT"
_chk "KW_BASEMANIFESTS" "$KW_BASEMANIFESTS"
if [ "$_dev_ok" = 1 ]; then
    echo "dev-env: ready. Try:  tools/roundtrip.sh GlobalData/Armor.xml"
else
    echo "dev-env: some data is missing. Set paths in tools/dev-env.local (see tools/dev-env.local.example)."
fi
unset _dev_src _dev_ok _dev_wsl _drv _m _sub 2>/dev/null || true
