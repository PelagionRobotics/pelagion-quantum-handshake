---
template: home.html
hide:
  - navigation
  - toc
---

<!-- Landing page of the HTML documentation site (published as index.html).
     The introduction comes from docs/mkdocs/overrides/home.html. On GitHub,
     readers start at the repository README instead. Keep every claim here
     traceable to a current guide; the links show the source. -->

## Why this exists

<p class="pq-quote">You enabled hybrid TLS and one check passed. Are your clients actually using it?</p>

<p class="pq-lede">A team can enable hybrid key exchange, see one successful probe, and still have clients negotiating classical key exchange. PQ-TLS records the evidence that explains the difference, in terms a developer, an operator and a release reviewer can each check.</p>

[Read the project philosophy](../philosophy.md)

## How it works

Each tool observes a different point on the path. A result describes only what that point saw.

<div class="pq-grid pq-grid--3" markdown>
<div class="pq-card" markdown>
<span class="pq-card__step" aria-hidden="true">1</span>

### Find it in the source

<span class="pq-card__observer">Observer: your source checkout</span>

`pqtls-scan` lists routes and outbound HTTP clients in FastAPI, Flask, Django and Spring code, with file and line. It reads the code without running it.

[Discovery guide](../../pytest-pqtls/discovery/README.md)
{: .pq-card__links }
</div>
<div class="pq-card" markdown>
<span class="pq-card__step" aria-hidden="true">2</span>

### Check the handshake

<span class="pq-card__observer">Observer: one TLS connection</span>

`pqtls-check` records the key exchange group that a real handshake with your endpoint selected. The `pq_tls_server` pytest fixture does the same for your application's own HTTP client.

[Probe guide](../../pytest-pqtls/monitoring/README.md) · [Pytest fixture](../../pytest-pqtls/README.md)
{: .pq-card__links }
</div>
<div class="pq-card" markdown>
<span class="pq-card__step" aria-hidden="true">3</span>

### Count live traffic

<span class="pq-card__observer">Observer: one NGINX terminator</span>

The Rust collector counts hybrid and classical requests in NGINX access logs and exports them to Prometheus for dashboards and alerts.

[Collector guide](../../pytest-pqtls/collector/README.md)
{: .pq-card__links }
</div>
</div>

## What a result looks like

In the archived loopback example, the three observers reported this. <span class="pq-badge">Packaged sample, not a live measurement</span>

<div class="pq-stats">
  <div class="pq-stat">
    <span class="pq-stat__value">X25519MLKEM768</span>
    <span class="pq-stat__label">negotiated by the endpoint probe on its own connection</span>
  </div>
  <div class="pq-stat">
    <span class="pq-stat__value">2 hybrid · 1 classical</span>
    <span class="pq-stat__label">requests the NGINX collector observed at that listener</span>
  </div>
</div>

The classical request is the point: one passing probe does not mean every client uses hybrid key exchange. [Example deployment report (PDF)](../../local-example/report/report.pdf) · [Text-based HTML report](../../local-example/report/report.html) · [Run evidence (JSON)](../../local-example/report/report.json)

## Try it on the example service

No cloud account, running application or deployment is needed. The scanner only reads source code.

<div class="pq-example" markdown>
<ol class="pq-steps" markdown>
<li markdown="block">
<span class="pq-step__title">Install PQ-TLS</span>

You need Python 3.10 or later and Git. The [first-run guide](../first-run.md) also covers installing the reviewed 0.10.0 wheel, with its checksum, and an offline install.

<details class="pq-drawer" markdown>
<summary>Show the install commands</summary>

Run these from the directory where you want the checkout.

Linux or WSL2

```sh
git clone https://github.com/PelagionRobotics/pelagion-quantum-handshake.git
cd pelagion-quantum-handshake
python3 -m venv .pqtls-0.10 && . .pqtls-0.10/bin/activate
python -m pip install ./pytest-pqtls
```

Windows PowerShell

```powershell
git clone https://github.com/PelagionRobotics/pelagion-quantum-handshake.git
Set-Location pelagion-quantum-handshake
python -m venv .pqtls-0.10
.\.pqtls-0.10\Scripts\Activate.ps1
python -m pip install .\pytest-pqtls
```

</details>
</li>
<li markdown="block">
<span class="pq-step__title">Scan the example service</span>

With the PQ-TLS environment active, run this from the repository root. `--no-progress` keeps the output still, so you can read it at your own pace.

```sh
pqtls-scan --no-progress ./pytest-pqtls/examples/orders
```

</li>
<li markdown="block">
<span class="pq-step__title">Read the result</span>

The example has one source file with two FastAPI routes and one outbound HTTPX call. The JSON lists each finding with its file, line and kind.

| What the JSON reports | What it means |
|---|---|
| `"kind": "route"`, `"path_fragment": "/health"`, line 10 | The FastAPI health handler. |
| `"kind": "route"`, `"path_fragment": "/orders"`, line 15 | The FastAPI orders handler. |
| `"kind": "outbound"`, `"env_key": "ORDER_SERVICE_URL"`, line 18 | The HTTPX call. Its origin stays empty until a deployment maps it. |

<details class="pq-drawer" markdown>
<summary>Show the full output</summary>

Recorded on 2026-12-06 by running the command above against this repository's source. `"diagnostics": []` means nothing was skipped or misread.

```json
{
  "schema_version": 1,
  "source_files": {
    ".py": 1
  },
  "findings": [
    {
      "file": "app.py",
      "line": 10,
      "kind": "route",
      "framework": "FastAPI",
      "declaration": "get",
      "path_fragment": "/health",
      "origin": null,
      "env_key": null
    },
    {
      "file": "app.py",
      "line": 15,
      "kind": "route",
      "framework": "FastAPI",
      "declaration": "get",
      "path_fragment": "/orders",
      "origin": null,
      "env_key": null
    },
    {
      "file": "app.py",
      "line": 18,
      "kind": "outbound",
      "framework": "httpx",
      "declaration": "get",
      "path_fragment": null,
      "origin": null,
      "env_key": "ORDER_SERVICE_URL"
    }
  ],
  "diagnostics": []
}
```

</details>
</li>
</ol>

**Next:** map these findings to an endpoint you operate and measure it. [Check a deployment you operate](../first-run.md#check-a-deployment-you-operate)
</div>

## Choose your path

Pick the role closest to yours. Each path is a short reading order.

<div class="pq-grid pq-grid--3" markdown>
<div class="pq-card pq-path" markdown>
### Developer

<span class="pq-path__who">You write the service and its tests.</span>

1. [Scan source offline](../first-run.md)
2. [Add the fixture to a client test](../../pytest-pqtls/README.md#add-it-to-an-existing-test)
3. [Map findings to deployments](../../pytest-pqtls/discovery/README.md)
</div>
<div class="pq-card pq-path" markdown>
### Operator

<span class="pq-path__who">You run the TLS endpoints.</span>

1. [Probe an endpoint](../../pytest-pqtls/monitoring/README.md)
2. [Prefer or require hybrid on NGINX](../../pytest-pqtls/nginx/README.md)
3. [Detect policy drift](../../pytest-pqtls/nginx/DRIFT.md)
4. [Count live traffic](../../pytest-pqtls/collector/README.md)
</div>
<div class="pq-card pq-path" markdown>
### Reviewer

<span class="pq-path__who">You decide whether the evidence is enough.</span>

1. [What each result proves](../../LIMITATIONS.md)
2. [0.10.0 test evidence](../milestones/m02f2dc0b/test-evidence.md)
3. [Release inventory and checksums](../milestones/m02f2dc0b/release-inventory.md)
</div>
</div>

## Before you rely on a result

Every success has a scope. Open a result to see what it proves and what still needs separate evidence.

<details class="pq-drawer" markdown>
<summary>A source finding</summary>

**Proves:** a supported pattern exists in the scanned checkout. Paths are local declaration fragments.

**Needs separate evidence:** runtime registration, full mounted paths, service ownership and whether the code is active in a deployment.
</details>

<details class="pq-drawer" markdown>
<summary>A hybrid endpoint probe</summary>

**Proves:** a certificate-verified TLS 1.3 handshake with the configured origin selected X25519MLKEM768 from the probe's offer.

**Needs separate evidence:** the actual application client, every address behind a load balancer, other TLS legs, HTTP behavior and certificate signature algorithms.
</details>

<details class="pq-drawer" markdown>
<summary>A passing client fixture</summary>

**Proves:** the exercised application requests met the fixture's hybrid assertion.

**Needs separate evidence:** production traffic and protocols beyond the fixture's HTTP/1.x GET and fixed-length POST support.
</details>

<details class="pq-drawer" markdown>
<summary>A matching drift result</summary>

**Proves:** the sampled disk fingerprint and handshake behaviors matched the approved baseline and policy.

**Needs separate evidence:** full client compatibility, all resumption scenarios and all possible server configurations.
</details>

<details class="pq-drawer" markdown>
<summary>Collector counts</summary>

**Proves:** request-bearing NGINX access-log records at the observed terminator.

**Needs separate evidence:** unique handshakes, rejected pre-HTTP handshakes, other terminators and traffic missed during downtime.
</details>

From the [limitations guide](../../LIMITATIONS.md), which also covers discovery coverage and validation status.

## Read it in your language

The field guide, *Verifying hybrid TLS in a running service*, is available in 13 languages, each with a PDF. These editions capture the 0.8.0 guidance; the current documentation is in English.

<!-- pq:languages -->

[All editions, technical reviews and toolkit translations](../../editions/README.md)

## Need a hand?

Select **Quick help** in the corner of any page for short answers and links. To report a problem, including an accessibility barrier, describe what you tried and what happened. [How to report a barrier](../../ACCESSIBILITY.md#report-an-accessibility-barrier)
