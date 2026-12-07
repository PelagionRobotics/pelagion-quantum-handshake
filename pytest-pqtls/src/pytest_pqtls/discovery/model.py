"""Public inventory records and normalization of HTTPS origins."""
from dataclasses import dataclass
import ipaddress
import re
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Finding:
    file: str
    line: int
    kind: str
    framework: str
    declaration: str
    path_fragment: str | None = None
    origin: str | None = None
    env_key: str | None = None


def https_origin(value, *, config=False):
    """Keep only the TLS hostname and port. Reject ambiguous authorities."""
    if not isinstance(value, str) or any(c.isspace() or ord(c) < 32 for c in value):
        raise ValueError("invalid HTTPS origin")
    url = urlsplit(value)
    if (url.scheme != "https" or not url.hostname or url.username is not None
            or "\\" in url.netloc or "%" in url.netloc):
        raise ValueError("invalid HTTPS origin")
    if config and (url.path not in ("", "/") or url.query or url.fragment):
        raise ValueError("configured origins must contain only an HTTPS hostname and optional port")
    host = url.hostname.encode("idna").decode("ascii").lower()
    if ":" in host:
        host = f"[{ipaddress.IPv6Address(host).compressed}]"
    elif any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
             for label in host.removesuffix(".").split(".")):
        raise ValueError("invalid hostname in HTTPS origin")
    port = url.port
    if port == 0:
        raise ValueError("invalid port")
    return "https://" + host + (f":{port}" if port not in (443, None) else "")


def source_origin(value):
    try:
        return https_origin(value)
    except (ValueError, UnicodeError):
        return None
