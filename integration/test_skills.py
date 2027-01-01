"""Agent skill discovery and link ownership in isolated projects and homes."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from bench.workloads import Fixture, paired_env
from scripts import bundle_skill

ROOT = Path(__file__).resolve().parents[1]
BINARY = Path(os.getenv("MISEBLOOD_BIN", ROOT / "build/miseblood")).resolve()


class Skills(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="miseblood-skills-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        fixture = Fixture(self.root, "empty")
        self.env, self.project = paired_env(fixture.env), fixture.project
        self.home = Path(self.env["HOME"])
        self.assertTrue(self.home.is_relative_to(self.root))
        for key in ("DATA", "CACHE", "STATE"):
            self.env[f"MISEBLOOD_{key}_DIR"] = str(self.root / f"native-{key.lower()}")
        self.data = Path(self.env["MISEBLOOD_DATA_DIR"])
        self.config = self.project / "mise.toml"
        self.links = self.project / ".agents/skills"
        self.env["MISE_SKILLS_BUILTIN"] = "false"
        self.local = self.make(self.project / "local")
        self.other = self.make(self.project / "other")
        self.lib = self.make(self.project / "node_modules/@demo/lib/skills/demo")
        self.define(
            'one = {source = "path:local"}\ndemo = {source = "node_modules:@demo/lib"}'
        )

    def make(self, path):
        path.mkdir(parents=True)
        (path / "SKILL.md").write_text("---\nname: demo\ndescription: Sample\n---\n")
        return path

    def define(self, body):
        self.config.write_text(f"[settings]\nexperimental = true\n[skills]\n{body}\n")

    def call(self, *args, success=True, alias="skills"):
        result = subprocess.run(
            [BINARY, alias, *args],
            cwd=self.project,
            env=self.env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
        if success:
            self.assertEqual(result.returncode, 0, (args, result.stderr))
        else:
            self.assertGreater(result.returncode, 0, (args, result.stdout))
        return result

    def rows(self, *args):
        return json.loads(self.call(*args, "--json").stdout)

    def test_packslip_and_local_sources(self):
        slot = self.data / "installs/node/20.0.0"
        bundled = self.make(slot / ".mise-packslip/repo/skills/build")
        statement = slot / ".mise-packslip.json"
        doc = {
            "predicateType": "https://packslip.dev/release/v1",
            "predicate": {
                "version": "v20.0.0",
                "resources": [
                    {"kind": "skill", "name": "build", "repo": "skills/build"}
                ],
            },
        }
        statement.write_text(json.dumps(doc))
        with self.config.open("a") as f:
            f.write('[tools]\nnode = "20.0.0"\n')
        rows = self.rows("ls")
        self.assertEqual(
            {r["name"]: Path(r["path"]) for r in rows},
            {"one": self.local, "demo": self.lib, "build": bundled},
        )
        self.assertEqual(
            json.loads(self.call("list", "-J", alias="skill").stdout), rows
        )
        doc["predicate"]["version"] = "0.1.0"
        statement.write_text(json.dumps(doc))
        self.call("sync", success=False)
        self.assertFalse(self.links.exists())

    def test_builtin_matches_reviewed_source_and_global_scope(self):
        self.assertEqual(bundle_skill.TARGET.read_text(), bundle_skill.contents())
        self.env.pop("MISE_SKILLS_BUILTIN")
        before = {p: p.lstat().st_mtime_ns for p in self.root.rglob("*")}
        plan = self.rows("sync", "--global", "--dry-run")
        self.assertEqual(
            before, {p: p.lstat().st_mtime_ns for p in self.root.rglob("*")}
        )
        self.assertEqual([x["name"] for x in plan], ["miseblood"])
        self.assertEqual(self.rows("sync", "--global"), plan)
        self.assertFalse(self.links.exists())
        link = self.home / ".agents/skills/miseblood"
        self.assertTrue(link.is_symlink())
        self.assertTrue(link.resolve().is_relative_to(self.data))
        for name in ("SKILL.md", "agents/openai.yaml"):
            self.assertEqual(
                (link / name).read_bytes(), (bundle_skill.SOURCE / name).read_bytes()
            )
        self.assertEqual(self.rows("sync", "--global"), [])
        self.assertIn("miseblood", {r["name"] for r in self.rows("ls")})
        (link / "SKILL.md").write_text("local edits")
        self.call("ls", success=False)
        self.assertEqual((link / "SKILL.md").read_text(), "local edits")

    def test_preview_repeat_update_and_prune(self):
        plan = self.rows("sync", "--dry-run")
        self.assertFalse(self.links.exists())
        self.assertEqual([r["action"] for r in plan], ["link", "link"])
        self.assertEqual(plan, self.rows("sync"))
        times = {p: p.lstat().st_mtime_ns for p in self.links.iterdir()}
        self.assertEqual([], self.rows("sync"))
        self.assertEqual(
            times, {p: p.lstat().st_mtime_ns for p in self.links.iterdir()}
        )
        self.assertEqual((self.links / "one").resolve(), self.local)
        self.assertEqual((self.links / "demo").resolve(), self.lib)
        self.define('one = {source = "path:other"}')
        self.assertEqual(["update"], [r["action"] for r in self.rows("sync")])
        self.assertEqual((self.links / "one").resolve(), self.other)
        self.assertTrue((self.links / "demo").is_symlink())
        self.define('one = {source = "path:missing"}')
        self.call("sync", "--prune", success=False)
        self.assertTrue((self.links / "demo").is_symlink())
        self.define("")
        self.assertEqual(
            ["remove", "remove"], [r["action"] for r in self.rows("sync", "--prune")]
        )
        self.assertFalse((self.links / "demo").is_symlink())
        self.assertTrue((self.lib / "SKILL.md").exists())

    def test_existing_files_links_and_link_replacement(self):
        self.links.mkdir(parents=True)
        one = self.links / "one"
        one.write_text("keep")
        self.call("sync", success=False)
        self.assertFalse((self.links / "demo").is_symlink())
        self.assertEqual(one.read_text(), "keep")
        one.unlink()
        one.symlink_to(self.other)
        self.call("sync", success=False)
        one.unlink()
        one.symlink_to(self.local)
        self.call("sync")
        self.define("")
        self.call("sync", "--prune")
        self.assertEqual(one.resolve(), self.local)
        self.define('demo = {source = "path:local"}')
        self.call("sync")
        changed = self.links / "demo"
        changed.unlink()
        changed.symlink_to(self.other)
        self.define("")
        self.call("sync", "--prune", success=False)
        self.assertEqual(changed.resolve(), self.other)

    def test_directory_boundaries_and_trust(self):
        elsewhere = self.root / "outside"
        elsewhere.mkdir()
        (self.project / "through").symlink_to(elsewhere)
        for directory in (
            "../outside",
            str(elsewhere),
            ".git/skills",
            "through",
            "local",
        ):
            self.call("sync", "--dir", directory, success=False)
        self.assertEqual(list(elsewhere.iterdir()), [])
        self.call("sync", "--dir", "custom")
        self.assertTrue((self.project / "custom/one").is_symlink())
        self.assertFalse(self.links.exists())
        self.env["MISEBLOOD_TRUSTED_CONFIG_PATHS"] = ""
        self.call("sync", success=False)
        self.assertFalse(self.links.exists())

    def test_guidance_and_alias_are_idempotent_and_opt_in(self):
        guide = self.project / "AGENTS.md"
        alt = self.project / "CLAUDE.md"
        alt.write_text("# Project")
        alt.chmod(0o640)
        guide.symlink_to(alt.name)
        plan = self.rows("sync", "--agents-md", "--dry-run")
        self.assertFalse(self.links.exists())
        self.assertEqual(guide.read_text(), "# Project")
        self.assertEqual(plan[-1]["action"], "guide")
        self.assertEqual(self.rows("sync", "--agents-md"), plan)
        self.assertTrue(guide.is_symlink())
        self.assertTrue(guide.read_text().startswith("# Project\n\n"))
        self.assertEqual(alt.stat().st_mode & 0o777, 0o640)
        self.assertEqual(guide.read_text().count("miseblood status"), 1)
        self.assertEqual(self.rows("sync", "--agents-md"), [])
        alias = self.project / ".claude/skills"
        self.assertTrue(alias.is_symlink())
        self.assertEqual(alias.resolve(), self.links)
        self.call("sync", "--agents-md", "--global", success=False)

    def test_foreign_guide_unchanged_and_ordinary_sync_leaves_it_alone(self):
        other = self.root / "user.md"
        other.write_text("unrelated")
        guide = self.project / "AGENTS.md"
        guide.symlink_to(other)
        self.call("sync", "--agents-md", success=False)
        self.assertFalse(self.links.exists())
        self.call("sync")
        self.assertEqual(other.read_text(), "unrelated")
        self.assertTrue(guide.is_symlink())

    def test_per_skill_directories_filter_configured_targets(self):
        self.config.write_text(
            "[settings]\nexperimental = true\n"
            'skills.dirs = ["abc", "xyz"]\nskills.prune = true\n'
            '[skills]\none = {source="path:local", dirs=["abc"]}\n'
            'demo = {source="path:other", dirs=["omitted"]}\n'
        )
        self.call("sync")
        self.assertTrue((self.project / "abc/one").is_symlink())
        self.assertFalse((self.project / "xyz").exists())
        self.assertFalse((self.project / "omitted").exists())
        self.call("sync", "--dir", "manual")
        self.assertTrue((self.project / "manual/demo").is_symlink())
        self.config.write_text(
            '[settings]\nskills.dirs = ["abc"]\nskills.prune = true\n'
        )
        self.call("sync")
        self.assertFalse((self.project / "abc/one").is_symlink())
