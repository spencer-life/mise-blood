# Security

This private experimental project supports the current development branch on
Linux x86-64. Blood is pre-alpha. Use reviewed fixtures and keep production
secrets and sensitive build environments out of experiments.

Treat task files, TOML commands, executable search paths and environment files
as code. Only authorize trusted project directories. Do not replace a machine's
mise installation, run downloaded code, or execute real maintenance jobs to
test a change. Keep the original CLI available.

Report concerns privately to the repository owner through an existing private
channel. A private repository issue may describe a problem without credentials,
sensitive paths or exploit details. Gitleaks, actionlint and zizmor are part of
repository validation. Report their findings without secret material.
