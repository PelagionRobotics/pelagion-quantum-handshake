"""Synthetic, independently encoded wire fields; no capture tool or real traffic."""

import hashlib
import ipaddress
import json
import struct
from types import SimpleNamespace

import pytest

from pytest_pqtls.discovery import pcap


_GROUP = {"id": 29, "name": "x25519"}
_HYBRID = {"id": 0x11ec, "name": "X25519MLKEM768"}


def _n(value, width=2):
    return value.to_bytes(width, "big")


def _vector(value, width=2):
    return _n(len(value), width) + value


def _extension(number, payload):
    return _n(number) + _vector(payload)


def _record(payload):
    return b"\x16\x03\x03" + _vector(payload)


def _share_bytes(group, size, fill):
    if group in (23, 24, 25) and size:
        return b"\x04" + fill * (size - 1)
    return fill * size


def _client(groups=(29, 0x11ec), shares=((29, 32),)):
    extensions = (
        _extension(43, b"\x02\x03\x04") +
        _extension(10, _vector(b"".join(_n(group) for group in groups))) +
        _extension(51, _vector(b"".join(_n(group) + _vector(_share_bytes(group, size, b"c"))
                                        for group, size in shares)))
    )
    body = b"\x03\x03" + b"c" * 32 + b"\x00\x00\x02\x13\x01\x01\x00" + _vector(extensions)
    return _record(b"\x01" + _vector(body, 3))


def _server(group=29, *, version=b"\x03\x04", retry=False, key_size=32):
    random = bytes.fromhex("cf21ad74e59a6111be1d8c021e65b891c2a211167abb8c5e079e09e2c8a8339c") if retry else b"s" * 32
    if group is None:
        selected_extension = _extension(44, _vector(b"c"))  # Cookie-only retry.
    else:
        share = _n(group) + (b"" if retry else _vector(_share_bytes(group, key_size, b"s")))
        selected_extension = _extension(51, share)
    extensions = _extension(43, version) + selected_extension
    body = b"\x03\x03" + random + b"\x00\x13\x01\x00" + _vector(extensions)
    return _record(b"\x02" + _vector(body, 3))


def _ssh(kex, identification=b"SSH-2.0-Synthetic"):
    names = (kex, b"ssh-ed25519", b"aes128-ctr", b"aes128-ctr", b"hmac-sha2-256", b"hmac-sha2-256",
             b"none", b"none", b"", b"")
    payload = b"\x14" + bytes(16) + b"".join(_vector(name, 4) for name in names) + bytes(5)
    padding = 8 - ((len(payload) + 5) % 8)
    if padding < 4:
        padding += 8
    return identification + b"\r\n" + _vector(_n(padding, 1) + payload + bytes(padding), 4)


def _frame(payload=b"", *, peer=False, family=4, seq=100, ack=0, port=49152, flags=0x18,
           ipv4_fragment=0, ipv6_next=6):
    src_port, dst_port = (443, port) if peer else (port, 443)
    tcp = struct.pack("!HHIIBBHHH", src_port, dst_port, seq, ack, 0x50, flags, 4096, 0, 0) + payload
    if family == 4:
        addresses = [ipaddress.ip_address(name).packed for name in ("192.0.2.10", "192.0.2.20")]
        ip = struct.pack("!BBHHHBBH", 0x45, 0, 20 + len(tcp), 0, ipv4_fragment, 64, 6, 0)
        ethertype = b"\x08\x00"
    else:
        addresses = [ipaddress.ip_address(name).packed for name in ("2001:db8::10", "2001:db8::20")]
        ip = struct.pack("!IHBB", 0x60000000, len(tcp), ipv6_next, 64)
        ethertype = b"\x86\xdd"
    if peer:
        addresses.reverse()
    return bytes(12) + ethertype + ip + b"".join(addresses) + tcp


def _header(order="<", *, nanos=False, linktype=1, snaplen=65535):
    magic = 0xa1b23c4d if nanos else 0xa1b2c3d4
    return struct.pack(order + "IHHIIII", magic, 2, 4, 0, 0, snaplen, linktype)


def _capture(*frames, order="<", nanos=False):
    return _header(order, nanos=nanos) + b"".join(
        struct.pack(order + "IIII", index, 0, len(frame), len(frame)) + frame
        for index, frame in enumerate(frames)
    )


def _run(path, capsys, data=None):
    if data is not None:
        path.write_bytes(data)
    code = pcap.main([str(path)])
    output = capsys.readouterr()
    assert output.err == ""
    return code, json.loads(output.out)


def _diagnosed(report, code):
    return any(item["code"] == code for item in report["diagnostics"])


def _selected():
    return {"direction": "b_to_a", "group": _GROUP}


@pytest.mark.parametrize("family", [4, 6])
@pytest.mark.parametrize(("order", "nanos"), [("<", False), (">", False), ("<", True), (">", True)])
def test_tls_hello_offers_and_final_selection(tmp_path, capsys, family, order, nanos):
    raw = _capture(_frame(_client(), family=family), _frame(_server(), family=family, peer=True),
                   order=order, nanos=nanos)
    code, report = _run(tmp_path / "synthetic.pcap", capsys, raw)
    assert (code, report["status"], report["records"]) == (0, "observed", 2)
    assert report["capture_sha256"] == hashlib.sha256(raw).hexdigest()
    flow, = report["flows"]
    expected_ip = "192.0.2.10" if family == 4 else "2001:db8::10"
    assert flow["endpoints"][0] == {"address": expected_ip, "port": 49152}
    assert flow["protocol"] == "tls"
    assert flow["offered"] == {"a_to_b": {"supported_groups": [_GROUP, _HYBRID], "key_share": [_GROUP]},
                               "b_to_a": None}
    assert flow["selected"] == _selected() and flow["completed"] is None


@pytest.mark.parametrize(("hello", "reason"), [
    (_server(group=0x11ec, key_size=1120), "inconsistent_tls_selection"),
    (_server(version=b"\x03\x03"), "unsupported_tls_version"),
    (_server(group=0x11ec, retry=True), "hello_retry_request"),
])
def test_tls_does_not_infer_selection_from_offers_or_retry(tmp_path, capsys, hello, reason):
    code, report = _run(tmp_path / "evidence.pcap", capsys, _capture(_frame(_client()), _frame(hello, peer=True)))
    flow, = report["flows"]
    assert (code, flow["status"], flow["reason"]) == (2, "unknown", reason)
    assert flow["offered"]["a_to_b"]["supported_groups"] == [_GROUP, _HYBRID]
    assert flow["selected"] is None and flow["completed"] is None
    if reason == "hello_retry_request":
        assert flow["hello_retry_request"] == {"direction": "b_to_a", "group": _HYBRID}


def test_cookie_only_retry_does_not_invent_a_group(tmp_path, capsys):
    raw = _capture(_frame(_client()), _frame(_server(group=None, retry=True), peer=True))
    code, report = _run(tmp_path / "retry.pcap", capsys, raw)
    flow, = report["flows"]
    assert (code, flow["reason"], flow["selected"]) == (2, "hello_retry_request", None)
    assert flow["hello_retry_request"] == {"direction": "b_to_a", "group": None}


def test_short_server_key_share_retains_client_offer(tmp_path, capsys):
    frames = _capture(_frame(_client()), _frame(_server(key_size=1), peer=True))
    code, report = _run(tmp_path / "short-share.pcap", capsys, frames)
    flow, = report["flows"]
    assert (code, flow["reason"], flow["selected"]) == (2, "invalid_tls_key_share", None)
    assert flow["offered"]["a_to_b"] == {"supported_groups": [_GROUP, _HYBRID], "key_share": [_GROUP]}


@pytest.mark.parametrize(("shares", "reason"), [
    (((29, 1),), "invalid_tls_key_share"),
    (((0x11ec, 1216), (29, 32)), "invalid_tls_key_share_order"),
])
def test_client_key_shares_require_correct_lengths_and_order(tmp_path, capsys, shares, reason):
    frames = _capture(_frame(_client(shares=shares)), _frame(_server(), peer=True))
    code, report = _run(tmp_path / "bad-client-shares.pcap", capsys, frames)
    flow, = report["flows"]
    assert (code, flow["reason"], flow["selected"]) == (2, reason, None)


@pytest.mark.parametrize(("group", "name", "client_size", "server_size"), [
    (23, "secp256r1", 65, 65), (24, "secp384r1", 97, 97), (25, "secp521r1", 133, 133),
    (29, "x25519", 32, 32), (30, "x448", 56, 56),
    (256, "ffdhe2048", 256, 256), (257, "ffdhe3072", 384, 384), (258, "ffdhe4096", 512, 512),
    (259, "ffdhe6144", 768, 768), (260, "ffdhe8192", 1024, 1024),
    (0x11ec, "X25519MLKEM768", 1216, 1120), (0xfe01, None, 4, 4),
])
def test_well_framed_tls_shares_remain_wire_observations(tmp_path, capsys, group, name, client_size, server_size):
    frames = _capture(_frame(_client(groups=(group,), shares=((group, client_size),))),
                      _frame(_server(group, key_size=server_size), peer=True))
    code, report = _run(tmp_path / "shares.pcap", capsys, frames)
    flow, = report["flows"]
    assert code == 0
    assert flow["selected"] == {"direction": "b_to_a", "group": {"id": group, "name": name}}
    assert flow["completed"] is None


def test_ssh_kexinit_lists_are_not_a_selection(tmp_path, capsys):
    first = _ssh(b"curve25519-sha256,diffie-hellman-group14-sha256")
    second = _ssh(b"curve25519-sha256")
    code, report = _run(tmp_path / "ssh.pcap", capsys, _capture(_frame(first), _frame(second, peer=True)))
    assert code == 0
    flow, = report["flows"]
    assert flow["protocol"] == "ssh"
    assert flow["offered"]["a_to_b"]["kex"] == ["curve25519-sha256", "diffie-hellman-group14-sha256"]
    assert flow["offered"]["b_to_a"]["kex"] == ["curve25519-sha256"]
    assert flow["offered"]["b_to_a"]["host_key"] == ["ssh-ed25519"]
    assert flow["selected"] is None and flow["completed"] is None


def test_ssh_rejects_hyphen_in_software_version_but_not_comments(tmp_path, capsys):
    bad = _ssh(b"diffie-hellman-group14-sha256", b"SSH-2.0-Bad-Version comment")
    good = _ssh(b"curve25519-sha256", b"SSH-2.0-GoodVersion dash-in-comments")
    code, report = _run(tmp_path / "ssh-id.pcap", capsys, _capture(_frame(bad), _frame(good, peer=True)))
    flow, = report["flows"]
    assert (code, flow["reason"], flow["selected"]) == (2, "invalid_ssh_identification", None)
    assert flow["offered"]["a_to_b"] is None
    assert flow["offered"]["b_to_a"]["kex"] == ["curve25519-sha256"]


def test_truncated_record_retains_independent_client_offer(tmp_path, capsys):
    raw = _capture(_frame(_client()), _frame(_server(), peer=True))[:-7]
    code, report = _run(tmp_path / "short.pcap", capsys, raw)
    assert code == 2 and _diagnosed(report, "short_record_data")
    flow, = report["flows"]
    assert flow["offered"]["a_to_b"]["key_share"] == [_GROUP]
    assert flow["selected"] is None


def test_truncated_ssh_frame_does_not_expose_partial_list(tmp_path, capsys):
    raw = _capture(_frame(_ssh(b"curve25519-sha256")),
                   _frame(_ssh(b"curve25519-sha256")[:-7], peer=True))
    code, report = _run(tmp_path / "short-ssh.pcap", capsys, raw)
    flow, = report["flows"]
    assert (code, flow["reason"]) == (2, "truncated_ssh_kexinit")
    assert flow["offered"]["a_to_b"]["kex"] == ["curve25519-sha256"]
    assert flow["offered"]["b_to_a"] is None


@pytest.mark.parametrize(("packet", "reason"), [
    (_frame(family=6, ipv6_next=60), "ipv6_extension"),
    (_frame(family=6, ipv6_next=44), "ipv6_fragment"),
    (_frame(ipv4_fragment=0x2000), "ipv4_fragment"),
    (_frame(family=6, ipv6_next=17), "unsupported_transport"),
])
def test_unsupported_datagrams_do_not_supply_evidence(tmp_path, capsys, packet, reason):
    code, report = _run(tmp_path / "packet.pcap", capsys, _capture(packet))
    assert code == 2 and not report["flows"] and _diagnosed(report, reason)


def test_sequential_tcp_and_tls_splits_repeat_flow_and_direction_ids(tmp_path, capsys):
    message = _client()[5:]
    split = _record(message[:18]) + _record(message[18:])
    seq = 2**32 - 3
    raw = _capture(_frame(split[:3], seq=seq), _frame(split[:3], seq=seq),
                   _frame(split[3:17], seq=0), _frame(split[17:], seq=14), _frame(_server(), peer=True))
    code, report = _run(tmp_path / "split.pcap", capsys, raw)
    assert code == 0 and report["flows"][0]["selected"] == _selected()
    assert _run(tmp_path / "copy.pcap", capsys, raw) == (code, report)
    flow = report["flows"][0]
    assert flow["direction_ids"] == {key: f"{flow['id']}/{key}" for key in ("a_to_b", "b_to_a")}


@pytest.mark.parametrize(("mode", "reason"), [
    ("gap", "tcp_discontinuity"), ("conflict", "tcp_overlap_conflict"),
])
def test_tcp_discontinuity_never_splices_hellos(tmp_path, capsys, mode, reason):
    server = _server()
    tail = _frame(server[10:], peer=True, seq=111) if mode == "gap" else _frame(b"\x17", peer=True, seq=100)
    raw = _capture(_frame(server[:10], peer=True), tail, _frame(_client()))
    code, report = _run(tmp_path / "gap.pcap", capsys, raw)
    flow, = report["flows"]
    assert (code, flow["reason"], flow["selected"]) == (2, reason, None)
    assert flow["offered"]["a_to_b"]["key_share"] == [_GROUP]


@pytest.mark.parametrize("kind", ["tls", "retry", "ssh"])
def test_conflicting_retransmission_suppresses_only_disputed_evidence(tmp_path, capsys, kind):
    if kind == "ssh":
        client = _ssh(b"diffie-hellman-group14-sha256")
        server = _ssh(b"curve25519-sha256")
    else:
        client = _client()
        server = _server(group=0x11ec, retry=True) if kind == "retry" else _server()
    peer = kind == "retry"
    disputed = server if peer else client
    offset = 36  # A byte inside the already complete identification/handshake record.
    change = bytes([disputed[offset] ^ 1])
    frames = [_frame(client), _frame(server, peer=True)]
    if kind == "tls":
        frames.append(_frame(b"tail", seq=100 + len(client) + 1))  # A gap before the conflicting overlap.
    frames.append(_frame(change, peer=peer, seq=100 + offset))
    code, report = _run(tmp_path / "conflict.pcap", capsys, _capture(*frames))
    flow, = report["flows"]
    assert code == 2 and _diagnosed(report, "tcp_overlap_conflict")
    assert flow["status"] == "unknown" and flow["selected"] is None
    assert flow["offered"]["b_to_a" if peer else "a_to_b"] is None
    if kind == "retry":
        assert flow["hello_retry_request"] is None and flow["offered"]["a_to_b"]["key_share"] == [_GROUP]
    elif kind == "ssh":
        assert flow["offered"]["b_to_a"]["kex"] == ["curve25519-sha256"]


def test_opening_syn_with_identical_data_is_one_occurrence(tmp_path, capsys):
    client = _client()
    opening = _frame(client, flags=2)
    reply = _frame(peer=True, seq=500, ack=101 + len(client), flags=0x12)
    raw = _capture(opening, reply, opening, _frame(_server(), peer=True, seq=501))
    code, report = _run(tmp_path / "syn-repeat.pcap", capsys, raw)
    flow, = report["flows"]
    assert (code, flow["occurrence"], flow["selected"]) == (0, 1, _selected())


def test_unrelated_syn_ack_after_opening_data_is_not_spliced(tmp_path, capsys):
    opening = _frame(_client(), flags=2)
    reply = _frame(peer=True, seq=500, ack=100, flags=0x12)
    raw = _capture(opening, reply, _frame(_server(), peer=True, seq=501))
    code, report = _run(tmp_path / "syn-ack-ambiguous.pcap", capsys, raw)
    flow, = report["flows"]
    assert (code, flow["occurrence"], flow["reason"], flow["selected"]) == (2, 1, "tcp_reuse", None)
    assert flow["offered"]["a_to_b"]["key_share"] == [_GROUP]


@pytest.mark.parametrize("family", [4, 6])
@pytest.mark.parametrize("ack", [101, 42], ids=["matches", "wrong"])
def test_syn_ack_must_match_a_bare_opening_syn(tmp_path, capsys, family, ack):
    raw = _capture(_frame(family=family, seq=100, flags=2),
                   _frame(family=family, peer=True, seq=500, ack=ack, flags=0x12),
                   _frame(_client(), family=family, seq=101),
                   _frame(_server(), family=family, peer=True, seq=501))
    code, report = _run(tmp_path / "bare-syn.pcap", capsys, raw)
    flow, = report["flows"]
    if ack == 101:
        assert (code, flow["status"], flow["selected"]) == (0, "observed", _selected())
    else:
        assert (code, flow["status"], flow["reason"], flow["selected"]) == (2, "unknown", "tcp_reuse", None)
        assert _diagnosed(report, "tcp_reuse")


@pytest.mark.parametrize("conflict", [True, False], ids=["different-content", "different-length"])
def test_ambiguous_opening_syn_does_not_splice_or_create_a_generation(tmp_path, capsys, conflict):
    client = _client()
    other = client[:-1] + bytes([client[-1] ^ 1]) if conflict else client + b"extra"
    raw = _capture(_frame(client, flags=2), _frame(other, flags=2), _frame(_server(), peer=True))
    code, report = _run(tmp_path / "syn-ambiguous.pcap", capsys, raw)
    flow, = report["flows"]
    reason = "tcp_overlap_conflict" if conflict else "tcp_reuse"
    assert (code, flow["occurrence"], flow["reason"], flow["selected"]) == (2, 1, reason, None)
    assert (flow["offered"]["a_to_b"] is None) is conflict


def test_new_syn_splits_reused_tuple_without_borrowing_old_offer(tmp_path, capsys):
    raw = _capture(_frame(_client(), flags=2), _frame(seq=9000, flags=2), _frame(_server(), peer=True))
    result = _run(tmp_path / "reuse.pcap", capsys, raw)
    code, report = result
    assert code == 2
    old, new = report["flows"]
    assert [old["occurrence"], new["occurrence"]] == [1, 2] and old["id"] != new["id"]
    assert old["reason"] == "tcp_reuse" and old["offered"]["a_to_b"]["key_share"] == [_GROUP]
    assert new["offered"]["a_to_b"] is None and old["selected"] is new["selected"] is None
    assert _run(tmp_path / "reuse-again.pcap", capsys, raw) == result


@pytest.mark.parametrize("late", ["absent", "exact", "conflict"])
def test_late_opening_syn_cannot_create_a_third_occurrence(tmp_path, capsys, late):
    client = _client()
    opening_a = _frame(client, seq=100, flags=2)
    opening_b = _frame(seq=9000, flags=2)
    frames = [opening_a, opening_b]
    if late == "exact":
        frames.append(opening_a)
    elif late == "conflict":
        frames.append(_frame(client[:-1] + bytes([client[-1] ^ 1]), seq=100, flags=2))
    frames.extend((_frame(peer=True, seq=500, ack=9001, flags=0x12),
                   _frame(_client(groups=(29,)), seq=9001),
                   _frame(_server(), peer=True, seq=501)))
    code, report = _run(tmp_path / "late-syn.pcap", capsys, _capture(*frames))
    old, new = report["flows"]
    assert code == 2 and (old["occurrence"], new["occurrence"]) == (1, 2)
    assert old["selected"] is None
    if late == "conflict":
        assert _diagnosed(report, "tcp_overlap_conflict") and old["offered"]["a_to_b"] is None
    else:
        assert old["offered"]["a_to_b"]["supported_groups"] == [_GROUP, _HYBRID]
    if late == "absent":
        assert new["selected"] == _selected() and new["offered"]["a_to_b"]["supported_groups"] == [_GROUP]
    else:
        assert (new["status"], new["reason"], new["selected"]) == ("unknown", "tcp_reuse", None)
        assert new["offered"]["a_to_b"] is None


@pytest.mark.parametrize(("limit", "size", "extra", "reason"), [
    ("_MAX_RECORDS", 2, _frame(), "record_limit"),
    ("_MAX_FLOWS", 1, _frame(port=49153), "flow_limit"),
    ("_MAX_DIRECTION", len(_client()), _frame(b"x", seq=100 + len(_client())), "direction_limit"),
    ("_MAX_REASSEMBLY", len(_client()), b"", "reassembly_limit"),
])
def test_capture_limits_do_not_publish_a_selection(tmp_path, capsys, monkeypatch, limit, size, extra, reason):
    monkeypatch.setattr(pcap, limit, size)
    frames = [_frame(_client()), _frame(_server(), peer=True)]
    if extra:
        frames.append(extra)
    code, report = _run(tmp_path / "limit.pcap", capsys, _capture(*frames))
    assert code == 2 and _diagnosed(report, reason)
    assert report["flows"][0]["offered"]["a_to_b"]["key_share"] == [_GROUP]
    assert all(flow["selected"] is None for flow in report["flows"])


def test_large_file_and_oversize_packet_rejected(tmp_path, capsys):
    path = tmp_path / "large.pcap"
    with path.open("wb") as stream:
        stream.seek(16 * 1024 * 1024)
        stream.write(b"\0")
    code, report = _run(path, capsys)
    assert code == 2 and _diagnosed(report, "file_limit")
    path.write_bytes(_header(snaplen=65536) + struct.pack("<IIII", 0, 0, 65536, 65536))
    code, report = _run(path, capsys)
    assert code == 2 and _diagnosed(report, "packet_limit")
    assert (pcap._MAX_FLOWS, pcap._MAX_DIRECTION, pcap._MAX_REASSEMBLY) == (256, 65536, 4 * 1024 * 1024)


def test_file_growth_is_rejected_before_extending_past_cap(tmp_path, capsys, monkeypatch):
    path = tmp_path / "growing.pcap"
    prefix = _header()
    path.write_bytes(prefix)
    original_fstat = pcap.os.fstat

    def grow_after_stat(fd):
        info = original_fstat(fd)
        with path.open("ab") as writer:
            writer.write(b"\0")
        return info

    class CappedBuffer(bytearray):
        def extend(self, chunk):
            assert len(self) + len(chunk) <= len(prefix)
            super().extend(chunk)

    with monkeypatch.context() as patch:
        patch.setattr(pcap, "_MAX_FILE", len(prefix))
        patch.setattr(pcap, "bytearray", CappedBuffer, raising=False)
        patch.setattr(pcap.os, "fstat", grow_after_stat)
        code, report = _run(path, capsys)
    assert code == 2 and _diagnosed(report, "file_limit")
    assert report["capture_sha256"] is None and not report["flows"]


@pytest.mark.parametrize(("data", "reason"), [
    (b"\x0a\x0d\x0d\x0a" + bytes(20), "unsupported_capture_format"),
    (_header(linktype=101), "unsupported_link_type"),
    (_header() + b"\0" * 5, "short_record_header"),
])
def test_unsupported_or_short_capture_returns_structured_error(tmp_path, capsys, data, reason):
    code, report = _run(tmp_path / "bad.pcap", capsys, data)
    assert code == 2 and _diagnosed(report, reason) and not report["flows"]


def test_nonregular_capture_is_rejected(tmp_path, capsys):
    code, report = _run(tmp_path, capsys)
    assert code == 2 and _diagnosed(report, "not_regular_file")


def test_diagnostics_aggregate_with_bounded_entry_count(tmp_path, capsys, monkeypatch):
    fragment = _frame(ipv4_fragment=0x2000)
    raw = _capture(fragment, fragment, _frame(family=6, ipv6_next=44), _frame(family=6, ipv6_next=60))
    monkeypatch.setattr(pcap, "_MAX_DIAGNOSTICS", 2)
    code, report = _run(tmp_path / "diagnostics.pcap", capsys, raw)
    assert code == 2 and report["diagnostics"] == [
        {"code": "ipv4_fragment", "count": 2}, {"code": "diagnostic_limit", "count": 3},
    ]


def test_symlink_capture_is_rejected(tmp_path, capsys):
    actual = tmp_path / "actual.pcap"
    actual.write_bytes(_header())
    alias = tmp_path / "alias.pcap"
    try:
        alias.symlink_to(actual)
    except OSError:
        pytest.skip("symlink creation unavailable")
    code, report = _run(alias, capsys)
    assert code == 2 and _diagnosed(report, "not_regular_file")


def test_file_permission_and_input_deadline_fail_closed(tmp_path, capsys, monkeypatch):
    path = tmp_path / "input.pcap"
    path.write_bytes(_capture(_frame(_client()), _frame(_server(), peer=True)))

    def deny(*args):
        raise PermissionError

    with monkeypatch.context() as patch:
        patch.setattr(pcap.os, "open", deny)
        code, report = _run(path, capsys)
    assert code == 2 and _diagnosed(report, "capture_unreadable")
    clock = iter((0.0, 6.0))
    monkeypatch.setattr(pcap, "time", SimpleNamespace(monotonic=lambda: next(clock)))
    code, report = _run(path, capsys)
    assert code == 2 and _diagnosed(report, "input_timeout") and not report["flows"]
