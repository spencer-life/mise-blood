# mise-blood

A side-by-side Blood implementation of mise for Linux. The reference is
[mise v2026.12.19](https://github.com/jdx/mise/tree/v2026.12.19). This project
keeps the installed Rust CLI available for comparison and for managing the
development toolchain.

## Development

Use Blood 0.0.29 with Clang 16 or newer. Review `mise.toml` and run these
from the project root to keep development tools separate from workstation tasks.

```sh
python3 scripts/mise_project.py run setup
python3 scripts/mise_project.py run ci
python3 scripts/mise_project.py run security
```

Run task execution experiments only in a reviewed, isolated directory. Tasks
can execute arbitrary shell commands. No global shim, shell hook, or updater
is installed by this repository.

[Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Development setup](docs/environments.md)
