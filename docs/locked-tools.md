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

## Cargo applications

A source build can execute arbitrary Rust build scripts and procedural
macros. Review the crate and its dependencies first. Miseblood compiles a
crate only when you name one `install --locked cargo:NAME` target. A bare
install or a dry run never starts Cargo.

Select a stable Linux x64 Rustup toolchain and a crate in the trusted
project. Lock both tools in `mise.lock` using the `core:rust` and
`cargo:NAME` backends. The compiler and Cargo must already exist in that
Rustup toolchain. A numbered Rust release fixes the compiler version. The
`stable` channel selects the current local stable toolchain.

```sh
miseblood install --locked --dry-run --json cargo:NAME
miseblood install --locked cargo:NAME
```

A plain version lock obtains the matching release checksum from the
crates.io sparse index and rejects yanked releases. To pin the application
archive itself, include its official
`https://static.crates.io/crates/NAME/NAME-VERSION.crate` URL and
`sha256:HEX` checksum in the tool's `platforms.linux-x64` lock entry.
Local archives require this stronger pin. Pass one `.crate` file for a
standalone program or a directory containing all required `.crate` files
under their original names for a package with dependencies.

```sh
miseblood --offline install --locked --archive ./crates cargo:NAME
```

The installer verifies each archive before unpacking it. The application's
`Cargo.lock` must use format 3 or 4 and list only crates.io dependencies
with SHA-256 checksums. Cargo builds the declared binary targets with
`--frozen` and a private directory of verified sources. It receives a fresh
home and no inherited registry credentials. The build runs as your account.
Cargo's offline mode does not sandbox third-party build scripts or restrict
their access to the network and filesystem.

The supported subset includes stable three-part application versions,
up to 256 dependencies and up to 64 binaries without required features.
Archives are limited to 16 MiB each and 256 MiB in total, with a 1 GiB
expanded limit across the build. Alternative registries, Git dependencies,
project Cargo overrides and binary installers are unsupported. A successful
build publishes the binaries and the source digest in one installation
slot. The digest authenticates the source archive only.

To exercise a real compiler against the bundled, offline two-crate test
fixture after building the CLI, run this from the repository root.

```sh
MISEBLOOD_TEST_RUSTUP_HOME="$HOME/.rustup" python3 -B -m unittest integration.test_cargo
```
