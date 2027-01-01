# Tool plugins

Run `miseblood plugins` to list user plugin directories, or add `--core` to
list the built-in tool names in the compatibility target. Use `--core --user`
for both. The list of built-in names describes the target, and installation
support varies by tool.

`miseblood plugins ls-remote --urls` prints the bundled asdf and vfox backend
identifiers. This lookup works offline. An asterisk marks a local entry.
Use `--only-names` to omit the marker. A registry entry can have several
backends, and a plugin may be a secondary option. Listing plugins does not
invoke their scripts or install anything.

## Local plugins

After reviewing a local plugin and approving its directory, link it by
name or infer the name from its directory. For example, with the approved
directory `./asdf-demo` in a trusted project, run the following.

```sh
miseblood plugins link ./asdf-demo
miseblood plugins ls
miseblood plugins uninstall demo
```

An asdf plugin needs executable files at `bin/list-all` and `bin/install`. They
must be regular files in the reviewed directory. Linking does not run them.
The name `demo` comes from stripping the `asdf-` prefix. Use
`miseblood plugins link demo ./other-dir` to supply a name. An existing
managed entry requires `--force` to replace it. Core tools cannot be replaced
by a plugin.

Management requires a separate, user-owned miseblood data store. A symlink
under its `plugins` directory points to a private revision in
`.miseblood-plugins`. Each revision has its own receipt and a `checkout`
link to the development directory. Local source edits are visible
immediately. Replacing a link keeps the old pointer as `previous` in the
new revision. Uninstall moves the active link to `retired` and prints the
revision directory. It preserves the original source and installed tools.
To activate the old source again, inspect the saved link and run
`plugins link` with its reviewed source directory.

`plugins uninstall --all` preflights every name before starting. Operations
on several plugins commit one at a time. An intervening conflict can leave
earlier retirements in place. Unmanaged entries are never replaced or
removed. The destructive `--purge` option is unsupported.

## Git sources

Use a local repository URL with an absolute path or a public GitHub
HTTPS URL. A branch, tag or full commit ID after `#` selects the plugin's
own revision. It does not select a version of the tool.

```sh
miseblood plugins install demo 'file:///absolute/path/to/asdf-demo#v1.0.0'
miseblood plugins ls --urls
miseblood plugins ls --outdated
miseblood plugins update demo#main
```

A local source needs a trusted, user-owned, standalone Git repository.
Public HTTPS uses system Git with a clean environment. Redirects, inherited
credentials, Git hooks, templates and submodules are disabled. The checkout
can contain regular files only. No plugin code runs during these commands.
Each successful install prints the checkout path and commit. Review the
checkout before granting it execution access. An update publishes a new
checkout and keeps the previous one. If the ref and commit are unchanged,
the old checkout stays active.

`plugins install NAME` checks trusted `[plugins]` declarations and then the
bundled asdf and Vfox shorthands. A prefix such as `vfox:demo` on the
requested plugin name or a quoted key in `[plugins]` requires the checkout
to use that plugin type. `plugins install --all` installs missing entries
declared in both `[tools]` and `[plugins]`. It does not download optional
alternative backends. Updates default to the original ref, including a tag
or a pinned commit. Specify a new ref explicitly to change it. A bare
`plugins update` checks every managed Git plugin and skips development links.
Requests run serially, including when a job limit is given. A failed checkout
leaves its previous revision active.

`plugins ls --urls` reads recorded origins and abbreviated commit IDs without
contacting Git. `plugins ls --outdated` contacts the recorded repositories
and compares their refs. Local Git works offline. Remote repositories require
network access. Archive sources, SSH, private repositories and system plugins
are unsupported.

## Looking up tool versions

For a Git plugin, review the exact checkout printed by `plugins install`
or `plugins update`. After review, pass that full checkout directory to
`miseblood trust`. Each replacement checkout needs separate approval.
An environment using `MISEBLOOD_TRUSTED_CONFIG_PATHS` must include the exact
physical checkout directory. A parent grant or the moving plugin link does
not authorize a new revision.

The following commands can run the approved asdf plugin's `bin/list-all`
script or the Vfox `Available` hook.

```sh
miseblood ls-remote demo --json
miseblood ls-remote demo@1 --prerelease
miseblood latest demo
```

The script supplies versions in release order. The last matching stable
release wins by default. `--prerelease` includes the preview channels and
marks them in JSON. Explicit minimum age and date filters require publication
dates, which `bin/list-all` cannot supply. Offline queries return an empty list
without running the plugin. `latest --installed` reads the local tool store.

Approving an asdf plugin means trusting it to run programs as your user and
potentially access the network. The CLI starts each script with an isolated
working directory, temporary home, system PATH and the plugin variables.
It omits inherited credentials, project environment overrides and raw plugin
diagnostics. This setup does not sandbox filesystem or network access.

## Vfox version lookups

Review a Vfox directory containing `metadata.lua` and optionally
`hooks/available.lua`. A name like `vfox-demo` yields the short name `demo`.
Use the same link, Git and approval commands as for asdf. A revision cannot
mix asdf scripts and Vfox metadata. Switching types requires an explicit
replacement.

The built-in Blood Lua interpreter calls `PLUGIN:Available({})`. A hook can
compute versions from local Lua data and the Linux amd64 runtime values.
It returns a newest-first array of records with string `version` fields.
The CLI reverses that list for display and preserves leading `v` characters.
Each call gets a fresh interpreter with memory, recursion and instruction
limits. It has no filesystem, network, process, module loading or inherited
environment access. Hooks that require these features return an error.
Linking, updating, listing plugins and offline queries never evaluate Lua.

## Installing tools with asdf plugins

Once a plugin is approved, use its short name like any other project tool.
For example, a trusted `mise.toml` might contain the following.

```toml
[tools]
demo = "1.2.3"
```

```sh
miseblood install --dry-run --json
miseblood install
miseblood current
miseblood exec -- demo --version
```

A preview shows local selections only and runs no plugin. A plain
`install` reuses an installed version matching the configured request.
An explicit `install demo@1` or `install demo@latest` consults the approved
plugin for the newest matching release. The plugin must already be linked
or installed. A configured `[plugins]` URL and ref must match the active
Git checkout. Changing project configuration never installs a plugin.

Installation runs optional `bin/download` and then `bin/install`. The plugin
receives matching `ASDF_` and `MISE_` variables for `INSTALL_TYPE`,
`INSTALL_VERSION`, `INSTALL_PATH` and `DOWNLOAD_PATH`. Programs must work
after their directory moves from staging into the private install store.
By default, executables come from `bin`. The optional `bin/list-bin-paths`
script may instead list up to 32 unique relative directories in lookup
order, separated by whitespace. A dot selects the installation root.
For example, `tools nested/commands .` checks `tools` first. Each directory
must exist inside the installation and the list must provide at least one
executable. Programs must be Linux x64 ELF files or scripts with absolute
interpreters. Trees containing links, special files, reserved metadata or
shared write permissions are rejected. Plugins requiring `bin/exec-env`
or a fixed installation prefix are unsupported.

Asdf installs require online mode because trusted scripts may perform
their own downloads. Install missing plugin tools separately from missing
archive tools. Locked installs and local archive verification never run
asdf scripts. The CLI stages and checks all
plugin tools before publishing any. Each version then moves atomically.
If another writer wins a later slot, earlier publications remain.

The per-tool `.mise.backend.toml` file identifies the asdf backend.
A separate `.miseblood-asdf.toml` receipt records the tool, version and any
custom executable directories. Each selection rechecks these directories.
Plugin downloads carry no CLI-verified archive digest. Installed tools work
in tasks, `exec` and `reshim` without running the plugin again. Removing
the plugin preserves those tools and their receipts.

## Installing a standalone Vfox tool

Use the same short-name commands as for asdf. The approved provider must
return the selected version, a URL and a SHA-256 digest from `PreInstall`.
The URL must point to a public GitHub release with the selected tag
(`1.2.3` or `v1.2.3`), or to a regular file directly inside the reviewed
plugin directory. Development plugins can construct the latter with
`"file://" .. RUNTIME.pluginDirPath .. "/demo.tar.gz"`.

The installer verifies the digest before extraction. It accepts a raw
Linux x64 executable or script, optionally gzip-compressed, or one named
program inside a ZIP, TAR or gzip-compressed TAR archive. For a plugin
named `demo`, the resulting program is `bin/demo`. The ordinary archive
receipt `.miseblood.toml` records the verified digest. The backend record
identifies `vfox:demo`.

An optional `EnvKeys` hook must expose only the installed `bin` directory
on PATH. Plugins that require other environment changes, setup or removal
hooks, system dependencies, HTTP headers or extra verification steps are
unsupported. Install Vfox and asdf tools in separate operations. Installed
programs work without running Lua again.

A trusted project lock can supply the digest. The lock must select the exact
`vfox:demo` backend, version and public GitHub release URL. An approved
plugin must agree with the URL and any digest it supplies must match.
Neither command below queries `Available`. With a local archive, only the
restricted Lua hooks run to check the selected download and PATH. There is
no network request.

```sh
miseblood install --locked demo
miseblood install --locked --offline --archive ./demo.tar.gz demo
```

## Retiring one installed tool version

Use the exact installed label. The preview and the move both validate the
backend, receipt and executable files without invoking plugin hooks.

```sh
miseblood uninstall --dry-run demo@1.2.3
miseblood uninstall demo@1.2.3
```

The command moves the version into `.miseblood-removed` under the data
store and prints its destination. It leaves the plugin, other versions
and configuration intact. It refuses to replace an existing recovery copy.
After reviewing a recovered directory, move it back into its original
unoccupied slot to restore it. An installed version can also be retired
after its plugin has been removed.

## Selecting an installed plugin tool

For a simple local project with a linked or previously installed plugin,
choose an installed stable version directly. This also works after removing
the plugin itself.

```sh
miseblood use --dry-run --pin demo@1
miseblood use --pin demo@1
miseblood unuse --no-prune demo
```

The editor verifies the native backend and version receipts, then checks
the executable directory. It never launches the plugin or installs missing
plugin tools. Numeric selectors and a bare short name are supported for
stable `X.Y.Z` releases. The local editor requires a plain project without
a lockfile, a `[plugins]` section or global configuration layers. If the
project declares plugin origins, keep its `[tools]` entry in the same
configuration and use `miseblood install` directly.
