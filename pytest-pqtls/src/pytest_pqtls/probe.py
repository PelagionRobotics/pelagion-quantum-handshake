"""Check one HTTPS endpoint or explicitly check a configured protocol fixture."""

import argparse
import json
import math
import os
import socket
import ssl
import time
from urllib.parse import urlsplit

from . import retries
from .metrics import classify_group, validate_identity, write_metrics


_TLS_GROUPS = "X25519MLKEM768:X25519:secp256r1:secp384r1"
_MAIL_PROTOCOLS = ("smtp", "imap", "pop3")


def check_endpoint(host, port, ca_file, timeout):
    if not hasattr(ssl.SSLContext, "set_groups") or not hasattr(ssl.SSLSocket, "group"):
        return "inconclusive", "unsupported_runtime", None
    try:
        context = ssl.create_default_context(cafile=ca_file)
        context.minimum_version = context.maximum_version = ssl.TLSVersion.TLSv1_3
        context.set_groups(_TLS_GROUPS)
    except (OSError, ValueError):
        return "inconclusive", "local_tls_configuration", None
    try:
        with socket.create_connection((host, port), timeout=timeout) as raw:
            with context.wrap_socket(raw, server_hostname=host) as tls:
                group = tls.group()
                result = classify_group(group)
                return result, "unrecognized_group" if result == "inconclusive" else "negotiated", group
    except ssl.SSLCertVerificationError:
        return "inconclusive", "certificate_verification", None
    except TimeoutError:
        return "inconclusive", "timeout", None
    except socket.gaierror:
        return "inconclusive", "dns", None
    except ssl.SSLError:
        return "inconclusive", "tls_handshake", None
    except OSError:
        return "inconclusive", "connection_error", None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="One deployed HTTPS URL, or a configured target name with an opt-in protocol")
    parser.add_argument("--protocol", choices=("https", "ssh", *_MAIL_PROTOCOLS, "postgres"), default="https")
    parser.add_argument("--protocol-config", help="Local configuration for an opt-in protocol check")
    parser.add_argument("--service")
    parser.add_argument("--environment")
    parser.add_argument("--metrics-file", help="Atomically write a Prometheus textfile")
    parser.add_argument("--ca-file", help="Private CA bundle for the target, if needed")
    parser.add_argument("--timeout", type=float, help="HTTPS socket timeout in seconds (default: 5)")
    parser.add_argument("--require-hybrid", action="store_true", help="Exit 1 on classical, 2 on inconclusive")
    retries.add_options(parser)
    args = parser.parse_args(argv)
    if args.protocol == "ssh":
        if args.require_hybrid or any(value is not None for value in (
                args.service, args.environment, args.metrics_file, args.ca_file, args.timeout,
                args.retry_config, args.retries)):
            parser.error("HTTPS, retry and metrics options do not apply to a recorded SSH check")
        from .protocol_ssh import check_recording

        evidence = check_recording(args.url, args.protocol_config)
        if not retries.write_report(json.dumps(evidence)):
            return 2
        return 0 if evidence["result"] == "verified_recording" else 2
    if args.protocol in _MAIL_PROTOCOLS:
        if args.require_hybrid or any(value is not None for value in (
                args.service, args.environment, args.metrics_file, args.ca_file, args.timeout,
                args.retry_config, args.retries)):
            parser.error("HTTPS, retry and metrics options do not apply to a loopback mail check")
        from .protocol_mail import check_mail

        evidence = check_mail(args.protocol, args.url, args.protocol_config, groups=_TLS_GROUPS)
        if not retries.write_report(json.dumps(evidence)):
            return 2
        return 0 if evidence["result"] == "verified_loopback" else 2
    if args.protocol == "postgres":
        if args.require_hybrid or any(value is not None for value in (
                args.service, args.environment, args.metrics_file, args.ca_file, args.timeout,
                args.retry_config, args.retries)):
            parser.error("HTTPS, retry and metrics options do not apply to a loopback PostgreSQL check")
        from .protocol_postgres import check_postgres

        evidence = check_postgres(args.url, args.protocol_config, groups=_TLS_GROUPS)
        if not retries.write_report(json.dumps(evidence)):
            return 2
        return 0 if evidence["result"] == "verified_loopback" else 2
    if args.protocol_config is not None:
        parser.error("--protocol-config is only for opt-in protocol checks")
    if args.service is None:
        args.service = os.environ.get("PQTLS_SERVICE")
    if args.environment is None:
        args.environment = os.environ.get("PQTLS_ENVIRONMENT")
    if args.timeout is None:
        args.timeout = 5.0
    try:
        policy = retries.load_policy(args.retry_config, args.retries)
        target = urlsplit(args.url)
        if target.scheme != "https" or not target.hostname or target.username is not None:
            raise ValueError("Supply an HTTPS URL without embedded credentials")
        host = target.hostname.encode("idna").decode("ascii")
        if any(ord(c) < 33 or ord(c) == 127 for c in host):
            raise ValueError("Invalid HTTPS hostname")
        port = target.port if target.port is not None else 443
        if not 1 <= port <= 65535 or not math.isfinite(args.timeout) or args.timeout <= 0:
            raise ValueError("Supply a valid port and a positive finite timeout")
        if args.metrics_file:
            validate_identity(args.service, args.environment)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    started = time.monotonic()
    result, reason, group = retries.retry(
        policy, "probe", lambda: check_endpoint(host, port, args.ca_file, args.timeout),
        lambda item: item[1] if item[0] == "inconclusive" else None,
    )
    elapsed = time.monotonic() - started
    # The measurement is complete, so the metrics are written even when the report is not.
    written = retries.write_report(json.dumps({"result": result, "reason": reason, "group": group,
                                               "duration_seconds": round(elapsed, 6)}))
    if args.metrics_file:
        try:
            retries.io_call(policy, "metrics", lambda: write_metrics(
                args.metrics_file, args.service, args.environment, "deployed_endpoint", {result: 1}, elapsed))
        except OSError as exc:
            retries.emit("error", "metrics_write_failed", errno=exc.errno)
            return 2
    if not written:
        return 2
    return {"hybrid": 0, "classical": 1, "inconclusive": 2}[result] if args.require_hybrid else 0


if __name__ == "__main__":
    raise SystemExit(main())
