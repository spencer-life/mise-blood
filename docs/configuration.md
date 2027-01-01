# Inspect and edit configuration

`miseblood config ls` lists loaded sources in precedence order. The highest
priority file appears last. Use `-J` or `--json` for machine-readable output
in the opposite order. An `override` marker identifies user override files.

`config get` reads stored TOML from one trusted file. By default, it selects
the highest-priority loaded TOML file outside the override tier. You can
select a different file explicitly.

```sh
miseblood config get tools.node
miseblood config get 'tasks."build.sh".run'
miseblood config get --file mise.test.toml env.MODE
miseblood config get --global settings.jobs
miseblood config get --override settings.jobs
miseblood config get --system
```

Omit the key to print the whole document. Stored values can contain sensitive
information. Use [environment reports](environment.md) for resolved variables
or [settings](settings.md) for effective preferences.

## Understand a key

```sh
miseblood config explain
miseblood config explain 'tasks."build.sh"' --json
miseblood config explain --file mise.toml settings
```

`config explain` shows source lines and schema descriptions without printing
values or running templates. It marks deprecated keys and suggests corrections
for typos. Use `--file` to inspect a trusted file even if its settings prevent
normal loading. A quoted segment keeps dots inside a task name. JSON includes
both the display name and an array of path segments.

Descriptions come from the pinned mise schema. A recognized key may still
require a feature that miseblood does not implement. Regenerate the snapshot
with `python3 scripts/config_schema.py /path/to/mise` or add `--check` to
verify it against the matching checkout.

## Make one change

```sh
miseblood config set vars.mode release
miseblood config set env.PORT 3000 --type integer
miseblood config set settings.jobs=4
miseblood config set --append tools.node 24
miseblood config set --remove tools.node 22
miseblood config set tasks.test.depends lint,build --type set
miseblood config set --file mise.test.toml env.MODE test
miseblood config unset env.LEGACY_MODE
```

Local edits require an existing file in the trusted working directory.
An unambiguous `mise.toml` is the default. Select another TOML file with
`--file` or move to its directory with `-C DIR` before the command.
`--global` and `--override` follow the [user file rules](settings.md#write-scope).
System files are read-only.

Settings use the [writable keys](settings.md#writable-keys) and their types.
Other fields infer literal `true` and `false` as booleans. Use `--type string`
to keep them as strings. `integer` and `bool` parse scalar values. `list`
splits on commas and `set` also removes duplicates. `--append` adds new entries
and `--remove` drops matching entries. A scalar version cannot silently
replace an existing version array.

The editor supports plain environment and variable assignments, paths,
environment files, tool version requests and common task fields including
`run`, `depends` and `description`. Task text is stored without executing it.
Review the resulting command before running a task. Structured options,
protected directives and unsupported policy settings are left intact.
A rejected edit leaves the original file in place.

## Tool aliases

A backend alias names the tool's backend. A version alias gives a version
request a reusable name in `[tools]`, task environments or CLI arguments.

```toml
[tool_alias]
fmt = "npm:prettier"

[tool_alias.node.versions]
project = "24"

[tools]
node = "project"
fmt = "3"
```

```sh
miseblood tool-alias
miseblood tool-alias ls node
miseblood tool-alias get node project
miseblood tool fmt --backend
miseblood exec node@project -- node --version
```

The trusted configuration layers supply the aliases. A nearer file can
override a version alias, including a built-in Node or Java LTS alias. The
installed tool stays under its short name. A locked request keeps its original
specifier, such as `node@project`, and a conflicting backend record blocks
activation. The local resolver follows one alias at a time. It accepts simple
backend identifiers and version requests, without running plugins or resolving
templates. Alias-aware installation and removal are unavailable.

To save an alias for your account, follow the [user file rules](settings.md#write-scope).
These commands always edit the separate user configuration.

```sh
miseblood tool-alias set node project 24
miseblood tool-alias set fmt npm:prettier
miseblood tool-alias unset node project
miseblood tool-alias unset fmt
```

When backend and version aliases share a tool, changing one leaves the other
intact. To share an alias with a project, use
`miseblood config set tool_alias.node.versions.project 24`.
