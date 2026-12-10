# Security policy

PQ-TLS reports what a source scan, a TLS handshake or a server log observed. Treat these as security issues:

- A result that claims more than the evidence shows, for example a classical connection reported as hybrid, or a failed check reported as a pass.
- Any way to make a PQ-TLS command run untrusted code, read or overwrite files outside its inputs, or leak private keys or credentials.
- A weakness in the collector's metrics endpoint or log parsing.

## Report a vulnerability privately

Do not open a public issue for a vulnerability. [Report it privately](https://github.com/PelagionRobotics/pelagion-quantum-handshake/security/advisories/new): this is the **Report a vulnerability** button on the repository's **Security** tab. The report reaches the maintainer, Hirad Emamialagha, privately.

Include:

- The PQ-TLS version and the command, fixture or file involved.
- Your platform, Python version and OpenSSL version.
- The steps to reproduce, what you expected and what happened.
- Any proof-of-concept input, with hostnames, tokens and other private details removed.

The maintainer will acknowledge the report, agree a disclosure date with you and credit you in the fix unless you prefer otherwise.

## Supported versions

Fixes go into the latest release, currently 0.10.x. The archived language editions, the cloud examples archive and earlier wheels are kept as historical records and are not updated.

Report vulnerabilities in dependencies, such as pytest, OpenSSL or NGINX, to those projects.
