"""Directory approvals stay private to the Blood executable and fixture."""

import json
import os
import stat
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from bench.workloads import Fixture, paired_env, script

ROOT = Path(__file__).resolve().parents[1]


class Trust(unittest.TestCase):
    def setUp(self):
        self.bin = Path(os.getenv("MISEBLOOD_BIN", ROOT / "build/miseblood")).resolve()
        scratch = tempfile.TemporaryDirectory(prefix="mise-trust-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        fixture = Fixture(self.root, "empty")
        self.env = fixture.env
        self.env.pop("MISE_TRUSTED_CONFIG_PATHS", None)
        self.project = fixture.project
        self.state = Path(self.env["MISE_STATE_DIR"])
        self.saved = self.state / "miseblood" / "trusted.json"
        self.file = self.project / "mise.toml"
        self.file.write_text('[env]\nVARIABLE="example"\n[tasks]\nprobe="echo safe"\n')

    def call(self, *args, ok=True, line="", umask=-1, **env):
        result = subprocess.run(
            [self.bin, *args],
            cwd=self.project,
            env=paired_env(self.env | env),
            input=line,
            umask=umask,
            text=True,
            capture_output=True,
            timeout=6,
            check=False,
        )
        if ok:
            self.assertEqual(result.returncode, 0, (args, result.stderr))
        else:
            self.assertEqual(result.returncode, 1, args)
        return result.stdout

    def test_json_reports_effective_trust_without_mutations(self):
        def report(**env):
            return json.loads(self.call("trust", "--show", "--json", **env))

        self.assertEqual(
            report(),
            {
                "schema_version": 1,
                "path": str(self.project),
                "trusted": False,
                "source": "miseblood",
            },
        )
        temporary = report(MISE_TRUSTED_CONFIG_PATHS=str(self.project))
        self.assertIs(temporary["trusted"], True)
        self.assertEqual(temporary["source"], "MISEBLOOD_TRUSTED_CONFIG_PATHS")
        for args in (
            ("--json",),
            ("--json", "--json", "--show"),
            ("--json", "--untrust"),
            ("--show", "--untrust", "--json"),
        ):
            self.assertEqual(self.call("trust", *args, ok=False), "")
        self.assertFalse(self.saved.exists())
        self.call("trust")
        saved = self.saved.read_bytes()
        self.assertIs(report()["trusted"], True)
        self.assertIs(report(MISE_TRUSTED_CONFIG_PATHS="")["trusted"], False)
        self.assertEqual(self.call("untrust", "--json", ok=False), "")
        self.assertEqual(self.saved.read_bytes(), saved)
        child = self.project / 'child "project"'
        child.mkdir()
        view = json.loads(self.call("trust", "--json", "--show", str(child)))
        self.assertEqual(view["path"], str(child))
        self.assertTrue(view["trusted"])
        self.call("untrust")
        self.assertIs(report()["trusted"], False)

    def test_approve_run_complete_and_revoke(self):
        self.assertTrue(self.call("trust", "--show").startswith("untrusted:"))
        self.call("run", "-q", "probe", ok=False)
        self.assertFalse(self.saved.exists())
        self.assertIn("descendants", self.call("trust"))
        self.assertEqual(stat.S_IMODE(self.saved.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.saved.parent.stat().st_mode), 0o700)
        self.assertNotIn("VARIABLE", self.saved.read_text())
        self.assertFalse((self.state / "trusted-configs").exists())
        self.assertTrue(self.call("trust", "--show").startswith("trusted:"))
        self.assertEqual(self.call("run", "-q", "probe"), "safe\n")
        query = {"line": "miseblood run pro"}
        self.assertEqual(self.call("--complete-line", "bash", **query), "probe\n")
        self.call("untrust")
        self.call("run", "-q", "probe", ok=False)
        self.assertEqual(self.call("--complete-line", "bash", **query), "")
        self.assertEqual(json.loads(self.saved.read_text())["roots"], [])

    def test_no_config_evaluation_or_implicit_grants(self):
        self.file.write_text("[broken")
        self.call("trust", "--show")
        self.call("untrust")
        self.assertFalse(self.saved.exists())
        for arg in [
            ["trust", "mise.toml"],
            ["trust", "--all"],
            ["trust", "--worktrees"],
            ["trust", "--show", "--untrust"],
            ["trust", "/"],
            ["trust", self.env["HOME"]],
            ["trust", self.root],
            ["--no-config", "trust"],
            ["--global", "trust"],
            ["-E", "test", "trust"],
        ]:
            self.call(*arg, ok=False)
        self.call("trust", MISE_PARANOID="true", ok=False)
        self.assertFalse(self.saved.exists())
        self.call("trust")
        self.call("trust", "--untrust")

    def test_only_approved_descendants_inherit(self):
        child = self.project / "child"
        child.mkdir()
        neighbor = self.project.with_name(self.project.name + "-other")
        neighbor.mkdir()
        self.call("trust")
        self.assertTrue(
            self.call("-C", child, "trust", "--show").startswith("trusted:")
        )
        self.assertTrue(self.call("trust", "--show", neighbor).startswith("untrusted:"))
        self.assertIn("no exact", self.call("untrust", child))
        self.assertEqual(self.call("-C", child, "run", "-q", "probe"), "safe\n")
        self.call("trust", child)
        self.call("untrust")
        # This task still comes from the unapproved parent configuration.
        self.call("-C", child, "run", "-q", "probe", ok=False)
        self.assertTrue(self.call("trust", "--show", child).startswith("trusted:"))

    def test_environment_is_an_exclusive_override(self):
        self.call("trust")
        override = {"MISE_TRUSTED_CONFIG_PATHS": ""}
        self.call("run", "-q", "probe", ok=False, **override)
        self.call("trust", ok=False, **override)
        self.assertTrue(
            self.call("trust", "--show", **override).startswith("untrusted:")
        )
        explicit = {"MISE_TRUSTED_CONFIG_PATHS": str(self.project)}
        self.assertIn(
            "MISEBLOOD_TRUSTED_CONFIG_PATHS", self.call("untrust", **explicit)
        )
        self.assertEqual(self.call("run", "-q", "probe", **explicit), "safe\n")
        self.call("run", "-q", "probe", ok=False)

    def test_permissions_links_and_directory_replacement(self):
        link = self.root / "link"
        link.symlink_to(self.project, target_is_directory=True)
        self.call("trust", link, ok=False)
        self.project.chmod(0o777)
        self.call("trust", ok=False)
        self.project.chmod(0o700)
        self.call("trust")
        self.project.chmod(0o775)
        self.call("run", "-q", "probe", ok=False)
        self.project.chmod(0o700)
        original = self.file.read_bytes()
        self.project.rename(self.root / "moved")
        self.project.mkdir()
        self.file.write_bytes(original)
        self.call("run", "-q", "probe", ok=False)
        self.call("trust")
        self.file.unlink()
        self.file.symlink_to(self.root / "moved" / "mise.toml")
        self.call("run", "-q", "probe", ok=False)

    def test_cross_project_links_require_two_current_approvals(self):
        shared = self.root / "shared"
        shared.mkdir()
        self.file.rename(shared / "mise.toml")
        self.file.symlink_to(shared / "mise.toml")
        self.call("trust")
        self.call("run", "-q", "probe", ok=False)
        self.call("trust", shared)
        self.assertEqual(self.call("run", "-q", "probe"), "safe\n")
        self.call("untrust")
        self.call("run", "-q", "probe", ok=False)
        self.call("trust")
        shared.rename(self.root / "prior")
        shared.mkdir()
        (shared / "mise.toml").write_text('[tasks]\nprobe="echo stale"\n')
        self.call("run", "-q", "probe", ok=False)

    def test_external_path_needs_a_current_approval(self):
        shared = self.root / "toolchain"
        node = shared / "bin/node"
        script(node, "#!/bin/sh\necho selected\n")
        self.file.write_text(f'[tools]\nnode = "path:{shared}"\n')
        self.call("trust")
        self.call("which", "node", ok=False)
        self.call("trust", shared)
        self.assertEqual(self.call("which", "node").strip(), str(node))
        self.assertEqual(self.call("exec", "--", "node"), "selected\n")
        self.call(
            "which", "node", MISE_TRUSTED_CONFIG_PATHS=str(self.project), ok=False
        )
        shared.chmod(0o775)
        self.call("which", "node", ok=False)
        shared.chmod(0o700)
        shared.rename(self.root / "old")
        script(node, "#!/bin/sh\necho changed\n")
        self.call("exec", "--", "node", ok=False)
        self.call("trust", shared)
        self.assertEqual(self.call("exec", "--", "node"), "changed\n")
        self.call("untrust", shared)
        self.call("env", "--json", ok=False)

    def test_link_and_executable_targets_require_independent_approvals(self):
        shared = self.root / "toolchain"
        target = self.root / "binaries"
        script(target / "node", "#!/bin/sh\necho from-link\n")
        (shared / "bin").mkdir(parents=True)
        (shared / "bin/node").symlink_to(target / "node")
        slot = Path(self.env["MISE_DATA_DIR"]) / "installs/node/26.15.0"
        args = ("link", "node@26.15.0", shared)
        self.call("trust")
        self.call(*args, ok=False)
        self.call("trust", shared)
        self.call(*args, ok=False)
        self.assertFalse(slot.is_symlink())
        self.call("trust", target)
        self.call(*args)
        self.assertEqual(slot.readlink(), shared)
        self.file.write_text('[tools]\nnode = "26.15.0"\n')
        self.assertEqual(self.call("exec", "--", "node"), "from-link\n")
        target.rename(self.root / "old")
        script(target / "node", "#!/bin/sh\necho other\n")
        self.call("exec", "--", "node", ok=False)
        self.call("trust", target)
        self.assertEqual(self.call("exec", "--", "node"), "other\n")
        self.call("untrust", shared)
        self.call("which", "node", ok=False)
        self.assertEqual(slot.readlink(), shared)

    def test_external_lock_needs_both_current_approvals(self):
        shared = self.root / "pins"
        shared.mkdir()
        lock = shared / "mise.lock"
        data = (
            'lockfile_version = 3\n[[tools.node]]\nversion = "26.15.0"\n'
            'backend = "core:node"\nspecifiers = ["26"]\n'
        )
        lock.write_text(data)
        (self.project / "mise.lock").symlink_to(lock)
        self.file.write_text('[tools]\nnode = "26"\n')
        script(
            Path(self.env["MISE_DATA_DIR"]) / "installs/node/26.15.0/bin/node",
            "#!/bin/sh\nexit 0\n",
        )
        self.call("trust")
        self.call("current", "node", ok=False)
        self.call("trust", shared)
        self.assertEqual(self.call("current", "node"), "26.15.0\n")
        self.call("untrust")
        self.call("current", "node", ok=False)
        self.call("trust")
        shared.rename(self.root / "prior")
        shared.mkdir()
        lock.write_text(data)
        self.call("current", "node", ok=False)

    def test_remove_exact_approval_after_target_becomes_a_link(self):
        other = self.root / "other"
        other.mkdir()
        self.call("trust", other)
        self.call("trust")
        moved = self.root / "moved"
        other.rename(moved)
        other.symlink_to(self.project, target_is_directory=True)
        self.assertIn("removed exact", self.call("untrust", other))
        other.unlink()
        moved.rename(other)
        self.assertTrue(self.call("trust", "--show", other).startswith("untrusted:"))
        self.assertTrue(self.call("trust", "--show").startswith("trusted:"))

    def test_restrictive_umask_preserves_private_records(self):
        self.call("trust")
        other = self.root / "second"
        other.mkdir()
        self.call("trust", other, umask=0o777)
        self.assertEqual(stat.S_IMODE(self.saved.stat().st_mode), 0o600)
        self.assertTrue(self.call("trust", "--show", other).startswith("trusted:"))
        self.assertEqual(self.call("run", "-q", "probe"), "safe\n")

    def test_unusual_state_cannot_authorize_or_be_overwritten(self):
        self.call("trust")
        contents = self.saved.read_bytes()
        for entry in [self.saved, self.saved.parent, self.state]:
            original = stat.S_IMODE(entry.stat().st_mode)
            entry.chmod(0o777)
            self.call("run", "-q", "probe", ok=False)
            self.call("trust", ok=False)
            self.assertEqual(self.saved.read_bytes(), contents)
            entry.chmod(original)
        target = self.root / "other"
        self.saved.rename(target)
        self.saved.symlink_to(target)
        self.call("run", "-q", "probe", ok=False)
        self.call("untrust", ok=False)
        self.assertEqual(target.read_bytes(), contents)
        self.saved.unlink()
        self.saved.hardlink_to(target)
        self.call("run", "-q", "probe", ok=False)
        self.call("trust", ok=False)
        self.saved.unlink()
        target.rename(self.saved)
        self.saved.write_text("invalid")
        self.call("run", "-q", "probe", ok=False)
        self.call("trust", "--show", ok=False)
        self.call("trust", ok=False)
        self.assertEqual(self.saved.read_text(), "invalid")

    def test_concurrent_adds_preserve_each_directory(self):
        dirs = [self.root / f"work {i}" for i in range(12)]
        for directory in dirs:
            directory.mkdir()
        with ThreadPoolExecutor(max_workers=5) as pool:
            list(pool.map(lambda path: self.call("trust", path), dirs))
        saved = json.loads(self.saved.read_text())["roots"]
        self.assertEqual({x["path"] for x in saved}, set(map(str, dirs)))
        self.assertEqual(list(self.saved.parent.glob("*.tmp")), [])


if __name__ == "__main__":
    unittest.main()
