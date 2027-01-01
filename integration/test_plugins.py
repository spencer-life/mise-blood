"""Native plugin lifecycle under a disposable root, without an upstream fallback."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from bench.workloads import Fixture, paired_env, script

ROOT = Path(__file__).resolve().parents[1]
BINARY = Path(os.getenv("MISEBLOOD_BIN", ROOT / "build/miseblood")).resolve()
UPSTREAM = Path(os.environ.get("MISE_ORIGINAL_BIN") or shutil.which("mise")).resolve()


class Plugins(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="miseblood-plugins-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        fixture = Fixture(self.root, "empty")
        self.project = fixture.project
        self.data = self.root / "plugin store"
        self.store = self.data / "plugins"
        self.source = self.project / "asdf-moonbeam"
        self.config = self.project / "mise.toml"
        self.marker = self.root / "marker"
        trap = self.root / "unused-fallback"
        script(trap, f"#!/bin/sh\ntouch '{self.marker}'\nexit 45\n")
        self.env = paired_env(fixture.env) | {
            "MISEBLOOD_DATA_DIR": str(self.data),
            "MISEBLOOD_CACHE_DIR": str(self.root / "native-cache"),
            "MISEBLOOD_STATE_DIR": str(self.root / "native-state"),
            "MISEBLOOD_FALLBACK": str(trap),
        }

    def call(self, *args, code=0, binary=BINARY, **env):
        result = subprocess.run(
            [binary, *args],
            cwd=self.project,
            env=self.env | env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertFalse(self.marker.exists())
        self.assertEqual(result.returncode, code, (binary, args, result.stderr))
        return result

    def test_plugin_registry_is_offline_and_matches_the_pinned_release(self):
        for args in [
            ("plugins",),
            ("p", "-c"),
            ("plugin", "ls", "--core", "--user"),
            ("plugin-list",),
            ("plugins", "--all"),
            ("p", "ls-remote"),
            ("plugins", "list-remote", "--urls"),
            ("plugin", "list-all", "--only-names"),
        ]:
            with self.subTest(args=args):
                self.assertEqual(
                    self.call(*args).stdout,
                    self.call(*args, binary=UPSTREAM).stdout,
                )
        self.assertFalse(self.data.exists())

    def test_listing_is_sorted_and_never_inspects_plugin_code(self):
        for name in ("zzz", "op", "moonbeam", ".private", "bad\nname"):
            script(
                self.store / name / "bin" / "list-all",
                f"#!/bin/sh\ntouch '{self.marker}'\n",
            )
        (self.store / "README").write_text("ignored")
        self.assertEqual(self.call("p", "list").stdout, "moonbeam\nop\nzzz\n")
        rows = self.call("plugins", "ls-remote", "-u").stdout.splitlines()
        self.assertEqual(len(rows), 119)
        self.assertEqual(
            [row.split() for row in rows if "*" in row],
            [["op", "*vfox:jdx/vfox-1password"]],
        )
        plain = self.call("plugins", "ls-remote", "--only-names").stdout
        self.assertNotIn("*", plain)
        self.assertEqual(len(plain.splitlines()), 119)

    def test_overrides_do_not_turn_into_plugin_commands_or_urls(self):
        self.assertEqual(
            self.call("p", "ls-remote", MISE_DISABLE_DEFAULT_REGISTRY="1").stdout, ""
        )
        self.assertIn(
            "asdf:example/new",
            self.call(
                "p", "ls-remote", "-u", MISE_BACKENDS_NODE="asdf:example/new"
            ).stdout,
        )
        bad = "asdf:https://private.invalid/path"
        rejected = self.call("p", "ls-remote", MISE_BACKENDS_NODE=bad, code=1)
        self.assertNotIn(bad, rejected.stdout + rejected.stderr)
        for args in [("ls", "--core", "--all"), ("list", "extra"), ("ls-remote", "-c")]:
            self.call("plugins", *args, code=2)
