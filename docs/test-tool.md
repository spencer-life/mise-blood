# Check installed tools

`miseblood test-tool` runs the pinned Linux registry checks against tools
you already have. It leaves existing versions, caches and downloads in
place. Run a locked install separately when you need to test installation
as well.

```sh
miseblood test-tool jq
miseblood test-tool --jobs 2 ruff uv
miseblood test-tool --all-config
```

For a side-by-side switch, run `--all-config` in each reviewed project
after installing the selected tools. The CLI checks the configured version
and any registry dependencies. A fully qualified backend such as
`aqua:astral-sh/ruff` can use a registry test when it maps to exactly one
entry. The registry command still runs from that backend's installation.

## Reading results

A successful command prints its test output. Status messages and failures
go to standard error. The process returns 1 for missing installations,
nonzero exits, timeouts, unexpected output or invalid completion scripts.
Failure in one tool does not hide results from the others.

- `--all-config` selects registry tools mentioned in the current config.
  Unregistered project tools have no registry recipe and are skipped.
  Naming an unknown tool explicitly is an error.
- `--all` checks every supported registry recipe. This will report missing
  tools on a machine with only part of the registry installed.
- Entries unsupported on Linux x64 or without checks are skipped. With
  `--include-non-defined`, an entry with no test command runs `--version`
  and intentionally reports a failure with the observed output. This helps
  when writing a new registry test.
- `--jobs N`, `-j N` or `MISE_TEST_TOOL_JOBS` sets the parallelism from
  1 to 64, defaulting to 4. `--raw` runs one tool at a time. Checks for
  the same tool are sequential. Results retain input order.
- `TEST_TRANCHE_COUNT` and zero-based `TEST_TRANCHE` split a long list
  into shards.

## Execution and coverage

Miseblood starts the selected executable with literal arguments inside
a temporary working directory, with a temporary home and a clean
environment. Registry checks run as your user. Only test tools you trust.
A temporary home still allows access to other files. Each command has a 30-second timeout.
The runner rejects outputs over 2 MiB and strips ANSI controls before
matching the registry's expected text.

The bundled registry contains 666 Linux x64 test commands and 111 entries
with completion checks. Their union covers 713 tools. Where declared, the
runner checks Bash, Zsh, Fish and PowerShell completion output for each
command without sourcing it. These counts describe the available
recipes. End-to-end tests cover a smaller sample. The CLI uses local versions
and does not download or reinstall them, clear caches or write GitHub step
summaries.

The generator verifies the original registry and license digests before
extracting literal arguments. To check the snapshot against a local
checkout of mise v2026.12.19, run the following from the repository root.

```sh
python3 -B scripts/tool_test_snapshot.py --check /path/to/mise
```
