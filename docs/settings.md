# Project settings

Run these commands from a reviewed, trusted project directory.

```sh
mise-blood settings get jobs
mise-blood settings ls --local --json
mise-blood settings set --local jobs 4
mise-blood settings set --local pin true
mise-blood settings set --local idiomatic_version_file_enable_tools node,python
mise-blood settings set --local task.history=false
mise-blood settings get --local task.history
mise-blood settings unset --local task.history
```

`settings get KEY` and `settings KEY` show the effective value. For the keys
below, the CLI combines defaults from mise 2026.12.19, trusted configuration
layers and matching environment variables such as `MISE_TASK_HISTORY`.
`get --local` reads only explicit values in the nearest project file.
It returns an error if the key is absent.

`settings ls` lists declarations with their source files. Add `--json` for
merged values or `--local` to select the nearest project file. A listing
across files requires recognized settings. For other keys, inspect explicit
local values or use upstream mise for the full settings catalog.

## Writable keys

| Key | Default | Accepted local values |
| --- | --- | --- |
| `pin` | `false` | Boolean. Save exact versions by default with `use`. |
| `offline`, `prefer_offline` | `false` | Boolean. Native installs skip network requests when either is enabled. |
| `idiomatic_version_file_enable_tools` | `[]` | Comma-separated tool names for [version files](port.md#project-version-files). |
| `idiomatic_version_file_disable_files` | `[]` | Comma-separated exclusions such as `node:package.json`. |
| `jobs` | `8` | Non-negative integer. An effective value of zero becomes one. |
| `quiet`, `silent`, `task.quiet` | `false` | Boolean |
| `task.history` | `true` | Boolean |
| `task.history_limit` | `20` | Non-negative integer. Zero disables recording. |
| `task.skip_depends`, `task.source_freshness_equal_mtime_is_fresh`, `task.disable_spec_from_run_scripts` | `false` | Boolean |
| `task.timings` | Unset | Boolean |
| `task.timeout` | Unset | Positive whole seconds or a whole number followed by `ms`, `s`, `m`, `h` or `d` |
| `task.output` | Unset | `interleave` or `silent` |

The CLI also reads defaults for `locked`, `lockfile_idiomatic_version_files`,
`experimental`, `raw`, `verbose`, `task.logs`,
`task.ls_global`, `task.monorepo_depth`, `task.monorepo_respect_gitignore`,
`task.show_full_cmd`, `task.skip` and `task.source_freshness_hash_contents`.
These read-only entries describe the reference settings. See the
[compatibility guide](port.md) for native feature coverage.

## Write scope

Always pass `--local` or `-l` to `settings set` and `settings unset`. The
native editor changes only `./mise.toml`. It can create a private file when
there is no existing project configuration. It refuses parent, global,
alternate, profile-specific, linked, read-only and ambiguous targets.
The editor locks the directory, preserves unrelated comments and permissions,
then replaces the file atomically. Unsetting a key restores the inherited
value or default. An environment override still takes precedence.
