# Bash hook comparison

This optional Linux benchmark runs the shell code produced by **both binaries**.
Choose trusted, standalone executables. Use Python 3.11 or later, Bash 5.1 or
later, inotify and an executable `/tmp`. From the repository root, run the
[release build](../README.md) first.

```sh
before="$(/usr/bin/python3 -c 'import shutil; print(shutil.which("mise"))')"
after="$PWD/build/mise-blood"
/usr/bin/python3 bench/shell_compare.py --before "$before" --after "$after" --check-only
/usr/bin/python3 bench/shell_compare.py --before "$before" --after "$after" \
  --warmup 8 --runs 60 --out build/bash-results
```

Use `--case prompt-switch` to select one row. `--check-only` runs two checks
per row and writes no results. All CLI caches remain in disposable directories. A timed run requires a new directory and writes
`summary.md` and `raw.json` with the binary digests and every measured pair.

| Case | What the timer covers |
| --- | --- |
| `hook-env-bash` | One fresh `hook-env -s bash` process through exit. A clean Bash applies its output after timing. |
| `prompt-unchanged` | One registered prompt callback in a running Bash, in the same project. |
| `prompt-switch` | A shell `cd` to the other project followed by its prompt callback. |
| `shell-select` | Select an installed Node 24, refresh, clear the override and refresh again. |

The selection row adds two separately timed commands, `shell node@24` and
`shell --unset node`. Each uses the wrapper registered by that CLI and
includes the next prompt. After each step the harness checks the exported
selector and full PATH. It also checks where `node` resolves after selection.
The program is an inert fixture and never runs. Verification time is excluded.

Each live row keeps one Bash per implementation. A fixed script applies
`activate bash`, verifies the registered function and consumes the first
prompt before measurement. Rust can skip that first prompt. On a directory
change, Rust runs the hook inside `cd` and skips the next prompt. Blood runs
the hook at the prompt. Timing both steps captures the full transition.
Live wall time includes the pipe round trip and hook evaluation. The shell
runs without a terminal, line editing or prompt rendering.

Every invocation must produce the expected exported values, removals,
restorations, working directory and complete PATH in the two generated
projects. Each live refresh also requires an inotify open event on that
side’s private executable. A skipped prompt with unchanged values fails.
Verification runs outside the timer. Project changes, unexpected diagnostics
and timeouts abort the run.

The executable copies use fixed names. Bash starts with `--noprofile --norc`
and a fresh environment built from the [offline fixtures](README.md).
No caller startup files or project settings are used. Each side and row has
its own disposable home, config, state and cache. No shell is installed.

Order alternates for hook generation, unchanged prompts and selection cycles. Project switches
use ABBA order so each side goes first in both directions across four pairs.
The [paired statistics](README.md#how-to-interpret-the-results) retain every
sample. Only the fresh process has per-invocation CPU and output byte counts.
The scripts differ, so the checks compare their effects in Bash.
