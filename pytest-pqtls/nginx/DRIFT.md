# Detect configuration and runtime policy drift

Use `pqtls-drift` when you need to know whether a deployed NGINX listener still follows an approved TLS policy. A hybrid negotiation alone can succeed under both the preferred and required profiles. This check compares the NGINX files with an approved fingerprint and exercises the running endpoint with fresh TLS connections, including a classical-only offer. It sends no HTTP requests and never reloads NGINX or corrects the policy.

## Approve a baseline once

Install the toolkit wheel on the checker and use Python 3.15+ linked with hybrid-capable OpenSSL 3.5+ for the runtime tests. The checker needs the same NGINX executable, main config, prefix, permissions and filesystem view used to validate the deployment. Set `--prefix` when your instance uses a custom prefix. Choose the HTTPS origin for the listener you own.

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

Add `--ca-file /path/to/private-ca.pem` for private trust roots. To check a specific replica, add `--connect-ip 192.0.2.10`. The client still uses the approved origin's hostname for SNI and certificate verification. Each run selects one destination IP for its offers. A load balancer can still choose different backends per TCP connection. For per-replica assurance, target each relevant backend directly and keep the metric identity and file distinct. The path must terminate TLS at the listener being checked.

| Disk | Runtime | Interpretation |
| --- | --- | --- |
| match | match | The on-disk fingerprint matches, and the sampled handshakes behaved as expected. |
| drift | match | The files changed. An edit awaiting reload, an unrelated edit, or behavior outside the probes could explain this. |
| drift | drift | The files changed and a sampled handshake contradicted the declared policy. |
| match | drift | The files match the baseline while the contacted endpoint behaves differently. Check loaded workers, rollout state and the actual TLS termination point. |
| inconclusive | any | The disk check could not read or validate the configuration. The runtime evidence remains available when the baseline is readable. |
| any | inconclusive | The probe lacks a trustworthy result, for example after a connection, trust or runtime capability failure. |

The JSON includes an overall result, independent disk/runtime results, and available per-offer evidence. Exit 0 means both checks match, 1 means at least one confirmed difference, and 2 means insufficient evidence, invalid invocation, failed metrics publication, or a report that could not be written to stdout (the released 0.10.0 wheel exits 1 or 120 in that last case). A confirmed difference takes priority over an inconclusive result in the other dimension's findings.

### Choose a separate snapshot path

Keep `--metrics-file` separate from the main and included configuration files, baseline, supplied CA and retry files, and NGINX executable. Choose a filename outside NGINX include globs. The check rejects aliases to known inputs and uses atomic replacement for a separate destination when the file inventory is verified. If inventory is incomplete (for example, `nginx -T` fails or a header is ambiguous), publication can only create a new destination atomically. It will not replace any existing entry, even a dangling symlink. If the destination already exists or the filesystem does not support create-only publication, the check leaves any old snapshot in place, retains its JSON findings, emits `metrics_write_failed`, and exits 2. Use a fresh path to publish the findings, or restore a verifiable inventory before refreshing the normal path.

This guard trusts the selected NGINX executable and stable, operator-controlled inputs and output directory. It verifies section headers and file contents from the successful dump used for the digest, without printing either NGINX output stream. The dump is not an inventory of arbitrary files referenced by directives, such as private credentials or custom-module data. Keep those files separate from the metrics path as well.

### What the runtime test establishes

Both profiles get a verified TLS 1.3 client that advertises hybrid but sends a classical key share first. The expected selection is X25519MLKEM768. Both also get a classical-only TLS 1.3 client offering X25519, P-256 and P-384. A preferred endpoint should serve that client. A required endpoint should reject it. The required profile additionally gets a TLS 1.2 attempt. A verified classical or TLS 1.2 success on that endpoint is direct evidence of a policy mismatch.

For an expected rejection, the checker accepts specific TLS handshake-failure or protocol-version alerts from the contacted path. A pass also needs a verified positive control. A timeout, DNS failure, closed connection or failed certificate validation supplies insufficient evidence. TLS rejections alone do not authenticate the rejecting peer or reveal the exact rejecting directive. Results apply to new full handshakes with these offers. They do not exhaust all group combinations, session resumption, or application-layer behavior.

## Alert and recover

Schedule the check in your existing runner, for example every 10 minutes, and load `monitoring/pqtls.rules.yml` in Prometheus. Register `check: policy_drift` for the expected service/environment in the existing inventory when you want missing-run alerts. The bundled snapshot freshness window is 30 minutes. Use a separate metrics file from the fixture and endpoint probe.

- `PQTLSPolicyDrift` fires on a fresh confirmed mismatch, with `dimension="disk"` or `dimension="runtime"`.
- `PQTLSPolicyDriftInconclusive` reports a fresh check lacking evidence for that dimension.
- `PQTLSCheckMissing` covers registered checks that stop producing fresh snapshots.

The [optional Slack route](../monitoring/slack/README.md) handles the new alert names. Update both the Prometheus rules and Slack fragments when upgrading. A fresh matching run clears that dimension's drift condition. Check freshness and inconclusive alerts alongside recovery notifications.

To reproduce the edit, reload, revert and recovery sequence, install the wheel in a compatible interpreter and run `python nginx/test_drift.py --nginx /usr/sbin/nginx` from the toolkit root. The test only changes a temporary local NGINX instance.
