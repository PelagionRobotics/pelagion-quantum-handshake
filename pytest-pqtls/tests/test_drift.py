import errno
import hashlib
import json
import os
import socket
import ssl
import subprocess
from types import SimpleNamespace

import pytest

from pytest_pqtls import client_auth, drift


@pytest.mark.parametrize("data", [{}, [], {"version": True}, {"sha256": "nope"}])
def test_bad_baseline_is_inconclusive_and_exported(tmp_path, data, capsys):
    path = tmp_path / "approved.json"
    path.write_text(json.dumps(data))
    metrics = tmp_path / "d.prom"
    code = drift.main(["check", "--config", "nginx.conf", "--baseline", str(path),
                       "--metrics-file", str(metrics), "--service", "api", "--environment", "ci"])
    assert code == 2
    assert json.loads(capsys.readouterr().out)["runtime"]["status"] == "inconclusive"
    assert 'dimension="disk",result="inconclusive"} 1' in metrics.read_text()


def test_invalid_dump_is_never_an_approved_baseline(monkeypatch, capsys):
    monkeypatch.setattr(drift.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess([], 1, b"secret", b"secret"))
    with pytest.raises(SystemExit) as exc:
        drift.main(["baseline", "--policy", "require-hybrid", "--origin", "https://example.test", "--config", "nginx.conf"])
    assert exc.value.code == 2
    result = capsys.readouterr()
    assert result.out == "" and "secret" not in result.err


@pytest.mark.parametrize("origin", ["http://example.test", "https://user@host", "https://host/path",
                                    "https://host:0", "https://host?key=value"])
def test_origin_must_be_https_without_credentials_or_path(origin):
    with pytest.raises(ValueError):
        drift.target(origin)


def test_confirmed_drift_takes_priority_over_unknown():
    assert drift.aggregate(["inconclusive", "drift"]) == "drift"
    assert drift.aggregate(["match", "inconclusive"]) == "inconclusive"


_ACCEPT_HYBRID = {"outcome": "accepted", "group": drift.HYBRID, "version": "TLSv1.3"}
_ACCEPT_CLASSICAL = {"outcome": "accepted", "group": "X25519", "version": "TLSv1.3"}
_ACCEPT_TLS12 = {"outcome": "accepted", "group": "X25519", "version": "TLSv1.2"}
_REJECT = {"outcome": "rejected", "reason": "SSLV3_ALERT_HANDSHAKE_FAILURE"}
_UNKNOWN = {"outcome": "unknown", "reason": "tls_error"}
# The handshake completed, and the connection ended before the server's verdict on this client.
_CLOSED_HYBRID = dict(_ACCEPT_HYBRID, outcome="unknown", reason="closed_after_handshake")
_CLOSED_CLASSICAL = dict(_ACCEPT_CLASSICAL, outcome="unknown", reason="closed_after_handshake")
_CLOSED_TLS12 = dict(_ACCEPT_TLS12, outcome="unknown", reason="closed_after_handshake")
_REFUSED_HYBRID = dict(_ACCEPT_HYBRID, outcome="refused", reason="client_certificate_required",
                       alert="certificate_required")


@pytest.mark.parametrize("policy,hybrid,classical,tls12,want", [
    ("require-hybrid", _ACCEPT_HYBRID, _REJECT, _REJECT, "match"),
    ("require-hybrid", _ACCEPT_HYBRID, _ACCEPT_CLASSICAL, _REJECT, "drift"),
    ("require-hybrid", _ACCEPT_HYBRID, _REJECT, _ACCEPT_TLS12, "drift"),
    ("require-hybrid", _ACCEPT_CLASSICAL, _REJECT, _REJECT, "drift"),
    ("require-hybrid", _UNKNOWN, _REJECT, _REJECT, "inconclusive"),
    ("require-hybrid", _REJECT, _REJECT, _REJECT, "inconclusive"),
    ("require-hybrid", _ACCEPT_HYBRID, _UNKNOWN, _REJECT, "inconclusive"),
    ("prefer-hybrid", _ACCEPT_HYBRID, _ACCEPT_CLASSICAL, None, "match"),
    ("prefer-hybrid", _ACCEPT_HYBRID, _REJECT, None, "drift"),
    ("prefer-hybrid", _ACCEPT_CLASSICAL, _ACCEPT_CLASSICAL, None, "drift"),
    ("prefer-hybrid", _UNKNOWN, _REJECT, None, "inconclusive"),
    ("prefer-hybrid", dict(_ACCEPT_HYBRID, group=None), _ACCEPT_CLASSICAL, None, "inconclusive"),
    # A closed offer is judged by the group it shows: drift when the policy forbids it, never a match.
    ("require-hybrid", _ACCEPT_HYBRID, _CLOSED_CLASSICAL, _REJECT, "drift"),
    ("require-hybrid", _ACCEPT_HYBRID, _REJECT, _CLOSED_TLS12, "drift"),
    ("require-hybrid", _CLOSED_CLASSICAL, _REJECT, _REJECT, "drift"),
    ("require-hybrid", _CLOSED_HYBRID, _REJECT, _REJECT, "inconclusive"),
    ("require-hybrid", _ACCEPT_HYBRID, dict(_CLOSED_CLASSICAL, group=None), _REJECT, "inconclusive"),
    ("prefer-hybrid", _CLOSED_CLASSICAL, _ACCEPT_CLASSICAL, None, "drift"),
    ("prefer-hybrid", _CLOSED_HYBRID, _ACCEPT_CLASSICAL, None, "inconclusive"),
    ("prefer-hybrid", _ACCEPT_HYBRID, _CLOSED_CLASSICAL, None, "inconclusive"),
    ("prefer-hybrid", _ACCEPT_HYBRID, _UNKNOWN, None, "inconclusive"),
])
def test_runtime_verdict_table(monkeypatch, policy, hybrid, classical, tls12, want):
    # The DRIFT.md runtime table, without NGINX: one result per offer.
    result, offers = runtime_result(monkeypatch, policy, hybrid, classical, tls12)
    assert result["status"] == want, result
    assert len(offers) == (3 if policy == "require-hybrid" else 2)


@pytest.mark.parametrize(("hybrid", "classical", "status", "named"), [
    pytest.param(_ACCEPT_HYBRID, _ACCEPT_CLASSICAL, "drift", {}, id="drift"),
    pytest.param(_ACCEPT_HYBRID, _CLOSED_CLASSICAL, "drift", {"reason": "closed_after_handshake"}, id="closed"),
    pytest.param(_CLOSED_HYBRID, _ACCEPT_CLASSICAL, "drift", {"reason": "closed_after_handshake"},
                 id="closed-beside-the-offer-that-drifted"),
    pytest.param(_REFUSED_HYBRID, _ACCEPT_CLASSICAL, "drift", {"refusal": "client_certificate_required"},
                 id="refused"),
    pytest.param(_REFUSED_HYBRID, _CLOSED_CLASSICAL, "drift",
                 {"refusal": "client_certificate_required", "reason": "closed_after_handshake"}, id="both"),
    # An offer that never completed its handshake is not named beside drift: it has its own line.
    pytest.param(_UNKNOWN, _ACCEPT_CLASSICAL, "drift", {}, id="unknown-without-a-group"),
    pytest.param(_REFUSED_HYBRID, _REJECT, "inconclusive", {"reason": "client_certificate_required"},
                 id="refused-nothing-forbidden"),
    pytest.param(_CLOSED_HYBRID, _REJECT, "inconclusive", {}, id="closed-nothing-forbidden"),
])
def test_drift_names_what_kept_the_server_from_a_verdict(monkeypatch, hybrid, classical, status, named):
    result, _ = runtime_result(monkeypatch, "require-hybrid", hybrid, classical, _REJECT)
    assert {key: value for key, value in result.items() if key not in ("peer", "probes")} == {
        "status": status, **named}


def runtime_result(monkeypatch, policy, hybrid, classical, tls12):
    """endpoint_result() for these answers to its offers, and the offers it made."""
    monkeypatch.setattr(ssl, "SSLSocket", SimpleNamespace(group=True))
    monkeypatch.setattr(ssl, "SSLContext", SimpleNamespace(set_groups=True))
    offers = []

    def handshake(host, peer, port, ca, timeout, groups, version):
        offers.append((groups, version))
        if version == ssl.TLSVersion.TLSv1_2:
            return dict(tls12)
        return dict(hybrid if groups.startswith("*") else classical)

    monkeypatch.setattr(drift, "handshake", handshake)
    args = SimpleNamespace(connect_ip="127.0.0.1", timeout=1, ca_file=None, retry_policy={"retries": 0})
    return drift.endpoint_result({"origin": "https://example.test", "policy": policy}, args), offers


def nginx_dump(*paths):
    return b"".join(b"# configuration file " + os.fsencode(path) + b":\n" + path.read_bytes() + b"\n"
                    for path in paths)


@pytest.fixture
def drift_check(tmp_path, monkeypatch):
    root = tmp_path / "conf"
    inputs = {
        "main": root / "site main.cfg",
        "nested": root / "nested" / "entry.conf",
        "glob": root / "policies" / "active-policy.conf",
        "baseline": tmp_path / "approved.json",
        "ca": tmp_path / "trust.pem",
        "retry": tmp_path / "retry.json",
        "nginx": tmp_path / "bin" / "nginx",
    }
    for path in inputs.values():
        path.parent.mkdir(parents=True, exist_ok=True)
    inputs["main"].write_bytes(b"# private-dump-sentinel\ninclude nested/entry.conf;\nevents {}\n")
    # Even from a nested include, the pattern is relative to the main's directory.
    inputs["nested"].write_bytes(b"include policies/*.conf;\n")
    inputs["glob"].write_bytes(b"# active policy without a final newline")
    inputs["ca"].write_bytes(b"private trust fixture\n")
    inputs["retry"].write_bytes(b"{}\n")
    inputs["nginx"].write_bytes(b"executable fixture\n")
    dump = nginx_dump(*(inputs[key] for key in ("main", "nested", "glob")))
    inputs["baseline"].write_text(json.dumps({
        "version": 1, "origin": "https://example.test", "policy": "require-hybrid",
        "sha256": hashlib.sha256(dump).hexdigest(),
    }))
    process = subprocess.CompletedProcess([], 0, dump, b"private-stderr-sentinel\n")
    prefix = tmp_path / "prefix"
    prefix.mkdir()

    def run(command, **kwargs):
        assert command == ["nginx", "-T", "-e", "stderr", "-c", str(inputs["main"]), "-p", str(prefix)]
        assert kwargs["capture_output"]
        return process

    monkeypatch.setattr(drift.subprocess, "run", run)
    monkeypatch.setattr(drift.shutil, "which", lambda name: str(inputs["nginx"]) if name == "nginx" else None)
    monkeypatch.setattr(drift, "endpoint_result", lambda *args: {"status": "match"})
    command = ["check", "--config", str(inputs["main"]), "--prefix", str(prefix),
               "--baseline", str(inputs["baseline"]), "--ca-file", str(inputs["ca"]),
               "--retry-config", str(inputs["retry"]), "--service", "api", "--environment", "ci"]
    return inputs, command, process


def run_drift_check(command, path, capsys):
    code = drift.main([*command, "--metrics-file", str(path)])
    output = capsys.readouterr()
    assert "private-dump-sentinel" not in output.out + output.err
    assert "private-stderr-sentinel" not in output.out + output.err
    return code, json.loads(output.out), [json.loads(line) for line in output.err.splitlines()]


@pytest.mark.parametrize(("key", "alias"), [
    ("main", "alternate"), ("baseline", "direct"), ("ca", "symlink"), ("retry", "direct"),
    ("nginx", "hardlink"), ("nested", "direct"), ("glob", "hardlink"),
])
def test_metrics_refuses_input_aliases(drift_check, tmp_path, capsys, key, alias):
    inputs, command, _ = drift_check
    source = inputs[key]
    original = source.read_bytes()
    dest = source
    if alias == "alternate":
        dest = source.parent / "nested" / ".." / source.name
    elif alias == "symlink":
        dest = tmp_path / "alias.prom"
        dest.symlink_to(source)
    elif alias == "hardlink":
        dest = tmp_path / "alias.prom"
        os.link(source, dest)
    code, findings, diagnostics = run_drift_check(command, dest, capsys)
    assert (code, findings["status"]) == (2, "match")
    assert diagnostics[-1]["code"] == "metrics_write_failed"
    assert diagnostics[-1]["errno"] == errno.EPERM
    assert dest.samefile(source)
    assert source.read_bytes() == original


@pytest.mark.parametrize("location", ["sibling", "textfile_collector"])
def test_metrics_refreshes_separate_output(drift_check, tmp_path, capsys, location):
    inputs, command, _ = drift_check
    dest = (inputs["main"].with_suffix(".prom") if location == "sibling"
            else tmp_path / "node_exporter" / "textfile_collector" / "drift.prom")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(b"previous snapshot\n")
    code, findings, diagnostics = run_drift_check(command, dest, capsys)
    assert (code, findings["status"], diagnostics) == (0, "match", [])
    assert 'dimension="disk",result="match"} 1' in dest.read_text()


@pytest.mark.parametrize("inventory", ["failed", "wrong-main", "malformed", "missing", "header-comment"])
def test_uncertain_inventory_only_creates(drift_check, tmp_path, capsys, inventory):
    inputs, command, process = drift_check
    if inventory == "failed":
        process.returncode = 1
    elif inventory == "wrong-main":
        process.stdout = nginx_dump(inputs["nested"], inputs["main"], inputs["glob"])
    elif inventory == "malformed":
        process.stdout += b"# configuration file /missing-colon\n"
    elif inventory == "missing":
        process.stdout += b"# configuration file " + os.fsencode(tmp_path / "missing.conf") + b":\n\n"
    else:
        decoy = tmp_path / "decoy.conf"
        decoy.write_bytes(b"# not loaded\n")
        main = inputs["main"]
        main.write_bytes(main.read_bytes() + b"# configuration file " + os.fsencode(decoy) + b":\n")
        process.stdout = nginx_dump(main, inputs["nested"], inputs["glob"])
    dest = tmp_path / "previous.prom"
    dest.write_bytes(b"previous snapshot\n")
    code, findings, diagnostics = run_drift_check(command, dest, capsys)
    assert code == 2 and diagnostics[-1]["code"] == "metrics_write_failed"
    assert diagnostics[-1]["errno"] == errno.EEXIST
    assert dest.read_bytes() == b"previous snapshot\n"
    fresh = tmp_path / "fresh.prom"
    code, fresh_findings, diagnostics = run_drift_check(command, fresh, capsys)
    assert fresh_findings == findings and diagnostics == []
    assert code == (2 if inventory == "failed" else 1)
    assert f'dimension="disk",result="{findings["disk"]["status"]}"}} 1' in fresh.read_text()


def test_multiline_dump_path_preserves_include_through_directory_alias(drift_check, tmp_path, capsys):
    inputs, command, process = drift_check
    apparent = inputs["glob"]
    directory = apparent.with_name(apparent.name + ":\nloaded")
    directory.mkdir()
    include = directory / "policy.conf"
    original = b"# real included configuration"
    include.write_bytes(original)
    inputs["nested"].write_bytes(b"include policies/*/policy.conf;\n")
    # A single-line parse sees a real, shorter filename whose body matches.
    apparent.write_bytes(b"loaded/policy.conf:\n" + original)
    process.stdout = nginx_dump(inputs["main"], inputs["nested"], include)
    alias = tmp_path / "ordinary"
    alias.symlink_to(directory, target_is_directory=True)

    code, findings, diagnostics = run_drift_check(command, alias / include.name, capsys)
    assert (code, findings["status"]) == (2, "drift")
    assert (diagnostics[-1]["code"], diagnostics[-1]["errno"]) == ("metrics_write_failed", errno.EEXIST)
    assert include.read_bytes() == original


def test_incomplete_inventory_still_protects_known_input(drift_check, capsys):
    inputs, command, process = drift_check
    process.returncode = 1
    dest = inputs["ca"]
    dest.unlink()
    code, findings, diagnostics = run_drift_check(command, dest, capsys)
    assert (code, findings["disk"]["status"]) == (2, "inconclusive")
    assert diagnostics[-1]["code"] == "metrics_write_failed"
    assert diagnostics[-1]["errno"] == errno.EPERM
    assert not dest.exists()


@pytest.mark.parametrize("entry", ["dangling-symlink", "concurrent-file"])
def test_create_only_preserves_destination_entry(drift_check, tmp_path, monkeypatch, capsys, entry):
    _, command, process = drift_check
    process.returncode = 1
    dest = tmp_path / "drift.prom"
    target = tmp_path / "absent"
    if entry == "dangling-symlink":
        dest.symlink_to(target)
    else:
        link = os.link

        def race(pending, path):
            assert pending.parent == dest.parent and path == dest
            assert 'dimension="disk",result="inconclusive"} 1' in pending.read_text()
            path.write_bytes(b"concurrent contents")
            return link(pending, path)

        monkeypatch.setattr(os, "link", race)
    before = set(tmp_path.iterdir())
    code, findings, diagnostics = run_drift_check(command, dest, capsys)
    assert (code, findings["disk"]["status"]) == (2, "inconclusive")
    assert diagnostics[-1]["code"] == "metrics_write_failed"
    assert diagnostics[-1]["errno"] == errno.EEXIST
    assert set(tmp_path.iterdir()) == before | {dest}
    if entry == "dangling-symlink":
        assert dest.readlink() == target and not target.exists()
    else:
        assert dest.read_bytes() == b"concurrent contents"


def test_client_certificate_on_a_runtime_without_client_sigalg_stops_before_connecting(monkeypatch):
    monkeypatch.setattr(ssl.SSLContext, "set_groups", lambda self, groups: None, raising=False)
    monkeypatch.setattr(ssl.SSLSocket, "group", lambda self: None, raising=False)
    monkeypatch.delattr(ssl.SSLSocket, "client_sigalg", raising=False)
    for name in ("create_connection", "getaddrinfo"):
        monkeypatch.setattr(socket, name, lambda *a, **k: pytest.fail("must not connect"))
    args = SimpleNamespace(credentials=client_auth.Credentials("client.pem", "client.key", None))
    assert drift.endpoint_result({"origin": "https://localhost", "policy": "require-hybrid"}, args) == {
        "status": "inconclusive", "reason": "unsupported_runtime"}
