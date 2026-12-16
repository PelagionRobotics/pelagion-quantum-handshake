"""pqtls-check with client certificates against local servers that demand, ask for or ignore one."""
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import time

import pytest

from pytest_pqtls import client_auth, probe
import mtls_support
from mtls_support import (
    HYBRID, PKI, Relay, Server, requires_runtime, snapshot, until_read, without_message_callback, written)

SOURCE = str(Path(probe.__file__).resolve().parents[1])
VARIABLE = "PQTLS_TEST_PASSPHRASE"


@pytest.fixture(scope="module")
def pki(tmp_path_factory):
    return PKI(tmp_path_factory.mktemp("pki"))


def client(pki, cert=None, key=None, passphrase=None):
    """Options and environment for one client setting; passphrase is unset, right or a value."""
    args = [] if cert is None else ["--client-cert", pki[cert], "--client-key", pki[key]]
    env = {}
    if passphrase is not None:
        args += ["--client-key-passphrase-env", VARIABLE]
        if passphrase != "unset":
            env[VARIABLE] = pki.passphrase if passphrase == "right" else passphrase
    return args, env


def lost(run):
    """Whether this report is what a lost alert leaves behind on Windows: the probe has no verdict."""
    return json.loads(run.stdout).get("reason") == "closed_after_handshake"


def check(tmp_path, pki, url, args, env, *extra, refused=False):
    """Run pqtls-check as a process and assert no key or passphrase material in anything it wrote.

    refused: the server refuses this client, so the check is asked for as until_read() says."""
    if refused:
        return until_read(lambda: check(tmp_path, pki, url, args, env, *extra), lambda seen: lost(seen[0]))[0]
    scratch = tmp_path / "scratch"
    scratch.mkdir(exist_ok=True)
    metrics = tmp_path / "out" / "probe.prom"
    before = snapshot(tmp_path)
    base = {key: value for key, value in os.environ.items() if key != VARIABLE}
    run = subprocess.run(
        [sys.executable, "-m", "pytest_pqtls.probe", url, "--ca-file", pki["ca.pem"], "--timeout", "5",
         "--metrics-file", str(metrics), "--service", "api", "--environment", "ci", *args, *extra],
        capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL,
        env={**base, "PYTHONPATH": SOURCE, "TMPDIR": str(scratch), **env})
    pki.assert_absent(run.stdout, run.stderr, *written(before, tmp_path))
    assert not list(scratch.iterdir()), "a temporary file outlived the check"
    return run, (metrics.read_text() if metrics.exists() else None)


def counts(metrics):
    return {result: int(f'result="{result}"}} 1' in metrics)
            for result in ("hybrid", "classical", "inconclusive", "refused")}


def sent_no_request(record):
    """Take the request field out of a stand-in's record and say whether it saw no HTTP request.

    The probe closes without sending one. On Windows the stand-in's read can end with an abort then."""
    ends = (None, "ConnectionAbortedError") if sys.platform == "win32" else (None,)
    return record.pop("request") in ends


def refusal_seen(attempt):
    """What the probe observed of a refusal, asked for as until_read() says.

    When Windows loses the alert the probe has no verdict and says so: inconclusive /
    closed_after_handshake, never hybrid."""
    return until_read(attempt, lambda seen: tuple(seen)[:2] == ("inconclusive", "closed_after_handshake"))[0]


@pytest.mark.parametrize(("tries", "lost", "made", "result"), [
    pytest.param(5, 0, 1, "refused", id="windows-seen-at-once"),
    pytest.param(5, 2, 3, "refused", id="windows-lost-twice-then-seen"),
    pytest.param(5, 4, 5, "refused", id="windows-seen-at-the-last-try"),
    pytest.param(5, 5, 5, "inconclusive", id="windows-never-seen"),
    pytest.param(1, 1, 1, "inconclusive", id="elsewhere-lost"),
    pytest.param(1, 0, 1, "refused", id="elsewhere-seen"),
])
def test_a_lost_alert_is_tried_again_and_never_accepted(monkeypatch, tries, lost, made, result):
    # until_read() hands back what the last attempt saw. A refusal that no attempt sees stays
    # inconclusive, so the assertion of the test that called it fails.
    monkeypatch.setattr(mtls_support, "TRIES", tries)
    answers = ([("inconclusive", "closed_after_handshake", HYBRID)] * lost
               + [("refused", "client_certificate_required", HYBRID)])
    calls = []

    def attempt():
        calls.append(None)
        return answers[len(calls) - 1]

    seen, counted = until_read(attempt, lambda answer: answer[0] == "inconclusive")
    assert (seen[0], counted, len(calls)) == (result, made, made)
    calls.clear()
    assert refusal_seen(attempt)[0] == result and len(calls) == made


# (client setting, exit with --require-hybrid, result, reason, alert, client_certificate)
DEMANDING = [
    pytest.param(("client.pem", "client.key"), 0, "hybrid", "negotiated", None, "presented", id="valid"),
    pytest.param(("combined.pem", "combined.pem"), 0, "hybrid", "negotiated", None, "presented", id="combined-pem"),
    pytest.param(("client.pem", "encrypted.key", "right"), 0, "hybrid", "negotiated", None, "presented",
                 id="encrypted-right-passphrase"),
    pytest.param((), 3, "refused", "client_certificate_required", "certificate_required", None, id="none"),
    pytest.param(("expired.pem", "expired.key"), 3, "refused", "client_certificate_rejected",
                 "certificate_expired", None, id="expired"),
    pytest.param(("stranger.pem", "stranger.key"), 3, "refused", "client_certificate_rejected", "unknown_ca", None,
                 id="untrusted"),
    pytest.param(("future.pem", "future.key"), 3, "refused", "client_certificate_rejected", "bad_certificate",
                 None, id="not-yet-valid"),
]


@requires_runtime
@pytest.mark.parametrize(("setting", "code", "result", "reason", "alert", "presented"), DEMANDING)
def test_server_that_demands_a_certificate(tmp_path, pki, setting, code, result, reason, alert, presented):
    args, env = client(pki, *setting)

    def attempt():
        with Server(pki, "tls") as server:
            # A refusal is a final observation: with retries allowed there is still one connection.
            run, metrics = check(tmp_path, pki, server.url, args, env, "--require-hybrid", "--retries", "3")
            return run, metrics, server.seen()

    # When Windows loses the alert the probe has no verdict and connects again, as --retries says. That
    # run is asked for again, against a server that has seen nothing yet.
    (run, metrics, records), _ = until_read(attempt, lambda seen: "retry_scheduled" in seen[0].stderr)
    record, = records
    assert run.returncode == code, run.stderr
    assert "retry_scheduled" not in run.stderr
    data = json.loads(run.stdout)
    assert (data["result"], data["reason"], data["group"]) == (result, reason, HYBRID)
    assert (data.get("alert"), data.get("client_certificate")) == (alert, presented)
    keys = ["result", "reason", "group"] + ["alert"] * bool(alert) + ["client_certificate"] * bool(presented)
    assert list(data) == keys + ["duration_seconds"]
    assert counts(metrics) == {key: int(key == result) for key in ("hybrid", "classical", "inconclusive", "refused")}
    if result == "refused":
        assert record["handshake"] != "completed"
    else:
        assert sent_no_request(record)
        assert record == {"handshake": "completed", "group": HYBRID, "certificate": True}


@requires_runtime
def test_refusal_exits_zero_without_enforcement(tmp_path, pki):
    with Server(pki, "tls") as server:
        run, metrics = check(tmp_path, pki, server.url, [], {}, refused=True)
    assert run.returncode == 0
    assert json.loads(run.stdout)["result"] == "refused" and counts(metrics)["refused"] == 1


# Local credential problems: inconclusive, no connection, never retried.
LOCAL = [
    pytest.param(("client.pem", "missing.key"), "client_key_unreadable", id="bad-key-path"),
    pytest.param(("missing.pem", "client.key"), "client_certificate_unreadable", id="bad-certificate-path"),
    pytest.param(("client.pem", "stranger.key"), "client_key_mismatch", id="key-does-not-match"),
    pytest.param(("client.pem", "encrypted.key"), "client_key_encrypted", id="encrypted-no-variable"),
    pytest.param(("client.pem", "encrypted.key", "unset"), "client_key_passphrase_unset",
                 id="encrypted-unset-variable"),
    pytest.param(("client.pem", "encrypted.key", "wrong passphrase"), "client_key_passphrase_rejected",
                 id="encrypted-wrong-passphrase"),
    pytest.param(("client.pem", "notakey.key"), "client_credentials_invalid", id="not-a-key"),
]


@requires_runtime
@pytest.mark.parametrize(("setting", "reason"), LOCAL)
def test_local_credential_problem_makes_no_connection(tmp_path, pki, setting, reason):
    args, env = client(pki, *setting)
    with Server(pki, "tls") as server:
        run, metrics = check(tmp_path, pki, server.url, args, env, "--require-hybrid", "--retries", "3")
        assert server.seen(timeout=0.3) == []
    assert run.returncode == 2, run.stderr
    assert json.loads(run.stdout) == {"result": "inconclusive", "reason": reason, "group": None,
                                      "duration_seconds": json.loads(run.stdout)["duration_seconds"]}
    assert run.stderr == ""  # Not retried.
    assert counts(metrics)["inconclusive"] == 1


@requires_runtime
@pytest.mark.parametrize(("mode", "setting", "presented"), [
    pytest.param("none", ("client.pem", "client.key"), "not_sent", id="not-asked-valid"),
    pytest.param("none", (), None, id="not-asked-none"),
    pytest.param("http", (), None, id="http-refusal-none"),
    pytest.param("http", ("client.pem", "client.key"), "presented", id="http-refusal-valid"),
])
def test_server_that_does_not_refuse_in_the_handshake(tmp_path, pki, mode, setting, presented):
    args, env = client(pki, *setting)
    # The probe leaves a server that asked for nothing at once. A stand-in on Windows that still writes
    # its session tickets then has its own handshake call aborted (59 of 60 runs), so this one sends none.
    with Server(pki, mode, tickets=0 if mode == "none" else None) as server:
        run, metrics = check(tmp_path, pki, server.url, args, env, "--require-hybrid")
        record, = server.seen()
    assert run.returncode == 0, run.stderr
    data = json.loads(run.stdout)
    # An HTTP-level refusal is invisible here: the field is absent or "presented", never "accepted".
    expected = {"result": "hybrid", "reason": "negotiated", "group": HYBRID}
    if presented:
        expected["client_certificate"] = presented
    assert {key: value for key, value in data.items() if key != "duration_seconds"} == expected
    assert list(data)[-1] == "duration_seconds"
    assert counts(metrics)["hybrid"] == 1
    # No HTTP request was sent, so the stand-in never answered 400 or 200.
    assert sent_no_request(record)
    assert record == {"handshake": "completed", "group": HYBRID, "certificate": mode != "none" and bool(setting)}


@requires_runtime
def test_http_stand_in_refuses_an_untrusted_certificate_in_the_handshake(tmp_path, pki):
    args, env = client(pki, "stranger.pem", "stranger.key")
    with Server(pki, "http") as server:
        run, _ = check(tmp_path, pki, server.url, args, env, "--require-hybrid", refused=True)
    data = json.loads(run.stdout)
    assert (run.returncode, data["result"], data["reason"], data["alert"]) == (
        3, "refused", "client_certificate_rejected", "unknown_ca")


@requires_runtime
def test_refusal_is_not_missed_when_the_key_cannot_sign_for_the_server(tmp_path, pki):
    # The server accepts only ECDSA signatures from clients; with an RSA key OpenSSL sends no
    # certificate, so client_sigalg() is None although the server asked.
    args, env = client(pki, "rsa.pem", "rsa.key")

    def attempt():
        with Server(pki, "tls", client_sigalgs="ECDSA+SHA256") as server:
            run, _ = check(tmp_path, pki, server.url, args, env, "--require-hybrid")
            return run, server.seen()

    (run, records), _ = until_read(attempt, lambda seen: lost(seen[0]))
    record, = records
    data = json.loads(run.stdout)
    assert (run.returncode, data["result"], data["reason"], data["alert"]) == (
        3, "refused", "client_certificate_required", "certificate_required")
    assert "client_certificate" not in data and record["handshake"] == "PEER_DID_NOT_RETURN_A_CERTIFICATE"


@requires_runtime
def test_key_the_server_cannot_accept_is_not_sent(tmp_path, pki):
    # The server asks for a certificate but accepts only ECDSA signatures, so OpenSSL sends none for an
    # RSA key. "not_sent" is true here, where "the server did not ask" would be false.
    args, env = client(pki, "rsa.pem", "rsa.key")
    with Server(pki, "http", client_sigalgs="ECDSA+SHA256") as server:
        run, _ = check(tmp_path, pki, server.url, args, env, "--require-hybrid")
        record, = server.seen()
    data = json.loads(run.stdout)
    assert (run.returncode, data["result"]) == (0, "hybrid")
    assert data["client_certificate"] == "not_sent" and record["certificate"] is False


def pair(pki, stem):
    return None if stem is None else client_auth.Credentials(pki[f"{stem}.pem"], pki[f"{stem}.key"], None)


REFUSALS = {None: ("client_certificate_required", "certificate_required"),
            "expired": ("client_certificate_rejected", "certificate_expired")}


@requires_runtime
@pytest.mark.parametrize("stem", [None, "expired"])
@pytest.mark.parametrize("delay", [
    # The server takes 0.4 s to judge the client's flight: past the earlier fixed 0.1 s, inside 1 s.
    pytest.param({"up": 0.4, "skip": 1}, id="slow-judge"),
    # 0.15 s each way behind a hop that accepts the TCP connect at once.
    pytest.param({"up": 0.15, "down": 0.15}, id="slow-path"),
])
def test_refusal_that_arrives_late_but_inside_the_window_is_seen(pki, stem, delay):
    with Server(pki, "tls", tickets=0) as server, Relay(server.port, **delay) as relay:
        observation = refusal_seen(lambda: probe.check_endpoint(
            "127.0.0.1", relay.port, pki["ca.pem"], 5, credentials=pair(pki, stem)))
    assert tuple(observation) == ("refused", REFUSALS[stem][0], HYBRID)
    assert observation.alert == REFUSALS[stem][1]


@requires_runtime
def test_refusal_later_than_the_window_is_not_seen(pki):
    # The documented limit of a timed verdict, pinned so that it stays visible; it is not a goal. With
    # a 1 s timeout the window is exactly 1 s, and the server judges the client only after 1.6 s.
    with Server(pki, "tls", tickets=0) as server, Relay(server.port, up=1.6, skip=1) as relay:
        observation = probe.check_endpoint("127.0.0.1", relay.port, pki["ca.pem"], 1.0,
                                           credentials=pair(pki, "expired"))
        record, = server.seen()
    assert tuple(observation) == ("hybrid", "negotiated", HYBRID) and observation.client_certificate == "presented"
    assert record["handshake"] == "CERTIFICATE_VERIFY_FAILED"


@requires_runtime
@pytest.mark.parametrize("stem", [None, "expired", "stranger"])
def test_refusing_server_without_tickets(pki, stem):
    with Server(pki, "tls", tickets=0) as server:
        observation = refusal_seen(lambda: probe.check_endpoint(
            "127.0.0.1", server.port, pki["ca.pem"], 5, credentials=pair(pki, stem)))
    assert observation[0] == "refused" and observation[2] == HYBRID


@requires_runtime
def test_refusal_is_seen_when_the_servers_request_cannot_be_read(pki, monkeypatch):
    # Without the message callback nobody can say whether the server asked for a client certificate.
    # Not knowing is no reason to leave at once: the probe waits, and reads the refusal.
    without_message_callback(monkeypatch)
    with Server(pki, "tls") as server:
        observation = refusal_seen(lambda: probe.check_endpoint("127.0.0.1", server.port, pki["ca.pem"], 5))
    assert tuple(observation) == ("refused", "client_certificate_required", HYBRID)
    assert observation.alert == "certificate_required"


@requires_runtime
@pytest.mark.parametrize(("mode", "stem", "tickets", "shortest", "longest"), [
    pytest.param("http", None, None, 0, 0.6, id="ticket-ends-the-wait"),
    pytest.param("tls", "client", None, 0, 0.6, id="ticket-after-a-certificate"),
    pytest.param("http", None, 0, 0.95, 4, id="silent-server-whole-window"),
    pytest.param("tls", "client", 0, 0.95, 4, id="silent-server-after-a-certificate"),
    # A server that asked for no certificate cannot refuse one: its result comes at once, as on 0.10.1.
    pytest.param("none", None, 0, 0, 0.6, id="silent-server-that-did-not-ask"),
    pytest.param("none", "client", 0, 0, 0.6, id="silent-server-that-did-not-ask-for-the-configured-certificate"),
])
def test_wait_ends_with_a_ticket_or_after_the_window(pki, mode, stem, tickets, shortest, longest):
    with Server(pki, mode, tickets=tickets) as server:
        started = time.monotonic()
        observation = probe.check_endpoint("127.0.0.1", server.port, pki["ca.pem"], 5, credentials=pair(pki, stem))
        took = time.monotonic() - started
    assert tuple(observation) == ("hybrid", "negotiated", HYBRID)
    assert observation.client_certificate == (None if stem is None else "presented" if mode == "tls" else "not_sent")
    assert shortest <= took < longest


@requires_runtime
@pytest.mark.parametrize("hang_up", ["close", "reset"])
@pytest.mark.parametrize(("mode", "setting"), [("http", ()), ("tls", ("client.pem", "client.key"))])
@pytest.mark.parametrize(("enforce", "code"), [(["--require-hybrid"], 2), ([], 0)])
def test_connection_lost_during_the_verdict_read_is_inconclusive(tmp_path, pki, hang_up, mode, setting, enforce,
                                                                 code):
    # The server asked for a certificate and ends the connection after the handshake with no alert and
    # no ticket. On Windows a reset can discard an alert that had arrived, so this is never read as "no
    # refusal". The handshake did complete, so the report keeps its group.
    args, env = client(pki, *setting)
    with Server(pki, mode, tickets=0, hang_up=hang_up) as server:
        run, metrics = check(tmp_path, pki, server.url, args, env, *enforce)
        record, = server.seen()
    assert record["handshake"] == "completed"
    assert run.returncode == code, run.stderr
    data = json.loads(run.stdout)
    assert list(data) == ["result", "reason", "group", "duration_seconds"]
    assert (data["result"], data["reason"], data["group"]) == ("inconclusive", "closed_after_handshake", HYBRID)
    assert counts(metrics) == {"hybrid": 0, "classical": 0, "inconclusive": 1, "refused": 0}


@requires_runtime
@pytest.mark.parametrize(("hang_up", "after"), [("close", 0), ("reset", 0), ("close", 0.2)])
@pytest.mark.parametrize(("setting", "presented"), [((), None), (("client.pem", "client.key"), "not_sent")])
def test_server_that_asks_for_no_certificate_gets_its_result_at_once(tmp_path, pki, hang_up, after, setting,
                                                                     presented):
    # No certificate request, no ticket, and the connection ends after the handshake. Such a server
    # cannot refuse a client certificate, so nothing is waited for: hybrid and exit 0, as on 0.10.1.
    args, env = client(pki, *setting)
    with Server(pki, "none", tickets=0, hang_up=hang_up, hang_up_after=after) as server:
        run, metrics = check(tmp_path, pki, server.url, args, env, "--require-hybrid")
        record, = server.seen()
    assert record["handshake"] == "completed"
    assert run.returncode == 0, run.stderr
    data = json.loads(run.stdout)
    assert (data["result"], data["reason"], data["group"]) == ("hybrid", "negotiated", HYBRID)
    assert data.get("client_certificate") == presented
    assert counts(metrics) == {"hybrid": 1, "classical": 0, "inconclusive": 0, "refused": 0}


@requires_runtime
def test_connection_lost_during_the_verdict_read_is_tried_again(tmp_path, pki):
    # Like a refused TCP connection, a connection that ends before the verdict can be a passing fault.
    args, env = client(pki, "client.pem", "client.key")
    with Server(pki, "tls", tickets=0, hang_up="close") as server:
        run, _ = check(tmp_path, pki, server.url, args, env, "--require-hybrid", "--retries", "2")
        records = server.seen(3)
    assert run.returncode == 2 and len(records) == 3
    assert run.stderr.count('"retry_scheduled"') == 2 and '"reason": "closed_after_handshake"' in run.stderr
    assert json.loads(run.stdout)["reason"] == "closed_after_handshake"


@requires_runtime
def test_close_after_a_ticket_is_no_refusal(pki):
    # A complete ticket shows the server went on after judging the client; the close that follows is not
    # a verdict.
    with Server(pki, "tls", hang_up="close") as server:
        observation = probe.check_endpoint("127.0.0.1", server.port, pki["ca.pem"], 5,
                                           credentials=pair(pki, "client"))
    assert tuple(observation) == ("hybrid", "negotiated", HYBRID) and observation.client_certificate == "presented"


def inject(monkeypatch, reason):
    """The client's first read after the handshake fails with this alert; the server is untouched."""
    real = ssl.SSLSocket.recv

    def recv(self, *args, **kwargs):
        if self.server_side:
            return real(self, *args, **kwargs)
        error = ssl.SSLError(1, f"[SSL: {reason}] injected alert")
        error.reason = reason
        raise error

    monkeypatch.setattr(ssl.SSLSocket, "recv", recv)


@requires_runtime
@pytest.mark.parametrize(("mode", "stem", "reason", "expected"), [
    # No certificate sent: only certificate_required, bad_certificate and certificate_unknown refuse. Any
    # other alert ends the connection after a completed handshake, whose group the report keeps.
    pytest.param("http", None, "TLSV1_ALERT_ACCESS_DENIED", ("inconclusive", "closed_after_handshake", HYBRID),
                 id="none-sent-access-denied"),
    pytest.param("http", None, "TLSV1_ALERT_UNKNOWN_CA", ("inconclusive", "closed_after_handshake", HYBRID),
                 id="none-sent-unknown-ca"),
    pytest.param("http", None, "SSLV3_ALERT_CERTIFICATE_UNKNOWN", ("refused", "client_certificate_required", HYBRID),
                 id="none-sent-certificate-unknown"),
    # The server did not ask, so the probe does not read after the handshake and meets no alert.
    pytest.param("none", "client", "TLSV1_ALERT_UNKNOWN_CA", ("hybrid", "negotiated", HYBRID),
                 id="not-asked-nothing-is-read"),
    pytest.param("tls", None, "SSLV3_ALERT_BAD_CERTIFICATE", ("refused", "client_certificate_required", HYBRID),
                 id="none-sent-bad-certificate"),
    # A certificate sent: all nine refuse.
    pytest.param("tls", "client", "TLSV1_ALERT_ACCESS_DENIED", ("refused", "client_certificate_rejected", HYBRID),
                 id="sent-access-denied"),
    pytest.param("tls", "client", "TLSV1_ALERT_DECRYPT_ERROR", ("refused", "client_certificate_rejected", HYBRID),
                 id="sent-decrypt-error"),
])
def test_alert_after_the_handshake_depends_on_whether_a_certificate_was_sent(pki, monkeypatch, mode, stem, reason,
                                                                              expected):
    with Server(pki, mode) as server:
        inject(monkeypatch, reason)
        observation = probe.check_endpoint("127.0.0.1", server.port, pki["ca.pem"], 5, credentials=pair(pki, stem))
    assert tuple(observation) == expected


def commands(tmp_path, pki, url, cert, key, passphrase):
    """pqtls-check, pqtls-drift check and pqtls-scan-check with the same client settings and metrics."""
    options = ["--client-cert", pki[cert], "--client-key", pki[key]]
    options += ["--client-key-passphrase-env", VARIABLE] if passphrase else []
    nginx = tmp_path / "nginx"
    nginx.write_text("#!/bin/sh\nprintf '# configuration file /etc/nginx/nginx.conf:\\nevents {}\\n'\n")
    nginx.chmod(0o755)
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps({"version": 1, "origin": url, "policy": "require-hybrid", "sha256": "0" * 64}))
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "app.py").write_text("from flask import Flask\napp = Flask(__name__)\n@app.get('/x')\ndef x(): pass\n")
    config = tmp_path / "deploy.json"
    target = {"origin": url, "route_roots": ["."], "client_cert": pki[cert], "client_key": pki[key]}
    if passphrase:
        target["client_key_passphrase_env"] = VARIABLE
    config.write_text(json.dumps({"targets": [target]}))
    metrics = ["--service", "api", "--environment", "ci", "--metrics-file"]
    return {
        "probe": ["pytest_pqtls.probe", url, "--ca-file", pki["ca.pem"], "--require-hybrid", *options, *metrics,
                  str(tmp_path / "probe.prom")],
        "drift": ["pytest_pqtls.drift", "check", "--nginx", str(nginx), "--config", str(tmp_path / "nginx.conf"),
                  "--baseline", str(baseline), "--ca-file", pki["ca.pem"], *options, *metrics,
                  str(tmp_path / "drift.prom")],
        "scan-check": ["pytest_pqtls.discovery.workflow", str(repo), "--config", str(config), "--ca-file",
                       pki["ca.pem"], "--require-hybrid", "--no-progress", "--format", "sarif"],
    }


@requires_runtime
@pytest.mark.skipif(os.name != "posix", reason="needs a POSIX shell and pipe semantics")
@pytest.mark.parametrize("command", ["probe", "drift", "scan-check"])
@pytest.mark.parametrize(("cert", "key", "passphrase"), [
    pytest.param("client.pem", "encrypted.key", "right", id="accepted"),
    pytest.param("expired.pem", "expired.key", None, id="refused"),
    pytest.param("client.pem", "encrypted.key", "wrong passphrase", id="wrong-passphrase"),
])
def test_unwritable_report_leaks_nothing(tmp_path, pki, command, cert, key, passphrase):
    # The failure path of every command: the report cannot be written, so the run exits 2 and says
    # so on stderr. Neither that line nor any metrics file may carry key or passphrase material.
    with Server(pki, "tls") as server:
        argv = commands(tmp_path, pki, server.url, cert, key, passphrase)[command]
        before = snapshot(tmp_path)
        env = {key: value for key, value in os.environ.items() if key != VARIABLE}
        env.update(PYTHONPATH=SOURCE, TMPDIR=str(tmp_path))
        if passphrase:
            env[VARIABLE] = pki.passphrase if passphrase == "right" else passphrase
        reader, writer = os.pipe()
        os.close(reader)
        try:
            run = subprocess.run([sys.executable, "-m", *argv], stdout=writer, stderr=subprocess.PIPE, text=True,
                                 timeout=60, stdin=subprocess.DEVNULL, env=env)
        finally:
            os.close(writer)
    assert run.returncode == 2
    assert '"report_write_failed"' in run.stderr and "Traceback" not in run.stderr
    pki.assert_absent(run.stderr, *written(before, tmp_path))


class Copied:
    """The PKI's files, with the client certificate and key copied into a folder of the test's own."""

    def __init__(self, pki, folder):
        self.pki, self.folder = pki, Path(folder)
        self.folder.mkdir()
        for name in ("client.pem", "client.key"):
            (self.folder / name).write_bytes(Path(pki[name]).read_bytes())

    def __getitem__(self, name):
        return str(self.folder / name) if (self.folder / name).exists() else self.pki[name]


def without_certificate(argv, tmp_path):
    """The same command without a client certificate, which the check of the key log does not need."""
    config = tmp_path / "deploy.json"
    targets = json.loads(config.read_text())["targets"]
    config.write_text(json.dumps({"targets": [{key: value for key, value in target.items()
                                               if not key.startswith("client_")} for target in targets]}))
    kept = list(argv)
    for option in ("--client-cert", "--client-key"):
        if option in kept:
            del kept[kept.index(option):kept.index(option) + 2]
    return kept


def run_command(argv, **env):
    base = {key: value for key, value in os.environ.items() if key not in (VARIABLE, "SSLKEYLOGFILE")}
    return subprocess.run([sys.executable, "-m", *argv], capture_output=True, text=True, timeout=60,
                          stdin=subprocess.DEVNULL, env={**base, "PYTHONPATH": SOURCE, **env})


@pytest.mark.parametrize("command", ["probe", "drift", "scan-check"])
@pytest.mark.parametrize("target", ["key", "cert", "key-hardlink", "key-dotdot"])
def test_key_log_onto_the_certificate_or_key_is_refused_before_connecting(tmp_path, pki, command, target):
    files = Copied(pki, tmp_path / "credentials")
    original = {name: Path(files[name]).read_bytes() for name in ("client.pem", "client.key")}
    log = {"key": files["client.key"], "cert": files["client.pem"],
           "key-dotdot": str(tmp_path / "credentials" / ".." / "credentials" / "client.key")}.get(target)
    if target == "key-hardlink":
        log = str(tmp_path / "keys.log")
        os.link(files["client.key"], log)
    listener = socket.create_server(("127.0.0.1", 0))
    listener.settimeout(0.3)
    try:
        url = f"https://127.0.0.1:{listener.getsockname()[1]}"
        run = run_command(commands(tmp_path, files, url, "client.pem", "client.key", None)[command], SSLKEYLOGFILE=log)
        with pytest.raises(TimeoutError):
            listener.accept()  # Nothing connected.
    finally:
        listener.close()
    assert run.returncode == 2 and run.stdout == "", run.stderr
    assert "SSLKEYLOGFILE must not be the client certificate or key file" in run.stderr
    assert {name: Path(files[name]).read_bytes() for name in original} == original
    pki.assert_absent(run.stderr)


@pytest.mark.parametrize(("command", "named"), [
    *(("probe", name) for name in ("--ca-file", "--retry-config", "--baseline-handshake", "SSL_CERT_FILE")),
    *(("drift", name) for name in ("--ca-file", "--retry-config", "--baseline", "--config", "--metrics-file",
                                   "SSL_CERT_FILE")),
    pytest.param("drift", "--nginx", marks=pytest.mark.skipif(os.name != "posix", reason="needs a POSIX executable")),
    *(("scan-check", name) for name in ("--ca-file", "--retry-config", "--config", "SSL_CERT_FILE")),
])
def test_key_log_onto_another_file_of_the_run_is_refused_before_connecting(tmp_path, pki, command, named):
    # OpenSSL appends the TLS secrets of every connection to SSLKEYLOGFILE. On one of these files they
    # would end up in an input of this very run, and the next run could not read it.
    listener = socket.create_server(("127.0.0.1", 0))
    listener.settimeout(0.3)
    try:
        url = f"https://127.0.0.1:{listener.getsockname()[1]}"
        argv = without_certificate(commands(tmp_path, pki, url, "client.pem", "client.key", None)[command], tmp_path)
        shared = tmp_path / "shared"
        if named in argv:
            place = argv.index(named) + 1
            shared.write_bytes(Path(argv[place]).read_bytes() if Path(argv[place]).exists() else b"earlier content")
            argv[place] = str(shared)
            shared.chmod(0o755)
        else:
            shared.write_bytes(b"{}" if named != "SSL_CERT_FILE" else Path(pki["ca.pem"]).read_bytes())
            argv += [named, str(shared)] if named != "SSL_CERT_FILE" else []
        env = {"SSL_CERT_FILE": str(shared)} if named == "SSL_CERT_FILE" else {}
        before = snapshot(tmp_path)
        run = run_command(argv, SSLKEYLOGFILE=str(shared), **env)
        with pytest.raises(TimeoutError):
            listener.accept()  # Nothing connected.
    finally:
        listener.close()
    assert run.returncode == 2 and run.stdout == "", run.stderr
    assert f"SSLKEYLOGFILE must not be the same file as {named}\n" in run.stderr
    assert snapshot(tmp_path) == before


@pytest.mark.skipif(os.name != "posix", reason="needs a POSIX shell for the NGINX stand-in")
def test_key_log_onto_an_included_nginx_file_is_refused_before_connecting(tmp_path, pki):
    # Only NGINX knows which files its configuration includes, so this one is refused after the dump.
    listener = socket.create_server(("127.0.0.1", 0))
    listener.settimeout(0.3)
    try:
        url = f"https://127.0.0.1:{listener.getsockname()[1]}"
        argv = without_certificate(commands(tmp_path, pki, url, "client.pem", "client.key", None)["drift"], tmp_path)
        main, included = tmp_path / "nginx.conf", tmp_path / "tls.conf"
        main.write_text(f"include {included};\n")
        included.write_text("ssl_ecdh_curve X25519MLKEM768;\n")
        (tmp_path / "nginx").write_text("#!/bin/sh\n" + "".join(
            f"printf '# configuration file %s:\\n' '{path}'; cat '{path}'; echo\n" for path in (main, included)))
        before = snapshot(tmp_path)
        run = run_command(argv, SSLKEYLOGFILE=str(included))
        with pytest.raises(TimeoutError):
            listener.accept()  # Nothing connected.
    finally:
        listener.close()
    assert run.returncode == 2 and run.stdout == "", run.stderr
    assert "SSLKEYLOGFILE must not be the same file as an included NGINX configuration file\n" in run.stderr
    assert snapshot(tmp_path) == before


@requires_runtime
@pytest.mark.skipif(os.name != "posix", reason="needs a POSIX shell for the NGINX stand-in")
@pytest.mark.parametrize("command", ["probe", "drift", "scan-check"])
def test_key_log_elsewhere_is_left_alone(tmp_path, pki, command):
    log = tmp_path / "keys.log"
    with Server(pki, "tls") as server:
        run = run_command(commands(tmp_path, pki, server.url, "client.pem", "client.key", None)[command],
                          SSLKEYLOGFILE=str(log))
    assert "SSLKEYLOGFILE" not in run.stderr
    text = log.read_text()
    assert "CLIENT_TRAFFIC_SECRET_0 " in text
    pki.assert_absent(text, run.stdout, run.stderr)


@pytest.mark.parametrize("alias", ["key", "key-symlink", "key-hardlink", "key-dotdot", "cert"])
def test_metrics_file_onto_the_certificate_or_key_is_refused_first(tmp_path, pki, monkeypatch, capsys, alias):
    for name in ("client.pem", "client.key"):
        (tmp_path / name).write_bytes(Path(pki[name]).read_bytes())
    (tmp_path / "sub").mkdir()
    cert, key = tmp_path / "client.pem", tmp_path / "client.key"
    original = key.read_bytes(), cert.read_bytes()
    target = {"key": key, "cert": cert, "key-dotdot": tmp_path / "sub" / ".." / "client.key"}.get(alias)
    if alias in ("key-symlink", "key-hardlink"):
        target = tmp_path / "probe.prom"
        target.symlink_to(key) if alias == "key-symlink" else os.link(key, target)

    def unexpected(*args, **kwargs):
        pytest.fail("the output path must be refused before any connection")

    monkeypatch.setattr(probe, "check_endpoint", unexpected)
    with pytest.raises(SystemExit) as exc:
        probe.main(["https://127.0.0.1:9", "--client-cert", str(cert), "--client-key", str(key),
                    "--metrics-file", str(target), "--service", "api", "--environment", "ci"])
    captured = capsys.readouterr()
    assert exc.value.code == 2 and captured.out == ""
    assert "--metrics-file must not be the client certificate or key file" in captured.err
    assert (key.read_bytes(), cert.read_bytes()) == original
    pki.assert_absent(captured.err)


@pytest.mark.parametrize("protocol", ["ssh", "smtp", "imap", "pop3", "postgres"])
@pytest.mark.parametrize("option", [["--client-cert", "c.pem", "--client-key", "c.key"],
                                    ["--client-key-passphrase-env", "PASS"]])
def test_other_protocols_reject_client_certificate_options(monkeypatch, capsys, protocol, option):
    with pytest.raises(SystemExit) as exc:
        probe.main(["target", "--protocol", protocol, *option])
    assert exc.value.code == 2 and "do not apply" in capsys.readouterr().err


@pytest.mark.parametrize(("option", "message"), [
    (["--client-cert", "c.pem"], "are required together"),
    (["--client-key", "c.key"], "are required together"),
    (["--client-key-passphrase-env", "PASS"], "needs --client-cert and --client-key"),
    (["--client-cert", "c.pem", "--client-key", "c.key", "--client-key-passphrase-env", "NOT-A-NAME"],
     "must name an environment variable"),
])
def test_incomplete_client_options_fail_before_connecting(monkeypatch, capsys, option, message):
    monkeypatch.setattr(probe, "check_endpoint", lambda *a, **k: pytest.fail("connected"))
    with pytest.raises(SystemExit) as exc:
        probe.main(["https://127.0.0.1:9", *option])
    assert exc.value.code == 2 and message in capsys.readouterr().err
