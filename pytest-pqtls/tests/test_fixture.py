from contextlib import ExitStack
from io import BytesIO
import json
import os
from pathlib import Path
import socket
import ssl
import sys
from threading import Event, Thread
import time
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPSHandler, ProxyHandler, Request, build_opener

import httpx
import pytest

from pytest_pqtls import _server, plugin
from pytest_pqtls.plugin import local_server


def force_x25519(context):
    """Restrict a context to X25519, or skip where this interpreter cannot."""
    if hasattr(context, "set_groups"):
        context.set_groups("X25519")
        return
    try:
        context.set_ecdh_curve("X25519")  # Python 3.10 with OpenSSL 3 rejects this name.
    except ssl.SSLError:
        pytest.skip(f"Python {sys.version_info.major}.{sys.version_info.minor} cannot restrict "
                    "a TLS client to X25519")


def send(server, *, classical=False, trust=True, tls12_only=False):
    context = ssl.create_default_context(cafile=server.ca_file if trust else None)
    if tls12_only:
        context.maximum_version = ssl.TLSVersion.TLSv1_2
    if classical:
        force_x25519(context)
    opener = build_opener(ProxyHandler({}), HTTPSHandler(context=context))
    with opener.open(Request(server.url, data=b"document"), timeout=5) as response:
        return response.status


def open_tls(stack, server):
    target = urlsplit(server.url)
    context = ssl.create_default_context(cafile=server.ca_file)
    raw = stack.enter_context(socket.create_connection((target.hostname, target.port), timeout=5))
    return stack.enter_context(context.wrap_socket(raw, server_hostname=target.hostname))


def test_hybrid_upload(pq_tls_server):
    assert send(pq_tls_server) == 200
    assert pq_tls_server.assert_hybrid_key_exchange() == {"X25519MLKEM768": 1}


def test_classical_upload(pq_tls_server):
    assert send(pq_tls_server, classical=True) == 200
    with pytest.raises(AssertionError, match=r"Observed: .*'(?i:x25519)': 1"):
        pq_tls_server.assert_hybrid_key_exchange()


def test_one_classical_connection_fails_mixed_batch(pq_tls_server):
    assert send(pq_tls_server) == send(pq_tls_server, classical=True) == 200
    with pytest.raises(AssertionError, match="every connection"):
        pq_tls_server.assert_hybrid_key_exchange()


def test_no_traffic_is_not_a_pass(pq_tls_server):
    with pytest.raises(AssertionError, match="No GET or POST"):
        pq_tls_server.assert_hybrid_key_exchange()


def test_untrusted_certificate(pq_tls_server):
    assert send(pq_tls_server) == 200
    assert pq_tls_server.assert_hybrid_key_exchange() == {_server.EXPECTED_GROUP: 1}
    with pytest.raises(URLError) as exc:
        send(pq_tls_server, trust=False)
    assert isinstance(exc.value.reason, ssl.SSLCertVerificationError)
    with pytest.raises(AssertionError, match="TLS handshake errors"):
        pq_tls_server.assert_hybrid_key_exchange()


def test_httpx_client(pq_tls_server):
    context = ssl.create_default_context(cafile=pq_tls_server.ca_file)
    with httpx.Client(verify=context, trust_env=False, timeout=5.0) as client:
        assert client.get(pq_tls_server.url).status_code == 200
    assert pq_tls_server.assert_hybrid_key_exchange() == {"X25519MLKEM768": 1}


def test_cleanup_after_assertion_and_isolation(pq_tls_server, pytestconfig):
    interpreter = (pytestconfig.getoption("--pqtls-python")
                   or os.environ.get("PQTLS_PYTHON") or sys.executable)
    with pytest.raises(AssertionError, match="deliberate test failure"):
        with local_server(interpreter) as other:
            assert other.url != pq_tls_server.url
            assert send(other) == 200
            assert pq_tls_server.observed_groups == {}
            raise AssertionError("deliberate test failure")
    assert other._process.poll() is not None
    assert not Path(other.ca_file).parent.exists()


def test_invalid_helper_path(tmp_path):
    with pytest.raises(RuntimeError, match="Cannot start"):
        with local_server(str(tmp_path / "nonexistent-python")):
            pytest.fail("unavailable helper reached ready state")


@pytest.mark.parametrize(("method", "body"), [
    pytest.param("GET", None, id="get-with-query"),
    pytest.param("POST", b"", id="empty-upload"),
    pytest.param("POST", b"a" * 140_000, id="multi-block-upload"),
])
def test_completed_requests_count_individually(pq_tls_server, method, body):
    context = ssl.create_default_context(cafile=pq_tls_server.ca_file)
    opener = build_opener(ProxyHandler({}), HTTPSHandler(context=context))
    for n in (1, 2):
        req = Request(pq_tls_server.url + "/upload?batch=1", data=body, method=method)
        with opener.open(req, timeout=5) as response:
            assert (response.status, response.read()) == (200, b"ok")
        assert pq_tls_server.assert_hybrid_key_exchange() == {"X25519MLKEM768": n}


@pytest.mark.parametrize(("method", "headers", "body", "status"), [
    ("PUT", {}, b"", 501),
    ("POST", {"Transfer-Encoding": "chunked"}, b"0\r\n\r\n", 501),
    ("POST", {"Content-Length": "-1"}, b"", 400),
])
def test_rejected_http_has_no_completed_evidence(pq_tls_server, method, headers, body, status):
    import http.client

    target = urlsplit(pq_tls_server.url)
    context = ssl.create_default_context(cafile=pq_tls_server.ca_file)
    conn = http.client.HTTPSConnection(target.hostname, target.port, context=context, timeout=5)
    try:
        conn.request(method, "/", body=body, headers=headers)
        response = conn.getresponse()
        assert response.status == status
        response.read()
    finally:
        conn.close()
    with pytest.raises(AssertionError, match="No GET or POST request completed"):
        pq_tls_server.assert_hybrid_key_exchange()
    assert send(pq_tls_server) == 200
    assert pq_tls_server.assert_hybrid_key_exchange() == {"X25519MLKEM768": 1}


def test_short_upload_rejection_does_not_invalidate_later_hybrid_request(tmp_path):
    with _server.FixtureServer(tmp_path, None) as server:
        fixture = plugin.TLSFixture("", "", tmp_path, SimpleNamespace(poll=lambda: None))

        def post(body):
            # Make EOF visible to the handler without losing the response to a TLS half-close.
            request = BytesIO(b"POST / HTTP/1.0\r\nContent-Length: 4\r\n\r\n" + body)
            response = bytearray()
            connection = SimpleNamespace(makefile=lambda *_: request, sendall=response.extend,
                                         group=lambda: _server.EXPECTED_GROUP)
            server.started += 1
            server.publish_evidence()
            server.finish_request(connection, ("127.0.0.1", 0))
            return response.split(b"\r\n", 1)[0]

        assert post(b"ab") == b"HTTP/1.0 400 Incomplete upload"
        assert fixture.observed_groups == {}
        with pytest.raises(AssertionError, match="No GET or POST request completed"):
            fixture.assert_hybrid_key_exchange()
        assert post(b"abcd") == b"HTTP/1.0 200 OK"
        assert fixture.assert_hybrid_key_exchange() == {_server.EXPECTED_GROUP: 1}


def test_tls12_client_cannot_satisfy_fixture(pq_tls_server):
    assert send(pq_tls_server) == 200
    assert pq_tls_server.assert_hybrid_key_exchange() == {_server.EXPECTED_GROUP: 1}
    with pytest.raises(URLError) as exc:
        send(pq_tls_server, tls12_only=True)
    assert isinstance(exc.value.reason, ssl.SSLError)
    with pytest.raises(AssertionError, match="TLS handshake errors"):
        pq_tls_server.assert_hybrid_key_exchange()


def test_handshake_without_http_is_not_a_completed_request(pq_tls_server):
    with ExitStack() as stack:
        open_tls(stack, pq_tls_server)
        assert pq_tls_server.observed_groups == {}
    with pytest.raises(AssertionError, match="No GET or POST request completed"):
        pq_tls_server.assert_hybrid_key_exchange()
    assert send(pq_tls_server) == 200
    assert pq_tls_server.assert_hybrid_key_exchange() == {"X25519MLKEM768": 1}


def test_assertion_waits_for_rejected_handshake_publication(tmp_path, monkeypatch):
    plugin.write_credentials(tmp_path)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.load_cert_chain(tmp_path / "server.pem", tmp_path / "key.pem")
    writer_pending, reader_saw_pending = Event(), Event()
    with _server.FixtureServer(tmp_path, context) as server:
        # Seed the previous completed request; the next negotiation really fails.
        server.groups[_server.EXPECTED_GROUP] = 1
        server.started = server.settled = 1
        server.publish_evidence()
        worker = Thread(target=server.serve_forever, daemon=True)
        fixture = plugin.TLSFixture(f"https://127.0.0.1:{server.server_port}", str(tmp_path / "ca.pem"),
                                    tmp_path, SimpleNamespace(poll=lambda: None if worker.is_alive() else 0))
        settle, read = server.settle, plugin.TLSFixture._read_evidence

        def gated_settle():
            writer_pending.set()
            if not reader_saw_pending.wait(5):
                raise RuntimeError("test reader did not see the pending rejection")
            settle()

        def acknowledge_pending(self):
            evidence = read(self)
            if (evidence["started"], evidence["settled"]) == (2, 1):
                assert evidence["groups"] == {_server.EXPECTED_GROUP: 1}
                assert evidence["handshake_errors"] == {}
                reader_saw_pending.set()
            return evidence

        monkeypatch.setattr(server, "settle", gated_settle)
        monkeypatch.setattr(plugin.TLSFixture, "_read_evidence", acknowledge_pending)
        worker.start()
        try:
            with pytest.raises(URLError) as exc:
                send(fixture, tls12_only=True)
            assert isinstance(exc.value.reason, ssl.SSLError)
            assert writer_pending.wait(5)
            with pytest.raises(AssertionError, match="TLS handshake errors"):
                fixture.assert_hybrid_key_exchange()
            assert reader_saw_pending.is_set()
        finally:
            reader_saw_pending.set()
            server.shutdown()
            worker.join()


def test_assertion_does_not_wait_for_later_accept(monkeypatch, tmp_path):
    fixture = plugin.TLSFixture("", "", tmp_path, SimpleNamespace(poll=lambda: None))
    counts = {"groups": {_server.EXPECTED_GROUP: 1}, "handshake_errors": {}, "incomplete": False}
    read = Mock(side_effect=[dict(counts, started=2, settled=1), dict(counts, started=3, settled=2)])
    monkeypatch.setattr(plugin.TLSFixture, "_read_evidence", read)
    assert fixture.assert_hybrid_key_exchange() == counts["groups"]
    assert read.call_count == 2


@pytest.mark.parametrize(("scenario", "reason"), [
    ("reader_deadline", "timed out"),
    ("helper_exit", "TLS helper exited"),
    ("socket_timeout", "ended an incomplete HTTP operation"),
])
@pytest.mark.hybrid_runtime
def test_pending_work_cannot_reuse_hybrid_evidence(request, pytestconfig, monkeypatch, tmp_path, scenario, reason):
    # Collect fixture teardown properties without enabling session publication.
    monkeypatch.setattr(pytestconfig.option, "pqtls_metrics_file", str(tmp_path / "unused.prom"))
    if scenario == "reader_deadline":
        monkeypatch.setattr(plugin, "_EVIDENCE_TIMEOUT", 0.05)
    stack = ExitStack()
    request.addfinalizer(stack.close)

    def check_counts():
        properties = dict(request.node.user_properties)
        assert json.loads(properties["pqtls_observations"]) == {"hybrid": 1, "inconclusive": 1}

    request.addfinalizer(check_counts)
    # The fixture finalizer runs before the count check and while the socket is still open.
    server = request.getfixturevalue("pq_tls_server")
    assert send(server) == 200
    open_tls(stack, server)
    assert server.observed_groups == {_server.EXPECTED_GROUP: 1}
    if scenario == "helper_exit":
        server._process.terminate()
        server._process.wait(timeout=5)
    with pytest.raises(AssertionError, match=f"evidence unavailable: .*{reason}"):
        server.assert_hybrid_key_exchange()


def test_publish_waits_for_a_reader_to_let_go(tmp_path, monkeypatch):
    # Windows refuses to replace a file while the test process has it open to read it.
    target = tmp_path / "evidence.json"
    target.write_text('{"started": 0}', encoding="utf-8")
    replace, calls = os.replace, []

    def busy_twice(source, destination):
        calls.append(destination)
        if len(calls) < 3:
            raise PermissionError(13, "Access is denied")
        replace(source, destination)

    monkeypatch.setattr(_server.os, "replace", busy_twice)
    monkeypatch.setattr(time, "sleep", lambda seconds: None)
    _server.publish(target, {"started": 1})
    assert json.loads(target.read_text(encoding="utf-8")) == {"started": 1}
    assert not (tmp_path / "evidence.tmp").exists()
    assert len(calls) == 3


def test_publish_gives_up_after_its_bound(tmp_path, monkeypatch):
    target = tmp_path / "evidence.json"
    target.write_text('{"started": 0}', encoding="utf-8")
    calls, pauses = [], []

    def always_busy(source, destination):
        calls.append(destination)
        raise PermissionError(13, "Access is denied")

    monkeypatch.setattr(_server.os, "replace", always_busy)
    monkeypatch.setattr(time, "sleep", pauses.append)
    with pytest.raises(PermissionError):
        _server.publish(target, {"started": 1})
    # One second in all: below the helper's four-second socket timeout and the five seconds the test waits.
    assert len(calls) == 100 and pauses == [0.01] * 99
    assert json.loads(target.read_text(encoding="utf-8")) == {"started": 0}


def test_publish_does_not_retry_any_other_error(tmp_path, monkeypatch):
    calls = []

    def gone(source, destination):
        calls.append(destination)
        raise FileNotFoundError(2, "No such file or directory")

    monkeypatch.setattr(_server.os, "replace", gone)
    monkeypatch.setattr(time, "sleep", lambda seconds: pytest.fail("must not wait"))
    with pytest.raises(FileNotFoundError):
        _server.publish(tmp_path / "evidence.json", {"started": 1})
    assert len(calls) == 1


def unreadable_at_first(monkeypatch, name, failures):
    """Fail reads of the file called name the way Windows does in the instant the helper replaces it."""
    read_text, calls = Path.read_text, []

    def read(self, *args, **kwargs):
        if self.name == name:
            calls.append(self)
            if len(calls) <= failures:
                raise PermissionError(13, "Permission denied")
        return read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read)
    return calls


def test_assertion_reads_again_when_the_helper_is_replacing_the_evidence(tmp_path, monkeypatch):
    (tmp_path / "evidence.json").write_text(json.dumps({
        "groups": {_server.EXPECTED_GROUP: 1}, "handshake_errors": {}, "refused": {}, "started": 1, "settled": 1,
        "incomplete": False}), encoding="utf-8")
    calls = unreadable_at_first(monkeypatch, "evidence.json", failures=2)
    fixture = plugin.TLSFixture("", "", tmp_path, SimpleNamespace(poll=lambda: None))
    assert fixture.assert_hybrid_key_exchange() == {_server.EXPECTED_GROUP: 1}
    assert len(calls) == 3


def test_evidence_that_stays_unreadable_is_reported(tmp_path, monkeypatch):
    (tmp_path / "evidence.json").write_text("{}", encoding="utf-8")
    calls = unreadable_at_first(monkeypatch, "evidence.json", failures=10_000)
    monkeypatch.setattr(time, "sleep", lambda seconds: None)
    fixture = plugin.TLSFixture("", "", tmp_path, SimpleNamespace(poll=lambda: None))
    with pytest.raises(AssertionError, match="evidence unavailable: cannot read TLS helper evidence"):
        fixture.assert_hybrid_key_exchange()
    assert len(calls) == 50


def test_start_reads_the_ready_file_again_when_the_helper_is_replacing_it(pq_tls_server, pytestconfig, monkeypatch):
    interpreter = (pytestconfig.getoption("--pqtls-python")
                   or os.environ.get("PQTLS_PYTHON") or sys.executable)
    calls = unreadable_at_first(monkeypatch, "ready.json", failures=1)
    with local_server(interpreter) as other:
        assert send(other) == 200
    assert len(calls) == 2


def test_cleanup_waits_for_a_helper_that_still_holds_its_log(pq_tls_server, pytestconfig, monkeypatch):
    # On Windows the helper runs behind the virtual environment's launcher and ends a moment after it.
    # Until then its log cannot be removed, and the directory also holds the fixture's private keys.
    interpreter = (pytestconfig.getoption("--pqtls-python")
                   or os.environ.get("PQTLS_PYTHON") or sys.executable)
    rmtree, calls = plugin.shutil.rmtree, []

    def busy_twice(directory):
        calls.append(directory)
        if len(calls) < 3:
            raise PermissionError(13, "The process cannot access the file because it is being used by another process")
        rmtree(directory)

    monkeypatch.setattr(plugin.shutil, "rmtree", busy_twice)
    with local_server(interpreter) as other:
        assert send(other) == 200
    assert len(calls) == 3 and not Path(other.ca_file).parent.exists()


def test_cleanup_gives_up_after_its_bound_and_says_so(tmp_path, monkeypatch):
    calls, pauses = [], []

    def always_busy(directory):
        calls.append(directory)
        raise PermissionError(13, "The process cannot access the file because it is being used by another process")

    monkeypatch.setattr(plugin.shutil, "rmtree", always_busy)
    monkeypatch.setattr(time, "sleep", pauses.append)
    with pytest.raises(PermissionError):
        plugin._remove_tree(tmp_path)
    # Two seconds in all.
    assert len(calls) == 100 and pauses == [0.02] * 99
