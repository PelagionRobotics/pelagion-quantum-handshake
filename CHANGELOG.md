# Changelog

What changed for users in each release. Every version has its full notes, files and checksums on its [release page](https://github.com/PelagionRobotics/pelagion-quantum-handshake/releases).

## Unreleased

No changes yet.

## 0.11.1 (2026-12-24)

PQ-TLS 0.11.1 has the same code as 0.11.0. It adds package details for PyPI and states the scope of the checks up front. [Release notes](https://github.com/PelagionRobotics/pelagion-quantum-handshake/releases/tag/v0.11.1) · [Release checks](verification/0.11.1.md)

### Changed

- The wheel carries package details for PyPI: a description, keywords, classifiers and project links. The links in the package README are full URLs. No Python module, dependency or command changed.
- The README and the limitations page say up front that the TLS checks measure key exchange and not signatures, and which groups each tool counts as hybrid.

## 0.11.0 (2026-12-17)

PQ-TLS 0.11.0 can check servers that ask for a client certificate, notice when a server's handshake changes, and stops a source scan from passing on the wrong server. [Release notes](https://github.com/PelagionRobotics/pelagion-quantum-handshake/releases/tag/v0.11.0) · [Release checks](verification/0.11.0.md)

### New

- **Client certificates (mutual TLS).** `pqtls-check`, `pqtls-drift check`, `pqtls-scan-check`, the runner and the MCP server can present a client certificate. A server that turns the client away is its own result, `refused`. The new `pq_mtls_server` pytest fixture demands a certificate from the client you are testing.
- **Compare two handshakes.** `pqtls-check --write-handshake` saves what a handshake looked like. A later run with `--baseline-handshake` says what changed, and `--fail-on-drift` exits 4 when the server side did.
- **Hybrid-only offer.** After a classical result, `--offer-hybrid-only` makes a second handshake that offers only X25519MLKEM768 and reports whether the server accepts it.
- **Collector 0.9.0** counts fresh and resumed TLS sessions separately. Build it from source.
- **SSH labels.** The recorded SSH check labels key exchange names as hybrid, post-quantum, classical or unknown.
- **Audit skill.** `pqtls-audit` guides a readiness audit of your own project, with a new page on readiness basics.

### Fixed

- The source scan names a server only when the file shows just one. 0.10.1 could pick the wrong one, and the check then passed without testing the server the code uses.
- The source scan finds calls through an attribute, such as `self.client.get(...)`.
- An empty `--ca-file`, `--queue` or metrics path stops the command. 0.10.1 carried on without saying so.
- `pqtls-report` shows evidence that contradicts itself as incomplete.

### Check before you upgrade

- A project that passed `pqtls-scan-check --require-hybrid` can now exit 2, because a destination is reported as unresolved.
- A server that demands a client certificate now gives `refused`, with exit 3 under `--require-hybrid`. 0.10.1 reported `hybrid`. Add `--client-cert` and `--client-key`.
- A server that asks for a client certificate and closes right after the handshake now gives `inconclusive`, with exit 2 under `--require-hybrid`.

## 0.10.1 (2026-12-14)

PQ-TLS 0.10.1 is a fix release. When something goes wrong, the commands now say so with a clear exit code, and one unreadable file no longer stops a scan. [Release notes](https://github.com/PelagionRobotics/pelagion-quantum-handshake/releases/tag/v0.10.1) · [Release checks](verification/0.10.1.md)

### Fixed

- `pqtls-scan` keeps going when a Python file is nested too deeply to parse. The file is listed as a diagnostic. In 0.10.0 the scan stopped and its report was lost.
- `pqtls-scan` and `pqtls-scan-check` exit 2 on an unexpected error. They used to exit 1, which can be read as a classical result.
- `pqtls-check`, `pqtls-drift`, `pqtls-scan`, `pqtls-scan-check` and `pqtls-report` exit 2 when their report cannot be written, for example on a full disk.
- `pqtls-report` shows a classical fixture result as classical when pytest exits 1. It used to show it as incomplete.
- Java and Kotlin files with many unclosed comments or strings scan quickly. A test file with 40,000 unclosed comments went from 10.1 to 0.1 seconds.

### Check before you upgrade

- If a CI job treats exit 1 from a scan as a failed scan, make it check for exit 2.
- `pqtls-run` now refuses shortened retry options, such as `--retri=3`, in a check's `args`. Put retry settings in the target's `retry` policy.

### Also new in the repository

- The guides are available in Persian and Turkish, which makes 15 languages.
- 146 new tests, 743 in total, run on Python 3.10 to 3.15 for every pull request.

## 0.10.0 (2026-12-07)

PQ-TLS 0.10.0 is the first public release of PQ-TLS, a toolkit that shows whether your services negotiate hybrid post-quantum TLS (X25519MLKEM768), from source code to live traffic. [Release notes](https://github.com/PelagionRobotics/pelagion-quantum-handshake/releases/tag/v0.10.0) · [Test evidence](docs/milestones/m02f2dc0b/test-evidence.md)

### What it does

- `pqtls-scan` finds HTTP routes and outbound clients in Python and Spring code, with file and line.
- `pqtls-scan-check` links those findings to verified handshake results for configured origins.
- The `pq_tls_server` pytest fixture records the group your application's client negotiates.
- `pqtls-check` verifies one endpoint handshake, and `pqtls-drift` checks NGINX configuration and running behavior.
- `pqtls-collector` counts hybrid and classical requests at an NGINX TLS terminator, for Prometheus and Grafana.
