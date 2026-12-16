"""Client certificates together with the handshake record and the hybrid-only offer, against local servers."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from pytest_pqtls import client_auth, handshake, probe
from mtls_support import HYBRID, PKI, Server, requires_runtime, snapshot, until_read, written

SOURCE = str(Path(probe.__file__).resolve().parents[1])


@pytest.fixture(scope="module")
def pki(tmp_path_factory):
    return PKI(tmp_path_factory.mktemp("pki"))


def lost(seen):
    """Whether this report is what a lost alert leaves behind on Windows: the probe has no verdict."""
    return seen[1].get("reason") == "closed_after_handshake"


def check(tmp_path, pki, url, *options, cert="client", refused=False):
    """Run pqtls-check as a process and assert no key material in anything it printed or wrote.

    refused: the server refuses this client, so the check is asked for as until_read() says."""
    if refused:
        return until_read(lambda: check(tmp_path, pki, url, *options, cert=cert), lost)[0]
    presented = [] if cert is None else ["--client-cert", pki[f"{cert}.pem"], "--client-key", pki[f"{cert}.key"]]
    before = snapshot(tmp_path)
    run = subprocess.run(
        [sys.executable, "-m", "pytest_pqtls.probe", url, "--ca-file", pki["ca.pem"], "--timeout", "5",
         *presented, *(str(option) for option in options)],
        capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL,
        env={**os.environ, "PYTHONPATH": SOURCE})
    pki.assert_absent(run.stdout, run.stderr, *written(before, tmp_path))
    return run.returncode, json.loads(run.stdout), run.stderr


def moved_to(saved, server):
    """Give a saved record the address of another local server, as if that address had been reconfigured."""
    record = json.loads(saved.read_text(encoding="ascii"))
    record["target"] = f"127.0.0.1:{server.port}"
    saved.write_text(json.dumps(record), encoding="ascii")


@requires_runtime
def test_refused_client_still_gets_the_handshake_record(tmp_path, pki):
    # TLS 1.3 completes the handshake before the server judges the client, so there is a handshake to record.
    saved = tmp_path / "handshake.json"
    with Server(pki, "tls") as server:
        code, out, _ = check(tmp_path, pki, server.url, "--write-handshake", saved, cert=None, refused=True)
    assert (code, out["result"], out["reason"], out["alert"]) == (
        0, "refused", "client_certificate_required", "certificate_required")
    assert out["handshake_written"] is True
    record = json.loads(saved.read_text(encoding="ascii"))
    assert record["server"]["group"] == out["group"] == HYBRID
    assert record["target"] == f"127.0.0.1:{server.port}"


@requires_runtime
@pytest.mark.parametrize(("cert", "result"), [("client", "hybrid"), ("expired", "refused"), (None, "refused")])
def test_client_certificate_does_not_change_what_is_compared(tmp_path, pki, cert, result):
    # The record holds the two hellos and EncryptedExtensions. The certificate comes after them.
    saved = tmp_path / "handshake.json"
    with Server(pki, "tls") as server:
        check(tmp_path, pki, server.url, "--write-handshake", saved)
        before = saved.read_bytes()
        code, out, _ = check(tmp_path, pki, server.url, "--baseline-handshake", saved, "--fail-on-drift", cert=cert,
                             refused=result == "refused")
    assert (code, out["result"]) == (0, result)
    assert out["handshake_drift"]["status"] == "none"
    assert saved.read_bytes() == before


@requires_runtime
@pytest.mark.parametrize(("cert", "options", "code", "result"), [
    ("client", ("--fail-on-drift",), 4, "classical"),
    ("client", ("--fail-on-drift", "--require-hybrid"), 1, "classical"),
    ("expired", ("--fail-on-drift",), 4, "refused"),
    ("expired", ("--fail-on-drift", "--require-hybrid"), 3, "refused"),
    ("expired", ("--require-hybrid",), 3, "refused"),
])
def test_changed_server_exits_four_and_a_refusal_keeps_three(tmp_path, pki, cert, options, code, result):
    saved = tmp_path / "handshake.json"
    with Server(pki, "tls") as server:
        check(tmp_path, pki, server.url, "--write-handshake", saved)
    with Server(pki, "tls", groups="X25519") as changed:
        moved_to(saved, changed)
        seen, out, _ = check(tmp_path, pki, changed.url, "--baseline-handshake", saved, *options, cert=cert,
                             refused=result == "refused")
    assert (seen, out["result"], out["group"].upper()) == (code, result, "X25519")  # OpenSSL says x25519.
    assert out["handshake_drift"]["status"] == "server_changed"
    assert "server.group" in [change["field"] for change in out["handshake_drift"]["changed"]]


@requires_runtime
@pytest.mark.parametrize(("mode", "stem", "asked"), [
    pytest.param("none", None, False, id="not-asked"),
    pytest.param("none", "client", False, id="not-asked-certificate-configured"),
    pytest.param("http", None, True, id="asked-none-sent"),
    pytest.param("http", "client", True, id="asked-certificate-sent"),
    pytest.param("tls", "client", True, id="demanded"),
])
def test_observer_reads_whether_the_server_asked_for_a_certificate(pki, mode, stem, asked):
    # The same listener that reads the hello messages for the record. The wait for the server's verdict
    # depends on this answer.
    observer = handshake.Observer()
    credentials = None if stem is None else client_auth.Credentials(pki[f"{stem}.pem"], pki[f"{stem}.key"], None)
    with Server(pki, mode) as server:
        observation = probe.check_endpoint("127.0.0.1", server.port, pki["ca.pem"], 5, credentials=credentials,
                                           observer=observer)
    assert observation[0] == "hybrid"
    assert observer.certificate_requested() is asked


class Heard(handshake.Observer):
    """An observer that also keeps every call the TLS library made to it."""

    def __init__(self):
        super().__init__()
        self.calls = []

    def message(self, *arguments):
        _, direction, _, content_type, _, data = arguments
        self.calls.append((direction, content_type, bytes(data)[:1]))
        super().message(*arguments)


HANDSHAKE, SERVER_FINISHED = 22, b"\x14"


@requires_runtime
@pytest.mark.parametrize(("mode", "stem", "tickets"), [
    pytest.param("none", None, None, id="not-asked"),
    pytest.param("http", None, None, id="asked-none-sent-tickets-read"),
    pytest.param("tls", "client", None, id="demanded-tickets-read"),
    pytest.param("http", None, 0, id="asked-silent-server"),
])
def test_observer_hears_nothing_after_the_servers_finished(pki, mode, stem, tickets):
    # The server's Finished is the last message the record and the wait need. What follows is read
    # without a call into Python: the client's own flight, the tickets, and an alert that refuses.
    observer = Heard()
    credentials = None if stem is None else client_auth.Credentials(pki[f"{stem}.pem"], pki[f"{stem}.key"], None)
    with Server(pki, mode, tickets=tickets) as server:
        observation = probe.check_endpoint("127.0.0.1", server.port, pki["ca.pem"], 5, credentials=credentials,
                                           observer=observer)
    assert tuple(observation) == ("hybrid", "negotiated", HYBRID)
    assert observer.calls[-1] == ("read", HANDSHAKE, SERVER_FINISHED)
    assert observer.certificate_requested() is (mode != "none")
    record = observer.record("127.0.0.1", HYBRID)
    assert record["server"]["group"] == HYBRID and record["server"]["encrypted_extensions"] is not None


@requires_runtime
@pytest.mark.parametrize("stem", [None, "expired"])
def test_refusal_is_read_after_the_observer_stopped_listening(pki, stem):
    credentials = None if stem is None else client_auth.Credentials(pki[f"{stem}.pem"], pki[f"{stem}.key"], None)

    def attempt():
        observer = Heard()
        return observer, probe.check_endpoint("127.0.0.1", server.port, pki["ca.pem"], 5, credentials=credentials,
                                              observer=observer)

    with Server(pki, "tls") as server:
        (observer, observation), _ = until_read(attempt, lambda seen: seen[1][0] == "inconclusive")
    assert observation[0] == "refused" and observation[2] == HYBRID
    assert observer.calls[-1] == ("read", HANDSHAKE, SERVER_FINISHED)


@requires_runtime
@pytest.mark.parametrize("hang_up", ["close", "reset"])
def test_connection_lost_before_the_verdict_writes_no_handshake(tmp_path, pki, hang_up):
    # Without the server's verdict the run is inconclusive, and an inconclusive run has no record.
    saved = tmp_path / "handshake.json"
    with Server(pki, "tls") as server:
        check(tmp_path, pki, server.url, "--write-handshake", saved)
    with Server(pki, "tls", tickets=0, hang_up=hang_up) as server:
        moved_to(saved, server)
        earlier = saved.read_bytes()
        code, out, _ = check(tmp_path, pki, server.url, "--write-handshake", saved, "--baseline-handshake", saved,
                             "--require-hybrid")
    assert (code, out["result"], out["reason"], out["group"]) == (2, "inconclusive", "closed_after_handshake", HYBRID)
    assert out["handshake_written"] is False
    assert out["handshake_drift"] == {"status": "not_comparable", "reason": "no_handshake"}
    assert saved.read_bytes() == earlier


@requires_runtime
def test_hybrid_only_offer_is_answered_before_the_server_asks_for_a_certificate(pki):
    with Server(pki, "tls") as server:
        assert probe.check_hybrid_only("127.0.0.1", server.port, pki["ca.pem"], 5) == {
            "outcome": "accepted", "group": HYBRID}
    with Server(pki, "tls", groups="X25519") as server:
        assert probe.check_hybrid_only("127.0.0.1", server.port, pki["ca.pem"], 5) == {
            "outcome": "rejected", "reason": "handshake_failure"}


@requires_runtime
def test_hybrid_only_offer_follows_a_classical_result_with_a_client_certificate(tmp_path, pki):
    with Server(pki, "tls", groups="X25519") as server:
        code, out, _ = check(tmp_path, pki, server.url, "--offer-hybrid-only", "--require-hybrid")
    assert (code, out["result"], out["client_certificate"]) == (1, "classical", "presented")
    assert out["hybrid_only"] == {"outcome": "rejected", "reason": "handshake_failure"}


@requires_runtime
def test_refused_client_gets_no_second_handshake(tmp_path, pki):
    # The offer follows a classical result. A refusal is another result, also on a classical group.
    def attempt():
        with Server(pki, "tls", groups="X25519") as server:
            code, out, _ = check(tmp_path, pki, server.url, "--offer-hybrid-only", "--require-hybrid",
                                 cert="expired")
            return code, out, server.seen()

    (code, out, records), _ = until_read(attempt, lost)
    assert (code, out["result"], out["group"].upper()) == (3, "refused", "X25519")
    assert "hybrid_only" not in out
    assert len(records) == 1


@pytest.mark.parametrize("target", ["key", "cert", "key-dotdot"])
def test_handshake_file_onto_the_certificate_or_key_is_refused_first(tmp_path, pki, monkeypatch, capsys, target):
    for name in ("client.pem", "client.key"):
        (tmp_path / name).write_bytes(Path(pki[name]).read_bytes())
    (tmp_path / "sub").mkdir()
    cert, key = tmp_path / "client.pem", tmp_path / "client.key"
    original = key.read_bytes(), cert.read_bytes()
    path = {"key": key, "cert": cert, "key-dotdot": tmp_path / "sub" / ".." / "client.key"}[target]

    def unexpected(*args, **kwargs):
        pytest.fail("the output path must be refused before any connection")

    monkeypatch.setattr(probe, "check_endpoint", unexpected)
    with pytest.raises(SystemExit) as exc:
        probe.main(["https://127.0.0.1:9", "--client-cert", str(cert), "--client-key", str(key),
                    "--write-handshake", str(path)])
    captured = capsys.readouterr()
    assert exc.value.code == 2 and captured.out == ""
    assert "--write-handshake must not be the client certificate or key file" in captured.err
    assert (key.read_bytes(), cert.read_bytes()) == original
    pki.assert_absent(captured.err)


@requires_runtime
@pytest.mark.parametrize("name", ["client.key", "client.pem"])
def test_certificate_or_key_given_as_the_earlier_record_is_only_called_invalid(tmp_path, pki, name):
    # The file is read and found not to be a record. Nothing of it reaches the output: check() asserts that.
    original = Path(pki[name]).read_bytes()
    with Server(pki, "tls") as server:
        code, out, _ = check(tmp_path, pki, server.url, "--baseline-handshake", pki[name], "--fail-on-drift")
    assert (code, out["result"]) == (2, "hybrid")
    assert out["handshake_drift"] == {"status": "not_comparable", "reason": "baseline_invalid"}
    assert Path(pki[name]).read_bytes() == original
