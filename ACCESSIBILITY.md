# PQ-TLS accessibility guide

Use the scan commands with `--no-progress` for a stationary output that you can read at your own pace. The flag works on both `pqtls-scan` and `pqtls-scan-check`. It suppresses the animated line and progress summaries. Findings, errors and exit codes retain their usual meanings.

## Try a scan without animation

With PQ-TLS installed and its Python environment active, run this from the repository root.

```sh
pqtls-scan --no-progress ./pytest-pqtls/examples/orders
```

The example contains one source file, two FastAPI routes and one outbound HTTPX call. The JSON lists each finding with its file, line and kind. Search the output for `/health`, `/orders` or `ORDER_SERVICE_URL` to navigate directly to an item. The last value is the name of an environment variable the scanner recognized in source.

For a combined scan, use `pqtls-scan-check --no-progress` with the repository and deployment configuration you normally supply. In its JSON, start with `unresolved_findings` for the count of unmapped declarations, then `endpoint_checks` for the measured results. A finding’s `targets` identifies the result that applies to it. An `unresolved_reason` explains a missing mapping. [Installation and first run](docs/first-run.md) · [Combined scan reference](pytest-pqtls/discovery/README.md)

## Choose motion and color independently

- **Turn off motion.** Pass `--no-progress`. You can still read the final JSON or save it from standard output. Diagnostic messages can still appear on standard error.
- **Turn off color and keep progress.** In a POSIX shell, run `NO_COLOR=1 pqtls-scan .`. In PowerShell, set `$env:NO_COLOR = "1"` before running the command. The pulse still moves in an interactive terminal. Use `--no-progress` when you also want a stationary display.
- **Save output.** In a POSIX shell, run `pqtls-scan --no-progress . > inventory.json`. Open the resulting file in your preferred editor. Redirecting standard output alone can leave progress visible on an interactive standard error stream.
- **Terminal settings.** Progress is automatically suppressed when standard error is redirected, when the `CI` environment variable has a nonempty value, or when `TERM=dumb`. There is no automatic check for an operating-system reduced-motion preference in version 0.11.0.

The banner at the top of the README animates once, for under four seconds, and stays still when your system asks for reduced motion. Each diagram in the documentation sits next to a table, list or paragraph that carries the same information.

## Read results without a dashboard

Endpoint results are written as words. **Hybrid** means the probe negotiated the target hybrid key-exchange group. **Classical** means it negotiated a recognized classical group. **Inconclusive** means the check could not establish either outcome. **Refused** means the TLS handshake completed and the server then refused the client's certificate with a TLS alert; the `group` is still what was negotiated, and `alert` names the server's alert. Read the accompanying `reason` and `group` for details. An unresolved source finding is a mapping issue and has its own field.

The [sample HTML report](local-example/report/report.html) has headings for the deployed endpoint, application fixture, policy drift and live NGINX traffic. Open the file in a browser and use heading navigation to move between observations. The [same report in JSON](local-example/report/report.json) exposes those observations in its `sections` array. The [Markdown documentation index](docs/README.md) provides text links to the project guides. These paths can be used without opening Grafana or a PDF.

## What has been checked

For the packaged 0.9.1 scanner, the quiet scan of the included orders example was exercised with a pseudo-terminal. It emitted valid JSON with no progress output on standard error. The quiet and interactive runs produced identical JSON. The regression suite also covers color suppression, CI mode, redirected standard error and cleanup of the animation after an exception.

Manual checks with VoiceOver, NVDA and Windows Narrator are still open. The Grafana showcase was checked with a keyboard and through the accessibility tree, using synthetic data ([validation status](LIMITATIONS.md#validation-status)). Zoom testing of the dashboard, tagged-PDF verification and a formal WCAG conformance audit are also open. If a visualization or PDF is difficult to use, the Markdown and JSON options above provide a text-based path to the underlying information.

## Report an accessibility barrier

Report the barrier to the project maintainer, Hirad Emamialagha, with the **Accessibility barrier** form in the repository’s issue tracker. Include the command or document, PQ-TLS version, what you tried, what you expected and what happened. If relevant, mention the terminal, browser or assistive technology you used. A text description is enough; screenshots and recordings are optional. [Contribution guide](CONTRIBUTING.md)
