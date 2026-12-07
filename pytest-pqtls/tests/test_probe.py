"""Public CLI validation and deterministic failure paths for the one-shot TLS probe."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys

import pytest

import pytest_pqtls
from pytest_pqtls import probe


def run_probe(pytestconfig, *args):
    python = pytestconfig.getoption("--pqtls-python") or os.getenv("PQTLS_PYTHON") or sys.executable
    return subprocess.run(
        [python, "-m", "pytest_pqtls.probe", *map(str, args)],
        capture_output=True, text=True, timeout=10,
        env={**os.environ, "PYTHONPATH": str(Path(pytest_pqtls.__file__).resolve().parents[1])},
    )


@pytest.mark.parametrize("args", [
    ["http://localhost"], ["https://user@example.com"], ["https://"],
    ["https://localhost:0"], ["https://localhost:65536"],
    ["https://localhost", "--timeout", "nan"], ["https://localhost", "--timeout", "0"],
    ["https://localhost", "--timeout", "inf"],
    ["https://localhost", "--service", "contains spaces"],
])
def test_invalid_cli_preserves_previous_snapshot(tmp_path, monkeypatch, capsys, args):
    def unexpected_connection(*_args):
        pytest.fail("validation must precede any connection attempt")

    monkeypatch.setattr(probe, "check_endpoint", unexpected_connection)
    path = tmp_path / "snapshot.prom"
    path.write_text("previous measurement\n")
    with pytest.raises(SystemExit) as exc:
        probe.main(["--metrics-file", str(path), "--service", "api", "--environment", "ci", *args])
    assert exc.value.code == 2
    assert capsys.readouterr().out == ""
    assert path.read_text() == "previous measurement\n"


@pytest.mark.parametrize(("case", "reason"), [
    ("refused", "connection_error"),
    ("stall", "timeout"),
    ("missing_ca", "local_tls_configuration"),
])
@pytest.mark.hybrid_runtime
def test_local_failure_emits_inconclusive_snapshot(pytestconfig, tmp_path, case, reason):
    # Binding reserves this loopback port. A listening socket with no TLS responder
    # accepts TCP into its queue, then leaves the TLS handshake waiting.
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        if case == "stall":
            sock.listen()
        path = tmp_path / "api.prom"
        extra = ["--ca-file", tmp_path / "absent.pem"] if case == "missing_ca" else []
        run = run_probe(pytestconfig, f"https://127.0.0.1:{sock.getsockname()[1]}",
                        "--timeout", "0.5", "--require-hybrid", "--metrics-file", path,
                        "--service", "api", "--environment", "staging", *extra)
    assert run.returncode == 2, run.stderr
    data = json.loads(run.stdout)
    assert (data["result"], data["reason"], data["group"]) == ("inconclusive", reason, None)
    for result, count in [("hybrid", 0), ("classical", 0), ("inconclusive", 1)]:
        assert f'result="{result}"}} {count}' in path.read_text()


def test_runtime_preflight_and_dns_failure(monkeypatch):
    # Exercise resolver errors deterministically, including the runtime preflight
    # when running this same suite from an older application interpreter.
    attempted = []
    def fail_resolution(host, *args, **kwargs):
        attempted.append(host)
        raise socket.gaierror(socket.EAI_NONAME, "no address")
    monkeypatch.setattr(probe.socket, "getaddrinfo", fail_resolution)
    result = probe.check_endpoint("unresolvable.invalid", 443, None, 1)
    if hasattr(probe.ssl.SSLContext, "set_groups") and hasattr(probe.ssl.SSLSocket, "group"):
        assert attempted == ["unresolvable.invalid"]
        assert result == ("inconclusive", "dns", None)
    else:
        assert attempted == []
        assert result == ("inconclusive", "unsupported_runtime", None)


@pytest.mark.parametrize(("args", "expected"), [
    ([], 0), (["--require-hybrid"], 1),
])
def test_classical_monitoring_and_enforcement(monkeypatch, capsys, args, expected):
    def classical(host, port, ca_file, timeout):
        assert (host, port) == ("::1", 8443)
        return "classical", "negotiated", "X25519"

    monkeypatch.setattr(probe, "check_endpoint", classical)
    assert probe.main(["https://[::1]:8443/path?q=1", *args]) == expected
    assert json.loads(capsys.readouterr().out)["group"] == "X25519"


def test_runtime_without_group_inspection_stops_before_connecting(monkeypatch):
    def unexpected_connection(*args, **kwargs):
        pytest.fail("the probe must report a missing local capability before connecting")
    monkeypatch.setattr(probe.ssl, "SSLSocket", object)
    monkeypatch.setattr(probe.socket, "create_connection", unexpected_connection)
    assert probe.check_endpoint("localhost", 443, None, 1) == ("inconclusive", "unsupported_runtime", None)
