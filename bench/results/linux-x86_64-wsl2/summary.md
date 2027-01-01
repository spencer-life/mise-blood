# Local mise comparison

Run on 2027-01-01T03:46:18+00:00 with Linux x86_64 and 12 available CPUs.
Each case used 8 warmup and 60 measured pairs.
Each sample launched a new process. CLI state stayed separate for each side and each case.
Cold cases used fresh projects and CLI state. Only the local install case preloaded a cached archive. OS caches stayed warm.
Order alternated. All selected checks passed before and during timing.
Task history settings used each binary's defaults.

| Binary | Version | Size (MiB) |
| --- | --- | ---: |
| Before | `mise 2026.12.19` | 232.28 |
| After | `mise-blood 0.1.0` | 3.53 |

## Wall time

Times are in milliseconds. Ratios divide the before median by the after median. Values above 1 favor the after binary.
Intervals use 2,000 paired bootstrap resamples and describe variation in this run. All observations were retained.

| Case | Before p50 | After p50 | Before p95 | After p95 | p50 ratio | 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `version` | 3.732 | 0.745 | 4.153 | 0.882 | 5.01× | 4.74–5.28× |
| `registry-node` | 4.071 | 0.920 | 4.386 | 1.071 | 4.43× | 4.23–4.70× |
| `registry` | 7.586 | 1.537 | 8.160 | 1.895 | 4.93× | 4.59–5.11× |
| `registry-json` | 5.969 | 2.545 | 6.417 | 2.804 | 2.35× | 2.27–2.43× |
| `search-jq` | 6.049 | 1.081 | 6.677 | 1.388 | 5.59× | 5.39–5.72× |
| `backends` | 4.057 | 0.843 | 4.576 | 1.010 | 4.81× | 4.54–4.95× |
| `latest-installed` | 5.259 | 0.978 | 5.802 | 1.195 | 5.38× | 5.17–5.53× |
| `outdated-json` | 5.434 | 0.973 | 5.853 | 1.155 | 5.59× | 5.22–5.93× |
| `upgrade-preview` | 5.645 | 0.984 | 6.273 | 1.190 | 5.74× | 5.41–6.18× |
| `list` | 6.579 | 1.013 | 7.225 | 1.254 | 6.49× | 6.23–6.78× |
| `list-500` | 28.525 | 1.640 | 29.404 | 1.959 | 17.39× | 16.21–17.92× |
| `upstream-list` | 12.856 | 1.303 | 13.846 | 1.587 | 9.87× | 9.37–10.41× |
| `tasks-json` | 6.874 | 1.219 | 7.730 | 1.443 | 5.64× | 5.29–5.96× |
| `history` | 7.106 | 2.013 | 7.549 | 2.471 | 3.53× | 3.29–3.62× |
| `vars` | 7.088 | 1.086 | 7.538 | 1.262 | 6.53× | 6.34–7.15× |
| `bare-exec` | 5.278 | 1.429 | 5.819 | 1.637 | 3.69× | 3.53–3.82× |
| `path-exec` | 5.221 | 1.439 | 5.766 | 1.838 | 3.63× | 3.45–3.78× |
| `info` | 6.947 | 1.099 | 7.753 | 1.284 | 6.32× | 6.07–6.54× |
| `graph` | 6.987 | 1.023 | 7.743 | 1.243 | 6.83× | 6.34–7.17× |
| `hello` | 11.747 | 2.053 | 12.516 | 2.277 | 5.72× | 5.59–5.86× |
| `file` | 12.112 | 2.038 | 12.958 | 2.364 | 5.94× | 5.81–6.19× |
| `args` | 11.981 | 2.045 | 12.773 | 2.386 | 5.86× | 5.62–6.04× |
| `usage` | 11.011 | 1.938 | 11.847 | 2.192 | 5.68× | 5.46–5.77× |
| `dry-run` | 9.504 | 1.137 | 10.662 | 1.348 | 8.36× | 7.97–9.04× |
| `skip-if` | 12.847 | 2.807 | 13.676 | 3.156 | 4.58× | 4.53–4.68× |
| `diamond` | 19.040 | 4.195 | 20.089 | 4.642 | 4.54× | 4.47–4.60× |
| `parallel` | 46.757 | 34.228 | 47.680 | 34.688 | 1.37× | 1.36–1.37× |
| `fresh` | 10.159 | 1.338 | 10.599 | 1.631 | 7.59× | 7.25–7.85× |
| `payload` | 44.184 | 34.046 | 47.307 | 36.437 | 1.30× | 1.29–1.32× |
| `exec-payload` | 37.087 | 32.168 | 38.532 | 33.217 | 1.15× | 1.14–1.16× |
| `upstream-chain` | 63.341 | 7.947 | 65.613 | 8.557 | 7.97× | 7.84–8.11× |
| `env` | 6.095 | 1.128 | 7.800 | 1.316 | 5.40× | 5.18–5.84× |
| `env-template` | 5.556 | 1.043 | 6.162 | 1.252 | 5.33× | 5.13–5.57× |
| `env-bash` | 5.466 | 1.108 | 6.547 | 1.323 | 4.93× | 4.78–5.10× |
| `nested-env` | 7.121 | 1.146 | 7.743 | 1.495 | 6.21× | 5.76–6.33× |
| `where` | 5.582 | 1.043 | 6.103 | 1.236 | 5.35× | 5.11–5.66× |
| `which` | 5.589 | 1.042 | 6.197 | 1.291 | 5.36× | 5.10–5.62× |
| `current` | 5.426 | 1.094 | 6.210 | 1.214 | 4.96× | 4.80–5.30× |
| `version-file` | 6.733 | 1.157 | 7.416 | 1.344 | 5.82× | 5.53–5.97× |
| `settings-local` | 4.667 | 1.033 | 4.978 | 1.265 | 4.52× | 4.24–4.64× |
| `bin-paths` | 5.572 | 1.006 | 6.031 | 1.194 | 5.54× | 5.16–5.78× |
| `tool-installed` | 7.085 | 1.497 | 7.609 | 1.682 | 4.73× | 4.64–4.84× |
| `tool-json` | 7.154 | 1.510 | 7.717 | 1.715 | 4.74× | 4.61–4.92× |
| `ls` | 5.769 | 1.049 | 6.307 | 1.258 | 5.50× | 5.14–5.75× |
| `exec` | 6.499 | 1.534 | 7.011 | 1.774 | 4.24× | 4.11–4.46× |
| `validate` | 9.816 | 1.072 | 10.828 | 1.323 | 9.16× | 8.63–9.61× |
| `validate-500` | 174.080 | 1.680 | 177.288 | 2.121 | 103.62× | 101.36–105.07× |
| `config-list` | 6.141 | 0.985 | 6.742 | 1.201 | 6.23× | 5.61–6.44× |
| `config-get` | 4.597 | 1.081 | 5.015 | 1.211 | 4.25× | 4.15–4.59× |
| `fmt-stdin` | 4.821 | 0.997 | 5.220 | 1.147 | 4.84× | 4.72–4.98× |
| `pinned-ls` | 6.431 | 1.239 | 6.986 | 1.430 | 5.19× | 5.07–5.45× |
| `pinned-env` | 6.716 | 1.207 | 7.262 | 1.454 | 5.57× | 5.29–5.83× |
| `pinned-bins` | 6.432 | 1.297 | 6.833 | 1.576 | 4.96× | 4.84–5.11× |
| `pinned-check` | 6.004 | 1.174 | 6.623 | 1.356 | 5.11× | 4.89–5.35× |
| `pinned-ci` | 26.231 | 8.664 | 26.849 | 9.347 | 3.03× | 2.99–3.06× |
| `cold-list-500` | 29.839 | 1.875 | 31.285 | 2.201 | 15.92× | 15.33–16.42× |
| `cold-hello` | 14.081 | 3.098 | 15.083 | 3.454 | 4.55× | 4.40–4.69× |
| `cold-pinned-env` | 7.921 | 1.453 | 8.685 | 1.659 | 5.45× | 5.30–5.78× |
| `cold-pinned-check` | 7.371 | 1.417 | 7.958 | 1.571 | 5.20× | 5.05–5.31× |
| `cold-pinned-ci` | 29.080 | 9.763 | 30.736 | 10.518 | 2.98× | 2.94–3.02× |
| `cold-config-set` | 7.180 | 3.610 | 7.730 | 17.428 | 1.99× | 0.71–2.09× |
| `cold-use-pin` | 33.050 | 4.812 | 51.755 | 24.425 | 6.87× | 4.47–9.27× |
| `repository-format` | 33.133 | 18.469 | 34.780 | 19.762 | 1.79× | 1.77–1.82× |
| `cold-install-archive` | 36.310 | 4.929 | 43.532 | 5.360 | 7.37× | 7.18–7.52× |

## Direct Python control

Both arms ran `/usr/bin/python3 summarize.py` directly with Python 3.12.3. Neither invoked mise. This A/A check is separate from the CLI comparisons. No child time was subtracted.

| Arm | p50 (ms) | p95 (ms) | CPU (ms) | Peak RSS (MiB) |
| --- | ---: | ---: | ---: | ---: |
| A | 31.409 | 32.205 | 31.314 | 10.95 |
| B | 31.434 | 33.082 | 31.337 | 10.95 |

## Resource use

Each cell shows before / after medians. CPU includes child work.
Peak RSS came from 5 separate pairs per case using GNU time.
Output lengths may differ for the same checked fields. Raw JSON retains stdout and stderr byte counts for every sample.

| Case | CPU (ms) | Peak RSS (MiB) | Stdout (bytes) |
| --- | ---: | ---: | ---: |
| `version` | 4.418 / 0.677 | 13.16 / 3.22 | 34 / 56 |
| `registry-node` | 4.835 / 0.870 | 14.42 / 3.91 | 10 / 10 |
| `registry` | 8.226 / 1.482 | 17.07 / 4.29 | 66138 / 66138 |
| `registry-json` | 6.918 / 2.490 | 16.45 / 5.16 | 271157 / 271157 |
| `search-jq` | 6.958 / 1.025 | 21.27 / 4.29 | 408 / 408 |
| `backends` | 4.675 / 0.788 | 14.26 / 3.79 | 110 / 110 |
| `latest-installed` | 5.898 / 0.927 | 19.07 / 4.66 | 8 / 8 |
| `outdated-json` | 6.090 / 0.911 | 25.59 / 4.35 | 177 / 177 |
| `upgrade-preview` | 6.287 / 0.911 | 26.22 / 4.29 | 26 / 26 |
| `list` | 7.499 / 0.954 | 25.83 / 4.41 | 87 / 87 |
| `list-500` | 29.508 / 1.573 | 23.67 / 4.85 | 4000 / 4000 |
| `upstream-list` | 15.971 / 1.231 | 39.45 / 4.54 | 548 / 548 |
| `tasks-json` | 7.718 / 1.161 | 27.81 / 4.46 | 12334 / 12334 |
| `history` | 7.993 / 1.944 | 21.37 / 4.54 | 18309 / 18309 |
| `vars` | 8.008 / 1.022 | 21.14 / 4.29 | 2183 / 2183 |
| `bare-exec` | 6.116 / 1.371 | 20.37 / 3.91 | 4 / 4 |
| `path-exec` | 6.095 / 1.381 | 20.94 / 4.04 | 21 / 21 |
| `info` | 7.921 / 1.036 | 30.82 / 4.54 | 1444 / 1444 |
| `graph` | 7.730 / 0.956 | 31.44 / 4.41 | 173 / 172 |
| `hello` | 12.745 / 2.019 | 47.36 / 4.97 | 6 / 6 |
| `file` | 13.117 / 2.014 | 47.45 / 4.91 | 16 / 16 |
| `args` | 12.990 / 2.018 | 47.30 / 4.91 | 31 / 31 |
| `usage` | 12.186 / 1.922 | 46.04 / 5.04 | 19 / 19 |
| `dry-run` | 10.121 / 1.083 | 42.30 / 4.79 | 0 / 0 |
| `skip-if` | 14.257 / 2.820 | 45.64 / 4.96 | 5 / 5 |
| `diamond` | 21.215 / 4.274 | 48.84 / 4.97 | 24 / 24 |
| `parallel` | 22.399 / 5.683 | 48.41 / 4.84 | 7 / 7 |
| `fresh` | 10.841 / 1.278 | 44.32 / 4.84 | 0 / 0 |
| `payload` | 45.224 / 33.990 | 47.84 / 10.95 | 19 / 19 |
| `exec-payload` | 38.005 / 32.079 | 24.74 / 10.95 | 19 / 19 |
| `upstream-chain` | 67.306 / 8.134 | 59.18 / 5.53 | 64 / 64 |
| `env` | 7.033 / 1.069 | 22.23 / 4.79 | 146 / 146 |
| `env-template` | 6.419 / 0.982 | 21.00 / 4.71 | 142 / 142 |
| `env-bash` | 6.085 / 1.055 | 21.20 / 4.66 | 159 / 159 |
| `nested-env` | 7.976 / 1.090 | 23.38 / 4.84 | 153 / 153 |
| `where` | 6.361 / 0.976 | 18.52 / 4.79 | 62 / 62 |
| `which` | 6.485 / 0.995 | 18.62 / 4.66 | 71 / 71 |
| `current` | 6.278 / 1.042 | 17.88 / 4.71 | 8 / 8 |
| `version-file` | 7.709 / 1.106 | 28.77 / 4.79 | 8 / 8 |
| `settings-local` | 5.525 / 0.980 | 19.57 / 4.60 | 62 / 62 |
| `bin-paths` | 6.116 / 0.942 | 19.20 / 4.72 | 70 / 70 |
| `tool-installed` | 7.772 / 1.438 | 23.27 / 4.91 | 354 / 354 |
| `tool-json` | 7.744 / 1.458 | 23.23 / 4.91 | 1286 / 1286 |
| `ls` | 6.363 / 0.988 | 20.32 / 4.91 | 352 / 352 |
| `exec` | 7.353 / 1.470 | 26.46 / 4.66 | 22 / 22 |
| `validate` | 10.808 / 1.009 | 35.20 / 4.41 | 42 / 42 |
| `validate-500` | 174.921 / 1.614 | 38.86 / 5.04 | 43 / 43 |
| `config-list` | 6.984 / 0.933 | 19.26 / 4.29 | 269 / 269 |
| `config-get` | 5.227 / 1.026 | 18.39 / 4.35 | 107 / 107 |
| `fmt-stdin` | 5.708 / 0.950 | 17.76 / 3.91 | 4362 / 4362 |
| `pinned-ls` | 7.502 / 1.187 | 27.82 / 4.79 | 1520 / 1520 |
| `pinned-env` | 8.178 / 1.157 | 29.15 / 4.79 | 401 / 401 |
| `pinned-bins` | 7.547 / 1.252 | 27.59 / 4.85 | 832 / 832 |
| `pinned-check` | 6.953 / 1.125 | 25.38 / 4.66 | 0 / 0 |
| `pinned-ci` | 28.812 / 8.884 | 51.02 / 4.96 | 211 / 211 |
| `cold-list-500` | 30.607 / 1.820 | 23.84 / 5.04 | 4000 / 4000 |
| `cold-hello` | 15.148 / 3.069 | 47.02 / 4.96 | 6 / 6 |
| `cold-pinned-env` | 9.540 / 1.397 | 28.96 / 4.79 | 405 / 405 |
| `cold-pinned-check` | 8.378 / 1.363 | 25.48 / 4.72 | 0 / 0 |
| `cold-pinned-ci` | 31.849 / 9.977 | 50.66 / 4.96 | 211 / 211 |
| `cold-config-set` | 8.091 / 1.446 | 20.68 / 4.35 | 0 / 0 |
| `cold-use-pin` | 29.534 / 1.730 | 44.78 / 4.79 | 0 / 0 |
| `repository-format` | 46.472 / 27.270 | 56.68 / 15.31 | 27 / 27 |
| `cold-install-archive` | 29.337 / 4.968 | 47.62 / 4.85 | 0 / 0 |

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
