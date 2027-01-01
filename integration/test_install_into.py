"""Standalone archive placement in disposable, isolated directories."""

import concurrent.futures
import json
import stat
import subprocess
import unittest
from pathlib import Path

from integration import test_install as fixture


class InstallInto(unittest.TestCase):
    def setUp(self):
        c = fixture.Install()
        c.setUp()
        self.addCleanup(c.doCleanups)
        self.c = c
        self.cli = c.invoke
        self.project = c.f.project
        self.target = self.project / "output"
        self.args = ("install-into", "--archive", "release", "node@1")
        c.release(fixture.tar([(fixture.NODE, fixture.PROGRAM)]))

    def test_offline_archive_is_checked_and_never_tracked(self):
        old = self.c.config.read_bytes(), self.c.lock.read_bytes()
        args = (*self.args, "--locked", "output/subdir")
        preview = self.cli(*args, "--dry-run-code", "--json", status=1)
        self.assertFalse(self.target.exists())
        self.assertNotIn(str(self.project), preview.stdout)
        result = json.loads(preview.stdout)
        self.assertEqual(result["missing_count"], 1)
        self.assertEqual(result["tools"][0]["source"], "lockfile")
        self.assertEqual(result["tools"][0]["version"], "1.2.3")
        self.cli("--offline", *args)
        program = self.target / "subdir/bin/node"
        self.assertEqual(program.read_bytes(), fixture.PROGRAM)
        self.assertEqual(stat.S_IMODE(program.stat().st_mode), 0o755)
        self.assertFalse((program.parent.parent / ".miseblood.toml").exists())
        self.assertFalse(self.c.version.exists())
        self.assertEqual((self.c.config.read_bytes(), self.c.lock.read_bytes()), old)
        self.assertEqual(json.loads(self.cli("ls", "--installed", "--json").stdout), {})

    def test_empty_target_and_existing_managed_version(self):
        self.c.install()
        managed = self.c.version / "bin/node"
        managed.write_bytes(b"changed after installation")
        self.target.mkdir(mode=0o700)
        self.cli(*self.args, "./output", "--offline", "--yes")
        self.assertEqual((self.target / "bin/node").read_bytes(), fixture.PROGRAM)
        self.assertEqual(managed.read_bytes(), b"changed after installation")
        self.cli(*self.args, "./output", "--yes", status=1)
        self.assertEqual((self.target / "bin/node").read_bytes(), fixture.PROGRAM)

    def test_matching_absolute_path_and_lock_setting(self):
        config = "[settings]\nlockfile = true\n" + self.c.config.read_text()
        self.c.config.write_text(config)
        result = self.cli(*self.args, str(self.target), "-q")
        self.assertEqual((result.stderr, result.stdout), ("", ""))
        self.assertTrue((self.target / "bin/node").is_file())

    def test_zip_and_verified_single_binary_layouts(self):
        tool, url, path = fixture.DENO_ZIP
        self.c.release(
            fixture.zipped([(path, fixture.PROGRAM)]),
            tool=tool,
            url=url,
            backend="core:deno",
        )
        self.cli("install-into", "--archive", "release", "deno@1", "output")
        self.assertEqual((self.target / "bin/deno").read_bytes(), fixture.PROGRAM)
        self.assertFalse((self.c.installs / "deno/1.2.3").exists())

    def test_task_only_lock_binds_the_exact_selector_in_the_reviewed_project(self):
        self.c.config.write_text(
            '[tasks.check]\ntools = { node = "1.2.3" }\nrun = "node ready"\n'
        )
        self.c.lock.write_text(
            self.c.lock.read_text().replace(
                'specifiers = ["1"]', 'specifiers = ["1.2.3"]'
            )
        )
        self.cli(*self.args, "output", status=1)
        self.cli("install-into", "--archive", "release", "node@1.2.3", "output")
        self.assertEqual((self.target / "bin/node").read_bytes(), fixture.PROGRAM)
        self.assertFalse(self.c.version.exists())

    def test_occupied_symlink_and_reserved_paths_remain_untouched(self):
        other = self.project / "private"
        other.mkdir()
        marker = other / "keep"
        marker.write_text("original")
        link = self.project / "link"
        link.symlink_to(other)
        (self.project / "broken").symlink_to(self.target)
        for path in (
            ".",
            "..",
            "private",
            "private/keep",
            "link",
            "link/child",
            "broken",
            ".git/hooks",
            "mise.toml",
            str(self.c.data / "out"),
            str(Path(self.c.f.env["MISE_CACHE_DIR"]) / "lockfiles/new"),
            str(Path(self.c.f.env["MISE_STATE_DIR"]) / "out"),
            str(Path(self.c.f.env["MISE_CONFIG_DIR"]) / "out"),
        ):
            with self.subTest(path=path):
                self.cli(*self.args, path, "-y", status=1)
        self.assertEqual(marker.read_text(), "original")
        self.assertEqual(list(other.iterdir()), [marker])
        self.assertTrue(link.is_symlink())
        self.assertFalse((self.c.data / "out").exists())
        self.assertFalse(self.target.exists())

    def test_destinations_cannot_shadow_a_native_shims_directory(self):
        self.c.f.env["MISE_SHIMS_DIR"] = str(self.target / "shims")
        self.cli(*self.args, "output", status=1)
        self.assertFalse(self.target.exists())

    def test_policy_and_lock_failures_before_publication(self):
        self.target.mkdir()
        for args in (
            ("install-into", "node", "output"),
            ("install-into", "node@system", "output"),
            ("install-into", "node@1", "output", "--offline"),
            ("install-into", "--archive", "release", "node@2", "output"),
            (*self.args, "output", "--json"),
            (*self.args, "output", "--force"),
            ("--no-config", *self.args, "output"),
        ):
            self.cli(*args, status=1)
        self.c.f.env["MISE_VERIFY_INSTALLS"] = "true"
        self.cli(*self.args, "output", status=1)
        del self.c.f.env["MISE_VERIFY_INSTALLS"]
        trust = self.c.f.env.pop("MISE_TRUSTED_CONFIG_PATHS")
        self.cli(*self.args, "output", status=1)
        self.c.f.env["MISE_TRUSTED_CONFIG_PATHS"] = trust
        self.c.archive.write_bytes(b"changed")
        self.cli(*self.args, "output", status=1)
        self.c.lock.unlink()
        self.cli(*self.args, "output", status=1)
        self.assertEqual(list(self.target.iterdir()), [])
        self.assertFalse(self.c.version.exists())
        self.assertFalse(list(self.project.glob("*miseblood-standalone*")))

    def test_invalid_payload_does_not_replace_empty_directory(self):
        self.target.mkdir()
        before = self.target.stat().st_ino
        self.c.release(fixture.tar([(f"{fixture.TREE}/../outside", b"ignored")]))
        self.cli(*self.args, "output", status=1)
        self.assertEqual(before, self.target.stat().st_ino)
        self.assertEqual(list(self.target.iterdir()), [])
        self.assertFalse((self.project / "outside").exists())

    def test_concurrent_publishers_never_replace_a_populated_destination(self):
        def run(_):
            return subprocess.run(
                [fixture.BINARY, *self.args, "output", "--yes"],
                env=fixture.paired_env(self.c.f.env),
                cwd=self.project,
                capture_output=True,
                timeout=8,
            ).returncode

        for exists in (False, True):
            if exists:
                self.target.mkdir()
            with concurrent.futures.ThreadPoolExecutor(4) as pool:
                results = list(pool.map(run, range(4)))
            self.assertCountEqual(results, [0, 1, 1, 1])
            self.assertEqual((self.target / "bin/node").read_bytes(), fixture.PROGRAM)
            self.target.rename(self.project / f"published-{exists}")
        self.assertFalse(list(self.project.glob("*miseblood-standalone*")))

    def test_completion_and_capabilities_describe_independent_writes(self):
        self.assertIn("new or empty", self.cli("install-into", "--help").stdout)
        rows = json.loads(self.cli("capabilities", "install-into", "--json").stdout)
        self.assertIn("write_path", str(rows))
        self.assertNotIn("write_store", str(rows))
