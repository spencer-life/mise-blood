# Compatibility with mise

The target is the Linux x64 release of [mise 2026.12.19](https://github.com/jdx/mise/tree/0390ac454c75d81dcb838089254506834998da1c).
The [command dispatcher](../native/main.blood), [task scheduler](../native/runner.blood)
and [tool resolver](../native/tools/resolve.blood) run in Blood. The repository
uses Python for setup, integration tests and benchmark measurement. The built
CLI can execute a supported workflow with no Rust mise on `PATH`.

## Automation

Use `miseblood version --json` or `miseblood v -J` to read the local
`version`, `os`, `arch` and `compatibility_target` before selecting a workflow.
The CLI does not contact an update server or bake a timestamp into the
executable, so `latest` and `build_time` are null. The shortcuts `t`, `ev` and
`env-vars` select `tasks`, `set` and `set`, respectively. As with all built-ins,
use `run NAME` for a project task with a matching name.

`miseblood capabilities --json` lists the version, commands, aliases, supported
shells and examples. It reads no project configuration. The `aliases` object
maps short and alternate names to the primary commands. Select a single
command with `miseblood capabilities run --json` or use its alias `r` for
the same report. Unknown names fail without querying tasks. An example has an
`argv` array without the executable, a `json` flag and an `effects` list.
Replace placeholders such as `TASK` and `TOOL@VERSION` directly in the array.
Use a process API that preserves argument boundaries.

An empty list means the example only inspects local data. `network` may
contact remote services. `execute` can run arbitrary project or user code.
Other labels describe shell code output (`shell_code`) or possible writes
to the project, user configuration, tool store, trust records or history
(`write_project`, `write_user_config`, `write_store`, `write_trust` and
`write_state`). These labels apply only
to the example as shown. They cannot predict what a child process does.

`miseblood run --dry-run --json TASK` validates a task graph without running
scripts, evaluating `skip_if`, probing freshness or recording history. Put
both flags before the first task name. A later `--json` is a task argument.
The report identifies tasks by full name and zero-based index in `tasks`.
`roots` and `depends_on` contain these indices. `order` gives one valid
execution order. Parallel runs can finish in a different order.

The report distinguishes configured skips from conditional runtime `checks`.
It gives argument counts, omitting argument values, paths, scripts and the
environment. Names can still identify private work. Invalid graphs return
a nonzero status, a diagnostic on standard error and no partial plan.
Trust, supported settings and local tool availability still matter.
`--skip-tools` can preview a graph before installing tools, without
verifying that they are ready for execution.

`miseblood install --locked --dry-run --json` reports `missing_count` and
an ordered `tools` list. Each selection includes its name, local availability,
version and source. The version field is null for path selections. Without
`--locked` an unresolved version can still be a prefix such as `26`.
This local check does not download, open archives or certify that a future
installation will succeed. Use `--dry-run-code --json` for status 1 when a
tool is missing. A failure before selection produces no report.

These reports and `dirs --json` use `schema_version` 1. See the
[Codex skill](../skills/miseblood/SKILL.md) for a project workflow.

## Tasks

See [task selection and sorting](tasks-parity.md) for tag filters and global scope.

| Command | Native behavior |
| --- | --- |
| `tasks --name-only`, `tasks --json` | Merge task tables, aliases, tags and executable file tasks. Respect local and global scopes, hidden tasks and supported includes and exclusions. |
| `tasks info NAME`, `tasks deps NAME --dot` | Show task details, including the argument schema in `tasks info NAME --json`, and the dependency graph. |
| `tasks validate` | Check supported task declarations, dependencies and cycles. Upstream performs additional checks. |
| `tasks history --summary --json` | Summarize native runs, using existing Rust history for tasks without a native record. |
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
commands, even with `--force`. As in
[mise 2026.12.19](https://github.com/jdx/mise/blob/0390ac454c75d81dcb838089254506834998da1c/src/task/mod.rs#L590-L594),
the skip list compares **literal task names**. A pattern such as `deploy:*`
or an alias such as `ship` will not skip `deploy:build`. Use the exact name
when preventing a command from running. Dependencies can still run.

For a file task at `mise-tasks/deploy/check.sh`, use
`MISE_TASK_SKIP=deploy:check.sh`. You can run it as `deploy:check` or
`deploy:check.sh`. A directory default such as `deploy/_default.sh` uses
`deploy` for both purposes. If `check.py` and `check.sh` coexist, `run check`
selects both unless an exact `check` task exists. In `run` and `depends`,
wildcards can match names, aliases and full file names. Dependencies run
once per unique task and argument list.

A metadata-only task block can add settings to an executable script in the
same project, using its full name or short spelling. An inline command can
replace the script. Files without executable permissions contribute no
script tasks or dependencies. Use `tasks --json` to inspect task sources.

Freshness compares the newest source or task definition to the oldest output.
The setting `task.source_freshness_equal_mtime_is_fresh` allows equal timestamps.
This port does not persist source snapshots, so replacing inputs while preserving
older timestamps can change the result relative to Rust. Use `--force` when
timestamps are unreliable. Content hashing requires upstream mise.

Inline commands beginning with a shebang can run under the named interpreter,
for example `#!/usr/bin/python3`, `#!/bin/bash` or `#!/usr/bin/env bash`.
The runner also accepts [selected flags with `env -S`](../native/shebang.blood).
It checks the interpreter before starting dependencies. Actual execution
uses a private temporary script and forwards literal arguments. Dry runs
create no script. A forced process kill can leave a private directory behind.
Unsupported interpreter options, file-shell overrides, a shebang in `skip_if`
and mixed inline argument declarations stop the run during preparation.

Other inline commands become shell source after template expansion. In shared or
global tasks, quote `"$MISE_ORIGINAL_CWD"` or `"$PWD"` instead of interpolating
`{{ cwd }}` into shell commands. A directory name can contain shell syntax.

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

By default the CLI records up to 20 runs per task under
`~/.local/state/miseblood/task-history`. See `miseblood dirs --json` for the
effective path, including any overrides. Each version 1 record includes
project and task identity, start time, elapsed milliseconds, status and an
optional exit code. Arguments, environment values and output are omitted.
The writer uses private directories and replaces a complete file under a
per-project lock. Failure to save history leaves the task's exit code intact.

Use `MISE_TASK_HISTORY=0` to disable recording or `MISE_TASK_HISTORY_LIMIT`
to set the limit. Dry runs and jobs that never start leave no record. Use
`tasks history --summary --source native` or `--source upstream` to inspect
one store. Upstream history is available only with a deliberately shared
state directory and stays read-only. The two stores' timing samples are
never pooled.

The port does not implement the full task cache, remote task sources,
daemons, interactive prompts,
secret providers, sandboxing, change detection across a monorepo or watch mode.
Do not rely on it for projects whose correctness depends on those features.

## Storage and overrides

`miseblood dirs --json` prints the effective storage locations without
opening a project or writing files. By default, Linux and WSL use these
directories. The corresponding `XDG_*_HOME` variable changes each base.

| Purpose | Default | Override |
| --- | --- | --- |
| User configuration | `~/.config/miseblood` | `MISEBLOOD_CONFIG_DIR` |
| Installed tools | `~/.local/share/miseblood/installs` | `MISEBLOOD_DATA_DIR` selects the parent |
| Cache | `~/.cache/miseblood` | `MISEBLOOD_CACHE_DIR` |
| State | `~/.local/state/miseblood` | `MISEBLOOD_STATE_DIR` |
| Shims | `~/.local/share/miseblood/shims` | `MISEBLOOD_SHIMS_DIR` |

The global configuration file is `config.toml`. Global file tasks live in
`tasks/` beside it. System configuration defaults to `/etc/miseblood`.
Discovery stops at the home directory. Project files still use `mise.toml`,
`mise.lock`, `.tool-versions` and the normal project task directories.
Edits to those project files affect all clients that read them.

To point at one existing read-only tool inventory, set `MISEBLOOD_INSTALLS_DIR`
to the absolute path of its `installs` directory for a single invocation.
This override supports resolution. Installation requires the standard
layout below `MISEBLOOD_DATA_DIR`.

For example, to inspect a reviewed global configuration and tool inventory
at the standard Linux paths, run this one read-only command. Adjust the paths
for custom XDG directories. The approval applies only to this process.

```sh
MISEBLOOD_CONFIG_DIR="$HOME/.config/mise" \
MISEBLOOD_INSTALLS_DIR="$HOME/.local/share/mise/installs" \
MISEBLOOD_TRUSTED_CONFIG_PATHS="$HOME/.config/mise" \
MISEBLOOD_CEILING_PATHS="$HOME/.config" \
miseblood --offline -C "$HOME/.config/mise" status --json
```

The report can contain private paths, task descriptions and tool names.
It leaves your saved trust, project files and shell configuration unchanged.

`MISEBLOOD_USE_MISE_DIRS=1` opts into the regular mise directory defaults
and its directory overrides. This can **write to the shared tool store**.
Explicit `MISEBLOOD_*` paths take precedence. The switch leaves trust
independent. Neither saved Rust approvals nor `MISE_TRUSTED_CONFIG_PATHS`
authorize miseblood. With an explicit or shared state root, private native
history and approvals live in a `miseblood/` subdirectory of that root.
Check `trust_file` and `task_history` in `dirs --json` for the exact locations.

Shell tool selections use `MISEBLOOD_TOOL_NODE` and similar names.
`miseblood shell --unset --all` clears only those selectors. Prefer one
prompt integration per shell because both can change PATH. Project-level
controls such as `MISE_ENV`, `MISE_OFFLINE` and `MISE_TASK_SKIP` still apply.
The name `MISEBLOOD_CEILING_PATHS` takes priority over `MISE_CEILING_PATHS`.
Tasks receive `MISEBLOOD_EXE`, the absolute path of the running CLI. In a
shell task use `"$MISEBLOOD_EXE" tasks validate` to call the same binary
even if it is outside PATH.

## Configuration and environment

See [environment reports and temporary tool versions](environment.md).

- Use `./-name` for a directory name that begins with a dash. Options with
  missing values reject a following flag before any work can start.
- Use `-C DIR` to select a project, repeated `-E PROFILE` flags to layer profiles
  in order, and `--no-config` to skip configuration discovery. Pass a literal
  `--no-config` to a task after `--`. Normal discovery handles
  layered TOML, local variants, selected global files and `.tool-versions`.
- `config ls --json` lists sources. `vars --json-extended` includes sources for
  resolved variables. `settings get KEY` reads an effective setting, and
  `settings ls --local --json` lists local declarations. `settings set --local`
  and `settings unset --local` edit supported [project settings](settings.md).
  Global edits and the full settings catalog require upstream mise.
- `env --json` prints the configured changes. `env --dotenv`, `env --paths` and
  shell exports are also available. Supported inputs include literal values,
  removals, dotenv files, relative PATH entries and selected expressions such
  as `{{ config_root }}`, `{{ cwd }}`, `{{ env.NAME }}` and `{{ vars.name }}`.
- Use `en [DIR]` to open a subshell in another project. For a shell without
  user startup scripts, try `miseblood en --shell "bash --norc" ./client`.
  The selection stays fixed for this session. Use [dynamic activation](shell-parity.md)
  to refresh on directory changes.
- `exec -c SCRIPT` and `exec --command=SCRIPT` use `$SHELL` or `/bin/sh` to
  run shell source. Pass untrusted argument values individually after `--`.
  Prefix `--no-hooks` to skip project hooks. Sandbox and trust checks still apply.
- `exec [TOOL@VERSION ...] -- CMD [ARGS]` replaces the CLI process, including
  when `-C` changes directory. A supervisor can signal the same process ID.
- `activate bash` and `activate zsh` print a dynamic prompt hook. It reads
  trusted projects, updates variables and prepends tool directories as you
  change directories. Leaving the project restores inherited values and
  preserves edits you made in the shell. `hook-env -s bash` and
  `hook-env -s zsh` print a one-time refresh.
- In a dynamically activated Bash or Zsh, `shell node@24` selects an installed
  tool for the session. `sh -u node` clears that override.
- For the static alternative, `activate bash --shims` and `activate zsh --shims`
  add an existing shims directory to PATH. `deactivate` prints the commands to
  restore the session. The CLI leaves startup files alone.

Use upstream for automatic platform profiles, `.miserc.toml` controls,
arbitrary Tera, shell evaluation, redaction and hooks. The port rejects
recognized restrictions that it cannot enforce. It cannot guarantee that
every new upstream setting will be recognized.

### Declarative templates

In trusted `[vars]`, `[env]` and `env._.path` entries, `env.NAME` reads earlier
project assignments. `get_env` reads the inherited environment after filtering
[secret grants](../SECURITY.md). Project variables resolve before environment
assignments. For example, the following defaults produce `LOCAL-dev`.

```toml
[vars]
project = "{{ get_env(name='RELEASE_LABEL', default=' local ') | trim | upper }}"

[env]
PROFILE = "{{ env.MODE | default(value='dev') }}"
NAME = "{{ vars.project ~ '-' ~ env.PROFILE }}"
ROOT = "{{ [config_root, 'build'] | join_path }}"
```

`default` distinguishes a missing value from an empty string. Add `boolean=true`
to replace both. Filters include trimming, ASCII case changes, literal
replacement and path operations. Expressions can refer to `cwd`,
`config_source` and `config_root`. For the exact set and size limits, see
[the evaluator](../native/expressions.blood).

Pass computed values to tasks through quoted shell variables such as `"$NAME"`.
These expressions cannot run commands, read files, generate shell programs
or construct dotenv filenames. The port refuses `get_env` when an inherited
Rust activation diff prevents access to the original environment.

### Project version files

Enable the readers a project needs. For example, the following setting lets
`current node` resolve a local `.nvmrc`. A tool declared in `mise.toml` in
the same directory wins.

```toml
[settings]
idiomatic_version_file_enable_tools = ["node", "python", "go"]
```

The equivalent environment variable is
`MISE_IDIOMATIC_VERSION_FILE_ENABLE_TOOLS=node,python,go`. Use an empty
array to clear inherited choices or set `idiomatic_version_file_disable_files`
to entries such as `["node:package.json"]` to skip one reader.

| Input | Supported subset |
| --- | --- |
| `.nvmrc`, `.node-version`, `.python-version`, `.python-versions`, `.go-version`, `.ruby-version` | Plain requests and selected Node aliases |
| `go.mod`, `go.work`, `Gemfile`, `rust-toolchain.toml` | Go version and toolchain directives, literal Ruby versions, simple Rust channels |
| `package.json` | Simple `devEngines` and `packageManager` declarations without integrity suffixes |
| Other version files | Selected [tool-specific filenames](../native/idiomatic.blood) and [readers](../native/version_readers.blood) |

These inputs are opt-in and read-only. Use trusted files and already installed
versions. A containing mise config can own a lock unless
`lockfile_idiomatic_version_files` is disabled. Strict locks and command-line
overrides can be more restrictive than upstream. Install and edit operations
stop when a version file controls an active tool. Arbitrary Gemfile code,
SDKMAN aliases, advanced Rust profiles and plugin readers require upstream.

### Project diagnostics

`status` or `status --json` (`-J`) reports the working directory, CLI version,
config sources, declared tools, visible tasks, environment names and lockfiles.
The JSON follows the upstream fields. Sources run from low to high precedence.
An entry with `loaded: false` explains why it was skipped in `untrusted`.
Only trusted, regular, single-link inputs are read. Discovery skips directory
links and can show a lockfile even if the associated config is untrusted.
Check `tasks_error` before treating an empty task list as authoritative.

This inspection never prompts for approval, evaluates environment values,
runs a task, fetches releases or updates a cache. It can show private paths
and task descriptions. It checks local installation slots and matching pins,
ignoring shell overrides, runtime aliases and linked slots. A range may be
unresolved offline. Use `which PROGRAM` to confirm the active executable.
Skipped files yield status 0. Invalid trusted inputs can fail the whole
inspection with status 1. Unknown command options return 2.

`doctor` (alias `dr`) checks the shell, trusted configuration, environment,
local tool resolution and selected core executables. It runs no tools and
makes no network calls. The text and `--json` reports omit local paths,
tool names and environment values. Both formats return 0 for warnings alone,
1 for problems and 2 for invalid arguments. Skipped checks are listed in
the report. Its JSON schema is specific to miseblood.

## Interactive shells

In a fresh interactive Bash 5.1+ session on Linux, set `mb` to the absolute
path of the binary you built. Inspect the generated text before evaluating it.
Substitute `zsh` for `bash` if you use Zsh.

```sh
mb="$PWD/build/miseblood"
"$mb" activate bash
eval "$("$mb" activate bash)"
# Change to a trusted project, then leave it.
eval "$("$mb" deactivate)"
```

### Command shims

Use shims to select tools from the current directory each time you invoke a
command. In a trusted project with installed tools, preview the list first.

```sh
miseblood reshim --dry-run
miseblood reshim
miseblood activate bash --shims
```

Review the last command's output before using `eval "$(miseblood activate bash --shims)"`
in a fresh Bash session. Use `zsh` in both commands for Zsh. The generated
setup prepends the shims directory to PATH. It installs no prompt hook.
Use `eval "$(miseblood deactivate bash)"` to undo the PATH change.

`reshim` creates missing commands for active local versions. It preserves
existing files and skips pruning. Each file is published atomically. A failure
can leave earlier creations in place. A shim rechecks project trust, the lock
and the selected executable at invocation. Arguments must be UTF-8. If a
tool is absent the shim stops without falling through to another program
on PATH. A system-only selection cannot supply a shim.

Use the private data root with default install and shim subdirectories,
both data and shims directories owned by you with mode `0700`. Shared
storage and custom shim or install path overrides are unsupported.
The interpreter line must fit 127 bytes and include an absolute executable
path without whitespace. Moving the CLI invalidates the shims it created.
Before regenerating, review and move aside only the affected launchers.

### Temporary tool selection

Dynamic activation creates a `miseblood` shell function if that name is free.
It uses the absolute path of the activated binary. Run the following in that
shell after installing a matching version of Node.

```sh
miseblood shell node@26
miseblood current node
node --version
miseblood sh -u node
```

`shell` only selects local, installed versions. It respects the profile used
at activation, updates PATH immediately and keeps the override as you change
directories. An explicit activation profile also applies to ordinary wrapper
commands. A per-command `-E` takes precedence. Deactivate before loading a
different profile or binary. An explicitly activated profile requires a
writable exported scalar `MISE_ENV` or an unset variable when forwarding
ordinary commands. A protected target stops the command. You can pass several selectors, for example
`miseblood shell node@26 go@1.26`. A failed selection leaves the previous
session in place. Explicit `--unset` clears the named override, including one
you set manually. `--unset --all` applies to all tool version overrides except
the install hook variables. Use that form only if you intend to clear them.

`miseblood deactivate` restores session-owned overrides and leaves later
manual edits intact. The executable invoked by its absolute path prints
shell instructions instead of changing the caller. Preexisting aliases and
functions are preserved. Sessions with those conflicts or with `--shims`
activation do not have the new selection function.

### Completion and prompt behavior

To complete commands, flags and trusted task names, add the binary's
directory to `PATH` for this session, then load the completion function.
Zsh users should initialize `compinit` before loading the Zsh version.

```sh
export PATH="$PWD/build:$PATH"
miseblood completion bash
eval "$(miseblood completion bash)"
```

Use `completion bash --no-config` for static suggestions only. Completion
registers the `miseblood` command and leaves `mise` alone. It does not
execute task bodies or fetch remote versions.

Bash refreshes before a prompt. Zsh also refreshes after `cd`. The hook
uses the executable's absolute path from `/proc/self/exe` and rechecks the
configuration on every refresh. If the active variables and PATH still match,
the shell compares the newly computed values before applying any edits.
It keeps that snapshot in the current shell only. A configuration error or
an untrusted or unsupported project unloads
the previous project. The hook prepends the selected directories even when
an inherited occurrence would be shadowed by another version. Deactivation
removes the added occurrences while preserving the inherited PATH.
Use `env._.path` to add directories. Direct PATH assignment, protected
shell variables, typed targets, project lifecycle hooks and automatic
installation are outside its scope.

## Cache maintenance

`miseblood cache` and `cache path` print the active directory. Start with
`miseblood cache prune --dry-run --json` to see relative file names and byte
counts. `cache prune [TOOL ...]` uses last access time and a default of 30
days. `MISEBLOOD_CACHE_PRUNE_AGE` overrides `MISE_CACHE_PRUNE_AGE` and
`settings.cache_prune_age`. Set `0s` to keep files indefinitely.

`cache clear [TOOL ...]` removes eligible files regardless of age. Use
`--outdate` to mark them old, or `--dry-run` to preview either operation.
Maintenance requires a private cache named `miseblood`, `cache` or
`*-cache`. Shared stores, link traversal and paths overlapping user
configuration are refused. Pending installs, locks and linked files are
preserved. Clearing the npm cache can require a network fetch next time.

## Tools and writes

`u` selects `use`. The shortcuts `rm` and `remove` select `unuse`, including
its pruning restrictions. See [tool plugins](plugins.md) for discovery and
support limits.

`registry`, `search` and `backends` use a bundled snapshot. `latest -i` checks
installed tools. `latest` and `ls-remote` can query release metadata for selected
public tools, with offline and minimum-release-age settings. See
[tool discovery](tool-discovery.md) for the supported feeds and how to
reproduce the registry.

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
| `install`, `install --locked` | Install missing releases. Node, Go, Bun, Deno and selected Python versions can be downloaded directly. The locked form requires matching pins for missing releases. |
| `install --dry-run`, `install --dry-run-code` | Check for missing versions without network access or writes. The latter exits 1 when something is missing. |
| `use TOOL[@VERSION]`, `use --pin TOOL[@VERSION]` | Select an installed core version or install a supported missing runtime in a trusted local project. |
| `use -n TOOL`, `use --dry-run-code TOOL` | Preview the selection without network access or writes. The latter returns 1 for a proposed selection. |
| `unuse --no-prune TOOL` | Remove a local pin without removing the installation. |
| `use -g TOOL[@VERSION]`, `unuse -g --no-prune TOOL` | Set or clear an installed default in miseblood's own approved `config.toml`. |
| `uninstall [-n] TOOL@X.Y.Z` | Preview or move a supported release to private recovery storage. |
| `link TOOL@VERSION PATH` | Register a trusted directory in an unused local slot with explicit data and cache directories. |
| `config get KEY`, `config set`, `config unset` | Inspect the local file and edit simple entries in `env` and `tools`. |
| `set NAME=VALUE`, `unset NAME`, `fmt --check`, `fmt --stdin` | Edit simple local variables or format TOML. |

### Selecting local versions

`use node@26` writes `"26"` to the project’s `mise.toml` and reports the selected
installation. `use --pin node@26` writes the full version. You can also request
a minor release such as `node@26.15` or an exact stable version. Set `MISE_PIN=1`
or `settings.pin = true` to pin by default. Use `--fuzzy` to keep the requested
selector. An explicit `prefix:` selector stays a prefix even with `--pin`.

`use node` requests `"latest"` and prefers the newest installed stable version.
Use upstream mise for the separate `node@latest` remote refresh. Only missing
[direct releases](#direct-releases) can trigger a download. Offline mode blocks downloads.
For automatic installation, the editor requires a single trusted local
`mise.toml` or a trusted directory for a new file. It refuses lockfiles, aliases, hooks, structured tool entries
and global targets. It checks the complete request before installing and
rechecks the project and selected versions before writing. If the project
changes during installation, verified installations may remain in the store.
This command does not rebuild shims or runtime aliases.

Pinning and linking are limited to Node, Python, Go, Ruby, Bun, Deno and Zig.
Use upstream for layered user configuration edits, nonstandard layouts, plugin
lifecycle operations, lock generation and upgrades.
The editor checks its target before replacing it and preserves ordinary
permission bits. An atomic replacement can lose extended attributes or ACLs.
Avoid editing files that depend on them or that other programs are changing.

### User defaults

Run `miseblood dirs --json` to locate the configuration directory. The
following example assumes default paths, no XDG overrides and a version of
Node 26 already installed in the private store. Work outside the configuration
directory. For a new directory, create it with private permissions.

```sh
(umask 077 && mkdir -p "$HOME/.config/miseblood")
```

Review the directory and any existing files before granting trust. The exact
directory needs its own approval. A parent grant alone cannot authorize an edit.
The approval also covers future changes under this directory.

```sh
miseblood trust "$HOME/.config/miseblood"
miseblood use -g --dry-run --pin node@26
miseblood use -g --pin node@26
miseblood current node
```

`--global` and `-g` select the standalone `config.toml`. Use
`miseblood unuse -g --no-prune node` to clear this default. Both operations
run offline without reading a project's tool selections. Install missing
versions separately. Shared stores, profiles, links, writable shared paths,
ambiguous targets and unsupported configuration layers block these edits.

Project pins take precedence. With an approved global configuration containing
only tools and [shell aliases](shell-parity.md), local `use` and `unuse` can still edit a simple local
`mise.toml`. In that case `use` selects installed versions only.

### Retiring an installation

Use `miseblood uninstall --dry-run node@26.15.1` to see the destination
for an exact version. Check that your projects no longer depend on it.
`miseblood uninstall node@26.15.1` moves the installation into
`.miseblood-removed/node/26.15.1` in the data directory. It preserves
the files and uses the same disk space. Repeating the move cannot overwrite
an earlier recovery copy.

The release must have a matching native receipt and separate data, state and
cache directories. Supported releases include Node, Go, Bun, Deno and selected
Aqua and GitHub binaries. Linked tools, Python, wheels, shared stores and
wildcards are excluded. This command neither edits pins nor rebuilds shims.
There is no automatic restore or purge. To recover a version manually, move
the printed directory back to the corresponding vacant slot under
`installs/` while no other tool manager is using the store.

## Installing releases

An install preview can inspect projects with a managed lockfile, bootstrap
services, automatic update preferences and existing Git-based Python tools.
It never starts services, contacts a custom version feed or runs an update.
In locked mode the installer can consume an existing release binding even when
`settings.lockfile` is true. It leaves the lock and bootstrap configuration
untouched. Custom download definitions, Git applications and active version
files still have stricter limits on applying a plan than on reading it.

Explicit `install` and `use` commands create versions in the
[configured tool store](#storage-and-overrides). Use absolute paths for
`MISEBLOOD_DATA_DIR`, `MISEBLOOD_CACHE_DIR` and `MISEBLOOD_STATE_DIR`.
Each must be under a
directory you own. Data and cache directories must be free of symlinks and
must not be writable by other users. These settings also control which
existing installations the resolver can see.

Archive checks cover the bytes supplied at installation time. The port cannot
verify an existing installation tree. With `MISE_VERIFY_INSTALLS=1` or
`settings.verify_installs = true`, `install` and `use` stop even if the version
is already present. Use upstream mise for that policy.

### Direct releases

Use `install node@26`, `install go@1.26`, `install python@3.14.11`,
`install bun@1.5.0` or `install deno@2.9.10`. Without a matching local installation or lock, a prefix or `latest` uses the public
version feed and its configured release-age cutoff. An exact version skips
this lookup. A lock entry with an incompatible version or missing checksum
blocks the direct download. `--locked` never chooses a new release.

To preinstall a tool that only a task declares, run `install --locked TOOL@VERSION`
in the directory containing the trusted `mise.toml` and its `mise.lock`. Use
the same specifier as the lock entry. A named tool already declared in
`[tools]` keeps its own config and lockfile, including an inherited declaration.

- For Node, the CLI downloads the project’s [active public keyring](https://github.com/nodejs/release-keys/tree/aa9c60e03ede6da1e133786ee621a6083b3a5e71/gpg-only-active-keys).
  It verifies the pinned SHA-256 of the keyring, uses `/usr/bin/gpgv` to verify
  the detached signature on `SHASUMS256.txt` and requires a unique digest
  for the selected Linux x64 tarball. See the [Node verification guide](https://github.com/nodejs/node#verifying-binaries).
  Releases signed by other keys fail. Updating the trusted keyring is a
  deliberate source change. [GnuPG’s verifier](https://www.gnupg.org/documentation/manuals/gnupg/gpgv.html)
  trusts its explicit keyring and does not refresh revocations.
- For Go, the CLI matches the version, platform and filename in the
  [Go download service](https://go.dev/dl/) release metadata and checks the
  published SHA-256. The metadata and archive rely on the publisher’s HTTPS
  service. This flow has no independent signature check.
- For Bun and Deno, the installer reads the Linux ZIP's SHA-256 from the
  [Bun release manifest](https://github.com/oven-sh/bun/releases/download/bun-v1.5.0/SHASUMS256.txt)
  or [Deno checksum file](https://github.com/denoland/deno/releases/download/v2.9.10/deno-x86_64-unknown-linux-gnu.zip.sha256sum).
  Both files come from the publisher over HTTPS without a separate signature
  check. Bun versions before 1.5 use the
  [baseline archive](https://github.com/oven-sh/bun/blob/bun-v1.5.0/docs/installation.mdx#L272-L284).
  The installer supplies the `bunx` link. Deno uses the
  [stable GitHub releases](https://github.com/denoland/deno_install/blob/master/install.sh#L64-L72).
- For CPython, [five Linux builds](../native/tools/python_builds.blood) are pinned
  by SHA-256 from [Astral's 20261215 release](https://github.com/astral-sh/python-build-standalone/releases/tag/20261215).
  The supported versions are 3.11.18, 3.12.16, 3.13.18, 3.14.11 and 3.15.3.
  Install checks the archive digest locally. A prefix that selects a newer
  unreviewed build stops. Use an exact version or a trusted lock.

To reproduce the CPython review, save all five `install_only_stripped`
archives for `x86_64-unknown-linux-gnu` in one directory. With authenticated
GitHub CLI access to public attestations, run
`python3 scripts/verify_python_builds.py DIRECTORY`. The script checks the
tag commit and archive hashes, verifies the workflow identity and source
commit with [GitHub CLI](https://cli.github.com/manual/gh_attestation_verify),
then matches each signed subject to its version, target and digest.
Running `miseblood install` itself requires no GitHub login.

### Releases from a lockfile

A trusted `mise.lock` can provide a Linux x64 asset for Node, Go, Bun, Deno,
standalone Python and selected Aqua or GitHub releases. The release URL must
match the supported host, repository, version and layout. The platform entry
must have a SHA-256 digest. As with [mise's default attestation policy](https://github.com/jdx/mise/blob/0390ac454c75d81dcb838089254506834998da1c/settings.toml#L2388-L2399),
a trusted lockfile can vouch for a GitHub attestation recorded alongside
the digest. The installer checks the archive digest without fetching the
attestation again. It refuses required re-verification, other provenance
types and missing checksums. The installer never runs a downloaded
script or a postinstall hook. Only the [Python application subset](#locked-python-applications)
below can install a dependency graph.

Use `install --locked --archive FILE TOOL` to verify and install one matching
archive without network access. `--offline`, `MISE_OFFLINE=1` or
`settings.offline = true` blocks downloads. Network installs use system
`/usr/bin/curl` over HTTPS. System `/usr/bin/sha256sum` checks the private
staged copy before Blood extracts any files. A checksum is only as trustworthy
as the lockfile you reviewed.

Each input can be up to 256 MiB, with up to 512 MiB expanded. The installer
accepts the supported runtime tarballs and named release binaries in tar,
gzip and ZIP archives or as raw files. It drops set-id permissions and
rejects escaping paths, missing executables and conflicting entries. All
requested releases are staged before publication. Each version is installed
with a no-replace rename under a per-version lock. A conflict during the
last step can leave earlier versions installed. Existing slots are never
overwritten. This operation creates neither shims nor version aliases.
Both installation and activation treat incomplete and pending postinstall
markers in the cache or state directory as unfinished work, even after a
state migration. Resolve stale markers with the installer that created them.

### Locked npm applications

Run `miseblood install --locked npm:prettier` in an approved project
with a matching versioned lock and Aube sidecar. The CLI uses the selected
installed Aube executable or an absolute path in
`MISEBLOOD_AUBE_BIN`. Aube 2.13.0 is the tested version.
Keep Node available for JavaScript executables.

Before running Aube, miseblood checks the SHA-256 digest, the root package
and version, and the registry packages' SHA-512 integrity entries. It uses a
single-package workspace, the public npm registry, a private cache and a
frozen lock. Lifecycle scripts and package-manager hooks stay disabled.
The CLI verifies the resulting package identity and executable directory
before publishing a slot tied to the dependency graph. Offline installs
reuse that private cache.

This path handles existing Aube version 9 graphs with one importer. It does
not resolve new graphs, run native build scripts or read private registry
configuration. A first install may need network access. A dry run reports
the selected versions without invoking Aube.

### Existing Git-based Python applications

A trusted declaration such as
`"pipx:git+https://github.com/OWNER/REPO.git" = "latest"` can select an
existing local installation. Its versioned lock must name the same backend
and selector and specify a stable release such as `v1.2.3`. Activation
requires the exact original identifier in the tool's `.mise.backend.toml`,
a real installation directory and a real `bin` directory. The metadata
identifies the tool but cannot establish the integrity of installed files.

These declarations are for local selection and inspection only. They do
not enable cloning, building, installing from Git or fetching credentials.
URLs with user information, ports, options, revisions or other hosts are
unsupported. A plain distribution name follows the wheel rules below.

### Locked Python applications

For a project such as this repository, `install --locked` can install a
`pipx:` console application with a pinned CPython interpreter. It accepts a
single exact dependency with one universal pure-Python wheel from PyPI.
The adjacent `uv.lock` must match the SHA-256 in the trusted `mise.lock`.
The installer checks both the sidecar and the wheel using the system
`sha256sum` before parsing or extracting them. To install one wheel offline
after installing its interpreter, use
`miseblood install --locked --archive FILE.whl pipx:NAME`.

This subset supports uv lock format 1 revision 5, an exact three-part
version, a simple Python minimum version, a package matching the distribution
name and one matching console command. The generated launcher uses the
selected interpreter in isolated mode, with user site packages and
`PYTHONPATH` disabled. A disabled, missing or conflicting Python selection
blocks activation. The resolver checks the receipt, launcher, driver and
interpreter again before use. This does not authenticate an existing
installation tree. A change to the lock's `exclude-newer` timestamp alone
can reuse an install. The tool store path is part of the launcher's identity.
Install again in the new location if moving the store. Other dependency
graphs, source builds, compiled extensions and postinstall hooks are
unsupported.

## Trust and delegation

Listing tasks does not activate runtimes or process tool version files. Custom
includes, path exclusions and linked directories can require approval even
during inspection. Commands that apply settings or run work require trust for
the relevant files. If a user configuration is also loaded, review its
directory separately, for example `miseblood trust --show ~/.config/miseblood`.

Review project files, task scripts, executable directories and PATH as code.
A child runs with your permissions. Use `miseblood trust --show` to check the
current directory. After review, `miseblood trust` authorizes that directory
and **all current and future descendants**. Supply a directory as an argument
to select a different project. This approval covers future edits. For configuration,
task directories, project-local `env._.path` directories and `path:` tools,
a linked target outside the approved tree requires its own approval. This
also applies to linked lockfiles, `link` sources and executable symlinks
within those tools. For example, if a reviewed project uses
`path:../toolchain`, approve both the project and `../toolchain`. Replacing
the toolchain directory invalidates its saved approval.

Explicit external PATH entries and programs within each PATH directory
remain part of the code you must review. Use `miseblood untrust`
or `miseblood trust --untrust DIR` to remove an exact grant. A trusted
ancestor still applies. Check with `trust --show` after removal.

Use `trust --show --json [DIRECTORY]` without a profile or scope flag to
read `schema_version` 1, `path`, `source` and the effective `trusted` boolean.
Read the boolean even when the command succeeds. Both approval states exit
zero. The JSON flag requires `--show` and can never grant or revoke approval.

miseblood stores directory paths and Linux file identity in
`~/.local/state/miseblood/trusted.json` by default. The
[storage settings](#storage-and-overrides) can change this path.
Saved approvals require a directory you own, without group or world write
access, symlinks, or a missing filesystem birth time. The home directory
and its ancestors cannot be approved this way. Blood checks directory identity
each time. These checks cannot protect against concurrent filesystem changes.

For a temporary scope, set `MISEBLOOD_TRUSTED_CONFIG_PATHS` to colon-separated
absolute directories. This replaces saved approvals for the process, even
when set to an empty string. Unset it before saving a new approval.
Keep `MISEBLOOD_CEILING_PATHS` outside the project when limiting parent discovery.

By default an unsupported operation stops. For one explicit upstream call,
set `MISEBLOOD_FALLBACK` to an absolute executable path for that process and
place `--upstream` first. This uses Rust's own rules, including any prompts
and side effects.

```sh
rust_mise="$(python3 -c 'import shutil; print(shutil.which("mise"))')"
MISEBLOOD_FALLBACK="$rust_mise" ./build/miseblood --upstream --version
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
The Linux x64 Taplo 0.10.0 lock now uses the SHA-256 from
[the matching upstream release entry](../bench/fixtures/large/mise.lock.in#L1200-L1203).
The archive matched both the previous BLAKE3 and the SHA-256 pins. The URL
and executable bytes are unchanged. Dependency updates require review.
No Git hooks are installed by this project.

See [the comparison method](../bench/README.md) and [the security policy](../SECURITY.md).
