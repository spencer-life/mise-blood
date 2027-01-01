# Shell integration

Run the following commands in a new Bash 5.1+ or Zsh session. They affect
only the current session. Inspect the generated script before evaluating it.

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

## Directory changes

In Bash, automatic activation wraps `cd`, `pushd` and `popd` only when the
name has no existing function or alias. A successful change refreshes the
project before the next command on the same input line. A failed change
keeps the original status and project. Zsh uses its native directory hook.
Both shells also check the project at the prompt, including when you
bypass a wrapper with `builtin cd`. Deactivation leaves later replacements
and other prompt hooks intact.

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

An automatic Bash or Zsh session refreshes aliases when the project
changes. Deactivation restores a preexisting alias and preserves changes
you made manually. Tasks and `exec` receive no aliases. Setting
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
