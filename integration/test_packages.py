"""Inspect native package declarations without invoking a package manager."""

import json
import unittest
from pathlib import Path

from integration import test_tools

CONFIG = """[packages]
zlib = "*"
"conda:OpenSSL" = ">=3,<4"
[tasks.test]
run = "touch ran"
alias = "check"
[tasks.test.packages]
ZLIB = ">=1"
sqlite = "3"
"""


def conda_lock(scope="project", roots='zlib="*"', platform="linux-x64"):
    section = f'native-packages.{platform}."{scope}"'
    text = f"""lockfile_version=7
[{section}]
roots={{{roots}}}
[{section}.group]
provider="conda"
channel="fixture"
[{section}.group.lock]
platform="linux-64"
virtual_packages=[]
"""
    for name in ("zlib", "libz"):
        text += f"""[[{section}.group.lock.packages]]
name="{name}"
version="1.3.2"
build="h123_0"
subdir="linux-64"
filename="{name}-1.3.2-h123_0.conda"
sha256="{"f" * 64}"
dependencies_sha256="{"d" * 64}"
"""
    return text


class PackageCompatibility(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_tools.ToolCompatibility.setUpClass()

    def setUp(self):
        c = self.c = test_tools.ToolCompatibility()
        c.setUp()
        self.addCleanup(c.doCleanups)
        self.project = c.project
        self.config = c.config
        self.config.write_text(CONFIG)
        self.lock = self.project / "mise.lock"
        c.env["MISE_EXPERIMENTAL"] = "1"

    def snapshot(self):
        return {p: p.lstat().st_mtime_ns for p in self.project.rglob("*")}

    def rows(self, *args):
        before = self.snapshot()
        result = self.c.invoke(self.c.blood, "packages", *args, "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(before, self.snapshot())
        return json.loads(result.stdout)

    def test_project_task_and_alias_overlays(self):
        before = self.snapshot()
        for args in (
            ("packages",),
            ("pkg", "list"),
            ("packages", "ls", "--task", "test"),
            ("pkg", "ls", "--task=check"),
            ("pkg", "why", "conda:zlib", "--task", "test"),
            ("pkg", "why", "openssl"),
        ):
            self.c.compare(*args)
        rows = self.rows("ls", "--task", "check")
        self.assertEqual(
            [row["name"] for row in rows], ["ZLIB", "conda:OpenSSL", "sqlite"]
        )
        self.assertEqual(rows[0]["source"], "[tasks.test.packages]")
        self.assertEqual(rows[1]["source"], "[packages]")
        self.assertIsNone(rows[0]["selected"])
        self.assertEqual(before, self.snapshot())

    def test_global_fallback_and_local_overlay(self):
        directory = Path(self.c.env["MISE_CONFIG_DIR"])
        self.c.env["MISE_TRUSTED_CONFIG_PATHS"] += ":" + str(directory)
        (directory / "config.toml").write_text('[packages]\nsqlite="3"\n')
        self.config.write_text("")
        self.assertIn("sqlite", self.c.compare("pkg", "ls"))
        self.config.write_text('[packages]\nzlib="*"\n')
        self.assertNotIn("sqlite", self.c.compare("packages", "list"))
        (self.project / "mise.local.toml").write_text('[packages]\nzlib=">=1"\n')
        (self.project / "mise.local.lock").write_text(conda_lock(roots='zlib=">=1"'))
        self.assertIn("mise.local.lock", self.c.compare("pkg", "why", "zlib"))

    def test_conda_direct_transitive_stale_and_foreign_records(self):
        self.config.write_text('[packages]\nzlib="*"\n')
        self.lock.write_text(conda_lock())
        self.c.compare("pkg", "ls")
        self.c.compare("pkg", "why", "ZLIB")
        self.c.compare("pkg", "why", "libz")
        (row,) = self.rows("why", "libz")
        self.assertTrue(row["transitive"])
        self.assertEqual(row["selected"], "conda:libz@1.3.2 (h123_0)")
        self.assertEqual(row["lockfile"], str(self.lock))
        for content in (
            conda_lock(platform="macos-arm64"),
            conda_lock(roots='zlib=">=2"'),
        ):
            self.lock.write_text(content)
            self.assertIn("unlocked", self.c.compare("pkg", "why", "zlib"))
            self.c.assert_refused("pkg", "why", "libz")

    def test_task_groups_require_identical_inputs(self):
        self.config.write_text(
            '[tasks.prepare]\nrun="touch ran"\npackages={zlib="*"}\n'
        )
        self.lock.write_text(conda_lock("task:prepare"))
        self.c.compare("pkg", "ls", "--task", "prepare")
        self.c.compare("pkg", "why", "--task", "prepare", "libz")
        self.assertEqual(self.rows("ls"), [])
        self.c.assert_refused("pkg", "why", "libz")
        self.assertFalse((self.project / "ran").exists())

    def test_nix_attributes_are_case_sensitive(self):
        self.config.write_text('[packages]\n"nix:libExample"="*"\n')
        self.lock.write_text("""lockfile_version=8
[native-packages.linux-x64.project]
roots={"nix:libExample"="*"}
[native-packages.linux-x64.project.group]
provider="nix"
[[native-packages.linux-x64.project.group.outputs]]
source_nar_hash="sha256:sample"
system="x86_64-linux"
attr="libExample"
output="out"
version="2.1"
drv_path="/nix/store/fixture.drv"
store_path="/nix/store/fixture"
""")
        self.c.compare("pkg", "why", "nix:libExample")
        self.c.assert_refused("pkg", "why", "nix:libexample")
        self.c.assert_refused("pkg", "why", "libExample")

    def test_experimental_trust_invalid_input_and_no_edits(self):
        del self.c.env["MISE_EXPERIMENTAL"]
        self.c.assert_refused("packages", "ls")
        self.config.write_text("[settings]\nexperimental=true\n" + CONFIG)
        self.c.compare("packages", "ls")
        before = self.snapshot()
        for args in (
            ("add", "zlib"),
            ("rm", "zlib"),
            ("upgrade",),
            ("why",),
            ("ls", "--task", "*"),
            ("ls", "--task", "missing"),
        ):
            self.c.assert_refused("pkg", *args)
        self.assertEqual(self.snapshot(), before)
        self.c.env["MISE_EXPERIMENTAL"] = "1"
        self.config.write_text('[packages]\nzlib="*"\n"conda:ZLIB"="2"\n')
        self.c.assert_refused("pkg", "ls")
        self.config.write_text('[packages]\nzlib="*"\n')
        self.lock.write_text(conda_lock().replace("f" * 64, "bad"))
        self.c.assert_refused("pkg", "ls")
        self.lock.unlink()
        self.lock.symlink_to(self.config)
        self.c.assert_refused("pkg", "ls")
        self.lock.unlink()
        self.c.env["MISE_TRUSTED_CONFIG_PATHS"] = ""
        self.c.assert_refused("pkg", "ls")
