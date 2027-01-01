# Linux bootstrap

Use `miseblood bootstrap` or `miseblood bs` in a trusted project.
Inspect the file plan before deciding which operations to run.

```toml
[bootstrap.directories."~/example"]
mode = "0700"

[bootstrap.files."~/example/settings"]
content = "color=blue\n"
mode = "0600"
```

```sh
miseblood bootstrap plan --json --detailed-exitcode --unprivileged
miseblood bootstrap files status --json --missing
miseblood bootstrap files apply --dry-run
miseblood bootstrap --dry-run --only files
```

## Plans and state

The plan groups files and directories by phase and dependency order.
With `--detailed-exitcode`, exit 0 means the declared state matches,
2 means changes are needed and 1 means an error or unknown state.
`files status --missing` reports every resource and exits 1 if any
resource differs. Substitute `-J` for `--json` on either command.

File targets must be absolute paths or start with `~/`. Use exactly one
of `content` or `source`. A source may be relative to the declaring
configuration and must be trusted. `template = true` supports declarative
variables. Files default to mode `0644` and directories to `0755`.
Use `phase = "pre-packages"` for an early resource. The default phase is
`post-packages`. Plans also recognize `skip`, Linux `os` filters and
`state = "absent"`.

Plans contain modes, paths and origins. File contents stay out of the
report. Inspection always runs without elevated privileges. A link,
unsafe parent, unreadable file or unsupported file type yields unknown
state. No planned action invokes a package manager, shell, hook or sudo.
Unsupported bootstrap sections fail explicitly.

## Applying user files

After reviewing the dry run, `miseblood bootstrap files apply --yes` or
`miseblood bootstrap --only files --yes` creates missing files and directories
and updates drifted contents and permissions. Repeating a matching apply
leaves file identities and timestamps intact. The command requires the
explicit flag even if `MISE_YES` is set.

Targets must belong to the current user and be under their home or the
project that declared the resource. Generic file resources cannot overwrite
startup files, tool stores, configuration inputs or hidden home configuration
outside the project. No operation changes ownership or grants group or public
write access. Existing targets declared absent are reported for manual review.

The writer checks every target first, then publishes individual files
atomically in dependency order. It checks each preimage again under a
directory lock. A failure midway through a batch can leave earlier changes in
place. Keep a copy of any local edits you want to restore before applying.
