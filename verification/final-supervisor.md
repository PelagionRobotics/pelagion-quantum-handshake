# Independent supervisor review

4 December 2026 · PQ-TLS 0.8.0 · Automated supervisor

## Release scope

The English edition and the twelve translated editions each contain the twelve expected Markdown documents and their searchable PDFs. This yields 144 translated pairs and twelve English pairs. I compared the editions against the canonical source inventory and checked the two release-manifest digests below against the final files. Each edition has the same eight companion configuration assets.

| Verification | Result |
| --- | --- |
| Editorial evidence | Reviewed the final editorial record, canonical document inventory, structural results, and corrected scope of the strict NGINX profile. Sampled technical prose in several scripts. All field guides retain the three registered hybrid group identifiers and guidance on session reuse. All technical reviews retain the five high-priority findings from the earlier review. |
| PDF and Markdown pairing | All 156 expected pairs were present. Every PDF opened and every page contained text; extraction raised no Unicode replacement-glyph warnings. The final layout record covers embedded glyphs, page edges, and companion links. |
| Software evidence | Independently reran 13 report tests and the nine dashboard-query fixtures. Inspected both full-suite logs, all eight panel definitions and sample Prometheus results. The local sample PDF and JSON agree on two hybrid requests and one classical request. The fresh endpoint probe and application fixture observed hybrid TLS. The measured disk and runtime policy both matched. All shipped Python modules in the wheel matched their source files byte for byte. |
| Official source cross-check | RFC 10024 defines three hybrid TLS 1.3 key-agreement groups. The US government statement supports migration, and the industry statement endorses the guidance. OpenSSL distinguishes stateful and stateless tickets. The corrected NGINX table describes the observed fresh handshakes and the ticket messages that the tested build still issued. |
| Limits | The language review is automated and includes sampled semantic review; there is no native-speaker certification. The Grafana dashboard definition and Prometheus queries were checked. Live Grafana browser rendering, production behavior, and remediation of the inherited findings have separate verification requirements. |

## Bound documents

- Editorial input manifest SHA-256 — ba8082349ce218b98cf8d6f393c8976d5f756268856372ce8cd4c0385a796147
- Editorial record SHA-256 — d440dc0f1beb9083ebe8754bfb41970a3508e9d94d63205371ad04f5d5c84f8a
- Final Markdown manifest SHA-256 — 0e3f10cbed95dbde648e8a57424de0b1d0f2a064d03e15b3572cca7da6ddb612
- Final PDF manifest SHA-256 — 98cde8a69b05e9a75df51bc92ce3c1022354d1d218f27b77b0cc40dcb2ae1987

For the Markdown and PDF manifests, sort each edition-relative file path, join one line per file containing its lowercase SHA-256, two spaces, the path and a newline, then hash the UTF-8 manifest. Paths begin with the edition code. The bundled SHA256SUMS covers the extracted release files.

**Disposition.** Approved for distribution as the documented, supervised-staging release, within the scope above.

**Signed by** Independent automated QA supervisor.

Primary sources include [RFC 10024](https://www.rfc-editor.org/rfc/rfc10024.html) · [OpenSSL options](https://docs.openssl.org/3.5/man3/SSL_CTX_set_options/) · [US government statement](https://www.whitehouse.gov/wp-content/uploads/2026/12/Encryption-Statement.pdf) · [industry statement](https://openai.com/index/joint-statement-post-quantum-cryptography/)
