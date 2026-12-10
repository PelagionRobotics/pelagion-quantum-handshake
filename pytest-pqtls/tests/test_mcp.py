"""MCP acceptance with an owned subprocess and bounded stdio."""

from contextlib import contextmanager
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import select
import socket
import ssl
import subprocess
import sys
import time
from urllib.parse import urlsplit

import pytest

from pytest_pqtls.discovery import mcp


pytestmark = pytest.mark.skipif(not mcp._SAFE_OPEN, reason="requires descriptor-relative no-follow opens")
_VERSION = "2025-11-25"
_ORDERS_DIGEST = "f98228b70d2bfc9c75c66402aa79aefcc3f39bb244984cdbb5494d19b1e57d98"
_PACKAGE_SRC = Path(mcp.__file__).resolve().parents[2]
_TIMEOUT = 10
_MAX_FRAME = 512 * 1024 + 1
_ARGS = {"inventory_source": "source", "read_evidence": "evidence", "check_https": "target"}
_UNAVAILABLE_RUNTIME = """
import sys
from pytest_pqtls.discovery import mcp

def unavailable(*args, **kwargs):
    raise AssertionError("unexpected connector or public trust-store access")

mcp.probe.ssl.SSLSocket = object
mcp.probe.socket.create_connection = unavailable
mcp.probe.ssl.SSLContext.load_default_certs = unavailable
raise SystemExit(mcp.main(sys.argv[1:]))
"""


def _environment():
    env = {**os.environ, "PYTHONPATH": str(_PACKAGE_SRC), "PYTHONDONTWRITEBYTECODE": "1"}
    env.pop("SSLKEYLOGFILE", None)
    return env


def _hash(raw):
    return hashlib.sha256(raw).hexdigest()


def _registry(root, **settings):
    data = {"schema_version": 1, "sources": {}, "evidence": {}, "evidence_root": "evidence",
            "targets": {}, "ca_root": "ca", **settings}
    path = root / "registry.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _message(method, request_id=None, **params):
    request = {"jsonrpc": "2.0", "method": method}
    if request_id is not None:
        request["id"] = request_id
    if params:
        request["params"] = params
    return json.dumps(request).encode("utf-8") + b"\n"


class _Client:
    def __init__(self, process):
        self.process = process
        self.pending = bytearray()
        self.next_id = 1
        os.set_blocking(process.stdin.fileno(), False)
        os.set_blocking(process.stdout.fileno(), False)

    def send(self, raw):
        assert len(raw) <= 64 * 1024
        fd = self.process.stdin.fileno()
        view = memoryview(raw)
        deadline = time.monotonic() + _TIMEOUT
        while view:
            assert select.select([], [fd], [], max(0, deadline - time.monotonic()))[1], "MCP write timed out"
            view = view[os.write(fd, view):]

    def receive(self):
        fd = self.process.stdout.fileno()
        deadline = time.monotonic() + _TIMEOUT
        while (end := self.pending.find(b"\n")) < 0:
            assert len(self.pending) < _MAX_FRAME, "oversized MCP reply"
            assert select.select([fd], [], [], max(0, deadline - time.monotonic()))[0], "MCP reply timed out"
            block = os.read(fd, min(8192, _MAX_FRAME - len(self.pending)))
            assert block, "MCP closed without a reply"
            self.pending.extend(block)
        raw = bytes(self.pending[:end])
        del self.pending[:end + 1]
        reply = json.loads(raw.decode("utf-8"))
        assert reply["jsonrpc"] == "2.0"
        return reply

    def request(self, method, **params):
        request_id = self.next_id
        self.next_id += 1
        self.send(_message(method, request_id, **params))
        reply = self.receive()
        assert reply["id"] == request_id
        return reply

    def initialize(self, version=_VERSION):
        return self.request("initialize", protocolVersion=version, capabilities={},
                            clientInfo={"name": "owned-test-client", "version": "1"})["result"]

    def ready(self):
        assert self.initialize()["protocolVersion"] == _VERSION
        self.send(_message("notifications/initialized"))

    def call(self, tool, name):
        return self.request("tools/call", name=tool, arguments={_ARGS[tool]: name})["result"]


@contextmanager
def _server(path, *, source_root=None, fixture_root=None, script=None, code=0, stderr=b""):
    args = ([sys.executable, "-c", script] if script is not None
            else [sys.executable, "-m", "pytest_pqtls.discovery.mcp"])
    args.extend(("--registry", str(path), "--source-root", str(source_root or path.parent),
                 "--fixture-root", str(fixture_root or path.parent)))
    with subprocess.Popen(args, shell=False, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, env=_environment()) as process:
        client = _Client(process)
        try:
            yield client
            process.stdin.close()
            assert process.wait(timeout=_TIMEOUT) == code
            assert not client.pending and not os.read(process.stdout.fileno(), 1), "unexpected stdout"
            assert process.stderr.read(len(stderr) + 1) == stderr
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=_TIMEOUT)


def _content(result, *, error=False):
    assert result["isError"] is error
    text, = result["content"]
    assert text["type"] == "text"
    assert json.loads(text["text"]) == result["structuredContent"]
    return result["structuredContent"]


def test_stdio_lifecycle_and_exact_closed_tool_schemas(tmp_path):
    with _server(_registry(tmp_path.resolve())) as client:
        assert client.request("ping")["result"] == {}
        assert client.request("tools/list")["error"]["code"] == -32002
        client.send(_message("notifications/initialized"))  # Not a substitute for initialize.
        started = client.initialize("2025-06-18")
        assert started == {"protocolVersion": _VERSION, "capabilities": {"tools": {}},
                           "serverInfo": {"name": "pytest-pqtls", "version": "1"}}
        assert client.request("tools/list")["error"]["code"] == -32002
        client.send(_message("notifications/initialized"))
        client.send(_message("tools/call", name="check_https", arguments={"target": "no-side-effects"}))
        client.send(_message("ping"))
        tools = client.request("tools/list")["result"]["tools"]
        assert [item["name"] for item in tools] == list(_ARGS)
        for item, field in zip(tools, _ARGS.values()):
            assert item["inputSchema"] == {
                "type": "object", "properties": {
                    field: {"type": "string", "pattern": "^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$",
                            "minLength": 1, "maxLength": 64}},
                "required": [field], "additionalProperties": False,
            }
        assert client.request("initialize")["error"]["code"] == -32600


def test_invalid_capability_does_not_initialize_and_string_ids_correlate(tmp_path):
    with _server(_registry(tmp_path.resolve())) as client:
        info = {"name": "owned-test-client", "version": "1"}
        invalid = (
            {"roots": False},
            {"roots": {"listChanged": "false"}},
            {"sampling": {"context": []}},
            {"elicitation": {"url": None}},
            {"tasks": {"list": True}},
            {"tasks": {"requests": {"sampling": {"createMessage": "yes"}}}},
            {"experimental": {"trial": False}},
        )
        for index, capabilities in enumerate(invalid, 1):
            identifier = f"trial/{index}"
            client.send(_message("initialize", identifier, protocolVersion=_VERSION,
                                 capabilities=capabilities, clientInfo=info))
            assert client.receive() == {
                "jsonrpc": "2.0", "id": identifier, "error": {"code": -32602, "message": "Invalid params"},
            }
            client.send(_message("notifications/initialized"))
            assert client.request("tools/list")["error"]["code"] == -32002
        client.send(_message("initialize", "trial/ready: ✓", protocolVersion=_VERSION, clientInfo=info,
                             capabilities={"roots": {"listChanged": False}, "sampling": {"context": {}},
                                           "tasks": {"requests": {"elicitation": {"create": {}}}}}))
        reply = client.receive()
        assert reply["id"] == "trial/ready: ✓" and reply["result"]["protocolVersion"] == _VERSION
        assert reply["result"]["capabilities"] == {"tools": {}}
        assert client.request("tools/list")["error"]["code"] == -32002
        client.send(_message("notifications/initialized"))
        assert len(client.request("tools/list")["result"]["tools"]) == 3
        assert _content(client.call("inventory_source", "unmapped"), error=True)["reason"] == "not_configured"
        client.send(_message("ping", "x" * 129))
        assert client.receive() == {
            "jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"},
        }


def test_orders_exact_cli_parity_and_saved_digest(tmp_path):
    root = tmp_path.resolve()
    example = Path(__file__).resolve().parents[1] / "examples" / "orders"
    raw_source = (example / "app.py").read_bytes()
    cli = subprocess.run([sys.executable, "-m", "pytest_pqtls.discovery.scan", str(example), "--no-progress"],
                         shell=False, capture_output=True, timeout=_TIMEOUT, env=_environment())
    assert cli.returncode == 0 and cli.stderr == b""
    assert _hash(cli.stdout) == _ORDERS_DIGEST
    expected = json.loads(cli.stdout)
    assert expected["source_files"] == {".py": 1} and expected["diagnostics"] == []
    assert [(row["file"], row["line"], row["path_fragment"], row["env_key"]) for row in expected["findings"]] == [
        ("app.py", 10, "/health", None), ("app.py", 15, "/orders", None), ("app.py", 18, None, "ORDER_SERVICE_URL"),
    ]
    fixtures = root / "fixtures"
    (fixtures / "evidence").mkdir(parents=True)
    baseline = fixtures / "evidence" / "orders.json"
    baseline.write_bytes(cli.stdout)
    wrong_type = b'{"schema_version":1,"evidence_kind":"offline_flow","flows":[]}'
    (fixtures / "evidence" / "wrong.json").write_bytes(wrong_type)
    (fixtures / "app.py").write_bytes(b"not the authorized source\n")
    registry = _registry(root, sources={"orders": {"root": ".", "files": {"app.py": _hash(raw_source)}}},
                         evidence={"orders": {"path": "orders.json", "type": "source_inventory",
                                              "sha256": _ORDERS_DIGEST},
                                   "wrong-type": {"path": "wrong.json", "type": "source_inventory",
                                                  "sha256": _hash(wrong_type)}})
    with _server(registry, source_root=example, fixture_root=fixtures) as client:
        client.ready()
        assert _content(client.call("inventory_source", "orders")) == {"status": "observed", "report": expected}
        assert _content(client.call("read_evidence", "orders")) == {
            "status": "saved", "type": "source_inventory", "sha256": _ORDERS_DIGEST, "report": expected,
        }
        assert _content(client.call("read_evidence", "wrong-type"), error=True)["reason"] == "invalid_evidence"
        baseline.write_bytes(cli.stdout + b"\n")
        assert _content(client.call("read_evidence", "orders"), error=True)["reason"] == "digest_mismatch"


@pytest.mark.parametrize("line", [
    b"{bad}\n",
    b'{"jsonrpc":"2.0","id":9,"method":"ping","params":{"x":1,"x":2}}\n',
    b'{"jsonrpc":"2.0","id":9,"method":"ping","params":{"x":NaN}}\n',
    b'{"jsonrpc":"2.0","id":9,"method":"ping","params":{"x":1e9999}}\n',
    b'{"jsonrpc":"2.0","id":9,"method":"\xff"}\n',
    b'[{"jsonrpc":"2.0","id":9,"method":"ping"}]\n',
])
def test_malformed_frames_get_one_error_and_recover(tmp_path, line):
    with _server(_registry(tmp_path.resolve())) as client:
        client.send(line)
        error = client.receive()
        assert error["id"] is None and error["error"]["code"] == (-32600 if line.startswith(b"[") else -32700)
        assert client.request("ping")["result"] == {}
        client.send(_message("ping", 1))
        assert client.receive()["error"]["code"] == -32600


def test_oversized_frame_gets_one_error_and_closes(tmp_path):
    with _server(_registry(tmp_path.resolve()), code=2) as client:
        client.send(_message("ping", 1, padding="x" * (16 * 1024)))
        assert client.receive() == {
            "jsonrpc": "2.0", "id": None, "error": {"code": -32001, "message": "Request limit"},
        }


def test_oversized_reply_is_replaced_without_leaking_evidence(tmp_path):
    root = tmp_path.resolve()
    (root / "evidence").mkdir()
    report = {"schema_version": 1, "source_files": {}, "findings": [],
              "diagnostics": [{"file": "app.py", "reason": "é" * 45000}]}
    raw = json.dumps(report, ensure_ascii=False).encode("utf-8")
    (root / "evidence" / "large.json").write_bytes(raw)
    config = _registry(root, evidence={"large": {"path": "large.json", "type": "source_inventory",
                                                 "sha256": _hash(raw)}})
    with _server(config) as client:
        client.ready()
        reply = client.request("tools/call", name="read_evidence", arguments={"evidence": "large"})
        assert reply["error"] == {"code": -32001, "message": "Reply limit"}
        assert client.request("ping")["result"] == {}


def test_invalid_arguments_and_unconfigured_names_are_not_echoed(tmp_path):
    cases = [
        ("inventory_source", {"source": "../outside-secret"}),
        ("inventory_source", {"source": "/tmp/private.py"}),
        ("read_evidence", {"evidence": r"C:\private.json"}),
        ("check_https", {"target": "https://127.0.0.1:8443"}),
        ("check_https", {"target": "api", "url": "https://outside.invalid"}),
        ("check_https", {"target": "api", "timeout": 1}),
        ("inventory_source", {"source": "repo", "command": ["python"]}),
        ("inventory_source", {"source": ["orders"]}),
        ("read_evidence", {"evidence": "é"}),
        ("read_evidence", {}),
    ]
    config = _registry(tmp_path.resolve(), targets={"api": {"host": "127.0.0.1", "port": 8443,
                                                            "ca_file": "absent.pem"}})
    with _server(config, script=_UNAVAILABLE_RUNTIME) as client:
        client.ready()
        for tool, args in cases:
            reply = client.request("tools/call", name=tool, arguments=args)
            assert _content(reply["result"], error=True) == {"status": "error", "reason": "invalid_arguments"}
        omitted = client.request("tools/call", name="check_https")
        assert _content(omitted["result"], error=True) == {"status": "error", "reason": "invalid_arguments"}
        for params in (
            {"name": "run-private-command", "arguments": {"target": "api"}},
            {"arguments": {"target": "api"}},
            {"name": [], "arguments": {}},
            {"name": "check_https", "arguments": []},
            {"name": "check_https", "arguments": None},
            {"name": "check_https", "arguments": {"target": "api"}, "url": "https://outside.invalid"},
        ):
            reply = client.request("tools/call", **params)
            assert reply["error"] == {"code": -32602, "message": "Invalid params"}
        for tool in _ARGS:
            assert _content(client.call(tool, "unmapped-ca-private"), error=True) == {
                "status": "error", "reason": "not_configured",
            }


@pytest.mark.parametrize("path", [
    "./app.py", "sub/./app.py", "sub/../app.py", "../app.py", ".hidden.py",
    "vendor/app.py", "/root/app.py", "sub//app.py",
])
def test_invalid_manifest_is_rejected_at_startup(tmp_path, path):
    config = _registry(tmp_path.resolve(), sources={"orders": {"root": ".", "files": {path: "0" * 64}}})
    with _server(config, code=2, stderr=b"mcp: local startup or transport failure\n"):
        pass


@pytest.mark.parametrize("host", ["localhost", "https://127.0.0.1", "192.0.2.1", "::1%lo"])
def test_target_requires_numeric_loopback(tmp_path, host):
    config = _registry(tmp_path.resolve(), targets={"api": {"host": host, "port": 8443, "ca_file": "test.pem"}})
    with _server(config, script=_UNAVAILABLE_RUNTIME, code=2, stderr=b"mcp: local startup or transport failure\n"):
        pass


def test_link_escapes_are_denied_for_sources_evidence_ca_and_registry(tmp_path):
    root = tmp_path.resolve()
    (root / "real").mkdir()
    raw = b"pass\n"
    default = root / "real" / "app.py"
    default.write_bytes(raw)
    (root / "alias").symlink_to(root / "real", target_is_directory=True)
    (root / "repo").mkdir()
    (root / "repo" / "leaf.py").symlink_to(default)
    (root / "ca").mkdir()
    (root / "ca" / "test.pem").symlink_to(default)
    config = _registry(root, sources={
        "ancestor": {"root": "alias", "files": {"app.py": _hash(raw)}},
        "leaf": {"root": "repo", "files": {"leaf.py": _hash(raw)}},
    }, evidence_root="alias", evidence={"test": {"path": "app.py", "type": "source_inventory", "sha256": _hash(raw)}},
                       targets={"api": {"host": "127.0.0.1", "port": 8443, "ca_file": "test.pem"}})
    with _server(config, script=_UNAVAILABLE_RUNTIME) as client:
        client.ready()
        for tool, name in (("inventory_source", "ancestor"), ("inventory_source", "leaf"),
                           ("read_evidence", "test"), ("check_https", "api")):
            assert _content(client.call(tool, name), error=True)["reason"] in {
                "unsafe_local_input", "local_input_unavailable",
            }
    escaped = root / "registry-link.json"
    escaped.symlink_to(config)
    with _server(escaped, code=2, stderr=b"mcp: local startup or transport failure\n"):
        pass
    for anchor in ("source_root", "fixture_root"):
        with _server(config, **{anchor: root / "alias"}, code=2,
                     stderr=b"mcp: local startup or transport failure\n"):
            pass


@pytest.mark.parametrize("override", [
    {"source_root": "/outside"},
    {"sources": {"test": {"root": "../outside", "files": {"app.py": "0" * 64}}}},
    {"sources": {"test": {"root": "repo/.", "files": {"app.py": "0" * 64}}}},
    {"evidence_root": "/outside"},
    {"evidence_root": "."},
    {"evidence": {"test": {"path": "./orders.json", "type": "source_inventory", "sha256": "0" * 64}}},
    {"ca_root": "../outside"},
])
def test_registry_cannot_supply_or_escape_startup_anchors(tmp_path, override):
    config = _registry(tmp_path.resolve(), **override)
    with _server(config, code=2, stderr=b"mcp: local startup or transport failure\n"):
        pass


def test_source_limits_pins_and_preserved_relative_names(tmp_path):
    root = tmp_path.resolve()
    nested = root / "repo" / "nested"
    nested.mkdir(parents=True)
    (nested / "large.py").write_bytes(b" " * (256 * 1024 + 1))
    raw = b"from flask import Flask\napp = Flask(__name__)\n@app.get('/demo')\ndef demo(): pass\n"
    (nested / "api.py").write_bytes(raw)
    for sibling in ("unlisted.py", ".hidden.py"):
        (nested / sibling).write_bytes(b"deliberately invalid source !")
    config = _registry(root, sources={
        "big": {"root": "repo", "files": {"nested/large.py": "0" * 64}},
        "ok": {"root": "repo", "files": {"nested/api.py": _hash(raw)}},
    })
    with _server(config) as client:
        client.ready()
        report = _content(client.call("inventory_source", "ok"))["report"]
        finding, = report["findings"]
        assert report["source_files"] == {".py": 1} and report["diagnostics"] == []
        assert finding["file"] == "nested/api.py" and finding["path_fragment"] == "/demo"
        assert _content(client.call("inventory_source", "big"), error=True)["reason"] == "input_limit"
        (nested / "api.py").write_bytes(raw + b"\n")
        assert _content(client.call("inventory_source", "ok"), error=True)["reason"] == "digest_mismatch"


def test_source_too_complex_to_parse_is_incomplete_not_an_internal_error(tmp_path):
    root = tmp_path.resolve()
    (root / "repo").mkdir()
    raw = b"x = " + b"-" * 200_000 + b"1\n"  # CPython's parser reports MemoryError for this nesting.
    (root / "repo" / "deep.py").write_bytes(raw)
    config = _registry(root, sources={"deep": {"root": "repo", "files": {"deep.py": _hash(raw)}}})
    with _server(config) as client:
        client.ready()
        result = _content(client.call("inventory_source", "deep"))
        assert result["status"] == "incomplete"
        assert [row["file"] for row in result["report"]["diagnostics"]] == ["deep.py"]


def _der(tag, body):
    size = len(body)
    if size < 128:
        length = bytes([size])
    else:
        width = (size.bit_length() + 7) // 8
        length = bytes([0x80 | width]) + size.to_bytes(width, "big")
    return bytes([tag]) + length + body


def _der_int(value):
    return _der(0x02, value.to_bytes((value.bit_length() + 8) // 8, "big"))


@pytest.fixture(scope="module")
def unrelated_ca():
    # A self-signed X.509 CA for these tests only. Public Mersenne primes make
    # this deterministic key intentionally insecure for any other use.
    p, q = (1 << 1279) - 1, (1 << 2203) - 1
    modulus, exponent = p * q, 65537
    private = pow(exponent, -1, (p - 1) * (q - 1))
    signature_algorithm = _der(0x30, bytes.fromhex("06092a864886f70d01010b0500"))  # sha256WithRSAEncryption
    key_algorithm = _der(0x30, bytes.fromhex("06092a864886f70d0101010500"))  # rsaEncryption
    name = _der(0x30, _der(0x31, _der(0x30, bytes.fromhex("0603550403") + _der(0x0c, b"T19 unrelated test CA"))))
    validity = _der(0x30, _der(0x17, b"200101000000Z") + _der(0x17, b"491231235959Z"))
    key = _der(0x30, _der_int(modulus) + _der_int(exponent))
    spki = _der(0x30, key_algorithm + _der(0x03, b"\0" + key))
    extensions = _der(0xa3, _der(0x30,
        _der(0x30, bytes.fromhex("0603551d130101ff040530030101ff"))  # critical basicConstraints: CA
        + _der(0x30, bytes.fromhex("0603551d0f0101ff040403020106"))  # critical keyUsage: certSign, crlSign
        + _der(0x30, bytes.fromhex("0603551d0e") + _der(0x04, _der(0x04, hashlib.sha256(key).digest()[:20])))
    ))
    tbs = _der(0x30, _der(0xa0, _der_int(2)) + _der_int(19) + signature_algorithm
               + name + validity + name + spki + extensions)
    digest_info = bytes.fromhex("3031300d060960864801650304020105000420") + hashlib.sha256(tbs).digest()
    width = (modulus.bit_length() + 7) // 8
    padded = b"\0\x01" + b"\xff" * (width - len(digest_info) - 3) + b"\0" + digest_info
    signature = pow(int.from_bytes(padded, "big"), private, modulus).to_bytes(width, "big")
    cert = _der(0x30, tbs + signature_algorithm + _der(0x03, b"\0" + signature))
    return ssl.DER_cert_to_PEM_cert(cert).encode("ascii")


def _local_target(root, host, port, ca, *, alternate_ca=None):
    (root / "ca").mkdir()
    (root / "ca" / "fixture.pem").write_bytes(ca)
    targets = {"api": {"host": host, "port": port, "ca_file": "fixture.pem"}}
    if alternate_ca is not None:
        (root / "ca" / "unrelated.pem").write_bytes(alternate_ca)
        targets["unrelated-ca"] = {"host": host, "port": port, "ca_file": "unrelated.pem"}
    return _registry(root, targets=targets)


def test_unavailable_runtime_is_not_denial_or_a_connection(tmp_path, unrelated_ca):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        config = _local_target(tmp_path.resolve(), "127.0.0.1", listener.getsockname()[1], unrelated_ca)
        with _server(config, script=_UNAVAILABLE_RUNTIME) as client:
            client.ready()
            assert _content(client.call("check_https", "api")) == {
                "status": "inconclusive", "result": "inconclusive", "reason": "unsupported_runtime", "group": None,
            }
        assert not select.select([listener], [], [], 0)[0]


def test_invalid_ca_is_not_reported_as_unsupported_runtime(tmp_path):
    config = _local_target(tmp_path.resolve(), "127.0.0.1", 8443, b"not a PEM CA\n")
    with _server(config, script=_UNAVAILABLE_RUNTIME) as client:
        client.ready()
        assert _content(client.call("check_https", "api"), error=True) == {
            "status": "error", "reason": "invalid_ca",
        }


@pytest.mark.skipif(not hasattr(ssl.SSLContext, "set_groups") or not hasattr(ssl.SSLSocket, "group"),
                    reason="requires canonical TLS group runtime")
def test_configured_owned_loopback_measures_and_rejects_unrelated_ca(tmp_path, pq_tls_server, unrelated_ca):
    url = urlsplit(pq_tls_server.url)
    host = "127.0.0.1" if url.hostname == "localhost" else url.hostname
    assert ipaddress.ip_address(host).is_loopback and url.port is not None
    config = _local_target(tmp_path.resolve(), host, url.port, Path(pq_tls_server.ca_file).read_bytes(),
                           alternate_ca=unrelated_ca)
    with _server(config) as client:
        client.ready()
        assert _content(client.call("check_https", "api")) == {
            "status": "observed", "result": "hybrid", "reason": "negotiated", "group": "X25519MLKEM768",
        }
        assert _content(client.call("check_https", "unrelated-ca")) == {
            "status": "inconclusive", "result": "inconclusive", "reason": "certificate_verification", "group": None,
        }
