# miseblood for Linux x86-64

This standalone CLI reads mise projects, selects tools, builds environments
and runs tasks. The executable needs a compatible x86-64-v3 CPU and Linux
with glibc. It runs independently of the Blood compiler and Rust mise.

## Try it in the extracted directory

Review `example/mise.toml`, then try the sample with temporary trust.
The subshell keeps the environment changes local. State stays under `demo/`.

```sh
./miseblood --version
./miseblood --help
(
  export MISEBLOOD_CEILING_PATHS="$PWD" MISEBLOOD_TRUSTED_CONFIG_PATHS="$PWD/example"
  export MISEBLOOD_CONFIG_DIR="$PWD/demo/config" MISEBLOOD_STATE_DIR="$PWD/demo/state"
  export MISEBLOOD_DATA_DIR="$PWD/demo/data" MISEBLOOD_CACHE_DIR="$PWD/demo/cache"
  ./miseblood --local -C example tasks
  ./miseblood --local -C example run --dry-run --json greet -- 'Blood CLI'
  ./miseblood --local -C example run -q greet -- 'Blood CLI'
)
```

The last command prints `Ready` and `Hello, Blood CLI`. To make the command
available in the current shell, run `export PATH="$PWD:$PATH"` in the extracted
directory. This leaves your existing `mise` command in place.

## Use with Codex

The optional skill is in `skills/miseblood/`. To install it, copy this directory
into `$CODEX_HOME/skills/` (default `~/.codex/skills/`) and start a new session
with `miseblood` on `PATH`. Inspect `miseblood capabilities --json` for command
examples and their effects. Use `miseblood capabilities run --json` to see
only the examples for one command. Start with `miseblood status --json`
to see skipped configuration files, tools and task descriptions without
evaluating environment values or running commands.

## Use a project

Review the project and any inherited configuration before granting trust.
`miseblood trust DIR` covers the directory and future edits throughout its
tree. `miseblood untrust DIR` removes that exact approval.
Use `miseblood dirs --json` to see your storage directories. They default to
the `miseblood` directory under each XDG root. The example above overrides
these defaults for one subshell. Project configuration and task files retain
their existing names.

This is an experimental port. Some plugins, hooks and installation policies
require upstream mise. Network installation uses system curl and sha256sum.
Direct Node.js installation also requires gpgv. See the
[project README](https://github.com/spencer-life/mise-blood#readme) for
coverage, benchmarks, source and build instructions.
