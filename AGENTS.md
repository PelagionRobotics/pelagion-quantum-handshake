# Working with PQ-TLS

Open the repository root as the project workspace. The toolkit source and commands live in `pytest-pqtls/`. Start with the [documentation index](docs/README.md) or the [archived editions](editions/README.md). Select a skill by the user's goal.

| Skill | Try asking |
|---|---|
| [pqtls-explain](.agents/skills/pqtls-explain/SKILL.md) | Explain what the sample report proves about the client and endpoint. |
| [pqtls-demo](.agents/skills/pqtls-demo/SKILL.md) | Run the local upload demo and show why the classical control fails. |
| [pqtls-audit](.agents/skills/pqtls-audit/SKILL.md) | Audit our stack for post-quantum readiness and give us a phased plan. |
| [pqtls-integrate](.agents/skills/pqtls-integrate/SKILL.md) | Add a hybrid TLS check to our existing Python client test. |
| [pqtls-develop](.agents/skills/pqtls-develop/SKILL.md) | Change the reporting code and run the relevant regression tests. |

When explaining a result, identify the observation point and distinguish a current measurement from the packaged sample. When a user asks what has been tested, read the [0.11.1 release checks](verification/0.11.1.md), the [0.11.0 release checks](verification/0.11.0.md), the [0.10.0 test evidence](docs/milestones/m02f2dc0b/test-evidence.md), the [validation guide](pytest-pqtls/TESTING.md) and the [validation status](LIMITATIONS.md#validation-status). The [earlier verification record](verification/verification.md) describes 0.8.0 and how the language editions were checked.
