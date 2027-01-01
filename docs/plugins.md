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

## Local asdf plugins

After reviewing a local plugin and approving its directory, link it by
name or infer the name from its directory. For example, with the approved
directory `./asdf-demo` in a trusted project, run the following.

```sh
miseblood plugins link ./asdf-demo
miseblood plugins ls
miseblood plugins uninstall demo
```

A plugin needs executable files at `bin/list-all` and `bin/install`. They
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
