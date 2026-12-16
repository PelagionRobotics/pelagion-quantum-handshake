import datetime
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
from urllib.parse import urlsplit

from cryptography import x509
import pytest
import trustme

from pytest_pqtls import _server
from pytest_pqtls.plugin import local_server
import mtls_support
from mtls_support import until_read


def helper_python(pytestconfig):
    return pytestconfig.getoption("--pqtls-python") or os.environ.get("PQTLS_PYTHON") or sys.executable


def write_leaf(directory, stem, ca, **validity):
    leaf = ca.issue_cert("client.test", **validity)
    leaf.cert_chain_pems[0].write_to_path(directory / f"{stem}.pem")
    leaf.private_key_pem.write_to_path(directory / f"{stem}-key.pem")
    return str(directory / f"{stem}.pem"), str(directory / f"{stem}-key.pem")


def expired(directory, ca):
    now = datetime.datetime.now(datetime.timezone.utc)
    return write_leaf(directory, "expired", ca, not_before=now - datetime.timedelta(days=30),
                      not_after=now - datetime.timedelta(days=1))


def connect(server, credentials):
    target = urlsplit(server.url)
    context = ssl.create_default_context(cafile=server.ca_file)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    if credentials:
        context.load_cert_chain(*credentials)
    raw = socket.create_connection((target.hostname, target.port), timeout=5)
    return context.wrap_socket(raw, server_hostname=target.hostname)


def get(server, credentials):
    with connect(server, credentials) as tls:
        tls.sendall(b"GET / HTTP/1.0\r\nHost: 127.0.0.1\r\n\r\n")
        response = b""
        while block := tls.recv(4096):
            response += block
    return response.split(b"\r\n", 1)[0], response.rsplit(b"\r\n\r\n", 1)[1]


LOST = "the connection was reset before the alert was read"


def alert_read(server, credentials):
    """Complete the client side of the handshake, send nothing, return the server's alert.

    On Windows a reset that follows the alert can discard it before this client reads it. That is LOST."""
    with connect(server, credentials) as tls:
        try:
            tls.recv(1)
        except ssl.SSLError as exc:
            return exc.reason
        except ConnectionError:
            if sys.platform != "win32":
                raise
            return LOST
    pytest.fail("the server did not refuse the client")


def refusal(server, credentials):
    """The alert the server refused this client with, and the handshakes it took to read it.

    Asked for as until_read() says: an alert that no handshake read comes back as LOST, and the calling
    test fails on it. The server counts every one of these handshakes as refused."""
    return until_read(lambda: alert_read(server, credentials), lambda seen: seen == LOST)


@pytest.mark.parametrize(("withheld", "seen", "handshakes"), [
    pytest.param(0, "TLSV13_ALERT_CERTIFICATE_REQUIRED", 1, id="read-at-once"),
    pytest.param(2, "TLSV13_ALERT_CERTIFICATE_REQUIRED", 3, id="lost-twice-then-read"),
    pytest.param(5, LOST, 5, id="never-read"),
])
@pytest.mark.hybrid_runtime
def test_every_handshake_made_to_read_one_refusal_is_counted(pq_mtls_server, monkeypatch, withheld, seen, handshakes):
    # Windows can need several handshakes to read one alert. The server refuses each of them, so the
    # count in the assertion's message is the handshakes made. Here every handshake is real, and the
    # first ones have their alert withheld, as a reset on Windows would.
    real, left = alert_read, [LOST] * withheld

    def read(server, credentials):
        alert = real(server, credentials)
        return left.pop() if left else alert

    monkeypatch.setattr(mtls_support, "TRIES", 5)
    monkeypatch.setattr(sys.modules[__name__], "alert_read", read)
    assert refusal(pq_mtls_server, None) == (seen, handshakes)
    with pytest.raises(AssertionError) as exc:
        pq_mtls_server.assert_hybrid_key_exchange()
    assert str(exc.value).startswith(f"Refused client handshakes: {{'no client certificate': {handshakes}}}.")


def verify_error(code, message):
    exc = ssl.SSLCertVerificationError(1, "certificate verify failed")
    exc.reason, exc.verify_code, exc.verify_message = "CERTIFICATE_VERIFY_FAILED", code, message
    return exc


def test_refusal_names_only_client_certificate_failures():
    missing = ssl.SSLError(1, "peer did not return a certificate")
    missing.reason = "PEER_DID_NOT_RETURN_A_CERTIFICATE"
    assert _server.refusal(missing) == "no client certificate"
    assert _server.refusal(verify_error(10, "certificate has expired")) == "expired client certificate"
    for code in (2, 18, 19, 20, 21):
        assert _server.refusal(verify_error(code, "")) == "untrusted client certificate"
    assert (_server.refusal(verify_error(9, "certificate is not yet valid"))
            == "client certificate rejected: certificate is not yet valid")
    version = ssl.SSLError(1, "wrong version")
    version.reason = "UNSUPPORTED_PROTOCOL"
    for other in (version, TimeoutError(), ConnectionResetError()):
        assert _server.refusal(other) is None


@pytest.mark.hybrid_runtime
def test_valid_client_certificate_is_accepted_and_group_recorded(pq_mtls_server):
    credentials = (pq_mtls_server.client_cert_file, pq_mtls_server.client_key_file)
    assert all(Path(name).is_file() for name in credentials)
    assert get(pq_mtls_server, credentials) == (b"HTTP/1.0 200 OK", b"ok")
    assert get(pq_mtls_server, credentials) == (b"HTTP/1.0 200 OK", b"ok")
    assert pq_mtls_server.assert_hybrid_key_exchange() == {_server.EXPECTED_GROUP: 2}


@pytest.mark.parametrize(("case", "alert", "message"), [
    ("none", "TLSV13_ALERT_CERTIFICATE_REQUIRED", "no client certificate"),
    ("untrusted", "TLSV1_ALERT_UNKNOWN_CA", "untrusted client certificate"),
    ("expired", "SSLV3_ALERT_CERTIFICATE_EXPIRED", "expired client certificate"),
])
@pytest.mark.hybrid_runtime
def test_refused_client_fails_the_assertion_naming_the_cause(pq_mtls_server, tmp_path, case, alert, message):
    valid = (pq_mtls_server.client_cert_file, pq_mtls_server.client_key_file)
    credentials = {"none": None, "untrusted": write_leaf(tmp_path, "untrusted", trustme.CA()),
                   "expired": expired(tmp_path, pq_mtls_server._client_ca)}[case]
    assert get(pq_mtls_server, valid)[0] == b"HTTP/1.0 200 OK"
    seen, handshakes = refusal(pq_mtls_server, credentials)
    assert seen == alert
    with pytest.raises(AssertionError) as exc:
        pq_mtls_server.assert_hybrid_key_exchange()
    assert str(exc.value) == (f"Refused client handshakes: {{'{message}': {handshakes}}}. "
                              f"Completed request groups: {{'{_server.EXPECTED_GROUP}': 1}}")


@pytest.mark.hybrid_runtime
def test_client_certificate_comes_from_a_separate_ca(pq_mtls_server):
    def load(name):
        return x509.load_pem_x509_certificate(Path(name).read_bytes())

    server_ca, client = load(pq_mtls_server.ca_file), load(pq_mtls_server.client_cert_file)
    assert client.issuer != server_ca.subject
    assert client.issuer == x509.load_pem_x509_certificate(pq_mtls_server._client_ca.cert_pem.bytes()).subject


@pytest.mark.hybrid_runtime
def test_tls_fixture_is_unchanged_and_has_no_client_files(pq_tls_server):
    assert (pq_tls_server.client_cert_file, pq_tls_server.client_key_file) == (None, None)
    # No certificate is requested, so a client without one completes its request.
    assert get(pq_tls_server, None) == (b"HTTP/1.0 200 OK", b"ok")
    assert pq_tls_server.assert_hybrid_key_exchange() == {_server.EXPECTED_GROUP: 1}
    assert not (pq_tls_server._directory / "client-ca.pem").exists()


@pytest.mark.hybrid_runtime
def test_cleanup_removes_client_key_after_failure(pytestconfig):
    with pytest.raises(AssertionError, match="Refused client handshakes"):
        with local_server(helper_python(pytestconfig), client_auth=True) as server:
            files = [Path(server.client_cert_file), Path(server.client_key_file), Path(server.ca_file)]
            assert all(path.parent == server._directory for path in files)
            assert refusal(server, None)[0] == "TLSV13_ALERT_CERTIFICATE_REQUIRED"
            server.assert_hybrid_key_exchange()
    assert server._process.poll() is not None
    assert not any(path.exists() for path in files) and not server._directory.exists()
    assert "client_key_file='" in repr(server) and "_client_ca" not in repr(server)


_SESSION = """\
import shutil
import socket
import ssl
from urllib.parse import urlsplit

def connect(server, credentials):
    target = urlsplit(server.url)
    context = ssl.create_default_context(cafile=server.ca_file)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    if credentials:
        context.load_cert_chain(*credentials)
    raw = socket.create_connection((target.hostname, target.port), timeout=5)
    return context.wrap_socket(raw, server_hostname=target.hostname)

def test_valid(pq_mtls_server):
    shutil.copyfile(pq_mtls_server.client_key_file, "key-copy.pem")
    with open("key-path.txt", "w") as handle:
        handle.write(pq_mtls_server.client_key_file)
    credentials = (pq_mtls_server.client_cert_file, pq_mtls_server.client_key_file)
    with connect(pq_mtls_server, credentials) as tls:
        tls.sendall(b"GET / HTTP/1.0\\r\\n\\r\\n")
        assert tls.recv(4096).startswith(b"HTTP/1.0 200")
    pq_mtls_server.assert_hybrid_key_exchange()

def test_without_certificate(pq_mtls_server):
    with connect(pq_mtls_server, None) as tls:
        try:
            tls.recv(1)
        except ssl.SSLError:
            pass
    pq_mtls_server.assert_hybrid_key_exchange()
"""


@pytest.mark.hybrid_runtime
def test_session_metrics_count_refused_handshake_and_print_no_key(tmp_path, pytestconfig):
    (tmp_path / "test_clients.py").write_text(_SESSION)
    path = tmp_path / "client.prom"
    env = dict(os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
    env.pop("PYTEST_ADDOPTS", None)
    env.pop("PYTEST_PLUGINS", None)
    run = subprocess.run(
        [sys.executable, "-m", "pytest", "-v", "-l", "--tb=long", "-rA", "--confcutdir", str(tmp_path),
         "-p", "pytest_pqtls.plugin", "test_clients.py", "--pqtls-python", helper_python(pytestconfig),
         "--pqtls-metrics-file", str(path), "--pqtls-service", "api", "--pqtls-environment", "ci"],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60)
    assert run.returncode == 1, run.stdout + run.stderr
    assert "1 failed, 1 passed" in run.stdout
    assert "Refused client handshakes: {'no client certificate': 1}" in run.stdout
    snapshot = path.read_text()
    metric = 'pqtls_last_run_observations{service="api",environment="ci",check="client_fixture",'
    for result, count in (("hybrid", 1), ("classical", 0), ("inconclusive", 0), ("refused", 1)):
        assert f'{metric}result="{result}"}} {count}' in snapshot.splitlines(), snapshot
    key = (tmp_path / "key-copy.pem").read_text()
    body = [line for line in key.splitlines() if line and not line.startswith("-----")]
    assert body
    for text in (run.stdout, run.stderr, snapshot):
        assert not any(line in text for line in body)
    assert not Path((tmp_path / "key-path.txt").read_text()).exists()
