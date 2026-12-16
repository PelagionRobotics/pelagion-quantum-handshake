"""Client certificates for HTTPS checks: options, loading that never prompts, and the server's verdict.

OpenSSL reads the certificate and key files. Their contents and the passphrase never reach a report,
a log line or an exception that is passed on: every loading failure becomes a fixed reason code.
"""
from collections import namedtuple
import os
from pathlib import Path
import re
import select
import ssl
import stat
import sys
import time

Credentials = namedtuple("Credentials", "cert key passphrase_env")
FIELDS = ("client_cert", "client_key", "client_key_passphrase_env")
OPTIONS = ("--client-cert", "--client-key", "--client-key-passphrase-env")
_ENV_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
# ssl.SSLError.reason of the alerts that refuse a client, as the lower-case alert name.
ALERTS = {
    "TLSV13_ALERT_CERTIFICATE_REQUIRED": "certificate_required",
    "SSLV3_ALERT_CERTIFICATE_EXPIRED": "certificate_expired",
    "TLSV1_ALERT_UNKNOWN_CA": "unknown_ca",
    "SSLV3_ALERT_BAD_CERTIFICATE": "bad_certificate",
    "SSLV3_ALERT_UNSUPPORTED_CERTIFICATE": "unsupported_certificate",
    "SSLV3_ALERT_CERTIFICATE_REVOKED": "certificate_revoked",
    "SSLV3_ALERT_CERTIFICATE_UNKNOWN": "certificate_unknown",
    "TLSV1_ALERT_ACCESS_DENIED": "access_denied",
    "TLSV1_ALERT_DECRYPT_ERROR": "decrypt_error",
}
# The alerts that refuse a client that sent no certificate. Any other alert then has another cause.
_WITHOUT_CERTIFICATE = {"certificate_required", "bad_certificate", "certificate_unknown"}
# A key of the certificate's type but another pair, or a key of another type.
_MISMATCH = {"KEY_VALUES_MISMATCH", "KEY_TYPE_MISMATCH", "NO_CERTIFICATE_ASSIGNED"}


def add_options(parser):
    parser.add_argument("--client-cert", metavar="FILE",
                        help="PEM client certificate, with any intermediates, to present when the server asks")
    parser.add_argument("--client-key", metavar="FILE",
                        help="PEM private key of --client-cert (the same file for a combined PEM)")
    parser.add_argument("--client-key-passphrase-env", metavar="NAME",
                        help="Environment variable that holds the private key's passphrase")


def from_args(args):
    return credentials(args.client_cert, args.client_key, args.client_key_passphrase_env, OPTIONS)


def credentials(cert, key, passphrase_env, names=FIELDS):
    """Validate one set of the three settings. Return Credentials, or None when none is given."""
    if cert is None and key is None and passphrase_env is None:
        return None
    for value, name in zip((cert, key, passphrase_env), names):
        if value is not None and (not isinstance(value, str) or not value or "\0" in value):
            raise ValueError(f"{name} must be a non-empty string")
    if cert is None or key is None:
        if passphrase_env is not None:
            raise ValueError(f"{names[2]} needs {names[0]} and {names[1]}")
        raise ValueError(f"{names[0]} and {names[1]} are required together")
    if passphrase_env is not None and not _ENV_NAME.fullmatch(passphrase_env):
        raise ValueError(f"{names[2]} must name an environment variable")
    return Credentials(cert, key, passphrase_env)


def same_file(first, second):
    """Whether two paths name one file, however each is spelled. Paths that cannot be read count as different."""
    try:
        return Path(first).resolve() == Path(second).resolve() or os.path.samefile(first, second)
    except (OSError, RuntimeError, ValueError):
        return False


def guard_output(path, credentials, name):
    """Refuse an output file that is the certificate or key file, before anything is written."""
    if credentials is not None and any(same_file(path, source) for source in credentials[:2]):
        raise ValueError(f"{name} must not be the client certificate or key file")


def guard_keylog(credentials, files=()):
    """Refuse an SSLKEYLOGFILE that is the certificate or key file or one of files, before any connection.

    ssl.create_default_context() makes OpenSSL append TLS secrets to that file. files holds the other
    files of the run as (name, path), with an empty path for one that was not given. Logging to any
    other file is left as it is."""
    path = os.environ.get("SSLKEYLOGFILE")
    if not path or sys.flags.ignore_environment:  # The condition create_default_context() uses.
        return
    guard_output(path, credentials, "SSLKEYLOGFILE")
    for name, other in (*files, ("SSL_CERT_FILE", os.environ.get("SSL_CERT_FILE"))):
        if other and same_file(path, other):
            raise ValueError(f"SSLKEYLOGFILE must not be the same file as {name}")


def _readable(path):
    """A regular file this process can open, checked without reading it."""
    try:
        if not stat.S_ISREG(os.stat(path).st_mode):
            return False
        flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOCTTY", 0) | getattr(os, "O_BINARY", 0)
        fd = os.open(path, flags)
    except (OSError, ValueError):
        return False
    try:
        return stat.S_ISREG(os.fstat(fd).st_mode)
    finally:
        os.close(fd)


class _NoPassphrase(Exception):
    pass


def load(context, credentials):
    """Load the certificate and key into context. Return None, or the reason they cannot be used."""
    if not _readable(credentials.cert):
        return "client_certificate_unreadable"
    if not _readable(credentials.key):
        return "client_key_unreadable"
    passphrase = None
    if credentials.passphrase_env is not None:
        value = os.environ.get(credentials.passphrase_env)
        if not value:
            return "client_key_passphrase_unset"
        try:
            passphrase = os.fsencode(value)
        except (UnicodeError, ValueError):  # The message would quote part of the value.
            return "client_key_passphrase_rejected"
    asked = []

    # Without a callable, OpenSSL would prompt on the terminal for an encrypted key.
    def password():
        asked.append(True)
        if passphrase is None:
            raise _NoPassphrase
        return passphrase

    try:
        context.load_cert_chain(credentials.cert, credentials.key, password=password)
    except Exception as exc:  # noqa: BLE001 - its text may name a file or carry OpenSSL detail
        # Keep only the reason code, and classify after the handler, so that no later exception
        # can carry this one into a traceback as its context.
        failure = getattr(exc, "reason", None) if isinstance(exc, ssl.SSLError) else None
    else:
        return None
    if not _readable(credentials.cert):
        return "client_certificate_unreadable"
    if not _readable(credentials.key):
        return "client_key_unreadable"
    if asked and passphrase is None:
        return "client_key_encrypted"
    if failure in _MISMATCH:
        return "client_key_mismatch"
    return "client_key_passphrase_rejected" if asked else "client_credentials_invalid"


def sent(tls):
    """Whether this connection carried the client certificate: the server asked and the key signed."""
    return tls.client_sigalg() is not None


def window(handshake, timeout):
    """Seconds to wait for a verdict: max(1 s, 4 x the TLS handshake time), at most the timeout."""
    wait = max(1.0, 4 * handshake)
    return wait if timeout is None else min(timeout, wait)


def _ticket(tls):
    session = tls.session
    return session is not None and session.has_ticket


def verdict(tls, handshake, timeout, delivered):
    """Wait, sending nothing, for an alert that refuses the client. Return its name or None.

    TLS 1.3 settles the group before the server checks the client, so a refusal arrives after the
    handshake. handshake is the seconds the TLS handshake took; see window(). The wait is not skipped
    when no certificate was sent: OpenSSL also sends none when the server asks but accepts no signature
    algorithm of the key. Then only the alerts for a missing certificate refuse the client.

    No refusal (None): application data or a complete session ticket arrives, which an OpenSSL server
    sends only after it has judged the client, or nothing arrives within the window. A connection that closes or
    fails during the wait gives no verdict and raises ConnectionError: on Windows a reset can discard an
    alert that had already arrived. Any other TLS error, a non-refusing alert included, is raised.
    """
    deadline = time.monotonic() + window(handshake, timeout)
    tls.settimeout(0.0)  # Every read returns at once; select does the waiting.
    while True:
        # Read before every wait: bytes OpenSSL has already buffered are invisible to select, and a
        # want-read error says only that no complete record is left.
        writable = lost = False
        try:
            if tls.recv(1):
                return None
            lost = True  # Closed without an alert, cleanly or not.
        except ssl.SSLWantReadError:
            pass
        except ssl.SSLWantWriteError:
            writable = True
        except (ssl.SSLEOFError, ssl.SSLZeroReturnError):
            lost = True
        except ssl.SSLError as exc:
            alert = ALERTS.get(getattr(exc, "reason", None))
            if alert is None or not refuses(alert, delivered):
                raise
            return alert
        except OSError:  # Reset, abort, broken pipe.
            lost = True
        # Checked after each read: a ticket processed in the same read as a close still counts.
        if _ticket(tls):
            return None
        if lost:
            raise ConnectionError("the connection closed during the verdict read") from None
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None
        select.select([] if writable else [tls], [tls] if writable else [], [], remaining)


def refuses(alert, delivered):
    """Whether this alert name refuses the client: every one of ALERTS after a certificate was sent,
    only the missing-certificate ones when none was."""
    return alert in ALERTS.values() and (delivered or alert in _WITHOUT_CERTIFICATE)


def refusal(delivered):
    return "client_certificate_rejected" if delivered else "client_certificate_required"
