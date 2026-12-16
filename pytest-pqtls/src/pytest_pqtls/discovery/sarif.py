"""Render discovery evidence as SARIF without changing the report or its verdict."""
from collections import Counter
import hashlib
import json
from pathlib import PureWindowsPath
from urllib.parse import quote

SCHEMA = "https://docs.oasis-open.org/sarif/sarif/v2.1.0/os/schemas/sarif-schema-2.1.0.json"
FINGERPRINT = "pqtlsFinding/v1"
GITHUB_LINE_HASH = "primaryLocationLineHash"
SOURCE_RULES = {"route": "pqtls.source.route", "outbound": "pqtls.source.outbound"}
UNKNOWN_SOURCE = "pqtls.source.unknown"
NEGOTIATION = "pqtls.endpoint.negotiation"
DIAGNOSTIC = "pqtls.scan.diagnostic"
RULES = {
    SOURCE_RULES["route"]: "HTTP route declaration",
    SOURCE_RULES["outbound"]: "Outbound HTTP client declaration",
    UNKNOWN_SOURCE: "Unrecognized source finding",
    NEGOTIATION: "Mapped endpoint TLS probe",
    DIAGNOSTIC: "Source discovery diagnostic",
}
ANCHOR_FIELDS = ("framework", "declaration", "method", "path_fragment", "origin", "env_key")


def source_uri(path):
    if (not isinstance(path, str) or "\\" in path or "\0" in path or PureWindowsPath(path).drive
            or any(part in ("", ".", "..") for part in path.split("/"))):
        return None
    try:
        return quote(path, safe="/")
    except UnicodeEncodeError:
        return None


def fingerprint(*parts):
    data = json.dumps(parts, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(data.encode("ascii")).hexdigest()


def has_location(uri, line):
    return uri is not None and type(line) is int and line > 0


def result(rule, level, message, properties, *, uri=None, line=None, identity=None):
    entry = {"ruleId": rule, "level": level, "message": {"text": message}, "properties": properties}
    located = has_location(uri, line)
    if uri is not None:
        properties["sourceUri"] = uri
    # A file-only SARIF location may be displayed as line 1 by a consumer.
    if located:
        entry["locations"] = [{"physicalLocation": {
            "artifactLocation": {"uri": uri}, "region": {"startLine": line},
        }}]
    if identity is not None:
        entry["partialFingerprints"] = {FINGERPRINT: identity}
        if located:
            # Use the same stable anchor and occurrence, not the current line number.
            entry["partialFingerprints"][GITHUB_LINE_HASH] = fingerprint(GITHUB_LINE_HASH, identity)
    return entry


def source_evidence(finding, seen):
    rule = SOURCE_RULES.get(finding.get("kind"), UNKNOWN_SOURCE)
    uri = source_uri(finding.get("file"))
    line = finding.get("line")
    anchor = {key: finding[key] for key in ANCHOR_FIELDS if finding.get(key) is not None}
    if finding.get("methods"):
        anchor["methods"] = sorted(set(finding["methods"]))
    identity = None
    if uri is not None and anchor:
        key = fingerprint(rule, uri, anchor)
        seen[key] += 1  # The scanner reports same-file declarations in source order.
        identity = fingerprint(key, seen[key])

    reason = finding.get("unresolved_reason")
    if not reason and rule == SOURCE_RULES["outbound"] and not finding.get("origin") and not finding.get("targets"):
        reason = "env_key_needs_mapping" if finding.get("env_key") else "destination_unresolved"
    if not reason and rule == UNKNOWN_SOURCE:
        reason = "unsupported_finding_kind"
    if not reason and identity is None and not has_location(uri, line):
        reason = "source_location_unavailable"
    properties = {"evidenceKind": "unresolved" if reason else "source-only", **anchor}
    if "targets" in finding:
        properties["targets"] = sorted(set(finding["targets"]))
    message = RULES[rule]
    if anchor.get("framework"):
        message = f"{message} ({anchor['framework']})"
    if anchor.get("path_fragment"):
        message += f": {anchor['path_fragment']}"
    if reason:
        message += f"; unresolved: {reason}"
        properties["reason"] = reason
    return result(rule, "warning" if reason else "note", message, properties,
                  uri=uri, line=line, identity=identity), uri, identity


def observation(target, check, uri, line, source_id):
    state = check.get("result")
    known = state in ("hybrid", "classical", "refused")
    properties = {"evidenceKind": "observed" if known else "unresolved", "target": target}
    for key in ("result", "reason", "group", "alert", "client_certificate"):
        if check.get(key) is not None:
            properties[key] = check[key]
    if not known and not properties.get("reason"):
        properties["reason"] = "observation_unavailable"
    identity = None
    if source_id is not None:
        properties["sourceFinding"] = source_id
        identity = fingerprint(NEGOTIATION, source_id, target)
    message = f"Mapped TLS probe for {target}: {state if known else 'insufficient evidence'}"
    if not known or state == "refused" and properties.get("reason"):
        message += f" ({properties['reason']})"
    return result(NEGOTIATION, "note" if state == "hybrid" else "warning", message, properties,
                  uri=uri, line=line, identity=identity)


def to_sarif(report):
    seen = Counter()
    entries = []
    checks = report.get("endpoint_checks", {})
    for finding in report["findings"]:
        entry, uri, source_id = source_evidence(finding, seen)
        entries.append(entry)
        for target in entry["properties"].get("targets", ()):
            entries.append(observation(target, checks.get(target, {}), uri, finding.get("line"), source_id))
    for diagnostic in report["diagnostics"]:
        reason = diagnostic["reason"]
        entries.append(result(DIAGNOSTIC, "warning", f"Source discovery incomplete: {reason}",
                              {"evidenceKind": "unresolved", "reason": reason},
                              uri=source_uri(diagnostic.get("file")), line=diagnostic.get("line")))
    return {"$schema": SCHEMA, "version": "2.1.0", "runs": [{
        "tool": {"driver": {"name": "PQ-TLS discovery", "rules": [
            {"id": rule, "shortDescription": {"text": description}} for rule, description in RULES.items()
        ]}},
        "results": entries,
        "properties": {key: report[key] for key in ("schema_version", "source_files", "unresolved_findings",
                                                    "unmatched_configured_origins") if key in report},
    }]}
