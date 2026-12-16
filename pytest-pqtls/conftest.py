"""Repository test settings. Not part of the pytest-pqtls package.

Hybrid TLS tests need a helper Python whose ssl module can set and report
key-exchange groups, such as CPython 3.15+ with OpenSSL 3.5. On other runtimes
they are skipped with a reason instead of failing at setup. Set
PQTLS_REQUIRE_HYBRID=1 to run them regardless, so an unsupported runtime fails
the run; CI and release checks do this.
"""

import os
import subprocess
import sys

import pytest

_CHECK = (
    "import ssl, sys; "
    "sys.exit(0 if hasattr(ssl.SSLSocket, 'group') and hasattr(ssl.SSLContext, 'set_groups') else 1)"
)


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "hybrid_runtime: needs a helper Python with TLS group inspection"
    )


def _helper_python(config):
    return config.getoption("--pqtls-python") or os.getenv("PQTLS_PYTHON") or sys.executable


def _supports_groups(python):
    try:
        return subprocess.run([python, "-c", _CHECK], timeout=60).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def pytest_collection_modifyitems(config, items):
    if os.getenv("PQTLS_REQUIRE_HYBRID") == "1":
        return
    needs_hybrid = [
        item for item in items
        if item.get_closest_marker("hybrid_runtime")
        or {"pq_tls_server", "pq_mtls_server"} & set(getattr(item, "fixturenames", ()))
    ]
    if not needs_hybrid:
        return
    python = _helper_python(config)
    if _supports_groups(python):
        return
    skip = pytest.mark.skip(reason=(
        f"needs a helper Python with TLS group inspection (Python 3.15+ with OpenSSL 3.5); "
        f"{python} lacks it. Pass --pqtls-python, or set PQTLS_REQUIRE_HYBRID=1 to fail instead"
    ))
    for item in needs_hybrid:
        item.add_marker(skip)
