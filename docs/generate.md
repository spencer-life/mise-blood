# Generating project files

Use `miseblood generate`, `miseblood gen` or `miseblood g` from a reviewed,
trusted project. Generation reads task metadata without running the tasks.
It omits hidden and global tasks.

## Configuration

```sh
miseblood generate config --dry-run
miseblood generate config
miseblood generate config --tool-versions .tool-versions --dry-run
```

Generation creates a commented `mise.toml` starter without opening an
editor. A different TOML path may be provided inside the current project.
An existing file is preserved unless `--force` requests replacement.

`--tool-versions` merges simple version lists into the target instead.
It preserves other sections and comments, maps names such as `nodejs` to
`node` and can import several versions of one tool. It refuses structured
tool entries and version expressions. Preview the result before writing.

Use `--global` only for the independently approved, private miseblood
configuration directory described under [user defaults](port.md#user-defaults).
A project trust grant alone cannot authorize that write.

## Task documentation

```sh
miseblood generate task-docs
miseblood generate task-docs --style detailed --output TASKS.md
miseblood generate task-docs --multi --index --output docs/tasks
```

The default output lists task names, invocations, descriptions, aliases
and dependencies. Detailed output adds tags, post-dependencies, waiting
tasks, inputs and outputs. The multi-file form converts `test:unit` to
`test-unit.md`. A filename collision stops the whole batch.

To update only a section of an existing README, put the following two
markers on separate lines.

```markdown
<!-- mise-tasks -->
<!-- /mise-tasks -->
```

Run `miseblood generate task-docs --inject --output README.md`. The command
requires exactly one ordered pair of markers. It preserves the surrounding
text, newline style and file permissions.

## Task wrappers

```sh
miseblood generate task-stubs --dry-run
miseblood generate task-stubs
miseblood generate task-stubs --dir scripts --mise-bin ./bin/miseblood
```

Each executable Linux wrapper runs `miseblood run` with a fixed task name
and passes along the caller's arguments. When a project defines both `test`
and `test:unit`, the resulting paths are `bin/test/_default` and
`bin/test/unit`. Without subtasks, `test` maps directly to `bin/test`.
The generator leaves obsolete wrappers in place and creates no Windows
launchers. Inspect the preview before migrating a file to a directory.

## Tool stubs

```sh
miseblood generate tool-stub bin/node24 --tool node --version 24 --bin node
miseblood generate tool-stub bin/tools/fmt --tool prettier --bin prettier --bootstrap
```

The `--tool` option writes a TOML launcher for an installed tool. Run the
file directly on Linux or pass it to `miseblood tool-stub`. Select another
binary inside the tool with `--bin` or `--platform-bin linux-x64:bin/node`.
Add `--dry-run` to check the destination without creating files.

`--bootstrap` embeds the same verified CLI installer as `install-script`,
using the running miseblood version and SHA-256. The selected tool must
already be installed. Existing files with different content are preserved.

For an offline draft, replace `--tool NAME` with `--url HTTPS_URL` or one
or more `--platform-url PLATFORM:HTTPS_URL` options and add
`--skip-download`. Drafts have no checksums. The Linux runtime rejects
these URL fields. The generator never fetches artifacts or lock data.

## Git hooks

```sh
miseblood generate git-pre-commit
miseblood generate git-pre-commit --hook commit-msg --task check-message
```

Inspect the script and the selected task. Add `--write` only when you want
to install it. The default task and hook are both `pre-commit`. Use `--`
followed by CLI flags to pass those flags to miseblood before `run`.
The generated hook exports `STAGED` with one Git path per line and sets
`MISEBLOOD_PRE_COMMIT` and `MISE_PRE_COMMIT` for the child command.
Message hooks also receive Git's first argument.

Installation requires a local `.git` directory. Worktrees with redirected
metadata and local `core.hooksPath` overrides require manual installation.
An existing user hook is preserved. To undo an installation, remove the
generated file after checking that you have no local edits to keep.

## Pinning the CLI for another environment

The Linux installer, CI workflow and dev container templates calculate
the SHA-256 digest of the exact `miseblood` executable that generates
them. Supply the uncompressed Linux x86-64 executable.
Distribute that same build in `vendor/miseblood-linux-x86_64`, set
`MISEBLOOD_BINARY_SOURCE` to its path, or provide an HTTPS download URL
in `MISEBLOOD_BINARY_URL`. In a checkout of this repository, the scripts
can also use `build/miseblood`. Generation itself stays offline.

```sh
miseblood generate install-script
miseblood generate install-script --localize --write
./bin/miseblood --version
```

The default output is a shell script intended for the project's `bin`
directory. `--write` creates `bin/miseblood`. Pass a different relative path
after `--write` if needed. On first use, the script verifies the executable
before installing a private copy. Later runs verify the installed bytes.
An unexpected existing file stops installation. Regenerate the script with
the new build to change the digest. The version option only accepts the
running release.

The default installation is under the user's miseblood data directory.
`--localize` keeps config, data, cache and state in separate subdirectories
of `.miseblood` for this command. Override the root with `--localized-dir`
and exclude local state from Git. The wrapper does not grant project trust.

## CI and dev containers

```sh
miseblood generate github-action --name checks --task ci
miseblood generate devcontainer --name example
```

Inspect each template before adding `--write`. Written files go to
`.github/workflows/checks.yml` and `.devcontainer/devcontainer.json` for
these examples. Templates use `install --locked` in the workspace. Review
the project's lockfile, tools and tasks before enabling them. Trust is scoped
to the generated job or setup command and is never saved as a user grant.

The GitHub workflow targets the current branch and also responds to tags,
pull requests and manual dispatch. It checks out with read-only permissions,
disables saved checkout credentials and runs the selected task. To use a URL,
set the GitHub Actions repository variable `MISEBLOOD_BINARY_URL` to a
public HTTPS location for the raw binary. Keep credentials out of this
variable. Upgrade pull request generation is unsupported.

The dev container uses a Linux image with GNU coreutils. It installs the
verified binary in `~/.local/bin`. Use `--image` to select another compatible
image. `--mount-mise-data` adds a named volume and uses `sudo` inside the
container to create a private directory for tools on that volume. Without
this flag the setup needs no elevated privileges.

## File safety

The generators write below the selected directory and refuse links,
multiple hard links, files owned by another user and unsafe directory
permissions. They check batches for existing conflicts before writing and
publish complete files individually. Changes to several files are not
one filesystem transaction. Keep custom code outside generated files,
because a later invocation can refresh its own output.
