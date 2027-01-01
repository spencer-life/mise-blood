# Locked package tools

## Python console applications

A trusted `mise.lock` can select a `pipx:` tool and a core Python interpreter.
Miseblood reads the adjacent `uv.lock` directly. It can download the frozen
wheels over HTTPS or install from a directory of local copies. Neither mode
runs a package manager, a build script or the selected interpreter during
wheel installation.

With a matching, installed Python and a reviewed lock, run these commands
for the repository's Pyflakes tool.

```sh
miseblood install --locked --dry-run --json pipx:pyflakes
miseblood install --locked pipx:pyflakes
miseblood exec -- pyflakes --version
```

For an offline install, pass `--archive` the wheel file for a standalone
application or a directory containing every wheel under its original
filename. One such directory supplies one application and all of its
dependencies. The local Python interpreter must already be available.

```sh
miseblood --offline install --locked --archive ./wheels pipx:pyflakes
```

The installer checks the lock digest and each wheel's SHA-256 and size.
The root package must match the requested application and exact version.
Each dependency must resolve to one reachable package. Duplicate entries,
unrelated packages, missing requirements and cycles fail before publication.
The installer compares each wheel's declared requirements and supported
Python version with the lock. It extracts the files to a private staging
directory and publishes the complete application atomically.

### Supported wheel graphs

- The sidecar must use uv lock format 1 revision 5 and a simple minimum
  Python version, such as `>=3.11`.
- A graph may contain up to 64 distributions. Each needs a single universal
  pure-Python wheel from PyPI. The application needs a stable three-part
  release, one console command matching the distribution and an importable
  module under the normalized distribution name.
- Direct and transitive requirements can use numeric versions and
  comma-separated `==`, `!=`, `>=`, `<=`, `>` or `<` comparisons.
  Conditional markers, extras, alternative indexes, source builds, compiled
  extensions and postinstall hooks are unsupported.
- Each wheel is limited to 32 MiB compressed and 64 MiB expanded. The graph
  is limited to 256 MiB compressed and 512 MiB expanded.

The generated launcher invokes the pinned interpreter in isolated mode
with site and bytecode writes disabled. The CLI checks the launcher, driver,
interpreter, sidecar and installed package metadata on selection. These
checks do not authenticate every installed file. Reinstall after relocating
the store because its path is part of the launcher's identity.
