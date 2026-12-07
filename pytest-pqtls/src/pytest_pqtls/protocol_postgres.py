"""PostgreSQL 17 SSLRequest only, stopping before database startup."""

import struct

from .protocols import ProtocolIssue, check_loopback_upgrade, loopback_evidence, remaining


_SSL_REQUEST = struct.pack("!II", 8, 80877103)


def _select_tls(raw, deadline, evidence):
    raw.settimeout(remaining(deadline))
    raw.sendall(_SSL_REQUEST)
    evidence["request"] = "SSLRequest"
    raw.settimeout(remaining(deadline))
    # Read exactly the protocol's selection byte. Any following bytes remain
    # on this socket for TLS; an unauthenticated ErrorMessage is never parsed.
    response = raw.recv(1)
    if response == b"S":
        return "TLS"
    if response == b"N":
        raise ProtocolIssue("upgrade_refused")
    if response == b"E":
        raise ProtocolIssue("unauthenticated_error")
    if not response:
        raise ProtocolIssue("missing_ssl_response")
    raise ProtocolIssue("unexpected_ssl_response")


def check_postgres(name, config_path, *, groups):
    evidence = loopback_evidence("postgres", name)
    evidence["request"] = None
    return check_loopback_upgrade(config_path, evidence, groups=groups, select_upgrade=_select_tls)
