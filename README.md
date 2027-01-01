# mise-blood

Run mise tasks, build project environments and find installed tools through a
native Blood executable on Linux x86-64, including WSL2. The compatibility
target is [mise 2026.12.19](https://github.com/jdx/mise/tree/v2026.12.19).
Keep Rust mise installed for tool downloads, shell activation and projects
that need the full plugin and template systems.

## Build and try it

Start with Rust mise 2026.12.19 or newer, Python 3.11+, curl and Clang 16+.
Review [the project tasks](mise.toml) before running them. Setup installs the
pinned development tools locally. The build verifies the Blood 0.0.29 release
archive, fetches the locked packages and writes `build/mise-blood`.

```sh
python3 scripts/mise_project.py run setup
python3 scripts/mise_project.py run blood:build
./build/mise-blood --version
```

Review [the example](examples/hello/mise.toml), then try it from the repo root.
This subshell limits discovery and trust to the example directory.

```sh
(
  export MISE_CEILING_PATHS="$PWD/examples"
  export MISE_TRUSTED_CONFIG_PATHS="$PWD/examples/hello"
  mb() { ./build/mise-blood --local -C examples/hello "$@"; }
  mb tasks --name-only
  mb tasks deps greet --dot
  mb run -q greet -- 'Blood CLI'
  mb env --json
)
```

The prerequisite prints `Ready` before `Hello, Blood CLI`. Only authorize
directories you have reviewed. Tasks can run arbitrary programs with your
account's permissions. This build leaves the installed `mise` and your shell
startup files alone.

## Native coverage

| Area | What you can try |
| --- | --- |
| Tasks | Names, aliases, tags, info, JSON, validation, dependency trees and DOT |
| Execution | Inline shell and file tasks, parallel jobs, prerequisites, timeouts, dry runs and file freshness |
| Environment | Layered TOML, dotenv files, PATH entries, profiles, `env` and `exec -- CMD` |
| Installed tools | `current`, `which`, `where`, `bin-paths`, `ls`, `tool` and local version resolution |
| Configuration | `config ls` and source discovery |

See [coverage and limits](docs/port.md). Unsupported operations normally stop
with an error. To run an upstream command explicitly, supply the absolute path
of your Rust binary and put `--upstream` first.

```sh
MISE_BLOOD_FALLBACK="$(command -v mise)" ./build/mise-blood --upstream --version
```

## Compare the two executables

```sh
python3 scripts/mise_project.py run benchmark
```

The [benchmark harness](bench/compare.py) launches a fresh process per
sample, alternates which binary runs first, and checks the expected outputs
and side effects on isolated offline projects. The task set covers both CLI
overhead and real work, including a dependency diamond, concurrent jobs,
already-fresh outputs and processing 20,000 records. Tool lookups use a
temporary installation tree. No real maintenance task runs. GNU time
(`/usr/bin/time`) supplies separate peak memory samples.

## Development

```sh
python3 scripts/mise_project.py run ci
python3 scripts/mise_project.py run security
```

[Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Development setup](docs/environments.md)
