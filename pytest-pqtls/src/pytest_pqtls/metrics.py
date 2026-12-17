"""One bounded-cardinality snapshot per completed check run."""

import os
from pathlib import Path
import re
import tempfile
import time


RESULTS = ("hybrid", "classical", "inconclusive", "refused")
_LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}")


def validate_identity(service, environment):
    for key, value in (("service", service), ("environment", environment)):
        if not value or not _LABEL.fullmatch(value):
            raise ValueError(f"{key} must be a stable 1-63 character identifier "
                             "using letters, digits, dot, underscore or hyphen")


def require_path(option, path):
    """An empty value, for example from an unset shell variable, must not count as an option that is not there."""
    if not path.strip():
        raise ValueError(f"{option} needs the path of a file")


def classify_group(group):
    name = (group or "").lower()
    if name == "x25519mlkem768":
        return "hybrid"
    if name in {"x25519", "prime256v1", "secp256r1", "secp384r1", "p-256", "p-384"}:
        return "classical"
    return "inconclusive"


def write_metrics(path, service, environment, check, counts, elapsed):
    validate_identity(service, environment)
    if check not in {"client_fixture", "deployed_endpoint"}:
        raise ValueError("Unrecognized check type")
    labels = f'service="{service}",environment="{environment}",check="{check}"'
    prefix = "pqtls_last_run_"
    lines = [
        f"# HELP {prefix}observations Number of observations per outcome in the latest run.",
        f"# TYPE {prefix}observations gauge",
    ]
    for result in RESULTS:
        lines.append(f'{prefix}observations{{{labels},result="{result}"}} {counts.get(result, 0)}')
    lines.extend([
        f"# HELP {prefix}timestamp_seconds Unix time at completion of the latest run.",
        f"# TYPE {prefix}timestamp_seconds gauge",
        f"{prefix}timestamp_seconds{{{labels}}} {time.time():.6f}",
        f"# HELP {prefix}duration_seconds Elapsed time of the endpoint probe or pytest session.",
        f"# TYPE {prefix}duration_seconds gauge",
        f"{prefix}duration_seconds{{{labels}}} {elapsed:.6f}",
    ])
    write_textfile(path, lines)


def write_textfile(path, lines, *, create_only=False):
    """Atomically publish a complete snapshot, optionally without replacing an entry."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        pending = Path(handle.name)
    try:
        pending.write_text("\n".join(lines) + "\n", encoding="ascii")
        # Node Exporter's textfile collector may run as a separate user.
        pending.chmod(0o644)
        if create_only:
            # An atomic link cannot replace an entry, even a dangling symlink.
            os.link(pending, path)
        else:
            os.replace(pending, path)
    finally:
        pending.unlink(missing_ok=True)
