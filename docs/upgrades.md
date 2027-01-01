# Upgrade tools and recover previous versions

Run the preview in the project that owns the tool request. Use `--global`
to work with the separate miseblood user configuration. The global route
skips project discovery. Use `--no-global` or `--local` for project requests
only. Trust and policy checks still apply.

## Find updates

```sh
miseblood outdated --json
miseblood outdated --bump --json
miseblood outdated --installed --inactive --json
miseblood upgrade --bump --dry-run --json node
```

By default, a request for Node `24` stays on major version 24. With
`--bump`, a release such as `26.18.1` changes `24` to `26` and `24.15` to
`26.18`. Add `--pin` to `--bump` to write the exact version for a version
selector. A declaration with `bump = false` skips a general bump. Naming
the tool explicitly opts in.

- `--installed` searches only versions already on disk. `--inactive`
  includes unused installations. A version awaiting scheduled removal is
  skipped unless you request immediate pruning.
- Online checks use the public versions host for known registry names
  with supported core, Aqua, GitHub, npm, Cargo and PyPI backends. An
  unrecognized package name or custom URL is never used as a feed address.
  Aliases can share a lookup. `--jobs N` limits parallel feed requests
  to at most 16.
- In `[settings]`, `minimum_release_age = "7d"` and
  `minimum_release_age_excludes = ["node"]` apply release-age rules.
  For a single upgrade, use `--minimum-release-age 7d` or
  `--before 2026-12-01`. Newer releases require a later cutoff.

`outdated --json` returns a map keyed by tool name. It can include local
source paths. Check stderr for skipped requests. Use the upgrade preview
when automation needs each planned change separately, without source
paths. Its JSON contains `schema_version` (1), `unchecked_count` and
`tools`. Each row has `name`, `requested`, `current`, `latest`, `install`,
`write_request` and `prune_after`.

`upgrade --dry-run-code` exits 1 for a pending installation and 0 for
a configuration-only change or an empty plan. Errors also use nonzero
statuses. Validate the JSON and check `unchecked_count` before acting.
Only previews accept `upgrade --json`. Applying an incomplete plan fails.

## Apply and verify

```sh
miseblood upgrade --installed --bump --pin --no-prune node
miseblood current node
miseblood lock --check --json
```

This example switches to an installed version. Use the lock check in
projects with a lockfile. Omit `--installed` to allow downloads. Use
`--exclude TOOL` to leave a tool out of a wider upgrade. `up` is a short
form of `upgrade`.

The native writer targets an existing, trusted `mise.toml` in the working
directory or the explicit global `config.toml`. Run `miseblood -C DIR up`
from elsewhere. The writer rejects ambiguous multiple requests, hooks,
custom write targets, redirected sources, alternate profiles, linked
installations, and overlapping stores.

- Installed stable Node, Python, Go, Ruby, Bun, Deno and Zig releases
  can be selected. Verified native Aqua and GitHub archive installations
  can also be reused.
- New direct downloads cover supported Node, Python, Go, Bun and Deno
  builds. Reinstalling a missing Aqua or GitHub archive requires an
  existing reviewed lock entry for that release. Changing the backend or
  regenerating a package dependency graph requires separate handling.
- An existing lockfile is preserved. `MISE_LOCKFILE=1` or
  `[settings] lockfile = true` enables creation. With `MISE_LOCKED=1`
  the original request needs a matching pin. Lock updates check the
  artifact and refresh supported platform entries. Configure platforms
  with `MISE_LOCKFILE_PLATFORMS` or `settings.lockfile_platforms`.
  Unsupported entries and conflicting digests stop the change.

The writer snapshots the configuration and lock before network requests,
rechecks them after installation and commits the pair under a directory
lock with rollback on write failure. A failed upgrade can leave a verified
new installation for reuse. An unlocked range can select that version
even without a file edit. Check `current` after a failure.

## Keep or retire old versions

```sh
miseblood prune --dry-run --json
miseblood prune --scheduled --dry-run
miseblood prune --scheduled
miseblood prune --tools node
miseblood prune --configs --dry-run
```

By default, an upgrade queues eligible old installations for 24 hours.
There is no background job. `prune --scheduled` processes only due entries.
Plain `prune` and `prune --tools node` explicitly scan eligible unused
installations regardless of grace periods. Review `--dry-run` first.
`--dry-run-code` exits 1 if the preview has work. `prune --configs`
only forgets stored trust grants for confirmed missing directories.

Use `upgrade --no-prune` to opt out or `upgrade --prune` for immediate
local retirement after a safety check. For global upgrades, review
retirement separately. These settings change the defaults.

```toml
[settings.upgrade]
auto_prune = true
prune_after = "7d"

[settings.prune]
exclude = ["node"]
```

The corresponding environment variables are `MISE_UPGRADE_AUTO_PRUNE`,
`MISE_UPGRADE_PRUNE_AFTER` and `MISE_PRUNE_EXCLUDE`.

`unuse node@24` removes the matching local request and checks its
previously selected version. `unuse node` can retire all eligible unused
native versions of that tool. Use `unuse --no-prune node` to edit only the
request. Global edits require `unuse --global --no-prune node`.

Pruning checks active project and global selections, other approved
project roots, known scheduled owners, exclusions, and visible process
executables and working directories. It rechecks the identity of queued
installations. Review unapproved projects, nested projects and other
consumers yourself. They are outside this inventory. Linked installations,
unknown receipts, sidecars and unsupported layouts are kept.

An eligible installation moves intact to
`$MISEBLOOD_DATA_DIR/.miseblood-removed/<tool-folder>/<version>`.
Recovery never overwrites an existing copy. The move preserves the bytes
and does not reclaim disk space. To restore a version, stop processes
using the tool and move the saved directory back to the corresponding
vacant `installs/<tool-folder>/<version>` path. Restore any reviewed
configuration and lockfile changes together and verify `current`.

## Compatibility checks

The comparison target is Rust mise 2026.12.19 at
`0390ac454c75d81dcb838089254506834998da1c`. The isolated suites in
`integration/test_updates.py`, `integration/test_upgrade_apply.py` and
`integration/test_prune.py` cover comparison output, lock preservation,
interrupted changes and recovery. The structured upgrade and prune
previews and recoverable moves are miseblood extensions.
