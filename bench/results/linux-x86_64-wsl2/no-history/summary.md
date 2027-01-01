# Local mise comparison

Run on 2027-01-01T03:30:31+00:00 with Linux x86_64 and 12 available CPUs.
Each case used 8 warmup and 50 measured pairs.
Each sample launched a new process. CLI state stayed separate for each side and each case.
Cold cases used fresh projects with empty CLI state and cache for each launch. OS caches stayed warm in both modes.
Order alternated. All selected checks passed before and during timing.
Both sides used `MISE_TASK_HISTORY=0` with a check for history writes.

| Binary | Version | Size (MiB) |
| --- | --- | ---: |
| Before | `mise 2026.12.19` | 232.28 |
| After | `mise-blood 0.1.0` | 3.50 |

## Wall time

Times are in milliseconds. Ratios divide the before median by the after median. Values above 1 favor the after binary.
Intervals use 2,000 paired bootstrap resamples and describe variation in this run. All observations were retained.

| Case | Before p50 | After p50 | Before p95 | After p95 | p50 ratio | 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `list-500` | 28.375 | 1.606 | 29.595 | 2.009 | 17.67× | 16.49–18.72× |
| `tasks-json` | 6.739 | 1.147 | 7.681 | 1.382 | 5.87× | 5.36–6.06× |
| `hello` | 11.110 | 1.761 | 11.895 | 2.043 | 6.31× | 6.13–6.50× |
| `file` | 11.534 | 1.811 | 12.571 | 2.082 | 6.37× | 6.21–6.56× |
| `args` | 11.377 | 1.769 | 12.169 | 1.997 | 6.43× | 6.24–6.59× |
| `usage` | 10.305 | 1.714 | 10.956 | 2.048 | 6.01× | 5.86–6.24× |
| `skip-if` | 11.926 | 2.382 | 13.012 | 2.648 | 5.01× | 4.87–5.14× |
| `diamond` | 17.662 | 3.619 | 18.722 | 4.065 | 4.88× | 4.77–4.95× |
| `parallel` | 45.507 | 33.682 | 46.693 | 34.169 | 1.35× | 1.34–1.36× |
| `fresh` | 9.340 | 1.224 | 10.236 | 1.451 | 7.63× | 7.49–8.22× |
| `payload` | 43.584 | 33.546 | 44.641 | 35.263 | 1.30× | 1.28–1.31× |
| `exec-payload` | 37.430 | 32.243 | 38.824 | 33.761 | 1.16× | 1.15–1.18× |
| `upstream-chain` | 59.993 | 6.941 | 62.594 | 7.536 | 8.64× | 8.46–8.82× |
| `pinned-env` | 6.625 | 1.230 | 7.349 | 1.449 | 5.39× | 5.21–5.73× |
| `pinned-ci` | 24.327 | 8.032 | 25.276 | 8.669 | 3.03× | 3.00–3.06× |
| `cold-hello` | 12.944 | 2.004 | 13.723 | 2.223 | 6.46× | 6.31–6.62× |
| `repository-format` | 32.419 | 17.759 | 33.942 | 18.880 | 1.83× | 1.81–1.84× |

## Direct Python control

Both arms ran `/usr/bin/python3 summarize.py` directly with Python 3.12.3. Neither invoked mise. This A/A check is separate from the CLI comparisons. No child time was subtracted.

| Arm | p50 (ms) | p95 (ms) | CPU (ms) | Peak RSS (MiB) |
| --- | ---: | ---: | ---: | ---: |
| A | 31.215 | 32.860 | 31.127 | — |
| B | 31.362 | 32.654 | 31.279 | — |

## Resource use

Each cell shows before / after medians. CPU includes child work.
This run omitted peak RSS measurements.
Output lengths may differ for the same checked fields. Raw JSON retains stdout and stderr byte counts for every sample.

| Case | CPU (ms) | Peak RSS (MiB) | Stdout (bytes) |
| --- | ---: | ---: | ---: |
| `list-500` | 29.382 / 1.497 | — | 4000 / 4000 |
| `tasks-json` | 7.675 / 1.093 | — | 12334 / 12334 |
| `hello` | 12.111 / 1.746 | — | 6 / 6 |
| `file` | 12.502 / 1.790 | — | 16 / 16 |
| `args` | 12.349 / 1.728 | — | 31 / 31 |
| `usage` | 11.484 / 1.703 | — | 19 / 19 |
| `skip-if` | 13.091 / 2.385 | — | 5 / 5 |
| `diamond` | 19.672 / 3.696 | — | 24 / 24 |
| `parallel` | 20.491 / 5.098 | — | 7 / 7 |
| `fresh` | 10.061 / 1.171 | — | 0 / 0 |
| `payload` | 44.537 / 33.473 | — | 19 / 19 |
| `exec-payload` | 38.200 / 32.084 | — | 19 / 19 |
| `upstream-chain` | 63.555 / 7.141 | — | 64 / 64 |
| `pinned-env` | 7.950 / 1.162 | — | 401 / 401 |
| `pinned-ci` | 27.069 / 8.261 | — | 211 / 211 |
| `cold-hello` | 14.021 / 1.994 | — | 6 / 6 |
| `repository-format` | 45.952 / 26.709 | — | 27 / 27 |

## Workloads

Checks cover the named behavior. Task JSON checks selected fields. The pinned project runs local stand-ins for developer tools. No network downloads are measured.

| Case | Project | Arguments | Check |
| --- | --- | --- | --- |
| `list-500` | Reused | `tasks --name-only` | 500 names in order |
| `tasks-json` | Reused | `tasks --json` | 12 task records |
| `hello` | Reused | `run -q hello` | single shell output |
| `file` | Reused | `run -q hello-file` | file task output |
| `args` | Reused | `run -q args -- 'a b' 'x$y'` | env and quoting |
| `usage` | Reused | `run -q greet -- 'Ada Lovelace' --language es` | quoted positional and validated choice flag |
| `skip-if` | Reused | `run -q finish` | condition runs once, task skipped, dependent runs |
| `diamond` | Reused | `run -q -j 1 finish` | shared dep once |
| `parallel` | Reused | `run -q -j 2 --output interleave parallel` | two overlapping 30 ms workers |
| `fresh` | Reused | `run -q fresh` | up-to-date output skipped |
| `payload` | Reused | `run -q payload` | environment and sum of 20,000 JSON records |
| `exec-payload` | Reused | `exec -- python3 summarize.py` | same environment and JSON sum via exec |
| `upstream-chain` | Reused | `run -q --skip-tools -j 1 build:step8` | eight upstream tasks in order |
| `pinned-env` | Reused | `env --json` | four pinned paths and profile |
| `pinned-ci` | Reused | `run -q -j 1 ci` | four tasks, five mock tool calls and final join |
| `cold-hello` | First use | `run -q hello` | single shell output |
| `repository-format` | Reused | `run -q format:check` | Ruff and Taplo, unchanged inputs |
