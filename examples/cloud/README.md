# PQ-TLS 0.8.0 cloud examples

You can start on a laptop with no cloud account. The same probe can then check a staging endpoint or the managed endpoints described in the three deployment guides. The result records one client-to-edge path and one sampled address.

## Run locally

From the extracted `pqtls-cloud-examples` directory, use Python 3.15 or later with OpenSSL 3.5+ and the `openssl` executable on PATH. The bundled 0.8.0 wheel supplies the TLS handshake functions directly. The basic demo requires no pip install. Each run creates a one-day local certificate, starts a loopback listener, measures it and removes the private key and listener on exit.

```sh
python3.15 local_demo.py --out runs/compatible
python3.15 local_demo.py --policy hybrid-only --out runs/strict
```

Open `runs/compatible/report.html` and `runs/strict/report.html`. Both should show an accepted hybrid-only offer. In the first report the classical-only offer should also succeed. In the second it should return a TLS rejection. Each run needs a fresh output directory. You can also [read the hybrid-only example PDF](samples/local-hybrid-only/report.pdf) before running the demo.

To create a PDF during a new run, supply `--pdf-python` with a Python interpreter that has ReportLab 4.x installed. Alternatively, render a saved JSON report on any machine with Python and ReportLab:

```sh
python -m pip install 'reportlab>=4.2,<5'
python shared/render_pdf.py runs/compatible/report.json runs/compatible/report.pdf
```

## Check an existing staging endpoint

Use a hostname you operate and a certificate that the test machine trusts. This performs three fresh TLS 1.3 handshakes, sends no application requests and uses no cloud API credentials.

```sh
python3.15 shared/cloud_check.py https://staging.example.org --out runs/staging
```

The mixed offer includes X25519MLKEM768 and three classical groups. The other offers isolate X25519MLKEM768 and the classical groups X25519, P-256 and P-384. `--peer-ip` selects an address while preserving SNI and hostname verification. Otherwise the checker uses the first DNS address returned and records it. Use `--ca-file` for a trusted private CA.

| Setting | Exit 0 means |
|---|---|
| `--expect observe` (default) | The three offers returned interpretable outcomes, with at least one certificate-verified success. Read the actual groups. |
| `--expect compatible` | The mixed, hybrid-only and classical-only offers each succeeded. The mixed offer's chosen group is shown separately. |
| `--expect hybrid-only` | The mixed and hybrid-only offers negotiated X25519MLKEM768 and the sampled classical-only offer got an explicit rejection. |

A mismatch returns 1. Untrusted certificates, timeouts, indeterminate outcomes and operational failures return 2. A rejected handshake cannot authenticate the server on its own. A positive control on the same address supplies identity evidence. These tests cover the offered groups, TLS version and address; each backend connection or additional edge address needs its own evidence.

## Deploy an example later

| Provider | Template and guide | Account-free example output |
|---|---|---|
| AWS | [Application Load Balancer / CloudFormation](aws/README.md) | [HTML](samples/aws-alb/report.html) · [PDF](samples/aws-alb/report.pdf) · [JSON](samples/aws-alb/report.json) |
| Google Cloud | [Global external Application Load Balancer / Terraform](gcp/README.md) | [HTML](samples/gcp-alb/report.html) · [PDF](samples/gcp-alb/report.pdf) · [JSON](samples/gcp-alb/report.json) |
| Azure | [Front Door Standard / ARM](azure/README.md) | [HTML](samples/azure-front-door/report.html) · [PDF](samples/azure-front-door/report.pdf) · [JSON](samples/azure-front-door/report.json) |

All three sample reports contain real **loopback** measurements, labeled with the intended guide. They carry no provider attestation or cloud traffic. A team with a staging account can follow its guide, record the effective configuration, run the checker and tear down the example. Creating these managed endpoints can incur charges.

[Verification record](VERIFICATION.md) · [File checksums](SHA256SUMS)
