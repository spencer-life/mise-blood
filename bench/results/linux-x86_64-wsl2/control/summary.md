# Local mise comparison

Run on 2027-01-01T03:49:06+00:00 with Linux x86_64 and 12 available CPUs.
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
| `version` | 3.750 | 3.850 | 4.133 | 4.219 | 0.97× | 0.95–1.00× |
| `registry` | 7.458 | 7.562 | 7.986 | 8.165 | 0.99× | 0.96–1.02× |
| `search-jq` | 6.053 | 6.184 | 6.738 | 6.759 | 0.98× | 0.95–1.02× |
| `outdated-json` | 5.547 | 5.427 | 5.989 | 6.099 | 1.02× | 0.98–1.04× |
| `list-500` | 28.639 | 28.423 | 31.298 | 31.270 | 1.01× | 0.98–1.02× |
| `tasks-json` | 6.814 | 6.914 | 7.497 | 7.434 | 0.99× | 0.96–1.02× |
| `bare-exec` | 5.233 | 5.185 | 5.763 | 5.652 | 1.01× | 0.98–1.05× |
| `hello` | 11.518 | 11.646 | 12.920 | 12.178 | 0.99× | 0.97–1.02× |
| `diamond` | 18.729 | 18.901 | 19.925 | 19.754 | 0.99× | 0.98–1.01× |
| `fresh` | 9.975 | 9.840 | 10.788 | 10.605 | 1.01× | 0.99–1.04× |
| `payload` | 44.465 | 44.040 | 49.888 | 47.797 | 1.01× | 0.99–1.02× |
| `exec-payload` | 36.923 | 36.906 | 38.752 | 38.479 | 1.00× | 0.99–1.01× |
| `upstream-chain` | 62.422 | 62.591 | 63.969 | 64.524 | 1.00× | 0.99–1.01× |
| `env` | 5.859 | 5.790 | 6.516 | 6.298 | 1.01× | 0.97–1.04× |
| `env-bash` | 5.459 | 5.384 | 5.924 | 6.010 | 1.01× | 1.00–1.05× |
| `which` | 5.758 | 6.039 | 7.454 | 8.423 | 0.95× | 0.90–1.00× |
| `tool-installed` | 6.993 | 7.089 | 7.487 | 7.489 | 0.99× | 0.96–1.01× |
| `config-get` | 4.703 | 4.669 | 5.204 | 5.156 | 1.01× | 0.98–1.03× |
| `pinned-ci` | 25.991 | 26.271 | 27.434 | 28.979 | 0.99× | 0.97–1.00× |
| `cold-hello` | 14.028 | 13.895 | 15.169 | 14.574 | 1.01× | 0.99–1.03× |
| `cold-config-set` | 6.939 | 6.888 | 7.712 | 7.573 | 1.01× | 0.98–1.03× |
| `repository-format` | 32.756 | 33.059 | 34.639 | 34.358 | 0.99× | 0.98–1.00× |

## Direct Python control

Both arms ran `/usr/bin/python3 summarize.py` directly with Python 3.12.3. Neither invoked mise. This A/A check is separate from the CLI comparisons. No child time was subtracted.

| Arm | p50 (ms) | p95 (ms) | CPU (ms) | Peak RSS (MiB) |
| --- | ---: | ---: | ---: | ---: |
| A | 31.490 | 32.865 | 31.369 | — |
| B | 31.391 | 32.578 | 31.288 | — |

## Resource use

Each cell shows before / after medians. CPU includes child work.
This run omitted peak RSS measurements.
Output lengths may differ for the same checked fields. Raw JSON retains stdout and stderr byte counts for every sample.

| Case | CPU (ms) | Peak RSS (MiB) | Stdout (bytes) |
| --- | ---: | ---: | ---: |
| `version` | 4.377 / 4.462 | — | 34 / 34 |
| `registry` | 8.082 / 8.229 | — | 66138 / 66138 |
| `search-jq` | 6.899 / 6.970 | — | 408 / 408 |
| `outdated-json` | 6.103 / 6.074 | — | 177 / 177 |
| `list-500` | 29.544 / 29.389 | — | 4000 / 4000 |
| `tasks-json` | 7.710 / 7.704 | — | 12334 / 12334 |
| `bare-exec` | 6.117 / 6.114 | — | 4 / 4 |
| `hello` | 12.546 / 12.713 | — | 6 / 6 |
| `diamond` | 21.107 / 21.043 | — | 24 / 24 |
| `fresh` | 10.523 / 10.531 | — | 0 / 0 |
| `payload` | 45.671 / 45.154 | — | 19 / 19 |
| `exec-payload` | 37.663 / 37.721 | — | 19 / 19 |
| `upstream-chain` | 66.279 / 66.206 | — | 64 / 64 |
| `env` | 6.827 / 6.787 | — | 146 / 146 |
| `env-bash` | 6.010 / 6.043 | — | 159 / 159 |
| `which` | 6.655 / 7.203 | — | 71 / 71 |
| `tool-installed` | 7.661 / 7.762 | — | 354 / 354 |
| `config-get` | 5.362 / 5.268 | — | 107 / 107 |
| `pinned-ci` | 28.617 / 29.093 | — | 211 / 211 |
| `cold-hello` | 14.987 / 15.056 | — | 6 / 6 |
| `cold-config-set` | 7.889 / 7.708 | — | 0 / 0 |
| `repository-format` | 46.258 / 46.282 | — | 27 / 27 |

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
