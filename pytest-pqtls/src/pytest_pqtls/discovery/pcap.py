"""Bounded offline TLS and SSH observations from one classic PCAP."""

import argparse
from collections import Counter
from dataclasses import dataclass, field
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import stat
import struct
import time


_MAX_FILE = 16 * 1024 * 1024
_MAX_PACKET = 65535
_MAX_RECORDS = 32768
_MAX_FLOWS = 256
_MAX_DIRECTION = 64 * 1024
_MAX_REASSEMBLY = 4 * 1024 * 1024
_MAX_DIAGNOSTICS = 32
_TIMEOUT = 5.0
_SEQ_MASK = (1 << 32) - 1
_MAGIC = {
    b"\xd4\xc3\xb2\xa1": ("<", 10**6), b"\xa1\xb2\xc3\xd4": (">", 10**6),
    b"\x4d\x3c\xb2\xa1": ("<", 10**9), b"\xa1\xb2\x3c\x4d": (">", 10**9),
}
_DIRECTIONS = ("a_to_b", "b_to_a")


class _Issue(ValueError):
    """A fixed reason; never echo bytes from an input capture."""


class _Diagnostics:
    def __init__(self):
        self.counts = Counter()
        self.omitted = 0

    def add(self, code):
        if code in self.counts or len(self.counts) < _MAX_DIAGNOSTICS - 1:
            self.counts[code] += 1
        else:
            self.omitted += 1

    def report(self):
        entries = [{"code": code, "count": count} for code, count in sorted(self.counts.items())]
        if self.omitted:
            entries.append({"code": "diagnostic_limit", "count": self.omitted})
        return entries


def _check_time(deadline, reason):
    if time.monotonic() >= deadline:
        raise _Issue(reason)


def _read_capture(path, deadline):
    try:
        if not stat.S_ISREG(path.lstat().st_mode):
            raise _Issue("not_regular_file")
        flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
        with os.fdopen(os.open(path, flags | getattr(os, "O_BINARY", 0)), "rb", buffering=0) as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode):
                raise _Issue("not_regular_file")
            if info.st_size > _MAX_FILE:
                raise _Issue("file_limit")
            data = bytearray()
            while True:
                _check_time(deadline, "input_timeout")
                allowance = _MAX_FILE - len(data)
                # At the cap, probe for EOF without adding the probe byte.
                block = stream.read(min(65536, allowance) or 1)
                if not block:
                    break
                if len(block) > allowance:
                    raise _Issue("file_limit")
                data.extend(block)
            _check_time(deadline, "input_timeout")
            return data
    except OSError as exc:
        raise _Issue("capture_unreadable") from exc


def _header(data):
    if len(data) < 24:
        raise _Issue("short_pcap_header")
    magic = _MAGIC.get(bytes(data[:4]))
    if magic is None:
        raise _Issue("unsupported_capture_format")
    endian, precision = magic
    major, minor, _, _, snaplen, linktype = struct.unpack_from(endian + "HHIIII", data, 4)
    if (major, minor) != (2, 4) or not snaplen:
        raise _Issue("unsupported_pcap_header")
    if linktype != 1:
        raise _Issue("unsupported_link_type")
    return struct.Struct(endian + "IIII"), precision, snaplen


def _tcp_packet(frame):
    if len(frame) < 14:
        raise _Issue("short_ethernet_frame")
    ethertype = int.from_bytes(frame[12:14], "big")
    ip = frame[14:]
    if ethertype == 0x0800:
        if len(ip) < 20:
            raise _Issue("short_ipv4_packet")
        start = (ip[0] & 15) * 4
        end = int.from_bytes(ip[2:4], "big")
        if ip[0] >> 4 != 4 or start < 20 or end < start:
            raise _Issue("invalid_ipv4_header")
        if end > len(ip):
            raise _Issue("short_ipv4_packet")
        if int.from_bytes(ip[6:8], "big") & 0x3fff:
            raise _Issue("ipv4_fragment")
        if ip[9] != 6:
            raise _Issue("unsupported_transport")
        source, destination = bytes(ip[12:16]), bytes(ip[16:20])
    elif ethertype == 0x86dd:
        if len(ip) < 40:
            raise _Issue("short_ipv6_packet")
        if ip[0] >> 4 != 6:
            raise _Issue("invalid_ipv6_header")
        start, end = 40, 40 + int.from_bytes(ip[4:6], "big")
        if end > len(ip):
            raise _Issue("short_ipv6_packet")
        if ip[6] == 44:
            raise _Issue("ipv6_fragment")
        if ip[6] in (0, 43, 50, 51, 60, 135, 139, 140, 253, 254):
            raise _Issue("ipv6_extension")
        if ip[6] != 6:
            raise _Issue("unsupported_transport")
        if end == start:
            raise _Issue("invalid_ipv6_header")
        source, destination = bytes(ip[8:24]), bytes(ip[24:40])
    else:
        raise _Issue("unsupported_ethertype")
    tcp = ip[start:end]
    if len(tcp) < 20:
        raise _Issue("short_tcp_header")
    offset = (tcp[12] >> 4) * 4
    if not 20 <= offset <= len(tcp):
        raise _Issue("invalid_tcp_header")
    src_port, dst_port, seq, ack = struct.unpack_from("!HHII", tcp)
    src, dst = (source, src_port), (destination, dst_port)
    if src == dst:
        raise _Issue("ambiguous_tcp_endpoints")
    pair, direction = ((src, dst), 0) if src < dst else ((dst, src), 1)
    return pair, direction, seq, ack, tcp[13], tcp[offset:]


@dataclass
class _Stream:
    start: int | None = None
    data: bytearray = field(default_factory=bytearray)
    ended: bool = False
    broken: bool = False
    disputed: bool = False

    def conflicts(self, seq, syn, payload):
        if self.start is None or not payload:
            return False
        # Also compare the overlap of a segment starting before the prefix.
        offset = (seq + syn - self.start) & _SEQ_MASK
        if offset >= 1 << 31:
            offset -= 1 << 32
        first, end = max(0, offset), min(len(self.data), offset + len(payload))
        return first < end and self.data[first:end] != payload[first - offset:end - offset]

    def append(self, seq, syn, payload, available):
        if self.ended and (syn or payload):
            raise _Issue("tcp_reuse")
        start = (seq + syn) & _SEQ_MASK
        if syn and self.start is not None and start != self.start:
            raise _Issue("tcp_reuse")
        if self.start is None and (payload or syn):
            self.start = start
        if not payload:
            return 0
        offset = (start - self.start) & _SEQ_MASK
        if offset > len(self.data):
            raise _Issue("tcp_discontinuity")
        overlap = min(len(payload), len(self.data) - offset)
        new = payload[overlap:]
        if len(self.data) + len(new) > _MAX_DIRECTION:
            raise _Issue("direction_limit")
        if len(new) > available:
            raise _Issue("reassembly_limit")
        self.data.extend(new)
        return len(new)


@dataclass
class _Flow:
    pair: tuple
    occurrence: int
    opening: tuple | None
    opening_size: int
    streams: tuple = field(default_factory=lambda: (_Stream(), _Stream()))
    issue: str | None = None
    reset: bool = False

    @property
    def ended(self):
        return self.reset or all(stream.ended for stream in self.streams)


class _Flows:
    def __init__(self, diagnostics):
        self.items = []
        self.current = {}
        self.openings = {}  # One entry per captured opener, bounded by _MAX_FLOWS.
        self.size = 0
        self.diagnostics = diagnostics

    def _break(self, flow, stream, code):
        stream.broken = True
        stream.disputed |= code == "tcp_overlap_conflict"
        if flow.issue is None or code == "tcp_reuse":
            flow.issue = code
        self.diagnostics.add(code)

    def add(self, pair, direction, seq, ack, flags, payload):
        flow = self.current.get(pair)
        syn = bool(flags & 2)
        opening = (direction, seq) if syn and not flags & 16 else None
        if opening is not None:
            prior = self.openings.get((pair, opening))
            if prior is not None:
                stream = prior.streams[direction]
                identical = len(payload) == prior.opening_size and stream.data[:len(payload)] == payload
                if prior is flow and identical:
                    return
                if not identical and stream.conflicts(seq, syn, payload):
                    self._break(prior, stream, "tcp_overlap_conflict")
                elif prior is flow:
                    self._break(flow, stream, "tcp_reuse")
                if prior is not flow:
                    # The old sequence cannot establish a fresh boundary or
                    # supply bytes to the current occurrence.
                    self._break(flow, flow.streams[direction], "tcp_reuse")
                return
        if flow is None or opening is not None:
            if len(self.items) >= _MAX_FLOWS:
                raise _Issue("flow_limit")
            if flow is not None and not flow.ended and flow.issue is None:
                flow.issue = "tcp_reuse"
                self.diagnostics.add(flow.issue)
            flow = _Flow(pair, 1 if flow is None else flow.occurrence + 1, opening, len(payload))
            self.items.append(flow)
            self.current[pair] = flow
            if opening is not None:
                self.openings[pair, opening] = flow
        stream = flow.streams[direction]
        # A later conflicting retransmission can invalidate the saved prefix
        # even if a gap or reassembly limit has already stopped appending.
        if not stream.disputed and stream.conflicts(seq, syn, payload):
            self._break(flow, stream, "tcp_overlap_conflict")
            return
        if flow.issue == "tcp_reuse" or stream.broken:
            return
        try:
            if (flow.ended and (syn or payload)) or (flags & 4 and payload):
                raise _Issue("tcp_reuse")
            if syn and opening is None:
                # Even a bare SYN establishes the expected acknowledgment.
                if flow.opening is not None:
                    opener, opening_seq = flow.opening
                    after_syn = (opening_seq + 1) & _SEQ_MASK
                    if direction == opener or ack not in (after_syn, (after_syn + flow.opening_size) & _SEQ_MASK):
                        raise _Issue("tcp_reuse")
                if (flow.opening is None or stream.start is not None) and any(item.data for item in flow.streams):
                    raise _Issue("tcp_reuse")
            self.size += stream.append(seq, syn, payload, _MAX_REASSEMBLY - self.size)
        except _Issue as exc:
            self._break(flow, stream, str(exc))
            return
        stream.ended |= bool(flags & 1)
        flow.reset |= bool(flags & 4)


# IANA name, ClientHello key_exchange length, ServerHello key_exchange length.
# RFC 8446 section 4.2.8 and draft-ietf-tls-ecdhe-mlkem-03, section 4.
_GROUPS = {
    23: ("secp256r1", 65, 65), 24: ("secp384r1", 97, 97), 25: ("secp521r1", 133, 133),
    29: ("x25519", 32, 32), 30: ("x448", 56, 56),
    256: ("ffdhe2048", 256, 256), 257: ("ffdhe3072", 384, 384), 258: ("ffdhe4096", 512, 512),
    259: ("ffdhe6144", 768, 768), 260: ("ffdhe8192", 1024, 1024),
    0x11ec: ("X25519MLKEM768", 1216, 1120),
}
_HRR_RANDOM = bytes.fromhex("cf21ad74e59a6111be1d8c021e65b891c2a211167abb8c5e079e09e2c8a8339c")
_SSH_LISTS = ("kex", "host_key", "cipher_c2s", "cipher_s2c", "mac_c2s", "mac_s2c",
              "compression_c2s", "compression_s2c", "language_c2s", "language_s2c")


class _Cursor:
    def __init__(self, data, reason):
        self.data = memoryview(data)
        self.reason = reason

    def take(self, length):
        if length > len(self.data):
            raise _Issue(self.reason)
        out, self.data = self.data[:length], self.data[length:]
        return out

    def integer(self, size):
        return int.from_bytes(self.take(size), "big")

    def vector(self, size):
        return self.take(self.integer(size))

    def finish(self):
        if self.data:
            raise _Issue(self.reason)


def _named_group(group):
    info = _GROUPS.get(group)
    return {"id": group, "name": info[0] if info else None}


def _read_share(reader, group, *, server=False):
    share = reader.vector(2)
    info = _GROUPS.get(group)
    if not share or (info is not None and len(share) != info[2 if server else 1]):
        raise _Issue("invalid_tls_key_share")
    if group in (23, 24, 25) and share[0] != 4:  # Uncompressed NIST curve point encoding.
        raise _Issue("invalid_tls_key_share")


def _first_tls_handshake(data):
    records = _Cursor(data, "truncated_tls_hello")
    handshake = bytearray()
    while True:
        record = records.take(5)
        length = int.from_bytes(record[3:5], "big")
        if record[0] != 22 or not 0x0301 <= int.from_bytes(record[1:3], "big") <= 0x0303 or not 1 <= length <= 16384:
            raise _Issue("unsupported_tls_record")
        handshake.extend(records.take(length))
        if len(handshake) >= 4:
            if handshake[0] not in (1, 2):
                raise _Issue("unsupported_tls_handshake")
            end = 4 + int.from_bytes(handshake[1:4], "big")
            if end > _MAX_DIRECTION:
                raise _Issue("tls_hello_limit")
            if len(handshake) >= end:
                return handshake[0], handshake[4:end]


def _tls_extensions(reader):
    values = {}
    extensions = _Cursor(reader.vector(2), reader.reason)
    while extensions.data:
        number = extensions.integer(2)
        if number in values or len(values) >= 128:
            raise _Issue(reader.reason)
        values[number] = extensions.vector(2)
    return values


def _tls_numbers(raw, width, reason):
    reader = _Cursor(raw, reason)
    vector = reader.vector(width)
    reader.finish()
    if not vector or len(vector) % 2 or len(vector) > 256:
        raise _Issue(reason)
    return tuple(value for value, in struct.iter_unpack("!H", vector))


def _tls_client(reader, session):
    reason = reader.reason
    # Cipher suites have the same encoded shape as the supported_groups list.
    suites = reader.vector(2)
    if not suites or len(suites) % 2 or len(suites) > 256 or reader.vector(1) != b"\0":
        raise _Issue(reason)
    extensions = _tls_extensions(reader)
    reader.finish()
    versions = _tls_numbers(extensions[43], 1, reason) if 43 in extensions else ()
    groups = _tls_numbers(extensions[10], 2, reason) if 10 in extensions else ()
    shares = []
    if 51 in extensions:
        values = _Cursor(extensions[51], reason)
        entries = _Cursor(values.vector(2), reason)
        values.finish()
        while entries.data:
            number = entries.integer(2)
            if len(shares) >= 128 or number in shares:
                raise _Issue(reason)
            _read_share(entries, number)
            shares.append(number)
        supported = iter(groups)
        if not all(number in supported for number in shares):
            raise _Issue("invalid_tls_key_share_order")
    return {
        "kind": "client", "session": session, "versions": versions, "groups": groups,
        "shares": shares, "suites": tuple(value for value, in struct.iter_unpack("!H", suites)),
        "offer": {"supported_groups": [_named_group(group) for group in groups] if 10 in extensions else None,
                  "key_share": [_named_group(group) for group in shares] if 51 in extensions else None},
    }


def _tls_hello(data):
    kind, body = _first_tls_handshake(data)
    reader = _Cursor(body, "invalid_tls_hello")
    if reader.integer(2) != 0x0303:
        raise _Issue("unsupported_tls_version")
    random = reader.take(32)
    session = reader.vector(1)
    if len(session) > 32:
        raise _Issue(reader.reason)
    if kind == 1:
        return _tls_client(reader, session)
    suite = reader.integer(2)
    if reader.integer(1):
        raise _Issue(reader.reason)
    extensions = _tls_extensions(reader)
    reader.finish()
    if extensions.get(43) != b"\x03\x04":
        raise _Issue("unsupported_tls_version")
    retry = random == _HRR_RANDOM
    if 51 not in extensions:
        if retry:
            return {"kind": "retry", "session": session, "suite": suite, "group": None}
        raise _Issue("missing_server_key_share")
    share = _Cursor(extensions[51], reader.reason)
    group = share.integer(2)
    if not retry:
        _read_share(share, group, server=True)
    share.finish()
    return {"kind": "retry" if retry else "server", "session": session, "suite": suite, "group": group}


def _ssh_offer(data):
    end = data.find(b"\r\n", 0, 255)
    if end == -1:
        raise _Issue("truncated_ssh_identification" if len(data) < 255 else "invalid_ssh_identification")
    version = data[:end]
    software = version[8:].split(b" ", 1)[0]
    if (not version.startswith(b"SSH-2.0-") or not software or b"-" in software
            or any(not 32 <= value <= 126 for value in version)):
        raise _Issue("invalid_ssh_identification")
    framing = _Cursor(memoryview(data)[end + 2:], "truncated_ssh_kexinit")
    size = framing.integer(4)
    if not 6 <= size <= _MAX_DIRECTION or (size + 4) % 8:
        raise _Issue("invalid_ssh_frame")
    frame = framing.take(size)
    padding = frame[0]
    if padding < 4 or padding >= size - 1:
        raise _Issue("invalid_ssh_frame")
    packet = _Cursor(frame[1:-padding], "invalid_ssh_kexinit")
    if packet.integer(1) != 20:
        raise _Issue("unsupported_ssh_message")
    packet.take(16)
    lists = {}
    for field_name in _SSH_LISTS:
        raw = bytes(packet.vector(4))
        names = raw.split(b",", 64) if raw else []
        if len(names) > 64 or any(not 1 <= len(name) <= 64 or any(not 33 <= c <= 126 for c in name)
                                  for name in names):
            raise _Issue(packet.reason)
        lists[field_name] = [name.decode("ascii") for name in names]
    if packet.integer(1) not in (0, 1) or packet.integer(4):
        raise _Issue(packet.reason)
    packet.finish()
    return lists


def _prefix(data):
    if data.startswith(b"SSH-") or (data and b"SSH-".startswith(data)):
        return "ssh"
    if data.startswith(b"\x16"):
        return "tls"
    return None


def _tls_evidence(flow, entry):
    hellos = {}
    issue = None
    for direction, stream in zip(_DIRECTIONS, flow.streams):
        if stream.disputed:
            continue
        try:
            hello = _tls_hello(stream.data)
        except _Issue as exc:
            issue = issue or str(exc)
            continue
        if hello["kind"] == "client":
            entry["offered"][direction] = hello["offer"]
        if hello["kind"] == "retry":
            group = hello["group"]
            entry["hello_retry_request"] = {"direction": direction,
                                            "group": None if group is None else _named_group(group)}
        if hello["kind"] in hellos:
            issue = issue or "inconsistent_tls_hellos"
        hellos[hello["kind"]] = (direction, hello)
    if issue is not None:
        return issue
    if "retry" in hellos:
        return "hello_retry_request"
    if set(hellos) != {"client", "server"}:
        return "inconsistent_tls_hellos"
    _, client = hellos["client"]
    direction, server = hellos["server"]
    group = server["group"]
    if (0x0304 not in client["versions"] or group not in client["shares"]
            or ((group & 0x0f0f) == 0x0a0a and group >> 8 == (group & 255))
            or server["suite"] not in client["suites"] or not 0x1301 <= server["suite"] <= 0x1305
            or client["session"] != server["session"]):
        return "inconsistent_tls_selection"
    entry["selected"] = {"direction": direction, "group": _named_group(group)}
    return None


def _flow_evidence(flow, digest, capture_issue):
    endpoints = [{"address": str(ipaddress.ip_address(address)), "port": port} for address, port in flow.pair]
    key = json.dumps([digest, endpoints, flow.occurrence], sort_keys=True, separators=(",", ":"))
    identity = hashlib.sha256(key.encode("ascii")).hexdigest()
    entry = {
        "id": identity, "occurrence": flow.occurrence, "endpoints": endpoints,
        "direction_ids": {direction: f"{identity}/{direction}" for direction in _DIRECTIONS},
        "protocol": None, "offered": dict.fromkeys(_DIRECTIONS),
        "selected": None, "hello_retry_request": None, "completed": None,
    }
    candidates = {_prefix(stream.data) for stream in flow.streams if not stream.disputed} - {None}
    if len(candidates) != 1:
        issue = "mixed_protocol_prefix" if candidates else "unrecognized_tcp_prefix"
    else:
        entry["protocol"] = candidates.pop()
        if entry["protocol"] == "tls":
            issue = _tls_evidence(flow, entry)
        else:
            issue = None
            for direction, stream in zip(_DIRECTIONS, flow.streams):
                if stream.disputed:
                    continue
                try:
                    entry["offered"][direction] = _ssh_offer(stream.data)
                except _Issue as exc:
                    issue = issue or str(exc)
    reason = flow.issue or capture_issue or issue
    if reason is not None:
        entry["selected"] = None
    entry.update(status="unknown" if reason else "observed", reason=reason)
    return entry


def _report():
    return {"schema_version": 1, "evidence_kind": "offline_flow", "capture_sha256": None,
            "status": "error", "records": 0, "flows": [], "diagnostics": []}


def _analyze(data, deadline):
    report = _report()
    diagnostics = _Diagnostics()
    digest = hashlib.sha256(data).hexdigest()
    report["capture_sha256"] = digest
    try:
        header, precision, snaplen = _header(data)
    except _Issue as exc:
        diagnostics.add(str(exc))
        report["diagnostics"] = diagnostics.report()
        return report

    flows = _Flows(diagnostics)
    offset = 24
    capture_issue = None
    while offset < len(data):
        if time.monotonic() >= deadline:
            capture_issue = "analysis_timeout"
            diagnostics.add(capture_issue)
            break
        if report["records"] >= _MAX_RECORDS:
            capture_issue = "record_limit"
            diagnostics.add(capture_issue)
            break
        if len(data) - offset < header.size:
            capture_issue = "short_record_header"
            diagnostics.add(capture_issue)
            break
        _, fractional, captured, original = header.unpack_from(data, offset)
        offset += header.size
        if captured > _MAX_PACKET or captured > snaplen or captured > original:
            capture_issue = "packet_limit" if captured > _MAX_PACKET else "invalid_record_length"
            diagnostics.add(capture_issue)
            break
        if captured > len(data) - offset:
            capture_issue = "short_record_data"
            diagnostics.add(capture_issue)
            break
        report["records"] += 1
        frame = memoryview(data)[offset:offset + captured]
        offset += captured
        try:
            if fractional >= precision:
                raise _Issue("invalid_record_timestamp")
            if captured < original:
                raise _Issue("capture_truncated_packet")
            flows.add(*_tcp_packet(frame))
        except _Issue as exc:
            reason = str(exc)
            capture_issue = capture_issue or reason
            diagnostics.add(reason)
            if reason == "flow_limit":
                break

    if not flows.items:
        diagnostics.add("no_flows")
    for flow in flows.items:
        if time.monotonic() >= deadline:
            capture_issue = "analysis_timeout"
            diagnostics.add(capture_issue)
            break
        entry = _flow_evidence(flow, digest, capture_issue)
        if entry["reason"] and entry["reason"] not in (flow.issue, capture_issue):
            diagnostics.add(entry["reason"])
        report["flows"].append(entry)
    if time.monotonic() >= deadline and capture_issue != "analysis_timeout":
        capture_issue = "analysis_timeout"
        diagnostics.add(capture_issue)
    if capture_issue == "analysis_timeout":
        for entry in report["flows"]:
            entry.update(selected=None, status="unknown", reason=entry["reason"] or capture_issue)
    report["diagnostics"] = diagnostics.report()
    report["status"] = "incomplete" if report["diagnostics"] else "observed"
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="One local classic PCAP file")
    args = parser.parse_args(argv)
    deadline = time.monotonic() + _TIMEOUT
    try:
        report = _analyze(_read_capture(args.capture, deadline), deadline)
    except _Issue as exc:
        report = _report()
        report["diagnostics"] = [{"code": str(exc), "count": 1}]
    print(json.dumps(report, indent=2))
    return 0 if report["status"] == "observed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
