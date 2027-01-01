# Local mise comparison

Run on 2027-01-01T03:31:10+00:00 with Linux x86_64 and 12 available CPUs.
Each case used 8 warmup and 40 measured pairs.
Each sample launched a new process. CLI state stayed separate for each side and each case.
Cold cases used fresh projects with empty CLI state and cache for each launch. OS caches stayed warm in both modes.
Order alternated. All selected checks passed before and during timing.
Task history settings used each binary's defaults.

| Binary | Version | Size (MiB) |
| --- | --- | ---: |
| Before | `mise 2026.12.19` | 232.28 |
| After | `mise 2026.12.19` | 232.28 |

## Wall time

Times are in milliseconds. Ratios divide the before median by the after median. Values above 1 favor the after binary.
Intervals use 2,000 paired bootstrap resamples and describe variation in this run. All observations were retained.

| Case | Before p50 | After p50 | Before p95 | After p95 | p50 ratio | 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `version` | 3.768 | 3.726 | 4.112 | 4.165 | 1.01× | 0.97–1.03× |
| `registry` | 7.679 | 7.637 | 8.260 | 8.237 | 1.01× | 0.99–1.03× |
| `search-jq` | 6.124 | 5.979 | 6.723 | 6.607 | 1.02× | 0.98–1.05× |
| `outdated-json` | 5.487 | 5.518 | 6.104 | 5.794 | 0.99× | 0.98–1.01× |
| `list-500` | 28.415 | 28.589 | 29.868 | 29.425 | 0.99× | 0.98–1.00× |
| `tasks-json` | 6.861 | 6.843 | 7.474 | 7.452 | 1.00× | 0.97–1.03× |
| `bare-exec` | 5.011 | 5.208 | 5.580 | 5.759 | 0.96× | 0.93–1.02× |
| `hello` | 11.597 | 11.656 | 12.143 | 12.381 | 0.99× | 0.98–1.02× |
| `diamond` | 18.632 | 18.830 | 19.342 | 19.522 | 0.99× | 0.98–1.00× |
| `fresh` | 9.803 | 9.783 | 10.664 | 10.224 | 1.00× | 0.98–1.02× |
| `payload` | 43.699 | 43.814 | 45.019 | 45.243 | 1.00× | 0.99–1.01× |
| `exec-payload` | 37.109 | 37.297 | 39.077 | 38.919 | 0.99× | 0.98–1.01× |
| `upstream-chain` | 62.831 | 62.190 | 64.402 | 65.259 | 1.01× | 1.00–1.02× |
| `env` | 5.836 | 5.888 | 6.987 | 6.443 | 0.99× | 0.94–1.02× |
| `env-bash` | 5.275 | 5.319 | 5.891 | 5.878 | 0.99× | 0.96–1.03× |
| `which` | 5.519 | 5.440 | 6.043 | 5.825 | 1.01× | 0.98–1.04× |
| `tool-installed` | 6.918 | 6.765 | 7.294 | 7.468 | 1.02× | 1.00–1.04× |
| `config-get` | 4.596 | 4.575 | 5.010 | 5.010 | 1.00× | 0.97–1.04× |
| `pinned-ci` | 25.988 | 25.898 | 26.607 | 27.152 | 1.00× | 0.99–1.02× |
| `cold-hello` | 13.887 | 13.632 | 14.592 | 15.158 | 1.02× | 0.99–1.04× |
| `cold-config-set` | 6.813 | 6.775 | 7.631 | 7.324 | 1.01× | 0.98–1.03× |
| `repository-format` | 32.492 | 32.815 | 34.108 | 33.806 | 0.99× | 0.98–1.00× |

## Direct Python control

Both arms ran `/usr/bin/python3 summarize.py` directly with Python 3.12.3. Neither invoked mise. This A/A check is separate from the CLI comparisons. No child time was subtracted.

| Arm | p50 (ms) | p95 (ms) | CPU (ms) | Peak RSS (MiB) |
| --- | ---: | ---: | ---: | ---: |
| A | 31.214 | 32.717 | 31.130 | — |
| B | 31.431 | 32.497 | 31.341 | — |

## Resource use

Each cell shows before / after medians. CPU includes child work.
This run omitted peak RSS measurements.
Output lengths may differ for the same checked fields. Raw JSON retains stdout and stderr byte counts for every sample.

| Case | CPU (ms) | Peak RSS (MiB) | Stdout (bytes) |
| --- | ---: | ---: | ---: |
| `version` | 4.392 / 4.348 | — | 34 / 34 |
| `registry` | 8.278 / 8.254 | — | 66138 / 66138 |
| `search-jq` | 6.972 / 6.875 | — | 408 / 408 |
| `outdated-json` | 6.069 / 6.124 | — | 177 / 177 |
| `list-500` | 29.553 / 29.536 | — | 4000 / 4000 |
| `tasks-json` | 7.645 / 7.697 | — | 12334 / 12334 |
| `bare-exec` | 5.900 / 5.976 | — | 4 / 4 |
| `hello` | 12.697 / 12.685 | — | 6 / 6 |
| `diamond` | 20.806 / 20.838 | — | 24 / 24 |
| `fresh` | 10.358 / 10.418 | — | 0 / 0 |
| `payload` | 44.741 / 44.902 | — | 19 / 19 |
| `exec-payload` | 37.954 / 38.151 | — | 19 / 19 |
| `upstream-chain` | 66.589 / 66.035 | — | 64 / 64 |
| `env` | 6.612 / 6.849 | — | 146 / 146 |
| `env-bash` | 5.877 / 5.940 | — | 159 / 159 |
| `which` | 6.369 / 6.438 | — | 71 / 71 |
| `tool-installed` | 7.533 / 7.381 | — | 354 / 354 |
| `config-get` | 5.193 / 5.181 | — | 107 / 107 |
| `pinned-ci` | 28.685 / 28.417 | — | 211 / 211 |
| `cold-hello` | 14.858 / 14.662 | — | 6 / 6 |
| `cold-config-set` | 7.775 / 7.832 | — | 0 / 0 |
| `repository-format` | 45.709 / 46.035 | — | 27 / 27 |

## Workloads

Checks cover the named behavior. Task JSON checks selected fields. The pinned project runs local stand-ins for developer tools. No network downloads are measured.

| Case | Project | Arguments | Check |
| --- | --- | --- | --- |
| `version` | Reused | `--version` | one version line |
| `registry` | Reused | `registry` | 1,106 registry rows |
| `search-jq` | Reused | `search jq` | five ranked results and URLs |
| `outdated-json` | Reused | `outdated --json node@27.1.0` | missing exact request and argument source |
| `list-500` | Reused | `tasks --name-only` | 500 names in order |
| `tasks-json` | Reused | `tasks --json` | 12 task records |
| `bare-exec` | Reused | `--no-config exec -- /usr/bin/printf 'ran\n'` | absolute executable, marker and failure propagation |
| `hello` | Reused | `run -q hello` | single shell output |
| `diamond` | Reused | `run -q -j 1 finish` | shared dep once |
| `fresh` | Reused | `run -q fresh` | up-to-date output skipped |
| `payload` | Reused | `run -q payload` | environment and sum of 20,000 JSON records |
| `exec-payload` | Reused | `exec -- python3 summarize.py` | same environment and JSON sum via exec |
| `upstream-chain` | Reused | `run -q --skip-tools -j 1 build:step8` | eight upstream tasks in order |
| `env` | Reused | `env --json` | local env and PATH |
| `env-bash` | Reused | `env --shell bash` | quoted exports, removal and PATH order |
| `which` | Reused | `which node` | executable path |
| `tool-installed` | Reused | `tool node --installed` | 48 installed Node versions in numeric order |
| `config-get` | Reused | `config get tools` | complete tools table |
| `pinned-ci` | Reused | `run -q -j 1 ci` | four tasks, five mock tool calls and final join |
| `cold-hello` | First use | `run -q hello` | single shell output |
| `cold-config-set` | First use | `config set env.BENCH_MODE 'team review'` | change one value, verify bytes and read back |
| `repository-format` | Reused | `run -q format:check` | Ruff and Taplo, unchanged inputs |
