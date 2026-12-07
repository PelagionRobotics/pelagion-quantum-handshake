"""Compare the explicitly approved historical cloud checker and installed probe on loopback."""

import argparse
from contextlib import contextmanager, redirect_stdout
import csv
from email.parser import BytesHeaderParser
import hashlib
from importlib.machinery import PathFinder
import importlib.metadata as metadata
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import runpy
import selectors
import shutil
import ssl
import stat
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit


_HERE = Path(__file__).resolve().parent
_SCRIPT = Path(__file__).resolve()
_WHEEL = _HERE / "vendor" / "pytest_pqtls-0.8.0-py3-none-any.whl"
_WHEEL_SHA256 = "d0bd53619a941c110ddd6663fb47deb50b1e60c7741ea51e82b8071461da631a"
_ARCHIVE_VERSION = "0.8.0"
_IP = "127.0.0.1"
_HYBRID = "X25519MLKEM768"
_POLICIES = {"compatible": _HYBRID + ":X25519:P-256:P-384", "hybrid-only": _HYBRID}
_TIMEOUT = "4"
_READY_SECONDS = 32
_PROBE_SECONDS = 12
_WIRE_LIMIT = 8192
_REPORT_LIMIT = 64 * 1024
_METADATA_LIMIT = 1024 * 1024
_PACKAGE = "pytest_pqtls/__init__.py"
_PROBE = "pytest_pqtls/probe.py"


def _read(path, limit):
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError("expected a regular file")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("file exceeds comparison limit")
    return raw


def _require_pin():
    if hashlib.sha256(_read(_WHEEL, 16 * 1024 * 1024)).hexdigest() != _WHEEL_SHA256:
        raise ValueError("historical wheel digest does not match the reviewed pin")


def _inside(site, relative):
    path = (site / relative).resolve(strict=True)
    if not path.is_relative_to(site) or not path.is_file():
        raise ValueError("candidate file is outside the installed overlay or is not regular")
    return path


@contextmanager
def _directory(path, *, dir_fd=None):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=dir_fd)
    try:
        yield fd
    finally:
        os.close(fd)


def _metadata_bytes(folder, name, before):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(name, flags, dir_fd=folder), "rb") as stream:
        opened = os.fstat(stream.fileno())
        if (not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1
                or not os.path.samestat(before, opened)):
            raise ValueError("candidate metadata changed during validation")
        raw = stream.read(_METADATA_LIMIT + 1)
    if len(raw) > _METADATA_LIMIT:
        raise ValueError("candidate metadata exceeds comparison limit")
    return raw


def _installed_version(site):
    if not sys.platform.startswith("linux"):
        raise ValueError("candidate metadata validation requires Linux/WSL")
    # Enumerate names only. Do not let importlib.metadata discover candidate
    # records or fall back to another metadata file if one is empty.
    with _directory(site) as root:
        names = [name for name in os.listdir(root)
                 if re.fullmatch(r"pytest_pqtls-.+\.dist-info", name, re.IGNORECASE)]
        if len(names) != 1:
            raise ValueError("candidate-site must contain one pytest_pqtls-*.dist-info directory")
        name, = names
        with _directory(name, dir_fd=root) as folder:
            before = {leaf: os.stat(leaf, dir_fd=folder, follow_symlinks=False) for leaf in ("METADATA", "RECORD")}
            if any(not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 for info in before.values()):
                raise ValueError("candidate METADATA and RECORD must be regular files without links")
            headers = BytesHeaderParser().parsebytes(_metadata_bytes(folder, "METADATA", before["METADATA"]))
            record = _metadata_bytes(folder, "RECORD", before["RECORD"]).decode("utf-8")
    try:
        files = {row[0] for row in csv.reader(record.splitlines(), strict=True) if row}
    except csv.Error as exc:
        raise ValueError("invalid candidate wheel RECORD") from exc
    if (not {_PACKAGE, _PROBE}.issubset(files)
            or {path for path in files if path.endswith(".dist-info/METADATA")} != {f"{name}/METADATA"}):
        raise ValueError("candidate wheel RECORD lacks the expected package or metadata paths")
    versions = headers.get_all("Version", [])
    names = headers.get_all("Name", [])
    if (len(names) != 1 or not isinstance(names[0], str)
            or re.sub(r"[-_.]+", "-", names[0]).lower() != "pytest-pqtls"
            or len(versions) != 1 or not isinstance(versions[0], str)
            or not re.fullmatch(r"[0-9][A-Za-z0-9.+!_-]{0,127}", versions[0])
            or versions[0] == _ARCHIVE_VERSION):
        raise ValueError("invalid candidate name or version")
    return versions[0]


def _installed(path):
    site = Path(path).resolve(strict=True)
    if not site.is_dir():
        raise ValueError("candidate-site must be the verified installed directory")
    package = _inside(site, _PACKAGE)
    probe = _inside(site, _PROBE)
    if package != site / _PACKAGE or probe != site / _PROBE:
        raise ValueError("candidate package and probe must be at their installed paths")
    package_spec = PathFinder.find_spec("pytest_pqtls", [str(site)])
    if package_spec is None or package_spec.origin is None or Path(package_spec.origin) != package:
        raise ValueError("candidate package did not resolve to the overlay's __init__.py")
    package_paths = [Path(p).resolve(strict=True) for p in package_spec.submodule_search_locations or ()]
    if package_paths != [package.parent]:
        raise ValueError("candidate package search paths did not resolve inside the overlay")
    probe_spec = PathFinder.find_spec("pytest_pqtls.probe", [str(p) for p in package_paths])
    if (probe_spec is None or probe_spec.origin is None or probe_spec.submodule_search_locations is not None
            or Path(probe_spec.origin) != probe):
        raise ValueError("candidate probe did not resolve to the overlay's probe.py module")
    return site, _installed_version(site)


def _require_runtime():
    if (not sys.platform.startswith("linux") or not hasattr(ssl.SSLContext, "set_groups")
            or not hasattr(ssl.SSLSocket, "group") or ssl.OPENSSL_VERSION_INFO < (3, 5)):
        raise ValueError("use Linux/WSL with Python TLS group inspection and OpenSSL 3.5+")


def _isolation():
    if not (sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode):
        raise ValueError("comparison children require -I -S -B")


def _archive_spec(name):
    spec = importlib.util.find_spec(name)
    archive = getattr(spec.loader, "archive", None) if spec else None
    if archive is None or Path(archive).resolve(strict=True) != _WHEEL:
        raise ValueError("historical import did not resolve to the pinned wheel")


def _origin(port):
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("invalid loopback port")
    return f"https://{_IP}:{port}"


def _archive_child(cert, key, policy, output):
    _isolation()
    _require_pin()
    sys.path.insert(0, str(_WHEEL))
    _archive_spec("pytest_pqtls")
    _archive_spec("pytest_pqtls.drift")
    if metadata.version("pytest-pqtls") != _ARCHIVE_VERSION:
        raise ValueError("unexpected historical version")
    sys.path.insert(1, str(_HERE))
    from local_demo import local_endpoint

    checker = str(_HERE / "shared" / "cloud_check.py")
    with local_endpoint(cert, key, _POLICIES[policy]) as bound:
        endpoint = urlsplit(bound)
        if endpoint.scheme != "https" or endpoint.hostname not in ("localhost", _IP):
            raise ValueError("unexpected local_demo listener")
        origin = _origin(endpoint.port)
        sys.argv = [checker, origin, "--out", output, "--expect", policy,
                    "--ca-file", cert, "--peer-ip", _IP, "--timeout", _TIMEOUT]
        # Keep stdout reserved for one readiness line, not the checker's path-bearing summary.
        with open(os.devnull, "w", encoding="utf-8") as quiet, redirect_stdout(quiet):
            try:
                runpy.run_path(checker, run_name="__main__")
            except SystemExit as exc:
                code = exc.code
            else:
                raise ValueError("historical checker did not provide an exit code")
        _archive_spec("pytest_pqtls.drift")
        if type(code) is not int:
            raise ValueError("invalid historical exit code")
        print(json.dumps({"port": endpoint.port, "exit_code": code, "version": _ARCHIVE_VERSION}), flush=True)
        # The parent closes this pipe only after the candidate has exited (also on failure).
        sys.stdin.buffer.read(1)


def _candidate_child(overlay, expected_version, cert, port):
    _isolation()
    site, version = _installed(overlay)
    sys.path.insert(0, str(site))
    if version != expected_version:
        raise ValueError("candidate metadata changed after parent validation")
    for name, relative in (("pytest_pqtls", _PACKAGE), ("pytest_pqtls.probe", _PROBE)):
        spec = importlib.util.find_spec(name)
        if (spec is None or spec.origin is None or Path(spec.origin) != _inside(site, relative)
                or (relative == _PROBE and spec.submodule_search_locations is not None)):
            raise ValueError("candidate import did not resolve inside the verified overlay")
    print(json.dumps({"version": version, "module": _PROBE}), flush=True)
    sys.argv = [_PROBE, _origin(int(port)), "--ca-file", cert, "--timeout", _TIMEOUT, "--require-hybrid"]
    runpy.run_module("pytest_pqtls.probe", run_name="__main__", alter_sys=True)


def _certificate(openssl, directory, env):
    cert, key = directory / "cert.pem", directory / "key.pem"
    commands = [
        ["req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
         "-subj", "/CN=T23 synthetic loopback", "-addext", f"subjectAltName=IP:{_IP}",
         "-keyout", str(key), "-out", str(cert)],
        ["verify", "-purpose", "sslserver", "-CAfile", str(cert), "-verify_ip", _IP, str(cert)],
    ]
    for command in commands:
        subprocess.run([openssl, *command], cwd=directory, env=env, shell=False, stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=15)
    return cert, key


@contextmanager
def _child(role, args, directory, env):
    bootstrap = f'import runpy,sys; runpy.run_path(sys.argv[1])["_{role}_child"](*sys.argv[2:])'
    process = subprocess.Popen([sys.executable, "-I", "-S", "-B", "-c", bootstrap, str(_SCRIPT), *map(str, args)],
                               cwd=directory, env=env, shell=False, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL)
    try:
        yield process
    finally:
        process.stdin.close()
        try:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=2)
        finally:
            process.stdout.close()


def _receive(pipe, deadline, *, line=False):
    data = bytearray()
    with selectors.DefaultSelector() as selector:
        selector.register(pipe, selectors.EVENT_READ)
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not selector.select(remaining):
                raise TimeoutError("comparison child output timed out")
            chunk = os.read(pipe.fileno(), min(4096, _WIRE_LIMIT + 1 - len(data)))
            if not chunk:
                if line:
                    raise ValueError("historical child exited without readiness")
                return bytes(data)
            if len(chunk) > _WIRE_LIMIT - len(data):
                raise ValueError("comparison child output exceeded its limit")
            data.extend(chunk)
            if line and b"\n" in chunk:
                if data.count(b"\n") != 1 or not data.endswith(b"\n"):
                    raise ValueError("invalid historical readiness framing")
                return bytes(data)


def _archive_matches(report, policy, origin, code):
    if (not isinstance(report, dict) or report.get("schema_version") != 1 or report.get("origin") != origin
            or report.get("peer_ip") != _IP or report.get("expectation") != policy
            or report.get("verdict") != "match" or report.get("exit_code") != 0 or code != 0):
        return False
    rows = report.get("offers")
    if not isinstance(rows, list) or len(rows) != 3 or not all(isinstance(row, dict) for row in rows):
        return False
    if [row.get("offer") for row in rows] != ["mixed", "hybrid_only", "classical_only"]:
        return False
    mixed, hybrid, classical = rows
    if not all((row.get("outcome"), row.get("version"), row.get("group")) == ("accepted", "TLSv1.3", _HYBRID)
               for row in (mixed, hybrid)):
        return False
    if policy == "hybrid-only":
        return classical.get("outcome") == "rejected"
    group = classical.get("group")
    return (
        (classical.get("outcome"), classical.get("version")) == ("accepted", "TLSv1.3")
        and isinstance(group, str)
        and group.lower() == "x25519"
    )


def _candidate_report(raw):
    report = json.loads(raw)
    if (not isinstance(report, dict) or report.keys() != {"result", "reason", "group", "duration_seconds"}
            or not isinstance(report["result"], str) or not isinstance(report["reason"], str)
            or (report["group"] is not None and not isinstance(report["group"], str))
            or type(report["duration_seconds"]) not in (int, float)
            or not math.isfinite(report["duration_seconds"]) or report["duration_seconds"] < 0):
        raise ValueError("unexpected installed probe report")
    return report


def _compare(site, version, cert, key, policy, scratch, out, env):
    report_dir = scratch / f"{policy}-archive"
    with _child("archive", (cert, key, policy, report_dir), scratch, env) as archive:
        ready = json.loads(_receive(archive.stdout, time.monotonic() + _READY_SECONDS, line=True))
        if (not isinstance(ready, dict) or ready.keys() != {"port", "exit_code", "version"}
                or ready["version"] != _ARCHIVE_VERSION or type(ready["exit_code"]) is not int
                or archive.poll() is not None):
            raise ValueError("invalid historical readiness")
        origin = _origin(ready["port"])
        with _child("candidate", (site, version, cert, ready["port"]), scratch, env) as candidate:
            deadline = time.monotonic() + _PROBE_SECONDS
            raw = _receive(candidate.stdout, deadline)
            code = candidate.wait(timeout=max(0, deadline - time.monotonic()))
        if archive.poll() is not None:
            raise ValueError("historical listener did not stay alive through the candidate probe")
        archive.stdin.close()
        if archive.wait(timeout=6) != 0:
            raise ValueError("historical listener did not shut down cleanly")

    # Copy only the original bounded public reports, never the temporary key or child diagnostics.
    historical = _read(report_dir / "report.json", _REPORT_LIMIT)
    html = _read(report_dir / "report.html", _REPORT_LIMIT)
    archive_report = json.loads(historical)
    out.mkdir()
    (out / "archive.json").write_bytes(historical)
    (out / "archive.html").write_bytes(html)
    header, separator, probe_raw = raw.partition(b"\n")
    if not separator or json.loads(header) != {"version": version, "module": _PROBE}:
        raise ValueError("candidate child did not confirm the expected installed import")
    report = _candidate_report(probe_raw)
    (out / "candidate.json").write_bytes(probe_raw)
    archive_match = _archive_matches(archive_report, policy, origin, ready["exit_code"])
    candidate_match = (code, report["result"], report["reason"], report["group"]) == (0, "hybrid", "negotiated", _HYBRID)
    return {"origin": origin, "archive_exit_code": ready["exit_code"], "candidate_exit_code": code,
            "archive_matrix_matches": archive_match, "candidate_hybrid_matches": candidate_match,
            "match": archive_match and candidate_match}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate-site", required=True, type=Path, help="Verified installed candidate overlay")
    parser.add_argument("--out", required=True, type=Path, help="Fresh directory for public comparison evidence")
    args = parser.parse_args(argv)
    try:
        site, version = _installed(args.candidate_site)
        if os.path.lexists(args.out):
            raise ValueError("choose a fresh output directory")
        _require_runtime()
        openssl = shutil.which("openssl")
        if openssl is None:
            raise ValueError("OpenSSL CLI is unavailable")
        openssl = str(Path(openssl).resolve(strict=True))
        with tempfile.TemporaryDirectory(prefix="pqtls-t23-") as directory:
            scratch = Path(directory).resolve()
            env = {"LANG": "C", "LC_ALL": "C", "HOME": str(scratch), "TMPDIR": str(scratch)}
            cert, key = _certificate(openssl, scratch, env)
            args.out.mkdir(mode=0o700)
            policies = {policy: _compare(site, version, cert, key, policy, scratch, args.out / policy, env)
                        for policy in _POLICIES}
            match = all(row["match"] for row in policies.values())
            summary = {"schema_version": 1, "scope": "owned IPv4 loopback comparison",
                       "archive_version": _ARCHIVE_VERSION, "archive_sha256": _WHEEL_SHA256,
                       "candidate_version": version, "ca_sha256": hashlib.sha256(_read(cert, _REPORT_LIMIT)).hexdigest(),
                       "policies": policies, "match": match}
            (args.out / "comparison.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
            return 0 if match else 1
    except (OSError, ValueError, OverflowError, RecursionError, subprocess.SubprocessError) as exc:
        print(f"comparison incomplete: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
