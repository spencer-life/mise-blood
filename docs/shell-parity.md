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
