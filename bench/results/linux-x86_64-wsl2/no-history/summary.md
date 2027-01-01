# Local mise comparison

Run on 2027-01-01T05:44:25+00:00 with Linux x86_64 and 12 available CPUs.
Each case used 8 warmup and 50 measured pairs.
Each sample launched a new process. CLI state stayed separate for each side and each case.
Cold cases used fresh projects with empty CLI state and cache for each launch. OS caches stayed warm in both modes.
Order alternated. All selected checks passed before and during timing.
Both sides used `MISE_TASK_HISTORY=0` with a check for history writes.

| Binary | Version | Size (MiB) |
| --- | --- | ---: |
| Before | `mise 2026.12.19` | 232.28 |
| After | `miseblood 0.1.0` | 3.90 |

## Wall time

Times are in milliseconds. Ratios divide the before median by the after median. Values above 1 favor the after binary.
Intervals use 2,000 paired bootstrap resamples and describe variation in this run. All observations were retained.

| Case | Before p50 | After p50 | Before p95 | After p95 | p50 ratio | 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `list-500` | 28.668 | 1.675 | 29.900 | 2.079 | 17.11× | 15.90–17.72× |
| `tasks-json` | 6.877 | 1.265 | 7.274 | 1.449 | 5.43× | 5.19–5.68× |
| `hello` | 11.524 | 1.851 | 12.617 | 2.151 | 6.22× | 6.01–6.43× |
| `file` | 11.950 | 1.922 | 12.607 | 2.148 | 6.22× | 6.03–6.44× |
| `args` | 12.020 | 1.948 | 12.858 | 2.398 | 6.17× | 5.84–6.43× |
| `usage` | 10.586 | 1.811 | 11.576 | 2.378 | 5.84× | 5.71–6.05× |
| `skip-if` | 12.422 | 2.487 | 12.868 | 2.795 | 4.99× | 4.86–5.17× |
| `diamond` | 18.087 | 3.860 | 19.023 | 4.118 | 4.69× | 4.58–4.80× |
| `parallel` | 46.174 | 33.860 | 47.081 | 34.288 | 1.36× | 1.36–1.37× |
| `fresh` | 9.526 | 1.194 | 10.437 | 1.426 | 7.98× | 7.49–8.18× |
| `payload` | 43.951 | 34.093 | 45.597 | 35.624 | 1.29× | 1.28–1.31× |
| `exec-payload` | 38.058 | 32.820 | 40.022 | 34.110 | 1.16× | 1.15–1.17× |
| `upstream-chain` | 61.004 | 7.086 | 63.170 | 7.754 | 8.61× | 8.46–8.78× |
| `pinned-env` | 6.813 | 1.300 | 7.299 | 1.443 | 5.24× | 5.08–5.39× |
| `pinned-ci` | 25.191 | 8.289 | 26.261 | 8.713 | 3.04× | 2.99–3.09× |
| `cold-hello` | 13.331 | 2.051 | 14.190 | 2.370 | 6.50× | 6.28–6.62× |
| `repository-format` | 33.035 | 18.152 | 34.282 | 20.187 | 1.82× | 1.80–1.84× |

## Direct Python control

Both arms ran `/usr/bin/python3 summarize.py` directly with Python 3.12.3. Neither invoked mise. This A/A check is separate from the CLI comparisons. No child time was subtracted.

| Arm | p50 (ms) | p95 (ms) | CPU (ms) | Peak RSS (MiB) |
| --- | ---: | ---: | ---: | ---: |
| A | 31.681 | 33.013 | 31.598 | — |
| B | 31.424 | 33.052 | 31.322 | — |

## Resource use

Each cell shows before / after medians. CPU includes child work.
This run omitted peak RSS measurements.
Output lengths may differ for the same checked fields. Raw JSON retains stdout and stderr byte counts for every sample.

| Case | CPU (ms) | Peak RSS (MiB) | Stdout (bytes) |
| --- | ---: | ---: | ---: |
| `list-500` | 29.537 / 1.617 | — | 4000 / 4000 |
| `tasks-json` | 7.767 / 1.208 | — | 12334 / 12334 |
| `hello` | 12.553 / 1.811 | — | 6 / 6 |
| `file` | 12.966 / 1.879 | — | 16 / 16 |
| `args` | 13.130 / 1.925 | — | 31 / 31 |
| `usage` | 11.776 / 1.775 | — | 19 / 19 |
| `skip-if` | 13.634 / 2.506 | — | 5 / 5 |
| `diamond` | 20.034 / 3.936 | — | 24 / 24 |
| `parallel` | 21.293 / 5.219 | — | 7 / 7 |
| `fresh` | 10.251 / 1.143 | — | 0 / 0 |
| `payload` | 45.064 / 34.042 | — | 19 / 19 |
| `exec-payload` | 38.870 / 32.614 | — | 19 / 19 |
| `upstream-chain` | 64.727 / 7.279 | — | 64 / 64 |
| `pinned-env` | 8.406 / 1.243 | — | 401 / 401 |
| `pinned-ci` | 27.815 / 8.487 | — | 211 / 211 |
| `cold-hello` | 14.416 / 2.034 | — | 6 / 6 |
| `repository-format` | 46.495 / 27.218 | — | 27 / 27 |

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
