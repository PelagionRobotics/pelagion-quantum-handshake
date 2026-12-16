---
name: pqtls-audit
description: Audit a team's own project for hybrid post-quantum TLS readiness. Inventory the source offline, probe only the targets the user approves, and report each endpoint's owner with a phased plan.
---

# Audit a project for readiness

Run the installed PQ-TLS commands against the team's own checkout. Paths beginning with `pytest-pqtls/` or `local-example/` below refer to the PQ-TLS repository. Read [readiness basics](../../../docs/readiness-basics.md) for why key exchange comes first and for the runtime version table. Two rules hold for the whole audit: connect only to targets the user has approved in this conversation, and never print a secret, token or private key. Report the name of an environment variable, never its value, and leave `.env` and key files unopened.

Some options below are newer than the 0.10.1 wheel: the client certificate options, `--offer-hybrid-only`, `--write-handshake`, `--baseline-handshake` and `--fail-on-drift`. Run `pqtls-check --help` first. Where it does not list an option, either install the toolkit from the source tree (`python -m pip install -e .` in `pytest-pqtls/`) or leave that part out and say so in the report.

**1. Inventory offline.** This step opens no network connection and does not run the application.

```sh
pqtls-scan --no-progress --crypto-inventory --infra-inventory /path/to/repo > inventory.json
```

Keep the exit status: 0 for a completed inventory, 2 for input errors or scan diagnostics. Read the routes and outbound calls, then `crypto_inventory` and `infra_inventory` with their `diagnostics`. These are source declarations. They show where to measure, not what a deployment negotiates. `pytest-pqtls/discovery/README.md` lists the recognized patterns.

**2. Propose targets and wait.** From the inventory and the user's own description, write the exact list you propose to contact: host, port, protocol, and who runs each one (the team or a named vendor). Ask which of them demand a client certificate, and where the team keeps the certificate and key files for those. Ask the user to approve, remove or add entries, then wait for the answer. A host that appears only in source stays unprobed until it is approved.

**3. Probe the approved targets.** Use a Python with TLS group reporting, such as Python 3.15 linked to OpenSSL 3.5. Run one command per approved HTTPS origin. Keep the JSON and the exit status (0 hybrid, 1 classical, 2 inconclusive, and 3 refused where the version has the client certificate options).

```sh
pqtls-check "https://$HOST:$PORT" --require-hybrid > "$HOST.json"
```

Add `--ca-file` for a private CA. An `unsupported_runtime` reason describes the checker's Python, not the endpoint.

A `refused` result means the handshake completed and the server then refused the client. `group` still holds what was negotiated, and `reason` says whether a certificate was missing or rejected. For an endpoint that demands one, add `--client-cert FILE --client-key FILE`, and `--client-key-passphrase-env NAME` when the key is encrypted. Pass the paths the user gave you. `client_certificate: "presented"` means the certificate was sent, not that the server accepted it (`pytest-pqtls/README.md`).

After a classical result, run that origin again with `--offer-hybrid-only` added. The probe then makes a second handshake that offers the hybrid group alone and adds `hybrid_only` to the JSON. `accepted` means something at that address supports the hybrid group and still chose a classical one, so the fix is the group preference at the terminator. `rejected` means the terminator that answered does not accept it, so it needs an upgrade or a setting that enables the group. `unknown` means run it again. The result and the exit status stay those of the first handshake (`pytest-pqtls/monitoring/README.md`).

The SSH, mail and PostgreSQL checks are opt-in and narrower. They take a configured name with `--protocol-config` in place of a URL, exit 0 or 2, and reject `--require-hybrid` and the other HTTPS options.

```sh
pqtls-check --protocol smtp --protocol-config targets.json sample
```

`--protocol` also accepts `ssh`, `imap`, `pop3` and `postgres`. Mail and PostgreSQL targets must be loopback listeners the team owns. The SSH check verifies a recorded exchange and contacts no peer. In the current source its `kex` field also labels the key exchange names in the recording as `hybrid`, `post_quantum`, `classical` or `unknown`. A label describes the recorded names and verifies nothing. `pytest-pqtls/protocols/README.md` defines the configuration. Record a remote SSH, mail or database server as not measured.

**4. Measure the client and live traffic.** A probe shows what an endpoint selects from the probe's own offer. Do not infer the application's client or real traffic from version numbers. For a Python client, add the `pq_tls_server` fixture as the `pqtls-integrate` skill describes. For an NGINX terminator the team runs, compare it with an approved baseline using `pqtls-drift check --baseline BASELINE --config /etc/nginx/nginx.conf` (`pytest-pqtls/nginx/DRIFT.md`) and count live requests with `pqtls-collector --log PATH` (`pytest-pqtls/collector/README.md`). List whichever of these the team has not run as an open measurement.

**5. Report.** Start with the capture time and where the commands ran. Give every result its observation point: the source scan, this probe on this network path, the client fixture, or the terminator's log. Keep current measurements apart from anything quoted from the packaged sample in `local-example/`.

| Section | Contents |
|---|---|
| Endpoints | One row per approved target: target, negotiated group, class (the probe's `hybrid`, `classical`, `refused` or `inconclusive` with its reason, or not measured), the `hybrid_only` outcome where one was taken, and owner (the team or a vendor). |
| Source and crypto findings | Routes and outbound calls with file and line, then crypto and infrastructure findings as source-only evidence, with any diagnostics. |
| Plan | Phase 1: what the team controls now, such as its own terminators and client settings. An endpoint of the team's whose hybrid-only offer was `accepted` belongs here. Phase 2: runtime upgrades, checked against the version table. Phase 3: a vendor watchlist with the exact `pqtls-check` command to run again later. |

For the watchlist, where the version has the options, save what each vendor endpoint looks like today with `--write-handshake FILE` and keep the file. A later run with `--baseline-handshake FILE` adds `handshake_drift` to the JSON. `server_changed` says the vendor's side of the handshake is different, which is the moment to probe again and update the plan. With `--fail-on-drift` that run exits 4.

Finish with what was not measured and why.
