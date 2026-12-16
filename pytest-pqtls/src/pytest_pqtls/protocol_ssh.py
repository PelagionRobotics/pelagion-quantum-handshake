"""Verify one synthetic/recorded SSH key exchange; never open a connection."""

import base64
import hashlib
import hmac

from .protocols import ProtocolIssue, load_configured_target, local_path, new_evidence, read_json, schema_v1


_FIELDS = ("kex", "host_key", "cipher_c2s", "cipher_s2c", "mac_c2s", "mac_s2c",
           "compression_c2s", "compression_s2c")
_PROFILE = dict(zip(_FIELDS, ("diffie-hellman-group14-sha256", "rsa-sha2-256", "aes128-ctr",
                             "aes128-ctr", "hmac-sha2-256", "hmac-sha2-256", "none", "none")))
_PAYLOAD_LIMIT = 4096
# RFC 3526 group 14; named by RFC 8268 for the SHA-256 exchange.
_GROUP14 = int("""
FFFFFFFF FFFFFFFF C90FDAA2 2168C234 C4C6628B 80DC1CD1
29024E08 8A67CC74 020BBEA6 3B139B22 514A0879 8E3404DD
EF9519B3 CD3A431B 302B0A6D F25F1437 4FE1356D 6D51C245
E485B576 625E7EC6 F44C42E9 A637ED6B 0BFF5CB6 F406B7ED
EE386BFB 5A899FA5 AE9F2411 7C4B1FE6 49286651 ECE45B3D
C2007CB8 A163BF05 98DA4836 1C55D39A 69163FA8 FD24CF5F
83655D23 DCA3AD96 1C62F356 208552BB 9ED52907 7096966D
670C354E 4ABC9804 F1746C08 CA18217C 32905E46 2E36CE3B
E39E772C 180E8603 9B2783A2 EC07A28F B5C55DF0 6F4C52C9
DE2BCBF6 95581718 3995497C EA956AE5 15D22618 98FA0510
15728E5A 8AACAA68 FFFFFFFF FFFFFFFF
""".replace(" ", "").replace("\n", ""), 16)
_SHA256_DIGEST_INFO = bytes.fromhex("3031300d060960864801650304020105000420")
# Labels for key exchange names, by exact name: SSH algorithm names are case-sensitive. The names are those
# of the IANA "Key Exchange Method Names" registry as read on 2026-12-08, and the "@" names OpenSSH lists.
_KEX_CLASSES = {
    "hybrid": (
        "mlkem768x25519-sha256", "mlkem768nistp256-sha256", "mlkem1024nistp384-sha384",
        "sntrup761x25519-sha512", "sntrup761x25519-sha512@openssh.com"),
    "post_quantum": ("mlkem512-sha256", "mlkem768-sha256", "mlkem1024-sha384"),
    "classical": (
        "curve25519-sha256", "curve25519-sha256@libssh.org", "curve448-sha512",
        "ecdh-sha2-nistp256", "ecdh-sha2-nistp384", "ecdh-sha2-nistp521", "ecmqv-sha2",
        "diffie-hellman-group1-sha1", "diffie-hellman-group14-sha1", "diffie-hellman-group14-sha256",
        "diffie-hellman-group15-sha512", "diffie-hellman-group16-sha512", "diffie-hellman-group17-sha512",
        "diffie-hellman-group18-sha512", "diffie-hellman-group-exchange-sha1",
        "diffie-hellman-group-exchange-sha256", "rsa1024-sha1", "rsa2048-sha256"),
}
_KEX_CLASS = {name: label for label, names in _KEX_CLASSES.items() for name in names}


def classify_kex(name):
    """Label one key exchange name. A name outside the table is unknown, whatever it resembles."""
    return _KEX_CLASS.get(name, "unknown")


def _base64(value, limit, reason="invalid_fixture"):
    if not isinstance(value, str) or len(value) > 4 * ((limit + 2) // 3):
        raise ProtocolIssue(reason)
    try:
        raw = base64.b64decode(value, validate=True)
    except ValueError as exc:
        raise ProtocolIssue(reason) from exc
    if len(raw) > limit:
        raise ProtocolIssue(reason)
    return raw


def _string(raw):
    return len(raw).to_bytes(4, "big") + raw


class _Reader:
    def __init__(self, data, reason="invalid_fixture"):
        self.data = data
        self.reason = reason

    def take(self, length):
        if length > len(self.data):
            raise ProtocolIssue(self.reason)
        value, self.data = self.data[:length], self.data[length:]
        return value

    def string(self):
        return self.take(int.from_bytes(self.take(4), "big"))

    def finish(self):
        if self.data:
            raise ProtocolIssue(self.reason)


def _positive_mpint(raw, limit, reason="invalid_fixture"):
    if (not raw or len(raw) > limit or raw[0] & 128
            or (raw[0] == 0 and (len(raw) < 2 or not raw[1] & 128))):
        raise ProtocolIssue(reason)
    return int.from_bytes(raw, "big")


def _dh_value(raw):
    if not 1 < _positive_mpint(raw, 257) < _GROUP14 - 1:
        raise ProtocolIssue("invalid_fixture")
    return raw


def _names(raw):
    if not raw:
        return []
    names = raw.split(b",")
    if len(names) > 32 or any(not 1 <= len(item) <= 64 or any(not 33 <= b <= 126 for b in item)
                              for item in names):
        raise ProtocolIssue("invalid_fixture")
    return [item.decode("ascii") for item in names]


def _kexinit(payload):
    reader = _Reader(payload)
    if reader.take(1) != b"\x14":
        raise ProtocolIssue("invalid_fixture")
    reader.take(16)  # cookie
    offers = {name: _names(reader.string()) for name in _FIELDS}
    for _ in range(2):  # language lists
        _names(reader.string())
    follows = reader.take(1)
    if follows not in (b"\0", b"\1") or reader.take(4) != b"\0" * 4:
        raise ProtocolIssue("invalid_fixture")
    reader.finish()
    return offers, follows == b"\1"


def _rsa_key(blob, reason):
    reader = _Reader(blob, reason)
    if reader.string() != b"ssh-rsa":
        raise ProtocolIssue(reason)
    exponent = _positive_mpint(reader.string(), 4, reason)
    modulus = _positive_mpint(reader.string(), 513, reason)
    reader.finish()
    if exponent != 65537 or not 2048 <= modulus.bit_length() <= 4096 or modulus % 2 == 0:
        raise ProtocolIssue(reason)
    return modulus


def _check_signature(modulus, blob, exchange_hash):
    reader = _Reader(blob, "invalid_signature")
    if reader.string() != b"rsa-sha2-256":
        raise ProtocolIssue("invalid_signature")
    signature = reader.string()
    reader.finish()
    width = (modulus.bit_length() + 7) // 8
    value = int.from_bytes(signature, "big")
    if not 1 <= len(signature) <= width or not 0 < value < modulus:
        raise ProtocolIssue("invalid_signature")
    # RFC 8332 / PKCS#1 v1.5: compare the entire encoded block, not a suffix.
    digest = _SHA256_DIGEST_INFO + hashlib.sha256(exchange_hash).digest()
    expected = b"\0\1" + b"\xff" * (width - len(digest) - 3) + b"\0" + digest
    if not hmac.compare_digest(pow(value, 65537, modulus).to_bytes(width, "big"), expected):
        raise ProtocolIssue("invalid_signature")


def _message(messages, expected=None):
    try:
        row = next(messages)
    except StopIteration:
        raise ProtocolIssue("truncated_exchange") from None
    if not isinstance(row, dict) or set(row) != {"from", "payload"} or row["from"] not in ("client", "server"):
        raise ProtocolIssue("invalid_fixture")
    if expected is not None and row["from"] != expected:
        raise ProtocolIssue("invalid_fixture")
    return row["from"], _base64(row["payload"], _PAYLOAD_LIMIT)


def _version(document, field):
    version = document.get(field)
    if version is None:
        raise ProtocolIssue("truncated_exchange")
    if (not isinstance(version, str) or not 9 <= len(version) <= 253
            or not version.startswith("SSH-2.0-") or version[8] == " "
            or any(not 32 <= ord(c) <= 126 for c in version)):
        raise ProtocolIssue("unsupported_ssh_version")
    if "-" in version[8:].split(" ", 1)[0]:
        raise ProtocolIssue("unsupported_ssh_version")
    return version.encode("ascii")


def _verify_recording(document, pin, modulus, evidence):
    if not schema_v1(document) or set(document) - {
            "schema_version", "client_version", "server_version", "messages", "shared_secret"}:
        raise ProtocolIssue("invalid_fixture")
    records = document.get("messages")
    if not isinstance(records, list):
        raise ProtocolIssue("invalid_fixture")
    messages = iter(records)
    kexinit = {}
    guessed = False
    for _ in range(2):
        side, raw = _message(messages)
        if side in kexinit:
            raise ProtocolIssue("invalid_fixture")
        evidence["offered"][side], follows = _kexinit(raw)
        evidence["kex"][side + "_offers_hybrid"] = any(
            classify_kex(name) == "hybrid" for name in evidence["offered"][side]["kex"])
        kexinit[side] = raw
        guessed |= follows

    client, server = evidence["offered"]["client"], evidence["offered"]["server"]
    selection = {name: next((item for item in client[name] if item in server[name]), None) for name in _FIELDS}
    evidence["selected"] = selection
    if selection["kex"] is not None:
        evidence["kex"]["selected_class"] = classify_kex(selection["kex"])
    if None in selection.values():
        raise ProtocolIssue("no_common_algorithm")
    if guessed or selection != _PROFILE:
        raise ProtocolIssue("unsupported_profile")
    if len(records) > 6:
        raise ProtocolIssue("invalid_fixture")

    vc, vs = _version(document, "client_version"), _version(document, "server_version")
    _, init = _message(messages, "client")
    reader = _Reader(init)
    if reader.take(1) != b"\x1e":
        raise ProtocolIssue("invalid_fixture")
    e = _dh_value(reader.string())
    reader.finish()

    _, reply = _message(messages, "server")
    reader = _Reader(reply)
    if reader.take(1) != b"\x1f":
        raise ProtocolIssue("invalid_fixture")
    host_key, f, signature = reader.string(), _dh_value(reader.string()), reader.string()
    reader.finish()
    if not hmac.compare_digest(host_key, pin):
        evidence["trust"]["status"] = "failed"
        raise ProtocolIssue("host_key_mismatch")
    if "shared_secret" not in document:
        raise ProtocolIssue("truncated_exchange")
    shared = _dh_value(_base64(document["shared_secret"], 257))
    # RFC 4253 section 8: the versions and the exact KEXINIT payloads are
    # SSH strings; e, f and K are canonical mpints (same length encoding).
    exchange_hash = hashlib.sha256(b"".join(map(_string, (
        vc, vs, kexinit["client"], kexinit["server"], host_key, e, f, shared,
    )))).digest()
    try:
        _check_signature(modulus, signature, exchange_hash)
    except ProtocolIssue:
        evidence["trust"]["status"] = "failed"
        raise
    evidence["trust"]["status"] = "verified"

    first, first_message = _message(messages)
    second, second_message = _message(messages)
    if first == second or first_message != b"\x15" or second_message != b"\x15":
        raise ProtocolIssue("invalid_fixture")
    evidence.update(completed=True, result="verified_recording", reason="verified_exchange")


def check_recording(name, config_path):
    evidence = new_evidence("ssh", name, observer="recorded_fixture", trust_mode="ssh_host_key_pin")
    # Each label stays null until the recording holds what it is read from.
    evidence["kex"] = {"selected_class": None, "client_offers_hybrid": None, "server_offers_hybrid": None}
    try:
        config_dir, root, target = load_configured_target(config_path, evidence)
        if target.get("mode") != "recorded":
            raise ProtocolIssue("unsupported_mode")
        if set(target) != {"protocol", "host", "port", "mode", "fixture", "host_key"}:
            raise ProtocolIssue("invalid_protocol_config")
        pin = _base64(target["host_key"], 1024, "invalid_host_key_pin")
        modulus = _rsa_key(pin, "invalid_host_key_pin")
        fingerprint = base64.b64encode(hashlib.sha256(pin).digest()).decode("ascii").rstrip("=")
        evidence["trust"]["reference"] = f"SHA256:{fingerprint}"
        root = local_path(config_dir, root, invalid="invalid_fixture_root")
        try:
            if not root.is_dir():
                raise OSError("not a directory")
        except OSError as exc:
            raise ProtocolIssue("invalid_fixture_root") from exc
        path = local_path(root, target["fixture"], invalid="invalid_fixture_path")
        document = read_json(path, missing="missing_fixture", invalid="invalid_fixture", too_large="fixture_too_large")
        _verify_recording(document, pin, modulus, evidence)
    except ProtocolIssue as exc:
        evidence["reason"] = str(exc)
    return evidence
