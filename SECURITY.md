# Security

The current development branch targets Linux x86-64. Both the port and
the Blood toolchain are experimental. Keep credentials and sensitive
environments out of experiments.

## Report a vulnerability

[Send a private security report](https://github.com/spencer-life/mise-blood/security/advisories/new)
with the affected revision, a minimal reproduction using disposable files
and the impact you observed. Omit credentials, private paths and real project
data. Keep sensitive details out of issues and pull requests.

## Run tasks safely

Treat project TOML, task files, environment files, tool directories and shell
output as code. Review everything under a directory before using
`mise-blood trust DIR` or adding it to `MISE_TRUSTED_CONFIG_PATHS`. Both
authorize the entire tree and future edits. See [trust and revocation](docs/port.md#trust-and-delegation).
The port does not sandbox child processes.
Use an isolated temporary project for testing. Using `--upstream` explicitly
hands control to Rust mise, including its own trust and installation rules.

Gitleaks, actionlint and zizmor are part of repository validation. Never
include secrets in logs, benchmark output or test fixtures.
