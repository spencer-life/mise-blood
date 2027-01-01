# Port and comparison scope

The reference is the Linux x64 release of mise 2026.12.19, built from the
[matching source](https://github.com/jdx/mise/tree/0390ac454c75d81dcb838089254506834998da1c).
The port starts with native task discovery and execution, layered configuration,
environment construction and installed-tool lookups. Network package backends,
credential flows and machine administration require separate compatibility
evidence before any replacement can be recommended.

Use the project's Blood 0.0.29 snapshot for the initial comparison. Pin official
dependencies to the matching tag. Benchmark fresh processes with explicit
trust only for generated fixtures, a controlled PATH and an isolated tool store.
Keep native measurements separate from any compatibility delegation.
Compare stdout, exit codes and file effects before interpreting speedups.

## Setup record

The project was generated from template version 1 at
`23ad2c736c46ae1046f8689cf44c84648fe27ec1`. The Git trees of the source
and generated project matched at `1689d8d7f32ade7486c93fbf0cba3871ccede0e9`.
The initial setup installed the six locked developer tools in project state
and validated the 22 inherited tasks. Git used the default hooks directory
with no active hooks. The project uses manual checks and pull request CI.
After the owner made the repository public, the project adopted the
template's public Renovate configuration and local action workflow with
isolated mise state. Dependency updates still require review.
