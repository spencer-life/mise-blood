# Local mise comparison

Run on 2027-01-01T05:45:05+00:00 with Linux x86_64 and 12 available CPUs.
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
| `version` | 3.810 | 3.770 | 4.537 | 4.031 | 1.01× | 0.99–1.05× |
| `status-json` | 6.399 | 6.471 | 6.844 | 6.864 | 0.99× | 0.96–1.02× |
| `status-100` | 11.357 | 11.586 | 11.945 | 13.267 | 0.98× | 0.96–1.01× |
| `pinned-ls-100` | 14.194 | 14.058 | 15.213 | 14.687 | 1.01× | 1.00–1.03× |
| `shim-node` | 6.687 | 6.598 | 7.294 | 7.301 | 1.01× | 0.98–1.03× |
| `registry` | 7.677 | 7.532 | 7.999 | 8.255 | 1.02× | 0.98–1.04× |
| `search-jq` | 6.152 | 6.152 | 6.543 | 6.725 | 1.00× | 0.97–1.03× |
| `outdated-json` | 5.548 | 5.629 | 6.074 | 6.004 | 0.99× | 0.96–1.01× |
| `list-500` | 28.594 | 28.540 | 29.831 | 30.467 | 1.00× | 0.99–1.01× |
| `tasks-json` | 6.951 | 6.900 | 7.540 | 7.795 | 1.01× | 0.97–1.04× |
| `bare-exec` | 5.227 | 5.284 | 5.764 | 5.814 | 0.99× | 0.95–1.01× |
| `hello` | 11.780 | 11.760 | 12.740 | 12.517 | 1.00× | 0.98–1.02× |
| `diamond` | 19.049 | 19.032 | 19.839 | 19.856 | 1.00× | 0.99–1.01× |
| `fresh` | 9.692 | 9.907 | 11.101 | 10.446 | 0.98× | 0.96–1.00× |
| `payload` | 43.917 | 43.683 | 45.107 | 45.149 | 1.01× | 0.99–1.01× |
| `exec-payload` | 37.412 | 37.459 | 38.252 | 38.394 | 1.00× | 0.99–1.01× |
| `upstream-chain` | 63.551 | 63.567 | 65.842 | 65.339 | 1.00× | 0.99–1.01× |
| `env` | 5.984 | 5.922 | 6.527 | 6.634 | 1.01× | 0.98–1.04× |
| `env-bash` | 5.448 | 5.378 | 5.948 | 5.844 | 1.01× | 0.97–1.04× |
| `which` | 5.678 | 5.679 | 6.049 | 6.278 | 1.00× | 0.95–1.03× |
| `tool-installed` | 6.976 | 7.096 | 7.653 | 7.571 | 0.98× | 0.97–1.00× |
| `config-get` | 4.548 | 4.560 | 5.029 | 5.089 | 1.00× | 0.97–1.02× |
| `pinned-ci` | 26.041 | 26.028 | 27.025 | 27.182 | 1.00× | 0.99–1.01× |
| `cold-hello` | 14.093 | 13.956 | 15.218 | 15.336 | 1.01× | 0.98–1.03× |
| `cold-config-set` | 6.917 | 6.900 | 7.432 | 7.290 | 1.00× | 0.97–1.04× |
| `repository-format` | 33.280 | 33.364 | 35.242 | 34.608 | 1.00× | 0.98–1.02× |

## Direct Python control

Both arms ran `/usr/bin/python3 summarize.py` directly with Python 3.12.3. Neither invoked mise. This A/A check is separate from the CLI comparisons. No child time was subtracted.

| Arm | p50 (ms) | p95 (ms) | CPU (ms) | Peak RSS (MiB) |
| --- | ---: | ---: | ---: | ---: |
| A | 31.287 | 32.264 | 31.184 | — |
| B | 31.366 | 32.182 | 31.245 | — |

## Resource use

Each cell shows before / after medians. CPU includes child work.
This run omitted peak RSS measurements.
Output lengths may differ for the same checked fields. Raw JSON retains stdout and stderr byte counts for every sample.

| Case | CPU (ms) | Peak RSS (MiB) | Stdout (bytes) |
| --- | ---: | ---: | ---: |
| `version` | 4.458 / 4.334 | — | 34 / 34 |
| `status-json` | 7.204 / 7.268 | — | 1137 / 1137 |
| `status-100` | 20.459 / 20.693 | — | 25537 / 25537 |
| `pinned-ls-100` | 22.984 / 22.790 | — | 39183 / 39183 |
| `shim-node` | 7.626 / 7.482 | — | 37 / 37 |
| `registry` | 8.222 / 8.120 | — | 66138 / 66138 |
| `search-jq` | 7.021 / 7.144 | — | 408 / 408 |
| `outdated-json` | 6.140 / 6.215 | — | 177 / 177 |
| `list-500` | 29.422 / 29.560 | — | 4000 / 4000 |
| `tasks-json` | 7.910 / 7.748 | — | 12334 / 12334 |
| `bare-exec` | 6.047 / 6.168 | — | 4 / 4 |
| `hello` | 12.822 / 12.833 | — | 6 / 6 |
| `diamond` | 21.268 / 21.065 | — | 24 / 24 |
| `fresh` | 10.425 / 10.511 | — | 0 / 0 |
| `payload` | 45.079 / 44.829 | — | 19 / 19 |
| `exec-payload` | 38.269 / 38.288 | — | 19 / 19 |
| `upstream-chain` | 67.319 / 67.300 | — | 64 / 64 |
| `env` | 7.107 / 6.842 | — | 146 / 146 |
| `env-bash` | 6.111 / 5.902 | — | 159 / 159 |
| `which` | 6.505 / 6.496 | — | 71 / 71 |
| `tool-installed` | 7.606 / 7.726 | — | 354 / 354 |
| `config-get` | 5.154 / 5.178 | — | 107 / 107 |
| `pinned-ci` | 28.748 / 28.824 | — | 211 / 211 |
| `cold-hello` | 15.154 / 15.068 | — | 6 / 6 |
| `cold-config-set` | 7.849 / 7.685 | — | 0 / 0 |
| `repository-format` | 46.455 / 46.611 | — | 27 / 27 |

## Workloads

Checks cover the named behavior. Task JSON checks selected fields. The pinned project runs local stand-ins for developer tools. No network downloads are measured.

| Case | Project | Arguments | Check |
| --- | --- | --- | --- |
| `version` | Reused | `--version` | one version line |
| `status-json` | Reused | `status --json` | trusted config, pinned Node, two env names and two visible tasks |
| `status-100` | Reused | `status --json` | 100 locked tools with newer versions installed, two tasks and two env names |
| `pinned-ls-100` | Reused | `ls --current --json` | all current version and installation fields for 100 locked tools |
| `shim-node` | Reused | `node --version 'a b' ''` | generated launcher selects Node stand-in, preserves environment and argv |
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
