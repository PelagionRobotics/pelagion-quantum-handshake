# Verifying hybrid TLS in a running service

**A practical research paper for platform engineers and service owners**  
4 December 2026 · Standards and implementation guidance · Independent of any monitoring toolkit

## Abstract

A service can negotiate a hybrid group with a modern client and still accept classical-only clients. We describe how an operator can distinguish these policies using an approved configuration, a verified positive handshake, a classical-only control, and request-level observations. We compared the primary standards and implementation manuals with loopback tests on NGINX 1.26.3 and OpenSSL 3.5.9. Both policies passed the positive check. In this two-profile matrix, only the strict listener rejected the TLS 1.3 classical-only control. A separate experiment showed that putting the hybrid group first in a flat group list could still produce classical negotiation. The working procedures require NGINX, OpenSSL and a shell.

### What the standards establish

| Authority | What it establishes | Decision left to the operator |
|---|---|---|
| NIST FIPS 203 [1] | The ML-KEM algorithm and its parameter sets. | Select a supported implementation and applicable assurance requirements. |
| IETF RFC 9846 and RFC 10024 [2, 3] | TLS 1.3 and three interoperable ECDHE/ML-KEM named groups. | Choose acceptable groups, client compatibility and where to enforce the policy. |
| IANA TLS Supported Groups [4] | Wire identifiers and registry recommendation status. | Keep unknown or legacy values distinguishable in evidence. |
| NIST IR 8547 and CSWP 39 Update 1 [5, 6] | Migration and cryptographic agility guidance. | Inventory dependencies, assign owners and plan reversible changes. |

A verified fresh handshake shows which key-establishment group was negotiated on that TLS leg. The certificate chain, signature algorithms and service identity remain separate controls. For a regulated deployment, verify the specific module, version and operating mode against the applicable validation and security policy. A negotiated group name alone cannot establish that status. [1, 3, 7, 8]

**Scope.** The worked example covers fresh TCP/TLS connections to an HTTPS terminator. QUIC, TLS interception, client certificates, session resumption and application authorization each need their own evidence where deployed. The local measurements establish behavior on one build combination. They supply no production throughput estimate.

<!-- page -->

## 1. Choose a policy for each TLS leg

List each externally or internally reachable listener. For each, record the DNS name, port, TLS termination owner, backend or replica IDs, client libraries, CA bundle, certificate owner and rollback contact. Draw the browser-to-CDN and CDN-to-origin legs separately. A green check at the origin says little about what a browser negotiates with the CDN. Include health probes, old SDKs, service-mesh sidecars and batch clients in the compatibility inventory. Set priorities using data sensitivity and how long confidentiality must last. [5, 6]

**Prefer hybrid** when compatible clients should use the target group and specified classical clients may still connect. Record every approved fallback. **Require hybrid** where clients using other groups must be refused and the service owner accepts the compatibility cost. Use a staged listener and a canary before switching the public route. These are deployment choices. New application protocols using TLS have separate TLS-version guidance in RFC 9852. [2, 3, 9]

| TLS 1.3 group | Decimal / hex | IANA Recommended |
|---|---|---|
| SecP256r1MLKEM768 | 4587 / 0x11EB | N |
| X25519MLKEM768 | 4588 / 0x11EC | Y |
| SecP384r1MLKEM1024 | 4589 / 0x11ED | N |

All three appear in RFC 10024. IANA's N can indicate a specialized application. Never relabel an unrecognized value as classical, and keep historical Kyber draft groups separate from the standardized groups. This paper uses X25519MLKEM768 as a concrete target. A client supporting only one of the other standardized hybrids falls outside the strict example. [3, 4]

### Preflight the actual binaries

```sh
nginx -V 2>&1
openssl version -a
openssl list -tls-groups -tls1_3
```

Record the build and runtime library versions. The CLI and the server can link to different libraries. Check that the CLI lists the target, run the configuration test against the deployed NGINX build, and confirm the result with a connection. A provider restriction or certificate choice can change which combinations work. Preserve existing certificate chain, hostname and client-authentication requirements. [7, 10, 11, 12]

<!-- page -->

## 2. Configure and roll out a canary

The fragments below belong in an existing HTTPS service with a working certificate and private key. Use a dedicated test listener or align its default server and all virtual hosts that share the address. Some TLS directives take effect before selection by server name. First confirm how the service owner launches NGINX, including its binary, configuration path, prefix and any command-line overrides. [10, 13, 14]

**Preferred profile.** Verify the effective listener enables TLS 1.3, then place the hybrid group in its own first preference tuple. Keep the listener's approved protocol floor and existing certificate settings. This example allows three classical fallback groups.

```nginx
ssl_ecdh_curve X25519MLKEM768/X25519:prime256v1:secp384r1;
```

In OpenSSL 3.5 the slash separates preference tiers. Colons separate members of the same tier. A client that advertises hybrid while initially sending a classical key share can receive a HelloRetryRequest for the preferred hybrid. That costs an extra round trip on that handshake. The control on the next page exercises this distinction. [2, 10, 11]

**Strict profile.** For a dedicated, managed listener that requires a fresh X25519MLKEM768 exchange, a worked configuration is:

```nginx
ssl_protocols TLSv1.3;
ssl_ecdh_curve X25519MLKEM768;
ssl_session_tickets off;
ssl_session_cache off;
ssl_early_data off;
```

Confirm behavior after a graceful reload. Existing connections can finish on old workers. For a fresh-handshake requirement, test whether an old or new saved session can actually resume. In our strict test, the server emitted TLS 1.3 ticket messages, yet attempted reuse fell back to a new handshake. OpenSSL distinguishes stateful and stateless tickets. [10, 15, 16]

**Deploy.** Retain the approved prior configuration and its revision. Run `nginx -t` with the deployed binary, prefix and configuration path. If it succeeds, reload through the service's normal mechanism, inspect the error log and test new connections per canary replica. For rollback, restore the prior revision, validate, reload and repeat the measurements. Coordinate any relaxation of a strict policy with its owner. [13, 14, 15]

<!-- page -->

## 3. Prove what a client actually negotiated

In Bash, replace the example values with the hostname on the certificate, the IP and port of an endpoint you operate, and a trusted CA file. Keep the hostname fixed when pinning a replica. SNI selects the virtual host. Hostname verification checks the certificate identity. The explicit return-on-error option makes verification failures terminate the test. [7, 17]

```bash
tls_host=api.example.test
tls_peer=192.0.2.10:443
tls_ca=/path/to/trusted-ca.pem
offer() {
  openssl s_client -connect "$tls_peer" -servername "$tls_host" \
    -verify_hostname "$tls_host" -verify_return_error \
    -verifyCAfile "$tls_ca" -brief -no_ign_eof "$@" </dev/null
}

offer -tls1_3 -groups X25519MLKEM768
offer -tls1_3 -groups '*X25519:X25519MLKEM768'
offer -tls1_3 -groups X25519:P-256:P-384
offer -tls1_2 -groups X25519:P-256:P-384
```

Use a new process for each row and retain stdout, stderr and the exit code separately for every invocation. Record the date, destination, SNI, offer, certificate verification, protocol, group and any TLS alert. The group is reported separately from the cipher suite. On OpenSSL 3.5.9 the hybrid run displayed “Negotiated TLS1.3 group” and the classical run displayed “Peer Temp Key”. A timeout, DNS error, generic disconnect, or certificate failure is insufficient evidence of enforcement. An early TLS alert cannot authenticate its own sender; pair it with the verified positive control on the same path. [2, 7, 11, 17]

| Fresh client offer | Preferred canary, TLS 1.2 allowed | Strict canary |
|---|---|---|
| TLS 1.3 hybrid only | Verified hybrid | Verified hybrid |
| TLS 1.3 both, sends X25519 share first | Verified hybrid | Verified hybrid |
| TLS 1.3 classical only | Verified X25519 | Handshake failure, alert 40 |
| TLS 1.2 classical only | Verified X25519 | Protocol version, alert 70 |

These are measured outcomes on the test builds. With a colon-only server list, the second row negotiated X25519 in a separate control. With SNI held fixed, the wrong verification hostname failed identity checking. A TLS 1.2 listener with no mutually usable ECDHE group also rejected the TLS 1.2 offer, with alert 40. Check the effective protocol setting before declaring a version disabled. Repeat across IP families, client stacks and replicas.

<!-- page -->

## 4. Observe traffic, drift and recovery

**Requests.** Add a small log format at `http` scope and reference it at the TLS listener. Preserve the service's ordinary access log explicitly if defining a new `access_log` overrides an inherited one. Test the final location used for logging. A record represents a completed logged request on the observed leg. Keep-alive can produce many records per handshake. A rejected handshake can produce none. [10, 18]

```nginx
# http context
log_format tls_groups '$ssl_protocol|$ssl_curve|$ssl_session_reused';
# TLS server or applicable location, alongside existing access logs
access_log /var/log/nginx/tls-groups.log tls_groups;
```

Use the selected `$ssl_curve` field. `$ssl_curves` describes the client's offers. Check the log with a completed request from a known client. Accept hexadecimal IDs as well as names; the tested NGINX wrote `0x11ec` for hybrid. Group resumed requests separately using `$ssl_session_reused`; their reported group can refer to an earlier handshake. Separate missing fields, unknown IDs, syntax errors, classical and recognized hybrid. Monitor log freshness and counter changes independently of process uptime. Optional `buffer=4k flush=1s` coalesces writes and delays their visibility. Size rotation and retention for measured request volumes. [4, 10, 18]

**Drift.** Record the expected policy per listener and replica. Use the same binary, prefix, configuration path and startup flags. Compare its successful `nginx -T` output against the approved configuration from the same prefix; an exact digest also changes for comments and filenames. Keep raw dumps private. Hash only after the command succeeds. Test live behavior separately with the matrix. A changed disk fingerprint plus matching handshakes can reflect an edit awaiting reload. Matching disk plus a verified classical success on a strict listener is actionable drift. Check replica selection, reload errors and old workers. A timestamp and successful test from another replica cannot supply the missing evidence. [13, 15]

**Operate.** Decide whether the service-level objective concerns requests or handshakes. Use classified requests as the denominator for a classical-share alert and track evidence coverage separately. Set minimum traffic, hold time and freshness for the operating environment. Preserve the first confirmed policy breach. Retry transient transport errors under a bounded delay, retain the attempt history, and make “inconclusive” visible. Alert recovery should require fresh, attributable evidence. [19]

**Promotion record.** Save the approved revision, binaries, trust settings, per-peer matrix, request counts and coverage. Exercise rollback, long-lived connections, session reuse, client compatibility and latency under representative load. For a session test use `s_client -sess_out` and `-sess_in` on a protected temporary file and check the reported New/Reused result. Include a resumable positive control. Treat saved session material as sensitive. [16, 17]

<!-- page -->

## 5. Keep an auditable record by hand

**Compare a reviewed disk configuration.** In Bash, use the same binary, prefix, config and permissions as the service. Run this once on a known-good canary. After reviewing its configuration and handshake results, store the printed digest with the approved revision. For subsequent checks retain the approved value separately and repeat the command. Hash stdout only. NGINX diagnostics go to stderr. Bash's `pipefail` propagates a failed config dump. [13]

```bash
set -o pipefail
nginx_bin=/usr/sbin/nginx
nginx_prefix=/etc/nginx/
nginx_conf=/etc/nginx/nginx.conf
disk_digest() {
  "$nginx_bin" -p "$nginx_prefix" -c "$nginx_conf" -T |
    sha256sum | cut -d ' ' -f 1
}
if digest=$(disk_digest); then
  printf '%s\n' "$digest"
else
  printf '%s\n' 'Disk check inconclusive' >&2
fi
```

A matching digest covers configuration text at the same paths. Referenced certificate contents, the process's loaded version and the identity of the external terminator need other checks. On builds with the optional NGINX 1.31.5+ Control API already enabled, an authorized local operator can compare the master's in-memory configuration using `GET /1/control/config`. Take care with permissions on its socket and with the sensitive response. The earlier test build lacked this feature. [13, 20]

**Count a bounded request sample.** For the three-column format on the previous page, take a closed interval such as one rotated, flushed log segment for a single listener. This command groups protocol, negotiated group and reuse status without assuming a complete group allowlist.

```sh
LC_ALL=C sort /path/to/closed-tls-groups.log | uniq -c
```

Record rows with missing values, invalid records and unrecognized names explicitly. Normalize group IDs using IANA, then compute classical requests divided by recognized classical plus recognized hybrid requests. Record the classified count and total alongside that share. If the denominator is zero, report insufficient traffic. A synthetic verified HTTP request can independently check whether the log path still records new observations. [4, 10, 18]

**Keep one row per test path.** Save revision, binary and provider versions, time, replica/IP, SNI, offer, chain/hostname result, selected version and group or failure reason. For changes, add the before and after results, the operator decision and rollback revision. This record lets the next engineer distinguish policy changes from a change in the client or route.

<!-- page -->

## References and method

Sources were checked on 4 December 2026. The operators' recommendations synthesize standards, vendor mechanics and the stated loopback controls. RFC requirements, implementation behavior and local policy choices have different scopes. This is a technical field guide based on primary sources and internal adversarial review.

1. [NIST FIPS 203](https://csrc.nist.gov/pubs/fips/203/final). ML-KEM standard, August 2024. The publication page links applicable errata.
2. [IETF RFC 9846](https://www.rfc-editor.org/rfc/rfc9846.html). TLS 1.3, July 2026, Standards Track. Sections 4.1–4.4 cover negotiation and authentication. Obsoletes RFC 8446.
3. [IETF RFC 10024](https://www.rfc-editor.org/rfc/rfc10024.html). Hybrid key agreement mechanisms, August 2026, Standards Track. Sections 4–7 cover groups, context, security and assignments.
4. [IANA TLS Supported Groups](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml#tls-parameters-8). Registry entries 4587–4589 and historical draft entries.
5. [NIST IR 8547, final](https://csrc.nist.gov/pubs/ir/8547/final). Transition to Post-Quantum Cryptography Standards, October 2026.
6. [NIST CSWP 39 Update 1](https://csrc.nist.gov/pubs/cswp/39/upd1/considerations-for-achieving-crypto-agility/final). Considerations for Achieving Crypto Agility, June 2026.
7. [IETF RFC 9525](https://www.rfc-editor.org/rfc/rfc9525.html). Service Identity in TLS, November 2023, Standards Track. Sections 4–6.
8. [NIST CMVP](https://csrc.nist.gov/projects/cryptographic-module-validation-program/validated-modules). Validated modules and published security policies.
9. [IETF RFC 9852](https://www.rfc-editor.org/rfc/rfc9852.html). New Protocols Using TLS Must Require TLS 1.3, July 2026, BCP 195.
10. [NGINX HTTP SSL module](https://nginx.org/en/docs/http/ngx_http_ssl_module.html). Group selection, negotiated and offered variables, protocol, ticket and session directives.
11. [OpenSSL 3.5 group configuration](https://docs.openssl.org/3.5/man3/SSL_CTX_set1_curves/). Group tuples, preferences and initial key shares.
12. [OpenSSL 3.5 list](https://docs.openssl.org/3.5/man1/openssl-list/). Supported group listing.
13. [NGINX command-line parameters](https://nginx.org/en/docs/switches.html). Flags for configuration, prefix, testing and dumps.
14. [NGINX virtual server selection](https://nginx.org/en/docs/http/server_names.html#virtual_server_selection). Address, default server and SNI selection stages.
15. [Controlling NGINX](https://nginx.org/en/docs/control.html). Reload validation, worker handoff and failed changes.
16. [OpenSSL 3.5 SSL options](https://docs.openssl.org/3.5/man3/SSL_CTX_set_options/). TLS 1.3 session tickets and SSL_OP_NO_TICKET.
17. [OpenSSL 3.5 s_client](https://docs.openssl.org/3.5/man1/openssl-s_client/). Peer verification, SNI, groups, session input/output and result inspection.
18. [NGINX HTTP log module](https://nginx.org/en/docs/http/ngx_http_log_module.html). Request logging, location selection, buffering and flush behavior.
19. [Prometheus query functions](https://prometheus.io/docs/prometheus/latest/querying/functions/). Counter increases, missing samples and range windows. Alert thresholds in this paper are operator choices.
20. [NGINX Control API](https://blog.nginx.org/blog/nginx-control-api-view-in-memory-configuration-and-reload-via-http-requests). Optional in-memory configuration and reload interface, introduced in 1.31.5.
