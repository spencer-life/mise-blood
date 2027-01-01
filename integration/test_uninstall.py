"""Retire synthetic native installs in an isolated offline store."""

import fcntl
import os
import stat
import subprocess
import unittest
from pathlib import Path

from bench.workloads import paired_env
from integration import test_install as fixture

SPEC = "node@1.2.3"
INSTALL = ("install", "--locked", "--archive", "release")


class Uninstall(unittest.TestCase):
    def setUp(self):
        case = fixture.Install()
        self.addCleanup(case.doCleanups)
        case.setUp()
        self.case = case
        self.root = case.f.root
        self.env = paired_env(case.f.env)
        self.data, self.cache, self.state = (
            self.root / "private" / key for key in ("data", "cache", "state")
        )
        self.data.parent.mkdir(mode=0o700)
        for path in (self.data, self.cache, self.state):
            path.mkdir(parents=True, mode=0o700)
            self.env[f"MISEBLOOD_{path.name.upper()}_DIR"] = str(path)
        self.slot = self.data / "installs/node/1.2.3"
        self.receipt = self.slot / ".miseblood.toml"
        self.recovery = self.data / ".miseblood-removed"
        self.saved = self.recovery / "node/1.2.3"
        case.release(fixture.tar([(fixture.NODE, fixture.PROGRAM)]))
        self.cli(*INSTALL)

    def cli(self, *args, status=0, cwd=None, **env):
        result = subprocess.run(
            [fixture.BINARY, *args],
            cwd=cwd or self.case.f.project,
            env=self.env | env,
            capture_output=True,
            text=True,
            timeout=6,
        )
        self.assertEqual(
            result.returncode, status, (args, result.stdout, result.stderr)
        )
        return result.stdout

    def refused(self, **env):
        self.assertFalse(self.cli("uninstall", SPEC, status=1, **env))
        self.assertTrue(self.slot.is_dir())
        self.assertFalse(self.saved.exists())

    def test_preview_and_atomic_move_leave_other_versions_and_project_alone(self):
        sibling = self.slot.parent / "1.2.4"
        sibling.mkdir()
        note = self.slot / "user-data"
        note.write_text("preserved")
        original = self.slot.stat().st_ino
        marker = self.receipt.read_bytes()
        files = [self.case.config, self.case.lock]
        project = [p.read_bytes() for p in files]

        def snapshot():
            return {p: p.lstat().st_mtime_ns for p in self.root.rglob("*")}

        before = snapshot()
        for args in (("--dry-run", SPEC), (SPEC, "-n")):
            self.assertEqual(
                self.cli("uninstall", *args), f"would move {SPEC} to {self.saved}\n"
            )
        self.assertEqual(snapshot(), before)
        self.assertEqual(self.cli("uninstall", SPEC), f"moved {SPEC} to {self.saved}\n")
        self.assertFalse(self.slot.exists())
        self.assertTrue(sibling.is_dir())
        self.assertEqual([p.read_bytes() for p in files], project)
        self.assertEqual((self.saved / note.name).read_text(), "preserved")
        self.assertEqual((self.saved / self.receipt.name).read_bytes(), marker)
        self.assertEqual(self.saved.stat().st_ino, original)
        for directory in (self.recovery, self.saved.parent):
            self.assertEqual(stat.S_IMODE(directory.stat().st_mode), 0o700)
        self.cli("uninstall", SPEC, status=1)
        self.cli(*INSTALL)
        replacement = self.slot.stat().st_ino
        self.cli("uninstall", SPEC, status=1)
        self.assertEqual(self.slot.stat().st_ino, replacement)
        self.assertEqual(self.saved.stat().st_ino, original)

    def test_requires_exact_tool_identity_even_when_folder_names_collide(self):
        self.case.release(
            fixture.PROGRAM,
            tool="github:acme-tools/example",
            url="https://github.com/acme-tools/example/releases/download/1.2.3/example",
        )
        self.cli(*INSTALL)
        self.cli("uninstall", "github:acme/tools-example@1.2.3", status=1)
        self.cli("uninstall", "github:acme-tools/example@1.2.3")
        saved = self.recovery / "github-acme-tools-example/1.2.3/bin/example"
        self.assertEqual(saved.read_bytes(), fixture.PROGRAM)
        self.assertTrue(self.slot.is_dir())

    def test_default_private_store_is_distinct_from_standard_mise(self):
        for key in ("DATA", "CACHE", "STATE"):
            del self.env[f"MISEBLOOD_{key}_DIR"]
        other = Path(self.env["MISE_DATA_DIR"]) / "installs/node/1.2.3"
        other.mkdir(parents=True)
        self.cli(*INSTALL)
        self.cli("uninstall", SPEC)
        private = Path(self.env["HOME"]) / ".local/share/miseblood"
        self.assertTrue((private / ".miseblood-removed/node/1.2.3").is_dir())
        self.assertTrue(other.is_dir())
        self.assertTrue(self.slot.is_dir())

    def test_overrides_unsafe_layouts_and_unsupported_flags_fail_closed(self):
        for args in [
            ("uninstall", "node@1"),
            ("uninstall", "--all"),
            ("uninstall", SPEC, "--force"),
            ("uninstall", SPEC, "--json"),
            ("uninstall", SPEC, SPEC),
            ("-E", "--dry-run", "uninstall", SPEC),
            ("--no-config", "uninstall", SPEC),
            ("--global", "uninstall", SPEC),
        ]:
            self.cli(*args, status=1)
        for key, value in {
            "MISEBLOOD_USE_MISE_DIRS": "1",
            "MISEBLOOD_INSTALLS_DIR": str(self.data / "installs"),
            "MISEBLOOD_TOOL_NODE": "1",
            "MISEBLOOD_TRUSTED_CONFIG_PATHS": "",
            "MISEBLOOD_CACHE_DIR": str(self.data),
            "MISE_STATE_DIR": str(self.data / "installs"),
            "MISE_DATA_DIR": str(self.data),
            "MISE_FORCE": "1",
            "MISE_SANDBOX": "1",
            "MISE_VERIFY_INSTALLS": "1",
            "MISE_DISABLE_TOOLS": "node",
            "MISE_INSTALL_LAYOUT": "identity",
        }.items():
            with self.subTest(key=key):
                self.refused(**{key: value})
        self.refused(cwd=self.slot / "bin")
        self.data.chmod(0o777)
        self.refused()
        self.assertFalse(self.recovery.exists())

    def test_inspection_flags_are_not_consumed_as_profile_values(self):
        for flag in ("--dry-run", "-n", "--dry-run-code", "--help", "-h", "--global"):
            with self.subTest(flag=flag):
                self.cli("-E", flag, "uninstall", SPEC, status=1)
        self.assertTrue(self.slot.is_dir())
        self.assertFalse(self.recovery.exists())

    def test_overlapping_roots_do_not_move_configuration_or_populate_recovery(self):
        config = self.slot / "user-config"
        config.mkdir()
        source = config / "config.toml"
        source.write_text('[env]\nLABEL="preserve"\n')
        self.env["MISEBLOOD_TRUSTED_CONFIG_PATHS"] += os.pathsep + str(config)
        self.assertIn(str(source), self.cli("config", MISEBLOOD_CONFIG_DIR=str(config)))
        alias = self.root / "alias"
        alias.symlink_to(self.data)
        outside = self.root / "empty"
        outside.mkdir()
        (self.slot / "logical").symlink_to(outside)
        for key, path in (
            ("MISEBLOOD_CONFIG_DIR", config),
            ("MISEBLOOD_GLOBAL_CONFIG_ROOT", self.saved),
            ("MISE_GLOBAL_CONFIG_ROOT", self.slot),
            ("MISEBLOOD_CONFIG_FILE", source),
            ("MISEBLOOD_GLOBAL_CONFIG_FILE", self.saved / "config.toml"),
            ("MISEBLOOD_SYSTEM_CONFIG_FILE", self.saved / "system.toml"),
            ("MISEBLOOD_DOWNLOADS_DIR", self.saved),
            ("MISEBLOOD_SHIMS_DIR", self.slot / "bin"),
            ("MISE_SHIMS_DIR", self.slot / "bin"),
            ("MISE_SHIMS_DIR", self.saved / os.fsdecode(b"\xff")),
            ("MISE_SYSTEM_SHIMS_DIR", self.slot / "bin"),
            ("MISE_CONFIG_DIR", self.slot / "logical"),
            ("MISE_CONFIG_FILE", source),
            ("MISE_DOWNLOADS_DIR", self.saved),
            ("MISE_INSTALL_STORE_DIR", self.recovery),
            ("MISE_SYSTEM_DATA_DIR", alias / ".miseblood-removed/node/1.2.3/other"),
            ("MISE_SYSTEM_CONFIG_DIR", alias / "installs/node/1.2.3/bin"),
            ("MISE_PLUGINS_DIR", self.cache / "lockfiles"),
            ("MISE_SYSTEM_PLUGINS_DIRS", f"{outside}:{self.saved}"),
        ):
            with self.subTest(key=key):
                override = {key: str(path)}
                self.cli("uninstall", "--dry-run", SPEC, status=1, **override)
                self.refused(**override)
        self.assertEqual(source.read_text(), '[env]\nLABEL="preserve"\n')
        self.assertFalse(self.recovery.exists())

    def test_unsafe_ancestors_and_redirected_private_siblings(self):
        for mode in (0o775, 0o777):
            self.data.parent.chmod(mode)
            self.refused()
            self.cli("reshim", status=1)
        self.data.parent.chmod(0o700)
        for name in ("shims", "downloads"):
            link = self.data / name
            link.symlink_to(self.saved)
            self.refused()
            link.unlink()
        self.assertFalse(self.recovery.exists())
        self.assertFalse((self.data / "shims").exists())

    def test_reshim_and_uninstall_exclude_other_default_and_xdg_stores(self):
        home = Path(self.env["HOME"])
        base = self.root / "redirected"
        for key, folder in (
            ("XDG_CONFIG_HOME", ".config"),
            ("XDG_CACHE_HOME", ".cache"),
            ("XDG_STATE_HOME", ".local/state"),
            ("XDG_DATA_HOME", ".local/share"),
        ):
            for parent, env in ((home / folder, {}), (base, {key: str(base)})):
                with self.subTest(root=parent, key=key):
                    data = parent / "mise/private"
                    data.parent.mkdir(parents=True, exist_ok=True)
                    self.data.rename(data)
                    try:
                        env["MISEBLOOD_DATA_DIR"] = str(data)
                        self.cli("reshim", status=1, **env)
                        self.cli("uninstall", SPEC, status=1, **env)
                        self.assertFalse((data / "shims").exists())
                        self.assertFalse((data / self.recovery.name).exists())
                    finally:
                        data.rename(self.data)
        self.assertTrue(self.slot.exists())

    def test_reshim_excludes_colliding_native_and_foreign_roots(self):
        shims = self.data / "shims"
        for key in (
            "MISEBLOOD_CONFIG_DIR",
            "MISEBLOOD_CACHE_DIR",
            "MISEBLOOD_STATE_DIR",
            "MISEBLOOD_DOWNLOADS_DIR",
            "MISE_DOWNLOADS_DIR",
            "MISE_INSTALL_STORE_DIR",
            "MISE_SYSTEM_CONFIG_DIR",
        ):
            with self.subTest(key=key):
                self.cli("reshim", status=1, **{key: str(shims)})
        self.assertFalse(shims.exists())

    def test_project_runner_preserves_separate_stores(self):
        from scripts.mise_project import environment

        self.case.f.project.chmod(0o700)
        self.env = environment(self.case.f.project, self.case.f.env, blood=True)
        private = Path(self.env["MISEBLOOD_DATA_DIR"])
        other = Path(self.env["MISE_DATA_DIR"])
        self.cli(*INSTALL)
        self.cli("reshim")
        self.assertTrue((private / "shims/node").is_file())
        self.cli("uninstall", SPEC)
        self.assertTrue((private / ".miseblood-removed/node/1.2.3").is_dir())
        self.assertFalse(other.exists())

    def test_missing_foreign_ambiguous_or_nonregular_receipt(self):
        text = self.receipt.read_text()
        self.receipt.unlink()
        self.refused()
        os.mkfifo(self.receipt)
        self.refused()
        self.receipt.unlink()
        for changed in (
            "invalid",
            text.replace("core:node", "github:other/node"),
            text.replace("1.2.3", "1.2.4"),
            text.replace("sha256", "other"),
            text + 'uv_digest="graph"\n',
            text + " " * 5000,
        ):
            self.receipt.write_text(changed)
            self.refused()
        self.receipt.write_text(text)
        (self.root / "alias").hardlink_to(self.receipt)
        self.refused()

    def test_links_cannot_redirect_source_or_recovery(self):
        for path in (
            self.receipt,
            self.slot / "bin/node",
            self.slot / "bin",
            self.slot,
            self.slot.parent,
            self.slot.parent.parent,
            self.data,
            self.cache / "lockfiles",
        ):
            moved = path.rename(self.root / "outside")
            path.symlink_to(moved)
            self.refused()
            path.unlink()
            moved.rename(path)
        self.recovery.symlink_to(self.root)
        self.refused()
        self.recovery.unlink()
        self.recovery.mkdir(mode=0o700)
        self.saved.parent.mkdir(mode=0o700)
        self.saved.symlink_to(self.root / "missing")
        self.refused()
        self.assertTrue(self.saved.is_symlink())

    def test_shared_installer_lock_aliases_sidecars_and_incomplete_slots(self):
        lock = next((self.cache / "lockfiles").iterdir())
        with lock.open("rb") as fd:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.refused()
        for path in (
            self.cache / "node/1.2.3/incomplete",
            self.state / "incomplete-installs/node/1.2.3/postinstall-token",
            self.data / "installs/.mise-installs.toml",
            self.slot / ".mise-uv",
            self.slot / ".mise-bins",
            self.slot.parent / ".mise.backend.toml",
            self.slot.parent / "1.2.3~uv~x",
            self.slot.parent / "1",
            self.slot.parent / os.fsdecode(b"\xff"),
        ):
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.name == "1":
                path.symlink_to(self.slot)
            else:
                path.touch()
            self.refused()
            path.unlink()
        self.assertFalse(self.recovery.exists())
        self.cli("uninstall", SPEC)
