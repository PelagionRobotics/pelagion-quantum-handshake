"""Project-authored synthetic SSH evidence; no live peer or private credentials."""

import base64
import hashlib
import json
import struct

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
import pytest

from pytest_pqtls import probe, protocol_ssh


_KEX = b"diffie-hellman-group14-sha256"
_OTHER = b"curve25519-sha256"
# Public mathematical primes from RFC 2409 group 2 and RFC 5114 group 22.
# Using publicly known factors makes the derived key TEST ONLY.
_P = int(
    "FFFFFFFFFFFFFFFFC90FDAA22168C234C4C6628B80DC1CD1"
    "29024E088A67CC74020BBEA63B139B22514A08798E3404DD"
    "EF9519B3CD3A431B302B0A6DF25F14374FE1356D6D51C245"
    "E485B576625E7EC6F44C42E9A637ED6B0BFF5CB6F406B7ED"
    "EE386BFB5A899FA5AE9F24117C4B1FE649286651ECE65381"
    "FFFFFFFFFFFFFFFF", 16,
)
_Q = int(
    "B10B8F96A080E01DDE92DE5EAE5D54EC52C99FBCFB06A3C6"
    "9A6A9DCA52D23B616073E28675A23D189838EF1E2EE652C0"
    "13ECB4AEA906112324975C3CD49B83BFACCBDD7D90C4BD70"
    "98488E9C219A73724EFFD6FAE5644738FAA31A4FF55BCCC0"
    "A151AF5F0DC8B4BD45BF37DF365C1A65E68CFDA76D4DA708"
    "DF1FB2BC2E4A4371", 16,
)


def _b64(raw):
    return base64.b64encode(raw).decode("ascii")


def _wire_string(value):
    return struct.pack(">I", len(value)) + value


def _number(value):
    return value.to_bytes((value.bit_length() + 8) // 8, "big")


def _host_blob(modulus):
    return b"".join(map(_wire_string, (b"ssh-rsa", _number(65537), _number(modulus))))


def _offer(cookie, kex):
    names = (kex, b"rsa-sha2-256", b"aes128-ctr", b"aes128-ctr",
             b"hmac-sha2-256", b"hmac-sha2-256", b"none", b"none", b"", b"")
    return bytes([20]) + cookie * 16 + b"".join(map(_wire_string, names)) + bytes(5)


@pytest.fixture(scope="module")
def signed_exchange():
    p, q = _P, _Q
    pub = rsa.RSAPublicNumbers(65537, p * q)
    d = pow(pub.e, -1, (p - 1) * (q - 1))
    key = rsa.RSAPrivateNumbers(p, q, d, d % (p - 1), d % (q - 1), pow(q, -1, p), pub).private_key()
    pin = _host_blob(pub.n)
    vc, vs = b"SSH-2.0-FixtureClient", b"SSH-2.0-FixtureServer"
    ic, ins = _offer(b"C", _KEX + b"," + _OTHER), _offer(b"S", _OTHER + b"," + _KEX)
    # Deliberately tiny synthetic DH exponents: e = 2^11, f = 2^13, K = 2^(11*13).
    e, f, shared = map(_number, (1 << 11, 1 << 13, 1 << 143))
    fields = b"".join(map(_wire_string, (vc, vs, ic, ins, pin, e, f, shared)))
    signature = key.sign(hashlib.sha256(fields).digest(), padding.PKCS1v15(), hashes.SHA256())
    signature_blob = _wire_string(b"rsa-sha2-256") + _wire_string(signature)
    reply = bytes([31]) + _wire_string(pin) + _wire_string(f) + _wire_string(signature_blob)
    messages = [("server", ins), ("client", ic), ("client", bytes([30]) + _wire_string(e)),
                ("server", reply), ("server", bytes([21])), ("client", bytes([21]))]
    return pin, {
        "schema_version": 1,
        "client_version": vc.decode("ascii"),
        "server_version": vs.decode("ascii"),
        "shared_secret": _b64(shared),
        "messages": [{"from": side, "payload": _b64(data)} for side, data in messages],
    }


@pytest.fixture
def paths(tmp_path, signed_exchange, monkeypatch):
    pin, doc = signed_exchange

    def unexpected_network(*args, **kwargs):
        pytest.fail("SSH evidence must not connect or resolve a host")

    monkeypatch.setattr(probe.socket, "create_connection", unexpected_network)
    monkeypatch.setattr(probe.socket, "getaddrinfo", unexpected_network)
    root = tmp_path / "fixtures"
    root.mkdir()
    recording = root / "exchange.json"
    recording.write_text(json.dumps(doc))
    config = tmp_path / "targets.json"
    config.write_text(json.dumps({
        "schema_version": 1,
        "fixture_root": "fixtures",
        "targets": {"sample": {
            "protocol": "ssh", "mode": "recorded", "host": "ssh.example.test", "port": 22,
            "host_key": _b64(pin), "fixture": "exchange.json",
        }},
    }))
    return config, recording


def _invoke(paths, capsys, name="sample"):
    code = probe.main([name, "--protocol", "ssh", "--protocol-config", str(paths[0])])
    output = capsys.readouterr()
    assert output.err == ""
    return code, json.loads(output.out)


def _edit(path, change):
    data = json.loads(path.read_text())
    change(data)
    path.write_text(json.dumps(data))


def test_verifies_recorded_exchange_against_provisioned_key(paths, signed_exchange, capsys, monkeypatch):
    monkeypatch.setenv("PQTLS_SERVICE", "https-default")
    monkeypatch.setenv("PQTLS_ENVIRONMENT", "https-default")
    code, data = _invoke(paths, capsys)
    expected_ref = _b64(hashlib.sha256(signed_exchange[0]).digest()).rstrip("=")
    assert (code, data["result"], data["reason"], data["completed"]) == (
        0, "verified_recording", "verified_exchange", True)
    assert (data["schema_version"], data["protocol"], data["observer"]) == (1, "ssh", "recorded_fixture")
    assert data["target"] == {"name": "sample", "host": "ssh.example.test", "port": 22}
    assert data["trust"] == {"status": "verified", "reference": f"SHA256:{expected_ref}", "mode": "ssh_host_key_pin"}
    assert data["offered"]["client"]["kex"] == [_KEX.decode(), _OTHER.decode()]
    assert data["offered"]["server"]["kex"] == [_OTHER.decode(), _KEX.decode()]
    assert data["selected"]["kex"] == _KEX.decode()


def test_independently_wrong_pin_fails_trust(paths, capsys):
    other_key = _host_blob(((1 << 1279) - 1) * _Q)
    _edit(paths[0], lambda data: data["targets"]["sample"].update(host_key=_b64(other_key)))
    code, data = _invoke(paths, capsys)
    assert (code, data["reason"], data["trust"]["status"]) == (2, "host_key_mismatch", "failed")
    assert not data["completed"] and data["selected"]["kex"] == _KEX.decode()


@pytest.mark.parametrize("index,offset", [(3, -1), (0, 1)], ids=["signature", "signed-kexinit-cookie"])
def test_signature_and_signed_offer_tampering_fail(paths, capsys, index, offset):
    def tamper(document):
        row = document["messages"][index]
        raw = bytearray(base64.b64decode(row["payload"]))
        raw[offset] ^= 1
        row["payload"] = _b64(raw)

    _edit(paths[1], tamper)
    code, data = _invoke(paths, capsys)
    assert (code, data["reason"], data["trust"]["status"]) == (2, "invalid_signature", "failed")
    assert not data["completed"] and data["selected"]["kex"] == _KEX.decode()


@pytest.mark.parametrize("count,selected,trust", [
    (1, False, "not_checked"), (2, True, "not_checked"), (5, True, "verified"),
])
def test_ssh_truncation_retains_only_supported_evidence(paths, capsys, count, selected, trust):
    _edit(paths[1], lambda doc: doc.update(messages=doc["messages"][:count]))
    code, data = _invoke(paths, capsys)
    assert (code, data["reason"], data["trust"]["status"]) == (2, "truncated_exchange", trust)
    assert not data["completed"] and data["offered"]["server"]
    assert (data["offered"]["client"] is not None) == (count >= 2)
    assert (data["selected"] is not None) == selected


def test_two_newkeys_from_one_direction_do_not_complete(paths, capsys):
    _edit(paths[1], lambda doc: doc["messages"][-1].update({"from": "server"}))
    code, data = _invoke(paths, capsys)
    assert (code, data["reason"], data["trust"]["status"]) == (2, "invalid_fixture", "verified")
    assert not data["completed"]


def test_unsupported_profile_keeps_offers_and_selection(paths, capsys):
    unsupported = b"diffie-hellman-group99-sha256"

    def change_offers(doc):
        for row in doc["messages"][:2]:
            row["payload"] = _b64(base64.b64decode(row["payload"]).replace(_KEX, unsupported))

    _edit(paths[1], change_offers)
    code, data = _invoke(paths, capsys)
    assert (code, data["reason"], data["trust"]["status"]) == (2, "unsupported_profile", "not_checked")
    assert not data["completed"] and data["selected"]["kex"] == unsupported.decode()


def test_ssh_unconfigured_and_live_requests_are_explicit(paths, capsys):
    assert probe.main(["sample", "--protocol", "ssh"]) == 2
    assert json.loads(capsys.readouterr().out)["reason"] == "missing_protocol_config"
    code, data = _invoke(paths, capsys, "unlisted")
    assert (code, data["reason"]) == (2, "unconfigured_target")
    _edit(paths[0], lambda doc: doc["targets"]["sample"].update(mode="live"))
    code, data = _invoke(paths, capsys)
    assert (code, data["reason"], data["target"]["host"]) == (2, "unsupported_mode", "ssh.example.test")


def test_ssh_fixture_paths_and_file_size_are_bounded(paths, capsys):
    paths[1].write_bytes(b" " * (64 * 1024 + 1))
    code, data = _invoke(paths, capsys)
    assert (code, data["reason"]) == (2, "fixture_too_large")
    _edit(paths[0], lambda doc: doc["targets"]["sample"].update(fixture="missing.json"))
    code, data = _invoke(paths, capsys)
    assert (code, data["reason"]) == (2, "missing_fixture")
    _edit(paths[0], lambda doc: doc["targets"]["sample"].update(fixture="../targets.json"))
    code, data = _invoke(paths, capsys)
    assert (code, data["reason"]) == (2, "invalid_fixture_path")


def test_ssh_fixture_symlink_cannot_escape_root(paths, capsys):
    link = paths[1].with_name("escape.json")
    try:
        link.symlink_to(paths[0])
    except OSError:
        pytest.skip("symlink creation unavailable")
    _edit(paths[0], lambda doc: doc["targets"]["sample"].update(fixture=link.name))
    code, data = _invoke(paths, capsys)
    assert (code, data["reason"]) == (2, "invalid_fixture_path")


@pytest.mark.parametrize("option", [
    ["--metrics-file", "snapshot.prom"], ["--service", "api"], ["--environment", "ci"],
    ["--timeout", "5"], ["--ca-file", "ca.pem"], ["--require-hybrid"],
    ["--retry-config", "retry.json"], ["--retries", "0"],
])
def test_ssh_rejects_https_options(paths, option, capsys):
    snapshot = paths[0].with_name("snapshot.prom")
    snapshot.write_text("unchanged")
    if option[0] == "--metrics-file":
        option = [option[0], str(snapshot)]
    with pytest.raises(SystemExit) as exc:
        probe.main(["sample", "--protocol", "ssh", "--protocol-config", str(paths[0]), *option])
    output = capsys.readouterr()
    assert exc.value.code == 2 and output.out == ""
    assert "do not apply to a recorded SSH check" in output.err
    assert snapshot.read_text() == "unchanged"


# ---- labels for the key exchange names in a recording ----------------------------------------------------

# With an installed wheel that predates the labels, skip these tests and let the rest of the file run.
needs_labels = pytest.mark.skipif(
    not hasattr(protocol_ssh, "classify_kex"), reason="the installed pytest-pqtls predates the key exchange labels")


def _labels(selected, client, server):
    return {"selected_class": selected, "client_offers_hybrid": client, "server_offers_hybrid": server}


@needs_labels
def test_kex_labels_for_the_verified_classical_exchange(paths, capsys):
    code, data = _invoke(paths, capsys)
    assert (code, data["result"]) == (0, "verified_recording")
    assert data["kex"] == _labels("classical", False, False)


@needs_labels
@pytest.mark.parametrize(("client", "server", "selected", "labels", "reason"), [
    # Both sides lead with a hybrid name.
    (b"mlkem768x25519-sha256,curve25519-sha256", b"mlkem768x25519-sha256,curve25519-sha256",
     "mlkem768x25519-sha256", _labels("hybrid", True, True), "unsupported_profile"),
    # The client's order decides, wherever the server put the name.
    (b"sntrup761x25519-sha512@openssh.com,curve25519-sha256", b"curve25519-sha256,sntrup761x25519-sha512@openssh.com",
     "sntrup761x25519-sha512@openssh.com", _labels("hybrid", True, True), "unsupported_profile"),
    # Both could, and the client's order still picks a classical name.
    (b"curve25519-sha256,mlkem768x25519-sha256", b"mlkem768x25519-sha256,curve25519-sha256",
     "curve25519-sha256", _labels("classical", True, True), "unsupported_profile"),
    # Each side offers a hybrid, but not the same one. The labels read the same as in the case above, so
    # they cannot tell a client that prefers a classical name from two lists that share no hybrid.
    (b"sntrup761x25519-sha512,curve25519-sha256", b"mlkem768x25519-sha256,curve25519-sha256",
     "curve25519-sha256", _labels("classical", True, True), "unsupported_profile"),
    # Only the client offers one. The names that mark an extension are not key exchanges.
    (b"sntrup761x25519-sha512,curve25519-sha256,ext-info-c,kex-strict-c-v00@openssh.com",
     b"curve25519-sha256,diffie-hellman-group14-sha256,kex-strict-s-v00@openssh.com",
     "curve25519-sha256", _labels("classical", True, False), "unsupported_profile"),
    # Only the server offers one.
    (b"ecdh-sha2-nistp256", b"mlkem768nistp256-sha256,ecdh-sha2-nistp256",
     "ecdh-sha2-nistp256", _labels("classical", False, True), "unsupported_profile"),
    # ML-KEM on its own is post-quantum and is not a hybrid.
    (b"mlkem768-sha256", b"mlkem768-sha256", "mlkem768-sha256", _labels("post_quantum", False, False),
     "unsupported_profile"),
    # A name the table does not hold.
    (b"diffie-hellman-group99-sha256", b"diffie-hellman-group99-sha256",
     "diffie-hellman-group99-sha256", _labels("unknown", False, False), "unsupported_profile"),
    # Nothing in common, so nothing was selected.
    (b"mlkem768x25519-sha256", b"curve25519-sha256", None, _labels(None, True, False), "no_common_algorithm"),
], ids=["hybrid-first-on-both-sides", "client-order-decides", "client-order-picks-classical",
        "different-hybrids-share-none", "client-only-offers-hybrid", "server-only-offers-hybrid", "ml-kem-alone", "name-outside-the-table",
        "nothing-in-common"])
def test_kex_labels_follow_the_recorded_names(paths, capsys, client, server, selected, labels, reason):
    def change_offers(doc):
        doc["messages"][0]["payload"] = _b64(_offer(b"S", server))
        doc["messages"][1]["payload"] = _b64(_offer(b"C", client))

    _edit(paths[1], change_offers)
    code, data = _invoke(paths, capsys)
    # The check verifies one classical profile. Another selection gets its label and stays unverified.
    assert (code, data["result"], data["reason"], data["trust"]["status"]) == (2, "inconclusive", reason, "not_checked")
    assert (data["selected"]["kex"], data["kex"]) == (selected, labels)


@needs_labels
def test_kex_labels_cover_only_what_the_recording_holds(paths, capsys):
    _edit(paths[1], lambda doc: doc.update(messages=doc["messages"][:1]))
    code, data = _invoke(paths, capsys)
    assert (code, data["reason"], data["kex"]) == (2, "truncated_exchange", _labels(None, None, False))
    code, data = _invoke(paths, capsys, "unlisted")
    assert (code, data["reason"], data["kex"]) == (2, "unconfigured_target", _labels(None, None, None))


@needs_labels
@pytest.mark.parametrize(("name", "label"), [
    ("mlkem768x25519-sha256", "hybrid"), ("mlkem768nistp256-sha256", "hybrid"),
    ("mlkem1024nistp384-sha384", "hybrid"), ("sntrup761x25519-sha512", "hybrid"),
    ("sntrup761x25519-sha512@openssh.com", "hybrid"),
    ("mlkem512-sha256", "post_quantum"), ("mlkem768-sha256", "post_quantum"), ("mlkem1024-sha384", "post_quantum"),
    ("curve25519-sha256", "classical"), ("curve25519-sha256@libssh.org", "classical"),
    ("curve448-sha512", "classical"), ("ecdh-sha2-nistp256", "classical"), ("ecdh-sha2-nistp521", "classical"),
    ("diffie-hellman-group1-sha1", "classical"), ("diffie-hellman-group14-sha256", "classical"),
    ("diffie-hellman-group18-sha512", "classical"), ("diffie-hellman-group-exchange-sha256", "classical"),
    ("rsa2048-sha256", "classical"),
    ("ext-info-c", "unknown"), ("kex-strict-s-v00@openssh.com", "unknown"),
    # SSH algorithm names are case-sensitive, and a name with another domain is another algorithm.
    ("MLKEM768X25519-SHA256", "unknown"), ("mlkem768x25519-sha256@example.com", "unknown"),
    ("gss-group14-sha256-toWM5Slw5Ew8Mqkay+al2g==", "unknown"), ("", "unknown"),
])
def test_classify_kex(name, label):
    assert protocol_ssh.classify_kex(name) == label
