# Verification record

The probe made fresh, certificate-verified TLS 1.3 connections to loopback servers. The AWS, Google Cloud and Azure templates received local structural checks. Live cloud validation remains open for all three.

| Local server policy | Mixed offer | Hybrid-only offer | Classical-only offer |
|---|---|---|---|
| Hybrid and classical | X25519MLKEM768 | X25519MLKEM768 | X25519 |
| Hybrid only | X25519MLKEM768 | X25519MLKEM768 | Handshake rejected |

The checker also detected a policy mismatch on a classical-only server. It reported indeterminate results for an untrusted certificate, a hostname mismatch and a closed port. An invalid endpoint URL failed before a report was written. Reusing an output directory preserved its original report.

The three provider-labeled reports were generated from local connections using the compatibility policy. Each PDF was opened and checked for the reported groups and its loopback label. The fourth [sample report](samples/local-hybrid-only/report.json) records the local hybrid-only result.

## Cloud checks still open

| Template | Offline checks | Live evidence still needed |
|---|---|---|
| AWS CloudFormation | Resource and parameter references, HTTPS policy, certificate, subnet and tester network bindings | Stack creation, DNS, edge negotiation, optional connection-log delivery and cleanup |
| Google Cloud Terraform | Resource references, forwarding rule, attached SSL policy, managed certificate and bucket access | Provider initialization and plan, deployment, DNS and certificate activation, edge negotiation and cleanup |
| Azure ARM | Resource and parameter references, custom-domain TLS settings and staged route association | Resource validation, deployment, domain ownership and certificate activation, edge negotiation and cleanup |

No provider-side validation or provisioning was performed. No cloud resources were created. For commands to deploy and remove each example, see the [AWS](aws/README.md), [Google Cloud](gcp/README.md) and [Azure](azure/README.md) guides.

Run the structural checks and verify the archive contents from the extracted directory:

```sh
python3 validate_examples.py
sha256sum -c SHA256SUMS
```
