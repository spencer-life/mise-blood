# Bash hook comparison

Compared mise 2026.12.19 and miseblood 0.1.0 on Linux x86_64 with Bash 5.2.21(1)-release.
Each row used 80 measured pairs after 8 warmups.
Wall times are in milliseconds. The ratio is before p50 / after p50.

| Operation | Before p50 | After p50 | Before p95 | After p95 | Ratio | 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Generate a fresh Bash hook | 5.504 | 0.988 | 6.068 | 1.160 | 5.57× | 5.43–5.83× |
| Refresh in the same directory | 1.753 | 1.668 | 2.050 | 1.893 | 1.05× | 1.00–1.10× |
| Change projects and refresh | 6.472 | 2.633 | 6.973 | 2.916 | 2.46× | 2.38–2.49× |
| Select and unset Node with two refreshes | 26.262 | 15.789 | 27.125 | 16.419 | 1.66× | 1.64–1.68× |

Hook generation times one CLI launch. Live refreshes include the hook, evaluation and a pipe round trip. Project changes include `cd`.
Tool selection adds two timed steps, each with a prompt refresh. The shell selects the installed Node and then clears the override.
Each sample checked exports, removals, working directory and PATH. Live samples also required a file-open event on the isolated CLI.
Intervals use 2,000 paired bootstrap resamples at 20 pairs or more. All observations were retained.

Median script sizes were 1355 bytes before and 6989 bytes after. Median CLI CPU times were 6.620 ms and 0.920 ms respectively.
