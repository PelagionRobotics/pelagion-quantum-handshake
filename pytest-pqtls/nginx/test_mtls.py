"""Run a real NGINX that verifies client certificates and record what each client sees.

NGINX's ssl_verify_client completes the TLS handshake and refuses at the HTTP level, so the probe
cannot see the refusal. This checks that, with the hybrid policy and the collector's log format.
Run using a group-aware Python 3.15+ with the toolkit installed and an OpenSSL 3.5+ NGINX build.
All connections go to loopback. With --collector, the collector also reads the access log.
"""
import argparse
from contextlib import contextmanager
import datetime
import json
from pathlib import Path
import re
import socket
import ssl
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

import trustme

HERE = Path(__file__).resolve().parent
HYBRID = "X25519MLKEM768"
# What NGINX does for each client, from its documented ssl_verify_client behaviour.
CASES = {
    "valid": ("200", "SUCCESS"),
    "none": ("400", "NONE"),
    "expired": ("400", "FAILED:certificate has expired"),
    "untrusted": ("400", "FAILED:unable to verify the first certificate"),
}


def credentials(root):
    server_ca, client_ca, other_ca = trustme.CA(), trustme.CA(), trustme.CA()
    server_ca.cert_pem.write_to_path(root / "ca.pem")
    client_ca.cert_pem.write_to_path(root / "client-ca.pem")
    leaf = server_ca.issue_cert("127.0.0.1", "localhost")
    leaf.cert_chain_pems[0].write_to_path(root / "server.pem")
    leaf.private_key_pem.write_to_path(root / "server-key.pem")
    now = datetime.datetime.now(datetime.timezone.utc)
    files = {"none": None}
    for case, ca, validity in [
        ("valid", client_ca, {}),
        ("expired", client_ca, dict(not_before=now - datetime.timedelta(days=30),
                                    not_after=now - datetime.timedelta(days=1))),
        ("untrusted", other_ca, {}),
    ]:
        client = ca.issue_cert("client.test", **validity)
        client.cert_chain_pems[0].write_to_path(root / f"{case}.pem")
        client.private_key_pem.write_to_path(root / f"{case}-key.pem")
        files[case] = (root / f"{case}.pem", root / f"{case}-key.pem")
    return files


@contextmanager
def serve(nginx, root):
    with socket.socket() as reserve:
        reserve.bind(("127.0.0.1", 0))
        port = reserve.getsockname()[1]
    live = root / "pqtls-live.log"
    preset = (HERE.parent / "collector" / "examples" / "log-modes" / "unbuffered.conf").read_text()
    (root / "log-mode.conf").write_text(preset.replace("/var/log/nginx/pqtls-live.log", f'"{live}"'))
    temps = "\n".join(f'{name}_temp_path "{root}/{name}";' for name in
                      ("client_body", "proxy", "fastcgi", "uwsgi", "scgi"))
    conf = root / "nginx.conf"
    conf.write_text(f"""
daemon off;
worker_processes 1;
pid "{root}/nginx.pid";
error_log stderr warn;
events {{}}
http {{
  {temps}
  include "{HERE.parent / 'collector' / 'examples' / 'nginx-http.conf'}";
  log_format evidence '$status|$ssl_client_verify|$ssl_protocol|$ssl_curve|$uri';
  server {{
    listen 127.0.0.1:{port} ssl;
    server_name localhost;
    ssl_certificate "{root}/server.pem";
    ssl_certificate_key "{root}/server-key.pem";
    include "{HERE / 'policies' / 'require-hybrid.conf'}";
    ssl_verify_client on;
    ssl_client_certificate "{root}/client-ca.pem";
    access_log "{root}/evidence.log" evidence;
    include "{root}/log-mode.conf";
    location / {{ return 200 'ok'; }}
  }}
}}
""")
    args = [nginx, "-p", str(root) + "/", "-e", "stderr", "-c", conf]
    checked = subprocess.run(args + ["-t"], capture_output=True, text=True)
    if checked.returncode:
        sys.exit(f"NGINX rejected the test configuration:\n{checked.stderr.strip()}")
    with subprocess.Popen(args, stderr=subprocess.PIPE) as proc:
        try:
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    raise RuntimeError(proc.stderr.read().decode())
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=.2):
                        break
                except OSError:
                    time.sleep(.025)
            else:
                raise TimeoutError("local NGINX startup")
            yield port, live, root / "evidence.log"
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()


def connect(port, root, files):
    context = ssl.create_default_context(cafile=str(root / "ca.pem"))
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    if files:
        context.load_cert_chain(*files)
    raw = socket.create_connection(("127.0.0.1", port), timeout=3)
    try:
        return context.wrap_socket(raw, server_hostname="127.0.0.1")
    except BaseException:
        raw.close()
        raise


def tls_level(port, root, files):
    """Complete the handshake, send nothing, and wait for a verdict as the probe would."""
    with connect(port, root, files) as tls:
        seen = {"group": tls.group(), "client_sigalg": tls.client_sigalg()}
        tls.settimeout(1)
        try:
            data = tls.recv(1)
            seen["then"] = "end of stream" if not data else f"data {data!r}"
        except ssl.SSLError as exc:
            seen["then"] = f"alert {exc.reason}"
        except TimeoutError:
            seen["then"] = "nothing within 1 s"
    return seen


def http_level(port, root, files, case):
    with connect(port, root, files) as tls:
        tls.sendall(f"GET /{case} HTTP/1.0\r\nHost: localhost\r\n\r\n".encode())
        reply = bytearray()
        while chunk := tls.recv(4096):
            reply.extend(chunk)
    head, _, body = bytes(reply).partition(b"\r\n\r\n")
    title = re.search(rb"<title>(.*?)</title>", body)
    return {"status": head.split(b"\r\n", 1)[0].decode(),
            "body": (title[1] if title else body[:40]).decode(errors="replace")}


def new_lines(path, seen, count):
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        lines = path.read_text().splitlines()
        if len(lines) >= seen + count:
            return lines[seen:]
        time.sleep(.02)
    raise AssertionError(f"{path.name}: expected {count} new line(s), have {path.read_text()!r}")


def probe(port, root, files):
    options = ["--client-cert", str(files[0]), "--client-key", str(files[1])] if files else []
    command = [sys.executable, "-m", "pytest_pqtls.probe", f"https://127.0.0.1:{port}",
               "--ca-file", str(root / "ca.pem"), *options, "--require-hybrid"]
    run = subprocess.run(command, capture_output=True, text=True, timeout=30)
    key = files[1].read_text() if files else ""
    for line in key.splitlines():
        if line and not line.startswith("-----"):
            assert line not in run.stdout + run.stderr, "probe output contains private key material"
    try:
        result = json.loads(run.stdout)
    except ValueError:
        result = None
    return {"options": options[::2], "exit": run.returncode, "json": result, "stderr": run.stderr.strip()[-300:]}


def collect(binary, live):
    with socket.socket() as reserve:
        reserve.bind(("127.0.0.1", 0))
        port = reserve.getsockname()[1]
    with subprocess.Popen([binary, "--log", live, "--from-start", "--listen", f"127.0.0.1:{port}"]) as proc:
        try:
            deadline = time.monotonic() + 8
            while True:
                try:
                    with urlopen(f"http://127.0.0.1:{port}/metrics", timeout=1) as response:
                        text = response.read().decode()
                    counts = {k: int(v) for k, v in re.findall(r'pqtls_live_requests_total\{class="(\w+)"\} (\d+)', text)}
                    invalid = int(re.search(r"^pqtls_live_invalid_records_total (\d+)$", text, re.M)[1])
                    if sum(counts.values()) + invalid >= len(CASES):
                        return {"requests": counts, "invalid": invalid}
                except (OSError, TypeError):
                    pass
                if time.monotonic() >= deadline:
                    raise AssertionError("collector did not count the access log")
                time.sleep(.05)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()


def run(nginx, collector, root):
    files = credentials(root)
    report = {"clients": {}, "probe": {}, "problems": []}

    def check(condition, message):
        if not condition:
            report["problems"].append(message)

    with serve(nginx, root) as (port, live, evidence):
        for case, (status, verify) in CASES.items():
            before = [len(path.read_text().splitlines()) for path in (live, evidence)]
            seen = {"tls": tls_level(port, root, files[case])}
            # A connection without a request leaves no access-log line.
            check([len(path.read_text().splitlines()) for path in (live, evidence)] == before,
                  f"{case}: handshake-only connection was logged")
            seen["http"] = http_level(port, root, files[case], case)
            seen["collector_log"], = new_lines(live, before[0], 1)
            seen["evidence_log"], = new_lines(evidence, before[1], 1)
            report["clients"][case] = seen
            check(seen["tls"]["group"] == HYBRID, f"{case}: group {seen['tls']['group']}")
            check((seen["tls"]["client_sigalg"] is None) == (case == "none"), f"{case}: client_sigalg")
            check(seen["tls"]["then"] == "nothing within 1 s", f"{case}: TLS verdict {seen['tls']['then']}")
            check(seen["http"]["status"].split(" ")[1] == status, f"{case}: HTTP {seen['http']['status']}")
            check(seen["evidence_log"] == f"{status}|{verify}|TLSv1.3|{HYBRID}|/{case}",
                  f"{case}: evidence log {seen['evidence_log']}")
            check(seen["collector_log"] == f"pqtls1|TLSv1.3|{HYBRID}", f"{case}: collector log {seen['collector_log']}")

        lines = len(live.read_text().splitlines())
        for case in CASES:
            result = report["probe"][case] = probe(port, root, files[case])
            expected = {"result": "hybrid", "reason": "negotiated", "group": HYBRID}
            if case != "none":
                # The server asked and a certificate was sent; an HTTP-level refusal is invisible.
                expected["client_certificate"] = "presented"
            check(result["exit"] == 0, f"probe {case}: exit {result['exit']} {result['stderr']}")
            check(result["json"] is not None and set(result["json"]) == set(expected) | {"duration_seconds"}
                  and all(result["json"][k] == v for k, v in expected.items()),
                  f"probe {case}: {result['json']}")
        check(len(live.read_text().splitlines()) == lines, "a probe was logged as an HTTP request")
        if collector:
            report["collector"] = collect(collector, live)
            # Accepted and refused requests carry the same group, so the collector counts them alike.
            check(report["collector"] == {"requests": {"hybrid": 4, "classical": 0, "missing": 0, "unknown": 0},
                                          "invalid": 0}, f"collector: {report['collector']}")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nginx", required=True, help="Local NGINX executable")
    parser.add_argument("--collector", help="pqtls-collector executable to read the access log")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="pqtls-mtls-") as tmp:
        report = run(args.nginx, args.collector, Path(tmp))
    print(json.dumps(report, indent=2))
    if report["problems"]:
        sys.exit("FAIL " + "; ".join(report["problems"]))
    print(f"PASS NGINX ssl_verify_client: {len(CASES)} clients, {len(report['probe'])} probe runs"
          + (", collector counts" if args.collector else ""))
