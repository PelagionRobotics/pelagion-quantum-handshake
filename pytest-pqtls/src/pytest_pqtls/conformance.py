"""Opt-in local known-answer checks for selected pinned NIST ACVP cases."""

import argparse
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import selectors
import stat
import subprocess
import sys
import time


VECTOR_COMMIT = "c719d09ba78c58c8a2083f0967c23fafb2e088bc"
VECTOR_SET = "ML-KEM-encapDecap-FIPS203"
VS_ID, TG_ID, CASE_IDS = 42, 5, (86, 88)
# Exact sizes and SHA-256 digests from the approved verify-first receipt.
INPUTS = {
    "prompt.json": (624189, "ace9bd00814c71c9b1043438533c28c81f57b880d795ff1ab0d0b5a5edc2f29d"),
    "expectedResults.json": (190940, "47709884b4d8b462f5fa7de8b5f88a06b9a774e223c55f32c004351c65fcf122"),
    "internalProjection.json": (1466549, "42d4cf0816c9998fd43259ffd28773944be096a94dff2140346fa3f6de75f055"),
    "NIST-ACVP-README.md": (21473, "46e2f346d7ba4755427bd34dac35b091567ebc6778838ab839565d5724525e39"),
}
REF_VERSION = "3.5.9"
VERSION_LINE = b"OpenSSL 3.5.9 29 Sep 2026 (Library: OpenSSL 3.5.9 29 Sep 2026)"
MAX_REFERENCE_BYTES = 64 * 1024 * 1024
DEADLINE_SECONDS = 10
REAP_SECONDS = 1
ML_KEM_768_OID = bytes.fromhex("608648016503040402")
INPUT_FLAGS = ("vectors", "reference", "reference_sha256", "workspace")
# Linux UAPI from linux/fcntl.h and asm-generic/fcntl.h. Some Python builds
# omit these fcntl names. 0x0F is F_SEAL_SEAL | F_SEAL_SHRINK | F_SEAL_GROW | F_SEAL_WRITE.
F_ADD_SEALS, F_GET_SEALS, IMMUTABLE_SEALS = 1033, 1034, 0x0F


@dataclass(frozen=True)
class SignatureCase:
    algorithm: str
    parameter_set: str
    revision: str
    vs_id: int
    tg_id: int
    tc_id: int
    oid: bytes
    sizes: tuple[int, int, int]  # pk, message, signature
    inputs: dict[str, tuple[int, str]]

    @property
    def vector_set(self):
        return f"{self.algorithm}-sigVer-{self.revision}"


SIGNATURE_CASES = {
    "ml-dsa": SignatureCase(
        "ML-DSA", "ML-DSA-44", "FIPS204", 42, 8, 107, bytes.fromhex("608648016503040311"), (1312, 3904, 2420),
        {
            "prompt.json": (3233913, "c079f98addbde09bb8a577fa37683fa592a32e82ea116f1de21c91eda8c8c9bb"),
            "expectedResults.json": (13956, "09404115e6ae01df4d7da39d26923f5e7d0f4f4aa8337968e06151ec322e4013"),
            "internalProjection.json": (
                4641144, "4854f7925098fab1a5d934ad9d18c7173588257fded326749977630d5fe9173a",
            ),
        },
    ),
    "slh-dsa": SignatureCase(
        "SLH-DSA", "SLH-DSA-SHA2-128s", "FIPS205", 53, 31, 427, bytes.fromhex("608648016503040314"), (32, 253, 7856),
        {
            "prompt.json": (30579590, "42c00dcb860901b310ab6b3b3e25c6cb18d473306cb6a173a8675e93c88245ad"),
            "expectedResults.json": (39216, "f7a5744806df55bd603fbefc637f438756246f963cd5160c5596ec3c7919d3fe"),
            "internalProjection.json": (
                30797642, "fc63f0985992bad1e68d24a74b3eec2b82199b4a94b06ba7195b61c44ec092d0",
            ),
        },
    ),
}


class Unavailable(ValueError):
    """A fixed reason code; never wrap or echo exception text from inputs."""


@contextmanager
def directory(path, reason):
    if path.anchor != "/" or ".." in path.parts:
        raise Unavailable(reason)
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = None
    try:
        try:
            fd = os.open("/", flags)
            for part in path.parts[1:]:
                child = os.open(part, flags, dir_fd=fd)
                previous, fd = fd, child
                os.close(previous)
        except (OSError, ValueError):
            raise Unavailable(reason) from None
        yield fd
    finally:
        if fd is not None:
            os.close(fd)


@contextmanager
def regular_file(path, parent):
    # Do not follow a symlink or block opening a FIFO in an input directory.
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError("not a regular file")
        with os.fdopen(fd, "rb", buffering=0, closefd=False) as source:
            yield source
    finally:
        os.close(fd)


def read_bounded(path, limit, parent):
    data = bytearray()
    with regular_file(path, parent) as source:
        while (count := limit + 1 - len(data)) and (chunk := source.read(count)):
            data.extend(chunk)
    return bytes(data)


def fd_path(fd):
    return f"/proc/self/fd/{fd}"


@contextmanager
def sealed_memfd(fcntl, chunks, mode=0o600):
    readonly = None
    try:
        try:
            fd = os.memfd_create("pqtls-t20", os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
            try:
                os.fchmod(fd, mode)
                if stat.S_IMODE(os.fstat(fd).st_mode) != mode:
                    raise Unavailable("anonymous_staging_unavailable")
                with os.fdopen(fd, "wb", closefd=False) as target:
                    for chunk in chunks:
                        target.write(chunk)
                fcntl.fcntl(fd, F_ADD_SEALS, IMMUTABLE_SEALS)
                if (fcntl.fcntl(fd, F_GET_SEALS) & IMMUTABLE_SEALS) != IMMUTABLE_SEALS:
                    raise Unavailable("anonymous_staging_unavailable")
                # This procfs link names our own held descriptor, not an input path.
                readonly = os.open(fd_path(fd), os.O_RDONLY)
                if not os.path.samestat(os.fstat(fd), os.fstat(readonly)):
                    raise Unavailable("anonymous_staging_unavailable")
            finally:
                os.close(fd)
        except (AttributeError, OSError):
            raise Unavailable("anonymous_staging_unavailable") from None
        yield readonly
    finally:
        if readonly is not None:
            os.close(readonly)


def staging_api():
    try:
        import fcntl
    except ImportError:
        raise Unavailable("anonymous_staging_unavailable") from None
    with sealed_memfd(fcntl, (), 0o500):
        pass
    return fcntl


def one_by_id(items, key, wanted):
    if not isinstance(items, list):
        raise Unavailable("invalid_vector_structure")
    matches = [item for item in items if isinstance(item, dict)
               and type(item.get(key)) is int and item[key] == wanted]
    if len(matches) != 1:
        raise Unavailable("missing_or_ambiguous_vector_coverage")
    return matches[0]


def vector_json(raw):
    try:
        return json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        raise Unavailable("invalid_vector_json") from None


def vector_group(raw):
    doc = vector_json(raw)
    if not isinstance(doc, dict) or type(doc.get("vsId")) is not int or doc["vsId"] != VS_ID:
        raise Unavailable("unexpected_vector_set")
    return one_by_id(doc.get("testGroups"), "tgId", TG_ID).get("tests")


def vector_bytes(row, field, size):
    value = row.get(field)
    if not isinstance(value, str) or len(value) != 2 * size or re.fullmatch(r"[0-9a-fA-F]+", value) is None:
        raise Unavailable("invalid_vector_field")
    return bytes.fromhex(value)


def pinned_input(root, name, size, sha256):
    try:
        data = read_bounded(name, size, root)
    except (OSError, ValueError):
        raise Unavailable("vector_file_unavailable") from None
    if len(data) != size or hashlib.sha256(data).hexdigest() != sha256:
        raise Unavailable("vector_pin_mismatch")
    return data


def load_cases(root):
    groups = {}
    for name, pin in INPUTS.items():
        data = pinned_input(root, name, *pin)
        if name.endswith(".json"):
            groups[name] = vector_group(data)
    cases = {}
    for case_id in CASE_IDS:
        prompt = one_by_id(groups["prompt.json"], "tcId", case_id)
        expected = one_by_id(groups["expectedResults.json"], "tcId", case_id)
        projection = one_by_id(groups["internalProjection.json"], "tcId", case_id)
        dk = vector_bytes(prompt, "dk", 2400)
        ciphertext = vector_bytes(prompt, "c", 1088)
        secret = vector_bytes(expected, "k", 32)
        if (dk, ciphertext, secret) != tuple(
            vector_bytes(projection, field, size) for field, size in (("dk", 2400), ("c", 1088), ("k", 32))
        ):
            raise Unavailable("vector_projection_disagrees")
        cases[case_id] = (dk, ciphertext, secret)
    return cases


@contextmanager
def signature_directory(root, vector_set):
    try:
        fd = os.open(vector_set, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=root)
    except OSError:
        raise Unavailable("invalid_vector_directory") from None
    try:
        yield fd
    finally:
        os.close(fd)


def signature_expected(row):
    verdict = row.get("testPassed")
    if type(verdict) is not bool:
        raise Unavailable("invalid_vector_field")
    return verdict


def signature_record(raw, spec, name):
    doc = vector_json(raw)
    header = {"vsId": spec.vs_id, "algorithm": spec.algorithm, "mode": "sigVer", "revision": spec.revision}
    if (not isinstance(doc, dict) or type(doc.get("vsId")) is not int
            or any(doc.get(field) != value for field, value in header.items())):
        raise Unavailable("unexpected_vector_set")
    group = one_by_id(doc.get("testGroups"), "tgId", spec.tg_id)
    metadata = {"testType": "AFT", "parameterSet": spec.parameter_set, "signatureInterface": "internal"}
    if spec.algorithm == "ML-DSA":
        metadata["externalMu"] = False
    for field, value in metadata.items():
        if name == "prompt.json" or field in group:
            if type(group.get(field)) is not type(value) or group[field] != value:
                raise Unavailable("unexpected_signature_group")
    row = one_by_id(group.get("tests"), "tcId", spec.tc_id)
    if name == "expectedResults.json":
        return signature_expected(row)
    fields = tuple(vector_bytes(row, field, size)
                   for field, size in zip(("pk", "message", "signature"), spec.sizes))
    return fields if name == "prompt.json" else (*fields, signature_expected(row))


def load_signature_case(root, spec):
    notice = "NIST-ACVP-README.md"
    pinned_input(root, notice, *INPUTS[notice])
    # Keep only the selected typed fields from each bounded document, never a private key.
    with signature_directory(root, spec.vector_set) as folder:
        def record(name):
            return signature_record(pinned_input(folder, name, *spec.inputs[name]), spec, name)

        prompt = record("prompt.json")
        expected = record("expectedResults.json")
        if record("internalProjection.json") != (*prompt, expected):
            raise Unavailable("vector_projection_disagrees")
    return {spec.tc_id: (*prompt, expected)}


@contextmanager
def stage_reference(reference, fcntl, sha256):
    if not reference.is_absolute():
        raise Unavailable("reference_not_absolute_or_executable")
    digest = hashlib.sha256()

    def chunks(source):
        remaining = MAX_REFERENCE_BYTES
        while chunk := source.read(min(1024 * 1024, remaining + 1)):
            if len(chunk) > remaining:
                raise Unavailable("reference_size_limit")
            remaining -= len(chunk)
            digest.update(chunk)
            yield chunk

    with ExitStack() as stack:
        try:
            with directory(reference.parent, "reference_file_unavailable") as parent:
                with regular_file(reference.name, parent) as source:
                    if not os.access(fd_path(source.fileno()), os.X_OK):
                        raise Unavailable("reference_not_absolute_or_executable")
                    ref = stack.enter_context(sealed_memfd(fcntl, chunks(source), 0o500))
        except OSError:
            raise Unavailable("reference_file_unavailable") from None
        if not hmac.compare_digest(digest.hexdigest(), sha256):
            raise Unavailable("reference_pin_mismatch")
        yield ref


def read_child_output(reader, limit, deadline):
    output = bytearray()
    with selectors.DefaultSelector() as ready:
        ready.register(reader, selectors.EVENT_READ)
        while len(output) <= limit:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not ready.select(remaining):
                raise Unavailable("reference_deadline")
            chunk = os.read(reader, limit + 1 - len(output))
            if not chunk:
                return bytes(output)
            output.extend(chunk)
    raise Unavailable("reference_output_limit")


def reap_after_error(child):
    if child.poll() is not None:
        return
    try:
        child.kill()
    except ProcessLookupError:
        # The child may have exited after poll.
        pass
    finally:
        try:
            child.wait(timeout=REAP_SECONDS)
        except subprocess.TimeoutExpired:
            raise Unavailable("reference_cleanup_deadline") from None


def invoke(reference, args, workspace, *, inputs=(), secret=False):
    # A pipe bounds buffered output even if a child writes more than expected.
    # In decapsulation OpenSSL opens our inherited write end via -secret.
    reader = writer = None
    try:
        reader, writer = os.pipe()  # Python makes both ends non-inheritable.
        if stat.S_IMODE(os.fstat(reader).st_mode) != 0o600:
            os.fchmod(reader, 0o600)  # Both ends share the anonymous pipe inode.
        if stat.S_IMODE(os.fstat(reader).st_mode) != 0o600:
            raise Unavailable("anonymous_staging_unavailable")
        cwd = fd_path(workspace)
        command = ["openssl", *args]
        inherited = (reference, workspace, *inputs)
        if secret:
            command.extend(("-secret", fd_path(writer)))
            inherited += (writer,)
        deadline = time.monotonic() + DEADLINE_SECONDS
        child = subprocess.Popen(
            command, executable=fd_path(reference), cwd=cwd,
            env={"OPENSSL_CONF": os.devnull, "LC_ALL": "C", "TMPDIR": cwd},
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL if secret else writer, stderr=subprocess.DEVNULL,
            shell=False, pass_fds=inherited, umask=0o077,
        )
        try:
            os.close(writer)
            writer = None
            output = read_child_output(reader, 32 if secret else 512, deadline)
            return child.wait(timeout=max(0, deadline - time.monotonic())), output
        except BaseException:
            reap_after_error(child)
            raise
    except subprocess.TimeoutExpired:
        raise Unavailable("reference_deadline") from None
    except OSError:
        raise Unavailable("reference_execution_unavailable") from None
    finally:
        try:
            if writer is not None:
                os.close(writer)
        finally:
            if reader is not None:
                os.close(reader)


def tlv(tag, value):
    size = len(value)
    if size < 128:
        return bytes((tag, size)) + value
    length = size.to_bytes((size.bit_length() + 7) // 8, "big")
    return bytes((tag, 0x80 + len(length))) + length + value


def expanded_private_key(dk):
    # RFC 9935 expanded PrivateKeyInfo, with omitted AlgorithmIdentifier parameters.
    algorithm = tlv(0x30, tlv(0x06, ML_KEM_768_OID))
    return tlv(0x30, b"\x02\x01\x00" + algorithm + tlv(0x04, tlv(0x04, dk)))


def decapsulate(reference, workspace, fcntl, dk, ciphertext):
    with sealed_memfd(fcntl, (expanded_private_key(dk),)) as key, sealed_memfd(fcntl, (ciphertext,)) as data:
        status, secret = invoke(reference, ["pkeyutl", "-decap", "-inkey", fd_path(key), "-keyform", "DER",
                                            "-in", fd_path(data)], workspace, inputs=(key, data), secret=True)
    if status != 0:
        raise Unavailable("reference_decapsulation_failed")
    if len(secret) != 32:
        raise Unavailable("reference_result_size")
    return secret


def signature_verdict(status, output):
    if (status, output) == (0, b"Signature Verified Successfully\n"):
        return True
    if (status, output) == (1, b"Signature Verification Failure\n"):
        return False
    raise Unavailable("reference_verification_unavailable")


def verify_signature(reference, workspace, fcntl, oid, pk, message, signature):
    # SubjectPublicKeyInfo: absent parameters and a BIT STRING with zero unused bits.
    spki = tlv(0x30, tlv(0x30, tlv(0x06, oid)) + tlv(0x03, b"\x00" + pk))
    with ExitStack() as stack:
        key, data, sig = (stack.enter_context(sealed_memfd(fcntl, (value,))) for value in (spki, message, signature))
        status, output = invoke(
            reference, ["pkeyutl", "-verify", "-rawin", "-pubin", "-inkey", fd_path(key), "-keyform", "DER",
                        "-in", fd_path(data), "-sigfile", fd_path(sig), "-pkeyopt", "message-encoding:0"],
            workspace, inputs=(key, data, sig),
        )
    return signature_verdict(status, output)


def unavailable(report, reason, case_ids=CASE_IDS):
    report.update(status="unavailable", reason=reason)
    report.setdefault("cases", [{"tcId": case_id, "status": "unavailable", "reason": reason} for case_id in case_ids])
    return report


def run(args):
    spec = SIGNATURE_CASES.get(getattr(args, "algorithm", "ml-kem"))
    flip_message = getattr(args, "flip_message", False)
    case_ids = CASE_IDS if spec is None else (spec.tc_id,)
    report = {
        "schema_version": 1, "algorithm": "ML-KEM", "parameter_set": "ML-KEM-768", "operation": "decapsulation",
        "control": "flipped-expectation" if args.flip_expectation else "known-answer",
        "vectors": {"set": VECTOR_SET, "commit": VECTOR_COMMIT, "vsId": VS_ID, "tgId": TG_ID,
                    "pin_sha256": {name: pin for name, (_, pin) in INPUTS.items()}, "verified": False},
        "reference": {"implementation": "OpenSSL", "required_version": REF_VERSION, "verified": False},
    }
    if spec is not None:
        report.update(algorithm=spec.algorithm, parameter_set=spec.parameter_set, operation="verification",
                      control="flipped-message" if flip_message else "known-answer")
        report["vectors"].update(
            set=spec.vector_set, vsId=spec.vs_id, tgId=spec.tg_id,
            pin_sha256={**{name: pin for name, (_, pin) in spec.inputs.items()},
                        "NIST-ACVP-README.md": INPUTS["NIST-ACVP-README.md"][1]},
        )
    if (spec is None and flip_message) or (spec is not None and args.flip_expectation):
        return unavailable(report, "incompatible_control", case_ids)
    missing = ["--" + name.replace("_", "-") for name in INPUT_FLAGS if not getattr(args, name)]
    if missing:
        report["missing_inputs"] = missing
        return unavailable(report, "missing_local_inputs", case_ids)
    if not sys.platform.startswith("linux"):
        return unavailable(report, "unsupported_platform", case_ids)
    sha256 = args.reference_sha256.lower()
    if re.fullmatch(r"[0-9a-f]{64}", sha256) is None:
        return unavailable(report, "invalid_reference_pin", case_ids)
    report["reference"]["pin_sha256"] = sha256

    try:
        fcntl = staging_api()
        with directory(args.vectors, "invalid_vector_directory") as vectors:
            cases = load_cases(vectors) if spec is None else load_signature_case(vectors, spec)
        report["vectors"]["verified"] = True
        with directory(args.workspace, "invalid_workspace") as workspace, stage_reference(
            args.reference, fcntl, sha256
        ) as reference:
            status, version = invoke(reference, ["version"], workspace)
            if status != 0 or version.rstrip(b"\r\n") != VERSION_LINE:
                raise Unavailable("reference_version_unverified")
            report["reference"].update(verified=True, version=REF_VERSION)
            results = []
            for case_id, values in cases.items():
                result = {"tcId": case_id}
                try:
                    if spec is None:
                        dk, ciphertext, expected = values
                        actual = decapsulate(reference, workspace, fcntl, dk, ciphertext)
                        if args.flip_expectation:
                            expected = bytes((expected[0] ^ 1,)) + expected[1:]
                        matches = hmac.compare_digest(actual, expected)
                    else:
                        pk, message, signature, expected = values
                        result["expected_test_passed"] = expected
                        if flip_message:
                            message = bytes((message[0] ^ 1,)) + message[1:]
                        observed = verify_signature(reference, workspace, fcntl, spec.oid, pk, message, signature)
                        result["observed_test_passed"] = observed
                        matches = observed is expected
                except (Unavailable, OSError) as exc:
                    reason = str(exc) if isinstance(exc, Unavailable) else "case_io_failed"
                    result.update(status="unavailable", reason=reason)
                else:
                    result["status"] = "pass" if matches else "mismatch"
                results.append(result)
            report["cases"] = results
    except Unavailable as exc:
        return unavailable(report, str(exc), case_ids)
    except OSError:
        return unavailable(report, "workspace_io_failed", case_ids)

    states = {case["status"] for case in report["cases"]}
    if "unavailable" in states:
        return unavailable(report, "case_coverage_unavailable", case_ids)
    report["status"] = "mismatch" if "mismatch" in states else "pass"
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--algorithm", choices=("ml-kem", *SIGNATURE_CASES), default="ml-kem",
                        help="Select a pinned profile (default: ml-kem)")
    parser.add_argument("--vectors", type=Path, help="Absolute directory of approved ACVP inputs")
    parser.add_argument("--reference", type=Path, help="Absolute path of the approved OpenSSL 3.5.9 executable")
    parser.add_argument("--reference-sha256", help="Approved build SHA-256, supplied explicitly")
    parser.add_argument("--workspace", type=Path, help="Absolute local child working and temporary directory")
    parser.add_argument("--flip-expectation", action="store_true", help="Negative control: flip one expected bit per case")
    parser.add_argument("--flip-message", action="store_true", help="Signature negative control: flip one message bit")
    report = run(parser.parse_args(argv))
    print(json.dumps(report, indent=2))
    return {"pass": 0, "mismatch": 1, "unavailable": 2}[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
