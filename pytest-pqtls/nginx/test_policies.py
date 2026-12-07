"""Integration test for the packaged policies on an isolated NGINX listener.

Run using a group-aware Python 3.15+, an OpenSSL 3.5+ NGINX build, and the
OpenSSL CLI. All connections go to loopback.
"""
import argparse
from contextlib import contextmanager
from pathlib import Path
import socket
import ssl
import subprocess
import tempfile
import time


@contextmanager
def serve(nginx, root, profile, policy_file=None, *, collector_log=None):
    with socket.socket() as reserve:
        reserve.bind(("127.0.0.1", 0))
        port = reserve.getsockname()[1]
    policy = policy_file or Path(__file__).resolve().parent / "policies" / f"{profile}-hybrid.conf"
    log = root / f"{profile}.log"
    conf = root / "nginx.conf"
    temps = "\n".join(f'{name}_temp_path "{root}/{name}";' for name in
                      ("client_body", "proxy", "fastcgi", "uwsgi", "scgi"))
    protocols = "ssl_protocols TLSv1.2 TLSv1.3;" if profile == "prefer" else ""
    collector_format = "log_format pqtls_live 'pqtls1|$ssl_protocol|$ssl_curve';" if collector_log else ""
    collector_access = f'access_log "{collector_log}" pqtls_live;' if collector_log else ""
    conf.write_text(f"""
daemon off;
worker_processes 1;
pid "{root}/nginx.pid";
error_log stderr warn;
events {{}}
http {{
  {temps}
  {collector_format}
  log_format evidence '$ssl_protocol|$ssl_curve|$uri';
  server {{
    listen 127.0.0.1:{port} ssl default_server;
    server_name localhost;
    {protocols}
    ssl_certificate "{root}/cert.pem";
    ssl_certificate_key "{root}/key.pem";
    include "{policy}";
    access_log "{log}" evidence;
    {collector_access}
    location / {{ return 200 'ok'; }}
  }}
}}
""")
    args = [nginx, "-p", str(root) + "/", "-e", "stderr", "-c", conf]
    subprocess.run(args + ["-t"], check=True, capture_output=True)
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
            yield port, log
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()


def request(port, ctx, label, expected_group):
    with socket.create_connection(("127.0.0.1", port), timeout=3) as raw:
        try:
            tls = ctx.wrap_socket(raw, server_hostname="localhost")
        except ssl.SSLError as exc:
            if expected_group is not None or exc.reason not in {
                "SSLV3_ALERT_HANDSHAKE_FAILURE", "TLSV1_ALERT_PROTOCOL_VERSION",
            }:
                raise
            return
        with tls:
            if expected_group is None:
                raise AssertionError(f"{label}: expected TLS handshake rejection")
            assert tls.group().lower() == expected_group.lower(), (label, tls.group())
            assert not tls.session_reused
            tls.sendall(f"GET /{label} HTTP/1.0\r\nHost: localhost\r\n\r\n".encode())
            reply = bytearray()
            while chunk := tls.recv(4096):
                reply.extend(chunk)
            assert reply.startswith(b"HTTP/1.1 200 OK") and reply.endswith(b"ok"), label


def run(nginx, root, key_args):
    subprocess.run(["openssl", "req", "-x509", "-newkey", *key_args, "-nodes", "-days", "1",
                    "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost",
                    "-keyout", root/"key.pem", "-out", root/"cert.pem"], check=True, capture_output=True)
    hybrid = "X25519MLKEM768"
    for profile in ["prefer", "require"]:
        expected_paths = []
        with serve(nginx, root, profile) as (port, log):
            for label, groups, version, result in [
                ("hybrid", hybrid, ssl.TLSVersion.TLSv1_3, hybrid),
                ("classical-share-first", "*X25519:X25519MLKEM768", ssl.TLSVersion.TLSv1_3, hybrid),
                ("classical", "X25519", ssl.TLSVersion.TLSv1_3, "X25519" if profile == "prefer" else None),
                ("tls12", "X25519:P-256", ssl.TLSVersion.TLSv1_2, "X25519" if profile == "prefer" else None),
            ]:
                ctx = ssl.create_default_context(cafile=str(root/"cert.pem"))
                ctx.minimum_version = ctx.maximum_version = version
                ctx.set_groups(groups)
                request(port, ctx, label, result)
                if result:
                    expected_paths.append("/" + label)
            # Check exactly the requests that reached NGINX's HTTP handler.
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                if [line.split("|")[-1] for line in log.read_text().splitlines()] == expected_paths:
                    break
                time.sleep(.02)
            else:
                raise AssertionError(log.read_text())
        print(f"PASS {profile}: {len(expected_paths)} HTTP successes, {4-len(expected_paths)} handshake rejections")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nginx", required=True, help="Local NGINX executable")
    args = parser.parse_args()
    for label, key_args in [("rsa", ["rsa:2048"]), ("ecdsa", ["ec", "-pkeyopt", "ec_paramgen_curve:P-256"])]:
        with tempfile.TemporaryDirectory(prefix=f"pqtls-policy-{label}-") as tmp:
            print(f"Certificate: {label}", flush=True)
            run(args.nginx, Path(tmp), key_args)
