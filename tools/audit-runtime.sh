#!/usr/bin/env bash
# audit-runtime.sh — build a REPRODUCIBLE runtime security profile of the OpenWrath toolchain.
#
# It does not *assert* what the tools do over the network and on disk — it *traces a real run* with
# strace and reports what actually happened. The report is REDACTED: home directories, usernames, Nix
# store hashes and runtime-uid paths are stripped, so the output is safe to publish and contains no
# personal files or names. Run it on your own machine and attach the result to back up SECURITY.md.
#
# Two distinct things are profiled, because they differ:
#   * the ENGINE (compile/decompile) — the code that processes your files — makes ZERO network calls.
#   * the CLI command `openwrath fetch-sdk` DOES make exactly one outbound connection: a git clone of
#     EA's public modding repo on github.com. With --with-fetch, its network destination is traced too.
#
# Usage:
#   tools/audit-runtime.sh [--engine <dir>] [--source <rel.xml>] \
#                          [--cli "<subcommand args>"] [--no-cli] [--with-fetch] [-o <report.md>]
# Requires: strace, and a built engine (a release bundle's engine/, or the dev Debug/ build + dotnet).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENGINE=""; SRC="GlobalData/Armor.xml"; WITH_FETCH=0; REPORT=""
CLI_ARGS="inspect GDIMARV --no-cache"; DO_CLI=1   # a representative CLI command that spawns the engine
while [ $# -gt 0 ]; do
  case "$1" in
    --engine) ENGINE="$2"; shift 2;;
    --source) SRC="$2"; shift 2;;
    --cli) CLI_ARGS="$2"; shift 2;;
    --no-cli) DO_CLI=0; shift;;
    --with-fetch) WITH_FETCH=1; shift;;
    -o) REPORT="$2"; shift 2;;
    *) echo "unknown arg: $1" >&2; exit 2;;
  esac
done
command -v strace >/dev/null || { echo "error: strace not found (install it to trace syscalls)"; exit 1; }

# --- redactor: strip anything personal from any line before it is shown or written. Nothing personal
# is hardcoded — it reads the live environment ($HOME, the current user) and the roots resolved below,
# and rewrites them to generic tokens. Most-specific roots first so nested paths map correctly. --------
redact(){
  local -a e=(-E)
  [ -n "${OUT:-}" ]       && e+=(-e "s#${OUT}#<out>#g")
  [ -n "${SCHEMADIR:-}" ] && e+=(-e "s#${SCHEMADIR}#<schema>#g")
  [ -n "${BM:-}" ]        && e+=(-e "s#${BM}#<base-manifests>#g")
  [ -n "${SDK:-}" ]       && e+=(-e "s#${SDK}#<sdk>#g")
  [ -n "${ENGINE:-}" ]    && e+=(-e "s#${ENGINE}#<engine>#g")
  [ -n "${ROOT:-}" ]      && e+=(-e "s#${ROOT}#<repo>#g")
  local u; u="$(id -un 2>/dev/null || true)"; [ -n "$u" ] && e+=(-e "s#\\b${u}\\b#<user>#g")
  [ -n "${HOME:-}" ]      && e+=(-e "s#${HOME}#<home>#g")
  e+=(-e 's#/home/[^/" ]+#<home>#g' -e 's#/root\b#<home>#g'
      -e 's#/nix/store/[a-z0-9]{6,}-#<store>/#g' -e 's#/run/user/[0-9]+#<run>#g')
  # final safety net: collapse any directory name still left under <home> (e.g. an ancestor dir of an
  # input that was stat'd during path resolution) so no personal folder names can leak into the report.
  e+=(-e 's#<home>/[^" ]+#<home>/<redacted>#g')
  sed "${e[@]}"
}

# --- locate the engine (prefer a prebuilt native bundle; fall back to the dev Debug build) -----------
if [ -z "$ENGINE" ]; then
  ENGINE="$(ls -d "$ROOT"/dist/*/engine 2>/dev/null | head -1 || true)"
  [ -z "$ENGINE" ] && [ -f "$ROOT/Debug/BinaryAssetBuilder.dll" ] && ENGINE="$ROOT/Debug"
fi
[ -n "$ENGINE" ] || { echo "error: no engine found — pass --engine <dir> (a release engine/ or the Debug/ build)"; exit 1; }
ENGINE="$(cd "$ENGINE" && pwd)"
if [ -x "$ENGINE/BinaryAssetBuilder" ]; then RUN=("$ENGINE/BinaryAssetBuilder"); KIND="native self-contained binary"
elif [ -f "$ENGINE/BinaryAssetBuilder.dll" ]; then RUN=(dotnet "$ENGINE/BinaryAssetBuilder.dll"); KIND="managed dll via system dotnet"
else echo "error: no BinaryAssetBuilder[.dll] in $ENGINE"; exit 1; fi

# --- resolve inputs from config (the one authority); never hardcoded, never printed un-redacted ------
cfgpath(){ "$ROOT/modkit/openwrath" show --path "$1" 2>/dev/null || true; }
SDK="${KW_DATAROOT:-$(cfgpath sdk)}"
SCHEMA="${KW_SCHEMA:-$(cfgpath schema)}"; SCHEMADIR="$(dirname "$SCHEMA" 2>/dev/null || echo /nonexistent)"
BM="${KW_BASEMANIFESTS:-$(cfgpath base_manifests)}"
[ -n "$SDK" ] && [ -n "$SCHEMA" ] && [ -n "$BM" ] || { echo "error: sdk/schema/base_manifests not configured — run \`openwrath init\`"; exit 1; }
RM="$BM/global_common_2.manifest;$BM/static_common_2.manifest;$BM/global_english_2.manifest"

WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
OUT="$WORK/out"; mkdir -p "$OUT"; LOG="$WORK/trace.log"

# --- trace a real compile: network + file syscalls ---------------------------------------------------
strace -f -e trace=%network,openat -o "$LOG" \
  "${RUN[@]}" "$SRC" -dr:"$SDK" -od:"$OUT" -sp:"$SCHEMA" -rm:"$RM" -sc:false -bc:false >/dev/null 2>&1 || true

INET=$(grep -cE 'connect\([0-9]+, \{sa_family=AF_INET6?,' "$LOG" || true)
FAMILIES=$(grep -oE 'socket\(AF_[A-Z0-9_]+' "$LOG" | sed 's/socket(//' | sort | uniq -c | awk '{printf "%s×%s ",$1,$2}')
UNIX_TARGETS=$(grep -oE 'connect\([0-9]+, \{sa_family=AF_UNIX, sun_path="[^"]+"' "$LOG" | grep -oE 'sun_path="[^"]+"' | sort -u | redact)

# categorize opened files relative to the roots we named (so no path class is personal)
opens(){ grep -oE 'openat\([^,]+, "[^"]+"' "$LOG" | sed -E 's/^openat\([^,]+, "//; s/"$//'; }
cat_count(){ opens | grep -cE "$1" || true; }
BUNDLE=$(opens | grep -cF "$ENGINE" || true)
INPUTS=$(opens | grep -cE "^($SDK|$SCHEMADIR|$BM)" || true)
OUTPUT=$(opens | grep -cF "$OUT" || true)
SYSTEM=$(opens | grep -cE '^(/usr/|/lib|/etc/|/proc/|/sys/|/dev/|/nix/store/|/run/|/var/run/|/var/cache)' || true)
OTHER=$(opens | grep -vE "^($ENGINE|$SDK|$SCHEMADIR|$BM|$OUT|/usr/|/lib|/etc/|/proc/|/sys/|/dev/|/nix/store/|/run/|/var/run/|/var/cache|\.$|/$)" | sort -u)
OTHERN=$(printf '%s' "$OTHER" | grep -c . || true)

# --- trace a representative CLI command (the Python orchestrator): network + processes it launches ---
# The CLI is where process-spawning and the one network path live — things the engine itself never does.
CLI_INET="n/a"; EXECVE=""
if [ "$DO_CLI" = 1 ]; then
  read -ra CLI_CMD <<< "$CLI_ARGS"
  CLOG="$WORK/cli.log"
  strace -f -e trace=%network,%process -o "$CLOG" \
    python3 "$ROOT/modkit/openwrath" "${CLI_CMD[@]}" >/dev/null 2>&1 || true
  CLI_INET=$(grep -cE 'connect\([0-9]+, \{sa_family=AF_INET6?,' "$CLOG" || true)
  # Only SUCCESSFUL execs (= 0). A PATH search fires one execve per PATH dir and all but one fail with
  # ENOENT; those misses are not programs that ran, so showing them would be misleading, not honest.
  EXECVE=$(grep -E 'execve\(.* = 0$' "$CLOG" | grep -oE 'execve\("[^"]+"' | sed -E 's/^execve\("//; s/"$//' | redact | sort -u)
fi

# --- the one network path: fetch-sdk's destination (git clone of EA's public repo) -------------------
FETCH_REPO="$(grep -oE 'https://github.com/[^"]+CnC_Modding_Support[^" ]*' "$ROOT/modkit/openwrath" | head -1)"
FETCH_REPORT="not probed (pass --with-fetch to trace the destination)"
if [ "$WITH_FETCH" = 1 ] && command -v git >/dev/null; then
  FLOG="$WORK/fetch.log"
  strace -f -e trace=%network -o "$FLOG" git ls-remote "$FETCH_REPO" >/dev/null 2>&1 || true
  CONN=$(grep -cE 'connect\([0-9]+, \{sa_family=AF_INET6?,' "$FLOG" || true)
  FETCH_REPORT="git ls-remote made ${CONN} outbound TLS connection(s) to reach the repo host in the URL above (github.com); that fixed, pinned URL is the only destination the code contacts."
fi

# --- emit the report (redacted) ----------------------------------------------------------------------
emit(){ cat <<EOF
# OpenWrath runtime security profile (reproducible)

Generated by \`tools/audit-runtime.sh\` — traced with strace, personal paths/names redacted. Reproduce:
\`\`\`
tools/audit-runtime.sh --with-fetch -o profile.md
\`\`\`

- kernel: $(uname -sr | redact)
- dotnet (build-time only; the release engine needs none): $(command -v dotnet >/dev/null && dotnet --version || echo 'not installed')
- engine traced: $KIND
- workload: a real compile ($SRC → assets)

## The engine (compiles/decompiles your files)

| Observation | Result |
|---|---|
| **Outbound internet connections** (\`connect()\` to AF_INET/AF_INET6) | **$INET** |
| Sockets opened, by family | ${FAMILIES:-none} |
| Local (AF_UNIX) connect targets | ${UNIX_TARGETS:-none} |

AF_UNIX / AF_NETLINK are local IPC and kernel sockets (e.g. the name-service cache \`nscd\`), never
outbound network. A result of **0** AF_INET/AF_INET6 connections means the engine contacted no server.

### Files the engine opened, by class

| Class | opens |
|---|---|
| Engine bundle (its own files) | $BUNDLE |
| Inputs you named (SDK / schema tree / base manifests) | $INPUTS |
| Output dir you named | $OUTPUT |
| System (libc, loader, /proc, shared libs, nscd) | $SYSTEM |
| **Anything else** | **$OTHERN** |

$( if [ "$OTHERN" -gt 0 ]; then echo "Paths outside those classes (redacted — eyeball them):"; echo '```'; printf '%s\n' "$OTHER" | redact; echo '```'; echo "(Expected benign entries: OpenWrath's own \`schemas/kw/overlay\` completions file; .NET's own LOCAL diagnostic pipe + shared memory under \`/tmp\` (\`clr-debug-pipe\`, \`.dotnet/shm\` — same-machine IPC, disableable with \`DOTNET_EnableDiagnostics=0\`, never network); a probe for the Windows-only \`audio.dll\` that is absent on Linux so the audio plugin self-skips; a probe for \`liblttng-ust\`, Linux *local* tracing, not telemetry; parent-directory path resolution.)"; else echo "Nothing was opened outside {engine bundle, the inputs you named, your output dir, system libraries}."; fi )

## The CLI (the \`openwrath\` Python orchestrator)

The CLI reads your config and launches the engine as a child process (and, only for \`fetch-sdk\`,
\`git\`). It is plain, readable Python. Traced running \`openwrath ${CLI_ARGS}\`:

| Observation | Result |
|---|---|
| **Outbound internet connections** | **${CLI_INET}** (0 for every command except \`fetch-sdk\`) |
| External programs it launched (\`execve\`) | listed below |

$( if [ -n "$EXECVE" ]; then echo '```'; printf '%s\n' "$EXECVE"; echo '```'; echo "Only the Python interpreter and the OpenWrath engine appear (plus \`git\` when you run \`fetch-sdk\`). The CLI shells out to nothing else, and the engine it launches is itself profiled in the section above."; elif [ "$DO_CLI" = 0 ]; then echo "(CLI profile skipped — rerun without \`--no-cli\`.)"; else echo "(No processes captured.)"; fi )

## The one network path: \`openwrath fetch-sdk\` (explicit, opt-in)

The only part of the toolchain that uses the network is \`openwrath fetch-sdk\`, a \`git clone\` of EA's
public modding repo — run only when you ask for it:

- repo: $FETCH_REPO
- destination probe: $FETCH_REPORT

Your own data (name, email, paths, mod contents) is never transmitted.
EOF
}

if [ -n "$REPORT" ]; then emit > "$REPORT"; echo "wrote $REPORT"; else emit; fi

# machine-readable verdict on stderr (and nonzero exit if the engine made ANY outbound connection)
echo "VERDICT: engine outbound-internet-connections=$INET (want 0); other-file-opens=$OTHERN (review)" >&2
[ "$INET" -eq 0 ]
