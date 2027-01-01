# miseblood

**miseblood is a standalone rewrite of [mise](https://github.com/jdx/mise) in
[Blood](https://github.com/anomalyco/blood).** It reads existing mise projects,
selects and installs tools, sets up shell environments and runs tasks. It is
designed for fast startup and low overhead on everyday commands.

Use `miseblood` on the same `mise.toml` and `mise.lock` files you already
have. The CLI has its own tool store, global configuration and shell hooks.
Native commands run without Rust mise. The compatibility target is [mise 2026.12.19](https://github.com/jdx/mise/tree/v2026.12.19). This is an
experimental Linux x86-64 port. See [coverage and limits](docs/port.md) before
using it in a project that depends on plugins, hooks or sandboxing.

[Build the CLI](#build) · [Try a project](#try-an-existing-mise-project) · [Supported commands](#what-you-can-do) · [Codex skill](#use-with-codex)

## Performance against regular mise

In a [benchmark build](https://github.com/spencer-life/mise-blood/commit/6515ac67b63bbcd78742be21e6f5d62afbc315c0)
from before the command rename, **miseblood 0.1.0 had a lower median
runtime than Rust mise 2026.12.19 in all 64 CLI cases**. For 63 cases the
95% speedup interval was entirely above 1×. Each row shows the median
elapsed time over 60 pairs of fresh processes. Speedup divides the two
unrounded medians.

| Operation | mise | miseblood | Speedup |
| --- | ---: | ---: | ---: |
| Start the CLI (`--version`) | 3.73 ms | 0.75 ms | 5.01× |
| List 1,106 registry entries offline | 7.59 ms | 1.54 ms | 4.93× |
| Find the active `node` executable | 5.59 ms | 1.04 ms | 5.36× |
| Prepare `env --json` | 6.10 ms | 1.13 ms | 5.40× |
| Read the project's `[tools]` table | 4.60 ms | 1.08 ms | 4.25× |
| Edit an environment value on first use | 7.18 ms | 3.61 ms | 1.99× (inconclusive) |
| Check four installed tools (`install --dry-run`) | 6.00 ms | 1.17 ms | 5.11× |
| Run a stand-in for Node via `exec` | 6.50 ms | 1.53 ms | 4.24× |
| List 500 tasks by name | 28.52 ms | 1.64 ms | 17.39× |
| Run a simple shell task | 11.75 ms | 2.05 ms | 5.72× |
| Run mise's eight-step benchmark chain | 63.34 ms | 7.95 ms | 7.97× |
| Check this repo with Ruff and Taplo | 33.13 ms | 18.47 ms | 1.79× |
| Process 20,000 JSON records as a task | 44.18 ms | 34.05 ms | 1.30× |
| Process the same records via `exec` | 37.09 ms | 32.17 ms | 1.15× |

- **Configuration writes were less consistent.** The first-use edit had a
  lower median, but its 95th percentile rose from 7.73 to 17.43 ms. Its
  95% speedup interval of 0.71–2.09× includes 1×. See the
  [storage checks](bench/results/README.md#configuration-writes).
- **Interactive use.** In [80 live Bash pairs](bench/results/linux-x86_64-wsl2/shell/summary.md),
  changing projects and refreshing the prompt fell from 6.36 to 2.56 ms.
  Staying in the same directory saved just 0.15 ms, from 1.715 to 1.563 ms.
- **Memory and CPU.** For `env --json`, median peak memory fell from
  22.23 to 4.79 MiB and median CPU time from 7.03 to 1.07 ms. The
  stripped executable is 3.53 MiB. The full mise release was 232.28 MiB,
  or 184.19 MiB [after stripping symbols](bench/results/linux-x86_64-wsl2/stripped/summary.md).
  The two CLIs have different feature sets.
- **Local installs.** Verifying and installing a cached 10 KiB test archive
  took 36.31 ms with mise and 4.93 ms with miseblood. Rust also created
  aliases and a shim. Blood read the archive directly and recorded its
  digest. This test excludes downloads.
- **Work done by other programs.** Python alone took about 31 ms for the
  JSON job. When a build or script takes most of the time, speeding up the
  CLI has a smaller effect on total runtime.

The tests check outputs and side effects in isolated projects. Some operations
differ in scope, including task validation and install bookkeeping. These
numbers compare two builds on these inputs. They cannot tell us how much
of the difference comes from the language.

[All 64 results and resource measurements](bench/results/linux-x86_64-wsl2/summary.md)
· [Raw samples, controls and reproduction steps](bench/results/README.md)
· [Run the benchmarks](#reproduce-the-comparison)

## Build

Use Linux x86-64-v3, including WSL2 on a compatible CPU, with Python 3.12+,
Git, curl and Clang 16+ available on PATH. The bootstrap script downloads
Blood 0.0.29, verifies the archive and fetches the locked packages. Build
tools and output stay in this checkout.

```sh
python3 scripts/blood_cli.py build
./build/miseblood --version
./build/miseblood --help
```

To use `miseblood` from other directories in this shell, run
`export PATH="$PWD/build:$PATH"`. This leaves `mise` in place.

For a standalone archive with a [quickstart](docs/binary.md), example project
and license notices, run the following from this checkout. The binary needs
a compatible Linux system with glibc. It runs without the compiler or Rust mise.

```sh
python3 scripts/blood_cli.py package
(cd build && sha256sum -c miseblood-0.1.0-linux-x86_64.tar.gz.sha256)
```

## Try an existing mise project

Review [the example](examples/hello/mise.toml), then run these commands from
the repository root. The subshell limits project discovery and trust to the
example and keeps its state under `build/hello`.

```sh
(
  export MISEBLOOD_CONFIG_DIR="$PWD/build/hello/config" MISEBLOOD_STATE_DIR="$PWD/build/hello/state"
  export MISEBLOOD_DATA_DIR="$PWD/build/hello/data" MISEBLOOD_CACHE_DIR="$PWD/build/hello/cache"
  export MISEBLOOD_CEILING_PATHS="$PWD/examples"
  export MISEBLOOD_TRUSTED_CONFIG_PATHS="$PWD/examples/hello"
  mb() { ./build/miseblood --local -C examples/hello "$@"; }
  mb config get env.GREETING
  mb env --json
  mb exec -- sh -c 'echo "$GREETING"'
  mb tasks --name-only
  mb run -q greet -- 'Blood CLI'
)
```

The last command runs the prerequisite first, printing `Ready` and then
`Hello, Blood CLI`. Only trust directories you have reviewed. Programs in
a project run with your account's permissions.

## Use with Codex

The [miseblood skill](skills/miseblood/SKILL.md) teaches Codex how to inspect
a project, review trust, plan tasks and check tool selections. The standalone
archive includes the same skill. Copy `skills/miseblood/` into `$CODEX_HOME/skills/`
(default `~/.codex/skills/`) and start a new session with `miseblood` on `PATH`.

```sh
miseblood capabilities run --json
miseblood status --json
miseblood trust --show --json
miseblood dirs --json
miseblood doctor --json
miseblood tasks --name-only
miseblood run --dry-run --json build
```

Omit `run` from the first command to see every supported command and alias.
Check `status` for skipped configuration files and `trust --show` for the
`trusted` boolean. The overview reads trusted declarations offline and lists
environment names without evaluating their values. Paths and task descriptions
can still be private.

Replace `build` with a task in a reviewed project. The preview shows the
dependencies and runtime checks. It omits commands, argument values and
environment values. The CLI can list [command effects and task plans](docs/port.md#automation)
without executing any project code. Ordinary task listings and environment
reports can contain private values.

## Use miseblood alongside mise

Run `miseblood dirs --json` to check where the CLI will read and write.
By default it uses `~/.config/miseblood`, `~/.local/share/miseblood`,
`~/.local/state/miseblood` and `~/.cache/miseblood`, respecting XDG settings.
It leaves the `mise` executable and its global configuration alone.

Project files are shared. For example, `miseblood run build` runs the existing
`build` task. A script that calls `mise` still calls that command, and changes
to `mise.toml` made with `miseblood use` are visible to both tools.
See [storage and overrides](docs/port.md#storage-and-overrides) before sharing
an existing tool installation. Use one prompt integration at a time.

## Try a tool install

This example downloads Node.js and verifies its signed checksum list.
It requires `/usr/bin/curl`, `/usr/bin/gpgv` and `/usr/bin/sha256sum`.
Run it from this checkout. The subshell keeps the sample install, cache and
state under `build/`, separate from your usual tools.

```sh
(
  mb="$PWD/build/miseblood"
  mkdir -p build/playground
  cd build/playground || exit
  export MISEBLOOD_DATA_DIR="$PWD/data" MISEBLOOD_CACHE_DIR="$PWD/cache"
  export MISEBLOOD_STATE_DIR="$PWD/state" MISEBLOOD_CONFIG_DIR="$PWD/config"
  export MISEBLOOD_CEILING_PATHS="$(dirname "$PWD")" MISEBLOOD_TRUSTED_CONFIG_PATHS="$PWD"
  "$mb" install node@26
  "$mb" exec node@26 -- node --version
)
```

## What you can do

| Workflow | Examples |
| --- | --- |
| Find tools and versions | `search jq`, `registry node`, `latest -i node`, `ls-remote node@26 --json` |
| Install a runtime | `install node@26`, `install go@1.26`, `install python@3.14.11`, `install bun@1.5.0`, `install deno@2.9.10` |
| Install from a lockfile | `install --locked --dry-run --json`, `install --locked`, `install --locked --archive FILE node` |
| Activate a shell | `activate bash`, `activate zsh`, `completion bash`, `deactivate` |
| Set up command shims | `reshim --dry-run`, `reshim`, `activate bash --shims` |
| Switch versions for this shell | `shell node@26`, `sh --unset node` in an activated Bash or Zsh session |
| Preview updates | `outdated --json`, `outdated --installed`, `upgrade --dry-run` |
| Select installed tools | `current`, `ls --current --json`, `tool node --json`, `which python`, `bin-paths` |
| Update a project | `use node@26`, `use --pin node@26`, `unuse --no-prune node`, `config set env.MODE dev` |
| Set a [user default](docs/port.md#user-defaults) | `use -g --dry-run --pin node@26`, `use -g --pin node@26`, `unuse -g --no-prune node` |
| [Retire one release](docs/port.md#retiring-an-installation) | `uninstall --dry-run node@26.15.1`, `uninstall node@26.15.1` |
| Review project trust | `trust --show --json`, `trust DIR`, `untrust DIR` |
| Inspect commands and dependencies | `capabilities --json`, `run --dry-run --json build` |
| Diagnose a project | `status --json`, `dirs --json`, `doctor`, `doctor --json` |
| Edit [local settings](docs/settings.md) | `settings get jobs`, `settings set --local pin true`, `settings unset --local pin` |
| Inspect configuration | `config ls --json`, `vars --json`, `settings ls --local --json`, `fmt --check` |
| Run in a project environment | `-E test env --dotenv`, `exec -- python -V`, `exec node@26 -- node -v` |
| Inspect and run tasks | `tasks deps build --dot`, `tasks info build --json`, `run -j 4 --timings build` |

Use `miseblood` as the command name in front of each example. The
[tool registry](docs/tool-discovery.md) lists 1,106 Linux entries, including
aliases, without a network request. A listing identifies a tool and its
known backends. The installer supports a smaller set of release formats.

miseblood keeps its own trust approvals and stores
[task timings and exit status](docs/port.md#tasks) without saving command
arguments. You can inspect the registry offline and test a locked release
from a local archive with `--archive`.

Global selections require an installed tool and explicit approval of
miseblood's own configuration directory. `uninstall` moves the exact release
to a recovery directory and prints its path. It leaves project files alone
and keeps the release on disk.

For a project you have reviewed, `miseblood trust DIR` saves approval for
that directory and its descendants, including future changes. See
[how to limit or revoke trust](docs/port.md#trust-and-delegation).

The CLI leaves shell startup files and your existing `mise` command alone. See the
[shell instructions](docs/port.md#interactive-shells) before evaluating
shell output. Preview a selection with `use -n node@26`.
See [installation](docs/port.md#installing-releases) for supported releases
and verification requirements.

For operations outside the [supported set](docs/port.md), use upstream mise
directly. Blood never retries failed work through Rust.

## Reproduce the comparison

The [benchmark suite](bench/README.md) measures startup, version selection,
project environments, configuration and task execution. It includes a
500-task project, the upstream mise fixture, a 20,000-record workload and
this repository's real Ruff and Taplo checks. Each pair starts two fresh
processes and alternates which one goes first. The harness verifies outputs
and side effects outside the timer.

To reproduce the comparison you also need Rust mise 2026.12.19 and GNU time.
Review [the project tasks](mise.toml) before running them.

```sh
python3 scripts/mise_project.py run setup
python3 scripts/mise_project.py run benchmark
```

Results go to a timestamped directory under `build/`. See the [measured
builds and reproduction commands](bench/results/README.md) to repeat the
shell timings, separate controls or individual workloads.

## Development

The project wrapper uses regular mise by default. Put `--blood` first to
select the local build. Each runner has a separate tool store. After
building, install the project tools once for miseblood. The full test suite
also requires regular mise to check compatibility.

```sh
python3 scripts/mise_project.py --blood install --locked
python3 scripts/mise_project.py --blood run setup
python3 scripts/mise_project.py --blood tasks --name-only
python3 scripts/mise_project.py --blood run --timings format:check ::: lint
python3 scripts/mise_project.py --blood run ci
python3 scripts/mise_project.py run security
```

| Task | When to run it |
| --- | --- |
| `format:check` and `lint` | Check formatting, source, Markdown and project configuration without editing files. |
| `blood:build` and `blood:package` | Compile the release executable or create its Linux archive. |
| `ci` | Run the repository checks, Blood tests, integration tests and benchmark correctness checks. |
| `benchmark` | Build the CLI and time the two implementations on comparable inputs. |

The [task definitions](mise.toml) still call external tools. For example,
`format:check` invokes Ruff and Taplo. An explicit `mise` in a task still
means regular mise. Setup, reference validation and benchmarks use it.

[Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Development setup](docs/environments.md)
