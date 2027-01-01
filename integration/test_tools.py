"""Offline differential tests for the Blood CLI's installed-tool commands."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ToolCompatibility(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rust = shutil.which(os.getenv("MISE_ORIGINAL_BIN", "mise"))
        if not rust:
            raise FileNotFoundError("Set MISE_ORIGINAL_BIN to the Rust mise executable")
        cls.rust = Path(rust).resolve()
        cls.blood = Path(
            os.getenv("MISE_BLOOD_BIN", ROOT / "build/mise-blood")
        ).resolve()
        if cls.rust.samefile(cls.blood):
            raise ValueError("The Rust and Blood binaries must be different")

    def setUp(self):
        sandbox = tempfile.TemporaryDirectory(prefix="mise-tools-")
        self.addCleanup(sandbox.cleanup)
        root = Path(sandbox.name).resolve()
        self.project = root / "project"
        self.project.mkdir()
        self.env = {
            "PATH": "/usr/bin:/bin",
            "NO_COLOR": "1",
            "LANG": "C.UTF-8",
            "SHELL": "/bin/sh",
            "MISE_TRUSTED_CONFIG_PATHS": str(self.project),
            "MISE_CEILING_PATHS": str(root),
            "MISE_OFFLINE": "1",
            "MISE_AUTO_INSTALL": "0",
        }
        for key in (
            "HOME",
            "TMPDIR",
            "MISE_CONFIG_DIR",
            "MISE_STATE_DIR",
            "MISE_DATA_DIR",
            "MISE_CACHE_DIR",
            "MISE_SYSTEM_CONFIG_DIR",
            "MISE_SYSTEM_DATA_DIR",
            "MISE_SYSTEM_PLUGINS_DIRS",
        ):
            (root / key).mkdir()
            self.env[key] = str(root / key)
        self.installs = root / "MISE_DATA_DIR/installs"
        self.config = self.project / "mise.toml"
        for version in ("24.9.0", "24.15.1", "26.15.0", "26.18.1"):
            bindir = self.installs / "node" / version / "bin"
            bindir.mkdir(parents=True)
            (bindir / "node").symlink_to("/usr/bin/true")
            (bindir / "npm").symlink_to("node")
            (bindir / "README").write_text("Not executable\n")

    def compare(self, *args, status=0):
        outputs = []
        for binary in (self.rust, self.blood):
            proc = subprocess.run(
                [binary, *args],
                cwd=self.project,
                env=self.env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            self.assertEqual(proc.returncode, status, (binary, args, proc.stderr))
            if status:
                self.assertTrue(proc.stderr.strip(), (binary, args))
            if "--json" in args and not status:
                outputs.append(json.loads(proc.stdout))
            else:
                outputs.append(proc.stdout)
        self.assertEqual(*outputs, msg=str(args))
        return outputs[1]

    def test_active_prefix_overrides_and_executable_filtering(self):
        self.config.write_text('[tools]\nnode = "24"\n')
        self.assertEqual(self.compare("current", "node"), "24.15.1\n")
        self.assertEqual(self.compare("which", "npm", "--plugin"), "node\n")
        self.assertEqual(
            self.compare("which", "npm", "--tool=node@26", "--version"), "26.18.1\n"
        )
        self.compare("where", "node", "26.15")
        self.compare("which", "README", status=1)
        bins = self.compare("bin-paths", "--json")
        self.assertEqual([b["name"] for b in bins], ["node", "npm"])
        self.assertTrue(all(b["symlink"] for b in bins))
        self.compare("tool", "node", "--installed", "--json")
        self.compare("tool", "node", "--requested")
        self.compare("tool", "node", "--backend")
        self.compare("tool", "node", "--active", "--json")
        self.compare("tool", "node", "--config-source")
        self.compare("where", "node@24")

    def test_lock_and_missing_version(self):
        self.config.write_text('[tools]\nnode = "26"\n')
        lock = self.project / "mise.lock"
        for pin, present in (("26.15.0", True), ("26.16.0", False)):
            with self.subTest(pin=pin):
                lock.write_text(
                    f'lockfile_version = 3\n[[tools.node]]\nversion = "{pin}"\n'
                    'backend = "core:node"\nspecifiers = ["26"]\n'
                )
                self.assertEqual(self.compare("current", "node"), pin + "\n")
                self.compare("where", "node", status=0 if present else 1)
                listing = self.compare("ls", "node", "--current", "--json")
                self.assertEqual(listing[0]["installed"], present)
                self.assertEqual(listing[0]["active"], present)
                self.compare("ls", "--missing", "--json")
                self.compare("ls", "--installed", "--json")
                self.compare("bin-paths")

    def test_asdf_multi_version_and_environment(self):
        (self.project / ".tool-versions").write_text("nodejs 26 24 # two versions\n")
        self.assertEqual(self.compare("current", "node"), "26.18.1 24.15.1\n")
        self.compare("bin-paths", "node")
        self.compare("ls", "--current", "--json")
        self.compare("tool", "node", "--config-source", "--json")
        self.env["MISE_NODE_VERSION"] = "24.9"
        self.assertEqual(self.compare("which", "node", "--version"), "24.9.0\n")
        self.compare("ls", "--current", "--json")

    def test_locked_npm_directory(self):
        self.config.write_text('[tools]\n"npm:prettier" = "3.7.1"\n')
        digest = "a" * 64
        (self.project / "mise.lock").write_text(
            'lockfile_version = 3\n[[tools."npm:prettier"]]\nversion = "3.7.1"\n'
            'backend = "npm:prettier"\nspecifiers = ["3.7.1"]\n'
            'aube = { path = ".mise/locks/npm-prettier/3.7.1", '
            f'digest = "sha256:{digest}" }}\n'
        )
        bindir = self.installs / "npm-prettier/3.7.1~aube~6c72a5fcba33ca22/bin"
        bindir.mkdir(parents=True)
        (bindir / "prettier").symlink_to("/usr/bin/true")
        self.assertEqual(self.compare("where", "npm:prettier"), f"{bindir.parent}\n")
        self.compare("which", "prettier", "--plugin")
        self.compare("ls", "--current", "--json")
        self.compare("bin-paths")

    def test_os_filter_and_missing_tool(self):
        self.config.write_text(
            '[tools]\nnode = { version = "24", os = ["windows"] }\npython = "3.13.7"\n'
        )
        self.compare("where", "node", status=1)
        self.compare("which", "node", status=1)
        self.compare("where", "python", status=1)
        self.compare("ls", "--current", "--json")
        self.compare("ls", "--missing", "--json")
        self.assertEqual(self.compare("bin-paths"), "")


if __name__ == "__main__":
    unittest.main()
