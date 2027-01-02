"""Offline lockfile comparisons in trusted, disposable project roots."""

import fcntl
import json
import os
import shutil
import tomllib
import unittest
from pathlib import Path

from integration import test_tools

ROOT = Path(__file__).resolve().parents[1]
CONFIG = '[tools]\nnode = "22"\n'
PIN = """lockfile_version = 5
[[tools.node]]
version = "22.1.0"
backend = "core:node"
specifiers = ["22"]
"""
URL = "https://nodejs.org/dist/v22.1.0/node-v22.1.0-linux-x64.tar.gz"
LOCK = (
    PIN
    + '[tools.node."platforms.linux-x64"]\n'
    + f'checksum = "sha256:{"f" * 64}"\nurl = "{URL}"\n'
)


class LockCompatibility(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_tools.ToolCompatibility.setUpClass()

    def setUp(self):
        self.c = test_tools.ToolCompatibility()
        self.c.setUp()
        self.addCleanup(self.c.doCleanups)
        self.project = self.c.project
        self.config = self.c.config
        self.lock = self.project / "mise.lock"

    def snapshot(self):
        return {p: p.lstat().st_mtime_ns for p in self.project.rglob("*")}

    def run_lock(self, *args, code=0):
        result = self.c.invoke(self.c.blood, "lock", *args)
        self.assertEqual(result.returncode, code, (args, result.stderr, result.stdout))
        return result

    def compare_json(self, *args, code=0):
        before = self.snapshot()
        rust = self.c.invoke(self.c.rust, "lock", *args, "--json")
        self.assertEqual(rust.returncode, code, (args, rust.stderr))
        blood = self.run_lock(*args, "--json", code=code)
        self.assertEqual(json.loads(rust.stdout), json.loads(blood.stdout), args)
        self.assertEqual(self.snapshot(), before, args)
        return json.loads(blood.stdout)

    def test_check_missing_unresolved_and_locked(self):
        self.config.write_text(CONFIG)
        args = ("--check", "-p", "linux-x64")
        self.compare_json(*args, code=1)
        self.compare_json("--sidecars")
        for text in ("", PIN, LOCK.replace("linux-x64", "macos-x64")):
            with self.subTest(lockfile=text):
                self.lock.write_text(text)
                self.compare_json(*args, code=1)
        self.lock.write_text(LOCK)
        self.compare_json(*args)
        self.c.compare("lock", "--check")
        self.compare_json("--check", "node")
        self.compare_json("--sidecars")
        self.c.assert_refused("lock", "--check", "nod")

    def test_check_tasks_and_local_scopes_do_not_run_scripts(self):
        self.config.write_text(
            '[tasks.t]\nrun = "touch marker"\n[tasks.t.tools]\nnode="22"\n'
        )
        self.lock.write_text(LOCK)
        self.compare_json("--check", "node")
        (self.project / "mise.local.toml").write_text(CONFIG)
        (self.project / "mise.local.lock").write_text(LOCK)
        self.compare_json("--check")
        self.compare_json("--check", "--local")
        self.compare_json("--sidecars")
        self.compare_json("--sidecars", "--local")
        self.assertFalse((self.project / "marker").exists())

    def test_check_os_filter_and_unmanaged_requests(self):
        for request in ('"system"', '"path:/usr"', '{version="22", os=["windows"]}'):
            self.config.write_text(f"[tools]\nnode={request}\n")
            self.lock.write_text(LOCK)
            self.assertEqual(self.compare_json("--check", "-p", "linux-x64"), [])

    def test_exact_source_locks_do_not_authorize_binary_installation(self):
        self.c.env["MISE_OFFLINE"] = "1"
        for name in ("go:github.com/cli/cli/v2", "cargo:bat"):
            with self.subTest(package=name):
                self.lock.unlink(missing_ok=True)
                self.config.write_text(f'[tools]\n"{name}" = "1.2.3"\n')
                args = ("-p", "linux-x64")
                changes = self.compare_json("-n", "--before=1d", *args)
                self.assertEqual(changes[0]["name"], name)
                self.assertEqual(
                    json.loads(self.run_lock("--json", *args).stdout), changes
                )
                data = tomllib.loads(self.lock.read_text())["tools"][name]
                self.assertEqual(
                    data,
                    [{"backend": name, "version": "1.2.3", "specifiers": ["1.2.3"]}],
                )
                self.compare_json("--check")
                self.compare_json("-n", "--before", "1d", *args)
                self.c.assert_refused("install", "--locked", name)
                self.run_lock(f"{name}@1.3.1", *args)
                self.assertIn('"1.3.1"', self.config.read_text())
                self.compare_json("--check", *args)
                self.lock.write_text(
                    self.lock.read_text() + 'extra = "release-specific"\n'
                )
                before = self.snapshot()
                self.c.assert_refused("lock", f"{name}@1.4.0", *args)
                self.assertEqual(self.snapshot(), before)
                self.config.write_text(f'[tools]\n"{name}" = "latest"\n')
                self.c.assert_refused("lock", "--bump", *args)

    def test_dependency_graph_requirements_by_revision(self):
        for name in ("npm:@scope/tool", "pipx:black", "pypi:httpie"):
            with self.subTest(package=name):
                self.config.write_text(f'[tools]\n"{name}"="1.2.3"\n')
                content = (
                    f'[[tools."{name}"]]\nversion="1.2.3"\n'
                    f'backend="{name}"\nspecifiers=["1.2.3"]\n'
                )
                self.lock.write_text("lockfile_version = 1\n" + content)
                self.compare_json("--check", "-p", "linux-x64")
                self.lock.write_text("lockfile_version = 2\n" + content)
                rows = json.loads(
                    self.run_lock("--check", "--json", "-p", "linux-x64", code=1).stdout
                )
                self.assertEqual(len(rows), 2)
                self.assertIn("dependency graph", rows[0]["problems"][0])
                self.assertIsNone(rows[0]["platform"])
                self.assertFalse(rows[1]["problems"])
                self.lock.write_text(
                    "lockfile_version = 5\n"
                    + content.replace(f'backend="{name}"', 'backend="cargo:bat"')
                )
                self.c.assert_refused("lock", "--check")

    def test_rustup_channels_and_source_packages_share_a_version_lock(self):
        self.c.env["MISE_OFFLINE"] = "1"
        for version in ("stable", "1.95.0", "beta", "nightly-2026-12-01"):
            with self.subTest(version=version):
                self.lock.unlink(missing_ok=True)
                self.config.write_text(f'[tools]\nrust = "{version}"\n')
                expected = self.compare_json("--dry-run", "-p", "linux-x64")
                actual = self.run_lock("--json", "-p", "linux-x64")
                self.assertEqual(json.loads(actual.stdout), expected)
                row = tomllib.loads(self.lock.read_text())["tools"]["rust"][0]
                self.assertEqual(row["version"], version)
                self.assertEqual(row["backend"], "core:rust")
                self.compare_json("--check")
        self.config.write_text(
            '[tools]\nrust = "stable"\n"cargo:bat" = "0.26.1"\n'
            '"go:github.com/cli/cli/v2" = "v2.108.0"\n'
        )
        self.lock.unlink()
        self.run_lock()
        doc = tomllib.loads(self.lock.read_text())
        self.assertEqual(
            doc["tools"]["go:github.com/cli/cli/v2"][0]["version"], "v2.108.0"
        )
        self.compare_json("--check", "-p", "linux-x64")
        self.run_lock("rust@1.95.0")
        self.assertIn('rust = "1.95.0"', self.config.read_text())
        self.run_lock("rust@stable")
        self.assertIn('rust = "stable"', self.config.read_text())
        self.compare_json("--check")
        for invalid in ("nightly", "latest", "nightly-2026-02-31"):
            self.config.write_text(f'[tools]\nrust = "{invalid}"\n')
            before = self.snapshot()
            self.c.assert_refused("lock", "--bump")
            self.assertEqual(before, self.snapshot())

    def test_bun_check_expands_platform_variants_and_qualifiers(self):
        self.config.write_text('[tools]\nbun="1.5.0"\n')
        records = [
            'lockfile_version = 5\n[[tools.bun]]\nversion="1.5.0"\n'
            'backend="core:bun"\nspecifiers=["1.5.0"]\n'
        ]
        for platform in (
            "linux-x64",
            "linux-x64-musl",
            "linux-x64-baseline",
            "linux-x64-musl-baseline",
            "windows-x64",
            "windows-x64-baseline",
        ):
            records.append(
                f'[tools.bun."platforms.{platform}"]\n'
                f'checksum="sha256:{"a" * 64}"\n'
                f'url="https://github.com/oven-sh/bun/releases/download/bun-v1.5.0/bun-{platform}.zip"\n'
            )
        self.lock.write_text("\n".join(records))
        self.assertEqual(len(self.compare_json("--check", "-p", "linux-x64")), 4)
        self.assertEqual(len(self.compare_json("--check", "-p", "windows-x64")), 2)
        self.compare_json("--check")
        before = self.snapshot()
        self.assertEqual(json.loads(self.run_lock("--json").stdout), [])
        self.assertEqual(self.snapshot(), before)

        # The other publishers use ordinary x64 builds on Bun baseline
        # platforms. A shared lock must also validate on an unqualified check.
        self.config.write_text(self.config.read_text() + 'python="3.13.18"\n')
        self.run_lock()
        self.compare_json("--check")

    def test_repository_lock_and_native_graph(self):
        for name in ("mise.toml", "mise.lock"):
            shutil.copyfile(ROOT / name, self.project / name)
        listing = self.compare_json("--sidecars")
        sidecar = listing[0]["sidecars"][0]
        self.assertFalse(sidecar["exists"])
        self.run_lock("--check", "--json", sidecar["tool"], code=1)
        shutil.copytree(ROOT / ".mise/locks", self.project / ".mise/locks")
        self.assertTrue(self.compare_json("--sidecars")[0]["sidecars"][0]["exists"])
        self.c.compare("lock", "--sidecars")
        self.compare_json("--check", "-p", "linux-x64,macos-arm64")
        rows = self.compare_json("--check")
        self.assertTrue(any(r["provenance"] == "github-attestations" for r in rows))
        graph = self.project / sidecar["path"] / "uv.lock"
        graph.write_text(graph.read_text() + "# edited\n")
        out = self.run_lock("--check", "--json", sidecar["tool"], code=1)
        self.assertIn("checksum mismatch", out.stdout)
        graph.unlink()
        graph.symlink_to(ROOT / sidecar["path"] / "uv.lock")
        self.c.assert_refused("lock", "--sidecars", "--json")
        self.c.assert_refused("lock", "--check", sidecar["tool"])
        self.lock.write_text(
            self.lock.read_text().replace(sidecar["path"], "../secret")
        )
        self.c.assert_refused("lock", "--sidecars", "--json")

    def test_check_rejects_bad_records_without_revealing_credentials(self):
        self.config.write_text(CONFIG)
        for text in (
            LOCK.replace("f" * 64, "abc"),
            LOCK.replace(URL, "https://user:sensitive@host/path"),
            LOCK.replace(URL, "file:///sensitive"),
            LOCK.replace("sha256:", "broken:"),
        ):
            self.lock.write_text(text)
            result = self.run_lock("--check", "--json", code=1)
            self.assertNotIn("sensitive", result.stdout + result.stderr)
            self.assertTrue(json.loads(result.stdout)[0]["problems"])
        for text in (LOCK + PIN, LOCK.replace(" = 5", " = 99"), "[broken"):
            self.lock.write_text(text)
            self.c.assert_refused("lock", "--check")
        self.lock.write_text(
            LOCK.replace("core:node", "github:https://user:sensitive@host/name")
        )
        failed = self.c.invoke(self.c.blood, "lock", "--check", "--json")
        self.assertNotEqual(failed.returncode, 0)
        self.assertNotIn("sensitive", failed.stdout + failed.stderr)

    def test_read_only_options_and_trust(self):
        self.config.write_text(CONFIG)
        self.lock.write_text(LOCK)
        before = self.snapshot()
        for args in (
            ("--check", "--bump"),
            ("--check", "--dry-run"),
            ("--check", "node@22.1.0"),
            ("--sidecars", "-p", "linux-x64"),
            ("--sidecars", "--check"),
            ("--verify",),
            ("--global", "--local"),
        ):
            self.c.assert_refused("lock", *args)
        self.c.env["MISE_TRUSTED_CONFIG_PATHS"] = ""
        self.c.assert_refused("lock", "--check", "--json")
        self.c.assert_refused("lock", "--sidecars", "--json")
        self.assertEqual(before, self.snapshot())

    def test_preview_generate_and_consume_with_both_clis(self):
        self.config.write_text('[tools]\npython = "3.13.18"\n')
        before = self.snapshot()
        planned = self.run_lock("-n", "--json", "-p", "linux-x64")
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(self.lock.exists())
        created = self.run_lock("--json", "--platform=linux-x64")
        self.assertEqual(created.stdout, planned.stdout)
        self.assertEqual(
            json.loads(created.stdout),
            [
                {
                    "name": "python",
                    "backend": "core:python",
                    "lockfile": str(self.lock),
                    "old_versions": [],
                    "new_versions": ["3.13.18"],
                }
            ],
        )
        doc = tomllib.loads(self.lock.read_text())
        self.assertEqual(doc["lockfile_version"], 5)
        pin = doc["tools"]["python"][0]
        self.assertEqual(pin["specifiers"], ["3.13.18"])
        self.assertEqual(
            pin["platforms.linux-x64"]["checksum"],
            "sha256:ff74eb4cbfedf13968cb04545b4626bbcd1c05bf976f7dbaa625cb5143ef44b7",
        )
        self.assertIn("cpython-3.13.18+", pin["platforms.linux-x64"]["url"])
        self.compare_json("--check")
        self.compare_json("--dry-run")
        self.compare_json("--dry-run", "--bump")
        before = self.snapshot()
        self.assertEqual(json.loads(self.run_lock("--json").stdout), [])
        self.assertEqual(self.snapshot(), before)
        for binary in (self.c.rust, self.c.blood):
            result = self.c.invoke(binary, "install", "--locked", "--dry-run")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("python@3.13.18", result.stderr)
        self.assertFalse((self.c.installs / "python").exists())

    def test_human_preview_lists_platform_and_metadata_changes(self):
        self.c.env["MISE_OFFLINE"] = "1"
        self.config.write_text(CONFIG)
        self.lock.write_text(LOCK)
        self.c.compare("lock", "--dry-run")
        self.lock.write_text(
            LOCK.replace("lockfile_version = 5\n", "").replace(
                'specifiers = ["22"]\n', ""
            )
        )
        self.c.compare("lock", "--dry-run", "--upgrade", "-p", "linux-x64")
        self.lock.unlink()
        self.config.write_text('[tools]\npython="3.13.18"\n')
        args = ("-p", "linux-x64")
        self.assertIn("(new entry)", self.run_lock("-n", *args).stdout)
        self.run_lock(*args)
        before = self.snapshot()
        text = self.run_lock("-n", "-p", "linux-x64,macos-x64").stdout
        self.assertIn("linux-x64 (unchanged)", text)
        self.assertIn("macos-x64 (new platform)", text)
        self.assertIn("1 of 2 platform entries would change", text)
        update = self.run_lock("--dry-run", "python@3.14.11").stdout
        self.assertIn("(version change from 3.13.18)", update)
        self.assertIn("Would update python from 3.13.18 to 3.14.11", update)
        self.assertEqual(self.snapshot(), before)
        self.lock.write_text(
            "\n".join(
                line
                for line in self.lock.read_text().splitlines()
                if not line.startswith("checksum")
            )
            + "\n"
        )
        before = self.snapshot()
        repair = self.run_lock("--dry-run").stdout
        self.assertIn("linux-x64 (checksum filled)", repair)
        self.assertNotIn("https://", repair)
        self.assertEqual(self.run_lock("-n", "-q").stdout, "")
        self.assertEqual(self.snapshot(), before)
        self.assertFalse((self.c.installs / "python").exists())

    def test_common_platforms_and_complete_version_replacement(self):
        self.config.write_text('[tools]\npython="3.13.18"\n')
        self.run_lock()
        common = {
            "linux-arm64",
            "linux-arm64-musl",
            "linux-x64",
            "linux-x64-musl",
            "macos-arm64",
            "macos-x64",
            "windows-x64",
        }
        self.assertEqual({r["platform"] for r in self.compare_json("--check")}, common)
        self.run_lock("--platform", "windows-arm64")
        before = self.snapshot()
        self.c.assert_refused("lock", "python@3.14.11", "-p", "linux-x64")
        self.assertEqual(before, self.snapshot())
        self.run_lock("python@3.14.11")
        checks = self.compare_json("--check")
        self.assertEqual({r["platform"] for r in checks}, common | {"windows-arm64"})
        self.assertEqual({r["version"] for r in checks}, {"3.14.11"})
        entry = tomllib.loads(self.lock.read_text())["tools"]["python"][0]
        digests = set()
        for row in checks:
            release = entry["platforms." + row["platform"]]
            self.assertIn("cpython-3.14.11+", release["url"])
            digests.add(release["checksum"])
        self.assertEqual(len(digests), 8)
        self.assertNotIn("3.13.18", self.lock.read_text())

    def test_generation_uses_explicit_and_configured_platform_scopes(self):
        self.config.write_text(
            '[tools]\npython="3.13.18"\n'
            '[settings]\nlockfile_platforms=["macos-arm64"]\n'
        )
        self.run_lock()
        self.assertEqual(
            {r["platform"] for r in self.compare_json("--check")},
            {"linux-x64", "macos-arm64"},
        )
        self.lock.unlink()
        self.run_lock("--platform", "windows-x64")
        self.assertNotIn("linux-x64", self.lock.read_text())
        self.compare_json("--check", "-p", "windows-x64")
        self.lock.unlink()
        self.c.env["MISE_LOCKFILE_PLATFORMS"] = "linux-arm64"
        self.run_lock()
        self.assertIn("platforms.linux-arm64", self.lock.read_text())
        self.assertNotIn("platforms.windows-x64", self.lock.read_text())

    def test_explicit_override_keeps_a_prefix_and_changes_it_when_needed(self):
        initial = b'# keep\r\n[tools]\r\npython="3.13" # pin\r\n'
        self.config.write_bytes(initial)
        self.run_lock("python@3.13.18")
        self.assertEqual(self.config.read_bytes(), initial)
        self.compare_json("--check")
        old = self.lock.read_bytes()
        self.run_lock("python@3.14.11", "--dry-run")
        self.assertEqual(self.lock.read_bytes(), old)
        self.assertEqual(self.config.read_bytes(), initial)
        result = json.loads(self.run_lock("python@3.14.11", "--json").stdout)
        self.assertEqual(result[0]["old_versions"], ["3.13.18"])
        self.assertEqual(result[0]["new_versions"], ["3.14.11"])
        self.assertEqual(self.config.read_bytes(), initial.replace(b"3.13", b"3.14"))
        self.compare_json("--check")
        self.assertIn('specifiers = ["3.14"]', self.lock.read_text())
        self.assertNotIn("3.13", self.lock.read_text())
        before = self.snapshot()
        self.c.assert_refused("lock", "--bump")
        self.assertEqual(before, self.snapshot())

    def test_generation_respects_tool_filters_task_requests_and_multiple_versions(self):
        self.config.write_text(
            '[tools]\nnode="22"\n[tasks.test]\nrun="touch marker"\n'
            '[tasks.test.tools]\npython="3.14.11"\n'
            '[tasks.typecheck]\nrun="touch marker"\n'
            '[tasks.typecheck.tools]\npython="3.13.18"\n'
        )
        self.c.assert_refused("lock")
        self.assertFalse(self.lock.exists())
        result = json.loads(self.run_lock("--json", "python").stdout)
        self.assertEqual(result[0]["new_versions"], ["3.14.11", "3.13.18"])
        self.assertNotIn("node", self.lock.read_text())
        self.assertFalse((self.project / "marker").exists())
        self.c.assert_refused("lock", "python@3.12.16")
        self.compare_json("--check", "python")

    def test_upgrade_legacy_and_retain_foreign_platforms_and_versions(self):
        self.config.write_text(CONFIG)
        old = LOCK.split("\n", 1)[1].replace('specifiers = ["22"]\n', "")
        self.lock.write_text("# original\n" + old)
        self.compare_json("--dry-run", "--upgrade")
        self.run_lock("--upgrade")
        upgraded = tomllib.loads(self.lock.read_text())
        self.assertEqual(upgraded["lockfile_version"], 5)
        self.assertEqual(upgraded["tools"]["node"][0]["specifiers"], ["22"])
        self.assertIn("# original", self.lock.read_text())
        self.compare_json("--check")
        self.config.write_text(CONFIG + 'python = "3.13.18"\n')
        foreign = self.lock.read_text() + (
            '\n[tools.node."platforms.macos-arm64"]\n'
            f'checksum = "sha256:{"a" * 64}" # comment\n'
            'url = "https://example.org/mac.tar.gz"\n'
            'provenance = "github-attestations"\n'
        )
        self.lock.write_text(foreign)
        self.run_lock("python", "-p", "linux-x64")
        self.assertTrue(self.lock.read_text().startswith(foreign))
        self.compare_json("--check", "-p", "linux-x64")
        self.run_lock("python", "-p", "macos-arm64")
        self.assertTrue(self.lock.read_text().startswith(foreign))
        self.compare_json("--check", "python", "-p", "macos-arm64")
        before = self.snapshot()
        self.c.assert_refused("lock", "python", "-p", "android-arm64")
        self.assertEqual(before, self.snapshot())

    def test_repair_only_verified_metadata_and_keep_conflicts_intact(self):
        self.config.write_text('[tools]\npython="3.13.18"\n')
        self.run_lock()
        old = self.lock.read_text()
        checksum = next(v for v in old.splitlines() if v.startswith("checksum = "))
        self.lock.write_text(old.replace(checksum, "# preserve"))
        self.run_lock("--dry-run")
        self.assertNotIn(checksum, self.lock.read_text())
        self.assertEqual(json.loads(self.run_lock("--json").stdout), [])
        self.assertIn(checksum, self.lock.read_text())
        self.assertIn("# preserve", self.lock.read_text())
        for content in (
            old.replace(checksum, f'checksum = "sha256:{"a" * 64}"'),
            old.replace("github.com", "example.org"),
            old.replace("sha256:", "unverified:"),
            old.replace(" = 5\n", " = 99\n"),
        ):
            self.lock.write_text(content)
            before = self.snapshot()
            self.c.assert_refused("lock")
            self.assertEqual(before, self.snapshot())

    def test_local_global_and_multi_scope_publication(self):
        extra = self.project / "mise.local.toml"
        extra_lock = self.project / "mise.local.lock"
        extra.write_text('[tools]\npython="3.14.11"\n')
        self.config.write_text('[tools]\npython="3.13.18"\n')
        before = self.snapshot()
        self.assertEqual(
            len(json.loads(self.run_lock("--dry-run", "--json").stdout)), 2
        )
        self.c.assert_refused("lock")
        self.assertEqual(before, self.snapshot())
        self.run_lock("--local")
        self.assertIn("3.14.11", extra_lock.read_text())
        self.assertFalse(self.lock.exists())
        self.run_lock()
        self.assertIn("3.13.18", self.lock.read_text())
        self.compare_json("--check")
        self.compare_json("--check", "--local")
        shared = Path(self.c.env["MISE_CONFIG_DIR"])
        (shared / "config.toml").write_text('[tools]\npython="3.12.16"\n')
        self.c.env["MISE_TRUSTED_CONFIG_PATHS"] += ":" + str(shared)
        self.c.assert_refused("lock", "--global")
        self.assertFalse((shared / "mise.lock").exists())
        before = self.snapshot()
        home = Path(self.c.env["HOME"])
        separate = home / ".config" / "miseblood"
        separate.mkdir(parents=True)
        (separate / "config.toml").write_text('[tools]\npython="3.15.3"\n')
        del self.c.env["MISE_CONFIG_DIR"]
        self.c.env["MISE_TRUSTED_CONFIG_PATHS"] += ":" + str(separate)
        self.run_lock("--global")
        self.assertIn("3.15.3", (separate / "mise.lock").read_text())
        self.assertEqual(before, self.snapshot())
        regular = home / ".config" / "mise"
        regular.mkdir()
        (regular / "mise.lock").symlink_to(separate / "mise.lock")
        self.c.assert_refused("lock", "--global", "python@3.14.11")
        self.assertIn("3.15.3", (separate / "mise.lock").read_text())

    def test_refuse_policy_violations_conflicts_and_unreviewed_inputs(self):
        initial = '[tools]\npython="3.13.18"\n'
        self.config.write_text(initial)
        for key, value in (
            ("MISE_LOCKFILE", "false"),
            ("MISE_VERIFY_INSTALLS", "true"),
            ("MISE_PYTHON_MIRROR_URL", "https://example.org"),
            ("MISE_LOCKED_VERIFY_PROVENANCE", "1"),
            ("MISE_BACKENDS_PYTHON", "other"),
            ("MISE_TRUSTED_CONFIG_PATHS", ""),
        ):
            original = self.c.env.copy()
            self.c.env[key] = value
            self.c.assert_refused("lock")
            self.assertFalse(self.lock.exists())
            self.c.env = original
        for args in (
            ("--minimum-release-age", "unknown"),
            ("python@3.16.0",),
            ("--bump", "--dry-run", "--check"),
            ("--platform", "linux-x64,android-arm64"),
        ):
            self.c.assert_refused("lock", *args)
            self.assertFalse(self.lock.exists())
        self.lock.symlink_to(self.config)
        self.c.assert_refused("lock")
        self.assertEqual(self.config.read_text(), initial)
        self.lock.unlink()
        self.run_lock()
        duplicate = self.project / "backup"
        os.link(self.lock, duplicate)
        self.c.assert_refused("lock", "--dry-run")
        self.c.assert_refused("lock", "--check")
        duplicate.unlink()
        before = self.snapshot()
        directory = os.open(self.project, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(directory, fcntl.LOCK_EX)
            self.c.assert_refused("lock", "python@3.14.11")
        finally:
            os.close(directory)
        self.assertEqual(before, self.snapshot())
        self.lock.chmod(0o444)
        self.c.assert_refused("lock", "python@3.14.11")
        self.assertEqual(self.config.read_text(), initial)
        self.assertEqual(before, self.snapshot())
