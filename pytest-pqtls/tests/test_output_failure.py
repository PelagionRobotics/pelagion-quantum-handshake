"""A report that cannot be written is an incomplete run: exit 2, never 0, 1 or the interpreter's 120."""

import errno
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys

import pytest

from pytest_pqtls import drift, probe, protocol_mail, protocol_postgres, protocol_ssh, reporting, retries
from pytest_pqtls.discovery import workflow

ROUTE = "from django.urls import path\nurlpatterns = [path('pay/', view)]\n"
SOURCE = str(Path(probe.__file__).resolve().parents[1])


class RefusingStdout:
    """Fails on write, like a closed pipe, or only on flush, like a full disk behind a buffer."""

    def __init__(self, on):
        self.on, self.pending = on, []

    def write(self, text):
        if self.on == "write":
            raise BrokenPipeError(errno.EPIPE, "Broken pipe")
        self.pending.append(text)
        return len(text)

    def flush(self):
        if self.on == "flush" and self.pending:
            raise OSError(errno.ENOSPC, "No space left on device")

    def fileno(self):  # Like pytest's capture: no real descriptor.
        raise io.UnsupportedOperation("fileno")


def repository(tmp_path, copies=1, name="repo"):
    root = tmp_path / name
    root.mkdir()
    for index in range(copies):
        (root / f"app{index}.py").write_text(ROUTE, encoding="utf-8")
    return root


def targets(tmp_path, origin):
    path = tmp_path / "targets.json"
    path.write_text(json.dumps({"targets": [{"origin": origin, "route_roots": ["."]}]}), encoding="utf-8")
    return path


def report_args(tmp_path):
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    return ["--service", "api", "--environment", "test", "--deployment", "build-1",
            "--artifacts", str(evidence), "--output", str(tmp_path / "report")]


# Each case returns (main, argv, the exit code when the report is written).
def probe_classical(tmp_path, monkeypatch):
    monkeypatch.setattr(probe, "check_endpoint", lambda *args: ("classical", "negotiated", "X25519"))
    return probe.main, ["https://example.test", "--require-hybrid"], 1


def probe_hybrid_with_metrics(tmp_path, monkeypatch):
    monkeypatch.setattr(probe, "check_endpoint", lambda *args: ("hybrid", "negotiated", "X25519MLKEM768"))
    return probe.main, ["https://example.test", "--require-hybrid", "--service", "api", "--environment", "test",
                        "--metrics-file", str(tmp_path / "probe.prom")], 0


def probe_ssh(tmp_path, monkeypatch):
    monkeypatch.setattr(protocol_ssh, "check_recording", lambda *args: {"result": "verified_recording"})
    return probe.main, ["recorded", "--protocol", "ssh"], 0


def probe_smtp(tmp_path, monkeypatch):
    monkeypatch.setattr(protocol_mail, "check_mail", lambda *args, **kw: {"result": "verified_loopback"})
    return probe.main, ["mail", "--protocol", "smtp"], 0


def probe_postgres(tmp_path, monkeypatch):
    monkeypatch.setattr(protocol_postgres, "check_postgres", lambda *args, **kw: {"result": "verified_loopback"})
    return probe.main, ["db", "--protocol", "postgres"], 0


def drift_check(tmp_path, monkeypatch):
    baseline = {"version": 1, "origin": "https://example.test", "policy": "require-hybrid", "sha256": "0" * 64}
    monkeypatch.setattr(drift, "load_baseline", lambda path: baseline)
    monkeypatch.setattr(drift, "config_digest", lambda args: ("1" * 64, "config_read", b""))
    monkeypatch.setattr(drift, "endpoint_result", lambda *args: {"status": "match", "reason": "policy_matches"})
    return drift.main, ["check", "--config", "nginx.conf", "--baseline", "baseline.json"], 1


def drift_baseline(tmp_path, monkeypatch):
    monkeypatch.setattr(drift, "config_digest", lambda args: ("0" * 64, "config_read", b""))
    return drift.main, ["baseline", "--config", "nginx.conf", "--policy", "require-hybrid",
                        "--origin", "https://example.test"], 0


def scan_json(tmp_path, monkeypatch):
    from pytest_pqtls.discovery import scan
    return scan.main, [str(repository(tmp_path)), "--no-progress"], 0


def scan_sarif(tmp_path, monkeypatch):
    main, args, code = scan_json(tmp_path, monkeypatch)
    return main, [*args, "--format", "sarif"], code


def scan_check_json(tmp_path, monkeypatch):
    monkeypatch.setattr(probe, "check_endpoint", lambda *args: ("classical", "negotiated", "X25519"))
    config = targets(tmp_path, "https://example.test")
    return workflow.main, [str(repository(tmp_path)), "--config", str(config), "--require-hybrid",
                           "--no-progress"], 1


def scan_check_sarif(tmp_path, monkeypatch):
    main, args, code = scan_check_json(tmp_path, monkeypatch)
    return main, [*args, "--format", "sarif"], code


def report_summary(tmp_path, monkeypatch):
    return reporting.main, report_args(tmp_path), 0


REFUSED = probe.Observation("refused", "client_certificate_required", "X25519MLKEM768", alert="certificate_required")


def probe_refused_with_metrics(tmp_path, monkeypatch):
    monkeypatch.setattr(probe, "check_endpoint", lambda *args: REFUSED)
    return probe.main, ["https://example.test", "--require-hybrid", "--service", "api", "--environment", "test",
                        "--metrics-file", str(tmp_path / "probe.prom")], 3


def scan_check_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(probe, "check_endpoint", lambda *args: REFUSED)
    config = targets(tmp_path, "https://example.test")
    return workflow.main, [str(repository(tmp_path)), "--config", str(config), "--require-hybrid",
                           "--no-progress", "--format", "sarif"], 3


CASES = [probe_classical, probe_hybrid_with_metrics, probe_ssh, probe_smtp, probe_postgres, drift_check,
         drift_baseline, scan_json, scan_sarif, scan_check_json, scan_check_sarif, report_summary,
         probe_refused_with_metrics, scan_check_refused]


def failure_codes(err):
    return [json.loads(line)["code"] for line in err.splitlines() if line.startswith("{")]


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.__name__)
def test_written_report_keeps_its_exit_code(case, tmp_path, monkeypatch, capsys):
    main, args, code = case(tmp_path, monkeypatch)
    assert main(args) == code
    captured = capsys.readouterr()
    assert captured.out.endswith("\n") and "report_write_failed" not in failure_codes(captured.err)


@pytest.mark.parametrize("on", ["write", "flush"])
@pytest.mark.parametrize("case", CASES, ids=lambda case: case.__name__)
def test_unwritable_report_exits_two(case, on, tmp_path, monkeypatch, capsys):
    main, args, _ = case(tmp_path, monkeypatch)
    monkeypatch.setattr(sys, "stdout", RefusingStdout(on))
    assert main(args) == 2
    assert "report_write_failed" in failure_codes(capsys.readouterr().err)


def test_probe_metrics_are_still_written_after_the_report_fails(tmp_path, monkeypatch, capsys):
    main, args, _ = probe_hybrid_with_metrics(tmp_path, monkeypatch)
    monkeypatch.setattr(sys, "stdout", RefusingStdout("write"))
    assert main(args) == 2
    assert 'result="hybrid"} 1' in (tmp_path / "probe.prom").read_text(encoding="utf-8")


def test_probe_refused_metrics_are_still_written_after_the_report_fails(tmp_path, monkeypatch, capsys):
    main, args, _ = probe_refused_with_metrics(tmp_path, monkeypatch)
    monkeypatch.setattr(sys, "stdout", RefusingStdout("write"))
    assert main(args) == 2
    assert 'result="refused"} 1' in (tmp_path / "probe.prom").read_text(encoding="utf-8")


# The same commands as processes, with stdout on a full device or on a pipe whose reader has gone.

posix_only = pytest.mark.skipif(os.name != "posix", reason="needs a POSIX shell, /dev/full and pipe semantics")


def closed_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def fake_nginx(tmp_path):
    script = tmp_path / "nginx"
    script.write_text("#!/bin/sh\nprintf '# configuration file /etc/nginx/nginx.conf:\\nevents {}\\n'\n")
    script.chmod(0o755)
    return str(script)


def process_cases(tmp_path, name):
    origin = f"https://127.0.0.1:{closed_port()}"
    nginx = fake_nginx(tmp_path)
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps({"version": 1, "origin": origin, "policy": "prefer-hybrid", "sha256": "0" * 64}))
    repo, config = repository(tmp_path), targets(tmp_path, origin)
    # Larger than the stdout buffer, so the write itself fails before the final flush.
    # Built only for the cases that use it.
    large = repository(tmp_path, copies=1500, name="large") if name.endswith("_large") else None
    common = ["--nginx", nginx, "--config", str(tmp_path / "nginx.conf"), "--timeout", "2"]
    return dict({
        "probe": (["pytest_pqtls.probe", origin, "--timeout", "2"], 0),
        "drift_check": (["pytest_pqtls.drift", "check", *common, "--baseline", str(baseline)], 1),
        "drift_baseline": (["pytest_pqtls.drift", "baseline", *common, "--policy", "prefer-hybrid",
                            "--origin", origin], 0),
        "scan_json": (["pytest_pqtls.discovery.scan", str(repo), "--no-progress"], 0),
        "scan_sarif": (["pytest_pqtls.discovery.scan", str(repo), "--no-progress", "--format", "sarif"], 0),
        "scan_check_json": (["pytest_pqtls.discovery.workflow", str(repo), "--config", str(config),
                             "--timeout", "2", "--no-progress"], 0),
        "scan_check_sarif": (["pytest_pqtls.discovery.workflow", str(repo), "--config", str(config),
                              "--timeout", "2", "--no-progress", "--format", "sarif"], 0),
        "report": (["pytest_pqtls.reporting", *report_args(tmp_path)], 0),
    }, **({} if large is None else {
        "scan_large": (["pytest_pqtls.discovery.scan", str(large), "--no-progress"], 0),
        "scan_check_large": (["pytest_pqtls.discovery.workflow", str(large), "--config", str(config),
                              "--timeout", "2", "--no-progress"], 0),
    }))[name]


def run(command, stdout, cwd, stderr=subprocess.PIPE):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1",
               PYTHONPATH=os.pathsep.join(filter(None, (SOURCE, os.environ.get("PYTHONPATH")))))
    return subprocess.run([sys.executable, "-m", *command], stdout=stdout, stderr=stderr,
                          cwd=cwd, env=env, timeout=60, text=True)


PROCESS_CASES = ["probe", "drift_check", "drift_baseline", "scan_json", "scan_sarif", "scan_check_json",
                 "scan_check_sarif", "scan_large", "scan_check_large", "report"]


@posix_only
@pytest.mark.parametrize("name", PROCESS_CASES)
def test_process_with_a_reader_keeps_its_exit_code(name, tmp_path):
    command, code = process_cases(tmp_path, name)
    result = run(command, subprocess.PIPE, tmp_path)
    assert result.returncode == code, result.stderr
    assert result.stdout.endswith("\n")


@posix_only
@pytest.mark.parametrize("sink", ["dev_full", "closed_pipe"])
@pytest.mark.parametrize("name", PROCESS_CASES)
def test_process_with_an_unwritable_stdout_exits_two(name, sink, tmp_path):
    command, _ = process_cases(tmp_path, name)
    if sink == "dev_full":
        if not os.path.exists("/dev/full"):
            pytest.skip("this system has no /dev/full")
        with open("/dev/full", "wb") as full:
            result = run(command, full, tmp_path)
    else:
        reader, writer = os.pipe()
        os.close(reader)  # The reader has gone before the report is written.
        try:
            result = run(command, writer, tmp_path)
        finally:
            os.close(writer)
    assert result.returncode == 2, result.stderr
    assert "report_write_failed" in failure_codes(result.stderr)
    assert "Traceback" not in result.stderr and "Exception ignored" not in result.stderr


@posix_only
@pytest.mark.parametrize("name", PROCESS_CASES)
def test_process_with_stdout_and_stderr_on_a_full_device_exits_two(name, tmp_path):
    # The shape of `> report.json 2>&1` on a full disk: the failure line cannot be written either.
    command, _ = process_cases(tmp_path, name)
    if not os.path.exists("/dev/full"):
        pytest.skip("this system has no /dev/full")
    with open("/dev/full", "wb") as full:
        result = run(command, full, tmp_path, stderr=subprocess.STDOUT)
    assert result.returncode == 2


# A log line that cannot be written never changes the result.

def test_emit_with_an_unwritable_stderr_returns(monkeypatch):
    monkeypatch.setattr(sys, "stderr", RefusingStdout("write"))
    assert retries.emit("error", "retries_exhausted", operation="probe") is None


@posix_only
@pytest.mark.parametrize(("name", "flag", "code"), [
    ("probe", [], 0), ("probe", ["--require-hybrid"], 2), ("drift_check", [], 1),
    ("scan_check_json", [], 0), ("scan_check_json", ["--require-hybrid"], 2),
])
def test_report_is_delivered_when_only_stderr_is_full(name, flag, code, tmp_path):
    # The closed port makes these commands log retries_exhausted before the report.
    command, _ = process_cases(tmp_path, name)
    if not os.path.exists("/dev/full"):
        pytest.skip("this system has no /dev/full")
    with open("/dev/full", "wb") as full:
        result = run([*command, *flag], subprocess.PIPE, tmp_path, stderr=full)
    assert result.returncode == code
    report = json.loads(result.stdout)
    if name == "probe":
        assert report["result"] == "inconclusive"
    elif name == "drift_check":
        assert (report["status"], report["runtime"]["status"]) == ("drift", "inconclusive")
    else:
        assert {check["result"] for check in report["endpoint_checks"].values()} == {"inconclusive"}


@posix_only
def test_runner_error_with_a_full_stderr_exits_two(tmp_path):
    if not os.path.exists("/dev/full"):
        pytest.skip("this system has no /dev/full")
    with open("/dev/full", "wb") as full:
        result = run(["pytest_pqtls.runner", "trigger", "--type", "reload", "--id", "r1",
                      "--config", str(tmp_path / "absent.json")], subprocess.PIPE, tmp_path, stderr=full)
    assert (result.returncode, result.stdout) == (2, "")


def test_emit_with_no_stderr_writes_nothing_to_stdout(monkeypatch, capsys):
    # With `2>&-` Python sets sys.stderr to None, and print(file=None) would fall back to stdout.
    monkeypatch.setattr(sys, "stderr", None)
    retries.emit("error", "retries_exhausted", operation="probe")
    assert capsys.readouterr().out == ""


@posix_only
@pytest.mark.parametrize(("flag", "code"), [([], 0), (["--require-hybrid"], 2)])
def test_probe_with_stderr_closed_prints_only_the_report(flag, code, tmp_path):
    # The closed port makes the probe log retries_exhausted before the report.
    command, _ = process_cases(tmp_path, "probe")
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1",
               PYTHONPATH=os.pathsep.join(filter(None, (SOURCE, os.environ.get("PYTHONPATH")))))
    result = subprocess.run(["sh", "-c", 'exec "$0" "$@" 2>&-', sys.executable, "-m", *command, *flag],
                            stdout=subprocess.PIPE, cwd=tmp_path, env=env, timeout=60, text=True)
    assert result.returncode == code
    lines = result.stdout.splitlines()
    assert len(lines) == 1 and json.loads(lines[0])["result"] == "inconclusive"
