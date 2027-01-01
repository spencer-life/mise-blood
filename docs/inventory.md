# Project inventory

## Export a software bill of materials

```sh
miseblood sbom --no-global > project.cdx.json
miseblood sbom --monorepo --no-global > workspace.cdx.json
```

These commands emit CycloneDX 1.6 JSON for configured tools. Check the
process status before sharing the file. A request that cannot be resolved
offline stays in the document without a version. Its properties include
`mise:resolved = false` and the command exits with status 1.

| Selection | Included tools |
| --- | --- |
| `miseblood sbom` | Current project, parent configurations, global tools and active environment selections |
| `--no-global` | Project configurations without system, user or environment selections |
| `--monorepo` | Root and configured children under a trusted `monorepo_root = true` project with explicit `[monorepo].config_roots` |
| `--json` or `-J` | Explicitly request the default JSON format |

The report keeps the `mise:` property names used by existing consumers.
The generator identifies itself as miseblood. A request can contribute
a registry or repository package URL, a source configuration and multiple
download references. A GitHub release tag comes from the lockfile or a
known core runtime naming convention. Version labels without a known
identity stay in the report even when no package URL can be assigned.

The command reads local configuration and installed version labels. It
uses every recorded platform for a selected release. It never starts a
project task or installer, fetches a release or verifies an artifact.
Hashes and provenance describe the [recorded lock](locks.md). The report
omits licenses, transitive libraries, inactive installations, task-only
tools and requests for another operating system.

Review a report before sharing it. The CLI removes URL logins, fragments
and unrecognized query parameters, and replaces home-directory prefixes
with `~`. The report still names packages, repositories, artifact paths and
configuration sources, which can identify a private project.

## Inspect native libraries

Enable the experimental package commands just for the current invocation.
The short form `pkg` and the long form `packages` select the same command.

```sh
MISE_EXPERIMENTAL=1 miseblood pkg ls
MISE_EXPERIMENTAL=1 miseblood pkg ls --task test --json
MISE_EXPERIMENTAL=1 miseblood pkg why zlib
```

The list combines project `[packages]` requirements with any overrides
from the selected task. Global packages apply when a project has no
package requirements. A global task uses its global declarations.
Unqualified names select Conda. Nix attributes use exact case.

For Linux x64 the report reads a matching `[native-packages]` group from
lockfile format 7 or 8. The complete set of requirements must match.
Stale groups and groups for another platform leave the request marked
`unlocked`. Use `why` to explain a direct requirement or a transitive
member of the selected group. The optional `--json` output includes the
source, group, requested and selected versions, lockfile and whether the
package is transitive.

These inspection commands never invoke Conda, Nix or a task. Adding,
removing, solving or installing native libraries is outside their scope.
