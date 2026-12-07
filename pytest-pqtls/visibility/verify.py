"""Generate representative evidence on an isolated NGINX and validate the report.

Run in a hybrid-capable Python with the wheel and its test dependencies installed.
A second interpreter containing the installed candidate may be selected with
--report-python.
"""
import argparse
from contextlib import ExitStack
import importlib.util
import json
import os
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
import time


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run(cmd, **kwargs):
    return subprocess.run(cmd, check=True, capture_output=True, timeout=30, **kwargs)


def main():
    base = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nginx", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--report-python", default=sys.executable)
    parser.add_argument("--collector", type=Path, default=base / "collector/target/release/pqtls-collector",
                        help="Approved collector executable (default: the local cargo release build)")
    args = parser.parse_args()
    try:
        collector_bin = args.collector.expanduser().resolve(strict=True)
        if not collector_bin.is_file() or not os.access(collector_bin, os.X_OK):
            raise ValueError("not an executable file")
    except (OSError, RuntimeError, ValueError) as exc:
        parser.error(f"--collector {args.collector}: {exc}")
    fixture = load(base / "nginx/test_policies.py")
    collector = load(base / "collector/tests/smoke.py")
    out = args.out.absolute()
    out.mkdir(parents=True, exist_ok=False)
    evidence = out / "evidence"
    evidence.mkdir()
    ids = ["--service", "uploads-api", "--environment", "staging"]
    run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", base / "examples/test_upload.py",
         "--pqtls-metrics-file", evidence / "fixture.prom", "--pqtls-service", "uploads-api",
         "--pqtls-environment", "staging"])
    (evidence / "fixture.exit").write_text("0\n")
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        root = Path(tmp)
        ca, key = root / "cert.pem", root / "key.pem"
        run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
             "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost", "-keyout", key, "-out", ca])
        # Record the control HTTP requests from the preferred policy in the collector format.
        log = root / "requests.log"
        log.touch()
        port, _ = stack.enter_context(fixture.serve(args.nginx.resolve(), root, "prefer", collector_log=log))
        origin = f"https://localhost:{port}"
        read_metrics = stack.enter_context(collector.collector(collector_bin, log, "--from-start"))
        # Each request uses a new verified TLS socket.
        for group in ("X25519MLKEM768", "X25519MLKEM768", "X25519"):
            ctx = ssl.create_default_context(cafile=str(ca))
            ctx.minimum_version = ctx.maximum_version = ssl.TLSVersion.TLSv1_3
            ctx.set_groups(group)
            fixture.request(port, ctx, "visibility", group)
        collector.wait(lambda: collector.records(read_metrics, hybrid=2, classical=1))
        (evidence / "collector.prom").write_text(read_metrics())
        (evidence / "collector.time").write_text(str(time.time()))
        cmd = [sys.executable, "-m", "pytest_pqtls.probe", origin, "--ca-file", ca, "--require-hybrid",
               "--metrics-file", evidence / "probe.prom", *ids]
        (evidence / "probe.json").write_bytes(run(cmd).stdout)
        (evidence / "probe.exit").write_text("0\n")
        drift = [sys.executable, "-m", "pytest_pqtls.drift"]
        settings = ["--nginx", args.nginx.resolve(), "--config", root / "nginx.conf", "--prefix", root]
        approved = root / "approved.json"
        approved.write_bytes(run([*drift, "baseline", *settings, "--policy", "prefer-hybrid", "--origin", origin]).stdout)
        (evidence / "drift.json").write_bytes(run([*drift, "check", *settings, "--baseline", approved, "--ca-file",
                                                   ca, "--connect-ip", "127.0.0.1", "--metrics-file", evidence / "drift.prom", *ids]).stdout)
        (evidence / "drift.exit").write_text("0\n")
    run([args.report_python, "-m", "pytest_pqtls.reporting", *ids, "--deployment", "local-visibility-check",
         "--artifacts", evidence, "--output", out / "report"])
    report = out / "report"
    assert {path.name for path in report.iterdir()} == {"report.html", "report.json"}
    data = json.loads((report / "report.json").read_text(encoding="utf-8"))
    states = {p["key"]: p["state"] for p in data["sections"]}
    assert states == {"fixture": "Hybrid", "probe": "Hybrid", "drift": "Match", "collector": "Observed"}, states
    print(json.dumps(states))


if __name__ == "__main__":
    main()
