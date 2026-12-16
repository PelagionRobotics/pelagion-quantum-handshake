"""Local TLS servers and certificates for the client-certificate tests. Not a test module."""
import datetime
import os
from pathlib import Path
import queue
import secrets
import socket
import ssl
import struct
import sys
import threading
import time

import pytest
import trustme
from cryptography.hazmat.primitives import serialization

RUNTIME = (hasattr(ssl.SSLContext, "set_groups") and hasattr(ssl.SSLSocket, "group")
           and hasattr(ssl.SSLSocket, "client_sigalg"))
requires_runtime = pytest.mark.skipif(
    not RUNTIME and os.environ.get("PQTLS_REQUIRE_HYBRID") != "1",
    reason="requires Python 3.15+ TLS group and signature-algorithm inspection")
HYBRID = "X25519MLKEM768"
# How many times a test may ask a server for one refusal: see until_read().
TRIES = 5 if sys.platform == "win32" else 1


def until_read(attempt, lost):
    """Call attempt() until lost(result) is false. Return the last result and how many calls were made.

    A server that refuses sends its alert and closes at once. Windows can turn that close into a reset
    that discards the alert, although it had arrived, and the client then has a lost connection where
    it should have a refusal. That happens to single attempts, so Windows gets TRIES of them and every
    other platform gets one. A refusal that no attempt reads is handed back as it was observed, and
    the calling test fails on it.
    """
    for made in range(1, TRIES + 1):
        result = attempt()
        if not lost(result):
            break
    return result, made


class _Absent:
    """An attribute that its class does not have, also when a base class has it."""

    def __get__(self, *_):
        raise AttributeError("_msg_callback")

    __set__ = __get__


def without_message_callback(monkeypatch):
    """Make this a runtime whose TLS contexts have no message callback."""
    monkeypatch.setattr(ssl.SSLContext, "_msg_callback", _Absent())
    assert not hasattr(ssl.SSLContext, "_msg_callback")


def _chain(cert):
    return b"".join(pem.bytes() for pem in cert.cert_chain_pems)


class PKI:
    """A server CA and leaf, and client certificates from a separate client CA.

    Every private key file starts with a marker line, which OpenSSL skips, so a test can show that
    no file content reaches output. The encrypted key's passphrase is a marker too."""

    def __init__(self, directory):
        self.directory = d = Path(directory)
        d.mkdir(parents=True, exist_ok=True)
        self.key_marker = "pqtls-leak-marker-key-" + secrets.token_hex(8)
        self.passphrase = "pqtls-leak-marker-pass-" + secrets.token_hex(8)
        self.key_files = []
        server_ca, client_ca, other_ca = trustme.CA(), trustme.CA(), trustme.CA()
        server_ca.cert_pem.write_to_path(d / "ca.pem")
        client_ca.cert_pem.write_to_path(d / "client-ca.pem")
        leaf = server_ca.issue_cert("localhost", "127.0.0.1")
        leaf.private_key_pem.write_to_path(d / "server.key")
        (d / "server.pem").write_bytes(_chain(leaf))
        now = datetime.datetime.now(datetime.timezone.utc)
        day = datetime.timedelta(days=1)
        good = self._issue(client_ca, "client")
        self._issue(client_ca, "expired", not_before=now - 30 * day, not_after=now - day)
        self._issue(client_ca, "future", not_before=now + day, not_after=now + 30 * day)
        self._issue(other_ca, "stranger")
        self._issue(client_ca, "rsa", key_type=trustme.KeyType.RSA)
        key = serialization.load_pem_private_key(good.private_key_pem.bytes(), None)
        self._key("encrypted.key", key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
            serialization.BestAvailableEncryption(self.passphrase.encode())))
        self._key("combined.pem", (d / "client.pem").read_bytes() + (d / "client.key").read_bytes())
        self._key("notakey.key", b"-----BEGIN PRIVATE KEY-----\nbm90IGEga2V5\n-----END PRIVATE KEY-----\n")

    def _key(self, name, data):
        path = self.directory / name
        path.write_bytes(f"{self.key_marker}\n".encode() + data)
        self.key_files.append(path)
        return path

    def _issue(self, ca, stem, **kwargs):
        cert = ca.issue_cert("client.test", **kwargs)
        self._key(f"{stem}.key", cert.private_key_pem.bytes())
        (self.directory / f"{stem}.pem").write_bytes(_chain(cert))
        return cert

    def __getitem__(self, name):
        return str(self.directory / name)

    def pair(self, stem):
        return ["--client-cert", self[f"{stem}.pem"], "--client-key", self[f"{stem}.key"]]

    def secrets(self):
        """The marker strings and every base64 line of every private key, which must never appear."""
        found = {self.key_marker, self.passphrase}
        for path in self.key_files:
            inside = False
            for line in path.read_text().splitlines():
                if line.startswith("-----"):
                    inside = line.startswith("-----BEGIN") and "PRIVATE KEY" in line
                elif inside and len(line) >= 16:
                    found.add(line)
        return found

    def assert_absent(self, *blobs):
        hidden = self.secrets()
        for blob in blobs:
            text = blob.decode("latin-1") if isinstance(blob, (bytes, bytearray)) else str(blob)
            leaked = sorted(secret for secret in hidden if secret in text)
            assert not leaked, f"private key or passphrase material in output: {len(leaked)} item(s)"


def snapshot(*roots):
    files = {}
    for root in roots:
        for path in Path(root).rglob("*"):
            if path.is_file() and not path.is_symlink():
                files[path] = (path.stat().st_mtime_ns, path.stat().st_size)
    return files


def written(before, *roots):
    """Contents of every file that is new or changed under the roots since the snapshot."""
    after = snapshot(*roots)
    return [path.read_bytes() for path, stamp in after.items() if before.get(path) != stamp]


class Server:
    """A loopback TLS 1.3 server that records what it saw.

    mode 'tls': the handshake demands a client certificate (CERT_REQUIRED).
    mode 'http': the handshake asks but does not insist; a request without one gets HTTP 400, as
    NGINX documents for ssl_verify_client. A Python stand-in, not NGINX.
    mode 'none': no client certificate is asked for.

    tickets: TLS 1.3 session tickets sent after the handshake (OpenSSL's default, 2, when None). With
    0 the server is silent after the handshake, so a client waits for its whole verdict window.
    hang_up: 'close' or 'reset' ends each connection after the handshake, without an alert: straight
    away, or hang_up_after seconds later."""

    def __init__(self, pki, mode, *, groups=HYBRID + ":X25519", client_sigalgs=None, tls12=False, tickets=None,
                 hang_up=None, hang_up_after=0):
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2 if tls12 else ssl.TLSVersion.TLSv1_3
        ctx.set_groups(groups)
        ctx.load_cert_chain(pki["server.pem"], pki["server.key"])
        if mode != "none":
            ctx.verify_mode = ssl.CERT_REQUIRED if mode == "tls" else ssl.CERT_OPTIONAL
            ctx.load_verify_locations(pki["client-ca.pem"])
        if client_sigalgs:
            ctx.set_client_sigalgs(client_sigalgs)
        if tickets is not None:
            ctx.num_tickets = tickets
        self.ctx, self.mode, self.records, self.hang_up, self.hang_up_after = ctx, mode, [], hang_up, hang_up_after
        self.sock = socket.create_server(("127.0.0.1", 0))
        self.sock.settimeout(0.1)  # Closing a socket does not wake a blocked accept() on Linux.
        self.port = self.sock.getsockname()[1]
        self.url = f"https://127.0.0.1:{self.port}"
        self.stopping = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.stopping.set()
        self.thread.join(timeout=10)
        self.sock.close()

    def _run(self):
        while not self.stopping.is_set():
            try:
                raw, _ = self.sock.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            record = {}
            raw.settimeout(3)
            try:
                tls = self.ctx.wrap_socket(raw, server_side=True)
            except OSError as exc:
                record["handshake"] = getattr(exc, "reason", None) or type(exc).__name__
                raw.close()
                self.records.append(record)
                continue
            record.update(handshake="completed", group=tls.group(),
                          certificate=bool(tls.getpeercert(binary_form=True)))
            if self.hang_up:
                time.sleep(self.hang_up_after)
                if self.hang_up == "reset":
                    tls.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
                tls.close()
                record["request"] = self.hang_up
                self.records.append(record)
                continue
            try:
                data = tls.recv(4096)
                if not data:
                    record["request"] = None
                elif self.mode == "http" and not record["certificate"]:
                    tls.sendall(b"HTTP/1.0 400 Bad Request\r\n\r\nNo required SSL certificate was sent\n")
                    record["request"] = 400
                else:
                    tls.sendall(b"HTTP/1.0 200 OK\r\nContent-Length: 3\r\n\r\nok\n")
                    record["request"] = 200
            except (BrokenPipeError, ConnectionResetError):
                # The client left without a request while OpenSSL still sent a session ticket: a client
                # ends its verdict wait at the first ticket.
                record["request"] = None
            except OSError as exc:
                record["request"] = getattr(exc, "reason", None) or type(exc).__name__
            try:
                tls.close()
            except OSError:
                pass
            self.records.append(record)

    def seen(self, count=1, timeout=6):
        deadline = time.monotonic() + timeout
        while len(self.records) < count and time.monotonic() < deadline:
            time.sleep(0.02)
        return self.records


class Relay:
    """A TCP hop in front of a local server, like a port-forward or a TCP load balancer: the connect to
    it completes at once, whatever stands behind it.

    Each chunk is passed on `up` (client to server) or `down` seconds after it arrived; delays do not
    add up. The first `skip` client chunks pass at once: skip=1 lets the ClientHello through and holds
    the client's next flight, as a server that is slow to judge the client's certificate."""

    def __init__(self, port, *, up=0.0, down=0.0, skip=0):
        self.upstream, self.up, self.down, self.skip = port, up, down, skip
        self.sock = socket.create_server(("127.0.0.1", 0))
        self.sock.settimeout(0.1)
        self.port = self.sock.getsockname()[1]
        self.url = f"https://127.0.0.1:{self.port}"
        self.stopping = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.stopping.set()
        self.thread.join(timeout=10)
        self.sock.close()

    def _run(self):
        while not self.stopping.is_set():
            try:
                client, _ = self.sock.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            threading.Thread(target=self._connect, args=(client,), daemon=True).start()

    def _connect(self, client):
        try:
            server = socket.create_connection(("127.0.0.1", self.upstream), timeout=10)
        except OSError:
            client.close()
            return
        client.settimeout(10)
        pipes = [threading.Thread(target=self._pipe, args=args, daemon=True)
                 for args in ((client, server, self.up, self.skip), (server, client, self.down, 0))]
        for pipe in pipes:
            pipe.start()
        for pipe in pipes:
            pipe.join(timeout=30)
        client.close()
        server.close()

    @staticmethod
    def _pipe(source, dest, delay, skip):
        chunks = queue.Queue()

        def read():
            count = 0
            while True:
                try:
                    data = source.recv(65536)
                except OSError:
                    data = b""
                count += 1
                chunks.put((time.monotonic() + (delay if count > skip else 0), data))
                if not data:
                    return

        threading.Thread(target=read, daemon=True).start()
        while True:
            due, data = chunks.get()
            time.sleep(max(0.0, due - time.monotonic()))
            try:
                if not data:
                    dest.shutdown(socket.SHUT_WR)
                    return
                dest.sendall(data)
            except OSError:
                return
