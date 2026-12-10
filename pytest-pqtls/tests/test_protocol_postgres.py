"""Owned synthetic PostgreSQL SSLRequest peers; no PostgreSQL server required."""

from concurrent.futures import ThreadPoolExecutor
import json
import socket
import ssl
from types import SimpleNamespace

import pytest
import trustme

from pytest_pqtls import probe, protocol_postgres, protocols


_REQUEST = b"\x00\x00\x00\x08\x04\xd2\x16\x2f"
_GROUP = "X25519MLKEM768"
_requires_group_api = pytest.mark.skipif(
    not (hasattr(ssl.SSLContext, "set_groups") and hasattr(ssl.SSLSocket, "group")),
    reason="loopback PostgreSQL probe requires TLS group selection and inspection APIs",
)


def _config(tmp_path, port=5432, **overrides):
    root = tmp_path / "fixtures"
    root.mkdir()
    target = {"protocol": "postgres", "mode": "loopback", "host": "127.0.0.1",
              "port": port, "ca_file": "ca.pem", **overrides}
    config = tmp_path / "targets.json"
    config.write_text(json.dumps({"schema_version": 1, "fixture_root": root.name, "targets": {"db": target}}))
    return config, root


def _invoke(config, capsys, name="db"):
    code = probe.main([name, "--protocol", "postgres", "--protocol-config", str(config)])
    output = capsys.readouterr()
    assert output.err == ""
    return code, json.loads(output.out)


def _serve(listener, context, scenario, group=_GROUP):
    with listener.accept()[0] as raw:
        raw.settimeout(6)
        request = bytearray()
        while len(request) < len(_REQUEST):
            part = raw.recv(len(_REQUEST) - len(request))
            assert part, "client closed before the full SSLRequest"
            request += part
        assert request == _REQUEST
        if scenario == "refused":
            raw.sendall(b"N")
            assert raw.recv(1) == b"", "unexpected fallback or second request"
            return
        raw.sendall(b"S")
        if scenario in ("untrusted", "wrong_san"):
            with pytest.raises((ssl.SSLError, ConnectionResetError)):
                context.wrap_socket(raw, server_side=True)
            return
        with context.wrap_socket(raw, server_side=True) as tls:
            assert tls.version() == "TLSv1.3"
            assert tls.group().upper() == group.upper()
            assert tls.recv(1) == b"", "unexpected PostgreSQL startup or application bytes"


@_requires_group_api
@pytest.mark.parametrize(("scenario", "reason"), [
    ("verified", "verified_tls"), ("refused", "upgrade_refused"),
    ("untrusted", "certificate_verification"), ("wrong_san", "certificate_verification"),
])
def test_postgres_sslrequest_on_one_owned_socket(tmp_path, capsys, scenario, reason):
    ca = trustme.CA()
    leaf = ca.issue_cert("127.0.0.2" if scenario == "wrong_san" else "127.0.0.1")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = context.maximum_version = ssl.TLSVersion.TLSv1_3
    context.set_groups(_GROUP)
    context.num_tickets = 0
    leaf.configure_cert(context)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(6)
        port = listener.getsockname()[1]
        config, root = _config(tmp_path, port)
        (trustme.CA() if scenario == "untrusted" else ca).cert_pem.write_to_path(root / "ca.pem")
        with ThreadPoolExecutor(max_workers=1) as pool:
            peer = pool.submit(_serve, listener, context, scenario)
            code, data = _invoke(config, capsys)
            peer.result(timeout=7)

    complete = scenario == "verified"
    accepted = scenario != "refused"
    assert (data["schema_version"], data["protocol"], data["observer"]) == (1, "postgres", "loopback_client")
    assert data["target"] == {"name": "db", "host": "127.0.0.1", "port": port}
    assert (code, data["result"], data["reason"]) == (
        0 if complete else 2, "verified_loopback" if complete else "inconclusive", reason)
    assert data["request"] == "SSLRequest" and data["offered"] == {"client": None, "server": None}
    assert data["selected"] == ("TLS" if accepted else None)
    assert data["completed"] is complete
    assert data["trust"]["mode"] == "test_ca_ip_san" and data["trust"]["reference"].startswith("SHA256:")
    assert data["trust"]["status"] == (
        "verified" if complete else "failed" if accepted else "not_checked")
    assert data["tls"] == {
        "state": "completed" if complete else "incomplete" if accepted else "not_started",
        "version": "TLSv1.3" if complete else None, "group": _GROUP if complete else None,
        "group_class": "hybrid" if complete else None,
    }


@_requires_group_api
def test_classical_sslrequest_is_verified_with_exit_zero(tmp_path, capsys):
    # Documented behaviour: exit 0 means verified TLS with a recognized group, not hybrid.
    ca = trustme.CA()
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = context.maximum_version = ssl.TLSVersion.TLSv1_3
    context.set_groups("X25519")
    context.num_tickets = 0
    ca.issue_cert("127.0.0.1").configure_cert(context)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(6)
        config, root = _config(tmp_path, listener.getsockname()[1])
        ca.cert_pem.write_to_path(root / "ca.pem")
        with ThreadPoolExecutor(max_workers=1) as pool:
            peer = pool.submit(_serve, listener, context, "verified", "X25519")
            code, data = _invoke(config, capsys)
            peer.result(timeout=7)
    assert (code, data["result"], data["reason"], data["completed"]) == (0, "verified_loopback", "verified_tls", True)
    assert data["tls"]["group"].upper() == "X25519" and data["tls"]["group_class"] == "classical"


@pytest.mark.parametrize(("incoming", "reason"), [
    (b"N", "upgrade_refused"), (b"Edo-not-read-or-report", "unauthenticated_error"),
    (b"G", "unexpected_ssl_response"),
    (b"", "missing_ssl_response"), (None, "timeout"),
])
def test_postgres_reads_only_the_response_byte(tmp_path, monkeypatch, capsys, incoming, reason):
    config, root = _config(tmp_path)
    trustme.CA().cert_pem.write_to_path(root / "ca.pem")
    reads = []
    sent = []

    class Peer:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def settimeout(self, seconds):
            assert seconds > 0

        def connect(self, address):
            assert address == ("127.0.0.1", 5432)

        def sendall(self, data):
            sent.append(data)

        def recv(self, size):
            reads.append(size)
            if incoming is None:
                raise TimeoutError
            return incoming[:size]

    def unexpected_tls(*args, **kwargs):
        pytest.fail("the server did not select TLS")

    monkeypatch.setattr(protocols, "_tls_context", lambda *_: SimpleNamespace(wrap_socket=unexpected_tls))
    monkeypatch.setattr(protocols.socket, "socket", lambda *_: Peer())
    code, data = _invoke(config, capsys)
    assert reads == [1] and sent == [_REQUEST]
    assert (code, data["reason"], data["request"], data["selected"]) == (2, reason, "SSLRequest", None)
    assert not data["completed"] and data["tls"]["state"] == "not_started"
    assert "do-not-read-or-report" not in json.dumps(data)


def test_postgres_does_not_record_an_unsent_request(monkeypatch):
    class BrokenPeer:
        def settimeout(self, seconds):
            assert seconds > 0

        def sendall(self, data):
            assert data == _REQUEST
            raise BrokenPipeError

    monkeypatch.setattr(protocols, "time", SimpleNamespace(monotonic=lambda: 0.0))
    evidence = {"request": None}
    with pytest.raises(BrokenPipeError):
        protocol_postgres._select_tls(BrokenPeer(), 1.0, evidence)
    assert evidence["request"] is None


def test_postgres_tls_handoff_keeps_the_connect_deadline(tmp_path, capsys, monkeypatch):
    config, root = _config(tmp_path)
    trustme.CA().cert_pem.write_to_path(root / "ca.pem")
    now = [100.0]
    timeouts = []
    switched = []

    class Peer:
        pending = b"S\x16\x03\x03"

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def settimeout(self, seconds):
            timeouts.append(seconds)

        def connect(self, address):
            assert address == ("127.0.0.1", 5432)
            now[0] += 1

        def sendall(self, data):
            assert data == _REQUEST
            now[0] += 1

        def recv(self, size):
            assert size == 1
            head, self.pending = self.pending[:size], self.pending[size:]
            now[0] += 1
            return head

        def do_handshake(self):
            now[0] += 2  # Exhaust the remaining budget, not a new TLS budget.

    raw = Peer()

    def wrap_socket(sock, *, server_hostname, do_handshake_on_connect):
        assert sock is raw and raw.pending == b"\x16\x03\x03"
        assert server_hostname == "127.0.0.1" and not do_handshake_on_connect
        switched.append(True)
        return raw

    monkeypatch.setattr(protocols, "time", SimpleNamespace(monotonic=lambda: now[0]))
    monkeypatch.setattr(protocols, "_tls_context", lambda *_: SimpleNamespace(wrap_socket=wrap_socket))
    monkeypatch.setattr(protocols.socket, "socket", lambda *_: raw)
    code, data = _invoke(config, capsys)
    assert switched == [True] and timeouts == [5.0, 4.0, 3.0, 2.0]
    assert (code, data["reason"], data["request"], data["selected"]) == (2, "timeout", "SSLRequest", "TLS")
    assert not data["completed"] and data["tls"]["state"] == "incomplete"
    assert data["trust"]["status"] == "not_checked"


@pytest.mark.parametrize(("overrides", "reason"), [
    ({"host": "localhost"}, "loopback_address_required"),
    ({"host": "192.0.2.1"}, "loopback_address_required"),
    ({"mode": "direct_tls"}, "unsupported_mode"),
    ({"ca_file": "../outside.pem"}, "invalid_ca_file"),
    ({}, "unsupported_runtime"),
])
def test_postgres_preflight_rejects_before_connect(tmp_path, capsys, monkeypatch, overrides, reason):
    config, root = _config(tmp_path, **overrides)
    trustme.CA().cert_pem.write_to_path(root / "ca.pem")

    def unexpected_socket(*args, **kwargs):
        pytest.fail("PostgreSQL preflight must not open a socket")

    monkeypatch.setattr(ssl, "SSLSocket", object)
    monkeypatch.setattr(socket, "socket", unexpected_socket)
    monkeypatch.setattr(socket, "getaddrinfo", unexpected_socket)
    code, data = _invoke(config, capsys)
    assert (code, data["reason"], data["request"], data["selected"]) == (2, reason, None, None)


def test_postgres_rejects_metrics_before_check(tmp_path, capsys, monkeypatch):
    config, _ = _config(tmp_path)
    snapshot = tmp_path / "previous.prom"
    snapshot.write_text("unchanged\n")

    def unexpected_check(*args, **kwargs):
        pytest.fail("metrics options must be rejected before the adapter starts")

    monkeypatch.setattr(protocol_postgres, "check_postgres", unexpected_check)
    with pytest.raises(SystemExit) as exc:
        probe.main(["db", "--protocol", "postgres", "--protocol-config", str(config),
                    "--metrics-file", str(snapshot)])
    assert exc.value.code == 2 and capsys.readouterr().out == ""
    assert snapshot.read_text() == "unchanged\n"
