# First run

Produce an inventory of two FastAPI routes and one outbound HTTPX call. You need Python 3.10+ and either Git or the reviewed 0.11.1 wheel. The scan runs locally from the example below and requires no cloud account, running application, FastAPI installation or deployment hostname.

## Install PQ-TLS

Install from a clone of this repository, or from the reviewed 0.11.1 wheel attached to the [v0.11.1 release](https://github.com/PelagionRobotics/pelagion-quantum-handshake/releases/tag/v0.11.1). Both create the same `.pqtls-0.11` virtual environment that the later steps use. If `python3 -m venv` stops with "ensurepip is not available", install the venv package first. On Debian or Ubuntu that is `sudo apt install python3-venv`.

### Install from a clone of this repository

pip builds the toolkit from the `pytest-pqtls/` source and resolves its dependencies through your configured package index. Run the commands from the directory where you want the checkout.

Linux or WSL2

```sh
git clone https://github.com/PelagionRobotics/pelagion-quantum-handshake.git
cd pelagion-quantum-handshake
python3 -m venv .pqtls-0.11 &&
  .pqtls-0.11/bin/python -m pip install ./pytest-pqtls
```

Windows PowerShell

```powershell
git clone https://github.com/PelagionRobotics/pelagion-quantum-handshake.git
Set-Location pelagion-quantum-handshake
python -m venv .pqtls-0.11
if ($LASTEXITCODE -ne 0) { throw 'Virtual environment creation failed' }
.\.pqtls-0.11\Scripts\python.exe -m pip install .\pytest-pqtls
```

### Verify and install the 0.11.1 wheel

Download the reviewed `pytest_pqtls-0.11.1-py3-none-any.whl` and its detached `release-manifest.json` from the [v0.11.1 release](https://github.com/PelagionRobotics/pelagion-quantum-handshake/releases/tag/v0.11.1). Run the commands from the directory containing the wheel and choose an unused virtual environment path. The commands verify the wheel’s SHA-256 and let pip resolve dependencies through your configured package index. A fresh pip resolution may select dependency artifacts outside the audited profiles. [Release checks and checksums](../verification/0.11.1.md)

Linux or WSL2

```sh
wheel=pytest_pqtls-0.11.1-py3-none-any.whl
printf '%s  %s\n' '3d3672bb27b4dcc730846809a39a208613d55d24bf8c9a87baceddc20687676e' "$wheel" | sha256sum --strict -c - &&
  python3 -m venv .pqtls-0.11 &&
  .pqtls-0.11/bin/python -m pip install "./$wheel"
```

Windows PowerShell

```powershell
$wheel = '.\pytest_pqtls-0.11.1-py3-none-any.whl'
if ((Get-FileHash -LiteralPath $wheel -Algorithm SHA256).Hash -ne '3d3672bb27b4dcc730846809a39a208613d55d24bf8c9a87baceddc20687676e') {
    throw '0.11.1 wheel checksum mismatch'
}
python -m venv .pqtls-0.11
if ($LASTEXITCODE -ne 0) { throw 'Virtual environment creation failed' }
.\.pqtls-0.11\Scripts\python.exe -m pip install $wheel
```

#### Install offline from the audited dependency wheels

Audited dependency sets exist only for CPython 3.10 and 3.15 on x86-64. Pick the profile for your platform and interpreter. Other Python versions and platforms have no audited set and use the online install above. The dependency sets are the ones audited for 0.10.0; 0.10.1, 0.11.0 and 0.11.1 change no dependency. [What was run again for 0.11.1](../verification/0.11.1.md#what-was-not-run-again)

| Platform | Tested interpreter | Core profile | `[test]` profile |
|---|---|---|---|
| Linux or WSL2 | CPython 3.15.0rc2 | `wsl-core` | `wsl-test` |
| Linux or WSL2 | CPython 3.15.2 | `wsl-stable-core` | `wsl-stable-test` |
| Linux or WSL2 | CPython 3.10.22 | `wsl-310-core` | — |
| Windows | CPython 3.15.0rc3 | `windows-core` | — |
| Windows | CPython 3.10.18 | `windows-310-core` | — |

Obtain each dependency wheel listed for your profile at its recorded filename and SHA-256 and put them in a local `wheelhouse` directory. Keep the project wheel in the current directory, as above. In `audited-requirements.txt`, write one pinned requirement per package with its digest, for example `pytest-pqtls==0.11.1 --hash=sha256:3d3672bb27b4dcc730846809a39a208613d55d24bf8c9a87baceddc20687676e`. Use `pytest-pqtls[test]==0.11.1` for a test profile. The manifest’s `validated_dependency_profiles` and `additional_qualified_dependency_profiles` record the exact artifacts. [Audited installation](milestones/m02f2dc0b/release-inventory.md#install-with-the-reviewed-wheel)

The release does not include dependency wheels. Prepare your own copy from the manifest as described above. [Local audit inputs](milestones/m02f2dc0b/release-inventory.md#install-with-the-reviewed-wheel)

Run the commands from the directory containing the project wheel. Replace `python3` or `python` with the interpreter for your profile. pip finds the project wheel in the current directory and its dependencies in `wheelhouse`.

Linux or WSL2

```sh
wheel=pytest_pqtls-0.11.1-py3-none-any.whl
printf '%s  %s\n' '3d3672bb27b4dcc730846809a39a208613d55d24bf8c9a87baceddc20687676e' "$wheel" | sha256sum --strict -c - &&
  python3 -m venv .pqtls-0.11 &&
  .pqtls-0.11/bin/python -m pip install --no-index --only-binary=:all: --require-hashes \
    --find-links . --find-links ./wheelhouse -r audited-requirements.txt
```

Windows PowerShell

```powershell
$wheel = '.\pytest_pqtls-0.11.1-py3-none-any.whl'
if ((Get-FileHash -LiteralPath $wheel -Algorithm SHA256).Hash -ne '3d3672bb27b4dcc730846809a39a208613d55d24bf8c9a87baceddc20687676e') {
    throw '0.11.1 wheel checksum mismatch'
}
python -m venv .pqtls-0.11
if ($LASTEXITCODE -ne 0) { throw 'Virtual environment creation failed' }
.\.pqtls-0.11\Scripts\python.exe -m pip install --no-index --only-binary=:all: --require-hashes --find-links . --find-links .\wheelhouse -r audited-requirements.txt
```

## Scan the example service

Use the repository's [Orders example](../pytest-pqtls/examples/orders/app.py), or create `example/` and save the standalone sample below as `example/app.py`. Use `mkdir -p example` on Linux or WSL2 or `New-Item -ItemType Directory -Force example` in PowerShell. The scanner reads the file without running it.

```python
import os

import httpx
from fastapi import FastAPI

app = FastAPI()


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/orders")
async def orders():
    async with httpx.AsyncClient(base_url=os.environ["ORDER_SERVICE_URL"]) as client:
        return (await client.get("/orders")).json()
```

From the same directory on Linux or WSL2, run `.pqtls-0.11/bin/pqtls-scan --no-progress ./example`. On Windows PowerShell, run `.\.pqtls-0.11\Scripts\pqtls-scan.exe --no-progress .\example`. You can substitute the directory of the repository example.

In an interactive terminal, a scan pulse runs on stderr and a summary gives the totals. A small scan may finish on the first frame. Use `--no-progress` to disable the display or `NO_COLOR=1` to disable color. stdout remains JSON. [Accessibility and text-based results](../ACCESSIBILITY.md)

| Finding in `app.py` | What you should see |
|---|---|
| FastAPI health handler | A route with path fragment `/health`. |
| FastAPI orders handler | A second route with path fragment `/orders`. |
| HTTPX call from the orders handler | An outbound finding with `env_key` set to `ORDER_SERVICE_URL`. Its resolved origin is empty until a deployment supplies a mapping. |

The expected count is one source file, two routes, one outbound call and zero diagnostics. Compare the inventory with the [example source](../pytest-pqtls/examples/orders/app.py). This completes the offline first run.

## Try the hybrid TLS demo

Use the client fixture demo on Linux or WSL2 with group-aware Python 3.15 and OpenSSL 3.5. Windows verification covers the offline scan above. [Local client fixture demo](../pytest-pqtls/README.md#run-the-demo) · [Reviewer test evidence](milestones/m02f2dc0b/test-evidence.md)

## Check a deployment you operate

When you are ready to check a deployment you operate, use a group-aware TLS runtime. The Linux/WSL2 loopback checks used Python 3.15 with OpenSSL 3.5. Live cloud validation is deferred. From the repository root, copy the example configuration, replace its origins with hostnames you operate, and match the service directory or environment keys in your repository.

```sh
cp pytest-pqtls/discovery/deployment.example.json deployment.json
# Edit deployment.json for your service
/path/to/.pqtls-0.11/bin/pqtls-scan-check /path/to/your/repository --config deployment.json > checks.json
```

For the bundled orders example, scan its directory and set the inbound origin’s `route_roots` to `["."]`. Bind `ORDER_SERVICE_URL` to the actual outbound origin if you want to measure that dependency too. Inspect `endpoint_checks`, `unresolved_findings`, and the links on each finding. A private endpoint may need `--ca-file`. An unsupported TLS runtime produces an explicit inconclusive reason. [Discovery guide and exit codes](../pytest-pqtls/discovery/README.md)

## Share feedback

Open a [bug report](https://github.com/PelagionRobotics/pelagion-quantum-handshake/issues/new/choose) with a short reproduction: your operating system, Python version, command, expected result and sanitized output. Report a vulnerability privately, as the [security policy](../SECURITY.md) describes.
