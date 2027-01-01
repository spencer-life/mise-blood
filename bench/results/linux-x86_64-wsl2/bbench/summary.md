# bbench cross-check

bbench 0.1.0 compared mise 2026.12.19 and mise-blood 0.1.0 using direct launches. The run included 8 warmup and 60 measured rounds.
Each case used ABBA order, piped output and SHA-256 stdout verification. Task history was disabled. These exploratory ratios divide the before median by the after median.

| Case | Before (ms) | After (ms) | Ratio |
| --- | ---: | ---: | ---: |
| `registry-node` | 4.081 | 0.865 | 4.72× |
| `registry` | 7.216 | 1.420 | 5.08× |
| `search-jq` | 5.772 | 1.123 | 5.14× |
| `list-500` | 25.370 | 1.419 | 17.88× |
| `hello` | 10.542 | 1.611 | 6.54× |
| `vars` | 6.817 | 0.974 | 7.00× |
| `current` | 5.244 | 0.875 | 5.99× |
| `exec` | 6.100 | 1.334 | 4.57× |
