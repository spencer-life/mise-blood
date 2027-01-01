# Compatibility with mise

The target is the Linux x64 release of [mise 2026.12.19](https://github.com/jdx/mise/tree/0390ac454c75d81dcb838089254506834998da1c).
The [command dispatcher](../native/main.blood), [task scheduler](../native/runner.blood)
and [tool resolver](../native/tools/resolve.blood) run in Blood. The repository
uses Python for setup, integration tests and benchmark measurement. The built
CLI can execute a supported workflow with no Rust mise on `PATH`.

## Tasks

| Command | Native behavior |
| --- | --- |
| `tasks --name-only`, `tasks --json` | Merge task tables, aliases, tags and executable file tasks. Respect local and global scopes, hidden tasks and supported includes and exclusions. |
| `tasks info NAME`, `tasks deps NAME --dot` | Show task details, including the argument schema in `tasks info NAME --json`, and the dependency graph. |
| `tasks validate` | Check supported task declarations, dependencies and cycles. Upstream performs additional checks. |
| `tasks history --summary --json` | Read local version 1 Rust history records. Check project and task identities and omit arguments. |
| `run NAME -- ARGS` | Run shell commands or executable file tasks in their configured directory with project and task variables. |
| `run -j 4 A ::: B` | Schedule several roots with bounded concurrency. Share identical dependencies and respect `depends`, `depends_post` and `wait_for`. |
| `run --timings NAME` | Print elapsed time for successful tasks to standard error. |
| `run --timeout 30s NAME` | Limit the time spent running the entire graph. A task's own `timeout` limits each command separately. |
| `run --global NAME`, `run --no-global NAME` | Select global or local task definitions. The latter keeps global environment settings. |
| `run --dry-run NAME`, `run --force NAME` | Plan without execution or bypass `skip_if` and source/output freshness checks. |

The scheduler validates the selected jobs before launch. It respects task
timeouts and supports continuing on error. It uses process groups for
cancellation. A task's `skip_if` command runs after its dependencies in the
task directory with the task environment and all three standard streams
redirected to `/dev/null`. Exit zero skips the task, a nonzero exit runs it,
and a timeout or signal fails it. Parallel output is interleaved. Rust's default prefixes, colors,
progress bars, interactive selection and full output modes can differ.

Use `[settings.task]` or the corresponding environment variables to set
`skip`, `skip_depends`, `quiet`, `timeout` and `timings`. For example,
`MISE_TASK_SKIP=unit,lint` leaves both tasks in the graph but skips their
commands, even with `--force`. A wildcard can match a task's own name, an
alias or a file task's name with its extension. Dependencies run once per
unique task and argument list.

Freshness compares the newest source or task definition to the oldest output.
The setting `task.source_freshness_equal_mtime_is_fresh` allows equal timestamps.
This port does not persist source snapshots, so replacing inputs while preserving
older timestamps can change the result relative to Rust. Use `--force` when
timestamps are unreliable. Content hashing requires upstream mise.

Named templates can supply task defaults. For arguments, use a TOML `usage`
string or `#USAGE` declarations in a task file. The parser handles required and
optional positionals, short and long flags, option values, defaults, environment
sources and lists of choices. Use quoted shell variables to keep values separate
from the shell program.

```toml
[tasks.greet]
usage = """
arg "<name>"
flag "-l --language <language>" default="en" { choices "en" "es" }
"""
run = """
case "$usage_language" in
  es) printf 'Hola, %s\\n' "$usage_name" ;;
  *)  printf 'Hello, %s\\n' "$usage_name" ;;
esac
"""
```

For [this example](../examples/usage/mise.toml), `run -q greet -- 'Ada Lovelace' --language es` prints
`Hola, Ada Lovelace`. Annotated inline tasks consume the arguments.
Executable files also receive the original argument vector. `raw_args = true`
bypasses usage parsing. The parser caps specifications at 64 KiB, 2,048 tokens
and 128 fields. Advanced usage constructs, completion commands, generated help
parity and arbitrary template expressions need upstream mise.

For older projects, the port recognizes deprecated declarations such as
`echo {{ arg(name='who') }}`, `{{ option(name='output', short='o') }}` and
`{{ flag(name='verbose', short='v') }}`. Use an unquoted declaration after a
fixed command in a simple argument list. Values are passed as separate
arguments. Quoted declarations, complex shell expressions, mixed usage
specifications and custom shells require Rust. Prefer `usage` for new tasks.

Blood reads existing task history without adding runs. It does not implement
the full task cache, remote task sources, daemons, interactive prompts,
secret providers, sandboxing, change detection across a monorepo or watch mode.
Do not rely on it for projects whose correctness depends on those features.

## Configuration and environment

- Use `-C DIR` to select a project, repeated `-E PROFILE` flags to layer profiles
  in order, and `--no-config` to skip configuration discovery. Pass a literal
  `--no-config` to a task after `--`. Normal discovery handles
  layered TOML, local variants, selected global files and `.tool-versions`.
- `config ls --json` lists sources. `vars --json-extended` includes sources for
  resolved variables. `settings get KEY` reads an explicit setting and
  `settings ls --local --json` lists local declarations. Rust supplies the full
  settings registry, defaults and settings mutations.
- `env --json` prints the configured changes. `env --dotenv`, `env --paths` and
  shell exports are also available. Supported inputs include literal values,
  removals, dotenv files, relative PATH entries and selected expressions such
  as `{{ config_root }}`, `{{ cwd }}`, `{{ env.NAME }}` and `{{ vars.name }}`.
- `exec [TOOL@VERSION ...] -- CMD [ARGS]` replaces the CLI process, including
  when `-C` changes directory. A supervisor can signal the same process ID.
- `activate bash --shims` and `activate zsh --shims` print a static user-shim
  PATH change for Bash 4.2+ or Zsh. Inspect the text before using it. The
  `deactivate bash` and `deactivate zsh` extensions print a reversal for that
  session and refuse to overwrite later PATH edits. The CLI creates no shims
  and changes no startup files. Keep Rust for dynamic prompt hooks.

Use upstream for automatic platform profiles, `.miserc.toml` controls,
arbitrary Tera, shell evaluation, redaction and hooks. The port rejects
recognized restrictions that it cannot enforce. It cannot guarantee that
every new upstream setting will be recognized.

## Tools and writes

`current`, `ls --current --json`, `tool`, `where`, `which` and `bin-paths` inspect
installed tools. The resolver handles exact selections, numeric prefixes,
selected aliases, `system`, trusted `path:` requests, supported lock bindings
and backend metadata. Local PATH selection includes common core layouts,
Aqua filtered bins and selected release, npm and pipx layouts. Java, Go,
Deno and Elixir activation includes backend variables where supported.

Rust activation recognizes existing Linux x86-64 Rustup version 12 settings,
a direct link to the Cargo bin directory and installed stable, beta, dated
nightly or release toolchains. It selects a toolchain without invoking Rustup,
creating proxies or checking requested components and profiles. Use upstream
for other providers, toolchain layouts and installations.

| Operation | Boundary |
| --- | --- |
| `install`, `install --dry-run`, `install --dry-run-code` | Check supported local installations. Network fetches and changes to installation contents need Rust. |
| `use --pin TOOL@X.Y.Z` | Select an installed stable core version in one local `mise.toml`. |
| `unuse --no-prune TOOL` | Remove a local pin without removing the installation. |
| `link TOOL@VERSION PATH` | Register a trusted directory in an unused local slot with explicit data and cache directories. |
| `config get KEY`, `config set`, `config unset` | Inspect the local file and edit simple entries in `env` and `tools`. |
| `set NAME=VALUE`, `unset NAME`, `fmt --check`, `fmt --stdin` | Edit simple local variables or format TOML. |

Pinning and linking are limited to Node, Python, Go, Ruby, Bun, Deno and Zig.
Use upstream for ambiguous or global writes, managed installation changes,
nonstandard layouts, plugin lifecycle operations, lock generation and upgrades.
The editor checks its target before replacing it and preserves ordinary
permission bits. An atomic replacement can lose extended attributes or ACLs.
Avoid editing files that depend on them or that other programs are changing.

## Trust and delegation

Set `MISE_TRUSTED_CONFIG_PATHS` to absolute, reviewed directories separated
by colons. Keep `MISE_CEILING_PATHS` outside the project when limiting parent
discovery. Treat project files, task scripts, executable directories and PATH
as code. A child runs with your permissions. Path checks happen during
resolution and cannot protect against concurrent filesystem changes.

By default an unsupported operation stops. For one explicit upstream call,
set `MISE_BLOOD_FALLBACK` to an absolute executable path for that process and
place `--upstream` first. This uses Rust's own rules, including any prompts
and side effects.

```sh
rust_mise="$(python3 -c 'import shutil; print(shutil.which("mise"))')"
MISE_BLOOD_FALLBACK="$rust_mise" ./build/mise-blood --upstream --version
```

Only `--upstream` hands control to Rust. Setting the executable path alone has
no effect. Unsupported commands, errors and failed jobs never trigger an
automatic retry. Benchmark fixtures omit the fallback variable and exclude
Rust mise from the task PATH.

## Setup record

The repository was generated from version 1 of
[project-template](https://github.com/spencer-life/project-template/tree/23ad2c736c46ae1046f8689cf44c84648fe27ec1).
The initial trees matched at `1689d8d7f32ade7486c93fbf0cba3871ccede0e9`.
After the owner made the project public it adopted the public Renovate
configuration and retained the local CI workflow with isolated mise state.
Dependency updates require review. No Git hooks are installed by this project.

See [the comparison method](../bench/README.md) and [the security policy](../SECURITY.md).
