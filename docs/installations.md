# Standalone and identity installations

Run these examples from a trusted project. For tools shared by your projects,
`miseblood install` uses the separate miseblood data directory. The normal
layout keeps one directory per tool and version. Two other workflows cover
standalone runtimes and multiple builds of a version.

## Install into a directory

Use `install-into` for a runtime that you will invoke by path, such as the
Node installation for a build job.

```sh
miseblood install-into --dry-run --json node@24 ./runtimes/node
miseblood install-into node@24 ./runtimes/node
./runtimes/node/bin/node --version
```

A local archive works offline when the project lock binds the request,
backend, Linux x64 release URL and SHA-256 checksum. In this example the lock
must cover the request `node@24`.

```sh
miseblood --offline install-into --locked --archive ./node.tar.gz node@24 ./runtime
```

The preview checks the request and destination without fetching or unpacking
the archive. Its JSON follows the installation plan format. The standalone
destination needs its own installation even if that version exists in the
managed store.

On apply, miseblood stages the entire release beside the destination,
checks the digest, extracts supported files and inspects the executable
format before publishing. Choose a new or empty user-owned directory.
Symlinks, shared writable paths and overlap with managed stores are refused.
Even `--yes` leaves populated directories intact. Only one writer can publish
to a destination. No standalone receipt is registered, and `miseblood ls`
does not track the result.

Direct releases include supported Node, Go, Bun, Deno and Python builds.
Approved single-release lock entries can also supply supported Aqua and
GitHub archives. Package graphs and plugin builds are outside this workflow.

## Keep variants of the same version

The experimental identity layout gives each installation a directory named
after the tool and a short digest. Different locked artifacts for the same
tool and version can coexist. Start with a disposable project and a private
miseblood store. Keep the default layout if you still need automatic
upgrades or pruning on that store.

```toml
[settings]
experimental = true
install_layout = "identity"

[tools]
node = "24"
```

You can also set `MISE_EXPERIMENTAL=1` and `MISE_INSTALL_LAYOUT=identity`.
A command run with these settings uses the same installation catalog across
projects. Keep the setting consistent for projects sharing that catalog.

```sh
miseblood install --locked --dry-run --json
miseblood --offline install --locked --archive ./node.tar.gz node@24
miseblood installs ls node --json
miseblood where node
```

Use `install node@24` for a supported direct download in an unlocked
project. `installs` and `installs list` are alternative forms of `installs ls`.
Each row reports its `name`, directory, backend, version, platform, options,
checksum and selection status. A `resolved` identity includes the pinned
artifact. A `fallback` identity represents the request. The digest
distinguishes identities. Archive verification uses SHA-256 separately.

To change the default, pass the exact `name` or `dir` from the listing to
`miseblood installs select INSTALLATION`. This changes the version link and
the selection for every unlocked project making the same request. With
multiple matching copies and no selection, choose one explicitly. A project
with a matching lock checksum continues to use its pinned artifact. Verify
the result with `miseblood where node` and `miseblood current node` in each
affected project.

`miseblood ls node --installed --json` shows the physical variants and marks
the active one. `ls --current` narrows the output to active requests. Use
`where node` to inspect the project's selection. An explicit selector such
as `where node@24.15.1` asks about that request separately. A lock bound to
`node@24` can select a different artifact. Strict runtime requests still
require matching lock entries when `MISE_LOCKED=1`.

The native writer uses the default private Linux x64 store. It activates
supported stable native archive installations with matching receipts.
Other receipts can appear in the inventory without being eligible for
selection. Custom install stores, shared roots, variable backend options
and graph-managed variants require separate handling.

## Move existing native releases

Back up the complete private installation store and the relevant
configuration and lockfiles before migrating. Stop processes using the
tool. Review the paths in the dry run.

```sh
miseblood installs migrate --dry-run node
miseblood installs migrate node
miseblood installs ls node --json
miseblood where node
```

An exact selector such as `node@24.15.1` limits migration to one release.
With no selector the command scans all eligible native installations.
On Linux, each supported directory changes places atomically with its
version link. The original path still resolves to the same files. This
works offline and preserves local additions. Migration requires a filesystem
that supports atomic exchange.

Only recognized, relocatable native Node, Go, Bun, Deno and supported
standalone Aqua or GitHub releases are eligible. Unknown receipts, links,
busy versions, Python installations and dependency graphs stay in place.
Each version commits separately. If a later version fails, inspect
`installs ls` and rerun the preview before retrying. To revert migration,
stop consumers and restore the complete saved store and previous layout
settings together. Changing the setting alone leaves the new directory
structure and links in place.

## Verification

The reference is Rust mise 2026.12.19 at
`0390ac454c75d81dcb838089254506834998da1c`.
`integration/test_install_into.py` checks isolated publication, archive
validation, concurrent writers and refusal cases.
`integration/test_installs.py` compares inventory and migration previews
against the reference, exercises lock precedence between variants and
verifies that the original path survives migration.
