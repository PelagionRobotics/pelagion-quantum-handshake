# Readiness basics

Post-quantum readiness covers three groups of cryptography, and they are not equally urgent. This page explains the order in plain words. PQ-TLS measures the first group. The `pqtls-audit` skill in the [agent guide](../AGENTS.md) turns the order into a plan for one project.

| Group | Examples | What to do |
|---|---|---|
| Key exchange | X25519, P-256 and Diffie-Hellman in TLS and SSH | Move to a hybrid group first. |
| Symmetric ciphers and hashes | AES-256-GCM, ChaCha20-Poly1305, SHA-256, HMAC | Keep them. |
| Signatures | RSA and ECDSA in certificates, tokens, webhooks and signed releases | List them, name the owner and follow the vendor. |

## Key exchange comes first

Key exchange is the opening step of a connection. The two sides agree on the secret that encrypts everything after it. Today that step usually rests on an elliptic curve such as X25519. A large enough quantum computer could recover the secret from what crossed the network.

The attacker does not need that computer yet. Traffic can be recorded today, stored, and decrypted once the computer exists. Data that has to stay private for years is exposed on every classical connection made now. No later upgrade protects a recording that already exists. That is why this group comes first.

Hybrid key exchange closes the gap. X25519MLKEM768 runs X25519 and ML-KEM-768 ([FIPS 203](https://csrc.nist.gov/pubs/fips/203/final)) together, so the session stays secret unless both are broken. It needs TLS 1.3 and support on both ends of the connection. It needs no new certificate. For most teams the change is a runtime upgrade, sometimes with one line of configuration.

Support on paper is not a negotiated group. A client, a terminator or a proxy between them can each settle on a classical group without raising an error. Measure it: the [three measurements](../pytest-pqtls/TESTING.md#how-to-read-the-three-measurements) cover your own client, a deployed endpoint and live traffic.

## Symmetric ciphers and hashes: keep them

Quantum computers do not break symmetric ciphers and hashes the way they break today's key exchange. The known attack, Grover's algorithm, only speeds up guessing a key. NIST expects it to give little or no practical advantage against AES. [NIST post-quantum FAQ](https://csrc.nist.gov/projects/post-quantum-cryptography/faqs)

Leave AES, ChaCha20-Poly1305, SHA-2 and HMAC in place. Replacing them in the name of post-quantum safety adds risk and removes none. The thing to fix in this group is ordinary weakness, such as MD5 or SHA-1 where security depends on them.

`pqtls-scan --crypto-inventory` lists the hash and HMAC calls it recognizes in source. It marks HMAC-SHA-1 for review, for example. Treat each finding as a place to look. It does not show what a deployment runs. [Source crypto inventory](../pytest-pqtls/discovery/README.md#inventory-source-crypto)

## Signatures: follow the vendors

A signature proves who sent something. Certificates, signed tokens, webhook signatures, signed releases and SSH host keys all rely on one, usually RSA or ECDSA. A quantum computer could forge these too, but only from the day it exists. A forged signature does not open traffic that was recorded earlier. The deadline is real, and it is later than the one for key exchange.

Post-quantum signature standards exist: ML-DSA ([FIPS 204](https://csrc.nist.gov/pubs/fips/204/final)) and SLH-DSA ([FIPS 205](https://csrc.nist.gov/pubs/fips/205/final)). A signature is only useful when the other side can verify it. Certificate authorities, browsers, identity providers, package registries and the partners who check your tokens or webhooks decide when that is possible. Changing an algorithm on your own breaks their verification.

List where you sign and who verifies. Name the owner of each item: your team or a vendor. Follow the vendor's published plan, and change an algorithm only after every verifier has confirmed support. PQ-TLS does not measure signatures. A hybrid probe result says nothing about the certificate's signature algorithm. [Limitations](../LIMITATIONS.md#what-each-success-proves)

## Runtime versions that can negotiate X25519MLKEM768

A runtime older than these versions cannot offer the group, whatever its configuration says. A newer one still has to be measured, because a pinned group list, a different build or a proxy in front can change the result. Each row was checked against the vendor's own notes on 2026-12-08.

| Runtime | First version | What the vendor states | Source |
|---|---|---|---|
| OpenSSL | 3.5.0 (April 2025) | Adds ML-KEM. The default TLS key shares offer X25519MLKEM768 and X25519. | [OpenSSL 3.5 NEWS](https://github.com/openssl/openssl/blob/openssl-3.5/NEWS.md) |
| Go `crypto/tls` | 1.24 | Supported, and on by default when `Config.CurvePreferences` is nil. `GODEBUG=tlsmlkem=0` reverts the default. | [Go 1.24 release notes](https://go.dev/doc/go1.24) |
| Caddy | 2.10.0 (April 2025) | Supports the `x25519mlkem768` group by default. | [Caddy 2.10.0 release notes](https://github.com/caddyserver/caddy/releases/tag/v2.10.0) |
| Node.js | 24.5.0 (July 2025), or 22.20.0 (September 2025) on the 22 line | The first official builds that bundle OpenSSL 3.5. The notes give the OpenSSL version and do not name the group. The `tls` documentation accepts `X25519MLKEM768` as an `ecdhCurve` value. A build linked to an external OpenSSL follows that library. | [24.5.0 notes](https://nodejs.org/en/blog/release/v24.5.0), [22.20.0 notes](https://nodejs.org/en/blog/release/v22.20.0), [`tls` documentation](https://nodejs.org/docs/latest-v24.x/api/tls.html) |
| CPython `ssl` | 3.15 | Adds `SSLContext.set_groups()` and `SSLSocket.group()` to choose and read the group. The group names are those of the linked OpenSSL. | [What's new in Python 3.15](https://docs.python.org/3.15/whatsnew/3.15.html) |
| Java (OpenJDK) | 27 (September 2026) | JEP 527 puts X25519MLKEM768 first in the default TLS 1.3 list. | [JEP 527](https://openjdk.org/jeps/527) |
| rustls | 0.23.22 with the `aws-lc-rs` provider | Offered by default at low priority. From 0.23.27 it is preferred by default. | [0.23.22 notes](https://github.com/rustls/rustls/releases/tag/v%2F0.23.22), [0.23.27 notes](https://github.com/rustls/rustls/releases/tag/v%2F0.23.27) |
| Chrome | 131 | Switches from the earlier Kyber draft to ML-KEM with X25519, TLS codepoint 0x11EC. | [Google Security Blog](https://security.googleblog.com/2024/09/a-new-path-for-kyber-on-web.html) |
| Firefox (desktop) | 132 (October 2024) | Adds the `mlkem768x25519` key exchange for TLS 1.3. | [Firefox 132 release notes](https://www.firefox.com/en-US/firefox/132.0/releasenotes/) |

NGINX has no version of its own here. Its `ssl_ecdh_curve` default, `auto`, uses the list built into the OpenSSL it is linked to, so the OpenSSL row applies. [NGINX `ssl_ecdh_curve`](https://nginx.org/en/docs/http/ngx_http_ssl_module.html#ssl_ecdh_curve) · [TLS profiles](../pytest-pqtls/nginx/README.md)

SSH does not use TLS groups. OpenSSH has its own hybrid key exchange names. The PQ-TLS SSH check reads a recorded exchange and verifies one classical profile only, so it does not measure these. In the current source it also labels the key exchange names in a recording as hybrid, post-quantum or classical. A label is read from the names and verifies nothing. [Configured SSH evidence](../pytest-pqtls/protocols/README.md) · [Key exchange labels](../pytest-pqtls/protocols/README.md#key-exchange-labels)

| OpenSSH | Hybrid key exchange name | Status in that release | Source |
|---|---|---|---|
| 9.0 (April 2022) | `sntrup761x25519-sha512@openssh.com` | Used by default. | [9.0 notes](https://www.openssh.org/txt/release-9.0) |
| 9.9 (September 2024) | `mlkem768x25519-sha256` | Added and available by default. | [9.9 notes](https://www.openssh.org/txt/release-9.9) |
| 10.0 (April 2025) | `mlkem768x25519-sha256` | Used by default for key agreement. | [10.0 notes](https://www.openssh.org/txt/release-10.0) |
