"""Compare a trusted NGINX baseline with configuration on disk and live TLS behavior."""
import argparse
import errno
import hashlib
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import shutil
import socket
import ssl
import stat
import subprocess
import sys
import time
from urllib.parse import urlsplit

from . import retries
from .metrics import validate_identity, write_textfile

HYBRID = "X25519MLKEM768"
CLASSICAL = "X25519:P-256:P-384"
POLICIES = ("require-hybrid", "prefer-hybrid")
STATES = ("match", "drift", "inconclusive")
DUMP_HEADER = b"# configuration file "
PATH_MARKERS = re.compile(rb":\r?\n|[\0/\\]" if os.sep == "\\" else rb":\r?\n|[\0/]")
ABSENT_PATH = {errno.ENOENT, errno.ENOTDIR, errno.ENAMETOOLONG}


def target(address):
    url = urlsplit(address)
    if (url.scheme != "https" or not url.hostname or url.username is not None
            or url.path not in ("", "/") or url.query or url.fragment):
        raise ValueError("use an HTTPS origin without credentials, path, query or fragment")
    port = url.port if url.port is not None else 443
    if not 1 <= port <= 65535:
        raise ValueError("invalid HTTPS port")
    host = url.hostname.encode("idna").decode("ascii")
    if not host or any(ord(char) < 33 or ord(char) == 127 for char in host):
        raise ValueError("invalid HTTPS hostname")
    return host, port


def config_digest(args):
    command = [args.nginx, "-T", "-e", "stderr", "-c", str(Path(args.config).absolute())]
    if args.prefix:
        command += ["-p", str(Path(args.prefix).absolute())]
    try:
        # Config dumps can contain secrets. Never forward either stream to output.
        run = subprocess.run(command, capture_output=True, timeout=args.timeout)
    except subprocess.TimeoutExpired:
        return None, "nginx_timeout", None
    except OSError:
        return None, "nginx_unavailable", None
    if run.returncode or not run.stdout.startswith(DUMP_HEADER):
        return None, "nginx_config_unreadable_or_invalid", None
    return hashlib.sha256(run.stdout).hexdigest(), "config_read", run.stdout


def possible_multiline_name(dump, start, after_header):
    # Linux open() accepts at most 4095 pathname bytes. Allow up to three
    # further bytes for the dump delimiter; elsewhere this is a probe budget.
    limit = min(len(dump), start + 4095 + 3)
    for match in PATH_MARKERS.finditer(dump, after_header, limit):
        marker = match[0]
        if marker == b"\0":
            return False
        boundary = marker.startswith(b":")
        try:
            name = dump[start:match.start()]
            if boundary:
                # Even an unresolved symlink makes this boundary plausible.
                os.lstat(name)
                return True
            if not stat.S_ISDIR(os.stat(name).st_mode):
                return False
        except OSError as exc:
            if exc.errno not in ABSENT_PATH:
                return True
            if not boundary:
                return False  # No longer candidate can traverse this directory.
        except ValueError:
            return True
    # A boundary beyond the budget is only impossible on the known Linux limit.
    return (sys.platform != "linux" and limit < len(dump)
            and (dump.find(b":\n", limit - 2) != -1 or dump.find(b":\r\n", limit - 2) != -1))


def dump_inputs(dump, main):
    if dump is None:
        return [], False
    starts = [match.start() for match in re.finditer(rb"^" + DUMP_HEADER, dump, re.MULTILINE)]
    complete = bool(starts) and starts[0] == 0
    inputs, seen = [], set()
    for start, end in zip(starts, starts[1:] + [len(dump)]):
        name_start = start + len(DUMP_HEADER)
        header, separator, body = dump[name_start:end].partition(b"\n")
        linefeed = b"\r\n" if header.endswith(b"\r") else b"\n"
        header = header.removesuffix(b"\r")
        if not separator or not header.endswith(b":") or b"\0" in header or b"\r" in header:
            complete = False
            continue
        try:
            path = Path(os.fsdecode(header[:-1]))
            if not path.is_absolute():
                complete = False
                continue
            inputs.append(path)
            if header in seen or (start == 0 and not path.samefile(main)):
                complete = False
            seen.add(header)
            # A header-shaped comment can split a section. Verify each apparent
            # body against its file, including NGINX's trailing linefeed.
            if not body.endswith(linefeed) or not path.is_file():
                complete = False
                continue
            with path.open("rb") as source:
                if source.read(len(body)) != body[:-len(linefeed)]:
                    complete = False
            if complete and possible_multiline_name(dump, name_start, end - len(body)):
                complete = False
        except (OSError, ValueError):
            complete = False
    return inputs, complete


def path_identity(path):
    try:
        canonical = path.resolve()
    except (OSError, RuntimeError, ValueError):
        return path.absolute(), None, False
    try:
        identity = path.stat()
    except FileNotFoundError:
        return canonical, None, True
    except (OSError, ValueError):
        return canonical, None, False
    return canonical, identity, bool(identity.st_ino)


def metrics_create_only(args, dump):
    inputs, complete = dump_inputs(dump, args.config)
    executable = shutil.which(args.nginx)
    must_exist = set(inputs)
    if executable:
        must_exist.add(Path(executable))
    inputs.extend(Path(name) for name in (args.config, args.baseline, args.ca_file, args.retry_config,
                                          executable, args.nginx if os.path.dirname(args.nginx) else None)
                  if name)
    destination, dest_identity, dest_known = path_identity(Path(args.metrics_file))
    for path in inputs:
        canonical, identity, known = path_identity(path)
        if (destination == canonical or canonical in destination.parents
                or (dest_identity is not None and identity is not None
                    and dest_identity.st_ino and identity.st_ino and os.path.samestat(dest_identity, identity))):
            raise PermissionError(errno.EPERM, "metrics destination aliases a protected input")
        complete = complete and known and (identity is not None or path not in must_exist)
    return not (complete and dest_known and executable is not None)


def load_baseline(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if (not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != 1
            or data.get("policy") not in POLICIES or not isinstance(data.get("sha256"), str)
            or not re.fullmatch(r"[a-f0-9]{64}", data["sha256"])
            or not isinstance(data.get("origin"), str)):
        raise ValueError("invalid_baseline")
    target(data["origin"])
    return data


def handshake(host, peer, port, ca, timeout, groups, version):
    try:
        ctx = ssl.create_default_context(cafile=ca)
        ctx.minimum_version = ctx.maximum_version = version
        ctx.set_groups(groups)
    except (OSError, ValueError):
        return {"outcome": "unknown", "reason": "local_tls_configuration"}
    try:
        with socket.create_connection((peer, port), timeout=timeout) as raw:
            with ctx.wrap_socket(raw, server_hostname=host) as tls:
                return {"outcome": "accepted", "group": tls.group(), "version": tls.version()}
    except ssl.SSLCertVerificationError:
        reason = "certificate_verification"
    except ssl.SSLError as exc:
        if exc.reason in {"SSLV3_ALERT_HANDSHAKE_FAILURE", "TLSV1_ALERT_PROTOCOL_VERSION"}:
            return {"outcome": "rejected", "reason": exc.reason}
        reason = "tls_error"
    except TimeoutError:
        reason = "timeout"
    except OSError:
        reason = "connection_error"
    return {"outcome": "unknown", "reason": reason}


def endpoint_result(baseline, args):
    if not hasattr(ssl.SSLSocket, "group") or not hasattr(ssl.SSLContext, "set_groups"):
        return {"status": "inconclusive", "reason": "unsupported_runtime"}
    host, port = target(baseline["origin"])
    def resolve():
        try:
            return args.connect_ip or socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)[0][4][0]
        except (OSError, IndexError):
            return None
    peer = retries.retry(args.retry_policy, "resolve", resolve,
                         lambda addr: None if addr else "name_resolution")
    if peer is None:
        return {"status": "inconclusive", "reason": "name_resolution"}
    strict = baseline["policy"] == "require-hybrid"
    offers = [
        ("hybrid_capable", "*X25519:" + HYBRID, ssl.TLSVersion.TLSv1_3),
        ("classical_only", CLASSICAL, ssl.TLSVersion.TLSv1_3),
    ]
    if strict:
        offers.append(("tls12", CLASSICAL, ssl.TLSVersion.TLSv1_2))
    probes = {}
    for name, groups, ver in offers:
        probes[name] = retries.retry(args.retry_policy, name,
            lambda: handshake(host, peer, port, args.ca_file, args.timeout, groups, ver),
            lambda item: item.get("reason") if item["outcome"] == "unknown" else None)
    states = []
    for name, result in probes.items():
        outcome = result["outcome"]
        if outcome == "unknown":
            state = "inconclusive"
        elif name == "hybrid_capable":
            if outcome == "rejected" or not result.get("group"):
                state = "inconclusive"
            else:
                state = "match" if result["group"].upper() == HYBRID else "drift"
        elif strict:
            state = "drift" if outcome == "accepted" else "match"
        else:
            # A verified hybrid control and a rejected classical offer violate the
            # expected compatibility behavior, even when the underlying cause differs.
            if outcome == "accepted":
                state = "match"
            elif probes["hybrid_capable"]["status"] == "match":
                state = "drift"
            else:
                state = "inconclusive"
        result["status"] = state
        states.append(state)
    return {"status": aggregate(states), "peer": peer, "probes": probes}


def aggregate(states):
    if "drift" in states:
        return "drift"
    if "inconclusive" in states:
        return "inconclusive"
    return "match"


def publish(path, service, environment, findings, *, create_only=False):
    labels = f'service="{service}",environment="{environment}",check="policy_drift"'
    lines = ["# HELP pqtls_policy_drift_state Latest approved-policy check by dimension and outcome.",
             "# TYPE pqtls_policy_drift_state gauge"]
    for dimension, result in findings.items():
        for state in STATES:
            value = int(result["status"] == state)
            lines.append(f'pqtls_policy_drift_state{{{labels},dimension="{dimension}",result="{state}"}} {value}')
    lines += ["# HELP pqtls_last_run_timestamp_seconds Unix time at completion of the latest run.",
              "# TYPE pqtls_last_run_timestamp_seconds gauge",
              f"pqtls_last_run_timestamp_seconds{{{labels}}} {time.time():.6f}"]
    write_textfile(path, lines, create_only=create_only)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--nginx", default="nginx", help="The installed NGINX executable")
    common.add_argument("--config", required=True, help="NGINX main configuration file")
    common.add_argument("--prefix", help="Use the same NGINX prefix as the running instance")
    common.add_argument("--timeout", type=float, default=5, help="NGINX command and per-socket timeout")
    retries.add_options(common)
    commands = parser.add_subparsers(dest="command", required=True)
    capture = commands.add_parser("baseline", parents=[common], help="Print a candidate baseline for review")
    capture.add_argument("--policy", choices=POLICIES, required=True)
    capture.add_argument("--origin", required=True)
    check = commands.add_parser("check", parents=[common], help="Compare against a previously approved baseline")
    check.add_argument("--baseline", required=True)
    check.add_argument("--ca-file")
    check.add_argument("--connect-ip", type=ipaddress.ip_address, help="Pin one replica or origin IP, preserving SNI and hostname verification")
    check.add_argument("--metrics-file")
    check.add_argument("--service", default=os.environ.get("PQTLS_SERVICE"))
    check.add_argument("--environment", default=os.environ.get("PQTLS_ENVIRONMENT"))
    args = parser.parse_args(argv)
    try:
        args.retry_policy = retries.load_policy(args.retry_config, args.retries)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--timeout must be positive and finite")
    if args.command == "baseline":
        try:
            target(args.origin)
        except ValueError as exc:
            parser.error(str(exc))
        digest, reason, _ = retries.retry(args.retry_policy, "config", lambda: config_digest(args), lambda item: item[1])
        if digest is None:
            parser.exit(2, f"Cannot capture baseline: {reason}\n")
        report = json.dumps({"version": 1, "origin": args.origin, "policy": args.policy, "sha256": digest}, indent=2)
        return 0 if retries.write_report(report) else 2
    if args.metrics_file:
        try:
            validate_identity(args.service, args.environment)
        except ValueError as exc:
            parser.error(str(exc))
    if args.connect_ip:
        args.connect_ip = str(args.connect_ip)
    dump = None
    try:
        baseline = load_baseline(args.baseline)
    except (ValueError, OSError):
        findings = {key: {"status": "inconclusive", "reason": "baseline_unreadable_or_invalid"}
                    for key in ("disk", "runtime")}
    else:
        digest, reason, dump = retries.retry(args.retry_policy, "config", lambda: config_digest(args), lambda item: item[1])
        if digest is None:
            disk = {"status": "inconclusive", "reason": reason}
        else:
            matches = digest == baseline["sha256"]
            disk = {"status": "match" if matches else "drift",
                    "reason": "baseline_matches" if matches else "config_digest_changed"}
        findings = {"disk": disk, "runtime": endpoint_result(baseline, args)}
    overall = aggregate([item["status"] for item in findings.values()])
    # The comparison is complete, so the metrics are written even when the report is not.
    written = retries.write_report(json.dumps({"status": overall, **findings}))
    if args.metrics_file:
        try:
            create_only = metrics_create_only(args, dump)
            retries.io_call(args.retry_policy, "metrics", lambda: publish(
                args.metrics_file, args.service, args.environment, findings, create_only=create_only))
        except OSError as exc:
            retries.emit("error", "metrics_write_failed", errno=exc.errno)
            return 2
    if not written:
        return 2
    return {"match": 0, "drift": 1, "inconclusive": 2}[overall]


if __name__ == "__main__":
    raise SystemExit(main())
