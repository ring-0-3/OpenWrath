# What the OpenWrath binary does — network & access transparency

Short version: **the engine makes no network connections, spawns no processes, and touches only the
files you point it at.** The one place the whole toolchain uses the network is a single, explicit,
opt-in command (`openwrath fetch-sdk`) that does a `git clone` of EA's *public* modding repo. Nothing
phones home. Nothing collects telemetry. You can confirm every statement below with the command next
to it — and if you prefer, you can run the whole thing behind a firewall and watch it make zero
connections (§4).

See also [PROVENANCE.md](PROVENANCE.md) — how the binary is built, and how to reproduce it bit-for-bit.

---

## 1. The engine makes no network connections — audit it

The compiler/decompiler is C# you can read in full (`source/`, ~62k lines). It contains **no network
code at all**:

| Check | Command | Result |
|-------|---------|--------|
| No HTTP / socket clients | `grep -rlEw 'HttpClient\|WebClient\|Socket\|TcpClient\|UdpClient\|WebRequest\|HttpWebRequest\|HttpListener\|Dns\|NetworkStream' source --include='*.cs'` | **0 files** |
| No `System.Net` at all | `grep -rl 'using System.Net' source --include='*.cs'` | **0 files** |
| No process / shell execution | `grep -rlE 'Process\.Start\|ProcessStartInfo' source --include='*.cs'` | **0 files** |
| Every embedded `http(s)://` string | `grep -rhoE 'https?://[^" '"'"']+' source --include='*.cs' \| sort -u` | **3 strings, all W3C XML namespace URIs** |

Those three URLs are **identifiers, not endpoints** — the XML standard uses URI-shaped strings to name
schema namespaces, and they are never dereferenced:

```
http://www.w3.org/2001/XInclude
http://www.w3.org/2001/XMLSchema
http://www.w3.org/2001/XMLSchema-instance
```

An XML parser compares against these strings; it does not fetch them. There is no code path that opens a
connection to anything.

---

## 2. What the engine reads and writes on disk

The engine is a pure file transform: **manifest/XML in → compiled assets out**, only within paths you
pass on the command line.

- **Reads** — only the inputs you name: your bring-your-own SDK XML (`-dr`/`-data`), the schema
  (`-sp`), and the base manifests (`-rm`/`-bps`). It does not scan your home directory, read a registry,
  or discover files you did not point it at.
- **Writes** — the compiled `.manifest` / `.asset` files, only into the output directory you give it
  (`-od`), plus optional caches you explicitly request (`-scd`). Nothing outside those.
- **Temp** — the Python CLI uses the OS temp dir (`TMPDIR`) for intermediate decompiles, cleaned up
  after. That is ordinary scratch I/O, not data collection.

You can watch exactly which files and syscalls happen — see §4.

---

## 3. The only network in the toolchain: `openwrath fetch-sdk` (explicit, opt-in)

The Python CLI has exactly one command that uses the network, and it only runs when **you** invoke it:

```
openwrath fetch-sdk     # git clone EA's official public modding-support repo (for the schema)
```

- **What it clones:** `https://github.com/electronicarts/CnC_Modding_Support.git`, EA's own public,
  GPL-v3 modding-support repository.
- **Pinned:** to commit `3aad8e412961ab543192ae70f8503dc8e178e095` — not a moving branch — for
  reproducibility and supply-chain safety (`grep EA_MODDING_COMMIT modkit/openwrath`).
- **Verified:** the fetched schema is checked byte-for-byte against `inputs.sha256`; a correct fetch
  verifies GREEN by construction. A tampered or wrong clone is rejected.
- **Offline alternative:** `openwrath fetch-sdk --from <local clone>` — no network at all. If you never
  run `fetch-sdk`, the toolchain never touches the network.

Your own data (your name, email, game paths, mod contents) is **never** sent anywhere. OpenWrath treats
your personal information as private by design.

---

## 4. Verify it yourself — a reproducible profile, not our word

**One command builds the whole profile.** It traces a real compile with `strace` and reports exactly
what happened over the network and on disk. It redacts every personal path, username, hostname and Nix
store hash, so the output is **safe to publish** and contains none of your files or identity:

```
tools/audit-runtime.sh --with-fetch -o profile.md
```

It reports two things separately, because they differ — the engine that processes your files versus the
one opt-in fetch command:

- **Engine:** `outbound internet connections = 0`. Every file it opens falls into {its own bundle, the
  inputs you named, your output dir, system libraries}; anything else is listed for you to eyeball
  (expected: .NET's *local* diagnostic pipe in `/tmp`, a probe for the absent Windows `audio.dll`, the
  `liblttng-ust` *local* tracing probe). The script exits non-zero if the engine ever makes a network call.
- **`fetch-sdk`:** the one outbound path — the report shows it reaching **github.com only** (the pinned
  repo URL in §3), nothing else.

**Trace it by hand** if you prefer:

```
strace -f -e trace=%network engine/BinaryAssetBuilder <compile args>   # expect: no AF_INET connect()
```

**Firewall it.** Deny the engine all network and run a full compile/decompile — it works unchanged,
because it never needed the network. There is no retry, no fallback endpoint, nothing to deny.

**Read the whole static audit in one shot:** every command in §1 is copy-pasteable against a fresh
checkout.

---

## 5. Telemetry, globalization, supply chain

- **.NET telemetry is opted OUT.** The CLI sets `DOTNET_CLI_TELEMETRY_OPTOUT=1` and `DOTNET_NOLOGO=1`
  before invoking anything (`grep DOTNET_CLI_TELEMETRY modkit/openwrath`). Microsoft's build-time
  telemetry does not run.
- **No locale probing.** The release binary is built with `InvariantGlobalization=true`, so it does not
  even load the system's ICU/culture data — it is culture-independent by construction (see PROVENANCE §3).
- **Supply chain.** The self-contained runtime is Microsoft's official .NET for your platform, pinned by
  the SDK version; the managed assemblies are built from the source in this repo, which you can read and
  rebuild (PROVENANCE §4). No third-party binary blobs are introduced by us.

---

## 6. Reporting a concern

If you find anything that contradicts the above — any network call, any process spawn, any access
outside the paths you named — that is a bug and we want to know. Open an issue with the command you ran
and the trace. "Verify, don't assert" cuts both ways: the checks in §1 and §4 are the contract.
