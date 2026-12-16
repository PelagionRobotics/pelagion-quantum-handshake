"""The second handshake of the probe: an offer of the hybrid group alone, after a classical result."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import pytest_pqtls
from pytest_pqtls import jobs, metrics, probe, reporting
from pytest_pqtls.plugin import write_credentials

# With an installed wheel that predates this option, skip this file and let the rest of the suite run.
pytestmark = pytest.mark.skipif(
    not hasattr(probe, "check_hybrid_only"), reason="the installed pytest-pqtls predates --offer-hybrid-only")


def run_probe(pytestconfig, *args):
    python = pytestconfig.getoption("--pqtls-python") or os.getenv("PQTLS_PYTHON") or sys.executable
    if (python == sys.executable and os.environ.get("PQTLS_REQUIRE_HYBRID") != "1"
            and not (hasattr(ssl.SSLContext, "set_groups") and hasattr(ssl.SSLSocket, "group"))):
        # Without a helper the probe runs on this Python. It then reports unsupported_runtime and connects
        # to nothing, so there is no handshake for the test to serve.
        pytest.skip("the probe runs on this Python, whose ssl module cannot name a TLS group; pass --pqtls-python")
    return subprocess.run(
        [python, "-m", "pytest_pqtls.probe", *map(str, args)],
        capture_output=True, text=True, timeout=10,
        env={**os.environ, "PYTHONPATH": str(Path(pytest_pqtls.__file__).resolve().parents[1])},
    )



URL = "https://[::1]:8443/path?q=1"
# The report refuses a snapshot whose timestamp is later than its own clock reading. A wall clock that steps,
# as the WSL clock does, or the rounding of the written time would fail these tests for a reason they are
# not about. So the report reads the clock a little later than the test wrote.
CLOCK_SLACK = 60
REJECTED = {"outcome": "rejected", "reason": "handshake_failure"}
ACCEPTED = {"outcome": "accepted", "group": "X25519MLKEM768"}


def classical(*_args):
    return "classical", "negotiated", "X25519"


@pytest.mark.parametrize(("extra", "expected"), [([], 0), (["--require-hybrid"], 1)])
def test_hybrid_only_offer_follows_a_classical_result(monkeypatch, capsys, extra, expected):
    second = Mock(return_value=REJECTED)
    monkeypatch.setattr(probe, "check_endpoint", classical)
    monkeypatch.setattr(probe, "check_hybrid_only", second)
    code = probe.main([URL, "--offer-hybrid-only", "--ca-file", "ca.pem", "--timeout", "3", *extra])
    output = json.loads(capsys.readouterr().out)
    # The second handshake goes to the same place, with the same trust and the same deadline as the first.
    second.assert_called_once_with("::1", 8443, "ca.pem", 3.0)
    assert output["hybrid_only"] == REJECTED
    # It adds evidence. The finding and the exit code are still those of the first handshake.
    assert (code, output["result"], output["group"]) == (expected, "classical", "X25519")


@pytest.mark.parametrize(("first", "options"), [
    (("classical", "negotiated", "X25519"), []),
    (("hybrid", "negotiated", "X25519MLKEM768"), ["--offer-hybrid-only"]),
    (("inconclusive", "unrecognized_group", "ffdhe2048"), ["--offer-hybrid-only"]),
    (("inconclusive", "certificate_verification", None), ["--offer-hybrid-only"]),
])
def test_no_second_handshake_unless_asked_and_classical(monkeypatch, capsys, first, options):
    def unexpected(*_args):
        pytest.fail("this run must make one handshake")

    monkeypatch.setattr(probe, "check_endpoint", lambda *_args: first)
    monkeypatch.setattr(probe, "check_hybrid_only", unexpected)
    assert probe.main([URL, *options]) == 0
    assert "hybrid_only" not in json.loads(capsys.readouterr().out)


def test_no_second_handshake_after_a_refused_client(monkeypatch, capsys):
    # A refused client completed its handshake, here on a classical group. The offer follows a classical
    # result only, so a refusal is not followed by a second connection.
    def unexpected(*_args):
        pytest.fail("this run must make one handshake")

    refused = probe.Observation("refused", "client_certificate_required", "X25519", "certificate_required")
    monkeypatch.setattr(probe, "check_endpoint", lambda *_args: refused)
    monkeypatch.setattr(probe, "check_hybrid_only", unexpected)
    assert probe.main([URL, "--offer-hybrid-only", "--require-hybrid"]) == 3
    output = json.loads(capsys.readouterr().out)
    assert (output["result"], output["group"], output["alert"]) == ("refused", "X25519", "certificate_required")
    assert "hybrid_only" not in output


def test_hybrid_only_offer_leaves_duration_and_metrics_alone(tmp_path, monkeypatch, capsys):
    clock = [100.0]

    def first(*_args):
        clock[0] += 0.25
        return "classical", "negotiated", "X25519"

    def second(*_args):
        clock[0] += 5
        return ACCEPTED

    monkeypatch.setattr(probe, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    monkeypatch.setattr(probe, "check_endpoint", first)
    monkeypatch.setattr(probe, "check_hybrid_only", second)
    path = tmp_path / "api.prom"
    assert probe.main([URL, "--offer-hybrid-only", "--metrics-file", str(path),
                       "--service", "api", "--environment", "ci"]) == 0
    output = json.loads(capsys.readouterr().out)
    assert (output["hybrid_only"], output["duration_seconds"]) == (ACCEPTED, 0.25)
    sample = path.read_text()
    # An endpoint that would accept the hybrid group still negotiated a classical one with this probe.
    assert 'result="classical"} 1' in sample and 'result="hybrid"} 0' in sample
    assert "} 0.250000" in sample


def test_hybrid_only_offer_retries_a_transient_failure(monkeypatch, capsys):
    second = Mock(side_effect=[{"outcome": "unknown", "reason": "timeout"}, REJECTED])
    monkeypatch.setenv("PQTLS_RETRY_JSON", '{"delay": 0}')
    monkeypatch.setattr(probe, "check_endpoint", classical)
    monkeypatch.setattr(probe, "check_hybrid_only", second)
    assert probe.main([URL, "--offer-hybrid-only", "--retries", "1"]) == 0
    seen = capsys.readouterr()
    assert second.call_count == 2 and json.loads(seen.out)["hybrid_only"] == REJECTED
    event, = map(json.loads, seen.err.splitlines())
    assert (event["code"], event["operation"], event["reason"]) == ("retry_scheduled", "hybrid_only", "timeout")


def test_hybrid_only_offer_has_its_own_retry_budget(tmp_path, monkeypatch, capsys):
    policy = tmp_path / "retry.json"
    policy.write_text('{"retries": 3, "delay": 0, "operations": {"hybrid_only": {"retries": 0}}}')
    gave_up = {"outcome": "unknown", "reason": "timeout"}
    second = Mock(return_value=gave_up)
    monkeypatch.delenv("PQTLS_RETRY_JSON", raising=False)
    monkeypatch.setattr(probe, "check_endpoint", classical)
    monkeypatch.setattr(probe, "check_hybrid_only", second)
    assert probe.main([URL, "--offer-hybrid-only", "--retry-config", str(policy)]) == 0
    assert second.call_count == 1 and json.loads(capsys.readouterr().out)["hybrid_only"] == gave_up


@pytest.mark.parametrize("answer", [REJECTED, ACCEPTED, {"outcome": "unknown", "reason": "certificate_verification"}])
def test_an_answer_to_the_hybrid_only_offer_is_not_retried(monkeypatch, capsys, answer):
    second = Mock(return_value=answer)
    monkeypatch.setenv("PQTLS_RETRY_JSON", '{"delay": 0}')
    monkeypatch.setattr(probe, "check_endpoint", classical)
    monkeypatch.setattr(probe, "check_hybrid_only", second)
    assert probe.main([URL, "--offer-hybrid-only", "--retries", "9"]) == 0
    assert second.call_count == 1 and json.loads(capsys.readouterr().out)["hybrid_only"] == answer


@pytest.mark.parametrize("protocol", ["ssh", "smtp", "imap", "pop3", "postgres"])
def test_hybrid_only_offer_is_an_https_option(protocol, capsys):
    with pytest.raises(SystemExit) as exc:
        probe.main(["sample", "--protocol", protocol, "--protocol-config", "unread.json", "--offer-hybrid-only"])
    output = capsys.readouterr()
    assert exc.value.code == 2 and output.out == ""
    assert "do not apply" in output.err


def test_hybrid_only_offer_reports_local_failures(monkeypatch, tmp_path):
    capable = hasattr(probe.ssl.SSLContext, "set_groups") and hasattr(probe.ssl.SSLSocket, "group")

    def fail_resolution(host, *args, **kwargs):
        raise socket.gaierror(socket.EAI_NONAME, "no address")

    monkeypatch.setattr(probe.socket, "getaddrinfo", fail_resolution)
    assert probe.check_hybrid_only("unresolvable.invalid", 443, None, 1) == {
        "outcome": "unknown", "reason": "dns" if capable else "unsupported_runtime"}
    assert probe.check_hybrid_only("localhost", 443, str(tmp_path / "absent.pem"), 1) == {
        "outcome": "unknown", "reason": "local_tls_configuration" if capable else "unsupported_runtime"}


def test_hybrid_only_offer_stops_before_connecting_without_group_inspection(monkeypatch):
    def unexpected_connection(*args, **kwargs):
        pytest.fail("the probe must report a missing local capability before connecting")

    monkeypatch.setattr(probe.ssl, "SSLSocket", object)
    monkeypatch.setattr(probe.socket, "create_connection", unexpected_connection)
    assert probe.check_hybrid_only("localhost", 443, None, 1) == {"outcome": "unknown", "reason": "unsupported_runtime"}


def tls_error(kind, reason):
    """A TLS failure as the ssl module raises it, with the reason code OpenSSL gave or none at all."""
    error = kind(1, f"[SSL: {reason}] the handshake ended")
    error.reason = reason
    return error


@pytest.mark.parametrize(("error", "expected"), [
    # The one answer that says the endpoint shares no group with the offer.
    (tls_error(ssl.SSLError, "SSLV3_ALERT_HANDSHAKE_FAILURE"), REJECTED),
    # Every other end of the handshake does not say why, so none of them may read as a refusal.
    (tls_error(ssl.SSLError, "TLSV1_ALERT_PROTOCOL_VERSION"), {"outcome": "unknown", "reason": "tls_handshake"}),
    (tls_error(ssl.SSLError, "TLSV1_ALERT_INTERNAL_ERROR"), {"outcome": "unknown", "reason": "tls_handshake"}),
    (tls_error(ssl.SSLEOFError, None), {"outcome": "unknown", "reason": "tls_handshake"}),
    (tls_error(ssl.SSLCertVerificationError, "CERTIFICATE_VERIFY_FAILED"),
     {"outcome": "unknown", "reason": "certificate_verification"}),
    (ConnectionResetError(104, "reset by peer"), {"outcome": "unknown", "reason": "connection_error"}),
    (TimeoutError("timed out"), {"outcome": "unknown", "reason": "timeout"}),
], ids=["handshake_failure", "protocol_version", "internal_error", "closed_without_alert",
        "certificate", "reset", "timeout"])
def test_only_a_handshake_failure_alert_reads_as_rejected(monkeypatch, error, expected):
    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

    def handshake_ends(self, raw, server_hostname=None):
        raise error

    # This is about how the end of the handshake is read, not about the group. So the two names the real
    # check looks for are stand-ins on every interpreter, also on one whose TLS library has no such group.
    for owner, name in ((ssl.SSLContext, "set_groups"), (ssl.SSLSocket, "group")):
        monkeypatch.setattr(owner, name, lambda *_args: None, raising=False)
    monkeypatch.setattr(probe.socket, "create_connection", lambda *_args, **_kwargs: Connection())
    monkeypatch.setattr(ssl.SSLContext, "wrap_socket", handshake_ends)
    assert probe.check_hybrid_only("127.0.0.1", 443, None, 1) == expected


def hold_to_classical(context):
    if hasattr(context, "set_groups"):
        context.set_groups("X25519")
        return
    try:
        context.set_ecdh_curve("X25519")
    except ssl.SSLError:
        # Python 3.10 rejects X25519 here as an unknown group, so its server is held to P-256 instead.
        context.set_ecdh_curve("prime256v1")


def prefer_classical(context):
    if not hasattr(context, "set_groups"):
        pytest.skip("the ssl module of this Python cannot give a server an order of preference between groups")
    try:
        # A slash starts a second tuple. The server takes a group from the first tuple it shares with the
        # client, so it picks X25519 when both are offered and still accepts the hybrid group on its own.
        context.set_groups("X25519/X25519MLKEM768")
    except ssl.SSLError:
        pytest.skip("the linked TLS library has no X25519MLKEM768 or no group tuples")


def during_two_connections(tmp_path, server, action):
    """Serve one ordinary handshake and then the hybrid-only one, while the action runs against the port."""
    write_credentials(tmp_path)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    # Observe application bytes without issuing session tickets to a closing client.
    context.num_tickets = 0
    context.load_cert_chain(tmp_path / "server.pem", tmp_path / "key.pem")
    (prefer_classical if server == "prefers_classical" else hold_to_classical)(context)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(8)

        def serve():
            first, _ = listener.accept()
            first.settimeout(5)
            with first, context.wrap_socket(first, server_side=True) as tls:
                assert tls.recv(1) == b"", "a probe should send no HTTP bytes"
            second, _ = listener.accept()
            second.settimeout(5)
            with second:
                if server == "stops_answering":
                    # Take the hello and say nothing, until the probe gives up and closes.
                    while second.recv(65536):
                        pass
                elif server == "classical_only":
                    with pytest.raises(ssl.SSLError):
                        context.wrap_socket(second, server_side=True)
                else:
                    with context.wrap_socket(second, server_side=True) as tls:
                        assert tls.group() == "X25519MLKEM768"
                        assert tls.recv(1) == b"", "a probe should send no HTTP bytes"

        with ThreadPoolExecutor(max_workers=1) as pool:
            served = pool.submit(serve)
            result = action(listener.getsockname()[1])
            served.result(timeout=9)
    return result


@pytest.mark.parametrize(("server", "expected"), [
    ("classical_only", REJECTED),
    ("prefers_classical", ACCEPTED),
    ("stops_answering", {"outcome": "unknown", "reason": "timeout"}),
])
def test_hybrid_only_offer_against_a_real_server(pytestconfig, tmp_path, server, expected):
    run = during_two_connections(tmp_path, server, lambda port: run_probe(
        pytestconfig, f"https://127.0.0.1:{port}", "--ca-file", tmp_path / "ca.pem", "--timeout", "2",
        "--require-hybrid", "--offer-hybrid-only"))
    assert run.returncode == 1, run.stderr
    data = json.loads(run.stdout)
    assert (data["result"], data["reason"]) == ("classical", "negotiated")
    assert data["hybrid_only"] == expected


@pytest.mark.skipif(not hasattr(ssl.SSLContext, "set_groups") or not hasattr(ssl.SSLSocket, "group"),
                    reason="the runner starts the probe with this Python, whose ssl module cannot name a TLS group")
def test_runner_and_report_read_a_real_probe_run(tmp_path, monkeypatch):
    # The real chain: the runner starts the probe, the probe makes both handshakes, the report reads its files.
    monkeypatch.setenv("PYTHONPATH", str(Path(pytest_pqtls.__file__).resolve().parents[1]))
    folder = tmp_path / "evidence"
    folder.mkdir()

    def managed(port):
        job = {"kind": "probe", "cwd": str(tmp_path), "retry": {}, "deadline": 10,
               "args": [f"https://127.0.0.1:{port}", "--ca-file", str(tmp_path / "ca.pem"), "--require-hybrid",
                        "--offer-hybrid-only", "--service", "api", "--environment", "test",
                        "--metrics-file", str(folder / "probe.prom")]}
        return jobs.execute("one", "a", job)

    report = during_two_connections(tmp_path, "classical_only", managed)
    assert (report["status"], report["child_exit_code"], report["exit_code"]) == ("classical", 1, 1)
    assert report["evidence"]["hybrid_only"] == REJECTED
    (folder / "probe.exit").write_text(str(report["child_exit_code"]))
    (folder / "probe.json").write_text(json.dumps(report["evidence"]))
    panel = reporting.measure("probe", folder, "api", "test", time.time() + CLOCK_SLACK, 1800, None)
    assert panel["state"] == "Classical", panel["message"]
    assert ("hybrid-only offer", "rejected") in panel["rows"]

# ---- the report row ---------------------------------------------------------------------------------------

def classical_panel(folder, details):
    metrics.write_metrics(folder / "probe.prom", "api", "test", reporting.CHECKS["probe"], {"classical": 1}, .2)
    (folder / "probe.exit").write_text("1")
    (folder / "probe.json").write_text(json.dumps(details))
    return reporting.measure("probe", folder, "api", "test", time.time() + CLOCK_SLACK, 1800, None)


@pytest.mark.parametrize(("answer", "shown"), [
    ({"outcome": "accepted", "group": "X25519MLKEM768"}, "accepted"),
    ({"outcome": "rejected", "reason": "handshake_failure"}, "rejected"),
    ({"outcome": "unknown", "reason": "timeout"}, "unknown (timeout)"),
    ({"outcome": "unknown"}, "unknown"),
])
def test_hybrid_only_offer_is_a_report_row(tmp_path, answer, shown):
    panel = classical_panel(tmp_path, {"result": "classical", "group": "X25519", "hybrid_only": answer})
    # The row adds what the second handshake saw. The panel still reports what the first one negotiated.
    assert panel["state"] == "Classical", panel["message"]
    assert ("hybrid-only offer", shown) in panel["rows"]


@pytest.mark.parametrize("answer", [None, "accepted", [], {}, {"outcome": 7}, {"outcome": "maybe"},
                                    {"outcome": ["accepted"]}])
def test_malformed_hybrid_only_answer_adds_no_report_row(tmp_path, answer):
    panel = classical_panel(tmp_path, {"result": "classical", "hybrid_only": answer})
    assert panel["state"] == "Classical", panel["message"]
    assert not [row for row in panel["rows"] if row[0] == "hybrid-only offer"]
