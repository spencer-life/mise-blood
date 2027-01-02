# Reuse installed runtimes

`miseblood sync` links existing Node, Python and Ruby installations into the private Linux tool store. It reads provider directories without running their CLIs or loading shell startup files.

```sh
miseblood sync node --nvm --nodenv --dry-run --json
miseblood sync node --nvm --nodenv
miseblood sync python --pyenv
miseblood sync ruby --brew
miseblood ls --installed
```

## Sources

| Command | Directory | Default |
| --- | --- | --- |
| `sync node --brew` | `$HOMEBREW_PREFIX/opt/node@*` | `/home/linuxbrew/.linuxbrew/opt` |
| `sync node --nvm` | `$NVM_DIR/versions/node` | `~/.nvm/versions/node` |
| `sync node --nodenv` | `$NODENV_ROOT/versions` | `~/.nodenv/versions` |
| `sync python --pyenv` | `$PYENV_ROOT/versions` | `~/.pyenv/versions` |
| `sync ruby --brew` | `$HOMEBREW_PREFIX/opt/ruby@*` | `/home/linuxbrew/.linuxbrew/opt` |

Choose one or more providers per command. Homebrew takes priority over nvm, then nodenv, regardless of flag order. The `settings.node.nvm_dir` and `settings.node.nodenv_root` configuration keys supply defaults when the corresponding environment variables are unset. Set `HOMEBREW_PREFIX` explicitly for a custom Homebrew location.

## Trust and recovery

Review and trust the provider directory and any resolved target outside it, including Homebrew's Cellar. These tools can run in every project that selects their versions. Trust the project separately. A missing, untrusted provider never authorizes a removal.

Use `--dry-run` to inspect changes or `--dry-run-code` for exit code 1 when changes are pending. Add `--json` for an array of changes with `action`, `version`, `provider`, `target` and `previous`. Previewing creates no files. With `--json` alone the links change and the command prints the applied plan.

A sync never replaces managed installations, runtime aliases or links from an unselected provider. If a selected provider no longer supplies a version, the original link moves intact to `.miseblood-sync` under the private data directory. Replacements keep the previous link there too. Inspect it with `readlink` and restore only into a vacant version slot. Each change takes the corresponding install lock. If another writer wins a race, rerun the preview before continuing.

Sync requires private data, cache and state directories, the legacy layout and an unlocked configuration. It leaves configuration files, lockfiles and shims unchanged. Run `miseblood reshim` after selecting the desired tools if you use shims.
