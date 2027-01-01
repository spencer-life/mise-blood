# Tool discovery

Registry and search commands read data compiled into the Linux x64 binary.
They work without a Rust installation, the network or a plugin process.

| Command | Result |
| --- | --- |
| `registry gh --json` | The GitHub CLI backends, binary names, aliases and description |
| `registry --backend core --hide-aliased` | Primary names with a built-in backend |
| `search jq` | Ranked local matches and project links |
| `search --match-type equal mise` | An exact match, falling back to the bundled Aqua catalog |
| `backends ls` | Backend identifiers known to the compatibility target |
| `latest --installed node@24` | The newest matching local Node 24 version, regardless of the active pin |

The snapshot contains 1,053 tools and 54 aliases. One tool lacks a Linux x64
backend, so the default registry lists 1,106 entries. A backend identifier
describes the source recorded by mise. It does not guarantee that this port
can install a tool from that source.

Search supports fuzzy, equal and contains matches. `--all` searches both
bundled catalogs. Equally ranked Aqua results follow the vendored YAML order
and can differ from the order in Rust's generated map. Interactive menus,
plugin catalogs, live package searches and security feature enumeration are
outside this command set. Discovery accepts ordinary backend identifiers in
`MISE_BACKENDS_*` and reviewed `[tool_alias]` tables. It refuses credentials
and URL-shaped overrides.

## Installed tools and project scope

Use `ls --current --json` for active versions. `ls --global` and
`ls --no-global` filter by source after resolving overrides. `ls --project`
looks at the nearest project directory and ignores environment version
overrides. `which --tool node node` resolves a command from a specific tool.
For several explicit versions, `bin-paths` keeps argument order where the
Rust implementation can vary between invocations.

`tool node --json` includes available backend metadata, installed and active
versions, requested versions, configuration source and supported tool options.
`--url`, `--description` and `--tool-options` select individual fields.
Options from the bundled registry are inert strings. Credential-bearing
backend identifiers and unsupported options are refused. Security capability
fields describe the pinned upstream backend. They do not attest to an installed
file or imply native support for that installation method.

## Version metadata

`latest node@26` queries the public versions host and selects a stable
semantic version matching the requested prefix. `ls-remote node@26 --json`
lists version metadata. The listing also accepts `list-remote` and `list-all`.
The supported feeds are the bundled Node, Go, Python, Bun, Deno, Zig, Aqua and GitHub
shorthands where the host publishes a compatible list. A missing feed or
unsupported source fails without fetching from a second provider.

Metadata comes from [mise-versions](https://mise-versions.jdx.dev) over HTTPS
using `/usr/bin/curl` with certificate verification, redirects disabled, no
inherited credentials, no curl configuration, fixed timeouts and a 2 MiB
limit. A version label is never proof of an artifact's identity or contents.
The 24-hour default release age can be changed with `--minimum-release-age`,
`--before`, the corresponding setting or a tool option. Supported forms
include UTC dates, RFC 3339 timestamps and integer durations in seconds,
minutes, hours, days or weeks.

`MISE_OFFLINE=1`, `[settings] offline = true` or the native `--offline`
flag suppresses requests. Offline remote listings return an empty result.
The port does not read or write Rust's remote cache. Use `latest -i` for
local installations. Unsupported source overrides, mirror exclusions and
`use_versions_host = false` prevent a public lookup.

## Checking for updates

`outdated` and `outdated --json` compare configured tools to available
versions. `--bump` can show updates outside the requested range. Pass
`--installed` to compare against versions already in the tool store without
a remote lookup. `--offline` suppresses downloads. Incomplete checks produce
a warning on standard error. An empty result with warnings does not establish
that every tool is current.

`upgrade --dry-run` previews matching installations, pin changes and
pruning. `--dry-run-code` signals a proposed update with exit code 1.
`--no-prune` removes pruning from the preview. Upgrades are preview-only.
[Uninstall](port.md#retiring-an-installation) can move one exact native
release into a recovery directory. Unsupported plugin and advisory checks and
external installations require upstream mise.

## Snapshot provenance

The generator uses the [mise v2026.12.19 registry](https://github.com/jdx/mise/tree/0390ac454c75d81dcb838089254506834998da1c/registry)
and the [Aqua snapshot it vendors](https://github.com/aquaproj/aqua-registry/tree/cd8b6184d0a89292629a85988546f46d30945259).
Their MIT notices are in [LICENSE](../LICENSE) and
[licenses/aqua-registry-LICENSE](../licenses/aqua-registry-LICENSE).

To verify the committed snapshot from a local checkout of the exact revision,
run `python3 scripts/registry_snapshot.py --check /path/to/mise` from this
repository. Regeneration uses Python 3.11 or later with PyYAML 6.0.1 and
checks the source and license digests before parsing. Omit `--check` to
regenerate. Neither regeneration nor compilation runs a Rust executable.
