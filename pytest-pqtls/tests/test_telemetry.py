import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

from pytest_pqtls import drift, metrics, probe
from pytest_pqtls.discovery import workflow
from pytest_pqtls.metrics import classify_group, write_metrics
from pytest_pqtls.plugin import write_credentials


@pytest.mark.parametrize(("group", "expected"), [
    ("x25519", "classical"), ("X25519MLKEM768", "hybrid"), ("unknown-group", "inconclusive"),
])
def test_classification(group, expected):
    assert classify_group(group) == expected


def test_atomic_snapshot_overwrites_old_outcome(tmp_path):
    path = tmp_path / "metrics" / "api.prom"
    for result in ("classical", "hybrid"):
        write_metrics(path, "api", "ci", "deployed_endpoint", {result: 1}, 0.2)
    sample = path.read_text()
    assert 'result="hybrid"} 1' in sample
    assert 'result="classical"} 0' in sample
    assert 'result="refused"} 0' in sample
    assert sorted(path.parent.iterdir()) == [path]
    with pytest.raises(ValueError):
        write_metrics(path, 'bad"label', "ci", "deployed_endpoint", {}, 0.2)
    assert path.read_text() == sample


@pytest.mark.parametrize("check", ["deployed_endpoint", "client_fixture"])
def test_snapshot_has_one_series_per_result_in_fixed_order(tmp_path, check):
    path = tmp_path / "api.prom"
    write_metrics(path, "api", "ci", check, {"refused": 2}, 0.2)
    observations = [line for line in path.read_text().splitlines()
                    if line.startswith("pqtls_last_run_observations{")]
    labels = f'service="api",environment="ci",check="{check}"'
    assert observations == [f'pqtls_last_run_observations{{{labels},result="{result}"}} {count}'
                            for result, count in (("hybrid", 0), ("classical", 0), ("inconclusive", 0),
                                                  ("refused", 2))]


def force_x25519(context):
    """Restrict a context to X25519, or skip where this interpreter cannot."""
    if hasattr(context, "set_groups"):
        context.set_groups("X25519")
        return
    try:
        context.set_ecdh_curve("X25519")  # Python 3.10 with OpenSSL 3 rejects this name.
    except ssl.SSLError:
        pytest.skip(f"Python {sys.version_info.major}.{sys.version_info.minor} cannot restrict "
                    "a TLS context to X25519")


def helper_python(pytestconfig):
    return pytestconfig.getoption("--pqtls-python") or os.getenv("PQTLS_PYTHON") or sys.executable


@pytest.mark.parametrize(("mode", "status", "code"), [
    ("hybrid", "hybrid", 0), ("classical", "classical", 1), ("untrusted", "inconclusive", 2),
    ("tls12", "inconclusive", 2), ("wrong_hostname", "inconclusive", 2),
    ("classical_report", "classical", 0),
])
@pytest.mark.hybrid_runtime
def test_endpoint_cli(tmp_path, pytestconfig, mode, status, code):
    write_credentials(tmp_path)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    # Observe application bytes without issuing session tickets to a closing client.
    ctx.num_tickets = 0
    ctx.load_cert_chain(tmp_path / "server.pem", tmp_path / "key.pem")
    if mode == "tls12":
        ctx.maximum_version = ssl.TLSVersion.TLSv1_2
    if mode in {"classical", "classical_report"}:
        if hasattr(ctx, "set_groups"):
            ctx.set_groups("X25519")
        else:
            try:
                ctx.set_ecdh_curve("X25519")
            except ssl.SSLError:
                # Python 3.10 rejects X25519 here as an unknown group, so its server is held to P-256 instead.
                ctx.set_ecdh_curve("prime256v1")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(8)

        def serve_once():
            conn, _ = listener.accept()
            conn.settimeout(5)
            with conn:
                try:
                    with ctx.wrap_socket(conn, server_side=True) as tls:
                        assert tls.recv(1) == b"", "a probe should send no HTTP bytes"
                except ssl.SSLError:
                    if mode not in {"untrusted", "wrong_hostname", "tls12"}:
                        raise

        host = "localhost" if mode == "wrong_hostname" else "127.0.0.1"
        cmd = [helper_python(pytestconfig), "-m", "pytest_pqtls.probe",
               f"https://{host}:{listener.getsockname()[1]}/ignored",
               "--metrics-file", str(tmp_path / "api.prom"), "--service", "api", "--environment", "ci"]
        if mode != "classical_report":
            cmd.append("--require-hybrid")
        if mode != "untrusted":
            cmd.extend(["--ca-file", str(tmp_path / "ca.pem")])
        # A separate helper interpreter can load the stdlib-only probe from this wheel.
        import pytest_pqtls
        env = dict(os.environ, PYTHONPATH=str(Path(pytest_pqtls.__file__).resolve().parents[1]))
        with ThreadPoolExecutor(max_workers=1) as pool:
            served = pool.submit(serve_once)
            run = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=10)
            served.result(timeout=9)
    assert run.returncode == code, run.stderr
    payload = json.loads(run.stdout)
    assert payload["result"] == status
    assert payload["reason"] == {
        "untrusted": "certificate_verification", "wrong_hostname": "certificate_verification",
        "tls12": "tls_handshake",
    }.get(mode, "negotiated")
    assert f'result="{status}"}} 1' in (tmp_path / "api.prom").read_text()


# With an installed wheel that predates this check, skip its tests and let the rest of the file run.
needs_path_check = pytest.mark.skipif(
    not hasattr(metrics, "require_path"), reason="the installed pytest-pqtls predates the check of the metrics path")


@needs_path_check
@pytest.mark.parametrize("path", ["", "  "])
@pytest.mark.parametrize("labels", [[], ["--service", "api", "--environment", "ci"]], ids=["no labels", "labels"])
@pytest.mark.parametrize("command", ["probe", "drift"])
def test_blank_metrics_path_is_refused_before_anything_runs(tmp_path, monkeypatch, capsys, command, labels, path):
    # An unset shell variable gives an empty value. Without this error the run passes and the monitoring goes blind.
    def started(*args, **kwargs):
        pytest.fail("the check started")
    monkeypatch.setattr(socket, "create_connection", started)
    monkeypatch.setattr(drift.subprocess, "run", started)
    monkeypatch.setattr(drift, "load_baseline", started)
    arguments = {"probe": ["https://127.0.0.1:9"],
                 "drift": ["check", "--config", "nginx.conf", "--baseline", "approved.json"]}[command]
    with pytest.raises(SystemExit) as stopped:
        {"probe": probe, "drift": drift}[command].main([*arguments, *labels, "--metrics-file", path])
    shown = capsys.readouterr()
    assert stopped.value.code == 2 and shown.out == ""
    assert "--metrics-file needs the path of a file" in shown.err


@needs_path_check
@pytest.mark.parametrize("path", ["", "  "])
@pytest.mark.parametrize("command", ["probe", "drift", "workflow"])
def test_blank_ca_file_is_refused_before_anything_runs(tmp_path, monkeypatch, capsys, command, path):
    # ssl takes an empty name for "no name" and then trusts every authority that the system trusts.
    def started(*args, **kwargs):
        pytest.fail("the check started")
    monkeypatch.setattr(socket, "create_connection", started)
    monkeypatch.setattr(drift.subprocess, "run", started)
    monkeypatch.setattr(drift, "load_baseline", started)
    monkeypatch.setattr(workflow, "scan_for_cli", started)
    targets = tmp_path / "targets.json"
    targets.write_text('{"targets": [{"origin": "https://127.0.0.1:9"}]}')
    main, arguments = {
        "probe": (probe.main, ["https://127.0.0.1:9"]),
        "drift": (drift.main, ["check", "--config", "nginx.conf", "--baseline", "approved.json"]),
        "workflow": (workflow.main, [str(tmp_path), "--config", str(targets)]),
    }[command]
    with pytest.raises(SystemExit) as stopped:
        main([*arguments, "--ca-file", path])
    shown = capsys.readouterr()
    assert stopped.value.code == 2 and shown.out == ""
    assert "--ca-file needs the path of a file" in shown.err


@needs_path_check
@pytest.mark.parametrize("path", ["", "  "])
@pytest.mark.parametrize("labels", [[], ["--pqtls-service", "api", "--pqtls-environment", "ci"]],
                         ids=["no labels", "labels"])
def test_blank_metrics_path_stops_the_pytest_session(tmp_path, labels, path):
    (tmp_path / "test_clients.py").write_text("def test_client():\n    print('client started')\n")
    env = dict(os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
    env.pop("PYTEST_ADDOPTS", None)
    env.pop("PYTEST_PLUGINS", None)
    run = subprocess.run([sys.executable, "-m", "pytest", "-q", "-s", "--confcutdir", str(tmp_path),
                          "-p", "pytest_pqtls.plugin", *labels, "--pqtls-metrics-file", path, "test_clients.py"],
                         cwd=tmp_path, env=env, capture_output=True, text=True, timeout=40)
    assert run.returncode == pytest.ExitCode.USAGE_ERROR, run.stdout + run.stderr
    assert "client started" not in run.stdout
    assert "--pqtls-metrics-file needs the path of a file" in run.stderr


def assert_fixture_session(tmp_path, pytestconfig, source, *, exitstatus, counts, options=()):
    suite = tmp_path / "test_clients.py"
    suite.write_text(source)
    path = tmp_path / "client.prom"
    env = dict(os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
    env.pop("PYTEST_ADDOPTS", None)
    env.pop("PYTEST_PLUGINS", None)
    args = [sys.executable, "-m", "pytest", "-q", "--confcutdir", str(tmp_path),
            "-p", "pytest_pqtls.plugin", *options, str(suite),
            "--pqtls-python", helper_python(pytestconfig), "--pqtls-metrics-file", str(path),
            "--pqtls-service", "api", "--pqtls-environment", "ci"]
    run = subprocess.run(args, cwd=tmp_path, env=env, capture_output=True, text=True, timeout=40)
    assert run.returncode == exitstatus, run.stdout + run.stderr
    snapshot = path.read_text()
    lines = snapshot.splitlines()
    metric = 'pqtls_last_run_observations{service="api",environment="ci",check="client_fixture",'
    assert len(counts) == 4
    for result, count in zip(("hybrid", "classical", "inconclusive", "refused"), counts):
        assert metric + f'result="{result}"}} {count}' in lines, snapshot
    return run


_FIXTURE_CLIENT = """\
import ssl
from urllib.request import HTTPSHandler, ProxyHandler, build_opener

def send(server, *, classical=False):
    ctx = ssl.create_default_context(cafile=server.ca_file)
    if classical:
        ctx.set_ecdh_curve("X25519")
    opener = build_opener(ProxyHandler({}), HTTPSHandler(context=ctx))
    with opener.open(server.url, timeout=5) as response:
        assert response.status == 200
        response.read()
"""

_HYBRID_TEST = _FIXTURE_CLIENT + """
def test_hybrid(pq_tls_server):
    send(pq_tls_server)
"""


@pytest.mark.hybrid_runtime
def test_parallel_session_aggregation(tmp_path, pytestconfig):
    force_x25519(ssl.create_default_context())  # The client below runs on this interpreter.
    assert_fixture_session(tmp_path, pytestconfig, _FIXTURE_CLIENT + """
import pytest

@pytest.mark.parametrize("index", range(4))
def test_call(pq_tls_server, index):
    send(pq_tls_server, classical=(index == 0))
""", options=("-p", "xdist.plugin", "-n", "2"), exitstatus=0, counts=(3, 1, 0, 0))


@pytest.mark.hybrid_runtime
def test_worker_loss_retains_delivered_hybrid_evidence(tmp_path, pytestconfig):
    # One worker emits the hybrid teardown before it starts the crashing test.
    # The controller handles that report before the worker-down event.
    run = assert_fixture_session(tmp_path, pytestconfig, _HYBRID_TEST + """
import os

def test_worker_loss():
    os._exit(17)

def test_after_restart():
    pass
""", options=("-p", "xdist.plugin", "-n", "1", "--max-worker-restart=1"),
        exitstatus=1, counts=(1, 0, 1, 0))
    assert "crashed while running" in run.stdout
    assert "2 passed" in run.stdout


@pytest.mark.parametrize("options", [(), ("-p", "xdist.plugin", "-n", "1")], ids=["serial", "xdist"])
@pytest.mark.hybrid_runtime
def test_missing_expected_observations_mark_session_incomplete(tmp_path, pytestconfig, options):
    (tmp_path / "conftest.py").write_text("""\
import pytest

@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    report = yield
    if report.when == "teardown":
        assert [key for key, _ in report.user_properties] == ["pqtls_observations"]
        if item.originalname == "test_missing":
            report.user_properties = []
    else:
        assert not report.user_properties
    return report
""")
    assert_fixture_session(tmp_path, pytestconfig, _HYBRID_TEST + """
import pytest

@pytest.mark.parametrize("index", range(2))
def test_missing(pq_tls_server, index):
    pass
""", options=options, exitstatus=0, counts=(1, 0, 1, 0))


@pytest.mark.hybrid_runtime
def test_serial_unrelated_failure_preserves_complete_evidence(tmp_path, pytestconfig):
    run = assert_fixture_session(tmp_path, pytestconfig, _HYBRID_TEST + """
def test_unrelated_failure(pytestconfig):
    node_down = getattr(pytestconfig.hook, "pytest_testnodedown", None)
    assert node_down is None or not node_down.has_spec()
    assert False, "ordinary unrelated assertion failure"
""", exitstatus=1, counts=(1, 0, 0, 0))
    assert "AssertionError: ordinary unrelated assertion failure" in run.stdout


@pytest.mark.hybrid_runtime
def test_fixture_session_records_missing_evidence_separately(tmp_path, pytestconfig):
    assert_fixture_session(tmp_path, pytestconfig, """\
def test_idle(pq_tls_server):
    assert pq_tls_server.observed_groups == {}
""", exitstatus=0, counts=(0, 0, 1, 0))
