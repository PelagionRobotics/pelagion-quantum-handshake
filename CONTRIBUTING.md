# Contributing to PQ-TLS

PQ-TLS is created and maintained by Hirad Emamialagha.

Start with the observation your change should improve. A useful change description names the input, the component that observes it, and the result a user should see. The [repository map](docs/repository.md) identifies the implementation, tests and guide for each component.

For an accessibility issue, a plain-text description of the obstacle is enough to start. [Report an accessibility barrier](ACCESSIBILITY.md#report-an-accessibility-barrier)

Report security vulnerabilities privately, not in an issue. [Security policy](SECURITY.md)

Everyone who takes part in the project follows the [code of conduct](CODE_OF_CONDUCT.md).

## Set up the Python toolkit

From the repository root, use a virtual environment. For live TLS tests use a group-aware Python runtime. The release checks use Python 3.15 with OpenSSL 3.5.

```sh
cd pytest-pqtls
python -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[test]'
python -m pytest -q tests/test_discovery.py tests/test_terminal.py
```

Run `python -m pytest -q tests examples` for changes that cross components. An older application interpreter can point the fixture helper at a capable interpreter with `--pqtls-python`. The client still uses its own TLS stack.

On a runtime without TLS group support, the hybrid TLS tests are skipped with a reason. Set `PQTLS_REQUIRE_HYBRID=1` to make them fail instead, as CI does. Every pull request runs the [test workflow](.github/workflows/tests.yml) on Python 3.15 with that setting and on Python 3.10 to 3.14 without it, plus the collector's Rust tests. Three tests fail on Windows because of platform assumptions. [Validation guide](pytest-pqtls/TESTING.md#runtimes-without-hybrid-tls-support)

## Match the checks to the change

| If you change | What to exercise |
|---|---|
| Discovery adapters or matching | A representative source snippet, an unrelated look-alike, an unresolved case and the installed scan command. |
| Terminal output | Interactive and redirected stderr, valid JSON on stdout, quiet mode, error cleanup and CI behavior. |
| Probe, drift or fixture | The affected Python tests and a local listener for claims about actual TLS behavior. Record the interpreter and OpenSSL version. |
| Rust collector | From `pytest-pqtls/`, run `cargo test --manifest-path collector/Cargo.toml --locked`. Exercise log rotation or parsing if the change touches either. |
| Monitoring and reporting | The relevant Prometheus rule tests, dashboard query fixtures, or report tests. Identify whether the result was a configuration check or a live integration run. |
| Documentation | Follow changed commands from their stated directory, check relative links, and place the guide in the [documentation index](docs/README.md). Historical review files retain their version and scope. |

## Describe the change for review

Include the user-facing behavior, a short example, tests run and any unverified environment. Keep existing JSON and exit-code contracts stable unless the change explicitly revises them. Test both a positive result and the failure case most likely to mislead a user. For packaging changes, build a wheel and exercise its installed command from outside the source tree. For a change users will notice, add a line under Unreleased in the [changelog](CHANGELOG.md).

Project-owned code and documentation are distributed under the [MIT License](LICENSE). Keep applicable third-party notices when incorporating material with separate terms.

## Documentation and PDFs

Maintain current guides in Markdown and link related guides from the documentation index. Preserve the existing PDFs in place, including the featured loopback deployment report and the cloud and language-edition archives. Routine features, documentation edits, translations and pull requests should create zero new or modified tracked PDFs. A new language edition is the exception: it adds the same twelve PDFs as the English edition, and the [verification record](verification/verification.md#language-editions) says how they were produced and checked.

`pytest-pqtls/README.md` is also the package description on PyPI, where relative links do not work. Write its links to other files as full GitHub URLs. The site build turns them back into links between its own pages and checks them.

After adding or moving a guide, run `mkdocs build` and confirm it reports no new link or anchor warnings. Add frequently used guides to the `nav` list in `mkdocs.yml`. [HTML documentation](docs/README.md#browse-the-documentation-as-html)

Use HTML and JSON for current deployment reports. Keep normal CI output as logs, JSON and test artifacts. The GitLab deployment report is opt-in via `PQTLS_REPORTS=1`. [GitLab template](pytest-pqtls/ci/gitlab-pqtls.yml)

The shipped checksum manifests describe their original archives. Verify archived inputs against those manifests and generate a new distribution manifest when packaging a release. [Import record](docs/local-setup.md)
