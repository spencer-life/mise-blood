# Local mise comparison

Run on 2027-01-01T05:42:04+00:00 with Linux x86_64 and 12 available CPUs.
Each case used 8 warmup and 60 measured pairs.
Each sample launched a new process. CLI state stayed separate for each side and each case.
Cold cases used fresh projects and CLI state. Only the local install case preloaded a cached archive. OS caches stayed warm.
Order alternated. All selected checks passed before and during timing.
Task history settings used each binary's defaults.

| Binary | Version | Size (MiB) |
| --- | --- | ---: |
| Before | `mise 2026.12.19` | 232.28 |
| After | `miseblood 0.1.0` | 3.90 |

## Wall time

Times are in milliseconds. Ratios divide the before median by the after median. Values above 1 favor the after binary.
Intervals use 2,000 paired bootstrap resamples and describe variation in this run. All observations were retained.

| Case | Before p50 | After p50 | Before p95 | After p95 | p50 ratio | 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `version` | 3.882 | 0.763 | 4.302 | 0.892 | 5.09× | 4.81–5.28× |
| `status-json` | 6.529 | 2.232 | 7.128 | 2.642 | 2.93× | 2.86–3.06× |
| `status-100` | 11.438 | 3.576 | 12.151 | 3.909 | 3.20× | 3.15–3.29× |
| `pinned-ls-100` | 14.284 | 4.040 | 15.164 | 4.333 | 3.54× | 3.45–3.60× |
| `shim-node` | 6.709 | 1.967 | 7.353 | 2.282 | 3.41× | 3.29–3.48× |
| `registry-node` | 4.185 | 0.902 | 4.620 | 1.077 | 4.64× | 4.44–4.78× |
| `registry` | 7.586 | 1.567 | 8.264 | 1.902 | 4.84× | 4.49–5.08× |
| `registry-json` | 6.115 | 2.577 | 6.722 | 2.869 | 2.37× | 2.31–2.44× |
| `search-jq` | 6.172 | 1.214 | 6.813 | 1.382 | 5.08× | 4.83–5.55× |
| `backends` | 4.192 | 0.902 | 4.571 | 1.078 | 4.65× | 4.36–4.90× |
| `latest-installed` | 5.408 | 0.997 | 5.834 | 1.203 | 5.42× | 5.16–5.54× |
| `outdated-json` | 5.661 | 0.998 | 5.981 | 1.235 | 5.67× | 5.39–5.84× |
| `upgrade-preview` | 5.729 | 1.019 | 6.187 | 1.275 | 5.62× | 5.36–5.81× |
| `list` | 6.813 | 1.096 | 7.300 | 1.318 | 6.22× | 5.92–6.48× |
| `list-500` | 29.089 | 1.824 | 31.593 | 2.231 | 15.95× | 15.07–17.08× |
| `upstream-list` | 12.689 | 1.295 | 13.632 | 1.593 | 9.80× | 9.15–10.13× |
| `tasks-json` | 6.905 | 1.190 | 7.445 | 1.497 | 5.80× | 5.44–6.10× |
| `history` | 7.273 | 2.245 | 7.875 | 2.500 | 3.24× | 3.09–3.53× |
| `vars` | 7.390 | 1.065 | 7.924 | 1.306 | 6.94× | 6.45–7.40× |
| `bare-exec` | 5.235 | 1.466 | 5.937 | 1.757 | 3.57× | 3.39–3.69× |
| `path-exec` | 5.298 | 1.531 | 5.886 | 1.766 | 3.46× | 3.33–3.62× |
| `info` | 7.221 | 1.191 | 7.775 | 1.401 | 6.06× | 5.66–6.39× |
| `graph` | 7.173 | 1.059 | 7.591 | 1.281 | 6.77× | 6.29–6.97× |
| `hello` | 12.261 | 2.127 | 12.948 | 2.441 | 5.77× | 5.59–5.90× |
| `file` | 12.727 | 2.199 | 13.964 | 2.497 | 5.79× | 5.62–5.92× |
| `args` | 12.210 | 2.132 | 12.832 | 2.458 | 5.73× | 5.52–5.88× |
| `usage` | 11.136 | 1.981 | 11.973 | 2.292 | 5.62× | 5.45–5.78× |
| `dry-run` | 9.755 | 1.184 | 10.551 | 1.416 | 8.24× | 7.92–8.44× |
| `skip-if` | 13.252 | 2.836 | 14.043 | 3.148 | 4.67× | 4.61–4.76× |
| `diamond` | 19.500 | 4.339 | 20.592 | 4.727 | 4.49× | 4.42–4.58× |
| `parallel` | 46.950 | 34.531 | 48.111 | 34.842 | 1.36× | 1.36–1.37× |
| `fresh` | 10.101 | 1.507 | 10.797 | 1.901 | 6.70× | 6.41–6.99× |
| `payload` | 44.770 | 34.639 | 47.681 | 36.657 | 1.29× | 1.28–1.31× |
| `exec-payload` | 37.994 | 32.557 | 39.054 | 34.153 | 1.17× | 1.15–1.18× |
| `upstream-chain` | 64.775 | 8.158 | 67.727 | 8.795 | 7.94× | 7.84–8.09× |
| `env` | 6.063 | 1.049 | 6.785 | 1.292 | 5.78× | 5.49–5.95× |
| `env-template` | 5.577 | 1.113 | 5.995 | 1.273 | 5.01× | 4.76–5.35× |
| `env-bash` | 5.441 | 1.057 | 5.847 | 1.223 | 5.15× | 4.93–5.46× |
| `nested-env` | 7.023 | 1.133 | 7.500 | 1.415 | 6.20× | 5.83–6.38× |
| `where` | 5.705 | 1.069 | 6.217 | 1.306 | 5.34× | 4.94–5.56× |
| `which` | 5.602 | 1.066 | 6.337 | 1.300 | 5.25× | 4.88–5.47× |
| `current` | 5.574 | 1.041 | 6.112 | 1.247 | 5.35× | 5.13–5.48× |
| `version-file` | 6.835 | 1.158 | 7.497 | 1.407 | 5.90× | 5.60–6.11× |
| `settings-local` | 4.671 | 1.079 | 5.276 | 1.280 | 4.33× | 4.10–4.48× |
| `bin-paths` | 5.667 | 1.038 | 6.311 | 1.205 | 5.46× | 5.20–5.63× |
| `tool-installed` | 7.178 | 1.509 | 7.544 | 1.661 | 4.76× | 4.64–4.87× |
| `tool-json` | 7.178 | 1.515 | 7.634 | 1.737 | 4.74× | 4.55–4.82× |
| `ls` | 5.778 | 1.024 | 6.596 | 1.281 | 5.65× | 5.52–5.73× |
| `exec` | 6.492 | 1.552 | 7.040 | 1.894 | 4.18× | 3.97–4.41× |
| `validate` | 9.921 | 1.110 | 10.692 | 1.378 | 8.94× | 8.28–9.40× |
| `validate-500` | 173.591 | 1.756 | 177.454 | 2.131 | 98.88× | 93.93–100.74× |
| `config-list` | 6.322 | 1.011 | 6.942 | 1.207 | 6.26× | 5.75–6.46× |
| `config-get` | 4.531 | 1.059 | 5.097 | 1.189 | 4.28× | 4.06–4.48× |
| `fmt-stdin` | 4.815 | 0.983 | 5.305 | 1.068 | 4.90× | 4.72–5.03× |
| `pinned-ls` | 6.494 | 1.263 | 6.920 | 1.468 | 5.14× | 5.01–5.42× |
| `pinned-env` | 6.734 | 1.284 | 7.321 | 1.436 | 5.25× | 5.08–5.42× |
| `pinned-bins` | 6.354 | 1.316 | 6.991 | 1.554 | 4.83× | 4.69–4.94× |
| `pinned-check` | 6.052 | 1.223 | 6.571 | 1.432 | 4.95× | 4.66–5.21× |
| `pinned-ci` | 26.672 | 8.835 | 27.866 | 9.393 | 3.02× | 2.98–3.05× |
| `cold-list-500` | 29.813 | 2.000 | 31.175 | 2.221 | 14.91× | 14.51–15.42× |
| `cold-hello` | 14.415 | 3.174 | 15.389 | 3.437 | 4.54× | 4.47–4.65× |
| `cold-pinned-env` | 8.036 | 1.465 | 8.632 | 1.660 | 5.48× | 5.29–5.73× |
| `cold-pinned-check` | 7.423 | 1.468 | 7.989 | 1.637 | 5.06× | 4.92–5.19× |
| `cold-pinned-ci` | 29.064 | 9.789 | 30.136 | 10.397 | 2.97× | 2.93–3.00× |
| `cold-config-set` | 7.181 | 3.630 | 8.005 | 14.523 | 1.98× | 1.82–2.04× |
| `cold-use-pin` | 30.748 | 3.805 | 42.317 | 14.787 | 8.08× | 7.29–8.56× |
| `repository-format` | 33.841 | 18.623 | 35.055 | 19.613 | 1.82× | 1.79–1.83× |
| `cold-install-archive` | 43.886 | 5.084 | 46.210 | 5.472 | 8.63× | 8.46–8.76× |

## Direct Python control

Both arms ran `/usr/bin/python3 summarize.py` directly with Python 3.12.3. Neither invoked mise. This A/A check is separate from the CLI comparisons. No child time was subtracted.

| Arm | p50 (ms) | p95 (ms) | CPU (ms) | Peak RSS (MiB) |
| --- | ---: | ---: | ---: | ---: |
| A | 31.384 | 32.621 | 31.266 | 10.95 |
| B | 31.533 | 32.877 | 31.443 | 10.94 |

## Resource use

Each cell shows before / after medians. CPU includes child work.
Peak RSS came from 5 separate pairs per case using GNU time.
Output lengths may differ for the same checked fields. Raw JSON retains stdout and stderr byte counts for every sample.

| Case | CPU (ms) | Peak RSS (MiB) | Stdout (bytes) |
| --- | ---: | ---: | ---: |
| `version` | 4.504 / 0.702 | 13.16 / 3.23 | 34 / 55 |
| `status-json` | 7.482 / 2.175 | 27.29 / 5.16 | 1137 / 1132 |
| `status-100` | 20.212 / 3.499 | 33.82 / 5.52 | 25537 / 25532 |
| `pinned-ls-100` | 23.059 / 3.968 | 33.57 / 5.72 | 39183 / 39183 |
| `shim-node` | 7.588 / 1.907 | 29.14 / 5.07 | 37 / 37 |
| `registry-node` | 5.034 / 0.849 | 14.62 / 4.16 | 10 / 10 |
| `registry` | 8.258 / 1.492 | 17.16 / 4.41 | 66138 / 66138 |
| `registry-json` | 7.014 / 2.508 | 16.46 / 5.41 | 271157 / 271157 |
| `search-jq` | 7.072 / 1.159 | 21.45 / 4.28 | 408 / 408 |
| `backends` | 4.779 / 0.848 | 14.38 / 3.82 | 110 / 110 |
| `latest-installed` | 6.026 / 0.944 | 19.74 / 4.91 | 8 / 8 |
| `outdated-json` | 6.238 / 0.929 | 25.97 / 4.53 | 177 / 177 |
| `upgrade-preview` | 6.359 / 0.955 | 26.69 / 4.53 | 26 / 26 |
| `list` | 7.710 / 1.030 | 26.26 / 4.65 | 87 / 87 |
| `list-500` | 29.925 / 1.760 | 23.96 / 5.23 | 4000 / 4000 |
| `upstream-list` | 15.889 / 1.246 | 39.76 / 4.75 | 548 / 548 |
| `tasks-json` | 7.714 / 1.110 | 28.21 / 4.72 | 12334 / 12334 |
| `history` | 8.082 / 2.175 | 21.75 / 4.92 | 18309 / 18309 |
| `vars` | 8.465 / 1.013 | 21.45 / 4.47 | 2183 / 2183 |
| `bare-exec` | 6.177 / 1.395 | 20.68 / 4.22 | 4 / 4 |
| `path-exec` | 6.202 / 1.466 | 21.17 / 4.36 | 21 / 21 |
| `info` | 8.053 / 1.137 | 31.21 / 4.76 | 1444 / 1444 |
| `graph` | 8.032 / 1.000 | 31.95 / 4.68 | 173 / 173 |
| `hello` | 13.317 / 2.104 | 47.73 / 5.26 | 6 / 6 |
| `file` | 13.767 / 2.167 | 47.72 / 5.27 | 16 / 16 |
| `args` | 13.164 / 2.099 | 47.79 / 5.23 | 31 / 31 |
| `usage` | 12.349 / 1.955 | 46.51 / 5.26 | 19 / 19 |
| `dry-run` | 10.416 / 1.123 | 42.68 / 5.23 | 0 / 0 |
| `skip-if` | 14.556 / 2.849 | 46.14 / 5.35 | 5 / 5 |
| `diamond` | 21.742 / 4.417 | 49.25 / 5.27 | 24 / 24 |
| `parallel` | 22.567 / 5.998 | 48.86 / 5.36 | 7 / 7 |
| `fresh` | 10.761 / 1.446 | 44.82 / 5.21 | 0 / 0 |
| `payload` | 45.977 / 34.573 | 48.11 / 10.95 | 19 / 19 |
| `exec-payload` | 38.797 / 32.465 | 25.32 / 10.95 | 19 / 19 |
| `upstream-chain` | 68.542 / 8.386 | 59.70 / 5.76 | 64 / 64 |
| `env` | 7.036 / 0.988 | 22.78 / 5.14 | 146 / 146 |
| `env-template` | 6.450 / 1.047 | 21.50 / 5.11 | 142 / 142 |
| `env-bash` | 6.005 / 0.999 | 21.36 / 5.00 | 159 / 159 |
| `nested-env` | 7.871 / 1.078 | 24.16 / 5.11 | 153 / 153 |
| `where` | 6.528 / 1.012 | 19.38 / 4.97 | 62 / 62 |
| `which` | 6.582 / 1.006 | 19.45 / 4.98 | 71 / 71 |
| `current` | 6.326 / 0.986 | 18.57 / 5.02 | 8 / 8 |
| `version-file` | 7.962 / 1.105 | 29.40 / 5.11 | 8 / 8 |
| `settings-local` | 5.481 / 1.018 | 19.54 / 4.88 | 62 / 62 |
| `bin-paths` | 6.286 / 0.983 | 19.88 / 4.98 | 70 / 70 |
| `tool-installed` | 7.800 / 1.459 | 23.91 / 5.16 | 354 / 354 |
| `tool-json` | 7.780 / 1.462 | 24.04 / 5.16 | 1286 / 1286 |
| `ls` | 6.401 / 0.968 | 21.02 / 5.01 | 352 / 352 |
| `exec` | 7.338 / 1.466 | 27.00 / 5.00 | 22 / 22 |
| `validate` | 10.855 / 1.051 | 35.65 / 4.62 | 42 / 42 |
| `validate-500` | 174.957 / 1.684 | 39.27 / 5.27 | 43 / 43 |
| `config-list` | 7.185 / 0.943 | 20.09 / 4.49 | 269 / 269 |
| `config-get` | 5.126 / 0.992 | 18.39 / 4.49 | 107 / 107 |
| `fmt-stdin` | 5.733 / 0.936 | 17.80 / 3.85 | 4362 / 4362 |
| `pinned-ls` | 7.583 / 1.211 | 28.30 / 4.98 | 1520 / 1520 |
| `pinned-env` | 8.200 / 1.225 | 29.35 / 5.12 | 401 / 401 |
| `pinned-bins` | 7.444 / 1.267 | 28.13 / 5.10 | 832 / 832 |
| `pinned-check` | 7.003 / 1.160 | 25.97 / 4.89 | 0 / 0 |
| `pinned-ci` | 29.483 / 9.056 | 51.39 / 5.49 | 211 / 211 |
| `cold-list-500` | 30.688 / 1.927 | 24.21 / 5.25 | 4000 / 4000 |
| `cold-hello` | 15.479 / 3.146 | 47.48 / 5.25 | 6 / 6 |
| `cold-pinned-env` | 9.559 / 1.413 | 29.48 / 5.14 | 405 / 405 |
| `cold-pinned-check` | 8.183 / 1.411 | 25.87 / 4.89 | 0 / 0 |
| `cold-pinned-ci` | 32.000 / 9.987 | 51.04 / 5.48 | 211 / 211 |
| `cold-config-set` | 8.090 / 1.514 | 21.01 / 4.62 | 0 / 0 |
| `cold-use-pin` | 29.843 / 1.808 | 45.37 / 5.11 | 0 / 0 |
| `repository-format` | 47.424 / 27.665 | 56.88 / 15.21 | 27 / 27 |
| `cold-install-archive` | 29.493 / 5.112 | 48.14 / 5.09 | 0 / 0 |

## Workloads

Checks cover the named behavior. Task JSON checks selected fields. The pinned project runs local stand-ins for developer tools. No network downloads are measured.

| Case | Project | Arguments | Check |
| --- | --- | --- | --- |
| `version` | Reused | `--version` | one version line |
| `status-json` | Reused | `status --json` | trusted config, pinned Node, two env names and two visible tasks |
| `status-100` | Reused | `status --json` | 100 locked tools with newer versions installed, two tasks and two env names |
| `pinned-ls-100` | Reused | `ls --current --json` | all current version and installation fields for 100 locked tools |
| `shim-node` | Reused | `node --version 'a b' ''` | generated launcher selects Node stand-in, preserves environment and argv |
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
