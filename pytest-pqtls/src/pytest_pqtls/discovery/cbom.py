"""Export an existing PQ-TLS discovery JSON report as an offline CycloneDX 1.6 CBOM."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path, PureWindowsPath
import re

from ..metrics import classify_group
from . import infra_inventory
from .crypto_inventory import DIGEST_NAMES, HMAC_APIS, source_asset_supported
from .model import https_origin


SCHEMA = "https://cyclonedx.org/schema/bom-1.6.schema.json"
ANCHOR_FIELDS = ("framework", "declaration", "path_fragment", "origin", "env_key")


def compact(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def bom_ref(evidence_kind, component_type, *identity):
    digest = hashlib.sha256(compact([evidence_kind, component_type, *identity]).encode("ascii")).hexdigest()
    return f"pqtls:v1:{evidence_kind}:{digest}"


def pointer(*parts):
    # RFC 6901: in particular, the slashes in an origin belong to one key.
    return "/" + "/".join(str(part).replace("~", "~0").replace("/", "~1") for part in parts)


def properties(fields):
    return [{"name": f"pqtls:{name}", "value": value} for name, value in fields.items()]


def source_file(value):
    if (value and "\\" not in value and not PureWindowsPath(value).drive
            and all(part not in ("", ".", "..") for part in value.split("/"))
            and all(ord(char) >= 32 and ord(char) != 127 for char in value)):
        return value
    return None


def check_origin(value):
    try:
        if https_origin(value, config=True) == value:
            return
    except ValueError:
        pass
    raise ValueError("expected a canonical discovery HTTPS origin")


def records(value, label, fields):
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise ValueError(f"{label} must be a list of objects")
    for item in value:
        if any(item.get(key) is not None and not isinstance(item[key], str) for key in fields):
            raise ValueError(f"{label} text fields must be strings or null")
    return value


def origins(value):
    if not isinstance(value, list):
        raise ValueError("discovery origin lists must be arrays")
    for origin in value:
        check_origin(origin)
    return value


def append_crypto(inventory, components, unresolved):
    if (not isinstance(inventory, dict) or type(inventory.get("schema_version")) is not int
            or inventory["schema_version"] != 1):
        raise ValueError("expected crypto_inventory schema_version 1")
    findings = records(inventory.get("findings"), "crypto findings",
                       ("file", "finding_id", "rule_id", "api", "algorithm", "selector", "evidence_kind", "reason"))
    seen = set()
    for index, row in enumerate(findings):
        ref = pointer("crypto_inventory", "findings", index)
        path, line = source_file(row.get("file")), row.get("line")
        location = {"file": path} if path is not None else {}
        if path is not None and type(line) is int and line > 0:
            location["line"] = line
        identity = row.get("finding_id")
        if identity and re.fullmatch(r"pqtls-crypto/v1:[0-9a-f]{64}", identity):
            if identity in seen:
                raise ValueError("duplicate crypto finding identity")
            seen.add(identity)
        else:
            identity = None
        api, algorithm = row.get("api"), row.get("algorithm")
        if (row.get("evidence_kind") != "source-only" or row.get("reason") == "algorithm_unresolved"
                or not path or not identity
                or not source_asset_supported(row.get("rule_id"), api, algorithm)):
            unresolved(ref, row.get("reason") or "source_crypto_unresolved", **location)
            continue
        selector = row.get("selector")
        expected = f"HMAC-{selector}" if api in HMAC_APIS else selector
        if selector not in DIGEST_NAMES or algorithm != expected:
            unresolved(ref, "source_crypto_selector_unverified", **location)
            continue
        fields = {"evidence:kind": "source-only", "evidence:report-pointer": ref,
                  "source:file": path, "source:api": api, "source:finding-id": identity}
        if "line" in location:
            fields["source:line"] = str(line)
        components.append({
            "type": "cryptographic-asset", "bom-ref": bom_ref("source-only", "cryptographic-asset", identity, algorithm),
            "name": algorithm, "cryptoProperties": {"assetType": "algorithm"}, "properties": properties(fields),
        })
    for index, diagnostic in enumerate(records(inventory.get("diagnostics"), "crypto diagnostics", ("file", "reason"))):
        path = source_file(diagnostic.get("file"))
        unresolved(pointer("crypto_inventory", "diagnostics", index), diagnostic.get("reason") or "scan_diagnostic",
                    **({"file": path} if path is not None else {}))


def infra_location(row):
    context = {"sourceEvidenceKind": "configuration"}
    file, line, document_pointer = row.get("file"), row.get("line"), row.get("pointer")
    if isinstance(file, str) and source_file(file):
        context["file"] = file
        if type(line) is int and line > 0:
            context["line"] = line
    if isinstance(document_pointer, str) and re.fullmatch(r"(?:/(?:[^/~]|~[01])*)+", document_pointer):
        context["documentPointer"] = document_pointer
    return context


def infra_text_fields(row, keys):
    return {key: row[key] for key in keys if isinstance(row.get(key), str)}


def infra_property(template, resource, kind, path):
    resource_type = resource.get("type")
    fields = {
        "terraform": infra_inventory.TF_FIELDS, "opentofu": infra_inventory.TF_FIELDS,
        "cloudformation": infra_inventory.CF_FIELDS, "arm": infra_inventory.ARM_FIELDS,
    }
    if template == "cluster":
        patterns = infra_inventory.CLUSTER_FIELDS.get((resource.get("api_version"), resource_type), ())
    else:
        patterns = fields.get(template, {}).get(resource_type, ())
    return any(
        kind == field_kind and len(path) == len(pattern)
        and all(type(part) is int and part >= 0 if step is None else part == step
                for part, step in zip(path, pattern))
        for pattern, field_kind in patterns
    )


def infra_name_claim(name):
    if not isinstance(name, dict):
        return {}
    claim = infra_text_fields(name, ("status", "reason", "pointer"))
    if claim.get("status") == "literal" and isinstance(name.get("value"), str):
        claim["value"] = name["value"]
    if type(name.get("line")) is int and name["line"] > 0:
        claim["line"] = name["line"]
    return claim


CLUSTER_REASONS = {
    "cluster_template_expression", "cluster_invalid_literal", "cluster_metadata_unavailable", "expected_string",
}
CLUSTER_DIAGNOSTIC_REASONS = {
    "invalid_json", "invalid_utf8", "duplicate_member", "json_size_limit", "json_depth_limit", "json_node_limit",
    "expected_property_array", "expected_property_object", "invalid_source_path",
    "infra_file_count_limit", "infra_total_size_limit",
    "OSError", "PermissionError", "FileNotFoundError", "NotADirectoryError", "IsADirectoryError",
    "BlockingIOError", "InterruptedError", "TimeoutError",
}


def cluster_diagnostic_pointer(document_pointer):
    if not document_pointer:
        return False
    parts = document_pointer.split("/")[1:]
    max_nodes = infra_inventory.MAX_JSON_NODES

    def array_index(part):
        return (len(part) <= len(str(max_nodes)) and re.fullmatch(r"0|[1-9][0-9]*", part)
                and int(part) < max_nodes)

    # Shape diagnostics stop at a container or array entry, before a leaf.
    return any(
        0 < len(parts) < len(steps)
        and all(array_index(part) if step is None else part == step for part, step in zip(parts, steps))
        for fields in infra_inventory.CLUSTER_FIELDS.values() for steps, _ in fields
    )


def cluster_reason(value, fallback):
    return value if isinstance(value, str) and value in CLUSTER_REASONS else fallback


def cluster_metadata_claim(claim, key):
    if not isinstance(claim, dict):
        return {}
    status = claim.get("status")
    if key == "namespace" and status in ("declared", "omitted"):
        safe = {"status": status}
    elif status == "literal":
        safe = infra_inventory.cluster_declaration(claim.get("value"), key)
    elif status == "unresolved":
        safe = {"status": "unresolved", "reason": cluster_reason(claim.get("reason"), "cluster_metadata_unavailable")}
    else:
        return {}
    if claim.get("pointer") == f"/metadata/{key}":
        safe["pointer"] = claim["pointer"]
        if type(claim.get("line")) is int and claim["line"] > 0:
            safe["line"] = claim["line"]
    return safe


def infra_resource_key(context):
    """Return a normalized literal identity for consistency checks."""
    file, template = context.get("file", ""), context.get("format")
    resource = context["resource"]
    resource_type, anchor, name = resource.get("type"), resource.get("anchor"), resource["name"]
    if template == "cluster":
        if (name.get("status") != "literal" or name.get("pointer") != "/metadata/name" or "line" not in name
                or not infra_inventory.cluster_literal_supported("name", name.get("value"))):
            return None
        api_version = resource["api_version"]
        namespace = resource["namespace"]
        if namespace != {"status": "omitted"} and (
            namespace.get("status") != "declared" or namespace.get("pointer") != "/metadata/namespace"
            or "line" not in namespace or (api_version, resource_type) == infra_inventory.CLUSTER_POLICY
        ):
            return None
        return file, template, api_version, resource_type, namespace["status"], name["value"]
    value = name.get("value")
    if (name.get("status") != "literal" or "reason" in name or not isinstance(value, str)
            or not value.strip() or any(ord(char) < 32 or ord(char) == 127 for char in value)):
        return None
    if template in ("terraform", "opentofu"):
        suffix = ".tf.json" if template == "terraform" else ".tofu.json"
        if not file.endswith(suffix) or anchor != pointer("resource", resource_type, value):
            return None
    elif template in ("cloudformation", "arm"):
        if not file.endswith((".cfn.json", ".arm.json")):
            return None
        if template == "cloudformation":
            if anchor != pointer("Resources", value):
                return None
        else:
            if (not anchor or not re.fullmatch(r"/resources/(?:0|[1-9][0-9]*)", anchor)
                    or infra_inventory.reference_reason(value, template)
                    or name.get("pointer") != f"{anchor}/name" or "line" not in name
                    or len(value.split("/")) != 2
                    or any(not part or part != part.strip() or part in (".", "..") for part in value.split("/"))):
                return None
            value = value.casefold()
    else:
        return None
    return file, template, resource_type, value


def infra_cluster_declaration(row, context):
    # Construct only vetted evidence, including for rejected saved rows.
    context["format"] = "cluster"
    document_pointer = context.pop("documentPointer", None)
    resource = row.get("resource")
    if not isinstance(resource, dict):
        resource = {}
    safe = context["resource"] = {
        "name": cluster_metadata_claim(resource.get("name"), "name"),
        "namespace": cluster_metadata_claim(resource.get("namespace"), "namespace"),
    }
    if resource.get("anchor") == "":
        safe["anchor"] = ""
    typed = infra_text_fields(resource, ("api_version", "type"))
    if (typed.get("api_version"), typed.get("type")) in infra_inventory.CLUSTER_FIELDS:
        safe.update(typed)
    kind, path = row.get("kind"), row.get("property_path")
    path_verified = (isinstance(path, list) and all(type(part) in (str, int) for part in path)
                     and infra_property("cluster", safe, kind, path))
    if path_verified:
        context.update(findingKind=kind, propertyPath=path)
        if document_pointer == pointer(*path):
            context["documentPointer"] = document_pointer
    if (row.get("format") != "cluster" or row.get("evidence_kind") != "configuration" or "line" not in context
            or not context["file"].endswith(infra_inventory.CLUSTER_SUFFIX)
            or "anchor" not in safe or "documentPointer" not in context):
        return context, None, None, "configuration_provenance_unverified"

    anchor = (context["file"], "")
    identity = None
    if all(resource.get(key) == safe[key] for key in ("name", "namespace")):
        identity = infra_resource_key(context)
    status = row.get("status")
    if status == "unresolved":
        reason = cluster_reason(row.get("reason"), "configuration_value_unresolved")
        context.update(status="unresolved", declarationReason=reason)
        return context, anchor, identity, reason
    if status != "literal" or row.get("reason") is not None:
        return context, anchor, identity, "configuration_literal_unverified"
    result = infra_inventory.cluster_declaration(row.get("value"), kind)
    context["status"] = result["status"]
    if result["status"] != "literal":
        context["declarationReason"] = result["reason"]
        return context, anchor, identity, result["reason"]
    context["value"] = result["value"]
    if identity is None or "name_ambiguous" in resource:
        return context, anchor, identity, "configuration_resource_name_unresolved"
    return context, anchor, identity, None


def infra_declaration(row):
    context = infra_location(row)
    if row.get("format") == "cluster" or context.get("file", "").endswith(infra_inventory.CLUSTER_SUFFIX):
        return infra_cluster_declaration(row, context)
    context.update(infra_text_fields(row, ("format", "status")))
    if isinstance(row.get("kind"), str):
        context["findingKind"] = row["kind"]
    if isinstance(row.get("reason"), str):
        context["declarationReason"] = row["reason"]
    if context.get("status") == "literal" and type(row.get("value")) in (str, bool):
        context["value"] = row["value"]
    path = row.get("property_path")
    if isinstance(path, list) and all(type(part) in (str, int) for part in path):
        context["propertyPath"] = path
    resource = row.get("resource")
    if not isinstance(resource, dict):
        resource = {}
    name = resource.get("name")
    if not isinstance(name, dict):
        name = {}
    name_context = infra_name_claim(name)
    resource_context = context["resource"] = infra_text_fields(resource, ("type", "anchor"))
    resource_context["name"] = name_context
    ambiguity = resource.get("name_ambiguous")
    if type(ambiguity) is bool:
        resource_context["name_ambiguous"] = ambiguity
    template = context.get("format")
    kind, path = context.get("findingKind"), context.get("propertyPath")
    anchor = resource_context.get("anchor")
    if (row.get("evidence_kind") != "configuration" or "line" not in context or not anchor or not path
            or not infra_property(template, resource_context, kind, path)
            or context.get("documentPointer") != anchor + pointer(*path)):
        return context, None, None, "configuration_provenance_unverified"

    document_anchor = (context["file"], anchor)
    identity = infra_resource_key(context)
    if name.get("reason") is not None:
        identity = None
    if context.get("status") == "unresolved":
        return context, document_anchor, identity, context.get("declarationReason") or "configuration_value_unresolved"
    if (context.get("status") != "literal" or row.get("reason") is not None
            or type(context.get("value")) is not (bool if kind == "encryption_enabled" else str)
            or infra_inventory.reference_reason(context["value"], template)):
        return context, document_anchor, identity, "configuration_literal_unverified"
    if ambiguity is True:
        return context, document_anchor, identity, "configuration_resource_name_ambiguous"
    if identity is None or (template != "arm" and resource.get("name_ambiguous", False) is not False):
        return context, document_anchor, identity, "configuration_resource_name_unresolved"
    if template == "arm" and ambiguity is not False:
        return context, document_anchor, identity, "configuration_resource_name_uniqueness_unverified"
    return context, document_anchor, identity, None


def infra_role(context):
    # A cluster array index is a source coordinate, not a component identity.
    if context["format"] == "cluster":
        return context["findingKind"]
    return tuple(context["propertyPath"])


def append_infra(inventory, components, unresolved):
    if (not isinstance(inventory, dict) or type(inventory.get("schema_version")) is not int
            or inventory["schema_version"] != 1):
        raise ValueError("expected infra_inventory schema_version 1")
    findings = records(inventory.get("findings"), "infrastructure findings", ())
    declarations = [infra_declaration(row) for row in findings]
    types_at_anchor, anchors, names_at_anchor, cluster_claims = {}, {}, {}, {}
    properties_seen = Counter()
    for context, anchor, identity, _ in declarations:
        if anchor is None:
            continue
        # A computed name does not remove a row's typed claim about this position.
        resource = context["resource"]
        types_at_anchor.setdefault(anchor, set()).add((context["format"], resource.get("api_version"), resource["type"]))
        if context["format"] == "cluster":
            # The root has one metadata object, even when either claim is unresolved.
            cluster_claims.setdefault(anchor, set()).add(compact([resource["name"], resource["namespace"]]))
            properties_seen[anchor, infra_role(context)] += 1
        elif identity is not None:
            properties_seen[identity, infra_role(context)] += 1
        if identity is None:
            continue
        anchors.setdefault(identity, set()).add(anchor)
        names_at_anchor.setdefault(anchor, set()).add(identity[-1])

    for index, (context, anchor, identity, reason) in enumerate(declarations):
        ref = pointer("infra_inventory", "findings", index)
        if anchor is not None and (len(types_at_anchor[anchor]) > 1 or len(cluster_claims.get(anchor, ())) > 1):
            unresolved(ref, "configuration_identity_ambiguous", **context)
            continue
        if reason:
            unresolved(ref, reason, **context)
            continue
        resource = context["resource"]
        role = infra_role(context)
        property_owner = anchor if context["format"] == "cluster" else identity
        if (len(anchors[identity]) != 1 or len(names_at_anchor[anchor]) != 1
                or properties_seen[property_owner, role] != 1):
            unresolved(ref, "configuration_identity_ambiguous", **context)
            continue
        kind, value = context["findingKind"], context["value"]
        # The complete typed path and literal are validated above. Hints cannot
        # create an asset; a conflicting hint makes the row inconsistent.
        algorithm = infra_inventory.ALGORITHM_HINTS.get(kind, {}).get(value)
        if "algorithm_hint" in findings[index] and findings[index]["algorithm_hint"] != algorithm:
            unresolved(ref, "configuration_algorithm_hint_inconsistent", **context)
            continue
        fields = {
            "evidence:kind": "configuration", "evidence:report-pointer": ref,
            "source:file": context["file"], "source:line": str(context["line"]),
            "source:json-pointer": context["documentPointer"],
            "configuration:format": context["format"], "configuration:kind": kind,
            "configuration:resource-type": resource["type"], "configuration:resource-anchor": resource["anchor"],
            "configuration:resource-name": resource["name"]["value"],
            "configuration:property-path": compact(context["propertyPath"]),
            "configuration:status": "literal", "configuration:value": compact(value),
        }
        if context["format"] in ("arm", "cluster"):
            fields["configuration:resource-name-pointer"] = resource["name"]["pointer"]
            fields["configuration:resource-name-line"] = str(resource["name"]["line"])
        if context["format"] == "cluster":
            namespace = resource["namespace"]
            fields["configuration:api-version"] = resource["api_version"]
            fields["configuration:namespace-status"] = namespace["status"]
            if namespace["status"] == "declared":
                fields["configuration:namespace-pointer"] = namespace["pointer"]
                fields["configuration:namespace-line"] = str(namespace["line"])
        component_type = "cryptographic-asset" if algorithm else "data"
        component = {
            "type": component_type,
            "bom-ref": bom_ref("configuration", component_type, *identity, role, algorithm),
            "name": algorithm or f"{resource['type']} {kind} declaration",
            "properties": properties(fields),
        }
        if algorithm:
            component["cryptoProperties"] = {"assetType": "algorithm"}
        else:
            component["data"] = [{"type": "configuration", "description": "Declared configuration, not runtime evidence."}]
        components.append(component)

    for index, diagnostic in enumerate(records(inventory.get("diagnostics"), "infrastructure diagnostics", ("reason",))):
        location = infra_location(diagnostic)
        file, reason = diagnostic.get("file"), diagnostic.get("reason")
        if isinstance(file, str) and file.endswith(infra_inventory.CLUSTER_SUFFIX):
            if reason not in CLUSTER_DIAGNOSTIC_REASONS:
                reason = "scan_diagnostic"
            if not cluster_diagnostic_pointer(location.get("documentPointer")):
                location.pop("documentPointer", None)
        unresolved(pointer("infra_inventory", "diagnostics", index), reason or "scan_diagnostic", **location)


def to_cbom(report):
    if (not isinstance(report, dict) or type(report.get("schema_version")) is not int
            or report["schema_version"] != 1 or not isinstance(report.get("source_files"), dict)):
        raise ValueError("expected a PQ-TLS discovery JSON report with schema_version 1")
    findings = records(report.get("findings"), "findings", (*ANCHOR_FIELDS, "kind", "file", "unresolved_reason"))
    diagnostics = records(report.get("diagnostics"), "diagnostics", ("file", "reason"))
    checks = report.get("endpoint_checks", {})
    if not isinstance(checks, dict):
        raise ValueError("endpoint_checks must be an object")

    components, metadata = [], properties({"report:schema-version": "1"})

    def unresolved(ref, reason, **context):
        record = {"evidenceKind": "unresolved", "reportPointer": ref, "reason": reason, **context}
        metadata.append({"name": "pqtls:evidence:unresolved", "value": compact(record)})

    seen, target_refs = Counter(), {}
    for index, finding in enumerate(findings):
        ref = pointer("findings", index)
        path, line, kind = source_file(finding.get("file")), finding.get("line"), finding.get("kind")
        location = {"file": path} if path is not None else {}
        if path is not None and type(line) is int and line > 0:
            location["line"] = line
        mapped = origins(finding.get("targets", []))
        for target_index, target in enumerate(mapped):
            target_refs.setdefault(target, pointer("findings", index, "targets", target_index))
        origin = finding.get("origin")
        if origin is not None:
            check_origin(origin)
        reason = finding.get("unresolved_reason")
        if not reason and kind == "outbound" and not origin and not mapped:
            reason = "env_key_needs_mapping" if finding.get("env_key") else "destination_unresolved"
        if kind not in ("route", "outbound"):
            unresolved(ref, reason or "unsupported_finding_kind", **location)
            continue
        if not path or not finding.get("framework") or not finding.get("declaration"):
            unresolved(ref, reason or "source_location_unavailable", **location)
            continue
        anchor = {key: finding[key] for key in ANCHOR_FIELDS if finding.get(key) is not None}
        # Count identical anchors in report order, even when one occurrence is unresolved.
        key = (kind, path, compact(anchor))
        seen[key] += 1
        if reason:
            unresolved(ref, reason, **location)
            continue
        fields = {"evidence:kind": "source-only", "evidence:report-pointer": ref,
                  "source:file": path, "source:declaration": anchor["declaration"]}
        if "line" in location:
            fields["source:line"] = str(line)
        if "path_fragment" in anchor:
            fields["source:path-fragment"] = anchor["path_fragment"]
        components.append({
            "type": "data", "bom-ref": bom_ref("source-only", "data", *key, seen[key]),
            "name": f"{anchor['framework']} {kind} declaration",
            "data": [{"type": "other", "description": "Source discovery evidence, not an algorithm inventory."}],
            "properties": properties(fields),
        })

    unmatched = origins(report.get("unmatched_configured_origins", []))
    if any(origin in checks or origin in target_refs for origin in unmatched):
        raise ValueError("unmatched_configured_origins overlaps endpoint_checks or mapped targets")
    for origin in checks:
        check_origin(origin)
    for origin, check in sorted(checks.items()):
        records([check], "endpoint_checks", ("result", "reason", "group"))
        ref = pointer("endpoint_checks", origin)
        result, reason, group = check.get("result"), check.get("reason"), check.get("group")
        if (result not in ("hybrid", "classical") or reason != "negotiated"
                or group is None or not group.isascii() or classify_group(group) != result):
            context = {"origin": origin}
            if result is not None:
                context["result"] = result
            if result in ("hybrid", "classical") and reason == "negotiated":
                context["limitation"] = "missing_unsupported_or_inconsistent_group"
            unresolved(ref, reason or "observation_unavailable", **context)
            continue
        components.append({
            "type": "cryptographic-asset",
            "bom-ref": bom_ref("observed", "cryptographic-asset", origin, group.lower()),
            "name": group,
            "cryptoProperties": {"assetType": "algorithm"},
            "properties": properties({
                "evidence:kind": "observed", "evidence:report-pointer": ref, "evidence:reason": reason,
                "tls:origin": origin, "tls:group": group, "tls:result": result,
            }),
        })
    for origin in sorted(target_refs.keys() - checks.keys()):
        unresolved(target_refs[origin], "observation_unavailable", origin=origin)
    for index, origin in enumerate(unmatched):
        unresolved(pointer("unmatched_configured_origins", index), "unmatched_configured_origin", origin=origin)
    for index, diagnostic in enumerate(diagnostics):
        path = source_file(diagnostic.get("file"))
        unresolved(pointer("diagnostics", index), diagnostic.get("reason") or "scan_diagnostic",
                   **({"file": path} if path is not None else {}))
    if "crypto_inventory" in report:
        append_crypto(report["crypto_inventory"], components, unresolved)
    if "infra_inventory" in report:
        append_infra(report["infra_inventory"], components, unresolved)
    return {"$schema": SCHEMA, "bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
            "metadata": {"properties": metadata}, "components": components}


def unique_object(pairs):
    item = {}
    for key, value in pairs:
        if key in item:
            raise ValueError("duplicate key in discovery JSON")
        item[key] = value
    return item


def invalid_constant(_):
    raise ValueError("non-JSON numeric constant in discovery report")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="Saved pqtls-scan or pqtls-scan-check JSON report")
    args = parser.parse_args(argv)
    try:
        report = json.loads(args.report.read_text(encoding="utf-8"), object_pairs_hook=unique_object,
                            parse_constant=invalid_constant)
        bom = to_cbom(report)
    except (OSError, ValueError, RecursionError) as exc:
        parser.error(str(exc))
    print(json.dumps(bom, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
