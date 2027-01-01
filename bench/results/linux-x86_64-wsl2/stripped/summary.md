# Local mise comparison

Run on 2027-01-01T03:49:49+00:00 with Linux x86_64 and 12 available CPUs.
Each case used 8 warmup and 40 measured pairs.
Each sample launched a new process. CLI state stayed separate for each side and each case.
Cold cases used fresh projects with empty CLI state and cache for each launch. OS caches stayed warm in both modes.
Order alternated. All selected checks passed before and during timing.
Task history settings used each binary's defaults.

| Binary | Version | Size (MiB) |
| --- | --- | ---: |
| Before | `mise 2026.12.19` | 184.19 |
| After | `mise-blood 0.1.0` | 3.53 |

## Wall time

Times are in milliseconds. Ratios divide the before median by the after median. Values above 1 favor the after binary.
Intervals use 2,000 paired bootstrap resamples and describe variation in this run. All observations were retained.

| Case | Before p50 | After p50 | Before p95 | After p95 | p50 ratio | 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `version` | 3.634 | 0.788 | 4.004 | 0.851 | 4.61× | 4.50–5.05× |
| `registry` | 7.483 | 1.551 | 8.176 | 1.745 | 4.82× | 4.56–5.09× |
| `search-jq` | 5.736 | 1.131 | 6.199 | 1.355 | 5.07× | 4.61–5.36× |
| `outdated-json` | 5.003 | 0.950 | 5.326 | 1.164 | 5.27× | 4.90–5.45× |
| `list-500` | 28.288 | 1.681 | 29.354 | 1.970 | 16.83× | 16.01–17.98× |
| `tasks-json` | 6.369 | 1.122 | 6.826 | 1.386 | 5.68× | 5.25–5.83× |
| `bare-exec` | 4.902 | 1.446 | 5.517 | 1.666 | 3.39× | 3.23–3.51× |
| `hello` | 10.812 | 2.015 | 11.560 | 2.291 | 5.37× | 5.26–5.61× |
| `diamond` | 17.953 | 4.328 | 18.978 | 4.775 | 4.15× | 4.08–4.29× |
| `fresh` | 8.829 | 1.314 | 9.626 | 1.653 | 6.72× | 6.25–7.08× |
| `payload` | 43.394 | 34.643 | 58.856 | 45.422 | 1.25× | 1.24–1.27× |
| `exec-payload` | 54.896 | 46.116 | 130.752 | 74.502 | 1.19× | 1.00–1.27× |
| `upstream-chain` | 60.569 | 7.563 | 62.173 | 8.165 | 8.01× | 7.86–8.13× |
| `env` | 5.586 | 1.025 | 6.083 | 1.179 | 5.45× | 5.23–5.71× |
| `env-bash` | 5.071 | 0.994 | 5.441 | 1.203 | 5.10× | 4.85–5.45× |
| `which` | 5.258 | 1.022 | 5.841 | 1.236 | 5.15× | 4.72–5.36× |
| `tool-installed` | 6.585 | 1.484 | 7.173 | 1.741 | 4.44× | 4.28–4.65× |
| `config-get` | 4.378 | 1.066 | 4.718 | 1.211 | 4.11× | 3.94–4.30× |
| `pinned-ci` | 24.569 | 8.386 | 25.513 | 8.856 | 2.93× | 2.89–2.97× |
| `cold-hello` | 12.682 | 2.983 | 13.545 | 3.181 | 4.25× | 4.17–4.36× |
| `cold-config-set` | 6.713 | 3.509 | 7.078 | 17.114 | 1.91× | 0.67–2.04× |
| `repository-format` | 31.510 | 18.186 | 33.911 | 19.311 | 1.73× | 1.68–1.77× |

## Direct Python control

Both arms ran `/usr/bin/python3 summarize.py` directly with Python 3.12.3. Neither invoked mise. This A/A check is separate from the CLI comparisons. No child time was subtracted.

| Arm | p50 (ms) | p95 (ms) | CPU (ms) | Peak RSS (MiB) |
| --- | ---: | ---: | ---: | ---: |
| A | 33.449 | 44.621 | 33.308 | — |
| B | 32.242 | 45.569 | 32.157 | — |

## Resource use

Each cell shows before / after medians. CPU includes child work.
This run omitted peak RSS measurements.
Output lengths may differ for the same checked fields. Raw JSON retains stdout and stderr byte counts for every sample.

| Case | CPU (ms) | Peak RSS (MiB) | Stdout (bytes) |
| --- | ---: | ---: | ---: |
| `version` | 4.366 / 0.735 | — | 34 / 56 |
| `registry` | 8.178 / 1.494 | — | 66138 / 66138 |
| `search-jq` | 6.845 / 1.081 | — | 408 / 408 |
| `outdated-json` | 5.633 / 0.887 | — | 177 / 177 |
| `list-500` | 29.047 / 1.613 | — | 4000 / 4000 |
| `tasks-json` | 7.373 / 1.073 | — | 12334 / 12334 |
| `bare-exec` | 5.804 / 1.382 | — | 4 / 4 |
| `hello` | 11.755 / 1.988 | — | 6 / 6 |
| `diamond` | 20.137 / 4.360 | — | 24 / 24 |
| `fresh` | 9.471 / 1.260 | — | 0 / 0 |
| `payload` | 44.410 / 34.561 | — | 19 / 19 |
| `exec-payload` | 45.407 / 41.045 | — | 19 / 19 |
| `upstream-chain` | 64.353 / 7.749 | — | 64 / 64 |
| `env` | 6.581 / 0.972 | — | 146 / 146 |
| `env-bash` | 5.729 / 0.923 | — | 159 / 159 |
| `which` | 6.260 / 0.972 | — | 71 / 71 |
| `tool-installed` | 7.308 / 1.437 | — | 354 / 354 |
| `config-get` | 5.071 / 1.016 | — | 107 / 107 |
| `pinned-ci` | 27.221 / 8.617 | — | 211 / 211 |
| `cold-hello` | 13.684 / 2.974 | — | 6 / 6 |
| `cold-config-set` | 7.652 / 1.420 | — | 0 / 0 |
| `repository-format` | 44.616 / 26.677 | — | 27 / 27 |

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
