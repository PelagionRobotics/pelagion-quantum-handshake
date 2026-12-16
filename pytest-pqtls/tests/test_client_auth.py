"""Client certificate options, prompt-free loading, fixed reason codes and the verdict read."""
import os
from pathlib import Path
import select
import socket
import ssl
import subprocess
import sys
import time
import types

import pytest

from pytest_pqtls import client_auth
from mtls_support import PKI

SOURCE = str(Path(client_auth.__file__).resolve().parents[1])


@pytest.fixture(scope="module")
def pki(tmp_path_factory):
    return PKI(tmp_path_factory.mktemp("pki"))


@pytest.mark.parametrize(("values", "message"), [
    (("c.pem", None, None), "are required together"),
    ((None, "c.key", None), "are required together"),
    ((None, None, "PASS"), "needs"),
    (("c.pem", None, "PASS"), "needs"),
    (("c.pem", "c.key", "1PASS"), "must name an environment variable"),
    (("c.pem", "c.key", "PASS-WORD"), "must name an environment variable"),
    (("c.pem", "c.key", ""), "non-empty string"),
    (("", "c.key", None), "non-empty string"),
    (("c.pem", 7, None), "non-empty string"),
    (("c.pem", "c\0.key", None), "non-empty string"),
])
def test_invalid_settings_are_rejected(values, message):
    with pytest.raises(ValueError, match=message):
        client_auth.credentials(*values)


def test_valid_settings():
    assert client_auth.credentials(None, None, None) is None
    assert client_auth.credentials("c.pem", "c.pem", None) == ("c.pem", "c.pem", None)
    assert client_auth.credentials("c.pem", "c.key", "_PASS_1") == ("c.pem", "c.key", "_PASS_1")


def load(pki, cert, key, env=None, monkeypatch=None, value=None):
    if monkeypatch is not None:
        if value is None:
            monkeypatch.delenv("PQTLS_TEST_PASSPHRASE", raising=False)
        else:
            monkeypatch.setenv("PQTLS_TEST_PASSPHRASE", value)
    context = ssl.create_default_context()
    return client_auth.load(context, client_auth.Credentials(pki[cert], pki[key], env))


@pytest.mark.parametrize(("cert", "key", "reason"), [
    ("client.pem", "client.key", None),
    ("combined.pem", "combined.pem", None),
    ("missing.pem", "client.key", "client_certificate_unreadable"),
    ("client.pem", "missing.key", "client_key_unreadable"),
    (".", "client.key", "client_certificate_unreadable"),
    ("client.pem", ".", "client_key_unreadable"),
    ("client.pem", "stranger.key", "client_key_mismatch"),
    ("client.pem", "rsa.key", "client_key_mismatch"),
    ("client.pem", "notakey.key", "client_credentials_invalid"),
    ("client.pem", "ca.pem", "client_credentials_invalid"),
    ("client.key", "client.key", "client_credentials_invalid"),
    ("client.pem", "encrypted.key", "client_key_encrypted"),
])
def test_local_problems_map_to_fixed_reasons(pki, cert, key, reason):
    assert load(pki, cert, key) == reason


@pytest.mark.parametrize(("value", "reason"), [
    (None, "client_key_passphrase_unset"),
    ("", "client_key_passphrase_unset"),
    ("wrong", "client_key_passphrase_rejected"),
    ("x" * 5000, "client_key_passphrase_rejected"),
    ("right", None),
])
def test_passphrase_from_the_named_variable(pki, monkeypatch, value, reason):
    value = pki.passphrase if value == "right" else value
    assert load(pki, "client.pem", "encrypted.key", "PQTLS_TEST_PASSPHRASE", monkeypatch, value) == reason


def test_named_but_unset_variable_is_reported_for_an_unencrypted_key_too(pki, monkeypatch):
    monkeypatch.delenv("PQTLS_TEST_PASSPHRASE", raising=False)
    assert load(pki, "client.pem", "client.key", "PQTLS_TEST_PASSPHRASE") == "client_key_passphrase_unset"


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs named pipes")
def test_named_pipe_is_unreadable_without_blocking(pki, tmp_path):
    fifo = tmp_path / "key.fifo"
    os.mkfifo(fifo)
    started = time.monotonic()
    context = ssl.create_default_context()
    assert client_auth.load(context, client_auth.Credentials(pki["client.pem"], str(fifo), None)) == (
        "client_key_unreadable")
    assert time.monotonic() - started < 2


class LeakyContext:
    """Stands in for an SSLContext whose loading error text carries the passphrase and key bytes."""

    def __init__(self, pki, error):
        self.pki, self.error = pki, error

    def load_cert_chain(self, cert, key, password):
        assert callable(password)
        secret = password()
        raise self.error(f"{secret!r} {Path(key).read_text()}")


@pytest.mark.parametrize("error", [ValueError, ssl.SSLError, OSError, RuntimeError])
def test_loading_exceptions_are_never_passed_on(pki, monkeypatch, capsys, error):
    monkeypatch.setenv("PQTLS_TEST_PASSPHRASE", pki.passphrase)
    credentials = client_auth.Credentials(pki["client.pem"], pki["encrypted.key"], "PQTLS_TEST_PASSPHRASE")
    assert client_auth.load(LeakyContext(pki, error), credentials) == "client_key_passphrase_rejected"
    captured = capsys.readouterr()
    pki.assert_absent(captured.out, captured.err)


def test_password_callable_is_always_given(pki, monkeypatch):
    seen = []

    class Recorder:
        def load_cert_chain(self, cert, key, password):
            seen.append(callable(password))

    monkeypatch.setenv("PQTLS_TEST_PASSPHRASE", "unused")
    for env in (None, "PQTLS_TEST_PASSPHRASE"):
        assert client_auth.load(Recorder(), client_auth.Credentials(pki["client.pem"], pki["client.key"], env)) is None
    assert seen == [True, True]


_PROMPT_CHILD = """
import os, ssl, sys
os.setsid()
tty = os.open(sys.argv[1], os.O_RDWR)  # The pty becomes the controlling terminal.
sys.path.insert(0, sys.argv[2])
from pytest_pqtls import client_auth
result = client_auth.load(ssl.create_default_context(), client_auth.Credentials(sys.argv[3], sys.argv[4], None))
os.write(tty, f"result={result}\\n".encode())
"""


def _read_terminal(master, child, limit):
    output = b""
    deadline = time.monotonic() + limit
    while time.monotonic() < deadline and b"result=" not in output:
        if not select.select([master], [], [], 0.1)[0]:
            if child.poll() is not None:
                break
            continue
        try:
            block = os.read(master, 1024)
        except OSError:
            break
        if not block:
            break
        output += block
        if b"pass phrase" in output.lower():
            break
    return output


def _on_terminal(pki):
    import pty

    master, slave = pty.openpty()  # The parent keeps the slave open, so reads never see a hangup.
    child = subprocess.Popen([sys.executable, "-c", _PROMPT_CHILD, os.ttyname(slave), SOURCE, pki["client.pem"],
                              pki["encrypted.key"]], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        output = _read_terminal(master, child, 15)
    finally:
        if child.poll() is None:
            os.write(master, b"\n")  # Answer a prompt.
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=5)
        os.close(master)
        os.close(slave)
    pki.assert_absent(output)
    return output.lower()


@pytest.mark.skipif(sys.platform != "linux", reason="needs a Linux pseudo-terminal")
def test_encrypted_key_never_prompts_on_the_terminal(pki):
    # The child has this pseudo-terminal as its controlling terminal, where OpenSSL's own prompt
    # would appear. Some OpenSSL builds have no console prompt and fail instead; either way the
    # toolkit must answer with its reason and never ask.
    output = _on_terminal(pki)
    assert b"result=client_key_encrypted" in output and b"pass phrase" not in output


TICKET = "ticket"  # A read that processes a complete session ticket and then finds nothing more.


class FakeTLS:
    """Stands in for a connected TLS socket. Each read takes the next step; after the last one a read
    finds nothing. The descriptor never becomes readable, so a wait lasts until its deadline."""

    def __init__(self, *steps):
        self.steps, self.reads, self.ticket, self.blocking = list(steps), 0, False, []
        self._quiet, self._other = socket.socketpair()

    def close(self):
        self._quiet.close()
        self._other.close()

    def fileno(self):
        return self._quiet.fileno()

    def settimeout(self, value):
        self.blocking.append(value)

    @property
    def session(self):
        return types.SimpleNamespace(has_ticket=self.ticket)

    def recv(self, size):
        self.reads += 1
        step = self.steps.pop(0) if self.steps else ssl.SSLWantReadError(2, "want read")
        if step == TICKET:
            self.ticket = True
            step = ssl.SSLWantReadError(2, "want read")
        if isinstance(step, BaseException):
            raise step
        return step


@pytest.fixture
def fake():
    made = []

    def make(*steps):
        made.append(FakeTLS(*steps))
        return made[-1]

    yield make
    for tls in made:
        tls.close()


def alert(reason):
    error = ssl.SSLError(1, f"[SSL: {reason}] alert")
    error.reason = reason
    return error


# The contract's nine refusing alerts, written out here rather than taken from client_auth.ALERTS,
# so that a change to that table cannot pass unnoticed.
CONTRACT_ALERTS = [
    ("TLSV13_ALERT_CERTIFICATE_REQUIRED", "certificate_required"),
    ("SSLV3_ALERT_CERTIFICATE_EXPIRED", "certificate_expired"),
    ("TLSV1_ALERT_UNKNOWN_CA", "unknown_ca"),
    ("SSLV3_ALERT_BAD_CERTIFICATE", "bad_certificate"),
    ("SSLV3_ALERT_UNSUPPORTED_CERTIFICATE", "unsupported_certificate"),
    ("SSLV3_ALERT_CERTIFICATE_REVOKED", "certificate_revoked"),
    ("SSLV3_ALERT_CERTIFICATE_UNKNOWN", "certificate_unknown"),
    ("TLSV1_ALERT_ACCESS_DENIED", "access_denied"),
    ("TLSV1_ALERT_DECRYPT_ERROR", "decrypt_error"),
]
# The ones that also refuse a client that sent no certificate.
WITHOUT_CERTIFICATE = {"certificate_required", "bad_certificate", "certificate_unknown"}


def test_refusing_alerts_are_exactly_the_contract_nine():
    assert client_auth.ALERTS == dict(CONTRACT_ALERTS)


@pytest.mark.parametrize(("reason", "name"), CONTRACT_ALERTS)
def test_which_alerts_refuse(reason, name):
    assert client_auth.refuses(name, True)
    assert client_auth.refuses(name, False) == (name in WITHOUT_CERTIFICATE)
    assert not client_auth.refuses("handshake_failure", True) and not client_auth.refuses(reason, True)


@pytest.mark.parametrize(("reason", "name"), CONTRACT_ALERTS)
def test_verdict_names_each_refusing_alert_after_a_certificate(fake, reason, name):
    assert client_auth.verdict(fake(alert(reason)), 0.001, 5, True) == name


@pytest.mark.parametrize(("reason", "name"), CONTRACT_ALERTS)
def test_verdict_without_a_certificate_names_only_the_missing_certificate_alerts(fake, reason, name):
    if name in WITHOUT_CERTIFICATE:
        assert client_auth.verdict(fake(alert(reason)), 0.001, 5, False) == name
    else:
        # Not a refusal of a client that sent nothing: the caller's handling of other TLS errors.
        with pytest.raises(ssl.SSLError) as exc:
            client_auth.verdict(fake(alert(reason)), 0.001, 5, False)
        assert exc.value.reason == reason


@pytest.mark.parametrize("delivered", [True, False])
@pytest.mark.parametrize("reason", ["TLSV1_ALERT_INTERNAL_ERROR", "SSLV3_ALERT_HANDSHAKE_FAILURE",
                                    "TLSV1_ALERT_PROTOCOL_VERSION"])
def test_verdict_passes_on_other_tls_errors(fake, reason, delivered):
    with pytest.raises(ssl.SSLError) as exc:
        client_auth.verdict(fake(alert(reason)), 0.001, 5, delivered)
    assert exc.value.reason == reason


@pytest.mark.parametrize("delivered", [True, False])
@pytest.mark.parametrize("steps", [
    pytest.param((b"H",), id="application-data"),
    pytest.param((TICKET,), id="ticket"),
    pytest.param((ssl.SSLWantReadError(2, "want read"), TICKET), id="ticket-on-a-later-read"),
    pytest.param((TICKET, b""), id="ticket-then-close"),
    pytest.param((TICKET, ConnectionResetError()), id="ticket-then-reset"),
])
def test_verdict_ends_early_when_the_server_went_on(fake, steps, delivered):
    tls = fake(*steps)
    started = time.monotonic()
    assert client_auth.verdict(tls, 0.001, 30, delivered) is None
    assert time.monotonic() - started < 5


@pytest.mark.parametrize("delivered", [True, False])
@pytest.mark.parametrize("outcome", [
    pytest.param(b"", id="closed-without-alert"),
    pytest.param(ConnectionResetError(), id="reset"),
    pytest.param(ConnectionAbortedError(), id="aborted"),
    pytest.param(BrokenPipeError(), id="broken-pipe"),
    pytest.param(ssl.SSLEOFError(8, "EOF"), id="ragged-eof"),
    pytest.param(ssl.SSLZeroReturnError(6, "closed"), id="close-notify"),
])
def test_verdict_read_that_loses_the_connection_is_no_verdict(fake, outcome, delivered):
    # Windows can discard a received alert when a reset follows it, so a lost connection is never
    # taken as "no refusal". Callers report closed_after_handshake and keep the group of the handshake.
    with pytest.raises(ConnectionError) as exc:
        client_auth.verdict(fake(outcome), 0.001, 5, delivered)
    assert not isinstance(exc.value, ssl.SSLError)


def test_verdict_reads_without_blocking(fake):
    tls = fake(ssl.SSLWantReadError(2, "want read"))
    client_auth.verdict(tls, 0.001, 0.05, True)
    assert tls.blocking == [0.0]


def test_verdict_reads_before_waiting(fake, monkeypatch):
    # Bytes OpenSSL has already buffered are invisible to select, so the first read comes first.
    monkeypatch.setattr(client_auth.select, "select", lambda *a: pytest.fail("waited before reading"))
    assert client_auth.verdict(fake(alert("SSLV3_ALERT_CERTIFICATE_EXPIRED")), 0.001, 5, True) == (
        "certificate_expired")


def test_verdict_reads_again_after_every_wait(fake):
    tls = fake(ssl.SSLWantReadError(2, "want read"), ssl.SSLWantReadError(2, "want read"))
    started = time.monotonic()
    assert client_auth.verdict(tls, 0.001, 0.3, True) is None
    assert 0.25 < time.monotonic() - started < 3
    assert tls.reads >= 2 and not tls.steps


def test_verdict_alert_after_waiting(fake):
    tls = fake(ssl.SSLWantReadError(2, "want read"), alert("TLSV1_ALERT_UNKNOWN_CA"))
    assert client_auth.verdict(tls, 0.001, 0.2, True) == "unknown_ca"


def test_verdict_waits_to_write_when_the_read_wants_to_write(fake, monkeypatch):
    # A read can have to send first, for a key update. Waiting for something to read would then sleep
    # through the whole window, so the wait is for the socket to take the write.
    waits = []

    def waiting(readable, writable, exceptional, remaining):
        waits.append((readable, writable, exceptional))
        return readable, writable, exceptional

    monkeypatch.setattr(client_auth.select, "select", waiting)
    tls = fake(ssl.SSLWantWriteError(3, "want write"), b"x")
    assert client_auth.verdict(tls, 0.001, 5, True) is None
    assert waits == [([], [tls], [])]


@pytest.mark.parametrize(("handshake", "timeout", "window"), [
    (0.0001, 5, 1.0), (0.05, 5, 1.0), (0.3, 5, 1.2), (0.5, 5, 2.0), (2.0, 5, 5), (0.5, 1, 1),
    (0.0001, 0.05, 0.05), (0.5, None, 2.0), (0.0001, None, 1.0),
])
def test_verdict_window(handshake, timeout, window):
    assert client_auth.window(handshake, timeout) == pytest.approx(window)


def test_silence_lasts_the_whole_window(fake):
    started = time.monotonic()
    assert client_auth.verdict(fake(), 0.0001, 0.4, True) is None
    assert 0.35 < time.monotonic() - started < 3


@pytest.mark.parametrize("alias", ["direct", "dotdot", "symlink", "hardlink"])
@pytest.mark.parametrize("which", ["cert", "key"])
def test_output_onto_certificate_or_key_is_refused(tmp_path, alias, which):
    for name in ("c.pem", "c.key"):
        (tmp_path / name).write_text(name)
    (tmp_path / "sub").mkdir()
    credentials = client_auth.Credentials(str(tmp_path / "c.pem"), str(tmp_path / "c.key"), None)
    source = Path(credentials.cert if which == "cert" else credentials.key)
    output = {"direct": source, "dotdot": tmp_path / "sub" / ".." / source.name}.get(alias)
    if alias == "symlink":
        output = tmp_path / "metrics.prom"
        output.symlink_to(source)
    elif alias == "hardlink":
        output = tmp_path / "metrics.prom"
        os.link(source, output)
    with pytest.raises(ValueError, match="--metrics-file must not be the client certificate or key file"):
        client_auth.guard_output(str(output), credentials, "--metrics-file")
    client_auth.guard_output(str(tmp_path / "other.prom"), credentials, "--metrics-file")
    client_auth.guard_output(str(source), None, "--metrics-file")


@pytest.mark.parametrize("alias", ["direct", "dotdot", "symlink", "hardlink"])
@pytest.mark.parametrize("which", ["cert", "key"])
def test_key_log_onto_certificate_or_key_is_refused(tmp_path, monkeypatch, alias, which):
    # OpenSSL appends TLS secrets to SSLKEYLOGFILE; aimed at the key or certificate it would corrupt it.
    for name in ("c.pem", "c.key"):
        (tmp_path / name).write_text(name)
    (tmp_path / "sub").mkdir()
    credentials = client_auth.Credentials(str(tmp_path / "c.pem"), str(tmp_path / "c.key"), None)
    source = Path(credentials.cert if which == "cert" else credentials.key)
    log = {"direct": source, "dotdot": tmp_path / "sub" / ".." / source.name}.get(alias)
    if alias == "symlink":
        log = tmp_path / "keys.log"
        log.symlink_to(source)
    elif alias == "hardlink":
        log = tmp_path / "keys.log"
        os.link(source, log)
    monkeypatch.setenv("SSLKEYLOGFILE", str(log))
    with pytest.raises(ValueError, match="SSLKEYLOGFILE must not be the client certificate or key file"):
        client_auth.guard_keylog(credentials)
    client_auth.guard_keylog(None)
    monkeypatch.setenv("SSLKEYLOGFILE", str(tmp_path / "keys-other.log"))
    client_auth.guard_keylog(credentials)
    monkeypatch.setenv("SSLKEYLOGFILE", "")
    client_auth.guard_keylog(credentials)
    monkeypatch.delenv("SSLKEYLOGFILE")
    client_auth.guard_keylog(credentials)


@pytest.mark.parametrize("alias", ["direct", "dotdot", "symlink", "hardlink", "missing"])
def test_key_log_onto_another_file_of_the_run_is_refused(tmp_path, monkeypatch, alias):
    # The same append would put TLS secrets into a CA bundle, a baseline or any other file the run names.
    # A baseline that does not exist yet counts too: the key log would create it.
    if alias == "symlink" and os.name != "posix":
        pytest.skip("creating a symbolic link needs a privilege elsewhere")
    source, log = tmp_path / "baseline.json", tmp_path / "keys.log"
    (tmp_path / "sub").mkdir()
    if alias != "missing":
        source.write_text("{}")
    if alias in ("direct", "missing"):
        log = source
    elif alias == "dotdot":
        log = tmp_path / "sub" / ".." / source.name
    elif alias == "symlink":
        log.symlink_to(source)
    else:
        os.link(source, log)
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    monkeypatch.setenv("SSLKEYLOGFILE", str(log))
    files = [("--ca-file", None), ("--retry-config", ""), ("--baseline", str(source))]
    with pytest.raises(ValueError, match="SSLKEYLOGFILE must not be the same file as --baseline"):
        client_auth.guard_keylog(None, files)
    client_auth.guard_keylog(None, files[:2])
    monkeypatch.setenv("SSLKEYLOGFILE", str(tmp_path / "keys-other.log"))
    client_auth.guard_keylog(None, files)
    monkeypatch.setenv("SSLKEYLOGFILE", "")
    client_auth.guard_keylog(None, files)


@pytest.mark.parametrize(("ignore_environment", "refused"), [(0, True), (1, False)])
def test_key_log_guard_follows_ignore_environment(tmp_path, monkeypatch, ignore_environment, refused):
    # create_default_context() reads SSLKEYLOGFILE unless Python runs with -E or -I. Then nothing is
    # logged, so the guard has nothing to refuse.
    for name in ("c.pem", "c.key"):
        (tmp_path / name).write_text(name)
    credentials = client_auth.Credentials(str(tmp_path / "c.pem"), str(tmp_path / "c.key"), None)
    monkeypatch.setenv("SSLKEYLOGFILE", credentials.key)
    flags = types.SimpleNamespace(ignore_environment=ignore_environment)
    monkeypatch.setattr(client_auth, "sys", types.SimpleNamespace(flags=flags))
    if refused:
        with pytest.raises(ValueError, match="SSLKEYLOGFILE must not be the client certificate or key file"):
            client_auth.guard_keylog(credentials)
    else:
        client_auth.guard_keylog(credentials)
