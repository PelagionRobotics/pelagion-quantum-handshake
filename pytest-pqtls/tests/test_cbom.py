"""CBOM export over the discovery JSON and its source/observation boundaries."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import ssl

import pytest

from pytest_pqtls import _server, plugin, probe
from pytest_pqtls.discovery import cbom, scan, workflow


ORDERS = Path(__file__).resolve().parents[1] / "examples" / "orders"
CLOUD = Path(__file__).resolve().parents[2] / "examples" / "cloud"
ARM_SCHEMA = "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#"


def props(component):
    return {entry["name"]: entry["value"] for entry in component["properties"]}


def unresolved(bom):
    return [json.loads(entry["value"]) for entry in bom["metadata"]["properties"]
            if entry["name"] == "pqtls:evidence:unresolved"]


def follow(report, ref):
    node = report
    for token in ref.split("/")[1:]:
        token = token.replace("~1", "/").replace("~0", "~")
        node = node[int(token)] if isinstance(node, list) else node[token]
    return node


def test_offline_orders_preserves_source_and_unresolved(tmp_path, capsys, monkeypatch):
    def unexpected_probe(*args):
        pytest.fail("CBOM export must not probe")

    monkeypatch.setattr(probe, "check_endpoint", unexpected_probe)
    assert scan.main([str(ORDERS), "--no-progress"]) == 0
    raw = capsys.readouterr()
    report = json.loads(raw.out)
    path = tmp_path / "report.json"
    path.write_text(raw.out, encoding="utf-8")
    assert cbom.main([str(path)]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    bom = json.loads(captured.out)
    assert (bom["bomFormat"], bom["specVersion"], bom["version"]) == ("CycloneDX", "1.6", 1)
    assert bom["$schema"] == cbom.SCHEMA
    assert len(bom["components"]) == 2
    for component, line in zip(bom["components"], (10, 15)):
        evidence = props(component)
        assert component["type"] == "data"
        assert "cryptoProperties" not in component and "group" not in component
        assert evidence["pqtls:evidence:kind"] == "source-only"
        assert (evidence["pqtls:source:file"], evidence["pqtls:source:line"]) == ("app.py", str(line))
        finding = follow(report, evidence["pqtls:evidence:report-pointer"])
        assert (finding["kind"], finding["line"]) == ("route", line)
        assert evidence["pqtls:source:path-fragment"] == finding["path_fragment"]
    missing, = unresolved(bom)
    assert missing == {"evidenceKind": "unresolved", "reportPointer": "/findings/2",
                       "reason": "env_key_needs_mapping", "file": "app.py", "line": 18}
    assert follow(report, missing["reportPointer"])["env_key"] == "ORDER_SERVICE_URL"


@pytest.mark.skipif(not hasattr(ssl.SSLSocket, "group") or not hasattr(ssl.SSLContext, "set_groups"),
                    reason="requires TLS group introspection")
@pytest.mark.parametrize(("offered", "trusted", "expected"), [
    ("X25519MLKEM768", True, "hybrid"), ("X25519", True, "classical"),
    ("X25519", False, "inconclusive"),
])
def test_exports_saved_scan_check_observation(tmp_path, capsys, monkeypatch, offered, trusted, expected):
    plugin.write_credentials(tmp_path)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = context.maximum_version = ssl.TLSVersion.TLSv1_3
    context.num_tickets = 0
    context.set_groups(offered)
    context.load_cert_chain(tmp_path / "server.pem", tmp_path / "key.pem")
    with _server.FixtureServer(tmp_path, context) as server, ThreadPoolExecutor(max_workers=1) as pool:
        server.timeout = 5
        origin = f"https://127.0.0.1:{server.server_port}"
        config = tmp_path / "deployment.json"
        config.write_text(json.dumps({"targets": [{"origin": origin, "route_roots": ["."]}]}), encoding="utf-8")
        finished = pool.submit(server.handle_request)
        trust = ["--ca-file", str(tmp_path / "ca.pem")] if trusted else []
        assert workflow.main([str(ORDERS), "--config", str(config), "--no-progress", *trust]) == 0
        finished.result(timeout=6)
    path = tmp_path / "checks.json"
    raw = capsys.readouterr()
    path.write_text(raw.out, encoding="utf-8")
    report = json.loads(raw.out)
    check = report["endpoint_checks"][origin]
    assert check["result"] == expected

    def unexpected_probe(*args):
        pytest.fail("CBOM export must only read the saved probe evidence")

    monkeypatch.setattr(probe, "check_endpoint", unexpected_probe)
    assert cbom.main([str(path)]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    bom = json.loads(captured.out)
    assets = [item for item in bom["components"] if item["type"] == "cryptographic-asset"]
    assert sum(item["type"] == "data" for item in bom["components"]) == 2
    if trusted:
        asset, = assets  # Both source routes point to the same probe.
        evidence = props(asset)
        assert asset["cryptoProperties"] == {"assetType": "algorithm"} and "group" not in asset
        assert follow(report, evidence["pqtls:evidence:report-pointer"]) == check
        assert evidence["pqtls:evidence:kind"] == "observed"
        assert evidence["pqtls:tls:origin"] == origin
        assert evidence["pqtls:tls:result"] == check["result"]
        assert evidence["pqtls:evidence:reason"] == check["reason"] == "negotiated"
        assert asset["name"] == evidence["pqtls:tls:group"] == check["group"]
        assert len({item["bom-ref"] for item in bom["components"]}) == 3
        assert cbom.main([str(path)]) == 0
        assert capsys.readouterr().out == captured.out
    else:
        assert assets == []
        missing, = [item for item in unresolved(bom) if item.get("origin") == origin]
        assert follow(report, missing["reportPointer"]) == check
        assert missing["reason"] == "certificate_verification"
        assert "group" not in missing


def test_identical_source_anchors_have_distinct_line_stable_refs(tmp_path):
    source = tmp_path / "app.py"
    text = ("from flask import Flask\napp = Flask(__name__)\n"
            "@app.get('/orders')\ndef first(): pass\n"
            "@app.get('/orders')\ndef second(): pass\n")
    source.write_text(text, encoding="utf-8")
    report = scan.scan(tmp_path)
    original = cbom.to_cbom(report)["components"]
    source.write_text("\n\n" + text, encoding="utf-8")
    shifted = cbom.to_cbom(scan.scan(tmp_path))["components"]
    assert len(original) == len(shifted) == 2
    assert len({item["bom-ref"] for item in original}) == 2
    assert [item["bom-ref"] for item in original] == [item["bom-ref"] for item in shifted]
    lines = [finding["line"] for finding in report["findings"]]
    assert [props(item)["pqtls:source:line"] for item in original] == [str(line) for line in lines]
    assert [props(item)["pqtls:source:line"] for item in shifted] == [str(line + 2) for line in lines]


def test_unknown_evidence_does_not_invent_assets_or_locations():
    report = scan.scan(ORDERS)
    report["findings"][0]["file"] = "../outside.py"
    report["findings"][1]["line"] = True
    absent = "https://absent.example.test"
    report["findings"][1]["targets"] = [absent]
    report["diagnostics"].append({"file": "bad.py", "reason": "SyntaxError"})
    report["endpoint_checks"] = {
        "https://unknown.example.test": {"result": "inconclusive", "reason": "unrecognized_group",
                                        "group": "unknown-from-runtime"},
        "https://missing.example.test": {"result": "hybrid", "reason": "negotiated", "group": None},
        "https://inconsistent.example.test": {"result": "classical", "reason": "negotiated",
                                             "group": "X25519MLKEM768"},
    }
    bom = cbom.to_cbom(report)
    source, = bom["components"]
    assert source["type"] == "data" and "pqtls:source:line" not in props(source)
    missing = {item["reportPointer"]: item for item in unresolved(bom)}
    assert missing["/findings/0"] == {"evidenceKind": "unresolved", "reportPointer": "/findings/0",
                                      "reason": "source_location_unavailable"}
    assert missing["/diagnostics/0"]["reason"] == "SyntaxError"
    assert missing["/findings/1/targets/0"]["reason"] == "observation_unavailable"
    assert follow(report, missing["/findings/1/targets/0"]["reportPointer"]) == absent
    assert any(item["reason"] == "unrecognized_group" for item in missing.values())
    assert any(item.get("limitation") == "missing_unsupported_or_inconsistent_group" for item in missing.values())
    assert "unknown-from-runtime" not in json.dumps(bom)


@pytest.mark.parametrize("collision", ["endpoint_checks", "mapped_target"])
def test_unmatched_origin_cannot_also_be_checked_or_mapped(tmp_path, capsys, collision):
    report = scan.scan(ORDERS)
    origin = "https://conflict.example.test"
    report["unmatched_configured_origins"] = [origin]
    if collision == "endpoint_checks":
        report["endpoint_checks"] = {origin: {"result": "hybrid", "reason": "negotiated", "group": "X25519MLKEM768"}}
    else:
        report["findings"][0]["targets"] = [origin]
    path = tmp_path / "report.json"
    path.write_text(json.dumps(report), encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        cbom.main([str(path)])
    assert exc.value.code == 2
    captured = capsys.readouterr()
    assert captured.out == "" and "unmatched_configured_origins overlaps" in captured.err


def test_saved_ascii_group_keeps_spelling_and_ref_but_unicode_lookalike_is_unresolved(tmp_path, capsys):
    report = scan.scan(ORDERS)
    origin = "https://classical.example.test"
    lookalike = "https://lookalike.example.test"
    report["findings"][0]["targets"] = [origin, lookalike]
    classical = {"result": "classical", "reason": "negotiated", "group": "X25519"}
    report["endpoint_checks"] = {
        origin: classical,
        lookalike: {"result": "hybrid", "reason": "negotiated", "group": "X25519ML\u212aEM768"},
    }
    path = tmp_path / "report.json"
    refs = []
    for group in ("X25519", "x25519"):
        classical["group"] = group
        path.write_text(json.dumps(report), encoding="utf-8")
        assert cbom.main([str(path)]) == 0
        captured = capsys.readouterr()
        assert captured.err == ""
        bom = json.loads(captured.out)
        asset, = [item for item in bom["components"] if item["type"] == "cryptographic-asset"]
        evidence = props(asset)
        assert asset["name"] == evidence["pqtls:tls:group"] == group
        assert evidence["pqtls:evidence:kind"] == "observed" and evidence["pqtls:tls:result"] == "classical"
        assert follow(report, evidence["pqtls:evidence:report-pointer"]) == classical
        refs.append(asset["bom-ref"])
        missing, = [item for item in unresolved(bom) if item.get("origin") == lookalike]
        assert missing["limitation"] == "missing_unsupported_or_inconsistent_group"
        assert "group" not in missing
        assert follow(report, missing["reportPointer"]) == report["endpoint_checks"][lookalike]
    assert refs[0] == refs[1]


@pytest.mark.parametrize("text", [
    None, "{", "[]", "NaN", '{"schema_version": true}', '{"schema_version": 1, "schema_version": 1}',
    '{"schema_version": 1, "source_files": {}, "findings": [{}], "diagnostics": [], "endpoint_checks": []}',
    '{"schema_version": 1, "source_files": {}, "findings": [42], "diagnostics": []}',
    '{"schema_version": 1, "source_files": {}, "findings": [], "diagnostics": [], "endpoint_checks": '
    '{"https://example.test": {"result": "classical", "reason": "negotiated", "group": []}}}',
    '{"schema_version": 1, "source_files": {}, "findings": [], "diagnostics": [], "infra_inventory": null}',
    '{"schema_version": 1, "source_files": {}, "findings": [], "diagnostics": [], "infra_inventory": '
    '{"schema_version": true, "findings": [], "diagnostics": []}}',
])
def test_invalid_input_exits_two_without_bom(tmp_path, capsys, text):
    path = tmp_path / "report.json"
    if text is not None:
        path.write_text(text, encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        cbom.main([str(path)])
    assert exc.value.code == 2
    captured = capsys.readouterr()
    assert captured.out == "" and "error:" in captured.err


def test_cbom_links_known_source_crypto_and_keeps_dynamic_algorithm_unresolved(tmp_path, capsys):
    source = tmp_path / "app.py"
    source.write_text("import hashlib, hmac\nhmac.digest(secret, payload, 'sha256')\n"
                      "hashlib.new(selected)\nhashlib.sha1(payload)\n", encoding="utf-8")
    assert scan.main([str(tmp_path), "--no-progress", "--crypto-inventory"]) == 0
    saved = capsys.readouterr().out
    report = json.loads(saved)
    path = tmp_path / "scan.json"
    path.write_text(saved, encoding="utf-8")
    assert cbom.main([str(path)]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    bom = json.loads(captured.out)
    asset, digest = bom["components"]
    assert asset["type"] == "cryptographic-asset" and asset["name"] == "HMAC-SHA-256"
    assert asset["cryptoProperties"] == {"assetType": "algorithm"} and "group" not in asset
    evidence = props(asset)
    assert evidence["pqtls:evidence:kind"] == "source-only"
    assert (evidence["pqtls:source:file"], evidence["pqtls:source:line"]) == ("app.py", "2")
    assert not any(key.startswith("pqtls:tls:") for key in evidence)
    known, unknown, unknown_purpose = report["crypto_inventory"]["findings"]
    assert follow(report, evidence["pqtls:evidence:report-pointer"]) == known
    assert evidence["pqtls:source:finding-id"] == known["finding_id"]
    assert known["selector"] == "SHA-256"
    missing, = unresolved(bom)
    assert missing["reason"] == "algorithm_unresolved" and "algorithm" not in missing
    assert follow(report, missing["reportPointer"]) == unknown and unknown["algorithm"] is None
    assert unknown_purpose["reason"] == "purpose_unresolved"
    assert digest["name"] == "SHA-1" and props(digest)["pqtls:evidence:kind"] == "source-only"
    assert follow(report, props(digest)["pqtls:evidence:report-pointer"]) == unknown_purpose
    # Even matching supported fields cannot override the recorded unresolved reason.
    unknown["algorithm"] = "SHA-512"
    unknown["selector"] = "SHA-512"
    path.write_text(json.dumps(report), encoding="utf-8")
    assert cbom.main([str(path)]) == 0
    assert json.loads(capsys.readouterr().out) == bom
    source.write_bytes(b"\n" + source.read_bytes())
    assert scan.main([str(tmp_path), "--no-progress", "--crypto-inventory"]) == 0
    shifted = cbom.to_cbom(json.loads(capsys.readouterr().out))["components"][0]
    assert shifted["bom-ref"] == asset["bom-ref"] and props(shifted)["pqtls:source:line"] == "3"


@pytest.mark.parametrize(("call", "field", "replacement"), [
    ("hashlib.new('sha256')", "algorithm", "SHA-512"),
    ("hmac.new(key, payload, 'sha256')", "algorithm", "HMAC-SHA-512"),
    ("hashlib.new('sha256')", "selector", None),
    ("hashlib.new('sha256')", "selector", "unresolved"),
])
def test_cbom_cannot_promote_an_algorithm_without_matching_selector(tmp_path, capsys, call, field, replacement):
    source = tmp_path / "source.py"
    source.write_text(f"import hashlib, hmac\n{call}\n", encoding="utf-8")
    assert scan.main([str(tmp_path), "--no-progress", "--crypto-inventory"]) == 0
    report = json.loads(capsys.readouterr().out)
    row, = report["crypto_inventory"]["findings"]
    assert row["selector"] == "SHA-256"
    asset, = cbom.to_cbom(report)["components"]
    assert asset["name"] == row["algorithm"] and props(asset)["pqtls:evidence:kind"] == "source-only"
    if replacement is None:
        row.pop(field)
    else:
        row[field] = replacement
    path = tmp_path / "scan.json"
    path.write_text(json.dumps(report), encoding="utf-8")
    assert cbom.main([str(path)]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    bom = json.loads(captured.out)
    assert bom["components"] == []
    missing, = unresolved(bom)
    assert missing == {"evidenceKind": "unresolved", "reportPointer": "/crypto_inventory/findings/0",
                       "reason": "source_crypto_selector_unverified", "file": "source.py", "line": 2}
    assert follow(report, missing["reportPointer"]) == row


def test_cbom_exports_declared_cfn_rsa_with_both_pointers_and_key_line(tmp_path, capsys):
    source = (
        '{\n'
        '  "Resources": {\n'
        '    "Declared": {"Type": "AWS::KMS::Key", "Properties": {\n'
        '      "\\u004beySpec":\n'
        '        "RSA_3072"\n'
        '    }},\n'
        '    "Computed": {"Type": "AWS::KMS::Key", "Properties": {\n'
        '      "KeySpec": {"Ref": "Spec"}\n'
        '    }}\n'
        '  }\n'
        '}\n'
    )
    (tmp_path / "keys.cfn.json").write_text(source, encoding="utf-8")
    (tmp_path / "storage.tf.json").write_text(
        '{"resource":{"aws_ebs_volume":{"data~/disk":{"encrypted":false,"kms_key_id":"alias/RSA_3072"}}}}',
        encoding="utf-8",
    )
    assert scan.main([str(tmp_path), "--no-progress", "--infra-inventory"]) == 0
    scanner_output = capsys.readouterr().out
    report = json.loads(scanner_output)
    path = tmp_path / "scan.json"
    path.write_text(scanner_output, encoding="utf-8")
    assert cbom.main([str(path)]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    bom = json.loads(captured.out)
    asset, encrypted, key_ref = bom["components"]
    assert asset["name"] == "RSA" and asset["type"] == "cryptographic-asset"
    assert asset["cryptoProperties"] == {"assetType": "algorithm"}
    evidence = props(asset)
    assert evidence["pqtls:evidence:kind"] == "configuration"
    assert evidence["pqtls:source:file"] == "keys.cfn.json"
    assert evidence["pqtls:source:line"] == "4"
    assert evidence["pqtls:source:json-pointer"] == "/Resources/Declared/Properties/KeySpec"
    assert evidence["pqtls:configuration:resource-name"] == "Declared"
    assert evidence["pqtls:configuration:status"] == "literal"
    assert json.loads(evidence["pqtls:configuration:property-path"]) == ["Properties", "KeySpec"]
    assert json.loads(evidence["pqtls:configuration:value"]) == follow(
        json.loads(source), evidence["pqtls:source:json-pointer"],
    ) == "RSA_3072"
    assert follow(report, evidence["pqtls:evidence:report-pointer"])["line"] == 4
    assert "group" not in asset and not any(key.startswith("pqtls:tls:") for key in evidence)
    assert encrypted["type"] == key_ref["type"] == "data"
    assert json.loads(props(encrypted)["pqtls:configuration:value"]) is False
    assert props(encrypted)["pqtls:source:json-pointer"] == "/resource/aws_ebs_volume/data~0~1disk/encrypted"
    assert props(key_ref)["pqtls:configuration:kind"] == "kms_key_reference"
    missing, = unresolved(bom)
    assert (missing["sourceEvidenceKind"], missing["status"], missing["reason"]) == (
        "configuration", "unresolved", "cloudformation_ref",
    )
    assert (missing["documentPointer"], missing["line"]) == ("/Resources/Computed/Properties/KeySpec", 8)
    assert "value" not in missing and follow(report, missing["reportPointer"])["status"] == "unresolved"
    assert cbom.main([str(path)]) == 0
    assert capsys.readouterr().out == captured.out


@pytest.mark.parametrize(("keys", "replacement", "reason"), [
    (("resource", "type"), "AWS::EC2::Volume", "configuration_provenance_unverified"),
    (("kind",), "tls_policy", "configuration_provenance_unverified"),
    (("property_path",), ["Properties", "KeyUsage"], "configuration_provenance_unverified"),
    (("pointer",), "/Resources/Declared/Properties/KeyUsage", "configuration_provenance_unverified"),
    (("line",), True, "configuration_provenance_unverified"),
    (("file",), "../keys.cfn.json", "configuration_provenance_unverified"),
    (("resource", "name", "value"), "Different", "configuration_resource_name_unresolved"),
    (("value",), "RSA_2048 ", "configuration_algorithm_hint_inconsistent"),
    (("value",), "rsa_2048", "configuration_algorithm_hint_inconsistent"),
    (("value",), None, "configuration_literal_unverified"),
    (("value",), True, "configuration_literal_unverified"),
    (("reason",), "cloudformation_ref", "configuration_literal_unverified"),
    (("status",), "unresolved", "configuration_value_unresolved"),
    (("algorithm_hint",), "ECDSA", "configuration_algorithm_hint_inconsistent"),
])
def test_cbom_rejects_tampered_infrastructure_algorithm(tmp_path, keys, replacement, reason):
    (tmp_path / "keys.cfn.json").write_text(json.dumps({
        "Resources": {"Declared": {"Type": "AWS::KMS::Key", "Properties": {"KeySpec": "RSA_2048"}}},
    }), encoding="utf-8")
    report = scan.scan(tmp_path)
    report["infra_inventory"] = scan.scan_infra(tmp_path)
    row, = report["infra_inventory"]["findings"]
    asset, = cbom.to_cbom(report)["components"]
    assert asset["name"] == "RSA"
    assert row.pop("algorithm_hint") == "RSA"
    assert cbom.to_cbom(report)["components"] == [asset]  # Derive RSA without a hint.
    row["algorithm_hint"] = "RSA"
    target = row
    for key in keys[:-1]:
        target = target[key]
    if replacement is None:
        target.pop(keys[-1])
    else:
        target[keys[-1]] = replacement
    bom = cbom.to_cbom(report)
    assert bom["components"] == []
    missing, = unresolved(bom)
    assert missing["reason"] == reason
    assert follow(report, missing["reportPointer"]) == row


def test_arm_cbom_literal_identity_survives_reorder_and_line_shift(tmp_path):
    path = tmp_path / "edge.arm.json"
    key_type = "Microsoft.KeyVault/vaults/keys"
    resources = [
        {"type": key_type, "name": "vault/declared", "properties": {"kty": "RSA-HSM"}},
        {"type": "Microsoft.Cdn/profiles/customDomains", "name": "profile/domain",
         "properties": {"tlsSettings": {"serverTlsGroupPolicy": "Standard"}}},
        {"type": key_type, "name": "[parameters('name')]", "properties": {"kty": "RSA"}},
        {"type": key_type, "name": "vault/dynamic", "properties": {"kty": "[parameters('keyType')]"}},
        {"type": key_type, "name": "vault/duplicate", "properties": {"kty": "RSA"}},
        {"type": key_type, "name": "VAULT/DUPLICATE"},
    ]

    def export(entries, prefix=""):
        path.write_text(prefix + json.dumps({"$schema": ARM_SCHEMA, "resources": entries}, indent=2), encoding="utf-8")
        report = scan.scan(tmp_path)
        report["infra_inventory"] = scan.scan_infra(tmp_path)
        return report, cbom.to_cbom(report)

    report, first = export(resources)
    asset, policy = first["components"]
    assert asset["type"] == "cryptographic-asset" and asset["name"] == "RSA"
    assert policy["type"] == "data"
    evidence = props(asset)
    row = follow(report, evidence["pqtls:evidence:report-pointer"])
    assert evidence["pqtls:source:json-pointer"] == row["pointer"] == "/resources/0/properties/kty"
    assert evidence["pqtls:configuration:resource-name"] == "vault/declared"
    assert evidence["pqtls:configuration:resource-name-pointer"] == "/resources/0/name"
    assert evidence["pqtls:configuration:resource-name-line"] == str(row["resource"]["name"]["line"])
    assert json.loads(props(policy)["pqtls:configuration:value"]) == "Standard"
    missing_name, missing_type, duplicate = unresolved(first)
    assert missing_name["reason"] == "configuration_resource_name_unresolved"
    assert missing_name["resource"]["name"]["pointer"] == "/resources/2/name"
    assert missing_name["resource"]["name"]["reason"] == "arm_expression"
    assert missing_name["status"] == "literal" and missing_name["value"] == "RSA"
    assert missing_type["reason"] == "arm_expression" and missing_type["status"] == "unresolved"
    assert duplicate["reason"] == "configuration_resource_name_ambiguous"
    assert all(follow(report, item["reportPointer"])["line"] == item["line"] for item in unresolved(first))

    _, reordered = export(list(reversed(resources)), prefix="\n\n")
    shifted_policy, shifted_asset = reordered["components"]
    assert shifted_asset["bom-ref"] == asset["bom-ref"] and shifted_policy["bom-ref"] == policy["bom-ref"]
    shifted = props(shifted_asset)
    assert shifted["pqtls:source:json-pointer"] == "/resources/5/properties/kty"
    assert shifted["pqtls:source:line"] != evidence["pqtls:source:line"]

    assert row["resource"].pop("name_ambiguous") is False
    for forged_marker in ({}, {"name_ambiguous": 0}):
        row["resource"].update(forged_marker)
        unverified = cbom.to_cbom(report)
        assert unverified["components"] == [policy]
        missing, = [item for item in unresolved(unverified)
                    if item["reportPointer"] == evidence["pqtls:evidence:report-pointer"]]
        assert missing["reason"] == "configuration_resource_name_uniqueness_unverified"
        assert missing["documentPointer"] == row["pointer"] and missing["value"] == "RSA-HSM"


@pytest.mark.parametrize(("policy_name", "component_count"), [
    ("parent/shared", 2),
    ("[parameters('name')]", 1),
], ids=["literal-name", "computed-name"])
def test_cbom_rejects_conflicting_arm_types_at_same_document_anchor(tmp_path, capsys, policy_name, component_count):
    (tmp_path / "edge.arm.json").write_text(json.dumps({
        "$schema": ARM_SCHEMA,
        "resources": [
            {"type": "Microsoft.KeyVault/vaults/keys", "name": "parent/shared", "properties": {"kty": "RSA"}},
            {"type": "Microsoft.Cdn/profiles/customDomains", "name": policy_name,
             "properties": {"tlsSettings": {"serverTlsGroupPolicy": "Standard"}}},
        ],
    }, indent=2), encoding="utf-8")
    report = scan.scan(tmp_path)
    report["infra_inventory"] = scan.scan_infra(tmp_path)
    assert len(cbom.to_cbom(report)["components"]) == component_count
    key, policy = report["infra_inventory"]["findings"]
    anchor = key["resource"]["anchor"]
    policy["resource"]["anchor"] = anchor
    policy["resource"]["name"].update(pointer=f"{anchor}/name", line=key["resource"]["name"]["line"])
    policy["pointer"] = f"{anchor}/properties/tlsSettings/serverTlsGroupPolicy"

    saved = tmp_path / "scan.json"
    saved.write_text(json.dumps(report), encoding="utf-8")
    assert cbom.main([str(saved)]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    bom = json.loads(captured.out)
    assert bom["components"] == []
    first, second = unresolved(bom)
    for item, row in ((first, key), (second, policy)):
        assert item["reason"] == "configuration_identity_ambiguous"
        assert follow(report, item["reportPointer"]) == row
        assert item["documentPointer"] == row["pointer"]
        assert item["resource"]["type"] == row["resource"]["type"]
        assert item["resource"]["name"] == row["resource"]["name"]


def test_cbom_exports_shipped_cloud_configuration_without_algorithm_claims(tmp_path, capsys):
    for fixture in ("gcp/main.tf.json", "aws/edge.cfn.json", "azure/edge.arm.json"):
        path = tmp_path / fixture
        path.parent.mkdir()
        path.write_bytes((CLOUD / fixture).read_bytes())
    assert scan.main([str(tmp_path), "--no-progress", "--infra-inventory"]) == 0
    report = json.loads(capsys.readouterr().out)
    bom = cbom.to_cbom(report)
    assert len(bom["components"]) == 2 and all(item["type"] == "data" for item in bom["components"])
    expected = {
        "aws/edge.cfn.json": (141, "/Resources/Https/Properties/SslPolicy"),
        "gcp/main.tf.json": (73, "/resource/google_compute_ssl_policy/edge/post_quantum_key_exchange"),
    }
    for item in bom["components"]:
        evidence = props(item)
        row = follow(report, evidence["pqtls:evidence:report-pointer"])
        assert (row["line"], row["pointer"]) == expected[row["file"]]
        assert evidence["pqtls:source:line"] == str(row["line"])
        assert evidence["pqtls:source:json-pointer"] == row["pointer"]
        assert "cryptoProperties" not in item and evidence["pqtls:evidence:kind"] == "configuration"
    missing = {item["file"]: item for item in unresolved(bom)}
    assert len(unresolved(bom)) == len(missing) == 3
    assert missing["aws/edge.cfn.json"]["line"] == 144
    assert missing["aws/edge.cfn.json"]["reason"] == "cloudformation_ref"
    assert missing["gcp/main.tf.json"]["line"] == 93
    assert missing["gcp/main.tf.json"]["reason"] == "terraform_template_expression"
    arm = missing["azure/edge.arm.json"]
    assert arm["value"] == "Standard" and arm["status"] == "literal"
    assert (arm["documentPointer"], arm["line"]) == ("/resources/4/properties/tlsSettings/serverTlsGroupPolicy", 111)
    assert arm["resource"]["name"] == {
        "status": "unresolved", "reason": "arm_expression", "pointer": "/resources/4/name", "line": 102,
    }
    assert all(follow(report, item["reportPointer"])["pointer"] == item["documentPointer"]
               for item in missing.values())


def test_cbom_preserves_infrastructure_diagnostic_location(tmp_path, capsys):
    source = (
        '{\n  "Resources": {"Https": {"Type": "AWS::ElasticLoadBalancingV2::Listener", "Properties": {\n'
        '    "Certificates": {"Fn::If": ["UseCert", [], {"Ref": "AWS::NoValue"}]}\n'
        '  }}}\n}\n'
    )
    (tmp_path / "edge.cfn.json").write_text(source, encoding="utf-8")
    assert scan.main([str(tmp_path), "--no-progress", "--infra-inventory"]) == 2
    report = json.loads(capsys.readouterr().out)
    bom = cbom.to_cbom(report)
    assert bom["components"] == []
    entry, = unresolved(bom)
    assert entry == {
        "evidenceKind": "unresolved", "sourceEvidenceKind": "configuration", "reason": "expected_property_array",
        "reportPointer": "/infra_inventory/diagnostics/0", "file": "edge.cfn.json", "line": 3,
        "documentPointer": "/Resources/Https/Properties/Certificates",
    }
    assert follow(report, entry["reportPointer"])["pointer"] == entry["documentPointer"]


def cluster_report(root, **documents):
    for stem, manifest in documents.items():
        (root / f"{stem}.k8s.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    report = scan.scan(root)
    report["infra_inventory"] = scan.scan_infra(root)
    assert report["infra_inventory"]["diagnostics"] == []
    return report


def certificate(private_key):
    return {
        "apiVersion": "cert-manager.io/v1", "kind": "Certificate",
        "metadata": {"name": "demo-certificate", "namespace": "raw-namespace-sentinel"},
        "spec": {"issuerRef": {"name": "demo-issuer", "kind": "Issuer"}, "privateKey": private_key},
    }


def image_policy(key):
    return {
        "apiVersion": "policy.sigstore.dev/v1beta1", "kind": "ClusterImagePolicy",
        "metadata": {"name": "demo-policy"},
        "spec": {"images": [{"glob": "registry.example.test/demo/**"}], "authorities": [
            {"name": "demo", "key": {"secretRef": {"name": "demo-public-key"}, **key}},
            {"name": "other", "keyless": {"identities": [{"issuer": "https://issuer.example.test", "subject": "demo"}]}},
        ]},
    }


def test_cbom_exports_cluster_declarations_and_keeps_array_coordinates_out_of_identity(tmp_path, capsys):
    policy = image_policy({"hashAlgorithm": "sha256"})
    cert = certificate({"algorithm": "RSA"})
    report = cluster_report(tmp_path, cert=cert, policy=policy)
    saved = tmp_path / "report.json"
    saved.write_text(json.dumps(report), encoding="utf-8")
    assert cbom.main([str(saved)]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    assert "raw-namespace-sentinel" not in captured.out
    bom = json.loads(captured.out)
    assert unresolved(bom) == []
    assets = {item["name"]: item for item in bom["components"] if item["type"] == "cryptographic-asset"}
    assert set(assets) == {"RSA", "SHA-256"}
    for algorithm, document, line, expected in (
        ("RSA", cert, 14, "/spec/privateKey/algorithm"),
        ("SHA-256", policy, 20, "/spec/authorities/0/key/hashAlgorithm"),
    ):
        asset = assets[algorithm]
        assert asset["cryptoProperties"] == {"assetType": "algorithm"}
        evidence = props(asset)
        row = follow(report, evidence["pqtls:evidence:report-pointer"])
        assert evidence["pqtls:evidence:kind"] == "configuration"
        assert evidence["pqtls:configuration:api-version"] == document["apiVersion"]
        assert evidence["pqtls:configuration:resource-anchor"] == row["resource"]["anchor"] == ""
        assert evidence["pqtls:configuration:resource-name-pointer"] == "/metadata/name"
        assert evidence["pqtls:source:json-pointer"] == row["pointer"] == expected
        assert evidence["pqtls:source:line"] == str(row["line"]) == str(line)
        assert follow(document, row["pointer"]) == row["value"] == json.loads(evidence["pqtls:configuration:value"])
    rsa = props(assets["RSA"])
    assert rsa["pqtls:configuration:namespace-status"] == "declared"
    assert "pqtls:configuration:namespace" not in rsa
    assert rsa["pqtls:configuration:namespace-pointer"] == "/metadata/namespace"
    assert rsa["pqtls:configuration:namespace-line"] == "6"
    digest = props(assets["SHA-256"])
    assert digest["pqtls:configuration:namespace-status"] == "omitted"
    assert "pqtls:configuration:namespace" not in digest
    data = [item for item in bom["components"] if item["type"] == "data"]
    assert {json.loads(props(item)["pqtls:configuration:value"]) for item in data} == {
        "demo-issuer", "Issuer", "demo-public-key",
    }

    policy["spec"]["authorities"].reverse()
    shifted = cbom.to_cbom(cluster_report(tmp_path, cert=cert, policy=policy))
    digest_after, = [item for item in shifted["components"] if item["name"] == "SHA-256"]
    assert digest_after["bom-ref"] == assets["SHA-256"]["bom-ref"]
    assert props(digest_after)["pqtls:source:json-pointer"] == "/spec/authorities/1/key/hashAlgorithm"


@pytest.mark.parametrize(("private_key", "policy_key"), [
    ({}, {}),
    ({"algorithm": "rsa"}, {"hashAlgorithm": "SHA-256"}),
    ({"algorithm": "{{ .Values.keyAlgorithm }}"}, {"hashAlgorithm": "${var.hash_algorithm}"}),
])
def test_cbom_does_not_infer_missing_unsupported_or_templated_cluster_algorithms(tmp_path, private_key, policy_key):
    report = cluster_report(tmp_path, cert=certificate(private_key), policy=image_policy(policy_key))
    assert all("algorithm_hint" not in row for row in report["infra_inventory"]["findings"])
    bom = cbom.to_cbom(report)
    assert all(item["type"] == "data" and "cryptoProperties" not in item for item in bom["components"])
    assert {"demo-issuer", "demo-public-key"} <= {
        json.loads(props(item)["pqtls:configuration:value"]) for item in bom["components"]
    }


@pytest.mark.parametrize("tamper", [
    "root", "path", "pointer", "version", "name-pointer", "namespace", "value", "type", "suffix",
])
def test_cbom_cluster_asset_requires_exact_typed_saved_provenance(tmp_path, tamper):
    report = json.loads(json.dumps(cluster_report(tmp_path, cert=certificate({"algorithm": "RSA"}))))
    row, = [item for item in report["infra_inventory"]["findings"] if "algorithm_hint" in item]
    assert any(item["name"] == "RSA" for item in cbom.to_cbom(report)["components"])
    if tamper == "root":
        row["resource"]["anchor"] = "/items/0"
        row["pointer"] = "/items/0" + row["pointer"]
    elif tamper == "path":
        row["property_path"] = ["spec", "issuerRef", "name"]
        row["pointer"] = "/spec/issuerRef/name"
    elif tamper == "pointer":
        row["pointer"] = "/spec/issuerRef/name"
    elif tamper == "version":
        row["resource"]["api_version"] = "cert-manager.io/v1beta1"
    elif tamper == "name-pointer":
        row["resource"]["name"]["pointer"] = "/spec/issuerRef/name"
    elif tamper == "namespace":
        row["resource"].pop("namespace")
    elif tamper == "value":
        row["value"] = " RSA"
    elif tamper == "suffix":
        row["file"] = "cert.json"
    else:
        row["resource"]["type"] = "Issuer"
    bom = cbom.to_cbom(report)
    assert all(item["type"] != "cryptographic-asset" for item in bom["components"])
    assert row in [follow(report, item["reportPointer"]) for item in unresolved(bom)]


@pytest.mark.parametrize("conflict", ["typed-root", "namespace", "repeated-role"])
def test_cbom_cluster_root_conflicts_and_repeated_roles_do_not_create_assets(tmp_path, conflict):
    if conflict == "repeated-role":
        policy = image_policy({"hashAlgorithm": "sha256"})
        policy["spec"]["authorities"].append({"name": "other-key", "key": {
            "secretRef": {"name": "another-key"}, "hashAlgorithm": "{{ .Values.digest }}",
        }})
        report = cluster_report(tmp_path, policy=policy)
    else:
        report = cluster_report(tmp_path, cert=certificate({"algorithm": "RSA"}))
        rows = report["infra_inventory"]["findings"]
        if conflict == "namespace":
            # Round-trip first so no two saved rows share mutable resource dictionaries.
            report = json.loads(json.dumps(report))
            report["infra_inventory"]["findings"][0]["resource"]["namespace"] = {"status": "omitted"}
        else:
            policy = image_policy({})
            policy["metadata"]["name"] = "{{ .Values.name }}"
            other, = [row for row in cluster_report(tmp_path, policy=policy)["infra_inventory"]["findings"]
                      if row["file"] == "policy.k8s.json"]
            other["file"] = "cert.k8s.json"  # Two valid typed claims about the same document root.
            rows.append(other)
    bom = cbom.to_cbom(report)
    assert bom["components"] == []
    entries = unresolved(bom)
    assert len(entries) == len(report["infra_inventory"]["findings"])
    assert all(item["reason"] == "configuration_identity_ambiguous" for item in entries
               if item["status"] == "literal")


@pytest.mark.parametrize("status", ["literal", "unresolved"])
def test_cbom_omits_raw_namespace_and_malformed_saved_literals(tmp_path, capsys, status):
    report = cluster_report(tmp_path, cert=certificate({"algorithm": "RSA"}))
    row, = [item for item in report["infra_inventory"]["findings"] if item["kind"] == "certificate_issuer_name"]
    report["infra_inventory"]["findings"] = [row]
    row.update(status=status, value="malformed-reference-sentinel\nissuer")
    row["resource"]["name"]["value"] = "malformed-name-sentinel!"
    row["resource"]["namespace"].update(value="raw-namespace-sentinel", reason="raw-namespace-sentinel")
    expected_namespace = {"status": "declared", "pointer": "/metadata/namespace", "line": 6}
    if status == "unresolved":
        row["reason"] = "malformed-reference-sentinel"
        row["resource"]["namespace"]["status"] = "unresolved"
        expected_namespace.update(status="unresolved", reason="cluster_metadata_unavailable")
    saved = tmp_path / "untrusted.json"
    saved.write_text(json.dumps(report), encoding="utf-8")
    assert cbom.main([str(saved)]) == 0
    output = capsys.readouterr()
    for sentinel in ("raw-namespace-sentinel", "malformed-reference-sentinel", "malformed-name-sentinel"):
        assert sentinel not in output.out and sentinel not in output.err
    bom = json.loads(output.out)
    assert bom["components"] == []
    entry, = unresolved(bom)
    assert entry["status"] == "unresolved" and "value" not in entry
    assert entry["resource"]["name"]["reason"] == "cluster_invalid_literal"
    assert entry["resource"]["namespace"] == expected_namespace
    assert entry["documentPointer"] == "/spec/issuerRef/name"


def test_cbom_sanitizes_saved_cluster_diagnostics_without_losing_traceability(tmp_path, capsys):
    (tmp_path / "gateway.k8s.json").write_text(
        '{\n  "apiVersion": "networking.istio.io/v1",\n  "kind": "Gateway",\n'
        '  "spec": {"servers": [\n    {"tls": false}\n  ]}\n}\n',
        encoding="utf-8",
    )
    report = scan.scan(tmp_path)
    report["infra_inventory"] = scan.scan_infra(tmp_path)
    diagnostics = report["infra_inventory"]["diagnostics"]
    genuine, = diagnostics
    assert genuine == {"file": "gateway.k8s.json", "line": 5, "pointer": "/spec/servers/0/tls",
                       "reason": "expected_property_object"}
    sentinel = "raw-namespace-sentinel"
    diagnostics.append({"file": "gateway.k8s.json", "line": 7,
                        "reason": sentinel, "pointer": f"/spec/tls/{sentinel}"})
    saved = tmp_path / "diagnostics.json"
    saved.write_text(json.dumps(report), encoding="utf-8")
    assert cbom.main([str(saved)]) == 0
    output = capsys.readouterr()
    assert output.err == "" and sentinel not in output.out
    bom = json.loads(output.out)
    assert bom["components"] == []
    kept, sanitized = unresolved(bom)
    assert kept["reason"] == genuine["reason"] and kept["documentPointer"] == genuine["pointer"]
    assert sanitized == {
        "evidenceKind": "unresolved", "sourceEvidenceKind": "configuration", "reason": "scan_diagnostic",
        "reportPointer": "/infra_inventory/diagnostics/1", "file": "gateway.k8s.json", "line": 7,
    }
    assert [follow(report, entry["reportPointer"]) for entry in (kept, sanitized)] == diagnostics
