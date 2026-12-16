"""MCP check_https with client certificates routed through the registry allow-list."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import select
import socket
import subprocess
import sys

import pytest

from pytest_pqtls.discovery import mcp
from mtls_support import HYBRID, PKI, Server, requires_runtime, snapshot, written
from test_mcp import _Client, _content

pytestmark = pytest.mark.skipif(not mcp._SAFE_OPEN, reason="requires descriptor-relative no-follow opens")
SOURCE = str(Path(mcp.__file__).resolve().parents[2])
VARIABLE = "PQTLS_TEST_PASSPHRASE"
FAILURE = b"mcp: local startup or transport failure\n"
# The key reaches OpenSSL as a descriptor path; Python must never read it as bytes.
GUARDED = """
import sys
from pytest_pqtls.discovery import mcp

read = mcp._read

def guarded(anchor, parts, limit):
    if parts[-1].endswith(".key") or parts[-1] == "combined.pem":
        raise AssertionError("the MCP server read a private key into Python")
    return read(anchor, parts, limit)

mcp._read = guarded
raise SystemExit(mcp.main(sys.argv[1:]))
"""
NO_DESCRIPTOR_PATHS = """
import sys
from pytest_pqtls.discovery import mcp

mcp._descriptor_path = lambda fd, opened: None
raise SystemExit(mcp.main(sys.argv[1:]))
"""


@pytest.fixture
def root(tmp_path):
    root = tmp_path.resolve() / "fixture"
    root.mkdir()
    return root


@pytest.fixture
def pki(root):
    return PKI(root / "ca")


def registry(root, targets):
    data = {"schema_version": 1, "sources": {}, "evidence": {}, "evidence_root": "evidence", "targets": targets,
            "ca_root": "ca"}
    path = root / "registry.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def entry(port, cert=None, key=None, passphrase=None, ca="ca.pem"):
    value = {"host": "127.0.0.1", "port": port, "ca_file": ca}
    if cert is not None:
        value.update(client_cert=cert, client_key=key)
    if passphrase is not None:
        value["client_key_passphrase_env"] = VARIABLE
    return value


@contextmanager
def serve(root, pki, path, env, *, script=GUARDED, code=0, stderr=b"", source_root=None):
    """The MCP server as an owned subprocess, with a scratch TMPDIR that must be empty afterwards."""
    scratch = root.parent / "scratch"
    scratch.mkdir(exist_ok=True)
    before = snapshot(root.parent)
    base = {key: value for key, value in os.environ.items() if key not in (VARIABLE, "SSLKEYLOGFILE")}
    process_env = {**base, "PYTHONPATH": SOURCE, "PYTHONDONTWRITEBYTECODE": "1", "TMPDIR": str(scratch), **env}
    with subprocess.Popen([sys.executable, "-c", script, "--registry", str(path), "--source-root",
                           str(source_root or root), "--fixture-root", str(root)], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, env=process_env) as process:
        client = _Client(process)
        client.replies = []
        request = client.request

        def recorded(method, **params):
            reply = request(method, **params)
            client.replies.append(json.dumps(reply))
            return reply

        client.request = recorded
        try:
            yield client
            process.stdin.close()
            assert process.wait(timeout=10) == code
            error = process.stderr.read()
            assert error == stderr
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=10)
    pki.assert_absent(error, *client.replies, *written(before, root.parent))
    assert not list(scratch.iterdir()), "a temporary file outlived the call"


def environment(pki, passphrase):
    if passphrase in (None, "unset"):
        return {}
    return {VARIABLE: pki.passphrase if passphrase == "right" else passphrase}


CASES = [
    pytest.param("tls", ("client.pem", "client.key"),
                 {"status": "observed", "result": "hybrid", "reason": "negotiated", "group": HYBRID,
                  "client_certificate": "presented"}, id="valid"),
    pytest.param("tls", ("combined.pem", "combined.pem"),
                 {"status": "observed", "result": "hybrid", "reason": "negotiated", "group": HYBRID,
                  "client_certificate": "presented"}, id="combined-pem"),
    pytest.param("tls", ("client.pem", "encrypted.key", "right"),
                 {"status": "observed", "result": "hybrid", "reason": "negotiated", "group": HYBRID,
                  "client_certificate": "presented"}, id="encrypted-right-passphrase"),
    pytest.param("tls", (), {"status": "observed", "result": "refused", "reason": "client_certificate_required",
                             "group": HYBRID, "alert": "certificate_required"}, id="none"),
    pytest.param("tls", ("expired.pem", "expired.key"),
                 {"status": "observed", "result": "refused", "reason": "client_certificate_rejected",
                  "group": HYBRID, "alert": "certificate_expired"}, id="expired"),
    pytest.param("tls", ("stranger.pem", "stranger.key"),
                 {"status": "observed", "result": "refused", "reason": "client_certificate_rejected",
                  "group": HYBRID, "alert": "unknown_ca"}, id="untrusted"),
    pytest.param("none", ("client.pem", "client.key"),
                 {"status": "observed", "result": "hybrid", "reason": "negotiated", "group": HYBRID,
                  "client_certificate": "not_sent"}, id="not-asked"),
    pytest.param("http", (), {"status": "observed", "result": "hybrid", "reason": "negotiated", "group": HYBRID},
                 id="http-refusal-none"),
    pytest.param("http", ("client.pem", "client.key"),
                 {"status": "observed", "result": "hybrid", "reason": "negotiated", "group": HYBRID,
                  "client_certificate": "presented"}, id="http-refusal-valid"),
]


@requires_runtime
@pytest.mark.parametrize(("mode", "setting", "expected"), CASES)
def test_check_https_with_client_certificate(root, pki, mode, setting, expected):
    cert, key, passphrase = (*setting, None, None, None)[:3]
    with Server(pki, mode) as server:
        path = registry(root, {"api": entry(server.port, cert, key, passphrase)})
        with serve(root, pki, path, environment(pki, passphrase)) as client:
            client.ready()
            assert _content(client.call("check_https", "api")) == expected
        record, = server.seen()
    assert record.get("certificate", False) == (expected.get("client_certificate") == "presented")


LOCAL = [
    pytest.param(("client.pem", "stranger.key"), "client_key_mismatch", id="key-does-not-match"),
    pytest.param(("client.pem", "encrypted.key"), "client_key_encrypted", id="encrypted-no-variable"),
    pytest.param(("client.pem", "encrypted.key", "unset"), "client_key_passphrase_unset",
                 id="encrypted-unset-variable"),
    pytest.param(("client.pem", "encrypted.key", "wrong passphrase"), "client_key_passphrase_rejected",
                 id="encrypted-wrong-passphrase"),
    pytest.param(("client.pem", "notakey.key"), "client_credentials_invalid", id="not-a-key"),
    pytest.param(("client.key", "client.key"), "client_credentials_invalid", id="key-as-certificate"),
]


@requires_runtime
@pytest.mark.parametrize(("setting", "reason"), LOCAL)
def test_local_credential_problem_is_inconclusive_without_connecting(root, pki, setting, reason):
    cert, key, passphrase = (*setting, None)[:3]
    with Server(pki, "tls") as server:
        path = registry(root, {"api": entry(server.port, cert, key, passphrase)})
        with serve(root, pki, path, environment(pki, passphrase)) as client:
            client.ready()
            assert _content(client.call("check_https", "api")) == {
                "status": "inconclusive", "result": "inconclusive", "reason": reason, "group": None}
        assert server.seen(timeout=0.3) == []


@pytest.mark.parametrize(("change", "reason"), [
    ("missing", "local_input_unavailable"),
    ("symlink", "unsafe_local_input"),
    ("hardlink", "unsafe_local_input"),
    ("directory", "unsafe_local_input"),
    ("oversized", "input_limit"),
])
@pytest.mark.parametrize("which", ["client_cert", "client_key"])
def test_unsafe_client_file_is_an_error_without_connecting(root, pki, change, reason, which):
    ca = root / "ca"
    name = "subject.pem" if which == "client_cert" else "subject.key"
    source = ca / ("client.pem" if which == "client_cert" else "client.key")
    if change == "symlink":
        (ca / name).symlink_to(source)
    elif change == "hardlink":
        os.link(source, ca / name)
    elif change == "directory":
        (ca / name).mkdir()
    elif change == "oversized":
        (ca / name).write_bytes(source.read_bytes() + b"\n" * (64 * 1024))
    files = {"client_cert": "client.pem", "client_key": "client.key", which: name}
    with socket.socket() as listener:  # Any Python: the check stops before TLS.
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        path = registry(root, {"api": entry(listener.getsockname()[1], files["client_cert"], files["client_key"])})
        with serve(root, pki, path, {}) as client:
            client.ready()
            assert _content(client.call("check_https", "api"), error=True) == {"status": "error", "reason": reason}
        assert not select.select([listener], [], [], 0)[0]


@requires_runtime
def test_no_descriptor_path_is_unsupported_not_a_copy(root, pki):
    with Server(pki, "tls") as server:
        path = registry(root, {"api": entry(server.port, "client.pem", "client.key")})
        with serve(root, pki, path, {}, script=NO_DESCRIPTOR_PATHS) as client:
            client.ready()
            assert _content(client.call("check_https", "api")) == {
                "status": "inconclusive", "result": "inconclusive", "reason": "unsupported_runtime", "group": None}
        assert server.seen(timeout=0.3) == []


@requires_runtime
def test_key_logging_is_refused_before_the_key_is_opened(root, pki):
    with Server(pki, "tls") as server:
        path = registry(root, {"api": entry(server.port, "client.pem", "missing.key")})
        with serve(root, pki, path, {"SSLKEYLOGFILE": str(root / "keys.log")}) as client:
            client.ready()
            assert _content(client.call("check_https", "api"), error=True) == {
                "status": "error", "reason": "tls_key_logging_enabled"}
        assert server.seen(timeout=0.3) == []
    assert not (root / "keys.log").exists()


@pytest.mark.parametrize("override", [
    {"client_cert": "client.pem"},
    {"client_key": "client.key"},
    {"client_key_passphrase_env": VARIABLE},
    {"client_cert": "client.pem", "client_key": "client.key", "client_key_passphrase_env": "1BAD"},
    {"client_cert": "client.pem", "client_key": "client.key", "client_key_passphrase_env": ""},
    {"client_cert": "client.pem", "client_key": "../client.key"},
    {"client_cert": "/etc/client.pem", "client_key": "client.key"},
    {"client_cert": "client.pem", "client_key": "sub/./client.key"},
    {"client_cert": "client.pem", "client_key": None},
    {"client_cert": ["client.pem"], "client_key": "client.key"},
    {"client_cert": "client.pem", "client_key": "ca.pem"},
    {"client_cert": "client.pem", "client_key": "client.key", "client_key_passphrase": "secret"},
])
def test_registry_rejects_invalid_client_settings(root, pki, override):
    path = registry(root, {"api": {**entry(8443), **override}})
    with serve(root, pki, path, {}, code=2, stderr=FAILURE):
        pass


def test_registry_rejects_a_key_that_another_entry_reads_as_a_ca(root, pki):
    # A configured CA file is read into Python; a private key must never be one.
    path = registry(root, {"api": entry(8443, "client.pem", "client.key"),
                           "other": entry(8444, ca="client.key")})
    with serve(root, pki, path, {}, code=2, stderr=FAILURE):
        pass


def test_registry_rejects_a_key_that_is_configured_evidence(root, pki):
    data = {"schema_version": 1, "sources": {}, "evidence_root": "ca", "ca_root": "ca",
            "evidence": {"saved": {"path": "client.key", "type": "source_inventory", "sha256": "0" * 64}},
            "targets": {"api": entry(8443, "client.pem", "client.key")}}
    path = root / "registry.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with serve(root, pki, path, {}, code=2, stderr=FAILURE):
        pass


@pytest.mark.parametrize(("targets", "evidence"), [
    # A key and a CA file whose names differ only in case: one file where names ignore case.
    pytest.param({"api": entry(8443, "client.pem", "Client.KEY"), "other": entry(8444, ca="client.key")}, None,
                 id="key-is-another-ca-other-case"),
    pytest.param({"api": entry(8443, "client.pem", "client.key", ca="CLIENT.key")}, None, id="key-is-own-ca-other-case"),
    pytest.param({"api": entry(8443, "ca.pem", "client.key")}, None, id="certificate-is-own-ca"),
    pytest.param({"api": entry(8443, "combined.pem", "combined.pem"), "other": entry(8444, ca="Combined.pem")}, None,
                 id="combined-pem-is-another-ca"),
    pytest.param({"api": entry(8443, "client.pem", "client.key")}, "client.pem", id="certificate-is-evidence"),
    pytest.param({"api": entry(8443, "client.pem", "client.key")}, "Client.Key", id="key-is-evidence-other-case"),
])
def test_registry_rejects_a_client_file_that_is_read_as_a_ca_or_evidence(root, pki, targets, evidence):
    data = {"schema_version": 1, "sources": {}, "evidence_root": "ca", "ca_root": "ca", "targets": targets,
            "evidence": {} if evidence is None else {
                "saved": {"path": evidence, "type": "source_inventory", "sha256": "0" * 64}}}
    path = root / "registry.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with serve(root, pki, path, {}, code=2, stderr=FAILURE):
        pass


def sources_registry(root, key, cert="client.pem", source_dir="ca"):
    data = {"schema_version": 1, "evidence": {}, "evidence_root": "evidence", "ca_root": "ca",
            "sources": {"app": {"root": source_dir, "files": {"client_key.py": "0" * 64, "client_cert.py": "0" * 64}}},
            "targets": {"api": entry(8443, cert, key)}}
    path = root / "registry.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


@pytest.mark.parametrize(("key", "cert"), [
    ("client_key.py", "client.pem"), ("CLIENT_KEY.py", "client.pem"), ("client.key", "client_cert.py"),
])
def test_registry_rejects_a_client_file_that_is_a_pinned_source_file(root, pki, key, cert):
    # inventory_source reads and copies its files; a client certificate or key is never one of them.
    path = sources_registry(root, key, cert)
    with serve(root, pki, path, {}, code=2, stderr=FAILURE):
        pass


def test_registry_compares_source_files_across_nested_roots(root, pki):
    # The source root is the fixture root's parent, so source "fixture/ca/client_key.py" is the key.
    path = sources_registry(root, "client_key.py", source_dir="fixture/ca")
    with serve(root, pki, path, {}, code=2, stderr=FAILURE, source_root=root.parent):
        pass


def test_registry_accepts_a_same_named_source_file_under_another_root(root, pki, tmp_path):
    other = tmp_path / "elsewhere"
    other.mkdir()
    path = sources_registry(root, "client_key.py")
    with serve(root, pki, path, {}, source_root=other) as client:
        client.ready()
