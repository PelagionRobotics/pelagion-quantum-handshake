"""The presentation must preserve scanner output and follow terminal capabilities."""
import io
import json
import sys
import threading

import pytest

from pytest_pqtls.discovery import scan, workflow
from pytest_pqtls.discovery.terminal import Terminal


class Screen(io.StringIO):
    def isatty(self):
        return True

    def write(self, text):
        result = super().write(text)
        if "[=#=....]" in text:
            self.animated.set()
        return result

    def __init__(self):
        super().__init__()
        self.animated = threading.Event()


@pytest.fixture
def screen(monkeypatch):
    screen = Screen()
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setenv("TERM", "xterm")
    return screen


def test_pulse_advances_without_blocking_scan_and_cleans_up_on_error(screen, monkeypatch):
    monkeypatch.setattr(sys, "stderr", screen)
    terminal = Terminal()
    with pytest.raises(RuntimeError):
        with terminal.scanning():
            terminal.counted()
            assert screen.animated.wait(3)
            raise RuntimeError("interrupted")
    assert "1 files" in screen.getvalue() or "1 file" in screen.getvalue()
    assert screen.getvalue().endswith("\r")
    assert all(t.name != "pqtls-terminal" for t in threading.enumerate())


@pytest.mark.parametrize("setting", ["quiet", "CI", "dumb", "redirected"])
def test_noninteractive_modes_emit_only_json(setting, tmp_path, capsys, monkeypatch):
    screen = Screen() if setting != "redirected" else io.StringIO()
    monkeypatch.setattr(sys, "stderr", screen)
    monkeypatch.setenv("TERM", "dumb" if setting == "dumb" else "xterm")
    monkeypatch.setenv("CI", "1" if setting == "CI" else "")
    args = [str(tmp_path)] + (["--no-progress"] if setting == "quiet" else [])
    assert scan.main(args) == 0
    assert json.loads(capsys.readouterr().out)["findings"] == []
    assert screen.getvalue() == ""


def test_workflow_progress_reports_actual_outcome(tmp_path, monkeypatch, capsys, screen):
    monkeypatch.setattr(sys, "stderr", screen)
    monkeypatch.setenv("NO_COLOR", "1")
    (tmp_path / "app.py").write_text("from flask import Flask\na=Flask(__name__)\n@a.get('/')\ndef f(): pass\n")
    cfg = tmp_path / "deploy.json"
    cfg.write_text('{"targets":[{"origin":"https://example.test","route_roots":["."]}]}')
    monkeypatch.setattr(workflow.probe, "check_endpoint", lambda *args: ("classical", "negotiated", "X25519"))
    assert workflow.main([str(tmp_path), "--config", str(cfg), "--require-hybrid"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data["endpoint_checks"]["https://example.test"]["result"] == "classical"
    output = screen.getvalue()
    assert "TLS check 1/1" in output and "1 classical" in output and "\x1b" not in output
