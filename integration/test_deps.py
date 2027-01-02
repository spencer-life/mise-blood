"""Read-only dependency inspection against isolated project declarations."""

import json
import unittest
from pathlib import Path

from integration import test_tools

PROVIDERS = {
    "npm": "package-lock.json",
    "yarn": "yarn.lock",
    "pnpm": "pnpm-lock.yaml",
    "aube": "aube-lock.yaml",
    "bun": "bun.lock",
    "go": "go.mod",
    "pip": "requirements.txt",
    "poetry": "poetry.lock",
    "uv": "uv.lock",
    "deno": "deno.lock",
    "bundler": "Gemfile.lock",
    "composer": "composer.lock",
    "dart": "pubspec.yaml",
    "flutter": "pubspec.yaml",
    "git-submodule": ".gitmodules",
}


class DependencyCompatibility(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_tools.ToolCompatibility.setUpClass()

    def setUp(self):
        c = self.c = test_tools.ToolCompatibility()
        c.setUp()
        self.addCleanup(c.doCleanups)
        self.project = c.project
        self.config = c.config
        c.env["MISE_EXPERIMENTAL"] = "1"

    def files(self, *paths, contents="{}\n"):
        for name in paths:
            target = self.project / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(contents)

    def snapshot(self):
        return {p: p.lstat().st_mtime_ns for p in self.project.rglob("*")}

    def rows(self, *args, status=0):
        before = self.snapshot()
        proc = self.c.invoke(self.c.blood, "deps", *args, "--json")
        self.assertEqual(proc.returncode, status, proc.stderr)
        self.assertEqual(before, self.snapshot())
        return json.loads(proc.stdout)

    def dry(self, *args):
        reference = self.c.invoke(self.c.rust, "deps", "--dry-run", *args)
        actual = self.c.invoke(self.c.blood, "deps", "--dry-run", *args)
        self.assertEqual(reference.returncode, 0, reference.stderr)
        self.assertEqual(actual.returncode, 0, actual.stderr)
        self.assertEqual(reference.stdout, actual.stdout)
        self.assertEqual(reference.stderr.replace("mise ", "miseblood "), actual.stderr)

    def test_providers_are_explicit_and_experimental_only_when_active(self):
        self.c.env.pop("MISE_EXPERIMENTAL")
        self.config.write_text("")
        self.files("package-lock.json")
        self.c.compare("deps", "--list")
        self.assertEqual(self.rows("--list"), [])
        self.config.write_text("[deps.uv]\n")
        self.c.compare("prepare", "--list")
        self.files("uv.lock")
        self.c.compare("dep", "install", "--list", status=1)
        self.config.write_text("[settings]\nexperimental=true\n[deps.uv]\n")
        self.c.compare("deps", "--list")
        self.c.env["MISE_EXPERIMENTAL"] = "0"
        self.c.assert_refused("deps", "--list")

    def test_all_builtin_triggers_optional_outputs_and_command_defaults(self):
        self.config.write_text("".join(f"[deps.{key}]\n" for key in PROVIDERS))
        self.c.compare("deps", "--list")
        self.assertTrue(all(not row["active"] for row in self.rows("--list")))
        self.files(*PROVIDERS.values())
        self.files(".gitmodules", contents="")
        self.c.compare("deps", "--list")
        self.files(
            ".gitmodules",
            contents='[submodule "test"]\n path = lib/test\n url = ./fixture\n',
        )
        before = self.snapshot()
        self.c.compare("dep", "install", "--list")
        for key in PROVIDERS:
            with self.subTest(provider=key):
                self.c.compare("deps", "install", key, "--explain", status=1)
        self.dry()
        self.assertEqual(before, self.snapshot())
        self.files("bun.lockb", "vendor/fixture", "node_modules/fixture")
        self.c.compare("deps", "--list")
        self.c.compare("deps", "--explain", "go", status=1)
        self.c.compare("deps", "--explain", "npm", status=1)
        self.assertEqual(len(self.rows("-n")), len(PROVIDERS))

    def test_custom_globs_missing_outputs_and_inactive_dependencies(self):
        self.config.write_text(
            """[deps.npm]
auto=true
[deps.generate]
dir="src"
run="touch ran"
description="Generate API"
sources=["**/*.{json,js}", "missing.input"]
outputs=["build/*.txt"]
depends=["npm"]
[deps.lint]
run="touch ran"
depends=["generate"]
"""
        )
        self.files("src/a.js", "src/lib/contract.json", "src/.api.json")
        before = self.snapshot()
        self.c.compare("deps", "--list")
        self.c.compare("deps", "--explain", "generate", status=1)
        self.dry()
        self.dry("--only", "generate")
        self.dry("--skip", "npm")
        self.c.compare("deps", "-n", "npm", status=1)
        self.c.assert_refused("deps", "--skip", "generate", "--explain", "generate")
        self.assertEqual(before, self.snapshot())
        self.files("src/build/generated.txt", "package-lock.json")
        self.c.compare("deps", "--list", "--only", "generate")
        self.c.compare("deps", "--explain", "npm", status=1)
        self.c.compare("deps", "--explain", "generate", status=1)
        self.dry("--force")
        self.dry("--only", "npm", "--only", "generate")
        (row,) = self.rows("-n", "--only=generate")
        self.assertEqual(row["reason"], "no previous state")
        self.assertTrue(row["outputs"][0]["exists"])
        self.assertEqual(row["depends"], ["npm"])
        self.assertEqual(row, self.rows("--explain", "generate", status=1))

    def test_workspace_manifest_expansion_and_exclusions(self):
        self.config.write_text("[deps.uv]\n[deps.pnpm]\n[deps.aube]\n")
        self.files("pnpm-lock.yaml", "uv.lock", "aube-lock.yaml", "package.json")
        for name in ("api", "web", "old"):
            self.files(f"js/{name}/package.json")
            self.files(f"py/{name}/pyproject.toml", contents="[project]\n")
        self.files(
            "pnpm-workspace.yaml", contents="packages:\n  - 'js/*'\n  - '!js/old'\n"
        )
        self.files(
            "pyproject.toml",
            contents='[tool.uv.workspace]\nmembers=["py/*"]\nexclude=["py/old"]\n',
        )
        text = self.c.compare("deps", "--list")
        self.assertIn("js/web/package.json", text)
        self.assertIn("py/api/pyproject.toml", text)
        self.assertNotIn("/old/", text)
        self.files("aube-workspace.yaml", contents="packages: ['js/old']\n")
        self.c.compare("deps", "--list")

    def test_dart_workspace_and_local_overrides(self):
        self.config.write_text(
            '[deps.dart]\ndir="apps/dart"\n[deps.go]\noutputs=["bin/app"]\n'
        )
        self.files("apps/dart/pubspec.yaml", "go.mod", ".dart_tool/package_config.json")
        self.files(
            "apps/dart/.dart_tool/pub/workspace_ref.json",
            contents=json.dumps({"workspaceRoot": "../../../.."}),
        )
        self.c.compare("deps", "--list")
        self.c.compare("deps", "--explain", "go", status=1)
        self.c.compare("deps", "--explain", "dart", status=1)

    def test_current_project_overlays_global_root_and_disable(self):
        global_dir = Path(self.c.env["MISE_CONFIG_DIR"])
        self.c.env["MISE_TRUSTED_CONFIG_PATHS"] += ":" + str(global_dir)
        (global_dir / "config.toml").write_text("[deps.uv]\n[deps.pip]\n")
        self.config.write_text(
            '[deps]\ndisable=["npm"]\n[deps.npm]\n[deps.aube]\n[deps.yarn]\n'
        )
        self.files("mise.local.toml", contents='[deps.yarn]\ndir="frontend"\n')
        self.files("frontend/yarn.lock", "package-lock.json")
        text = self.c.compare("deps", "--list")
        self.assertNotIn("npm", text)
        self.assertIn("~/uv.lock", text)
        self.c.compare("-C", "frontend", "deps", "--list")
        self.files("frontend/mise.toml", contents="[deps.yarn]\n")
        text = self.c.compare("-C", "frontend", "deps", "--list")
        self.assertNotIn("aube", text)

    def test_monorepo_reports_keep_names_local_to_each_root(self):
        self.config.write_text(
            'monorepo_root=true\n[monorepo]\nconfig_roots=["apps/*"]\n[deps.npm]\n'
        )
        self.files(
            "package-lock.json", "apps/web/package-lock.json", "apps/api/uv.lock"
        )
        self.files("apps/web/mise.toml", contents="[deps.npm]\n")
        self.files("apps/api/mise.toml", contents="[deps.uv]\n")
        self.c.compare("deps", "--list", "--monorepo")
        self.c.compare("-C", "apps/web", "deps", "--list", "--monorepo")
        self.c.compare("deps", "--explain", "//apps/api:uv", "--monorepo", status=1)
        self.dry("--monorepo")
        self.dry("--monorepo", "--only", "//apps/web:npm")
        self.c.env["MISE_MONOREPO"] = "1"
        self.c.compare("deps", "--list")

    def test_conditional_providers_and_shell_commands_stay_inert(self):
        self.config.write_text(
            """[deps.compile]
run="touch private-command"
env={PRIVATE="private-value"}
[deps.conditional]
skip_if="touch private-check"
run="touch private-run"
"""
        )
        before = self.snapshot()
        self.c.compare("deps", "--list")
        rows = self.rows("--list")
        self.assertNotIn("private-", json.dumps(rows))
        self.assertTrue(rows[1]["skip_if"])
        self.assertEqual(rows[1]["reason"], "skip_if unevaluated")
        detail = self.c.invoke(self.c.blood, "deps", "--explain", "compile")
        self.assertEqual(detail.returncode, 1)
        self.assertIn("custom command (hidden)", detail.stdout)
        self.assertNotIn("private-", detail.stdout + detail.stderr)
        for args in (
            (),
            ("install",),
            ("-n",),
            ("--explain", "conditional"),
            ("add", "lib"),
            ("remove", "lib"),
            ("upgrade",),
        ):
            self.c.assert_refused("deps", *args)
        self.assertEqual(len(self.rows("-n", "--skip", "conditional")), 1)
        self.assertEqual(before, self.snapshot())

    def test_trust_and_path_boundaries(self):
        self.config.write_text("[deps.npm]\n")
        trust = self.c.env.pop("MISE_TRUSTED_CONFIG_PATHS")
        self.c.assert_refused("deps", "--list")
        self.c.env["MISE_TRUSTED_CONFIG_PATHS"] = trust
        (self.project / "package-lock.json").symlink_to(self.config)
        self.c.assert_refused("deps", "--list")
        for value in (
            'dir=".."',
            'sources=["/tmp"]',
            'outputs=["../../tmp"]',
            'sources=["{{ hidden }}"]',
            "auto=42",
            'dir="apps/*"',
            "unknown=true",
        ):
            self.config.write_text(f'[deps.fixture]\nrun="touch ran"\n{value}\n')
            self.c.assert_refused("deps", "--list")
        self.assertFalse((self.project / "ran").exists())


if __name__ == "__main__":
    unittest.main()
