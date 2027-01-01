"""Offline differential tests for the Blood CLI's installed-tool commands."""

import fcntl
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import ExitStack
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

    def invoke(self, binary, *args):
        return subprocess.run(
            [binary, *args],
            cwd=self.project,
            env=self.env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )

    def assert_refused(self, *args):
        result = self.invoke(self.blood, *args)
        self.assertNotEqual(result.returncode, 0, args)
        self.assertEqual(result.stdout, "", args)
        self.assertTrue(result.stderr.strip(), args)

    def compare(self, *args, status=0):
        outputs = []
        for binary in (self.rust, self.blood):
            proc = self.invoke(binary, *args)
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

    def test_versioned_lock_bindings_and_linked_lock_trust(self):
        self.config.write_text('[tools]\nnode = "26.15.0"\n')
        lock = self.project / "mise.lock"
        binding = (
            '[[tools.node]]\nversion = "24.9.0"\nbackend = "core:node"\n'
            'specifiers = ["26.15.0"]\n'
        )
        for version in (None, 0, 1, 3, 8):
            with self.subTest(version=version):
                header = "" if version is None else f"lockfile_version = {version}\n"
                lock.write_text(header + binding)
                expected = "24.9.0" if version else "26.15.0"
                self.assertEqual(self.compare("current", "node"), expected + "\n")
        lock.write_text("lockfile_version = 9\n" + binding)
        self.assert_refused("current", "node")
        other = self.project.with_name("project-other")
        other.mkdir()
        outside = other / "mise.lock"
        lock.rename(outside)
        outside.write_text("lockfile_version = 3\n" + binding)
        lock.symlink_to(outside)
        self.assert_refused("current", "node")
        self.assert_refused("bin-paths")
        self.env["MISE_TRUSTED_CONFIG_PATHS"] += os.pathsep + str(other)
        self.assertEqual(self.compare("current", "node"), "24.9.0\n")

    def test_locked_tool_override_cannot_execute_an_unbound_version(self):
        for executable in self.installs.glob("node/*/bin/node"):
            shutil.copy("/usr/bin/echo", executable.with_name("bench-node"))
        (self.project / "mise.lock").write_text(
            'lockfile_version = 3\n[[tools.node]]\nversion = "26.15.0"\n'
            'backend = "core:node"\nspecifiers = ["26"]\n'
        )
        for policy in ("tool_config", "settings", "environment"):
            with self.subTest(policy=policy):
                self.env.pop("MISE_LOCKED", None)
                header = ""
                if policy == "environment":
                    self.env["MISE_LOCKED"] = "1"
                else:
                    header = f"[{policy}]\nlocked = true\n"
                self.config.write_text(header + '[tools]\nnode = "26"\n')
                self.assertEqual(
                    self.compare("which", "bench-node", "--version"), "26.15.0\n"
                )
                self.compare("which", "bench-node", "--tool=node@26.18.1", status=1)
                self.compare("bin-paths", "node@26.18.1")
                for version in ("26.18.1", "26.15.0"):
                    args = ("exec", f"node@{version}", "--", "bench-node", "version")
                    for binary in (self.rust, self.blood):
                        result = self.invoke(binary, *args)
                        self.assertEqual(result.returncode, 1, (binary, args))
                        self.assertEqual(result.stdout, "", (binary, args))
                        self.assertIn("lockfile", result.stderr.lower(), (binary, args))

    def test_local_install_and_checked_dry_runs(self):
        self.config.write_text('[tools]\nnode = "26.15.0"\n')
        before = set(self.installs.rglob("*"))
        result = self.invoke(self.blood, "install")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(set(self.installs.rglob("*")), before)
        self.compare("install")
        self.compare("i", "node")
        self.compare("install", "node@24.9.0", "node@26.15.0")
        self.compare("install", "--dry-run-code")
        self.config.write_text('[tools]\nnode = "26.22.9"\n')
        self.compare("install", "--dry-run")
        self.compare("install", "--dry-run-code", status=1)
        self.assertFalse((self.installs / "node/26.22.9").exists())

    def vendor(self):
        path = self.project / "vendor"
        (path / "bin").mkdir(parents=True)
        executable = path / "bin/node"
        executable.write_text("#!/bin/sh\nexit 0\n")
        executable.chmod(0o755)
        return path

    def test_local_link_is_visible_to_rust_and_cannot_replace_an_install(self):
        path = self.vendor()
        self.config.write_text('[tools]\nnode = "26.22.0"\n')
        slot = self.installs / "node/26.22.0"
        for verb in ("link", "ln"):
            result = self.invoke(self.blood, verb, "node@26.22.0", "./vendor")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(slot.readlink(), path)
        self.assertEqual(self.compare("where", "node"), f"{slot}\n")
        self.assertEqual(self.compare("which", "node"), f"{slot}/bin/node\n")
        self.compare("ls", "--current", "--json")
        self.compare("bin-paths")
        other = self.project / "alternate"
        other.mkdir()
        self.assert_refused("link", "node@26.22.0", str(other))
        self.assertEqual(slot.readlink(), path)
        self.assert_refused("link", "node@26.15.0", str(path))
        self.assertFalse((self.installs / "node/26.15.0").is_symlink())

    def test_link_refuses_untrusted_targets_stale_slots_and_symlinked_parents(self):
        path = self.vendor()
        outside = self.project.with_name("project-other")
        outside.mkdir()
        (self.project / "redirect").symlink_to(outside)
        slot = self.installs / "node/26.22.0"
        for target in ("./missing", str(outside), "./redirect", "./vendor/bin/node"):
            with self.subTest(target=target):
                self.assert_refused("link", "node@26.22.0", target)
        data = self.env.pop("MISE_DATA_DIR")
        self.assert_refused("link", "node@26.22.0", str(path))
        self.env["MISE_DATA_DIR"] = data
        self.assertFalse(os.path.lexists(slot))
        slot.symlink_to(outside / "missing")
        self.assert_refused("link", "node@26.22.0", str(path))
        self.assertEqual(slot.readlink(), outside / "missing")
        (self.installs / "python").symlink_to(outside)
        self.assert_refused("link", "python@3.14.0", str(path))
        self.assertEqual(list(outside.iterdir()), [])
        state = Path(self.env["MISE_STATE_DIR"])
        marker = state / "incomplete-installs/node/26.22.1/incomplete"
        marker.parent.mkdir(parents=True)
        marker.write_text("unfinished")
        self.assert_refused("link", "node@26.22.1", str(path))
        self.assertEqual(marker.read_text(), "unfinished")
        self.assertFalse(os.path.lexists(slot.with_name("26.22.1")))

    def test_link_honors_the_original_version_lock(self):
        # Rust derives its lock name from the cache and version, independent
        # of the installation root. Hold its actual files across a second store.
        path = self.vendor()
        args = ("link", "node@26.22.0", str(path))
        original = self.invoke(self.rust, *args)
        self.assertEqual(original.returncode, 0, original.stderr)
        lock_dir = Path(self.env["MISE_CACHE_DIR"]) / "lockfiles"
        locks = set(lock_dir.iterdir())
        self.assertTrue(locks)
        second = self.project.with_name("second-data")
        second.mkdir()
        self.env["MISE_DATA_DIR"] = str(second)
        with ExitStack() as stack:
            for lock in locks:
                handle = stack.enter_context(lock.open("r+"))
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assert_refused(*args)
            self.assertEqual(set(lock_dir.iterdir()), locks)
            self.assertEqual(list(second.iterdir()), [])
        result = self.invoke(self.blood, *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((second / "installs/node/26.22.0").readlink(), path)
        self.assertEqual(set(lock_dir.iterdir()), locks)


if __name__ == "__main__":
    unittest.main()
