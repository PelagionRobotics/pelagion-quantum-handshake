"""Source, audit, and explicit wheel and installed package controls."""

import base64
import configparser
import csv
from email.parser import BytesParser
from email.policy import default
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import runpy
import shutil
import socket
import ssl
import subprocess
import sys
from textwrap import dedent
from urllib.parse import urlsplit
from zipfile import ZipFile

import pytest
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.version import Version

from mtls_support import PKI, Server

try:
    import tomllib
except ModuleNotFoundError:  # pytest declares tomli on Python 3.10.
    import tomli as tomllib


ROOT = Path(__file__).resolve().parents[2]
AUDIT = ROOT / "docs" / "milestones" / "m02f2dc0b" / "runtime-license-audit.json"
ALLOWED = {"MIT", "Apache-2.0"}
# Pins of the selected installed license files, not hashes of their wheels.
REVIEWED = {
    "pytest==9.2.0": ("MIT", "LICENSE", "ca836a5f9ecca3b2f350230faa20a48fb8b145653b5568d784862df864706b9b"),
    "trustme==1.2.1": ("MIT", "LICENSE.MIT", "52d1a471b2cd2feb786c3222d4692a74d8a7a7d5d9785293e49a76c9821c28f7"),
    "iniconfig==2.3.1": ("MIT", "LICENSE", "3409fa91f7ace557894632676656e32264fe5ef7581535725dc9a23774551bd4"),
    "packaging==26.4": ("Apache-2.0", "LICENSE.APACHE", "0d542e0c8804e39aa7f37eb00da5a762149dc682d7829451287e11b938e94594"),
    "pluggy==1.7.0": ("MIT", "LICENSE", "d6b65e6c213a5d0b577911d34d6e5949b9f59d76c238c5071a2f3fc16cfb2606"),
    "pygments==2.21.0": ("BSD-2-Clause", "LICENSE", "a9d66f1d526df02e29dce73436d34e56e8632f46c275bbdffc70569e882f9f17"),
    "idna==3.21": ("BSD-3-Clause", "LICENSE.md", "1a9a4f0e3d479a27240ddd59a9137a66ab4a0f9dfdc8ca6188cc0bfd85187f04"),
    "cryptography==51.0.1": (
        "Apache-2.0", "LICENSE.APACHE", "aac73b3148f6d1d7111dbca32099f68d26c644c6813ae1e4f05f6579aa2663fe",
    ),
    "cffi==2.1.1": ("MIT-0", "LICENSE", "5ba24ddc57067f9249add644c3afc41a5d6dc37e23433ef759d95df370b0af63"),
    "pycparser==3.12": ("BSD-3-Clause", "LICENSE", "0a9e78156ae8b96caf1b4f11ac2df424b83de29736f9e757630548a6272fdf90"),
    "colorama==0.4.6": ("BSD-3-Clause", "LICENSE.txt", "cac35c02686e5d04a5a7140bfb3b36e73aed496656e891102e428886d7930318"),
}
DUAL_LICENSE_PINS = {
    "trustme==1.2.1": {
        "LICENSE": "e36d2bdc656b958c04d4493b30c74261a762a7e22f86235bd419c06e3e5ec1a6",
        "LICENSE.APACHE2": "3ddf9be5c28fe27dad143a5dc76eea25222ad1dd68934a047064e56ed2fa40c5",
    },
    "packaging==26.4": {
        "LICENSE": "cad1ef5bd340d73e074ba614d26f7deaca5c7940c3d8c34852e65c4909686c48",
        "LICENSE.BSD": "b70e7e9b742f1cc6f948b34c16aa39ffece94196364bc88ff0d2180f0028fac5",
    },
    "cryptography==51.0.1": {
        "LICENSE": "3e0c7c091a948b82533ba98fd7cbb40432d6f1a9acbf85f5922d2f99a93ae6bb",
        "LICENSE.BSD": "602c4c7482de6479dd2e9793cda275e5e63d773dacd1eca689232ab7008fb4fb",
    },
}
# (Parent, requirement, marker, resolved) from the reviewed installed graph.
LINUX_EDGES = frozenset({
    ("pytest-pqtls", "pytest>=8", None, "pytest==9.2.0"),
    ("pytest-pqtls", "trustme<2,>=1.2", None, "trustme==1.2.1"),
    ("pytest", "iniconfig>=2", None, "iniconfig==2.3.1"),
    ("pytest", "packaging>=24", None, "packaging==26.4"),
    ("pytest", "pluggy<2,>=1.6", None, "pluggy==1.7.0"),
    ("pytest", "pygments>=2.15", None, "pygments==2.21.0"),
    ("trustme", "cryptography>=3.1", None, "cryptography==51.0.1"),
    ("trustme", "idna>=2.0", None, "idna==3.21"),
    ("cryptography", "cffi>=2.0.0", 'platform_python_implementation != "PyPy"', "cffi==2.1.1"),
    ("cffi", "pycparser", 'implementation_name != "PyPy"', "pycparser==3.12"),
})
WINDOWS_EDGES = LINUX_EDGES | {
    ("pytest", "colorama>=0.4", 'sys_platform == "win32"', "colorama==0.4.6"),
}
APPROVED_TERMS = {
    "pygments==2.21.0": "BSD-2-Clause",
    "idna==3.21": "BSD-3-Clause",
    "cffi==2.1.1": "MIT-0",
    "pycparser==3.12": "BSD-3-Clause",
    "colorama==0.4.6": "BSD-3-Clause",
}
# Independent pins from the reviewed archive receipts, not from installed-file hashes.
PORTABLE_EXCEPTION_WHEELS = {
    "pygments==2.21.0": ("pygments-2.21.0-py3-none-any.whl", "2363c69b61c4a97c838da3b130dcd6468f4848992b21a82f2a63ec34377137d9"),
    "idna==3.21": ("idna-3.21-py3-none-any.whl", "387ab0bbea1ee7a196ea5b24eb007bad0242cc3127fe96713939942bc9e720d7"),
    "pycparser==3.12": ("pycparser-3.12-py3-none-any.whl", "a076f3f489b39b43ed13563a1dafe42447445bec2e294154ec5c57fcdda4c85e"),
    "colorama==0.4.6": ("colorama-0.4.6-py2.py3-none-any.whl", "4f1d9991f5acc0ca119f9d443620b77f9d6b33703e51011c16baf57afb285fc6"),
}
CP310_PROFILES = ("cp310_linux_compatible", "cp310_windows_compatible")
# Selected terms, exact archive, and full LICENSE pin, including the byte count.
CP310_EXCEPTIONS = {
    "pycparser==3.11": (
        "BSD-3-Clause", "pycparser-3.11-py3-none-any.whl",
        "51d5a8ba2be0bbe440b99d2112604c95bbbc3c2748a64260186c541e1729cd80",
        "0a9e78156ae8b96caf1b4f11ac2df424b83de29736f9e757630548a6272fdf90", 1543,
    ),
    "typing-extensions==4.16.0": (
        "PSF-2.0", "typing_extensions-4.16.0-py3-none-any.whl",
        "481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8",
        "3b2f81fe21d181c499c59a256c8e1968455d6689d269aa85373bfb6af41da3bf", 13936,
    ),
    "exceptiongroup==1.3.2": (
        "MIT AND PSF-2.0", "exceptiongroup-1.3.2-py3-none-any.whl",
        "41c6a70dfec22050d3d8b43386b059a4dc0bca3f3d40a40971cb206fff1785af",
        "6e5070d765031e0ad403a1cbf90ae6d19a0228f802e320b7acff460aa72ed47c", 3704,
    ),
}
CFFI_WHEELS = {
    "linux_wsl2": (
        "cp315-cp315-manylinux2014_x86_64.manylinux_2_17_x86_64", "aeae0e330c9f6acd681f647d46cefd30c29f93e3392882e792e82080c9691399",
    ),
    "windows_offline": ("cp315-cp315-win_amd64", "e6e8cff14d6fb0be70a09c0bdc58096f501952d04624ebf867e0e56da2df8960"),
    "cp310_linux_compatible": (
        "cp310-cp310-manylinux2014_x86_64.manylinux_2_17_x86_64", "194cffa889098ced9976c3fc6340305e43f6303657d298da55366907c05c22d6",
    ),
    "cp310_windows_compatible": ("cp310-cp310-win_amd64", "a48d62ab9d6f4f98c983223a547af44be6ca3691074c31cecced6facd3ba2dc1"),
}
# Reviewed marker outcomes only; do not ask packaging for the pytest host's environment.
MARKER_OUTCOMES = {
    'sys_platform == "win32"': ("sys_platform", {"linux": False, "win32": True}),
    'platform_python_implementation != "PyPy"': ("platform_python_implementation", {"CPython": True}),
    'implementation_name != "PyPy"': ("implementation_name", {"cpython": True}),
    'python_full_version < "3.11"': (
        "python_full_version", {"3.10.0": True, "3.15.0rc2": False, "3.15.0rc3": False},
    ),
    'python_version < "3.11"': ("python_version", {"3.10": True, "3.15": False}),
    'python_version < "3.13"': ("python_version", {"3.10": True, "3.15": False}),
}


@pytest.fixture
def audit():
    return json.loads(AUDIT.read_text(encoding="utf-8"))


def marker_applies(marker, environment):
    if marker is None:
        return True
    if marker not in MARKER_OUTCOMES:
        return None
    key, outcomes = MARKER_OUTCOMES[marker]
    return outcomes.get(environment.get(key))


def license_disposition(package, record):
    if package not in REVIEWED:
        return "unknown"
    terms, filename, digest = REVIEWED[package]
    pins = {**DUAL_LICENSE_PINS.get(package, {}), filename: digest}
    files = {path: item.get("sha256") for path, item in record.get("license_files", {}).items()}
    if (record.get("terms"), record.get("license_file"), files) != (terms, filename, pins):
        return "unknown"
    return "eligible" if terms in ALLOWED else "blocked"


def exception_applies(package, terms, profile, wheel, notice=None):
    if package in CP310_EXCEPTIONS:
        if profile not in CP310_PROFILES or not wheel or not notice:
            return False
        selected, filename, wheel_digest, notice_digest, notice_size = CP310_EXCEPTIONS[package]
        return (
            terms == notice.get("selected_terms") == selected
            and (wheel.get("filename"), wheel.get("sha256")) == (filename, wheel_digest)
            and (notice.get("license_file"), notice.get("sha256"), notice.get("size_bytes"))
            == ("LICENSE", notice_digest, notice_size)
            and notice.get("whole_notice_required") is True
        )
    if not wheel or package not in APPROVED_TERMS or terms != APPROVED_TERMS[package] or profile not in CFFI_WHEELS:
        return False
    if package == "cffi==2.1.1":
        tag, digest = CFFI_WHEELS[profile]
        pin = (f"cffi-2.1.1-{tag}.whl", digest)
    else:
        if package == "colorama==0.4.6" and profile not in {"windows_offline", "cp310_windows_compatible"}:
            return False
        if package == "pycparser==3.12" and profile not in {"linux_wsl2", "windows_offline"}:
            return False
        pin = PORTABLE_EXCEPTION_WHEELS[package]
    return (wheel.get("filename"), wheel.get("sha256")) == pin


def reviewed_profile_wheels(audit, lane, expected_edges, count, receipt):
    archive = audit["dependency_wheel_audit"]
    profile = archive["profiles"][lane]
    assert (profile["receipt"], profile["receipt_profile"], profile["wheel_count"]) == (receipt, lane, count)
    wheels = {}
    for group in [*(archive["wheel_groups"][key] for key in profile["wheel_groups"]), profile["native_wheels"]]:
        assert not wheels.keys() & group.keys()
        wheels.update(group)
    assert len(wheels) == count and set(wheels) == {edge[3] for edge in expected_edges}
    for package, wheel in wheels.items():
        name, version = package.split("==")
        filename = wheel["filename"]
        assert filename.startswith(f"{name.replace('-', '_')}-{version}-") and filename.endswith(".whl")
        assert "/" not in filename and "\\" not in filename
        assert re.fullmatch(r"[0-9a-f]{64}", wheel["sha256"])
    return wheels


def test_candidate_source_metadata_preserves_runtime_boundary(audit):
    with (ROOT / "pytest-pqtls" / "pyproject.toml").open("rb") as source:
        metadata = tomllib.load(source)
    project = metadata["project"]
    assert project["name"] == audit["candidate"]["name"] == "pytest-pqtls"
    assert project["version"] == "0.11.0"
    assert audit["candidate"]["version"] == "0.9.1"
    assert project["license"] == audit["candidate"]["license"] == "MIT"
    assert project["license-files"] == ["LICENSE"]
    assert project["requires-python"] == audit["candidate"]["requires_python"] == ">=3.10"
    assert project["dependencies"] == audit["candidate"]["runtime_roots"] == ["pytest>=8", "trustme>=1.2,<2"]
    assert project["optional-dependencies"] == {
        "test": ["httpx>=0.27,<1", "pytest-xdist>=3,<4"],
    }
    assert project["optional-dependencies"]["test"] == audit["candidate"]["test_extra"]
    assert project["entry-points"]["pytest11"] == audit["candidate"]["pytest11"] == {"pqtls": "pytest_pqtls.plugin"}
    requirements = [
        *project["dependencies"], *project["optional-dependencies"]["test"], *metadata["build-system"]["requires"],
    ]
    assert all(Requirement(requirement).name.lower() != "reportlab" for requirement in requirements)


def test_owner_rulings_preserve_default_terms_and_validation_host_boundary(audit):
    policy = audit["policy"]
    assert policy["status"] == "no_p1_license_blockers_in_audited_dependency_projections"
    assert set(policy["allowed_terms"]) == ALLOWED
    assert policy["validation_host_boundary"] == (
        "The host ruling does not exempt bundled runtimes, other host tools or PQ-TLS dependencies "
        "from the exact MIT-or-Apache-2.0 default."
    )
    approved_installations = {"linux_wsl2": "cpython==3.15.0rc2", "windows_offline": "cpython==3.15.0rc3"}
    assert {lane: profile["cpython"]["id"] for lane, profile in audit["profiles"].items()} == approved_installations
    assert policy["owner_decisions"] == {
        "cpython_host": {
            "status": "approved",
            "date": "2026-12-05",
            "ruling": "externally_supplied_validation_hosts_only",
            "approved_installations": approved_installations,
            "identity_receipt": "owner_approved_hosts",
        },
        "exact_package_exceptions": {
            "status": "approved",
            "date": "2026-12-05",
            "ruling": "exact_versions_terms_and_reviewed_wheel_profiles_only",
            "decision_log": "docs/milestones/m02f2dc0b/todo.md#decisions",
            "packages": APPROVED_TERMS,
        },
        "exact_cp310_core_exceptions": {
            "status": "approved",
            "ruling": "python_3_10_core_only_exact_wheels_and_complete_notices",
            "profiles": list(CP310_PROFILES),
            "clean_install_required": True,
            "packages": {package: pin[0] for package, pin in CP310_EXCEPTIONS.items()},
        },
        "cp310_scratch_validation": {
            "status": "approved",
            "ruling": "scratch_validation_only_not_bundling_or_release_approval",
            "windows_host": "cpython==3.10.18",
            "build_backend": "setuptools==84.2.1",
        },
    }
    assert audit["evidence"]["owner_approved_hosts"] == (
        ".temp/m02f2dc0b/test-evidence/m02f2dc0b-P1-T24-owner-approved-hosts.txt"
    )
    assert audit["evidence"]["section_4_provenance_log"] == "docs/milestones/m02f2dc0b/todo.md#progress"
    assert audit["scope"]["release_interpreter_support"] == (
        "not established; review the intended release interpreter separately before any support claim"
    )


@pytest.mark.parametrize((
    "lane", "platform", "host_version", "host_file", "host_digest", "expected_edges", "base_executable",
), [
    ("linux_wsl2", "linux", "3.15.0rc2", "lib/python3.15/LICENSE.txt",
     "b0e25a78cffb43f4d92de8b61ccfa1f1f98ecbc22330b54b5251e7b6ba010231", LINUX_EDGES,
     ("python3.15", "64443a4c92573ae2783a6e1a56faad9d2d7cb4675f62bd0fbef1cf33e1b819f9")),
    ("windows_offline", "win32", "3.15.0rc3", "LICENSE.txt",
     "e745807dbaab26bb1050dc9d12e655ca8d946c38d6cb59a593c2d9557830250c", WINDOWS_EDGES,
     ("python.exe", "d112e690fc5866636ceb9a8e0f080dfeb2a55ee38ba6c23581c87a4e698f72a3")),
])
def test_installed_profile_and_exact_rc_wheel_evidence(
    audit, lane, platform, host_version, host_file, host_digest, expected_edges, base_executable,
):
    assert audit["schema_version"] == 1
    scope = audit["scope"]
    assert scope["evidence_kind"] == "installed_runtime_graph_and_dependency_wheel_inspection"
    assert scope["release_wheel_lock"] == "not produced"
    assert scope["release_candidate_wheel_digest"] == scope["release_candidate_wheel_and_payload"] == "not verified"
    assert scope["candidate_wheel_build_gate"] == "m02f2dc0b-P2-T02"
    assert scope["release_isolated_installed_closure"] == "not verified"
    assert scope["supported_policy_graph"] == "not verified" and scope["release_closure_gate"] == "m02f2dc0b-P2-T06"
    assert scope["publication"] == "separate owner approval required"

    profile = audit["profiles"][lane]
    environment = profile["marker_environment"]
    assert environment == {
        "sys_platform": platform, "platform_python_implementation": "CPython",
        "implementation_name": "cpython", "python_version": "3.15", "python_full_version": host_version,
    }
    assert profile["linked_openssl"]["reported_version"] == "OpenSSL 3.5.9 29 Sep 2026"
    assert profile["linked_openssl"]["artifact_status"] == "unverified_version_only"
    host = profile["cpython"]
    assert host["id"] == f"cpython=={host_version}"
    assert host["terms_present"] == ["PSF-2.0"] and host["status"] == "approved_external_validation_host_only"
    base_file, base_digest = base_executable
    assert host["base_executable"] == {"file": base_file, "sha256": base_digest}
    if lane == "linux_wsl2":
        assert (profile["platform"], profile["architecture"]) == ("Linux/WSL2", "x86_64")
        assert host["provenance"] == {
            "source": "Section 4 uv install on the canonical Linux/WSL2 validation host",
            "platform": "Linux/WSL2 x86_64",
            "install_command": "uv python install --no-bin --no-config --no-progress --color never 3.15.0rc2",
            "section_4_entries": ["Section 4: WSL2 interpreter", "Section 4: editable install and provenance"],
        }
    else:
        assert (profile["platform"], profile["architecture"]) == ("Native Windows", "AMD64")
        assert host["provenance"] == {
            "source": "Existing uv-managed CPython base used by the original Windows offline venv",
            "section_4_entries": ["Section 4: serialized Windows offline control"],
            "runtime_receipt": ".temp/m02f2dc0b/test-evidence/section-4-windows-runtime.txt",
        }
    assert (host["license_file"], host["sha256"]) == (host_file, host_digest)
    assert host["license_heading"] == "PYTHON SOFTWARE FOUNDATION LICENSE VERSION 2"
    assert audit["evidence"][host["license_heading_receipt"]] == (
        ".temp/m02f2dc0b/test-evidence/m02f2dc0b-P1-T24-psf-exact-text.txt"
    )
    assert host["upstream_license_reference"] == (
        "https://docs.python.org/3.15/license.html#python-software-foundation-license-version-2"
    )

    installed = audit["installed_distributions"]
    assert set(installed) == set(REVIEWED)
    wheels = reviewed_profile_wheels(audit, lane, expected_edges, len(expected_edges), "cp315")
    edges = audit["installed_edges"]
    assert len(edges) == len(LINUX_EDGES | WINDOWS_EDGES), "Expected each reviewed installed edge exactly once"
    active_edges = set()
    blockers = set()
    source_name = audit["candidate"]["name"]
    roots = set()
    for edge in edges:
        applies = marker_applies(edge["marker"], environment)
        assert applies is not None, "Required edge has unverified marker evidence"
        if not applies:
            continue
        package = edge["resolved"]
        name, version = package.split("==")
        requirement = Requirement(edge["requirement"])
        assert requirement.name == name and version in requirement.specifier
        if edge["from"] == source_name:
            assert edge["marker"] is None
            roots.add(requirement)
        active_edges.add((edge["from"], edge["requirement"], edge["marker"], package))
        record = installed[package]
        verdict = license_disposition(package, record)
        assert verdict != "unknown" and verdict == record["status"]
        if verdict == "blocked" and not exception_applies(package, record["terms"], lane, wheels[package]):
            blockers.add(package)
        for file in record["license_files"].values():
            assert file["size_bytes"] > 0 and re.fullmatch(r"[0-9a-f]{64}", file["sha256"])
    assert active_edges == expected_edges
    assert roots == set(map(Requirement, audit["candidate"]["runtime_roots"]))
    assert profile["status"] == "dependency_wheels_reviewed_only"
    assert not blockers and profile["dependency_wheel_license_blockers"] == []
    assert installed["colorama==0.4.6"]["metadata_expression"] is None


def test_archive_receipts_and_notice_coverage(audit):
    archive = audit["dependency_wheel_audit"]
    scratch = ".temp/m02f2dc0b/artifacts/t24-wheels.Bvjscg"
    receipts = archive["receipts"]
    assert receipts["cp315"] == {
        "path": f"{scratch}/wheel-inspection.json",
        "sha256": "4b17fbf116bbaf7ae022965d2e77831ab33309f3f05d4918a80d22e3d955c064",
    }
    assert receipts["cp310"] == {
        "path": f"{scratch}/wheel-inspection-cp310-validated.json",
        "sha256": "3328cf5abe5f3241f1a613a203084fd488da5afd14713b32a2bb12fcc5f68355",
    }
    assert {
        field: receipts["cp310_original_export"][field] for field in ("path", "sha256", "status")
    } == {
        "path": f"{scratch}/wheel-inspection-cp310.json",
        "sha256": "3b518c30baa33a67ac224770606b620ef004248bdeca657cf20d02453b57a4e7",
        "status": "retained_for_provenance_only",
    }
    assert set(archive["profiles"]) == set(CFFI_WHEELS)
    rc_wheels = [
        reviewed_profile_wheels(audit, lane, edges, count, "cp315")
        for lane, edges, count in (("linux_wsl2", LINUX_EDGES, 10), ("windows_offline", WINDOWS_EDGES, 11))
    ]
    assert len({(wheel["filename"], wheel["sha256"]) for wheels in rc_wheels for wheel in wheels.values()}) == 13
    assert archive["notice_coverage"]["additional_files"] == {
        "pygments==2.21.0": {
            "pygments-2.21.0.dist-info/licenses/AUTHORS": "71a83872ad82f57be692cf827e048e2cd51d45169cfa1ea3f28706d97a872c0f",
        },
    }


def test_stable_315_cffi_requirement_is_inactive_on_both_rcs(audit):
    edge = audit["dependency_wheel_audit"]["inactive_requirement"]
    assert (edge["from"], edge["requirement"], edge["marker"]) == (
        "cryptography", "cffi>=2.1.1", 'python_full_version >= "3.15" and platform_python_implementation != "PyPy"',
    )
    for profile in audit["profiles"].values():
        assert Version(profile["marker_environment"]["python_full_version"]) < Version("3.15")


def test_python_310_audited_dependency_projections_match_exact_approvals(audit):
    closure = audit["python_3_10_closure"]
    assert closure["status"] == "audited_dependency_projections_cleared"
    assert closure["dependency_wheel_license_blockers"] == []
    assert closure["rejected_original_pin"] == {"package": "pycparser==3.12", "requires_python": ">=3.11"}
    assert "3.10.0" not in SpecifierSet(closure["rejected_original_pin"]["requires_python"])
    fields = ("from", "requirement", "marker", "resolved")
    extra_edges = {tuple(edge[field] for field in fields) for edge in closure["additional_edges"]}
    assert len(closure["additional_edges"]) == len(extra_edges)
    assert extra_edges == {
        ("cryptography", "typing-extensions>=4.13.2", 'python_full_version < "3.11"', "typing-extensions==4.16.0"),
        ("exceptiongroup", "typing-extensions>=4.6.0", 'python_version < "3.13"', "typing-extensions==4.16.0"),
        ("pytest", "exceptiongroup>=1", 'python_version < "3.11"', "exceptiongroup==1.3.2"),
        ("pytest", "tomli>=2", 'python_version < "3.11"', "tomli==2.5.0"),
    }
    replacement = tuple(closure["replacement_edge"][field] for field in fields)
    assert replacement == ("cffi", "pycparser", 'implementation_name != "PyPy"', "pycparser==3.11")
    for _, requirement, _, package in extra_edges | {replacement}:
        name, version = package.split("==")
        edge_requirement = Requirement(requirement)
        assert edge_requirement.name == name and version in edge_requirement.specifier
    for _, _, marker, _ in extra_edges:
        for profile in audit["profiles"].values():
            assert marker_applies(marker, profile["marker_environment"]) is False
        assert marker_applies(marker, {"python_version": "3.10", "python_full_version": "3.10.0"}) is True

    evidence = closure["license_evidence"]
    assert set(evidence) == CP310_EXCEPTIONS.keys() | {"tomli==2.5.0"}
    assert evidence["exceptiongroup==1.3.2"]["metadata_expression"] is None
    assert evidence["exceptiongroup==1.3.2"]["mit_heading_verified"] is True
    assert evidence["exceptiongroup==1.3.2"]["license_classifier"] == "License :: OSI Approved :: MIT License"
    assert evidence["tomli==2.5.0"] == {
        "mit_heading_verified": True, "metadata_expression": "MIT", "selected_terms": "MIT",
        "license_file": "LICENSE", "sha256": "b80816b0d530b8accb4c2211783790984a6e3b61922c2b5ee92f3372ab2742fe",
    }
    assert evidence["pycparser==3.11"]["metadata_expression"] == "BSD-3-Clause"
    assert evidence["typing-extensions==4.16.0"]["metadata_expression"] == "PSF-2.0"
    assert evidence["pycparser==3.11"]["requires_python"] == ">=3.10"
    assert "3.10.0" in SpecifierSet(evidence["pycparser==3.11"]["requires_python"])
    for lane, rc_edges, count in (
        ("cp310_linux_compatible", LINUX_EDGES, 13), ("cp310_windows_compatible", WINDOWS_EDGES, 14),
    ):
        edges = {edge for edge in rc_edges if edge[3] != "pycparser==3.12"} | extra_edges | {replacement}
        wheels = reviewed_profile_wheels(audit, lane, edges, count, "cp310")
        assert len(edges) == closure["validation_results"][lane]["active_edges"] == count + 1
        for package in wheels.keys() & APPROVED_TERMS.keys():
            assert exception_applies(package, REVIEWED[package][0], lane, wheels[package])
        for package, pin in CP310_EXCEPTIONS.items():
            assert exception_applies(package, pin[0], lane, wheels[package], evidence[package])


@pytest.mark.parametrize("package", CP310_EXCEPTIONS)
def test_cp310_exception_rejects_wrong_scope_archive_or_notice(audit, package):
    notice = audit["python_3_10_closure"]["license_evidence"][package]
    wheel = audit["dependency_wheel_audit"]["wheel_groups"]["cp310"][package]
    terms = notice["selected_terms"]
    lane = "cp310_windows_compatible"
    assert not exception_applies(f"{package.split('==')[0]}==0", terms, lane, wheel, notice)
    assert not exception_applies(package, terms, "windows_offline", wheel, notice)
    assert not exception_applies(package, terms, lane, {**wheel, "filename": "other.whl"}, notice)
    assert not exception_applies(package, terms, lane, {**wheel, "sha256": "0" * 64}, notice)
    assert not exception_applies(package, terms, lane, wheel)
    assert not exception_applies(package, terms, lane, wheel, {**notice, "sha256": "0" * 64})
    assert not exception_applies(package, terms, lane, wheel, {**notice, "size_bytes": notice["size_bytes"] - 1})
    assert not exception_applies(package, terms, lane, wheel, {**notice, "whole_notice_required": False})


def test_exceptiongroup_requires_both_mit_and_psf_terms(audit):
    package = "exceptiongroup==1.3.2"
    wheel = audit["dependency_wheel_audit"]["wheel_groups"]["cp310"][package]
    notice = audit["python_3_10_closure"]["license_evidence"][package]
    for incomplete_terms in ("MIT", "PSF-2.0", "MIT OR PSF-2.0"):
        assert not exception_applies(
            package, incomplete_terms, "cp310_windows_compatible", wheel, {**notice, "selected_terms": incomplete_terms},
        )


def test_cp310_diagnostic_build_and_windows_clean_install_evidence(audit):
    closure = audit["python_3_10_closure"]
    build = closure["diagnostic_build"]
    assert build["scope"] == "scratch_diagnostic_only_not_final_candidate"
    assert build["archived_source_revision"] == "ee58032a137cfdecf98ed7037c74b44bcdd6247c156b554fc216ce405a951b1e"
    assert build["toolkit_tree"] == "10df8504c1db601451cb5f3281b738b964e519466b0c32e86c7bad09ec997628"
    assert build["wheel_sha256"] == "70ffedae192e39f4670a2ac7de366a8da7ed534a14ad5c94859ed94b0c031755"
    assert build["wheel_version"] == "0.9.1" and build["payload_entries"] == 39
    assert build["record_verified"] is True and build["venv_changed"] is False
    assert build["wheel_metadata"] == {"license": "MIT", "requires_python": ">=3.10", "extras": ["test"]}
    assert build["backend"] == {
        "id": "setuptools==84.2.1",
        "wheel_sha256": "ca140b45d5325a9478f880e351484f62fef15f336462e449ca0c03c873d589c2",
        "retained_license_notice_files": 17,
        "vendored_notices_included": True,
        "scope": "scratch_build_only_no_core_or_release_backend_approval",
    }

    results = closure["validation_results"]
    assert set(results) == set(CP310_PROFILES)
    assert results["cp310_linux_compatible"] == {
        "status": "cross_target_metadata_only", "wheel_count": 13, "active_edges": 14, "runtime_verified": False,
    }
    windows = results["cp310_windows_compatible"]
    assert windows["status"] == "clean_scratch_diagnostic_install_passed" and windows["exit_code"] == 0
    assert windows["interpreter"] == {
        "id": "cpython==3.10.18",
        "provenance": "existing external uv-managed Windows CPython",
        "base_executable_sha256": "7b10231c6599d3aa0502c1b854076f630ab024d6b3b081ef77266b7baadad407",
        "complete_license_sha256": "886a0ead2d89030ee62dbff52b04e47ab91998341295bb9c56fb952b4e081c7a",
        "scope": "scratch_validation_only",
    }
    assert windows["wheel_lock_json_sha256"] == "b79f7159d098dc58b858c200eba70f8c5f51cf1ffad6a832c9630e611f50f502"
    assert windows["target"] == "fresh_empty_scratch" and windows["package_source"] == "local_wheelhouse_only"
    assert set(windows["install_flags"]) == {"--no-index", "--only-binary=:all:", "--require-hashes", "--ignore-installed"}
    assert windows["dependency_resolution_enabled"] is True and windows["all_notices_matched"] is True
    assert windows["import_isolation_flags"] == ["-I", "-S"] and windows["reportlab_absent"] is True
    assert windows["dependency_distributions"] == 14
    assert windows["installed_distributions"] == windows["third_party_imports_in_target"] == 15
    assert windows["orders"] == {"routes": ["/health", "/orders"], "unresolved": ["ORDER_SERVICE_URL"], "diagnostics": 0}


def test_exception_rejects_unreviewed_version_term_profile_or_wheel(audit):
    archive = audit["dependency_wheel_audit"]
    cffi = archive["profiles"]["linux_wsl2"]["native_wheels"]["cffi==2.1.1"]
    assert exception_applies("cffi==2.1.1", "MIT-0", "linux_wsl2", cffi)
    assert not exception_applies("cffi==2.1.2", "MIT-0", "linux_wsl2", cffi)
    assert not exception_applies("cffi==2.1.1", "MIT", "linux_wsl2", cffi)
    assert not exception_applies("cffi==2.1.1", "MIT-0", "windows_offline", cffi)
    assert not exception_applies("cffi==2.1.1", "MIT-0", "unreviewed", cffi)
    assert not exception_applies("cffi==2.1.1", "MIT-0", "linux_wsl2", {**cffi, "sha256": "0" * 64})
    assert not exception_applies("cffi==2.1.1", "MIT-0", "linux_wsl2", {**cffi, "filename": "other.whl"})
    assert not exception_applies("cffi==2.1.1", "MIT-0", "linux_wsl2", None)
    colorama = archive["wheel_groups"]["windows"]["colorama==0.4.6"]
    assert not exception_applies("colorama==0.4.6", "BSD-3-Clause", "linux_wsl2", colorama)


def test_unreviewed_markers_and_license_digests_are_not_eligible(audit):
    environment = audit["profiles"]["linux_wsl2"]["marker_environment"]
    assert marker_applies('sys_platform == "new-platform"', environment) is None
    assert marker_applies('sys_platform == "win32"', {}) is None
    assert marker_applies('sys_platform == "win32"', {"sys_platform": "new-platform"}) is None
    packages = audit["installed_distributions"]
    pytest_license = packages["pytest==9.2.0"]
    assert license_disposition("pytest==9.2.0", pytest_license) == "eligible"
    pytest_license["license_files"]["LICENSE"]["sha256"] = "0" * 64
    assert license_disposition("pytest==9.2.0", pytest_license) == "unknown"
    trustme = packages["trustme==1.2.1"]
    trustme["license_files"]["LICENSE"]["sha256"] = "0" * 64  # Unknown dual-license notice.
    assert license_disposition("trustme==1.2.1", trustme) == "unknown"
    cffi = packages["cffi==2.1.1"]
    assert cffi["terms"] == "MIT-0" and license_disposition("cffi==2.1.1", cffi) == "blocked"
    cffi["terms"] = "MIT"
    assert license_disposition("cffi==2.1.1", cffi) == "unknown"


class _Closing:
    """A local server that asks for a client certificate, sends no session ticket and closes without an alert."""

    def __init__(self, folder):
        self._pki = PKI(folder)
        self._server = Server(self._pki, "http", tickets=0, hang_up="close")
        self.url, self.ca_file = self._server.url, self._pki["ca.pem"]

    def close(self):
        self._server.__exit__(None, None, None)


@pytest.mark.parametrize("reports", ["0", "1"])
@pytest.mark.parametrize("target", ["hybrid", "nothing-listening", "client-refused", "closed-after-handshake"])
def test_gitlab_job_with_loopback(tmp_path, request, reports, target):
    if sys.platform != "linux":
        pytest.skip("GitLab Bash/TLS control runs on Linux/WSL2, not the Windows offline lane")
    system_path = "/usr/bin:/bin"
    bash = shutil.which("bash", path=system_path)
    wheel_site = os.environ.get("PQTLS_WHEEL_SITE")
    group_aware = hasattr(ssl.SSLContext, "set_groups") and hasattr(ssl.SSLSocket, "group")
    if wheel_site is None and (not bash or not group_aware):
        pytest.skip("source GitLab control needs Bash and a group-aware Python")
    assert bash and group_aware, "The installed Linux control requires Bash and a group-aware Python"

    template = (ROOT / "pytest-pqtls" / "ci" / "gitlab-pqtls.yml").read_text(encoding="utf-8")
    _, opener, literal = template.partition("  script:\n    - |\n")
    literal, closer, _ = literal.partition("\n  artifacts:")
    assert opener and closer and literal.strip()
    if wheel_site is not None:
        assert wheel_site, "PQTLS_WHEEL_SITE is set but empty"
        site = Path(wheel_site).resolve(strict=True)
        launchers = (site / "bin").resolve(strict=True)
        assert launchers.is_relative_to(site)
        for command, module in (("pqtls-check", "probe"), ("pqtls-report", "reporting")):
            launcher = (launchers / command).resolve(strict=True)
            assert launcher.is_relative_to(launchers) and launcher.is_file() and os.access(launcher, os.X_OK)
            assert (site / "pytest_pqtls" / f"{module}.py").resolve(strict=True).is_relative_to(site)
    else:
        # Source-suite controls invoke the same CLI functions, not a fake probe or report.
        site = ROOT / "pytest-pqtls" / "src"
        launchers = tmp_path / "source-only-bin"
        launchers.mkdir()
        for command, module in (("pqtls-check", "probe"), ("pqtls-report", "reporting")):
            wrapper = launchers / command
            wrapper.write_text(
                f'#!/bin/sh\nexec "$PQTLS_TEST_PYTHON" -c '
                f"'from pytest_pqtls.{module} import main\nraise SystemExit(main())' \"$@\"\n",
                encoding="utf-8",
            )
            wrapper.chmod(0o700)

    # The template has no inputs for a client certificate, so the server that demands one refuses the job.
    if target == "closed-after-handshake":
        fixture = _Closing(tmp_path / "pki")
        request.addfinalizer(fixture.close)
    else:
        fixture = request.getfixturevalue("pq_mtls_server" if target == "client-refused" else "pq_tls_server")
    url = urlsplit(fixture.url)
    assert url.scheme == "https" and url.hostname == "127.0.0.1" and url.port
    with socket.socket() as reserved:
        # Keep the unreachable target bound and non-listening for the entire job.
        reserved.bind(("127.0.0.1", 0))
        deployed = (f"https://127.0.0.1:{reserved.getsockname()[1]}" if target == "nothing-listening"
                    else fixture.url)
        env = {
            "PATH": f"{launchers}:{system_path}",
            "HOME": str(tmp_path),
            "TMPDIR": str(tmp_path),
            "PYTHONPATH": str(site),
            "PYTHONNOUSERSITE": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
            "SSL_CERT_FILE": str(fixture.ca_file),
            "DEPLOYED_URL": deployed,
            "PQTLS_SERVICE": "orders",
            "PQTLS_ENVIRONMENT": "test",
            "PQTLS_ENFORCE": "1",
            "PQTLS_REPORTS": reports,
        }
        if wheel_site is None:
            env["PQTLS_TEST_PYTHON"] = sys.executable
        run = subprocess.run(
            [bash, "--noprofile", "--norc", "-c", dedent(literal)],
            cwd=tmp_path, env=env, capture_output=True, text=True, timeout=15,
        )

    # The job's exit is the exit of pqtls-check, 3 for a refused client included.
    expected_exit, expected_result, expected_state = {
        "hybrid": (0, "hybrid", "Hybrid"),
        "nothing-listening": (2, "inconclusive", "Inconclusive"),
        "client-refused": (3, "refused", "Refused"),
        # The handshake completed and the group is known, and the job still fails as inconclusive.
        "closed-after-handshake": (2, "inconclusive", "Inconclusive"),
    }[target]
    assert run.returncode == expected_exit, (run.stdout, run.stderr)
    result = tmp_path / "pqtls-result"
    check_json = (result / "check.json").read_text(encoding="utf-8")
    assert run.stdout.startswith(check_json)
    check = json.loads(check_json)
    assert check["result"] == expected_result
    if target == "nothing-listening":
        assert (check["reason"], check["group"]) == ("connection_error", None)
    else:
        assert check["group"] == "X25519MLKEM768"
    if target == "client-refused":
        assert check["reason"] == "client_certificate_required"
    if target == "closed-after-handshake":
        assert check["reason"] == "closed_after_handshake"
    metrics = (result / "check.prom").read_text(encoding="utf-8")
    assert f'result="{expected_result}"}} 1' in metrics
    assert all(f'result="{other}"}} 1' not in metrics
               for other in {"hybrid", "classical", "inconclusive", "refused"} - {expected_result})

    expected_files = {"check.json", "check.prom"}
    deployment = "pipeline-local-job-local"
    if reports == "1":
        expected_files.add(deployment)
        report_dir = result / deployment
        assert {file.name for file in report_dir.iterdir()} == {"report.html", "report.json"}
        html = (report_dir / "report.html").read_text(encoding="utf-8")
        report = json.loads((report_dir / "report.json").read_text(encoding="utf-8"))
        assert (report["service"], report["environment"], report["deployment"]) == ("orders", "test", deployment)
        states = {panel["key"]: panel["state"] for panel in report["sections"]}
        assert {key: state for key, state in states.items() if key != "probe"} == dict.fromkeys(
            ("fixture", "drift", "collector"), "Missing",
        )
        assert states["probe"] == expected_state
        assert f'>{states["probe"]}</strong>' in html
    assert {file.name for file in result.iterdir()} == expected_files


def test_installed_core_report_without_reportlab(tmp_path):
    wheel_site = os.environ.get("PQTLS_WHEEL_SITE")
    if wheel_site is None:
        pytest.skip("set PQTLS_WHEEL_SITE to test the installed reporter")
    assert wheel_site, "PQTLS_WHEEL_SITE is set but empty"
    site = Path(wheel_site).resolve(strict=True)
    evidence, output = tmp_path / "empty-evidence", tmp_path / "report"
    evidence.mkdir()
    bootstrap = """
import sys
sys.modules["reportlab"] = None
from importlib.metadata import distributions
from pathlib import Path
site = Path(sys.argv.pop(1))
sys.path.insert(0, str(site))
dist, = (dist for dist in distributions(path=[str(site)]) if dist.metadata["Name"] == "pytest-pqtls")
entry, = (ep for ep in dist.entry_points if ep.group == "console_scripts" and ep.name == "pqtls-report")
assert entry.value == "pytest_pqtls.reporting:main"
main = entry.load()
assert Path(sys.modules["pytest_pqtls"].__file__).resolve().is_relative_to(site)
assert Path(sys.modules[entry.module].__file__).resolve().is_relative_to(site)
raise SystemExit(main(sys.argv[1:]))
"""
    run = subprocess.run(
        [sys.executable, "-I", "-S", "-c", bootstrap, str(site),
         "--service", "orders", "--environment", "test", "--deployment", "installed",
         "--artifacts", str(evidence), "--output", str(output)],
        cwd=tmp_path, env={key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR") if key in os.environ},
        capture_output=True, text=True, timeout=10,
    )
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    states = dict.fromkeys(("probe", "fixture", "drift", "collector"), "Missing")
    assert json.loads(run.stdout) == {"written": str(output), "states": states}
    assert {file.name for file in output.iterdir()} == {"report.html", "report.json"}
    assert ">Missing</strong>" in (output / "report.html").read_text(encoding="utf-8")
    report = json.loads((output / "report.json").read_text(encoding="utf-8"))
    assert {panel["key"]: panel["state"] for panel in report["sections"]} == states


def test_explicit_candidate_wheel_payload():
    wheel = os.environ.get("PQTLS_CANDIDATE_WHEEL")
    if wheel is None:
        pytest.skip("set PQTLS_CANDIDATE_WHEEL to inspect the exact candidate archive")
    assert wheel and Path(wheel).is_file()
    source = ROOT / "pytest-pqtls"
    with (source / "pyproject.toml").open("rb") as stream:
        project = tomllib.load(stream)["project"]
    with ZipFile(wheel) as archive:
        files = [member.filename for member in archive.infolist() if not member.is_dir()]
        assert len(files) == len(set(files))
        metadata_path, = (name for name in files if name.endswith(".dist-info/METADATA"))
        info = PurePosixPath(metadata_path).parent
        assert len(info.parts) == 1
        record_path = str(info / "RECORD")
        license_path = str(info / "licenses" / "LICENSE")
        required_info = {str(info / name) for name in ("METADATA", "WHEEL", "entry_points.txt")} | {
            record_path, license_path,
        }
        info_files = {name for name in files if name.startswith(f"{info}/")}
        assert required_info <= info_files <= required_info | {str(info / "top_level.txt")}
        package_files = set(files) - info_files
        module_root = source / "src"
        expected_modules = {
            path.relative_to(module_root).as_posix(): path
            for path in (module_root / "pytest_pqtls").rglob("*.py")
        }
        assert "pytest_pqtls/__init__.py" in expected_modules
        assert package_files == expected_modules.keys()
        for name, path in expected_modules.items():
            assert archive.read(name) == path.read_bytes(), name

        metadata = BytesParser(policy=default).parsebytes(archive.read(metadata_path))
        assert metadata["Name"] == project["name"] and metadata["Version"] == project["version"]
        assert metadata["Requires-Python"] == project["requires-python"]
        assert metadata["License-Expression"] == project["license"] == "MIT"
        assert metadata.get_all("License-File") == project["license-files"] == ["LICENSE"]
        assert metadata.get_all("Provides-Extra") == list(project["optional-dependencies"]) == ["test"]
        assert metadata["Description-Content-Type"] == "text/markdown"
        assert metadata.get_payload(decode=True).decode("utf-8").splitlines() == (
            source / "README.md"
        ).read_text(encoding="utf-8").splitlines()
        requirements = {"core": [], "test": []}
        for text in metadata.get_all("Requires-Dist", []):
            requirement = Requirement(text)
            if requirement.marker is None:
                requirements["core"].append(requirement)
            else:
                assert str(requirement.marker) == 'extra == "test"'
                requirements["test"].append(Requirement(text.partition(";")[0]))
        for group, declared in (("core", project["dependencies"]), ("test", project["optional-dependencies"]["test"])):
            assert len(requirements[group]) == len(declared)
            assert set(requirements[group]) == set(map(Requirement, declared))

        entries = configparser.ConfigParser(interpolation=None)
        entries.read_string(archive.read(str(info / "entry_points.txt")).decode("utf-8"))
        assert set(entries.sections()) == {"console_scripts", "pytest11"}
        assert dict(entries["console_scripts"]) == project["scripts"] == {
            "pqtls-scan": "pytest_pqtls.discovery.scan:main",
            "pqtls-scan-check": "pytest_pqtls.discovery.workflow:main",
            "pqtls-report": "pytest_pqtls.reporting:main",
            "pqtls-run": "pytest_pqtls.runner:main",
            "pqtls-drift": "pytest_pqtls.drift:main",
            "pqtls-check": "pytest_pqtls.probe:main",
        }
        assert dict(entries["pytest11"]) == project["entry-points"]["pytest11"] == {"pqtls": "pytest_pqtls.plugin"}
        assert archive.read(license_path) == (source / "LICENSE").read_bytes()

        rows = list(csv.reader(io.StringIO(archive.read(record_path).decode("utf-8"), newline="")))
        assert len(rows) == len(files) and {row[0] for row in rows} == set(files)
        for name, digest, size in rows:
            if name == record_path:
                assert (digest, size) == ("", "")
            else:
                data = archive.read(name)
                expected = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode("ascii").rstrip("=")
                assert (digest, size) == (f"sha256={expected}", str(len(data)))


@pytest.mark.parametrize(("classical_group", "matches"), [
    ("X25519", True),
    ("x25519", True),
    ("P-256", False),
    (None, False),
])
def test_historical_comparison_matches_classical_group_case(classical_group, matches):
    comparator = runpy.run_path(str(ROOT / "examples/cloud/validate_candidate_demo.py"))
    origin = "https://127.0.0.1:4433"
    report = {
        "schema_version": 1,
        "origin": origin,
        "peer_ip": "127.0.0.1",
        "expectation": "compatible",
        "verdict": "match",
        "exit_code": 0,
        "offers": [
            {"offer": offer, "outcome": "accepted", "version": "TLSv1.3", "group": group}
            for offer, group in (
                ("mixed", "X25519MLKEM768"),
                ("hybrid_only", "X25519MLKEM768"),
                ("classical_only", classical_group),
            )
        ],
    }
    assert comparator["_archive_matches"](report, "compatible", origin, 0) is matches
