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
