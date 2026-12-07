"""Offline cross-checks for the three example templates and their reference reports."""
from pathlib import Path
import json
import re
from urllib.parse import urlsplit
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent


def read_json(path):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"{path}: duplicate key {key}")
            result[key] = value
        return result
    return json.loads((ROOT / path).read_text(encoding="utf-8"), object_pairs_hook=unique)


def check(test, note):
    if not test:
        raise ValueError(note)


def verify_aws():
    template = read_json("aws/edge.cfn.json")
    values = read_json("aws/parameters.example.json")
    check(set(template["Parameters"]) == {p["ParameterKey"] for p in values}, "AWS parameter set")
    resources = template["Resources"]
    def verify(node):
        if isinstance(node, dict):
            if "Ref" in node:
                name = node["Ref"]
                check(name in resources or name in template["Parameters"] or name == "AWS::NoValue", "AWS Ref: " + name)
            if "Fn::GetAtt" in node:
                check(node["Fn::GetAtt"][0] in resources, "AWS GetAtt")
            if "Fn::If" in node:
                check(node["Fn::If"][0] in template["Conditions"], "AWS conditional reference")
            for value in node.values():
                verify(value)
        elif isinstance(node, list):
            for value in node:
                verify(value)
    verify(template)
    listener = resources["Https"]["Properties"]
    check(listener["Port"] == 443 and listener["Protocol"] == "HTTPS" and listener["SslPolicy"] == "ELBSecurityPolicy-TLS13-1-3-PQ-2025-09", "AWS HTTPS listener")
    check(listener["Certificates"] == [{"CertificateArn":{"Ref":"CertificateArn"}}], "AWS certificate assignment")
    check(resources["Edge"]["Properties"]["Subnets"] == [{"Ref":"SubnetA"},{"Ref":"SubnetB"}], "AWS subnet bindings")
    check(resources["EdgeSecurityGroup"]["Properties"]["SecurityGroupIngress"][0]["CidrIp"] == {"Ref":"ProbeCidr"}, "AWS tester network")


def verify_gcp():
    tf = read_json("gcp/main.tf.json")
    params = read_json("gcp/terraform.tfvars.example.json")
    check(set(params) == set(tf["variable"]), "Terraform inputs")
    resources = tf["resource"]
    for expression in re.findall(r'\$\{([^}]+)\}', json.dumps(tf)):
        for kind,name in re.findall(r'\b(google_[a-z_]+)\.([a-z_]+)\.', expression):
            check(name in resources.get(kind,{}), f"Terraform resource reference {kind}.{name}")
        for variable in re.findall(r'\bvar\.([a-z_]+)', expression):
            check(variable in tf["variable"], "Terraform variable " + variable)
    proxy = resources["google_compute_target_https_proxy"]["edge"]
    policy = resources["google_compute_ssl_policy"]["edge"]
    check(policy["post_quantum_key_exchange"] == "ENABLED" and proxy["ssl_policy"] == "${google_compute_ssl_policy.edge.id}", "GCP attached PQ policy")
    check(proxy["ssl_certificates"] == ["${google_compute_managed_ssl_certificate.edge.id}"], "GCP certificate")
    check(resources["google_compute_global_forwarding_rule"]["edge"]["load_balancing_scheme"] == "EXTERNAL_MANAGED", "GCP load balancer scope")
    check(resources["google_storage_bucket"]["origin"]["public_access_prevention"] == "enforced", "GCP bucket access")


def verify_azure():
    arm = read_json("azure/edge.arm.json")
    params = read_json("azure/parameters.example.json")["parameters"]
    check(set(params) == set(arm["parameters"]), "ARM inputs")
    for name in re.findall(r"parameters\('([^']+)'\)", json.dumps(arm)):
        check(name in params, "ARM parameter " + name)
    entries = {r["type"]:r for r in arm["resources"]}
    check(len(entries) == 6 and len(arm["resources"]) == 6, "ARM resource inventory")
    for expr in re.findall(r"resourceId\('([^']+)'", json.dumps(arm["resources"])):
        check(expr in entries, "ARM resource reference " + expr)
    prefix = "Microsoft.Cdn/profiles"
    tls = entries[prefix + "/customDomains"]["properties"]["tlsSettings"]
    check(tls["serverTlsGroupPolicy"] == "Standard" and tls["certificateType"] == "ManagedCertificate", "Front Door policy or certificate")
    route = entries[prefix + "/afdEndpoints/routes"]["properties"]
    check(route["supportedProtocols"] == ["Https"] and route["forwardingProtocol"] == "HttpsOnly", "Front Door route TLS")
    check("parameters('bindDomain')" in route["customDomains"] and params["bindDomain"]["value"] is False, "Front Door phased association")


def verify_samples():
    for slug in ("aws-alb","gcp-alb","azure-front-door"):
        folder = ROOT / "samples" / slug
        r = read_json(folder / "report.json")
        check(r["provenance"] == "Local loopback demonstration" and r["peer_ip"] == "127.0.0.1" and r["profile"] == slug, "Sample provenance")
        check(r["verdict"] == "match" and r["exit_code"] == 0 and len(r["offers"]) == 3, "Sample outcomes")
        check({row["offer"] for row in r["offers"]} == {"mixed","hybrid_only","classical_only"}, "Sample offers")
        check((folder / "report.pdf").read_bytes().startswith(b"%PDF-"), "PDF header")
        check(r["provenance"] in (folder / "report.html").read_text(), "HTML provenance")
    wheel = next((ROOT / "vendor").glob("*.whl"))
    with ZipFile(wheel) as archive:
        check(archive.testzip() is None and "pytest_pqtls/drift.py" in archive.namelist(), "Bundled wheel")
    for md in ROOT.rglob("*.md"):
        for link in re.findall(r'\[[^\]]+\]\(([^ )]+)\)', md.read_text()):
            u = urlsplit(link)
            if not u.scheme and u.path:
                check((md.parent/u.path).is_file(), f"{md.name}: missing {link}")


if __name__ == "__main__":
    for provider, verify in (("AWS",verify_aws),("GCP",verify_gcp),("Azure",verify_azure),("Samples and links",verify_samples)):
        verify()
        print(provider + ": offline checks passed")
