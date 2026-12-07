import json
from pathlib import Path
import ssl
import stat
import textwrap
from types import SimpleNamespace

import pytest

from pytest_pqtls import probe
from pytest_pqtls.discovery import scan, workflow


def put(root, path, source):
    dest = root / path
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(textwrap.dedent(source), encoding="utf-8")


def test_scan_skips_windows_reparse_entries(tmp_path, monkeypatch, capsys):
    root = tmp_path.resolve()
    source = """
        import hashlib
        from fastapi import FastAPI
        app = FastAPI()

        @app.get("/example")
        def route():
            return hashlib.sha256(b"example")
    """
    infra = json.dumps({
        "resource": {"google_compute_ssl_policy": {"edge": {"post_quantum_key_exchange": "ENABLED"}}}
    })
    for name in ("ordinary", "marked/child", "marked-file"):
        put(root, f"{name}.py", source)
        put(root, f"{name}.tf.json", infra)
    masked = {root / "marked", root / "marked-file.py", root / "marked-file.tf.json"}
    original_lstat = Path.lstat

    def attribute_lstat(path):
        info = original_lstat(path)
        if path in masked:
            return SimpleNamespace(st_mode=info.st_mode, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
        return info

    monkeypatch.setattr(Path, "lstat", attribute_lstat)
    assert scan.main([str(root), "--no-progress", "--crypto-inventory", "--infra-inventory"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["source_files"] == {".py": 1}
    assert [finding["file"] for finding in report["findings"]] == ["ordinary.py"]
    assert [finding["file"] for finding in report["crypto_inventory"]["findings"]] == ["ordinary.py"]
    assert [finding["file"] for finding in report["infra_inventory"]["findings"]] == ["ordinary.tf.json"]


def test_python_frameworks_without_import_or_connect(tmp_path, monkeypatch):
    def no_connection(*args):
        pytest.fail("offline inventory opened a connection")
    monkeypatch.setattr(probe.socket, "socket", no_connection)
    put(tmp_path, "app/routers.py", "from fastapi import APIRouter\napi = APIRouter(prefix='/v1')")
    put(tmp_path, "app/routes.py", '''
        from .routers import api
        import os
        import httpx as http
        from flask import Blueprint as BP
        from django.urls import include, path, re_path
        raise RuntimeError("source must never be imported")
        bp = BP("p", __name__)
        @api.get("/orders")
        @bp.route("/checkout", methods=["POST"])
        def index():
            with http.Client(base_url=os.getenv("BILLING_URL")) as c:
                c.get("/pay")
            http.get("https://Billing.example:443/a?secret=mysecret")
            http.get("https://user:password@other.example/")
            other.get("https://unrelated.example")
        urlpatterns = [path("store/", include("store.urls")), path("new/", index),
                       re_path(r"^old/$", index)]
    ''')
    rows = scan.scan(tmp_path)["findings"]
    assert {(f["framework"], f["path_fragment"]) for f in rows if f["kind"] == "route"} == {
        ("FastAPI", "/orders"), ("Flask", "/checkout"), ("Django", "new/"), ("Django", "^old/$")}
    outbound = [f for f in rows if f["kind"] == "outbound"]
    assert [(f["origin"], f["env_key"]) for f in outbound] == [
        (None, "BILLING_URL"), ("https://billing.example", None), (None, None)]
    assert "mysecret" not in repr(rows) and "password" not in repr(rows)


@pytest.mark.parametrize(("filename", "source", "expected"), [
    ("Order.java", '''
        import org.springframework.web.bind.annotation.*;
        import org.springframework.web.client.RestTemplate;
        @RequestMapping("/service") public class Order {
          private final RestTemplate payments;
          /* @GetMapping("/bogus") */
          @GetMapping(path={"/one", "/two"})
          String list() { return payments.getForObject("https://pay.example/list", String.class); }
        }
    ''', {("Spring", "/one", None, None), ("Spring", "/two", None, None),
          ("RestTemplate", None, "https://pay.example", None)}),
    ("Order.kt", '''
        import org.springframework.web.bind.annotation.GetMapping as Get
        import org.springframework.web.reactive.function.client.WebClient
        class Order {
          val client = WebClient.builder().baseUrl(System.getenv("BILLING_URL")).build()
          // @Get("/ignored")
          @Get("/orders")
          fun get() = client.get().uri("https://pay.example/v1").retrieve()
        }
    ''', {("Spring", "/orders", None, None), ("WebClient", None, None, "BILLING_URL"),
          ("WebClient", None, "https://pay.example", None)}),
])
def test_spring_languages(tmp_path, filename, source, expected):
    put(tmp_path, filename, source)
    rows = scan.scan(tmp_path)["findings"]
    assert {(r["framework"], r["path_fragment"], r["origin"], r["env_key"]) for r in rows} == expected
    assert len(rows) == len(expected)


def test_targets_deduplicate_and_link(monkeypatch, tmp_path):
    put(tmp_path, "orders/app.py", '''
        from fastapi import FastAPI
        import requests, os
        app = FastAPI()
        @app.get("/new")
        @app.get("/old")
        def order():
            requests.get("https://PAY.example:443/v1")
            requests.get(os.environ["PAY_API"])
            requests.get("https://unknown.example")
            requests.get(url_from_runtime())
    ''')
    config = {"targets": [
        {"origin": "https://default.example", "route_roots": ["."]},
        {"origin": "https://pay.example:443", "route_roots": ["orders"], "env_keys": ["PAY_API"]}]}
    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps(config))
    calls = []
    def check(host, port, ca, timeout):
        calls.append((host, port))
        return "hybrid", "negotiated", "X25519MLKEM768"
    monkeypatch.setattr(probe, "check_endpoint", check)
    report = workflow.run(scan.scan(tmp_path), workflow.load_targets(cfg), None, 1, {})
    assert calls == [("pay.example", 443)]
    assert report["unmatched_configured_origins"] == ["https://default.example"]
    assert [r["targets"] for r in report["findings"]] == [["https://pay.example"]] * 4 + [[], []]
    assert [r["unresolved_reason"] for r in report["findings"][-2:]] == [
        "origin_not_configured", "destination_unresolved"]
    assert workflow.gate(report) == 2


def test_scan_diagnostics_and_symlinks(tmp_path):
    put(tmp_path, "nested/bad.py", "def unfinished(")
    (tmp_path / "link.py").symlink_to(tmp_path / "nested/bad.py")
    put(tmp_path, "target/skip.py", "?")
    inventory = scan.scan(tmp_path)
    assert inventory["source_files"] == {".py": 1}
    assert inventory["diagnostics"] == [{"file": "nested/bad.py", "reason": "SyntaxError"}]
    assert workflow.gate(workflow.run(inventory, {}, None, 1, {})) == 2


@pytest.mark.parametrize("target", [
    {"origin": "http://localhost"}, {"origin": "https://user@localhost"},
    {"origin": "https://localhost?q=1"}, {"origin": "https://localhost", "route_roots": ["../outside"]},
    {"origin": "https://localhost/path"}, {"origin": "https://localhost:65536"},
    {"origin": "https://localhost", "env_keys": "API"}])
def test_invalid_deployment_config(tmp_path, target):
    cfg = tmp_path / "deploy.json"
    cfg.write_text(json.dumps({"targets": [target]}))
    with pytest.raises(ValueError):
        workflow.load_targets(cfg)


def test_gate_outcomes():
    base = {"diagnostics": [], "unresolved_findings": 0}
    for result, code in [("hybrid", 0), ("classical", 1), ("inconclusive", 2)]:
        assert workflow.gate({**base, "endpoint_checks": {"https://local": {"result": result}}}) == code


@pytest.mark.skipif(not hasattr(ssl.SSLSocket, "group"), reason="requires TLS group introspection")
def test_cli_scan_and_real_handshake(tmp_path, pq_tls_server, capsys):
    put(tmp_path, "views.py", '''
        from flask import Flask
        app = Flask(__name__)
        @app.get("/health")
        @app.get("/orders")
        def health():
            pass
    ''')
    cfg = tmp_path / "deploy.json"
    cfg.write_text(json.dumps({"targets": [{"origin": pq_tls_server.url, "route_roots": ["."]}]}))
    assert workflow.main([str(tmp_path), "--config", str(cfg), "--ca-file", str(pq_tls_server.ca_file),
                          "--require-hybrid"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert len(report["findings"]) == 2
    assert list(report["endpoint_checks"].values()) == [
        {"result": "hybrid", "reason": "negotiated", "group": "X25519MLKEM768"}]


def test_spring_webclient_relative_and_dynamic_uris(tmp_path):
    put(tmp_path, "Orders.kt", '''
        import org.springframework.web.reactive.function.client.WebClient
        class Orders {
          val wc: WebClient = WebClient.create("https://billing.example")
          fun get() = wc.get().uri("/orders").retrieve()
          fun dynamic(url: String) = wc.get().uri(url).retrieve()
        }
    ''')
    rows = scan.scan(tmp_path)["findings"]
    assert [(r["declaration"], r["origin"]) for r in rows] == [
        ("create", "https://billing.example"), ("uri", "https://billing.example"), ("uri", None)]


def test_overlapping_route_roots_and_ambiguous_env():
    from pathlib import PurePosixPath
    targets = {"https://one": ([PurePosixPath("svc")], {"API"}),
               "https://two": ([PurePosixPath("svc")], {"API"})}
    assert workflow.match({"kind": "route", "file": "svc/api.py"}, targets) == (sorted(targets), None)
    assert workflow.match({"kind": "outbound", "origin": None, "env_key": "API"}, targets) == (
        [], "ambiguous_env_mapping")


@pytest.mark.skipif(not hasattr(ssl.SSLSocket, "group"), reason="requires TLS group introspection")
@pytest.mark.parametrize(("trusted", "exit_code", "result"), [(True, 1, "classical"), (False, 2, "inconclusive")])
def test_real_classical_or_untrusted(tmp_path, capsys, trusted, exit_code, result):
    from concurrent.futures import ThreadPoolExecutor
    import socket
    import trustme

    ca = trustme.CA()
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.num_tickets = 0
    ctx.set_groups("X25519")
    ca.issue_cert("127.0.0.1").configure_cert(ctx)
    ca.cert_pem.write_to_path(tmp_path / "ca.pem")
    put(tmp_path, "app.py", "from django.urls import path\nurlpatterns = [path('pay/', view)]")
    with socket.socket() as listener, ThreadPoolExecutor(max_workers=1) as pool:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(4)
        def accept():
            raw, _ = listener.accept()
            with raw:
                try:
                    with ctx.wrap_socket(raw, server_side=True) as tls:
                        assert tls.recv(1) == b""
                except ssl.SSLError:
                    if trusted:
                        raise
        future = pool.submit(accept)
        origin = f"https://127.0.0.1:{listener.getsockname()[1]}"
        cfg = tmp_path / "cfg.json"
        cfg.write_text(json.dumps({"targets": [{"origin": origin, "route_roots": ["."]}]}))
        args = ["--ca-file", str(tmp_path / "ca.pem")] if trusted else []
        assert workflow.main([str(tmp_path), "--config", str(cfg), "--require-hybrid", *args]) == exit_code
        future.result(timeout=5)
    item = json.loads(capsys.readouterr().out)["endpoint_checks"][origin]
    assert item["result"] == result
    assert ((item["group"] or "").lower(), item["reason"]) == (
        ("x25519", "negotiated") if trusted else ("", "certificate_verification"))
