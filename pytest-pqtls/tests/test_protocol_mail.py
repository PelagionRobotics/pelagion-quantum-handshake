"""Owned synthetic peers with exact, pre-authentication upgrade dialogues."""

from concurrent.futures import ThreadPoolExecutor
import json
import socket
import ssl

import pytest
import trustme

from pytest_pqtls import probe, protocol_mail


_GROUP = "X25519MLKEM768"
_requires_group_api = pytest.mark.skipif(
    not (hasattr(ssl.SSLContext, "set_groups") and hasattr(ssl.SSLSocket, "group")),
    reason="loopback TLS peers require group selection and inspection APIs",
)
_SCRIPTS = {
    "smtp": {
        "greeting": b"220 fixture.example.test ESMTP\r\n",
        "query": b"EHLO fixture.example.test\r\n",
        "offered": b"250-fixture.example.test\r\n250-X-TEST v:1\r\n250 STARTTLS\r\n",
        "unavailable": b"250-STARTTLS\r\n250 XSTARTTLS\r\n",
        "truncated": b"250-fixture.example.test\r\n250-STARTTLS\r\n",
        "malformed": b"250-fixture.example.test\r\n251 STARTTLS\r\n",
        "malformed_offer": b"250-fixture.example.test\r\n250 STARTTLS\t\r\n",
        "malformed_absence": b"250-fixture.example.test\r\n250 X-TEST  extra\r\n",
        "malformed_after_offer": b"250-fixture.example.test\r\n250-STARTTLS\r\n250 X-TEST  extra\r\n",
        "upgrade": b"STARTTLS\r\n",
        "yes": b"220 Ready to start TLS\r\n",
        "no": b"454 TLS unavailable\r\n",
    },
    "imap": {
        "greeting": b"* OK fixture\r\n",
        "query": b"A001 CAPABILITY\r\n",
        "offered": b"* CAPABILITY IMAP4rev2 X-TEST=1 STARTTLS\r\nA001 OK listed\r\n",
        "unavailable": b"* CAPABILITY IMAP4rev2 XSTARTTLS\r\nA001 OK listed\r\n",
        "truncated": b"* CAPABILITY IMAP4rev2 STARTTLS\r\n",
        "malformed": b"A001 OK listed\r\n",
        "malformed_offer": b"* CAPABILITY IMAP4rev2 ( STARTTLS\r\nA001 OK listed\r\n",
        "malformed_absence": b"* CAPABILITY IMAP4rev2 (\r\nA001 OK listed\r\n",
        "malformed_after_offer": b"* CAPABILITY IMAP4rev2 STARTTLS\r\n* CAPABILITY (\r\nA001 OK listed\r\n",
        "upgrade": b"A002 STARTTLS\r\n",
        "yes": b"A002 OK Begin TLS\r\n",
        "no": b"A002 NO TLS unavailable\r\n",
    },
    "pop3": {
        "greeting": b"+OK fixture\r\n",
        "query": b"CAPA\r\n",
        "offered": b"+OK listing\r\nX_TEST v:1\r\nSTLS\r\n.\r\n",
        "unavailable": b"+OK listing\r\nXSTLS\r\n.\r\n",
        "truncated": b"+OK listing\r\nSTLS\r\n",
        "malformed": b"+OK listing\r\n.bad\r\n",
        "malformed_offer": b"+OK listing\r\nSTLS\t\r\n.\r\n",
        "malformed_absence": b"+OK listing\r\n@XSTLS\r\n.\r\n",
        "malformed_after_offer": b"+OK listing\r\nSTLS\r\n@XSTLS\r\n.\r\n",
        "upgrade": b"STLS\r\n",
        "yes": b"+OK Begin TLS\r\n",
        "no": b"-ERR TLS unavailable\r\n",
    },
}


def _config(tmp_path, protocol, port, **overrides):
    root = tmp_path / "fixtures"
    root.mkdir(exist_ok=True)
    target = {"protocol": protocol, "mode": "loopback", "host": "127.0.0.1",
              "port": port, "ca_file": "ca.pem", **overrides}
    config = tmp_path / "targets.json"
    config.write_text(json.dumps({"schema_version": 1, "fixture_root": root.name, "targets": {"sample": target}}))
    return config, root


def _invoke(protocol, config, capsys, name="sample"):
    code = probe.main([name, "--protocol", protocol, "--protocol-config", str(config)])
    output = capsys.readouterr()
    assert output.err == ""
    return code, json.loads(output.out)


def _command(conn, expected):
    received = bytearray()
    while len(received) < len(expected):
        byte = conn.recv(1)
        assert byte, f"peer closed before sending {expected!r}"
        received += byte
    assert received == expected


def _serve(listener, protocol, scenario, context):
    script = _SCRIPTS[protocol]
    with listener.accept()[0] as raw:
        raw.settimeout(6)
        raw.sendall(script["greeting"])
        _command(raw, script["query"])
        raw.sendall(script.get(scenario, script["offered"]))
        if scenario == "truncated":
            raw.shutdown(socket.SHUT_WR)
        if scenario in ("unavailable", "truncated") or scenario.startswith("malformed"):
            try:
                assert raw.recv(1) == b"", "unexpected command after an unavailable or incomplete listing"
            except ConnectionResetError:
                if not scenario.startswith("malformed"):
                    raise
                # The client may close while a trailing reply is unread.
            return
        _command(raw, script["upgrade"])
        raw.sendall(script["no" if scenario == "refused" else "yes"])
        if scenario == "refused":
            assert raw.recv(1) == b"", "unexpected TLS or plaintext after refusal"
            return
        if scenario in ("untrusted", "wrong_san"):
            with pytest.raises((ssl.SSLError, ConnectionResetError)):
                context.wrap_socket(raw, server_side=True)
            return
        with context.wrap_socket(raw, server_side=True) as tls:
            assert tls.version() == "TLSv1.3"
            assert tls.recv(1) == b"", "no application commands may follow the upgrade"


def _check_fixture(tmp_path, protocol, scenario, capsys, group=_GROUP):
    ca = trustme.CA()
    leaf = ca.issue_cert("127.0.0.2" if scenario == "wrong_san" else "127.0.0.1")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = context.maximum_version = ssl.TLSVersion.TLSv1_3
    context.set_groups(group)
    context.num_tickets = 0
    leaf.configure_cert(context)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(6)
        config, root = _config(tmp_path, protocol, listener.getsockname()[1])
        (trustme.CA() if scenario == "untrusted" else ca).cert_pem.write_to_path(root / "ca.pem")
        with ThreadPoolExecutor(max_workers=1) as pool:
            peer = pool.submit(_serve, listener, protocol, scenario, context)
            result = _invoke(protocol, config, capsys)
            peer.result(timeout=7)
    return result


@_requires_group_api
@pytest.mark.parametrize("protocol", tuple(_SCRIPTS))
@pytest.mark.parametrize(("scenario", "reason"), [
    ("verified", "verified_tls"), ("unavailable", "upgrade_not_offered"), ("refused", "upgrade_refused"),
    ("untrusted", "certificate_verification"), ("truncated", "truncated_dialogue"),
    ("malformed", "malformed_dialogue"), ("malformed_offer", "malformed_dialogue"),
    ("malformed_absence", "malformed_dialogue"), ("malformed_after_offer", "malformed_dialogue"),
])
def test_mail_upgrade_evidence(tmp_path, capsys, protocol, scenario, reason):
    code, data = _check_fixture(tmp_path, protocol, scenario, capsys)
    command = "STLS" if protocol == "pop3" else "STARTTLS"
    complete = scenario == "verified"
    selected = scenario in ("verified", "untrusted")
    offered = {"unavailable": [], "malformed": None, "malformed_offer": None,
               "malformed_absence": None}.get(scenario, [command])
    assert (data["schema_version"], data["protocol"], data["observer"]) == (1, protocol, "loopback_client")
    assert (code, data["result"], data["reason"]) == (
        0 if complete else 2, "verified_loopback" if complete else "inconclusive", reason)
    assert data["offered"] == {"client": None, "server": offered}
    assert data["selected"] == (command if selected else None)
    assert data["completed"] is complete
    assert data["trust"]["mode"] == "test_ca_ip_san" and data["trust"]["reference"].startswith("SHA256:")
    assert data["trust"]["status"] == (
        "verified" if complete else "failed" if scenario == "untrusted" else "not_checked")
    assert data["tls"] == {
        "state": "completed" if complete else "incomplete" if selected else "not_started",
        "version": "TLSv1.3" if complete else None, "group": _GROUP if complete else None,
        "group_class": "hybrid" if complete else None,
    }


@_requires_group_api
@pytest.mark.parametrize("protocol", tuple(_SCRIPTS))
def test_classical_upgrade_is_verified_with_exit_zero(tmp_path, capsys, protocol):
    # Documented behaviour: exit 0 means verified TLS with a recognized group, not hybrid.
    code, data = _check_fixture(tmp_path, protocol, "verified", capsys, group="X25519")
    assert (code, data["result"], data["reason"], data["completed"]) == (0, "verified_loopback", "verified_tls", True)
    assert data["tls"]["group"].upper() == "X25519" and data["tls"]["group_class"] == "classical"


@_requires_group_api
@pytest.mark.parametrize(("reply", "offer"), [
    (b"* CAPABILITY STARTTLS\r\nA001 OK listed\r\n", None),
    (b"* CAPABILITY XSTARTTLS\r\nA001 OK listed\r\n", None),
    (b"* CAPABILITY IMAP4rev1 STARTTLS\r\nA001 OK listed\r\n", None),
    (b"* CAPABILITY IMAP4rev2 STARTTLS\r\n* CAPABILITY IMAP4rev2 XSTARTTLS\r\nA001 OK listed\r\n", ["STARTTLS"]),
    (b"* CAPABILITY IMAP4rev2 XSTARTTLS\r\n* CAPABILITY IMAP4rev2 STARTTLS\r\nA001 OK listed\r\n", None),
    (b"* CAPABILITY IMAP4rev2 STARTTLS\r\nA001 OK [CAPABILITY IMAP4rev2 XSTARTTLS] listed\r\n", ["STARTTLS"]),
], ids=["missing-revision-with-offer", "missing-revision-without-offer", "rev1-only",
        "second-list-removes-offer", "second-list-adds-offer", "tagged-code-removes-offer"])
def test_imap_requires_one_rev2_listing_before_upgrade(tmp_path, capsys, monkeypatch, reply, offer):
    # The malformed script's peer also checks that no STARTTLS command follows.
    monkeypatch.setitem(_SCRIPTS["imap"], "malformed", reply)
    code, data = _check_fixture(tmp_path, "imap", "malformed", capsys)
    assert (code, data["reason"], data["offered"]["server"]) == (2, "malformed_dialogue", offer)
    assert data["selected"] is None and not data["completed"]
    assert data["tls"]["state"] == "not_started"


@_requires_group_api
def test_mail_rejects_wrong_ip_san_after_affirmative_upgrade(tmp_path, capsys):
    code, data = _check_fixture(tmp_path, "smtp", "wrong_san", capsys)
    assert (code, data["reason"], data["selected"], data["trust"]["status"]) == (
        2, "certificate_verification", "STARTTLS", "failed")
    assert not data["completed"] and data["tls"]["group"] is None


@pytest.mark.parametrize(("name", "overrides", "reason"), [
    ("sample", {"host": "localhost"}, "loopback_address_required"),
    ("sample", {"host": "192.0.2.1"}, "loopback_address_required"),
    ("sample", {"host": "::ffff:127.0.0.1"}, "loopback_address_required"),
    ("sample", {"mode": "implicit_tls"}, "unsupported_mode"),
    ("sample", {"ca_file": "../outside.pem"}, "invalid_ca_file"),
    ("unlisted", {}, "unconfigured_target"),
])
def test_mail_rejects_unscoped_target_before_any_socket(tmp_path, capsys, monkeypatch, name, overrides, reason):
    config, _ = _config(tmp_path, "smtp", 2525, **overrides)

    def unexpected_network(*args, **kwargs):
        pytest.fail("unscoped mail target must not open a socket or resolve a host")

    monkeypatch.setattr(socket, "socket", unexpected_network)
    monkeypatch.setattr(socket, "getaddrinfo", unexpected_network)
    code, data = _invoke("smtp", config, capsys, name)
    assert (code, data["reason"], data["tls"]["state"]) == (2, reason, "not_started")


@pytest.mark.parametrize(("pem", "reason"), [
    (b"", "invalid_ca_file"), (b" \r\n", "invalid_ca_file"), (b"x" * (64 * 1024 + 1), "ca_file_too_large"),
], ids=["empty", "whitespace", "oversize"])
def test_mail_rejects_bad_ca_before_any_socket(tmp_path, capsys, monkeypatch, pem, reason):
    config, root = _config(tmp_path, "smtp", 2525)
    (root / "ca.pem").write_bytes(pem)

    def unexpected_socket(*args, **kwargs):
        pytest.fail("the CA must be validated before any socket opens")

    monkeypatch.setattr(socket, "socket", unexpected_socket)
    code, data = _invoke("smtp", config, capsys)
    assert (code, data["reason"], data["tls"]["state"]) == (2, reason, "not_started")
    assert data["trust"]["reference"] is None


def test_mail_rejects_leaf_only_pem_before_socket(tmp_path, capsys, monkeypatch):
    config, root = _config(tmp_path, "smtp", 2525)
    leaf = trustme.CA().issue_cert("127.0.0.1")
    leaf.cert_chain_pems[0].write_to_path(root / "ca.pem")

    def unexpected_socket(*args, **kwargs):
        pytest.fail("a leaf-only PEM must not be used to connect")

    monkeypatch.setattr(socket, "socket", unexpected_socket)
    code, data = _invoke("smtp", config, capsys)
    assert (code, data["reason"], data["tls"]["state"]) == (2, "invalid_ca_file", "not_started")
    assert data["trust"]["reference"] is None


def test_mail_missing_group_api_stops_before_socket(tmp_path, capsys, monkeypatch):
    config, root = _config(tmp_path, "smtp", 2525)
    trustme.CA().cert_pem.write_to_path(root / "ca.pem")

    def unexpected_socket(*args, **kwargs):
        pytest.fail("an unsupported TLS runtime must not open a socket")

    monkeypatch.setattr(ssl, "SSLSocket", object)
    monkeypatch.setattr(socket, "socket", unexpected_socket)
    code, data = _invoke("smtp", config, capsys)
    assert (code, data["reason"], data["tls"]["state"]) == (2, "unsupported_runtime", "not_started")


def test_mail_inapplicable_metrics_option_preserves_snapshot(tmp_path, capsys):
    config, _ = _config(tmp_path, "smtp", 2525)
    snapshot = tmp_path / "check.prom"
    snapshot.write_text("unchanged\n")
    with pytest.raises(SystemExit) as exc:
        probe.main(["sample", "--protocol", "smtp", "--protocol-config", str(config),
                    "--metrics-file", str(snapshot)])
    output = capsys.readouterr()
    assert exc.value.code == 2 and output.out == ""
    assert "do not apply to a loopback mail check" in output.err
    assert snapshot.read_text() == "unchanged\n"


def test_mail_dialogue_deadline_cannot_be_extended_by_trickled_bytes(monkeypatch):
    class Trickle:
        clock = 0.0
        reads = 0

        def settimeout(self, value):
            assert value > 0

        def recv(self, size):
            assert size == 1
            self.clock += .25
            self.reads += 1
            return b"x"

    peer = Trickle()
    monkeypatch.setattr(protocol_mail.time, "monotonic", lambda: peer.clock)
    with pytest.raises(TimeoutError):
        protocol_mail._Dialogue(peer, 1.0).line()
    assert peer.reads == 4


def test_mail_plaintext_reader_leaves_tls_bytes_on_socket(monkeypatch):
    class Peer:
        pending = b"220 Ready\r\n\x16\x03\x03"

        def settimeout(self, value):
            assert value > 0

        def recv(self, size):
            result, self.pending = self.pending[:size], self.pending[size:]
            return result

    peer = Peer()
    monkeypatch.setattr(protocol_mail.time, "monotonic", lambda: 0.0)
    assert protocol_mail._Dialogue(peer, 1.0).line() == b"220 Ready"
    assert peer.pending == b"\x16\x03\x03"
