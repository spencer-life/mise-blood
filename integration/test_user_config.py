"""Configuration edits use only isolated, explicitly approved user directories."""

import fcntl
import os
import shutil
import stat
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path

from bench.workloads import Fixture
from integration.test_global_use import snapshot

ROOT = Path(__file__).resolve().parents[1]


class UserConfig(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.blood = Path(
            os.environ.get("MISEBLOOD_BIN", ROOT / "build/miseblood")
        ).resolve()
        cls.rust = Path(shutil.which(os.getenv("MISE_ORIGINAL_BIN", "mise"))).resolve()
        if cls.blood.samefile(cls.rust):
            raise ValueError("Expected separate Rust and Blood executables")

    def setUp(self):
        self.addCleanup(os.umask, os.umask(0o077))
        scratch = tempfile.TemporaryDirectory(prefix="mb-user-config-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        fixture = Fixture(self.root, "empty")
        self.project = fixture.project
        self.directory = self.root / "native config"
        self.directory.mkdir(mode=0o700)
        self.user = self.directory / "config.toml"
        self.override = self.directory / "config.override.toml"
        self.regular = Path(fixture.env["MISE_CONFIG_DIR"]) / "config.toml"
        self.regular.write_text("[invalid")
        (self.project / "mise.toml").write_text("[invalid")
        (self.project / "mise.lock").write_text("[invalid")
        self.env = fixture.env | {
            "MISEBLOOD_CONFIG_DIR": str(self.directory),
            "MISEBLOOD_TRUSTED_CONFIG_PATHS": str(self.directory),
            "MISEBLOOD_SYSTEM_CONFIG_DIR": str(self.root / "system"),
            "MISEBLOOD_DATA_DIR": str(self.root / "native-data"),
            "MISEBLOOD_STATE_DIR": str(self.root / "native-state"),
            "MISEBLOOD_CACHE_DIR": str(self.root / "native-cache"),
        }

    def invoke(self, *args, target=None, expect_ok=True, **env):
        before = snapshot(self.root, target)
        p = subprocess.run(
            [self.blood, *args],
            env=self.env | env,
            cwd=self.project,
            stdin=subprocess.DEVNULL,
            text=True,
            capture_output=True,
            timeout=8,
        )
        self.assertEqual(before, snapshot(self.root, target), (args, p.stderr))
        self.assertEqual(p.returncode == 0, expect_ok, (args, p.stdout, p.stderr))
        self.assertNotIn("private", p.stderr)
        if not expect_ok:
            self.assertEqual(p.stdout, "")
        return p.stdout

    def compare_edits(self, commands):
        ref = Fixture(self.root / "reference", "empty")
        ref.env["MISE_TRUSTED_CONFIG_PATHS"] = str(ref.root)
        for args in commands:
            with self.subTest(args=args):
                target = self.override if "--override" in args else self.user
                expected = Path(ref.env["MISE_CONFIG_DIR"]) / target.name
                result = subprocess.run(
                    [self.rust, *args],
                    env=ref.env,
                    cwd=ref.project,
                    stdin=subprocess.DEVNULL,
                    text=True,
                    capture_output=True,
                    timeout=8,
                )
                self.assertEqual(result.returncode, 0, (args, result.stderr))
                self.assertEqual(self.invoke(*args, target=target), result.stdout)
                self.assertEqual(
                    tomllib.loads(expected.read_text()),
                    tomllib.loads(target.read_text()),
                )
                self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)

    def test_tool_aliases_write_only_the_approved_user_file(self):
        self.compare_edits(
            (
                ("tool-alias", "set", "nodejs", "project", "24"),
                ("alias", "create", "node", "future", "26"),
                ("aliases", "add", "fmt", "npm:prettier"),
                ("tool-alias", "set", "node", "project", "22"),
                ("tool-alias", "rm", "node", "future"),
                ("tool-alias", "delete", "node", "project"),
                ("tool-alias", "unset", "fmt"),
            )
        )
        self.assertEqual(tomllib.loads(self.user.read_text()), {})

    def test_alias_edits_preserve_version_and_backend_siblings(self):
        def edit(*args):
            self.invoke("tool-alias", *args, target=self.user)
            return tomllib.loads(self.user.read_text()).get("tool_alias", {}).get("fmt")

        self.assertEqual(edit("set", "fmt", "npm:prettier"), "npm:prettier")
        self.assertEqual(
            edit("set", "fmt", "project", "3"),
            {"backend": "npm:prettier", "versions": {"project": "3"}},
        )
        self.assertEqual(edit("unset", "fmt"), {"versions": {"project": "3"}})
        self.assertEqual(
            edit("set", "fmt", "npm:prettier"),
            {"backend": "npm:prettier", "versions": {"project": "3"}},
        )
        self.assertEqual(edit("unset", "fmt", "project"), {"backend": "npm:prettier"})
        self.assertIsNone(edit("unset", "fmt"))

    def test_alias_edits_reject_redirects_and_untrusted_or_ambiguous_targets(self):
        self.user.write_text('[tool_alias.node.versions]\nproject="22"\n')
        for unsafe in (
            ("node", "project", "path:/tmp/private"),
            ("node", "project", "{{exec(command='touch marker')}}"),
            ("node", "npm:private@example.invalid"),
            ("node", "https://example.invalid/private"),
            ("node", "private", "ref:main"),
            ("node", "private", "2\n"),
            ("node", "system", "24"),
        ):
            self.invoke("alias", "set", *unsafe, expect_ok=False)
        self.invoke(
            "alias",
            "unset",
            "node",
            "project",
            expect_ok=False,
            MISEBLOOD_TRUSTED_CONFIG_PATHS=str(self.root),
        )
        self.user.write_text('[alias.node.versions]\nproject="22"\n')
        self.invoke("alias", "set", "node", "project", "24", expect_ok=False)

    def test_settings_and_override_file_comparison(self):
        self.compare_edits(
            (
                ("settings", "jobs", "3"),
                ("settings", "add", "disable_hints=z,a,z"),
                ("settings", "add", "disable_hints", "a,b"),
                ("settings", "set", "--override", "jobs=4"),
                ("settings", "add", "--override", "env_file=.env.dev:.env.local"),
                ("settings", "unset", "--override", "jobs"),
                ("settings", "rm", "jobs"),
            )
        )

    def test_user_preferences_require_an_exact_nonshared_grant(self):
        for env in (
            {"MISEBLOOD_TRUSTED_CONFIG_PATHS": str(self.root)},
            {"MISEBLOOD_TRUSTED_CONFIG_PATHS": ""},
            {"MISEBLOOD_USE_MISE_DIRS": "1"},
            {"MISE_CONFIG_DIR": str(self.directory)},
            {"MISEBLOOD_DATA_DIR": str(self.directory)},
            {"MISEBLOOD_WRITE_TARGETS_ENV": "unexpected"},
            {"MISEBLOOD_CONFIG_FILE": str(self.regular)},
            {"MISE_ENV": "dev"},
            {"MISE_NO_CONFIG": "1"},
        ):
            with self.subTest(env=env):
                self.invoke("settings", "jobs=5", expect_ok=False, **env)
        self.assertFalse(self.user.exists())

    def test_reject_linked_and_ambiguous_targets(self):
        args = ("settings", "set", "--override", "jobs=12")
        self.override.symlink_to(self.regular)
        self.invoke(*args, expect_ok=False)
        self.override.unlink()
        self.override.hardlink_to(self.regular)
        self.invoke(*args, expect_ok=False)
        self.override.unlink()
        legacy = self.regular.with_name("config.override.toml")
        legacy.symlink_to(self.override)
        self.invoke(*args, expect_ok=False)
        legacy.unlink()
        self.user.symlink_to(self.regular)
        self.invoke(*args, expect_ok=False)
        self.user.unlink()
        self.override.write_text("[settings]\njobs=8\n")
        self.override.chmod(0o444)
        self.invoke(*args, expect_ok=False)
        self.override.chmod(0o600)
        directory = os.open(self.directory, os.O_RDONLY)
        self.addCleanup(os.close, directory)
        fcntl.flock(directory, fcntl.LOCK_EX)
        self.invoke(*args, expect_ok=False)

    def test_global_environment_and_override_edits(self):
        self.compare_edits(
            (
                ("set", "--global", "MODE=user", "KEY=value"),
                ("set", "--override", "MODE=override", "NAME=test"),
                ("unset", "--override", "NAME"),
                ("unset", "-g", "KEY"),
            )
        )

    def test_global_typed_config_and_override_edits(self):
        self.compare_edits(
            (
                ("config", "set", "-g", "settings.jobs=3"),
                ("config", "set", "--global", "env.LABEL=home"),
                ("config", "set", "--override", "settings.task.history=false"),
                ("config", "set", "--override", "vars.name", "test"),
                ("config", "unset", "--override", "vars.name"),
                ("config", "unset", "-g", "env.LABEL"),
            )
        )
