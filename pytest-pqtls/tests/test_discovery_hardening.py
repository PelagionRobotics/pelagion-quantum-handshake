"""Hostile discovery inputs must end in a report, and the dashboard must use the tested queries."""
import json
from pathlib import Path
import random
import re
import time

import pytest

from pytest_pqtls.discovery import crypto_inventory, scan, spring, workflow

TESTS = Path(__file__).resolve().parent
RELEASE = TESTS.parents[1]
DEEP_PYTHON = "x = " + "-" * 200_000 + "1\n"
# The 0.10.0 tokenizer pattern, kept verbatim as the reference for the linear tokenizer.
REFERENCE = re.compile(r'''//[^\n]*|/\*[\s\S]*?\*/|"""[\s\S]*?"""|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[A-Za-z_$][\w$]*|\s+|.''', re.DOTALL)


def reference_lexemes(source):
    return [match.group() for match in REFERENCE.finditer(source)]


def reference_tokens(source):
    line, tokens = 1, []
    for value in reference_lexemes(source):
        if not (value.isspace() or value.startswith(("//", "/*"))):
            tokens.append(spring.Token(value, line))
        line += value.count("\n")
    return tokens


def tokenizer_inputs():
    rng = random.Random(20261210)
    alphabet = ["/", "*", '"', "'", "\\", "a", "\n", " ", "$", "_"]
    for size in [0, 1, 2, 3, 5, 8, 13, 21, 34, 55] * 400 + [200, 500] * 20:
        yield "".join(rng.choice(alphabet) for _ in range(size))
    sources = sorted(TESTS.glob("test_*.py")) + sorted((TESTS.parent / "src/pytest_pqtls/discovery").glob("*.py"))
    for path in sources:
        yield path.read_text(encoding="utf-8")


def test_spring_tokenizer_output_is_identical_to_the_reference_pattern():
    checked = 0
    for source in tokenizer_inputs():
        assert list(spring._lexemes(source)) == reference_lexemes(source), repr(source[:200])
        assert list(spring.tokenize(source)) == reference_tokens(source), repr(source[:200])
        checked += 1
    assert checked > 4000


@pytest.mark.parametrize("unit", ["/* ", '"\\', "'\\"])
def test_spring_unterminated_openers_scan_in_linear_time(tmp_path, unit):
    (tmp_path / "Hostile.java").write_text(unit * (200_000 // len(unit)), encoding="utf-8")
    started = time.perf_counter()
    report = scan.scan(tmp_path)
    assert time.perf_counter() - started < 5
    assert report["source_files"] == {".java": 1}
    assert report["findings"] == [] and report["diagnostics"] == []


def test_python_parser_memory_error_is_a_diagnostic(tmp_path, monkeypatch, capsys):
    (tmp_path / "deep.py").write_text(DEEP_PYTHON, encoding="utf-8")
    assert scan.main([str(tmp_path), "--no-progress"]) == 2
    report = json.loads(capsys.readouterr().out)
    assert [row["file"] for row in report["diagnostics"]] == ["deep.py"]

    def exhausted(*args, **kwargs):
        raise MemoryError
    monkeypatch.setattr(scan.ast, "parse", exhausted)
    assert scan.main([str(tmp_path), "--no-progress"]) == 2
    report = json.loads(capsys.readouterr().out)
    assert report["diagnostics"] == [{"file": "deep.py", "reason": "MemoryError"}]


def test_crypto_inventory_parser_memory_error_keeps_the_report(tmp_path, monkeypatch, capsys):
    # 7,000 levels stay under the crypto pass's token limit, so the file reaches its parser.
    (tmp_path / "deep7k.py").write_text("x = " + "-" * 7_000 + "1\n", encoding="utf-8")
    assert scan.main([str(tmp_path), "--no-progress", "--crypto-inventory"]) == 2
    report = json.loads(capsys.readouterr().out)
    assert [row["file"] for row in report["diagnostics"]] == ["deep7k.py"]
    assert report["crypto_inventory"]["diagnostics"] == [{"file": "deep7k.py", "reason": "parse_error"}]

    (tmp_path / "deep7k.py").write_text("import hashlib\nhashlib.sha256(b'x')\n", encoding="utf-8")

    def exhausted(*args, **kwargs):
        raise MemoryError
    monkeypatch.setattr(crypto_inventory.ast, "parse", exhausted)
    assert scan.main([str(tmp_path), "--no-progress", "--crypto-inventory"]) == 2
    report = json.loads(capsys.readouterr().out)
    assert report["crypto_inventory"]["findings"] == []
    assert report["crypto_inventory"]["diagnostics"] == [{"file": "deep7k.py", "reason": "parse_error"}]


@pytest.mark.parametrize("command", ["scan", "scan-check"])
def test_unexpected_scan_failure_exits_two_with_traceback(tmp_path, monkeypatch, capsys, command):
    def broken(*args, **kwargs):
        raise RuntimeError("unexpected scanner failure")
    monkeypatch.setattr(scan, "scan", broken)
    if command == "scan":
        code = scan.main([str(tmp_path), "--no-progress"])
    else:
        config = tmp_path / "deployment.json"
        config.write_text('{"targets":[{"origin":"https://example.test","route_roots":["."]}]}', encoding="utf-8")
        code = workflow.main([str(tmp_path), "--config", str(config), "--require-hybrid", "--no-progress"])
    captured = capsys.readouterr()
    assert code == 2 and captured.out == ""
    assert "Traceback" in captured.err and "RuntimeError: unexpected scanner failure" in captured.err


def test_interrupt_is_not_reported_as_a_scan_result(tmp_path, monkeypatch):
    def interrupted(*args, **kwargs):
        raise KeyboardInterrupt
    monkeypatch.setattr(scan, "scan", interrupted)
    with pytest.raises(KeyboardInterrupt):
        scan.main([str(tmp_path), "--no-progress"])


def promql_cases(text):
    return [re.sub(r"\s+", "", body) for body in
            re.findall(r"^    expr: (.*?)(?=^  - |\Z)", text, flags=re.MULTILINE | re.DOTALL)]


@pytest.mark.skipif(not (RELEASE / "verification" / "dashboard-promql.yml").is_file(),
                    reason="the shipped PromQL cases are in the source checkout only")
def test_every_dashboard_query_is_covered_by_a_shipped_promql_case():
    cases = promql_cases((RELEASE / "verification" / "dashboard-promql.yml").read_text(encoding="utf-8"))
    dashboard = json.loads((TESTS.parent / "visibility/grafana/dashboards/pqtls.json").read_text(encoding="utf-8"))
    assert len(cases) == 9
    targets = [(panel["title"], target["expr"]) for panel in dashboard["panels"] for target in panel.get("targets", [])]
    assert len(targets) == 9
    for title, expr in targets:
        concrete = expr.replace("${service:regex}", "uploads-api").replace("${environment:regex}", "staging")
        assert "$" not in concrete, title
        assert any(re.sub(r"\s+", "", concrete) in case for case in cases), title
