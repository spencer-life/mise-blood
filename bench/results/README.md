# mise 2026.12.19 and mise-blood 0.1.0 on Linux

The main comparison ran on 1 January 2027 UTC using
[revision 6515ac6](https://github.com/spencer-life/mise-blood/tree/6515ac67b63bbcd78742be21e6f5d62afbc315c0).
The CLI, fixture inputs and timing code are all from that revision.
See the [project overview](../../README.md) for a shorter table and
[compatibility notes](../../docs/port.md) for each command's scope.

| Comparison | Cases | Pairs per case | Raw data |
| --- | ---: | ---: | --- |
| [Main CLI comparison](linux-x86_64-wsl2/summary.md) | 64 | 60 | [Samples](linux-x86_64-wsl2/raw.json) |
| [Running Bash sessions and hook generation](linux-x86_64-wsl2/shell/summary.md) | 4 | 80 | [Samples](linux-x86_64-wsl2/shell/raw.json) |
| [Independent bbench timer](linux-x86_64-wsl2/bbench/summary.md) | 8 | 60 | [Samples](linux-x86_64-wsl2/bbench/raw.json) |
| [Task history disabled on both sides](linux-x86_64-wsl2/no-history/summary.md) | 17 | 50 | [Samples](linux-x86_64-wsl2/no-history/raw.json) |
| [Rust mise compared with itself](linux-x86_64-wsl2/control/summary.md) | 22 | 40 | [Samples](linux-x86_64-wsl2/control/raw.json) |
| [Stripped Rust mise compared with mise-blood](linux-x86_64-wsl2/stripped/summary.md) | 22 | 40 | [Samples](linux-x86_64-wsl2/stripped/raw.json) |

The main suite, the history check and both Rust binary controls include
an additional Python comparison with no mise process. Each run used eight warmup pairs per case.
The main suite measured memory separately with five additional pairs per case.
All comparisons used fresh CLI processes or, for the live prompt tests, a
persistent Bash session on each side.

## What changed

- All 64 main CLI cases had lower median wall times in mise-blood. The
  95th percentile was lower in 63 cases. The exception was a first-use
  configuration edit, measured separately below. Looking up Node fell
  from 5.59 to 1.04 ms. Preparing an environment with four locked tools
  fell from 6.72 to 1.21 ms.
- Listing 500 task names fell from 28.52 to 1.64 ms on a reused project and
  from 29.84 to 1.87 ms with a new project and CLI state each time. The two
  implementations emitted the same 4,000 bytes in the reused fixture.
- The gains carried through to the real formatter task, from 33.13 to
  18.47 ms with Ruff 0.17.8 and Taplo 0.10.0 on this repository's inputs.
  Peak resident memory went from 56.68 to 15.31 MiB. GNU time reports the
  largest process footprint, so this measure does not add up concurrent
  workers' memory.
- Preparing a Bash hook was 5.59× faster, but the script grew from 1,355 to
  7,011 bytes. A [live refresh](../shell.md) in the same project only went
  from 1.715 to 1.563 ms. A project change including `cd` fell from 6.36 to
  2.56 ms. Temporarily selecting Node and clearing it, including both prompt
  refreshes, fell from 26.12 to 15.31 ms.
- Python by itself took 31.41 and 31.43 ms to process 20,000 JSON records.
  Total time via `exec` fell from 37.09 to 32.17 ms and via a task from
  44.18 to 34.05 ms. These are separate measurements of the whole job.

## How to read the controls

- In the same-binary test the 22 median ratios ranged from 0.95× to 1.02×.
  All 95% intervals included 1× for the identical binaries. Treat small
  changes with caution. Paired bootstrap intervals
  describe sampling variation in a single run. They do not account for
  system drift, multiple comparisons or other machines.
- With task history disabled, a simple task took 11.40 vs 1.78 ms, compared
  with 11.75 vs 2.05 ms at default settings. Blood's normal history omits
  arguments. Disabling history kept the same direction in all 17 CLI cases.
- [bbench 0.1.0](../bbench.md) reported lower medians in all eight cases,
  including 17.62× for 500 names and 6.62× for a simple task. It verified
  matching output in preflight and used a shared disposable project,
  piped output and disabled history. Its samples are separate from the
  main results.
- With symbols removed from a copy of Rust mise, Blood still had lower
  medians in all 22 cases. In this batch two speedup intervals included
  1×. The interval for the Python job via `exec` was 0.997–1.272× and the
  interval for a first-use configuration write was 0.67–2.04×. Both are
  inconclusive. For the write, the 95th percentile again rose from 7.08 to
  17.11 ms.

## Configuration writes

For `cold-config-set`, the main run's median fell from 7.18 to 3.61 ms,
but the 95th percentile rose from 7.73 to 17.43 ms. This was the one
CLI case whose 95% speedup interval included 1× (0.71–2.09×).
Two follow-up runs used 120 pairs each to check whether the choice of
filesystem mattered. Each edit started with fresh files and CLI state.

| Project storage | mise median | Blood median | mise p95 | Blood p95 | Raw data |
| --- | ---: | ---: | ---: | ---: | --- |
| [WSL2 ext4](linux-x86_64-wsl2/ext4/summary.md) | 6.96 ms | 3.47 ms | 7.72 ms | 17.23 ms | [Samples](linux-x86_64-wsl2/ext4/raw.json) |
| [Memory-backed tmpfs](linux-x86_64-wsl2/tmpfs/summary.md) | 7.00 ms | 1.21 ms | 7.71 ms | 1.43 ms | [Samples](linux-x86_64-wsl2/tmpfs/raw.json) |

In a separate untimed trace of the same edit, [Blood's editor](../../native/editor.blood)
called `fsync` on the temporary file, renamed it over `mise.toml`, then
called `fsync` on the directory. The Rust process made no matching sync or
rename calls. Both preserved comments and file permissions. This sequence
helps explain why storage can affect the slowest writes. The two batches
ran at different times and cannot isolate the cost of each system call.

## Scope and limits

Each row checks the [specific behavior described by its fixture](../README.md).
The main and shell suites check every sample. No samples were trimmed.
A speedup is the Rust median divided by the Blood median. The same-binary
and Python controls divide the first side's median by the second side's.
Tests use disposable homes and local data with warm OS caches. Timings
exclude network activity. Tool-selection fixtures use small stand-ins for runtimes.
The formatter task runs the real formatters.

The implementations differ in coverage and bookkeeping. In particular,
`validate-500` checks a valid graph and a separate missing dependency, and
upstream supports more validation rules. The 103.62× ratio in that row
cannot be generalized to equivalent validation. Rust also creates aliases
and a shim during the pin and installation cases. The 10 KiB installation
uses Rust's seeded cache and Blood's `--archive` input with the same SHA-256.
Blood records an archive digest. Both must reject a modified archive, resolve
the tool and run it correctly after a successful install.

## Machine and builds

- Ubuntu 24.04.5 LTS under WSL2, Linux 6.18.58.1-microsoft-standard-WSL2,
  AMD Ryzen 7 7800X3D, 12 logical CPUs visible to the harness.
- System Python 3.12.3, Bash 5.2.21, GNU time and bbench 0.1.0.
- Original x86-64 Rust mise 2026.12.19 release, 243,560,736 bytes.
  A separate LLVM-stripped copy occupied 193,135,904 bytes.
- Release build of mise-blood 0.1.0 with Blood 0.0.29 and Clang 23.1.7,
  3,696,560 bytes stripped. A clean build without Rust mise on PATH
  produced the same executable and packaged archive.
- Each `raw.json` includes the executable digests. The main report also
  records the source revision, formatter digests and a digest of the
  repository inputs.

## Reproduce the runs

Start in a clean checkout of the measured revision. Use Bash, the
[build prerequisites](../../README.md#build), Rust mise 2026.12.19 on PATH,
GNU time and a standalone bbench 0.1.0 for its optional run. Setup and
building may need network access. Review the project's tasks first.
The commands below write to a new directory under `build/`. Run the
blocks in the same shell.

```bash
set -e
export BLOOD_SHIM_OFF=1
before="$(/usr/bin/python3 -c 'import shutil; print(shutil.which("mise"))')"
after="$PWD/build/mise-blood"
python3 scripts/mise_project.py run setup
python3 scripts/blood_cli.py build
out="$(mktemp -d "$PWD/build/comparison.XXXXXXXX")"
common=(--before "$before" --after "$after" --warmup 8)
/usr/bin/python3 -B bench/compare.py "${common[@]}" --repository --local-install \
  --runs 60 --rss-runs 5 --out "$out/main"
/usr/bin/python3 -B bench/shell_compare.py "${common[@]}" --runs 80 --out "$out/shell"
/usr/bin/python3 -B bench/bbench_compare.py "${common[@]}" --runs 60 --out "$out/bbench"
```

Repeat the configuration edit on two filesystems if both are available.
Check the types with `findmnt`. The temporary directory must be writable
and Python must select the requested path.

```bash
for path in /tmp /dev/shm; do
  kind="$(findmnt -no FSTYPE -T "$path")"
  TMPDIR="$path" /usr/bin/python3 -c 'import os, tempfile; assert tempfile.gettempdir() == os.environ["TMPDIR"]'
  TMPDIR="$path" /usr/bin/python3 -B bench/compare.py "${common[@]}" \
    --case cold-config-set --runs 120 --rss-runs 0 --out "$out/$kind"
done
```

The remaining controls select subsets of the main suite. Each keeps the
direct Python comparison. The same-binary check puts the original Rust
executable on both sides.

```bash
history_cases=(hello cold-hello list-500 tasks-json pinned-ci \
  pinned-env file args usage diamond \
  parallel fresh skip-if upstream-chain payload \
  exec-payload direct-payload repository-format)
control_cases=(version registry search-jq env env-bash \
  tool-installed which outdated-json bare-exec exec-payload \
  hello list-500 tasks-json cold-hello fresh \
  diamond upstream-chain payload direct-payload pinned-ci \
  config-get cold-config-set repository-format)
run_subset() {
  local left=$1 right=$2 name=$3 pairs=$4 key
  shift 4
  local flags=(--repository --local-install --warmup 8 --rss-runs 0)
  if [[ $name == no-history ]]; then flags+=(--without-history); fi
  for key in "$@"; do flags+=(--case "$key"); done
  /usr/bin/python3 -B bench/compare.py --before "$left" --after "$right" \
    --runs "$pairs" --out "$out/$name" "${flags[@]}"
}
run_subset "$before" "$after" no-history 50 "${history_cases[@]}"
run_subset "$before" "$before" control 40 "${control_cases[@]}"
```

The last control uses `rust-objcopy` from the `llvm-tools-preview` component
of Rust 1.98.1 on Linux x86-64. The two-path command creates a new file and
leaves the installed release untouched. Verify the copy before timing it.

```bash
sysroot="$(rustc +1.98.1 --print sysroot)"
objcopy="$sysroot/lib/rustlib/x86_64-unknown-linux-gnu/bin/rust-objcopy"
mkdir "$out/llvm"
copy="$out/llvm/mise"
LD_LIBRARY_PATH="$sysroot/lib" "$objcopy" --strip-all "$before" "$copy"
"$copy" --version
run_subset "$copy" "$after" stripped 40 "${control_cases[@]}"
```
