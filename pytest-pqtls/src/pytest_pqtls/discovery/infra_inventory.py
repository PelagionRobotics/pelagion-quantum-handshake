"""Inert, per-file inventory of selected typed infrastructure JSON declarations.

``inventory(file, source)`` takes a repository-relative POSIX path and decoded
JSON text. Findings locate actual property keys, not computed values. Resource
anchors and property pointers are document JSON Pointers; property paths are
relative to the resource and may contain integer array indices.
"""
from collections import Counter
import json
from pathlib import PureWindowsPath
import re

MAX_JSON_BYTES = 1024 * 1024
MAX_JSON_DEPTH = 64
MAX_JSON_NODES = 30_000
CLOUD_SUFFIXES = (".tf.json", ".tofu.json", ".cfn.json", ".arm.json")
CLUSTER_SUFFIX = ".k8s.json"
INFRA_SUFFIXES = (*CLOUD_SUFFIXES, CLUSTER_SUFFIX)
WHITESPACE = re.compile(r"[ \t\r\n]*")
TF_OPENERS = re.compile(r"\$\$\{|%%\{|\$\{|%\{")
ARM_SCHEMA = re.compile(r"https://schema\.management\.azure\.com/schemas/"
                        r"\d{4}-\d{2}-\d{2}/deploymentTemplate\.json#?")

TF_FIELDS = {
    "google_compute_ssl_policy": ((("post_quantum_key_exchange",), "tls_policy"),),
    "google_compute_target_https_proxy": ((("ssl_policy",), "tls_policy_reference"),),
    "aws_ebs_volume": ((("encrypted",), "encryption_enabled"), (("kms_key_id",), "kms_key_reference")),
}
CF_FIELDS = {
    "AWS::ElasticLoadBalancingV2::Listener": (
        (("Properties", "SslPolicy"), "tls_policy"),
        (("Properties", "Certificates", None, "CertificateArn"), "certificate_reference"),
    ),
    "AWS::KMS::Key": ((("Properties", "KeySpec"), "kms_key_spec"),),
}
ARM_FIELDS = {
    "Microsoft.Cdn/profiles/customDomains": (
        (("properties", "tlsSettings", "serverTlsGroupPolicy"), "tls_policy"),
    ),
    "Microsoft.KeyVault/vaults/keys": ((("properties", "kty"), "kms_key_type"),),
}
CLUSTER_POLICY = ("policy.sigstore.dev/v1beta1", "ClusterImagePolicy")
DNS_LABEL = r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?"
CLUSTER_REFERENCE_ROLES = {
    "name", "ingress_tls_secret_reference", "certificate_issuer_name",
    "gateway_tls_credential_reference", "image_policy_key_reference",
}
CLUSTER_LABEL_ROLES = {
    "gateway_tls_mode", "certificate_private_key_algorithm", "image_policy_hash_algorithm",
}
CLUSTER_FIELDS = {
    ("networking.k8s.io/v1", "Ingress"): (
        (("spec", "tls", None, "secretName"), "ingress_tls_secret_reference"),
    ),
    ("cert-manager.io/v1", "Certificate"): (
        (("spec", "issuerRef", "name"), "certificate_issuer_name"),
        (("spec", "issuerRef", "kind"), "certificate_issuer_kind"),
        (("spec", "privateKey", "algorithm"), "certificate_private_key_algorithm"),
    ),
    ("networking.istio.io/v1", "Gateway"): (
        (("spec", "servers", None, "tls", "mode"), "gateway_tls_mode"),
        (("spec", "servers", None, "tls", "credentialName"), "gateway_tls_credential_reference"),
    ),
    CLUSTER_POLICY: (
        (("spec", "authorities", None, "key", "secretRef", "name"), "image_policy_key_reference"),
        (("spec", "authorities", None, "key", "hashAlgorithm"), "image_policy_hash_algorithm"),
    ),
}
# Type/spec enum hints are not observations. Do not infer algorithms from
# identifiers, usage, policy labels, or other literal strings.
ALGORITHM_HINTS = {
    "kms_key_spec": {"RSA_2048": "RSA", "RSA_3072": "RSA", "RSA_4096": "RSA"},
    "kms_key_type": {"RSA": "RSA", "RSA-HSM": "RSA"},
    "certificate_private_key_algorithm": {"RSA": "RSA", "ECDSA": "ECDSA", "Ed25519": "Ed25519"},
    "image_policy_hash_algorithm": {"sha256": "SHA-256"},
}


class InvalidJSON(ValueError):
    def __init__(self, reason, line):
        super().__init__(reason)
        self.reason = reason
        self.line = line


def invalid_constant(_value):
    raise ValueError("not a JSON number")


# No supported field uses numeric values. Recognize their JSON syntax without
# converting untrusted number tokens to arbitrary-size integers or floats.
NUMBER = object()
SCALAR = json.JSONDecoder(parse_int=lambda _: NUMBER, parse_float=lambda _: NUMBER,
                          parse_constant=invalid_constant)


class Document:
    def __init__(self, source):
        self.source = source
        self.offset = 0
        self.line = 1
        self.nodes = 0
        self.key_lines = {}

    def fail(self, reason="invalid_json"):
        raise InvalidJSON(reason, self.line)

    def whitespace(self):
        end = WHITESPACE.match(self.source, self.offset).end()
        space = self.source[self.offset:end]
        self.line += space.count("\n") + space.count("\r") - space.count("\r\n")
        self.offset = end

    def accept(self, token):
        self.whitespace()
        if self.source.startswith(token, self.offset):
            self.offset += len(token)
            return True
        return False

    def require(self, token):
        if not self.accept(token):
            self.fail()

    def scalar(self):
        try:
            value, self.offset = SCALAR.raw_decode(self.source, self.offset)
        except ValueError:
            raise InvalidJSON("invalid_json", self.line) from None
        return value

    def value(self, path, depth):
        self.whitespace()
        self.nodes += 1
        if depth > MAX_JSON_DEPTH:
            self.fail("json_depth_limit")
        if self.nodes > MAX_JSON_NODES:
            self.fail("json_node_limit")
        if self.accept("{"):
            return self.object(path, depth)
        if self.accept("["):
            return self.array(path, depth)
        return self.scalar()

    def object(self, path, depth):
        entries = {}
        if self.accept("}"):
            return entries
        while True:
            self.whitespace()
            if not self.source.startswith('"', self.offset):
                self.fail()
            line = self.line
            key = self.scalar()
            if key in entries:
                self.fail("duplicate_member")
            child = (*path, key)
            self.key_lines[child] = line
            self.require(":")
            entries[key] = self.value(child, depth + 1)
            if self.accept("}"):
                return entries
            self.require(",")

    def array(self, path, depth):
        items = []
        if self.accept("]"):
            return items
        while True:
            items.append(self.value((*path, len(items)), depth + 1))
            if self.accept("]"):
                return items
            self.require(",")

    def parse(self):
        data = self.value((), 0)
        self.whitespace()
        if self.offset != len(self.source):
            self.fail()
        return data


def pointer(path):
    return "".join("/" + str(part).replace("~", "~0").replace("/", "~1") for part in path)


def path_values(node, steps, path, diagnose, *, template):
    if not steps:
        yield path, node
    elif steps[0] is None:
        if not isinstance(node, list):
            diagnose(path, "expected_property_array")
            return
        for index, value in enumerate(node):
            yield from path_values(value, steps[1:], (*path, index), diagnose, template=template)
    elif not isinstance(node, dict):
        diagnose(path, "expected_property_object")
    elif template == "cloudformation" and (reason := reference_reason(node, template)):
        # An array element has no key line; report its containing property.
        diagnose(path[:-1] if isinstance(path[-1], int) else path, reason)
    elif steps[0] in node:
        yield from path_values(node[steps[0]], steps[1:], (*path, steps[0]), diagnose, template=template)


def reference_reason(value, template):
    if template == "cloudformation" and isinstance(value, dict):
        if "Ref" in value:
            return "cloudformation_ref"
        if any(key.startswith("Fn::") for key in value):
            return "cloudformation_intrinsic"
    if isinstance(value, str):
        if template in ("terraform", "opentofu"):
            # Consume escaped openers first, without changing the source text.
            if any(match[0] in ("${", "%{") for match in TF_OPENERS.finditer(value)):
                return "terraform_template_expression"
        if template == "cloudformation" and "{{resolve:" in value:
            return "cloudformation_dynamic_reference"
        if template == "arm":
            text = value.lstrip()
            if text.startswith("[") and not text.startswith("[["):
                return "arm_expression"
        if template == "cluster" and any(opener in value for opener in ("{{", "${", "%{")):
            return "cluster_template_expression"
    return None


def declaration(value, template, *, boolean=False):
    reason = reference_reason(value, template)
    if reason is None:
        if boolean and type(value) is bool:
            return {"status": "literal", "value": value}
        if not boolean and isinstance(value, str):
            return {"status": "literal", "value": value}
        reason = "expected_boolean" if boolean else "expected_string"
    return {"status": "unresolved", "reason": reason}


def cluster_literal_supported(role, value):
    if not isinstance(value, str):
        return False
    if role in CLUSTER_REFERENCE_ROLES:
        return len(value) <= 253 and re.fullmatch(rf"{DNS_LABEL}(?:\.{DNS_LABEL})*", value) is not None
    if role == "namespace":
        return len(value) <= 63 and re.fullmatch(DNS_LABEL, value) is not None
    if role == "certificate_issuer_kind":
        return re.fullmatch(r"[A-Za-z][A-Za-z0-9]{0,62}", value) is not None
    if role in CLUSTER_LABEL_ROLES:
        return re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,62}", value) is not None
    return False


def cluster_declaration(value, role):
    result = declaration(value, "cluster")
    if result["status"] == "literal":
        if not cluster_literal_supported(role, value):
            return {"status": "unresolved", "reason": "cluster_invalid_literal"}
        if role == "namespace":
            return {"status": "declared"}
    return result


def resources(file, data, diagnose):
    if file.endswith(CLUSTER_SUFFIX):
        api_version, kind = data.get("apiVersion"), data.get("kind")
        if isinstance(api_version, str) and isinstance(kind, str):
            fields = CLUSTER_FIELDS.get((api_version, kind))
            if fields is not None:
                yield "cluster", kind, (), None, data, fields
        return
    if file.endswith((".tf.json", ".tofu.json")):
        template = "opentofu" if file.endswith(".tofu.json") else "terraform"
        blocks = data.get("resource")
        if isinstance(blocks, dict):
            for kind, named in blocks.items():
                if kind not in TF_FIELDS:
                    continue
                if not isinstance(named, dict):
                    diagnose(("resource", kind), "expected_resource_object")
                    continue
                for name, body in named.items():
                    yield template, kind, ("resource", kind, name), name, body, TF_FIELDS[kind]
        elif "resource" in data:
            diagnose(("resource",), "expected_resource_object")
        return
    if not file.endswith((".cfn.json", ".arm.json")):
        return
    schema = data.get("$schema")
    if isinstance(schema, str) and ARM_SCHEMA.fullmatch(schema):
        entries = data.get("resources")
        if isinstance(entries, list):
            for index, body in enumerate(entries):
                kind = body.get("type") if isinstance(body, dict) else None
                if isinstance(kind, str) and kind in ARM_FIELDS:
                    yield "arm", kind, ("resources", index), body.get("name"), body, ARM_FIELDS[kind]
        elif "resources" in data:
            diagnose(("resources",), "expected_resource_array")
        return
    entries = data.get("Resources")
    if isinstance(entries, dict):
        for name, body in entries.items():
            kind = body.get("Type") if isinstance(body, dict) else None
            if isinstance(kind, str) and kind in CF_FIELDS:
                yield "cloudformation", kind, ("Resources", name), name, body, CF_FIELDS[kind]
    elif "Resources" in data and (file.endswith(".cfn.json") or "AWSTemplateFormatVersion" in data):
        diagnose(("Resources",), "expected_resource_object")


def arm_name_counts(entries):
    counts = Counter()
    if isinstance(entries, list):
        for body in entries:
            if not isinstance(body, dict):
                continue
            kind, name = body.get("type"), body.get("name")
            if isinstance(kind, str) and isinstance(name, str) and reference_reason(name, "arm") is None:
                counts[kind.casefold(), name.casefold()] += 1
    return counts


def cluster_metadata(data, key, key_lines):
    metadata = data.get("metadata")
    if not isinstance(metadata, dict):
        return {"status": "unresolved", "reason": "cluster_metadata_unavailable"}
    if key == "namespace" and key not in metadata:
        return {"status": "omitted"}
    result = cluster_declaration(metadata.get(key), key)
    path = ("metadata", key)
    if path in key_lines:
        result.update(pointer=pointer(path), line=key_lines[path])
    return result


def inventory(file, source):
    """Return findings and diagnostics; invalid JSON never yields partial findings."""
    if (not isinstance(file, str) or "\\" in file or PureWindowsPath(file).drive
            or any(part in ("", ".", "..") for part in file.split("/"))
            or any(ord(char) < 32 or ord(char) == 127 for char in file)):
        raise ValueError("expected a repository-relative POSIX file")
    report = {"findings": [], "diagnostics": []}
    if not file.endswith(INFRA_SUFFIXES):
        return report
    try:
        if len(source) > MAX_JSON_BYTES or len(source.encode("utf-8")) > MAX_JSON_BYTES:
            raise InvalidJSON("json_size_limit", 1)
        document = Document(source)
        data = document.parse()
    except UnicodeEncodeError:
        report["diagnostics"].append({"file": file, "reason": "invalid_utf8"})
        return report
    except InvalidJSON as exc:
        report["diagnostics"].append({"file": file, "line": exc.line, "reason": exc.reason})
        return report
    if not isinstance(data, dict):
        if file.endswith(CLOUD_SUFFIXES):
            report["diagnostics"].append({"file": file, "reason": "expected_config_object"})
        return report

    seen_diagnostics = set()

    def diagnose(path, reason):
        key = (path, reason)
        if key in seen_diagnostics:
            return
        seen_diagnostics.add(key)
        entry = {"file": file, "pointer": pointer(path), "reason": reason}
        if path in document.key_lines:
            entry["line"] = document.key_lines[path]
        report["diagnostics"].append(entry)

    arm_names = None
    for template, kind, anchor, name, body, fields in resources(file, data, diagnose):
        if template == "arm":
            # Include case variants and declarations without an inventoried field.
            if arm_names is None:
                arm_names = arm_name_counts(data.get("resources"))
            name_path = (*anchor, "name")
            identity = declaration(name, template)
            if name_path in document.key_lines:
                identity.update(pointer=pointer(name_path), line=document.key_lines[name_path])
        elif template == "cluster":
            identity = cluster_metadata(data, "name", document.key_lines)
        else:
            identity = {"status": "literal", "value": name}
        resource = {"type": kind, "anchor": pointer(anchor), "name": identity}
        if template == "cluster":
            resource["api_version"] = data["apiVersion"]
            resource["namespace"] = cluster_metadata(data, "namespace", document.key_lines)
        if template == "arm" and identity["status"] == "literal":
            resource["name_ambiguous"] = arm_names[kind.casefold(), name.casefold()] != 1
        for steps, finding_kind in fields:
            for absolute, value in path_values(body, steps, anchor, diagnose, template=template):
                finding = {"file": file, "line": document.key_lines[absolute], "pointer": pointer(absolute),
                           "property_path": list(absolute[len(anchor):]), "resource": resource, "format": template,
                           "evidence_kind": "configuration", "kind": finding_kind}
                if template == "cluster":
                    finding.update(cluster_declaration(value, finding_kind))
                else:
                    finding.update(declaration(value, template, boolean=finding_kind == "encryption_enabled"))
                if finding["status"] == "literal":
                    hint = ALGORITHM_HINTS.get(finding_kind, {}).get(finding["value"])
                    if hint is not None:
                        finding["algorithm_hint"] = hint
                report["findings"].append(finding)
    report["findings"].sort(key=lambda row: (row["line"], row["pointer"]))
    return report
