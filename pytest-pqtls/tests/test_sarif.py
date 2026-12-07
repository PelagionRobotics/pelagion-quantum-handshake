"""CLI format parity and the SARIF evidence and identity boundaries."""
import json
from pathlib import Path

import pytest

from pytest_pqtls.discovery import sarif, scan, workflow

ORDERS = Path(__file__).resolve().parents[1] / "examples" / "orders"


def cli(main, args, capsys, code=0):
    assert main([*args, "--no-progress"]) == code
    captured = capsys.readouterr()
    assert captured.err == ""
    return captured.out


def location(entry):
    physical = entry["locations"][0]["physicalLocation"]
    return physical["artifactLocation"]["uri"], physical["region"]["startLine"]


def identity(entry):
    return entry["partialFingerprints"]["pqtlsFinding/v1"]


def line_hash(entry):
    return entry["partialFingerprints"]["primaryLocationLineHash"]


def test_orders_cli_defaults_and_sarif_parity(capsys):
    args = [str(ORDERS)]
    default = cli(scan.main, args, capsys)
    assert default == cli(scan.main, [*args, "--format", "json"], capsys)
    report = json.loads(default)
    assert report["schema_version"] == 1
    assert report["source_files"] == {".py": 1}
    assert report["diagnostics"] == []
    assert [(row["file"], row["line"], row["path_fragment"], row["env_key"]) for row in report["findings"]] == [
        ("app.py", 10, "/health", None), ("app.py", 15, "/orders", None),
        ("app.py", 18, None, "ORDER_SERVICE_URL"),
    ]

    args += ["--format", "sarif"]
    output = cli(scan.main, args, capsys)
    assert output == cli(scan.main, args, capsys)
    document = json.loads(output)
    assert document["version"] == "2.1.0"
    assert document["$schema"] == sarif.SCHEMA
    run, = document["runs"]
    entries = run["results"]
    assert [location(entry) for entry in entries] == [(row["file"], row["line"]) for row in report["findings"]]
    assert [entry["ruleId"] for entry in entries] == [
        "pqtls.source.route", "pqtls.source.route", "pqtls.source.outbound",
    ]
    assert {entry["ruleId"] for entry in entries} <= {rule["id"] for rule in run["tool"]["driver"]["rules"]}
    assert len({identity(entry) for entry in entries}) == 3
    assert len({line_hash(entry) for entry in entries}) == 3
    for entry, row in zip(entries[:2], report["findings"]):
        assert entry["level"] == "note" and row["path_fragment"] in entry["message"]["text"]
        assert entry["properties"]["evidenceKind"] == "source-only"
    outbound = entries[2]
    assert outbound["level"] == "warning"
    assert outbound["properties"]["framework"].lower() == "httpx"
    assert outbound["properties"]["env_key"] == "ORDER_SERVICE_URL"
    assert outbound["properties"]["evidenceKind"] == "unresolved"
    assert "result" not in outbound["properties"]


def test_source_fingerprints_survive_line_only_changes(tmp_path, capsys):
    current = json.loads(cli(scan.main, [str(ORDERS), "--format", "sarif"], capsys))["runs"][0]["results"]
    (tmp_path / "app.py").write_bytes(b"\n\n" + (ORDERS / "app.py").read_bytes())
    shifted = json.loads(cli(scan.main, [str(tmp_path), "--format", "sarif"], capsys))["runs"][0]["results"]
    assert [identity(entry) for entry in shifted] == [identity(entry) for entry in current]
    assert [line_hash(entry) for entry in shifted] == [line_hash(entry) for entry in current]
    assert [location(entry) for entry in shifted] == [("app.py", 12), ("app.py", 17), ("app.py", 20)]


@pytest.mark.parametrize(("second", "map_env", "enforce", "code"), [
    ("hybrid", True, True, 0),
    ("classical", True, True, 1),
    ("classical", False, True, 2),
    ("classical", False, False, 0),
    ("inconclusive", True, True, 2),
])
def test_workflow_sarif_links_paired_probes_without_changing_exit(
    tmp_path, monkeypatch, capsys, second, map_env, enforce, code
):
    cfg = tmp_path / "deploy.json"
    cfg.write_text(json.dumps({"targets": [
        {"origin": "https://one.example.test", "route_roots": ["."],
         "env_keys": ["ORDER_SERVICE_URL"] if map_env else []},
        {"origin": "https://two.example.test", "route_roots": ["."]},
    ]}), encoding="utf-8")
    outcomes = {
        "hybrid": ("hybrid", "negotiated", "X25519MLKEM768"),
        "classical": ("classical", "negotiated", "X25519"),
        "inconclusive": ("inconclusive", "certificate_verification", None),
    }
    monkeypatch.setattr(workflow.probe, "check_endpoint",
                        lambda host, *_: outcomes["hybrid" if host == "one.example.test" else second])
    args = [str(ORDERS), "--config", str(cfg)] + (["--require-hybrid"] if enforce else [])
    report = json.loads(cli(workflow.main, args, capsys, code))
    run = json.loads(cli(workflow.main, [*args, "--format", "sarif"], capsys, code))["runs"][0]
    assert run["properties"]["unresolved_findings"] == (0 if map_env else 1)
    entries = run["results"]
    sources = [entry for entry in entries if entry["ruleId"].startswith("pqtls.source.")]
    probes = [entry for entry in entries if entry["ruleId"] == "pqtls.endpoint.negotiation"]
    assert len(sources) == 3 and len(probes) == (5 if map_env else 4)
    for source, row in zip(sources, report["findings"]):
        assert location(source) == (row["file"], row["line"])
        props = source["properties"]
        assert props["targets"] == row["targets"]
        assert props.get("reason") == row["unresolved_reason"]
        assert props["evidenceKind"] == ("unresolved" if row["unresolved_reason"] else "source-only")
        matched = [entry for entry in probes if entry["properties"]["sourceFinding"] == identity(source)]
        assert [entry["properties"]["target"] for entry in matched] == row["targets"]
        for entry in matched:
            assert location(entry) == location(source)
            info = entry["properties"]
            original = report["endpoint_checks"][info["target"]]
            assert {key: info.get(key) for key in original} == original
            assert info["evidenceKind"] == ("unresolved" if original["result"] == "inconclusive" else "observed")
            assert entry["level"] == ("note" if original["result"] == "hybrid" else "warning")
    assert len({identity(entry) for entry in entries}) == len(entries)
    assert len({line_hash(entry) for entry in entries}) == len(entries)


def test_sarif_safe_uris_and_no_fabricated_locations():
    declaration = {"kind": "route", "framework": "Flask", "declaration": "get", "path_fragment": "/orders"}
    report = {"findings": [
        dict(declaration, file="dir space/café#%.py", line=3),
        dict(declaration, file="dir space/café#%.py", line=8),
        dict(declaration, file="file-only.py", line=None),
        dict(declaration, file="invalid-line.py", line=0),
        dict(declaration, file="boolean-line.py", line=True),
        dict(declaration, file="/private/checkout/hidden.py", line=1),
        dict(declaration, file="../outside.py", line=1),
        dict(declaration, file="C:/developer/local.py", line=1),
        dict(declaration, targets=["https://unknown.example.test"]),
        dict(declaration, targets=["https://observed.example.test"]),
    ], "diagnostics": [], "endpoint_checks": {
        "https://observed.example.test": {"result": "hybrid", "reason": "negotiated", "group": "X25519MLKEM768"},
    }}
    document = sarif.to_sarif(report)
    entries = document["runs"][0]["results"]
    uri = "dir%20space/caf%C3%A9%23%25.py"
    assert [location(entry) for entry in entries[:2]] == [(uri, 3), (uri, 8)]
    assert identity(entries[0]) != identity(entries[1])
    assert line_hash(entries[0]) != line_hash(entries[1])
    assert all("locations" not in entry for entry in entries[2:])
    assert all("primaryLocationLineHash" not in entry.get("partialFingerprints", {}) for entry in entries[2:])
    assert entries[2]["properties"]["sourceUri"] == "file-only.py"
    assert entries[2]["properties"]["evidenceKind"] == "source-only" and identity(entries[2])
    assert all("partialFingerprints" not in entry for entry in entries[5:])
    for entry in entries[5:]:
        if entry["ruleId"] == "pqtls.source.route":
            assert entry["level"] == "warning"
            assert entry["properties"]["evidenceKind"] == "unresolved"
            assert entry["properties"]["reason"] == "source_location_unavailable"
    serialized = json.dumps(document)
    assert not any(path in serialized for path in ("/private/checkout", "../outside.py", "C:/developer"))
    missing, observed = [entry["properties"] for entry in entries if entry["ruleId"] == "pqtls.endpoint.negotiation"]
    assert missing["evidenceKind"] == "unresolved" and missing["reason"] == "observation_unavailable"
    assert "result" not in missing
    assert observed["evidenceKind"] == "observed" and observed["result"] == "hybrid"
    assert observed["group"] == "X25519MLKEM768"


def test_scan_sarif_retains_diagnostic_and_exit_without_guessing_a_line(tmp_path, capsys):
    (tmp_path / "bad.py").write_text("def unfinished(", encoding="utf-8")
    report = json.loads(cli(scan.main, [str(tmp_path)], capsys, 2))
    assert report["diagnostics"] == [{"file": "bad.py", "reason": "SyntaxError"}]
    document = json.loads(cli(scan.main, [str(tmp_path), "--format", "sarif"], capsys, 2))
    entry, = document["runs"][0]["results"]
    assert entry["ruleId"] == "pqtls.scan.diagnostic" and entry["level"] == "warning"
    assert entry["properties"] == {"evidenceKind": "unresolved", "reason": "SyntaxError", "sourceUri": "bad.py"}
    assert "locations" not in entry
