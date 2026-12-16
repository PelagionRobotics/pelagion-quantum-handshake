"""The handshake record written by pqtls-check, and the comparison between two runs."""
import calendar
from concurrent.futures import ThreadPoolExecutor
import errno
import json
import os
from pathlib import Path
import platform
import re
import socket
import ssl
import stat
import subprocess
import sys
import time
from unittest.mock import Mock

import pytest

import pytest_pqtls
from pytest_pqtls import jobs, metrics, probe, reporting
from pytest_pqtls.plugin import write_credentials

# With an installed wheel that predates this module, skip this file and let the rest of the suite run.
handshake = pytest.importorskip(
    "pytest_pqtls.handshake", reason="the installed pytest-pqtls predates the handshake comparison")


OFFER = "X25519MLKEM768:X25519:secp256r1:secp384r1"
# RFC 8446 section 4.1.3: a ServerHello carrying this random is a HelloRetryRequest.
RETRY_RANDOM = bytes.fromhex("CF21AD74E59A6111BE1D8C021E65B891C2A211167ABB8C5E079E09E2C8A8339C")
HANDSHAKE, APPLICATION_DATA, RECORD_HEADER = 22, 23, 256
KEY_SHARE = 51
# The report refuses a snapshot whose timestamp is later than its own clock reading. A wall clock that steps,
# as the WSL clock does, or the rounding of the written time would fail these tests for a reason they are
# not about. So the report reads the clock a little later than the test wrote.
CLOCK_SLACK = 60


def key_share(*shares):
    """A client key_share extension body from (group, key bytes) pairs."""
    body = b"".join(group.to_bytes(2, "big") + len(key).to_bytes(2, "big") + key for group, key in shares)
    return len(body).to_bytes(2, "big") + body


def extensions(*types, data=None):
    """An extension vector with its length prefix. An extension carries two bytes unless data says otherwise."""
    contents = {KEY_SHARE: key_share((0x11EC, bytes(8))), **(data or {})}
    body = b"".join(kind.to_bytes(2, "big") + len(contents.get(kind, b"\xab\xcd")).to_bytes(2, "big")
                    + contents.get(kind, b"\xab\xcd") for kind in types)
    return len(body).to_bytes(2, "big") + body


def message(kind, body):
    return bytes([kind]) + len(body).to_bytes(3, "big") + body


def client_hello(*types, random=bytes(32), session=bytes(32), suites=b"\x13\x01\x13\x02", data=None):
    # legacy_version, random, session id, cipher suites, one compression method, extensions
    return message(1, b"\x03\x03" + random + bytes([len(session)]) + session + len(suites).to_bytes(2, "big")
                   + suites + b"\x01\x00" + extensions(*types, data=data))


def server_hello(*types, retry=False):
    # legacy_version, random, echoed 32-byte session id, cipher suite, compression method, extensions
    random = RETRY_RANDOM if retry else bytes(range(32))
    return message(2, b"\x03\x03" + random + b"\x20" + bytes(32) + b"\x13\x02\x00" + extensions(*types))


def encrypted_extensions(*types):
    return message(8, extensions(*types))


class Connection:
    """The questions the record asks an established TLS socket."""

    def __init__(self, group="X25519MLKEM768", cipher=("TLS_AES_256_GCM_SHA384", "TLSv1.3", 256)):
        self._group, self._cipher = group, cipher

    def group(self):
        return self._group

    def cipher(self):
        if isinstance(self._cipher, Exception):
            raise self._cipher
        return self._cipher


def observe(messages, connection=None):
    """Feed messages the way CPython's message callback delivers them, then take the record."""
    observer = handshake.Observer()
    for direction, content_type, data in messages:
        observer.message(None, direction, None, content_type, data[0] if data else 0, data)
    observer.connected(connection or Connection())
    return observer.record("example.test:443", OFFER)


def digest(hello):
    return observe([("write", HANDSHAKE, hello)])["client"]["hello_digest"]


def sample():
    return {
        "version": 1, "recorded_at": "2026-12-06T09:00:00Z", "target": "example.test:443",
        "client": {"python": "3.15.1", "openssl": "OpenSSL 3.5.9 29 Sep 2026", "offered_groups": OFFER,
                   "hello_extensions": [0, 11, 10, 35, 22, 23, 13, 43, 45, 51], "hello_digest": "ab" * 32},
        "server": {"group": "X25519MLKEM768", "cipher": "TLS_AES_256_GCM_SHA384", "hello_retry": False,
                   "hello_extensions": [43, 51], "encrypted_extensions": []},
    }


# ---- whether the server asked for a client certificate -------------------------------------------------------

CERTIFICATE_REQUEST, SERVER_HELLO_DONE, FINISHED = 13, 14, 20
FLIGHT = [("read", HANDSHAKE, server_hello(51, 43)), ("read", HANDSHAKE, encrypted_extensions(10))]
REQUEST = ("read", HANDSHAKE, message(CERTIFICATE_REQUEST, b"\x00" + extensions(13)))
DONE = ("read", HANDSHAKE, message(FINISHED, bytes(32)))
# TLS 1.2: the server's first flight ends with ServerHelloDone, and its Finished comes after the client's.
FLIGHT12 = [("read", HANDSHAKE, server_hello(51, 43))]
DONE12 = ("read", HANDSHAKE, message(SERVER_HELLO_DONE, b""))


@pytest.mark.parametrize(("messages", "asked"), [
    pytest.param([*FLIGHT, REQUEST, DONE], True, id="asked"),
    pytest.param([*FLIGHT, REQUEST], True, id="asked-flight-not-finished"),
    pytest.param([*FLIGHT, DONE], False, id="not-asked"),
    # Without the server's Finished nobody can say that no request was among its messages.
    pytest.param(FLIGHT, None, id="flight-not-finished"),
    pytest.param([], None, id="nothing-read"),
    pytest.param([*FLIGHT, ("write", HANDSHAKE, REQUEST[2]), DONE], False, id="request-written-not-read"),
    pytest.param([*FLIGHT, ("read", APPLICATION_DATA, REQUEST[2]), DONE], False, id="request-bytes-in-other-content"),
    pytest.param([*FLIGHT, ("read", HANDSHAKE, REQUEST[2] + b"\x00"), DONE], False, id="request-with-a-wrong-length"),
    pytest.param([*FLIGHT, ("write", HANDSHAKE, DONE[2])], None, id="only-the-client-finished"),
    pytest.param([*FLIGHT12, REQUEST, DONE12], True, id="tls12-asked"),
    pytest.param([*FLIGHT12, DONE12], False, id="tls12-not-asked"),
    pytest.param(FLIGHT12, None, id="tls12-flight-not-done"),
])
def test_observer_says_whether_the_server_asked_for_a_client_certificate(messages, asked):
    observer = handshake.Observer()
    for direction, content_type, data in messages:
        observer.message(None, direction, None, content_type, data[0], data)
    assert observer.certificate_requested() is asked


class HookedContext:
    """Stands in for an SSLContext on a runtime that has the message callback."""
    _msg_callback = None


class Wire:
    """Stands in for the connection the callback is called with. It keeps every context it is given."""

    def __init__(self, context):
        self._context, self.given = context, []

    @property
    def context(self):
        return self._context

    @context.setter
    def context(self, value):
        self.given.append(value)


@pytest.mark.parametrize(("messages", "listening"), [
    pytest.param([*FLIGHT, REQUEST], True, id="request-read-flight-not-finished"),
    pytest.param([*FLIGHT, ("write", HANDSHAKE, DONE[2])], True, id="only-the-client-finished"),
    pytest.param([*FLIGHT, ("read", APPLICATION_DATA, DONE[2])], True, id="finished-bytes-in-other-content"),
    pytest.param([*FLIGHT, REQUEST, DONE], False, id="server-finished"),
    pytest.param([*FLIGHT, DONE], False, id="server-finished-without-a-request"),
    pytest.param([*FLIGHT12, REQUEST, DONE12], False, id="tls12-server-hello-done"),
    pytest.param([*FLIGHT, DONE, DONE], False, id="one-more-call-after-the-end"),
])
def test_observer_stops_listening_once_the_server_has_said_what_it_asks_for(messages, listening):
    # While the callback is set, OpenSSL calls into Python between the header and the body of every
    # record it reads, the server's alert included. So the callback goes as soon as it has its answer:
    # off the context, and off the live connection, which CPython does when it is given its context.
    context, observer = HookedContext(), handshake.Observer()
    observer.attach(context)
    wire = Wire(context)
    for direction, content_type, data in messages:
        observer.message(wire, direction, None, content_type, data[0], data)
    if listening:
        assert context._msg_callback == observer.message and wire.given == []
    else:
        assert context._msg_callback is None and wire.given == [context]


def test_observer_that_cannot_stop_listening_still_has_its_answer():
    # A connection that does not let go of the callback costs nothing but the pause.
    observer = handshake.Observer()
    observer.attach(HookedContext())
    for direction, content_type, data in [*FLIGHT, REQUEST, DONE]:
        observer.message(object(), direction, None, content_type, data[0], data)
    assert observer.certificate_requested() is True


# ---- what one handshake is recorded as -----------------------------------------------------------------------

def test_orders_are_recorded_as_sent_on_the_wire():
    record = observe([("write", HANDSHAKE, client_hello(0, 43, 10, 51)),
                      ("read", HANDSHAKE, server_hello(51, 43)),
                      ("read", HANDSHAKE, encrypted_extensions(10, 0, 16))])
    assert record["client"]["hello_extensions"] == [0, 43, 10, 51]
    assert record["server"] == {
        "group": "X25519MLKEM768", "cipher": "TLS_AES_256_GCM_SHA384", "hello_retry": False,
        "hello_extensions": [51, 43], "encrypted_extensions": [10, 0, 16],
    }


def test_record_names_the_target_the_offer_and_the_client_runtime():
    record = observe([])
    assert (record["version"], record["target"]) == (1, "example.test:443")
    assert record["client"]["offered_groups"] == OFFER
    assert record["client"]["python"] == platform.python_version()
    assert record["client"]["openssl"] == ssl.OPENSSL_VERSION
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", record["recorded_at"])


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="needs a settable local time zone")
def test_record_time_is_utc_whatever_the_local_zone(monkeypatch):
    monkeypatch.setenv("TZ", "XXX-9")      # a local zone nine hours ahead of UTC
    time.tzset()
    try:
        recorded_at = observe([])["recorded_at"]
    finally:
        monkeypatch.undo()
        time.tzset()
    assert abs(calendar.timegm(time.strptime(recorded_at, "%Y-%m-%dT%H:%M:%SZ")) - time.time()) < 60


def test_digest_ignores_what_is_new_on_every_connection():
    first = client_hello(0, 10, 43, 51, random=bytes(32), session=bytes(32),
                         data={KEY_SHARE: key_share((0x11EC, bytes(8)))})
    again = client_hello(0, 10, 43, 51, random=bytes(range(32)), session=bytes(range(1, 33)),
                         data={KEY_SHARE: key_share((0x11EC, bytes(range(8))))})
    assert re.fullmatch(r"[0-9a-f]{64}", digest(first))
    assert digest(first) == digest(again)


@pytest.mark.parametrize("changed", [
    client_hello(0, 10, 43, 51, suites=b"\x13\x01"),                                    # fewer cipher suites
    client_hello(0, 10, 43, 51, suites=b"\x13\x02\x13\x01"),                            # cipher suites reordered
    client_hello(0, 10, 43, 51, session=b""),                                           # no compatibility session id
    client_hello(0, 10, 43, 51, data={10: b"\xab\xce"}),                                # other supported_groups content
    client_hello(0, 10, 43, 51, data={KEY_SHARE: key_share((0x001D, bytes(8)))}),       # key share for another group
    client_hello(0, 10, 43, 51, data={KEY_SHARE: key_share((0x11EC, bytes(9)))}),       # key share of another size
    client_hello(0, 10, 43, 51, data={KEY_SHARE: key_share((0x11EC, bytes(8)), (0x001D, bytes(4)))}),   # a second share
    client_hello(0, 43, 10, 51),                                                        # extensions reordered
], ids=["suites_fewer", "suites_order", "session_id", "extension_data", "share_group", "share_size", "share_count",
        "extension_order"])
def test_digest_follows_every_part_of_the_offer(changed):
    assert digest(changed) != digest(client_hello(0, 10, 43, 51))


def test_retry_request_is_reported_and_the_final_server_hello_is_kept():
    first = client_hello(0, 10, 51)
    record = observe([("write", HANDSHAKE, first),
                      ("read", HANDSHAKE, server_hello(51, 43, retry=True)),
                      ("write", HANDSHAKE, client_hello(0, 10, 44, 51)),
                      ("read", HANDSHAKE, server_hello(43, 51)),
                      ("read", HANDSHAKE, encrypted_extensions(0))])
    assert record["server"]["hello_retry"] is True
    assert record["server"]["hello_extensions"] == [43, 51]
    assert record["client"]["hello_extensions"] == [0, 10, 51]
    assert record["client"]["hello_digest"] == digest(first)


def test_retry_request_is_never_taken_for_the_server_hello():
    record = observe([("write", HANDSHAKE, client_hello(0, 10, 51)),
                      ("read", HANDSHAKE, server_hello(51, 43, retry=True)),
                      ("read", HANDSHAKE, server_hello(43, 51)[:-1])])      # the reply that followed did not parse
    assert record["server"]["hello_retry"] is True
    assert record["server"]["hello_extensions"] is None


def test_only_handshake_messages_in_their_own_direction_are_read():
    # Decoys stand before and after the real messages, so neither "first wins" nor "last wins" lets one through.
    decoys = [("read", HANDSHAKE, client_hello(6, 7)),
              ("write", RECORD_HEADER, client_hello(1, 2)),
              ("write", HANDSHAKE, server_hello(8, 9)),
              ("write", HANDSHAKE, encrypted_extensions(3)),
              ("read", RECORD_HEADER, server_hello(1, 2, 3)),
              ("read", APPLICATION_DATA, encrypted_extensions(4, 5))]
    record = observe([*decoys,
                      ("write", HANDSHAKE, client_hello(0, 10)),
                      ("read", HANDSHAKE, server_hello(43, 51)),
                      ("read", HANDSHAKE, encrypted_extensions()),
                      *decoys])
    assert record["client"]["hello_extensions"] == [0, 10]
    assert record["server"]["hello_extensions"] == [43, 51]
    assert record["server"]["encrypted_extensions"] == []


@pytest.mark.parametrize("damage", [
    lambda data: data[:-1],                                             # shorter than its own length field
    lambda data: data + bytes(1),                                       # longer than its own length field
    lambda data: data[:5],                                              # cut off inside the body
    lambda data: message(data[0], data[4:-3] + bytes([9]) + data[-2:]),     # last extension claims 9 bytes, has 2
    lambda data: message(data[0], data[4:-2]),                          # extension vector shorter than its prefix
    lambda data: message(data[0], data[4:8]),                           # a well-framed message with almost no body
    lambda data: message(data[0], data[4:] + bytes([0, 99, 0, 0])),     # a whole extension after the vector's end
    lambda data: data[:1] + bytes(3) + data[4:],                        # the header says the body is empty
], ids=["short", "long", "cut", "extension_overrun", "vector_short", "stub", "trailing", "header_lies"])
def test_damaged_message_leaves_its_values_unknown(damage):
    record = observe([("write", HANDSHAKE, damage(client_hello(0, 10))),
                      ("read", HANDSHAKE, damage(server_hello(43, 99))),
                      ("read", HANDSHAKE, damage(encrypted_extensions(0)))])
    assert record["client"]["hello_extensions"] is None
    assert record["client"]["hello_digest"] is None
    assert record["server"]["hello_extensions"] is None
    assert record["server"]["encrypted_extensions"] is None
    assert record["server"]["group"] == "X25519MLKEM768"


def test_client_hello_with_a_damaged_key_share_is_unknown():
    record = observe([("write", HANDSHAKE, client_hello(0, 10, 51, data={KEY_SHARE: b"\x00\x09\x11\xec"}))])
    assert (record["client"]["hello_extensions"], record["client"]["hello_digest"]) == (None, None)


@pytest.mark.parametrize("call", [
    lambda observer: observer.message(None, "read", None, HANDSHAKE, 2, None),
    lambda observer: observer.message(None, "read", None, HANDSHAKE, 2, 7),
    lambda observer: observer.message(None, "read", None, HANDSHAKE, 2, b""),
    lambda observer: observer.message(),                                            # a future, shorter signature
    lambda observer: observer.message(None, "read", None, HANDSHAKE, 2, b"", "extra", "arguments"),
], ids=["none", "number", "empty", "no_arguments", "more_arguments"])
def test_callback_never_raises_into_the_handshake(call):
    # The callback runs inside the TLS handshake. An exception there would fail the probe's own connection.
    observer = handshake.Observer()
    call(observer)
    observer.message(None, "read", None, HANDSHAKE, 2, server_hello(43, 51))
    observer.connected(Connection())
    assert observer.record("example.test:443", OFFER)["server"]["hello_extensions"] == [43, 51]


def test_runtime_without_the_message_hook_records_unknown_values():
    class Context:
        """A TLS context from a runtime that has no message callback and accepts no new attribute."""
        __slots__ = ()

    observer = handshake.Observer()
    observer.attach(Context())
    observer.connected(Connection())
    record = observer.record("example.test:443", OFFER)
    assert (record["client"]["hello_extensions"], record["client"]["hello_digest"]) == (None, None)
    assert record["server"] == {"group": "X25519MLKEM768", "cipher": "TLS_AES_256_GCM_SHA384", "hello_retry": None,
                                "hello_extensions": None, "encrypted_extensions": None}


def test_no_record_exists_before_the_handshake_completes():
    observer = handshake.Observer()
    observer.message(None, "write", None, HANDSHAKE, 1, client_hello(0, 10))
    assert observer.record("example.test:443", OFFER) is None


def test_connection_without_a_cipher_is_recorded_as_unknown():
    assert observe([], Connection(cipher=None))["server"]["cipher"] is None


def test_connection_that_cannot_be_read_gives_no_record_and_no_error():
    # Observation must never change the probe's own result.
    observer = handshake.Observer()
    observer.connected(Connection(cipher=OSError("gone")))
    assert observer.record("example.test:443", OFFER) is None


# ---- comparing two records ------------------------------------------------------------------------------------

def test_identical_runs_report_no_drift():
    assert handshake.compare(sample(), sample()) == {
        "status": "none", "changed": [], "unattributed": [], "not_compared": [], "client_runtime": [],
        "baseline_recorded_at": "2026-12-06T09:00:00Z",
    }


def test_reordered_server_extensions_are_drift_while_the_group_holds():
    current = sample()
    current["server"]["hello_extensions"] = [51, 43]
    drift = handshake.compare(sample(), current)
    assert drift["status"] == "server_changed"
    assert drift["changed"] == [{"field": "server.hello_extensions", "before": [43, 51], "after": [51, 43]}]
    assert drift["unattributed"] == []


@pytest.mark.parametrize(("field", "value"), [
    ("group", "X25519"), ("cipher", "TLS_AES_128_GCM_SHA256"), ("hello_retry", True), ("encrypted_extensions", [10]),
])
def test_each_server_field_counts_as_drift(field, value):
    current = sample()
    before, current["server"][field] = current["server"][field], value
    drift = handshake.compare(sample(), current)
    assert drift["status"] == "server_changed"
    assert drift["changed"] == [{"field": f"server.{field}", "before": before, "after": value}]


@pytest.mark.parametrize(("field", "value"), [
    ("offered_groups", "X25519"), ("hello_extensions", [0, 10, 43, 51]), ("hello_digest", "cd" * 32),
])
def test_changed_client_makes_the_comparison_invalid(field, value):
    # The server differs too. With another client that proves nothing about the server, so it is listed apart.
    current = sample()
    before, current["client"][field] = current["client"][field], value
    current["server"]["cipher"] = "TLS_AES_128_GCM_SHA256"
    drift = handshake.compare(sample(), current)
    assert drift["status"] == "client_changed"
    assert drift["changed"] == [{"field": f"client.{field}", "before": before, "after": value}]
    assert drift["unattributed"] == [
        {"field": "server.cipher", "before": "TLS_AES_256_GCM_SHA384", "after": "TLS_AES_128_GCM_SHA256"}]
    assert drift["client_runtime"] == []


NEWER = {"python": "3.15.2", "openssl": "OpenSSL 3.5.10 1 Dec 2026"}


@pytest.mark.parametrize("fields", [("python",), ("openssl",), ("python", "openssl")])
def test_python_or_openssl_update_alone_is_no_change(fields):
    # The client is what it sends. An update that sends the same ClientHello is the same client on the
    # wire, so the two versions are named beside the comparison and decide nothing.
    current = sample()
    current["client"].update({name: NEWER[name] for name in fields})
    drift = handshake.compare(sample(), current)
    assert (drift["status"], drift["changed"], drift["unattributed"], drift["not_compared"]) == ("none", [], [], [])
    assert drift["client_runtime"] == [
        {"field": f"client.{name}", "before": sample()["client"][name], "after": NEWER[name]} for name in fields]


def test_server_change_is_blamed_on_the_server_across_a_python_and_openssl_update():
    current = sample()
    current["client"].update(NEWER)
    current["server"]["cipher"] = "TLS_AES_128_GCM_SHA256"
    drift = handshake.compare(sample(), current)
    assert (drift["status"], drift["unattributed"]) == ("server_changed", [])
    assert drift["changed"] == [
        {"field": "server.cipher", "before": "TLS_AES_256_GCM_SHA384", "after": "TLS_AES_128_GCM_SHA256"}]
    assert [entry["field"] for entry in drift["client_runtime"]] == ["client.python", "client.openssl"]


def test_update_with_an_unread_hello_does_not_blame_the_server():
    # Whether the update changed the offer is exactly what an unread ClientHello cannot show.
    current = sample()
    current["client"].update(NEWER, hello_extensions=None, hello_digest=None)
    current["server"]["cipher"] = "TLS_AES_128_GCM_SHA256"
    drift = handshake.compare(sample(), current)
    assert (drift["status"], drift["changed"]) == ("incomplete", [])
    assert [entry["field"] for entry in drift["unattributed"]] == ["server.cipher"]
    assert [entry["field"] for entry in drift["client_runtime"]] == ["client.python", "client.openssl"]


def test_another_target_is_not_comparable():
    current = sample()
    current["target"] = "example.test:8443"
    assert handshake.compare(sample(), current) == {"status": "not_comparable", "reason": "target_mismatch"}


def test_a_run_without_a_handshake_is_not_comparable():
    assert handshake.compare(sample(), None) == {"status": "not_comparable", "reason": "no_handshake"}


@pytest.mark.parametrize("side", ["saved", "current", "both"])
def test_unread_values_make_an_unchanged_comparison_incomplete(side):
    # "none" has to mean that everything was compared. A value one run could not read is not a match.
    records = {"saved": sample(), "current": sample()}
    for name in ("saved", "current") if side == "both" else (side,):
        records[name]["server"]["encrypted_extensions"] = None
        records[name]["client"]["hello_digest"] = None
    drift = handshake.compare(records["saved"], records["current"])
    assert drift["status"] == "incomplete"
    assert drift["changed"] == []
    assert drift["not_compared"] == ["client.hello_digest", "server.encrypted_extensions"]


@pytest.mark.parametrize("side", ["saved", "current", "both"])
def test_server_difference_is_not_blamed_on_the_server_when_the_probes_own_hello_is_unread(side):
    # Without the probe's hello, another reply may come from another offer: a runtime without the message hook
    # cannot tell a changed server from a probe whose own TLS settings changed.
    records = {"saved": sample(), "current": sample()}
    for name in ("saved", "current") if side == "both" else (side,):
        records[name]["client"]["hello_extensions"] = records[name]["client"]["hello_digest"] = None
    records["current"]["server"]["cipher"] = "TLS_AES_128_GCM_SHA256"
    drift = handshake.compare(records["saved"], records["current"])
    assert (drift["status"], drift["changed"]) == ("incomplete", [])
    assert drift["unattributed"] == [
        {"field": "server.cipher", "before": "TLS_AES_256_GCM_SHA384", "after": "TLS_AES_128_GCM_SHA256"}]
    assert drift["not_compared"] == ["client.hello_extensions", "client.hello_digest"]


def test_a_found_change_outranks_unread_values():
    current = sample()
    current["server"]["encrypted_extensions"] = None
    current["server"]["group"] = "X25519"
    drift = handshake.compare(sample(), current)
    assert (drift["status"], drift["not_compared"]) == ("server_changed", ["server.encrypted_extensions"])


# ---- the file between two runs --------------------------------------------------------------------------------

def test_written_record_reads_back_for_the_next_run(tmp_path):
    path = tmp_path / "evidence" / "api.json"
    handshake.save(path, sample())
    assert json.loads(path.read_text(encoding="ascii")) == sample()
    assert sorted(path.parent.iterdir()) == [path]
    assert handshake.compare_file(path, sample())["status"] == "none"
    handshake.save(path, dict(sample(), target="example.test:8443"))
    assert json.loads(path.read_text(encoding="ascii"))["target"] == "example.test:8443"
    assert sorted(path.parent.iterdir()) == [path]


@pytest.mark.skipif(os.name != "posix", reason="POSIX permission bits")
def test_written_record_follows_the_umask_and_keeps_an_existing_mode(tmp_path):
    path = tmp_path / "saved.json"
    previous = os.umask(0o027)
    try:
        handshake.save(path, sample())
        created = stat.S_IMODE(path.stat().st_mode)
        path.chmod(0o600)
        handshake.save(path, sample())
    finally:
        os.umask(previous)
    assert created == 0o640
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def pending_names(monkeypatch):
    """Collect the pending file of each write from here on, as the writer hands it to os.replace."""
    names, replace = [], os.replace

    def recording(source, target):
        names.append(Path(source))
        replace(source, target)

    monkeypatch.setattr(handshake.os, "replace", recording)
    return names


def test_pending_file_left_by_a_killed_run_neither_blocks_the_next_write_nor_is_removed(tmp_path, monkeypatch):
    # In a container the next run can have the same process id as the run that was killed, and two
    # containers on one volume can share a process id. So the leftover here carries the very name an
    # earlier write used, whatever that name is made of.
    path, names = tmp_path / "handshake.json", pending_names(monkeypatch)
    handshake.save(path, sample())
    leftover, = names
    assert leftover.parent == tmp_path and not leftover.exists()
    leftover.write_text("another run's file")
    later = {**sample(), "recorded_at": "2026-02-02T00:00:00Z"}
    handshake.save(path, later)
    assert json.loads(path.read_text(encoding="ascii")) == later
    assert leftover.read_text() == "another run's file"


def test_pending_name_that_is_taken_is_refused_and_the_file_there_is_kept(tmp_path, monkeypatch):
    # Two writes that draw the same random name: the second may neither write into the first one's
    # file nor remove it. The writer only removes what it created.
    path, names = tmp_path / "handshake.json", pending_names(monkeypatch)
    monkeypatch.setattr(handshake.secrets, "token_hex", lambda size: "ab" * size)
    handshake.save(path, sample())
    taken, = names
    taken.write_text("another run's file")
    with pytest.raises(FileExistsError):
        handshake.save(path, {**sample(), "recorded_at": "2026-02-02T00:00:00Z"})
    assert taken.read_text() == "another run's file"
    assert json.loads(path.read_text(encoding="ascii")) == sample()


def unlink_like_windows(monkeypatch, *, folder_read_only=False):
    """Windows does not remove a read-only file. The pending file has the permissions of the saved record."""
    unlink = Path.unlink

    def refuse_read_only(self, missing_ok=False):
        if folder_read_only or not self.stat().st_mode & stat.S_IWRITE:
            raise PermissionError(errno.EACCES, "Access is denied")
        unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", refuse_read_only)


@pytest.mark.parametrize("folder_read_only", [False, True], ids=["read-only record", "read-only folder"])
def test_failed_replace_keeps_its_error_and_removes_the_pending_file_where_it_can(tmp_path, monkeypatch,
                                                                                  folder_read_only):
    path = tmp_path / "handshake.json"
    handshake.save(path, sample())
    path.chmod(stat.S_IREAD)
    pending = handshake.stage(path, {**sample(), "recorded_at": "2026-02-02T00:00:00Z"})
    assert not pending.stat().st_mode & stat.S_IWRITE
    refused = PermissionError(errno.EACCES, "Access is denied")

    def replace(source, target):
        raise refused

    monkeypatch.setattr(handshake.os, "replace", replace)
    unlink_like_windows(monkeypatch, folder_read_only=folder_read_only)
    with pytest.raises(PermissionError) as raised:
        handshake.commit(pending, path)
    # The caller reports the replace that failed, not the cleanup after it.
    assert raised.value is refused
    assert set(tmp_path.iterdir()) == ({path, pending} if folder_read_only else {path})
    assert json.loads(path.read_text(encoding="ascii")) == sample()


def test_discard_removes_a_read_only_pending_file(tmp_path, monkeypatch):
    path = tmp_path / "handshake.json"
    handshake.save(path, sample())
    path.chmod(stat.S_IREAD)
    pending = handshake.stage(path, {**sample(), "recorded_at": "2026-02-02T00:00:00Z"})
    unlink_like_windows(monkeypatch)
    handshake.discard(pending)
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.skipif(os.name != "posix", reason="creating a symbolic link needs a privilege elsewhere")
@pytest.mark.parametrize("target_exists", [True, False])
def test_symbolic_link_at_the_path_is_replaced_by_a_regular_file(tmp_path, target_exists):
    target, path = tmp_path / "elsewhere.json", tmp_path / "handshake.json"
    if target_exists:
        target.write_text("kept")
    path.symlink_to(target)
    handshake.save(path, sample())
    assert not path.is_symlink() and json.loads(path.read_text(encoding="ascii")) == sample()
    # The file the link pointed to is left as it was, and a link to nothing creates nothing there.
    assert target.read_text() == "kept" if target_exists else not target.exists()


@pytest.mark.skipif(os.name != "posix", reason="file name limits differ elsewhere")
def test_long_file_name_can_be_written(tmp_path):
    path = tmp_path / ("h" * 240 + ".json")         # valid on its own; a longer temporary name would not be
    handshake.save(path, sample())
    assert json.loads(path.read_text(encoding="ascii")) == sample()
    assert sorted(tmp_path.iterdir()) == [path]


def test_failed_write_leaves_nothing_behind(tmp_path):
    occupied = tmp_path / "handshake.json"
    (occupied / "child").mkdir(parents=True)        # a directory with contents cannot be replaced by a file
    with pytest.raises(OSError):
        handshake.save(occupied, sample())
    assert sorted(tmp_path.iterdir()) == [occupied]


def edited(change):
    record = sample()
    change(record)
    return json.dumps(record)


@pytest.mark.parametrize("content", [
    b"\xff\xfe not text",
    "not json",
    "[]",
    "[" * 60000,
    edited(lambda r: r.update(version=2)),
    edited(lambda r: r.update(version=True)),
    edited(lambda r: r.pop("target")),
    edited(lambda r: r.update(target=5)),
    edited(lambda r: r.update(recorded_at=5)),
    edited(lambda r: r.update(note="extra")),
    edited(lambda r: r.pop("server")),
    edited(lambda r: r.update(client=[])),
    edited(lambda r: r["client"].update(note="extra")),
    edited(lambda r: r["server"].update(tls_version="TLSv1.3")),
    edited(lambda r: r["server"].pop("cipher")),
    edited(lambda r: r["server"].update(group=5)),
    edited(lambda r: r["server"].update(hello_retry="no")),
    edited(lambda r: r["server"].update(hello_extensions="43,51")),
    edited(lambda r: r["server"].update(encrypted_extensions=[10, "0"])),
    edited(lambda r: r["client"].update(hello_extensions=[True])),
    edited(lambda r: r["client"].update(hello_extensions=[65536])),
    edited(lambda r: r["client"].update(hello_extensions=[-1])),
    edited(lambda r: r["client"].update(hello_digest="AB" * 32)),
    edited(lambda r: r["client"].update(hello_digest="ab" * 31)),
    edited(lambda r: r["client"].update(hello_digest=7)),
    edited(lambda r: r["client"].update(openssl=None)),
    json.dumps(sample()) + " " * 70000,
])
def test_unusable_baseline_is_not_comparable(tmp_path, content):
    path = tmp_path / "saved.json"
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="ascii")
    assert handshake.compare_file(path, sample()) == {"status": "not_comparable", "reason": "baseline_invalid"}


def test_missing_baseline_is_told_apart_from_one_that_cannot_be_read(tmp_path):
    assert handshake.compare_file(tmp_path / "absent.json", sample()) == {
        "status": "not_comparable", "reason": "baseline_missing"}
    assert handshake.compare_file(tmp_path, sample()) == {
        "status": "not_comparable", "reason": "baseline_unreadable"}
    assert handshake.compare_file("embedded\0null", sample()) == {
        "status": "not_comparable", "reason": "baseline_unreadable"}


@pytest.mark.skipif(not os.path.isdir("/proc/self/fd"), reason="needs a list of this process's open descriptors")
def test_baseline_that_is_a_directory_leaves_no_descriptor_open(tmp_path):
    # On Linux a directory opens without an error, and only the read that follows refuses it. A process
    # that compares many times must not keep one descriptor for each refusal.
    def open_descriptors():
        return len(os.listdir("/proc/self/fd"))

    before = open_descriptors()
    for _ in range(50):
        assert handshake.compare_file(tmp_path, sample()) == {
            "status": "not_comparable", "reason": "baseline_unreadable"}
    assert open_descriptors() == before


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs a named pipe")
def test_named_pipe_is_refused_without_waiting_for_a_writer(tmp_path):
    path = tmp_path / "pipe"
    os.mkfifo(path)
    with ThreadPoolExecutor(max_workers=1) as pool:
        reading = pool.submit(handshake.compare_file, path, sample())
        try:
            result = reading.result(timeout=5)
        finally:
            # Release a reader that did wait, so a failure does not hang the suite.
            try:
                os.close(os.open(path, os.O_WRONLY | os.O_NONBLOCK))
            except OSError:
                pass
    assert result == {"status": "not_comparable", "reason": "baseline_unreadable"}


def test_baseline_may_carry_unread_values(tmp_path):
    path = tmp_path / "saved.json"
    path.write_text(edited(lambda r: r["server"].update(hello_extensions=None, hello_retry=None, cipher=None)),
                    encoding="ascii")
    drift = handshake.compare_file(path, sample())
    assert (drift["status"], drift["not_compared"]) == (
        "incomplete", ["server.cipher", "server.hello_retry", "server.hello_extensions"])


# ---- pqtls-check, with the network replaced by a stand-in ------------------------------------------------------

def hybrid_endpoint(host, port, ca_file, timeout, observer):
    observer.message(None, "write", None, HANDSHAKE, 1, client_hello(0, 10, 43, 51))
    observer.message(None, "read", None, HANDSHAKE, 2, server_hello(43, 51))
    observer.message(None, "read", None, HANDSHAKE, 8, encrypted_extensions())
    observer.connected(Connection())
    return "hybrid", "negotiated", "X25519MLKEM768"


def classical_endpoint(host, port, ca_file, timeout, observer):
    observer.message(None, "write", None, HANDSHAKE, 1, client_hello(0, 10, 43, 51))
    observer.message(None, "read", None, HANDSHAKE, 2, server_hello(43, 51))
    observer.message(None, "read", None, HANDSHAKE, 8, encrypted_extensions())
    observer.connected(Connection("X25519"))
    return "classical", "negotiated", "X25519"


def run_main(capsys, *args):
    code = probe.main([str(arg) for arg in args])
    captured = capsys.readouterr()
    return code, json.loads(captured.out), captured.err


def test_output_keeps_its_four_fields_without_the_new_options(monkeypatch, capsys):
    monkeypatch.setattr(probe, "check_endpoint",
                        lambda host, port, ca_file, timeout: ("hybrid", "negotiated", "X25519MLKEM768"))
    code, out, _ = run_main(capsys, "https://example.test")
    assert code == 0
    assert set(out) == {"result", "reason", "group", "duration_seconds"}


def test_single_letter_abbreviations_of_the_earlier_options_still_work(monkeypatch, capsys, tmp_path):
    seen = []

    def endpoint(host, port, ca_file, timeout):
        seen.append((ca_file, timeout))
        return "hybrid", "negotiated", "X25519MLKEM768"

    monkeypatch.setattr(probe, "check_endpoint", endpoint)
    snapshot = tmp_path / "api.prom"
    code, _, _ = run_main(capsys, "https://example.test", "--s", "api", "--e", "ci", "--m", snapshot,
                          "--c", "ca.pem", "--t", "3")
    assert code == 0
    assert seen == [("ca.pem", 3.0)]
    assert 'service="api"' in snapshot.read_text()


def test_first_rolling_run_has_nothing_to_compare_and_still_writes(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(probe, "check_endpoint", hybrid_endpoint)
    saved = tmp_path / "handshake.json"
    code, out, _ = run_main(capsys, "https://example.test:8443/path", "--baseline-handshake", saved,
                            "--write-handshake", saved)
    assert code == 0
    assert out["handshake_drift"] == {"status": "not_comparable", "reason": "baseline_missing"}
    assert out["handshake_written"] is True
    record = json.loads(saved.read_text(encoding="ascii"))
    assert (record["target"], record["client"]["offered_groups"]) == ("example.test:8443", OFFER)
    assert record["server"]["group"] == "X25519MLKEM768"


def test_drift_is_reported_without_failing_and_fails_only_when_asked(monkeypatch, capsys, tmp_path):
    saved = tmp_path / "handshake.json"
    monkeypatch.setattr(probe, "check_endpoint", hybrid_endpoint)
    run_main(capsys, "https://example.test", "--write-handshake", saved)
    monkeypatch.setattr(probe, "check_endpoint", classical_endpoint)
    compare = ("https://example.test", "--baseline-handshake", saved)
    report_only, out, _ = run_main(capsys, *compare)
    assert report_only == 0
    assert out["handshake_drift"]["status"] == "server_changed"
    assert out["handshake_drift"]["changed"] == [
        {"field": "server.group", "before": "X25519MLKEM768", "after": "X25519"}]
    assert run_main(capsys, *compare, "--fail-on-drift")[0] == 4
    # A classical result under --require-hybrid keeps its own exit code.
    assert run_main(capsys, *compare, "--fail-on-drift", "--require-hybrid")[0] == 1


def test_ipv6_target_is_recorded_with_brackets(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(probe, "check_endpoint", hybrid_endpoint)
    saved = tmp_path / "handshake.json"
    run_main(capsys, "https://[::1]:8443", "--write-handshake", saved)
    assert json.loads(saved.read_text(encoding="ascii"))["target"] == "[::1]:8443"


def test_comparison_alone_leaves_the_baseline_untouched(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(probe, "check_endpoint", hybrid_endpoint)
    saved = tmp_path / "handshake.json"
    run_main(capsys, "https://example.test", "--write-handshake", saved)
    pinned = saved.read_bytes()
    code, out, _ = run_main(capsys, "https://example.test", "--baseline-handshake", saved, "--fail-on-drift")
    assert (code, out["handshake_drift"]["status"]) == (0, "none")
    assert "handshake_written" not in out
    assert saved.read_bytes() == pinned


@pytest.mark.parametrize(("change", "status"), [
    (lambda r: r.update(target="other.test:443"), "not_comparable"),
    (lambda r: r["client"].update(offered_groups="X25519"), "client_changed"),
    (lambda r: r["server"].update(encrypted_extensions=None), "incomplete"),
])
def test_comparison_that_cannot_tell_fails_only_when_asked(monkeypatch, capsys, tmp_path, change, status):
    monkeypatch.setattr(probe, "check_endpoint", hybrid_endpoint)
    saved = tmp_path / "handshake.json"
    run_main(capsys, "https://example.test", "--write-handshake", saved)
    record = json.loads(saved.read_text(encoding="ascii"))
    change(record)
    saved.write_text(json.dumps(record), encoding="ascii")
    compare = ("https://example.test", "--baseline-handshake", saved)
    assert run_main(capsys, *compare)[0] == 0
    code, out, _ = run_main(capsys, *compare, "--fail-on-drift")
    assert (code, out["handshake_drift"]["status"]) == (2, status)


def other_cipher_endpoint(host, port, ca_file, timeout, observer):
    hybrid_endpoint(host, port, ca_file, timeout, observer)
    observer.connected(Connection(cipher=("TLS_AES_128_GCM_SHA256", "TLSv1.3", 128)))
    return "hybrid", "negotiated", "X25519MLKEM768"


OLDER = {"python": "3.14.0", "openssl": "OpenSSL 3.4.0 22 Oct 2024"}


def written_by_an_older_runtime(monkeypatch, capsys, tmp_path):
    """A record of the stand-in endpoint that differs from a current one only in the two version strings."""
    monkeypatch.setattr(probe, "check_endpoint", hybrid_endpoint)
    saved = tmp_path / "handshake.json"
    run_main(capsys, "https://example.test", "--write-handshake", saved)
    record = json.loads(saved.read_text(encoding="ascii"))
    record["client"].update(OLDER)
    saved.write_text(json.dumps(record), encoding="ascii")
    return saved


RUNTIME = [{"field": "client.python", "before": OLDER["python"], "after": platform.python_version()},
           {"field": "client.openssl", "before": OLDER["openssl"], "after": ssl.OPENSSL_VERSION}]


def test_baseline_from_another_python_and_openssl_is_no_drift(monkeypatch, capsys, tmp_path):
    saved = written_by_an_older_runtime(monkeypatch, capsys, tmp_path)
    code, out, _ = run_main(capsys, "https://example.test", "--baseline-handshake", saved, "--fail-on-drift")
    drift = out["handshake_drift"]
    assert (code, drift["status"], drift["changed"]) == (0, "none", [])
    # Both versions of each are named, the recorded one and the one of this run.
    assert drift["client_runtime"] == RUNTIME


def test_changed_server_exits_4_across_a_python_and_openssl_update(monkeypatch, capsys, tmp_path):
    saved = written_by_an_older_runtime(monkeypatch, capsys, tmp_path)
    monkeypatch.setattr(probe, "check_endpoint", other_cipher_endpoint)
    code, out, _ = run_main(capsys, "https://example.test", "--baseline-handshake", saved, "--fail-on-drift")
    drift = out["handshake_drift"]
    assert (code, drift["status"]) == (4, "server_changed")
    assert drift["changed"] == [
        {"field": "server.cipher", "before": "TLS_AES_256_GCM_SHA384", "after": "TLS_AES_128_GCM_SHA256"}]
    assert drift["client_runtime"] == RUNTIME


def test_record_comes_from_the_attempt_that_succeeded(monkeypatch, capsys, tmp_path):
    attempts = []

    def flaky(host, port, ca_file, timeout, observer):
        attempts.append(observer)
        if len(attempts) == 1:
            observer.message(None, "read", None, HANDSHAKE, 2, server_hello(51, 43))
            return "inconclusive", "timeout", None
        observer.message(None, "read", None, HANDSHAKE, 2, server_hello(43, 51))
        observer.connected(Connection())
        return "hybrid", "negotiated", "X25519MLKEM768"

    monkeypatch.setattr(probe, "check_endpoint", flaky)
    monkeypatch.setenv("PQTLS_RETRY_JSON", json.dumps({"retries": 1, "delay": 0}))
    saved = tmp_path / "handshake.json"
    code, out, _ = run_main(capsys, "https://example.test", "--write-handshake", saved)
    assert (code, out["result"], len(attempts)) == (0, "hybrid", 2)
    assert attempts[0] is not attempts[1]
    assert json.loads(saved.read_text(encoding="ascii"))["server"]["hello_extensions"] == [43, 51]


def test_inconclusive_run_keeps_the_written_handshake(capsys, tmp_path):
    saved = tmp_path / "handshake.json"
    saved.write_text(json.dumps(sample()), encoding="ascii")
    with socket.socket() as reserved:
        # Bound without listening: the connection is refused, or the runtime preflight stops first.
        reserved.bind(("127.0.0.1", 0))
        code, out, _ = run_main(capsys, f"https://127.0.0.1:{reserved.getsockname()[1]}", "--timeout", "0.5",
                                "--baseline-handshake", saved, "--write-handshake", saved, "--fail-on-drift")
    assert out["result"] == "inconclusive"
    assert out["handshake_drift"] == {"status": "not_comparable", "reason": "no_handshake"}
    assert out["handshake_written"] is False
    assert code == 2
    assert json.loads(saved.read_text(encoding="ascii")) == sample()


@pytest.mark.parametrize(("endpoint", "options"), [
    (hybrid_endpoint, ()),
    (classical_endpoint, ("--require-hybrid",)),                    # would exit 1
    (classical_endpoint, ("--fail-on-drift",)),                     # would exit 4
], ids=["hybrid", "over_classical", "over_drift"])
def test_failed_write_is_reported_and_exits_two_whatever_the_result(monkeypatch, capsys, tmp_path, endpoint, options):
    baseline = tmp_path / "baseline.json"
    monkeypatch.setattr(probe, "check_endpoint", hybrid_endpoint)
    run_main(capsys, "https://example.test", "--write-handshake", baseline)
    monkeypatch.setattr(probe, "check_endpoint", endpoint)
    blocker = tmp_path / "file"
    blocker.write_text("not a directory")
    code, out, err = run_main(capsys, "https://example.test", "--baseline-handshake", baseline,
                              "--write-handshake", blocker / "handshake.json", *options)
    assert code == 2
    assert out["handshake_written"] is False
    assert json.loads(err)["code"] == "handshake_write_failed"


@pytest.mark.parametrize("path", ["", "."])
def test_write_path_without_a_file_name_is_a_failed_write(monkeypatch, capsys, path):
    # An unset shell variable arrives as an empty path. The finding must still be printed.
    monkeypatch.setattr(probe, "check_endpoint", hybrid_endpoint)
    code, out, err = run_main(capsys, "https://example.test", "--write-handshake", path, "--require-hybrid")
    assert (code, out["result"], out["handshake_written"]) == (2, "hybrid", False)
    assert json.loads(err)["code"] == "handshake_write_failed"


def changed_server_in_a_rolling_comparison(monkeypatch, capsys, saved):
    """Write a record of a hybrid handshake, then return the arguments of a rolling run that sees a classical one."""
    monkeypatch.setattr(probe, "check_endpoint", hybrid_endpoint)
    run_main(capsys, "https://example.test", "--write-handshake", saved)
    monkeypatch.setattr(probe, "check_endpoint", classical_endpoint)
    return ["https://example.test", "--baseline-handshake", str(saved), "--write-handshake", str(saved),
            "--fail-on-drift"]


def test_record_is_replaced_only_after_the_finding_was_printed(monkeypatch, capsys, tmp_path):
    # A rolling comparison reports a change once. So the finding has to be out before the record it was
    # compared with is gone: a run that is killed in between then reports the change again, not never.
    saved = tmp_path / "handshake.json"
    rolling = changed_server_in_a_rolling_comparison(monkeypatch, capsys, saved)
    earlier = saved.read_bytes()

    class Watching:
        printed, record_was_still_the_earlier_one = "", []

        def write(self, text):
            self.record_was_still_the_earlier_one.append(saved.read_bytes() == earlier)
            self.printed += text
            return len(text)

        def flush(self):
            self.record_was_still_the_earlier_one.append(saved.read_bytes() == earlier)

    watching = Watching()
    with monkeypatch.context() as patch:
        patch.setattr(sys, "stdout", watching)
        code = probe.main(rolling)
    out = json.loads(watching.printed)
    assert (code, out["handshake_drift"]["status"], out["handshake_written"]) == (4, "server_changed", True)
    assert watching.record_was_still_the_earlier_one and all(watching.record_was_still_the_earlier_one)
    assert json.loads(saved.read_text(encoding="ascii"))["server"]["group"] == "X25519"
    assert sorted(tmp_path.iterdir()) == [saved]


def test_finding_that_cannot_be_printed_leaves_the_earlier_record_in_place(monkeypatch, capsys, tmp_path):
    saved = tmp_path / "handshake.json"
    rolling = changed_server_in_a_rolling_comparison(monkeypatch, capsys, saved)
    earlier = saved.read_bytes()

    class ClosedPipe:
        def write(self, text):
            raise BrokenPipeError(errno.EPIPE, "the reader is gone")

        def flush(self):
            pass

    with monkeypatch.context() as patch:
        patch.setattr(sys, "stdout", ClosedPipe())
        code = probe.main(rolling)
    assert code == 2
    assert json.loads(capsys.readouterr().err)["code"] == "report_write_failed"
    assert saved.read_bytes() == earlier and sorted(tmp_path.iterdir()) == [saved]
    # Nobody received that finding, so the next run still has the change to report.
    code, out, _ = run_main(capsys, *rolling)
    assert (code, out["handshake_drift"]["status"]) == (4, "server_changed")


def test_finding_that_cannot_be_printed_still_writes_the_metrics_and_no_record(monkeypatch, capsys, tmp_path):
    # The measurement is complete, so its metrics are written. The record waits for a finding that somebody
    # received, so it is not.
    saved, sample = tmp_path / "handshake.json", tmp_path / "api.prom"
    monkeypatch.setattr(probe, "check_endpoint", hybrid_endpoint)

    class ClosedPipe:
        def write(self, text):
            raise BrokenPipeError(errno.EPIPE, "the reader is gone")

        def flush(self):
            pass

    with monkeypatch.context() as patch:
        patch.setattr(sys, "stdout", ClosedPipe())
        code = probe.main(["https://example.test", "--write-handshake", str(saved), "--metrics-file", str(sample),
                           "--service", "api", "--environment", "ci"])
    assert code == 2
    assert json.loads(capsys.readouterr().err)["code"] == "report_write_failed"
    assert sorted(tmp_path.iterdir()) == [sample]
    assert 'result="hybrid"} 1' in sample.read_text()


def test_interrupt_while_the_finding_is_printed_leaves_no_staged_record(monkeypatch, capsys, tmp_path):
    saved = tmp_path / "handshake.json"
    rolling = changed_server_in_a_rolling_comparison(monkeypatch, capsys, saved)
    earlier = saved.read_bytes()

    class Interrupted:
        def write(self, text):
            raise KeyboardInterrupt

        def flush(self):
            pass

    with monkeypatch.context() as patch:
        patch.setattr(sys, "stdout", Interrupted())
        with pytest.raises(KeyboardInterrupt):
            probe.main(rolling)
    # The record that waited beside the saved one is gone, and the saved one is still the earlier run.
    assert saved.read_bytes() == earlier and sorted(tmp_path.iterdir()) == [saved]


def test_metrics_that_cannot_be_written_do_not_take_back_the_record(monkeypatch, capsys, tmp_path):
    # Current order, pinned: the finding is printed, the record replaces the earlier one, and the metrics are
    # written last. A metrics write that then fails is exit 2, and the record of this run stays.
    saved = tmp_path / "handshake.json"
    monkeypatch.setattr(probe, "check_endpoint", hybrid_endpoint)

    def refuse(*_args, **_kwargs):
        raise PermissionError(errno.EACCES, "the folder is read-only")

    monkeypatch.setattr(probe, "write_metrics", refuse)
    code, out, err = run_main(capsys, "https://example.test", "--write-handshake", saved,
                              "--metrics-file", tmp_path / "api.prom", "--service", "api", "--environment", "ci")
    assert (code, out["result"], out["handshake_written"]) == (2, "hybrid", True)
    assert [json.loads(line)["code"] for line in err.splitlines()][-1] == "metrics_write_failed"
    assert json.loads(saved.read_text(encoding="ascii"))["server"]["group"] == "X25519MLKEM768"
    assert sorted(tmp_path.iterdir()) == [saved]


CHILD_WITH_A_FIXED_HANDSHAKE = """
import sys
from pytest_pqtls import probe

class Connection:
    def group(self):
        return "X25519MLKEM768"
    def cipher(self):
        return ("TLS_AES_256_GCM_SHA384", "TLSv1.3", 256)

def endpoint(host, port, ca_file, timeout, observer):
    observer.connected(Connection())
    return "hybrid", "negotiated", "X25519MLKEM768"

probe.check_endpoint = endpoint
sys.stdin.readline()        # wait until the test says that the reader of the output is gone
sys.exit(probe.main(["https://example.test", "--write-handshake", sys.argv[1]]))
"""


def test_finding_into_a_closed_pipe_ends_the_real_process_with_exit_2(tmp_path):
    # The test above replaces sys.stdout. A real process also sends what is left in that stream when it
    # ends. Without care that second failure turns the exit code into 120 and adds a traceback to stderr.
    saved = tmp_path / "handshake.json"
    source = str(Path(pytest_pqtls.__file__).parents[1])
    environment = dict(os.environ, PYTHONPATH=os.pathsep.join(
        part for part in (source, os.environ.get("PYTHONPATH")) if part))
    read_end, write_end = os.pipe()
    try:
        child = subprocess.Popen([sys.executable, "-c", CHILD_WITH_A_FIXED_HANDSHAKE, str(saved)],
                                 stdin=subprocess.PIPE, stdout=write_end, stderr=subprocess.PIPE, env=environment)
    finally:
        os.close(write_end)
        os.close(read_end)
    _, errors = child.communicate(b"\n", timeout=60)
    assert child.returncode == 2, errors
    assert [json.loads(line)["code"] for line in errors.decode().splitlines()] == ["report_write_failed"]
    assert list(tmp_path.iterdir()) == []


def test_record_that_cannot_be_put_in_place_after_the_finding_is_a_failed_write(monkeypatch, capsys, tmp_path):
    # The finding is printed before the last step, so it already says the record was written. A last step
    # that then fails is reported the way every failed write is: on stderr, with exit 2.
    saved = tmp_path / "handshake.json"
    rolling = changed_server_in_a_rolling_comparison(monkeypatch, capsys, saved)
    earlier = saved.read_bytes()

    def refuse(source, target):
        raise PermissionError(errno.EACCES, "the file is in use")

    monkeypatch.setattr(handshake.os, "replace", refuse)
    code, out, err = run_main(capsys, *rolling)
    assert (code, out["handshake_drift"]["status"], out["handshake_written"]) == (2, "server_changed", True)
    assert json.loads(err) == {"level": "error", "code": "handshake_write_failed", "errno": errno.EACCES}
    assert saved.read_bytes() == earlier and sorted(tmp_path.iterdir()) == [saved]


@pytest.mark.parametrize("through", ["same path", "symbolic link"])
@pytest.mark.parametrize("option", ["--ca-file", "--metrics-file", "--retry-config"])
def test_handshake_file_must_not_be_another_file_of_the_run(monkeypatch, capsys, tmp_path, option, through):
    # The record replaces whatever is at its path. On the CA bundle or the retry file that destroys an
    # input of this very run, and on the metrics file the two outputs destroy each other.
    if through == "symbolic link" and os.name != "posix":
        pytest.skip("creating a symbolic link needs a privilege elsewhere")
    other = path = tmp_path / "other"
    other.write_text("{}", encoding="ascii")
    if through == "symbolic link":
        path = tmp_path / "link"
        path.symlink_to(other)
    before = sorted(tmp_path.iterdir())

    def unexpected(*args, **kwargs):
        pytest.fail("the path must be refused before any connection")

    monkeypatch.setattr(probe, "check_endpoint", unexpected)
    identity = ["--service", "api", "--environment", "ci"] if option == "--metrics-file" else []
    with pytest.raises(SystemExit) as stopped:
        probe.main(["https://example.test", option, str(other), "--write-handshake", str(path), *identity])
    captured = capsys.readouterr()
    assert stopped.value.code == 2 and captured.out == ""
    assert f"--write-handshake must not be the same file as {option}" in captured.err
    assert other.read_text(encoding="ascii") == "{}" and sorted(tmp_path.iterdir()) == before


@pytest.mark.parametrize("through", ["same path", "symbolic link"])
@pytest.mark.parametrize("output", ["--write-handshake", "--metrics-file"])
@pytest.mark.parametrize("variable", ["SSLKEYLOGFILE", "SSL_CERT_FILE"])
def test_output_must_not_be_a_file_the_environment_names(monkeypatch, capsys, tmp_path, variable, output, through):
    # OpenSSL appends its key log to the one file and reads its trust roots from the other. The record
    # or the snapshot would replace it.
    if through == "symbolic link" and os.name != "posix":
        pytest.skip("creating a symbolic link needs a privilege elsewhere")
    other = path = tmp_path / "other"
    other.write_text("earlier content", encoding="ascii")
    if through == "symbolic link":
        path = tmp_path / "link"
        path.symlink_to(other)
    before = sorted(tmp_path.iterdir())
    monkeypatch.setenv(variable, str(other))

    def unexpected(*args, **kwargs):
        pytest.fail("the path must be refused before any connection")

    monkeypatch.setattr(probe, "check_endpoint", unexpected)
    identity = ["--service", "api", "--environment", "ci"] if output == "--metrics-file" else []
    with pytest.raises(SystemExit) as stopped:
        probe.main(["https://example.test", output, str(path), *identity])
    captured = capsys.readouterr()
    assert stopped.value.code == 2 and captured.out == ""
    assert f"{output} must not be the same file as {variable}" in captured.err
    assert other.read_text(encoding="ascii") == "earlier content" and sorted(tmp_path.iterdir()) == before


@pytest.mark.parametrize("variable", ["SSLKEYLOGFILE", "SSL_CERT_FILE"])
def test_environment_file_elsewhere_is_no_clash(monkeypatch, capsys, tmp_path, variable):
    monkeypatch.setattr(probe, "check_endpoint", hybrid_endpoint)
    monkeypatch.setenv(variable, str(tmp_path / "elsewhere"))
    saved, snapshot = tmp_path / "handshake.json", tmp_path / "api.prom"
    code, out, _ = run_main(capsys, "https://example.test", "--write-handshake", saved, "--metrics-file", snapshot,
                            "--service", "api", "--environment", "ci")
    assert (code, out["handshake_written"]) == (0, True)
    assert saved.exists() and 'service="api"' in snapshot.read_text()


def test_metrics_file_must_not_be_the_baseline_record(monkeypatch, capsys, tmp_path):
    # The comparison reads the baseline, and then the snapshot would replace it: the run reports no
    # drift and the next one has no baseline left. One path for both record options stays allowed.
    saved = tmp_path / "handshake.json"
    saved.write_text("{}", encoding="ascii")

    def unexpected(*args, **kwargs):
        pytest.fail("the path must be refused before any connection")

    monkeypatch.setattr(probe, "check_endpoint", unexpected)
    with pytest.raises(SystemExit) as stopped:
        probe.main(["https://example.test", "--baseline-handshake", str(saved), "--metrics-file", str(saved),
                    "--service", "api", "--environment", "ci", "--fail-on-drift"])
    captured = capsys.readouterr()
    assert stopped.value.code == 2 and captured.out == ""
    assert "--metrics-file must not be the same file as --baseline-handshake" in captured.err
    assert saved.read_text(encoding="ascii") == "{}" and sorted(tmp_path.iterdir()) == [saved]


def test_path_that_is_a_directory_is_refused_before_the_finding_says_written(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(probe, "check_endpoint", hybrid_endpoint)
    folder = tmp_path / "handshake.json"
    folder.mkdir()
    code, out, err = run_main(capsys, "https://example.test", "--write-handshake", folder)
    assert (code, out["handshake_written"]) == (2, False)
    assert json.loads(err)["code"] == "handshake_write_failed"
    assert list(folder.iterdir()) == [] and sorted(tmp_path.iterdir()) == [folder]


def test_run_that_could_not_read_a_value_still_replaces_a_complete_record(monkeypatch, capsys, tmp_path):
    # Current behaviour, pinned so that a change to it is a decision. The review of 2026-12-09 left it to the
    # owner whether a record with a value that could not be read may replace a complete one (task T01).
    saved = tmp_path / "handshake.json"
    monkeypatch.setattr(probe, "check_endpoint", hybrid_endpoint)
    run_main(capsys, "https://example.test", "--write-handshake", saved)
    assert json.loads(saved.read_text(encoding="ascii"))["server"]["encrypted_extensions"] == []

    def without_the_message_callback(host, port, ca_file, timeout, observer):
        observer.connected(Connection())
        return "hybrid", "negotiated", "X25519MLKEM768"

    monkeypatch.setattr(probe, "check_endpoint", without_the_message_callback)
    code, out, _ = run_main(capsys, "https://example.test", "--baseline-handshake", saved,
                            "--write-handshake", saved)
    assert (code, out["handshake_drift"]["status"], out["handshake_written"]) == (0, "incomplete", True)
    assert json.loads(saved.read_text(encoding="ascii"))["server"]["encrypted_extensions"] is None


@pytest.mark.parametrize(("args", "message"), [
    (["https://example.test", "--fail-on-drift"], "--baseline-handshake"),
    (["target", "--protocol", "ssh", "--write-handshake", "saved.json"], "do not apply"),
    (["target", "--protocol", "ssh", "--fail-on-drift"], "do not apply"),
    (["target", "--protocol", "smtp", "--baseline-handshake", "saved.json"], "do not apply"),
    (["target", "--protocol", "postgres", "--baseline-handshake", "saved.json", "--fail-on-drift"], "do not apply"),
])
def test_misplaced_handshake_options_stop_before_any_check(monkeypatch, capsys, tmp_path, args, message):
    def unexpected(*_args, **_kwargs):
        pytest.fail("validation must precede any check")

    monkeypatch.setattr(probe, "check_endpoint", unexpected)
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as exc:
        probe.main(args)
    assert exc.value.code == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert message in captured.err
    assert list(tmp_path.iterdir()) == []


# ---- a refused client beside the comparison ------------------------------------------------------------------

def refused_endpoint(group):
    """A server that completes the handshake on this group and then refuses the client with an alert."""
    def endpoint(host, port, ca_file, timeout, observer):
        observer.message(None, "write", None, HANDSHAKE, 1, client_hello(0, 10, 43, 51))
        observer.message(None, "read", None, HANDSHAKE, 2, server_hello(43, 51))
        observer.message(None, "read", None, HANDSHAKE, 8, encrypted_extensions())
        observer.connected(Connection(group))
        return probe.Observation("refused", "client_certificate_required", group, "certificate_required")
    return endpoint


@pytest.mark.parametrize(("group", "status", "options", "code"), [
    ("X25519", "server_changed", (), 0),                                     # report only: nothing fails the run
    ("X25519", "server_changed", ("--fail-on-drift",), 4),                   # the comparison is the only gate
    ("X25519", "server_changed", ("--require-hybrid",), 3),
    ("X25519", "server_changed", ("--require-hybrid", "--fail-on-drift"), 3),  # the refusal outranks the change
    ("X25519MLKEM768", "none", ("--fail-on-drift",), 0),
    ("X25519MLKEM768", "none", ("--require-hybrid", "--fail-on-drift"), 3),
])
def test_refused_client_and_changed_server_each_keep_their_exit_code(monkeypatch, capsys, tmp_path, group, status,
                                                                    options, code):
    # Exit 3 says the server refused the client, exit 4 that the server side of the handshake changed.
    saved = tmp_path / "handshake.json"
    monkeypatch.setattr(probe, "check_endpoint", hybrid_endpoint)
    run_main(capsys, "https://example.test", "--write-handshake", saved)
    monkeypatch.setattr(probe, "check_endpoint", refused_endpoint(group))
    seen, out, _ = run_main(capsys, "https://example.test", "--baseline-handshake", saved, *options)
    assert (seen, out["result"], out["alert"], out["group"]) == (code, "refused", "certificate_required", group)
    assert out["handshake_drift"]["status"] == status


def test_refused_run_writes_the_handshake_that_came_before_the_refusal(monkeypatch, capsys, tmp_path):
    saved = tmp_path / "handshake.json"
    monkeypatch.setattr(probe, "check_endpoint", refused_endpoint("X25519MLKEM768"))
    code, out, _ = run_main(capsys, "https://example.test", "--write-handshake", saved)
    assert (code, out["result"], out["handshake_written"]) == (0, "refused", True)
    assert json.loads(saved.read_text(encoding="ascii"))["server"]["group"] == "X25519MLKEM768"


@pytest.mark.parametrize(("options", "code"), [
    ((), 0),
    (("--fail-on-drift",), 2),                      # the comparison is the only gate, and it cannot tell
    # The probe's own finding comes first, as it does for a classical result: exit 3, whatever the comparison says.
    (("--require-hybrid", "--fail-on-drift"), 3),
])
def test_refused_client_beside_a_comparison_that_cannot_tell(monkeypatch, capsys, tmp_path, options, code):
    monkeypatch.setattr(probe, "check_endpoint", refused_endpoint("X25519MLKEM768"))
    seen, out, _ = run_main(capsys, "https://example.test", "--baseline-handshake", tmp_path / "missing.json",
                            *options)
    assert (seen, out["result"], out["alert"]) == (code, "refused", "certificate_required")
    assert (out["handshake_drift"]["status"], out["handshake_drift"]["reason"]) == (
        "not_comparable", "baseline_missing")


# ---- the two tools that read the probe's exit code ---------------------------------------------------------------

def finding(status):
    if status in ("not_comparable",):
        return {"status": status, "reason": "target_mismatch"}
    return {"status": status, "changed": [], "unattributed": [], "not_compared": [], "client_runtime": [],
            "baseline_recorded_at": "2026-12-06T09:00:00Z"}


def evidence(result, drift):
    data = {"result": result, "reason": "unsupported_runtime" if result == "inconclusive" else "negotiated",
            "group": {"hybrid": "X25519MLKEM768", "classical": "X25519"}.get(result), "duration_seconds": .01}
    if drift is not None:
        data["handshake_drift"] = finding(drift)
    return data


@pytest.mark.parametrize(("child_code", "result", "drift", "options", "expected"), [
    (0, "hybrid", "none", ("--fail-on-drift",), ("hybrid", "info", 0, None)),
    (4, "hybrid", "server_changed", ("--fail-on-drift",), ("hybrid", "warning", 1, "handshake_drift")),
    (4, "hybrid", "server_changed", ("--f",), ("hybrid", "warning", 1, "handshake_drift")),
    (4, "classical", "server_changed", ("--fail-on-drift",), ("classical", "warning", 1, "handshake_drift")),
    (2, "hybrid", "client_changed", ("--fail-on-drift",), ("hybrid", "error", 2, "handshake_not_compared")),
    (2, "hybrid", "incomplete", ("--fail-on-drift",), ("hybrid", "error", 2, "handshake_not_compared")),
    (2, "classical", "not_comparable", ("--fail-on-drift",), ("classical", "error", 2, "handshake_not_compared")),
    (2, "inconclusive", "not_comparable", ("--fail-on-drift",), ("inconclusive", "error", 2, None)),
    # An inconclusive result that still has a handshake to compare stays incomplete evidence: managed exit 2.
    (4, "inconclusive", "server_changed", ("--fail-on-drift",), ("inconclusive", "error", 2, None)),
    # Under --require-hybrid a probe that already fails for its result exits with that, and the comparison is
    # not read: neither a changed server nor a comparison that could not tell changes the managed result.
    (1, "classical", "server_changed", ("--fail-on-drift", "--require-hybrid"), ("classical", "warning", 1, None)),
    (1, "classical", "not_comparable", ("--fail-on-drift", "--require-hybrid"), ("classical", "warning", 1, None)),
    (1, "classical", "client_changed", ("--fail-on-drift", "--require-hybrid"), ("classical", "warning", 1, None)),
    (0, "hybrid", "server_changed", (), ("hybrid", "info", 0, None)),
    (4, "hybrid", "server_changed", (), ("error", "error", 2, "check_failed")),
    # Exit 3 belongs to a refused client under --require-hybrid, never to the comparison.
    (3, "hybrid", "server_changed", ("--fail-on-drift",), ("error", "error", 2, "check_failed")),
    (4, "hybrid", "server_changed", ("--", "--fail-on-drift"), ("error", "error", 2, "check_failed")),
    (0, "hybrid", "server_changed", ("--fail-on-drift",), ("error", "error", 2, "check_failed")),
    (4, "hybrid", "none", ("--fail-on-drift",), ("error", "error", 2, "check_failed")),
    (4, "hybrid", "client_changed", ("--fail-on-drift",), ("error", "error", 2, "check_failed")),
    (4, "hybrid", None, ("--fail-on-drift",), ("error", "error", 2, "check_failed")),
])
def test_managed_runner_reads_the_drift_exit(tmp_path, monkeypatch, child_code, result, drift, options, expected):
    job = {"kind": "probe", "cwd": str(tmp_path), "retry": {}, "deadline": 5,
           "args": ["https://example.test", "--baseline-handshake", "saved.json", *options]}
    child = subprocess.CompletedProcess("probe", child_code, json.dumps(evidence(result, drift)) + "\n", "")
    monkeypatch.setattr(jobs.subprocess, "run", Mock(return_value=child))
    report = jobs.execute("one", "a", job)
    assert (report["status"], report["level"], report["exit_code"], report.get("reason")) == expected
    assert report["child_exit_code"] == child_code


@pytest.mark.parametrize("drift", [{"status": ["server_changed"]}, {"status": {}}, {"status": None},
                                   "server_changed", ["server_changed"]])
def test_managed_runner_does_not_trust_a_malformed_drift_finding(tmp_path, monkeypatch, drift):
    job = {"kind": "probe", "cwd": str(tmp_path), "retry": {}, "deadline": 5,
           "args": ["https://example.test", "--baseline-handshake", "saved.json", "--fail-on-drift"]}
    output = json.dumps(dict(evidence("hybrid", None), handshake_drift=drift)) + "\n"
    monkeypatch.setattr(jobs.subprocess, "run", Mock(return_value=subprocess.CompletedProcess("probe", 4, output, "")))
    report = jobs.execute("one", "a", job)
    assert (report["status"], report["exit_code"], report["reason"]) == ("error", 2, "check_failed")


def test_managed_runner_names_a_failed_handshake_write(tmp_path, monkeypatch):
    job = {"kind": "probe", "cwd": str(tmp_path), "retry": {}, "deadline": 5,
           "args": ["https://example.test", "--write-handshake", "saved.json"]}
    diagnostic = json.dumps({"level": "error", "code": "handshake_write_failed", "errno": 13})
    child = subprocess.CompletedProcess("probe", 2, json.dumps(evidence("hybrid", None)) + "\n", diagnostic)
    monkeypatch.setattr(jobs.subprocess, "run", Mock(return_value=child))
    report = jobs.execute("one", "a", job)
    assert (report["status"], report["exit_code"], report["reason"]) == ("error", 2, "handshake_write_failed")


@pytest.mark.parametrize(("code", "result", "drift", "state"), [
    (0, "hybrid", "server_changed", "Hybrid"),
    (4, "hybrid", "server_changed", "Hybrid"),
    (4, "classical", "server_changed", "Classical"),
    # Exit 3 is a refused client. A hybrid or classical panel does not explain it.
    (3, "hybrid", "server_changed", "Incomplete"),
    (1, "classical", "server_changed", "Classical"),
    (0, "hybrid", "none", "Hybrid"),
    (0, "hybrid", "client_changed", "Hybrid"),
    (2, "inconclusive", "not_comparable", "Inconclusive"),
    # An unrecognized group still leaves a handshake to compare, so the drift exit can stand beside it.
    (4, "inconclusive", "server_changed", "Inconclusive"),
    (3, "inconclusive", "server_changed", "Incomplete"),
    # Exit 2 is also what a failed write returns, so it never counts as explained by the comparison.
    (2, "hybrid", "client_changed", "Incomplete"),
    (2, "hybrid", "incomplete", "Incomplete"),
    (2, "hybrid", "not_comparable", "Incomplete"),
    (4, "hybrid", "none", "Incomplete"),
    (2, "hybrid", "none", "Incomplete"),
    (2, "hybrid", "server_changed", "Incomplete"),
    (4, "hybrid", "client_changed", "Incomplete"),
    (4, "hybrid", None, "Incomplete"),
])
def test_deployment_report_accepts_the_drift_exit_and_shows_the_finding(tmp_path, code, result, drift, state):
    metrics.write_metrics(tmp_path / "probe.prom", "api", "test", reporting.CHECKS["probe"], {result: 1}, .2)
    (tmp_path / "probe.exit").write_text(str(code))
    (tmp_path / "probe.json").write_text(json.dumps(evidence(result, drift)))
    panel = reporting.measure("probe", tmp_path, "api", "test", time.time() + CLOCK_SLACK, 1800, None)
    assert panel["state"] == state
    assert (("handshake drift", drift) in panel["rows"]) == (drift is not None)
    # The file report.json keeps its shape: every row is a pair.
    assert all(len(row) == 2 for row in panel["rows"])
    # One case reads well by its state while its process exit says that a gate failed: a hybrid result whose
    # drift gate exited 4. Only there does the report say so, in the message and on the row.
    gate_failed = (code, result, drift) == (4, "hybrid", "server_changed")
    assert ("drift gate failed" in panel["message"]) == gate_failed
    page = reporting.html_report(dict(sections=[panel], service="api", environment="test", deployment="build-5",
                                      generated="timestamp", max_age=1800))
    marked = "<tr class='alert'><th scope='row'>handshake drift</th><td>server_changed · drift gate failed</td></tr>"
    assert (marked in page) == gate_failed
    assert page.count("class='alert'") == int(state == "Classical") + int(gate_failed)
    assert f"<strong class='{reporting._tone(state)}'>{state}</strong>" in page


def refused_evidence(drift):
    return dict(evidence("classical", drift), result="refused", reason="client_certificate_required",
                alert="certificate_required")


@pytest.mark.parametrize(("child_code", "drift", "options", "expected"), [
    # A refused client is managed exit 3 whether or not the probe was told to fail on it.
    (4, "server_changed", ("--fail-on-drift",), ("refused", "error", 3, None)),
    (0, "none", ("--fail-on-drift",), ("refused", "error", 3, None)),
    (3, "server_changed", ("--fail-on-drift", "--require-hybrid"), ("refused", "error", 3, None)),
    (3, "none", ("--fail-on-drift", "--require-hybrid"), ("refused", "error", 3, None)),
    # A comparison that could not tell is missing evidence, which outranks the refusal.
    (2, "not_comparable", ("--fail-on-drift",), ("refused", "error", 2, "handshake_not_compared")),
    (2, "client_changed", ("--fail-on-drift",), ("refused", "error", 2, "handshake_not_compared")),
    (2, "incomplete", ("--fail-on-drift",), ("refused", "error", 2, "handshake_not_compared")),
    # Under --require-hybrid the probe exits 3 for the refusal and its comparison is not read, as for a
    # classical result. The finding stays in the evidence of the job.
    (3, "not_comparable", ("--fail-on-drift", "--require-hybrid"), ("refused", "error", 3, None)),
    (3, "client_changed", ("--fail-on-drift", "--require-hybrid"), ("refused", "error", 3, None)),
    (2, "not_comparable", ("--fail-on-drift", "--require-hybrid"), ("error", "error", 2, "check_failed")),
    # Without --require-hybrid the probe never exits 3, so that exit is not explained by anything.
    (3, "server_changed", ("--fail-on-drift",), ("error", "error", 2, "check_failed")),
    (4, "server_changed", ("--fail-on-drift", "--require-hybrid"), ("error", "error", 2, "check_failed")),
])
def test_managed_runner_keeps_a_refusal_beside_the_drift_exit(tmp_path, monkeypatch, child_code, drift, options,
                                                             expected):
    job = {"kind": "probe", "cwd": str(tmp_path), "retry": {}, "deadline": 5,
           "args": ["https://example.test", "--baseline-handshake", "saved.json", *options]}
    child = subprocess.CompletedProcess("probe", child_code, json.dumps(refused_evidence(drift)) + "\n", "")
    monkeypatch.setattr(jobs.subprocess, "run", Mock(return_value=child))
    report = jobs.execute("one", "a", job)
    assert (report["status"], report["level"], report["exit_code"], report.get("reason")) == expected


@pytest.mark.parametrize(("code", "drift", "state"), [
    (0, "server_changed", "Refused"),
    (3, "server_changed", "Refused"),
    (4, "server_changed", "Refused"),
    (3, "none", "Refused"),
    (3, "not_comparable", "Refused"),
    (4, "none", "Incomplete"),
    (1, "server_changed", "Incomplete"),
    # Exit 2 is a failed write or a comparison that could not tell. A refused panel does not explain it.
    (2, "server_changed", "Incomplete"),
    (2, "not_comparable", "Incomplete"),
])
def test_deployment_report_accepts_both_exits_of_a_refused_probe(tmp_path, code, drift, state):
    metrics.write_metrics(tmp_path / "probe.prom", "api", "test", reporting.CHECKS["probe"], {"refused": 1}, .2)
    (tmp_path / "probe.exit").write_text(str(code))
    (tmp_path / "probe.json").write_text(json.dumps(refused_evidence(drift)))
    panel = reporting.measure("probe", tmp_path, "api", "test", time.time() + CLOCK_SLACK, 1800, None)
    assert panel["state"] == state
    assert ("handshake drift", drift) in panel["rows"] and ("alert", "certificate_required") in panel["rows"]
    # The drift marker belongs to a panel that otherwise reads well. A refused one already alerts.
    assert "drift gate failed" not in panel["message"]


# ---- pqtls-check against a loopback TLS server ----------------------------------------------------------------

needs_groups = pytest.mark.skipif(
    not hasattr(ssl.SSLContext, "set_groups") or not hasattr(ssl.SSLSocket, "group"),
    reason="the loopback server needs TLS group selection")

HYBRID_FIRST = "X25519MLKEM768:X25519"
# Still agrees on the hybrid group with this probe, but now prefers a classical one.
CLASSICAL_FIRST = "X25519:X25519MLKEM768"
CLASSICAL_ONLY = "X25519"


class Endpoint:
    """One loopback address whose TLS configuration can differ from one probe run to the next."""

    def __init__(self, directory, python):
        self.directory, self.python = directory, python
        self.listener = socket.socket()
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen()
        self.listener.settimeout(8)
        self.port = self.listener.getsockname()[1]

    def during(self, groups, action):
        """Serve one TLS connection with these server groups while the action runs, and return its result."""
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = context.maximum_version = ssl.TLSVersion.TLSv1_3
        context.num_tickets = 0
        context.load_cert_chain(self.directory / "server.pem", self.directory / "key.pem")
        context.set_groups(groups)

        def serve_once():
            connection, _ = self.listener.accept()
            connection.settimeout(5)
            with connection, context.wrap_socket(connection, server_side=True) as tls:
                assert tls.recv(1) == b"", "a probe should send no HTTP bytes"

        with ThreadPoolExecutor(max_workers=1) as pool:
            served = pool.submit(serve_once)
            result = action()
            served.result(timeout=9)
        return result

    def probe(self, groups, *options, host="127.0.0.1", environment=None):
        command = [self.python, "-m", "pytest_pqtls.probe", f"https://{host}:{self.port}",
                   "--ca-file", str(self.directory / "ca.pem"), *map(str, options)]
        environment = dict(os.environ, PYTHONPATH=str(Path(pytest_pqtls.__file__).resolve().parents[1]),
                           **(environment or {}))
        run = self.during(groups, lambda: subprocess.run(
            command, capture_output=True, text=True, env=environment, timeout=10))
        return run.returncode, json.loads(run.stdout)


@pytest.fixture
def endpoint(tmp_path, pytestconfig):
    write_credentials(tmp_path)
    python = pytestconfig.getoption("--pqtls-python") or os.getenv("PQTLS_PYTHON") or sys.executable
    server = Endpoint(tmp_path, python)
    try:
        yield server
    finally:
        server.listener.close()


@needs_groups
def test_written_handshake_holds_what_the_probe_saw(endpoint, tmp_path):
    saved = tmp_path / "handshake.json"
    code, out = endpoint.probe(HYBRID_FIRST, "--write-handshake", saved)
    assert (code, out["result"], out["handshake_written"]) == (0, "hybrid", True)
    assert "handshake_drift" not in out
    record = json.loads(saved.read_text(encoding="ascii"))
    assert record["target"] == f"127.0.0.1:{endpoint.port}"
    assert record["server"]["group"] == "X25519MLKEM768"
    assert record["server"]["cipher"].startswith("TLS_")
    assert record["server"]["hello_retry"] is False
    # A TLS 1.3 ServerHello that agrees on a key share carries exactly these two extensions.
    assert sorted(record["server"]["hello_extensions"]) == [43, 51]
    assert record["server"]["encrypted_extensions"] == []
    # supported_groups, supported_versions and key_share are offered. No server_name goes to an IP address.
    assert {10, 43, 51} <= set(record["client"]["hello_extensions"])
    assert 0 not in record["client"]["hello_extensions"]
    assert re.fullmatch(r"[0-9a-f]{64}", record["client"]["hello_digest"])


@needs_groups
def test_unchanged_server_reports_no_drift(endpoint, tmp_path):
    saved = tmp_path / "handshake.json"
    endpoint.probe(HYBRID_FIRST, "--write-handshake", saved)
    for _ in range(3):
        code, out = endpoint.probe(HYBRID_FIRST, "--baseline-handshake", saved, "--fail-on-drift")
        assert code == 0
        assert out["handshake_drift"] == {
            "status": "none", "changed": [], "unattributed": [], "not_compared": [], "client_runtime": [],
            "baseline_recorded_at": json.loads(saved.read_text(encoding="ascii"))["recorded_at"]}


@needs_groups
def test_server_preference_change_is_drift_while_hybrid_stays_green(endpoint, tmp_path):
    saved = tmp_path / "handshake.json"
    endpoint.probe(HYBRID_FIRST, "--write-handshake", saved)
    report_only, out = endpoint.probe(CLASSICAL_FIRST, "--baseline-handshake", saved, "--require-hybrid")
    assert (report_only, out["result"]) == (0, "hybrid")
    assert out["handshake_drift"]["status"] == "server_changed"
    # The server now announces its own group preference (supported_groups) inside EncryptedExtensions.
    assert out["handshake_drift"]["changed"] == [
        {"field": "server.encrypted_extensions", "before": [], "after": [10]}]
    enforced, _ = endpoint.probe(CLASSICAL_FIRST, "--baseline-handshake", saved, "--require-hybrid",
                                 "--fail-on-drift")
    assert enforced == 4


@needs_groups
def test_hybrid_requirement_outranks_drift_in_the_exit_code(endpoint, tmp_path):
    saved = tmp_path / "handshake.json"
    endpoint.probe(HYBRID_FIRST, "--write-handshake", saved)
    code, out = endpoint.probe(CLASSICAL_ONLY, "--baseline-handshake", saved, "--require-hybrid", "--fail-on-drift")
    assert (code, out["result"]) == (1, "classical")
    assert out["handshake_drift"]["status"] == "server_changed"
    assert [change["field"] for change in out["handshake_drift"]["changed"]] == ["server.group", "server.hello_retry"]


@needs_groups
def test_rolling_comparison_reports_a_change_once(endpoint, tmp_path):
    saved = tmp_path / "handshake.json"
    endpoint.probe(HYBRID_FIRST, "--write-handshake", saved)
    statuses = []
    for _ in range(2):
        _, out = endpoint.probe(CLASSICAL_FIRST, "--baseline-handshake", saved, "--write-handshake", saved)
        statuses.append(out["handshake_drift"]["status"])
    assert statuses == ["server_changed", "none"]


@needs_groups
def test_probe_with_other_cipher_settings_is_not_blamed_on_the_server(endpoint, tmp_path):
    # The same probe build under another OpenSSL configuration offers fewer cipher suites, so the unchanged
    # server answers with another one. That is a change of the client.
    saved = tmp_path / "handshake.json"
    endpoint.probe(HYBRID_FIRST, "--write-handshake", saved)
    settings = tmp_path / "openssl.cnf"
    settings.write_text("openssl_conf = openssl_init\n[openssl_init]\nssl_conf = ssl_configuration\n"
                        "[ssl_configuration]\nsystem_default = tls_defaults\n"
                        "[tls_defaults]\nCiphersuites = TLS_AES_128_GCM_SHA256\n")
    code, out = endpoint.probe(HYBRID_FIRST, "--baseline-handshake", saved, "--fail-on-drift",
                               environment={"OPENSSL_CONF": str(settings)})
    assert out["result"] == "hybrid"
    assert out["handshake_drift"]["status"] == "client_changed"
    assert [change["field"] for change in out["handshake_drift"]["changed"]] == ["client.hello_digest"]
    assert out["handshake_drift"]["unattributed"] == [
        {"field": "server.cipher", "before": "TLS_AES_256_GCM_SHA384", "after": "TLS_AES_128_GCM_SHA256"}]
    assert code == 2


@needs_groups
def test_probe_change_that_hides_a_server_change_still_shows_it(endpoint, tmp_path):
    saved = tmp_path / "handshake.json"
    endpoint.probe(HYBRID_FIRST, "--write-handshake", saved)
    record = json.loads(saved.read_text(encoding="ascii"))
    record["client"]["offered_groups"] = "X25519"
    saved.write_text(json.dumps(record), encoding="ascii")
    code, out = endpoint.probe(CLASSICAL_FIRST, "--baseline-handshake", saved, "--write-handshake", saved,
                               "--fail-on-drift")
    assert code == 2
    assert out["handshake_drift"]["status"] == "client_changed"
    assert [change["field"] for change in out["handshake_drift"]["changed"]] == ["client.offered_groups"]
    assert out["handshake_drift"]["unattributed"] == [
        {"field": "server.encrypted_extensions", "before": [], "after": [10]}]


@needs_groups
def test_python_or_openssl_update_does_not_hide_a_server_change_in_a_rolling_comparison(endpoint, tmp_path):
    # The record was written before an OpenSSL update, and the server changed in the same interval. The
    # run after the update is the only one that compares the two servers: it has to say server_changed.
    saved = tmp_path / "handshake.json"
    endpoint.probe(HYBRID_FIRST, "--write-handshake", saved)
    record = json.loads(saved.read_text(encoding="ascii"))
    record["client"]["openssl"] = "OpenSSL 0.0.0"
    saved.write_text(json.dumps(record), encoding="ascii")
    rolling = ("--baseline-handshake", saved, "--write-handshake", saved, "--fail-on-drift")
    code, out = endpoint.probe(CLASSICAL_FIRST, *rolling)
    drift = out["handshake_drift"]
    assert (code, drift["status"], drift["unattributed"]) == (4, "server_changed", [])
    assert drift["changed"] == [{"field": "server.encrypted_extensions", "before": [], "after": [10]}]
    # The probe may run on another interpreter than this test, so its version is read from its new record.
    current = json.loads(saved.read_text(encoding="ascii"))["client"]["openssl"]
    assert drift["client_runtime"] == [{"field": "client.openssl", "before": "OpenSSL 0.0.0", "after": current}]
    code, out = endpoint.probe(CLASSICAL_FIRST, *rolling)
    assert (code, out["handshake_drift"]["status"], out["handshake_drift"]["client_runtime"]) == (0, "none", [])


@needs_groups
def test_runner_and_report_read_a_real_probe_run(endpoint, tmp_path, monkeypatch):
    # The runner and report tests above are fed a stand-in child and hand-built evidence. This is the real chain:
    # the runner starts the probe, the probe compares against a server that changed, the report reads its files.
    monkeypatch.setenv("PYTHONPATH", str(Path(pytest_pqtls.__file__).resolve().parents[1]))
    saved, evidence_folder = tmp_path / "handshake.json", tmp_path / "evidence"
    evidence_folder.mkdir()
    endpoint.probe(HYBRID_FIRST, "--write-handshake", saved)
    job = {"kind": "probe", "cwd": str(tmp_path), "retry": {}, "deadline": 10,
           "args": [f"https://127.0.0.1:{endpoint.port}", "--ca-file", str(tmp_path / "ca.pem"),
                    "--baseline-handshake", str(saved), "--fail-on-drift", "--service", "api",
                    "--environment", "test", "--metrics-file", str(evidence_folder / "probe.prom")]}
    managed = endpoint.during(CLASSICAL_FIRST, lambda: jobs.execute("one", "a", job))
    assert (managed["status"], managed["child_exit_code"], managed["exit_code"], managed["reason"]) == (
        "hybrid", 4, 1, "handshake_drift")
    (evidence_folder / "probe.exit").write_text(str(managed["child_exit_code"]))
    (evidence_folder / "probe.json").write_text(json.dumps(managed["evidence"]))
    panel = reporting.measure("probe", evidence_folder, "api", "test", time.time() + CLOCK_SLACK, 1800, None)
    assert panel["state"] == "Hybrid"
    assert ("handshake drift", "server_changed") in panel["rows"]
    assert "drift gate failed" in panel["message"]


@needs_groups
def test_hostname_target_sends_its_name_and_is_recorded_by_name(tmp_path, pytestconfig):
    import trustme

    authority = trustme.CA()
    leaf = authority.issue_cert("localhost")
    authority.cert_pem.write_to_path(tmp_path / "ca.pem")
    leaf.cert_chain_pems[0].write_to_path(tmp_path / "server.pem")
    leaf.private_key_pem.write_to_path(tmp_path / "key.pem")
    python = pytestconfig.getoption("--pqtls-python") or os.getenv("PQTLS_PYTHON") or sys.executable
    server = Endpoint(tmp_path, python)
    try:
        saved = tmp_path / "handshake.json"
        code, out = server.probe(HYBRID_FIRST, "--write-handshake", saved, host="localhost")
    finally:
        server.listener.close()
    assert (code, out["result"]) == (0, "hybrid")
    record = json.loads(saved.read_text(encoding="ascii"))
    assert record["target"] == f"localhost:{server.port}"
    # server_name is sent for a host name.
    assert 0 in record["client"]["hello_extensions"]
