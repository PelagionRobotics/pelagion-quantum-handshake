import json
from pathlib import Path
import subprocess
import sys
import time

import pytest

from pytest_pqtls import drift, metrics, reporting


def write(folder, name, text):
    (folder / name).write_text(text)


def snapshot(folder, kind, counts, code):
    metrics.write_metrics(folder / (kind + ".prom"), "api", "test", reporting.CHECKS[kind], counts, .2)
    write(folder, kind + ".exit", str(code))


def get(folder, kind, now=None):
    return reporting.measure(kind, folder, "api", "test", now or time.time(), 1800, None)


def test_all_missing_is_explicit(tmp_path):
    assert [get(tmp_path, k)["state"] for k in reporting.TITLES] == ["Missing"] * 4


@pytest.mark.parametrize("kind,code,counts,want", [
    ("probe", 0, {"hybrid": 1}, "Hybrid"), ("probe", 1, {"classical": 1}, "Classical"),
    ("probe", -15, {"hybrid": 1}, "Incomplete"), ("fixture", 1, {"hybrid": 1}, "Incomplete"),
    ("fixture", 0, {"hybrid": 0}, "Inconclusive"), ("fixture", 0, {"hybrid": 2, "classical": 1}, "Classical"),
    # A classical client fails the hybrid assertion, so pytest exits 1: still a confirmed classical result.
    ("fixture", 1, {"classical": 1}, "Classical"), ("fixture", 2, {"classical": 1}, "Incomplete"),
])
def test_original_status_and_counts(tmp_path, kind, code, counts, want):
    snapshot(tmp_path, kind, counts, code)
    assert get(tmp_path, kind)["state"] == want


def test_stale_mismatch_and_wrong_identity(tmp_path):
    snapshot(tmp_path, "probe", {"classical": 1}, 1)
    panel = get(tmp_path, "probe", time.time() + 1801)
    assert panel["state"] == "Stale" and ("recorded outcome", "Classical") in panel["rows"]
    write(tmp_path, "probe.json", '{"result":"hybrid"}')
    assert get(tmp_path, "probe")["state"] == "Incomplete"
    assert reporting.measure("probe", tmp_path, "other", "test", time.time(), 100, None)["state"] == "Incomplete"


def test_drift_dimensions(tmp_path):
    result = {"disk": {"status": "match"}, "runtime": {"status": "drift"}}
    drift.publish(tmp_path / "drift.prom", "api","test", result)
    write(tmp_path, "drift.json", json.dumps(result))
    write(tmp_path, "drift.exit", "1")
    panel = get(tmp_path, "drift")
    assert panel["state"] == "Drift" and ("runtime", "drift") in panel["rows"]


def test_collector_count_and_source_health(tmp_path):
    write(tmp_path, "collector.time", str(time.time()))
    raw = "".join(f'pqtls_live_requests_total{{class="{name}"}} {int(name=="unknown")}\n' for name in reporting.CLASSES)
    write(tmp_path, "collector.prom", raw + "pqtls_live_invalid_records_total 3\npqtls_live_log_source_up 0\n")
    panel = get(tmp_path, "collector")
    assert panel["state"] == "Source down" and ("unknown",1) in panel["rows"]


def test_html_escapes_supplied_evidence(tmp_path):
    snapshot(tmp_path, "probe", {"hybrid": 1}, 0)
    write(tmp_path, "probe.json", '{"result":"hybrid","reason":"<example>"}')
    text = reporting.html_report(dict(sections=[get(tmp_path, "probe")],service="api",environment="test",
                                      deployment="build-5",generated="timestamp",max_age=1800))
    assert "&lt;example&gt;" in text and "<example>" not in text


def report_args(evidence, output):
    return ["--service", "api", "--environment", "test", "--deployment", "build-1",
            "--artifacts", str(evidence), "--output", str(output)]


@pytest.mark.parametrize("fixture_state", ["Missing", "Incomplete"])
def test_core_report_without_reportlab(tmp_path, fixture_state):
    evidence, output = tmp_path / "evidence", tmp_path / "report"
    evidence.mkdir()
    if fixture_state == "Incomplete":
        snapshot(evidence, "fixture", {"hybrid": 1}, 1)
    args = report_args(evidence, output)
    # Force ReportLab to be unavailable before even importing the reporter.
    bootstrap = """
import sys
sys.modules["reportlab"] = None
sys.path.insert(0, sys.argv.pop(1))
from pytest_pqtls.reporting import main
raise SystemExit(main(sys.argv[1:]))
"""
    package_root = Path(reporting.__file__).resolve().parents[1]
    result = subprocess.run([sys.executable, "-I", "-c", bootstrap, str(package_root), *args],
                            capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    states = dict.fromkeys(reporting.TITLES, "Missing")
    states["fixture"] = fixture_state
    assert json.loads(result.stdout) == {"written": str(output), "states": states}
    artifacts = {path.name: path.read_bytes() for path in output.iterdir()}
    assert set(artifacts) == {"report.html", "report.json"}
    assert f">{fixture_state}</strong>" in artifacts["report.html"].decode("utf-8")
    report = json.loads(artifacts["report.json"])
    assert set(report) == {"service", "environment", "deployment", "generated", "max_age", "sections"}
    assert (report["service"], report["environment"], report["deployment"], report["max_age"]) == (
        "api", "test", "build-1", 1800)
    assert {panel["key"]: panel["state"] for panel in report["sections"]} == states
    assert reporting.main(args) == 2
    assert {path.name: path.read_bytes() for path in output.iterdir()} == artifacts


def test_no_partial_output_if_json_write_fails_after_html(tmp_path, monkeypatch, capsys):
    evidence, output = tmp_path / "evidence", tmp_path / "report"
    evidence.mkdir()
    write_text = Path.write_text

    def fail_json(path, text, *args, **kwargs):
        if path.name == "report.json":
            assert (path.parent / "report.html").is_file()
            write_text(path, "{", encoding="utf-8")
            raise OSError("simulated JSON write failure")
        return write_text(path, text, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", fail_json)
    assert reporting.main(report_args(evidence, output)) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "simulated JSON write failure" in captured.err
    assert list(tmp_path.iterdir()) == [evidence]
