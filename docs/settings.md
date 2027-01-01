# Project settings

Run these commands from a reviewed, trusted project directory. See the
[configuration commands](configuration.md) to inspect an individual file.

```sh
miseblood settings get jobs
miseblood settings ls --local --json
miseblood settings ls task --all --json-extended
miseblood settings ls python --toml
miseblood settings set --local jobs 4
miseblood settings set --local pin true
miseblood settings set --local idiomatic_version_file_enable_tools node,python
miseblood settings add --local idiomatic_version_file_enable_tools ruby
miseblood settings set --local task.history=false
miseblood settings get --local task.history
miseblood settings unset --local task.history
```

`settings get KEY` and `settings KEY` show the effective value, including
the defaults from mise 2026.12.19, trusted configuration layers and matching
environment variables such as `MISE_TASK_HISTORY`. A group name such as
`task` or `python` prints its effective table. `get --local` reads only
explicit values in the nearest project file. An absent key returns an error.

`settings ls [KEY]` lists declarations with their source files. A key selects
a single setting or a whole group. Add `--local` to limit the report to the
nearest project file. Use `--all` to include effective values before explicit
declarations. A declaration can differ from the effective value when an
environment variable overrides it. Use `get` to check which value wins.

The `--json` and `--toml` formats merge declarations by key. `--json-extended`
also reports the description, type and source file when available. The
bundled catalog describes 389 settings. Its presence does not imply runtime
support for every feature. The CLI omits secret-bearing entries such as
`sops.age_key`, task cache tokens, HTTP credentials and URL replacements.
Inspect configuration containing sensitive data only in a trusted terminal.

## Writable keys

| Key | Default | Accepted values |
| --- | --- | --- |
| `pin` | `false` | Boolean. Save exact versions by default with `use`. |
| `offline`, `prefer_offline` | `false` | Boolean. Native installs skip network requests when either is enabled. |
| `idiomatic_version_file_enable_tools` | `[]` | Comma-separated tool names for [version files](port.md#project-version-files). |
| `idiomatic_version_file_disable_files` | `[]` | Comma-separated exclusions such as `node:package.json`. |
| `env_file` | Unset | Colon-separated filenames for [environment files](environment.md). |
| `env_shell_expand` | `true` | Boolean. Controls shell-style variable expansion in [env]. |
| `disable_hints` | `[]` | Comma-separated hint names. |
| `color` | `true` | Boolean. |
| `http_retries` | `3` | Non-negative integer. |
| `task.monorepo_depth` | `5` | Non-negative integer. |
| `task.monorepo_respect_gitignore`, `task.ls_global` | `true` | Boolean. |
| `task.show_full_cmd` | `false` | Boolean. |
| `jobs` | `8` | Non-negative integer. An effective value of zero becomes one. |
| `quiet`, `silent`, `task.quiet` | `false` | Boolean |
| `task.history` | `true` | Boolean |
| `task.history_limit` | `20` | Non-negative integer. Zero disables recording. |
| `task.skip_depends`, `task.source_freshness_equal_mtime_is_fresh`, `task.disable_spec_from_run_scripts` | `false` | Boolean |
| `task.timings` | Unset | Boolean |
| `task.timeout` | Unset | Positive whole seconds or a whole number followed by `ms`, `s`, `m`, `h` or `d` |
| `task.output` | Unset | `interleave` or `silent` |

The [compatibility guide](port.md) describes native feature coverage.
To check the metadata against the pinned source, run
`python3 scripts/settings_snapshot.py /path/to/upstream --check`.
The binary loads its catalog offline.

## Write scope

`settings set KEY VALUE`, `settings KEY VALUE` and `settings KEY=VALUE`
store a typed value. `settings add` appends list entries. Name sets preserve
the first occurrence on disk and print in sorted order. `settings unset`
restores the inherited value. Environment overrides still take precedence.
Saving a preference such as a hint name, retry count or monorepo depth
preserves it in the file even when a native command does not yet use it.

Use `--local` or `-l` to edit `./mise.toml`. The editor can create a private
file in a trusted directory without project configuration. It refuses parent,
alternate, profile-specific and ambiguous local targets.

With no scope flag, writes go to `config.toml` in your separate miseblood
configuration directory. `settings set`, `add` and `unset` accept `--override`
to target `config.override.toml` instead. That file outranks project settings.
Both paths require an existing, user-owned directory approved explicitly
with `miseblood trust DIR`. Trusting its parent is insufficient. The editor
ignores project contents on these paths and refuses shared or redirected
directories and ambiguous configuration layers.

The editor locks the directory and replaces the file atomically, preserving
unrelated comments and file permissions. It refuses linked or read-only
targets and creates private files.
