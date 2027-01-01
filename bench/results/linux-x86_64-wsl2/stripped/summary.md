# Local mise comparison

Run on 2027-01-01T05:45:57+00:00 with Linux x86_64 and 12 available CPUs.
Each case used 8 warmup and 40 measured pairs.
Each sample launched a new process. CLI state stayed separate for each side and each case.
Cold cases used fresh projects with empty CLI state and cache for each launch. OS caches stayed warm in both modes.
Order alternated. All selected checks passed before and during timing.
Task history settings used each binary's defaults.

| Binary | Version | Size (MiB) |
| --- | --- | ---: |
| Before | `mise 2026.12.19` | 184.19 |
| After | `miseblood 0.1.0` | 3.90 |

## Wall time

Times are in milliseconds. Ratios divide the before median by the after median. Values above 1 favor the after binary.
Intervals use 2,000 paired bootstrap resamples and describe variation in this run. All observations were retained.

| Case | Before p50 | After p50 | Before p95 | After p95 | p50 ratio | 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `version` | 3.931 | 0.777 | 4.293 | 0.843 | 5.06× | 4.84–5.48× |
| `status-json` | 6.559 | 2.247 | 7.104 | 2.613 | 2.92× | 2.77–3.00× |
| `status-100` | 11.576 | 3.625 | 12.427 | 4.041 | 3.19× | 3.09–3.28× |
| `pinned-ls-100` | 14.478 | 4.021 | 15.070 | 4.250 | 3.60× | 3.53–3.70× |
| `shim-node` | 6.706 | 1.920 | 7.258 | 2.229 | 3.49× | 3.34–3.70× |
| `registry` | 7.620 | 1.500 | 8.274 | 1.747 | 5.08× | 4.80–5.33× |
| `search-jq` | 5.987 | 1.239 | 6.575 | 1.406 | 4.83× | 4.61–5.34× |
| `outdated-json` | 5.571 | 0.964 | 6.155 | 1.242 | 5.78× | 5.66–5.97× |
| `list-500` | 28.572 | 1.655 | 29.468 | 2.099 | 17.26× | 16.19–17.80× |
| `tasks-json` | 6.897 | 1.167 | 7.632 | 1.414 | 5.91× | 5.74–6.10× |
| `bare-exec` | 5.304 | 1.465 | 5.858 | 1.770 | 3.62× | 3.41–3.73× |
| `hello` | 12.107 | 2.090 | 12.675 | 2.259 | 5.79× | 5.63–6.01× |
| `diamond` | 19.373 | 4.298 | 20.514 | 4.738 | 4.51× | 4.42–4.61× |
| `fresh` | 10.094 | 1.366 | 10.686 | 1.690 | 7.39× | 6.96–7.69× |
| `payload` | 44.493 | 33.798 | 46.384 | 35.117 | 1.32× | 1.30–1.33× |
| `exec-payload` | 37.947 | 32.459 | 38.695 | 33.498 | 1.17× | 1.16–1.18× |
| `upstream-chain` | 64.030 | 8.030 | 66.075 | 8.605 | 7.97× | 7.83–8.06× |
| `env` | 5.950 | 1.065 | 6.821 | 1.262 | 5.59× | 5.41–5.83× |
| `env-bash` | 5.403 | 0.993 | 5.993 | 1.268 | 5.44× | 5.05–5.63× |
| `which` | 5.607 | 1.063 | 6.096 | 1.212 | 5.27× | 4.91–5.55× |
| `tool-installed` | 7.149 | 1.487 | 7.421 | 1.706 | 4.81× | 4.62–4.92× |
| `config-get` | 4.502 | 1.070 | 4.976 | 1.250 | 4.21× | 3.93–4.47× |
| `pinned-ci` | 26.518 | 8.722 | 27.461 | 9.201 | 3.04× | 2.99–3.09× |
| `cold-hello` | 14.374 | 3.173 | 15.227 | 3.494 | 4.53× | 4.43–4.64× |
| `cold-config-set` | 7.174 | 3.638 | 7.902 | 14.805 | 1.97× | 0.51–2.11× |
| `repository-format` | 34.170 | 18.649 | 36.525 | 19.333 | 1.83× | 1.79–1.85× |

## Direct Python control

Both arms ran `/usr/bin/python3 summarize.py` directly with Python 3.12.3. Neither invoked mise. This A/A check is separate from the CLI comparisons. No child time was subtracted.

| Arm | p50 (ms) | p95 (ms) | CPU (ms) | Peak RSS (MiB) |
| --- | ---: | ---: | ---: | ---: |
| A | 31.246 | 32.423 | 31.160 | — |
| B | 31.179 | 32.085 | 31.087 | — |

## Resource use

Each cell shows before / after medians. CPU includes child work.
This run omitted peak RSS measurements.
Output lengths may differ for the same checked fields. Raw JSON retains stdout and stderr byte counts for every sample.

| Case | CPU (ms) | Peak RSS (MiB) | Stdout (bytes) |
| --- | ---: | ---: | ---: |
| `version` | 4.635 / 0.733 | — | 34 / 55 |
| `status-json` | 7.565 / 2.194 | — | 1137 / 1132 |
| `status-100` | 20.460 / 3.556 | — | 25537 / 25532 |
| `pinned-ls-100` | 23.109 / 3.946 | — | 39183 / 39183 |
| `shim-node` | 7.537 / 1.857 | — | 37 / 37 |
| `registry` | 8.285 / 1.441 | — | 66138 / 66138 |
| `search-jq` | 7.002 / 1.188 | — | 408 / 408 |
| `outdated-json` | 6.141 / 0.911 | — | 177 / 177 |
| `list-500` | 29.328 / 1.587 | — | 4000 / 4000 |
| `tasks-json` | 7.702 / 1.106 | — | 12334 / 12334 |
| `bare-exec` | 6.139 / 1.395 | — | 4 / 4 |
| `hello` | 13.148 / 2.050 | — | 6 / 6 |
| `diamond` | 21.428 / 4.375 | — | 24 / 24 |
| `fresh` | 10.782 / 1.287 | — | 0 / 0 |
| `payload` | 45.571 / 33.773 | — | 19 / 19 |
| `exec-payload` | 38.810 / 32.330 | — | 19 / 19 |
| `upstream-chain` | 67.834 / 8.221 | — | 64 / 64 |
| `env` | 6.880 / 1.015 | — | 146 / 146 |
| `env-bash` | 6.049 / 0.935 | — | 159 / 159 |
| `which` | 6.575 / 1.012 | — | 71 / 71 |
| `tool-installed` | 7.802 / 1.440 | — | 354 / 354 |
| `config-get` | 5.098 / 1.014 | — | 107 / 107 |
| `pinned-ci` | 29.481 / 8.934 | — | 211 / 211 |
| `cold-hello` | 15.451 / 3.139 | — | 6 / 6 |
| `cold-config-set` | 8.163 / 1.475 | — | 0 / 0 |
| `repository-format` | 47.559 / 27.572 | — | 27 / 27 |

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
