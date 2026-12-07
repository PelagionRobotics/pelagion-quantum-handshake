---
name: pqtls-demo
description: Run the account-free PQ-TLS upload demo, reproduce the hybrid pass and classical regression, or show the included example report.
---

# Run the loopback example

Open the extracted release root. For a read-only walkthrough, open `local-example/report/report.html` or `local-example/report/report.pdf` and report its recorded capture time. For a new measurement, run the packaged pytest example.

1. Start in `pytest-pqtls/`. Use an existing suitable virtual environment or create one as below. The simplest setup uses Python 3.15+ linked to OpenSSL 3.5+ with X25519MLKEM768 enabled. Use `python -c "import ssl; print(ssl.OPENSSL_VERSION)"` to inspect the active interpreter. The wheel's dependencies may need to be installed before an offline run.

```sh
python3.15 -m venv .venv
. .venv/bin/activate
python -m pip install ./dist/pytest_pqtls-0.9.1-py3-none-any.whl
python -m pytest -q -s examples/test_upload.py
```

2. Capture the exit status and group count. On the compatible runtime the normal upload passes and records X25519MLKEM768. Then exercise the same test with the example client restricted to X25519. This POSIX prefix affects just one invocation.

```sh
PQTLS_DEMO_CLASSICAL=1 python -m pytest -q examples/test_upload.py
```

3. Inspect the failure. The classical control is demonstrated only if the upload completes and the group assertion reports a classical group. A setup error, timeout, or certificate error is a different result. On PowerShell use the activation and temporary environment-variable instructions in `pytest-pqtls/README.md`.

Report both observed groups and both pytest outcomes. For a two-interpreter setup use the helper option documented in that README. For cloud-template examples, start with the companion cloud-examples ZIP's own README if the user supplied it. The fixture demo in this archive runs entirely on loopback.
