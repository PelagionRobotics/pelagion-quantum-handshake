# Local MCP tools

Configure the client to launch this command directly, without a shell. `<workspace>` is the absolute path of your checkout of this repository and `<mcp-dir>` is an absolute directory you control that holds the registry and any saved fixtures:

```text
python -m pytest_pqtls.discovery.mcp --registry <mcp-dir>/registry.json --source-root <workspace>/pytest-pqtls/examples/orders --fixture-root <mcp-dir>
```

To try it on Linux or WSL with the [Orders example](../examples/orders/app.py), write the smallest registry, which grants one source file and nothing else, then send three requests by hand. Replace `<workspace>` first:

```sh
checkout='<workspace>'
mcp_dir="$HOME/pqtls-mcp"
mkdir -p "$mcp_dir"
digest=$(sha256sum "$checkout/pytest-pqtls/examples/orders/app.py" | cut -d ' ' -f 1)
printf '{"schema_version":1,"sources":{"orders":{"root":".","files":{"app.py":"%s"}}},"evidence_root":"evidence","evidence":{},"ca_root":"trust","targets":{}}\n' "$digest" > "$mcp_dir/registry.json"
printf '%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"manual","version":"1"}}}' \
  '{"jsonrpc":"2.0","method":"notifications/initialized"}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"inventory_source","arguments":{"source":"orders"}}}' |
  python -m pytest_pqtls.discovery.mcp --registry "$mcp_dir/registry.json" \
    --source-root "$checkout/pytest-pqtls/examples/orders" --fixture-root "$mcp_dir"
```

The server prints two lines: the `initialize` result naming protocol version `2025-11-25`, then the tool result with `"status":"observed"` and the Orders routes `/health` and `/orders` and the `ORDER_SERVICE_URL` call.

This is a repository-owned [MCP 2025-11-25](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports) stdio server. It has no network listener, SDK, subprocess tool, discovery of targets, or client-supplied paths, URLs, credentials, command arguments, or flags. The operator owns the registry and grants access to its entries by launching the server for a client. Do not share that process with an untrusted client unless all of its entries are suitable for that client.

## Registry

Store one UTF-8 JSON object in an operator-controlled directory. The registry is read once per session. The command above uses the Orders directory and `<mcp-dir>` as access anchors, not their parents. One session can scan the real `app.py` and read the digest-pinned report from separate fixture storage. The fuller registry below assumes the saved Orders report (the `pqtls-scan` JSON of the Orders example) is stored as `evidence/orders.json` under that fixture anchor, and adds a loopback TLS target. Use the report's actual relative location, the exact source digest, and only TLS fixture settings you control:

```json
{
  "schema_version": 1,
  "sources": {
    "orders": {
      "root": ".",
      "files": {"app.py": "REPLACE_WITH_LOWERCASE_SHA256_OF_APP_PY"}
    }
  },
  "evidence_root": "evidence",
  "evidence": {
    "orders-baseline": {
      "path": "orders.json",
      "type": "source_inventory",
      "sha256": "f98228b70d2bfc9c75c66402aa79aefcc3f39bb244984cdbb5494d19b1e57d98"
    }
  },
  "ca_root": "trust",
  "targets": {
    "orders-loopback": {"host": "127.0.0.1", "port": 8443, "ca_file": "fixture.pem"}
  }
}
```

`sources`, `evidence` and `targets` may be empty. Each source `root` is relative to `--source-root`. The exact value `"."` is allowed only for a source `root`: it uses the already-open source anchor, so the manifest lists `app.py`, not `./app.py`. `evidence_root` and `ca_root` are relative to `--fixture-root`. Manifest files, saved evidence and CA files are relative to their registered directories. Neither the registry location nor client inputs can grant another anchor. Apart from the exact source-root shorthand, use slash-separated non-hidden components, with no `.` or `..`, empty components, backslashes, drive prefixes or absolute paths. Only `.py`, `.kt` and `.java` manifest entries in locations accepted by the default scanner are supported. Each file digest is lowercase SHA-256 of exact bytes. Update a manifest or evidence digest deliberately after reviewing changed bytes.

The adapter needs descriptor-relative no-follow opens as available on Linux/WSL. It fails closed on runtimes without them, including native Windows. It opens ancestors by directory descriptor, rejects symlinks, reparse points, multiply linked inputs and nonregular leaves, and reads only the named files. Keep the registry directory and temporary-file location under operator control. Supply sanitized sources and evidence; reports can contain source-relative locations, route fragments, origins and other authorized evidence fields.

### Client certificates

These fields are in the source tree. The 0.10.1 wheel and earlier wheels do not have them, so install the toolkit from this checkout first (`python -m pip install -e .` in `pytest-pqtls/`).

An HTTPS target can present a client certificate. Add `client_cert` and `client_key`, and `client_key_passphrase_env` (the name of an environment variable of the server process) for an encrypted key:

```json
"orders-mtls": {"host": "127.0.0.1", "port": 8443, "ca_file": "fixture.pem",
                "client_cert": "client.pem", "client_key": "client.key",
                "client_key_passphrase_env": "ORDERS_KEY_PASSPHRASE"}
```

The two files live under the registry's CA root, the same allow-listed root as `ca_file`.

- **How the key is handled.** The key is never copied and never read into Python. The server validates the file under its existing rules (allow-listed root, no symlinks, one hard link, a 64 KiB size limit) and hands OpenSSL that same open file through `/proc/self/fd`. This works on Linux only. On other systems a check with a client certificate returns `inconclusive` with `reason: "unsupported_runtime"`.
- **Startup rule.** The registry is rejected at startup if a client certificate or key path is also a CA file, an evidence path or a source file. Names are compared without regard to case.
- **Limits.** The certificate and key are not digest-pinned, as sources and evidence are. The same directory reached through a second mount cannot be recognised by name.

When the server refuses the client after the TLS handshake, `check_https` returns `result: "refused"` with `reason`, `group` and `alert`; see the [probe guide](../README.md#check-an-endpoint-that-asks-for-a-client-certificate) for the result and its reasons.

## Tools and results

After [initialization](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle), `tools/list` advertises exactly these [tools](https://modelcontextprotocol.io/specification/2025-11-25/server/tools). Each accepts an object with exactly one required string: the registry name, at most 64 ASCII characters.

| Tool | Argument | Structured result |
|---|---|---|
| `inventory_source` | `source` | `status` and `report`: the unchanged default scanner report over a private copy of verified manifest bytes. Relative names are preserved. Unlisted and hidden siblings are not scanned. Scanner diagnostics yield `incomplete`, not a clean observation. |
| `read_evidence` | `evidence` | `status: "saved"`, `type`, `sha256` and `report`. The supported type is `source_inventory`, the default version-1 scanner JSON. The digest covers the original bytes, including whitespace. The server validates type and digest but does not rescan or resolve any saved reference. |
| `check_https` | `target` | `status`, `result`, `reason`, and `group` from one canonical TLS 1.3 probe. Only explicit numeric IPv4 loopback (`127.0.0.0/8`) or IPv6 loopback (`::1`), a nonzero port, and a provisioned PEM CA are allowed. The CA is validated and copied privately before the probe. Certificate and IP identity verification stay enabled. There is no HTTP request, redirect, retry, or client override. |

Tool results include `structuredContent`, a JSON text copy, and `isError`. An unknown tool, malformed `tools/call` envelope, or present non-object `arguments` receives a fixed JSON-RPC error. For a known tool, omitted `arguments` or an object that violates its input schema receives an `isError: true` result with `reason: "invalid_arguments"`; neither case touches tool files or the network. Missing registry names, unreadable input, and digest mismatches also produce structured tool errors.

A valid probe on a runtime without TLS group inspection yields `inconclusive` with `reason: "unsupported_runtime"` and a null group without connecting. It is not a denial or a trust result. Certificate verification failure yields `inconclusive` with `reason: "certificate_verification"` and a null group. The probe uses a fixed three-second socket timeout and refuses an inherited `SSLKEYLOGFILE` setting. A measured TLS group describes the probe, not the application client or an HTTP request.

## Stdio and bounds

Send one UTF-8 JSON-RPC object per newline. Send `initialize` with client information, capabilities and a requested protocol version; the server selects `2025-11-25`. Known capabilities and their known fields are type-checked before initialization. For example, `roots.listChanged` accepts the JSON boolean `false`, not the string `"false"`. A rejected initialization does not allow `notifications/initialized` to unlock tools, and no client capability grants access beyond the registry. A client that cannot use the selected version should disconnect. Send `notifications/initialized` before listing or calling tools. `ping` is available throughout. Notifications have no reply and cannot invoke tools. Invalid JSON, duplicate keys, nonfinite numbers and batches are rejected. Request IDs are integers or strings of up to 128 characters, independent of registry names. IDs must not be reused and are echoed only to correlate replies. Error messages and bodies do not echo caller arguments.

Limits are 16 KiB per incoming frame, 512 KiB per reply (before the newline), 4,096 request IDs per session, a 64 KiB registry, 64 names per registry table, and 64 manifest files, 256 KiB per source file and 2 MiB of source per inventory call. Saved evidence is limited to 128 KiB and a CA bundle to 64 KiB. An oversized input frame gets one fixed error and closes the session; an oversized reply is replaced by one fixed error. Stdout carries only protocol frames. Local startup and transport failure messages go to stderr without private paths or traceback.

`tests/test_mcp.py` drives the server as an owned subprocess and compares the complete real Orders response and independently anchored saved digest to the default scanner. It includes denied inputs, framing controls, an unavailable-runtime no-connection case that needs no public CA store, and positive and unrelated-CA controls against the same owned TLS fixture on a group-capable runtime.
