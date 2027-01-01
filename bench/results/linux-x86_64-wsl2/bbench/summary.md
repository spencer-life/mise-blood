# bbench cross-check

bbench 0.1.0 compared mise 2026.12.19 and miseblood 0.1.0 using direct launches. The run included 8 warmup and 60 measured rounds.
Each case used ABBA order, piped output and SHA-256 stdout verification. Task history was disabled. These exploratory ratios divide the before median by the after median.

| Case | Before (ms) | After (ms) | Ratio |
| --- | ---: | ---: | ---: |
| `registry-node` | 4.055 | 0.856 | 4.74× |
| `registry` | 7.080 | 1.440 | 4.92× |
| `search-jq` | 5.765 | 1.072 | 5.38× |
| `list-500` | 25.748 | 1.524 | 16.89× |
| `hello` | 10.937 | 1.681 | 6.51× |
| `vars` | 7.384 | 1.022 | 7.23× |
| `current` | 5.611 | 0.922 | 6.08× |
| `exec` | 6.204 | 1.414 | 4.39× |
