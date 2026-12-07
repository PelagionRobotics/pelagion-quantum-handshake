"""Local known answers need explicitly approved inputs, not mocks."""

import json
import math
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from pytest_pqtls import conformance


LOCAL_INPUTS = {
    "--vectors": "PQTLS_T20_VECTORS",
    "--reference": "PQTLS_T20_REFERENCE",
    "--reference-sha256": "PQTLS_T20_REFERENCE_SHA256",
    "--workspace": "PQTLS_T20_WORKSPACE",
}
SIGNATURE_LOCAL_INPUTS = {**LOCAL_INPUTS, "--vectors": "PQTLS_T21_VECTORS"}
SIGNATURE_PROFILES = [
    ("ml-dsa", "ML-DSA", "ML-DSA-44", 42, 8, 107),
    ("slh-dsa", "SLH-DSA", "SLH-DSA-SHA2-128s", 53, 31, 427),
]


def test_missing_coverage_is_structured_without_local_inputs(capsys):
    assert conformance.main([]) == 2
    captured = capsys.readouterr()
    report = json.loads(captured.out)
    assert captured.err == ""
    assert report["status"] == "unavailable" and report["reason"] == "missing_local_inputs"
    assert report["missing_inputs"] == list(LOCAL_INPUTS)
    assert report["vectors"]["verified"] is False
    assert report["reference"]["verified"] is False
    assert report["cases"] == [
        {"tcId": case_id, "status": "unavailable", "reason": "missing_local_inputs"} for case_id in (86, 88)
    ]


def test_missing_coverage_without_anonymous_staging(tmp_path, capsys, monkeypatch):
    def unsupported(*args):
        raise OSError("simulated unavailable memfd")

    monkeypatch.setattr(os, "memfd_create", unsupported, raising=False)
    assert conformance.main([
        "--vectors", str(tmp_path), "--reference", str(tmp_path / "not-an-executable"),
        "--reference-sha256", "0" * 64, "--workspace", str(tmp_path),
    ]) == 2
    captured = capsys.readouterr()
    report = json.loads(captured.out)
    reason = "anonymous_staging_unavailable" if sys.platform.startswith("linux") else "unsupported_platform"
    assert captured.err == ""
    assert report["status"] == "unavailable" and report["reason"] == reason
    assert not report["vectors"]["verified"] and not report["reference"]["verified"]
    assert report["cases"] == [{"tcId": case_id, "status": "unavailable", "reason": reason} for case_id in (86, 88)]


def test_missing_coverage_rejects_unpinned_vectors(tmp_path, capsys, monkeypatch):
    # Isolate pin validation from the host's memfd support. No reference can run.
    monkeypatch.setattr(conformance, "staging_api", lambda: None)
    (tmp_path / "prompt.json").write_text("{}", encoding="utf-8")
    assert conformance.main([
        "--vectors", str(tmp_path), "--reference", str(tmp_path / "not-an-executable"),
        "--reference-sha256", "0" * 64, "--workspace", str(tmp_path),
    ]) == 2
    captured = capsys.readouterr()
    report = json.loads(captured.out)
    reason = "vector_pin_mismatch" if sys.platform.startswith("linux") else "unsupported_platform"
    assert captured.err == ""
    assert report["status"] == "unavailable" and report["reason"] == reason
    assert not report["vectors"]["verified"] and not report["reference"]["verified"]
    assert report["cases"] == [{"tcId": case_id, "status": "unavailable", "reason": reason} for case_id in (86, 88)]


@pytest.mark.parametrize("output_ready", [False, True], ids=["deadline", "output-limit"])
def test_missing_coverage_bounded_cleanup_when_child_cannot_be_reaped(monkeypatch, output_ready):
    calls = []

    class Selector:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            calls.append("selector closed")

        def register(self, fd, event):
            assert (fd, event) == (10, 1)

        def select(self, timeout):
            assert 0 < timeout <= conformance.DEADLINE_SECONDS
            calls.append("select")
            return [True] if output_ready else []

    class Child:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.wait()  # An implicit subprocess context exit would be unbounded.

        def poll(self):
            return None

        def kill(self):
            calls.append("kill")
            if output_ready:
                raise ProcessLookupError  # Exit raced with signaling.

        def wait(self, timeout=None):
            assert timeout is not None and math.isfinite(timeout)
            calls.append(("wait", timeout))
            raise subprocess.TimeoutExpired("openssl", timeout)

    def read(fd, count):
        assert output_ready and (fd, count) == (10, 513)
        calls.append("read")
        return b"x" * count

    monkeypatch.setattr(conformance, "os", SimpleNamespace(
        pipe=lambda: (10, 11), fstat=lambda fd: SimpleNamespace(st_mode=0o600),
        close=lambda fd: calls.append(("close", fd)), devnull=os.devnull, read=read,
    ))
    monkeypatch.setattr(conformance, "selectors", SimpleNamespace(DefaultSelector=Selector, EVENT_READ=1))
    monkeypatch.setattr(conformance, "time", SimpleNamespace(monotonic=lambda: 0.0))
    monkeypatch.setattr(conformance, "subprocess", SimpleNamespace(
        Popen=lambda *args, **kwargs: Child(), DEVNULL=subprocess.DEVNULL, TimeoutExpired=subprocess.TimeoutExpired,
    ))
    with pytest.raises(conformance.Unavailable, match="^reference_cleanup_deadline$"):
        conformance.invoke(12, ["version"], 13)
    assert calls == [
        ("close", 11), "select", *(["read"] if output_ready else []),
        "selector closed", "kill", ("wait", 1), ("close", 10),
    ]


@pytest.mark.parametrize(("extra", "mode", "status", "code"), [
    ([], "known-answer", "pass", 0),
    (["--flip-expectation"], "flipped-expectation", "mismatch", 1),
], ids=["known-answer", "flipped-expectation"])
def test_ml_kem_768_approved_reference_controls(capsys, extra, mode, status, code):
    supplied = {flag: os.environ.get(name) for flag, name in LOCAL_INPUTS.items()}
    if not any(supplied.values()) and not any(
        os.environ.get(name) == "1" for name in ("PQTLS_T20_REQUIRE_LOCAL", "PQTLS_T21_REQUIRE_LOCAL")
    ):
        pytest.skip("approved local inputs not supplied; no ML-KEM conformance evidence")
    missing = [LOCAL_INPUTS[flag] for flag, value in supplied.items() if not value]
    assert not missing, f"Approved local inputs required: {', '.join(missing)}"
    argv = [argument for pair in supplied.items() for argument in pair]
    result = conformance.main([*argv, *extra])
    captured = capsys.readouterr()
    report = json.loads(captured.out)
    assert captured.err == ""
    assert result == code, report
    assert report["status"] == status and report["control"] == mode
    assert (report["algorithm"], report["parameter_set"], report["operation"]) == (
        "ML-KEM", "ML-KEM-768", "decapsulation",
    )
    assert report["vectors"]["verified"] is True
    assert (report["vectors"]["commit"], report["vectors"]["vsId"], report["vectors"]["tgId"]) == (
        "c719d09ba78c58c8a2083f0967c23fafb2e088bc", 42, 5,
    )
    assert report["reference"] == {
        "implementation": "OpenSSL", "required_version": "3.5.9", "verified": True, "version": "3.5.9",
        "pin_sha256": supplied["--reference-sha256"].lower(),
    }
    assert report["cases"] == [{"tcId": case_id, "status": status} for case_id in (86, 88)]


@pytest.mark.parametrize(("selector", "algorithm", "parameter_set", "vs_id", "tg_id", "tc_id"), SIGNATURE_PROFILES)
def test_signature_missing_inputs_report_selected_coverage(capsys, selector, algorithm, parameter_set, vs_id, tg_id, tc_id):
    assert conformance.main(["--algorithm", selector]) == 2
    captured = capsys.readouterr()
    report = json.loads(captured.out)
    assert captured.err == ""
    assert (report["algorithm"], report["parameter_set"], report["operation"]) == (
        algorithm, parameter_set, "verification",
    )
    assert (report["vectors"]["vsId"], report["vectors"]["tgId"]) == (vs_id, tg_id)
    assert not report["vectors"]["verified"] and not report["reference"]["verified"]
    assert report["status"] == "unavailable" and report["reason"] == "missing_local_inputs"
    assert report["missing_inputs"] == list(SIGNATURE_LOCAL_INPUTS)
    assert report["cases"] == [{"tcId": tc_id, "status": "unavailable", "reason": "missing_local_inputs"}]


@pytest.mark.parametrize(("status", "output", "verdict"), [
    (0, b"Signature Verified Successfully\n", True),
    (1, b"Signature Verification Failure\n", False),
    (1, b"", None),
    (1, b"Signature Verified Successfully\n", None),
    (2, b"Signature Verification Failure\n", None),
    (0, b"Signature Verified Successfully\nextra\n", None),
])
def test_signature_verdict_requires_exact_status_and_response(status, output, verdict):
    if verdict is None:
        with pytest.raises(conformance.Unavailable, match="^reference_verification_unavailable$"):
            conformance.signature_verdict(status, output)
    else:
        assert conformance.signature_verdict(status, output) is verdict


@pytest.mark.parametrize(("location", "field", "value", "name", "reason"), [
    ("header", "revision", "FIPS205", "prompt.json", "unexpected_vector_set"),
    ("group", "signatureInterface", "external", "prompt.json", "unexpected_signature_group"),
    ("group", "externalMu", 0, "prompt.json", "unexpected_signature_group"),
    ("row", "testPassed", 1, "expectedResults.json", "invalid_vector_field"),
])
def test_signature_record_rejects_incompatible_metadata(location, field, value, name, reason):
    row = {"tcId": 107, "testPassed": True}
    group = {"tgId": 8, "testType": "AFT", "parameterSet": "ML-DSA-44", "signatureInterface": "internal",
             "externalMu": False, "tests": [row]}
    header = {"vsId": 42, "algorithm": "ML-DSA", "mode": "sigVer", "revision": "FIPS204", "testGroups": [group]}
    {"header": header, "group": group, "row": row}[location][field] = value
    with pytest.raises(conformance.Unavailable, match=f"^{reason}$"):
        conformance.signature_record(json.dumps(header).encode("utf-8"), conformance.SIGNATURE_CASES["ml-dsa"], name)


@pytest.mark.parametrize(("selector", "algorithm", "parameter_set", "vs_id", "tg_id", "tc_id"), SIGNATURE_PROFILES)
@pytest.mark.parametrize("flipped", [False, True], ids=["known-answer", "flipped-message"])
def test_signature_approved_reference_controls(capsys, selector, algorithm, parameter_set, vs_id, tg_id, tc_id, flipped):
    required = os.environ.get("PQTLS_T21_REQUIRE_LOCAL") == "1"
    supplied = {flag: os.environ.get(name) for flag, name in SIGNATURE_LOCAL_INPUTS.items()}
    if not required and not supplied["--vectors"]:
        pytest.skip("approved T21 vector root not supplied; no signature verification evidence")
    missing = [SIGNATURE_LOCAL_INPUTS[flag] for flag, value in supplied.items() if not value]
    if required and not os.environ.get("PQTLS_T20_VECTORS"):
        missing.append("PQTLS_T20_VECTORS")
    assert not missing, f"Approved local inputs required: {', '.join(missing)}"
    argv = ["--algorithm", selector, *(arg for pair in supplied.items() for arg in pair)]
    if flipped:
        argv.append("--flip-message")
    workspace = Path(supplied["--workspace"])
    before = set(workspace.iterdir())
    code = conformance.main(argv)
    captured = capsys.readouterr()
    report = json.loads(captured.out)
    assert captured.err == ""
    assert set(workspace.iterdir()) == before
    assert code == (1 if flipped else 0), report
    status = "mismatch" if flipped else "pass"
    assert report["status"] == status
    assert report["control"] == ("flipped-message" if flipped else "known-answer")
    assert (report["algorithm"], report["parameter_set"], report["operation"]) == (
        algorithm, parameter_set, "verification",
    )
    assert report["vectors"]["verified"] and (report["vectors"]["vsId"], report["vectors"]["tgId"]) == (vs_id, tg_id)
    assert report["reference"]["verified"] and report["reference"]["version"] == "3.5.9"
    assert report["reference"]["pin_sha256"] == supplied["--reference-sha256"].lower()
    assert report["cases"] == [{
        "tcId": tc_id, "status": status, "expected_test_passed": True, "observed_test_passed": not flipped,
    }]
