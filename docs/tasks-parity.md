# Task compatibility

These behaviors are tested against [mise 2026.12.19](https://github.com/jdx/mise/tree/0390ac454c75d81dcb838089254506834998da1c) in isolated Linux projects.
See [task execution](port.md#tasks) for the base scheduler and trust rules.

## Select tasks

- `miseblood tasks --tag lint --tag format --name-only` lists visible tasks with either tag.
  `miseblood run --tag lint --tag format` selects matching roots, including hidden tasks.
  Dependencies and follow-ups keep their own rules. Use `run -n --json --tag lint` to review the graph before running.
- `miseblood run --tag slow 'test:*'` filters an explicit selection. Tags on file tasks
  and inherited from templates count. An empty selection fails before any task runs.
  Put filters before the first name so they do not become arguments to that task.
- Use `miseblood t` for `tasks`, `tasks run` for `run`, and `tasks NAME -J` for `tasks info NAME --json`.
  `tasks list` describes the task named `list` when one exists. Use `tasks ls` to list tasks unconditionally.
- Sort by name, alias, source or description with `tasks ls --sort description --sort-order desc`.
  Sorting affects the table, JSON and name-only output. A tie keeps ascending task name order.
- Set `task.ls_global = false` under `[settings]` to hide global tasks when project tasks match.
  A tag matching only global tasks still shows those tasks. Use `--include-global` to list both,
  `--global` to list only global tasks, or `--no-global` to exclude them.
  This setting changes listing only. The shell can still complete and run global tasks.

`miseblood tasks --usage` exports declarative KDL metadata, including flags,
arguments, defaults, choices, aliases and dependency hints. It uses the same
bounded parser as `tasks info` and rejects executable completions. Arguments
after `--` go to every selected root. A following `:::` is literal. See the
[usage export tests](../integration/test_task_usage_export.py) for examples.

The [selection tests](../integration/test_task_selection.py) compare names, JSON and execution
with the reference CLI. Remote task files and full monorepo discovery remain unsupported.

## Edit local task definitions

```sh
miseblood tasks add check --description "Check the sources" -- npm test
miseblood tasks set check --depends build --env-var MODE=test
miseblood tasks set --dry-run --json check --unset depends
miseblood tasks rm --dry-run --json check
```

`tasks add`, `tasks set` and `tasks rm` support TOML definitions and shorthand commands.
Put command arguments after `--`. Arguments are shell-quoted for storage. None run during an edit.
Use `--env local` for `mise.local.toml` or `--path FILE.toml` for a file in this directory.
`--global` requires separate approval of the private miseblood configuration directory.

Preview any edit with `--dry-run --json`. The report includes the task's fields, which may
contain private values. The command never grants trust. Replacement needs `--force` and
removal needs `--yes`. Select one file per command. The editor checks every name before
removing any, preserves unrelated comments, and refuses links and competing edits.
Use `-C` for a definition in a parent directory.

### Create and edit scripts

```sh
miseblood tasks add --file --dry-run -J ci:check -- npm test
miseblood tasks add --file ci:check -- npm test
miseblood tasks edit --path ci:check
miseblood tasks edit ci:check
```

File tasks use the first existing task directory under the nearest project root.
By default, miseblood can create `mise-tasks/`. Custom `task_config.includes` must
already contain a local directory. Colons separate directories. When a task name
matches a directory, the script goes in `_default`. New scripts are executable
by their owner. Replacing one requires `--force` and preserves its existing permissions
with owner execution enabled.

`tasks edit` opens a single script or TOML definition in `$VISUAL`, `$EDITOR` or
`nano`. `--path` prints its absolute path. Both forms create a Bash script when
a literal task name is missing. Use `tasks info` for a read-only lookup. See the
[file task tests](../integration/test_task_scripts.py) for the editing safeguards.

The [authoring tests](../integration/test_task_author.py) compare preview reports with the
reference CLI and check the resulting TOML, file mode, idempotence and error paths.

## Run tasks in sequence

```toml
[tasks.check]
run = [
  "echo Starting checks",
  { task = "build", args = ["debug"] },
  { tasks = ["test:unit", "test:integration"] },
  { task = "report", env = { FORMAT = "text" } },
  { parallel = ["echo Complete", "date"] },
]
```

Each step waits for the preceding one. A `tasks` group runs named tasks and their dependencies,
while `parallel` runs shell commands. Both share the run's job limit, including with `-j1`.
A repeated call with the same name, arguments and environment in one sequence runs once.
`--skip-deps` keeps these explicit calls. A skipped or up-to-date parent starts no steps.

`tasks validate` checks static task references and cycles. `run -n --json check` also resolves
the selected arguments, tools and directories before execution. A structured task adds an
ordered `steps` array to its plan row. Each task step lists the IDs scheduled for that step,
including prerequisites. Already completed calls add no IDs. Parallel shell steps give a
command count. The report omits the scripts, arguments and environment values.

The [run entry tests](../integration/test_task_entries.py) cover both forms of nesting and
the scheduler's failure behavior. Use a `usage` field for inputs when mixing task calls and
commands. Legacy argument declarations in the same command array are unsupported.

## Select dependencies

```toml
[tasks.release]
depends = [
  { task = "build", args = ["linux amd64"], env = { MODE = "release" } },
  { task = "test:*", tag = ["quick", "unit"] },
  { tag = "lint" },
  { task = "check:optional", optional = true },
]
run = "echo Ready"
```

A tag-only dependency selects all tasks with a matching tag. Combining a name or pattern
with tags narrows that set. An optional selector may match nothing. `wait_for` orders tasks
already selected by another request or dependency. A `depends_post` task follows its parent.
All three support string commands, argument arrays and tables.

`tasks --json` and `tasks info -J NAME` include the declared arguments and environment.
Use `run --dry-run --json NAME` for a plan that omits those values.
The [dependency tests](../integration/test_task_dependencies.py) cover matching, scheduling
and call identity.

## Validate a project

Use `miseblood tasks validate` for all definitions or pass task names and aliases after
`validate` to narrow the checks. `--json` reports counts and issues grouped by task.
`--errors-only` removes warnings and leaves errors intact. Errors produce exit code 1.

Checks cover dependency cycles and missing references, conflicting aliases, timeouts,
argument declarations, local files and directories, glob syntax and empty commands.
Warnings flag missing directories, non-executable task files and common commands that
need a different shell on Windows. Validation checks cycles in nested run entries
even when those entries do not appear under `tasks deps`.

Use `run -n --json NAME` as a separate execution preview. Validation reports may contain
paths, task names and configuration values. The [validation tests](../integration/test_task_validation.py)
compare human-readable and JSON output in isolated projects.

## Inspect dependencies and cleanup

`miseblood tasks deps NAME` prints the full dependency tree, including each occurrence
of a shared branch. Use `--compact` to collapse repeated branches, `--dot` for Graphviz
or `--hidden` to include hidden tasks as roots when listing all trees. A declared
`depends_post` creates a separate occurrence marked `(post)`. Its ordinary prerequisites
also wait for the triggering task to finish, even if those same tasks ran earlier.

On a command failure, the scheduler stops unrelated processes and runs cleanup for
parents that started. A cleanup task still needs successful prerequisites. The first
failure sets the exit code. A run-wide timeout or an interrupt stops the entire run.
See the [cleanup tests](../integration/test_task_cleanup.py) for examples.

## Limit time and retry failures

`miseblood run --timeout 1m30s check` gives the whole graph a shared deadline.
A task's own `timeout` applies to each command. Durations include integer seconds,
fractional units such as `1.5s`, compound spans and ISO durations such as `PT30S`.

With experimental features enabled, `retry = 2` permits up to two additional attempts
for a file task or a sequence of shell commands. `miseblood run --retry 0 check`
disables retries for the entire graph. A retry starts at the first command, leaves
successful prerequisites intact and keeps the original run deadline. Skip checks,
interruptions and structured run groups never repeat. A task that passes on retry
is reported as flaky. Only the successful attempt can populate its artifact cache.
See the [retry tests](../integration/test_task_retries.py) for examples.

## Inspect declared calls and inputs

With `experimental = true` under `[settings]`, `miseblood tasks plan -J build`
prints version 1 of the definition plan. The JSON includes configuration files,
root IDs, normal and post invocations, declared dependency and run edges, resolved
source files, output kinds and unresolved expressions. Ordered `run` edges carry
their zero-based step index. `tasks plan build ::: test -- VALUE` applies `VALUE`
to both roots. Planning never runs a task, a skip check or an `exec()` expression.

This report includes arguments, paths and environment overrides. Keep it private
when these fields contain secrets. Use `miseblood run -n --json build` for the
redacted execution graph. See the [plan tests](../integration/test_task_definition_plan.py)
for examples. `!@gitignore` source enumeration is currently unsupported in this report.

## Watch task sources

```sh
miseblood watch test
miseblood watch --once --skip-deps test
miseblood watch --glob 'src/**/*.ts' --restart test
miseblood watch --only-emit-events test
```

`watch` uses `watchexec` from the active tool environment and starts this miseblood
executable for each run. It keeps task arguments separate, even with spaces or shell
metacharacters. Place watcher options before task arguments. `:::` selects additional
tasks. The default task name is `default`.

The watcher includes the sources of prerequisites and follow-ups unless you use
`--skip-deps`. Filters resolve relative to each task's working directory and share a
common project origin. `--glob` replaces source filters. `!pattern` excludes a match
unless another task explicitly includes the same pattern. Use `watch.no_vcs_ignore = true`
in a task to include files ignored by version control.

By default, tasks run immediately. `--postpone` waits for the first change. `--once`
waits for a change, stops the watcher, reruns discovery and exits with the task's status.
It returns 1 if the watcher closes without a change or 130 if interrupted. `--once`
rejects process controls such as `--restart` and `--clear`. Alternate watcher shells
are unsupported. Choose task interpreters in the task definitions. See the
[watch tests](../integration/test_task_watch.py) for signal and argument handling.

## Skip work when inputs are up to date

A task with `sources` and no declared outputs uses a private success marker.
`outputs = { auto = true }` selects that behavior explicitly. `outputs = []`
leaves the task eligible to run every time. Declared output paths are checked
against the newest source and definition. Changes to glob membership can invalidate
a marker even if the files left behind are older than the outputs.

Set `task.source_freshness_hash_contents = true` under `[settings]` to compare
source and output bytes. This requires an initial successful run. Private state
stores fingerprints under `miseblood/task-freshness-v1`. It contains no file
contents, task arguments or environment values. Missing or unsafe state, unsupported
patterns and content scans exceeding 128 MiB cause a rebuild. `--force` bypasses
freshness. A failed or interrupted rebuild leaves the marker invalid. See the
[freshness tests](../integration/test_task_freshness.py) for examples.

## Cache local task artifacts

```toml
[settings]
experimental = true

[tasks.bundle]
run = "npm run build"
sources = ["src/**/*.ts", "package-lock.json"]
outputs = ["dist"]
cache = { enabled = true, env = ["NODE_ENV"] }
```

On a successful run, miseblood stores the declared outputs and task output in a
private directory under its cache root. A hit can restore missing files, executable
permissions and empty directories, and replay both output streams. Only cache
deterministic tasks whose logs and outputs are suitable for local storage.
Include every input that can change the result in `sources` or `cache.env`.

`[task_config.cache]` sets defaults for tasks that already have sources and explicit
outputs. `task_config.global_env` supplies additional environment names. Use `outputs = []`
for a task that only produces console output. The cache considers file contents,
definitions, the command and arguments, selected environment values, and the keys
of cached prerequisites. Failed runs and tasks whose sources changed during the
run do not publish entries.

- `miseblood cache task -J bundle` lists keys, sizes, times and output names.
  It omits command lines, log contents, and environment values.
- `miseblood cache clear --task bundle` removes only the selected task's entries.
  Add `--dry-run -J` to preview entries. An unrestricted `miseblood cache clear` also
  removes verified local artifacts. Tool filters, `--outdate` and `prune` leave them alone.
- `miseblood run --task-cache read-only bundle` permits restores without publishing.
  The other modes are `read-write`, `write-only`, `local-only` and `off`.
  Set `MISE_TASK_CACHE` to supply a default. `--force` bypasses reads.
- `miseblood run -n --json bundle` validates the declaration without restoring or writing.

The local format uses checksummed records in `miseblood-artifacts-v1` and has separate
keys for each task directory. Sources are local files, directories or positive glob
patterns. Outputs are literal relative file or directory paths. The store limits each
entry to 128 MiB of inputs, 16 MiB of outputs, 4 MiB of console data and 8,192 paths.
Exceeding those limits prevents caching. Remote storage, cache command inputs,
nested run groups, audit mode and the derived cache sandbox remain unsupported.
See the [artifact tests](../integration/test_task_cache.py) for the restoration and
cache isolation checks.

## Route output and keep the last run

`miseblood run -o prefix test` labels each line with its task name while keeping
stdout and stderr separate. This is the default for graphs that can run in
parallel. A serial graph or `-j1` defaults to `interleave`, which passes both
streams through directly. `--quiet` hides runner messages and keeps the task's
output style. Set `silent = "stdout"` or `silent = "stderr"` to suppress just one
stream. Use `silent = true` or `--output silent` for both streams.

Other `--output` styles can also be selected through `MISE_TASK_OUTPUT`, a
task's `output` field or `[settings.task]` with `output = "summary"`.

- `keep-order` groups lines in task creation order while tasks run concurrently.
  If one task buffers over 8 MiB or 65,536 lines, it warns and begins streaming.
- `summary` reports each success in one line and shows the output for failures.
  It retains a short first line and the last 64 KiB of output.
- `timed` forwards stderr and displays the latest stdout line after one second
  without a new line.
- `replacing` updates a single status line on a terminal and writes progress
  to stderr when redirected.

In a trusted configuration, set `logs = true` under `[settings.task]` or use
`MISE_TASK_LOGS=1` to retain the last captured run. This is off by default.
A direct terminal run clears a previous log. A dry run or skipped task leaves
it unchanged. Both successful and failed runs can produce logs.

```sh
MISE_TASK_LOGS=1 miseblood run -o prefix test
miseblood tasks log test
miseblood tasks log test --path
```

The owner-only log keeps up to 4 MiB of recent command labels and combined
output. It removes URL credentials and omits oversized lines. Other sensitive
text can remain, even when console output is silent. Keep logging off for tasks
that print secrets. See the [output tests](../integration/test_task_output.py).
