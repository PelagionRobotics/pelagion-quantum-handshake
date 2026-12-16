# Configured SSH evidence

`pqtls-check https://…` remains the live, certificate- and hostname-verified HTTPS check. SSH is an opt-in **offline recording check**:

```sh
pqtls-check --protocol ssh --protocol-config targets.json sample
```

The positional argument is a configured name, not a URL or a hostname to discover. The file paths below are relative to the canonical configuration directory and its fixture root, respectively.

```json
{
  "schema_version": 1,
  "fixture_root": "fixtures",
  "targets": {
    "sample": {
      "protocol": "ssh",
      "mode": "recorded",
      "host": "ssh.example.test",
      "port": 22,
      "host_key": "<base64 of the independently provisioned SSH public-key blob>",
      "fixture": "exchange.json"
    }
  }
}
```

Replace the placeholder with the base64 field of the provisioned `ssh-rsa` public key, not the full authorized-key line, a fingerprint, or a key copied from an untrusted recording. Only explicit `recorded` mode is supported. No peer is contacted, even for an unconfigured target or an unsupported mode. HTTPS service, environment, CA, socket timeout, retry, metrics and hybrid-enforcement options are rejected rather than ignored, and so are the client certificate options (`--client-cert`, `--client-key` and `--client-key-passphrase-env`), which apply to HTTPS only. SSH records cannot publish a `deployed_endpoint` metric and are not an input to the managed HTTPS verdict.

## Synthetic fixture format

Use UTF-8 JSON with `schema_version: 1`, `client_version` and `server_version` as `SSH-2.0-…` identification strings without CRLF, `shared_secret` as base64 of the synthetic SSH mpint contents, and an ordered `messages` array. Each message has `from` (`client` or `server`) and `payload` (base64 of the SSH payload beginning with the message number, excluding transport framing). The full record contains the two KEXINIT messages, client DH init, server DH reply, and one NEWKEYS message from each side. Each KEXINIT or NEWKEYS pair can be recorded in either order. A prefix can provide partial evidence.

The only supported selection is RFC 4253 fixed-group SSH DH with `diffie-hellman-group14-sha256` (RFC 8268), `rsa-sha2-256` (RFC 8332), and `aes128-ctr`, `hmac-sha2-256` and no compression in both directions. The provisioned RSA blob uses `ssh-rsa`, exponent 65537, and a 2048–4096-bit modulus; the adapter does not accept SHA-1 signatures. Guessed KEX packets and other profiles are unsupported. The checker verifies the RSA signature over the RFC exchange hash, which binds the identification strings, exact KEXINIT payloads, host key, DH values and supplied synthetic shared value. Both recorded NEWKEYS directions are additionally required for completion.

`tests/test_protocol_ssh.py` creates the deterministic MIT project fixture at test time using public mathematical factors, synthetic DH values and the installed `cryptography` signer; these values are deliberately unsuitable for real use. Runtime verification uses the Python standard library. No OpenSSH or qProbe code or executable is required. Do not supply real credentials, production shared secrets or unsolicited captures. The adapter does not reconstruct the DH secret from a packet capture, authenticate later SSH traffic, or verify current ownership of the configured host or port. There is no TOFU, live handshake, user authentication, session, or command.

Configuration and fixture files are each limited to 64 KiB, with at most six payloads of at most 4 KiB each. KEXINIT lists are bounded to 32 names of at most 64 ASCII bytes. Only regular, local files at paths resolving inside their configured roots are supported; use operator-controlled roots and files. This is not a sandbox for concurrently modified files.

## Evidence v1 and exits

- `observer: "recorded_fixture"` and `protocol: "ssh"` label the source. `target` holds the configured name, host and port; these labels are not live connection evidence.
- `offered.client` and `offered.server` contain the available KEXINIT lists. `selected` is derived from both lists using client preference order, with unavailable selections left null. Neither a proposal nor a selection implies completion.
- `kex` labels the key exchange names in the recording. `selected_class` is `hybrid`, `post_quantum`, `classical` or `unknown` for the selected name, and null when nothing was selected. `client_offers_hybrid` and `server_offers_hybrid` say whether that side's list holds a hybrid name, and stay null until that side's KEXINIT has been read. When both sides offer a hybrid and the selection is classical, there are two possible causes, and the labels do not say which. The two lists may share no hybrid name. Or they share one, and the client's list puts a classical name that the server also lists ahead of it, because the client's order decides among the shared names. Compare `offered.client.kex` with `offered.server.kex` to see which. The labels are in the source tree after 0.10.1, not in the 0.10.1 wheel.
- `trust` records the `ssh_host_key_pin` mode, the provisioned key's SHA-256 reference when available, and `not_checked`, `failed`, or `verified`. Verified trust means the provisioned key authenticated the recorded exchange hash, even if a later record is missing. `completed` requires verified trust and the two recorded NEWKEYS messages; it is not proof of a live or usable session.
- Exit 0 with `result: "verified_recording"` means a complete, verified recording. Exit 2 with `result: "inconclusive"` includes a reason such as `unconfigured_target`, `unsupported_mode`, `missing_fixture`, `truncated_exchange`, `unsupported_profile`, `host_key_mismatch`, or `invalid_signature`. Earlier valid offers and selections survive a later failure. Both kinds of result are one JSON object on stdout. Incompatible command-line options are usage errors on stderr with exit 2 and no JSON.

### Key exchange labels

The labels come from a fixed table of names, matched exactly, because SSH algorithm names are case-sensitive. The table holds the names of the [IANA key exchange method registry](https://www.iana.org/assignments/ssh-parameters/ssh-parameters.xhtml#ssh-parameters-16) as read on 2026-12-08, and two `@` names that OpenSSH lists.

| Label | Names |
|---|---|
| `hybrid` | `mlkem768x25519-sha256`, `mlkem768nistp256-sha256`, `mlkem1024nistp384-sha384`, `sntrup761x25519-sha512`, `sntrup761x25519-sha512@openssh.com` |
| `post_quantum` | `mlkem512-sha256`, `mlkem768-sha256`, `mlkem1024-sha384`. These use ML-KEM on its own, without a classical exchange beside it. |
| `classical` | `curve25519-sha256`, `curve25519-sha256@libssh.org`, `curve448-sha512`, `ecdh-sha2-nistp256`, `ecdh-sha2-nistp384`, `ecdh-sha2-nistp521`, `ecmqv-sha2`, the `diffie-hellman-group…` and `diffie-hellman-group-exchange-…` names of the registry, `rsa1024-sha1`, `rsa2048-sha256` |
| `unknown` | Every other name. That includes the GSS-API names, `ecdh-sha2-` names for other curves, vendor names, and the names that mark an extension and are not key exchanges, such as `ext-info-c` and `kex-strict-c-v00@openssh.com`. |

A label is read from the names alone. The check still verifies one classical profile only. A recording that selects a hybrid name gets the label `hybrid` and ends as `unsupported_profile` with `trust.status: not_checked`, so that label describes recorded bytes that nothing authenticated. In a verified recording the lists are covered by the signature, because the exchange hash includes both KEXINIT payloads.

## Configured loopback mail evidence

The `smtp`, `imap` and `pop3` adapters check explicit TLS upgrades against owned synthetic peers only. For example:

```sh
pqtls-check --protocol smtp --protocol-config targets.json sample
```

```json
{
  "schema_version": 1,
  "fixture_root": "fixtures",
  "targets": {
    "sample": {
      "protocol": "smtp",
      "mode": "loopback",
      "host": "127.0.0.1",
      "port": 2525,
      "ca_file": "mail-test-ca.pem"
    }
  }
}
```

Use the port of the owned listener and its provisioned PEM test CA. Only `loopback` mode, numeric IPv4 loopback or `::1`, and an explicit port are supported. DNS names, mapped IPv6 addresses and non-loopback targets are rejected before connecting. The CA must be a regular file resolving below the configured fixture root (itself below the canonical configuration directory) and at most 64 KiB. Only that CA is loaded; the verified leaf must match the configured IP in its subject alternative names.

| Adapter | Plaintext exchange before TLS |
|---|---|
| SMTP | `220` greeting, `EHLO`, full `250` listing with the `STARTTLS` extension, then `STARTTLS` and `220` acceptance. For example, `454` refuses the upgrade. |
| IMAP | Unauthenticated `* OK`, `A001 CAPABILITY` with one valid `IMAP4rev2` capability listing and tagged `OK`, then `A002 STARTTLS` and tagged `OK`. Tagged `NO` or `BAD` refuses the command. |
| POP3 | `+OK` greeting, `CAPA` with a positive dot-terminated listing containing `STLS`, then `STLS` and `+OK`. `-ERR` refuses the command. |

The connection, plaintext exchange and TLS handshake share one five-second monotonic deadline. The plaintext reader consumes only through the final reply, capped at 64 lines, 1,024 bytes per line including CRLF, and 16 KiB total. The client negotiates TLS 1.3 on that same socket with the HTTPS probe's group policy and sends no application data after the handshake. No implicit TLS, plaintext fallback, credentials, or mail transactions are supported.

The v1 evidence has `observer: "loopback_client"`. `offered.server` is the observed upgrade capability only: `[]` means a complete positive listing did not advertise it, and `null` means no offer was established. An advertisement already seen remains visible if the listing later fails, but the client will not upgrade until the listing completes. `offered.client` is `null`; these fields make no claim about TLS group lists. `selected` is `STARTTLS` or `STLS` only after an affirmative reply. `trust` uses `test_ca_ip_san` and a SHA-256 reference to the configured CA bytes. `tls` reports state, version, group and group class; an accepting upgrade alone does not populate the group or set `completed`. Certificate or address-identity failure keeps the affirmative selection but leaves TLS incomplete and marks trust failed.

Exit 0 with `result: "verified_loopback"` means trusted TLS with a recognized group. Exit 0 does not mean hybrid: a classical group also returns `verified_loopback`, so read `tls.group_class`. Exit 2 with `result: "inconclusive"` distinguishes absent capability, command refusal, malformed or truncated dialogue, timeout, and failed certificate verification. HTTPS-only options, including retry and metrics options, are usage errors (exit 2, no evidence JSON). The mail check neither publishes endpoint metrics nor establishes production mail coverage. `tests/test_protocol_mail.py` creates temporary peers and CA material for all three adapters.

## Configured loopback PostgreSQL evidence

```sh
pqtls-check --protocol postgres --protocol-config targets.json db
```

In the same v1 configuration format as mail, define a named target such as:

```json
{
  "schema_version": 1,
  "fixture_root": "fixtures",
  "targets": {
    "db": {
      "protocol": "postgres",
      "mode": "loopback",
      "host": "127.0.0.1",
      "port": 55432,
      "ca_file": "postgres-test-ca.pem"
    }
  }
}
```

The adapter implements only the [PostgreSQL 17 SSLRequest flow](https://www.postgresql.org/docs/17/protocol-flow.html#PROTOCOL-FLOW-SSL) and its [wire format](https://www.postgresql.org/docs/17/protocol-message-formats.html). It sends eight bytes (network-order integers `8` and `80877103`) and reads exactly one byte. `S` selects TLS on that same socket; `N` reports `upgrade_refused`. `E` reports `unauthenticated_error` without reading or reporting the remaining message. Other bytes, EOF and deadline expiry report `unexpected_ssl_response`, `missing_ssl_response` and `timeout`, respectively. There is no plaintext fallback, direct TLS, GSS, libpq dependency, startup message, authentication, query, credential use, or application data after TLS.

The mail and PostgreSQL adapters share numeric-loopback and explicit-port checks, a 64 KiB local PEM limit, a fresh trust store containing only the provisioned CA material (at least one CA certificate), strict IP SAN verification, and a single five-second deadline from connect through TLS 1.3 verification. HTTPS-specific options, including metrics and retries, are not accepted for PostgreSQL.

PostgreSQL adds `request` to the protocol v1 envelope. It is `SSLRequest` only after the send succeeds. Both `offered` fields remain null: the exchange does not report TLS group lists. `selected: "TLS"` means the peer answered `S`, not that TLS or trust succeeded. A certificate failure keeps `request` and `selected` and reports failed trust without a group or completion. Only a verified handshake with a recognized group returns `verified_loopback` and exit 0; inconclusive outcomes return exit 2. Exit 0 does not mean hybrid: a classical group also returns `verified_loopback`, so read `tls.group_class`. The tests use scripted peers, not an installed PostgreSQL server.

## REQ-06 observation points and limits

| Adapter | Evidence source and limit |
|---|---|
| SSH | Offline RFC 4253-family recording for one configured target and one supported classical profile. A provisioned host key verifies the recorded exchange, not a live SSH service. Key exchange names are labelled from a fixed table. A hybrid selection is labelled and not verified. |
| SMTP, IMAP, POP3 | The check client's owned loopback socket. An explicit mail upgrade and verified TLS prove only that fixture negotiation, not mail delivery or access. IMAP uses one `IMAP4rev2` listing; POP3 requires the CAPA dot terminator. |
| PostgreSQL | The check client's owned loopback socket at the PostgreSQL 17 SSLRequest boundary. A verified handshake does not prove a database session, deployed service behavior, or compatibility with later server versions. |

These are opt-in checks. They do not replace the live HTTPS probe, feed HTTPS deployment metrics, or discover endpoints. None of them accepts the client certificate options of the [HTTPS probe](../README.md#check-an-endpoint-that-asks-for-a-client-certificate); each rejects them.
