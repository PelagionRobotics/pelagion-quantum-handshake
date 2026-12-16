"""Record what one TLS handshake looked like on the wire and compare two such records.

A fixed client that sees a different handshake from the same address is looking at a changed TLS terminator.
The hello messages come from CPython's private message callback. A runtime without it records them as unknown.
The same callback shows whether the server asked for a client certificate.
"""
import errno
import hashlib
import json
import os
from pathlib import Path
import platform
import secrets
import ssl
import stat
import time


VERSION = 1
_MAX_BYTES = 65536
_HANDSHAKE = 22
_CLIENT_HELLO, _SERVER_HELLO, _ENCRYPTED_EXTENSIONS, _CERTIFICATE_REQUEST, _FINISHED = 1, 2, 8, 13, 20
_SERVER_HELLO_DONE = 14  # TLS 1.2 only.
_KEY_SHARE = 51
# RFC 8446 section 4.1.3: a ServerHello with this random asks the client to retry with another key share.
_RETRY_RANDOM = bytes.fromhex("CF21AD74E59A6111BE1D8C021E65B891C2A211167ABB8C5E079E09E2C8A8339C")
_CLIENT_TEXT = ("python", "openssl", "offered_groups")
# What the client ran on, not what it sent. A difference is named beside the comparison and decides nothing.
_CLIENT_RUNTIME = ("python", "openssl")
_SERVER_TEXT = ("group", "cipher")
_FIELDS = {
    "client": (*_CLIENT_TEXT, "hello_extensions", "hello_digest"),
    "server": (*_SERVER_TEXT, "hello_retry", "hello_extensions", "encrypted_extensions"),
}


class _Reader:
    """Consume a TLS structure from front to back. Reading past its end raises ValueError."""

    def __init__(self, data):
        self._data, self._position = data, 0

    def remaining(self):
        return len(self._data) - self._position

    def take(self, size):
        if size > self.remaining():
            raise ValueError("truncated")
        self._position += size
        return self._data[self._position - size:self._position]

    def vector(self, width):
        return self.take(int.from_bytes(self.take(width), "big"))

    def finish(self):
        if self.remaining():
            raise ValueError("trailing data")


def _extensions(reader):
    """The (type, data) pairs of the extension vector that ends a handshake message, in wire order."""
    vector = _Reader(reader.vector(2))
    reader.finish()
    found = []
    while vector.remaining():
        found.append((int.from_bytes(vector.take(2), "big"), vector.vector(2)))
    return found


def _share_shapes(data):
    """A client key_share extension reduced to the group and key length of each share."""
    extension = _Reader(data)
    shares = _Reader(extension.vector(2))
    extension.finish()
    shapes = b""
    while shares.remaining():
        shapes += shares.take(2) + len(shares.vector(2)).to_bytes(2, "big")
    return shapes


def _client_hello(body):
    """A ClientHello's extension order, and a digest of everything in it that a client repeats on each connection."""
    reader = _Reader(body)
    version, _random, session = reader.take(2), reader.take(32), reader.vector(1)
    suites, compression = reader.vector(2), reader.vector(1)
    extensions = _extensions(reader)
    # The random, the session id and the key share values are new on every connection. The rest is the offer.
    offer = [version, bytes([len(session)]), suites, compression]
    offer += [kind.to_bytes(2, "big") + (_share_shapes(data) if kind == _KEY_SHARE else data)
              for kind, data in extensions]
    digest = hashlib.sha256()
    for part in offer:
        digest.update(len(part).to_bytes(4, "big") + part)
    return [kind for kind, _ in extensions], digest.hexdigest()


def _server_hello(body):
    """Whether a ServerHello is a retry request, and its extension order."""
    reader = _Reader(body)
    _version, random, _session, _suite_and_compression = (
        reader.take(2), reader.take(32), reader.vector(1), reader.take(3))
    return random == _RETRY_RANDOM, [kind for kind, _ in _extensions(reader)]


class Observer:
    """Collect the hello messages of one handshake and what the established connection reports."""

    def __init__(self):
        self._client_seen = False
        self._client_order = self._client_digest = self._server_order = self._encrypted = None
        self._retry = self._connection = None
        self._asked = self._settled = False
        self._listening = None

    def attach(self, context):
        """Listen to the next handshake made from this context when the runtime has the message callback.

        The listening ends by itself once the server has said whether it asks for a client certificate.
        """
        if hasattr(type(context), "_msg_callback"):
            # Kept here as well, because the callback takes itself off the context while it runs.
            self._listening = self.message
            context._msg_callback = self._listening

    def message(self, *arguments):
        # This runs inside the TLS handshake. An exception here, or a call with other arguments from a
        # later runtime, must not fail the connection being observed. A message that does not parse
        # leaves its values unknown.
        try:
            connection, direction, _version, content_type, _message_type, data = arguments
            self._read(direction, content_type, bytes(data))
            if self._settled and self._listening is not None:
                self._listening = None  # One attempt. A connection that keeps the callback is still read.
                self._stop(connection)
        except Exception:
            pass

    @staticmethod
    def _stop(connection):
        """Take the callback off the context and off this connection.

        Nothing that follows belongs in the record. While the callback is set, OpenSSL calls into Python
        between the header and the body of every record it reads. A server's alert is such a record, and
        on Windows a reset that arrives in that pause discards the part not yet read.
        """
        context = connection.context
        context._msg_callback = None
        connection.context = context  # CPython sets a connection's callback from the context it is given.

    def _read(self, direction, content_type, data):
        if content_type != _HANDSHAKE or len(data) < 4 or int.from_bytes(data[1:4], "big") != len(data) - 4:
            return
        kind, body = data[0], data[4:]
        if kind == _CLIENT_HELLO and direction == "write" and not self._client_seen:
            # After a retry request the client sends a second, different hello. The first is the offer.
            self._client_seen = True
            self._client_order, self._client_digest = _client_hello(body)
        elif kind == _SERVER_HELLO and direction == "read":
            retry, order = _server_hello(body)
            self._retry = retry or bool(self._retry)
            if not retry:
                self._server_order = order
        elif kind == _ENCRYPTED_EXTENSIONS and direction == "read":
            self._encrypted = [kind for kind, _ in _extensions(_Reader(body))]
        elif kind == _CERTIFICATE_REQUEST and direction == "read":
            self._asked = True
        elif kind in (_SERVER_HELLO_DONE, _FINISHED) and direction == "read":
            self._settled = True

    def certificate_requested(self):
        """Whether the server asked for a client certificate in this handshake. None when that was not seen.

        A request comes before the server's Finished in TLS 1.3 and before its ServerHelloDone in TLS 1.2.
        So False needs one of the two: without it, or on a runtime without the message callback, nobody
        can say that no request was among the messages.
        """
        if self._asked:
            return True
        return False if self._settled else None

    def connected(self, tls):
        """Keep what the established connection says about itself."""
        # Observation must never change the probe's own result, so a connection that cannot answer gives no record.
        try:
            cipher = tls.cipher()
            self._connection = {"group": tls.group(), "cipher": cipher[0] if cipher else None}
        except Exception:
            self._connection = None

    def record(self, target, offered_groups):
        """Everything this run saw, or None when no handshake completed."""
        if self._connection is None:
            return None
        return {
            "version": VERSION,
            "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "target": target,
            "client": {"python": platform.python_version(), "openssl": ssl.OPENSSL_VERSION,
                       "offered_groups": offered_groups, "hello_extensions": self._client_order,
                       "hello_digest": self._client_digest},
            "server": {**self._connection, "hello_retry": self._retry,
                       "hello_extensions": self._server_order, "encrypted_extensions": self._encrypted},
        }


def stage(path, record):
    """Write the record to a pending file beside its target and return that file. Nothing is replaced yet.

    The pending file gets the permissions of a file that is already at the target.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # A random name of fixed length: no other run shares it, even one with the same process id, and it
    # fits wherever the target's own name fits.
    pending = path.with_name(f".pqtls-handshake.{secrets.token_hex(8)}.pending")
    try:
        # A directory cannot be replaced by a file. Refused here, so that no caller reports a write
        # that the last step could never make. A symbolic link is replaced, whatever it points to.
        if stat.S_ISDIR(path.lstat().st_mode):
            raise IsADirectoryError(errno.EISDIR, os.strerror(errno.EISDIR), str(path))
    except FileNotFoundError:
        pass
    # Created with the default mode so that the umask applies, as it would to any file a command writes.
    descriptor = os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
    # From here on the pending file is this call's own, so removing it never takes another run's file.
    try:
        with open(descriptor, "w", encoding="ascii", newline="\n") as handle:
            handle.write(json.dumps(record) + "\n")
        try:
            pending.chmod(stat.S_IMODE(path.stat().st_mode))
        except FileNotFoundError:
            pass
    except BaseException:
        pending.unlink(missing_ok=True)
        raise
    return pending


def _remove(pending):
    """Remove a pending file where that is possible. Never raises: the caller has its own outcome to report."""
    try:
        pending.unlink(missing_ok=True)
    except PermissionError:
        # Windows does not remove a read-only file, and the pending file has the saved record's permissions.
        try:
            pending.chmod(stat.S_IREAD | stat.S_IWRITE)
            pending.unlink(missing_ok=True)
        except OSError:
            pass
    except OSError:
        pass


def commit(pending, path):
    """Atomically put a staged record in place of the saved one. Tries to remove the pending file on failure."""
    try:
        os.replace(pending, path)
    except BaseException:
        # The error that reaches the caller is the replace that failed, not the cleanup after it.
        _remove(pending)
        raise


def discard(pending):
    """Drop a staged record. The saved one stays as it was."""
    _remove(pending)


def save(path, record):
    """Atomically replace the saved record, keeping the permissions of a file that is already there."""
    commit(stage(path, record), path)


def _is_order(value):
    return value is None or (type(value) is list
                             and all(type(item) is int and 0 <= item <= 0xFFFF for item in value))


def _is_digest(value):
    return value is None or (type(value) is str and len(value) == 64 and not set(value) - set("0123456789abcdef"))


def _load(path):
    """The saved record and None, or None and the reason the file cannot be used."""
    try:
        # Opening without blocking keeps a named pipe from stalling the probe.
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0))
        # On Linux a directory opens here and is only refused by what follows, so this function closes
        # the descriptor itself, whatever it turns out to be.
        try:
            if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                return None, "baseline_unreadable"
            with open(descriptor, "rb", closefd=False) as handle:
                raw = handle.read(_MAX_BYTES + 1)
        finally:
            os.close(descriptor)
    except FileNotFoundError:
        return None, "baseline_missing"
    except (OSError, ValueError):
        return None, "baseline_unreadable"
    try:
        data = json.loads(raw.decode("utf-8")) if len(raw) <= _MAX_BYTES else None
    except (ValueError, RecursionError):
        data = None
    if (type(data) is not dict or set(data) != {"version", "recorded_at", "target", "client", "server"}
            or type(data["version"]) is not int or data["version"] != VERSION
            or type(data["recorded_at"]) is not str or type(data["target"]) is not str
            or any(type(data[side]) is not dict or set(data[side]) != set(fields)
                   for side, fields in _FIELDS.items())):
        return None, "baseline_invalid"
    client, server = data["client"], data["server"]
    if not (all(type(client[field]) is str for field in _CLIENT_TEXT)
            and all(server[field] is None or type(server[field]) is str for field in _SERVER_TEXT)
            and (server["hello_retry"] is None or type(server["hello_retry"]) is bool)
            and _is_digest(client["hello_digest"])
            and all(_is_order(value) for value in (
                client["hello_extensions"], server["hello_extensions"], server["encrypted_extensions"]))):
        return None, "baseline_invalid"
    return data, None


def compare(saved, current):
    """Say whether the server side changed between a saved record and the current run."""
    if current is None:
        return {"status": "not_comparable", "reason": "no_handshake"}
    if saved["target"] != current["target"]:
        return {"status": "not_comparable", "reason": "target_mismatch"}
    changed, not_compared, runtime = {"client": [], "server": []}, [], []
    for side, fields in _FIELDS.items():
        for field in fields:
            before, after = saved[side][field], current[side][field]
            if before is None or after is None:
                # A value one of the runs could not read is neither a change nor a match.
                not_compared.append(f"{side}.{field}")
            elif before != after:
                difference = {"field": f"{side}.{field}", "before": before, "after": after}
                # The client is what it sends: its offered groups, its extension order and the digest of
                # its hello. A Python or OpenSSL update that sends the same hello is the same client.
                (runtime if side == "client" and field in _CLIENT_RUNTIME else changed[side]).append(difference)
    # Another offer can cause another reply. The server is blamed only when everything the probe sent was
    # read in both runs and is the same.
    if changed["client"]:
        status, found, unattributed = "client_changed", changed["client"], changed["server"]
    elif changed["server"] and not any(name.startswith("client.") for name in not_compared):
        status, found, unattributed = "server_changed", changed["server"], []
    else:
        status, found, unattributed = "incomplete" if not_compared else "none", [], changed["server"]
    return {"status": status, "changed": found, "unattributed": unattributed, "not_compared": not_compared,
            "client_runtime": runtime, "baseline_recorded_at": saved["recorded_at"]}


def compare_file(path, current):
    """Compare with a record written earlier. An unusable file is a result, never an exception."""
    saved, reason = _load(path)
    if saved is None:
        return {"status": "not_comparable", "reason": reason}
    return compare(saved, current)
