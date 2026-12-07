"""Generate real loopback TLS evidence; no cloud account or service is contacted."""
import argparse
from contextlib import contextmanager
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
from shared.cloud_check import HYBRID, PROFILES, measure, write_report


@contextmanager
def local_endpoint(cert, key, groups):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = context.maximum_version = ssl.TLSVersion.TLSv1_3
    context.load_cert_chain(cert, key)
    context.set_groups(groups)
    stop = threading.Event()
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(.15)
        def serve():
            while not stop.is_set():
                try:
                    raw, _ = listener.accept()
                except TimeoutError:
                    continue
                with raw:
                    raw.settimeout(4)
                    try:
                        with context.wrap_socket(raw, server_side=True):
                            pass
                    except OSError:
                        pass
        worker = threading.Thread(target=serve)
        worker.start()
        try:
            yield f"https://localhost:{listener.getsockname()[1]}"
        finally:
            stop.set()
            worker.join()


def make_certificate(directory, hostname="localhost"):
    cert, key = directory / "cert.pem", directory / "key.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-subj", "/CN=" + hostname, "-addext", "subjectAltName=DNS:" + hostname,
                    "-keyout", str(key), "-out", str(cert)], check=True, stdout=subprocess.DEVNULL,
                   stderr=subprocess.PIPE)
    return cert, key


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="New directory for the report")
    parser.add_argument("--profile", choices=PROFILES, default="existing", help="Label for the example")
    parser.add_argument("--policy", choices=("compatible", "hybrid-only"), default="compatible")
    parser.add_argument("--pdf-python", help="Optional Python executable with ReportLab")
    args = parser.parse_args()
    if args.out.exists():
        parser.error("choose a new output directory")
    try:
        if not hasattr(ssl.SSLContext, "set_groups") or not hasattr(ssl.SSLSocket, "group"):
            raise ValueError("use Python 3.15+ with group inspection and OpenSSL 3.5+")
        with tempfile.TemporaryDirectory() as tmp:
            cert, key = make_certificate(Path(tmp))
            groups = HYBRID if args.policy == "hybrid-only" else HYBRID + ":X25519:P-256:P-384"
            with local_endpoint(cert, key, groups) as origin:
                report = measure(origin, args.profile, args.policy, str(cert), "127.0.0.1", local_demo=True)
            write_report(report, args.out, args.pdf_python)
            print(f"{report['provenance']} / {report['verdict']}: {args.out / 'report.html'}")
            return report["exit_code"]
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
