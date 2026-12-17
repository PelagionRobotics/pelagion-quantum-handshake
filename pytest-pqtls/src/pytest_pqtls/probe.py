"""Check one HTTPS endpoint or explicitly check a configured protocol fixture."""

import argparse
import json
import math
import os
import socket
import ssl
import time
from urllib.parse import urlsplit

from . import client_auth, handshake, retries
from .metrics import classify_group, require_path, validate_identity, write_metrics


_TLS_GROUPS = "X25519MLKEM768:X25519:secp256r1:secp384r1"
_HYBRID_ONLY = "X25519MLKEM768"
_MAIL_PROTOCOLS = ("smtp", "imap", "pop3")
_EXITS = {"hybrid": 0, "classical": 1, "inconclusive": 2, "refused": 3}
# --fail-on-drift has a code of its own, so that no exit code of this command has two meanings.
_DRIFT_EXITS = {"none": 0, "server_changed": 4}


class Observation(tuple):
    """(result, reason, group). A refusal adds its alert, a configured certificate whether it was presented."""

    def __new__(cls, result, reason, group, alert=None, client_certificate=None):
        observation = super().__new__(cls, (result, reason, group))
        observation.alert, observation.client_certificate = alert, client_certificate
        return observation


def observed(observation):
    """The JSON fields of one check_endpoint result."""
    result, reason, group = observation
    fields = {"result": result, "reason": reason, "group": group}
    for key in ("alert", "client_certificate"):
        if getattr(observation, key, None) is not None:
            fields[key] = getattr(observation, key)
    return fields


def check_endpoint(host, port, ca_file, timeout, credentials=None, observer=None):
    if (not hasattr(ssl.SSLContext, "set_groups") or not hasattr(ssl.SSLSocket, "group")
            or credentials is not None and not hasattr(ssl.SSLSocket, "client_sigalg")):
        return "inconclusive", "unsupported_runtime", None
    try:
        context = ssl.create_default_context(cafile=ca_file)
        context.minimum_version = context.maximum_version = ssl.TLSVersion.TLSv1_3
        context.set_groups(_TLS_GROUPS)
        # The listener that reads the handshake for the record also shows whether the server asked for a
        # client certificate. A run without a record listens for that alone.
        listener = observer if observer is not None else handshake.Observer()
        listener.attach(context)
    except (OSError, ValueError):
        return "inconclusive", "local_tls_configuration", None
    if credentials is not None:
        problem = client_auth.load(context, credentials)
        if problem is not None:
            return "inconclusive", problem, None
    try:
        with socket.create_connection((host, port), timeout=timeout) as raw:
            started = time.monotonic()
            with context.wrap_socket(raw, server_hostname=host) as tls:
                took = time.monotonic() - started
                group = tls.group()
                delivered = credentials is not None and client_auth.sent(tls)
                alert = None
                # A server that asked for no client certificate cannot refuse one, so its result is not
                # waited for. None means the request could not be seen: then the wait is made.
                if listener.certificate_requested() is not False:
                    try:
                        alert = client_auth.verdict(tls, took, timeout, delivered)
                    except OSError:
                        # Closed, reset, or an alert that refuses nothing. The handshake stands and so
                        # does its group. The server's verdict is missing, so the result is not that group's.
                        return Observation("inconclusive", "closed_after_handshake", group)
                if observer is not None:
                    # A refusal follows a completed handshake, so that handshake is recorded as well.
                    # A connection lost before the server's verdict is not: the run is inconclusive.
                    observer.connected(tls)
                if alert is not None:
                    return Observation("refused", client_auth.refusal(delivered), group, alert)
                result = classify_group(group)
                # not_sent: the server did not ask, or asked but accepts no signature algorithm of the key.
                presented = None if credentials is None else "presented" if delivered else "not_sent"
                return Observation(result, "unrecognized_group" if result == "inconclusive" else "negotiated", group,
                                   client_certificate=presented)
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


def check_hybrid_only(host, port, ca_file, timeout):
    """Offer only the hybrid group, and report whether the endpoint completes that handshake."""
    # No client certificate is presented. TLS 1.3 settles the group before the server looks at the
    # client, so the answer to this offer does not depend on one.
    if not hasattr(ssl.SSLContext, "set_groups") or not hasattr(ssl.SSLSocket, "group"):
        return {"outcome": "unknown", "reason": "unsupported_runtime"}
    try:
        context = ssl.create_default_context(cafile=ca_file)
        context.minimum_version = context.maximum_version = ssl.TLSVersion.TLSv1_3
        context.set_groups(_HYBRID_ONLY)
    except (OSError, ValueError):
        return {"outcome": "unknown", "reason": "local_tls_configuration"}
    try:
        with socket.create_connection((host, port), timeout=timeout) as raw:
            with context.wrap_socket(raw, server_hostname=host) as tls:
                return {"outcome": "accepted", "group": tls.group()}
    except ssl.SSLCertVerificationError:
        reason = "certificate_verification"
    except TimeoutError:
        reason = "timeout"
    except socket.gaierror:
        reason = "dns"
    except ssl.SSLError as exc:
        # This alert is how a server says it shares no group with the offer. Any other TLS failure,
        # and a connection that just closes, does not say why, so it stays unknown.
        if exc.reason == "SSLV3_ALERT_HANDSHAKE_FAILURE":
            return {"outcome": "rejected", "reason": "handshake_failure"}
        reason = "tls_handshake"
    except OSError:
        reason = "connection_error"
    return {"outcome": "unknown", "reason": reason}


def _guard_outputs(args):
    """Refuse an output that would replace another file of this run, before anything connects."""
    # OpenSSL reads its trust roots from the one file the environment names and appends its key log to the other.
    named = [(name, os.environ.get(name) or None) for name in ("SSL_CERT_FILE", "SSLKEYLOGFILE")]
    inputs = [("--ca-file", args.ca_file), ("--retry-config", args.retry_config), *named]
    # The two outputs would replace each other as well. The record may be its own baseline, which is the
    # rolling comparison. The snapshot may not: the baseline would be gone for the next run.
    outputs = [("--write-handshake", args.write_handshake, [("--metrics-file", args.metrics_file)]),
               ("--metrics-file", args.metrics_file, [("--baseline-handshake", args.baseline_handshake)])]
    for output, path, more in outputs:
        for name, other in (*inputs, *more):
            if path is not None and other is not None and client_auth.same_file(path, other):
                raise ValueError(f"{output} must not be the same file as {name}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="One deployed HTTPS URL, or a configured target name with an opt-in protocol")
    parser.add_argument("--protocol", choices=("https", "ssh", *_MAIL_PROTOCOLS, "postgres"), default="https")
    parser.add_argument("--protocol-config", help="Local configuration for an opt-in protocol check")
    parser.add_argument("--service")
    parser.add_argument("--environment")
    parser.add_argument("--metrics-file", help="Atomically write a Prometheus textfile")
    parser.add_argument("--ca-file", help="Private CA bundle for the target, if needed")
    # --c was the shortest form of --ca-file before the client certificate options arrived. It stays one.
    parser.add_argument("--c", dest="ca_file", help=argparse.SUPPRESS)
    client_auth.add_options(parser)
    parser.add_argument("--timeout", type=float, help="HTTPS socket timeout in seconds (default: 5)")
    parser.add_argument("--require-hybrid", action="store_true",
                        help="Exit 1 on classical, 2 on inconclusive, 3 when the server refuses the client")
    # No earlier option starts with b, f, o or w, so every abbreviation that worked before still does.
    parser.add_argument("--write-handshake", metavar="FILE",
                        help="Atomically write what this handshake looked like on the wire")
    parser.add_argument("--baseline-handshake", metavar="FILE",
                        help="Report what changed since the handshake written earlier to FILE")
    parser.add_argument("--fail-on-drift", action="store_true",
                        help="With --baseline-handshake: exit 4 when the server side changed, "
                             "2 when the comparison cannot tell")
    parser.add_argument("--offer-hybrid-only", action="store_true",
                        help="After a classical result, make a second handshake that offers only "
                             "X25519MLKEM768 and report whether the endpoint accepts it")
    retries.add_options(parser)
    args = parser.parse_args(argv)
    https_only = args.require_hybrid or args.fail_on_drift or args.offer_hybrid_only or any(
        value is not None for value in (
            args.service, args.environment, args.metrics_file, args.ca_file, args.timeout,
            args.retry_config, args.retries, args.client_cert, args.client_key, args.client_key_passphrase_env,
            args.write_handshake, args.baseline_handshake))
    if args.protocol == "ssh":
        if https_only:
            parser.error("HTTPS, retry and metrics options do not apply to a recorded SSH check")
        from .protocol_ssh import check_recording

        evidence = check_recording(args.url, args.protocol_config)
        if not retries.write_report(json.dumps(evidence)):
            return 2
        return 0 if evidence["result"] == "verified_recording" else 2
    if args.protocol in _MAIL_PROTOCOLS:
        if https_only:
            parser.error("HTTPS, retry and metrics options do not apply to a loopback mail check")
        from .protocol_mail import check_mail

        evidence = check_mail(args.protocol, args.url, args.protocol_config, groups=_TLS_GROUPS)
        if not retries.write_report(json.dumps(evidence)):
            return 2
        return 0 if evidence["result"] == "verified_loopback" else 2
    if args.protocol == "postgres":
        if https_only:
            parser.error("HTTPS, retry and metrics options do not apply to a loopback PostgreSQL check")
        from .protocol_postgres import check_postgres

        evidence = check_postgres(args.url, args.protocol_config, groups=_TLS_GROUPS)
        if not retries.write_report(json.dumps(evidence)):
            return 2
        return 0 if evidence["result"] == "verified_loopback" else 2
    if args.protocol_config is not None:
        parser.error("--protocol-config is only for opt-in protocol checks")
    if args.fail_on_drift and args.baseline_handshake is None:
        parser.error("--fail-on-drift needs --baseline-handshake")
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
        if args.ca_file is not None:
            require_path("--ca-file", args.ca_file)
        credentials = client_auth.from_args(args)
        client_auth.guard_keylog(credentials, [("--ca-file", args.ca_file), ("--retry-config", args.retry_config),
                                               ("--baseline-handshake", args.baseline_handshake)])
        if args.metrics_file is not None:
            require_path("--metrics-file", args.metrics_file)
            validate_identity(args.service, args.environment)
            client_auth.guard_output(args.metrics_file, credentials, "--metrics-file")
        if args.write_handshake is not None:
            client_auth.guard_output(args.write_handshake, credentials, "--write-handshake")
        # An output replaces whatever is at its path: an input of this run, or its other output.
        _guard_outputs(args)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    extra = {} if credentials is None else {"credentials": credentials}
    observing = args.write_handshake is not None or args.baseline_handshake is not None

    def attempt():
        if not observing:
            return check_endpoint(host, port, args.ca_file, args.timeout, **extra), None
        # Each attempt is a new connection, so it gets its own observer.
        observer = handshake.Observer()
        return check_endpoint(host, port, args.ca_file, args.timeout, observer=observer, **extra), observer

    started = time.monotonic()
    observation, observer = retries.retry(
        policy, "probe", attempt, lambda item: item[0][1] if item[0][0] == "inconclusive" else None)
    elapsed = time.monotonic() - started
    result = observation[0]
    output = {**observed(observation), "duration_seconds": round(elapsed, 6)}
    if args.offer_hybrid_only and result == "classical":
        # This adds evidence beside the finding. The result, the exit code, the metrics and the duration
        # stay those of the first handshake, which is what this client and this endpoint agreed on.
        output["hybrid_only"] = retries.retry(
            policy, "hybrid_only", lambda: check_hybrid_only(host, port, args.ca_file, args.timeout),
            lambda answer: answer["reason"] if answer["outcome"] == "unknown" else None)
    record = None
    if observer is not None:
        record = observer.record(f"[{host}]:{port}" if ":" in host else f"{host}:{port}", _TLS_GROUPS)
    drift = None
    if args.baseline_handshake is not None:
        # Read the earlier run before a write to the same file replaces it.
        drift = output["handshake_drift"] = handshake.compare_file(args.baseline_handshake, record)
    write_failed, pending = False, None
    if args.write_handshake is not None:
        # A run without a handshake has nothing to write. The earlier record stays in place.
        output["handshake_written"] = False
        if record is not None:
            try:
                # The new record waits beside the saved one until this run's finding is out. A comparison
                # with the run before reports a change once, so the earlier record may only go after that.
                pending = handshake.stage(args.write_handshake, record)
                output["handshake_written"] = True
            except (OSError, ValueError) as exc:
                # ValueError is a path that names no file, such as the empty string of an unset variable.
                retries.emit("error", "handshake_write_failed", errno=getattr(exc, "errno", None))
                write_failed = True
    try:
        # The measurement is complete, so the metrics are written even when the report is not.
        written = retries.write_report(json.dumps(output))
    except BaseException:
        if pending is not None:
            handshake.discard(pending)
        raise
    if pending is not None:
        if not written:
            # Nobody received this finding. The earlier record stays, so the next run reports the change.
            handshake.discard(pending)
        else:
            try:
                handshake.commit(pending, args.write_handshake)
            except OSError as exc:
                # The printed finding already says the record was written. This last step fails rarely,
                # for example when another process holds the file open, and is then a failed write.
                retries.emit("error", "handshake_write_failed", errno=exc.errno)
                write_failed = True
    if args.metrics_file is not None:
        try:
            retries.io_call(policy, "metrics", lambda: write_metrics(
                args.metrics_file, args.service, args.environment, "deployed_endpoint", {result: 1}, elapsed))
        except OSError as exc:
            retries.emit("error", "metrics_write_failed", errno=exc.errno)
            return 2
    if not written or write_failed:
        # Like a failed metrics write, these outrank the finding: evidence the caller asked for is missing.
        return 2
    code = _EXITS[result] if args.require_hybrid else 0
    if code == 0 and args.fail_on_drift:
        code = _DRIFT_EXITS.get(drift["status"], 2)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
