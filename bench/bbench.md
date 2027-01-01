# Optional bbench cross-check

This Linux control uses `bbench 0.1.0` from PATH. CI needs only Python for the
control’s tests. Build the [release binary](../README.md), choose trusted
standalone executables and run from the repository root.

```sh
before="$(/usr/bin/python3 -c 'import shutil; print(shutil.which("mise"))')"
after="$PWD/build/mise-blood"
/usr/bin/python3 bench/bbench_compare.py --before "$before" --after "$after" --check-only
/usr/bin/python3 bench/bbench_compare.py --before "$before" --after "$after" \
  --runs 60 --warmup 8 --out build/bbench-results
```

Use `--case hello` to select one case. The default includes `registry-node`,
`registry`, `search-jq`, `list-500`, `hello`, `vars`, `current` and `exec` from the
[main suite](README.md). `--check-only` verifies one round without saving it.

Each case shares a disposable project and CLI state between two private
executable copies. The fixture supplies a clean environment, limits trust to
the project and sets `MISE_OFFLINE=1`, `MISE_AUTO_INSTALL=0`, `MISE_TASK_HISTORY=0`
and `BLOOD_SHIM_OFF=1` for both. bbench launches each CLI directly in ABBA
order with piped output. The `hello` task and mock Node program exercise the
CLIs’ own command execution. After timing, the harness checks both task
history directories for unexpected writes.

Python checks both outputs against the fixture and each other before and
after timing. bbench verifies exit status and SHA-256 of unsorted stdout in
its preflight. Timed rounds check exit codes and drain stdout. Each case
has a 30-second limit for its complete bbench invocation.

`raw.json` retains each side’s wall nanoseconds in round order and checked
medians. The private bbench report containing paths and host details is
discarded. `summary.md` reports exploratory ratios. Compare with a
`--without-history` run of the main suite, allowing for different process
launchers, shared CLI state and output handling.
