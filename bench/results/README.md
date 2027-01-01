# mise 2026.12.19 and miseblood 0.1.0 on Linux

The main comparison ran on 1 January 2027 UTC using
[revision aa80964](https://github.com/spencer-life/mise-blood/tree/aa80964df5572cbc3e5235929e6960fc26782b04).
The CLI, fixture inputs and timing code are all from that revision.
See the [project overview](../../README.md) for a shorter table and
[compatibility notes](../../docs/port.md) for each command's scope.

| Comparison | Cases | Pairs per case | Raw data |
| --- | ---: | ---: | --- |
| [Main CLI comparison](linux-x86_64-wsl2/summary.md) | 68 | 60 | [Samples](linux-x86_64-wsl2/raw.json) |
| [Running Bash sessions and hook generation](linux-x86_64-wsl2/shell/summary.md) | 4 | 80 | [Samples](linux-x86_64-wsl2/shell/raw.json) |
| [Independent bbench timer](linux-x86_64-wsl2/bbench/summary.md) | 8 | 60 | [Samples](linux-x86_64-wsl2/bbench/raw.json) |
| [Task history disabled on both sides](linux-x86_64-wsl2/no-history/summary.md) | 17 | 50 | [Samples](linux-x86_64-wsl2/no-history/raw.json) |
| [Rust mise compared with itself](linux-x86_64-wsl2/control/summary.md) | 26 | 40 | [Samples](linux-x86_64-wsl2/control/raw.json) |
| [Stripped Rust mise compared with miseblood](linux-x86_64-wsl2/stripped/summary.md) | 26 | 40 | [Samples](linux-x86_64-wsl2/stripped/raw.json) |

The main suite, the history check and both Rust binary controls include
an additional Python comparison with no mise process. Each run used eight warmup pairs per case.
The main suite measured memory separately with five additional pairs per case.
All comparisons used fresh CLI processes or, for the live prompt tests, a
persistent Bash session on each side.

## What changed

- miseblood had a lower median wall time in all 68 CLI cases.
  The 95th percentile was lower in 67 cases. The exception was the first
  configuration write.
  A Node lookup went from 5.60 to 1.07 ms. Preparing an environment
  with four locked tools went from 6.73 to 1.28 ms.
- With 100 locked tools, `status --json` went from 11.44 to 3.58 ms
  and `ls --current --json` from 14.28 to 4.04 ms. The fixture
  includes 100 newer installations. Both clients selected the pinned versions.
  Invoking a Node stand-in through an existing shim went from
  6.71 to 1.97 ms, including the time to run the stand-in.
- Listing 500 task names went from 29.09 to 1.82 ms on a reused project
  and from 29.81 to 2.00 ms with fresh project and CLI state. Both printed
  4,000 bytes on the reused project. Running a shell task saved 10.13 ms.
- Checking the repository's actual inputs with Ruff 0.17.8 and Taplo 0.10.0
  went from 33.84 to 18.62 ms. Peak resident memory went from
  56.88 to 15.21 MiB. GNU time reports the largest process footprint.
  This measure does not sum the memory of concurrent workers.
- Generating the Bash hook was 5.57× faster. Its script grew from
  1,355 to 6,989 bytes. In a running shell,
  [refreshing in place](../shell.md) went from 1.753 to 1.668 ms.
  This small difference is inconclusive (95% interval 0.996–1.099×).
  Changing projects including `cd` went from 6.47 to 2.63 ms.
  Selecting and clearing a shell version, including two prompt refreshes,
  went from 26.26 to 15.79 ms.
- Processing 20,000 JSON records took 31.38 and 31.53 ms with Python
  alone. With `exec`, total time went from 37.99 to 32.56 ms and as
  a task from 44.77 to 34.64 ms. These are separate measurements of
  the whole job.

## How to read the controls

- The 26 same-binary median ratios ranged from 0.98× to 1.02×.
  All 26 paired 95% intervals included 1×.
  Paired bootstrap intervals describe sampling variation in one run.
  They exclude system drift, differences between machines and the effect
  of comparing many workloads at once.
- With history disabled on both sides, a shell task took
  11.52 vs 1.85 ms, compared with 12.26 vs 2.13 ms by default.
  miseblood omits arguments from task history. Disabling history left
  miseblood with a lower median in all 17 CLI cases.
- [bbench 0.1.0](../bbench.md) reported lower medians in
  all eight cases, including 16.89× for 500 names and
  6.51× for a shell task. It verified matching output in
  preflight and used a shared disposable project, piped output and
  disabled history. Its samples are separate from the main results.
- With symbols stripped from a copy of Rust mise, miseblood had a lower
  median in all 26 cases. 25 paired 95% intervals were entirely
  above 1×. The interval for the first configuration edit widened to
  0.51–2.11× on this shorter run.

## Configuration writes

The median for `cold-config-set` went from 7.18 to 3.63 ms. The
95th percentile went from 8.01 to 14.52 ms. The paired 95% interval
for the median speedup was 1.82–2.04×. To check the effect of storage,
two more runs used 120 pairs each. Each edit started with fresh files
and CLI state.

| Project storage | mise median | miseblood median | mise p95 | miseblood p95 | Raw data |
| --- | ---: | ---: | ---: | ---: | --- |
| [WSL2 ext4](linux-x86_64-wsl2/ext4/summary.md) | 7.12 ms | 3.49 ms | 7.56 ms | 14.93 ms | [Samples](linux-x86_64-wsl2/ext4/raw.json) |
| [Memory-backed tmpfs](linux-x86_64-wsl2/tmpfs/summary.md) | 7.14 ms | 1.32 ms | 7.73 ms | 1.52 ms | [Samples](linux-x86_64-wsl2/tmpfs/raw.json) |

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
upstream supports more validation rules. The 98.88× ratio in that row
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
- Release build of miseblood 0.1.0 with Blood 0.0.29 and Clang 23.1.7,
  4,089,272 bytes stripped. A clean build without Rust mise on PATH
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
umask 022
export BLOOD_SHIM_OFF=1
before="$(/usr/bin/python3 -c 'import shutil; print(shutil.which("mise"))')"
after="$PWD/build/miseblood"
/usr/bin/python3 scripts/mise_project.py run setup
/usr/bin/python3 scripts/blood_cli.py build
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
  config-get cold-config-set repository-format \
  status-json shim-node status-100 pinned-ls-100)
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
