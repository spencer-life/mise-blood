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

## Inspecting a complete local run

```sh
miseblood bootstrap status --json --missing
miseblood bootstrap --dry-run
miseblood bootstrap --dry-run --only files,mise-shell-activate
miseblood bootstrap status --last-applied --json
```

`status` combines file state, shell activation and requested tool versions.
`--missing` exits 1 if any selection needs attention. The preview lists
planned file and activation edits, missing tools and the presence of a
`bootstrap` task without running project code. Use `--only` or `--skip`
with comma-separated parts to narrow a run.

Apply with `--yes` after review. If the selected parts include a missing
tool, install it separately before applying. If a `bootstrap` task exists,
use `--skip task` and review the task before invoking `miseblood run bootstrap`.
These checks happen before file changes. Unsupported parts stop the run.

A successful top-level apply records the time, user, selected environments,
scope, configuration fingerprint and per-kind file counts. It keeps this
record under the private state root at `miseblood/bootstrap/last-applied.json`.
The fingerprint uses SHA-256 with an explicit `sha256:` prefix. Only the
local private record is consulted. `status --last-applied` also works when
a project has become unreadable or invalid. Inspection commands and
dry runs never update the record.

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

## Managed shell activation

```toml
[bootstrap.mise_shell_activate]
bash = true
zsh = true
fish = "auto"
```

```sh
miseblood bootstrap mise-shell-activate status --json
miseblood bootstrap mise-shell-activate apply --dry-run
```

The shorter `bootstrap shell` form accepts the same commands. Bash and Zsh
select static shims in the login profile and prompt activation in the
interactive startup file. You can choose individual targets with `bashrc`,
`bash_profile`, `zshrc`, `zprofile` and `zshenv`. Set a target to `false` to
skip it or choose `"activate"` or `"shims"` explicitly. Fish supports
`"auto"`, which activates the prompt in interactive sessions and uses
shims in other sessions.

The preview lists the startup files that would change. Applying with
`miseblood bootstrap shell apply --yes` writes one marked block per
selected file, preserving permissions and unrelated text. It refuses
existing activation outside the block, ambiguous markers, links and a
new `.bash_profile` that would hide `.profile` or `.bash_login`. Ensure
`miseblood` is already on your login shell's PATH before applying.

To undo with the same configuration selected, review
`miseblood bootstrap shell remove --dry-run`, then use
`miseblood bootstrap shell remove --yes`. This miseblood extension
only removes matching blocks. If the block created a new file and the
file still contains just that block, removal restores its absence. If
someone changed text in the block, review the changes before applying
again or editing the startup file yourself.

## Linux systemd user units

```sh
miseblood bootstrap linux systemd-units status --json --missing
miseblood bootstrap linux systemd-units apply --dry-run
```

`bootstrap systemd` and `bootstrap linux systemd` are short forms.
For `[bootstrap.linux.systemd.units]`, the preview distinguishes service
and timer declarations and checks whether a user manager appears to be
available. A missing manager, common in WSL sessions, reports skipped
units. With a manager, missing files report `missing` or `absent` according
to the requested state. A missing required unit makes `--missing` exit 1.

The unit namespace is `dev.miseblood.` under `~/.config/systemd/user`.
Existing unit files need a live manager to verify runtime state. This
offline inspection reports `unknown` for them, or `present` when marked
for removal, and exits 1 with `--missing`. It never runs `systemctl`,
starts a service or writes a unit. Existing unit replacement, restart
gates and apply are unsupported. Select `--skip linux-systemd-units`
to omit the section when applying unrelated parts.
