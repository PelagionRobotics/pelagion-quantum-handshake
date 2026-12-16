"""Bounded retry policies for individual TLS checks and supporting operations."""
import json
import os
from pathlib import Path
import random
import sys
import time

# Only retry transient operational failures. A TLS decision is evidence. A connection that ended
# before the server's verdict carries no decision, so it is tried again like one that never opened.
REASONS = {"timeout", "dns", "name_resolution", "connection_error", "closed_after_handshake", "nginx_timeout",
           "io_transient", "helper_timeout", "helper_busy"}
OPERATIONS = {"probe", "hybrid_only", "config", "resolve", "hybrid_capable", "classical_only", "tls12",
              "metrics", "helper_start"}
DEFAULT = {"retries": 0, "delay": 0.25, "factor": 2, "cap": 10, "jitter": 0}
KEYS = set(DEFAULT) | {"reason_limits", "operations"}


def emit(level, code, **fields):
    """Log one JSON line on stderr, best effort: never raises OSError, so it cannot change a result."""
    if sys.stderr is None:
        return  # Stderr is closed; print(file=None) would write into the report on stdout.
    try:
        print(json.dumps({"level": level, "code": code, **fields}), file=sys.stderr, flush=True)
    except OSError:
        _to_null(sys.stderr)  # So the flush at exit cannot fail and turn the exit code into 120.


def write_report(text):
    """Print a report on stdout and flush it. Return False if stdout cannot take it.

    A report that was not delivered is an incomplete run, so the caller exits 2.
    After a failed write, descriptor 1 of the process (and 2, if stderr failed too) is the
    null device, so use this for a command's final report, not where the caller goes on printing.
    """
    try:
        print(text, flush=True)
        return True
    except OSError as exc:
        failure = exc
    # Python flushes stdout again at exit; send what is left to the null device so that
    # flush cannot fail and turn the exit code into 120.
    _to_null(sys.stdout)
    emit("error", "report_write_failed", errno=failure.errno)  # Sends stderr to null if it fails too.
    return False


def _to_null(stream):
    try:
        null = os.open(os.devnull, os.O_WRONLY)
        try:
            os.dup2(null, stream.fileno())
        finally:
            os.close(null)
    except (AttributeError, OSError, ValueError):
        pass  # No real descriptor behind the stream, as under pytest's capture.


def merge(*layers):
    """Later scopes override the supplied keys, retaining other nested settings."""
    out = {}
    for layer in layers:
        if not isinstance(layer, dict):
            raise ValueError("policy must be an object")
        for key, value in layer.items():
            if isinstance(value, dict) and isinstance(out.get(key), dict):
                out[key] = merge(out[key], value)
            else:
                out[key] = value
    return out


def count(value):
    return type(value) is int and value >= 0


def validate(policy, nested=False):
    if not isinstance(policy, dict) or set(policy) - (KEYS - ({"operations"} if nested else set())):
        raise ValueError("unknown retry setting")
    if "retries" in policy and not count(policy["retries"]):
        raise ValueError("retries must be a nonnegative integer")
    for key in ("delay", "factor", "cap", "jitter"):
        if key in policy:
            n = policy[key]
            if type(n) not in (int, float) or not 0 <= n <= sys.float_info.max or n < (1 if key == "factor" else 0):
                raise ValueError(f"invalid retry {key}")
            if key in {"delay", "cap"} and n > 2**31 - 1:
                raise ValueError(f"{key} exceeds the supported timer range")
            if key == "jitter" and n > 1:
                raise ValueError("jitter must be in [0,1]")
    limits = policy.get("reason_limits", {})
    if not isinstance(limits, dict) or set(limits) - REASONS or any(not count(n) for n in limits.values()):
        raise ValueError("invalid per-reason retry limit")
    ops = policy.get("operations", {})
    if not isinstance(ops, dict) or set(ops) - OPERATIONS:
        raise ValueError("invalid retry operation")
    for settings in ops.values():
        validate(settings, nested=True)
    return policy


def add_options(parser):
    parser.add_argument("--retry-config", help="JSON retry policy file")
    parser.add_argument("--retries", type=int, help="Override the retry count for every operation")


def load_policy(filename=None, override=None):
    try:
        base = validate(json.loads(os.environ.get("PQTLS_RETRY_JSON", "{}")))
    except ValueError as exc:
        raise ValueError(f"PQTLS_RETRY_JSON: {exc}") from exc
    if filename:
        base = merge(base, validate(json.loads(Path(filename).read_text(encoding="utf-8"))))
    if override is not None:
        base = merge(base, {"retries": override, "operations": {
            name: {"retries": override} for name in base.get("operations", {})
        }})
    return validate(base)


def retry(policy, operation, call, reason):
    cfg = merge(DEFAULT, policy, policy.get("operations", {}).get(operation, {}))
    used = {}
    delay = float(min(cfg["delay"], cfg["cap"]))
    for index in range(cfg["retries"] + 1):
        value = call()
        error = reason(value)
        if error not in REASONS:
            return value
        limit = cfg.get("reason_limits", {}).get(error, cfg["retries"])
        if index == cfg["retries"] or used.get(error, 0) >= limit:
            emit("error", "retries_exhausted", operation=operation, reason=error, attempts=index + 1)
            return value
        used[error] = used.get(error, 0) + 1
        wait = delay * (1 - cfg["jitter"] * random.random())
        emit("warning", "retry_scheduled", operation=operation, reason=error,
             attempt=index + 1, next_attempt=index + 2, delay_seconds=wait)
        if wait:
            time.sleep(wait)
        delay = min(cfg["cap"], delay * cfg["factor"])


def io_call(policy, operation, call):
    """Retry only explicitly transient OS exceptions. Other errors retain their cause."""
    import errno
    def invoke():
        try:
            return (call(), None)
        except OSError as exc:
            return (None, exc)
    def classify(pair):
        exc = pair[1]
        if exc is not None and exc.errno in {errno.EAGAIN, errno.EBUSY, errno.EINTR, errno.ETIMEDOUT}:
            return "io_transient"
        return None
    value, exc = retry(policy, operation, invoke, classify)
    if exc is not None:
        raise exc
    return value
