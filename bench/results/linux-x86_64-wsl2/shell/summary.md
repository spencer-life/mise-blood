# Bash hook comparison

Compared mise 2026.12.19 and mise-blood 0.1.0 on Linux x86_64 with Bash 5.2.21(1)-release.
Each row used 80 measured pairs after 8 warmups.
Wall times are in milliseconds. The ratio is before p50 / after p50.

| Operation | Before p50 | After p50 | Before p95 | After p95 | Ratio | 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Generate a fresh Bash hook | 5.377 | 0.975 | 5.895 | 1.162 | 5.52× | 5.26–5.73× |
| Refresh in the same directory | 1.678 | 1.577 | 1.953 | 1.845 | 1.06× | 1.04–1.08× |
| Change projects and refresh | 6.420 | 2.547 | 7.059 | 2.886 | 2.52× | 2.43–2.58× |
| Select and unset Node with two refreshes | 25.939 | 15.335 | 27.057 | 16.168 | 1.69× | 1.67–1.72× |

Hook generation times one CLI launch. Live refreshes include the hook, evaluation and a pipe round trip. Project changes include `cd`.
Tool selection adds two timed steps, each with a prompt refresh. The shell selects the installed Node and then clears the override.
Each sample checked exports, removals, working directory and PATH. Live samples also required a file-open event on the isolated CLI.
Intervals use 2,000 paired bootstrap resamples at 20 pairs or more. All observations were retained.

Median script sizes were 1355 bytes before and 7011 bytes after. Median CLI CPU times were 6.370 ms and 0.901 ms respectively.
