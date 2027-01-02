"""Exercise Fish with disposable homes, no startup files and no network."""

import json
import os
import pty
import shutil
import signal
import unittest
from pathlib import Path

from bench.workloads import paired_env
from integration.test_completion import PROMPT, read_prompt
from integration.test_shell import ShellFixture

FISH = shutil.which("fish")


class FishCode(ShellFixture):
    def test_fish_commands_are_available_without_a_local_fish_install(self):
        env = self.env | {"SHELL": "/opt/other/fish"}
        for args, marker in (
            (["activate", "fish"], "--on-event fish_prompt"),
            (["activate", "--shims"], "set -gx PATH"),
            (["deactivate"], "__miseblood_remove"),
            (["hook-env", "--shell=fish"], "__miseblood_restore"),
            (["completions", "fish"], "builtin complete"),
            (["complete", "fish"], "builtin complete"),
        ):
            with self.subTest(args=args):
                self.assertIn(marker, self.invoke([self.blood, *args], env).stdout)

    def test_refuse_fish_controls_and_untrusted_config(self):
        config = self.project / "mise.toml"
        cmd = [self.blood, "hook-env", "-s", "fish"]
        for source in (
            '[env]\nfish_function_path="/tmp"\n',
            '[env]\nversion="bad"\n',
            '[shell_alias]\nfish_prompt="touch prompt"\n',
            '[hooks]\nenter="touch injected"\n',
        ):
            config.write_text(source)
            self.invoke(cmd, self.env, ok=False)
        config.write_text('[env]\nLABEL="bad"\n')
        self.invoke(cmd, self.env | {"MISE_TRUSTED_CONFIG_PATHS": ""}, ok=False)
        self.assertEqual(list(self.project.iterdir()), [config])


@unittest.skipUnless(FISH, "Fish is not installed")
class FishSession(ShellFixture):
    def setUp(self):
        super().setUp()
        self.config = self.project / "mise.toml"
        self.env.update(
            SHELL=FISH,
            BINARY=str(self.blood),
            PROJECT=str(self.project),
            MARK=PROMPT,
            TERM="xterm",
            FUNCTIONS=str(Path(FISH).resolve().parents[1] / "share/fish/functions"),
        )
        startup = Path(self.env["HOME"]) / ".config/fish/config.fish"
        startup.parent.mkdir(parents=True)
        startup.write_text("touch startup-ran\n")

    def fish(self, script, *, error="", **overrides):
        result = self.invoke(
            [FISH, "-N", "-c", "set fish_function_path\n" + script],
            self.env | overrides,
        )
        if error:
            self.assertIn(error, result.stderr)
        else:
            self.assertEqual(result.stderr, "")
        return result.stdout

    def test_directory_changes_match_reference(self):
        self.config.write_text('[env]\nLABEL="project"\n_.path="./bin"\n')
        script = r"""
        set fish_function_path $FUNCTIONS
        set -gx LABEL original
        $BINARY activate fish | source
        printf '%s %s\n' "$LABEL" "$PATH"
        cd ..
        printf '%s %s\n' "$LABEL" "$PATH"
        cd "$PROJECT"
        printf '%s %s\n' "$LABEL" "$PATH"
        $CLI deactivate
        printf '%s %s\n' "$LABEL" "$PATH"
        """
        rust = self.fish(script, BINARY=str(self.reference), CLI="mise")
        blood = self.fish(script, CLI="miseblood")
        self.assertEqual(blood, rust)
        self.assertEqual(
            blood.splitlines(),
            [
                f"project {self.project}/bin:{self.env['PATH']}",
                f"original {self.env['PATH']}",
            ]
            * 2,
        )
        self.assertEqual(list(self.project.iterdir()), [self.config])

    def test_static_shims_restore_without_erasing_later_edits(self):
        result = self.fish(
            r"""
        $BINARY activate fish --shims | source
        $BINARY activate --shims fish | source
        echo "$PATH"
        $BINARY deactivate | source
        echo "$PATH"
        $BINARY activate --shims | source
        set -gx PATH /mine $PATH
        $BINARY deactivate fish | source
        echo "$PATH"
        """,
            error="PATH changed",
        )
        old = self.env["PATH"]
        self.assertEqual(
            result.splitlines(),
            [f"{self.shims}:{old}", old, f"/mine:{self.shims}:{old}"],
        )
        self.assertEqual(list(self.project.iterdir()), [])

    def test_manual_refresh_keeps_private_state_and_lists(self):
        self.config.write_text('[env]\nREMOVE=false\nLABEL="project"\n_.path="bin"\n')
        result = self.fish(r"""
        set -gx LABEL 'two words' 'third'
        set -gx REMOVE present
        $BINARY activate --no-hook-env fish | source
        echo "manual:$LABEL:$REMOVE"
        miseblood hook-env | source
        miseblood hook-env -s fish | source
        echo "active:$LABEL:$REMOVE:$PATH"
        command /usr/bin/env | string match '__MBL_*'
        cd ..
        emit fish_prompt
        echo "unchanged:$LABEL"
        miseblood deactivate
        echo "restored:$LABEL[1]:$LABEL[2]:$REMOVE:$PATH"
        set --names | string match '__MBL_*'
        functions --all --names | string match '__miseblood*'
        true
        """)
        path = self.env["PATH"]
        self.assertEqual(
            result.splitlines(),
            [
                "manual:two words third:present",
                f"active:project::{self.project}/bin:{path}",
                "unchanged:project",
                f"restored:two words:third:present:{path}",
            ],
        )

    def test_literal_data_aliases_and_edits_survive_reload(self):
        value = "quoted ' \\ (touch bad) $HOME\n@KEY@ @EXE@ ☂"
        folder = self.project / "user's (touch injected) [*] \\name"
        folder.mkdir()
        binary = self.root / "user's (touch crossed) @MODE@ \\program"
        shutil.copy(self.blood, binary)
        self.config.write_text(
            "[settings]\nenv_shell_expand=false\n[env]\n"
            f"LABEL={json.dumps(value, ensure_ascii=False)}\n"
            f"_.path={json.dumps(folder.name)}\n"
            "[shell_alias]\n"
            "greet='echo hi'\n"
            "existing='echo overwritten'\n"
            "danger='touch alias-ran'\n"
            "ls='ls -d'\n"
        )
        result = self.fish(
            r"""
        function existing; echo original; end
        $BINARY activate fish | source
        $BINARY activate fish | source
        echo "$LABEL"
        echo "$PATH"
        greet 'hello; touch second'
        existing
        ls .
        function greet; echo replacement; end
        emit fish_prompt
        set -gx PATH /mine $PATH /later
        set -gx LABEL edited
        miseblood deactivate
        greet
        echo "$LABEL:$PATH"
        functions --names --all | string match danger
        true
        """,
            BINARY=str(binary),
        )
        path = self.env["PATH"]
        self.assertEqual(
            result,
            f"{value}\n{folder}:{path}\nhi hello; touch second\noriginal\n.\n"
            f"replacement\nedited:/mine:{path}:/later\n",
        )
        self.assertCountEqual(self.project.iterdir(), [folder, self.config])

    def test_protected_target_prevents_partial_changes(self):
        self.config.write_text('[env]\nFIRST="first"\nTARGET="value"\n_.path="bin"\n')
        result = self.fish(
            r"""
        set -gu TARGET mine
        $BINARY activate fish | source
        echo "$FIRST:$TARGET:$PATH"
        miseblood deactivate
        """,
            error="protected shell variable TARGET",
        )
        self.assertEqual(result, f":mine:{self.env['PATH']}\n")

    def install_tools(self):
        self.config.write_text('[tools]\nnode="26.15.0"\n')
        store = Path(self.env["MISE_DATA_DIR"]) / "installs"
        for name, versions in {
            "node": ("24.9.0", "24.15.1", "26.15.0"),
            "go": ("1.26.1",),
        }.items():
            for version in versions:
                folder = store / name / version / "bin"
                folder.mkdir(parents=True)
                (folder / name).symlink_to("/usr/bin/true")
        return store

    def test_session_selectors_preflight_and_restore(self):
        store = self.install_tools()
        result = self.fish(
            r"""
            set -gx MISEBLOOD_TOOL_NODE 24.9.0
            set -gx MISE_NODE_VERSION untouched
            $BINARY activate fish | source
            miseblood -v shell node@24
            echo "selected:$MISEBLOOD_TOOL_NODE"
            command -s node
            miseblood shell node@26 go@9
            echo "failed:$status:$MISEBLOOD_TOOL_NODE"
            miseblood shell node@26 go@1
            emit fish_prompt
            echo "$MISEBLOOD_TOOL_NODE:$MISEBLOOD_TOOL_GO"
            miseblood current node
            miseblood --jobs 2 sh --unset go
            echo "cleared:$MISEBLOOD_TOOL_GO"
            miseblood exec -- /usr/bin/printf '%s\n' shell deactivate
            miseblood -q deactivate
            echo "restored:$MISEBLOOD_TOOL_NODE:$MISE_NODE_VERSION:$PATH"
            set --names | string match '__MBL_*'
            true
            """,
            error="no usable local installation",
        )
        self.assertEqual(
            result.splitlines(),
            [
                "selected:24.15.1",
                f"{store}/node/24.15.1/bin/node",
                "failed:1:24.15.1",
                "26.15.0:1.26.1",
                "26.15.0",
                "cleared:",
                "shell",
                "deactivate",
                f"restored:24.9.0:untouched:{self.env['PATH']}",
            ],
        )

    def test_nested_session_restores_parent_shell_marker(self):
        self.config.write_text('[env]\nLABEL="current"\n')
        result = self.fish(
            r"""
            $BINARY activate fish --no-hook-env | source
            miseblood hook-env | source
            echo "$__MISEBLOOD_SHELL:$LABEL"
            miseblood deactivate
            echo "$__MISEBLOOD_SHELL:$LABEL"
            """,
            **{"__MISEBLOOD_SHELL": "bash"},
        )
        self.assertEqual(result.splitlines(), ["fish:current", "bash:"])

    def test_bound_profile_and_explicit_unset_all(self):
        self.install_tools()
        (self.project / "mise.qa.toml").write_text('[tools]\nnode="24"\n')
        result = self.fish(
            r"""
            $BINARY -E qa activate fish | source
            miseblood current node
            miseblood -E main current node
            miseblood shell node@26 go@1
            miseblood current node
            miseblood -E main shell node@24
            echo "unchanged:$status:$MISEBLOOD_TOOL_NODE"
            miseblood sh --unset --all
            echo "unset:$MISEBLOOD_TOOL_NODE:$MISEBLOOD_TOOL_GO"
            miseblood current node
            miseblood shell node@26
            set -gx MISEBLOOD_TOOL_NODE edited
            miseblood deactivate
            echo "final:$MISEBLOOD_TOOL_NODE:$MISE_ENV"
            """,
            error="use the active directory",
        )
        self.assertEqual(
            result.splitlines(),
            [
                "24.15.1",
                "26.15.0",
                "26.15.0",
                "unchanged:1:26.15.0",
                "unset::",
                "24.15.1",
                "final:edited:",
            ],
        )

    def test_protected_selector_leaves_entire_batch_untouched(self):
        self.install_tools()
        result = self.fish(
            r"""
            set -gu MISEBLOOD_TOOL_GO private
            $BINARY activate fish | source
            miseblood shell node@24 go@1
            echo "attempt:$status:$MISEBLOOD_TOOL_NODE:$MISEBLOOD_TOOL_GO"
            miseblood current node
            miseblood deactivate
            """,
            error="protected shell tool variable",
        )
        self.assertEqual(result.splitlines(), ["attempt:1::private", "26.15.0"])

    def test_real_prompt_rechecks_files_and_completion(self):
        self.config.write_text('[env]\nLABEL="before"\n')
        pid, fd = pty.fork()
        if pid == 0:
            try:
                os.chdir(self.project)
                os.execve(FISH, [FISH, "-N", "-i"], paired_env(self.env))
            finally:
                os._exit(127)

        def enter(line):
            os.write(fd, (line + "\n").encode())
            return read_prompt(fd)

        try:
            enter('function fish_prompt; builtin printf "%s" "$MARK"; end')
            enter("$BINARY activate fish | source")
            show = r"""printf 'value<%s>\n' "$LABEL" """
            self.assertIn(b"value<before>", enter(show))
            self.config.write_text(
                '[env]\nLABEL="after"\n[tasks."ci:check"]\nrun="touch ran"\n'
            )
            enter("false")
            self.assertIn(b"status<1>", enter(r"""printf 'status<%s>\n' $status"""))
            self.assertIn(b"value<after>", enter(show))
            enter("miseblood completion fish | source")
            self.assertIn(b"ci:check", enter("complete -C 'miseblood run ci:'"))
            self.assertIn(b"fish", enter("complete -C 'miseblood activate fi'"))
            enter("miseblood deactivate")
            self.assertIn(b"value<>", enter(show))
            os.write(fd, b"exit 0\n")
            _, result = os.waitpid(pid, 0)
            pid = None
            self.assertEqual(os.waitstatus_to_exitcode(result), 0)
        finally:
            os.close(fd)
            if pid:
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                os.waitpid(pid, 0)
        self.assertEqual(list(self.project.iterdir()), [self.config])
