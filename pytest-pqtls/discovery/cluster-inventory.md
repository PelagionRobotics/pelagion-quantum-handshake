# Cluster declarations in infrastructure inventory

```sh
pqtls-scan /path/to/repo --infra-inventory > /path/outside/repo/inventory.json
python -m pytest_pqtls.discovery.cbom /path/outside/repo/inventory.json > /path/outside/repo/inventory.cdx.json
```

The JSON-only opt-in recognizes the following **single-object UTF-8 JSON** manifests named `*.k8s.json` by exact top-level `apiVersion` and `kind`. The explicit suffix keeps unrelated JSON out of the scan budget and verdict. Keep report output in a directory outside the scan root.

| API version and kind | Inventoried declarations |
|---|---|
| `networking.k8s.io/v1` `Ingress` ([Kubernetes Ingress TLS](https://kubernetes.io/docs/concepts/services-networking/ingress/#tls)) | `spec.tls[].secretName` |
| `cert-manager.io/v1` `Certificate` ([cert-manager API](https://cert-manager.io/docs/reference/api-docs/#cert-manager.io/v1.CertificateSpec)) | `spec.issuerRef.name`, `spec.issuerRef.kind`, and optional `spec.privateKey.algorithm` |
| `networking.istio.io/v1` `Gateway` ([Istio server TLS settings](https://istio.io/latest/docs/reference/config/networking/gateway/#ServerTLSSettings)) | `spec.servers[].tls.mode`, `spec.servers[].tls.credentialName` |
| `policy.sigstore.dev/v1beta1` `ClusterImagePolicy` ([Sigstore policy-controller](https://docs.sigstore.dev/policy-controller/overview/#configuring-image-policy)) | `spec.authorities[].key.secretRef.name` and optional `spec.authorities[].key.hashAlgorithm` |

Each finding has `format: "cluster"`, configuration evidence, the resource API version and kind, an empty resource anchor (the JSON Pointer for the document root), and the property’s document JSON Pointer and exact 1-based key line. Resource and reference names must use lowercase DNS-subdomain syntax (up to 253 characters). Issuer kinds use a leading ASCII letter followed by ASCII letters or digits; TLS modes and algorithm labels use ASCII letters, digits, `_` or `-` and start with a letter or digit. These tokens are limited to 63 characters. These are lexical checks, not API validation. Strings containing `{{`, `${`, or `%{` remain unresolved without evaluation. Invalid literals also remain unresolved with a reason; the original strings are not emitted.

The scanner and CBOM preserve the `metadata.namespace` state (`declared`, `unresolved`, or `omitted`) and its key pointer and line when known, never its raw value. A declared namespace must use lowercase DNS-label syntax. Omission does not assign a namespace, including `default`. A declared issuer name, TLS Secret or credential name, or signing Secret name is a reference, not the referenced object.

The scanner does not follow references or open referenced Secret or key files, extract Secret contents or key material, render Helm, read native YAML or multidocument input, open a cluster connection, or verify images, signatures, or TLS. Other API versions and kinds, collection objects such as `List`, and JSON root arrays produce no cluster findings. This is separate from live NGINX configuration drift and cannot establish deployed or effective policy.

The pass applies the existing directory exclusions and skips symlinks. Only `.tf.json`, `.tofu.json`, `.cfn.json`, `.arm.json`, and `.k8s.json` count toward the existing limits: 1,024 files, 1 MiB per file, and 16 MiB aggregate, with a one-byte overflow check. It reads within budget before decoding; JSON depth is capped at 64 and parsed value nodes at 30,000 per file. Duplicate keys reject the document. Unselected files, even malformed ones, are ignored. Malformed, unreadable, or over-limit selected files can make the opted-in scan exit 2 with diagnostics; an unresolved declaration alone is not a scan error. Without the flag the default report and status are unchanged.

The CBOM exporter checks the saved report for the `.k8s.json` suffix, consistent typed source claims, the document root and property pointers, and a validated literal resource name. It applies the same literal checks even to saved records that become unresolved metadata. It does not reopen manifests or verify deployed resources. It preserves the saved report pointer separately from the original property pointer. CBOM references use the file, format, API version, kind, namespace state, resource name, and supported property role. Array indices only locate source evidence. Repeated roles and contradictory claims at one document root remain metadata.

Only exact, explicitly declared cert-manager values `RSA`, `ECDSA`, and `Ed25519`, and the Sigstore value `sha256` (exported as `SHA-256`), can become cluster `cryptographic-asset` components. Missing or unsupported optional algorithms produce no algorithm asset; literal non-algorithm declarations can be exported as configuration `data` when their identity is unambiguous. These records describe declarations, not keys, certificates, or verified negotiations.
