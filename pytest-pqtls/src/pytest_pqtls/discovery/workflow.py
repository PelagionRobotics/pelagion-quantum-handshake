"""Scan a repository and test the HTTPS origins mapped to its findings."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path, PurePosixPath
import re
import traceback
from urllib.parse import urlsplit

from .. import client_auth, probe, retries
from ..metrics import require_path
from . import sarif
from .model import https_origin
from .scan import scan_for_cli
from .terminal import Terminal


def strings(value, label):
    if not isinstance(value, list) or not all(isinstance(s, str) and s.strip() for s in value):
        raise ValueError(f"{label} must be a list of non-empty strings")
    return value


def load_targets(filename):
    data = json.loads(Path(filename).read_text(encoding="utf-8"))
    if (not isinstance(data, dict) or set(data) != {"targets"}
            or not isinstance(data["targets"], list) or not data["targets"]):
        raise ValueError("supply a JSON object with a non-empty targets list")
    targets = {}
    base = Path(filename).resolve().parent
    for entry in data["targets"]:
        if not isinstance(entry, dict) or set(entry) - {"origin", "route_roots", "env_keys", *client_auth.FIELDS}:
            raise ValueError("unknown target configuration field")
        origin = https_origin(entry.get("origin"), config=True)
        if origin in targets:
            raise ValueError(f"duplicate target {origin}")
        roots = strings(entry.get("route_roots", []), "route_roots")
        if any(PurePosixPath(s).is_absolute() or ".." in PurePosixPath(s).parts or "\\" in s for s in roots):
            raise ValueError("route_roots must be repository-relative POSIX paths")
        keys = strings(entry.get("env_keys", []), "env_keys")
        if any(not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key) for key in keys):
            raise ValueError("env_keys must contain environment variable names")
        for field in client_auth.FIELDS:
            if field in entry and not isinstance(entry[field], str):
                raise ValueError(f"{field} must be a non-empty string")
        credentials = client_auth.credentials(*(entry.get(field) for field in client_auth.FIELDS))
        if credentials is not None:
            # Relative to the configuration file, like a registry's paths, not the working directory.
            credentials = credentials._replace(cert=str(base / credentials.cert), key=str(base / credentials.key))
        targets[origin] = ([PurePosixPath(s) for s in roots], set(keys), credentials)
    return targets


def match(finding, targets):
    if finding["kind"] == "route":
        file = PurePosixPath(finding["file"])
        matches = [(len(root.parts), origin) for origin, spec in targets.items()
                   for root in spec[0] if file.is_relative_to(root)]
        if matches:
            longest = max(length for length, _ in matches)
            return sorted({origin for length, origin in matches if length == longest}), None
        return [], "route_needs_deployment"
    origin = finding["origin"]
    if origin:
        return ([origin], None) if origin in targets else ([], "origin_not_configured")
    key = finding["env_key"]
    if key:
        matches = [origin for origin, spec in targets.items() if key in spec[1]]
        if len(matches) == 1:
            return matches, None
        return [], "ambiguous_env_mapping" if matches else "env_key_needs_mapping"
    return [], "destination_unresolved"


def run(inventory, targets, ca_file, timeout, policy, *, on_check=None):
    selected, unresolved = set(), 0
    for finding in inventory["findings"]:
        origins, reason = match(finding, targets)
        finding["targets"] = origins
        finding["unresolved_reason"] = reason
        selected.update(origins)
        unresolved += int(bool(reason))
    checks = {}
    for index, origin in enumerate(sorted(selected), 1):
        if on_check is not None:
            on_check(f"TLS check {index}/{len(selected)} | {origin}")
        url = urlsplit(origin)
        credentials = targets[origin][2] if len(targets[origin]) > 2 else None
        extra = {} if credentials is None else {"credentials": credentials}
        observation = retries.retry(
            policy, "probe", lambda: probe.check_endpoint(url.hostname, url.port or 443, ca_file, timeout, **extra),
            lambda item: item[1] if item[0] == "inconclusive" else None,
        )
        checks[origin] = probe.observed(observation)
    inventory.update({"endpoint_checks": checks, "unresolved_findings": unresolved,
                      "unmatched_configured_origins": sorted(targets.keys() - selected)})
    return inventory


def gate(report):
    results = {check["result"] for check in report["endpoint_checks"].values()}
    if (not results or report["diagnostics"] or report["unresolved_findings"]
            or "inconclusive" in results):
        return 2
    if "refused" in results:
        return 3
    return 1 if "classical" in results else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", nargs="?", default=".")
    parser.add_argument("--config", required=True, help="Deployment targets JSON")
    parser.add_argument("--ca-file", help="CA bundle for the configured deployments")
    parser.add_argument("--timeout", type=float, default=5.0)
    parser.add_argument("--require-hybrid", action="store_true", help="Fail on classical, refused or missing evidence")
    retries.add_options(parser)
    parser.add_argument("--no-progress", action="store_true", help="Suppress terminal progress")
    parser.add_argument("--format", choices=("json", "sarif"), default="json", help="Report format (default: json)")
    args = parser.parse_args(argv)
    terminal = Terminal(args.no_progress)
    try:
        if not math.isfinite(args.timeout) or args.timeout <= 0:
            raise ValueError("timeout must be positive and finite")
        if args.ca_file is not None:
            require_path("--ca-file", args.ca_file)
        targets = load_targets(args.config)
        for spec in targets.values():
            client_auth.guard_keylog(spec[2], [("--config", args.config), ("--ca-file", args.ca_file),
                                               ("--retry-config", args.retry_config)])
        policy = retries.load_policy(args.retry_config, args.retries)
        inventory = scan_for_cli(args.repository, terminal)
        report = run(inventory, targets, args.ca_file, args.timeout, policy,
                     on_check=terminal.message if terminal.enabled else None)
        if terminal.enabled:
            counts = Counter(item["result"] for item in report["endpoint_checks"].values())
            refused = f"{counts['refused']} refused | " if counts["refused"] else ""
            terminal.message(f"{counts['hybrid']} hybrid | {counts['classical']} classical | "
                             f"{counts['inconclusive']} inconclusive | {refused}"
                             f"{report['unresolved_findings']} unresolved findings")
        text = json.dumps(sarif.to_sarif(report) if args.format == "sarif" else report, indent=2)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    except Exception:  # Exit 1 means a classical result; an incomplete run exits 2.
        traceback.print_exc()
        return 2
    if not retries.write_report(text):  # An undelivered report is an incomplete run.
        return 2
    return gate(report) if args.require_hybrid else 0


if __name__ == "__main__":
    raise SystemExit(main())
