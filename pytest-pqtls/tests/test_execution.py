"""Public execution modes, retry boundaries, crash replay and real loopback TLS."""
from contextlib import contextmanager
import errno
import io
import json
import os
from pathlib import Path
import select
import signal
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from pytest_pqtls import drift, jobqueue, jobs, plugin, probe, retries, runner


def event(name="one", kind="deploy.finished"):
    return {"id": name, "type": kind}


def config(tmp_path):
    spec = {"kind": "drift", "args": ["--baseline", "absent", "--config", "nginx.conf"]}
    contents = {"targets": {"a": spec, "b": spec}, "events": {"deploy.finished": ["a"], "reload": ["a", "b"]}}
    path = tmp_path / "jobs.json"
    path.write_text(json.dumps(contents))
    return path


def test_nested_policy_precedence(tmp_path):
    path = config(tmp_path)
    data = json.loads(path.read_text())
    data["retry"] = {"retries": 4, "operations": {"config": {"delay": 2}}, "reason_limits": {"timeout": 1}}
    data["check_types"] = {"drift": {"factor": 3, "retries": 2}}
    data["targets"]["a"]["retry"] = {"retries": 3, "operations": {"config": {"retries": 0}}}
    path.write_text(json.dumps(data))
    _, targets = jobs.read_config(path)
    assert targets["a"]["retry"] == {"retries": 3, "factor": 3, "reason_limits": {"timeout": 1},
                                     "operations": {"config": {"delay": 2, "retries": 0}}}
    assert targets["b"]["retry"]["retries"] == 2


@pytest.mark.parametrize("bad", [{"retries": True}, {"retries": -1}, {"delay": float("inf")}, {"cap": 10**400},
                                 {"factor": .9}, {"jitter": 1.1}, {"reason_limits": {"negotiated": 1}},
                                 {"operations": {"typo": {}}}, {"operations": {"probe": {"operations": {}}}}])
def test_bad_policy_rejected(bad):
    with pytest.raises(ValueError):
        retries.validate(bad)


def test_backoff_reason_cap_and_diagnostics(monkeypatch, capsys):
    sleep = Mock()
    monkeypatch.setattr(retries.time, "sleep", sleep)
    monkeypatch.setattr(retries.random, "random", lambda: .5)
    results = iter(["dns", "timeout", "timeout", "timeout", "hybrid"])
    policy = {"retries": 8, "delay": 2, "factor": 2, "cap": 3, "jitter": .5, "reason_limits": {"timeout": 2}}
    assert retries.retry(policy, "probe", lambda: next(results), lambda value: value) == "timeout"
    assert [args[0] for args, _ in sleep.call_args_list] == [1.5, 2.25, 2.25]
    records = [json.loads(s) for s in capsys.readouterr().err.splitlines()]
    assert [r["level"] for r in records] == ["warning"] * 3 + ["error"]
    assert records[-1]["attempts"] == 4


def test_cli_override_keeps_reason_caps(tmp_path, monkeypatch):
    monkeypatch.setenv("PQTLS_RETRY_JSON", '{"operations":{"probe":{"retries":4}},"reason_limits":{"dns":1}}')
    path = tmp_path / "policy.json"
    path.write_text('{"delay":0,"retries":1}')
    settings = retries.load_policy(path, 2)
    assert (settings["retries"], settings["operations"]["probe"]["retries"], settings["reason_limits"]) == (2, 2, {"dns": 1})


def test_invalid_environment_policy_names_its_source(monkeypatch):
    monkeypatch.setenv("PQTLS_RETRY_JSON", '{"retries": "2"}')
    with pytest.raises(ValueError, match=r"^PQTLS_RETRY_JSON: retries must be a nonnegative integer$"):
        retries.load_policy()
    monkeypatch.setenv("PQTLS_RETRY_JSON", "{")
    with pytest.raises(ValueError, match=r"^PQTLS_RETRY_JSON: "):
        retries.load_policy()


# Shortest unique prefixes in the probe and drift parsers: --retri (--retries), --retry (--retry-config).
_RESERVED_SPELLINGS = ["--retri", "--retrie", "--retries", "--retri=1", "--retry", "--retry-", "--retry-c",
                       "--retry-config", "--retry-config=x", "--pqtls-retry-config", "--pqtls-helper-retries"]


@pytest.mark.parametrize("kind", ["probe", "drift"])
@pytest.mark.parametrize("spelling", _RESERVED_SPELLINGS)
def test_registry_rejects_managed_retry_option_abbreviations(tmp_path, kind, spelling):
    path = config(tmp_path)
    data = json.loads(path.read_text())
    data["targets"]["a"] = {"kind": kind, "args": ["https://example.test", spelling, "1"]}
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="configure managed retries"):
        jobs.read_config(path)


@pytest.mark.parametrize("spelling", ["--retr", "--re", "--req", "--require-hybrid"])
def test_registry_keeps_other_options(tmp_path, spelling):
    path = config(tmp_path)
    data = json.loads(path.read_text())
    data["targets"]["a"] = {"kind": "probe", "args": ["https://example.test", spelling]}
    path.write_text(json.dumps(data))
    assert jobs.read_config(path)[1]["a"]["args"][1] == spelling


@pytest.mark.parametrize(("spelling", "parsed"), [("--retri", True), ("--retry", True), ("--retr", False)])
def test_reserved_prefixes_match_what_argparse_accepts(tmp_path, monkeypatch, capsys, spelling, parsed):
    # The registry guard must cover exactly the abbreviations the child parsers resolve.
    policy = tmp_path / "retry.json"
    policy.write_text("{}")
    value = str(policy) if spelling == "--retry" else "0"
    monkeypatch.setattr(probe, "check_endpoint", lambda *args: ("hybrid", "negotiated", "X25519MLKEM768"))
    drift_args = ["check", "--config", "nginx.conf", "--baseline", str(tmp_path / "absent.json"), spelling, value]
    for main, args, code in [(probe.main, ["https://example.test", spelling, value], 0), (drift.main, drift_args, 2)]:
        if parsed:
            assert main(args) == code
        else:
            with pytest.raises(SystemExit) as exc:
                main(args)
            assert exc.value.code == 2 and "ambiguous option" in capsys.readouterr().err
    capsys.readouterr()


@pytest.mark.parametrize("value,exit_code", [(("classical", "negotiated", "X25519"), 1),
                                            (("inconclusive", "certificate_verification", None), 2)])
def test_retry_cannot_replace_terminal_observation(monkeypatch, value, exit_code, capsys):
    check = Mock(side_effect=[value, ("hybrid", "negotiated", "X25519MLKEM768")])
    monkeypatch.setattr(probe, "check_endpoint", check)
    assert probe.main(["https://example.test", "--retries", "9", "--require-hybrid"]) == exit_code
    assert check.call_count == 1
    assert json.loads(capsys.readouterr().out)["reason"] == value[1]


def test_drift_retries_only_the_failed_offer(monkeypatch):
    monkeypatch.setattr(ssl, "SSLSocket", SimpleNamespace(group=True))
    monkeypatch.setattr(ssl, "SSLContext", SimpleNamespace(set_groups=True))
    handshakes = Mock(side_effect=[
        {"outcome": "unknown", "reason": "timeout"}, {"outcome": "accepted", "group": drift.HYBRID},
        {"outcome": "accepted", "group": "X25519"}, {"outcome": "rejected"}])
    monkeypatch.setattr(drift, "handshake", handshakes)
    args = SimpleNamespace(connect_ip="127.0.0.1", timeout=1, ca_file=None,
                           retry_policy={"operations": {"hybrid_capable": {"retries": 1, "delay": 0}}})
    result = drift.endpoint_result({"origin": "https://example.test", "policy": "require-hybrid"}, args)
    assert result["status"] == "drift" and handshakes.call_count == 4
    assert result["probes"]["classical_only"]["status"] == "drift"


def test_helper_setup_retry_never_replays_test_body(monkeypatch):
    attempts, closed = [], []
    @contextmanager
    def server(python):
        attempts.append(python)
        if len(attempts) == 1:
            raise plugin.HelperTransient("helper_busy", "busy")
        try:
            yield "ready"
        finally:
            closed.append(True)
    monkeypatch.setattr(plugin, "local_server", server)
    with pytest.raises(AssertionError, match="application test"):
        with plugin.fixture_server("python", {"retries": 9, "delay": 0}) as s:
            assert s == "ready"
            raise AssertionError("application test")
    assert len(attempts) == 2 and closed == [True]


def test_transient_and_permanent_publication_errors():
    call = Mock(side_effect=[OSError(errno.EAGAIN, "busy"), 17])
    assert retries.io_call({"retries": 1, "delay": 0}, "metrics", call) == 17
    permanent = Mock(side_effect=PermissionError(errno.EACCES, "denied"))
    with pytest.raises(PermissionError):
        retries.io_call({"retries": 5}, "metrics", permanent)
    assert permanent.call_count == 1


def test_queue_admission_dedup_and_result_after_reopen(tmp_path):
    path = tmp_path / "queue.db"
    registry = jobs.read_config(config(tmp_path))
    item = event(kind="reload")
    specs = jobs.resolve_event(item, registry)
    with jobqueue.database(path) as db:
        with pytest.raises(jobqueue.QueueError, match="queue_full"):
            jobqueue.enqueue(db, item, specs, 1)
        assert db.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 0
        assert jobqueue.enqueue(db, item, specs, 2) == "queued"
        assert jobqueue.enqueue(db, item, specs, 2) == "duplicate"
        with pytest.raises(jobqueue.QueueError, match="id_conflict"):
            jobqueue.enqueue(db, event(), specs[:1], 10)
        originally = jobqueue.take(db)
        assert originally["target"] == "a"
    with jobqueue.database(path) as db:
        replay, = jobqueue.recover(db, 1)
        assert replay["code"] == "interrupted_job_requeued"
        row = jobqueue.take(db)
        assert row["seq"] == originally["seq"]
        exhausted, = jobqueue.recover(db, 1)
        assert exhausted["reason"] == "interrupted_job_budget_exhausted"
        second = jobqueue.take(db)
        jobqueue.finish(db, second, {"exit_code": 0})
    with jobqueue.database(path) as db:
        assert [j["starts"] for j in jobqueue.lookup(db, "one")] == [2, 1]
        assert list(jobqueue.recover(db, 10)) == [] and jobqueue.take(db) is None
        assert jobqueue.prune(db, 3600) == 0
        assert jobqueue.prune(db, 0) == 1


def test_worker_lock_prevents_second_worker(tmp_path):
    path = tmp_path / "work.db"
    with jobqueue.worker_lock(path):
        with pytest.raises(jobqueue.QueueError):
            with jobqueue.worker_lock(path):
                pytest.fail("overlapping workers")
    with jobqueue.worker_lock(path):
        pass


def test_batch_handles_individual_errors_and_flushes_tail(tmp_path, monkeypatch, capsys):
    path = config(tmp_path)
    q = str(tmp_path / "q.db")
    lines = [json.dumps(event("one")), "broken", json.dumps(event("two"))]
    monkeypatch.setattr(sys, "stdin", io.StringIO("\n".join(lines)))
    assert runner.main(["batch", "--config", str(path), "--batch-size", "2", "--queue", q]) == 2
    batches = [json.loads(line)["events"] for line in capsys.readouterr().out.splitlines()]
    assert [len(b) for b in batches] == [2, 1]
    assert [group[0]["status"] for b in batches for group in b] == ["queued", "error", "queued"]
    assert runner.main(["work", "--queue", q, "--limit", "1"]) == 2
    result = json.loads(capsys.readouterr().out)
    assert result["id"] == "one" and result["status"] == "inconclusive"
    assert runner.main(["result", "--queue", q, "--id", "two"]) == 0
    assert json.loads(capsys.readouterr().out)["jobs"][0]["state"] == "pending"


def test_stream_delivers_before_eof(tmp_path):
    path = config(tmp_path)
    with subprocess.Popen([sys.executable, "-m", "pytest_pqtls.runner", "stream", "--config", str(path),
                           "--queue", str(tmp_path / "q.db")], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True) as child:
        try:
            child.stdin.write(json.dumps(event()) + "\n")
            child.stdin.flush()
            assert select.select([child.stdout], [], [], 5)[0]
            assert json.loads(child.stdout.readline())["status"] == "queued"
            child.stdin.close()
            assert child.wait(5) == 0
        finally:
            if child.poll() is None:
                child.kill()


def test_event_rejects_unspecified_target_and_arguments(tmp_path):
    reg = jobs.read_config(config(tmp_path))
    for value in [dict(event(), args=["--some-option"]), event(kind="unknown"), event("id with spaces")]:
        with pytest.raises(ValueError):
            jobs.resolve_event(value, reg)


def test_managed_job_deadline(tmp_path):
    cfg = config(tmp_path)
    _, registry = jobs.read_config(cfg)
    result = jobs.execute("one", "a", dict(registry["a"], deadline=.0001))
    assert (result["status"], result["reason"], result["exit_code"]) == ("error", "job_deadline", 2)


@pytest.mark.parametrize("child_code,observation,options,diagnostic,expected", [
    pytest.param(-15, "classical", (), None, ("error", "error", 2, "check_failed"), id="signaled"),
    pytest.param(7, "classical", (), None, ("error", "error", 2, "check_failed"), id="unexpected-exit"),
    pytest.param(None, "classical", (), None, ("error", "error", 2, "job_deadline"), id="deadline-after-json"),
    pytest.param(0, None, (), None, ("error", "error", 2, "check_failed"), id="missing-json"),
    pytest.param(2, "classical", ("--metrics-file", "snapshot.prom"), None,
                 ("error", "error", 2, "check_failed"), id="incomplete-after-json"),
    pytest.param(2, "classical", ("--metrics-file", "snapshot.prom"), "metrics_write_failed",
                 ("error", "error", 2, "metrics_write_failed"), id="metrics-write-failed"),
    pytest.param(0, "classical", ("--require-hybrid",), None, ("error", "error", 2, "check_failed"),
                 id="enforced-classical-wrong-exit"),
    pytest.param(1, "classical", (), None, ("error", "error", 2, "check_failed"),
                 id="monitoring-classical-wrong-exit"),
    pytest.param(0, "hybrid", (), None, ("hybrid", "info", 0, None), id="hybrid"),
    pytest.param(0, "classical", ("--",), None, ("classical", "warning", 0, None), id="monitoring-classical"),
    pytest.param(1, "classical", ("--req",), None, ("classical", "warning", 1, None), id="enforced-classical"),
    pytest.param(0, "inconclusive", (), None, ("inconclusive", "error", 2, None), id="monitoring-inconclusive"),
])
def test_managed_verdict_inline_and_queued(
    tmp_path, monkeypatch, capsys, child_code, observation, options, diagnostic, expected
):
    path = config(tmp_path)
    cfg = json.loads(path.read_text())
    cfg["targets"]["a"] = {"kind": "probe", "args": ["--service", "api", "--environment", "ci",
                                                    *options, "https://example.test"]}
    path.write_text(json.dumps(cfg))
    evidence = None if observation is None else {
        "result": observation, "duration_seconds": .01,
        "reason": "unsupported_runtime" if observation == "inconclusive" else "negotiated",
        "group": {"hybrid": "X25519MLKEM768", "classical": "X25519"}.get(observation),
    }
    diagnostics = [{"level": "error", "code": diagnostic}] if diagnostic else []
    stdout = json.dumps(evidence) + "\n" if evidence is not None else ""
    stderr = "\n".join(map(json.dumps, diagnostics))
    if child_code is None:
        child = Mock(side_effect=subprocess.TimeoutExpired("probe", 1, output=stdout.encode()))
    else:
        child = Mock(return_value=subprocess.CompletedProcess("probe", child_code, stdout, stderr))
    monkeypatch.setattr(jobs.subprocess, "run", child)

    item = event()
    trigger = ["trigger", "--config", str(path), "--type", item["type"], "--id", item["id"]]
    assert runner.main(trigger) == expected[2]
    inline = json.loads(capsys.readouterr().out)
    assert (inline["status"], inline["level"], inline["exit_code"], inline.get("reason")) == expected
    assert inline.get("child_exit_code") == child_code
    assert inline.get("evidence") == evidence
    assert inline["diagnostics"] == diagnostics

    queue = ["--queue", str(tmp_path / "q.db")]
    assert runner.main([*trigger, *queue]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "queued"
    assert runner.main(["work", *queue]) == expected[2]
    assert json.loads(capsys.readouterr().out) == inline
    assert runner.main(["result", *queue, "--id", item["id"]]) == 0
    saved, = json.loads(capsys.readouterr().out)["jobs"]
    assert saved["state"] == "done" and saved["result"] == inline


@pytest.mark.parametrize(("failed_publication", "expected_exit"), [(False, 1), (True, 2)])
def test_managed_fixture_verdict_preserves_raw_exit_on_metrics_failure(
    tmp_path, monkeypatch, capsys, failed_publication, expected_exit
):
    path = config(tmp_path)
    cfg = json.loads(path.read_text())
    cfg["targets"]["a"] = {"kind": "fixture", "args": ["tests", "--pqtls-metrics-file", "snapshot.prom"]}
    path.write_text(json.dumps(cfg))
    diagnostics = [{"level": "error", "code": "metrics_write_failed", "errno": errno.EISDIR}]
    emitted = json.dumps(diagnostics[0]) if failed_publication else ""
    if sys.platform == "linux":
        monkeypatch.setattr(jobs, "_run_managed_fixture", Mock(return_value=(1, "1 failed", emitted, False, None)))
    else:
        child = subprocess.CompletedProcess("pytest", 1, "1 failed", emitted)
        monkeypatch.setattr(jobs.subprocess, "run", Mock(return_value=child))

    trigger = ["trigger", "--config", str(path), "--type", "deploy.finished", "--id", "one"]
    assert runner.main(trigger) == expected_exit
    inline = json.loads(capsys.readouterr().out)
    assert inline["status"] == ("error" if failed_publication else "failed")
    assert inline["level"] == ("error" if failed_publication else "warning")
    assert inline.get("reason") == ("metrics_write_failed" if failed_publication else None)
    assert inline["diagnostics"] == (diagnostics if failed_publication else [])
    assert inline["exit_code"] == expected_exit
    assert inline["pytest_exit_code"] == inline["child_exit_code"] == 1
    assert inline["summary"] == "1 failed"

    queue = ["--queue", str(tmp_path / "q.db")]
    assert runner.main([*trigger, *queue]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "queued"
    assert runner.main(["work", *queue]) == expected_exit
    assert json.loads(capsys.readouterr().out) == inline
    assert runner.main(["result", *queue, "--id", "one"]) == 0
    saved, = json.loads(capsys.readouterr().out)["jobs"]
    assert saved["state"] == "done" and saved["result"] == inline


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


def helper_env():
    # The runner and probe are stdlib-only, so a bare helper interpreter can load them from here.
    source = str(Path(plugin.__file__).resolve().parents[1])
    return dict(os.environ, PYTHONPATH=os.pathsep.join(filter(None, (source, os.environ.get("PYTHONPATH")))))


@pytest.mark.hybrid_runtime
def test_real_retry_then_verified_classical_evidence(pytestconfig, tmp_path):
    python = pytestconfig.getoption("--pqtls-python") or os.getenv("PQTLS_PYTHON") or sys.executable
    plugin.write_credentials(tmp_path)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ctx.maximum_version = ssl.TLSVersion.TLSv1_3
    force_x25519(ctx)
    ctx.load_cert_chain(tmp_path / "server.pem", tmp_path / "key.pem")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(8)
        seen = []
        def serve():
            # Hold the first connection open without answering. Negotiate on the retry.
            with listener.accept()[0] as first, listener.accept()[0] as second:
                seen.append(first.getpeername())
                second.settimeout(3)
                with ctx.wrap_socket(second, server_side=True):
                    seen.append("classical")
        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        origin = f"https://127.0.0.1:{listener.getsockname()[1]}"
        spec = {"kind": "probe", "args": [origin, "--ca-file", "ca.pem", "--timeout", ".35", "--require-hybrid"]}
        cfg = {"retry": {"retries": 4, "delay": 0}, "targets": {"api": spec}, "events": {"reload": ["api"]}}
        path = tmp_path / "checks.json"
        path.write_text(json.dumps(cfg))
        run = subprocess.run([python, "-m", "pytest_pqtls.runner", "trigger", "--type", "reload", "--id", "deploy-38",
                              "--config", str(path)], timeout=12, capture_output=True, text=True,
                             env=helper_env())
        thread.join(timeout=8)
    report = json.loads(run.stdout)
    assert seen[-1] == "classical"
    assert run.returncode == 1 and report["evidence"]["group"].upper() == "X25519"
    assert [item["reason"] for item in report["diagnostics"]] == ["timeout"]


@pytest.mark.hybrid_runtime
def test_worker_death_releases_lock_and_respects_zero_crash_budget(tmp_path, pytestconfig):
    python = pytestconfig.getoption("--pqtls-python") or os.getenv("PQTLS_PYTHON") or sys.executable
    cmd = [python, "-m", "pytest_pqtls.runner"]
    env = helper_env()
    path = tmp_path / "jobs.json"
    dbfile = str(tmp_path / "queue.sqlite")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(8)
        port = listener.getsockname()[1]
        spec = {"kind": "probe", "args": [f"https://127.0.0.1:{port}", "--timeout", "2"]}
        path.write_text(json.dumps({"targets": {"api": spec}, "events": {"reload": ["api"]}}))
        submit = [*cmd, "trigger", "--type", "reload", "--id", "reload-1", "--config", str(path), "--queue", dbfile]
        assert json.loads(subprocess.check_output(submit, env=env))["status"] == "queued"
        with subprocess.Popen([*cmd, "work", "--queue", dbfile], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, env=env) as worker:
            try:
                # The child has opened a live connection, so the job is in flight.
                with listener.accept()[0]:
                    worker.kill()
                    worker.wait(3)
            finally:
                if worker.poll() is None:
                    worker.kill()
    restarted = subprocess.run([*cmd, "work", "--queue", dbfile, "--crash-retries", "0"],
                               capture_output=True, timeout=5, env=env)
    assert restarted.returncode == 2
    assert json.loads(restarted.stdout)["reason"] == "interrupted_job_budget_exhausted"
    assert json.loads(subprocess.check_output(submit, env=env))["status"] == "duplicate"
    saved = json.loads(subprocess.check_output([*cmd, "result", "--queue", dbfile, "--id", "reload-1"], env=env))
    item, = saved["jobs"]
    assert item["state"] == "done" and item["starts"] == 1 and item["result"]["exit_code"] == 2


def test_concurrent_producers_deduplicate(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    dbfile = str(tmp_path / "many.db")
    with jobqueue.database(dbfile):
        pass
    peers = threading.Barrier(6)
    def admit(_):
        peers.wait(timeout=5)
        with jobqueue.database(dbfile) as db:
            return jobqueue.enqueue(db, event(), [("api", {"kind": "probe"})], 1)
    with ThreadPoolExecutor(max_workers=6) as pool:
        result = list(pool.map(admit, range(6)))
    assert result.count("queued") == 1 and result.count("duplicate") == 5


def test_snapshot_failure_retains_classical_evidence(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(probe, "check_endpoint", lambda *a: ("classical", "negotiated", "X25519"))
    path = tmp_path / "occupied"
    path.mkdir()
    assert probe.main(["https://example.test", "--metrics-file", str(path), "--service", "api",
                       "--environment", "ci", "--retries", "2", "--require-hybrid"]) == 2
    seen = capsys.readouterr()
    assert json.loads(seen.out)["result"] == "classical"
    assert json.loads(seen.err)["code"] == "metrics_write_failed"


@pytest.mark.parametrize("body,status,code", [("pass", "passed", 0), ("assert False", "failed", 1)])
@pytest.mark.hybrid_runtime
def test_event_triggered_fixture_reports_suite_outcome(tmp_path, body, status, code, capsys, pytestconfig, monkeypatch):
    python = pytestconfig.getoption("--pqtls-python") or os.getenv("PQTLS_PYTHON") or sys.executable
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    monkeypatch.setenv("TMPDIR", str(scratch))
    (tmp_path / "test_app.py").write_text(f"def test_app(pq_tls_server):\n    assert pq_tls_server.url\n    {body}\n")
    spec = {"kind": "fixture", "args": ["test_app.py", "--pqtls-python", python], "retry": {"retries": 3}}
    path = tmp_path / "checks.json"
    path.write_text(json.dumps({"targets": {"client": spec}, "events": {"ci.test": ["client"]}}))
    assert runner.main(["trigger", "--config", str(path), "--type", "ci.test", "--id", "suite-8"]) == code
    result = json.loads(capsys.readouterr().out)
    assert (result["status"], result["pytest_exit_code"]) == (status, code)
    assert result["child_exit_code"] == code
    assert "1 " + status in result["summary"]
    assert not list(scratch.iterdir())


@pytest.mark.skipif(sys.platform != "linux" or not hasattr(os, "pidfd_open"),
                    reason="requires Linux process groups and pidfds for independent exit proof")
@pytest.mark.parametrize("stage", ["ready", "before_ready"])
@pytest.mark.hybrid_runtime
def test_managed_fixture_deadline_removes_live_helper_and_credentials(tmp_path, monkeypatch, pytestconfig, stage):
    python = pytestconfig.getoption("--pqtls-python") or os.getenv("PQTLS_PYTHON") or sys.executable
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    monkeypatch.setenv("TMPDIR", str(scratch))
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    monkeypatch.delenv("PYTEST_PLUGINS", raising=False)
    (tmp_path / "test_app.py").write_text("""\
import signal

def test_stays_live(pq_tls_server):
    while True:
        signal.pause()
""")
    helper = tmp_path / "gated_helper.py"
    with socket.socket() as notice:
        notice.bind(("127.0.0.1", 0))
        notice.listen()
        notice.settimeout(15)
        helper.write_text(f"""\
import importlib.util
import json
import os
from pathlib import Path
import signal
import socket
import sys

sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("fixture_server", sys.argv[1])
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)
publish = server.publish
signal.signal(signal.SIGTERM, signal.SIG_IGN)

def announce(path, data):
    if path.name != "ready.json":
        return publish(path, data)
    if {stage!r} == "ready":
        publish(path, data)
    with socket.create_connection({notice.getsockname()!r}, timeout=5) as control:
        control.sendall(json.dumps({{"pid": os.getpid(), "directory": str(path.parent),
                                    "port": data["port"]}}).encode())
    if {stage!r} == "before_ready":
        while True:
            signal.pause()

server.publish = announce
server.main(Path(sys.argv[2]))
""")
        (tmp_path / "conftest.py").write_text(f"""\
import json
from pathlib import Path
import sys

from pytest_pqtls import plugin

popen = plugin.subprocess.Popen

def spawn(command, *args, **kwargs):
    if len(command) == 4 and command[1] == "-I" and Path(command[2]).name == "_server.py":
        # Exercise the inherited capture descriptors too, unlike the usual helper log.
        command = [*command[:2], {str(helper)!r}, *command[2:]]
        kwargs.update(stdout=None, stderr=None)
    return popen(command, *args, **kwargs)

def pytest_configure(config):
    plugin.subprocess.Popen = spawn
    print("owned fixture started", flush=True)
    print(json.dumps({{"level": "info", "code": "fixture_started"}}), file=sys.stderr, flush=True)
""")
        control = subprocess.Popen([sys.executable, "-I", "-c", "import signal; signal.pause()"],
                                   start_new_session=True)
        wait_for_exit = jobs._wait_for_fixture_exit

        def wait_after_ready(child, timeout):
            nonlocal leader, helper_fd, directory, port
            leader = child
            with notice.accept()[0] as ready, ready.makefile() as message:
                ready.settimeout(5)
                state = json.load(message)
            directory, port = Path(state["directory"]), state["port"]
            pid = state["pid"]
            assert os.getpgid(pid) == os.getsid(pid) == child.pid
            helper_fd = os.pidfd_open(pid)
            assert not select.select([helper_fd], [], [], 0)[0]
            assert os.getpgid(control.pid) == control.pid != child.pid
            assert directory.parent.parent == scratch
            assert all((directory / name).is_file() for name in ("ca.pem", "server.pem", "key.pem"))
            assert (directory / "ready.json").is_file() == (stage == "ready")
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                pass
            # Start the real expiry timer only after witnessing the requested stage.
            return wait_for_exit(child, timeout)

        leader = helper_fd = directory = port = None
        monkeypatch.setattr(jobs, "_wait_for_fixture_exit", wait_after_ready)
        try:
            job = {"kind": "fixture", "cwd": str(tmp_path), "retry": {}, "deadline": .05,
                   "args": ["-s", "-p", "pytest_pqtls.plugin", "-p", "no:cacheprovider",
                            "--basetemp", str(tmp_path / "child-temp"), "--confcutdir", str(tmp_path),
                            "test_app.py", "--pqtls-python", python]}
            result = jobs.execute("one", "fixture", job)
            assert (result["status"], result["reason"], result["exit_code"]) == ("error", "job_deadline", 2)
            assert "child_exit_code" not in result and "pytest_exit_code" not in result
            assert leader is not None and leader.returncode == -signal.SIGTERM
            assert result["diagnostics"] == [{"level": "info", "code": "fixture_started"}]
            assert result["summary"] == "owned fixture started"
            assert helper_fd is not None and select.select([helper_fd], [], [], 0)[0]
            with pytest.raises(ConnectionRefusedError):
                socket.create_connection(("127.0.0.1", port), timeout=1).close()
            assert not directory.exists() and not list(scratch.iterdir())
            assert control.poll() is None
        finally:
            if helper_fd is not None:
                try:
                    signal.pidfd_send_signal(helper_fd, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                finally:
                    os.close(helper_fd)
            if control.poll() is None:
                control.kill()
            control.wait(timeout=3)
