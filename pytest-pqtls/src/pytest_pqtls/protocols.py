"""Shared evidence, bounded local input and owned loopback TLS upgrades."""

import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import ssl
import stat
import time

from .metrics import classify_group


_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
_DNS_LABEL = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")
JSON_LIMIT = 64 * 1024
_CA_LIMIT = 64 * 1024
_LOOPBACK_TIMEOUT = 5.0


class ProtocolIssue(ValueError):
    """A bounded reason suitable for the public evidence record."""


def new_evidence(protocol, name, *, observer, trust_mode):
    return {
        "schema_version": 1,
        "protocol": protocol,
        "observer": observer,
        "target": {"name": name if _NAME.fullmatch(name) else None, "host": None, "port": None},
        "offered": {"client": None, "server": None},
        "selected": None,
        "completed": False,
        "trust": {"mode": trust_mode, "status": "not_checked", "reference": None},
        "result": "inconclusive",
        "reason": None,
    }


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def read_json(path, *, missing, invalid, too_large):
    try:
        if not stat.S_ISREG(path.stat().st_mode):
            raise ValueError("not a regular file")
        flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
        with os.fdopen(os.open(path, flags | getattr(os, "O_BINARY", 0)), "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode):
                raise ValueError("not a regular file")
            data = stream.read(JSON_LIMIT + 1) if info.st_size <= JSON_LIMIT else None
    except FileNotFoundError as exc:
        raise ProtocolIssue(missing) from exc
    except (OSError, ValueError) as exc:
        raise ProtocolIssue(invalid) from exc
    if data is None or len(data) > JSON_LIMIT:
        raise ProtocolIssue(too_large)
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=_unique_object)
    except (ValueError, RecursionError) as exc:
        raise ProtocolIssue(invalid) from exc


def schema_v1(document):
    return isinstance(document, dict) and type(document.get("schema_version")) is int and document["schema_version"] == 1


def load_configured_target(config_path, evidence):
    name = evidence["target"]["name"]
    if name is None:
        raise ProtocolIssue("unconfigured_target")
    if config_path is None:
        raise ProtocolIssue("missing_protocol_config")
    try:
        path = Path(config_path).resolve()
    except (OSError, ValueError, RuntimeError) as exc:
        raise ProtocolIssue("invalid_protocol_config") from exc
    config = read_json(path, missing="missing_protocol_config", invalid="invalid_protocol_config",
                       too_large="protocol_config_too_large")
    if (not schema_v1(config) or set(config) != {"schema_version", "fixture_root", "targets"}
            or not isinstance(config["targets"], dict)):
        raise ProtocolIssue("invalid_protocol_config")
    if name not in config["targets"]:
        raise ProtocolIssue("unconfigured_target")
    target = config["targets"][name]
    if not isinstance(target, dict) or target.get("protocol") != evidence["protocol"]:
        raise ProtocolIssue("unsupported_target_protocol")
    host, port = target.get("host"), target.get("port")
    if not isinstance(host, str) or not 1 <= len(host) <= 253 or "%" in host:
        raise ProtocolIssue("invalid_protocol_config")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        if not all(_DNS_LABEL.fullmatch(label) for label in host.removesuffix(".").split(".")):
            raise ProtocolIssue("invalid_protocol_config") from None
    if type(port) is not int or not 1 <= port <= 65535:
        raise ProtocolIssue("invalid_protocol_config")
    evidence["target"].update(host=host, port=port)
    return path.parent, config["fixture_root"], target


def local_path(root, relative, *, invalid):
    """Resolve a portable relative path under a configured, canonical root."""
    if not isinstance(relative, str) or not relative or "\\" in relative or ":" in relative:
        raise ProtocolIssue(invalid)
    path = Path(relative)
    if path.is_absolute() or ".." in path.parts:
        raise ProtocolIssue(invalid)
    try:
        path = (root / path).resolve()
    except (OSError, ValueError, RuntimeError) as exc:
        raise ProtocolIssue(invalid) from exc
    if not path.is_relative_to(root):
        raise ProtocolIssue(invalid)
    return path


def remaining(deadline, *, clock=None):
    seconds = deadline - (time.monotonic() if clock is None else clock())
    if seconds <= 0:
        raise TimeoutError
    return seconds


def _loopback(host):
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        raise ProtocolIssue("loopback_address_required") from None
    if ip.version == 4 and ip.is_loopback:
        return socket.AF_INET, str(ip)
    if ip == ipaddress.IPv6Address("::1"):
        return socket.AF_INET6, str(ip)
    raise ProtocolIssue("loopback_address_required")


def _read_ca(config_dir, root, filename):
    root = local_path(config_dir, root, invalid="invalid_fixture_root")
    try:
        if not root.is_dir():
            raise OSError("not a directory")
    except OSError as exc:
        raise ProtocolIssue("invalid_fixture_root") from exc
    path = local_path(root, filename, invalid="invalid_ca_file")
    try:
        if not stat.S_ISREG(path.stat().st_mode):
            raise ValueError("not a regular file")
        flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
        with os.fdopen(os.open(path, flags | getattr(os, "O_BINARY", 0)), "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode):
                raise ValueError("not a regular file")
            data = stream.read(_CA_LIMIT + 1) if info.st_size <= _CA_LIMIT else None
    except (OSError, ValueError) as exc:
        raise ProtocolIssue("invalid_ca_file") from exc
    if data is None or len(data) > _CA_LIMIT:
        raise ProtocolIssue("ca_file_too_large")
    if not data.strip():
        raise ProtocolIssue("invalid_ca_file")
    return data


def _tls_context(ca, groups):
    try:
        # A fresh context has no platform trust roots. Load only the provisioned PEM.
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.verify_mode = ssl.CERT_REQUIRED
        context.check_hostname = True
        context.hostname_checks_common_name = False
        context.verify_flags |= ssl.VERIFY_X509_STRICT
        context.minimum_version = context.maximum_version = ssl.TLSVersion.TLSv1_3
        context.load_verify_locations(cadata=ca.decode("ascii"))
    except (OSError, ValueError) as exc:
        raise ProtocolIssue("local_tls_configuration") from exc
    if context.cert_store_stats()["x509_ca"] <= 0:
        raise ProtocolIssue("invalid_ca_file")
    if not hasattr(context, "set_groups") or not hasattr(ssl.SSLSocket, "group"):
        raise ProtocolIssue("unsupported_runtime")
    try:
        context.set_groups(groups)
    except (OSError, ValueError) as exc:
        raise ProtocolIssue("local_tls_configuration") from exc
    return context


def loopback_evidence(protocol, name):
    evidence = new_evidence(protocol, name, observer="loopback_client", trust_mode="test_ca_ip_san")
    evidence["tls"] = {"state": "not_started", "version": None, "group": None, "group_class": None}
    return evidence


def check_loopback_upgrade(config_path, evidence, *, groups, select_upgrade):
    """Run an adapter's plaintext selection, then verify TLS on the same socket."""
    try:
        config_dir, root, target = load_configured_target(config_path, evidence)
        if target.get("mode") != "loopback":
            raise ProtocolIssue("unsupported_mode")
        if set(target) != {"protocol", "host", "port", "mode", "ca_file"}:
            raise ProtocolIssue("invalid_protocol_config")
        family, host = _loopback(target["host"])
        ca = _read_ca(config_dir, root, target["ca_file"])
        context = _tls_context(ca, groups)
        evidence["trust"]["reference"] = f"SHA256:{hashlib.sha256(ca).hexdigest()}"
        deadline = time.monotonic() + _LOOPBACK_TIMEOUT
        with socket.socket(family, socket.SOCK_STREAM) as raw:
            raw.settimeout(remaining(deadline))
            raw.connect((host, target["port"]))
            evidence["selected"] = select_upgrade(raw, deadline, evidence)
            evidence["tls"]["state"] = "incomplete"
            with context.wrap_socket(raw, server_hostname=host, do_handshake_on_connect=False) as tls:
                tls.settimeout(remaining(deadline))
                tls.do_handshake()
                remaining(deadline)
                evidence["tls"].update(state="completed", version=tls.version())
                evidence["completed"] = True
                evidence["trust"]["status"] = "verified"
                group = tls.group()
                group_class = classify_group(group)
                evidence["tls"].update(group=group, group_class=group_class)
                if group_class == "inconclusive":
                    raise ProtocolIssue("unrecognized_group")
                evidence.update(result="verified_loopback", reason="verified_tls")
    except ProtocolIssue as exc:
        evidence["reason"] = str(exc)
    except ssl.SSLCertVerificationError:
        evidence["trust"]["status"] = "failed"
        evidence["reason"] = "certificate_verification"
    except TimeoutError:
        evidence["reason"] = "timeout"
    except ssl.SSLError:
        evidence["reason"] = "tls_handshake"
    except OSError:
        evidence["reason"] = "connection_error"
    return evidence
