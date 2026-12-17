import json
from pathlib import Path
import subprocess
import sys
import time

import pytest

from pytest_pqtls import drift, metrics, reporting

# The report refuses a snapshot whose timestamp is later than its own clock reading. A wall clock that steps,
# as the WSL clock does, or the rounding of the written time would fail these tests for a reason they are
# not about. So the report reads the clock a little later than the test wrote.
CLOCK_SLACK = 60


def write(folder, name, text):
    (folder / name).write_text(text)


def snapshot(folder, kind, counts, code):
    metrics.write_metrics(folder / (kind + ".prom"), "api", "test", reporting.CHECKS[kind], counts, .2)
    write(folder, kind + ".exit", str(code))


def get(folder, kind, now=None):
    return reporting.measure(kind, folder, "api", "test", now or time.time() + CLOCK_SLACK, 1800, None)


def test_all_missing_is_explicit(tmp_path):
    assert [get(tmp_path, k)["state"] for k in reporting.TITLES] == ["Missing"] * 4


@pytest.mark.parametrize("kind,code,counts,want", [
    ("probe", 0, {"hybrid": 1}, "Hybrid"), ("probe", 1, {"classical": 1}, "Classical"),
    ("probe", -15, {"hybrid": 1}, "Incomplete"), ("fixture", 1, {"hybrid": 1}, "Incomplete"),
    ("fixture", 0, {"hybrid": 0}, "Inconclusive"), ("fixture", 0, {"hybrid": 2, "classical": 1}, "Classical"),
    # A classical client fails the hybrid assertion, so pytest exits 1: still a confirmed classical result.
    ("fixture", 1, {"classical": 1}, "Classical"), ("fixture", 2, {"classical": 1}, "Incomplete"),
    # A refused probe exits 3 with --require-hybrid and 0 without it.
    ("probe", 3, {"refused": 1}, "Refused"), ("probe", 0, {"refused": 1}, "Refused"),
    ("probe", 1, {"refused": 1}, "Incomplete"), ("probe", 2, {"refused": 1}, "Incomplete"),
    ("probe", 3, {"hybrid": 1}, "Incomplete"), ("probe", 3, {"classical": 1}, "Incomplete"),
    ("probe", 3, {"inconclusive": 1}, "Incomplete"),
    # A refused handshake fails the hybrid assertion, so pytest exits 1.
    ("fixture", 1, {"hybrid": 2, "refused": 1}, "Refused"), ("fixture", 0, {"refused": 1}, "Refused"),
    ("fixture", 3, {"refused": 1}, "Incomplete"), ("fixture", 2, {"refused": 1}, "Incomplete"),
    ("fixture", 1, {"classical": 1, "refused": 1}, "Classical"),
    ("fixture", 1, {"inconclusive": 1, "refused": 1}, "Refused"),
])
def test_original_status_and_counts(tmp_path, kind, code, counts, want):
    snapshot(tmp_path, kind, counts, code)
    assert get(tmp_path, kind)["state"] == want


def test_refused_probe_shows_alert_and_certificate_rows(tmp_path):
    snapshot(tmp_path, "probe", {"refused": 1}, 3)
    write(tmp_path, "probe.json", json.dumps({
        "result": "refused", "reason": "client_certificate_rejected", "group": "X25519MLKEM768",
        "duration_seconds": .01, "client_certificate": "presented", "alert": "certificate_expired"}))
    panel = get(tmp_path, "probe")
    assert panel["state"] == "Refused" and reporting._tone("Refused") == "alert"
    assert panel["rows"][:8] == [
        ("hybrid", 0), ("classical", 0), ("inconclusive", 0), ("refused", 1), ("group", "X25519MLKEM768"),
        ("reason", "client_certificate_rejected"), ("alert", "certificate_expired"),
        ("client_certificate", "presented")]
    write(tmp_path, "probe.json", '{"result":"inconclusive"}')
    assert get(tmp_path, "probe")["state"] == "Incomplete"


def strip_refused(path):
    text = path.read_text(encoding="ascii")
    path.write_text("".join(line for line in text.splitlines(True) if 'result="refused"' not in line))


@pytest.mark.parametrize("kind,code,counts,want", [
    ("probe", 0, {"hybrid": 1}, "Hybrid"), ("probe", 1, {"classical": 1}, "Classical"),
    ("probe", 2, {"inconclusive": 1}, "Inconclusive"), ("fixture", 0, {"hybrid": 2}, "Hybrid"),
    ("fixture", 1, {"hybrid": 1, "classical": 1}, "Classical"), ("fixture", 0, {}, "Inconclusive"),
])
def test_snapshot_without_refused_series_reads_as_before(tmp_path, kind, code, counts, want):
    snapshot(tmp_path, kind, counts, code)
    strip_refused(tmp_path / f"{kind}.prom")
    panel = get(tmp_path, kind)
    assert panel["state"] == want
    assert [name for name, _ in panel["rows"][:4]] == ["hybrid", "classical", "inconclusive", "process exit"]


def test_released_local_example_renders_unchanged(tmp_path):
    # Evidence and report written by 0.10.0; the evidence has no refused series.
    example = Path(__file__).resolve().parents[2] / "local-example"
    if not example.is_dir():
        pytest.skip("needs the repository's local-example folder")
    saved = json.loads((example / "report" / "report.json").read_text(encoding="utf-8"))
    output = tmp_path / "report"
    args = ["--service", saved["service"], "--environment", saved["environment"],
            "--deployment", saved["deployment"], "--artifacts", str(example / "evidence"),
            "--output", str(output), "--max-age", str(10 ** 9)]
    assert reporting.main(args) == 0
    report = json.loads((output / "report.json").read_text(encoding="utf-8"))
    assert report["sections"] == saved["sections"]


def test_stale_mismatch_and_wrong_identity(tmp_path):
    snapshot(tmp_path, "probe", {"classical": 1}, 1)
    panel = get(tmp_path, "probe", time.time() + 1801)
    assert panel["state"] == "Stale" and ("recorded outcome", "Classical") in panel["rows"]
    write(tmp_path, "probe.json", '{"result":"hybrid"}')
    assert get(tmp_path, "probe")["state"] == "Incomplete"
    now = time.time() + CLOCK_SLACK
    assert reporting.measure("probe", tmp_path, "other", "test", now, 100, None)["state"] == "Incomplete"


def test_drift_dimensions(tmp_path):
    result = {"disk": {"status": "match"}, "runtime": {"status": "drift"}}
    drift.publish(tmp_path / "drift.prom", "api","test", result)
    write(tmp_path, "drift.json", json.dumps(result))
    write(tmp_path, "drift.exit", "1")
    panel = get(tmp_path, "drift")
    assert panel["state"] == "Drift" and ("runtime", "drift") in panel["rows"]


# With an installed wheel that predates this check, skip its tests and let the rest of the file run.
needs_agreement = pytest.mark.skipif(
    not hasattr(reporting, "check_probe"), reason="the installed pytest-pqtls predates the check for contradictions")


@needs_agreement
@pytest.mark.parametrize(("counts", "code", "details", "reason"), [
    ({"hybrid": 1}, 0, {}, "disagrees with snapshot"),
    ({"hybrid": 1}, 0, {"result": "hybrid", "reason": "negotiated", "group": "X25519"}, "group"),
    ({"hybrid": 1}, 0, {"result": "hybrid", "reason": "negotiated", "group": "future-group"}, "group"),
    ({"hybrid": 1}, 0, {"result": "hybrid", "reason": "negotiated", "group": 4588}, "group"),
    ({"classical": 1}, 1, {"result": "classical", "reason": "negotiated", "group": "X25519MLKEM768"}, "group"),
    ({"hybrid": 1}, 0, {"result": "hybrid", "reason": "closed_after_handshake", "group": "X25519MLKEM768"}, "reason"),
    ({"classical": 1}, 1, {"result": "classical", "reason": "timeout", "group": "X25519"}, "reason"),
    # The probe offers the hybrid group alone only after a classical result.
    ({"hybrid": 1}, 0, {"result": "hybrid", "reason": "negotiated", "group": "X25519MLKEM768",
                        "hybrid_only": {"outcome": "rejected", "reason": "handshake_failure"}}, "hybrid-only"),
])
def test_probe_evidence_that_contradicts_itself_is_incomplete(tmp_path, counts, code, details, reason):
    snapshot(tmp_path, "probe", counts, code)
    write(tmp_path, "probe.json", json.dumps(details))
    panel = get(tmp_path, "probe")
    assert panel["state"] == "Incomplete" and reason in panel["message"], panel


@needs_agreement
@pytest.mark.parametrize(("counts", "code", "details", "want"), [
    ({"hybrid": 1}, 0, None, "Hybrid"),
    ({"hybrid": 1}, 0, {"result": "hybrid", "reason": "negotiated", "group": "x25519mlkem768"}, "Hybrid"),
    ({"classical": 1}, 1, {"result": "classical", "reason": "negotiated", "group": "prime256v1"}, "Classical"),
    # These results say nothing about the group, so any group beside them is no contradiction.
    ({"inconclusive": 1}, 2, {"result": "inconclusive", "reason": "closed_after_handshake",
                              "group": "X25519MLKEM768"}, "Inconclusive"),
    ({"refused": 1}, 3, {"result": "refused", "reason": "client_certificate_required", "group": "X25519"}, "Refused"),
])
def test_consistent_or_omitted_probe_evidence_keeps_its_result(tmp_path, counts, code, details, want):
    snapshot(tmp_path, "probe", counts, code)
    if details is not None:
        write(tmp_path, "probe.json", json.dumps(details))
    assert get(tmp_path, "probe")["state"] == want


@needs_agreement
@pytest.mark.parametrize(("details", "want"), [
    ("omitted", "Match"), ("match", "Match"), ("drift", "Incomplete"), ("inconclusive", "Incomplete"),
    (None, "Incomplete"), ("empty object", "Incomplete"),
])
def test_drift_evidence_must_agree_with_its_overall_status(tmp_path, details, want):
    dimensions = {"disk": {"status": "match"}, "runtime": {"status": "match"}}
    drift.publish(tmp_path / "drift.prom", "api", "test", dimensions)
    write(tmp_path, "drift.exit", "0")
    if details != "omitted":
        write(tmp_path, "drift.json", "{}" if details == "empty object" else json.dumps(
            {"status": details, **dimensions}))
    panel = get(tmp_path, "drift")
    assert panel["state"] == want
    assert want == "Match" or "drift JSON" in panel["message"]


def test_collector_count_and_source_health(tmp_path):
    write(tmp_path, "collector.time", str(time.time()))
    raw = "".join(f'pqtls_live_requests_total{{class="{name}"}} {int(name=="unknown")}\n' for name in reporting.CLASSES)
    write(tmp_path, "collector.prom", raw + "pqtls_live_invalid_records_total 3\npqtls_live_log_source_up 0\n")
    panel = get(tmp_path, "collector")
    assert panel["state"] == "Source down" and ("unknown",1) in panel["rows"]


def test_collector_session_series_leave_the_request_counts_unchanged(tmp_path):
    # Collector 0.9.0 adds a fresh/resumed split beside the request totals. The panel reads the totals only.
    write(tmp_path, "collector.time", str(time.time()))
    raw = "".join(f'pqtls_live_requests_total{{class="{name}"}} {int(name=="hybrid") * 3}\n' for name in reporting.CLASSES)
    raw += "".join(f'pqtls_live_session_requests_total{{class="{name}",session="{kind}"}} {int(name=="hybrid")}\n'
                   for kind in ("fresh", "resumed") for name in reporting.CLASSES)
    write(tmp_path, "collector.prom", raw + "pqtls_live_invalid_records_total 0\npqtls_live_log_source_up 1\n")
    panel = get(tmp_path, "collector")
    assert panel["state"] == "Observed"
    assert panel["rows"][:4] == [("hybrid", 3), ("classical", 0), ("missing", 0), ("unknown", 0)]


def test_html_escapes_supplied_evidence(tmp_path):
    snapshot(tmp_path, "probe", {"inconclusive": 1}, 2)
    write(tmp_path, "probe.json", '{"result":"inconclusive","reason":"<example>"}')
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
