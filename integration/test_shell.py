"""Test static shims and prompt hooks without reading real user startup files."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from bench.workloads import paired_env

ROOT = Path(__file__).resolve().parents[1]
SHELLS = {"bash": ["/bin/bash", "--noprofile", "--norc"], "zsh": ["/bin/zsh", "-df"]}


class ShellFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rust = shutil.which(os.getenv("MISE_ORIGINAL_BIN", "mise"))
        if not rust:
            raise FileNotFoundError("Set MISE_ORIGINAL_BIN to the Rust mise executable")
        cls.rust = Path(rust).resolve()
        cls.blood = Path(os.getenv("MISEBLOOD_BIN", ROOT / "build/miseblood")).resolve()
        if cls.rust.samefile(cls.blood):
            raise ValueError("The Rust and Blood binaries must be different")

    def setUp(self):
        sandbox = tempfile.TemporaryDirectory(prefix="mise-shell-")
        self.addCleanup(sandbox.cleanup)
        self.root = root = Path(sandbox.name).resolve()
        self.project = root / "project"
        self.project.mkdir()
        # Keep the reference executable's directory on PATH. This isolates
        # the user-shim prepend from Rust's extra CLI-directory adjustment.
        self.reference = root / "bin/mise"
        self.reference.parent.mkdir()
        self.reference.symlink_to(self.rust)
        self.shims = (
            root / """user's "quoted" shims $(touch injected) `touch extra` [*] !"""
        )
        self.shims.mkdir()
        for directory in (self.reference.parent, self.shims):
            program = directory / "fixture-tool"
            program.write_text("#!/bin/sh\nexit 99\n")
            program.chmod(0o755)
        self.env = {
            "PATH": f"{self.reference.parent}:/usr/bin:/bin",
            "LANG": "C.UTF-8",
            "NO_COLOR": "1",
            "MISE_TRUSTED_CONFIG_PATHS": str(self.project),
            "MISE_CEILING_PATHS": str(root),
            "MISE_OFFLINE": "1",
            "MISE_AUTO_INSTALL": "0",
            "MISE_SHIMS_DIR": str(self.shims),
        }
        for key in (
            "HOME",
            "TMPDIR",
            "MISE_CONFIG_DIR",
            "MISE_DATA_DIR",
            "MISE_STATE_DIR",
            "MISE_CACHE_DIR",
            "MISE_SYSTEM_CONFIG_DIR",
            "MISE_SYSTEM_DATA_DIR",
            "MISE_SYSTEM_PLUGINS_DIRS",
        ):
            (root / key).mkdir()
            self.env[key] = str(root / key)

    def invoke(self, command, env, *, ok=True):
        result = subprocess.run(
            command,
            cwd=self.project,
            env=paired_env(env),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if ok:
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            self.assertGreater(result.returncode, 0)
            self.assertEqual(result.stdout, "")
        return result

    def session(self, shell, env, code, *args):
        cmd = [*SHELLS[shell], "-c", "set -eu\n" + code, "fixture", *args]
        return self.invoke(cmd, env)

    def dynamic_shells(self):
        for shell, command in SHELLS.items():
            if Path(command[0]).is_file():
                yield shell


class ShellCompatibility(ShellFixture):
    def round_trip(self, shell):
        old = self.env["PATH"]
        for position, original in (
            ("missing", old),
            ("later", f"{old}:{self.shims}"),
            ("first", f"{self.shims}:{old}"),
        ):
            with self.subTest(shell=shell, position=position):
                env = dict(self.env, SHELL=SHELLS[shell][0], PATH=original)
                start = ["activate", shell, "--shims"]
                before = self.invoke([self.reference, *start], env).stdout
                after = self.invoke([self.blood, *start], env).stdout
                undo = self.invoke([self.blood, "deactivate", shell], env).stdout
                self.assertNotIn("hook-env", after + undo)
                expected = (
                    original if position == "first" else f"{self.shims}:{original}"
                )
                reference = self.session(
                    shell, env, 'eval "$1"\nprintf "%s" "$PATH"', before
                )
                self.assertEqual(reference.stdout, expected)
                native = self.session(
                    shell,
                    env,
                    """
                    eval "$1"
                    eval "$1"
                    printf '%s\\n' "$PATH"
                    command -v fixture-tool
                    eval "$2"
                    eval "$2"
                    printf '%s\\n' "$PATH"
                    """,
                    after,
                    undo,
                )
                self.assertEqual(native.stderr, "")
                self.assertEqual(
                    native.stdout,
                    f"{expected}\n{self.shims}/fixture-tool\n{original}\n",
                )
                self.assertEqual(list(self.project.iterdir()), [])
                self.assertEqual(list((self.root / "HOME").iterdir()), [])

        # Under allexport, session variables must remain private. Exercise a
        # second CLI invocation in the activated shell before undoing it.
        command = self.session(
            shell,
            dict(self.env, SHELL=SHELLS[shell][0]),
            """
            set -a
            start=$("$1" activate "$2" --shims)
            eval "$start"
            again=$("$1" activate "$2" --shims)
            [[ -z "$again" ]]
            undo=$("$1" deactivate "$2")
            eval "$undo"
            printf '%s' "$PATH"
            """,
            self.blood,
            shell,
        )
        self.assertEqual(command.stdout, old)

    def test_bash_round_trip(self):
        self.round_trip("bash")

    @unittest.skipUnless(Path("/bin/zsh").is_file(), "Zsh is not installed")
    def test_zsh_round_trip_with_unique_path(self):
        self.round_trip("zsh")
        env = dict(self.env, PATH=f"{self.env['PATH']}:{self.shims}")
        activate = self.invoke([self.blood, "activate", "--shims", "zsh"], env).stdout
        undo = self.invoke([self.blood, "deactivate", "zsh"], env).stdout
        result = self.session(
            "zsh",
            env,
            'typeset -U path\neval "$1"\neval "$2"\nprintf "%s" "$PATH"',
            activate,
            undo,
        )
        self.assertEqual(result.stdout, env["PATH"])

    def test_deactivation_keeps_intervening_edits(self):
        code = self.invoke([self.blood, "activate", "bash", "--shims"], self.env).stdout
        undo = self.invoke([self.blood, "deactivate", "bash"], self.env).stdout
        result = self.session(
            "bash",
            self.env,
            """
            eval "$1"
            export PATH="/different:$PATH"
            if eval "$2"; then exit 1; fi
            printf '%s' "$PATH"
            """,
            code,
            undo,
        )
        self.assertEqual(result.stdout, f"/different:{self.shims}:{self.env['PATH']}")
        self.assertIn("PATH changed", result.stderr)

    def test_restore_compares_paths_exactly_even_under_nocasematch(self):
        env = self.env | {"MISE_SHIMS_DIR": str(self.root / "Driver")}
        code = self.invoke([self.blood, "activate", "bash", "--shims"], env).stdout
        undo = self.invoke([self.blood, "deactivate", "bash"], env).stdout
        changed = f"{self.root}/driver:{self.env['PATH']}"
        result = self.session(
            "bash",
            env,
            """
            shopt -s nocasematch
            eval "$1"
            export PATH="$3"
            if eval "$2"; then exit 1; fi
            printf '%s' "$PATH"
            """,
            code,
            undo,
            changed,
        )
        self.assertEqual(result.stdout, changed)
        self.assertIn("PATH changed", result.stderr)

    def test_prompt_hooks_restore_state_across_projects(self):
        first = self.project / "first"
        second = self.project / "second"
        outside = self.root / "outside"
        for folder in (first, second, outside):
            folder.mkdir()
        (first / "mise.toml").write_text("""[env]
LABEL="first"
EMPTY="filled"
GONE=false
EXTRA="only first"
_.path=["bin","scripts"]
""")
        (second / "mise.toml").write_text("""[env]
LABEL="second"
ONLY_SECOND="yes"
_.path="bin"
""")
        env = self.env | {
            "LABEL": "prior",
            "EMPTY": "",
            "GONE": "before",
            "MISE_SHELL": "rust-shell",
            "__MISE_DIFF": "rust-diff",
            "__MISE_SESSION": "rust-session",
        }
        for shell in self.dynamic_shells():
            with self.subTest(shell=shell):
                result = self.session(
                    shell,
                    env,
                    r"""
                    cd "$3"
                    mise() { printf 'rust\n'; }
                    _mise_hook() { :; }
                    if [[ "$2" == bash ]]; then
                        PROMPT_COMMAND='_mise_hook'
                    else
                        typeset -U path
                        precmd_functions=(_mise_hook)
                        chpwd_functions=(_mise_hook)
                    fi
                    show() {
                        printf '%s|%s|%s|%s|%s|%s\n' "$LABEL" "$EMPTY" "${GONE-unset}" \
                            "${EXTRA-unset}" "${ONLY_SECOND-unset}" "$PATH"
                    }
                    move() {
                        cd "$1"
                        if [[ -n "${BASH_VERSION-}" ]]; then
                            for command_name in "${PROMPT_COMMAND[@]}"; do
                                "$command_name"
                            done
                        fi
                    }
                    start=$("$1" activate "$2")
                    eval "$start"
                    eval "$start"
                    show
                    move "$4"
                    show
                    move "$5"
                    show
                    move "$3"
                    undo=$("$1" deactivate)
                    eval "$undo"
                    eval "$undo"
                    show
                    if [[ "$2" == bash ]]; then
                        old='declare -- PROMPT_COMMAND="_mise_hook"'
                        [[ "$(declare -p PROMPT_COMMAND)" == "$old" ]]
                    else
                        [[ "${precmd_functions[*]}" == _mise_hook ]]
                        [[ "${chpwd_functions[*]}" == _mise_hook ]]
                    fi
                    [[ -z "${__MBL_FRAME+x}${__MBL_ACTIVE+x}" ]]
                    if typeset -f __miseblood_hook >/dev/null; then exit 2; fi
                    if typeset -f __miseblood_restore >/dev/null; then exit 3; fi
                    [[ "$MISE_SHELL" == rust-shell && "$__MISE_DIFF" == rust-diff ]]
                    [[ "$__MISE_SESSION" == rust-session ]]
                    mise
                    """,
                    self.blood,
                    shell,
                    first,
                    second,
                    outside,
                )
                path = env["PATH"]
                normal = f"prior||before|unset|unset|{path}"
                self.assertEqual(result.stderr, "")
                self.assertEqual(
                    result.stdout.splitlines(),
                    [
                        "first|filled|unset|only first|unset|"
                        f"{first}/bin:{first}/scripts:{path}",
                        f"second||before|unset|yes|{second}/bin:{path}",
                        normal,
                        normal,
                        "rust",
                    ],
                )

    def test_bash_refreshes_during_directory_changes_like_upstream(self):
        for folder in ["first", "second"]:
            (self.project / folder).mkdir()
            (self.project / folder / "mise.toml").write_text(
                f'[env]\nLABEL="{folder}"\n'
            )
        code = r"""
        eval "$("$1" activate bash)"
        cd first && printf 'cd=%s\n' "$LABEL"
        pushd ../second >/dev/null && printf 'pushd=%s\n' "$LABEL"
        if cd ./missing 2>/dev/null; then exit 1; fi
        printf 'failed=%s\n' "$LABEL"
        popd >/dev/null && printf 'popd=%s\n' "$LABEL"
        cd .. && printf 'left=%s\n' "${LABEL-removed}"
        eval "$("$1" deactivate)"
        """
        expected = [
            "cd=first",
            "pushd=second",
            "failed=second",
            "popd=first",
            "left=removed",
        ]
        for binary in (self.reference, self.blood):
            with self.subTest(binary=binary):
                result = self.session("bash", self.env, code, binary)
                self.assertEqual(result.stdout.splitlines(), expected)
                self.assertEqual(result.stderr, "")

    def test_bash_keeps_custom_directory_functions_and_later_replacements(self):
        code = r"""
        cd() { builtin cd "$@" && printf 'prior\n'; }
        alias popd="printf 'other'"
        shopt -s expand_aliases
        set -a
        eval "$("$1" activate bash)"
        [[ "$(alias popd)" == *other* ]]
        cd .
        [[ "$(type -t pushd)" == function ]]
        /bin/bash --noprofile --norc -c '[[ "$(type -t pushd)" == builtin ]]'
        pushd() { printf 'replacement\n'; }
        miseblood deactivate
        [[ "$(alias popd)" == *other* ]]
        cd .
        pushd
        unset -f cd pushd
        unalias popd
        eval "$("$1" activate bash)"
        for key in cd pushd popd; do [[ "$(type -t "$key")" == function ]]; done
        miseblood deactivate
        for key in cd pushd popd; do [[ "$(type -t "$key")" == builtin ]]; done
        """
        result = self.session("bash", self.env, code, self.blood)
        self.assertEqual(result.stdout.splitlines(), ["prior", "prior", "replacement"])
        self.assertEqual(result.stderr, "")

    def test_activation_restores_parent_shell_marker(self):
        (self.project / "mise.toml").write_text('[env]\nLABEL="current"\n')
        for shell in self.dynamic_shells():
            with self.subTest(shell=shell):
                result = self.session(
                    shell,
                    self.env | {"__MISEBLOOD_SHELL": "fish"},
                    r"""
                    eval "$("$1" activate "$2" --no-hook-env)"
                    eval "$(miseblood hook-env)"
                    printf '%s %s\n' "$__MISEBLOOD_SHELL" "$LABEL"
                    miseblood deactivate
                    printf '%s %s\n' "$__MISEBLOOD_SHELL" "${LABEL-removed}"
                    """,
                    self.blood,
                    shell,
                )
                self.assertEqual(result.stdout, f"{shell} current\nfish removed\n")

    def test_clean_interactive_prompts_refresh_after_cd_and_keep_exit_status(self):
        first = self.project / "first"
        second = self.project / "second"
        for folder in (first, second):
            folder.mkdir()
            (folder / "mise.toml").write_text(f'[env]\nLABEL="{folder.name}"\n')
        code = r"""
eval "$("$BINARY" activate "$SESSION")"
printf 'first=%s\n' "$LABEL"
cd "$NEXT"
printf 'next=%s\n' "$LABEL"
false
printf 'status=%s\n' "$?"
cd "$OUTSIDE"
printf 'outside=%s\n' "${LABEL-removed}"
eval "$("$BINARY" deactivate)"
printf 'final=%s\n' "$PATH"
exit 0
"""
        for shell in self.dynamic_shells():
            with self.subTest(shell=shell):
                env = self.env | {
                    "PS1": "",
                    "PS2": "",
                    "PROMPT": "",
                    "BINARY": str(self.blood),
                    "SESSION": shell,
                    "NEXT": str(second),
                    "OUTSIDE": str(self.root),
                    "SHELL": SHELLS[shell][0],
                }
                result = subprocess.run(
                    [*SHELLS[shell], "-i"],
                    input=code,
                    cwd=first,
                    env=paired_env(env),
                    text=True,
                    capture_output=True,
                    check=False,
                    start_new_session=True,
                    timeout=10,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertNotIn("miseblood:", result.stderr)
                self.assertEqual(
                    result.stdout.splitlines(),
                    [
                        "first=first",
                        "next=second",
                        "status=1",
                        "outside=removed",
                        f"final={env['PATH']}",
                    ],
                )

    def test_refresh_rechecks_same_directory_values_without_exporting_state(self):
        config = self.project / "mise.toml"
        for shell in self.dynamic_shells():
            with self.subTest(shell=shell):
                config.write_text(
                    '[env]\nLABEL="same"\nEXTRA="${INPUT}-project"\nGONE=false\n_.path="bin"\n'
                )
                env = self.env | {
                    "LABEL": "inherited",
                    "GONE": "saved",
                    "INPUT": "first",
                    "SHELL": SHELLS[shell][0],
                }
                result = self.session(
                    shell,
                    env,
                    r"""
                    set -a
                    if [[ "$2" == bash ]]; then shopt -s nocasematch; fi
                    prior="$PATH"
                    eval "$("$1" activate "$2")"
                    __miseblood_hook
                    [[ "$LABEL" == same && -z "${GONE+x}" ]]
                    [[ "$EXTRA" == first-project ]]
                    pattern='^(__MBL_|BASH_FUNC___miseblood_)'
                    if /usr/bin/env | /usr/bin/grep -qE "$pattern"; then
                        exit 9
                    fi
                    INPUT=second
                    __miseblood_hook
                    [[ "$EXTRA" == second-project ]]
                    printf '[env]\nLABEL="SAME"\n_.path="other"\n' > mise.toml
                    __miseblood_hook
                    builtin test "$LABEL" = SAME
                    [[ -z "${EXTRA+x}" && "$GONE" == saved ]]
                    [[ "$PATH" == "$PWD/other:$prior" ]]
                    LABEL=manual
                    PATH="/new:$PATH"
                    __miseblood_hook
                    builtin test "$LABEL" = SAME
                    __miseblood_hook
                    eval "$("$1" deactivate)"
                    [[ "$LABEL" == manual && "$PATH" == "/new:$prior" ]]
                    [[ -z "${__MBL_SNAPSHOT+x}${__MBL_PRIOR_PATH+x}" ]]
                    [[ -z "${__MBL_CURRENT_PATH+x}" ]]
                    printf done
                    """,
                    self.blood,
                    shell,
                )
                self.assertEqual(result.stdout, "done")
                self.assertEqual(result.stderr, "")

    def test_invalidated_same_directory_unloads_a_previous_environment(self):
        for shell in self.dynamic_shells():
            with self.subTest(shell=shell):
                (self.project / "mise.toml").write_text('[env]\nLABEL="configured"\n')
                result = self.session(
                    shell,
                    self.env | {"SHELL": SHELLS[shell][0], "LABEL": "prior"},
                    r"""
                    eval "$("$1" activate "$2")"
                    __miseblood_hook
                    [[ "$LABEL" == configured ]]
                    printf '[invalid]\nbad = [\n' > mise.toml
                    __miseblood_hook
                    [[ "$LABEL" == prior && -z "${__MBL_FRAME+x}${__MBL_SNAPSHOT+x}" ]]
                    eval "$("$1" deactivate)"
                    printf done
                    """,
                    self.blood,
                    shell,
                )
                self.assertEqual(result.stdout, "done")
                self.assertIn("invalid TOML", result.stderr)

    def test_bash_namerefs_are_not_dereferenced_on_apply_or_restore(self):
        (self.project / "mise.toml").write_text('[env]\nTARGET="value"\n')
        result = self.session(
            "bash",
            self.env,
            r"""
            declare -a items=(first)
            declare -n TARGET='items[$(touch injected; echo 0)]'
            code=$("$1" hook-env -s bash)
            if eval "$code"; then exit 7; fi
            unset -n TARGET
            eval "$code"
            unset TARGET
            declare -n TARGET='items[$(touch injected; echo 0)]'
            eval "$("$1" deactivate)"
            [[ -R TARGET && -z "${__MBL_FRAME+x}" ]]
            """,
            self.blood,
        )
        self.assertIn("protected shell variable TARGET", result.stderr)
        self.assertFalse((self.project / "injected").exists())

    def test_standalone_refresh_uses_restored_environment_and_unset_values(self):
        second = self.project / "next"
        second.mkdir()
        (self.project / "mise.toml").write_text(
            '[env]\nLABEL="${LABEL}-project"\nTO_REMOVE=false\n_.path="bin"\n'
        )
        (second / "mise.toml").write_text('[env]\nCHILD="${LABEL}-child"\n')
        env = self.env | {"LABEL": "before", "TO_REMOVE": ""}
        for shell in self.dynamic_shells():
            with self.subTest(shell=shell):
                result = self.session(
                    shell,
                    env | {"SHELL": SHELLS[shell][0]},
                    r"""
                    set -a
                    eval "$("$1" hook-env -s "$2")"
                    eval "$("$1" hook-env --shell "$2" --force)"
                    [[ "$LABEL" == before-project && -z "${TO_REMOVE+x}" ]]
                    cd "$3"
                    eval "$("$1" hook-env)"
                    [[ "$CHILD" == before-project-child ]]
                    private='^(__MBL_|BASH_FUNC___miseblood_)'
                    if /usr/bin/env | /usr/bin/grep -qE "$private"; then
                        exit 5
                    fi
                    eval "$("$1" deactivate "$2")"
                    [[ -z "${CHILD+x}" && -n "${TO_REMOVE+x}" && -z "$TO_REMOVE" ]]
                    printf '%s %s' "$LABEL" "$PATH"
                    """,
                    self.blood,
                    shell,
                    second,
                )
                self.assertEqual(result.stdout, f"before {env['PATH']}")
                self.assertEqual(result.stderr, "")

    def test_dynamic_shell_quoting_tools_and_absolute_hook_command(self):
        value = """a '" $(touch injected) `touch extra` $HOME !
line ☂ @KEY@ @SHELL@"""
        tools = self.project / """user's "tools" $(touch bad) `touch wrong` ! [*]"""
        tools.mkdir()
        binary = self.root / """host's binary $(touch crossed) [*]"""
        shutil.copy(self.blood, binary)
        fake = tools / "miseblood"
        fake.write_text("#!/bin/sh\ntouch shadowed\n")
        fake.chmod(0o755)
        install = Path(self.env["MISE_DATA_DIR"]) / "installs/node/24.9.0/bin"
        install.mkdir(parents=True)
        (install / "node").symlink_to("/usr/bin/true")
        (self.project / "mise.toml").write_text(
            '[tools]\nnode="24.9.0"\n[settings]\nenv_shell_expand=false\n[env]\n'
            f"LABEL={json.dumps(value, ensure_ascii=False)}\n"
            f"_.path={json.dumps(tools.name)}\n"
        )
        for shell in self.dynamic_shells():
            with self.subTest(shell=shell):
                result = self.session(
                    shell,
                    self.env | {"EXPECTED": value},
                    r"""
                    eval "$("$1" activate "$2")"
                    __miseblood_hook
                    builtin test "$LABEL" = "$EXPECTED"
                    command -v node
                    printf '%s\n' "$PATH"
                    eval "$("$1" deactivate "$2")"
                    [[ -z "${LABEL+x}" ]]
                    """,
                    binary,
                    shell,
                )
                self.assertEqual(result.stderr, "")
                self.assertEqual(
                    result.stdout.splitlines(),
                    [str(install / "node"), f"{tools}:{install}:{self.env['PATH']}"],
                )
                self.assertEqual(
                    {p.name for p in self.project.iterdir()}, {"mise.toml", tools.name}
                )
                self.assertEqual(list((self.root / "HOME").iterdir()), [])

    def test_deactivation_preserves_later_user_edits_and_unrelated_hooks(self):
        (self.project / "mise.toml").write_text(
            '[env]\nLABEL="project"\nGONE=false\n_.path=["bin","scripts"]\n'
        )
        original = f"{self.env['PATH']}:{self.project}/scripts"
        for shell in self.dynamic_shells():
            with self.subTest(shell=shell):
                result = self.session(
                    shell,
                    self.env | {"PATH": original, "LABEL": "old", "GONE": "old"},
                    r"""
                    before() { :; }
                    after() { :; }
                    if [[ "$2" == bash ]]; then
                        PROMPT_COMMAND=(before)
                    else
                        precmd_functions=(before)
                        chpwd_functions=(before)
                    fi
                    eval "$("$1" activate "$2")"
                    export PATH="/my-prefix:$PATH:/my-suffix"
                    export LABEL=edited GONE=edited
                    if [[ "$2" == bash ]]; then
                        PROMPT_COMMAND+=(after)
                    else
                        precmd_functions+=(after)
                        chpwd_functions+=(after)
                    fi
                    eval "$("$1" deactivate "$2")"
                    if [[ "$2" == bash ]]; then
                        [[ "${PROMPT_COMMAND[*]}" == 'before after' ]]
                    else
                        [[ "${precmd_functions[*]}" == 'before after' ]]
                        [[ "${chpwd_functions[*]}" == 'before after' ]]
                    fi
                    printf '%s %s %s' "$LABEL" "$GONE" "$PATH"
                    """,
                    self.blood,
                    shell,
                )
                self.assertEqual(
                    result.stdout, f"edited edited /my-prefix:{original}:/my-suffix"
                )
                self.assertEqual(result.stderr, "")

    def test_untrusted_transition_unloads_previous_project_without_delegation(self):
        other = self.root / "untrusted"
        other.mkdir()
        (self.project / "mise.toml").write_text(
            '[env]\nLABEL="trusted"\n_.path="bin"\n'
        )
        (other / "mise.toml").write_text('[env]\nLABEL="private-value"\n')
        fallback = self.root / "fallback"
        fallback.write_text("#!/bin/sh\ntouch delegated\n")
        fallback.chmod(0o755)
        for shell in self.dynamic_shells():
            with self.subTest(shell=shell):
                result = self.session(
                    shell,
                    self.env | {"MISEBLOOD_FALLBACK": str(fallback)},
                    r"""
                    eval "$("$1" activate "$2")"
                    [[ "$LABEL" == trusted ]]
                    cd "$3"
                    if [[ "$2" == bash ]]; then __miseblood_hook; fi
                    [[ -z "${LABEL+x}" ]]
                    printf '%s' "$PATH"
                    eval "$("$1" deactivate)"
                    """,
                    self.blood,
                    shell,
                    other,
                )
                self.assertEqual(result.stdout, self.env["PATH"])
                self.assertIn("untrusted", result.stderr)
                self.assertNotIn("private-value", result.stderr)
                self.assertFalse((other / "delegated").exists())

    def test_protected_targets_fail_before_applying_any_change(self):
        config = self.project / "mise.toml"
        for key in (
            "MISE_TRUSTED_CONFIG_PATHS",
            "PROMPT_COMMAND",
            "PATH",
            "IFS",
            "SHELL",
            "BASH_ENV",
            "LD_PRELOAD",
            "__MISE_DIFF",
            "__MBL_FRAME",
        ):
            config.write_text(f'[env]\nA="first"\n{key}="private-value"\n')
            result = self.invoke(
                [self.blood, "hook-env", "-s", "bash"], self.env, ok=False
            )
            self.assertNotIn("private-value", result.stderr)
        config.write_text('[env]\nA="first"\nTARGET="$(touch injected)"\n')
        for shell in self.dynamic_shells():
            for protection in (
                "typeset -i TARGET=1",
                "readonly TARGET=old",
                "typeset -a TARGET=(old)",
                "TARGET=local",
            ):
                with self.subTest(shell=shell, protection=protection):
                    result = self.session(
                        shell,
                        self.env,
                        protection
                        + "\n"
                        + r"""
                        snippet=$("$1" hook-env -s "$2")
                        if eval "$snippet"; then exit 7; fi
                        [[ -z "${A+x}${__MBL_FRAME+x}" ]]
                        """,
                        self.blood,
                        shell,
                    )
                    self.assertIn("protected shell variable", result.stderr)
                    self.assertFalse((self.project / "injected").exists())

    def test_hook_environment_matches_rust_for_local_values(self):
        (self.project / "mise.toml").write_text(
            '[env]\nLABEL="two words"\nCLEAR=false\n_.path="bin"\n'
        )
        env = self.env | {"CLEAR": "before"}
        for shell in self.dynamic_shells():
            values = []
            for binary in (self.reference, self.blood):
                snippet = self.invoke([binary, "hook-env", "-s", shell], env).stdout
                result = self.session(
                    shell,
                    env,
                    r"""
                    eval "$1"
                    printf '%s %s %s' "$LABEL" "${CLEAR-unset}" "$PATH"
                    """,
                    snippet,
                )
                values.append(result.stdout)
            self.assertEqual(*values)

    def test_profiles_reapply_and_direct_refresh_uses_the_new_request(self):
        (self.project / "mise.toml").write_text('[env]\nLABEL="base"\n')
        (self.project / "mise.qa.toml").write_text('[env]\nLABEL="qa"\n')
        target = self.project / "other"
        target.mkdir()
        (target / "mise.toml").write_text('[env]\nLABEL="other"\n')
        for shell in self.dynamic_shells():
            with self.subTest(shell=shell):
                result = self.session(
                    shell,
                    self.env,
                    r"""
                    eval "$("$1" -E qa activate "$2")"
                    __miseblood_hook
                    [[ "$LABEL" == qa ]]
                    eval "$("$1" deactivate)"
                    eval "$("$1" hook-env -s "$2")"
                    [[ "$LABEL" == base ]]
                    eval "$("$1" -C "$3" hook-env -s "$2")"
                    [[ "$LABEL" == other ]]
                    eval "$("$1" -E qa hook-env -s "$2")"
                    [[ "$LABEL" == qa ]]
                    eval "$("$1" --no-config hook-env -s "$2")"
                    [[ -z "${LABEL+x}${__MBL_FRAME+x}" ]]
                    """,
                    self.blood,
                    shell,
                    target,
                )
                self.assertEqual(result.stderr, "")

    def test_manual_refresh_mode_matches_upstream_without_prompt_side_effects(self):
        (self.project / "mise.toml").write_text('[env]\nLABEL="installed"\n')
        for shell in self.dynamic_shells():
            for binary in (self.reference, self.blood):
                with self.subTest(shell=shell, binary=binary):
                    result = self.session(
                        shell,
                        self.env | {"SHELL": SHELLS[shell][0]},
                        r"""
                        setup=$("$1" activate --no-hook-env -q -s "$2")
                        eval "$setup"
                        [[ -z "${LABEL+x}" ]]
                        if [[ "$2" == bash ]]; then
                            [[ -z "${PROMPT_COMMAND+x}" ]]
                        else
                            [[ -z "${precmd_functions+x}${chpwd_functions+x}" ]]
                        fi
                        refresh=$("$1" hook-env --force --shell="$2" \
                            --reason precmd --shell-pid $$)
                        eval "$refresh"
                        printf '%s\n' "$LABEL"
                        cd "$3"
                        printf '%s\n' "$LABEL"
                        eval "$("$1" hook-env --reason=chpwd --shell-pid=$$)"
                        printf '%s\n' "${LABEL-removed}"
                        eval "$("$1" deactivate)"
                        """,
                        binary,
                        shell,
                        self.root,
                    )
                    self.assertEqual(
                        result.stdout.splitlines(),
                        ["installed", "installed", "removed"],
                    )

    def test_activation_uses_current_shell_and_respects_manual_mode(self):
        (self.project / "mise.toml").write_text('[env]\nLABEL="project"\n')
        for shell in self.dynamic_shells():
            other = "bash" if shell == "zsh" else "zsh"
            result = self.session(
                shell,
                self.env | {"SHELL": f"/bin/{other}", "MISEBLOOD_SHELL": shell},
                r"""
                setup=$("$1" activate --no-hook-env)
                eval "$setup"
                eval "$setup"
                [[ -z "${LABEL+x}" && "$__MISEBLOOD_SHELL" == "$2" ]]
                unset MISEBLOOD_SHELL
                if eval "$("$1" activate "$2")"; then exit 3; fi
                eval "$(miseblood hook-env --reason=precmd)"
                printf '%s\n' "$LABEL"
                miseblood deactivate
                [[ -z "${LABEL+x}${__MBL_ACTIVE+x}${__MISEBLOOD_SHELL+x}" ]]
                """,
                self.blood,
                shell,
            )
            self.assertEqual(result.stdout, "project\n")
            self.assertIn("deactivate", result.stderr)
            env = self.env | {"SHELL": SHELLS[shell][0]}
            self.assertEqual(
                self.invoke([self.blood, "activate", "--shims"], env).stdout,
                self.invoke([self.blood, "activate", shell, "--shims"], env).stdout,
            )

    def test_static_shims_and_dynamic_hooks_do_not_overlap(self):
        (self.project / "mise.toml").write_text('[env]\nLABEL="base"\n')
        for shell in self.dynamic_shells():
            with self.subTest(shell=shell):
                result = self.session(
                    shell,
                    self.env,
                    r"""
                    eval "$("$1" activate "$2" --shims)"
                    if eval "$("$1" hook-env -s "$2")"; then exit 2; fi
                    if eval "$("$1" activate "$2")"; then exit 3; fi
                    [[ -z "${LABEL+x}${__MBL_ACTIVE+x}${__MBL_FRAME+x}" ]]
                    eval "$("$1" deactivate)"
                    eval "$("$1" activate "$2")"
                    if eval "$("$1" activate "$2" --shims)"; then exit 4; fi
                    eval "$("$1" deactivate)"
                    printf '%s' "$PATH"
                    """,
                    self.blood,
                    shell,
                )
                self.assertEqual(result.stdout, self.env["PATH"])
                self.assertIn("shim", result.stderr)

    def test_dynamic_path_handles_case_variants_without_disturbing_user_entries(self):
        (self.project / "mise.toml").write_text('[env]\n_.path="Bin"\n')
        old = f"{self.project}/bin:{self.env['PATH']}"
        result = self.session(
            "bash",
            self.env | {"PATH": old},
            r"""
            shopt -s nocasematch
            eval "$("$1" activate bash)"
            printf '%s\n' "$PATH"
            eval "$("$1" deactivate)"
            printf '%s\n' "$PATH"
            """,
            self.blood,
        )
        self.assertEqual(result.stdout.splitlines(), [f"{self.project}/Bin:{old}", old])

    def test_dynamic_refuses_invalid_paths_policies_and_missing_installs(self):
        for override in (
            {"PATH": "/bin::/usr/bin"},
            {"PATH": "relative:/usr/bin"},
            {"MISE_PARANOID": "1"},
            {"MISE_SANDBOX_DENY_ALL": "1"},
            {"__MBL_FRAME": "foreign"},
        ):
            for cmd in (["activate", "bash"], ["hook-env", "-s", "bash"]):
                self.invoke([self.blood, *cmd], self.env | override, ok=False)
        for config in (
            '[env]\n_.path="x:/bin"\n',
            '[tools]\nnode="24.9.0"\n',
            '[hooks]\nenter="touch injected"\n',
        ):
            (self.project / "mise.toml").write_text(config)
            self.invoke([self.blood, "hook-env", "-s", "bash"], self.env, ok=False)
        self.assertFalse((self.project / "injected").exists())
        self.assertEqual(list(Path(self.env["MISE_DATA_DIR"]).iterdir()), [])

    def test_unsupported_forms_and_unsafe_paths_emit_nothing(self):
        for args in (
            ["activate", "unknown"],
            ["activate", "zsh", "--no-hook"],
            ["activate", "unknown", "--shims"],
            ["activate", "bash", "--shims", "--status"],
            ["deactivate", "unknown"],
            ["hook-env", "-s", "unknown"],
            ["hook-env", "--unknown"],
        ):
            self.invoke([self.blood, *args], self.env, ok=False)
        for override in (
            {"MISE_SHIMS_DIR": "/tmp/a:/tmp/b"},
            {"MISE_SHIMS_DIR": "relative"},
            {"MISE_SHIMS_DIR": "/unsafe\nnewline"},
            {"PATH": "/bin::/usr/bin"},
            {"PATH": ".:/bin"},
            {"MISE_PARANOID": "1"},
            {"MISE_SANDBOX_DENY_ALL": "1"},
        ):
            self.invoke(
                [self.blood, "activate", "bash", "--shims"],
                self.env | override,
                ok=False,
            )
        self.assertEqual(list(self.project.iterdir()), [])
        self.assertEqual(list((self.root / "HOME").iterdir()), [])


if __name__ == "__main__":
    unittest.main()
