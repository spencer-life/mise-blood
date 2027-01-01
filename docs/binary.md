# mise-blood for Linux x86-64

This standalone CLI reads mise projects, selects tools, builds environments
and runs tasks. The executable needs a compatible x86-64-v3 CPU and Linux
with glibc. It runs independently of the Blood compiler and Rust mise.

## Try it in the extracted directory

Review `example/mise.toml`, then try the sample with temporary trust.
The subshell keeps the environment changes local. State stays under `demo/`.

```sh
./mise-blood --version
./mise-blood --help
(
  export MISE_CEILING_PATHS="$PWD" MISE_TRUSTED_CONFIG_PATHS="$PWD/example"
  export MISE_CONFIG_DIR="$PWD/demo/config" MISE_STATE_DIR="$PWD/demo/state"
  export MISE_DATA_DIR="$PWD/demo/data" MISE_CACHE_DIR="$PWD/demo/cache"
  ./mise-blood --local -C example tasks
  ./mise-blood --local -C example run -q greet -- 'Blood CLI'
)
```

The last command prints `Ready` and `Hello, Blood CLI`. To make the command
available in the current shell, run `export PATH="$PWD:$PATH"` in the extracted
directory. This leaves your existing `mise` command in place.

## Use a project

Review the project and any inherited configuration before granting trust.
`mise-blood trust DIR` covers the directory and future edits throughout its
tree. `mise-blood untrust DIR` removes that exact approval. To isolate a project,
set the four storage directories as in the example above. Otherwise, installs
and tool selection can use the regular mise store.

This is an experimental port. Some plugins, hooks and installation policies
require upstream mise. Network installation uses system curl and sha256sum.
Direct Node.js installation also requires gpgv. See the
[project README](https://github.com/spencer-life/mise-blood#readme) for
coverage, benchmarks, source and build instructions.
