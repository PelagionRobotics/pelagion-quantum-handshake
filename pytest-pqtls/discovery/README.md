# Repository discovery and TLS checks

Install PQ-TLS 0.10.1 as in the [first-run guide](../../docs/first-run.md), or from the toolkit directory as below. The client certificate fields of a target entry are in the source tree only. The 0.10.1 wheel and earlier wheels do not have them, so for those fields install from the toolkit directory of this checkout. The offline scanner runs on Python 3.10+. For a measured endpoint result use a Python with TLS group reporting, such as Python 3.15 with OpenSSL 3.5.

```sh
python -m pip install .
pqtls-scan /path/to/repo > inventory.json
pqtls-scan-check /path/to/repo --config deployment.json --require-hybrid > checks.json
```

The second command performs discovery itself. Save the first report when you want to inspect source coverage independently. Both reports are JSON on stdout; the scanner's default is `schema_version: 1`. Ordinary shell redirection works in CI.

## Terminal progress

In an interactive terminal, both commands display an animated scan line and a summary on stderr. The combined command's summary line shows a refused count when it is not zero. The combined command announces each matched origin as its check starts. Redirect stdout to save the JSON report. Use `--no-progress` for quiet output. Setting `NO_COLOR=1` turns off color. Progress is suppressed when stderr is redirected, in CI with the `CI` environment variable set, or when `TERM=dumb`. There is no minimum display time.

## Map the deployment once

Copy [deployment.example.json](deployment.example.json) to `deployment.json` for each environment. Use the actual TLS hostnames for that deployment. A service directory can contain any number of handlers.

```json
{
  "targets": [
    {"origin": "https://orders.example.com", "route_roots": ["services/orders"]},
    {"origin": "https://billing.example.com", "env_keys": ["BILLING_URL"]}
  ]
}
```

- A route under `services/orders` maps to the orders origin. Use `"."` for a single-service repository. The most specific matching directory wins. Assign the same directory to multiple origins to check multiple public listeners.
- A supported client call that names `https://billing.example.com/invoices` maps to the billing origin directly. For a recognized reference such as `httpx.get(os.getenv("BILLING_URL"))`, the explicit env-key mapping supplies the origin. The scanner never reads environment values from the application or its .env files.
- Each distinct matched HTTPS hostname and port is probed once by default, using that hostname for certificate verification and, where applicable, SNI. Paths and queries do not create extra probes. Configured origins with no matching declarations are listed at the end. Hosts seen only in source stay untested until mapped in the configuration.
- Supply `--ca-file internal-ca.pem` for private PKI. An empty value stops the check with exit 2. The connector also accepts the existing probe timeout and retry settings such as `--timeout 4 --retries 1`.
- To present a client certificate to an origin (source tree only, not in the 0.10.1 wheel), add `client_cert` and `client_key` to its target entry, and `client_key_passphrase_env` (the name of an environment variable that holds the passphrase) for an encrypted key. Relative paths are resolved against the directory of the config file; absolute paths are kept. A certificate is presented only to the origin it is configured for. The [probe guide](../README.md#check-an-endpoint-that-asks-for-a-client-certificate) lists the rules for the files and the passphrase.

```json
{"origin": "https://billing.example.com", "env_keys": ["BILLING_URL"],
 "client_cert": "billing-client.pem", "client_key": "billing-client.key"}
```

## Read a finding

A FastAPI handler in `services/orders/api.py` and a request to billing produce two kinds of records. Source locations use POSIX paths relative to the scan root and positive 1-based lines when safely located; unknown locations are not guessed. Records identify the framework and declaration. The combined report adds `targets`, which reference the shared `endpoint_checks` entries. To see the negotiation outcome for a route, look up each of its target keys. Outbound URL paths, credentials and query values are omitted from target records.

A source declaration or configured mapping is not a measurement. The `group` records what the toolkit's verified probe negotiated with that origin. To measure what your application's own HTTP client negotiates, exercise that client against the existing `pq_tls_server` fixture. The existing collector counts deployed requests from TLS terminator logs, not probe or fixture exchanges.

| Discovery adapter | Recognized source |
|---|---|
| FastAPI | App and router method decorators and explicit `add_api_route` calls, including simple imported routers. |
| Flask | App and blueprint method decorators, `route` and `add_url_rule`. |
| Django | Imported `django.urls.path` and `re_path` handler declarations across the source tree. |
| Spring on Java and Kotlin | Spring Web method mapping annotations including literal path arrays. Class-level mapping prefixes are excluded from the method inventory. |
| Python outbound | Common Requests and HTTPX methods, including locally bound sessions/clients, HTTPX base URLs, and direct environment-key references. A name is followed through the whole file, and [every value it can have](#when-a-destination-stays-unresolved) counts. |
| JVM outbound | Common typed RestTemplate calls and WebClient/RestClient construction and fluent URI expressions. Literal HTTPS origins and direct `System.getenv` keys are recognized. A client name counts when the file declares it once. |

Source discovery is best effort. Route strings are local declaration fragments. Mounted prefixes, Django includes, and runtime router registration can change the deployed URL. Unsupported wrappers, generated routes, Spring functional routers, and dynamic metaprogramming can be missed. Source presence alone does not establish that a declaration is active. Point the scan at the intended application checkout or service subtree. Python environments, common build/vendor directories, symbolic links and Windows reparse points are skipped. Unreadable or unparseable supported files appear in `diagnostics`. So does a Python file that takes too much work to follow, with the reason `too_complex`. Its findings name no destination.

### When a destination stays unresolved

The scanner names a destination only when, as far as the file shows, the request can go to no other one. If it finds a second possible destination, the finding has no origin and counts as unresolved, so `pqtls-scan-check --require-hybrid` exits 2. In this example the request can go to two servers:

```python
url = "https://orders.example.com/v1"
if use_backup:
    url = "https://backup.example.com/v1"
httpx.get(url)
```

The same happens when a loop or another function changes the name, when the address is a function parameter, and when the file sets the `base_url` of an existing client.

In Python, the scanner also follows a client into the attributes, properties and functions of the same file, so it finds a call such as `self.client.get(f"/orders/{number}")`. It names the server when the file gives that attribute the same server everywhere. The call is found but stays unresolved when:

- the client comes in as a parameter, as in `Api(client)`, or only a type annotation shows that it is a client
- the attribute is a field of a data class, or the file sets it on an object that the scanner does not follow
- a related class in the file gives the attribute another client
- the address itself is kept in an attribute, as in `httpx.get(self.url)`

In Java and Kotlin, the client name must have a single declaration in the file, and the call must stand where that declaration applies. A parameter, a loop variable or a field of another object does not count. In Kotlin, a property of the class or file also does not count inside `with(x) { }`, `x.run { }`, `x.apply { }` and an extension function, because the name can mean a property of the other object there.

To resolve such a finding, give each destination a name of its own, or write the address in the call. If the code has to stay as it is, check each possible server with `pqtls-check --require-hybrid`.

The 0.10.1 wheel and earlier wheels name one of the possible destinations in most of these cases. That can be the wrong one, and the check then passes without testing the server that the code uses. They also leave every call through an attribute out of the report. A project that passed with such a wheel can therefore exit 2 with this source tree.

The scanner follows a Python client within one file and does not run the code. Some calls therefore do not appear in the report at all:

- A call through a client from another file. This includes an attribute of a base class from another file, and a parameter without a type annotation if only other files pass the client.
- A call through a client in a list or dictionary, as in `clients["orders"].get("/x")`.

A passing gate says nothing about such a call. An annotation such as `client: httpx.Client` makes a parameter or attribute visible. `unmatched_configured_origins` in the report lists the configured servers for which the scan found no call.

In other cases the scanner names the address that it can read, although the program uses another one:

- An address that another file sets, or that `exec` or `globals()` sets.
- In Java and Kotlin, a client of the same name that a nested class inherits from a class in another file.
- A Python attribute that is changed in a roundabout way: by a subclass in another file, through `setattr` under another name, under its private name as in `_Api__client`, or by a class made with `type(...)`.
- A Python method that runs with an object of an unrelated class, as in `Api.send(other)`.

## Representative discovery coverage

Use the repository's [Orders app](../examples/orders/app.py) for the default scan: its declared FastAPI routes are `/health` and `/orders`, and its HTTPX call references `ORDER_SERVICE_URL`. That reference is unresolved without an explicit mapping. The [HTTP discovery regressions](../tests/test_discovery.py) add sanitized Flask, Django, Java and Kotlin Spring cases, including look-alikes and parse failures. The opt-in [source crypto](../tests/test_crypto_inventory.py) and [infrastructure](../tests/test_infra_inventory.py) regressions cover the supported forms described below and distinguish unresolved inputs from positive findings.

These are checked-in examples, not evidence about a private repository or what a deployed app runs. Generated or dynamic routes and wrapper APIs can be missed. Source crypto recognition does not prove which dependency or backend is deployed; infrastructure declarations do not establish live policy. No additional discovery adapter is proposed on this evidence.

## Historical cloud demo disposition

The [cloud demo](../../examples/cloud/README.md) keeps its pinned `pytest_pqtls-0.8.0-py3-none-any.whl` unchanged for historical use. Its [verification record](../../examples/cloud/VERIFICATION.md) gives the loopback results under both server policies and the offline template checks; live cloud validation is still open. The 0.8.0 checker and a 0.10.0 build were also run side by side on the same loopback listeners and matched under both policies, as recorded in the [test-debt backlog](../../docs/test-debt-backlog.md).

## Use the result in CI

| Command | Exit behavior |
|---|---|
| `pqtls-scan` | 0 after a completed inventory, 2 for input errors, scan diagnostics, an unexpected error (with a traceback on stderr and no report) or a report that cannot be written to stdout. |
| `pqtls-scan-check` | 0 after writing the report, including when a measured endpoint is classical. Invalid input, an unexpected error or a report that cannot be written to stdout exits 2. |
| `pqtls-scan-check --require-hybrid` | 0 when at least one matched origin was tested, every result is hybrid, and recognized findings are fully mapped. 1 for a conclusive classical result with complete coverage of the findings. 2 for insufficient evidence, including zero checks, scan diagnostics, unresolved findings, or an inconclusive handshake. 3 when an endpoint is `refused`, meaning the server refused the client's certificate after the TLS handshake, and nothing is inconclusive or unresolved. |

Exit 2 for an unexpected error or an unwritable report is new in 0.10.1. The 0.10.0 wheel prints a traceback and exits 1 in those cases, or 120 when the write fails only as Python exits. On CPython 3.10 it can also lose a report of about 4 to 8 KB and still exit with its usual code and no message. With that wheel, check that the report is complete JSON before trusting the exit code.

In enforcement mode, insufficient evidence takes precedence in the exit code, then a refused endpoint (3), then a classical one (1). The report retains every classical result. A successful gate applies to the recognized and matched inventory in this run.

## Export SARIF

Opt in with `--format sarif`:

```sh
pqtls-scan /path/to/repo --format sarif > inventory.sarif
pqtls-scan-check /path/to/repo --config deployment.json --require-hybrid --format sarif > checks.sarif
```

The format changes stdout only. JSON remains the default; progress, diagnostics, and exit decisions still come from the same inventory and checks. Each `endpoint_checks` entry in the JSON report, and each mapped result in the SARIF output, carries `alert` and `client_certificate` when they apply. SARIF records scan diagnostics as unresolved warnings. `pqtls-scan` stays offline.

The export separates source declarations from mapped probe results. Each mapped result can refer back to its source declaration; its location is the declaration, not a network measurement site. In the combined report, unmapped findings and inconclusive checks stay unresolved. Locations require both a URI-escaped scan-root-relative path and a known 1-based line. Declarations with neither a usable location nor a stable source key are unresolved. Unlocated results, including any genuine probe observations, remain in the artifact without a fabricated annotation.

The `pqtlsFinding/v1` partial fingerprint is the project key: it uses the rule, relative path and declaration fields, with source-order tie breaking for identical anchors. Mapped probe keys also identify the target. Results with both a location and a project key additionally emit GitHub's `primaryLocationLineHash`, derived deterministically from the same key. Both values survive a line-only shift; this is not CodeQL's hashing algorithm.

This is a local SARIF 2.1.0 artifact targeting the documented GitHub subset. It does not upload anything, and hosted annotation and deduplication are not verified here. Keep the evidence artifact when a consumer cannot display an item, and use the original JSON when you need the full report. [Schema and consumer pins](../../docs/capability-requirements.md#consumer-schema-and-validator-pins)

## Export a CycloneDX CBOM

Convert a saved `pqtls-scan` or `pqtls-scan-check` JSON report (`schema_version: 1`):

```sh
python -m pytest_pqtls.discovery.cbom report.json > inventory.cdx.json
```

The converter is offline and emits CycloneDX JSON 1.6 on stdout. It exits 0 when it writes a report, including one with classical or unresolved evidence, and 2 for invalid or unreadable input. It does not rerun checks, reproduce their enforcement exit, or change the scanners' defaults.

For endpoint evidence, only a completed probe with a recognized hybrid or classical group yields a `cryptographic-asset` of asset type `algorithm`. The observed group is the component name and the `pqtls:tls:group` property, not the CycloneDX component `group` field. The `pqtls:evidence:report-pointer` JSON Pointer identifies the exact `endpoint_checks` entry in the input report. This is evidence from the toolkit's probe, not proof about the application's client or a full inventory of that endpoint.

HTTP declarations are `data` records with their scan-root-relative path, line when known, and a pointer back to the input finding. They identify no algorithm. Known algorithms from the opt-in code inventory become separate `cryptographic-asset` records marked `source-only`, with a JSON Pointer back to the exact finding. They are not verified negotiations. Unresolved declarations, unknown algorithms, inconclusive or unsupported checks, and scan diagnostics remain metadata, not crypto assets. References repeat for the same evidence: source references use the stable finding or declaration anchor, not the line number; observation references use the origin and case-insensitive group. Infrastructure evidence is labeled separately as described below. [Schema and validator pins](../../docs/capability-requirements.md#consumer-schema-and-validator-pins)

## Inventory source crypto

```sh
pqtls-scan /path/to/repo --crypto-inventory > inventory.json
```

This JSON-only option adds `crypto_inventory` (`schema_version: 1`, `findings`, and `diagnostics`); it cannot be combined with `--format sarif`. The existing HTTP findings, counts, and default output are unchanged. The separate inventory pass reads inert source and never imports or runs the application.

- **Python (`.py`):** Recognizes direct `hashlib` digest constructors and `hashlib.new`, plus `hmac.new` and `hmac.digest`, through unambiguous module-level imports, including import renames. Writes to recognized module members suppress those members across import aliases. Whole-module references, reused binding names (even in a nested scope), wildcard imports, and adjacent or scan-root modules of the same name can also suppress matches. Annotated assignments are inspected for calls in the value, not in the annotation. The scanner does not model runtime import resolution, reflection, or inter-file data flow.
- **JavaScript and TypeScript (`.js`, `.ts`):** In UTF-8 files, recognizes named ESM value imports of `createHash` and `createHmac` from the exact string `node:crypto`, including import renames. It recognizes direct calls at the start of top-level statements or in simple `const`/`let`/`var` initializers, with semicolon-delimited statements (EOF may end the last). Nested calls, `require`, type-only imports, annotated initializers, and indirect references are outside the subset. An alias used outside the supported call form may be suppressed. The lexer is not a JS/TS compiler; templates, possible regex or division, JSX/generics and unsupported tokens yield an incomplete-file diagnostic, not partial findings for that file.

Findings record a qualified API, a scan-root-relative path, and a 1-based line. The stable `finding_id` includes the rule, path, API, `scope` (Python's qualified enclosing names or `<module>` for top-level code), use, declared non-security intent, and `selector`, plus an occurrence number for identical anchors. It excludes line numbers, keys and payloads. The selector is a normalized digest from the small allowlist (MD5, SHA-1, SHA-2 and selected SHA-3 variants) or `unresolved`; unknown algorithms stay `null`.

A literal Python `usedforsecurity=False` records `non_security_intent: "declared"` (`null` otherwise). By itself it leaves use, severity, and readiness unknown. Only when the proven hash call's direct `.digest()` or `.hexdigest()` result populates a literal `checksum` mapping field does the scanner label declared checksum intent. That is still not proof of downstream use or readiness. The HMAC API identifies authentication-related use, not the application protocol or deployed key policy. A generic digest call establishes neither purpose. Confidence, severity, readiness and the recommendation reflect only this source evidence; they do not certify PQ readiness.

The crypto pass uses the existing directory exclusions and skips symlinks and Windows reparse points. It examines at most 1,024 eligible files, reads up to 256 KiB per file and 16 MiB total (with a one-byte limit check), and allows 20,000 lexer tokens per file. Read, decode, recognized parse, and limit failures are retained in diagnostics and make the scan exit 2 without hiding evidence from completed files. A clean run describes the supported patterns only; it is not proof of absence. [Opt-in capability contracts](../../docs/capability-requirements.md#opt-in-acceptance-matrix)

### Go and Java coverage

The opt-in pass recognizes these calls in supported contexts in UTF-8 `.go` and `.java` files:

| Source pattern | Resolved algorithm |
|---|---|
| Go `sha256.Sum256(payload)` | `SHA-256` |
| Go `hmac.New(sha1.New, key)` | `HMAC-SHA-1` |
| Java `java.security.MessageDigest.getInstance("SHA-256")` | `SHA-256` |
| Java `javax.crypto.Mac.getInstance("HmacSHA1")` | `HMAC-SHA-1` |

- **Go:** The selectors must come from the exact standard import paths `crypto/sha256`, `crypto/hmac`, or `crypto/sha1`, as applicable. Grouped imports and explicit aliases are supported; dot and blank imports, escaped import paths, custom packages, and look-alike selectors such as `holder.sha256.Sum256` are not. A potentially shadowed alias can be suppressed throughout the file. A proven `hmac.New` call with a configured or otherwise unproven digest factory remains unresolved; `sha1.New` is not counted as a separate finding. Comments and strings, including raw strings, do not produce matches.
- **Java:** The two fully qualified, single-argument factory calls above accept the shown plain string literals case-insensitively. A computed argument or unsupported literal in the qualified `MessageDigest.getInstance` form remains unresolved; other or computed `Mac` algorithms do not produce findings. Short names, provider overloads, and look-alike chains such as `holder.java.security.MessageDigest` are excluded. Call-like text inside comments, strings, character literals, and text blocks does not produce matches.
- **Java name resolution:** An ambiguous `java` or `javax` name in the file, or a top-level type with that name in another scanned file in the same package, suppresses the affected root. Files with wildcard or module imports or with `extends` or `implements` are skipped. There is no classpath resolution. Unicode escape spellings such as `\u000a` are rejected even in comments. If the scan cannot complete the Java package index, Java findings are withheld; completed findings from other languages are retained.

Go scopes use recognized function or receiver-method names, or `<module>` for recognized package `var` or `const` initializers. Package initializers containing function literals, unsupported bodies, and repeated `init` bodies in one file are skipped. Java scopes use enclosing type names and supported textual parameter types for methods and constructors, without parameter names. Empty parentheses distinguish a method such as `Use.Helper()` from the nested type `Use.Helper`. Unsupported signatures, colliding textual signatures within a type, anonymous class bodies, and enum bodies are skipped. Exceeding 64 nested named Java scopes produces a diagnostic without findings from that file.

These are `source-only` findings. A resolved SHA-256 digest has `purpose_unresolved`: its use, confidence, severity, and readiness are unknown. Resolved HMAC-SHA-1 has `keyed_hmac`, authentication-related use, confidence `api`, severity `warning`, and readiness `review`; that is not evidence of deployment or key policy. Unresolved algorithms retain `algorithm: null`, `selector: "unresolved"`, and unknown severity and readiness. Keys and payloads are not included. Eligible resolved rows export as `source-only` CBOM assets whose `pqtls:evidence:report-pointer` points to the exact `/crypto_inventory/findings/<index>` entry in the saved JSON; unresolved rows do not become assets.

The flag does not change the default JSON or the existing Java and Kotlin Spring HTTP discovery. Kotlin is not part of this crypto inventory subset.

### C, C++, and Rust coverage

| UTF-8 source | Recognized SHA-256 pattern | Examples outside the subset |
|---|---|---|
| C (`.c`) | A literal `#include <openssl/evp.h>` before simple file-scope function definitions, with a direct `EVP_DigestInit_ex(ctx, EVP_sha256(), 0)` in a named function. | A local function pointer named `EVP_DigestInit_ex` is not OpenSSL evidence. Calls made through a function pointer are missed. |
| C++ (`.cpp`) | The same include, but with a direct `::EVP_DigestInit_ex(ctx, ::EVP_sha256(), nullptr)` in a simple global function. | `local::EVP_DigestInit_ex` and member calls are not matches. Calls in a conditional preprocessor branch or an overloaded function with a shared name are missed. |
| Rust (`.rs`) | Explicit `use ::sha2::Digest;` and `use ::sha2::Sha256;` at file scope, with a direct `<Sha256 as Digest>::digest(data)` in a simple free function. | Imports from `crate::sha2` and shadowing bindings are not crate evidence. Generic trait dispatch such as `D::digest(data)`, indirect calls, and macro-generated calls are missed. |

`ctx` and `data` above stand for bare identifiers. The recognizers inspect direct statements, simple bindings or assignments, and direct `return` expressions; Rust also supports a direct tail expression. Nested or wrapped calls are outside the subset. A direct EVP initializer with the same argument shape but a bare, configured digest identifier remains unresolved. `EVP_sha256()` in the initializer is a selector, not a second finding.

The header and imports are offline source clues, not proof of which headers, library, or crate a build uses. C and C++ skip files with other preprocessor directives or includes; the scanner does not expand macros, follow includes, or evaluate conditional branches. Spliced lines, trigraphs, and preprocessor/delimiter digraphs are rejected. Rust does not follow modules, aliases, or re-exports and skips files with attributes or macro syntax. Comments and literals, including raw C++ and Rust strings and nested Rust block comments, do not supply bindings. Extra references to the tracked names can suppress the whole file rather than guess ownership. Files with unsupported top-level declarations are skipped, and duplicate function names provide no scope evidence for those bodies.

A Rust function containing a local `use` is ineligible, since a glob can shadow a crate binding without naming it. Rust recognizes LF and [CRLF](https://doc.rust-lang.org/reference/input-format.html#crlf-normalization) line endings. A remaining bare CR rejects the file rather than being treated as an LF that could end a `//` comment.

These recognizers use the same 1,024 eligible-file, 256 KiB per-file, 16 MiB aggregate, and 20,000 tokens-per-file limits above. Lexical or token-limit failures publish no partial findings from the affected file. Paths are relative to the scan root, lines are 1-based, and the containing function name is the scope. IDs do not change with a line-only shift. The CBOM gate allows only the reviewed SHA-256 selector/algorithm for these APIs and links each asset to its exact saved source finding.

| Cross-language source evidence | Reason | Use / confidence | Severity / readiness |
|---|---|---|---|
| Known SHA-256 digest (including the C, C++, and Rust forms above) | `purpose_unresolved` | `unknown` / `unknown` | `unknown` / `unknown` |
| Python digest with `usedforsecurity=False` feeding a literal `checksum` field directly | `declared_checksum_intent` | `non_security_checksum_intent` / `declared` | `info` / `unknown` |
| Known legacy HMAC, such as Go or Java HMAC-SHA-1 | `keyed_hmac` | `authentication_related` / `api` | `warning` / `review` |
| Recognized digest API with an unresolved selector | `algorithm_unresolved` | `unknown` / `unknown` | `unknown` / `unknown` |

An unproven API emits no finding. Unresolved algorithms stay `null` and do not become CBOM assets. No row proves execution, downstream use, key policy, TLS negotiation, or PQ readiness.

## Inventory infrastructure declarations

```sh
pqtls-scan /path/to/repo --infra-inventory > infra.json
python -m pytest_pqtls.discovery.cbom infra.json > infra.cdx.json
```

`--infra-inventory` adds a separate `infra_inventory` object (`schema_version: 1`, `findings`, and `diagnostics`) to `pqtls-scan` JSON. It can be combined with `--crypto-inventory`, but not with `--format sarif`. Without the flag, infrastructure files do not affect output or status. The HTTP and source-crypto results are unchanged.

| Candidate JSON | Supported declarations |
|---|---|
| Terraform `.tf.json` and OpenTofu `.tofu.json` resource blocks | GCP `google_compute_ssl_policy.post_quantum_key_exchange`, `google_compute_target_https_proxy.ssl_policy`; AWS `aws_ebs_volume.encrypted` (a JSON boolean) and `kms_key_id`. |
| Cloud templates `.cfn.json` or `.arm.json`, with typed CloudFormation `Resources` entries | `AWS::ElasticLoadBalancingV2::Listener` properties `SslPolicy` and `Certificates[n].CertificateArn`; `AWS::KMS::Key` property `KeySpec`. |
| Cloud templates `.cfn.json` or `.arm.json`, with an ARM `deploymentTemplate.json` schema URL and typed top-level `resources` | `Microsoft.Cdn/profiles/customDomains` property `tlsSettings.serverTlsGroupPolicy`; `Microsoft.KeyVault/vaults/keys` property `kty`. |

Findings record a root-relative POSIX path, the exact 1-based line of the property key, its document JSON Pointer, and a typed resource and resource-relative property path. A literal preserves its JSON type and spelling after JSON decoding. References and expressions (including Terraform/OpenTofu interpolation, CloudFormation intrinsics and dynamic references, and ARM expressions) remain unresolved. The scanner does not evaluate conditions, follow branches, read state or variables, or run providers. Native HCL, YAML, arbitrary `.json` files, and nested ARM deployments are outside this subset.

The pass applies the existing directory exclusions and skips symlinks and Windows reparse points. It checks up to 1,024 eligible files, with 1 MiB per file and 16 MiB aggregate read limits (plus at most one byte to detect aggregate overflow). It reads to EOF or the byte limit plus one before UTF-8 decoding; a short read is not treated as EOF. JSON depth is capped at 64 and parsed value nodes at 30,000 per file; duplicate keys reject the document. Read, decode, parse, and limit diagnostics remain in the opted-in section and make `pqtls-scan` exit 2 without discarding completed findings. An unresolved declaration by itself is not a scan error.

The CBOM exporter preserves both the pointer into the saved report and the original document pointer and key line. Verified literal rows with a stable resource identity are exported as configuration `data`, except for exact typed RSA declarations: CloudFormation KMS `KeySpec` values `RSA_2048`, `RSA_3072`, and `RSA_4096`, and ARM Key Vault key `kty` values `RSA` and `RSA-HSM`. These produce `cryptographic-asset` components with evidence kind `configuration`. Policy labels and key or certificate references do not establish an algorithm. `pqtls:configuration:value` stores the literal as JSON text in the CycloneDX string property, so a boolean round-trips as a boolean.

Configuration references use the root-relative file, template format, typed resource name and property path. ARM uses a literal `parent/child` name, not the array index or key line. The scanner records `resource.name_ambiguous` as a boolean for literal ARM names, comparing type and name case-insensitively even when a duplicate has no inventoried property. CBOM requires explicit `false` for an ARM component and does not emit components for conflicting literal identities at the same document anchor. Unresolved values, ambiguous or computed names, and diagnostics remain metadata with the available provenance; a literal property stays literal even if its ARM resource name is unresolved. The exporter validates the saved evidence, not the original files or a deployed resource. This is **declared configuration**, not live NGINX drift evidence: it does not show what listeners are deployed or what a verified TLS connection negotiates.
