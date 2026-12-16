"""pqtls-scan-check with per-target client certificates: configuration, results, gate, SARIF and leaks."""
import io
import json
import os
from pathlib import Path
import ssl
import subprocess
import sys

import pytest

from pytest_pqtls import client_auth, probe
from pytest_pqtls.discovery import sarif, workflow
from mtls_support import HYBRID, PKI, Server, requires_runtime, snapshot, until_read, written

SOURCE = str(Path(probe.__file__).resolve().parents[1])
VARIABLE = "PQTLS_TEST_PASSPHRASE"
APP = "from flask import Flask\napp = Flask(__name__)\n@app.get('/orders')\ndef orders():\n    pass\n"


@pytest.fixture(scope="module")
def pki(tmp_path_factory):
    return PKI(tmp_path_factory.mktemp("pki"))


def target(origin, cert=None, key=None, passphrase=None):
    entry = {"origin": origin, "route_roots": ["."]}
    if cert is not None:
        entry.update(client_cert=cert, client_key=key)
    if passphrase is not None:
        entry["client_key_passphrase_env"] = VARIABLE
    return entry


def environment(pki, passphrase):
    if passphrase in (None, "unset"):
        return {}
    return {VARIABLE: pki.passphrase if passphrase == "right" else passphrase}


def scan_check(tmp_path, pki, entries, env, *extra, refused=False):
    """Run pqtls-scan-check from an unrelated directory; the configuration sits beside the credentials.

    refused: a server refuses its client, so the run is asked for as until_read() says. When Windows
    loses the alert, that target reads inconclusive / closed_after_handshake."""
    if refused:
        return until_read(lambda: scan_check(tmp_path, pki, entries, env, *extra),
                          lambda run: "closed_after_handshake" in run.stdout)[0]
    repo = tmp_path / "repo"
    repo.mkdir(exist_ok=True)
    (repo / "app.py").write_text(APP)
    config = pki.directory / f"deploy-{tmp_path.name}.json"
    config.write_text(json.dumps({"targets": entries}))
    elsewhere, scratch = tmp_path / "elsewhere", tmp_path / "scratch"
    elsewhere.mkdir(exist_ok=True)
    scratch.mkdir(exist_ok=True)
    before = snapshot(tmp_path)
    base = {key: value for key, value in os.environ.items() if key != VARIABLE}
    run = subprocess.run(
        [sys.executable, "-m", "pytest_pqtls.discovery.workflow", str(repo), "--config", str(config),
         "--ca-file", pki["ca.pem"], "--timeout", "5", "--require-hybrid", "--no-progress", *extra],
        capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL, cwd=elsewhere,
        env={**base, "PYTHONPATH": SOURCE, "TMPDIR": str(scratch), **env})
    pki.assert_absent(run.stdout, run.stderr, *written(before, tmp_path))
    assert not list(scratch.iterdir()), "a temporary file outlived the run"
    return run


# (client setting, exit, endpoint check without duration)
CASES = [
    pytest.param("tls", ("client.pem", "client.key"), 0,
                 {"result": "hybrid", "reason": "negotiated", "group": HYBRID, "client_certificate": "presented"},
                 id="valid"),
    pytest.param("tls", ("client.pem", "encrypted.key", "right"), 0,
                 {"result": "hybrid", "reason": "negotiated", "group": HYBRID, "client_certificate": "presented"},
                 id="encrypted-right-passphrase"),
    pytest.param("tls", (), 3, {"result": "refused", "reason": "client_certificate_required", "group": HYBRID,
                                "alert": "certificate_required"}, id="none"),
    pytest.param("tls", ("expired.pem", "expired.key"), 3,
                 {"result": "refused", "reason": "client_certificate_rejected", "group": HYBRID,
                  "alert": "certificate_expired"}, id="expired"),
    pytest.param("tls", ("stranger.pem", "stranger.key"), 3,
                 {"result": "refused", "reason": "client_certificate_rejected", "group": HYBRID,
                  "alert": "unknown_ca"}, id="untrusted"),
    pytest.param("none", ("client.pem", "client.key"), 0,
                 {"result": "hybrid", "reason": "negotiated", "group": HYBRID, "client_certificate": "not_sent"},
                 id="not-asked"),
    # An HTTP-level refusal is not visible to a handshake check: never more than "presented".
    pytest.param("http", (), 0, {"result": "hybrid", "reason": "negotiated", "group": HYBRID}, id="http-refusal-none"),
    pytest.param("http", ("client.pem", "client.key"), 0,
                 {"result": "hybrid", "reason": "negotiated", "group": HYBRID, "client_certificate": "presented"},
                 id="http-refusal-valid"),
]


@requires_runtime
@pytest.mark.parametrize(("mode", "setting", "code", "expected"), CASES)
@pytest.mark.parametrize("form", ["json", "sarif"])
def test_endpoint_check_with_client_certificate(tmp_path, pki, mode, setting, code, expected, form):
    cert, key, passphrase = (*setting, None, None, None)[:3]
    with Server(pki, mode) as server:
        run = scan_check(tmp_path, pki, [target(server.url, cert, key, passphrase)], environment(pki, passphrase),
                         "--format", form, refused=expected["result"] == "refused")
        records = server.seen()
    assert run.returncode == code, run.stderr
    assert run.stderr == ""
    if form == "json":
        assert json.loads(run.stdout)["endpoint_checks"] == {server.url: expected}
    else:
        probes = [entry for entry in json.loads(run.stdout)["runs"][0]["results"]
                  if entry["ruleId"] == sarif.NEGOTIATION]
        assert probes and all({key: entry["properties"].get(key) for key in expected} == expected
                              for entry in probes)
        assert all(entry["properties"]["evidenceKind"] == "observed" for entry in probes)
        assert all(entry["level"] == ("note" if expected["result"] == "hybrid" else "warning") for entry in probes)
        if expected["result"] == "refused":
            assert all(expected["reason"] in entry["message"]["text"] for entry in probes)
    assert records and records[0].get("certificate", False) == (expected.get("client_certificate") == "presented")


@requires_runtime
@pytest.mark.parametrize("form", ["json", "sarif"])
def test_connection_closed_after_the_handshake_fails_the_gate_as_inconclusive(tmp_path, pki, form):
    # The server took the certificate, sent no ticket and closed without an alert. The report keeps the
    # group of the completed handshake, and the result is still not hybrid: the gate exits 2.
    with Server(pki, "tls", tickets=0, hang_up="close") as server:
        run = scan_check(tmp_path, pki, [target(server.url, "client.pem", "client.key")], {}, "--format", form)
    expected = {"result": "inconclusive", "reason": "closed_after_handshake", "group": HYBRID}
    assert run.returncode == 2, run.stderr
    if form == "json":
        report = json.loads(run.stdout)
        assert report["endpoint_checks"] == {server.url: expected}
        assert workflow.gate(report) == 2
    else:
        probes = [entry for entry in json.loads(run.stdout)["runs"][0]["results"]
                  if entry["ruleId"] == sarif.NEGOTIATION]
        assert probes and all({key: entry["properties"].get(key) for key in expected} == expected
                              for entry in probes)
        assert all((entry["properties"]["evidenceKind"], entry["level"]) == ("unresolved", "warning")
                   for entry in probes)
        assert all("insufficient evidence (closed_after_handshake)" in entry["message"]["text"] for entry in probes)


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
@pytest.mark.parametrize("form", ["json", "sarif"])
def test_local_credential_problem_is_inconclusive_without_connecting(tmp_path, pki, setting, reason, form):
    cert, key, passphrase = (*setting, None)[:3]
    with Server(pki, "tls") as server:
        run = scan_check(tmp_path, pki, [target(server.url, cert, key, passphrase)], environment(pki, passphrase),
                         "--format", form, "--retries", "3")
        assert server.seen(timeout=0.3) == []
    assert (run.returncode, run.stderr) == (2, "")
    if form == "json":
        assert json.loads(run.stdout)["endpoint_checks"] == {
            server.url: {"result": "inconclusive", "reason": reason, "group": None}}
    else:
        probes = [entry for entry in json.loads(run.stdout)["runs"][0]["results"]
                  if entry["ruleId"] == sarif.NEGOTIATION]
        assert probes and all(entry["properties"]["reason"] == reason for entry in probes)
        assert all(entry["properties"]["evidenceKind"] == "unresolved" for entry in probes)


@requires_runtime
def test_each_target_uses_its_own_certificate(tmp_path, pki):
    with Server(pki, "tls") as accepted, Server(pki, "tls") as refused:
        run = scan_check(tmp_path, pki, [target(accepted.url, "client.pem", "client.key"),
                                         target(refused.url, "expired.pem", "expired.key")], {}, refused=True)
    checks = json.loads(run.stdout)["endpoint_checks"]
    assert (checks[accepted.url]["result"], checks[refused.url]["result"]) == ("hybrid", "refused")
    assert run.returncode == 3


def fake(results):
    def check(host, port, ca_file, timeout, credentials=None):
        return results[f"https://{host}"]
    return check


@pytest.mark.parametrize(("results", "unresolved", "code"), [
    ({"one": ("refused", "client_certificate_required", HYBRID, "certificate_required"),
      "two": ("classical", "negotiated", "X25519", None)}, False, 3),
    ({"one": ("refused", "client_certificate_required", HYBRID, "certificate_required"),
      "two": ("inconclusive", "timeout", None, None)}, False, 2),
    ({"one": ("refused", "client_certificate_required", HYBRID, "certificate_required"),
      "two": ("hybrid", "negotiated", HYBRID, None)}, True, 2),
    ({"one": ("refused", "client_certificate_rejected", HYBRID, "unknown_ca"),
      "two": ("hybrid", "negotiated", HYBRID, None)}, False, 3),
    ({"one": ("classical", "negotiated", "X25519", None), "two": ("hybrid", "negotiated", HYBRID, None)}, False, 1),
])
def test_gate_order_inconclusive_then_refused_then_classical(tmp_path, monkeypatch, capsys, results, unresolved,
                                                             code):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "app.py").write_text(APP + ("import requests\nrequests.get(url_from_runtime())\n" if unresolved else ""))
    cfg = tmp_path / "deploy.json"
    cfg.write_text(json.dumps({"targets": [
        {"origin": "https://one.example.test", "route_roots": ["."], "client_cert": "c.pem", "client_key": "c.key"},
        {"origin": "https://two.example.test", "route_roots": ["."]}]}))
    observations = {f"https://{name}.example.test": probe.Observation(*value[:3], alert=value[3])
                    for name, value in results.items()}
    monkeypatch.setattr(workflow.probe, "check_endpoint", fake(observations))
    assert workflow.main([str(repo), "--config", str(cfg), "--no-progress", "--require-hybrid"]) == code
    report = json.loads(capsys.readouterr().out)
    refused = report["endpoint_checks"]["https://one.example.test"]
    if refused["result"] == "refused":
        assert refused["alert"] == results["one"][3]
    assert workflow.main([str(repo), "--config", str(cfg), "--no-progress"]) == 0
    capsys.readouterr()


def test_gate_outcomes_with_refused():
    base = {"diagnostics": [], "unresolved_findings": 0}
    for results, code in [(["refused"], 3), (["refused", "classical"], 3), (["refused", "inconclusive"], 2),
                          (["refused", "hybrid"], 3)]:
        checks = {f"https://{index}": {"result": result} for index, result in enumerate(results)}
        assert workflow.gate({**base, "endpoint_checks": checks}) == code
    assert workflow.gate({**base, "unresolved_findings": 1, "endpoint_checks": {"https://a": {"result": "refused"}}}) == 2


def test_credentials_are_passed_only_to_their_target(tmp_path, monkeypatch, capsys):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "app.py").write_text(APP)
    conf = tmp_path / "conf"
    conf.mkdir()
    cfg = conf / "deploy.json"
    cfg.write_text(json.dumps({"targets": [
        {"origin": "https://one.example.test", "route_roots": ["."], "client_cert": "certs/c.pem",
         "client_key": "../keys/c.key", "client_key_passphrase_env": "PASS"},
        {"origin": "https://two.example.test", "route_roots": ["."]}]}))
    calls = {}

    def check(host, port, ca_file, timeout, **kwargs):
        calls[host] = kwargs
        return "hybrid", "negotiated", HYBRID

    monkeypatch.setattr(workflow.probe, "check_endpoint", check)
    monkeypatch.chdir(repo)
    assert workflow.main([str(repo), "--config", "../conf/deploy.json", "--no-progress"]) == 0
    capsys.readouterr()
    base = conf.resolve()
    assert calls == {
        "one.example.test": {"credentials": client_auth.Credentials(
            str(base / "certs" / "c.pem"), str(base / ".." / "keys" / "c.key"), "PASS")},
        "two.example.test": {},
    }


@pytest.mark.parametrize(("fields", "message"), [
    ({"client_cert": "c.pem"}, "client_cert and client_key are required together"),
    ({"client_key": "c.key"}, "client_cert and client_key are required together"),
    ({"client_key_passphrase_env": "PASS"}, "client_key_passphrase_env needs client_cert and client_key"),
    ({"client_cert": "c.pem", "client_key": "c.key", "client_key_passphrase_env": "1PASS"},
     "client_key_passphrase_env must name an environment variable"),
    ({"client_cert": "c.pem", "client_key": "c.key", "client_key_passphrase_env": "PASS=x"},
     "client_key_passphrase_env must name an environment variable"),
    ({"client_cert": "", "client_key": "c.key"}, "client_cert must be a non-empty string"),
    ({"client_cert": "c.pem", "client_key": "c\0.key"}, "client_key must be a non-empty string"),
    ({"client_cert": None, "client_key": "c.key"}, "client_cert must be a non-empty string"),
    ({"client_cert": ["c.pem"], "client_key": "c.key"}, "client_cert must be a non-empty string"),
    ({"client_cert": "c.pem", "client_key": 1}, "client_key must be a non-empty string"),
    ({"client_cert": "c.pem", "client_key": "c.key", "client_key_passphrase_env": None},
     "client_key_passphrase_env must be a non-empty string"),
    ({"client_cert": "c.pem", "client_key": "c.key", "client_key_passphrase": "secret"},
     "unknown target configuration field"),
])
def test_invalid_client_certificate_settings(tmp_path, fields, message):
    cfg = tmp_path / "deploy.json"
    cfg.write_text(json.dumps({"targets": [{"origin": "https://one.example.test", **fields}]}))
    with pytest.raises(ValueError) as exc:
        workflow.load_targets(cfg)
    assert str(exc.value) == message
    assert "secret" not in str(exc.value)


def test_absolute_paths_are_kept(tmp_path):
    cfg = tmp_path / "deploy.json"
    cert, key = tmp_path / "abs" / "c.pem", tmp_path / "abs" / "c.key"
    cfg.write_text(json.dumps({"targets": [{"origin": "https://one.example.test", "client_cert": str(cert),
                                            "client_key": str(key)}]}))
    *_, credentials = workflow.load_targets(cfg)["https://one.example.test"]
    assert credentials == client_auth.Credentials(str(cert), str(key), None)


@requires_runtime
@pytest.mark.parametrize("stage", ["after-load-failure", "after-handshake", "in-verdict", "rendering"])
def test_crash_traceback_carries_no_key_or_passphrase(tmp_path, pki, monkeypatch, capsys, stage):
    # An unexpected error prints a traceback and exits 2. Its frames and messages must not carry
    # key material or the passphrase, whichever stage fails.
    def boom(*args, **kwargs):
        raise RuntimeError("forced failure")

    if stage == "after-load-failure":
        # A loading error whose text holds secrets, then a crash while classifying it: the traceback
        # must not chain the loading error in as its context.
        original = ssl.SSLContext.load_cert_chain

        def leaky(self, certfile, keyfile=None, password=None):
            if certfile != pki["client.pem"]:
                return original(self, certfile, keyfile, password)  # The test server's own chain.
            raise ssl.SSLError(1, f"{pki.passphrase} {pki.key_marker}")

        calls = []

        def readable(path):
            calls.append(path)
            return True if len(calls) <= 2 else boom()

        monkeypatch.setattr(ssl.SSLContext, "load_cert_chain", leaky)
        monkeypatch.setattr(client_auth, "_readable", readable)
    elif stage == "after-handshake":
        monkeypatch.setattr(probe, "classify_group", boom)
    elif stage == "in-verdict":
        monkeypatch.setattr(client_auth, "verdict", boom)
    else:
        monkeypatch.setattr(sarif, "to_sarif", boom)
    monkeypatch.setenv(VARIABLE, pki.passphrase)
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "app.py").write_text(APP)
    cfg = pki.directory / f"deploy-{tmp_path.name}.json"
    with Server(pki, "tls") as server:
        cfg.write_text(json.dumps({"targets": [target(server.url, "client.pem", "encrypted.key", "right")]}))
        before = snapshot(tmp_path)
        code = workflow.main([str(repo), "--config", str(cfg), "--ca-file", pki["ca.pem"], "--no-progress",
                              "--format", "sarif", "--require-hybrid"])
    captured = capsys.readouterr()
    assert code == 2
    assert "Traceback" in captured.err and "forced failure" in captured.err
    pki.assert_absent(captured.out, captured.err, *written(before, tmp_path))


class Screen(io.StringIO):
    def isatty(self):
        return True


def test_progress_summary_counts_refused(tmp_path, monkeypatch, capsys):
    screen = Screen()
    monkeypatch.setattr(sys, "stderr", screen)
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setenv("TERM", "xterm")
    monkeypatch.setenv("NO_COLOR", "1")
    (tmp_path / "app.py").write_text(APP)
    cfg = tmp_path / "deploy.json"
    cfg.write_text('{"targets":[{"origin":"https://example.test","route_roots":["."]}]}')
    monkeypatch.setattr(workflow.probe, "check_endpoint",
                        lambda *args: probe.Observation("refused", "client_certificate_required", HYBRID,
                                                        alert="certificate_required"))
    assert workflow.main([str(tmp_path), "--config", str(cfg), "--require-hybrid"]) == 3
    capsys.readouterr()
    assert "0 inconclusive | 1 refused | 0 unresolved findings" in screen.getvalue()
