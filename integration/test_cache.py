"""Exercise cache maintenance in private, disposable stores."""

import json
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from bench.workloads import Fixture, paired_env

ROOT = Path(__file__).resolve().parents[1]
BINARY = Path(os.getenv("MISEBLOOD_BIN", ROOT / "build/miseblood")).resolve()
ORIGINAL = Path(os.getenv("MISE_ORIGINAL_BIN", "/nonexistent")).resolve()


class CacheMaintenance(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="mb-cache-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        f = Fixture(self.root, "empty")
        self.project, self.env = f.project, paired_env(f.env)
        for key in ("DATA", "STATE", "CACHE"):
            self.env[f"MISEBLOOD_{key}_DIR"] = str(self.root / f"native-{key.lower()}")
        self.cache = Path(self.env["MISEBLOOD_CACHE_DIR"])
        self.upstream = Path(self.env["MISE_CACHE_DIR"])

    def cmd(self, *args, status=0, binary=BINARY):
        proc = subprocess.run(
            [binary, "cache", *args],
            env=self.env,
            cwd=self.project,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(proc.returncode, status, (args, proc.stdout, proc.stderr))
        return proc.stdout

    def file(self, name, days, *, root=None):
        item = (root or self.cache) / name
        item.parent.mkdir(parents=True, exist_ok=True)
        item.write_bytes(b"entry")
        os.utime(item, (time.time() - days * 86400, time.time()))
        return item

    def test_path_has_no_project_dependency_or_side_effects(self):
        (self.project / "mise.toml").write_text("invalid [")
        for args in ((), ("path",), ("dir",)):
            self.assertEqual(self.cmd(*args).strip(), str(self.cache))
        self.assertEqual(json.loads(self.cmd("path", "-J")), {"path": str(self.cache)})
        self.assertFalse(self.cache.exists())

    def test_prune_uses_access_time_and_respects_tool_boundaries(self):
        old = self.file("node/info/old", 32)
        fresh = self.file("node/fresh", 2)
        keep = self.file("python/index", 90)
        before = json.loads(self.cmd("p", "node", "--dry-run", "-J"))
        self.assertEqual(before["paths"], ["node/info/old"])
        self.assertEqual(before["bytes"], 5)
        self.assertTrue(old.exists())
        actual = json.loads(self.cmd("prune", "node", "--json"))
        self.assertEqual(actual["paths"], before["paths"])
        self.assertFalse(old.exists())
        self.assertTrue(fresh.exists() and keep.exists())

    def test_never_follows_links_or_deletes_locks_or_pending_installs(self):
        keep = [
            self.file("go/2.0/incomplete", 40),
            self.file("go/2.0/held", 40),
            self.file("node/1.0/postinstall-token", 40),
            self.file("node/active.lock", 40),
            self.file("locks/busy", 40),
            self.file("miseblood-artifacts-v1/preserved", 40),
            self.file("linked", 40),
            self.file("upstream", 40, root=self.upstream),
        ]
        self.file("fresh", 0)
        (self.cache / "alias").symlink_to(self.upstream)
        (self.cache / "hard").hardlink_to(keep[-2])
        self.assertEqual(json.loads(self.cmd("c", "-J"))["paths"], ["fresh"])
        for path in keep:
            self.assertEqual(path.read_bytes(), b"entry")

    def test_shared_or_aliased_roots_are_rejected(self):
        marker = self.file("upstream", 60, root=self.upstream)
        other = self.root / "other-cache"
        other.symlink_to(self.upstream)
        for path in (other, self.upstream, self.root, self.project):
            self.env["MISEBLOOD_CACHE_DIR"] = str(path)
            self.cmd("clear", status=1)
            self.assertTrue(marker.exists())

    def test_disabled_policy_and_aging_without_deletion(self):
        old = self.file("npm-sample-tool/meta", 4)
        (self.project / "mise.toml").write_text('[settings]\ncache_prune_age = "2d"\n')
        self.env["MISE_CACHE_PRUNE_AGE"] = "0s"
        self.cmd("prune")
        self.assertTrue(old.exists())
        self.cmd("clean", "npm:@sample/tool", "--outdate")
        self.assertEqual(old.stat().st_atime_ns, 0)
        self.env.pop("MISE_CACHE_PRUNE_AGE")
        self.cmd("prune")
        self.assertFalse(old.exists())

    def test_bad_target_or_age_is_atomic(self):
        old = self.file("node/info", 32)
        for args in (("clear", "node", "../bad"), ("prune", "--outdate"), ("bad",)):
            self.cmd(*args, status=1)
        self.env["MISE_CACHE_PRUNE_AGE"] = "later"
        self.cmd("prune", status=1)
        self.assertTrue(old.exists())

    @unittest.skipUnless(ORIGINAL.is_file(), "paired CLI unavailable")
    def test_paired_prune_and_clear(self):
        for root in (self.cache, self.upstream):
            self.file("node/fresh", 1, root=root)
            self.file("node/old", 42, root=root)
            self.file("python/stale", 42, root=root)
        for args in (
            ("prune", "node", "--dry-run"),
            ("p", "node"),
            ("clear", "python"),
        ):
            self.cmd(*args, binary=ORIGINAL)
            self.cmd(*args)
            for key in ("node/fresh", "node/old", "python/stale"):
                self.assertEqual(
                    (self.cache / key).exists(), (self.upstream / key).exists(), key
                )
