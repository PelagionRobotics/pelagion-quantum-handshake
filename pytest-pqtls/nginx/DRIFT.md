# Detect configuration and runtime policy drift

Use `pqtls-drift` when you need to know whether a deployed NGINX listener still follows an approved TLS policy. A hybrid negotiation alone can succeed under both the preferred and required profiles. This check compares the NGINX files with an approved fingerprint and exercises the running endpoint with fresh TLS connections, including a classical-only offer. It sends no HTTP requests and never reloads NGINX or corrects the policy.

## Approve a baseline once

Install the toolkit wheel on the checker and use Python 3.15+ linked with hybrid-capable OpenSSL 3.5+ for the runtime tests. The [client certificate options](#client-certificates-and-the-refused-outcome) are not in the 0.10.1 wheel: for those, install from the source tree as that section says. The checker needs the same NGINX executable, main config, prefix, permissions and filesystem view used to validate the deployment. Set `--prefix` when your instance uses a custom prefix. Choose the HTTPS origin for the listener you own.

```sh
pqtls-drift baseline --config /etc/nginx/nginx.conf \
  --policy require-hybrid --origin https://api.example.com \
  > api-baseline.candidate.json
```

Generate the candidate from a reviewed, known-good deployment or an equivalent build mounted at the same paths. Review the intended policy, endpoint and digest. Run a check against that known-good listener, then store the accepted JSON in version control or a read-only deployment artifact. Replacing the approved file is a separate operator action. Scheduled checks only read the approved file. For an intentional change, review a new candidate before accepting it.

The JSON contains the origin, expected profile, schema version and SHA-256 of the entire successful `nginx -T` output. It contains no configuration dump. The fingerprint includes main and included configuration text, filenames and ordering. Edits to comments or unrelated NGINX directives also flag disk drift. Referenced certificate/key contents, external environment and alternate process startup flags are outside that fingerprint. A missing or invalid config yields an inconclusive disk result. [NGINX command-line reference](https://nginx.org/en/docs/switches.html)

## Run after deploy and periodically

```sh
pqtls-drift check --baseline /etc/pqtls/api-baseline.json \
  --config /etc/nginx/nginx.conf \
  --metrics-file /var/lib/node_exporter/textfile_collector/api-drift.prom \
  --service api --environment production
```

Add `--ca-file /path/to/private-ca.pem` for private trust roots. An empty value stops the check with exit 2. To check a specific replica, add `--connect-ip 192.0.2.10`. The client still uses the approved origin's hostname for SNI and certificate verification. Each run selects one destination IP for its offers. A load balancer can still choose different backends per TCP connection. For per-replica assurance, target each relevant backend directly and keep the metric identity and file distinct. The path must terminate TLS at the listener being checked.

If the endpoint asks for a client certificate, `check` can present one: add `--client-cert FILE --client-key FILE`, and `--client-key-passphrase-env NAME` for an encrypted key. The options work as they do for `pqtls-check`; the [probe guide](../README.md#check-an-endpoint-that-asks-for-a-client-certificate) lists the rules for the files and the passphrase variable. `pqtls-drift baseline` does not take them.

| Disk | Runtime | Interpretation |
| --- | --- | --- |
| match | match | The on-disk fingerprint matches, and the sampled handshakes behaved as expected. |
| drift | match | The files changed. An edit awaiting reload, an unrelated edit, or behavior outside the probes could explain this. |
| drift | drift | The files changed and a sampled handshake contradicted the declared policy. |
| match | drift | The files match the baseline while the contacted endpoint behaves differently. Check loaded workers, rollout state and the actual TLS termination point. |
| inconclusive | any | The disk check could not read or validate the configuration. The runtime evidence remains available when the baseline is readable. |
| any | inconclusive | The probe lacks a trustworthy result, for example after a connection, trust or runtime capability failure. |

The JSON includes an overall result, independent disk/runtime results, and available per-offer evidence. Exit 0 means both checks match, 1 means at least one confirmed difference, and 2 means insufficient evidence, invalid invocation, failed metrics publication, or a report that could not be written to stdout (version 0.10.0 exits 1 or 120 in that last case). A confirmed difference takes priority over an inconclusive result in the other dimension's findings.

### Choose a separate snapshot path

`--metrics-file` needs the path of a file: an empty value stops the check with exit 2. Keep it separate from the main and included configuration files, baseline, supplied CA and retry files, and NGINX executable. Choose a filename outside NGINX include globs. The check rejects aliases to known inputs and uses atomic replacement for a separate destination when the file inventory is verified. If inventory is incomplete (for example, `nginx -T` fails or a header is ambiguous), publication can only create a new destination atomically. It will not replace any existing entry, even a dangling symlink. If the destination already exists or the filesystem does not support create-only publication, the check leaves any old snapshot in place, retains its JSON findings, emits `metrics_write_failed`, and exits 2. Use a fresh path to publish the findings, or restore a verifiable inventory before refreshing the normal path.

The environment variable `SSLKEYLOGFILE` must not name one of these files, the metrics file or the file that `SSL_CERT_FILE` names, because OpenSSL would append TLS session secrets to it. Such a check exits 2 before it connects and leaves the file as it was. Only `nginx -T` names the included files, so the check cannot recognize one of them when that command fails. The 0.10.1 wheel and earlier wheels do not make this check.

This guard trusts the selected NGINX executable and stable, operator-controlled inputs and output directory. It verifies section headers and file contents from the successful dump used for the digest, without printing either NGINX output stream. The dump is not an inventory of arbitrary files referenced by directives, such as private credentials or custom-module data. Keep those files separate from the metrics path as well.

### What the runtime test establishes

Both profiles get a verified TLS 1.3 client that advertises hybrid but sends a classical key share first. The expected selection is X25519MLKEM768. Both also get a classical-only TLS 1.3 client offering X25519, P-256 and P-384. A preferred endpoint should serve that client. A required endpoint should reject it. The required profile additionally gets a TLS 1.2 attempt. A verified classical or TLS 1.2 success on that endpoint is direct evidence of a policy mismatch.

For an expected rejection, the checker accepts specific TLS handshake-failure or protocol-version alerts from the contacted path. A pass also needs a verified positive control. A timeout, DNS failure, failed certificate validation, or a connection that ends before the handshake completes supplies insufficient evidence. TLS rejections alone do not authenticate the rejecting peer or reveal the exact rejecting directive. Results apply to new full handshakes with these offers. They do not exhaust all group combinations, session resumption, or application-layer behavior.

### Client certificates and the `refused` outcome

These options and the `refused` outcome are in the source tree. The 0.10.1 wheel and earlier wheels do not have them, so install the toolkit from this checkout first (`python -m pip install -e .` in `pytest-pqtls/`).

The three overall states stay `match`, `drift` and `inconclusive`, with exit codes 0, 1 and 2. A per-offer outcome can also be `refused`, next to `accepted`, `rejected` and `unknown`. It means the server refused this client with a TLS alert about its certificate: after a completed handshake in TLS 1.3, and inside the handshake for the `tls12` offer when a client certificate is configured. The offer carries `reason` and `alert`, and after a completed handshake also `group` and `version`. A refused offer never counts as a pass, and it cannot hide drift. After a completed handshake it still shows the group the server chose, and that group is judged like the group of an accepted offer. When the policy forbids it, the offer is `drift` and the endpoint reports `drift` with exit 1, and `refusal` in the runtime result names the refusal beside it. That is the case under the strict policy for a server that completes the classical offer on X25519 and only then refuses the client, and under either policy for a hybrid offer that ended on a classical group. When no offer shows a forbidden group, the endpoint is `inconclusive`, and `reason` in its JSON names the refusal. A TLS 1.2 refusal inside the handshake shows no group, so that offer stays `inconclusive`. An offer whose connection ends after a completed handshake, before the server's verdict, is `unknown` with the reason `closed_after_handshake`. It keeps `group` and `version`, and that group is judged in the same way. When the policy forbids it, the offer is `drift` and the endpoint reports `drift` with exit 1, and `reason` in the runtime result names `closed_after_handshake` beside it. Otherwise the offer stays `inconclusive`, and so does the endpoint unless another offer is `drift`. It never counts as a pass. An `unknown` offer without a `group` did not complete its handshake and is always `inconclusive`. When a certificate is configured, accepted offers carry `client_certificate`; `presented` means the certificate was sent, not that the server accepted it.

After a handshake in which the server asked for a client certificate, the checker waits for the server's verdict, as the probe does. An offer to a server that asked for none is not waited for. The wait ends at once when the server sends a session ticket or data, and otherwise lasts up to `max(1 second, 4 x the TLS handshake time)`, never longer than the timeout. A refusal at the HTTP level, as NGINX's `ssl_verify_client` makes it, is not visible. A refusal that arrives after the wait is not seen either. Details are in the [probe guide](../README.md#check-an-endpoint-that-asks-for-a-client-certificate).

TLS 1.2 limit: the `tls12` offer is the only one that uses TLS 1.2. A TLS 1.2 server that demands a certificate and gets none answers with `handshake_failure` inside the handshake, which looks the same as a policy rejection, so that offer reads `rejected`.

## Alert and recover

Schedule the check in your existing runner, for example every 10 minutes, and load `monitoring/pqtls.rules.yml` in Prometheus. Register `check: policy_drift` for the expected service/environment in the existing inventory when you want missing-run alerts. The bundled snapshot freshness window is 30 minutes. Use a separate metrics file from the fixture and endpoint probe.

- `PQTLSPolicyDrift` fires on a fresh confirmed mismatch, with `dimension="disk"` or `dimension="runtime"`.
- `PQTLSPolicyDriftInconclusive` reports a fresh check lacking evidence for that dimension.
- `PQTLSCheckMissing` covers registered checks that stop producing fresh snapshots.

The [optional Slack route](../monitoring/slack/README.md) handles the new alert names. Update both the Prometheus rules and Slack fragments when upgrading. A fresh matching run clears that dimension's drift condition. Check freshness and inconclusive alerts alongside recovery notifications.

To reproduce the edit, reload, revert and recovery sequence, install the wheel in a compatible interpreter and run `python nginx/test_drift.py --nginx /usr/sbin/nginx` from the toolkit root. The test only changes a temporary local NGINX instance.
