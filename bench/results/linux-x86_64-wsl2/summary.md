# Local mise comparison

Run on 2027-01-01T03:26:37+00:00 with Linux x86_64 and 12 available CPUs.
Each case used 8 warmup and 60 measured pairs.
Each sample launched a new process. CLI state stayed separate for each side and each case.
Cold cases used fresh projects and CLI state. Only the local install case preloaded a cached archive. OS caches stayed warm.
Order alternated. All selected checks passed before and during timing.
Task history settings used each binary's defaults.

| Binary | Version | Size (MiB) |
| --- | --- | ---: |
| Before | `mise 2026.12.19` | 232.28 |
| After | `mise-blood 0.1.0` | 3.50 |

## Wall time

Times are in milliseconds. Ratios divide the before median by the after median. Values above 1 favor the after binary.
Intervals use 2,000 paired bootstrap resamples and describe variation in this run. All observations were retained.

| Case | Before p50 | After p50 | Before p95 | After p95 | p50 ratio | 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `version` | 3.826 | 0.728 | 4.098 | 0.871 | 5.26× | 4.94–5.48× |
| `registry-node` | 4.093 | 0.955 | 4.440 | 1.050 | 4.28× | 4.15–4.62× |
| `registry` | 7.447 | 1.535 | 8.269 | 1.951 | 4.85× | 4.51–5.19× |
| `registry-json` | 6.030 | 2.514 | 6.494 | 2.830 | 2.40× | 2.32–2.45× |
| `search-jq` | 6.047 | 1.170 | 6.529 | 1.335 | 5.17× | 4.87–5.46× |
| `backends` | 4.066 | 0.881 | 4.469 | 1.090 | 4.61× | 4.27–4.76× |
| `latest-installed` | 5.334 | 1.032 | 5.721 | 1.220 | 5.17× | 4.83–5.53× |
| `outdated-json` | 5.503 | 0.954 | 5.951 | 1.165 | 5.77× | 5.53–5.98× |
| `upgrade-preview` | 5.719 | 0.993 | 6.177 | 1.160 | 5.76× | 5.55–6.12× |
| `list` | 6.587 | 1.056 | 7.251 | 1.199 | 6.24× | 5.93–6.55× |
| `list-500` | 28.584 | 1.604 | 29.796 | 1.965 | 17.82× | 16.17–18.48× |
| `upstream-list` | 12.220 | 1.182 | 12.937 | 1.432 | 10.34× | 9.88–10.87× |
| `tasks-json` | 6.836 | 1.162 | 7.510 | 1.410 | 5.88× | 5.55–6.10× |
| `history` | 7.111 | 2.098 | 7.794 | 2.495 | 3.39× | 3.21–3.59× |
| `vars` | 7.092 | 1.008 | 7.707 | 1.189 | 7.04× | 6.62–7.41× |
| `bare-exec` | 5.150 | 1.430 | 5.593 | 1.780 | 3.60× | 3.47–3.72× |
| `path-exec` | 5.339 | 1.450 | 5.682 | 1.692 | 3.68× | 3.47–3.85× |
| `info` | 6.918 | 1.154 | 7.642 | 1.348 | 5.99× | 5.76–6.40× |
| `graph` | 6.988 | 1.109 | 7.665 | 1.248 | 6.30× | 6.04–6.81× |
| `hello` | 11.770 | 2.036 | 12.457 | 2.281 | 5.78× | 5.66–5.96× |
| `file` | 11.977 | 2.044 | 12.611 | 2.343 | 5.86× | 5.67–5.95× |
| `args` | 11.885 | 2.014 | 12.715 | 2.439 | 5.90× | 5.77–6.08× |
| `usage` | 10.695 | 1.894 | 11.557 | 2.238 | 5.65× | 5.46–5.84× |
| `dry-run` | 9.340 | 1.091 | 10.143 | 1.247 | 8.56× | 8.25–9.00× |
| `skip-if` | 12.863 | 2.681 | 13.511 | 3.005 | 4.80× | 4.73–4.88× |
| `diamond` | 19.035 | 4.183 | 19.726 | 4.659 | 4.55× | 4.41–4.61× |
| `parallel` | 46.536 | 34.175 | 47.669 | 34.585 | 1.36× | 1.36–1.37× |
| `fresh` | 9.732 | 1.318 | 10.492 | 1.632 | 7.38× | 6.88–7.70× |
| `payload` | 43.629 | 33.692 | 45.527 | 36.164 | 1.29× | 1.29–1.31× |
| `exec-payload` | 37.121 | 32.228 | 38.600 | 33.793 | 1.15× | 1.14–1.16× |
| `upstream-chain` | 62.169 | 7.674 | 64.375 | 8.253 | 8.10× | 7.92–8.22× |
| `env` | 5.878 | 1.031 | 6.378 | 1.246 | 5.70× | 5.24–5.85× |
| `env-template` | 5.494 | 0.986 | 6.051 | 1.181 | 5.57× | 5.24–5.79× |
| `env-bash` | 5.386 | 1.014 | 6.109 | 1.209 | 5.31× | 5.04–5.62× |
| `nested-env` | 6.801 | 1.132 | 7.398 | 1.313 | 6.01× | 5.74–6.49× |
| `where` | 5.535 | 0.998 | 6.027 | 1.211 | 5.55× | 5.26–5.78× |
| `which` | 5.541 | 0.979 | 5.983 | 1.209 | 5.66× | 5.13–5.84× |
| `current` | 5.505 | 1.058 | 5.929 | 1.215 | 5.20× | 4.90–5.43× |
| `version-file` | 6.716 | 1.189 | 7.160 | 1.347 | 5.65× | 5.40–6.03× |
| `settings-local` | 4.657 | 1.051 | 5.126 | 1.193 | 4.43× | 4.23–4.70× |
| `bin-paths` | 5.573 | 1.024 | 6.021 | 1.226 | 5.44× | 5.15–5.70× |
| `tool-installed` | 6.973 | 1.489 | 7.419 | 1.636 | 4.68× | 4.57–4.81× |
| `tool-json` | 7.010 | 1.465 | 7.536 | 1.615 | 4.79× | 4.69–4.84× |
| `ls` | 5.701 | 1.049 | 6.232 | 1.206 | 5.43× | 5.17–5.78× |
| `exec` | 6.414 | 1.456 | 7.090 | 1.792 | 4.40× | 4.09–4.55× |
| `validate` | 9.718 | 1.098 | 10.389 | 1.255 | 8.85× | 8.56–9.33× |
| `validate-500` | 174.179 | 1.665 | 177.526 | 2.106 | 104.59× | 101.54–107.99× |
| `config-list` | 6.130 | 0.973 | 6.650 | 1.141 | 6.30× | 5.82–6.51× |
| `config-get` | 4.544 | 1.044 | 5.004 | 1.183 | 4.35× | 4.22–4.55× |
| `fmt-stdin` | 4.810 | 0.985 | 5.166 | 1.122 | 4.89× | 4.75–5.01× |
| `pinned-ls` | 6.437 | 1.234 | 6.868 | 1.438 | 5.21× | 5.08–5.32× |
| `pinned-env` | 6.620 | 1.230 | 7.040 | 1.389 | 5.38× | 5.25–5.80× |
| `pinned-bins` | 6.277 | 1.293 | 6.897 | 1.577 | 4.85× | 4.72–5.03× |
| `pinned-check` | 6.036 | 1.185 | 6.576 | 1.392 | 5.09× | 4.87–5.40× |
| `pinned-ci` | 26.086 | 8.607 | 27.179 | 9.027 | 3.03× | 3.00–3.07× |
| `cold-list-500` | 29.975 | 1.930 | 30.941 | 2.172 | 15.53× | 15.21–15.83× |
| `cold-hello` | 14.013 | 3.124 | 14.712 | 3.531 | 4.48× | 4.37–4.57× |
| `cold-pinned-env` | 7.927 | 1.425 | 8.583 | 1.586 | 5.56× | 5.44–5.74× |
| `cold-pinned-check` | 7.151 | 1.414 | 7.681 | 1.640 | 5.06× | 4.96–5.18× |
| `cold-pinned-ci` | 28.457 | 9.636 | 29.079 | 10.156 | 2.95× | 2.91–2.98× |
| `cold-config-set` | 7.034 | 4.605 | 7.586 | 6.274 | 1.53× | 1.43–1.60× |
| `cold-use-pin` | 31.783 | 5.021 | 33.836 | 7.060 | 6.33× | 6.11–6.85× |
| `repository-format` | 33.008 | 18.245 | 34.014 | 19.923 | 1.81× | 1.79–1.83× |
| `cold-install-archive` | 34.971 | 4.975 | 37.561 | 5.449 | 7.03× | 6.89–7.21× |

## Direct Python control

Both arms ran `/usr/bin/python3 summarize.py` directly with Python 3.12.3. Neither invoked mise. This A/A check is separate from the CLI comparisons. No child time was subtracted.

| Arm | p50 (ms) | p95 (ms) | CPU (ms) | Peak RSS (MiB) |
| --- | ---: | ---: | ---: | ---: |
| A | 31.051 | 31.912 | 30.951 | 10.95 |
| B | 31.064 | 32.184 | 30.971 | 10.95 |

## Resource use

Each cell shows before / after medians. CPU includes child work.
Peak RSS came from 5 separate pairs per case using GNU time.
Output lengths may differ for the same checked fields. Raw JSON retains stdout and stderr byte counts for every sample.

| Case | CPU (ms) | Peak RSS (MiB) | Stdout (bytes) |
| --- | ---: | ---: | ---: |
| `version` | 4.418 / 0.675 | 13.19 / 3.26 | 34 / 56 |
| `registry-node` | 5.046 / 0.885 | 14.51 / 3.95 | 10 / 10 |
| `registry` | 8.156 / 1.479 | 16.99 / 4.26 | 66138 / 66138 |
| `registry-json` | 6.977 / 2.457 | 16.37 / 5.26 | 271157 / 271157 |
| `search-jq` | 6.883 / 1.102 | 21.25 / 4.14 | 408 / 408 |
| `backends` | 4.709 / 0.825 | 14.38 / 3.76 | 110 / 110 |
| `latest-installed` | 5.960 / 0.962 | 19.10 / 4.64 | 8 / 8 |
| `outdated-json` | 6.136 / 0.899 | 25.56 / 4.26 | 177 / 177 |
| `upgrade-preview` | 6.351 / 0.938 | 26.34 / 4.26 | 26 / 26 |
| `list` | 7.573 / 1.006 | 25.81 / 4.39 | 87 / 87 |
| `list-500` | 29.438 / 1.545 | 23.83 / 4.94 | 4000 / 4000 |
| `upstream-list` | 15.367 / 1.120 | 39.31 / 4.51 | 548 / 548 |
| `tasks-json` | 7.766 / 1.110 | 27.80 / 4.51 | 12334 / 12334 |
| `history` | 8.105 / 2.040 | 21.43 / 4.64 | 18309 / 18309 |
| `vars` | 7.972 / 0.952 | 21.11 / 4.39 | 2183 / 2183 |
| `bare-exec` | 6.047 / 1.369 | 20.25 / 4.13 | 4 / 4 |
| `path-exec` | 6.135 / 1.377 | 21.00 / 4.07 | 21 / 21 |
| `info` | 7.796 / 1.099 | 30.84 / 4.44 | 1444 / 1444 |
| `graph` | 7.889 / 1.058 | 31.41 / 4.51 | 173 / 172 |
| `hello` | 12.784 / 2.016 | 47.32 / 4.94 | 6 / 6 |
| `file` | 12.983 / 2.019 | 47.43 / 5.01 | 16 / 16 |
| `args` | 12.927 / 1.997 | 47.38 / 4.94 | 31 / 31 |
| `usage` | 12.052 / 1.875 | 46.09 / 4.88 | 19 / 19 |
| `dry-run` | 10.120 / 1.039 | 42.34 / 4.70 | 0 / 0 |
| `skip-if` | 14.171 / 2.702 | 45.75 / 5.01 | 5 / 5 |
| `diamond` | 21.091 / 4.256 | 48.93 / 4.95 | 24 / 24 |
| `parallel` | 22.083 / 5.544 | 48.54 / 4.89 | 7 / 7 |
| `fresh` | 10.405 / 1.266 | 44.30 / 4.82 | 0 / 0 |
| `payload` | 44.782 / 33.653 | 47.63 / 10.94 | 19 / 19 |
| `exec-payload` | 37.986 / 32.140 | 24.80 / 10.95 | 19 / 19 |
| `upstream-chain` | 65.906 / 7.896 | 59.15 / 5.45 | 64 / 64 |
| `env` | 6.811 / 0.970 | 22.24 / 4.76 | 146 / 146 |
| `env-template` | 6.415 / 0.937 | 21.12 / 4.76 | 142 / 142 |
| `env-bash` | 6.092 / 0.945 | 21.12 / 4.64 | 159 / 159 |
| `nested-env` | 7.757 / 1.050 | 23.51 / 4.76 | 153 / 153 |
| `where` | 6.390 / 0.943 | 18.63 / 4.89 | 62 / 62 |
| `which` | 6.422 / 0.924 | 18.75 / 4.64 | 71 / 71 |
| `current` | 6.341 / 0.996 | 17.88 / 4.64 | 8 / 8 |
| `version-file` | 7.639 / 1.143 | 28.88 / 4.70 | 8 / 8 |
| `settings-local` | 5.620 / 0.998 | 19.51 / 4.64 | 62 / 62 |
| `bin-paths` | 6.231 / 0.968 | 19.22 / 4.70 | 70 / 70 |
| `tool-installed` | 7.593 / 1.433 | 23.32 / 4.89 | 354 / 354 |
| `tool-json` | 7.611 / 1.417 | 23.32 / 4.89 | 1286 / 1286 |
| `ls` | 6.278 / 1.000 | 20.32 / 4.70 | 352 / 352 |
| `exec` | 7.292 / 1.374 | 26.48 / 4.64 | 22 / 22 |
| `validate` | 10.722 / 1.034 | 35.19 / 4.32 | 42 / 42 |
| `validate-500` | 175.252 / 1.605 | 38.95 / 5.01 | 43 / 43 |
| `config-list` | 7.049 / 0.911 | 19.25 / 4.39 | 269 / 269 |
| `config-get` | 5.195 / 0.986 | 18.32 / 4.20 | 107 / 107 |
| `fmt-stdin` | 5.572 / 0.935 | 17.80 / 3.88 | 4362 / 4362 |
| `pinned-ls` | 7.521 / 1.183 | 27.88 / 4.76 | 1520 / 1520 |
| `pinned-env` | 8.055 / 1.176 | 28.96 / 4.82 | 401 / 401 |
| `pinned-bins` | 7.378 / 1.246 | 27.73 / 4.82 | 832 / 832 |
| `pinned-check` | 6.926 / 1.132 | 25.48 / 4.51 | 0 / 0 |
| `pinned-ci` | 28.864 / 8.838 | 51.12 / 4.95 | 211 / 211 |
| `cold-list-500` | 30.804 / 1.873 | 23.83 / 4.89 | 4000 / 4000 |
| `cold-hello` | 15.098 / 3.107 | 47.09 / 4.94 | 6 / 6 |
| `cold-pinned-env` | 9.510 / 1.372 | 29.06 / 4.76 | 405 / 405 |
| `cold-pinned-check` | 8.104 / 1.354 | 25.49 / 4.64 | 0 / 0 |
| `cold-pinned-ci` | 31.211 / 9.824 | 50.71 / 4.82 | 211 / 211 |
| `cold-config-set` | 7.932 / 1.413 | 20.69 / 4.44 | 0 / 0 |
| `cold-use-pin` | 29.182 / 1.659 | 44.67 / 4.70 | 0 / 0 |
| `repository-format` | 46.582 / 27.143 | 56.71 / 15.25 | 27 / 27 |
| `cold-install-archive` | 28.800 / 5.019 | 47.54 / 4.76 | 0 / 0 |

## Workloads

Checks cover the named behavior. Task JSON checks selected fields. The pinned project runs local stand-ins for developer tools. No network downloads are measured.

| Case | Project | Arguments | Check |
| --- | --- | --- | --- |
| `version` | Reused | `--version` | one version line |
| `registry-node` | Reused | `registry node` | core:node |
| `registry` | Reused | `registry` | 1,106 registry rows |
| `registry-json` | Reused | `registry --json` | 1,106 registry records |
| `search-jq` | Reused | `search jq` | five ranked results and URLs |
| `backends` | Reused | `backends` | all built-in backend names |
| `latest-installed` | Reused | `latest -i node` | latest installed Node version |
| `outdated-json` | Reused | `outdated --json node@27.1.0` | missing exact request and argument source |
| `upgrade-preview` | Reused | `upgrade --dry-run node@27.1.0` | one missing install in a read-only preview |
| `list` | Reused | `tasks --name-only` | all 12 names in order |
| `list-500` | Reused | `tasks --name-only` | 500 names in order |
| `upstream-list` | Reused | `tasks --name-only` | 47 upstream names |
| `tasks-json` | Reused | `tasks --json` | 12 task records |
| `history` | Reused | `tasks history --summary --json` | 100 tasks with ten recorded runs each |
| `vars` | Reused | `vars --json` | 100 configuration variables |
| `bare-exec` | Reused | `--no-config exec -- /usr/bin/printf 'ran\n'` | absolute executable, marker and failure propagation |
| `path-exec` | Reused | `--no-config exec -- printf '<%s>\n' 'two words' 'x$y' ''` | PATH lookup, literal arguments and disabled config |
| `info` | Reused | `tasks info start --json` | task metadata |
| `graph` | Reused | `tasks deps finish --dot` | 4 graph edges |
| `hello` | Reused | `run -q hello` | single shell output |
| `file` | Reused | `run -q hello-file` | file task output |
| `args` | Reused | `run -q args -- 'a b' 'x$y'` | env and quoting |
| `usage` | Reused | `run -q greet -- 'Ada Lovelace' --language es` | quoted positional and validated choice flag |
| `dry-run` | Reused | `run --dry-run --no-timings -j 1 build` | ordered plan, neither command writes |
| `skip-if` | Reused | `run -q finish` | condition runs once, task skipped, dependent runs |
| `diamond` | Reused | `run -q -j 1 finish` | shared dep once |
| `parallel` | Reused | `run -q -j 2 --output interleave parallel` | two overlapping 30 ms workers |
| `fresh` | Reused | `run -q fresh` | up-to-date output skipped |
| `payload` | Reused | `run -q payload` | environment and sum of 20,000 JSON records |
| `exec-payload` | Reused | `exec -- python3 summarize.py` | same environment and JSON sum via exec |
| `upstream-chain` | Reused | `run -q --skip-tools -j 1 build:step8` | eight upstream tasks in order |
| `env` | Reused | `env --json` | local env and PATH |
| `env-template` | Reused | `env --json` | defaults, project variables, filters and joined paths |
| `env-bash` | Reused | `env --shell bash` | quoted exports, removal and PATH order |
| `nested-env` | Reused | `-C sub env --json` | layered env and PATH |
| `where` | Reused | `where node` | install directory |
| `which` | Reused | `which node` | executable path |
| `current` | Reused | `current node` | active version |
| `version-file` | Reused | `current node` | Node from .nvmrc |
| `settings-local` | Reused | `settings ls --local --json` | explicit version reader settings |
| `bin-paths` | Reused | `bin-paths` | bin directory |
| `tool-installed` | Reused | `tool node --installed` | 48 installed Node versions in numeric order |
| `tool-json` | Reused | `tool node --json` | full Node record with 48 installs, source and backend metadata |
| `ls` | Reused | `ls --current --json` | active installation |
| `exec` | Reused | `exec -- node ping` | tool, arg and env |
| `validate` | Reused | `tasks validate` | validate 12 tasks |
| `validate-500` | Reused | `tasks validate` | validate 500 tasks |
| `config-list` | Reused | `-C sub config ls --json` | both source records in precedence order |
| `config-get` | Reused | `config get tools` | complete tools table |
| `fmt-stdin` | Reused | `fmt --stdin` | 48 tables from stdin, exact bytes and TOML values |
| `pinned-ls` | Reused | `ls --current --json` | all four lock selections and source metadata |
| `pinned-env` | Reused | `env --json` | four pinned paths and profile |
| `pinned-bins` | Reused | `bin-paths --bin-names --json` | five executable records including a symlink |
| `pinned-check` | Reused | `install --dry-run` | all tools present, unchanged project and install tree |
| `pinned-ci` | Reused | `run -q -j 1 ci` | four tasks, five mock tool calls and final join |
| `cold-list-500` | First use | `tasks --name-only` | 500 names in order |
| `cold-hello` | First use | `run -q hello` | single shell output |
| `cold-pinned-env` | First use | `env --json` | four pinned paths and profile |
| `cold-pinned-check` | First use | `install --dry-run` | all tools present, unchanged project and install tree |
| `cold-pinned-ci` | First use | `run -q -j 1 ci` | four tasks, five mock tool calls and final join |
| `cold-config-set` | First use | `config set env.BENCH_MODE 'team review'` | change one value, verify bytes and read back |
| `cold-use-pin` | First use | `use -q --pin node@26.15.0` | change existing pin, verify resolution. Rust also rebuilds links |
| `repository-format` | Reused | `run -q format:check` | Ruff and Taplo, unchanged inputs |
| `cold-install-archive` | First use | `install --locked -q / install --locked -q --archive benchtool.tar` | fresh install from one cached TAR, verify bytes, links, lookup and execution |

Both local installs verified and extracted the same SHA-256-pinned synthetic TAR. The preflight also rejected an altered payload. Timing excludes lookup and execution checks. Arguments above are shown in before / after order.

- Before used a seeded cache and created three aliases and a shim.
- After read a hard link to the archive and recorded its digest.

The pin comparison measures the requested selection. Both sides preserved the installed tools and resolved the new binary. Link maintenance contributes additional work.

- Before created a median of 8 runtime aliases and a Node shim in 60 of 60 samples.
- After created a median of 0 runtime aliases and a Node shim in 0 of 60 samples.
