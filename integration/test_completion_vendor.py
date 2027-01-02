"""Static tool completions from isolated user installations."""

from pathlib import Path

from integration.test_shell import ShellFixture


class VendorCompletions(ShellFixture):
    def setUp(self):
        super().setUp()
        self.config = self.project / "mise.toml"
        self.config.write_text('[tools]\nnode="24"\n')
        self.home = Path(self.env["HOME"])
        self.installs = Path(self.env["MISE_DATA_DIR"]) / "installs/node"
        self.slot = self.installs / "24.0.0"
        for version in ("24.0.0", "26.0.0"):
            exe = self.installs / version / "bin/node"
            exe.parent.mkdir(parents=True)
            exe.write_text("#!/bin/sh\ntouch tool-ran\n")
            exe.chmod(0o700)
        self.cmd = [self.blood, "completion", "--tool", "node"]

    def test_completion_print_and_install_do_not_execute_vendor_text(self):
        for shell, source, target in (
            (
                "bash",
                "share/bash-completion/completions/node",
                ".local/share/bash-completion/completions/node",
            ),
            (
                "fish",
                "share/fish/vendor_completions.d/node.fish",
                ".config/fish/completions/node.fish",
            ),
            (
                "zsh",
                "share/zsh/site-functions/_node",
                ".local/share/zsh/site-functions/_node",
            ),
        ):
            with self.subTest(shell=shell):
                file = self.slot / source
                file.parent.mkdir(parents=True)
                file.write_text(f"# vendor {shell}\ntouch script-ran\n")
                self.assertEqual(
                    self.invoke([*self.cmd, shell], self.env).stdout, file.read_text()
                )
                self.invoke([*self.cmd, shell, "--install"], self.env)
                installed = self.home / target
                self.assertIn(file.read_text(), installed.read_text())
                self.assertNotIn("__miseblood_complete", installed.read_text())
                self.assertEqual(installed.stat().st_mode & 0o777, 0o600)
                if shell == "zsh":
                    self.assertTrue(installed.read_text().startswith("#compdef node\n"))
        self.assertFalse((self.project / "tool-ran").exists())
        self.assertFalse((self.project / "script-ran").exists())

    def test_selection_follows_the_active_install_and_never_searches_path(self):
        for version in ("24.0.0", "26.0.0"):
            source = self.installs / version / "completions/node.bash"
            source.parent.mkdir()
            source.write_text(f"# node {version}\n")
        cmd = [self.blood, "completion", "bash", "--tool=node"]
        self.assertEqual(self.invoke(cmd, self.env).stdout, "# node 24.0.0\n")
        override = self.env | {"MISEBLOOD_TOOL_NODE": "26.0.0"}
        self.assertEqual(self.invoke(cmd, override).stdout, "# node 26.0.0\n")
        (self.slot / "completions/node.bash").unlink()
        self.assertEqual(self.invoke(cmd, self.env, ok=False).returncode, 3)

    def test_declared_opt_out_and_untrusted_projects_block_vendor_scripts(self):
        source = self.slot / "completions/node.bash"
        source.parent.mkdir()
        source.write_text("touch script-ran\n")
        cmd = [*self.cmd, "bash", "--install"]
        self.invoke(cmd, self.env | {"MISE_TRUSTED_CONFIG_PATHS": ""}, ok=False)
        self.config.write_text('[tools]\nnode="24"\n[completions]\nnode=false\n')
        self.assertEqual(self.invoke(cmd, self.env, ok=False).returncode, 3)
        self.config.write_text(
            '[tools]\nnode="24"\n[completions]\nnode="node completion {shell}"\n'
        )
        self.invoke(cmd, self.env, ok=False)
        self.assertEqual(list(self.home.iterdir()), [])
        self.assertFalse((self.project / "tool-ran").exists())
        self.assertFalse((self.project / "script-ran").exists())

    def test_invalid_names_links_and_control_bytes_are_rejected(self):
        for name in ("../node", "a b", "mise", "miseblood", "a;touch", "-o"):
            self.invoke(
                [self.blood, "completion", "bash", "--tool", name], self.env, ok=False
            )
        file = self.slot / "completions/node.bash"
        file.parent.mkdir()
        command = [*self.cmd, "bash", "--install"]
        file.symlink_to(self.config)
        self.invoke(command, self.env, ok=False)
        file.unlink()
        file.write_bytes(b"# invalid \x1b]bad\n")
        self.invoke(command, self.env, ok=False)
        self.assertEqual(list(self.home.iterdir()), [])
