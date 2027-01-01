# Bash hook comparison

Compared mise 2026.12.19 and mise-blood 0.1.0 on Linux x86_64 with Bash 5.2.21(1)-release.
Each row used 80 measured pairs after 8 warmups.
Wall times are in milliseconds. The ratio is before p50 / after p50.

| Operation | Before p50 | After p50 | Before p95 | After p95 | Ratio | 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Generate a fresh Bash hook | 5.319 | 0.952 | 5.801 | 1.147 | 5.59× | 5.44–5.73× |
| Refresh in the same directory | 1.715 | 1.563 | 2.024 | 1.847 | 1.10× | 1.06–1.14× |
| Change projects and refresh | 6.363 | 2.565 | 7.101 | 2.879 | 2.48× | 2.42–2.54× |
| Select and unset Node with two refreshes | 26.123 | 15.308 | 27.441 | 16.381 | 1.71× | 1.69–1.73× |

Hook generation times one CLI launch. Live refreshes include the hook, evaluation and a pipe round trip. Project changes include `cd`.
Tool selection adds two timed steps, each with a prompt refresh. The shell selects the installed Node and then clears the override.
Each sample checked exports, removals, working directory and PATH. Live samples also required a file-open event on the isolated CLI.
Intervals use 2,000 paired bootstrap resamples at 20 pairs or more. All observations were retained.

Median script sizes were 1355 bytes before and 7011 bytes after. Median CLI CPU times were 6.477 ms and 0.889 ms respectively.
