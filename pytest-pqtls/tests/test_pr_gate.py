"""Local controls for the same offline runner used by the composite action."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
from textwrap import dedent

import pytest

from pytest_pqtls import pr_gate


@pytest.fixture
def paths(tmp_path):
    baseline, candidate, artifacts = (tmp_path / name for name in ("baseline", "candidate", "artifacts"))
    for path in (baseline, candidate, artifacts):
        path.mkdir()
    runner_output = tmp_path / "github-output"
    runner_output.touch()
    return baseline, candidate, artifacts, runner_output


def calls(root, keys, shift=0):
    if keys:
        source = "\n" * shift + "import os\nimport httpx\n\n\ndef send():\n"
        source += "".join(f"    httpx.get(os.getenv({key!r}))\n" for key in keys)
        (root / "app.py").write_text(source, encoding="utf-8")


def arguments(paths):
    baseline, candidate, artifacts, runner_output = paths
    return ["--baseline-root", str(baseline), "--candidate-root", str(candidate),
            "--output-dir", str(artifacts), "--github-output", str(runner_output)]


def saved_report(paths, summary):
    baseline, candidate, artifacts, runner_output = paths
    artifact = Path(summary["sarif_path"])
    assert artifact.is_relative_to(artifacts)
    assert not artifact.is_relative_to(baseline) and not artifact.is_relative_to(candidate)
    expected = f"sarif_path={artifact}\n"
    if summary["verdict"] in (0, 1):
        expected += f"producer_completed={summary['verdict']}:{artifact}\n"
    assert runner_output.read_text(encoding="utf-8") == expected
    return artifact.read_bytes()


@pytest.mark.parametrize(("old", "new", "verdict"), [
    (("OLD_URL",), ("OLD_URL",), 0),
    (("OLD_URL",), ("OLD_URL", "NEW_URL"), 1),
    ((), (), 0),
])
def test_isolated_action_entry_has_local_sarif_without_code_scanning(paths, old, new, verdict):
    baseline, candidate, artifacts, _ = paths
    calls(baseline, old)
    calls(candidate, new, shift=4)
    (candidate / "pytest_pqtls.py").write_text(
        'raise RuntimeError("the candidate must never supply the gate module")\n', encoding="utf-8")
    run = subprocess.run([sys.executable, "-I", "-m", "pytest_pqtls.pr_gate", *arguments(paths)],
                         cwd=artifacts, env={"PYTHONPATH": str(candidate)},
                         capture_output=True, text=True, timeout=30)
    assert run.returncode == verdict, run.stderr
    summary = json.loads(run.stdout)
    assert (summary["verdict"], summary["introduced"]) == (verdict, verdict)
    assert summary["candidate_status"] == summary["baseline_status"] == 0
    results = json.loads(saved_report(paths, summary))["runs"][0]["results"]
    assert sorted(result["properties"]["env_key"] for result in results) == sorted(new)


@pytest.mark.parametrize("missing_module", [False, True])
def test_composite_requires_fresh_completion_to_apply_exit_one(paths, tmp_path, missing_module):
    bash = shutil.which("bash")
    if sys.platform != "linux" or bash is None:
        pytest.skip("composite runs in Bash on Linux")
    baseline, candidate, artifacts, runner_output = paths
    calls(candidate, ("NEW_URL",))
    python = sys.executable
    if missing_module:
        # Skip trusted site-packages, with no install or dependency changes.
        wrapper = tmp_path / "python-without-package"
        wrapper.write_text('#!/bin/sh\nexec "$PQTLS_TEST_PYTHON" -S "$@"\n', encoding="utf-8")
        wrapper.chmod(0o700)
        python = str(wrapper)
    action = Path(__file__).resolve().parents[2] / ".github" / "actions" / "pqtls-pr-check" / "action.yml"
    compare, enforce = [
        dedent(block.split("\n    - ", 1)[0])
        for block in action.read_text(encoding="utf-8").split("      run: |\n")[1:]
    ]
    env = {"PATH": "/usr/bin:/bin", "RUNNER_TEMP": str(artifacts), "GITHUB_OUTPUT": str(runner_output),
           "PQTLS_TEST_PYTHON": sys.executable, "PQTLS_GATE_PYTHON": python,
           "PQTLS_GATE_BASELINE": str(baseline), "PQTLS_GATE_CANDIDATE": str(candidate),
           "PQTLS_GATE_OUTPUT": str(artifacts)}
    shell = [bash, "--noprofile", "--norc", "-e", "-o", "pipefail", "-c"]
    step = subprocess.run([*shell, compare], env=env, cwd=artifacts, capture_output=True, text=True, timeout=30)
    assert step.returncode == 0, step.stderr
    outputs = dict(line.split("=", 1) for line in runner_output.read_text(encoding="utf-8").splitlines())
    verdict = 2 if missing_module else 1
    assert outputs["verdict"] == str(verdict)
    if missing_module:
        assert "No module named" in step.stderr and "pytest_pqtls" in step.stderr
        assert "sarif_path" not in outputs and "producer_completed" not in outputs
        assert not list(artifacts.glob("*/candidate.sarif"))
    else:
        summary = json.loads(step.stdout)
        assert summary["introduced"] == 1 and outputs["sarif_path"] == summary["sarif_path"]
        assert Path(outputs["sarif_path"]).is_file()
        assert outputs["producer_completed"] == f"1:{outputs['sarif_path']}"
    step = subprocess.run([*shell, enforce], env=dict(env, PQTLS_GATE_VERDICT=outputs["verdict"]),
                          cwd=artifacts, capture_output=True, text=True, timeout=30)
    assert step.returncode == verdict, step.stderr


@pytest.mark.parametrize(("failure", "reason"), [
    ("nonzero", "candidate_scan_incomplete"),
    ("diagnostic", "candidate_scan_diagnostic"),
    ("missing-baseline", "baseline_scan_incomplete"),
    ("relative-baseline", "invalid_baseline_path"),
    ("malformed-baseline", "invalid_baseline_sarif"),
    ("unkeyed", "candidate_missing_or_invalid_project_key"),
])
def test_incomplete_gate_retains_candidate_sarif(paths, monkeypatch, capsys, failure, reason):
    baseline, candidate, artifacts, runner_output = paths
    calls(baseline, ("OLD_URL",))
    calls(candidate, ("OLD_URL", "NEW_URL"), shift=4)
    if failure == "diagnostic":
        (candidate / "broken.py").write_text("def broken(", encoding="utf-8")
    if failure == "missing-baseline":
        baseline = baseline.with_name("missing-baseline")
        paths = baseline, candidate, artifacts, runner_output
    invocation = paths
    if failure == "relative-baseline":
        monkeypatch.chdir(baseline.parent)
        invocation = (Path(baseline.name), candidate, artifacts, runner_output)
    scan = pr_gate.scan_root
    captured = {}

    def producer(root, workdir):
        if root == baseline:
            assert failure != "relative-baseline"
            record = runner_output.read_text(encoding="utf-8")
            assert record.startswith("sarif_path=")
            path = Path(record.removeprefix("sarif_path=").removesuffix("\n"))
            assert path.read_bytes() == captured["data"]
            if failure == "malformed-baseline":
                return 0, b'{"version":"2.1.0", "runs":'
        status, data = scan(root, workdir)
        if root == candidate:
            if failure == "nonzero":
                assert status == 0
                status = -15  # A producer can be interrupted after emitting valid SARIF.
            if failure == "diagnostic":
                assert status == 2
                status = 0  # Diagnostics alone must still make comparison incomplete.
            if failure == "unkeyed":
                report = json.loads(data)
                finding = next(entry for entry in report["runs"][0]["results"]
                               if entry["properties"].get("env_key") == "NEW_URL")
                del finding["partialFingerprints"]["pqtlsFinding/v1"]
                assert "primaryLocationLineHash" in finding["partialFingerprints"]
                data = json.dumps(report).encode()
            captured["data"] = data
        return status, data

    monkeypatch.setattr(pr_gate, "scan_root", producer)
    assert pr_gate.main(arguments(invocation)) == 2
    summary = json.loads(capsys.readouterr().out)
    assert summary["reason"] == reason and summary["introduced"] is None
    if failure == "nonzero":
        assert summary["candidate_status"] == -15
    assert saved_report(paths, summary) == captured["data"]


@pytest.mark.parametrize("relative_baseline", [False, True])
def test_gate_does_not_write_outputs_in_input_checkout(paths, monkeypatch, capsys, relative_baseline):
    baseline, candidate, _, runner_output = paths
    inside = (baseline if relative_baseline else candidate) / "results"
    inside.mkdir()
    if relative_baseline:
        monkeypatch.chdir(baseline.parent)
        baseline = Path(baseline.name)

    def unexpected_scan(*_args):
        pytest.fail("the output boundary must be checked before either scan")

    monkeypatch.setattr(pr_gate, "scan_root", unexpected_scan)
    assert pr_gate.main(arguments((baseline, candidate, inside, runner_output))) == 2
    assert json.loads(capsys.readouterr().out)["sarif_path"] == ""
    assert list(inside.iterdir()) == [] and runner_output.read_text(encoding="utf-8") == ""
