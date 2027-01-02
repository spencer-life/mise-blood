"""Differential inventory checks with only disposable, offline tool data."""

import json
import unittest
from pathlib import Path

from integration import test_tools


class ToolInventory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_tools.ToolCompatibility.setUpClass()

    def setUp(self):
        self.c = test_tools.ToolCompatibility()
        self.c.setUp()
        self.addCleanup(self.c.doCleanups)
        empty = self.c.project / "empty"
        empty.mkdir()
        self.c.env["PATH"] = str(empty)

    def test_pipx_repository_is_local_and_bound_to_its_lock_and_metadata(self):
        key = "pipx:git+https://github.com/example-org/TinyApp.git"
        self.c.config.write_text(
            f'[tools]\n"{key}"="latest"\n[tasks]\nprobe="fixture-app"\n'
        )
        record = (
            f'lockfile_version=2\n[[tools."{key}"]]\nversion="v1.2.3"\n'
            f'backend="{key}"\nspecifiers=["latest"]\n'
        )
        lock = self.c.project / "mise.lock"
        lock.write_text(record)
        folder = self.c.installs / "pipx-git-https-github-com-example-org-tiny-app-git"
        slot = folder / "v1.2.3"
        program = slot / "bin/fixture-app"
        program.parent.mkdir(parents=True)
        program.write_text("#!/bin/sh\nprintf 'app\\n'\n")
        program.chmod(0o755)
        metadata = folder / ".mise.backend.toml"
        metadata.write_text(f'short="{key}"\nfull="{key}"\nexplicit_backend=true\n')
        current = self.c.compare("ls", "--current", "--json")
        self.assertEqual(current[key][0]["version"], "v1.2.3")
        report = self.c.invoke(self.c.blood, "status", "--json")
        self.assertTrue(json.loads(report.stdout)["tools"][0]["installed"])
        plan = self.c.invoke(self.c.blood, "run", "--dry-run", "--json", "probe")
        self.assertEqual(json.loads(plan.stdout)["tasks"][0]["name"], "probe")
        launched = self.c.invoke(self.c.blood, "exec", "--", "fixture-app")
        self.assertEqual((launched.returncode, launched.stdout), (0, "app\n"))
        result = self.c.invoke(
            self.c.blood, "install", "--locked", "--dry-run", "--json"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["missing_count"], 0)
        for args in (("install", "--locked"), ("install", key), ("link", key, ".")):
            self.c.assert_refused(*args)
        for bad in (
            "",
            record.replace('backend="pipx:', 'backend="other:'),
            record.replace("v1.2.3", "latest"),
            record.replace('["latest"]', '["1.2.3"]'),
        ):
            lock.write_text(bad)
            self.c.assert_refused("exec", "--", "fixture-app")
            self.c.assert_refused("status", "--json")
        lock.write_text(record)
        metadata.write_text(f'short="{key}"\nfull="pipx:other"\n')
        self.c.assert_refused("exec", "--", "fixture-app")
        metadata.unlink()
        self.c.assert_refused("exec", "--", "fixture-app")
        metadata.write_text(f'short="{key}"\nfull="{key}"\n')
        moved = folder / "outside"
        slot.rename(moved)
        slot.symlink_to(moved, target_is_directory=True)
        self.c.assert_refused("exec", "--", "fixture-app")

    def test_pipx_source_with_credentials_or_options_is_never_echoed(self):
        for suffix in (
            "user:private-fixture@github.com/org/app.git",
            "github.com/org/app.git?token=private-fixture",
            "github.com/org/app.git@private-fixture",
            "github.com.example/org/private-fixture.git",
        ):
            key = f"pipx:git+https://{suffix}"
            self.c.config.write_text(f'[tools]\n"{key}"="latest"\n')
            for command in (
                ("ls", "--current", "--json"),
                ("status", "--json"),
                ("install", "--locked"),
            ):
                result = self.c.invoke(self.c.blood, *command)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("private-fixture", result.stderr + result.stdout)

    def test_full_records_and_field_flags(self):
        self.c.config.write_text('[tools]\nnode=["26","24"]\n')
        row = self.c.compare("tool", "node", "--json")
        self.assertEqual(row["active_versions"], ["26.18.1", "24.15.1"])
        self.assertIsNone(row["description"])
        self.c.compare("tool", "nodejs")
        self.c.compare("tool", "core:node", "-J")
        for field in (
            "--installed",
            "--active",
            "--requested",
            "--backend",
            "--config-source",
            "--description",
            "--url",
            "--tool-options",
        ):
            with self.subTest(field=field):
                self.c.compare("tool", "node", field)
                self.c.compare("tool", "node", field, "--json")
        self.c.env["MISEBLOOD_TOOL_NODE"] = "24.9.0   26.15.0"
        self.c.compare("tool", "node", "--json")
        self.c.compare("ls", "--current", "--json")

    def test_offline_registry_metadata_and_text(self):
        for name in (
            "jq",
            "rg",
            "pnpm",
            "python",
            "rust",
            "zig",
            "actionlint",
            "hk",
            "aws",
            "dart",
            "flux-operator",
            "nerdctl",
            "aqua:jqlang/jq",
            "github:example/fixture",
            "npm:@example/tool",
        ):
            with self.subTest(name=name):
                self.c.compare("tool", name, "--json")
                self.c.compare("tool", name)
        self.c.compare("tool", "jq", "--description")
        self.c.compare("tool", "dart", "--url")
        self.c.compare("tool", "hk", "--tool-options")
        self.c.compare("tool", "unknown-fixture-xyz", "--json", status=1)
        self.c.compare("current", "jq")
        self.assertEqual(self.c.compare("ls", "jq", "--json"), [])

    def test_effective_options_and_backend_settings(self):
        self.c.config.write_text(
            '[tools]\nnode=[{version="24",os="windows"},'
            '{version="26",os=["linux"],compile=false,bump=false}]\n'
            "[settings.node]\ngpg_verify=false\n"
        )
        self.c.compare("tool", "node")
        row = self.c.compare("tool", "node", "--json")
        self.assertEqual(row["requested_versions"], ["24", "26"])
        self.assertEqual(row["active_versions"], ["26.18.1"])
        self.assertEqual(row["security"], [{"type": "checksum", "algorithm": "sha256"}])
        self.c.compare("tool", "node", "--tool-options")
        self.c.env["MISE_NODE_GPG_VERIFY"] = "true"
        self.c.env["MISE_PYTHON_COMPILE"] = "true"
        self.c.env["MISE_RUBY_GITHUB_ATTESTATIONS"] = "false"
        for name in ("node", "python", "ruby"):
            self.c.compare("tool", name, "--json")
        self.c.env["MISE_BACKENDS_NODE"] = "aqua:nodejs/node"
        self.c.compare("tool", "node", "--backend")

    def test_unknown_options_and_backend_credentials_never_echo(self):
        self.c.config.write_text(
            '[tools]\nnode={version="24",install_env={VALUE="private-fixture"}}\n'
        )
        self.c.compare("tool", "node", "--active")
        for command in (("tool", "node", "--json"), ("tool", "node", "--tool-options")):
            self.c.assert_refused(*command)
            result = self.c.invoke(self.c.blood, *command)
            self.assertNotIn("private-fixture", result.stderr)
        self.c.env["MISE_BACKENDS_NODE"] = "https://user:private-fixture@example.org"
        self.c.assert_refused("tool", "node", "--backend")
        result = self.c.invoke(self.c.blood, "tool", "node", "--backend")
        self.assertNotIn("private-fixture", result.stderr)

    def test_lock_backend_with_embedded_user_info_is_never_displayed(self):
        self.c.config.write_text('[tools]\nnode="24"\n')
        (self.c.project / "mise.lock").write_text(
            'lockfile_version=3\n[tools]\nnode=[{version="24.9.0",specifiers=["24"],'
            'backend="github:user:private-fixture@host"}]\n'
        )
        for flag in ("--backend", "--json"):
            self.c.assert_refused("tool", "node", flag)
            result = self.c.invoke(self.c.blood, "tool", "node", flag)
            self.assertNotIn("private-fixture", result.stderr)

    def test_project_global_and_effective_scopes(self):
        folder = self.c.env["MISE_CONFIG_DIR"]
        self.c.env["MISE_TRUSTED_CONFIG_PATHS"] += ":" + folder
        (Path(folder) / "config.toml").write_text(
            '[tools]\nnode="24.9.0"\npython="3.13.3"\n'
        )
        self.c.config.write_text('[tools]\nnode="24"\ngo="1.25.1"\n')
        sub = self.c.project / "sub"
        sub.mkdir()
        (sub / "mise.toml").write_text('[tools]\nnode="26"\n')
        self.c.env["MISEBLOOD_TOOL_NODE"] = "24.15.1"
        for scope in ("--global", "--no-global", "--project", "--current"):
            with self.subTest(scope=scope):
                self.c.compare("-C", "sub", "ls", scope, "--json")
        self.c.compare("-C", "sub", "list", "-gJ")
        self.c.compare("-C", "sub", "ls", "-lJ")
        self.c.compare("ls", "--no-global", "--global", "--json", status=2)

    def test_inventory_without_current_requests_and_clustered_flags(self):
        for name in ("jq", "ruff", "pnpm", "terraform"):
            (self.c.installs / name / "1.2.3").mkdir(parents=True)
        self.c.compare("ls", "--project", "--json", status=1)
        rows = self.c.compare("ls", "--json")
        self.assertIn("ruff", rows)
        self.assertNotIn("jq", rows)
        self.c.compare("ls", "jq", "--json")
        self.c.config.write_text('[tools]\nnode="24"\njq="1.2.3"\n')
        for flag in ("-ciJ", "-cmJ", "-iJ", "-cJ"):
            self.c.compare("ls", flag)
        self.c.compare("ls", "-J", "-pnode")
        self.c.compare("ls", "-baqua", "--json")
        self.c.compare("ls", "--no-header", "--json", status=2)
        self.c.env["MISE_DISABLE_TOOLS"] = "node,terraform"
        self.c.compare("ls", "--json")
        self.c.compare("ls", "node", "--json")

    def test_completions_and_missing_optional_bin_directories(self):
        node = self.c.installs / "node/24.15.1/bin"
        (node / ".hidden").write_text("not executable\n")
        (node / "nested").mkdir()
        folder = self.c.installs / "deno/2.0.5/bin"
        folder.mkdir(parents=True)
        (folder / "deno").symlink_to("/usr/bin/true")
        self.c.config.write_text('[tools]\nnode="24"\ndeno="2"\n')
        self.c.compare("which", "--complete")
        self.c.compare("which", "-tnode@26", "node", "--version")
        self.c.compare("which", "-t=node@26", "npm")
        self.c.compare("bin-paths", "deno", "node")
        self.c.compare("bin-paths", "node", "node@24.9.0")
        self.c.compare("bin-paths", "deno", "node@26")
        self.c.compare("bin-paths", "--bin-names")
        self.c.compare("bin-paths", "--json")
        self.c.compare("which", "node", "--version", "--plugin", status=2)
        self.c.compare("which", "node", "--json", status=2)
        self.c.compare("bin-paths", "--unknown", status=2)
        self.c.compare("current", "--json", status=2)
        self.c.compare("current", "node", "-J", status=2)
