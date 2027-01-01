# Local mise comparison

Run on 2027-01-01T03:48:27+00:00 with Linux x86_64 and 12 available CPUs.
Each case used 8 warmup and 50 measured pairs.
Each sample launched a new process. CLI state stayed separate for each side and each case.
Cold cases used fresh projects with empty CLI state and cache for each launch. OS caches stayed warm in both modes.
Order alternated. All selected checks passed before and during timing.
Both sides used `MISE_TASK_HISTORY=0` with a check for history writes.

| Binary | Version | Size (MiB) |
| --- | --- | ---: |
| Before | `mise 2026.12.19` | 232.28 |
| After | `mise-blood 0.1.0` | 3.53 |

## Wall time

Times are in milliseconds. Ratios divide the before median by the after median. Values above 1 favor the after binary.
Intervals use 2,000 paired bootstrap resamples and describe variation in this run. All observations were retained.

| Case | Before p50 | After p50 | Before p95 | After p95 | p50 ratio | 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `list-500` | 28.509 | 1.643 | 30.948 | 1.984 | 17.36× | 16.22–18.17× |
| `tasks-json` | 6.776 | 1.125 | 7.478 | 1.407 | 6.02× | 5.48–6.23× |
| `hello` | 11.403 | 1.779 | 12.343 | 2.042 | 6.41× | 6.16–6.54× |
| `file` | 11.544 | 1.787 | 12.582 | 2.028 | 6.46× | 6.08–6.63× |
| `args` | 11.304 | 1.817 | 12.033 | 2.041 | 6.22× | 6.09–6.44× |
| `usage` | 10.329 | 1.731 | 10.836 | 2.012 | 5.97× | 5.82–6.11× |
| `skip-if` | 12.060 | 2.365 | 12.778 | 2.612 | 5.10× | 4.96–5.19× |
| `diamond` | 17.775 | 3.747 | 18.720 | 4.173 | 4.74× | 4.64–4.93× |
| `parallel` | 45.725 | 33.790 | 46.911 | 34.286 | 1.35× | 1.35–1.36× |
| `fresh` | 9.595 | 1.269 | 10.410 | 1.429 | 7.56× | 7.20–7.93× |
| `payload` | 43.178 | 33.383 | 45.343 | 35.355 | 1.29× | 1.29–1.31× |
| `exec-payload` | 37.423 | 32.416 | 39.997 | 33.804 | 1.15× | 1.14–1.17× |
| `upstream-chain` | 59.923 | 6.937 | 61.833 | 7.431 | 8.64× | 8.48–8.74× |
| `pinned-env` | 6.649 | 1.232 | 7.565 | 1.431 | 5.40× | 5.24–5.67× |
| `pinned-ci` | 24.784 | 8.077 | 25.816 | 8.721 | 3.07× | 3.00–3.11× |
| `cold-hello` | 13.185 | 1.957 | 14.663 | 2.336 | 6.74× | 6.48–7.04× |
| `repository-format` | 32.464 | 17.974 | 33.778 | 19.150 | 1.81× | 1.78–1.83× |

## Direct Python control

Both arms ran `/usr/bin/python3 summarize.py` directly with Python 3.12.3. Neither invoked mise. This A/A check is separate from the CLI comparisons. No child time was subtracted.

| Arm | p50 (ms) | p95 (ms) | CPU (ms) | Peak RSS (MiB) |
| --- | ---: | ---: | ---: | ---: |
| A | 31.503 | 33.699 | 31.368 | — |
| B | 31.416 | 33.639 | 31.334 | — |

## Resource use

Each cell shows before / after medians. CPU includes child work.
This run omitted peak RSS measurements.
Output lengths may differ for the same checked fields. Raw JSON retains stdout and stderr byte counts for every sample.

| Case | CPU (ms) | Peak RSS (MiB) | Stdout (bytes) |
| --- | ---: | ---: | ---: |
| `list-500` | 29.479 / 1.591 | — | 4000 / 4000 |
| `tasks-json` | 7.700 / 1.071 | — | 12334 / 12334 |
| `hello` | 12.396 / 1.756 | — | 6 / 6 |
| `file` | 12.595 / 1.776 | — | 16 / 16 |
| `args` | 12.514 / 1.798 | — | 31 / 31 |
| `usage` | 11.416 / 1.718 | — | 19 / 19 |
| `skip-if` | 13.229 / 2.369 | — | 5 / 5 |
| `diamond` | 19.869 / 3.821 | — | 24 / 24 |
| `parallel` | 20.819 / 5.106 | — | 7 / 7 |
| `fresh` | 10.307 / 1.207 | — | 0 / 0 |
| `payload` | 44.405 / 33.357 | — | 19 / 19 |
| `exec-payload` | 38.285 / 32.222 | — | 19 / 19 |
| `upstream-chain` | 63.528 / 7.144 | — | 64 / 64 |
| `pinned-env` | 8.138 / 1.177 | — | 401 / 401 |
| `pinned-ci` | 27.488 / 8.332 | — | 211 / 211 |
| `cold-hello` | 14.171 / 1.935 | — | 6 / 6 |
| `repository-format` | 45.850 / 26.800 | — | 27 / 27 |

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
