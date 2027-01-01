"""Exercise managed activation in temporary Bash, Fish and Zsh startup files."""

import json
import shutil
import unittest

from integration.test_bootstrap import BootstrapFixture

FISH = shutil.which("fish")
SHELLS = """[bootstrap.mise_shell_activate]
bash = true
zsh = true
fish = { enabled = true }
"""


class BootstrapShell(BootstrapFixture):
    def setUp(self):
        super().setUp()
        self.config.write_text(SHELLS)
        (self.reference.parent / "miseblood").symlink_to(self.blood)

    def test_inspection_preview_and_explicit_approval(self):
        self.compare("mise-shell-activate", "status", "-J", "--missing", code=1)
        self.compare("shell", "status")
        self.compare("mise-shell-activate", "apply", "--dry-run", "--yes")
        self.compare("--dry-run", "--only", "mise-shell-activate")
        self.bootstrap("shell", "apply", MISE_YES="1", code=1)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_preserve_and_restore_user_content_and_newlines(self):
        previous = {
            ".bashrc": b"# user setting with no final newline",
            ".bash_profile": b"# user login\n",
            ".zshrc": b"# another setting\r\n",
            ".zprofile": b"",
        }
        for name, content in previous.items():
            path = self.home / name
            path.write_bytes(content)
            path.chmod(0o640)
        self.bootstrap("mise-shell-activate", "apply", "-y")
        fish = self.home / ".config/fish/config.fish"
        self.assertIn("miseblood activate fish | source", fish.read_text())
        result = self.bootstrap("shell", "status", "-J", "--missing").stdout
        report = json.loads(result)["mise_shell_activate"]
        self.assertEqual([row["state"] for row in report], ["applied"] * 5)
        for name, content in previous.items():
            path = self.home / name
            self.assertTrue(path.read_bytes().startswith(content))
            self.assertEqual(path.stat().st_mode & 0o777, 0o640)
        self.assertEqual(self.bootstrap("--only=shell", "--yes").stdout, "")
        self.bootstrap("shell", "remove", "--dry-run")
        self.assertTrue(fish.exists())
        self.bootstrap("shell", "remove", "--yes")
        self.assertFalse(fish.exists())
        for name, content in previous.items():
            self.assertEqual((self.home / name).read_bytes(), content)

    def test_guarded_login_handoff_to_interactive_shells(self):
        self.config.write_text(SHELLS + '\n[env]\nMODE="fixture"\n')
        self.bootstrap("shell", "apply", "-y")
        for shell in self.dynamic_shells():
            with self.subTest(shell=shell):
                profile, rc = (
                    (".bash_profile", ".bashrc")
                    if shell == "bash"
                    else (".zprofile", ".zshrc")
                )
                result = self.session(
                    shell,
                    self.env,
                    r"""
                    before=$PATH
                    . "$HOME/$1"
                    [[ -n "${__MISEBLOOD_SHIMS_BEFORE+x}" ]]
                    . "$HOME/$2"
                    [[ -z "${__MISEBLOOD_SHIMS_BEFORE+x}" ]]
                    [[ -n "${__MBL_ACTIVE+x}" && "$MODE" = fixture ]]
                    . "$HOME/$1"
                    . "$HOME/$2"
                    eval "$(command miseblood deactivate "$3")"
                    [[ "$PATH" = "$before" && -z "${MODE+x}" ]]
                    """,
                    profile,
                    rc,
                    shell,
                )
                self.assertEqual(result.stderr, "")

    @unittest.skipUnless(FISH, "Fish is not installed")
    def test_fish_auto_loads_only_static_shims_in_non_interactive_sessions(self):
        self.config.write_text('[bootstrap.mise_shell_activate]\nfish="auto"\n')
        self.compare("shell", "status", "-J")
        self.bootstrap("shell", "apply", "-y")
        result = self.invoke(
            [
                FISH,
                "-N",
                "-c",
                r"""
                source "$HOME/.config/fish/config.fish"
                set -q __MISEBLOOD_SHIMS_BEFORE; or exit 1
                set -q __MBL_ACTIVE; and exit 2
                command miseblood deactivate fish | source
                set -q __MISEBLOOD_SHIMS_BEFORE; and exit 3
                exit 0
                """,
            ],
            self.env,
        )
        self.assertEqual(result.stderr, "")

    def test_user_edits_in_a_managed_block_are_visible_and_removal_stops(self):
        self.config.write_text("[bootstrap.mise_shell_activate]\nzshrc=true\n")
        self.bootstrap("shell", "apply", "--yes")
        startup = self.home / ".zshrc"
        startup.write_text(startup.read_text().replace("activate zsh)", "other zsh)"))
        result = self.bootstrap("shell", "status", "-J", "--missing", code=1)
        row = json.loads(result.stdout)["mise_shell_activate"][0]
        self.assertEqual(row["state"], "differs")
        self.assertEqual(row["reason"], "block content differs")
        self.bootstrap("shell", "remove", "-y", code=1)
        self.assertIn("other zsh)", startup.read_text())
        self.bootstrap("shell", "apply", "--yes")
        self.assertIn("activate zsh)", startup.read_text())
        startup.write_text(startup.read_text() + "# added later\n")
        self.bootstrap("shell", "remove", "-y")
        self.assertEqual(startup.read_text(), "# added later\n")

    def test_duplicate_markers_regular_mise_and_bash_login_are_protected(self):
        for name, existing in (
            (".profile", "export OTHER_LOGIN=yes\n"),
            (".bashrc", 'eval "$(mise activate bash)"\n'),
            (".zshrc", "# >>> miseblood:activate >>>\n"),
        ):
            with self.subTest(name=name):
                startup = self.home / name
                startup.write_text(existing)
                self.bootstrap("shell", "apply", "-y", code=1)
                self.assertEqual(list(self.home.iterdir()), [startup])
                self.assertEqual(startup.read_text(), existing)
                startup.unlink()
        startup = self.home / ".bashrc"
        startup.symlink_to(self.config)
        self.bootstrap("shell", "apply", "-y", code=1)
        self.assertEqual(self.config.read_text(), SHELLS)
        self.assertTrue(startup.is_symlink())
        self.assertFalse((self.home / ".bash_profile").exists())
