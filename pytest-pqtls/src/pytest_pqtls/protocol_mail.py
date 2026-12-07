"""Verify an explicit mail TLS upgrade against an owned loopback fixture."""

import re
import time

from .protocols import ProtocolIssue, check_loopback_upgrade, loopback_evidence, remaining


_MAX_LINE = 1024  # Includes CRLF.
_MAX_LINES = 64
_MAX_BYTES = 16 * 1024
_SMTP_LABEL = re.compile(rb"[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?")
_SMTP_KEYWORD = re.compile(rb"[A-Z0-9][A-Z0-9-]*")
_POP_TAG = re.compile(rb"[A-Z0-9_-]+")
# RFC 9051 atom-specials other than SP and CTL, handled by the reader/tokenizer.
_IMAP_ATOM_SPECIALS = b"(){%*]"


class _Dialogue:
    def __init__(self, sock, deadline):
        self.sock = sock
        self.deadline = deadline
        self.lines = 0
        self.bytes = 0

    def send(self, command):
        self.sock.settimeout(remaining(self.deadline, clock=time.monotonic))
        self.sock.sendall(command + b"\r\n")

    def line(self):
        if self.lines >= _MAX_LINES:
            raise ProtocolIssue("dialogue_limit")
        self.lines += 1
        line = bytearray()
        # Do not buffer even one byte past the plaintext reply that selects TLS.
        while len(line) < _MAX_LINE and self.bytes < _MAX_BYTES:
            self.sock.settimeout(remaining(self.deadline, clock=time.monotonic))
            byte = self.sock.recv(1)
            if not byte:
                raise ProtocolIssue("truncated_dialogue")
            self.bytes += 1
            line += byte
            if byte == b"\n":
                if not line.endswith(b"\r\n") or any(not 32 <= c <= 126 for c in line[:-2]):
                    raise ProtocolIssue("malformed_dialogue")
                return bytes(line[:-2])
        raise ProtocolIssue("dialogue_limit")


def _advertised(evidence, command):
    evidence["offered"]["server"] = [command]


def _require_offer(evidence):
    if evidence["offered"]["server"] is None:
        evidence["offered"]["server"] = []
        raise ProtocolIssue("upgrade_not_offered")


def _capability_words(text):
    # These listings use SP, not general whitespace, between nonempty tokens.
    words = text.upper().split(b" ")
    if not all(words):
        raise ProtocolIssue("malformed_dialogue")
    return words


def _smtp_reply(io, capabilities=None):
    code = None
    while True:
        line = io.line()
        current, separator = line[:3], line[3:4]
        if (len(current) != 3 or not current.isdigit() or current[:1] not in (b"2", b"3", b"4", b"5")
                or separator not in (b"", b" ", b"-") or (code is not None and current != code)):
            raise ProtocolIssue("malformed_dialogue")
        if capabilities is not None and current == b"250":
            if code is None:
                # The first EHLO line gives a domain and optional greeting, not an extension.
                domain, space, greeting = line[4:].upper().partition(b" ")
                if len(domain) > 255 or not all(_SMTP_LABEL.fullmatch(label) for label in domain.split(b".")):
                    raise ProtocolIssue("malformed_dialogue")
                if space and not greeting:
                    raise ProtocolIssue("malformed_dialogue")
            else:
                keyword, *params = _capability_words(line[4:])
                if not _SMTP_KEYWORD.fullmatch(keyword):
                    raise ProtocolIssue("malformed_dialogue")
                if keyword == b"STARTTLS":
                    if params:
                        raise ProtocolIssue("malformed_dialogue")
                    _advertised(capabilities, "STARTTLS")
        code = current
        if separator != b"-":
            return code


def _expect_smtp(code, expected, refusal):
    if code != expected:
        raise ProtocolIssue(refusal if code[:1] in (b"4", b"5") else "malformed_dialogue")


def _smtp(io, evidence):
    _expect_smtp(_smtp_reply(io), b"220", "greeting_refused")
    io.send(b"EHLO fixture.example.test")
    _expect_smtp(_smtp_reply(io, evidence), b"250", "capability_refused")
    _require_offer(evidence)
    io.send(b"STARTTLS")
    _expect_smtp(_smtp_reply(io), b"220", "upgrade_refused")


def _imap_completion(io, tag, refusal, capabilities=None):
    saw_list = False
    while True:
        prefix, _, tail = io.line().partition(b" ")
        atom, _, text = tail.partition(b" ")
        atom = atom.upper()
        if prefix == b"*" and capabilities is not None and atom == b"CAPABILITY":
            # One RFC 9051 listing for this bounded dialogue; never merge lists.
            if saw_list:
                raise ProtocolIssue("malformed_dialogue")
            words = _capability_words(text)
            if any(char in word for word in words for char in _IMAP_ATOM_SPECIALS):
                raise ProtocolIssue("malformed_dialogue")
            if b"IMAP4REV2" not in words:
                raise ProtocolIssue("malformed_dialogue")
            saw_list = True
            if b"STARTTLS" in words:
                _advertised(capabilities, "STARTTLS")
        elif (capabilities is not None and atom in (b"OK", b"NO", b"BAD") and text.startswith(b"[")
              and text[1:].split(b"]", 1)[0].partition(b" ")[0].upper() == b"CAPABILITY"):
            # A status response code cannot replace or supplement the listing.
            raise ProtocolIssue("malformed_dialogue")
        elif prefix == b"*" and atom in (b"OK", b"NO", b"BAD"):
            continue  # Unsolicited status is not a command completion.
        elif prefix == b"*" and atom == b"BYE":
            raise ProtocolIssue("peer_closed")
        elif prefix != tag or atom not in (b"OK", b"NO", b"BAD"):
            raise ProtocolIssue("malformed_dialogue")
        elif atom != b"OK":
            raise ProtocolIssue(refusal)
        else:
            if capabilities is not None and not saw_list:
                raise ProtocolIssue("malformed_dialogue")
            return


def _imap(io, evidence):
    greeting = io.line().upper().split(b" ", 2)
    if greeting[:2] in ([b"*", b"BYE"], [b"*", b"PREAUTH"]):
        raise ProtocolIssue("greeting_refused")
    if greeting[:2] != [b"*", b"OK"]:
        raise ProtocolIssue("malformed_dialogue")
    io.send(b"A001 CAPABILITY")
    _imap_completion(io, b"A001", "capability_refused", evidence)
    _require_offer(evidence)
    io.send(b"A002 STARTTLS")
    _imap_completion(io, b"A002", "upgrade_refused")


def _pop_status(io, refusal):
    status = io.line().partition(b" ")[0]
    if status != b"+OK":
        raise ProtocolIssue(refusal if status == b"-ERR" else "malformed_dialogue")


def _pop3(io, evidence):
    _pop_status(io, "greeting_refused")
    io.send(b"CAPA")
    _pop_status(io, "capability_refused")
    while (line := io.line()) != b".":
        tag, *params = _capability_words(line)
        if not _POP_TAG.fullmatch(tag):
            raise ProtocolIssue("malformed_dialogue")
        if tag == b"STLS":
            if params:
                raise ProtocolIssue("malformed_dialogue")
            _advertised(evidence, "STLS")
    _require_offer(evidence)
    io.send(b"STLS")
    _pop_status(io, "upgrade_refused")


_ADAPTERS = {"smtp": (_smtp, "STARTTLS"), "imap": (_imap, "STARTTLS"), "pop3": (_pop3, "STLS")}


def check_mail(protocol, name, config_path, *, groups):
    upgrade, command = _ADAPTERS[protocol]

    def select_upgrade(raw, deadline, evidence):
        upgrade(_Dialogue(raw, deadline), evidence)
        return command

    return check_loopback_upgrade(config_path, loopback_evidence(protocol, name),
                                  groups=groups, select_upgrade=select_upgrade)
