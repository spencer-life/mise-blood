# Compare local mise binaries

See the [measured Linux results](results/README.md) for the comparison of
mise 2026.12.19 with miseblood 0.1.0, including raw timings, machine details
and controls.

Run from the repository root on Linux or WSL with Python 3.11 or newer. Build the Blood executable in release mode first. Pass absolute paths to both binaries and a new results directory. The runner uses the Python standard library, ordinary Unix utilities and, if available, GNU time.

```sh
before="$(python3 -c 'import shutil; print(shutil.which("mise"))')"
after="$PWD/build/miseblood"
/usr/bin/python3 bench/compare.py --list
/usr/bin/python3 bench/compare.py --before "$before" --after "$after" --check-only
/usr/bin/python3 bench/compare.py --before "$before" --after "$after" \
  --repository --local-install --runs 60 --warmup 8 --rss-runs 5 --out build/bench-results
```

Use `--case hello --case cold-hello` to select individual workloads. Omit `--rss-runs` to detect GNU time automatically, or set it to zero to skip memory sampling. For a control run, pass the same executable to both arguments and use another results directory. Run the harness tests with `/usr/bin/python3 -m unittest discover -s bench`.

For the repository case, first run `python3 scripts/mise_project.py run setup`.
Omit `--repository` for the portable suite. The default comparison leaves
task history at each binary's default. After every task run, including
warmups and memory samples, the harness checks the expected project,
task names and outcomes in that client's history store. It rejects missing
or stale records even when you select a single case.
Blood records timing and status in a separate
directory, omitting command arguments. To measure the effect of history, use
`--without-history` in a separate run. This sets `MISE_TASK_HISTORY=0` for
both sides, including new cold projects, and rejects history writes to
either store in execution fixtures.

[Compare Bash hook generation and live prompt refreshes](shell.md) for
same-project and cross-project sessions. The [optional bbench cross-check](bbench.md)
uses a separate direct-execution timer on eight byte-identical workloads.

## Check command coverage

Run `python3 bench/parity.py --before /path/to/mise --after build/miseblood`.
Use `--mode discovery` for advertised names alone, or `--mode full` after
project setup to include this repository's real formatting check. The default
runs the offline synthetic checks, including a local archive install. Add
`--json` for executable digests, missing names and failed case identifiers.

The discovery report reads the reference CLI's `usage` export, skips hidden
command trees, includes built-in help and checks alias targets. It compares
public top-level names with `capabilities --json` and asks the candidate's
completion engine for subcommands and command-specific long options. A
missing completion can still work at runtime. An advertised name can have
unimplemented flags or effects.

The behavior report exercises each client separately with the same independent
checks for output, status and file changes as the timing suite. It excludes the
direct Python control. A failed behavior check sets a nonzero exit status.
Missing names remain visible even when every tested behavior passes.

## First use and reused projects

Every sample launches a new process. Each workload gets a separate project, cache, state directory and home on each side. In particular, running a task cannot populate the history shown by the separate task listing or info benchmarks. Ordinary cases reuse the same project and CLI directories on each side after preflight and warmup.

Five `cold-` cases repeat listing 500 tasks, a shell task, a pinned environment, an install dry run and a CI task graph. Two more measure configuration changes only on first use. Each first-use invocation gets a new project and home, empty CLI cache and state, and its own copy of any required mock installations. This applies even to preflight, warmups and separate memory runs. Fixture construction and cleanup happen outside the timer.

First use measures CLI initialization with warm operating system caches. The runner never flushes the page cache, restarts the machine, downloads packages or uses a real tool store for portable cases. Compare the two binaries within each row. Reused and first-use rows are measured at different times, so their difference can include scheduling and load changes.

## What counts as a match

Each side receives a separate temporary copy of the same inputs. The runner constructs the entire child environment, including isolated home, config, data, state, system, cache and temporary directories. It trusts only the generated project, restricts config discovery to the fixture, sets `MISE_OFFLINE=1` and `MISE_AUTO_INSTALL=0`, and supplies `PATH=/usr/bin:/bin`. The portable cases use system utilities and Python. No user task, managed credential or managed runtime is needed.

Child processes use a fixed `022` file creation mask. Each CLI gets private
state and data directories so a caller's mask cannot disable recording or
change archive permissions. The harness recognizes release formats for
Rust mise and miseblood. Every timed version check must reproduce the same
version line. Failure messages omit captured command output and paths.

Both binaries must satisfy independent assertions in [workloads.py](workloads.py) before any timings are reported. `--check-only` performs this preflight, identifies the failing case and side, and exits nonzero on mismatch. It writes no results. Timed, warmup and memory samples are all checked again outside the timer. A mismatch, timeout or changed executable stops the comparison. The runner refuses to overwrite existing results.

- Task lists must contain every expected name in order. Task JSON checks names, file paths, descriptions, aliases, dependencies, commands, sources and outputs. Graph checks compare directed edges independent of node numbering.
- Task validation requires a successful exit and the exact task count for valid graphs of 12 and 500 tasks. A separate untimed negative control requires exit status 1 and identification of a missing dependency. These checks cover the selected graphs. Upstream validation can perform additional checks beyond those implemented in Blood.
- The diamond must run its shared dependency once, both middle tasks, then the final task. The parallel case requires both workers to start before either finishes. Each sleeps for 30 ms and records events in a shared file.
- A dry run must print both commands in dependency order without creating their marker. A conditional task must execute its `skip_if` probe exactly once, omit the body and allow its dependent to finish.
- The freshness check first rebuilds a stale output and forces a rebuild. Timed calls must leave the fresh file untouched. Other executions check exact output, including quoted arguments, environment values and the sum of 20,000 JSON records.
- The `status --json` comparison checks the CLI version, working directory, trusted source, pinned local Node selection, two visible tasks, environment names and lockfile. Hidden tasks and environment values must be absent. A task or tool that runs leaves a marker and invalidates the sample.
- `status-100` and `pinned-ls-100` use 100 synthetic tools split equally across GitHub, Aqua, Cargo and npm. Each has a locked selection and a newer installed version. The harness checks every JSON field, compares the inventory by tool name, and verifies that project and installation files are unchanged. The tools are local stand-ins. This measures inspection only.
- `shim-node` times launching a stand-in through the actual `node` shim created by each CLI. An untimed preflight switches from version 26 to 24 and back without recreating the shim. Each sample verifies the selected release, a project variable, space-containing and empty arguments, and the launcher identity. The Rust launcher is a symlink and the Blood launcher is an interpreter script. The timing excludes `reshim` and shell startup.
- The tool fixture supplies a local executable in the Node 26.15.0 install layout. It verifies paths, version, active installation, command arguments, environment and a nested override. The configuration list must return both full source records in precedence order.
- The formatter reads 48 task tables through redirected standard input. Its complete output must equal the expected formatted text, preserve the parsed TOML values and leave the project directory empty.
- The [argument example](../examples/usage/mise.toml) passes a name with a space and a language flag with a fixed set of choices. Output must match the Spanish greeting and standard error must be empty.
- The history fixture supplies 100 synthetic tasks with ten stored runs each. The check compares all summary fields, including failed runs and median duration. The variables fixture checks 100 key/value pairs. The bare execution case runs `/usr/bin/printf` with configuration disabled and requires an exact marker and empty standard error. A separate preflight uses `/usr/bin/false` and requires exit status 1.
- Version checks allow each binary to identify itself. Extra fields, history, help text, formatting and diagnostics can differ outside the stated checks. Compare output byte counts alongside timings.

### Python workload and direct control

Use `--case payload --case exec-payload --case direct-payload` to compare a
task, a tool environment and the same work outside mise. All three rows
run the same script with the system Python at `/usr/bin/python3`. Each
launch must read the project label, parse 20,000 JSON records, print the
expected label and sum, leave all inputs unchanged and emit no diagnostics.

- `payload` runs `run -q payload`, including task dispatch and the task shell.
- `exec-payload` runs `exec -- python3 summarize.py` with the same project.
- `direct-payload` launches `/usr/bin/python3 summarize.py` directly on
  both sides. The harness supplies the label that mise normally sets.

The direct A/A control gives context for the time spent in Python and the
variation between two identical commands. The three rows run in separate
batches. Compare their total times without subtracting the child median.
The report separates this control from CLI ratios and stores its samples
under `controls` in `raw.json`. The interpreter version and SHA-256 are also
recorded. Each CLI row still includes its full child runtime.

### Environment and tool discovery

- `registry` and `registry-json` compare all 1,106 Linux rows, including their
  order, to the SHA-256 of the complete reference output. `search-jq` and
  `backends` check full output and ordering the same way. `registry-node`
  checks the exact backend. `latest-installed` checks the local Node version.
  None of these cases contact the release service.
- `outdated-json` and `upgrade-preview` use a missing exact request, local
  inputs and offline mode. They measure generation of a report and a
  proposed update. Both must leave the project and tool data directories
  empty. Each CLI can maintain its own bookkeeping in isolated state.
- `path-exec` runs `printf` by name through `--no-config exec` in a project with deliberately malformed TOML. Its exact output must preserve a space, a literal dollar sign and an empty argument.
- `env-bash` checks the complete shell text for removing an inherited variable, quoting spaces and an apostrophe, and prepending a project directory to PATH. The runner never evaluates the shell text.
- `tool-installed` asks for installed Node versions across three major versions. It checks all 48 entries in numeric order, including double-digit minor versions.
- `pinned-bins` checks every executable name, path and symlink flag across the four active tools below. It requires the extra Node alias and excludes an inactive version and a non-executable file.

### Local configuration changes

Both write cases start with the same configuration bytes, file permissions and
two installed Node stand-ins. Every call must change the configuration. The
runner checks the entire resulting file, including unrelated comments, and
verifies that the existing installation contents and modes stayed intact.
It then launches the same CLI again to read back the result. Only the original
write command contributes to wall time, CPU and peak RSS.

- `cold-config-set` changes an environment value from `local` to `team review`. A subsequent `config get env.BENCH_MODE` must print the new value.
- `cold-use-pin` changes the Node pin from 24.13.0 to 26.15.0. A subsequent `which node` must resolve the executable in the new slot. Neither version needs downloading.

The pin case compares the requested version change. Rust also maintains CLI
state, runtime aliases and a shim. This Blood implementation edits only the
project configuration. Those differences contribute to the measured time.
The runner checks any generated runtime links against the two fixture slots
and the shim against the CLI executable. Each measured edit records
`node_aliases` and `node_shim` in `raw.json`. The summary reports these
additional effects for the pin comparison.

### Optional local installation

Use `--local-install` to include an offline installation of a missing tool,
or select `--case cold-install-archive` to run it alone. The default suite
excludes this case. Each invocation starts with an empty install tree, a fresh
project and CLI state, and a cache seeded with one 10 KiB synthetic TAR. The
lock pins its SHA-256.
Both copies of the fixture contain a hard link from the project to the same
archive in that fixture’s cache. The release URL serves as a cache key only.

- Rust runs `install --locked -q` against its pinned download cache. The
  fixture uses the [mise 2026.12.19 cache layout](https://github.com/jdx/mise/blob/0390ac454c75d81dcb838089254506834998da1c/crates/mise-util/src/http/cas.rs).
- Blood runs `install --locked -q --archive benchtool.tar` on the local file.

A separate preflight changes one byte in a valid TAR. Both sides must reject
the mismatched digest and publish no installation. Rust must discard its
invalid cache pin. After every successful install, checks verify the executable
path, full contents, permissions, metadata, links, unchanged configuration
and lock, then `which` and `exec` in separate untimed processes. The TAR’s
only executable prints its argument. No other program is installed.

Rust creates three runtime aliases and a shim. Blood records the archive
digest. Their additional work is included in the timing. This row measures
local verification, extraction and publication, and says nothing about
download latency or installing a full toolchain.

### Pinned developer project

A synthetic project declares four tools, a lockfile and a CI graph modeled on local developer checks. The lock selects Node 26.15.0 for a request of `26` even though 26.18.0 is also available. Ruff, Taplo and rumdl use the filtered Aqua binary directory layout. All executables are tiny stand-ins that report their identity, arguments and profile. This isolates orchestration and tool selection from the work of actual formatters or linters.

- `config-get` checks the complete tools table as TOML.
- `pinned-ls` checks every field of the four active installation records. `pinned-env` checks the full environment delta and path order.
- `pinned-check` runs `install --dry-run` with all tools already installed. Both output streams must indicate the expected no-op.
- `pinned-ci` checks five tool calls across four tasks, including argument boundaries, command order within each task and the final join.

All pinned cases check the project and installation trees for changes to the files, modes or modification times after every run.

### Upstream project

The [upstream fixture](fixtures/large) comes from [mise v2026.12.19 at commit 0390ac4](https://github.com/jdx/mise/tree/0390ac454c75d81dcb838089254506834998da1c/benchmarks/large-fixture), under the [MIT license](fixtures/LICENSE). Configuration and lockfiles use `.in` suffixes here. The harness restores their names and six executable task files only in the temporary project. It checks all 47 task names and runs the eight-step build chain with `--skip-tools`. It does not run upstream setup, populate fake tool installs for this case or require the npm backend lock directories.

## Include the repository's own formatting task

Use `--repository` to add the `repository-format` case or choose it with
`--case repository-format`. Run `python3 scripts/mise_project.py run setup` first.
This extra check requires Git and the pinned tools from this checkout.
It copies the tracked Python inputs, TOML files and lockfiles into each test
directory. The installed binaries come from the same project tool store.
Each side begins with a separate HOME, empty cache and state. Both resolve
the same installed Python path and read the same uv graph from the copied
lockfiles.

Preflight adds a deliberately misformatted file, checks for the expected
error and confirms the file stayed unchanged. Each timed invocation runs
Ruff and Taplo in check mode. The harness checks the number of files each
formatter processed and hashes the input files before and after the run.
The source revision, input digest, Python file count, formatter versions and
SHA-256 digests are included in `raw.json`. The runner rejects a mismatch in
formatter identities and rechecks them at the end.

## How to interpret the results

`summary.md` reports wall time, CPU, peak memory, executable size, command arguments and the scope of each check. `raw.json` records release labels and SHA-256 digests, operating system and architecture, available CPU count, input mode, every pair in launch order and summaries. It omits hostnames, caller-supplied executable paths, environment dumps and task output.

Each pair runs both implementations, alternating which runs first. Timing starts immediately before `posix_spawn` and ends when `wait4` returns. Standard output and errors go to temporary files. CPU includes user and system time, including work by waited-for children. Peak resident memory is measured separately with GNU time to keep its wrapper out of wall and CPU measurements. Linux reports the largest observed process footprint. Concurrent worker memory is measured individually.

All observations are retained. The runner applies no outlier trimming, launch-time subtraction or extrapolation. The median uses the middle observation or the mean of the two middle observations. The 95th percentile uses the nearest rank, rounded up. The ratio divides the before median by the after median, so 2× means half the elapsed time and 0.5× means twice as long.

With at least 20 measured pairs, the report gives a 95% paired bootstrap interval. It resamples whole before/after pairs with replacement 2,000 times using seed 731, recomputes the ratio of medians and reports the 2.5th and 97.5th percentiles. This estimates sampling variation within the run. It cannot account for systematic drift, other machines or untested features. Treat intervals spanning 1× as inconclusive.
