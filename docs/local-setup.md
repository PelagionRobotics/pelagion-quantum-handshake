# Local setup record

> **About this public repository.** This is a dated record of how the project was first assembled on the maintainer's machine. The public history starts from a snapshot taken on 2026-12-07. The commit, the sibling directory and the counts named here belong to the earlier private development history.

Onboarded on 4 December 2026 in `<workspace>\pelagion-quantum-handshake`. The branch is `main`. The byte-verified import is commit `bcc322127ecfcae8eb226a940f885ceab3330049fd388c209e7034625ca8b318`. The onboarding documentation follows as a separate local change. The existing `origin` remote was preserved.

## Import evidence

Both original ZIPs are in the sibling directory `../pelagion-quantum-handshake-import/`. The [handoff appendix](agent-handoff.md#appendix-portable-verified-archive-assembly) verified both ZIP digests, exact manifest coverage and every manifested file before import. The initial Git tree contains all 574 imported files with matching blob contents and the two executable modes from the main ZIP.

| Archive | SHA-256 | Original manifest |
|---|---|---|
| `pqtls-0.9.1-complete-accessibility.zip` | `eff73f1aad31f3e94203b2e1f77800de1a372145e7dcb9a8dee14cfd043f6e49` | [Release](../SHA256SUMS) |
| `pqtls-cloud-examples.zip` | `b269202b7d5aa9a2dd5fd863f6510f1c6c9d8c97caafffe5cd86167000a796dd` | [Cloud examples](../examples/cloud/SHA256SUMS) |

The manifests describe the original archive snapshots. The original ZIPs are the repeatable verification inputs after Markdown edits. The [cloud samples](../examples/cloud/VERIFICATION.md) retain their loopback provenance and the original vendored 0.8.0 wheel. The 156 edition PDFs, featured deployment PDF and four cloud sample PDFs all match their archived SHA-256 digests and ZIP timestamps.

## Runtime and results

| Environment | Checks and observations |
|---|---|
| Ubuntu on WSL2 x86-64, Python 3.15.0rc2, OpenSSL 3.5.9 | Both `SSLContext.set_groups` and `SSLSocket.group` available. Installed wheel **122 passed, 0 skipped**, including the PDF test with ReportLab 4.5.1. Editable discovery and terminal suite **24 passed**. The Rust collector ran under Cargo and rustc 1.99.1 with **7 passed**. |
| Windows x86-64, Python 3.12.15, OpenSSL 3.5.9 | Group APIs absent. Installed wheel and offline inventory passed. A full diagnostic run without a separate group-aware helper gave **87 passed, 3 skipped, 16 failed, 16 setup errors**, with one thread warning. The three skips require group introspection. The helper setup errors and group-dependent endpoint assertions reflect missing runtime support. The run also encountered the Windows stream and subprocess failure paths. |
| Windows x86-64, Python 3.15.0rc3, OpenSSL 3.5.9 | Both group APIs available. The installed-wheel suite gave **119 passed, 3 failed, 1 teardown error**, with one thread warning. The failures were stream polling on a Windows pipe, an unexpected real-retry result, and a refused port reported as a timeout. The editable discovery and terminal suite gave **24 passed, 1 teardown error**. Both teardown errors involved locked fixture helper logs. |
| Offline cloud validator | **4 groups passed** from `examples/cloud/`: AWS, GCP, Azure, and samples and links. These checks cover files from the shipped templates and captured loopback runs. |

The orders scan matched on WSL2 and Windows. `app.py` was the one source file, with `/health` on line 10, `/orders` on line 15 and the HTTPX `ORDER_SERVICE_URL` use on line 18. The outbound origin remained unresolved and the scan returned zero diagnostics. [First run](first-run.md)

The WSL2 wheel import resolved to `/tmp/pqtls-onboard.wpjshw/venv/lib/python3.15/site-packages/pytest_pqtls/__init__.py`. The Windows wheel imports resolved to `%TEMP%\pqtls-onboard-611d555e099748ed8bdcbb36d277aff0\venv-win\Lib\site-packages\pytest_pqtls\__init__.py` and the corresponding `venv-win315` path. Both reported package version 0.9.1.

The WSL2 editable import resolved to `<workspace>/pelagion-quantum-handshake/pytest-pqtls/src/pytest_pqtls/__init__.py`. The ignored Windows `.venv` remains available for development. Its editable import resolved to `pytest-pqtls\src\pytest_pqtls\__init__.py` in this checkout. Test caches, generated reports and Cargo build output stayed outside tracked paths. The original Linux reference used Python 3.15.2. [Release verification](../verification/0.9.1.md)

## Commands run

The appendix helper was extracted to a temporary directory and invoked as `python assemble_pqtls.py <download-dir> <new-stage-dir>`. The staging integration refused existing destination files and copied ZIP timestamps. Git indexing preserved the original contents and set the two executable modes with `git update-index --chmod=+x`.

The Windows runs invoked the corresponding virtual environment executables directly. The workspace environment was created with `python3.15 -m venv .venv` and then installed in editable mode. On Ubuntu/WSL2, the group-aware interpreter came from `uv python install --no-bin 3.15` in a temporary installation directory. The commands below use `$py` and `$scan` for the corresponding environment executables.

```sh
# Repository root
"$py" -c 'import sys, ssl; print(sys.version); print(ssl.OPENSSL_VERSION); print(hasattr(ssl.SSLContext, "set_groups"), hasattr(ssl.SSLSocket, "group"))'
"$py" -m pip --disable-pip-version-check install --no-cache-dir './pytest-pqtls/dist/pytest_pqtls-0.9.1-py3-none-any.whl[test,reports]'
"$py" -c 'from importlib.metadata import version; import pytest_pqtls; print(version("pytest-pqtls"), pytest_pqtls.__file__)'
"$scan" --no-progress ./pytest-pqtls/examples/orders
cargo test --manifest-path pytest-pqtls/collector/Cargo.toml --locked

# Toolkit directory (pytest-pqtls/)
"$py" -m pytest -q -rs -o "cache_dir=$run_dir/pytest-cache" tests examples
"$py" -m pip --disable-pip-version-check install --no-cache-dir -e '.[test,reports]'
"$py" -c 'import pytest_pqtls; print(pytest_pqtls.__file__)'
"$py" -m pytest -q -o "cache_dir=$run_dir/pytest-cache" tests/test_discovery.py tests/test_terminal.py

# Cloud directory (examples/cloud/)
python validate_examples.py
```

The closeout check resolved 144 relative link and image targets across 18 current Markdown guides and indexes. It followed the documentation index to the nine requirements and checked the roadmap and queue links. The Windows suite differences remain open for the runtime and fixture maintainers. Dashboard browser and assistive-technology checks, live provider validation, the five inherited reliability findings and release dependency review are in the [development queue](development-queue.md).
