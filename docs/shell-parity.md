# Shell integration

Run the following commands in a fresh Bash 5.1+, Fish or Zsh session.
Inspect the generated script before evaluating it. Loading a script changes
only the current session.

## Manual refresh

Use `--no-hook-env` to load the shell function without changing the project
environment or registering prompt and directory hooks. Use `hook-env` to
request one refresh. This lets you inspect the exact commands before
applying them and control when a project takes effect.

```sh
miseblood activate bash --no-hook-env
eval "$(miseblood activate bash --no-hook-env)"
miseblood hook-env
eval "$(miseblood hook-env)"
miseblood deactivate
```

Substitute `zsh` for `bash` as appropriate. To use automatic refresh again,
deactivate first and activate without `--no-hook-env`. See the
[interactive shell guide](port.md#interactive-shells) for prompt hooks,
temporary selections and static shims.

Both `activate` and `hook-env` accept `-s SHELL` or `--shell=SHELL`. A shell
name may also follow `activate` directly. The default comes from the active
session, then `MISEBLOOD_SHELL`, `MISE_SHELL` or the login `SHELL`.
`-q` and `--quiet` leave errors visible. Hook invocations may include a
positive shell PID and `--reason precmd` or `--reason chpwd`. The hook
always checks the current project. It starts no background operations.

`miseblood complete`, `miseblood completion` and `miseblood completions`
all print the same [completion script](port.md#completion-and-prompt-behavior)
for the selected shell.

## Displaying changes at the prompt

Use `miseblood activate bash --status` or `miseblood hook-env -s bash --status`
to see tool versions, variable names and project paths on standard error.
Fish and Zsh accept the same flag. `+` means a new entry, `~` a changed
variable and `-` a removed entry. Only names appear for environment variables.
The active prompt keeps the previous report in private shell state, so
unchanged prompts stay quiet. One-shot `hook-env` reports the current selection.

To enable only specific messages in a trusted project, use these settings.

```toml
[settings.status]
show_tools = true
show_env = true
show_env_ignore = ["GO*", "PRIVATE_*"]
truncate = true
```

`MISE_STATUS_MESSAGE_SHOW_TOOLS`, `MISE_STATUS_MESSAGE_SHOW_ENV`,
`MISE_STATUS_MESSAGE_SHOW_ENV_IGNORE` and `MISE_STATUS_MESSAGE_TRUNCATE`
override these settings. Separate ignore patterns with commas. `--quiet`
and `--silent` suppress the messages. Static shims have no status hook.

## Installing completions

Run `miseblood completion bash --install` to save the Bash script. Substitute
`fish` or `zsh` for the other shells. Omit `--install` to inspect the script.
The installer writes one completion file and leaves startup files alone.

| Shell | Default destination | How it loads |
| --- | --- | --- |
| Bash | `~/.local/share/bash-completion/completions/miseblood` | Through bash-completion |
| Fish | `~/.config/fish/completions/miseblood.fish` | On demand |
| Zsh | `~/.local/share/zsh/site-functions/_miseblood` | Include its directory in `fpath` before `compinit` |

Completion suggests project tasks and aliases, supported task flags and
literal choices, tool names from the bundled registry, and versions from
the local tool store. For example, press Tab after `miseblood shell node@`
to list installed versions. Tab never installs tools, queries a remote
registry, runs project commands or evaluates dynamic usage completers.
`--no-config` disables project suggestions but keeps built-in names and
installed versions available.

The destinations respect `XDG_DATA_HOME` for Bash and Zsh and
`XDG_CONFIG_HOME` for Fish. Bash also respects `BASH_COMPLETION_USER_DIR`.
The script calls this build by absolute path. Repeat the command if the
binary moves. Add `--no-config` to disable project suggestions. The
installer updates its own scripts and requires `--force` to replace a
different user-owned text file. Links and unsafe permissions are refused.

### Completions supplied by installed tools

`miseblood completion bash --tool NAME` prints a static completion file
shipped with the active executable. Review this shell code before adding
`--install`. Bash, Fish and Zsh use the standard completion directories
under `share` or a `completions` directory within the selected installation.

An installation copies the current script. Repeat it when you switch tool
versions. Missing files and explicit `[completions]` opt-outs return status 3.
Project-defined generators and third-party commands never run during
discovery or installation. An installed completion runs in your shell when
the shell loads it.

## Fish

Fish 3.7 can load the generated scripts directly. The first two commands
enable automatic updates and completions. The last command restores the
environment and removes the session hooks.

```fish
miseblood activate fish | source
miseblood completion fish | source
miseblood deactivate
```

For manual control, use `miseblood activate fish --no-hook-env | source`
and `miseblood hook-env | source`. For a fixed shim directory instead, use
`miseblood activate fish --shims | source` followed by
`miseblood deactivate fish | source` when finished.

Automatic activation listens to Fish's directory and prompt events. It
preserves existing functions and refuses to overwrite universal variables
or private shell variables. A project alias becomes a temporary Fish
function only when the name is free. Its command must be valid Fish code.
Completion registration is independent and remains after deactivation.

Use `miseblood shell node@24` to select an installed version for the
session. Clear it with `miseblood sh --unset node`. All three shells support
these commands. Explicit activation in a nested shell takes precedence over
the parent shell marker and restores it on deactivation.

## Directory changes

In Bash, automatic activation wraps `cd`, `pushd` and `popd` only when the
name has no existing function or alias. A successful change refreshes the
project before the next command on the same input line. A failed change
keeps the original status and project. Zsh uses its native directory hook.
Both shells also check the project at the prompt, including when you
bypass a wrapper with `builtin cd`. Deactivation leaves later replacements
and other prompt hooks intact.

For executable task wrappers and Git hooks, see
[generating project files](generate.md).

## Shell aliases

A trusted `[shell_alias]` table defines commands for the active shell. A
child project can override a parent alias. Review these as executable
commands before trusting a project. An alias can change what a familiar
command such as `git` does.

```toml
[shell_alias]
gs = "git status"
proj = "cd {{ config_root | quote }}"
```

```sh
miseblood shell-alias ls
miseblood shell-alias get proj
miseblood shell-alias --json
```

Automatic sessions refresh aliases when the project changes. Bash and Zsh
restore preexisting aliases on deactivation. All three shells preserve
changes you make manually. Tasks and `exec` receive no aliases. Setting
`--no-env` on a manual refresh suppresses alias application.

For a user default, first review and approve the exact private configuration
directory as described under [user defaults](port.md#user-defaults).
The following commands edit only its `config.toml`.

```sh
miseblood shell-alias set gs "git status"
miseblood shell-alias set ll="ls -lh"
miseblood shell-alias unset ll
```

Alias names start with an ASCII letter or digit and can include `_`, `-`,
`+` and `.`. CLI names and shell control words are reserved. Commands must
fit on one line. Dollar references stay literal until you run the alias.
Use the `quote` filter for paths in Bash and Zsh. Only declarative templates
are supported. A malformed or unsupported alias stops the refresh.
