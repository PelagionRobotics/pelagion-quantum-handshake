"""Offline controls for the typed per-file infrastructure adapter."""
from contextlib import contextmanager
from io import BytesIO
import json
from pathlib import Path

import pytest

from pytest_pqtls.discovery import crypto_inventory, infra_inventory, sarif, scan

CLOUD = Path(__file__).resolve().parents[2] / "examples" / "cloud"
ARM_SCHEMA = "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#"


def ingress_manifest():
    # Verify-first Ingress with the inert required defaultBackend.
    return {
        "apiVersion": "networking.k8s.io/v1", "kind": "Ingress", "metadata": {"name": "demo-kubernetes"},
        "spec": {
            "tls": [{"secretName": "demo-ingress-cert"}, {"secretName": "${var.ingress_secret}"}],
            "defaultBackend": {"service": {"name": "demo-offline-service", "port": {"number": 443}}},
        },
    }


def example(path):
    file = f"examples/cloud/{path}"
    report = infra_inventory.inventory(file, (CLOUD / path).read_text(encoding="utf-8"))
    assert report["diagnostics"] == []
    assert all(row["file"] == file and row["evidence_kind"] == "configuration" for row in report["findings"])
    assert all("algorithm_hint" not in row for row in report["findings"])
    return report["findings"]


def test_gcp_policy_and_unresolved_policy_reference():
    policy, attachment = example("gcp/main.tf.json")
    assert (policy["line"], policy["pointer"], policy["status"], policy["value"]) == (
        73, "/resource/google_compute_ssl_policy/edge/post_quantum_key_exchange", "literal", "ENABLED")
    assert policy["resource"]["type"] == "google_compute_ssl_policy"
    assert (attachment["line"], attachment["pointer"], attachment["status"], attachment["reason"]) == (
        93, "/resource/google_compute_target_https_proxy/edge/ssl_policy", "unresolved",
        "terraform_template_expression")
    assert "value" not in attachment


def test_cloudformation_listener_certificate_is_not_a_kms_key():
    policy, certificate = example("aws/edge.cfn.json")
    assert (policy["line"], policy["pointer"], policy["status"], policy["value"]) == (
        141, "/Resources/Https/Properties/SslPolicy", "literal", "ELBSecurityPolicy-TLS13-1-3-PQ-2025-09")
    assert policy["resource"]["type"] == "AWS::ElasticLoadBalancingV2::Listener"
    assert certificate["kind"] == "certificate_reference"
    assert certificate["resource"]["anchor"] == "/Resources/Https"
    assert certificate["property_path"] == ["Properties", "Certificates", 0, "CertificateArn"]
    assert (certificate["line"], certificate["pointer"], certificate["status"], certificate["reason"]) == (
        144, "/Resources/Https/Properties/Certificates/0/CertificateArn", "unresolved", "cloudformation_ref")
    assert "value" not in certificate


def test_conditional_cloudformation_certificates_has_only_parent_diagnostic():
    source = (
        '{\n'
        '  "Conditions": {"UseCert": {"Fn::Equals": ["yes", "yes"]}},\n'
        '  "Resources": {"Https": {"Type": "AWS::ElasticLoadBalancingV2::Listener", "Properties": {\n'
        '    "Certificates": {"Fn::If": ["UseCert", [{"CertificateArn": "certificate"}], {"Ref": "AWS::NoValue"}]}\n'
        '  }}}\n'
        '}\n'
    )
    assert infra_inventory.inventory("edge.cfn.json", source) == {
        "findings": [],
        "diagnostics": [{"file": "edge.cfn.json", "pointer": "/Resources/Https/Properties/Certificates",
                         "line": 4, "reason": "expected_property_array"}],
    }


def test_conditional_cloudformation_certificate_element_has_only_parent_diagnostic():
    source = (
        '{\n'
        '  "Conditions": {"UseA": {"Fn::Equals": ["yes", "yes"]}},\n'
        '  "Resources": {"Https": {"Type": "AWS::ElasticLoadBalancingV2::Listener", "Properties": {\n'
        '    "Certificates": [\n'
        '      {"Fn::If": ["UseA", {"CertificateArn": "A"}, {"CertificateArn": "B"}]}\n'
        '    ]\n'
        '  }}}\n'
        '}\n'
    )
    assert infra_inventory.inventory("edge.cfn.json", source) == {
        "findings": [],
        "diagnostics": [{"file": "edge.cfn.json", "pointer": "/Resources/Https/Properties/Certificates",
                         "line": 4, "reason": "cloudformation_intrinsic"}],
    }


def test_arm_custom_domain_literal_policy_independent_of_computed_name():
    policy, = example("azure/edge.arm.json")
    assert (policy["line"], policy["pointer"], policy["status"], policy["value"]) == (
        111, "/resources/4/properties/tlsSettings/serverTlsGroupPolicy", "literal", "Standard")
    assert policy["resource"] == {
        "type": "Microsoft.Cdn/profiles/customDomains", "anchor": "/resources/4",
        "name": {"pointer": "/resources/4/name", "line": 102, "status": "unresolved", "reason": "arm_expression"},
    }


def test_arm_escaped_opener_is_literal():
    escaped = "[[parameters('policy')]"
    report = infra_inventory.inventory("edge.arm.json", json.dumps({
        "$schema": ARM_SCHEMA,
        "resources": [{"type": "Microsoft.Cdn/profiles/customDomains", "name": "[[domain]",
                       "properties": {"tlsSettings": {"serverTlsGroupPolicy": escaped}}}],
    }))
    assert report["diagnostics"] == []
    policy, = report["findings"]
    assert policy["status"] == "literal" and policy["value"] == escaped
    assert policy["resource"]["name"]["status"] == "literal"
    assert policy["resource"]["name"]["value"] == "[[domain]"


@pytest.mark.parametrize(("suffix", "template"), [(".tf.json", "terraform"), (".tofu.json", "opentofu")])
def test_tf_family_encryption_and_key_reference_locations(suffix, template):
    # The unusual label exercises pointer escaping at the JSON layer, not provider validation.
    source = (
        '{\r\n'
        '  "resource": {"aws_ebs_volume": {\r\n'
        '    "literal~/volume": {\r\n'
        '      "\\u0065ncrypted":\r\n'
        '        true,\r\n'
        '      "kms_key_id": "alias/RSA_2048"\r\n'
        '    },\r\n'
        '    "computed": {\r\n'
        '      "encrypted": "${var.encrypted}",\r\n'
        '      "kms_key_id": "${aws_kms_key.edge.arn}"\r\n'
        '    },\r\n'
        '    "disabled": {\r\n'
        '      "encrypted": false\r\n'
        '    }\r\n'
        '  }}\r\n'
        '}\r\n'
    )
    file = f"config/storage{suffix}"
    report = infra_inventory.inventory(file, source)
    assert report == infra_inventory.inventory(file, source)
    assert report["diagnostics"] == []
    rows = report["findings"]
    assert [(row["line"], row["pointer"], row["status"], row.get("value")) for row in rows] == [
        (4, "/resource/aws_ebs_volume/literal~0~1volume/encrypted", "literal", True),
        (6, "/resource/aws_ebs_volume/literal~0~1volume/kms_key_id", "literal", "alias/RSA_2048"),
        (9, "/resource/aws_ebs_volume/computed/encrypted", "unresolved", None),
        (10, "/resource/aws_ebs_volume/computed/kms_key_id", "unresolved", None),
        (13, "/resource/aws_ebs_volume/disabled/encrypted", "literal", False),
    ]
    assert rows[0]["value"] is True and rows[-1]["value"] is False
    assert [row["property_path"] for row in rows] == [["encrypted"], ["kms_key_id"]] * 2 + [["encrypted"]]
    assert all(row["reason"] == "terraform_template_expression" for row in rows[2:4])
    assert all(row["format"] == template and "algorithm_hint" not in row for row in rows)


@pytest.mark.parametrize("suffix", [".tf.json", ".tofu.json"])
def test_tf_family_distinguishes_escaped_openers_from_later_active_openers(suffix):
    escaped = "$${var.policy}-%%{ if var.flag }"
    report = infra_inventory.inventory(f"edge{suffix}", json.dumps({
        "resource": {"google_compute_target_https_proxy": {
            "escaped": {"ssl_policy": escaped},
            "interpolation": {"ssl_policy": escaped + "${var.policy}"},
            "directive": {"ssl_policy": escaped + "%{ if var.flag }on%{ endif }"},
        }},
    }))
    assert report["diagnostics"] == []
    by_name = {row["resource"]["name"]["value"]: row for row in report["findings"]}
    assert set(by_name) == {"escaped", "interpolation", "directive"}
    assert by_name["escaped"]["status"] == "literal" and by_name["escaped"]["value"] == escaped
    for key in ("interpolation", "directive"):
        assert by_name[key]["status"] == "unresolved"
        assert by_name[key]["reason"] == "terraform_template_expression"
        assert "value" not in by_name[key]


def test_cloudformation_kms_key_spec_literal_reference_and_unrecognized_enum():
    def key(spec, resource_type="AWS::KMS::Key"):
        return {"Type": resource_type, "Properties": {"KeySpec": spec, "KeyUsage": "SIGN_VERIFY"}}

    report = infra_inventory.inventory("kms.cfn.json", json.dumps({
        "Parameters": {"Spec": {"Type": "String", "Default": "RSA_2048"}},
        "Resources": {"Literal": key("RSA_2048"), "Computed": key({"Ref": "Spec"}),
                      "Unknown": key("RSA_2049"), "Other": key("RSA_4096", "AWS::EC2::Volume")},
    }, indent=2))
    assert report["diagnostics"] == []
    literal, computed, unknown = report["findings"]
    assert literal["pointer"] == "/Resources/Literal/Properties/KeySpec"
    assert literal["status"] == "literal" and literal["value"] == "RSA_2048"
    assert literal["algorithm_hint"] == "RSA"
    assert computed["pointer"] == "/Resources/Computed/Properties/KeySpec"
    assert computed["status"] == "unresolved" and computed["reason"] == "cloudformation_ref"
    assert "value" not in computed and "algorithm_hint" not in computed
    assert unknown["status"] == "literal" and "algorithm_hint" not in unknown


def test_arm_key_vault_kty_literal_expression_and_unrelated_resources():
    kind = "Microsoft.KeyVault/vaults/keys"
    report = infra_inventory.inventory("keys.arm.json", json.dumps({
        "$schema": ARM_SCHEMA,
        "parameters": {"keyType": {"type": "string", "defaultValue": "RSA"}},
        "resources": [
            {"type": kind, "name": "vault/literal", "properties": {"kty": "RSA-HSM"}},
            {"type": kind, "name": "vault/computed", "properties": {"kty": "[parameters('keyType')]"}},
            {"type": kind, "name": "vault/unknown", "properties": {"kty": "RSA-similar"}},
            {"type": "Microsoft.KeyVault/vaults", "name": "vault", "properties": {"kty": "RSA"}},
            {"type": "Microsoft.Cdn/profiles/afdEndpoints/routes", "name": "profile/endpoint/route",
             "properties": {"tlsSettings": {"serverTlsGroupPolicy": "Standard"}}},
        ],
    }, indent=2))
    assert report["diagnostics"] == []
    literal, computed, unknown = report["findings"]
    assert literal["pointer"] == "/resources/0/properties/kty"
    assert literal["status"] == "literal" and literal["value"] == "RSA-HSM"
    assert literal["algorithm_hint"] == "RSA"
    assert computed["pointer"] == "/resources/1/properties/kty"
    assert computed["status"] == "unresolved" and computed["reason"] == "arm_expression"
    assert "value" not in computed and "algorithm_hint" not in computed
    assert unknown["status"] == "literal" and "algorithm_hint" not in unknown


def test_untyped_documents_and_non_json_are_not_inventory():
    untyped = '{"resources":[{"type":"Microsoft.KeyVault/vaults/keys","properties":{"kty":"RSA"}}]}'
    assert infra_inventory.inventory("ordinary.json", untyped) == {"findings": [], "diagnostics": []}
    assert infra_inventory.inventory("main.tf", "not read as native HCL") == {"findings": [], "diagnostics": []}
    assert infra_inventory.inventory("main.tf.json", '{"resource":{"unrelated":42}}') == {
        "findings": [], "diagnostics": [],
    }
    with pytest.raises(ValueError, match="repository-relative"):
        infra_inventory.inventory("../outside.tf.json", "{}")


@pytest.mark.parametrize("file", ["main.tf.json", "main.tofu.json"])
def test_malformed_tf_family_resource_scope_has_key_diagnostic(file):
    assert infra_inventory.inventory(file, '{\n  "resource": 42\n}') == {
        "findings": [],
        "diagnostics": [{"file": file, "pointer": "/resource", "line": 2, "reason": "expected_resource_object"}],
    }


@pytest.mark.parametrize(("source", "line", "reason"), [
    ('{\n  "resource": {},\n  "\\u0072esource": {}\n}', 3, "duplicate_member"),
    ('{"resource":{"google_compute_ssl_policy":{"edge":{\n"post_quantum_key_exchange":"ENABLED",\n'
     '"post_quantum_key_exchange":"DISABLED"}}}}', 3, "duplicate_member"),
    ('{\n  "resource": [1,]\n}', 2, "invalid_json"),
    ('{\n  "resource": NaN\n}', 2, "invalid_json"),
])
def test_invalid_json_never_emits_a_partial_inventory(source, line, reason):
    assert infra_inventory.inventory("main.tf.json", source) == {
        "findings": [], "diagnostics": [{"file": "main.tf.json", "line": line, "reason": reason}],
    }


@pytest.mark.parametrize(("name", "limit", "source", "reason"), [
    ("MAX_JSON_BYTES", 7, '{"θ":0}', "json_size_limit"),
    ("MAX_JSON_DEPTH", 1, '{"outer":{"inner":0}}', "json_depth_limit"),
    ("MAX_JSON_NODES", 2, '{"outer":[0,0]}', "json_node_limit"),
])
def test_json_work_is_bounded(monkeypatch, name, limit, source, reason):
    monkeypatch.setattr(infra_inventory, name, limit)
    assert infra_inventory.inventory("main.tf.json", source) == {
        "findings": [], "diagnostics": [{"file": "main.tf.json", "line": 1, "reason": reason}],
    }


def test_scan_opt_in_preserves_default_and_other_inventory(tmp_path, capsys, monkeypatch):
    (tmp_path / "app.py").write_text(
        "import hashlib, httpx\nhashlib.sha256(data)\nhttpx.get('https://orders.example.test')\n",
        encoding="utf-8",
    )
    (tmp_path / "main.tofu.json").write_text(
        '{"resource":{"aws_ebs_volume":{"disk":{"encrypted":false}}}}', encoding="utf-8",
    )
    (tmp_path / "broken.cfn.json").write_text("{", encoding="utf-8")
    (tmp_path / "ingress.k8s.json").write_text(json.dumps(ingress_manifest(), indent=2), encoding="utf-8")
    (tmp_path / "ordinary.json").write_text("{", encoding="utf-8")
    (tmp_path / "native.tf").write_text("not parsed", encoding="utf-8")
    (tmp_path / "native.yaml").write_text("not parsed", encoding="utf-8")
    (tmp_path / "vendor").mkdir()
    (tmp_path / "vendor" / "ignored.arm.json").write_text("{", encoding="utf-8")
    args = [str(tmp_path), "--no-progress"]
    baseline = scan.scan(tmp_path)
    assert baseline["findings"]
    examined = []
    inventory = infra_inventory.inventory

    def tracked(file, text):
        examined.append(file)
        return inventory(file, text)

    monkeypatch.setattr(infra_inventory, "inventory", tracked)
    assert scan.main(args) == 0
    default = capsys.readouterr()
    assert default.err == "" and default.out == json.dumps(baseline, indent=2) + "\n"
    assert scan.main([*args, "--format", "sarif"]) == 0
    assert capsys.readouterr().out == json.dumps(sarif.to_sarif(baseline), indent=2) + "\n"
    assert scan.main([*args, "--crypto-inventory"]) == 0
    crypto = capsys.readouterr().out
    source_crypto = json.loads(crypto)["crypto_inventory"]
    assert source_crypto["findings"]
    assert source_crypto == crypto_inventory.inventory(tmp_path, scan.SKIP)
    assert examined == []

    assert scan.main([*args, "--crypto-inventory", "--infra-inventory"]) == 2
    captured = capsys.readouterr()
    assert captured.err == ""
    report = json.loads(captured.out)
    infra = report.pop("infra_inventory")
    assert json.dumps(report, indent=2) + "\n" == crypto
    assert examined == ["broken.cfn.json", "ingress.k8s.json", "main.tofu.json"]
    assert infra["schema_version"] == 1
    ingress, pending, row = infra["findings"]
    assert ingress["file"] == pending["file"] == "ingress.k8s.json"
    assert (ingress["line"], ingress["pointer"], ingress["value"]) == (
        10, "/spec/tls/0/secretName", "demo-ingress-cert",
    )
    assert (pending["line"], pending["pointer"], pending["reason"]) == (
        13, "/spec/tls/1/secretName", "cluster_template_expression",
    )
    assert pending["status"] == "unresolved" and "value" not in pending
    assert ingress["resource"] == {
        "type": "Ingress", "api_version": "networking.k8s.io/v1", "anchor": "",
        "name": {"status": "literal", "value": "demo-kubernetes", "pointer": "/metadata/name", "line": 5},
        "namespace": {"status": "omitted"},
    }
    assert row["file"] == "main.tofu.json" and row["value"] is False
    assert infra["diagnostics"] == [{"file": "broken.cfn.json", "line": 1, "reason": "invalid_json"}]


def test_infra_scan_status_with_unresolved_value_and_sarif_rejection(tmp_path, capsys):
    (tmp_path / "main.tf.json").write_text(
        '{"resource":{"aws_ebs_volume":{"disk":{"encrypted":"${var.enabled}"}}}}', encoding="utf-8",
    )
    args = [str(tmp_path), "--no-progress", "--infra-inventory"]
    assert scan.main(args) == 0
    infra = json.loads(capsys.readouterr().out)["infra_inventory"]
    row, = infra["findings"]
    assert row["status"] == "unresolved" and infra["diagnostics"] == []
    with pytest.raises(SystemExit) as exc:
        scan.main([*args, "--format", "sarif"])
    assert exc.value.code == 2
    rejected = capsys.readouterr()
    assert rejected.out == "" and "--infra-inventory requires JSON output" in rejected.err


def test_cluster_suffix_bounds_io_and_diagnostics(tmp_path, capsys, monkeypatch):
    (tmp_path / "ordinary.json").write_text("{", encoding="utf-8")
    (tmp_path / "ingress.json").write_text(json.dumps(ingress_manifest()), encoding="utf-8")
    monkeypatch.setattr(scan, "MAX_INFRA_FILES", 1)
    args = [str(tmp_path), "--no-progress", "--infra-inventory"]
    assert scan.main(args) == 0
    assert json.loads(capsys.readouterr().out)["infra_inventory"] == {
        "schema_version": 1, "findings": [], "diagnostics": [],
    }
    (tmp_path / "broken.k8s.json").write_text("{", encoding="utf-8")
    assert scan.main(args) == 2
    infra = json.loads(capsys.readouterr().out)["infra_inventory"]
    assert infra["findings"] == []
    assert infra["diagnostics"] == [{"file": "broken.k8s.json", "line": 1, "reason": "invalid_json"}]
    assert infra_inventory.inventory("ordinary.json", "{") == {"findings": [], "diagnostics": []}


@pytest.mark.parametrize(("bad", "namespace", "namespace_status"), [
    ("", "raw-namespace-sentinel", "declared"),
    ("malformed-sentinel\nname", "raw-namespace-sentinel", "declared"),
    ("malformed-sentinel!", "{{ .Values.raw-namespace-sentinel }}", "unresolved"),
])
def test_cluster_scan_omits_raw_namespace_and_malformed_literals(tmp_path, capsys, bad, namespace, namespace_status):
    manifest = ingress_manifest()
    manifest["metadata"].update(name=bad, namespace=namespace)
    manifest["spec"]["tls"][0]["secretName"] = bad
    (tmp_path / "entry.k8s.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    assert scan.main([str(tmp_path), "--no-progress", "--infra-inventory"]) == 0
    output = capsys.readouterr()
    for sentinel in ("raw-namespace-sentinel", "malformed-sentinel"):
        assert sentinel not in output.out and sentinel not in output.err
    malformed, templated = json.loads(output.out)["infra_inventory"]["findings"]
    assert malformed["status"] == "unresolved" and malformed["reason"] == "cluster_invalid_literal"
    assert "value" not in malformed and templated["reason"] == "cluster_template_expression"
    name = malformed["resource"]["name"]
    assert name == {"status": "unresolved", "reason": "cluster_invalid_literal", "pointer": "/metadata/name", "line": 5}
    expected = {"status": namespace_status, "pointer": "/metadata/namespace", "line": 6}
    if namespace_status == "unresolved":
        expected["reason"] = "cluster_template_expression"
    assert malformed["resource"]["namespace"] == expected


def test_infra_scan_short_read_does_not_hide_trailing_invalid_json(tmp_path, capsys, monkeypatch):
    path = tmp_path / "main.tf.json"
    path.write_bytes(b"{}x")
    requested = []

    class ShortReader(BytesIO):
        def read(self, size):
            requested.append(size)
            return super().read(min(size, 2))

    def short_open(candidate, mode, buffering):
        assert candidate == path.resolve() and mode == "rb" and buffering == 0
        return ShortReader(b"{}x")

    monkeypatch.setattr(scan, "MAX_INFRA_BYTES", 8)
    monkeypatch.setattr(Path, "open", short_open)
    assert scan.main([str(tmp_path), "--no-progress", "--infra-inventory"]) == 2
    infra = json.loads(capsys.readouterr().out)["infra_inventory"]
    assert requested == [9, 7, 6]
    assert infra["findings"] == []
    assert infra["diagnostics"] == [{"file": "main.tf.json", "line": 1, "reason": "invalid_json"}]


def test_infra_scan_skips_symlink_files_and_directories(tmp_path):
    root = tmp_path / "scan"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    source = outside / "bad.tf.json"
    source.write_text("{", encoding="utf-8")
    try:
        (root / "link.tf.json").symlink_to(source)
        (root / "linked-dir").symlink_to(outside, target_is_directory=True)
    except (NotImplementedError, OSError):
        pytest.skip("symlink creation unavailable")
    assert scan.scan_infra(root) == {"schema_version": 1, "findings": [], "diagnostics": []}


@pytest.mark.parametrize(("file_limit", "byte_limit", "total_limit", "expected", "examined"), [
    (3, 5, 20, [("b.tf.json", "json_size_limit")], ["a.tf.json", "c.tf.json"]),
    (3, 20, 6, [("b.tf.json", "infra_total_size_limit")], ["a.tf.json"]),
    (1, 20, 20, [("b.tf.json", "infra_file_count_limit")], ["a.tf.json"]),
    (3, 20, 20, [("b.tf.json", "invalid_utf8")], ["a.tf.json", "c.tf.json"]),
])
def test_infra_scan_read_budget_and_predecode_limits(
        tmp_path, monkeypatch, file_limit, byte_limit, total_limit, expected, examined):
    (tmp_path / "a.tf.json").write_bytes(b"{}")
    (tmp_path / "b.tf.json").write_bytes(b"\xff" * 10)
    (tmp_path / "c.tf.json").write_bytes(b"{}")
    monkeypatch.setattr(scan, "MAX_INFRA_FILES", file_limit)
    monkeypatch.setattr(scan, "MAX_INFRA_BYTES", total_limit)
    monkeypatch.setattr(infra_inventory, "MAX_JSON_BYTES", byte_limit)
    calls = []
    budget = total_limit
    original_open = Path.open

    @contextmanager
    def checked_open(path, mode, buffering):
        assert mode == "rb" and buffering == 0
        allowance = min(byte_limit, budget) + 1
        with original_open(path, mode, buffering) as source:
            class Reader:
                def read(self, size):
                    nonlocal allowance, budget
                    assert size == allowance > 0
                    data = source.read(size)
                    budget -= len(data)
                    allowance -= len(data)
                    return data

            yield Reader()

    def record(file, text):
        assert text == "{}"
        calls.append(file)
        return {"findings": [], "diagnostics": []}

    monkeypatch.setattr(infra_inventory, "inventory", record)
    monkeypatch.setattr(Path, "open", checked_open)
    assert scan.scan_infra(tmp_path)["diagnostics"] == [
        {"file": file, "reason": reason} for file, reason in expected
    ]
    assert calls == examined


def test_arm_marks_literal_name_ambiguity_even_without_second_field():
    kind = "Microsoft.KeyVault/vaults/keys"
    result = infra_inventory.inventory("keys.arm.json", json.dumps({
        "$schema": ARM_SCHEMA,
        "resources": [
            {"type": kind, "name": "vault/shared", "properties": {"kty": "RSA"}},
            {"type": kind.lower(), "name": "VAULT/SHARED"},
            {"type": kind, "name": "vault/unique", "properties": {"kty": "RSA"}},
        ],
    }))
    assert result["diagnostics"] == []
    shared, unique = result["findings"]
    assert shared["resource"]["name"]["value"] == "vault/shared"
    assert shared["resource"]["name_ambiguous"] is True
    assert unique["resource"]["name_ambiguous"] is False


@pytest.mark.parametrize(("issuer", "issuer_kind", "name_status", "kind_status"), [
    ("{{ .Values.issuerName }}", "Issuer", "unresolved", "literal"),
    ("demo-issuer", "{{ .Values.issuerKind }}", "literal", "unresolved"),
])
def test_certificate_issuer_and_algorithm_key_locations(issuer, issuer_kind, name_status, kind_status):
    source = json.dumps({
        "apiVersion": "cert-manager.io/v1", "kind": "Certificate", "metadata": {"name": "demo-cert-manager"},
        "spec": {"secretName": "demo-issued-certificate", "dnsNames": ["demo.example.test"],
                 "issuerRef": {"name": issuer, "kind": issuer_kind}, "privateKey": {"algorithm": "RSA", "size": 2048}},
    }, indent=2)
    result = infra_inventory.inventory("certificate.k8s.json", source)
    assert result["diagnostics"] == []
    name, kind, algorithm = result["findings"]
    assert (name["line"], name["pointer"], name["status"]) == (13, "/spec/issuerRef/name", name_status)
    assert (kind["line"], kind["pointer"], kind["status"]) == (14, "/spec/issuerRef/kind", kind_status)
    for row, value in ((name, issuer), (kind, issuer_kind)):
        if row["status"] == "literal":
            assert row["value"] == value
        else:
            assert row["reason"] == "cluster_template_expression" and "value" not in row
    assert (algorithm["line"], algorithm["pointer"], algorithm["value"], algorithm["algorithm_hint"]) == (
        17, "/spec/privateKey/algorithm", "RSA", "RSA",
    )
    assert all(row["format"] == "cluster" and row["evidence_kind"] == "configuration" for row in result["findings"])


def test_gateway_modes_and_credentials_are_declarations():
    source = json.dumps({
        "apiVersion": "networking.istio.io/v1", "kind": "Gateway", "metadata": {"name": "demo-istio"},
        "spec": {"servers": [
            {"port": {"number": 443, "name": "https", "protocol": "HTTPS"}, "hosts": ["demo.example.test"],
             "tls": {"mode": "SIMPLE", "credentialName": "{{ .Values.gatewayCredential }}"}},
            {"port": {"number": 8443, "name": "other", "protocol": "HTTPS"}, "hosts": ["other.example.test"],
             "tls": {"mode": "${var.gateway_mode}", "credentialName": "demo-gateway-credential"}},
        ]},
    }, indent=2)
    source = source.replace('"credentialName":', '"credential\\u004eame":', 1)
    result = infra_inventory.inventory("gateway.k8s.json", source)
    assert result["diagnostics"] == []
    rows = result["findings"]
    assert [(row["line"], row["pointer"], row["status"], row.get("value")) for row in rows] == [
        (19, "/spec/servers/0/tls/mode", "literal", "SIMPLE"),
        (20, "/spec/servers/0/tls/credentialName", "unresolved", None),
        (33, "/spec/servers/1/tls/mode", "unresolved", None),
        (34, "/spec/servers/1/tls/credentialName", "literal", "demo-gateway-credential"),
    ]
    assert all(row["reason"] == "cluster_template_expression" for row in rows if row["status"] == "unresolved")
    assert all("algorithm_hint" not in row for row in rows)


def test_image_policy_secret_reference_and_digest_key_locations():
    source = json.dumps({
        "apiVersion": "policy.sigstore.dev/v1beta1", "kind": "ClusterImagePolicy",
        "metadata": {"name": "demo-sigstore"},
        "spec": {"images": [{"glob": "registry.example.test/demo/**"}], "authorities": [
            {"name": "demo", "key": {"hashAlgorithm": "sha256", "secretRef": {"name": "demo-public-key"}}},
            {"name": "deferred", "key": {"secretRef": {"name": "{{ .Values.signingKeyReference }}"}}},
        ]},
    }, indent=2)
    result = infra_inventory.inventory("policy.k8s.json", source)
    assert result["diagnostics"] == []
    digest, key, pending = result["findings"]
    assert (digest["line"], digest["pointer"], digest["value"], digest["algorithm_hint"]) == (
        17, "/spec/authorities/0/key/hashAlgorithm", "sha256", "SHA-256",
    )
    assert (key["line"], key["pointer"], key["value"]) == (
        19, "/spec/authorities/0/key/secretRef/name", "demo-public-key",
    )
    assert (pending["line"], pending["pointer"], pending["reason"]) == (
        27, "/spec/authorities/1/key/secretRef/name", "cluster_template_expression",
    )
    assert pending["status"] == "unresolved" and "value" not in pending
    assert all("algorithm_hint" not in row for row in (key, pending))


@pytest.mark.parametrize("changes", [
    {"apiVersion": "networking.k8s.io/v1beta1"}, {"kind": "Secret"}, {"kind": "List"},
    {"apiVersion": "networking.istio.io/v1"},
])
def test_cluster_lookalikes_are_not_inventory(changes):
    document = {**ingress_manifest(), **changes}
    for data in (document, [ingress_manifest()]):
        assert infra_inventory.inventory("candidate.k8s.json", json.dumps(data)) == {"findings": [], "diagnostics": []}
