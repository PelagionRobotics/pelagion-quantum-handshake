"""Standalone stdlib-only helper, launched with a group-aware Python interpreter."""

import json
import os
from pathlib import Path
import ssl
import sys
from collections import Counter
from http.server import BaseHTTPRequestHandler, HTTPServer


EXPECTED_GROUP = "X25519MLKEM768"


def publish(path, data):
    pending = path.with_suffix(".tmp")
    pending.write_text(json.dumps(data), encoding="utf-8")
    os.replace(pending, path)


class FixtureServer(HTTPServer):
    def __init__(self, directory, context):
        self.directory = directory
        self.context = context
        self.groups = Counter()
        self.handshake_errors = Counter()
        self.started = self.settled = 0
        self.incomplete = False
        self.publish_evidence()
        super().__init__(("127.0.0.1", 0), Handler)

    def publish_evidence(self):
        publish(self.directory / "evidence.json", {
            "groups": self.groups,
            "handshake_errors": self.handshake_errors,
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
            reason = getattr(exc, "reason", None) or type(exc).__name__
            self.handshake_errors[reason] += 1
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
    with FixtureServer(directory, context) as server:
        publish(directory / "ready.json", {"port": server.server_port})
        server.serve_forever()


if __name__ == "__main__":
    try:
        main(Path(sys.argv[1]))
    except Exception as exc:
        sys.exit(f"TLS helper: {exc} ({ssl.OPENSSL_VERSION})")
