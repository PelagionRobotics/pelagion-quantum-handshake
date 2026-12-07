# PQ-TLS 0.9.0 verification

The installed 0.9.0 wheel was exercised on Linux x86-64. The Python package adds repository inventory and a combined inventory and endpoint-check command. The collector binary and edition materials are from release 0.8.0.

| Verification | Result |
|---|---|
| Installed wheel, Python 3.15.2 and OpenSSL 3.5.9, `python -m pytest -q -rs tests examples` | 115 passed. One optional PDF test skipped in this interpreter because ReportLab was absent. |
| Installed wheel, Python 3.12.16 and OpenSSL 3.5.9, `python -m pytest -q -rs tests/test_reporting.py tests/test_discovery.py` | 28 passed including the PDF test with ReportLab 4.4.9. Three live discovery cases skipped because this interpreter lacks TLS group introspection. |
| New discovery and connector suite on Python 3.15.2 | All 18 cases passed, including real loopback hybrid and classical negotiations, and a certificate-trust failure. |
| Installed console commands | Ran both new executables against a temporary two-route FastAPI source file. The combined command tested a single trusted loopback TLS origin, reported X25519MLKEM768, and exited 0 in enforcement mode. |

The framework cases use representative source files. The TLS listener runs locally and is separate from those source fixtures. The tests exercise candidate discovery and endpoint negotiation. No production service or customer application client was exercised.
