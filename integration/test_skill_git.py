"""Check skill trees and lockfiles against a local repository, with no network."""

import json
import os
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path

from bench.workloads import Fixture, paired_env

ROOT = Path(__file__).resolve().parents[1]
BINARY = Path(os.getenv("MISEBLOOD_BIN", ROOT / "build/miseblood")).resolve()
REFERENCE = os.getenv("MISE_ORIGINAL_BIN")


class SkillGit(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="miseblood-skill-repository-")
        self.addCleanup(tmp.cleanup)
        root = self.root = Path(tmp.name).resolve()
        f = Fixture(root, "empty")
        self.project, self.env = f.project, paired_env(f.env)
        for key in ["DATA", "CACHE", "STATE"]:
            self.env[f"MISEBLOOD_{key}_DIR"] = str(root / ("native-" + key))
        # The Rust CLI treats even a local Git URL as online. Restrict the
        # transport to files and disable system and user Git configuration.
        self.env.update(
            MISE_SKILLS_BUILTIN="false",
            GIT_CONFIG_GLOBAL="/dev/null",
            GIT_CONFIG_NOSYSTEM="1",
            GIT_ALLOW_PROTOCOL="file",
        )
        self.config = self.project / "mise.toml"
        self.lock = self.project / "mise.lock"
        self.config.write_text("[settings]\nexperimental = true\nlockfile = true\n")
        self.repo = self.project / "library"
        self.source = "git::" + self.repo.as_uri()
        for name in ("one", "two"):
            loc = self.repo / "skills" / name
            loc.mkdir(parents=True)
            (loc / "SKILL.md").write_text(
                f"---\nname: {name}\ndescription: Sample skill.\n---\n# Topic\n"
            )
        (self.repo / "skills/two/asset.bin").write_bytes(bytes(range(256)))
        self.git("init", "--quiet", "--template=", "-b", "main")
        self.first = self.commit("first")

    def git(self, *args):
        return subprocess.check_output(
            [
                "/usr/bin/git",
                "-c",
                "user.name=fixture",
                "-c",
                "user.email=fixture@example.invalid",
                "-c",
                "core.hooksPath=/dev/null",
                *args,
            ],
            cwd=self.repo,
            text=True,
            env={
                "PATH": "/usr/bin:/bin",
                "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_CONFIG_GLOBAL": "/dev/null",
                "GIT_ALLOW_PROTOCOL": "file",
                "GIT_AUTHOR_DATE": "2024-08-20T00:00:00Z",
                "GIT_COMMITTER_DATE": "2024-08-20T00:00:00Z",
            },
        ).strip()

    def commit(self, label):
        self.git("add", "skills")
        self.git("commit", "-qm", label)
        return self.git("rev-parse", "HEAD")

    def call(self, *args, reference=False, success=True):
        env = self.env.copy()
        if reference:
            env.update(MISE_OFFLINE="false", MISE_PREFER_OFFLINE="false")
        result = subprocess.run(
            [REFERENCE if reference else BINARY, *args],
            cwd=self.project,
            env=env,
            text=True,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(
            result.returncode == 0, success, (args, result.stderr, result.stdout)
        )
        return result

    def listing(self, reference=False):
        data = self.call("skills", "ls", "--json", reference=reference)
        return {r["name"]: r for r in json.loads(data.stdout)}

    def test_all_preview_then_install_and_sync(self):
        before = {p: p.lstat().st_mtime_ns for p in self.root.rglob("*")}
        args = ["skills", "add", "--all", self.source, "--json"]
        dry = self.call(*args, "--dry-run")
        self.assertEqual(
            before, {p: p.lstat().st_mtime_ns for p in self.root.rglob("*")}
        )
        self.assertEqual(json.loads(dry.stdout), json.loads(self.call(*args).stdout))
        rows = self.listing()
        self.assertEqual(set(rows), {"one", "two"})
        self.assertEqual(rows["one"]["version"], self.first[:12])
        data = (Path(rows["two"]["path"]) / "asset.bin").read_bytes()
        self.assertEqual(data, bytes(range(256)))
        self.assertEqual(json.loads(self.call(*args).stdout), [])
        self.call("skills", "sync")
        self.call("skills", "remove", "one")
        self.call("skills", "sync", "--prune")
        self.assertFalse((self.project / ".agents/skills/one").is_symlink())
        self.assertTrue((self.project / ".agents/skills/two").is_symlink())
        self.assertIn("one", tomllib.loads(self.lock.read_text())["skills"])

    @unittest.skipUnless(REFERENCE, "paired CLI required")
    def test_rust_and_blood_accept_each_others_locks(self):
        self.call(
            "skills", "add", self.source, "skills/one", "--ref", "main", reference=True
        )
        before = self.lock.read_bytes()
        self.call("install", "--locked")
        self.assertEqual(self.lock.read_bytes(), before)
        self.assertEqual(self.listing()["one"]["version"], self.first[:12])
        self.call("skills", "add", self.source, "skills/two", "--ref", "main")
        before = self.lock.read_bytes()
        self.call("install", "--locked", reference=True)
        self.assertEqual(self.lock.read_bytes(), before)
        left, right = self.listing(), self.listing(reference=True)
        self.assertEqual(set(left), {"one", "two"})
        self.assertEqual(set(left), set(right))
        for name in left:
            for key in ("name", "tool", "version"):
                self.assertEqual(left[name][key], right[name][key])
            self.assertNotEqual(left[name]["path"], right[name]["path"])

    def test_missing_skill_and_offline_reuse_with_automatic_links(self):
        with self.config.open("a") as f:
            f.write(f'skills.auto_sync = true\n[skills.one]\nsource="{self.source}"\n')
        report = json.loads(self.call("install", "--dry-run", "-J").stdout)
        self.assertEqual(report["missing_skills"], ["one"])
        self.assertEqual(
            self.call("install", "--dry-run-code", success=False).returncode, 1
        )
        self.assertFalse(self.lock.exists())
        self.call("install", "--locked", success=False)
        self.call("install")
        link = self.project / ".agents/skills/one"
        self.assertTrue(link.is_symlink())
        self.repo.rename(self.root / "not-available")
        self.call("--offline", "install", "--locked")
        self.call("install", "--dry-run-code")
        (link / "SKILL.md").write_text("edited")
        for args in [("install", "--locked"), ("skills", "ls"), ("skills", "sync")]:
            self.call(*args, success=False)
        self.assertEqual((link / "SKILL.md").read_text(), "edited")

    def test_failed_collection_keeps_every_document_and_file(self):
        before = self.config.read_bytes()
        (self.repo / "skills/two/link").symlink_to("SKILL.md")
        self.commit("symbolic link")
        for args in (
            ("skills/one", "skills/two"),
            ("skills/one", "missing"),
            ("skills/one", "../escape"),
            ("skills/one", "--name", "../escape"),
            ("--ref", "-bad"),
        ):
            self.call("skills", "add", self.source, *args, success=False)
            self.assertEqual(self.config.read_bytes(), before)
            self.assertFalse(self.lock.exists())
            self.assertFalse(Path(self.env["MISEBLOOD_DATA_DIR"]).exists())

    def test_upgrade_is_explicit_and_pinned_reinstall_rejects_mismatch(self):
        self.call("skills", "add", self.source + "//skills/one?ref=main")
        before = self.lock.read_text()
        (self.repo / "skills/one/SKILL.md").write_text("# Changed\n")
        new = self.commit("second")
        self.call("install", "--locked")
        self.assertEqual(self.listing()["one"]["version"], self.first[:12])
        dry = self.call("skills", "upgrade", "--dry-run", "--json")
        self.assertEqual(json.loads(dry.stdout)[0]["commit"], new)
        self.assertEqual(self.lock.read_text(), before)
        self.call("skills", "upgrade", "one")
        self.assertEqual(self.listing()["one"]["version"], new[:12])
        doc = tomllib.loads(before)["skills"]["one"][0]
        self.lock.write_text(before.replace(doc["checksum"], "blake3:" + "0" * 64))
        self.call("install", "--locked", success=False)
        self.assertIn("0" * 64, self.lock.read_text())

    def test_without_lockfile_the_private_index_keeps_an_offline_selection(self):
        self.config.write_text("[settings]\nexperimental = true\n")
        self.call("skills", "add", self.source, "skills/one", "--name", "custom")
        self.assertFalse(self.lock.exists())
        self.repo.rename(self.root / "not-available")
        self.assertEqual(self.listing()["custom"]["version"], self.first[:12])
        self.call("install")
        self.call("install", "--locked", success=False)
