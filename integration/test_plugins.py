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
        self.addCleanup(os.umask, os.umask(0o022))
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
            ("plugins", "--all", "--urls"),
            ("p", "ls", "-u"),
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

    def git(self, *args):
        result = subprocess.run(
            [
                "/usr/bin/git",
                "-c",
                "user.name=Fixture",
                "-c",
                "user.email=fixture@example.invalid",
                "-c",
                "commit.gpgsign=false",
                "-c",
                "core.hooksPath=/dev/null",
                *args,
            ],
            cwd=self.source,
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
            env={
                "HOME": self.env["HOME"],
                "PATH": "/usr/bin:/bin",
                "GIT_CONFIG_GLOBAL": "/dev/null",
                "GIT_CONFIG_NOSYSTEM": "1",
            },
        )
        return result.stdout.strip()

    def git_revision(self, label):
        (self.source / "edition").write_text(label)
        self.git("add", ".")
        self.git("commit", "--quiet", "-m", label)
        return self.git("rev-parse", "HEAD")

    def git_source(self):
        self.inert_plugin()
        self.git("init", "--quiet", "-b", "main")
        sha = self.git_revision("first")
        self.git("tag", "v1.0.0")
        return self.source.as_uri(), sha

    def test_git_install_list_and_pinned_update_match_mise(self):
        repo, sha = self.git_source()
        for args in [
            ("plugins", "install", repo),
            ("plugins", "ls", "-u"),
            ("plugins", "install", "pinned", f"{repo}#v1.0.0"),
            ("plugins", "ls", "--refs"),
            ("p", "ls", "-o"),
        ]:
            with self.subTest(args=args):
                self.assertEqual(
                    self.call(*args).stdout, self.call(*args, binary=UPSTREAM).stdout
                )
        old = (self.store / "moonbeam").resolve()
        pinned = (self.store / "pinned").resolve()
        next_sha = self.git_revision("second")
        self.assertNotEqual(sha, next_sha)
        outdated = self.call("plugins", "ls", "--outdated").stdout
        self.assertEqual(
            outdated, self.call("plugins", "ls", "--outdated", binary=UPSTREAM).stdout
        )
        self.assertIn(f"{sha[:7]} {next_sha[:7]}", outdated)
        self.call("plugins", "update")
        self.assertEqual((old / "edition").read_text(), "first")
        active = (self.store / "moonbeam").resolve()
        self.assertEqual((active / "edition").read_text(), "second")
        self.assertEqual((active.parent / "previous").resolve(), old)
        self.assertEqual((self.store / "pinned").resolve(), pinned)
        self.assertEqual(self.call("plugins", "ls", "-o").stdout, "")
        self.call("p", "up", "pinned#main")
        self.assertEqual((self.store / "pinned/edition").read_text(), "second")
        self.call("p", "upgrade", f"moonbeam#{sha}")
        self.assertEqual((self.store / "moonbeam/edition").read_text(), "first")
        self.call("p", "rm", "-a")
        self.assertEqual(self.call("plugins").stdout, "")
        self.assertEqual((self.source / "edition").read_text(), "second")
        self.assertEqual((active / "edition").read_text(), "second")

    def test_configured_plugins_are_reviewed_and_installed_explicitly(self):
        repo, sha = self.git_source()
        self.config.write_text(
            f'[plugins]\nmoonbeam="{repo}#{sha}"\n"asdf:extra"="{repo}"\n'
            '[tools]\nmoonbeam="1.0.0"\n'
        )
        self.call("plugins", "i", "-a", MISEBLOOD_TRUSTED_CONFIG_PATHS="", code=1)
        self.assertFalse(self.data.exists())
        self.call("plugins", "i", "--all")
        self.assertEqual(self.call("plugins").stdout, "moonbeam\n")
        self.call("plugins", "a", "asdf:extra")
        self.assertEqual(self.call("p").stdout, "extra\nmoonbeam\n")
        old = (self.store / "extra").resolve()
        self.git_revision("second")
        self.call("p", "add", "extra")
        self.assertEqual((self.store / "extra").resolve(), old)
        self.call("plugins", "install", "--force", "extra")
        self.assertEqual((self.store / "extra/edition").read_text(), "second")
        self.assertEqual((old / "edition").read_text(), "first")

    def test_git_filters_network_and_config_without_leaking_inputs(self):
        repo, _ = self.git_source()
        for args in [
            ("install", "demo", "https://github.com/example/plugin.git"),
            ("install", "unknown"),
            ("install", "demo", "https://private@github.com/org/repo"),
            ("install", "demo", "file://example.invalid/private"),
            ("install", "demo", f"{repo}#--upload-pack=private"),
            ("install", "demo", "ext::private"),
            ("install", "demo", "./not-a-url"),
            ("update", "unknown"),
        ]:
            with self.subTest(args=args):
                result = self.call("p", *args, code=1)
                self.assertNotIn("private", result.stdout + result.stderr)
        self.assertFalse(self.data.exists())
        self.call("plugins", "install", repo, code=1, MISEBLOOD_TRUSTED_CONFIG_PATHS="")
        self.assertFalse(self.data.exists())
        hooks = self.project / "sample-hooks"
        script(hooks / "post-checkout", f"#!/bin/sh\ntouch '{self.marker}'\n")
        trap = self.project / "trap-bin"
        script(trap / "git", f"#!/bin/sh\ntouch '{self.marker}'\n")
        self.call(
            "p",
            "install",
            repo,
            GIT_CONFIG_COUNT="1",
            GIT_CONFIG_KEY_0="core.hooksPath",
            GIT_CONFIG_VALUE_0=str(hooks),
            PATH=f"{trap}:/usr/bin:/bin",
        )
        active = self.store / "moonbeam"
        self.assertTrue((active / "edition").is_file())

    def test_failed_update_preserves_the_existing_checkout(self):
        repo, _ = self.git_source()
        self.call("p", "i", repo)
        old = (self.store / "moonbeam").resolve()
        self.call("p", "update", "moonbeam#bad-ref", code=1)
        self.call("p", "update", "moonbeam#--option", code=1)
        self.call("p", "update", "moonbeam", code=1, MISEBLOOD_TRUSTED_CONFIG_PATHS="")
        self.call("p", "ln", "local", str(self.source))
        self.call("p", "update", "local")
        self.assertEqual((self.store / "local").resolve(), self.source)
        (self.source / "foreign").symlink_to(self.project)
        self.git_revision("with-link")
        self.call("p", "update", "moonbeam", code=1)
        self.assertEqual((self.store / "moonbeam").resolve(), old)
        self.assertEqual((old / "edition").read_text(), "first")
        self.assertEqual(len(list(old.parent.parent.iterdir())), 2)
