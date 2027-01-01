# Generating project files

Use `miseblood generate`, `miseblood gen` or `miseblood g` from a reviewed,
trusted project. Generation reads task metadata without running the tasks.
It omits hidden and global tasks.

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

## File safety

The generators write below the selected directory and refuse links,
multiple hard links, files owned by another user and unsafe directory
permissions. They check batches for existing conflicts before writing and
publish complete files individually. Changes to several files are not
one filesystem transaction. Keep custom code outside generated files,
because a later invocation can refresh its own output.
