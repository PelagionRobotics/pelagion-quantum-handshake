"""Public CLI validation and deterministic failure paths for the one-shot TLS probe."""
import json
import os
from pathlib import Path
import socket
import ssl
import struct
import subprocess
import sys
import threading

import pytest

import pytest_pqtls
from pytest_pqtls import client_auth, probe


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


@pytest.mark.parametrize(("ending", "reason"), [("reset", "connection_error"), ("close", "tls_handshake")])
@pytest.mark.hybrid_runtime
def test_connection_that_ends_during_the_handshake_shows_no_group(pytestconfig, ending, reason):
    # The connection was made, and the server ends it instead of answering the ClientHello. A reset is
    # reported like a connection that was never made; a close is a handshake that failed.
    def answer():
        conn, _ = listener.accept()
        conn.settimeout(10)
        with conn, conn.makefile("rb") as stream:
            record = stream.read(5)  # The whole ClientHello is read: unread bytes turn a close into a reset.
            seen.append(len(stream.read(int.from_bytes(record[3:], "big"))))
            if ending == "reset":
                conn.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))

    seen = []
    with socket.create_server(("127.0.0.1", 0)) as listener:
        listener.settimeout(10)
        server = threading.Thread(target=answer, daemon=True)
        server.start()
        run = run_probe(pytestconfig, f"https://127.0.0.1:{listener.getsockname()[1]}", "--require-hybrid")
        server.join(timeout=10)
    assert run.returncode == 2, run.stderr
    assert seen and seen[0] > 100  # The server had the ClientHello, so there was a connection.
    data = json.loads(run.stdout)
    assert (data["result"], data["reason"], data["group"]) == ("inconclusive", reason, None)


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


def test_client_certificate_on_a_runtime_without_client_sigalg_stops_before_connecting(monkeypatch):
    # Without SSLSocket.client_sigalg() the probe cannot tell whether the key was used, so `refused`
    # could not be told from an alert that had nothing to do with the certificate.
    monkeypatch.setattr(ssl.SSLContext, "set_groups", lambda self, groups: None, raising=False)
    monkeypatch.setattr(ssl.SSLSocket, "group", lambda self: None, raising=False)
    monkeypatch.delattr(ssl.SSLSocket, "client_sigalg", raising=False)
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: pytest.fail("must not connect"))
    credentials = client_auth.Credentials("client.pem", "client.key", None)
    assert probe.check_endpoint("localhost", 443, None, 1, credentials) == (
        "inconclusive", "unsupported_runtime", None)


@pytest.mark.parametrize("through", ["same path", "symbolic link"])
@pytest.mark.parametrize("option", ["--ca-file", "--retry-config"])
def test_metrics_file_must_not_be_an_input_of_the_run(monkeypatch, capsys, tmp_path, option, through):
    # The snapshot replaces whatever is at its path. On the CA bundle or the retry file that destroys an
    # input of this very run, and the next check has no trust root or no retry policy.
    if through == "symbolic link" and os.name != "posix":
        pytest.skip("creating a symbolic link needs a privilege elsewhere")
    other = path = tmp_path / "other"
    other.write_text("{}", encoding="ascii")
    if through == "symbolic link":
        path = tmp_path / "link"
        path.symlink_to(other)
    before = sorted(tmp_path.iterdir())

    def unexpected(*args, **kwargs):
        pytest.fail("the path must be refused before any connection")

    monkeypatch.setattr(probe, "check_endpoint", unexpected)
    with pytest.raises(SystemExit) as stopped:
        probe.main(["https://example.test", option, str(other), "--metrics-file", str(path),
                    "--service", "api", "--environment", "ci"])
    captured = capsys.readouterr()
    assert stopped.value.code == 2 and captured.out == ""
    assert f"--metrics-file must not be the same file as {option}" in captured.err
    assert other.read_text(encoding="ascii") == "{}" and sorted(tmp_path.iterdir()) == before
