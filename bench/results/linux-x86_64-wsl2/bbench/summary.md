# bbench cross-check

bbench 0.1.0 compared mise 2026.12.19 and mise-blood 0.1.0 using direct launches. The run included 8 warmup and 60 measured rounds.
Each case used ABBA order, piped output and SHA-256 stdout verification. Task history was disabled. These exploratory ratios divide the before median by the after median.

| Case | Before (ms) | After (ms) | Ratio |
| --- | ---: | ---: | ---: |
| `registry-node` | 4.009 | 0.777 | 5.16× |
| `registry` | 7.244 | 1.421 | 5.10× |
| `search-jq` | 5.996 | 0.991 | 6.05× |
| `list-500` | 25.441 | 1.444 | 17.62× |
| `hello` | 10.491 | 1.585 | 6.62× |
| `vars` | 6.822 | 0.846 | 8.06× |
| `current` | 5.313 | 0.879 | 6.04× |
| `exec` | 6.176 | 1.311 | 4.71× |
