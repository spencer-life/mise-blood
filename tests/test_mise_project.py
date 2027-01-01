from __future__ import annotations

import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.mise_project import environment, project_command


class MiseProjectTests(unittest.TestCase):
    def test_project_runner_is_an_explicit_choice(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch("scripts.mise_project.shutil.which", return_value="/tools/mise"):
                self.assertEqual(
                    project_command(root, ["run", "task", "--", "--blood"]),
                    ["/tools/mise", "run", "task", "--", "--blood"],
                )
                with self.assertRaisesRegex(SystemExit, "blood_cli.py build"):
                    project_command(root, ["--blood", "tasks"])
            binary = root / "build" / "miseblood"
            binary.parent.mkdir()
            binary.write_text("#!/bin/sh\n")
            binary.chmod(0o700)
            with patch("scripts.mise_project.shutil.which", return_value=None):
                self.assertEqual(
                    project_command(root, ["--blood", "run", "ci"]),
                    [str(binary), "run", "ci"],
                )

    def test_native_runner_rejects_linked_binary_or_build_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / "target"
            target.mkdir()
            other = target / "miseblood"
            other.touch(mode=0o700)
            (root / "build").symlink_to(target, target_is_directory=True)
            with self.assertRaisesRegex(SystemExit, "build/miseblood"):
                project_command(root, ["--blood", "tasks"])
            second = root / "second"
            (second / "build").mkdir(parents=True)
            (second / "build/miseblood").symlink_to(other)
            with self.assertRaisesRegex(SystemExit, "build/miseblood"):
                project_command(second, ["--blood", "tasks"])

    def test_rejects_linked_state_without_overwriting_the_target(self):
        for part in (".repo-state", ".repo-state/mise", ".repo-state/mise/config"):
            with self.subTest(part=part), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                other = root / "other"
                other.mkdir()
                link = root / part
                link.parent.mkdir(parents=True, exist_ok=True)
                link.symlink_to(other, target_is_directory=True)
                with self.assertRaises(OSError):
                    environment(root, {})
                self.assertEqual(list(other.iterdir()), [])

        for mode in ("link", "hardlink"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                target = root / "preserve"
                target.write_text("original")
                config = root / ".repo-state/mise/config/config.toml"
                config.parent.mkdir(parents=True)
                if mode == "link":
                    config.symlink_to(target)
                else:
                    config.hardlink_to(target)
                with self.assertRaises(ValueError):
                    environment(root, {})
                self.assertEqual(target.read_text(), "original")

    def test_generated_config_is_replaced_atomically_and_privately(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = Path(environment(root, {})["MISE_GLOBAL_CONFIG_FILE"])
            with config.open() as first:
                initial = first.read()
                environment(root, {"MISE_CONFIG_DIR": str(root / "custom")})
                first.seek(0)
                self.assertEqual(first.read(), initial)
            self.assertNotEqual(config.read_text(), initial)
            self.assertEqual(config.stat().st_mode & 0o777, 0o600)
            self.assertEqual(list(config.parent.iterdir()), [config])

    def test_isolates_tools_and_tasks_without_mutating_inherited_config(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            original = root / "global"
            original.mkdir()
            file = original / "config.toml"
            file.write_text('[tools]\nnode = "latest"\n')
            inherited = {
                "MISE_CONFIG_DIR": str(original),
                "MISE_INSTALL_STORE_DIR": str(original / "store"),
                "MISE_PLUGINS_DIR": str(original / "plugins"),
                "MISE_INSTALLS_DIR": str(original / "installs"),
                "MISE_SHIMS_DIR": str(original / "shims"),
                "MISE_DOWNLOADS_DIR": str(original / "downloads"),
                "HTTPS_PROXY": "proxy",
                "MISE_GITHUB_TOKEN": "test-placeholder",
                "PATH": "/bin",
                "MISE_CONFIG_FILE": str(file),
                "MISEBLOOD_USE_MISE_DIRS": "1",
                "MISEBLOOD_CONFIG_FILE": str(file),
                "MISEBLOOD_DATA_DIR": str(original),
                "MISEBLOOD_TRUSTED_CONFIG_PATHS": "/",
                "MISE_ENV": "unrelated",
                "MISE_PROFILE": "unrelated",
                "MISE_ENVIRONMENT": "unrelated",
                "__MISE_ENV_GIVEN": "unrelated",
                "__MISE_ENV_SELECTED": "unrelated",
                "MISE_OVERRIDE_CONFIG_FILENAMES": "other.toml",
            }
            env = environment(root, inherited)
            self.assertEqual(file.read_text(), '[tools]\nnode = "latest"\n')
            self.assertNotEqual(env["MISE_CONFIG_DIR"], str(original))
            self.assertTrue(Path(env["UV_CACHE_DIR"]).is_relative_to(root))
            self.assertNotIn("MISEBLOOD_USE_MISE_DIRS", env)
            self.assertNotIn("MISEBLOOD_CONFIG_FILE", env)
            for name in (
                "CONFIG_DIR",
                "TRUSTED_CONFIG_PATHS",
            ):
                self.assertEqual(env["MISEBLOOD_" + name], env["MISE_" + name])
            for suffix in ("DATA_DIR", "CACHE_DIR", "STATE_DIR", "DOWNLOADS_DIR"):
                self.assertTrue(
                    Path(env["MISEBLOOD_" + suffix]).is_relative_to(
                        root / ".repo-state/miseblood"
                    )
                )
            self.assertNotIn("MISEBLOOD_INSTALLS_DIR", env)
            self.assertNotIn("MISEBLOOD_SHIMS_DIR", env)
            for directory in ("installs", "shims", "downloads"):
                key = f"MISE_{directory.upper()}_DIR"
                self.assertEqual(
                    Path(env[key]), root / ".repo-state/mise/data" / directory
                )
                self.assertEqual(Path(inherited[key]), original / directory)
            config = tomllib.loads(Path(env["MISE_GLOBAL_CONFIG_FILE"]).read_text())
            self.assertNotIn("tools", config)
            for key in (
                "MISE_CONFIG_FILE",
                "MISE_ENV",
                "MISE_PROFILE",
                "MISE_ENVIRONMENT",
                "__MISE_ENV_GIVEN",
                "__MISE_ENV_SELECTED",
                "MISE_OVERRIDE_CONFIG_FILENAMES",
                "MISE_INSTALL_STORE_DIR",
                "MISE_PLUGINS_DIR",
            ):
                self.assertNotIn(key, env)
            self.assertEqual(
                env["MISE_SYSTEM_CONFIG_FILE"], env["MISE_GLOBAL_CONFIG_FILE"]
            )
            self.assertEqual(config["task_config"]["includes"], [])
            self.assertEqual(
                config["settings"]["task"]["disable_paths"], [str(original / "tasks")]
            )
            self.assertEqual(env["HTTPS_PROXY"], inherited["HTTPS_PROXY"])
            self.assertEqual(env["MISE_GITHUB_TOKEN"], inherited["MISE_GITHUB_TOKEN"])

    def test_native_setup_has_a_private_root_with_derived_store_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            env = environment(
                root,
                {
                    "MISEBLOOD_EXE": "/outside",
                    "MISEBLOOD_DATA_DIR": "/outside",
                    "MISEBLOOD_SHIMS_DIR": "/outside",
                    "MISEBLOOD_INSTALLS_DIR": "/outside",
                    "MISEBLOOD_USE_MISE_DIRS": "1",
                },
                blood=True,
            )
            state = root / ".repo-state/miseblood"
            self.assertTrue((state / "config/config.toml").is_file())
            self.assertFalse((root / ".repo-state/mise").exists())
            self.assertEqual(Path(env["MISEBLOOD_DATA_DIR"]), state / "data")
            self.assertEqual(Path(env["MISE_DATA_DIR"]), root / ".repo-state/mise/data")
            for suffix in ("INSTALLS_DIR", "SHIMS_DIR", "EXE", "USE_MISE_DIRS"):
                self.assertNotIn("MISEBLOOD_" + suffix, env)
            self.assertNotIn("MISEBLOOD_EXE", environment(root, env))

    def test_native_runner_refuses_a_linked_state_root(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".repo-state").mkdir()
            target = root / "unrelated"
            target.mkdir()
            (root / ".repo-state/miseblood").symlink_to(
                target, target_is_directory=True
            )
            with self.assertRaises(OSError):
                environment(root, {}, blood=True)
            self.assertEqual(list(target.iterdir()), [])

    def test_base_setup_supplies_uv_before_locked_pyflakes_tasks(self):
        root = Path(__file__).resolve().parents[1]
        config = tomllib.loads((root / "mise.toml").read_text())
        lock = tomllib.loads((root / "mise.lock").read_text())
        self.assertIn("uv", config["tools"])
        self.assertIn("pipx:pyflakes", config["tools"])
        self.assertEqual(config["tools"]["uv"], lock["tools"]["uv"][0]["version"])
        self.assertIn("uv", lock["tools"]["pipx:pyflakes"][0])
        self.assertTrue(config["tool_config"]["locked"])
        runner = '"${MISEBLOOD_EXE:-mise}"'
        self.assertIn(f"{runner} install --locked", config["tasks"]["setup"]["run"])
        for task in ("setup", "lint"):
            self.assertIn(f"{runner} tasks validate", config["tasks"][task]["run"])

    def test_loaded_graph_ignores_inherited_file_and_environment_selection(self):
        import os
        import shutil
        import subprocess

        binary = shutil.which("mise")
        if binary is None:
            self.skipTest("mise binary unavailable for read-only config discovery")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "project"
            root.mkdir()
            (root / "mise.toml").write_text('[tools]\npython = "3.12.15"\n')
            selected = root / "mise.unrelated.toml"
            selected.write_text('[tools]\nnode = "latest"\n')
            outside = Path(directory) / "outside.toml"
            outside.write_text('[tools]\njava = "latest"\n')
            inherited = dict(
                os.environ, MISE_CONFIG_FILE=str(outside), MISE_ENV="unrelated"
            )
            result = subprocess.run(
                [binary, "config", "ls"],
                cwd=root,
                env=environment(root, inherited),
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("mise.toml", result.stdout)
            self.assertNotIn("outside.toml", result.stdout)
            self.assertNotIn("mise.unrelated.toml", result.stdout)
