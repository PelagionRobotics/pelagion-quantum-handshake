"""Exercise the release executable and, with --nginx, negotiate two real TLS groups."""
import argparse
import http.client
import ssl
from contextlib import contextmanager, ExitStack
from pathlib import Path
import re
import socket
import subprocess
import tempfile
import time
from urllib.request import urlopen


def wait(check, timeout=8):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if check():
                return
        except (OSError, KeyError):
            pass
        time.sleep(0.05)
    raise AssertionError(f"condition timed out: {check}")


def unused_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@contextmanager
def process(args):
    with subprocess.Popen(args) as proc:
        try:
            yield
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()


@contextmanager
def collector(binary, log, *options):
    port = unused_port()
    def metrics():
        with urlopen(f"http://127.0.0.1:{port}/metrics", timeout=1) as response:
            return response.read().decode()
    with process([binary, "--log", log, "--listen", f"127.0.0.1:{port}", *options]):
        wait(metrics)
        yield metrics


def counter(metrics, name, value):
    return f"{name} {value}" in metrics().splitlines()


def records(metrics, **expected):
    text = metrics()
    actual = dict(re.findall(r'pqtls_live_requests_total\{class="(\w+)"\} (\d+)', text))
    return all(int(actual[key]) == val for key, val in expected.items())


def sessions(metrics, **expected):
    """Compare the fresh/resumed split, keyed as <session>_<class>."""
    text = metrics()
    found = re.findall(r'pqtls_live_session_requests_total\{class="(\w+)",session="(\w+)"\} (\d+)', text)
    actual = {f"{session}_{name}": int(count) for name, session, count in found}
    return all(actual[key] == val for key, val in expected.items())


def append(path, text):
    with path.open("a") as out:
        out.write(text)


def test_log(binary, root):
    log = root / "events.log"
    # Boot with a partial historical line. It should never become a fresh event.
    log.write_text("pqtls1|TLSv1.3|X25519\npqtls1|TLSv1.3|X")
    with collector(binary, log) as metrics:
        wait(lambda: counter(metrics, "pqtls_live_log_source_up", 1))
        append(log, "25519\npqtls1|TLSv1.3|X25519ML")
        time.sleep(0.2)
        assert records(metrics, hybrid=0, classical=0)
        append(log, "KEM768\npqtls1|TLSv1.3|-\npqtls1|TLSv1.3|future-group\n")
        wait(lambda: records(metrics, hybrid=1, classical=0, missing=1, unknown=1))
        log.rename(root / "old.log")
        wait(lambda: counter(metrics, "pqtls_live_log_source_up", 0))
        log.write_text("pqtls1|TLSv1.3|0x001d\ninvalid-record\n")
        wait(lambda: records(metrics, classical=1))
        wait(lambda: counter(metrics, "pqtls_live_invalid_records_total", 1))
        append(root / "old.log", "pqtls1|TLSv1.3|X25519\n")
        wait(lambda: records(metrics, classical=2))
        log.write_text("")
        time.sleep(0.3)
        append(log, "pqtls1|TLSv1.3|0x11ec\n")
        wait(lambda: records(metrics, hybrid=2))
    print("PASS log tail, partial writes, missing/unknown groups, rename, recovery and truncation", flush=True)


def test_replay_and_restart(binary, root):
    log = root / "replay.log"
    log.write_text("pqtls1|TLSv1.3|0x11ed\npqtls1|TLSv1.3|0x11eb\npqtls1|TLSv1.3|")
    with collector(binary, log, "--from-start") as metrics:
        wait(lambda: records(metrics, hybrid=2, classical=0))
        append(log, "X25519\n")
        wait(lambda: records(metrics, hybrid=2, classical=1))
    with collector(binary, log) as metrics:
        wait(lambda: counter(metrics, "pqtls_live_log_source_up", 1))
        append(log, "pqtls1|TLSv1.3|-\n")
        wait(lambda: records(metrics, hybrid=0, classical=0, missing=1))
    print("PASS replay and default restart semantics", flush=True)


def test_session_split(binary, root):
    log = root / "sessions.log"
    log.write_text("")
    with collector(binary, log) as metrics:
        wait(lambda: counter(metrics, "pqtls_live_log_source_up", 1))
        # Two full handshakes, three resumed sessions, and one record in the older format without the flag.
        append(log, "pqtls2|TLSv1.3|X25519MLKEM768|.\npqtls2|TLSv1.3|X25519MLKEM768|r\n"
                    "pqtls2|TLSv1.3|0x11ec|r\npqtls2|TLSv1.3|X25519|.\npqtls2|TLSv1.2|prime256v1|r\n"
                    "pqtls1|TLSv1.3|X25519MLKEM768\n")
        wait(lambda: records(metrics, hybrid=4, classical=2, missing=0, unknown=0))
        assert sessions(metrics, fresh_hybrid=1, resumed_hybrid=2, fresh_classical=1, resumed_classical=1,
                        fresh_missing=0, resumed_missing=0, fresh_unknown=0, resumed_unknown=0)
        # A flag outside NGINX's two values is a malformed record, never a guess.
        append(log, "pqtls2|TLSv1.3|X25519|x\npqtls2|TLSv1.3|X25519\n")
        wait(lambda: counter(metrics, "pqtls_live_invalid_records_total", 2))
        assert records(metrics, hybrid=4, classical=2)
        assert sessions(metrics, fresh_classical=1, resumed_classical=1)
    print("PASS fresh and resumed sessions counted separately, older format still counted", flush=True)


def test_created_after_start(binary, root):
    log = root / "created-later.log"
    with collector(binary, log) as metrics:
        wait(lambda: counter(metrics, "pqtls_live_log_source_up", 0))
        # A retry interval elapses while the configured file is absent.
        time.sleep(0.25)
        log.write_text("pqtls1|TLSv1.3|0x11ec\n")
        wait(lambda: records(metrics, hybrid=1))
        assert counter(metrics, "pqtls_live_log_source_up", 1)
    print("PASS first line of a newly created log", flush=True)


def test_retry_limit(binary, root):
    log = root / "limited.log"
    with collector(binary, log, "--max-retries", "0") as metrics:
        time.sleep(0.25)
        log.write_text("pqtls1|TLSv1.3|0x11ec\n")
        time.sleep(0.25)
        assert counter(metrics, "pqtls_live_log_source_up", 0)
        assert records(metrics, hybrid=0)
    log.unlink()
    with collector(binary, log, "--retry-ms", "80", "--retry-max-ms", "160", "--max-retries", "20") as metrics:
        time.sleep(0.2)
        log.write_text("pqtls1|TLSv1.3|0x11ec\n")
        wait(lambda: records(metrics, hybrid=1) and counter(metrics, "pqtls_live_log_source_up", 1))
    invalid = subprocess.run([binary, "--log", log, "--poll-ms", "0"], capture_output=True)
    assert invalid.returncode != 0 and b"positive" in invalid.stderr
    print("PASS disabled and bounded source retries, bad arguments", flush=True)


def test_nginx(binary, nginx, root, mode, config="nginx-http.conf", flagged=False):
    log = root / "nginx.log"
    log.touch()
    port = unused_port()
    plain_port = unused_port()
    while plain_port == port:
        plain_port = unused_port()
    key, cert = root / "key.pem", root / "cert.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost",
                    "-keyout", key, "-out", cert], check=True, capture_output=True)
    snippet = Path(__file__).resolve().parents[1] / "examples" / config
    preset = snippet.parent / "log-modes" / f"{mode}.conf"
    local_preset = root / "log-mode.conf"
    # Preserve the shipped configuration and redirect its log into the test directory.
    local_preset.write_text(preset.read_text().replace("/var/log/nginx/pqtls-live.log", f'"{log}"'))
    generated = root / "nginx.conf"
    generated.write_text(f"""
daemon off;
worker_processes 1;
pid "{root}/nginx.pid";
error_log stderr warn;
events {{}}
http {{
  include "{snippet}";
  client_body_temp_path "{root}/body";
  proxy_temp_path "{root}/proxy";
  fastcgi_temp_path "{root}/fastcgi";
  uwsgi_temp_path "{root}/uwsgi";
  scgi_temp_path "{root}/scgi";
  server {{
    listen 127.0.0.1:{port} ssl;
    listen 127.0.0.1:{plain_port};
    ssl_certificate "{cert}";
    ssl_certificate_key "{key}";
    ssl_protocols TLSv1.3;
    ssl_ecdh_curve X25519MLKEM768:X25519;
    include "{local_preset}";
    location / {{ return 200 'ok'; }}
  }}
}}
""")
    def ready():
        with socket.create_connection(("127.0.0.1", port), timeout=0.25):
            return True
    args = [nginx, "-p", str(root) + "/", "-e", "stderr", "-c", generated]
    subprocess.run([*args, "-t"], check=True)
    with ExitStack() as stack:
        stack.enter_context(process(args))
        wait(ready)
        metrics = stack.enter_context(collector(binary, log))
        wait(lambda: counter(metrics, "pqtls_live_log_source_up", 1))
        for group in ["X25519MLKEM768", "X25519"]:
            result = subprocess.run(
                ["openssl", "s_client", "-connect", f"127.0.0.1:{port}", "-servername", "localhost",
                 "-verify_return_error", "-verify_hostname", "localhost", "-CAfile", cert,
                 "-tls1_3", "-groups", group, "-quiet", "-ign_eof"],
                input=b"GET / HTTP/1.0\r\nHost: localhost\r\nConnection: close\r\n\r\n",
                capture_output=True, timeout=5, check=True)
            assert b"200 OK" in result.stdout, result.stdout
        wait(lambda: records(metrics, hybrid=1, classical=1))
        with urlopen(f"http://127.0.0.1:{plain_port}/", timeout=3) as response:
            assert response.read() == b"ok"

        context = ssl.create_default_context(cafile=str(cert))
        context.minimum_version = context.maximum_version = ssl.TLSVersion.TLSv1_3
        if hasattr(context, "set_groups"):
            context.set_groups("X25519")
        else:
            context.set_ecdh_curve("X25519")
        # No HTTP request on this verified TLS connection.
        with socket.create_connection(("127.0.0.1", port), timeout=3) as raw:
            with context.wrap_socket(raw, server_hostname="localhost"):
                pass

        conn = http.client.HTTPSConnection("localhost", port, context=context, timeout=3)
        try:
            conn.connect()
            original = conn.sock
            for _ in range(98):
                conn.request("GET", "/")
                response = conn.getresponse()
                assert (response.status, response.read()) == (200, b"ok")
                assert conn.sock is original, "NGINX did not preserve the TLS connection"
        finally:
            conn.close()
        wait(lambda: records(metrics, hybrid=1, classical=99, unknown=0, missing=0))
        # No client so far offers a saved session, so a format with the reuse flag puts every request on a
        # full handshake. Records in the default format carry no flag and stay out of the session split.
        fresh_hybrid, fresh_classical = (1, 99) if flagged else (0, 0)
        assert sessions(metrics, fresh_hybrid=fresh_hybrid, fresh_classical=fresh_classical,
                        resumed_hybrid=0, resumed_classical=0)
        assert len(log.read_text().splitlines()) == 100

        # One client saves its session and offers it twice, so NGINX resumes twice.
        saved = root / "session.pem"
        for option, resumed in (("-sess_out", False), ("-sess_in", True), ("-sess_in", True)):
            result = subprocess.run(
                ["openssl", "s_client", "-connect", f"127.0.0.1:{port}", "-servername", "localhost",
                 "-verify_return_error", "-verify_hostname", "localhost", "-CAfile", cert,
                 "-tls1_3", "-groups", "X25519MLKEM768", "-ign_eof", option, saved],
                input=b"GET / HTTP/1.0\r\nHost: localhost\r\nConnection: close\r\n\r\n",
                capture_output=True, timeout=5, check=True)
            assert b"200 OK" in result.stdout, result.stdout
            # A session that NGINX did not resume would be a third full handshake, counted as fresh.
            assert (b"Reused, TLSv1.3" in result.stdout) is resumed, result.stdout
        wait(lambda: records(metrics, hybrid=4, classical=99, unknown=0, missing=0))
        fresh_hybrid, fresh_classical, resumed_hybrid = (2, 99, 2) if flagged else (0, 0, 0)
        assert sessions(metrics, fresh_hybrid=fresh_hybrid, fresh_classical=fresh_classical,
                        resumed_hybrid=resumed_hybrid, resumed_classical=0)
        assert len(log.read_text().splitlines()) == 103
        assert counter(metrics, "pqtls_live_invalid_records_total", 0)
    print(f"PASS NGINX {config} {mode}: 103 TLS requests (4 hybrid, 2 of them on a resumed session, and "
          "99 classical), exactly 103 records", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--nginx", help="Path to a hybrid-capable NGINX binary")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        test_log(args.binary.resolve(), root)
        test_replay_and_restart(args.binary.resolve(), root)
        test_session_split(args.binary.resolve(), root)
        test_created_after_start(args.binary.resolve(), root)
        test_retry_limit(args.binary.resolve(), root)
        if args.nginx:
            # The default format first, then the one that carries the session reuse flag.
            for config, flagged in (("nginx-http.conf", False), ("nginx-http-sessions.conf", True)):
                for mode in ("unbuffered", "buffered"):
                    directory = root / f"{Path(config).stem}-{mode}"
                    directory.mkdir()
                    test_nginx(args.binary.resolve(), args.nginx, directory, mode, config, flagged)
