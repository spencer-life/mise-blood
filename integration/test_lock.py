"""Offline lockfile comparisons in trusted, disposable project roots."""

import json
import shutil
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
