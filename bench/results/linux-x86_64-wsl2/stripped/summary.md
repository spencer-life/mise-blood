# Local mise comparison

Run on 2027-01-01T03:31:52+00:00 with Linux x86_64 and 12 available CPUs.
Each case used 8 warmup and 40 measured pairs.
Each sample launched a new process. CLI state stayed separate for each side and each case.
Cold cases used fresh projects with empty CLI state and cache for each launch. OS caches stayed warm in both modes.
Order alternated. All selected checks passed before and during timing.
Task history settings used each binary's defaults.

| Binary | Version | Size (MiB) |
| --- | --- | ---: |
| Before | `mise 2026.12.19` | 184.19 |
| After | `mise-blood 0.1.0` | 3.50 |

## Wall time

Times are in milliseconds. Ratios divide the before median by the after median. Values above 1 favor the after binary.
Intervals use 2,000 paired bootstrap resamples and describe variation in this run. All observations were retained.

| Case | Before p50 | After p50 | Before p95 | After p95 | p50 ratio | 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `version` | 3.670 | 0.752 | 4.038 | 0.865 | 4.88× | 4.50–5.27× |
| `registry` | 7.430 | 1.472 | 7.993 | 1.776 | 5.05× | 4.68–5.23× |
| `search-jq` | 5.723 | 1.149 | 6.176 | 1.364 | 4.98× | 4.62–5.33× |
| `outdated-json` | 5.104 | 0.952 | 5.597 | 1.205 | 5.36× | 4.84–5.56× |
| `list-500` | 28.019 | 1.611 | 29.366 | 2.018 | 17.39× | 16.36–18.58× |
| `tasks-json` | 6.309 | 1.192 | 6.853 | 1.362 | 5.29× | 4.90–5.66× |
| `bare-exec` | 4.893 | 1.448 | 5.337 | 1.704 | 3.38× | 3.17–3.55× |
| `hello` | 10.671 | 1.971 | 11.405 | 2.251 | 5.41× | 5.22–5.58× |
| `diamond` | 17.825 | 4.111 | 18.440 | 4.532 | 4.34× | 4.21–4.46× |
| `fresh` | 8.800 | 1.375 | 9.505 | 1.563 | 6.40× | 6.13–6.87× |
| `payload` | 42.493 | 33.510 | 43.724 | 34.699 | 1.27× | 1.25–1.28× |
| `exec-payload` | 37.045 | 32.439 | 38.612 | 33.748 | 1.14× | 1.13–1.16× |
| `upstream-chain` | 60.326 | 7.680 | 62.214 | 8.412 | 7.85× | 7.62–8.02× |
| `env` | 5.451 | 0.994 | 5.841 | 1.212 | 5.48× | 5.24–5.72× |
| `env-bash` | 5.042 | 0.984 | 5.379 | 1.151 | 5.13× | 4.89–5.35× |
| `which` | 5.262 | 1.004 | 5.703 | 1.181 | 5.24× | 4.86–5.46× |
| `tool-installed` | 6.641 | 1.496 | 7.044 | 1.622 | 4.44× | 4.30–4.58× |
| `config-get` | 4.273 | 1.042 | 4.582 | 1.246 | 4.10× | 3.92–4.28× |
| `pinned-ci` | 24.668 | 8.468 | 25.511 | 9.269 | 2.91× | 2.86–2.96× |
| `cold-hello` | 12.986 | 3.086 | 13.537 | 3.299 | 4.21× | 4.10–4.29× |
| `cold-config-set` | 6.629 | 3.486 | 7.233 | 15.086 | 1.90× | 0.75–1.97× |
| `repository-format` | 31.158 | 18.202 | 33.173 | 19.115 | 1.71× | 1.69–1.73× |

## Direct Python control

Both arms ran `/usr/bin/python3 summarize.py` directly with Python 3.12.3. Neither invoked mise. This A/A check is separate from the CLI comparisons. No child time was subtracted.

| Arm | p50 (ms) | p95 (ms) | CPU (ms) | Peak RSS (MiB) |
| --- | ---: | ---: | ---: | ---: |
| A | 31.507 | 32.314 | 31.422 | — |
| B | 31.255 | 32.303 | 31.163 | — |

## Resource use

Each cell shows before / after medians. CPU includes child work.
This run omitted peak RSS measurements.
Output lengths may differ for the same checked fields. Raw JSON retains stdout and stderr byte counts for every sample.

| Case | CPU (ms) | Peak RSS (MiB) | Stdout (bytes) |
| --- | ---: | ---: | ---: |
| `version` | 4.343 / 0.700 | — | 34 / 56 |
| `registry` | 8.139 / 1.419 | — | 66138 / 66138 |
| `search-jq` | 6.721 / 1.085 | — | 408 / 408 |
| `outdated-json` | 5.732 / 0.901 | — | 177 / 177 |
| `list-500` | 29.133 / 1.540 | — | 4000 / 4000 |
| `tasks-json` | 7.197 / 1.140 | — | 12334 / 12334 |
| `bare-exec` | 5.731 / 1.395 | — | 4 / 4 |
| `hello` | 11.614 / 1.947 | — | 6 / 6 |
| `diamond` | 19.901 / 4.196 | — | 24 / 24 |
| `fresh` | 9.503 / 1.326 | — | 0 / 0 |
| `payload` | 43.611 / 33.436 | — | 19 / 19 |
| `exec-payload` | 37.942 / 32.348 | — | 19 / 19 |
| `upstream-chain` | 64.019 / 7.869 | — | 64 / 64 |
| `env` | 6.327 / 0.944 | — | 146 / 146 |
| `env-bash` | 5.637 / 0.923 | — | 159 / 159 |
| `which` | 6.341 / 0.951 | — | 71 / 71 |
| `tool-installed` | 7.277 / 1.448 | — | 354 / 354 |
| `config-get` | 4.963 / 0.985 | — | 107 / 107 |
| `pinned-ci` | 27.413 / 8.678 | — | 211 / 211 |
| `cold-hello` | 13.770 / 3.067 | — | 6 / 6 |
| `cold-config-set` | 7.489 / 1.432 | — | 0 / 0 |
| `repository-format` | 44.636 / 27.168 | — | 27 / 27 |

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
