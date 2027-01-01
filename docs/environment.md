# Inspect a project environment

Run `miseblood env -J` to see what a process would receive from this project
and its installed tools. This JSON includes the resulting PATH. To inspect just
the entries that miseblood manages, run `miseblood env --paths`. For example,
the following commands select two releases for one invocation. Both must be
installed and permitted by any configured locks.

```sh
miseblood env --paths node@24 node@26
miseblood exec node@24 node@26 -- node --version
```

The first named release takes precedence. Command-line selectors preserve the
lockfile owner and leave the project files unchanged. This CLI does not install
missing tools while printing an environment.

## Find where a variable came from

Use `miseblood env --json-extended` for values with source paths. File entries
show the file containing the assignment. Tool entries include a `tool` field.
A tool supplied on the command line has an empty source. As in the reference
release, an installed but inactive release can also leave a tool source empty.

The extended report shows declarations. It can list tool defaults that a
project overrides or unsets, and a literal PATH before activation. Use
`--json` for the applied values. The CLI omits inherited variables unless a
project or tool sets them, with PATH included for activation.

## Export formats

- `--dotenv` or `-D` writes assignments without adding tool directories to PATH.
- `--values` prints the values in variable name order. A value can contain a
  newline.
- `--shell` or `-s` prints one-time exports for Bash, Fish, sh or Zsh. The CLI
  detects Fish from `MISE_SHELL` or `SHELL` when no shell is specified.

Review project files and their paths before approving them. All these outputs
can contain sensitive data. Keep reports local and inspect shell commands
before evaluating them.

## Variable defaults and requirements

Use a default when a missing or empty setting has a sensible fallback. Use
a requirement when someone needs to supply it first.

```toml
[vars]
channel = { default = "stable" }

[env]
PORT = { default = 3000 }
REGION = { required = "Choose a region in mise.local.toml" }
LABEL = { value = "{{ vars.channel }}:$PORT" }
OBSOLETE = false
```

The default only runs when needed. A required name may come from the process
that launched miseblood or a different configuration file. An empty caller
value satisfies a requirement. Requirements never copy an inherited value
into the environment report. Variables declared in `[vars]` can expose that
value in `miseblood vars -J` and in project expressions. A missing required
variable warns during variable inspection and prevents execution.

Run `miseblood vars --json-extended` to find which file supplied a variable.
Run `miseblood set` to inspect the resolved environment declarations. With a
local `mise.toml` or `.mise.toml`, `miseblood set LABEL` prints the assignment
as written, including any template. Protected assignments and encrypted
values remain unsupported and stop environment loading.

## Edit environment values

`set` writes strings. Quote an assignment in the calling shell to preserve
spaces or dollar signs. Pass `--stdin` with one name for multiline input.
The editor removes one final newline, including a CRLF pair. `--prompt`
reads visible terminal input. Both options store plain text.

```sh
miseblood set MODE=dev
miseblood set -E test MODE=test
miseblood set --file mise.test.toml MODE
miseblood set --remove MODE REGION=west
miseblood unset --file mise.test.toml MODE
```

With no selector, edits target the trusted `mise.toml` in this directory.
`set -E test` targets `mise.test.toml`. Use `--file` to select a TOML file
in this directory, or `-C DIR` before the command to change directories.
Explicit selection permits editing one file when several exist.
The same [user configuration safeguards](settings.md#write-scope) apply
to `set --global` and `unset --global` for `config.toml` and `--override`
for `config.override.toml`.

## Save machine-specific variables

Declare a question with either a default or a requirement.

```toml
[vars]
name = { prompt = "Display name", required = true }
region = { prompt = "Region", default = "west" }

[env]
DEPLOY_REGION = "{{vars.region}}"
```

Only `vars prompt` asks a question. It requires a terminal and honors
`MISE_PROMPT=false`. You can provide the answer directly in a script.

```sh
miseblood vars region=east
miseblood vars prompt name
miseblood vars --json-extended
miseblood vars unset region
```

The project can supply an explicit value. Otherwise, a nonempty inherited
value takes precedence over a saved answer and the declared default. A saved
answer can also introduce a new variable. Empty answers are rejected. Answers
are data and cannot be spliced into command text as executable templates.

The default location is `~/.local/state/miseblood/vars.toml`. An explicit
`MISEBLOOD_STATE_DIR` contains a private `miseblood/vars.toml` below it.
Concurrent updates lock the directory and atomically replace a user-only
file. Values are plain text. Keep secrets out of the answer file.

## Read values from active tools

`tools = true` resolves an entry after ordinary environment values and tool
activation. This makes tool paths, versions and backend variables available
without starting a tool.

```toml
[tools]
go = "1.26.0"
node = ["24.1.0", "22.1.0"]

[env]
GO_BIN = { default = "$GOROOT/bin", tools = true }
GO_VERSION = { value = "{{ tools.go.version }}", tools = true }
OLDER_NODE = { value = "{{ tools.node[1].path }}", tools = true }
```

Use a zero-based index for a tool with multiple releases. A single release
needs no index. Use quotes for backend names, as in
`{{ tools['npm:prettier'].version }}`. Only path and version metadata are
available. These expressions cannot start subprocesses. An extended report
shows the first-pass assignment when a later tool-dependent entry replaces
one and omits the source for a new tool-dependent value.

## Read a dotenv file

Use `_.file` inside `[env]` or `env_file` at the top level. Missing files
are optional. A file that exists and its resolved target must be trusted.
For example, load project defaults followed by personal overrides.

```toml
[env]
_.file = [".env", ".env.local"]
```

Within a dotenv file, `$NAME` and `${NAME}` first read earlier assignments
in that file, then the filtered caller environment. Single quotes preserve
literal text. Double quotes allow escapes, substitutions and multiline
values. UTF-8, a UTF-8 byte order mark and marked UTF-16 files are supported.
Malformed files stop activation without printing their contents.

Pass file data to tasks through environment variables. For example,
`run = 'echo "$LABEL"'` lets the shell read LABEL as data. A file value
cannot become task source via a template or select another file.

### Combine dotenv and structured files

```toml
[env]
STAGE = "test"
_.file = [
  "defaults.json",
  { path = ["overrides.toml", ".env.local"], expand = true },
  { path = "tools.yaml", tools = true, expand = true },
]
```

The supported structured extensions are `.json`, `.toml` and `.yaml`.
Use a flat mapping. Strings, integers and booleans work in all three
formats. JSON also supports decimal numbers. YAML preserves scalar spelling,
so `VERSION: 1.10` keeps its trailing zero. Nulls, nested collections,
encrypted files and redaction directives stop loading.

Structured values are literal by default. Set `expand = true` for dollar
references to earlier keys, files and environment entries. For dotenv
files this makes values from earlier files and directives visible during
substitution. Set `env_shell_expand = false` in `[settings]` to disable
cross-file expansion. Use `tools = true` to read a file after activation.

### Search for environment files

The following group loads matching files in lexical order. A single
asterisk stays in its own directory and `**` searches subdirectories.

```toml
[env]
_.file = [
  "env.d/*.env",
  { path = [".env", ".env.local"], find_up = true },
]
```

With `find_up`, a relative name starts at the configuration root. An absolute
name starts in its containing directory. Only trusted directories are
searched. The grouped names above are applied together in each directory,
from farthest to nearest. Two separate directives would each complete
their search before the next one starts. A template can supply the
directory before a glob. The pattern itself must be written literally.

`[settings] env_file` and the colon-separated `MISE_ENV_FILE` override
search for literal dotenv filenames from the invocation directory up
through trusted parents. Those values load after ordinary environment
requirements and before tool activation. A malformed file stops the
command, including for the setting-based search.

## Order PATH and activate an existing Python environment

```toml
[env]
_.path = [
  "scripts",
  { path = "fallback", position = "append" },
  { path = "{{ tools.node.path }}/extras", tools = true },
]
_.python.venv = ".venv"
```

This example needs an active Node release. The tool-dependent directory
comes first, followed by the existing virtual environment's bin directory,
project scripts, managed tools and the fallback directory. Inherited PATH
entries follow. Nearer configuration files take precedence within each
group. Use `miseblood env --paths` to check the actual order.

The last virtual environment declaration wins. Activation sets VIRTUAL_ENV
and adds its bin directory without invoking Python, uv or an activation
script. Disabling the Python tool also disables this directive. A missing
environment is optional by default. A missing environment with
`create = true` stops activation so a read-only command never creates it.
