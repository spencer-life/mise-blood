# Compare local mise binaries

Run from the repository root on Linux or WSL with Python 3.11 or newer. Build the Blood executable in release mode first. Pass absolute paths to both binaries and a new results directory. The runner uses the Python standard library, ordinary Unix utilities and, if available, GNU time.

```sh
before="$(command -v mise)"
after="$PWD/build/mise-blood"
/usr/bin/python3 bench/compare.py --list
/usr/bin/python3 bench/compare.py --before "$before" --after "$after" --check-only
/usr/bin/python3 bench/compare.py --before "$before" --after "$after" \
  --runs 40 --warmup 5 --rss-runs 3 --out build/bench-results
```

Use `--case list --case diamond` to select individual workloads. Omit `--rss-runs` to detect GNU time automatically, or set it to zero to skip memory sampling. For a control run, pass the same executable to both arguments and use another results directory.

## What counts as a match

Each side receives a separate temporary copy of the same inputs. The runner constructs the entire child environment, including isolated home, config, data, state, system, cache and temporary directories. It trusts only the generated project, restricts config discovery to the fixture, sets `MISE_OFFLINE=1` and `MISE_AUTO_INSTALL=0`, and supplies `PATH=/usr/bin:/bin`. No user task, managed credential or installed runtime is needed.

Both binaries must exit successfully and satisfy independent assertions in [workloads.py](workloads.py) before any timings are reported. `--check-only` performs this preflight, identifies the failing case and side, and exits nonzero on mismatch. It writes no results. Timed, warmup and memory samples are all checked again outside the timer. A mismatch, timeout or changed executable stops the comparison. The runner refuses to overwrite existing results.

- Task lists must contain all expected names in order. Task JSON checks names, file paths, descriptions, aliases, dependencies, commands, sources and outputs. Graph checks compare directed edges independent of node numbering.
- The diamond must run its shared dependency once, both middle tasks, then the final task. The parallel case requires both workers to start before either finishes. Each sleeps for 30 ms and records events in a shared file.
- The freshness check first rebuilds a stale output and forces a rebuild. Timed calls must leave the fresh file untouched. Other executions check exact output, including quoted arguments, environment values and the sum of 20,000 JSON records.
- The tool fixture supplies a local executable in the Node 26.15.0 install layout. It verifies paths, version, active installation, command arguments, environment and a nested override. It measures lookup and launch overhead without downloading Node.
- Version checks allow each binary to identify itself. JSON checks cover the stated fields. Extra fields, history, help text, formatting and diagnostic messages can differ. Compare the output byte counts alongside timings.

The [upstream fixture](fixtures/large) comes from [mise v2026.12.19 at commit 0390ac4](https://github.com/jdx/mise/tree/0390ac454c75d81dcb838089254506834998da1c/benchmarks/large-fixture), under the [MIT license](fixtures/LICENSE). Configuration and lockfiles use `.in` suffixes here. The harness restores their names and six executable task files only in the temporary project. It checks all 47 task names and runs the eight-step build chain with `--skip-tools`. It does not run upstream setup, populate fake tool installs for this case or require the npm backend lock directories.

## How to interpret the results

`summary.md` reports wall time, CPU, peak memory, executable size and commands. `raw.json` records both binary versions and SHA-256 digests, platform, argument vectors, per-pair order, measured samples and summaries. No environment dump or task output is stored.

Each sample starts a fresh process with warm caches. Each pair runs both implementations, alternating which runs first. Timing starts immediately before `posix_spawn` and ends when `wait4` returns. Standard output and errors go to temporary files. CPU includes user and system time, including work by waited-for children. Peak resident memory is measured separately with GNU time to keep its wrapper out of wall and CPU measurements. Linux reports the largest observed process footprint. Concurrent worker memory is measured individually.

All measured samples are retained. No outlier trimming, launch-time subtraction or extrapolation is applied. The median uses the middle observation or the mean of the two middle observations. The 95th percentile uses the nearest rank, rounded up. The ratio divides the before median by the after median, so 2× means half the elapsed time and 0.5× means twice as long. Host load and scheduling affect short runs. A speed ratio describes this command and fixture only. The workloads exercise local behavior and exclude downloads, installs and live maintenance.
