# Contributing to mise-blood

Track changes through the [issue workflow](docs/issues.md) and a focused branch
using the [Git workflow](docs/git-workflow.md). Use the pinned Blood toolchain
and the isolated setup in the [README](README.md). The Python scripts support
validation and benchmarking. Implement CLI behavior in Blood.

For each new command, cover success and failure with a disposable offline
fixture. Where possible, compare the observable behavior with the baseline
Rust release. A fast command with different results is a compatibility finding.
Retain raw samples and document what was measured.

Use manual checks. No Git hooks are required or installed. Run affected Blood
tests, check, lint, build, and the repository CI task before submitting work.
Run the security task when changing workflows or trust boundaries. Record
failures or unavailable checks. Do not commit user configuration, credentials,
ignored caches, local installations, or generated executables.
