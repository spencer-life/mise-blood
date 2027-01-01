"""Opt-in version files across disposable native and upstream tool stores."""

import unittest
from pathlib import Path

from bench.workloads import script
from integration import test_tools

ENABLE = "MISE_IDIOMATIC_VERSION_FILE_ENABLE_TOOLS"
EXCLUDE = "MISE_IDIOMATIC_VERSION_FILE_DISABLE_FILES"


class VersionFiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_tools.ToolCompatibility.setUpClass()

    def setUp(self):
        self.c = test_tools.ToolCompatibility()
        self.c.setUp()
        self.addCleanup(self.c.doCleanups)
        self.pin = self.c.project / ".nvmrc"

    def install_fixture(self, tool, *versions):
        for version in versions:
            bindir = self.c.installs / tool / version / "bin"
            bindir.mkdir(parents=True)
            (bindir / tool).symlink_to("/usr/bin/true")

    def test_opt_in_source_and_execution(self):
        self.pin.write_text("\ufeffv24  # release\r\n")
        self.assertEqual(self.c.compare("current"), "")
        self.c.env["MISE_LEGACY_VERSION_FILE"] = "true"
        self.c.env["MISE_IDIOMATIC_VERSION_FILE"] = "true"
        self.assertEqual(self.c.compare("current"), "")
        self.c.env[ENABLE] = "node"
        self.c.config.write_text('[tasks.check]\nrun="bench-node"\n')
        for version in ("24.15.1", "26.18.1"):
            script(
                self.c.installs / "node" / version / "bin/bench-node",
                f"#!/bin/sh\necho {version}\n",
            )
        self.assertEqual(self.c.compare("current", "node"), "24.15.1\n")
        self.c.compare("config", "ls", "--json")
        self.c.compare("tool", "node", "--config-source", "--json")
        self.c.compare("ls", "--current", "--json")
        self.c.compare("where", "node")
        self.c.compare("which", "node")
        self.c.compare("bin-paths")
        self.assertEqual(self.c.compare("exec", "--", "bench-node"), "24.15.1\n")
        self.assertEqual(self.c.compare("run", "-q", "check"), "24.15.1\n")
        self.pin.write_text("lts/*\n")
        self.assertEqual(self.c.compare("run", "-q", "check"), "26.18.1\n")
        self.pin.write_text("lts/krypton\n")
        self.assertEqual(self.c.compare("current", "node"), "24.15.1\n")
        self.assertEqual(self.c.compare("--no-config", "current"), "")

    def test_precedence_by_directory_and_source(self):
        self.c.env[ENABLE] = "node"
        for name, text, expected in (
            (".node-version", "v26.15.0", "26.15.0"),
            (".nvmrc", "24.9.0", "24.9.0"),
            ("package.json", '{"engines":{"node":">=26"}}', "24.9.0"),
            (
                "package.json",
                '{"devEngines":{"runtime":[{"name":"node","version":"24"}]}}',
                "24.15.1",
            ),
            (".tool-versions", "nodejs 26.18.1", "26.18.1"),
            ("mise.toml", '[tools]\nnode="26.15.0"\n', "26.15.0"),
        ):
            with self.subTest(name=name):
                (self.c.project / name).write_text(text)
                self.assertEqual(self.c.compare("current", "node"), expected + "\n")
                self.c.compare("config", "ls", "--json")
        child = self.c.project / "sub"
        child.mkdir()
        (child / ".nvmrc").write_text("24.9.0\n")
        self.assertEqual(self.c.compare("-C", "sub", "current", "node"), "24.9.0\n")
        self.c.env["MISEBLOOD_TOOL_NODE"] = "26"
        self.assertEqual(self.c.compare("-C", "sub", "current", "node"), "26.18.1\n")
        del self.c.env["MISEBLOOD_TOOL_NODE"]
        self.c.env["MISE_CEILING_PATHS"] = str(self.c.project)
        self.c.compare("-C", "sub", "config", "ls", "--json")

    def test_layered_settings_resets_and_exclusions(self):
        self.install_fixture("python", "3.12.5", "3.13.3")
        child = self.c.project / "sub"
        child.mkdir()
        config = child / "mise.toml"
        self.pin.write_text("24\n")
        (child / ".python-versions").write_text("# pins\n3.13 3.12.5\n")
        setting = "[settings]\nidiomatic_version_file_enable_tools="
        self.c.config.write_text(setting + '["node"]\n')
        config.write_text(setting + '["python"]\n')
        self.c.compare("-C", "sub", "ls", "--current", "--json")
        config.write_text(setting + "[]\n")
        self.assertEqual(self.c.compare("-C", "sub", "current"), "")
        self.c.env[ENABLE] = "node, python"
        self.c.env[EXCLUDE] = "node:.nvmrc"
        self.assertEqual(
            self.c.compare("-C", "sub", "current"), "python 3.13.3 3.12.5\n"
        )
        self.c.env[EXCLUDE] = "python:.nvmrc"
        self.c.env["MISE_DISABLE_TOOLS"] = "python"
        self.assertEqual(self.c.compare("-C", "sub", "current"), "node 24.15.1\n")

    def test_go_workspaces_and_companion_files(self):
        self.install_fixture("go", "1.24.8", "1.25.1")
        self.install_fixture("ruby", "3.4.5")
        self.install_fixture("bun", "1.1.2")
        self.c.env[ENABLE] = "go,ruby,bun"
        child = self.c.project / "sub"
        child.mkdir()
        (child / "go.mod").write_text(
            "module example.org/app\ngo 1.23\ntoolchain go1.24.8\n"
        )
        (self.c.project / "go.work").write_text("go 1.25.1\n")
        (self.c.project / ".ruby-version").write_text("ruby-v3.4.5\n")
        (self.c.project / ".bun-version").write_text("v1.1.2")
        self.assertEqual(self.c.compare("-C", "sub", "current", "go"), "1.25.1\n")
        self.c.compare("-C", "sub", "ls", "--current", "--json")
        self.c.env["GOWORK"] = "off"
        self.assertEqual(self.c.compare("-C", "sub", "current", "go"), "1.24.8\n")
        (child / "go.mod").write_text("module example.org/app\ngo 1.23\n")
        (child / ".go-version").write_text("v1.25.1\n")
        self.assertEqual(self.c.compare("-C", "sub", "current", "go"), "1.25.1\n")

    def test_rust_channel_without_rustup_invocation(self):
        self.c.managed_rustup(Path(self.c.env["HOME"]), "stable", "1.97.0")
        self.c.env[ENABLE] = "rust"
        toolchain = self.c.project / "rust-toolchain.toml"
        toolchain.write_text('[toolchain]\nchannel="1.97.0"\n')
        self.assertEqual(self.c.compare("current", "rust"), "1.97.0\n")
        self.c.compare("env", "--json")
        toolchain.write_text('[toolchain]\nchannel="stable"\ncomponents=["rustfmt"]\n')
        self.c.assert_refused("current")

    def test_lock_belongs_to_the_closest_mise_config(self):
        self.c.env[ENABLE] = "node"
        self.pin.write_text("24\n")
        lock = self.c.project / "mise.lock"
        content = (
            "lockfile_version=3\n[tools]\n"
            'node=[{version="24.9.0",backend="core:node",specifiers=["24"]}]\n'
        )
        lock.write_text(content)
        self.assertEqual(self.c.compare("current", "node"), "24.15.1\n")
        self.c.config.write_text("[settings]\n")
        self.assertEqual(self.c.compare("current", "node"), "24.9.0\n")
        self.c.env["MISE_LOCKFILE_IDIOMATIC_VERSION_FILES"] = "false"
        self.assertEqual(self.c.compare("current", "node"), "24.15.1\n")
        del self.c.env["MISE_LOCKFILE_IDIOMATIC_VERSION_FILES"]
        self.c.env["MISE_LOCKED"] = "1"
        self.pin.write_text("26\n")
        self.c.assert_refused("exec", "--", "node")
        self.assertEqual(lock.read_text(), content)

    def test_refuses_untrusted_links_and_unsafe_requests(self):
        self.c.env[ENABLE] = "node"
        outside = self.c.project.parent / ".nvmrc"
        outside.write_text("outside-private-content")
        self.pin.symlink_to(outside)
        self.c.assert_refused("current")
        proc = self.c.invoke(self.c.blood, "current")
        self.assertNotIn("outside-private-content", proc.stderr)
        self.pin.unlink()
        (self.c.project / "other").write_text("24\n")
        self.pin.symlink_to("other")
        self.c.assert_refused("current")
        self.pin.unlink()
        for content in ("{{env.PIN}}", "path:./vendor", "$(touch marker)"):
            self.pin.write_text(content)
            self.c.assert_refused("exec", "--", "node")
        self.assertFalse((self.c.project / "marker").exists())
        self.c.env[ENABLE] = "pnpm"
        (self.c.project / "package.json").write_text(
            '{"packageManager":"pnpm@10.3.0+sha512.abc"}'
        )
        self.c.assert_refused("current")

    def test_request_budget_enforced_within_and_across_files(self):
        self.c.env[ENABLE] = "node,python"
        self.c.env["MISE_TOOL_REQUEST_LIMIT"] = "1"
        self.pin.write_text("24\n26\n")
        self.c.assert_refused("current")
        self.pin.write_text("24\n")
        (self.c.project / ".python-version").write_text("3.13.3\n")
        self.c.assert_refused("current")
        self.install_fixture("python", "3.13.3")
        self.c.env["MISE_TOOL_REQUEST_LIMIT"] = "0"
        self.c.compare("ls", "--current", "--json")
