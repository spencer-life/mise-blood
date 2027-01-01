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

    def inert_plugin(self, source=None):
        target = (source or self.source) / "bin" / "install"
        script(target.with_name("list-all"), "#!/bin/sh\necho 1.0.0\n")
        script(target, f"#!/bin/sh\ntouch '{self.marker}'\nexit 99\n")
        return target

    def test_link_inference_force_and_removal_keep_tool_and_sources(self):
        first = self.inert_plugin()
        second = self.inert_plugin(self.project / "moonbeam development")
        for binary in (UPSTREAM, BINARY):
            with self.subTest(binary=binary):
                self.call("p", "ln", "./asdf-moonbeam", binary=binary)
                self.assertEqual(
                    self.call("plugins", binary=binary).stdout, "moonbeam\n"
                )
                self.call("plugins", "link", str(self.source), code=1, binary=binary)
                self.call("plugin", "rm", "moonbeam", binary=binary)
                self.assertEqual(self.call("plugins", binary=binary).stdout, "")
                self.assertTrue(first.is_file())
        self.call("plugins", "link", "moonbeam", str(self.source))
        active = self.store / "moonbeam"
        previous = active.readlink()
        self.assertTrue(active.is_symlink())
        self.assertEqual(active.resolve(), self.source)
        self.call("plugins", "link", "--force", "moonbeam", "./moonbeam development")
        new = active.readlink().parent
        self.assertEqual(active.resolve(), second.parent.parent)
        self.assertEqual((new / "previous").readlink(), previous)
        program = self.data / "installs/moonbeam/1.0.0/bin/mb"
        script(program, "#!/bin/sh\ntrue\n")
        removal = self.call("plugins", "remove", "moonbeam")
        self.assertIn(str(new), removal.stderr)
        self.assertFalse(active.is_symlink())
        self.assertEqual((new / "retired").resolve(), second.parent.parent)
        for path in (program, first, second):
            self.assertTrue(path.is_file())
        self.call("p", "uninstall", "moonbeam")

    def test_links_require_authority_and_no_unsafe_overrides(self):
        install = self.inert_plugin()
        for name in ("../unsafe", "nested/path", "..", "asdf:custom", "node", "nodejs"):
            self.call("plugins", "link", name, str(self.source), code=1)
        for override in [
            {"MISEBLOOD_TRUSTED_CONFIG_PATHS": ""},
            {"MISEBLOOD_USE_MISE_DIRS": "1"},
            {"MISEBLOOD_DATA_DIR": self.env["MISE_DATA_DIR"]},
            {"MISEBLOOD_PLUGINS_DIR": str(self.root / "elsewhere")},
            {"MISEBLOOD_DATA_DIR": str(self.source)},
            {"MISE_SANDBOX": "1"},
        ]:
            self.call("plugins", "ln", str(self.source), code=1, **override)
        for flags in (("--no-config",), ("--global",), ("--local",)):
            self.call(*flags, "p", "ln", str(self.source), code=1)
        install.chmod(0o777)
        self.call("p", "ln", str(self.source), code=1)
        install.rename(install.with_name("real"))
        install.symlink_to("real")
        self.call("p", "ln", str(self.source), code=1)
        self.assertFalse(self.data.exists())

    def test_unmanaged_entries_are_never_overwritten(self):
        self.inert_plugin()
        self.store.mkdir(mode=0o700, parents=True)
        occupied = self.store / "moonbeam"
        occupied.symlink_to(self.source)
        self.call("p", "ln", "-f", str(self.source), code=1)
        self.call("p", "rm", "moonbeam", code=1)
        self.assertEqual(occupied.readlink(), self.source)
        self.call("p", "ln", "other", str(self.source))
        self.call("p", "rm", "other", "moonbeam", code=1)
        self.call("p", "rm", "--all", code=1)
        self.call("p", "rm", "other", "--purge", code=2)
        self.assertTrue((self.store / "other").is_symlink())
        occupied.unlink()
        occupied.mkdir()
        self.call("p", "ln", "-f", str(self.source), code=1)
        self.assertTrue(occupied.is_dir())
        occupied.rmdir()
        self.call("p", "rm", "-a")
        self.assertEqual(self.call("p").stdout, "")

    def test_move_rejects_redirected_store_and_receipt(self):
        self.inert_plugin()
        target = self.root / "untouched"
        target.mkdir(mode=0o700)
        self.data.symlink_to(target)
        self.call("p", "ln", str(self.source), code=1)
        self.assertFalse(any(target.iterdir()))
        self.data.unlink()
        self.data.mkdir(mode=0o700)
        self.store.symlink_to(target)
        self.call("p", "ln", str(self.source), code=1)
        self.assertFalse(any(target.iterdir()))
        self.store.unlink()
        self.call("p", "ln", str(self.source))
        active = self.store / "moonbeam"
        record = active.readlink().parent / "record.json"
        record.rename(record.with_name("copy.json"))
        record.symlink_to("copy.json")
        self.call("p", "rm", "moonbeam", code=1)
        self.call("p", "ln", "-f", str(self.source), code=1)
        self.assertEqual(active.resolve(), self.source)

    def test_broken_plugin_can_be_retired_without_reading_source(self):
        self.inert_plugin()
        self.call("p", "ln", str(self.source))
        self.source.rename(self.source.with_name("moved"))
        self.call("p", "rm", "moonbeam")
        self.assertFalse((self.store / "moonbeam").is_symlink())
