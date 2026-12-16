"""pqtls-drift check with client certificates: per-offer refusals and protected credential files."""
import errno
import hashlib
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import threading

import pytest

from pytest_pqtls import client_auth, drift
from mtls_support import (
    HYBRID, PKI, Relay, Server, requires_runtime, snapshot, until_read, without_message_callback, written)

SOURCE = str(Path(drift.__file__).resolve().parents[1])
VARIABLE = "PQTLS_TEST_PASSPHRASE"
DUMP = b"# configuration file /etc/nginx/nginx.conf:\nevents {}\n"
# Separate preference tuples: the server asks for the hybrid share even when the client sent X25519 first.
PREFER = HYBRID + "/X25519"
posix_only = pytest.mark.skipif(os.name != "posix", reason="needs a POSIX shell for the NGINX stand-in")


@pytest.fixture(scope="module")
def pki(tmp_path_factory):
    return PKI(tmp_path_factory.mktemp("pki"))


def client(pki, cert=None, key=None, passphrase=None):
    args = [] if cert is None else ["--client-cert", pki[cert], "--client-key", pki[key]]
    env = {}
    if passphrase is not None:
        args += ["--client-key-passphrase-env", VARIABLE]
        if passphrase != "unset":
            env[VARIABLE] = pki.passphrase if passphrase == "right" else passphrase
    return args, env


def check(tmp_path, pki, server, policy, args, env):
    """Run pqtls-drift check as a process and assert no key or passphrase material anywhere it wrote."""
    nginx = tmp_path / "nginx"
    nginx.write_text("#!/bin/sh\nprintf '# configuration file /etc/nginx/nginx.conf:\\nevents {}\\n'\n")
    nginx.chmod(0o755)
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps({"version": 1, "origin": server.url, "policy": policy,
                                    "sha256": hashlib.sha256(DUMP).hexdigest()}))
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    metrics = tmp_path / "out" / "drift.prom"
    before = snapshot(tmp_path)
    base = {key: value for key, value in os.environ.items() if key != VARIABLE}
    run = subprocess.run(
        [sys.executable, "-m", "pytest_pqtls.drift", "check", "--nginx", str(nginx), "--config",
         str(tmp_path / "nginx.conf"), "--baseline", str(baseline), "--ca-file", pki["ca.pem"], "--timeout", "5",
         "--metrics-file", str(metrics), "--service", "api", "--environment", "ci", "--retries", "2", *args],
        capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL,
        env={**base, "PYTHONPATH": SOURCE, "TMPDIR": str(scratch), **env})
    pki.assert_absent(run.stdout, run.stderr, *written(before, tmp_path))
    assert not list(scratch.iterdir()), "a temporary file outlived the check"
    return run, json.loads(run.stdout), metrics.read_text()


def offers(report):
    return {name: {key: value.upper() if key == "group" else value for key, value in probe.items()
                   if key != "version"}
            for name, probe in report["runtime"]["probes"].items()}


@requires_runtime
@posix_only
@pytest.mark.parametrize(("setting", "presented"), [
    pytest.param(("client.pem", "client.key"), "presented", id="valid"),
    pytest.param(("client.pem", "encrypted.key", "right"), "presented", id="encrypted-right-passphrase"),
])
def test_accepted_certificate_matches(tmp_path, pki, setting, presented):
    args, env = client(pki, *setting)
    with Server(pki, "tls", groups=PREFER) as server:
        run, report, metrics = check(tmp_path, pki, server, "prefer-hybrid", args, env)
        records = server.seen(2)
    assert (run.returncode, report["status"], report["runtime"]["status"]) == (0, "match", "match"), run.stderr
    assert offers(report) == {
        "hybrid_capable": {"outcome": "accepted", "group": HYBRID, "client_certificate": presented, "status": "match"},
        "classical_only": {"outcome": "accepted", "group": "X25519", "client_certificate": presented,
                           "status": "match"},
    }
    assert all(record["certificate"] and record["request"] is None for record in records)
    assert 'dimension="runtime",result="match"} 1' in metrics


@requires_runtime
@posix_only
@pytest.mark.parametrize(("setting", "reason", "alert"), [
    pytest.param((), "client_certificate_required", "certificate_required", id="none"),
    pytest.param(("expired.pem", "expired.key"), "client_certificate_rejected", "certificate_expired", id="expired"),
    pytest.param(("stranger.pem", "stranger.key"), "client_certificate_rejected", "unknown_ca", id="untrusted"),
])
@pytest.mark.parametrize("policy", ["prefer-hybrid", "require-hybrid"])
def test_refused_offer_makes_the_endpoint_inconclusive(tmp_path, pki, setting, reason, alert, policy):
    args, env = client(pki, *setting)
    with Server(pki, "tls", groups=HYBRID) as server:
        run, report, metrics = check(tmp_path, pki, server, policy, args, env)
    runtime = report["runtime"]
    assert (run.returncode, report["status"]) == (2, "inconclusive"), run.stderr
    assert (runtime["status"], runtime["reason"]) == ("inconclusive", reason)
    hybrid = runtime["probes"]["hybrid_capable"]
    assert hybrid == {"outcome": "refused", "reason": reason, "alert": alert, "group": HYBRID,
                      "version": "TLSv1.3", "status": "inconclusive"}
    # A refused offer is never counted as accepted, and never as a confirmed rejection either.
    assert all(probe["status"] == "inconclusive" for probe in runtime["probes"].values()
               if probe["outcome"] == "refused")
    assert 'dimension="runtime",result="inconclusive"} 1' in metrics
    assert "retry_scheduled" not in run.stderr


# A refusal after a completed handshake still shows the group the server chose for that offer.
DRIFT_BESIDE_A_REFUSAL = [
    # The server has no hybrid group: both TLS 1.3 offers end on X25519 before the client is refused.
    pytest.param("X25519", {"hybrid_capable": ("X25519", "drift"), "classical_only": ("X25519", "drift")},
                 id="classical-server"),
    # The server prefers the hybrid group and still completes a handshake that offers none.
    pytest.param(PREFER, {"hybrid_capable": (HYBRID, "inconclusive"), "classical_only": ("X25519", "drift")},
                 id="server-that-also-accepts-classical"),
]


@requires_runtime
@posix_only
@pytest.mark.parametrize(("groups", "expected"), DRIFT_BESIDE_A_REFUSAL)
@pytest.mark.parametrize(("setting", "reason", "alert"), [
    pytest.param((), "client_certificate_required", "certificate_required", id="none"),
    pytest.param(("expired.pem", "expired.key"), "client_certificate_rejected", "certificate_expired", id="expired"),
])
def test_refusal_does_not_hide_a_group_the_strict_policy_forbids(tmp_path, pki, groups, expected, setting, reason,
                                                                 alert):
    # Strict policy, and the server completes a handshake on a classical group before it refuses the
    # client. The refusal says nothing about that group, so the endpoint is drift, with the refusal named.
    args, env = client(pki, *setting)
    with Server(pki, "tls", groups=groups) as server:
        run, report, metrics = check(tmp_path, pki, server, "require-hybrid", args, env)
    runtime = report["runtime"]
    assert (run.returncode, report["status"], runtime["status"]) == (1, "drift", "drift"), run.stderr
    assert runtime["refusal"] == reason and "reason" not in runtime
    probes = offers(report)
    assert {name: (probe["outcome"], probe["reason"], probe["alert"], probe["group"], probe["status"])
            for name, probe in probes.items() if name != "tls12"} == {
        name: ("refused", reason, alert, group, status) for name, (group, status) in expected.items()}
    assert probes["tls12"]["status"] == "match"
    assert 'dimension="runtime",result="drift"} 1' in metrics


@requires_runtime
@posix_only
@pytest.mark.parametrize(("groups", "expected"), DRIFT_BESIDE_A_REFUSAL)
def test_same_endpoint_with_an_accepted_certificate_is_drift_without_a_refusal(tmp_path, pki, groups, expected):
    args, env = client(pki, "client.pem", "client.key")
    with Server(pki, "tls", groups=groups) as server:
        run, report, _ = check(tmp_path, pki, server, "require-hybrid", args, env)
    runtime = report["runtime"]
    assert (run.returncode, runtime["status"]) == (1, "drift"), run.stderr
    assert "refusal" not in runtime and "reason" not in runtime
    statuses = {name: status if status == "drift" else "match" for name, (_, status) in expected.items()}
    assert {name: (probe["outcome"], probe["status"]) for name, probe in offers(report).items()
            if name != "tls12"} == {name: ("accepted", status) for name, status in statuses.items()}


@requires_runtime
@posix_only
@pytest.mark.parametrize(("policy", "groups"), [
    # Nothing forbidden is shown: the hybrid offer ended on the hybrid group, and the classical offer was
    # turned down, or ended on a group the policy permits.
    pytest.param("require-hybrid", HYBRID, id="strict-hybrid-only-server"),
    pytest.param("prefer-hybrid", HYBRID, id="prefer-hybrid-only-server"),
    pytest.param("prefer-hybrid", PREFER, id="prefer-server-that-also-accepts-classical"),
])
def test_refused_offers_that_show_nothing_forbidden_stay_inconclusive(tmp_path, pki, policy, groups):
    with Server(pki, "tls", groups=groups) as server:
        run, report, metrics = check(tmp_path, pki, server, policy, [], {})
    runtime = report["runtime"]
    assert (run.returncode, report["status"], runtime["status"]) == (2, "inconclusive", "inconclusive"), run.stderr
    assert runtime["reason"] == "client_certificate_required" and "refusal" not in runtime
    # A refused offer is never a pass, whatever group it shows.
    refused = [probe for probe in runtime["probes"].values() if probe["outcome"] == "refused"]
    assert refused and all(probe["status"] == "inconclusive" for probe in refused)
    assert 'dimension="runtime",result="inconclusive"} 1' in metrics


@requires_runtime
@posix_only
def test_prefer_policy_judges_the_refused_hybrid_offer_too(tmp_path, pki):
    # The server has no hybrid group. Under the prefer policy the classical offer may complete, but the
    # hybrid offer that ended on X25519 is drift, refused or not.
    with Server(pki, "tls", groups="X25519") as server:
        run, report, _ = check(tmp_path, pki, server, "prefer-hybrid", [], {})
    runtime = report["runtime"]
    assert (run.returncode, runtime["status"], runtime["refusal"]) == (1, "drift", "client_certificate_required")
    assert {name: probe["status"] for name, probe in runtime["probes"].items()} == {
        "hybrid_capable": "drift", "classical_only": "inconclusive"}


@requires_runtime
@posix_only
@pytest.mark.parametrize(("setting", "reason"), [
    pytest.param(("client.pem", "missing.key"), "client_key_unreadable", id="bad-key-path"),
    pytest.param(("missing.pem", "client.key"), "client_certificate_unreadable", id="bad-certificate-path"),
    pytest.param(("client.pem", "stranger.key"), "client_key_mismatch", id="key-does-not-match"),
    pytest.param(("client.pem", "encrypted.key"), "client_key_encrypted", id="encrypted-no-variable"),
    pytest.param(("client.pem", "encrypted.key", "unset"), "client_key_passphrase_unset",
                 id="encrypted-unset-variable"),
    pytest.param(("client.pem", "encrypted.key", "wrong passphrase"), "client_key_passphrase_rejected",
                 id="encrypted-wrong-passphrase"),
    pytest.param(("client.pem", "notakey.key"), "client_credentials_invalid", id="not-a-key"),
])
def test_local_credential_problem_makes_no_connection(tmp_path, pki, setting, reason):
    args, env = client(pki, *setting)
    with Server(pki, "tls") as server:
        run, report, metrics = check(tmp_path, pki, server, "require-hybrid", args, env)
        assert server.seen(timeout=0.3) == []
    assert (run.returncode, report["status"]) == (2, "inconclusive")
    assert report["runtime"] == {"status": "inconclusive", "reason": reason}
    assert run.stderr == ""


@requires_runtime
@posix_only
@pytest.mark.parametrize(("mode", "setting", "presented"), [
    pytest.param("none", ("client.pem", "client.key"), "not_sent", id="not-asked-valid"),
    pytest.param("none", (), None, id="not-asked-none"),
    pytest.param("http", (), None, id="http-refusal-none"),
    pytest.param("http", ("client.pem", "client.key"), "presented", id="http-refusal-valid"),
])
def test_server_that_does_not_refuse_in_the_handshake(tmp_path, pki, mode, setting, presented):
    args, env = client(pki, *setting)
    with Server(pki, mode, groups=PREFER) as server:
        run, report, _ = check(tmp_path, pki, server, "prefer-hybrid", args, env)
    assert (run.returncode, report["runtime"]["status"]) == (0, "match"), run.stderr
    extra = {} if presented is None else {"client_certificate": presented}
    assert offers(report) == {
        "hybrid_capable": {"outcome": "accepted", "group": HYBRID, **extra, "status": "match"},
        "classical_only": {"outcome": "accepted", "group": "X25519", **extra, "status": "match"},
    }


@requires_runtime
@posix_only
def test_tls12_refusal_during_the_handshake_is_refused_not_rejected(tmp_path, pki):
    # In TLS 1.2 the server checks the certificate before its Finished, so the alert ends the handshake.
    args, env = client(pki, "expired.pem", "expired.key")
    with Server(pki, "tls", groups=PREFER + ":P-256", tls12=True) as server:
        run, report, _ = check(tmp_path, pki, server, "require-hybrid", args, env)
    tls12 = report["runtime"]["probes"]["tls12"]
    assert tls12 == {"outcome": "refused", "reason": "client_certificate_rejected", "alert": "certificate_expired",
                     "status": "inconclusive"}
    # The refused TLS 1.2 offer shows no group and stays inconclusive. The endpoint is drift for another
    # offer: this server needs classical groups for TLS 1.2 and so completes the classical TLS 1.3 offer.
    assert offers(report)["classical_only"]["status"] == "drift"
    assert (run.returncode, report["runtime"]["status"], report["runtime"]["refusal"]) == (
        1, "drift", "client_certificate_rejected")


@requires_runtime
@posix_only
def test_tls12_without_a_certificate_cannot_be_told_from_a_policy_rejection(tmp_path, pki):
    # OpenSSL answers a missing certificate in TLS 1.2 with handshake_failure, the alert of a rejected
    # offer, so that offer reads as a match. The TLS 1.3 offers are refused after their handshake, and
    # the classical one of them ended on X25519: that is the drift this endpoint reports.
    with Server(pki, "tls", groups=PREFER + ":P-256", tls12=True) as server:
        run, report, _ = check(tmp_path, pki, server, "require-hybrid", [], {})
    probes = report["runtime"]["probes"]
    assert probes["tls12"] == {"outcome": "rejected", "reason": "SSLV3_ALERT_HANDSHAKE_FAILURE", "status": "match"}
    assert (probes["hybrid_capable"]["outcome"], probes["hybrid_capable"]["status"]) == ("refused", "inconclusive")
    assert (probes["classical_only"]["outcome"], probes["classical_only"]["status"]) == ("refused", "drift")
    assert (run.returncode, report["runtime"]["status"], report["runtime"]["refusal"]) == (
        1, "drift", "client_certificate_required")


@requires_runtime
@posix_only
def test_accepted_tls12_with_a_valid_certificate_is_drift(tmp_path, pki):
    # TLS 1.2 limits the client's ECDSA curve to the server's groups, so the server lists P-256.
    args, env = client(pki, "client.pem", "client.key")
    with Server(pki, "tls", groups=PREFER + ":P-256", tls12=True) as server:
        run, report, _ = check(tmp_path, pki, server, "require-hybrid", args, env)
    tls12 = report["runtime"]["probes"]["tls12"]
    assert (tls12["outcome"], tls12["version"], tls12["client_certificate"], tls12["status"]) == (
        "accepted", "TLSv1.2", "presented", "drift")
    assert (run.returncode, report["runtime"]["status"]) == (1, "drift")


HYBRID_OFFER = ("*X25519:" + HYBRID, ssl.TLSVersion.TLSv1_3)
TLS12_OFFER = (drift.CLASSICAL, ssl.TLSVersion.TLSv1_2)


def pair(pki, stem):
    return None if stem is None else client_auth.Credentials(pki[f"{stem}.pem"], pki[f"{stem}.key"], None)


def offer(pki, port, stem, groups_version=HYBRID_OFFER, timeout=5):
    return drift.handshake("127.0.0.1", "127.0.0.1", port, pki["ca.pem"], timeout, *groups_version,
                           credentials=pair(pki, stem))


REFUSALS = {None: ("client_certificate_required", "certificate_required"),
            "expired": ("client_certificate_rejected", "certificate_expired")}


@requires_runtime
@pytest.mark.parametrize("stem", [None, "expired"])
@pytest.mark.parametrize("delay", [
    pytest.param({"up": 0.4, "skip": 1}, id="slow-judge"),
    pytest.param({"up": 0.15, "down": 0.15}, id="slow-path"),
])
def test_refusal_that_arrives_late_but_inside_the_window_is_seen(pki, stem, delay):
    with Server(pki, "tls", groups=PREFER, tickets=0) as server, Relay(server.port, **delay) as relay:
        # When Windows loses the alert to a reset, the offer has no answer and reads unknown.
        result, _ = until_read(lambda: offer(pki, relay.port, stem), lambda seen: seen["outcome"] == "unknown")
    reason, alert = REFUSALS[stem]
    assert {key: value for key, value in result.items() if key != "version"} == {
        "outcome": "refused", "reason": reason, "alert": alert, "group": HYBRID}


@requires_runtime
def test_refused_offer_is_seen_when_the_servers_request_cannot_be_read(pki, monkeypatch):
    # Without the message callback nobody can say whether the server asked for a client certificate.
    # Not knowing is no reason to leave at once: the offer waits, and reads the refusal.
    without_message_callback(monkeypatch)
    with Server(pki, "tls", groups=PREFER) as server:
        # When Windows loses the alert to a reset, the offer has no answer and reads unknown.
        result, _ = until_read(lambda: offer(pki, server.port, None), lambda seen: seen["outcome"] == "unknown")
    assert result == {"outcome": "refused", "reason": "client_certificate_required", "alert": "certificate_required",
                      "group": HYBRID, "version": "TLSv1.3"}


@requires_runtime
def test_refusal_later_than_the_window_is_not_seen(pki):
    # The documented limit of a timed verdict, pinned so that it stays visible; it is not a goal. With
    # a 1 s timeout the window is exactly 1 s, and the server judges the client only after 1.6 s. The
    # classical offer needs no second ClientHello, so only the certificate flight is held.
    with Server(pki, "tls", groups=PREFER, tickets=0) as server, Relay(server.port, up=1.6, skip=1) as relay:
        result = offer(pki, relay.port, "expired", (drift.CLASSICAL, ssl.TLSVersion.TLSv1_3), timeout=1.0)
        record, = server.seen()
    assert (result["outcome"], result["group"].upper(), result["client_certificate"]) == (
        "accepted", "X25519", "presented")
    assert record["handshake"] == "CERTIFICATE_VERIFY_FAILED"


@requires_runtime
@pytest.mark.parametrize("hang_up", ["close", "reset"])
@pytest.mark.parametrize(("mode", "stem"), [("http", None), ("tls", "client")])
def test_connection_lost_during_the_verdict_read_is_unknown(pki, hang_up, mode, stem):
    # The server asked for a certificate and ended the connection without a verdict. The handshake did
    # complete, so the offer keeps the group and the version it showed.
    with Server(pki, mode, groups=PREFER, tickets=0, hang_up=hang_up) as server:
        result = offer(pki, server.port, stem)
        record, = server.seen()
    assert record["handshake"] == "completed"
    assert result == {"outcome": "unknown", "reason": "closed_after_handshake", "group": HYBRID,
                      "version": "TLSv1.3"}


@requires_runtime
@pytest.mark.parametrize(("hang_up", "after"), [("close", 0), ("reset", 0), ("close", 0.2)])
@pytest.mark.parametrize(("stem", "presented"), [(None, None), ("client", "not_sent")])
@pytest.mark.parametrize("version", ["TLSv1.3", "TLSv1.2"])
def test_offer_to_a_server_that_asks_for_no_certificate_is_answered_at_once(pki, hang_up, after, stem, presented,
                                                                            version):
    # No certificate request and no ticket: such a server cannot refuse a client certificate, so the
    # offer does not wait and the connection that ends afterwards is not seen.
    tls12 = version == "TLSv1.2"
    with Server(pki, "none", groups=PREFER + ":P-256", tls12=tls12, tickets=0, hang_up=hang_up,
                hang_up_after=after) as server:
        server.ctx.options |= ssl.OP_NO_TICKET  # TLS 1.2 sends its ticket inside the handshake.
        # In TLS 1.2 the server's Finished is the last message of the handshake. On Windows a reset right
        # behind it can discard it (1 of 200 offers), and the offer then never completed its handshake.
        result, _ = until_read(lambda: offer(pki, server.port, stem, TLS12_OFFER if tls12 else HYBRID_OFFER),
                               lambda seen: seen == {"outcome": "unknown", "reason": "connection_error"})
    assert (result["outcome"], result.get("version"), result.get("client_certificate")) == (
        "accepted", version, presented)


@requires_runtime
@posix_only
def test_offer_closed_after_the_handshake_makes_the_endpoint_inconclusive(tmp_path, pki):
    args, env = client(pki, "client.pem", "client.key")
    with Server(pki, "tls", groups=PREFER, tickets=0, hang_up="close") as server:
        run, report, metrics = check(tmp_path, pki, server, "prefer-hybrid", args, env)
    assert (run.returncode, report["status"], report["runtime"]["status"]) == (2, "inconclusive", "inconclusive")
    assert offers(report) == {
        "hybrid_capable": {"outcome": "unknown", "reason": "closed_after_handshake", "group": HYBRID,
                           "status": "inconclusive"},
        "classical_only": {"outcome": "unknown", "reason": "closed_after_handshake", "group": "X25519",
                           "status": "inconclusive"},
    }
    assert 'dimension="runtime",result="inconclusive"} 1' in metrics
    # Tried again like a connection that never opened: the check runs with --retries 2.
    assert run.stderr.count('"retry_scheduled"') == 4 and '"reason": "closed_after_handshake"' in run.stderr


# The server asks for a certificate and ends every connection after the handshake, without a verdict.
CLOSING = [pytest.param("http", (), id="none-sent"), pytest.param("tls", ("client.pem", "client.key"), id="sent")]


@requires_runtime
@posix_only
@pytest.mark.parametrize(("mode", "setting"), CLOSING)
@pytest.mark.parametrize(("groups", "tls12", "expected"), [
    pytest.param("X25519", False, {"hybrid_capable": ("X25519", "drift"), "classical_only": ("X25519", "drift")},
                 id="classical-server"),
    pytest.param(PREFER, False, {"hybrid_capable": (HYBRID, "inconclusive"), "classical_only": ("X25519", "drift")},
                 id="server-that-also-accepts-classical"),
    pytest.param(PREFER + ":P-256", True, {"hybrid_capable": (HYBRID, "inconclusive"),
                                           "classical_only": ("X25519", "drift"), "tls12": ("X25519", "drift")},
                 id="server-that-also-accepts-tls12"),
])
def test_closed_offer_does_not_hide_a_group_the_strict_policy_forbids(tmp_path, pki, mode, setting, groups, tls12,
                                                                      expected):
    # The handshake completed on a classical group before the connection ended. The missing verdict says
    # nothing about that group, so the endpoint is drift, with the reason named beside it.
    args, env = client(pki, *setting)
    with Server(pki, mode, groups=groups, tls12=tls12, tickets=0, hang_up="close") as server:
        server.ctx.options |= ssl.OP_NO_TICKET  # TLS 1.2 sends its ticket inside the handshake.
        run, report, metrics = check(tmp_path, pki, server, "require-hybrid", args, env)
    runtime = report["runtime"]
    assert (run.returncode, report["status"], runtime["status"]) == (1, "drift", "drift"), run.stderr
    assert runtime["reason"] == "closed_after_handshake" and "refusal" not in runtime
    probes = offers(report)
    assert {name: (probes[name]["outcome"], probes[name]["reason"], probes[name]["group"], probes[name]["status"])
            for name in expected} == {
        name: ("unknown", "closed_after_handshake", group, status) for name, (group, status) in expected.items()}
    assert tls12 or probes["tls12"]["status"] == "match"
    assert 'dimension="runtime",result="drift"} 1' in metrics


@requires_runtime
@posix_only
@pytest.mark.parametrize(("mode", "setting"), CLOSING)
@pytest.mark.parametrize("policy", ["require-hybrid", "prefer-hybrid"])
def test_closed_offer_that_shows_nothing_forbidden_is_no_pass(tmp_path, pki, mode, setting, policy):
    # The hybrid offer ended on the hybrid group and the classical offer was turned down. Without the
    # server's verdict the first is no match, so the endpoint stays inconclusive.
    args, env = client(pki, *setting)
    with Server(pki, mode, groups=HYBRID, tickets=0, hang_up="close") as server:
        run, report, metrics = check(tmp_path, pki, server, policy, args, env)
    runtime = report["runtime"]
    assert (run.returncode, report["status"], runtime["status"]) == (2, "inconclusive", "inconclusive"), run.stderr
    assert offers(report)["hybrid_capable"] == {"outcome": "unknown", "reason": "closed_after_handshake",
                                                "group": HYBRID, "status": "inconclusive"}
    assert 'dimension="runtime",result="inconclusive"} 1' in metrics


@requires_runtime
@posix_only
def test_prefer_policy_judges_the_closed_hybrid_offer_too(tmp_path, pki):
    # The server has no hybrid group. Under the prefer policy the classical offer may complete, but the
    # hybrid offer that ended on X25519 is drift, with the server's verdict or without.
    with Server(pki, "http", groups="X25519", tickets=0, hang_up="close") as server:
        run, report, _ = check(tmp_path, pki, server, "prefer-hybrid", [], {})
    runtime = report["runtime"]
    assert (run.returncode, runtime["status"], runtime["reason"]) == (1, "drift", "closed_after_handshake")
    assert {name: probe["status"] for name, probe in runtime["probes"].items()} == {
        "hybrid_capable": "drift", "classical_only": "inconclusive"}


class AlertServer:
    """Answers every ClientHello with one fatal alert, before any certificate could be judged."""

    def __init__(self, description):
        self.description = description
        self.sock = socket.create_server(("127.0.0.1", 0))
        self.sock.settimeout(0.1)
        self.port = self.sock.getsockname()[1]
        self.stopping = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.stopping.set()
        self.thread.join(timeout=10)
        self.sock.close()

    def _run(self):
        while not self.stopping.is_set():
            try:
                raw, _ = self.sock.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            raw.settimeout(3)
            try:
                raw.recv(65536)
                raw.sendall(bytes([0x15, 0x03, 0x03, 0x00, 0x02, 0x02, self.description]))
            except OSError:
                pass
            raw.close()


@pytest.mark.parametrize(("description", "tls13", "tls12"), [
    # In TLS 1.3 an alert inside the handshake never refuses the client certificate: it is judged after.
    pytest.param(49, "tls_error", "tls_error", id="access-denied"),
    pytest.param(51, "tls_error", "tls_error", id="decrypt-error"),
    pytest.param(45, "tls_error", "tls_error", id="certificate-expired"),
    # No certificate was sent, so in TLS 1.2 only the missing-certificate alerts refuse.
    pytest.param(42, "tls_error", ("refused", "client_certificate_required", "bad_certificate"),
                 id="bad-certificate"),
    pytest.param(46, "tls_error", ("refused", "client_certificate_required", "certificate_unknown"),
                 id="certificate-unknown"),
    pytest.param(40, ("rejected", "SSLV3_ALERT_HANDSHAKE_FAILURE"), ("rejected", "SSLV3_ALERT_HANDSHAKE_FAILURE"),
                 id="handshake-failure"),
])
@requires_runtime
def test_alert_inside_the_handshake_refuses_only_the_tls12_offer(pki, description, tls13, tls12):
    def expected(value):
        if value == "tls_error":
            return {"outcome": "unknown", "reason": "tls_error"}
        if value[0] == "rejected":
            return {"outcome": "rejected", "reason": value[1]}
        return {"outcome": "refused", "reason": value[1], "alert": value[2]}

    with AlertServer(description) as server:
        assert offer(pki, server.port, "client") == expected(tls13)
        assert offer(pki, server.port, "client", TLS12_OFFER) == expected(tls12)
        # Without a configured certificate the handshake alert keeps its earlier meaning.
        if tls13 == "tls_error":
            assert offer(pki, server.port, None) == {"outcome": "unknown", "reason": "tls_error"}


@requires_runtime
@pytest.mark.parametrize(("groups_version", "last"), [
    # TLS 1.2: the server's first flight ends with ServerHelloDone. A refusal comes after it, inside
    # the handshake, so the listener is gone before the client sends its certificate.
    pytest.param(TLS12_OFFER, b"\x0e", id="tls12-server-hello-done"),
    pytest.param(HYBRID_OFFER, b"\x14", id="tls13-server-finished"),
])
def test_offer_is_heard_only_until_the_server_has_said_what_it_asks_for(pki, monkeypatch, groups_version, last):
    heard = []

    class Heard(drift.Observer):
        def message(self, *arguments):
            heard.append((arguments[1], arguments[3], bytes(arguments[5])[:1]))
            super().message(*arguments)

    monkeypatch.setattr(drift, "Observer", Heard)
    with Server(pki, "tls", groups=PREFER + ":P-256", tls12=groups_version is TLS12_OFFER) as server:
        result = offer(pki, server.port, "client", groups_version)
    assert (result["outcome"], result["client_certificate"]) == ("accepted", "presented")
    assert heard[-1] == ("read", 22, last)


@requires_runtime
@pytest.mark.parametrize(("stem", "alert"), [("expired", "certificate_expired"), ("stranger", "unknown_ca")])
def test_tls12_refusal_of_a_sent_certificate_inside_the_handshake(pki, stem, alert):
    with Server(pki, "tls", groups=PREFER + ":P-256", tls12=True) as server:
        # When Windows loses the alert to a reset, the offer has no answer and reads unknown.
        result, _ = until_read(lambda: offer(pki, server.port, stem, TLS12_OFFER),
                               lambda seen: seen["outcome"] == "unknown")
    assert result == {"outcome": "refused", "reason": "client_certificate_rejected", "alert": alert}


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
    # The server did not ask, so the offer does not read after the handshake and meets no alert.
    pytest.param("none", "client", "TLSV1_ALERT_ACCESS_DENIED",
                 {"outcome": "accepted", "client_certificate": "not_sent"}, id="not-asked-nothing-is-read"),
    # An alert that refuses nothing ends the connection after a completed handshake.
    pytest.param("http", None, "TLSV1_ALERT_UNKNOWN_CA", {"outcome": "unknown", "reason": "closed_after_handshake"},
                 id="none-sent-unknown-ca"),
    pytest.param("http", None, "SSLV3_ALERT_CERTIFICATE_UNKNOWN",
                 {"outcome": "refused", "reason": "client_certificate_required", "alert": "certificate_unknown"},
                 id="none-sent-certificate-unknown"),
    pytest.param("tls", "client", "TLSV1_ALERT_ACCESS_DENIED",
                 {"outcome": "refused", "reason": "client_certificate_rejected", "alert": "access_denied"},
                 id="sent-access-denied"),
])
def test_alert_after_the_handshake_depends_on_whether_a_certificate_was_sent(pki, monkeypatch, mode, stem, reason,
                                                                              expected):
    with Server(pki, mode, groups=PREFER) as server:
        inject(monkeypatch, reason)
        result = offer(pki, server.port, stem)
    assert {key: value for key, value in result.items() if key not in ("group", "version")} == expected
    assert (result["group"], result["version"]) == (HYBRID, "TLSv1.3")


@pytest.mark.parametrize("alias", ["key", "key-symlink", "key-hardlink", "key-dotdot", "cert", "cert-symlink"])
def test_metrics_refuses_the_certificate_or_key(tmp_path, pki, monkeypatch, capsys, alias):
    for name in ("client.pem", "client.key"):
        (tmp_path / name).write_bytes(Path(pki[name]).read_bytes())
    (tmp_path / "sub").mkdir()
    cert, key = tmp_path / "client.pem", tmp_path / "client.key"
    original = key.read_bytes(), cert.read_bytes()
    source = cert if alias.startswith("cert") else key
    dest = {"key-dotdot": tmp_path / "sub" / ".." / "client.key"}.get(alias, source)
    if alias.endswith(("symlink", "hardlink")):
        dest = tmp_path / "drift.prom"
        dest.symlink_to(source) if alias.endswith("symlink") else os.link(source, dest)
    baseline = {"version": 1, "origin": "https://example.test", "policy": "require-hybrid", "sha256": "0" * 64}
    monkeypatch.setattr(drift, "load_baseline", lambda path: baseline)
    monkeypatch.setattr(drift, "config_digest", lambda args: ("0" * 64, "config_read", b""))
    monkeypatch.setattr(drift, "endpoint_result", lambda *args: {"status": "match"})
    code = drift.main(["check", "--config", "nginx.conf", "--baseline", "baseline.json", "--client-cert", str(cert),
                       "--client-key", str(key), "--metrics-file", str(dest), "--service", "api",
                       "--environment", "ci"])
    captured = capsys.readouterr()
    diagnostic = json.loads(captured.err.splitlines()[-1])
    assert (code, diagnostic["code"], diagnostic["errno"]) == (2, "metrics_write_failed", errno.EPERM)
    assert (key.read_bytes(), cert.read_bytes()) == original
    pki.assert_absent(captured.out, captured.err)


@pytest.mark.parametrize(("option", "message"), [
    (["--client-cert", "c.pem"], "are required together"),
    (["--client-key-passphrase-env", "PASS"], "needs --client-cert and --client-key"),
    (["--client-cert", "c.pem", "--client-key", "c.key", "--client-key-passphrase-env", "1PASS"],
     "must name an environment variable"),
])
def test_incomplete_client_options_fail_before_any_check(monkeypatch, capsys, option, message):
    monkeypatch.setattr(drift, "config_digest", lambda args: pytest.fail("checked"))
    with pytest.raises(SystemExit) as exc:
        drift.main(["check", "--config", "nginx.conf", "--baseline", "baseline.json", *option])
    assert exc.value.code == 2 and message in capsys.readouterr().err


def test_baseline_capture_takes_no_client_certificate(capsys):
    with pytest.raises(SystemExit) as exc:
        drift.main(["baseline", "--policy", "require-hybrid", "--origin", "https://example.test", "--config",
                    "nginx.conf", "--client-cert", "c.pem", "--client-key", "c.key"])
    assert exc.value.code == 2 and "unrecognized arguments" in capsys.readouterr().err
