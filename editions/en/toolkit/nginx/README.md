# Enable hybrid key exchange on an NGINX HTTPS endpoint

A service owner can change what new connections negotiate by configuring the NGINX instance that terminates TLS. The application can be written in any language. If public TLS terminates at a CDN or managed load balancer, configure that service to change the client-facing connection. An NGINX origin profile applies only to connections reaching that origin.

These two optional profiles use OpenSSL's TLS implementation. The collector can run alongside either profile or on its own.

| Endpoint policy | Hybrid-capable TLS 1.3 client | Classical-only client |
| --- | --- | --- |
| [Prefer hybrid](policies/prefer-hybrid.conf) | Prioritizes X25519MLKEM768 on full handshakes when the client advertises it. A retry can add one handshake round trip if the client initially sent only a classical key share. | May connect using an allowed classical group (X25519, P-256 or P-384), subject to the endpoint's protocol, certificate and cipher policy. |
| [Require hybrid](policies/require-hybrid.conf) | Requires TLS 1.3 and X25519MLKEM768. The profile disables stateless tickets, session caching and early data. The tested listener still issued ticket messages. Its resumption attempts completed fresh full handshakes. HTTP keep-alive allows multiple requests on one connection. | The TLS handshake fails before HTTP. This also applies to TLS 1.2 clients and clients supporting only other hybrid groups. |

**For a public API**, start with the preferred policy on staging. Include SDKs, health checks and gateways in the client compatibility test. This profile sets a specific fallback group list, so check clients that depend on other groups. **For an internal API with a managed client fleet**, use the required policy after verifying those clients. Existing established connections can continue across a graceful reload.

## Apply one profile

1. Use an NGINX HTTP SSL build linked with OpenSSL 3.5+ that supports X25519MLKEM768. Check `nginx -V`. A separately installed openssl command can use a different TLS library. The packaged test exercises the actual NGINX binary.
2. Copy the chosen file from `nginx/policies/` to a directory your deployment manages, such as `/etc/nginx/pqtls/policies/`. In the HTTPS `server` block, add one include. For example:

   ```nginx
   include /etc/nginx/pqtls/policies/prefer-hybrid.conf;
   ```

   To enforce, choose `require-hybrid.conf`. Merge any overlapping TLS directives at that configuration level so each appears once. Inspect inherited `ssl_conf_command` settings for conflicting group policies. Use a dedicated TLS listener for the required profile, or configure and test every virtual host sharing it, including its default server. Confirm the application cannot also be reached over an unintended plaintext or alternate ingress path.
3. Validate with `nginx -t`, reload through your normal deployment process, then test fresh connections. To roll back, restore the previous directives and repeat the validation and reload. The toolkit ships the profiles inactive.

## Verify the deployed policy

Run `pqtls-check https://your-host --require-hybrid` with the appropriate trust root to confirm a successful hybrid handshake from that client path. This positive check can pass under either profile. To verify strict enforcement, also exercise a classical-only client. Use the same hostname, certificate verification and network path as the positive check. Confirm a TLS handshake rejection on the strict endpoint. A DNS failure, TCP refusal or certificate error is a different result.

The collector reports groups for completed logged requests. Handshakes rejected before HTTP produce no access-log record under the tested configuration. Use handshake-level telemetry at the terminator when you need counts of rejected clients. Neither profile provides post-quantum certificate signatures or application-layer protections. Maintain the endpoint's normal certificate chain, authentication and authorization as part of your usual deployment.

## Detect later policy changes

Use the [disk and runtime drift check](DRIFT.md) to compare a reviewed baseline with the effective behavior of a running endpoint.

## Reproduce the local tests

From the toolkit root, use a group-aware Python 3.15+, OpenSSL 3.5+ CLI, and compatible NGINX:

```sh
python3.15 nginx/test_policies.py --nginx /usr/sbin/nginx
```

The test validates each packaged configuration, runs an isolated NGINX on loopback with RSA and ECDSA P-256 test certificates, verifies hostname and certificate trust, checks the negotiated group at the client and confirms which requests reached the HTTP handler. It covers a hybrid-only client, a client advertising hybrid but initially sending only a classical key share, a classical-only TLS 1.3 client and a TLS 1.2 client. These checks cover full handshakes. Production performance, other TLS terminators and QUIC require separate measurements.

[OpenSSL group preferences](https://docs.openssl.org/3.5/man3/SSL_CTX_set1_curves/) · [NGINX HTTPS configuration](https://nginx.org/en/docs/http/ngx_http_ssl_module.html) · [NGINX virtual server selection](https://nginx.org/en/docs/http/server_names.html#virtual_server_selection)
