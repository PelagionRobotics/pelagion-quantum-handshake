"""Standalone stdlib-only helper, launched with a group-aware Python interpreter."""

import json
import os
from pathlib import Path
import ssl
import sys
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler, HTTPServer


EXPECTED_GROUP = "X25519MLKEM768"
# OpenSSL verify results that mean the client certificate does not chain to the client CA.
_UNTRUSTED = {2, 18, 19, 20, 21}
# One second in all, below the four-second socket timeout here and the five seconds the test waits.
_REPLACE_ATTEMPTS = 100
_REPLACE_PAUSE = 0.01


def refusal(exc):
    """Name a refused client certificate, or return None for any other handshake failure."""
    if getattr(exc, "reason", None) == "PEER_DID_NOT_RETURN_A_CERTIFICATE":
        return "no client certificate"
    if isinstance(exc, ssl.SSLCertVerificationError):
        if exc.verify_code == 10:
            return "expired client certificate"
        if exc.verify_code in _UNTRUSTED:
            return "untrusted client certificate"
        return f"client certificate rejected: {exc.verify_message}"
    return None


def publish(path, data):
    pending = path.with_suffix(".tmp")
    pending.write_text(json.dumps(data), encoding="utf-8")
    for attempt in range(_REPLACE_ATTEMPTS):
        try:
            os.replace(pending, path)
            return
        except PermissionError:
            # Windows refuses the replace while the test process has the file open to read it.
            if attempt == _REPLACE_ATTEMPTS - 1:
                raise
            time.sleep(_REPLACE_PAUSE)


class FixtureServer(HTTPServer):
    def __init__(self, directory, context):
        self.directory = directory
        self.context = context
        self.groups = Counter()
        self.handshake_errors = Counter()
        self.refused = Counter()
        self.started = self.settled = 0
        self.incomplete = False
        self.publish_evidence()
        super().__init__(("127.0.0.1", 0), Handler)

    def publish_evidence(self):
        publish(self.directory / "evidence.json", {
            "groups": self.groups,
            "handshake_errors": self.handshake_errors,
            "refused": self.refused,
            "started": self.started,
            "settled": self.settled,
            "incomplete": self.incomplete,
        })

    def settle(self, *, incomplete=False):
        if self.settled < self.started:
            self.incomplete |= incomplete
            self.settled = self.started
            self.publish_evidence()

    def get_request(self):
        raw, address = super().get_request()
        self.started += 1
        try:
            self.publish_evidence()
        except OSError as exc:
            # HTTPServer would silently ignore an OSError from get_request.
            raw.close()
            raise RuntimeError("Cannot acknowledge accepted TLS connection") from exc
        try:
            raw.settimeout(4)
            return self.context.wrap_socket(raw, server_side=True), address
        except OSError as exc:
            raw.close()
            refused = refusal(exc)
            if refused:
                self.refused[refused] += 1
            else:
                self.handshake_errors[getattr(exc, "reason", None) or type(exc).__name__] += 1
            self.settle()
            raise

    def shutdown_request(self, request):
        try:
            # A handler that exited without a terminal result (e.g. on a
            # socket timeout) cannot leave the previous hybrid evidence clean.
            self.settle(incomplete=True)
        finally:
            super().shutdown_request(request)


class Handler(BaseHTTPRequestHandler):
    # One request per connection makes the observation count unambiguous.
    protocol_version = "HTTP/1.0"

    def handle_one_request(self):
        self.raw_requestline = None
        super().handle_one_request()
        if self.raw_requestline == b"":
            self.server.settle()  # EOF before any HTTP request.

    def send_error(self, code, message=None, explain=None):
        self.server.settle()  # A deliberate HTTP rejection is terminal, but counts no group.
        super().send_error(code, message, explain)

    def do_GET(self):
        self.respond()

    def do_POST(self):
        if self.headers.get("Transfer-Encoding"):
            self.send_error(501, "Supply a body with Content-Length")
            return
        try:
            remaining = int(self.headers.get("Content-Length", "0"))
            if remaining < 0:
                raise ValueError
        except ValueError:
            self.send_error(400, "Invalid Content-Length")
            return
        while remaining:
            block = self.rfile.read(min(remaining, 65536))
            if not block:
                self.send_error(400, "Incomplete upload")
                return
            remaining -= len(block)
        self.respond()

    def respond(self):
        group = self.connection.group()
        self.server.groups[group or "<unavailable>"] += 1
        self.server.settle()
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, fmt, *args):
        pass


def main(directory):
    if not hasattr(ssl.SSLSocket, "group") or not hasattr(ssl.SSLContext, "set_groups"):
        raise RuntimeError("The helper needs Python 3.15+ with ssl group inspection")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = context.maximum_version = ssl.TLSVersion.TLSv1_3
    context.num_tickets = 0
    context.set_groups(EXPECTED_GROUP + ":X25519")
    context.load_cert_chain(directory / "server.pem", directory / "key.pem")
    client_ca = directory / "client-ca.pem"
    if client_ca.exists():
        # Refuse in the handshake, so a refusal is evidence here rather than an HTTP status.
        context.verify_mode = ssl.CERT_REQUIRED
        context.load_verify_locations(client_ca)
    with FixtureServer(directory, context) as server:
        publish(directory / "ready.json", {"port": server.server_port})
        server.serve_forever()


if __name__ == "__main__":
    try:
        main(Path(sys.argv[1]))
    except Exception as exc:
        sys.exit(f"TLS helper: {exc} ({ssl.OPENSSL_VERSION})")
