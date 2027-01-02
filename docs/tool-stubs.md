# Tool stubs

Use a tool stub when one executable should always select a particular tool
or version. For example, save this as `bin/node24` in a reviewed project.

```toml
#!/usr/bin/env -S miseblood tool-stub
tool = "node"
version = "24"
bin = "node"
```

With a matching release already installed, run the file directly or pass it
to the CLI.

```sh
chmod +x ./bin/node24
./bin/node24 --version
miseblood tool-stub ./bin/node24 --version
```

The stub's directory must be trusted. The tool and executable names default
to the filename. The version defaults to `latest` and selects an installed
release. A relative `bin` such as `bin/node` resolves inside the selected
installation. The CLI also accepts `os = ["linux"]` and an executable name
in `[platforms.linux-x64]`. A generated bootstrap with a commented
`MISE_TOOL_STUB` block contributes only the marked TOML data. Miseblood
does not execute its shell preamble.

The stub reads its own project's version lock on each invocation. Normal
environment settings come from the caller's project. `-C DIR` sets the
working directory and the base for a relative stub filename. Arguments
after the file path reach the selected executable unchanged, including
`--help`, `--no-env` and a literal `--`. The child inherits the terminal
and its exit status becomes the command's exit status.

The current Linux implementation requires regular, UTF-8 stubs up to
1 MiB. It checks the resolved executable against the tool directory and
ignores same-named commands elsewhere on `PATH`. Symlinked stub files,
`system`, `path:`, HTTP download directives, automatic installation and
custom installer options are unsupported. Install any missing tool
explicitly before running its stub.
