# Roadmap

The project’s next usability goal is for a small team to obtain defensible evidence on one staging service without a maintainer walking them through setup. The milestones below are proposed engineering priorities. Completion is tied to observable results.

| Stage | Scope | How to tell it is done |
|---|---|---|
| Shipped in 0.9.x | Local source discovery, deployment mapping and endpoint checks alongside the fixture, drift, collector, monitoring and reporting tools. 0.9.1 added project documentation, terminal progress and MIT licensing. | [0.9.0 discovery record](verification/discovery.md) · [0.9.1 release checks](verification/0.9.1.md) |
| Verified locally in 0.10.0 | Five reliability fixes and all nine capability requirements within their documented scope. REQ-02's automatic PR triggering and code-scanning upload remain unverified. Core reports use HTML and JSON. The separate visibility showcase references upstream containers. | [Reviewer test evidence](docs/milestones/m02f2dc0b/test-evidence.md) · [Capability requirements](docs/capability-requirements.md) |
| Fixed in 0.10.1 | Exit codes that separate a failed run from a classical result, and a scanner that reports a file it cannot parse and carries on. | [0.10.1 release checks](verification/0.10.1.md) |
| Next · small-team pilot | Package a known-good TLS runtime, simplify first-run deployment mapping and surface source-to-origin results in a readable report. | An engineer unfamiliar with PQ-TLS goes from a clean supported machine to a result on an owned staging service in under ten minutes. Unmapped calls and trust failures are visible. |
| Next · unattended CI adoption | Validate automatic GitHub PR triggering and code-scanning upload in an authorized repository. | Record the trigger, gated outcomes, upload and artifact fallback. |
| Candidate · operational validation | Check spoken dashboard navigation and rehearse deployment integration, upgrade and recovery. Live provider validation is deferred. | Record the environment, procedure, observed behavior and gaps for each check. |
| Candidate · broader discovery | Expand framework and client patterns based on real repositories and explicit examples. | Each adapter has representative accepted cases, false-positive controls, dynamic/unresolved cases and a documented coverage boundary. |

Use the [limitations register](LIMITATIONS.md) for the current state. Propose scope changes with a user scenario, an example of expected evidence, and a way to verify it. [Contribution guide](CONTRIBUTING.md)

The development queue records the completed reliability work and the remaining adoption and validation tasks. [Development queue](docs/development-queue.md)
