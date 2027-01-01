"""Read-only update checks against isolated Rust and Blood installations."""

import json
import re
import unittest
import zlib
from pathlib import Path

from integration import test_tools


class UpdateCompatibility(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_tools.ToolCompatibility.setUpClass()

    def setUp(self):
        self.c = test_tools.ToolCompatibility()
        self.c.setUp()
        self.addCleanup(self.c.doCleanups)

    def local_feed(self):
        # Ask Rust for its own build-specific cache name inside the disposable
        # fixture. Its offline feed contains exactly the four local versions.
        proc = self.c.invoke(self.c.rust, "--trace", "ls-remote", "node", "-J")
        names = re.findall(r"remote_versions-[0-9a-f]{32}\.msgpack\.z", proc.stderr)
        self.assertTrue(names, proc.stderr)
        cache = Path(self.c.env["MISE_CACHE_DIR"]) / "node" / names[0]
        cache.parent.mkdir(exist_ok=True)
        # A fixed four-record MessagePack fixture. Each record has two strings.
        entries = [b"\x94"]
        for version in (b"24.9.0", b"24.15.1", b"26.15.0", b"26.18.1"):
            entries.extend(
                (
                    b"\x82\xa7version",
                    bytes([0xA0 + len(version)]),
                    version,
                    b"\xaacreated_at\xb42026-01-01T00:00:00Z",
                )
            )
        cache.write_bytes(zlib.compress(b"".join(entries)))
        result = self.c.invoke(self.c.rust, "ls-remote", "node", "-J")
        self.assertEqual(len(json.loads(result.stdout)), 4)

    def compare_installed(self, *args):
        rust = self.c.invoke(self.c.rust, *args)
        blood = self.c.invoke(self.c.blood, *args, "--installed")
        self.assertEqual(
            (rust.returncode, rust.stdout),
            (blood.returncode, blood.stdout),
            (args, rust.stderr, blood.stderr),
        )
        return blood

    def test_missing_requests_and_runtime_sources(self):
        self.c.config.write_text('[tools]\nnode="27.2.1"\ngo="1.5.1"\n')
        for options in (
            (),
            ("--no-header",),
            ("--json",),
            ("-J", "node"),
            ("node@28.1.0", "-J"),
        ):
            self.c.compare("outdated", *options)
        self.c.compare("upgrade", "-n")
        self.c.compare("upgrade", "--dry-run", "--exclude", "go")
        self.c.compare("up", "--dry-run", "node@29.2.0")
        self.c.env["MISEBLOOD_TOOL_NODE"] = "28.5.1"
        self.c.compare("outdated", "--json")
        self.c.compare("outdated", "--no-global", "--json")
        self.c.config.unlink()
        del self.c.env["MISEBLOOD_TOOL_NODE"]
        (self.c.project / ".tool-versions").write_text("nodejs 27.1.0\n")
        self.c.compare("outdated", "--json")

    def test_scope_is_independent_of_runtime_selection(self):
        folder = self.c.env["MISE_CONFIG_DIR"]
        self.c.env["MISE_TRUSTED_CONFIG_PATHS"] += ":" + folder
        (Path(folder) / "config.toml").write_text('[tools]\nnode="27.2.1"\n')
        self.c.config.write_text('[tools]\nnode="28.3.2"\n')
        self.c.env["MISEBLOOD_TOOL_NODE"] = "29.1.2"
        for scope in ("--global", "--no-global"):
            self.c.compare("outdated", scope, "--json")

    def test_local_feed_and_request_precision(self):
        self.local_feed()
        for request in ("24", "24.15", "24.9.0", "prefix:24", "latest"):
            self.c.config.write_text(f'[tools]\nnode="{request}"\n')
            with self.subTest(request=request):
                self.compare_installed("outdated", "--bump", "--json")
                self.compare_installed("outdated", "-b")
                self.compare_installed("upgrade", "--dry-run-code", "-b")
                self.compare_installed("up", "-bn", "--pin")
        self.c.config.write_text('[tools]\nnode={version="24",bump=false}\n')
        self.compare_installed("outdated", "--bump", "-J")
        self.compare_installed("outdated", "--bump", "-J", "node")

    def test_global_update_does_not_open_untrusted_project_files(self):
        folder = self.c.env["MISE_CONFIG_DIR"]
        self.c.env["MISE_TRUSTED_CONFIG_PATHS"] = folder
        (Path(folder) / "config.toml").write_text('[tools]\nnode="27.2.1"\n')
        self.c.config.write_text("[invalid\n")
        self.c.env["MISEBLOOD_TOOL_NODE"] = "29.1.2"
        self.c.compare("outdated", "-g", "-J")
        self.c.compare("up", "--global", "--dry-run")
        self.c.assert_refused("outdated", "--json")

    def test_age_exclusions_and_explicit_cutoffs(self):
        self.local_feed()
        for version in ("24.9.0", "24.15.1", "26.15.0", "26.18.1"):
            (self.c.installs / "node" / version / ".mise.published-at").write_text(
                "2026-01-01T00:00:00Z\n"
            )
        for key in ("node", "core:node", "core:*", "go"):
            with self.subTest(key=key):
                self.c.config.write_text(
                    '[tools]\nnode="24.9.0"\n[settings]\n'
                    'minimum_release_age="2025-10-01"\n'
                    f'minimum_release_age_excludes=["{key}"]\n'
                )
                self.compare_installed("outdated", "--bump", "--json")
                self.compare_installed("upgrade", "-bn", "--before", "2025-10-01")
                self.compare_installed(
                    "upgrade", "-bn", "--minimum-release-age=2026-03-01"
                )
        self.c.env["MISE_MINIMUM_RELEASE_AGE_EXCLUDES"] = "node,go"
        self.compare_installed("outdated", "-b", "-J")
        self.c.config.write_text(
            '[tools]\nnode={version="24.9.0",minimum_release_age="2025-10-01"}\n'
        )
        self.compare_installed("outdated", "-b", "-J")
        self.c.assert_refused("up", "--before", "--dry-run")
        self.c.assert_refused("up", "--exclude", "--dry-run")

    def test_explicit_missing_versions_do_not_require_a_network_lookup(self):
        self.c.config.write_text('[tools]\n"npm:prettier"="3.6.1"\n')
        self.c.env.pop("MISE_OFFLINE")
        self.c.env["MISE_USE_VERSIONS_HOST"] = "false"
        result = self.c.invoke(self.c.blood, "outdated", "-J")
        self.assertEqual(result.returncode, 0, result.stderr)
        row = json.loads(result.stdout)["npm:prettier"]
        self.assertIsNone(row["current"])
        self.assertEqual(row["latest"], "3.6.1")
        self.assertEqual(row["source"]["path"], str(self.c.config))

    def test_dry_run_preserves_installations_and_configuration(self):
        self.local_feed()
        config = '[tools]\nnode="24.9.0"\n[settings.upgrade]\nprune_after="7d"\n'
        self.c.config.write_text(config)
        for flags in ((), ("--no-prune",), ("--prune",), ("--pin",)):
            self.compare_installed("upgrade", "--dry-run", "--bump", *flags)
        self.c.env["MISE_PRUNE_EXCLUDE"] = "node"
        self.compare_installed("upgrade", "--dry-run", "--bump")
        self.c.env["MISE_UPGRADE_AUTO_PRUNE"] = "false"
        del self.c.env["MISE_PRUNE_EXCLUDE"]
        self.compare_installed("up", "-nb")
        self.assertEqual(self.c.config.read_text(), config)
        self.assertFalse((self.c.project / "mise.lock").exists())
        self.assertTrue((self.c.installs / "node/24.9.0/bin/node").is_symlink())

    def test_strict_lock_and_age_guards(self):
        self.c.config.write_text('[tools]\nnode="24"\n[tool_config]\nlocked=true\n')
        lock = self.c.project / "mise.lock"
        lock.write_text(
            'lockfile_version=3\n[tools]\nnode=[{version="24.9.0",specifiers=["24"]}]\n'
        )
        original = lock.read_bytes()
        result = self.c.invoke(self.c.blood, "outdated", "--installed", "-J")
        row = json.loads(result.stdout)["node"]
        self.assertEqual((row["current"], row["latest"]), ("24.9.0", "24.15.1"))
        self.c.assert_refused("upgrade", "--dry-run", "node@26.18.1")
        marker = self.c.installs / "node/24.15.1/.mise.published-at"
        marker.write_text("2099-01-01T00:00:00Z\n")
        result = self.c.invoke(self.c.blood, "outdated", "--installed", "-J")
        self.assertEqual(json.loads(result.stdout), {})
        self.assertEqual(lock.read_bytes(), original)
        lock.write_text(lock.read_text().replace("24.9.0", "24.20.1"))
        result = self.c.invoke(self.c.blood, "upgrade", "--installed", "--dry-run")
        self.assertEqual(result.stdout, "")
        self.assertIn("predates", result.stderr)
        lock.unlink()
        self.c.assert_refused("outdated", "--installed", "-J")

    def test_restricted_checks_stay_read_only_and_report_skips(self):
        self.c.env.pop("MISE_OFFLINE")
        for settings in ("offline=true", "use_versions_host=false"):
            self.c.config.write_text(
                f'[tools]\nnode="latest"\n[settings]\n{settings}\n'
            )
            proc = self.c.invoke(self.c.blood, "outdated", "--json")
            self.assertEqual((proc.returncode, proc.stdout), (0, "{}\n"))
            self.assertIn("Could not check", proc.stderr)
            self.assertIn("node", proc.stderr)
        self.c.config.write_text('[tools]\nnode="latest"\n')
        proc = self.c.invoke(self.c.blood, "outdated", "--offline", "--json")
        self.assertIn("offline", proc.stderr)
        self.c.env["MISE_OFFLINE"] = "1"
        # The oracle and the test binary share read-only fixtures here.
        # Applying requires separate native storage.
        self.c.assert_refused("upgrade")
        self.c.assert_refused("up", "--bump")
        self.c.assert_refused("upgrade", "-n", "--pr")
        self.c.assert_refused("upgrade", "--dry-run", "--interactive")
        self.c.assert_refused("outdated", "--global", "--no-global")
        self.c.assert_refused("outdated", "--inactive", "--global")
        self.c.assert_refused("up", "--inactive", "--no-global", "-n")

    def test_inactive_installations_are_separate_from_config_edits(self):
        self.local_feed()
        for request in ("24", "26.18.1", ""):
            text = f'[tools]\nnode="{request}"\n' if request else ""
            self.c.config.write_text(text)
            with self.subTest(request=request):
                self.compare_installed("outdated", "--inactive")
                self.compare_installed("outdated", "--inactive", "-b", "-J")
                self.compare_installed("upgrade", "--inactive", "--dry-run")
                self.compare_installed("up", "--inactive", "-bn", "--no-prune")
                self.compare_installed("up", "--inactive", "--dry-run-code", "node")
            self.assertEqual(self.c.config.read_text(), text)

    def test_structured_upgrade_plan_and_config_only_exit_code(self):
        self.local_feed()
        text = '[tools]\nnode="24"\n'
        self.c.config.write_text(text)
        self.compare_installed("up", "--dry-run-code", "-b", "node@26")
        args = ("up", "--installed", "--dry-run-code", "--bump", "--json")
        result = self.c.invoke(self.c.blood, *args)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(
            json.loads(result.stdout),
            {
                "schema_version": 1,
                "unchecked_count": 0,
                "tools": [
                    {
                        "name": "node",
                        "requested": "24",
                        "current": "24.15.1",
                        "latest": "26.18.1",
                        "install": True,
                        "write_request": "26",
                        "prune_after": "24h",
                    }
                ],
            },
        )
        result = self.c.invoke(self.c.blood, *args, "node@26", "--pin")
        self.assertEqual(result.returncode, 0, result.stderr)
        row = json.loads(result.stdout)["tools"][0]
        self.assertFalse(row["install"])
        self.assertIsNone(row["prune_after"])
        self.assertEqual(row["write_request"], "26.18.1")
        self.assertNotIn(str(self.c.project), result.stdout)
        self.c.assert_refused("upgrade", "-b", "--installed", "--json")
        self.assertEqual(self.c.config.read_text(), text)
        self.c.config.write_text('[tools]\nnode="latest"\n')
        result = self.c.invoke(self.c.blood, "upgrade", "-n", "-J")
        self.assertEqual(json.loads(result.stdout)["unchecked_count"], 1)

    def test_lookup_concurrency_does_not_change_scope_or_consume_preview_flags(self):
        text = '[tools]\nnode={version="24",auto_update="7d"}\n'
        self.c.config.write_text(text)
        args = ("outdated", "-b", "-J", "--installed")
        expected = self.c.invoke(self.c.blood, *args)
        self.assertEqual(json.loads(expected.stdout)["node"]["latest"], "26.18.1")
        for jobs in (("-j", "1"), ("--jobs", "2"), ("-j4",), ("--jobs=16",)):
            result = self.c.invoke(self.c.blood, *args, *jobs)
            self.assertEqual((result.returncode, result.stdout), (0, expected.stdout))
        self.c.assert_refused("up", "-b", "--jobs", "--dry-run", "node")
        self.c.assert_refused("up", "-b", "-j--dry-run", "node")
        self.assertEqual(self.c.config.read_text(), text)
        self.c.config.write_text(text.replace('"7d"', "3"))
        result = self.c.invoke(self.c.blood, *args)
        self.assertEqual(json.loads(result.stdout), {})
        self.assertIn("auto_update", result.stderr)
