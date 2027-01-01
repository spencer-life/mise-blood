"""Temporary version overrides in isolated, startup-file-free Bash and Zsh."""

import subprocess
from pathlib import Path

from integration.test_shell import SHELLS, ShellFixture


class ToolSelections(ShellFixture):
    def setUp(self):
        super().setUp()
        self.config = self.project / "mise.toml"
        self.config.write_text('[tools]\nnode="26.15.0"\n')
        self.store = Path(self.env["MISE_DATA_DIR"]) / "installs"
        for name, versions in {
            "node": ("24.9.0", "24.15.1", "26.15.0"),
            "go": ("1.26.1",),
        }.items():
            for version in versions:
                folder = self.store / name / version / "bin"
                folder.mkdir(parents=True)
                (folder / name).symlink_to("/usr/bin/true")

    def active(self, shell, code, *args, **extra):
        env = self.env | {"SHELL": SHELLS[shell][0]} | extra
        return self.session(shell, env, code, self.blood, shell, *args)

    def test_profile_stays_bound_for_tasks_current_and_overrides(self):
        self.config.write_text('[tools]\nnode="26"\n[tasks]\nprobe="echo main"\n')
        (self.project / "mise.qa.toml").write_text(
            '[tools]\nnode="24"\n[settings.task]\nskip=["probe"]\n'
        )
        code = r"""
        eval "$("$1" -E qa activate "$2")"
        unset MISE_ENV
        __mise_blood_hook
        [[ "$(command -v node)" == "$3/24.15.1/bin/node" ]]
        [[ "$(mise-blood current node)" == 24.15.1 ]]
        [[ "$(mise-blood -E other current node)" == 26.15.0 ]]
        mise-blood run -q probe
        [[ -z "${MISE_ENV+x}" ]]
        if eval "$("$1" -E other activate "$2")"; then exit 18; fi
        [[ "$(mise-blood current node)" == 24.15.1 ]]
        mise-blood deactivate
        eval "$("$1" -E other activate "$2")"
        [[ "$(mise-blood current node)" == 26.15.0 ]]
        mise-blood deactivate
        """
        for shell in self.dynamic_shells():
            for extra in ({}, {"MISE_ENV": "qa"}):
                with self.subTest(shell=shell, inherited=extra):
                    result = self.active(shell, code, self.store / "node", **extra)
                    self.assertEqual(result.stdout, "")
                    self.assertIn("deactivate before changing", result.stderr)

    def test_protected_profile_target_cannot_start_a_different_task(self):
        self.config.write_text('[tasks]\nprobe="touch wrong-project"\n')
        (self.project / "mise.qa.toml").write_text('[settings.task]\nskip=["probe"]\n')
        for shell in self.dynamic_shells():
            protections = [
                "export MISE_ENV=main; readonly MISE_ENV",
                "typeset -i MISE_ENV=1",
            ]
            if shell == "bash":
                protections.append(
                    "shopt -s localvar_inherit; export destination=main; "
                    "declare -n MISE_ENV=destination"
                )
            for protection in protections:
                with self.subTest(shell=shell, protection=protection):
                    code = (
                        protection
                        + r"""
                    eval "$("$1" -E qa activate "$2")"
                    if mise-blood run -q probe; then exit 18; fi
                    mise-blood deactivate
                    """
                    )
                    result = self.active(shell, code)
                    self.assertIn("protected MISE_ENV", result.stderr)
                    self.assertFalse((self.project / "wrong-project").exists())

    def test_leading_global_options_do_not_print_unevaluated_exports(self):
        code = r"""
        eval "$("$1" activate "$2")"
        mise-blood -v shell node@24
        [[ "$MISE_NODE_VERSION" == 24.15.1 ]]
        mise-blood --jobs 2 sh --unset node
        [[ -z "${MISE_NODE_VERSION+x}" ]]
        if mise-blood -E other shell node@24; then exit 17; fi
        [[ -z "${MISE_NODE_VERSION+x}" ]]
        mise-blood exec -- /usr/bin/printf '%s\n' shell deactivate
        mise-blood -q deactivate
        [[ -z "${__MBL_ACTIVE+x}" ]]
        """
        for shell in self.dynamic_shells():
            with self.subTest(shell=shell):
                result = self.active(shell, code)
                self.assertIn("use the active directory", result.stderr)
                self.assertEqual(result.stdout, "shell\ndeactivate\n")

    def test_preexisting_path_entries_cannot_shadow_the_selected_tool(self):
        code = r"""
        eval "$("$1" activate "$2")"
        mise-blood -q shell node@24
        [[ "$(command -v node)" == "$3/24.15.1/bin/node" ]]
        __mise_blood_hook
        [[ "$(command -v node)" == "$3/24.15.1/bin/node" ]]
        [[ "$(mise-blood current node)" == 24.15.1 ]]
        mise-blood deactivate
        [[ "$PATH" == "$4" ]]
        """
        base = self.store / "node"
        for shell in self.dynamic_shells():
            for first in (f"{base}/26.15.0/bin", self.env["PATH"]):
                path = f"{first}:{base}/24.15.1/bin:{self.env['PATH']}"
                with self.subTest(shell=shell, first=first):
                    result = self.active(shell, code, base, path, PATH=path)
                    self.assertEqual((result.stdout, result.stderr), ("", ""))

    def test_unfinished_slots_cannot_enter_or_stay_in_the_shell(self):
        code = r"""
        eval "$("$1" activate "$2")"
        mise-blood shell node@24
        [[ "$(command -v node)" == "$3/24.15.1/bin/node" ]]
        : > "$4"
        __mise_blood_hook
        [[ "$PATH" == "$5" ]]
        if mise-blood shell node@24.15.1; then exit 15; fi
        mise-blood sh -u node
        [[ "$(command -v node)" == "$3/26.15.0/bin/node" ]]
        mise-blood deactivate
        """
        state = Path(self.env["MISE_STATE_DIR"]) / "incomplete-installs"
        state.mkdir()
        (state / ".migrated").touch()
        for shell in self.dynamic_shells():
            for root in (state, Path(self.env["MISE_CACHE_DIR"])):
                for leaf in ("incomplete", "postinstall-token"):
                    marker = root / "node/24.15.1" / leaf
                    marker.parent.mkdir(parents=True, exist_ok=True)
                    with self.subTest(shell=shell, marker=marker):
                        result = self.active(
                            shell, code, self.store / "node", marker, self.env["PATH"]
                        )
                        self.assertTrue(marker.exists())
                        self.assertTrue(result.stderr)
                        marker.unlink()

    def test_raw_output_and_failures_match_mise(self):
        code = r"""
        eval "$("$1" activate "$2")"
        "$1" shell node@24
        "$1" sh nodejs@prefix:24
        "$1" shell node@system
        "$1" shell node@26.15.0 node@24.9.0
        "$1" shell core:node@24.9.0
        "$1" shell -u nodejs go
        "$1" shell --unset node@24
        "$1" shell --unset my-tool
        "$1" shell node@24 go@1.26.1 | /usr/bin/sort
        export MISE_NODE_VERSION=24.9.0 MISE_MY_TOOL_VERSION=1
        export MISE_VERSION=a MISE_TOOL_VERSION=b MISE_INSTALL_VERSION=c
        "$1" shell --unset --all | /usr/bin/sort
        for arg in --all -u --unknown node; do
            if "$1" shell "$arg" 2>/dev/null; then exit 20; else echo "$?"; fi
        done
        """
        for shell in self.dynamic_shells():
            with self.subTest(shell=shell):
                env = self.env | {"SHELL": SHELLS[shell][0]}
                expected = self.session(shell, env, code, self.reference, shell)
                actual = self.active(shell, code)
                self.assertEqual(actual.stdout, expected.stdout)
                self.assertEqual(actual.stderr, "")

    def test_activated_selection_matches_mise_after_prompt(self):
        code = r"""
        eval "$("$1" activate "$2")"
        "$3" shell node@24
        "$4"
        printf '%s\n' "$MISE_NODE_VERSION"
        command -v node
        "$3" sh node@24.9.0
        "$4"
        printf '%s\n' "$MISE_NODE_VERSION"
        command -v node
        "$3" sh -u node
        "$4"
        printf '%s\n' "${MISE_NODE_VERSION-unset}"
        command -v node
        """
        for shell in self.dynamic_shells():
            with self.subTest(shell=shell):
                env = self.env | {"SHELL": SHELLS[shell][0]}
                expected = self.session(
                    shell, env, code, self.reference, shell, "mise", "_mise_hook"
                )
                actual = self.active(shell, code, "mise-blood", "__mise_blood_hook")
                self.assertEqual(actual.stdout, expected.stdout)
                self.assertEqual(actual.stderr, "")

    def test_interactive_prompts_follow_directory_and_unset(self):
        sub = self.project / "sub"
        sub.mkdir()
        (sub / "mise.toml").write_text('[tools]\nnode="24.9.0"\n')
        code = r"""
eval "$("$BINARY" activate "$SESSION")"
mise-blood shell node@24
command -v node
cd sub
command -v node
mise-blood sh --unset node
command -v node
mise-blood shell node@26
mise-blood deactivate
printf '%s %s\n' "${MISE_NODE_VERSION-unset}" "$PATH"
exit 0
"""
        for shell in self.dynamic_shells():
            with self.subTest(shell=shell):
                result = subprocess.run(
                    [*SHELLS[shell], "-i"],
                    cwd=self.project,
                    env=self.env
                    | dict(
                        PS1="",
                        PS2="",
                        PROMPT="",
                        BINARY=str(self.blood),
                        SESSION=shell,
                        SHELL=SHELLS[shell][0],
                    ),
                    input=code,
                    capture_output=True,
                    text=True,
                    start_new_session=True,
                    timeout=10,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertNotIn("mise-blood:", result.stderr)
                self.assertEqual(
                    result.stdout.splitlines(),
                    [
                        str(self.store / "node" / version / "bin/node")
                        for version in ("24.15.1", "24.15.1", "24.9.0")
                    ]
                    + [f"unset {self.env['PATH']}"],
                )

    def test_restore_manual_overrides_and_remove_owned_function(self):
        code = r"""
        set -a
        export MISE_NODE_VERSION=24.9.0
        eval "$("$1" activate "$2")"
        mise-blood shell node@26 go@1.26.1
        [[ "$MISE_GO_VERSION" == 1.26.1 && "$GOROOT" == "$3/go/1.26.1" ]]
        [[ "$(command -v node)" == "$3/node/26.15.0/bin/node" ]]
        mise-blood sh node@24
        [[ "$(mise-blood current node)" == 24.15.1 ]]
        if /usr/bin/env | /usr/bin/grep -qE '^(__MBL_|BASH_FUNC_mise-blood)'; then
            exit 9
        fi
        eval "$("$1" deactivate)"
        [[ "$MISE_NODE_VERSION" == 24.9.0 && -z "${MISE_GO_VERSION+x}${GOROOT+x}" ]]
        if builtin typeset -f mise-blood >/dev/null 2>&1; then exit 10; fi
        eval "$("$1" activate "$2")"
        mise-blood shell node@26
        export MISE_NODE_VERSION=24.15.1
        mise-blood deactivate "$2"
        [[ "$MISE_NODE_VERSION" == 24.15.1 ]]
        eval "$("$1" activate "$2")"
        mise-blood shell node@26
        export MISE_GO_VERSION=1.26.1 MISE_INSTALL_VERSION=keep MISE_TOOL_VERSION=keep
        mise-blood sh --unset --all
        [[ "$(command -v node)" == "$3/node/26.15.0/bin/node" ]]
        mise-blood deactivate
        [[ -z "${MISE_NODE_VERSION+x}${MISE_GO_VERSION+x}" ]]
        [[ "$MISE_INSTALL_VERSION" == keep && "$MISE_TOOL_VERSION" == keep ]]
        printf '%s' "$PATH"
        """
        for shell in self.dynamic_shells():
            with self.subTest(shell=shell):
                result = self.active(shell, code, self.store)
                self.assertEqual(result.stderr, "")
                self.assertEqual(result.stdout, self.env["PATH"])

    def test_protected_targets_stop_the_whole_batch(self):
        code = r"""
        eval "$("$1" activate "$2")"
        if [[ "$2" == bash ]]; then
            protected=original
            declare -n MISE_GO_VERSION=protected
        else
            typeset -i MISE_GO_VERSION=111
        fi
        before="$(builtin typeset -p MISE_GO_VERSION)"
        prior="$PATH"
        if mise-blood shell node@24 go@1.26.1; then exit 7; fi
        if mise-blood sh --unset node go; then exit 8; fi
        [[ -z "${MISE_NODE_VERSION+x}" && "$PATH" == "$prior" ]]
        [[ "${protected-original}" == original ]]
        builtin test "$before" = "$(builtin typeset -p MISE_GO_VERSION)"
        mise-blood deactivate
        """
        for shell in self.dynamic_shells():
            with self.subTest(shell=shell):
                result = self.active(shell, code)
                self.assertIn("protected shell tool variable", result.stderr)
                self.assertEqual(result.stdout, "")

    def test_failed_hook_rolls_back_and_preserves_errexit(self):
        literal = "$(touch expanded) 'quoted' ; touch evaluated"
        self.config.write_text(f'[tools]\nnode="26.15.0"\n[env]\nVALUE="{literal}"\n')
        code = r"""
        eval "$("$1" activate "$2")"
        mise-blood shell node@24
        prior="$PATH"
        typeset GOROOT=local
        if mise-blood shell node@26 go@1.26.1; then exit 19; fi
        [[ "$-" == *e* && "$MISE_NODE_VERSION" == 24.15.1 ]]
        [[ "$GOROOT" == local && -z "${MISE_GO_VERSION+x}" && "$PATH" == "$prior" ]]
        printf '%s' "$VALUE"
        mise-blood deactivate
        [[ -z "${VALUE+x}${MISE_NODE_VERSION+x}" ]]
        """
        for shell in self.dynamic_shells():
            with self.subTest(shell=shell):
                result = self.active(shell, code)
                self.assertIn("protected shell variable GOROOT", result.stderr)
                self.assertEqual(result.stdout, literal)
                self.assertEqual(list(self.project.iterdir()), [self.config])

    def test_missing_unsafe_or_inactive_requests_never_install_or_eval(self):
        slot = self.store / "node" / "25.0.0"
        slot.mkdir()
        code = r"""
        if "$1" shell node@24; then exit 10; fi
        eval "$("$1" activate "$2" --shims)"
        if "$1" shell node@24; then exit 11; fi
        eval "$("$1" deactivate)"
        eval "$("$1" activate "$2")"
        prior="$PATH"
        for arg in node@99 node@25 'node@path:./bin' 'node@$(touch unwanted)' \
            'a[0]@1' 'node@24;touch unwanted' --flake --no-flake; do
            if mise-blood shell go@1.26.1 "$arg"; then exit 12; fi
        done
        if mise-blood sh -u 'tool'; then exit 13; fi
        if mise-blood shell --unset --all node; then exit 14; fi
        export MISE_DISABLE_TOOLS=node
        if mise-blood shell node@24; then exit 15; fi
        unset MISE_DISABLE_TOOLS
        [[ "$PATH" == "$prior" && -z "${MISE_NODE_VERSION+x}${MISE_GO_VERSION+x}" ]]
        mise-blood shell --help | /usr/bin/grep -q 'shell TOOL@VERSION'
        mise-blood deactivate
        if "$1" shell --unset node; then exit 16; fi
        """
        for shell in self.dynamic_shells():
            with self.subTest(shell=shell):
                result = self.active(shell, code)
                self.assertIn("not activated", result.stderr)
                self.assertIn("no usable local installation", result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertEqual(list(self.project.iterdir()), [self.config])
                self.assertFalse((slot.parent / "99").exists())
                for name in ("MISE_CACHE_DIR", "MISE_STATE_DIR", "HOME"):
                    self.assertEqual(list((self.root / name).iterdir()), [])

    def test_pinned_binary_profile_locks_and_revocation(self):
        shadow = self.project / "bin"
        shadow.mkdir()
        fake = shadow / "mise-blood"
        fake.write_text("#!/bin/sh\ntouch shadowed\n")
        fake.chmod(0o755)
        (self.project / "mise.qa.toml").write_text(
            '[tool_config]\nlocked=true\n[tools]\nnode="26"\n[env]\n_.path=["bin"]\n'
        )
        (self.project / "mise.qa.lock").write_text(
            'lockfile_version=3\n[[tools.node]]\nversion="26.15.0"\n'
            'backend="core:node"\nspecifiers=["26"]\n'
        )
        code = r"""
        eval "$("$1" -E qa activate "$2")"
        if mise-blood shell node@24; then exit 21; fi
        mise-blood shell node@26
        [[ "$MISE_NODE_VERSION" == 26.15.0 ]]
        export MISE_TRUSTED_CONFIG_PATHS=''
        if mise-blood shell go@1.26.1; then exit 22; fi
        mise-blood sh -u node
        [[ -z "${MISE_NODE_VERSION+x}${MISE_GO_VERSION+x}" ]]
        [[ "$PATH" == "$3" ]]
        mise-blood deactivate
        """
        for shell in self.dynamic_shells():
            with self.subTest(shell=shell):
                result = self.active(shell, code, self.env["PATH"])
                self.assertIn("lockfile", result.stderr)
                self.assertIn("untrusted", result.stderr)
                self.assertFalse((self.project / "shadowed").exists())
                self.assertEqual(result.stdout, "")

    def test_preexisting_or_later_wrappers_survive_activation(self):
        code = r"""
        if [[ "$2" == bash ]]; then shopt -s expand_aliases; fi
        alias mise-blood='printf "alias\n"'
        before="$(builtin alias mise-blood)"
        eval "$("$1" activate "$2")"
        if builtin typeset -f mise-blood >/dev/null 2>&1; then exit 7; fi
        eval "$("$1" deactivate)"
        builtin test "$before" = "$(builtin alias mise-blood)"
        builtin unalias mise-blood
        function mise-blood { printf 'existing\n'; }
        eval "$("$1" activate "$2")"
        mise-blood
        eval "$("$1" deactivate)"
        mise-blood
        builtin unset -f mise-blood
        eval "$("$1" activate "$2")"
        mise-blood shell node@24
        function mise-blood { printf 'later\n'; }
        eval "$("$1" deactivate)"
        mise-blood
        [[ -z "${MISE_NODE_VERSION+x}" ]]
        """
        for shell in self.dynamic_shells():
            with self.subTest(shell=shell):
                result = self.active(shell, code)
                self.assertEqual(result.stdout, "existing\nexisting\nlater\n")
                self.assertEqual(result.stderr, "")

    def test_manual_protection_after_selection_survives_deactivation(self):
        code = r"""
        eval "$("$1" activate "$2")"
        mise-blood shell node@24
        if [[ "$2" == bash ]]; then
            protected=24.15.1
            unset MISE_NODE_VERSION
            declare -n MISE_NODE_VERSION=protected
        else
            export -r MISE_NODE_VERSION
        fi
        before="$(builtin typeset -p MISE_NODE_VERSION)"
        eval "$(mise-blood deactivate)"
        builtin test "$before" = "$(builtin typeset -p MISE_NODE_VERSION)"
        [[ "${protected-24.15.1}" == 24.15.1 && "$PATH" == "$3" ]]
        """
        for shell in self.dynamic_shells():
            with self.subTest(shell=shell):
                result = self.active(shell, code, self.env["PATH"])
                self.assertEqual(result.stderr, "")
                self.assertEqual(result.stdout, "")
