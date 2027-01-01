# Lockfiles

A project lock pins a tool request to one release and records how to verify
each platform download. Review the project and approve its directory before
using its configuration. Run these commands from the project root.

```sh
miseblood lock --dry-run --platform linux-x64
miseblood lock --platform linux-x64
miseblood lock --check --platform linux-x64 --json
miseblood install --locked --dry-run
```

The first command previews the lock, the second writes it, and the last two
report readiness without installing anything. Review the diff before you
commit a lockfile. Run `miseblood install --locked` to install the selected
project tools. Locking also reads tool requests from tasks without running
their commands.

## Select releases

| Command | Effect |
| --- | --- |
| `miseblood lock` | Fill missing release metadata and preserve existing version bindings. |
| `miseblood lock python node` | Limit the operation to these configured tools. |
| `miseblood lock python@3.14.11` | Select that release. A scalar request of `"3.14"` stays unchanged. A request of `"3.13"` advances to `"3.14"`. |
| `miseblood lock --bump --dry-run --json` | Resolve floating requests such as `"26"` and `"latest"` again. Exact requests keep their versions. |
| `miseblood lock --minimum-release-age 7d` | Filter newly resolved floating releases by publication date. An ISO date or the `--before` alias also works. |
| `miseblood lock --upgrade` | Add request bindings to older locks and upgrade them to format 5. |
| `miseblood lock --local` | Select the local override lock, such as `mise.local.lock`. |
| `miseblood lock --global` | Select the separately approved user configuration. Writes require a dedicated miseblood directory with one `config.toml`. |

A preview can consult public release feeds and signed manifests. Use
`--offline` to prohibit network access. Existing complete locks and exact
releases in the bundled catalogs can be used offline. A fresh prefix or
`latest` request requires a release feed. If the latest matching version
has no reviewed archive, locking stops without substituting another release.

`lock --json` and `lock --dry-run --json` return an array with `name`,
`backend`, `lockfile`, `old_versions` and `new_versions` for each version
change. An empty array means the versions stayed the same. Metadata,
platforms and format revisions can still change. Use a human-readable
preview to see new platforms, version changes and missing fields that
would be filled. It shows field names without printing the download URLs.

## Inspect a lock

`miseblood lock --check` reads only local files. It returns a nonzero status
when a requested binding or platform is missing, the recorded download
information is incomplete, or a required dependency graph fails validation.
With `--json`, each row has `lockfile`, `tool`, `version`, `platform`,
`provenance` and `problems`. A missing file or unresolved request produces
a row with a null platform. Check both the process status and the problems
array. Invalid configuration or trust failures can stop the operation
before it produces a report.

`miseblood lock --sidecars --json` lists referenced dependency graph
directories and whether the expected files exist. It does not fetch tools
or dependencies. For a uv graph, `--check` verifies the declared SHA-256
against the local `uv.lock` and checks the package name and version.
From lockfile format 2 on, an npm entry requires its Aube graph and a
pipx or PyPI entry requires its uv graph.

Inspection describes the provenance in a trusted lock. It does not fetch
artifacts, reverify attestations, run hooks or prove that a particular
installer knows how to unpack every listed backend.

## Platforms and release sources

Use `-p linux-x64,macos-arm64` or repeat `-p` to select targets. Without
`-p`, the configured `lockfile_platforms` setting and host take priority,
followed by platforms already recorded. Fresh locks use common Linux,
macOS and Windows targets. Bun also needs baseline CPU and musl variants.
Other tools can share those keys where the publisher provides a suitable
build. Native installation currently targets Linux x64.

- Node.js uses a signed checksum list and the pinned active release keyring.
  Go uses the official release service's version, target, filename and digest.
- Bun and Deno use publisher checksum files. For Deno's Windows archives
  the verifier checks the algorithm, digest and precise archive path.
  Node.js and Deno have no reviewed musl source here. An explicit request
  for a missing build fails.
- CPython includes five reviewed releases across eight targets. The
  [Python verifier](../scripts/verify_python_builds.py) checks the Linux
  archives and the other 35 signed subjects against the publisher's assets.
- New Aqua and GitHub entries use the
  [reviewed catalog](../native/tools/github_catalog.blood) of 14 releases
  for Ruff, uv, Just, Gitleaks, golangci-lint, jactionlint, gh-issue-sync,
  actionlint, rumdl, Taplo and zizmor. The catalog records 93 platform
  entries. Tools with a required signing workflow retain their verified
  `github-attestations` provenance. The catalog is a bounded snapshot.
  A trusted existing lock can cover additional compatible release archives.
- An explicit Go module or Cargo crate with an exact stable version, such
  as `"go:github.com/cli/cli/v2" = "2.108.0"` or `"cargo:bat" = "0.26.1"`,
  can be pinned offline. These records contain a version and its request
  bindings. They include no archive digest. Installing a source package
  still requires an independent checksum. The `go` runtime has its own
  verified archive support.
- Rustup supports a three-part Rust version, `stable`, `beta` and dated
  beta or nightly channels. A channel such as `stable` tracks the local
  toolchain with that name. Pin the compiler version itself when builds
  must use the same release. Locking never installs a Rustup toolchain.

For a maintainer review, place vendor files under
`DIRECTORY/OWNER/REPOSITORY/TAG/`. Include each Linux x64 archive,
the Just and Gitleaks checksum lists, and the six Taplo archives whose
older release API omits digests. Run
`python3 -m scripts.verify_github_locks DIRECTORY` from the repository root.
The [verifier](../scripts/verify_github_locks.py) uses GitHub CLI to check
public asset identities, publisher digests and expected signing workflows.
It never executes the downloaded programs. The runtime reads the reviewed
records directly and needs no GitHub login.

## Safe edits and limits

The editor checks directory and file identities, checks the inputs again
under the directory lock, stages each change and publishes each file with
an atomic rename. A coordinated request and lock edit stages the previous
configuration for rollback if publishing the lock fails. Two renames do
not form a crash-atomic transaction. Review both files if interrupted.

A write requires one configuration file per changed lock and one changed
lock per invocation. Use `--local` or a tool selector to isolate changes.
An out-of-range version override can rewrite one unambiguous scalar tool
request. Multi-version arrays, task-only requests and other declarations
must already allow the chosen release. A version change must refresh every
previously locked platform and preserve the verification requirements.
Conflicting checksums, unsupported metadata changes, links and concurrent
edits stop publication.

The installer compares SHA-256 against a newly downloaded archive or a
private copy of an archive supplied with `--archive`. This also applies to
`checksum_source = "mise-versions"`. A recorded size must match. Policies
requiring new provenance or installation-tree verification fail closed
when the verifier is unavailable.
