"""Check the real CLI against a running NGINX as files and loaded policy diverge."""
import argparse
import errno
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

from test_policies import serve


def run_test(nginx, root):
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost",
                    "-keyout", root/"key.pem", "-out", root/"cert.pem"], check=True, capture_output=True)
    policies = Path(__file__).resolve().parent / "policies"
    strict = (policies/"require-hybrid.conf").read_text()
    preferred = (policies/"prefer-hybrid.conf").read_text()
    active = root/"active-policy.conf"
    active.write_text(strict)
    baseline = root/"approved.json"
    metrics = root/"drift.prom"
    cli = [sys.executable, "-m", "pytest_pqtls.drift"]
    common = ["--config", root/"nginx.conf", "--prefix", root, "--nginx", nginx]
    with serve(nginx, root, "require", active) as (port, _log):
        capture = subprocess.run([*cli, "baseline", *common, "--origin", f"https://localhost:{port}",
                                  "--policy", "require-hybrid"], text=True, capture_output=True, check=True)
        baseline.write_text(capture.stdout)
        check = [*cli, "check", *common, "--baseline", baseline, "--ca-file", root/"cert.pem",
                 "--connect-ip", "127.0.0.1", "--metrics-file", metrics,
                 "--service", "example", "--environment", "staging"]

        def with_metrics(output):
            command = check.copy()
            command[command.index("--metrics-file") + 1] = output
            return command

        def expect(disk, runtime, *, retry_reload=False, classical_outcome=None, output=metrics):
            deadline = time.monotonic() + 5
            while True:
                run = subprocess.run(with_metrics(output), text=True, capture_output=True, timeout=10)
                data = json.loads(run.stdout)
                observations = data["runtime"].get("probes", {})
                stable = not classical_outcome or observations.get("classical_only", {}).get("outcome") == classical_outcome
                if stable and (data["disk"]["status"], data["runtime"]["status"]) == (disk, runtime):
                    break
                if not retry_reload or time.monotonic() >= deadline:
                    raise AssertionError(data)
                time.sleep(.05)
            expected = 1 if "drift" in (disk, runtime) else 2 if "inconclusive" in (disk, runtime) else 0
            assert run.returncode == expected, data
            snapshot = output.read_text()
            for dim, state in [("disk", disk), ("runtime", runtime)]:
                assert f'dimension="{dim}",result="{state}"}} 1' in snapshot
            assert baseline.read_text() == capture.stdout
            return data

        def expect_refusal(output, disk, runtime, error):
            run = subprocess.run(with_metrics(output), text=True, capture_output=True, timeout=10)
            data = json.loads(run.stdout)
            assert (run.returncode, data["disk"]["status"], data["runtime"]["status"]) == (2, disk, runtime)
            diagnostic = json.loads(run.stderr.splitlines()[-1])
            assert (diagnostic["code"], diagnostic["errno"]) == ("metrics_write_failed", error)

        def workers(master):
            listed = subprocess.run(["ps", "-A", "-o", "ppid=", "-o", "pid="],
                                    text=True, capture_output=True, check=True).stdout
            return {pid for parent, pid in map(str.split, listed.splitlines()) if parent == master}

        def reload():
            # For a moment after the signal, the old worker still answers next to the new one.
            # Wait until it is gone, so that every later check meets only the new settings.
            master = (root/"nginx.pid").read_text().strip()
            old = workers(master)
            os.kill(int(master), signal.SIGHUP)
            deadline = time.monotonic() + 10
            while not (current := workers(master)) or current & old:
                if time.monotonic() >= deadline:
                    raise AssertionError(f"NGINX still runs its old worker after the reload: {old} then {current}")
                time.sleep(.02)

        original_policy = active.read_bytes()
        expect_refusal(active, "match", "match", errno.EPERM)
        assert active.read_bytes() == original_policy
        metrics.write_bytes(b"old snapshot\n")
        expect("match", "match")
        active.write_text(preferred)
        expect("drift", "match")    # Edited on disk, master has not reloaded.
        reload()
        result = expect("drift", "drift", retry_reload=True, classical_outcome="accepted")
        assert result["runtime"]["probes"]["hybrid_capable"]["group"].upper() == "X25519MLKEM768"
        assert result["runtime"]["probes"]["classical_only"]["outcome"] == "accepted"
        # Under the expected prefer policy the same running endpoint matches.
        prefer_baseline = subprocess.check_output([*cli, "baseline", *common,
                  "--origin", f"https://localhost:{port}", "--policy", "prefer-hybrid"], text=True)
        other = root/"prefer.json"
        other.write_text(prefer_baseline)
        override = check.copy()
        override[override.index(baseline)] = other
        assert json.loads(subprocess.check_output(override, text=True))["status"] == "match"
        active.write_text(strict)
        expect("match", "drift")
        reload()
        expect("match", "match", retry_reload=True)
        tighter = subprocess.run(override, capture_output=True, text=True)
        # The report names the outcome of each offer, which tells a wrong verdict from a late reload.
        shown = f"exit {tighter.returncode}\n{tighter.stdout}{tighter.stderr}"
        assert tighter.returncode == 1, shown
        assert json.loads(tighter.stdout)["runtime"]["status"] == "drift", shown
        active.write_text("invalid_nginx_directive;\n")
        previous = metrics.read_bytes()
        expect_refusal(metrics, "inconclusive", "match", errno.EEXIST)
        assert metrics.read_bytes() == previous
        expect("inconclusive", "match", output=root/"invalid-drift.prom")
        active.write_text(strict)
        untrusted = check.copy()
        idx = untrusted.index("--ca-file")
        del untrusted[idx:idx+2]
        failed = subprocess.run(untrusted, capture_output=True, text=True)
        assert failed.returncode == 2
        assert json.loads(failed.stdout)["runtime"]["status"] == "inconclusive"
        assert not _log.read_text().strip(), "drift probes should send no HTTP requests"
    print("PASS strict baseline, protected include, separate metrics refresh, disk-only edit, effective fallback after reload, runtime-only mismatch, prefer baseline, recovery, invalid config and untrusted certificate")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nginx", required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        run_test(args.nginx, Path(tmp))
