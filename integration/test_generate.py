"""Generate files and inspect wrappers in disposable, explicitly trusted roots."""

import hashlib
import json
import os
import re
import subprocess
import textwrap
import tomllib
from pathlib import Path

from bench.workloads import paired_env
from integration.test_shell import ShellFixture


class GenerationFixture(ShellFixture):
    def setUp(self):
        super().setUp()
        self.config = self.project / "mise.toml"
        self.config.write_text(
            """[tasks.test]
description = "Check tests"
alias = ["t", "tests"]
run = "touch ran"
[tasks."test:unit"]
description = "Check units"
depends = ["test"]
tags = ["fast"]
run = "touch ran"
[tasks.hidden]
hide = true
run = "touch hidden"
"""
        )

    def generate(self, *args, verb="generate", ok=True, **extra):
        return self.invoke(
            [self.blood, verb, *args],
            self.env | extra,
            ok=ok,
        ).stdout

    def program(self, name, script):
        exe = self.reference.parent / name
        exe.write_text("#!/bin/sh\n" + script)
        exe.chmod(0o700)
        return exe


class GenerateTasks(GenerationFixture):
    def test_docs_match_upstream_inventory_and_preserve_aliases(self):
        upstream = self.invoke([self.reference, "generate", "task-docs"], self.env)
        docs = self.generate("task-docs")
        self.assertEqual(
            re.findall(r"^## .+$", docs, re.MULTILINE),
            re.findall(r"^## .+$", upstream.stdout, re.MULTILINE),
        )
        for name in ("Check tests", "Check units", "tests", "test:unit"):
            self.assertIn(name, docs)
        self.assertNotIn("touch", docs)
        self.assertNotIn("hidden", docs)
        self.assertNotIn("fast", docs)
        self.assertIn("fast", self.generate("task-docs", "--style=detailed", verb="g"))
        self.assertEqual(self.generate("task-docs", verb="gen"), docs)
        self.assertEqual(list(self.project.iterdir()), [self.config])

    def test_docs_inject_replaces_one_section_and_keeps_mode(self):
        readme = self.project / "README.md"
        prefix = b"# Usage\r\n<!-- mise-tasks -->\r\n"
        suffix = b"<!-- /mise-tasks -->\r\nThe rest\r\n"
        readme.write_bytes(prefix + b"Old\r\n" + suffix)
        readme.chmod(0o644)
        cmd = ("task-docs", "--inject", "--output", "README.md")
        self.generate(*cmd)
        first = readme.read_bytes()
        self.assertTrue(first.startswith(prefix) and first.endswith(suffix))
        self.assertNotIn(b"Old", first)
        self.assertIn(b"Check units", first)
        self.assertNotIn(b"\n", first.replace(b"\r\n", b""))
        self.assertEqual(readme.stat().st_mode & 0o777, 0o644)
        self.generate(*cmd)
        self.assertEqual(readme.read_bytes(), first)
        for original in (b"x", suffix + prefix, prefix, prefix + prefix + suffix):
            with self.subTest(original=original):
                readme.write_bytes(original)
                self.generate(*cmd, ok=False)
                self.assertEqual(readme.read_bytes(), original)

    def test_docs_multi_index_and_untrusted_writes(self):
        self.config.write_text(
            self.config.read_text()
            + '\n[tasks."two words"]\ndescription="<script>danger</script>"\n'
            + 'run="echo never"\n'
        )
        cmd = ("task-docs", "--multi", "--index", "-o", "docs")
        self.generate(*cmd, ok=False, MISE_TRUSTED_CONFIG_PATHS="")
        self.assertFalse((self.project / "docs").exists())
        self.generate(*cmd)
        index = (self.project / "docs/index.md").read_text()
        self.assertIn("./test-unit.md", index)
        self.assertIn("./two%20words.md", index)
        self.assertIn("&lt;script&gt;", index)
        self.assertNotIn("<script>", index)
        self.assertNotIn("hidden", index)
        self.assertIn("Check units", (self.project / "docs/test-unit.md").read_text())
        self.generate(*cmd)

    def test_stub_paths_aliases_argv_and_preview(self):
        exe = self.program("user's $(touch bad) tool", r"""printf '<%s>\n' "$@" """)
        cmd = ("task-stubs", "--mise-bin", exe)
        before = self.generate(*cmd, "--dry-run")
        self.assertIn("bin/test/_default", before)
        self.assertIn("bin/test/unit", before)
        root = self.project / "bin"
        self.assertFalse(root.exists())
        self.generate(*cmd)
        self.assertFalse((root / "hidden").exists())
        self.assertFalse((root / "t").exists())
        for task, name in (("_default", "test"), ("unit", "test:unit")):
            path = root / "test" / task
            self.assertTrue(os.access(path, os.X_OK))
            result = self.invoke([path, "two words", "a; touch bad", ""], self.env)
            self.assertEqual(
                result.stdout, f"<run>\n<{name}>\n<two words>\n<a; touch bad>\n<>\n"
            )
        self.generate(*cmd)
        self.assertFalse((self.project / "bad").exists())
        self.assertFalse((self.project / "ran").exists())

    def test_late_conflicts_and_unsafe_destinations_leave_no_partial_stubs(self):
        root = self.project / "bin/test"
        root.mkdir(parents=True)
        conflict = root / "unit"
        conflict.write_text("user program")
        self.generate("task-stubs", ok=False)
        self.assertEqual(conflict.read_text(), "user program")
        self.assertEqual(list(root.iterdir()), [conflict])
        for dest in ("../outside", self.root / "outside", ".git/hooks"):
            self.generate("task-stubs", "--dir", dest, ok=False)
        conflict.unlink()
        target = self.root / "outside"
        target.write_text("untouched")
        conflict.symlink_to(target)
        self.generate("task-stubs", ok=False)
        self.assertEqual(list(root.iterdir()), [conflict])
        self.assertEqual(target.read_text(), "untouched")

    def test_file_and_index_collisions_fail_before_creation(self):
        for names, cmd in (
            (["test", "test:_default"], ["task-stubs", "--dir=out"]),
            (["test:a", "test-a"], ["task-docs", "-m", "-o", "out"]),
            (["index"], ["task-docs", "-m", "-I", "-o", "out"]),
            (["../escape"], ["task-stubs", "--dir=out"]),
        ):
            with self.subTest(names=names):
                self.config.write_text(
                    "[tasks]\n" + "".join(f'"{name}" = "true"\n' for name in names)
                )
                self.generate(*cmd, ok=False)
                self.assertFalse((self.project / "out").exists())


class GenerateGitHook(GenerationFixture):
    def setUp(self):
        super().setUp()
        self.git = self.project / ".git"
        self.git.mkdir()
        (self.git / "config").write_text("[core]\nrepositoryformatversion = 0\n")
        self.program("git", "printf '%s\\n' 'a file' another\n")
        self.program(
            "miseblood", r"""printf '<%s>\n' "$MISEBLOOD_PRE_COMMIT" "$STAGED" "$@" """
        )

    def test_inspection_then_install_and_forward_only_the_message_file(self):
        cmd = (
            "git-pre-commit",
            "--hook",
            "commit-msg",
            "--task",
            "check message",
        )
        flags = ("--", "-C", "project's path")
        source = self.generate(*cmd, *flags)
        self.assertIn("exec miseblood", source)
        hook = self.git / "hooks/commit-msg"
        self.assertFalse(hook.exists())
        self.generate(*cmd, "--write", *flags)
        self.assertEqual(source, hook.read_text())
        result = self.invoke([hook, "message file", "excluded"], self.env)
        self.assertEqual(
            result.stdout,
            "<1>\n<a file\nanother>\n<-C>\n<project's path>\n"
            "<run>\n<check message>\n<message file>\n",
        )
        self.generate("git-pre-commit", "--write", "--hook=pre-push")
        prepush = self.invoke([hook.parent / "pre-push", "remote", "url"], self.env)
        self.assertTrue(prepush.stdout.endswith("<run>\n<pre-commit>\n"))

    def test_refuses_existing_hooks_traversal_and_custom_git_paths(self):
        hook = self.git / "hooks/pre-commit"
        hook.parent.mkdir()
        hook.write_text("existing")
        self.generate("git-pre-commit", "--write", ok=False)
        self.assertEqual(hook.read_text(), "existing")
        for name in ("../config", "commit-msg/extra", "../../outside"):
            self.generate("git-pre-commit", "--hook", name, "--write", ok=False)
        (self.git / "config").write_text("[core]\nhooksPath = .hooks\n")
        self.generate("git-pre-commit", "--hook", "pre-push", "--write", ok=False)
        self.assertEqual(list(hook.parent.iterdir()), [hook])


class GenerateInstaller(GenerationFixture):
    def test_pins_current_build_and_localizes_only_child_state(self):
        digest = hashlib.sha256(self.blood.read_bytes()).hexdigest()
        source = self.generate("install-script")
        self.assertIn(digest, source)
        self.assertEqual(source, self.generate("bootstrap"))
        self.generate(
            "install-script",
            "--write",
            "scripts/local/tool",
            "--localize",
            "--localized-dir",
            "project's (literal) state",
        )
        self.assertFalse((self.project / "project's (literal) state").exists())
        script = self.project / "scripts/local/tool"
        state = self.project / "project's (literal) state"
        result = self.invoke(
            [script, "dirs", "--json"],
            self.env | {"MISEBLOOD_BINARY_SOURCE": str(self.blood)},
        )
        dirs = json.loads(result.stdout)
        for scope in ("config", "cache", "data", "state"):
            self.assertEqual(dirs[scope], str(state / scope))
        self.assertEqual(dirs["shims"], str(state / "data/shims"))
        installed = list((state / "data/cli").iterdir())
        self.assertEqual(len(installed), 1)
        self.assertEqual(hashlib.sha256(installed[0].read_bytes()).hexdigest(), digest)
        self.assertEqual(
            self.invoke([script, "--version"], self.env).stdout,
            self.invoke([self.blood, "--version"], self.env).stdout,
        )

    def test_rejects_tampered_input_and_never_overwrites_other_programs(self):
        self.generate("install-script", "--write")
        script = self.project / "bin/miseblood"
        source = self.project / "vendor/miseblood-linux-x86_64"
        source.parent.mkdir()
        source.write_text("#!/bin/sh\ntouch executed\n")
        source.chmod(0o700)
        target = self.root / "stage/miseblood"
        env = self.env | {"MISEBLOOD_INSTALL_PATH": str(target)}
        failed = self.invoke([script, "--version"], env, ok=False)
        self.assertIn("SHA-256", failed.stderr)
        self.assertEqual(list(target.parent.iterdir()), [])
        target.write_text("untouched")
        self.invoke([script, "--version"], env, ok=False)
        self.assertEqual(target.read_text(), "untouched")
        self.assertFalse((self.project / "executed").exists())
        self.generate("install-script", "--version", "999.9.9", ok=False)
        self.generate(
            "install-script", "--localize", "--localized-dir=../other", ok=False
        )

    def test_devcontainer_template_and_user_controlled_fields(self):
        options = ["--name", 'demo "app"', "-i", "example/base:1"]
        data = json.loads(self.generate("devcontainer", *options))
        self.assertEqual(data["name"], 'demo "app"')
        self.assertEqual(data["image"], "example/base:1")
        self.assertEqual(data["mounts"], [])
        self.assertEqual(data["waitFor"], "postCreateCommand")
        self.assertNotIn("features", data)
        self.invoke(
            data["postCreateCommand"],
            self.env | {"MISEBLOOD_BINARY_SOURCE": str(self.blood)},
        )
        self.assertTrue((Path(self.env["HOME"]) / ".local/bin/miseblood").is_file())
        self.assertFalse((self.project / "ran").exists())
        self.generate("devcontainer", "--mount-mise-data", "--write")
        file = self.project / ".devcontainer/devcontainer.json"
        mounted = json.loads(file.read_text())
        self.assertEqual(mounted["mounts"][0]["type"], "volume")
        self.assertEqual(
            mounted["containerEnv"]["MISEBLOOD_DATA_DIR"], "/mnt/miseblood-data/tools"
        )
        self.generate("devcontainer", "--image", "bad\nimage", ok=False)
        self.generate("devcontainer", "--name", "${localEnv:USER}", ok=False)

    def test_workflow_uses_checked_out_branch_and_runs_reviewed_fixture(self):
        git = self.project / ".git"
        git.mkdir()
        (git / "HEAD").write_text("ref: refs/heads/feature/@TASK@\n")
        self.config.write_text('[tasks]\nci="printf generated"\n')
        source = self.generate("github-action", "--name", "tests", "-t", "ci")
        branch = re.search(r"^    branches: (.+)$", source, re.MULTILINE)[1]
        self.assertEqual(json.loads(branch), ["feature/@TASK@"])
        self.assertIn("contents: read", source)
        self.assertIn("persist-credentials: false", source)
        self.assertNotIn("pull_request_target", source)
        self.assertNotIn("secrets.", source)
        self.assertRegex(source, r"uses: actions/checkout@[0-9a-f]{40}\n")
        script = textwrap.dedent(source.partition("run: |\n")[2])
        self.assertTrue(script.startswith("set -eu\n"))
        env = self.env | {
            "GITHUB_WORKSPACE": str(self.project),
            "RUNNER_TEMP": self.env["TMPDIR"],
            "MISEBLOOD_TASK": "ci",
            "MISEBLOOD_BINARY_SOURCE": str(self.blood),
        }
        self.assertEqual(
            self.invoke(["/bin/sh", "-ec", script], env).stdout, "generated"
        )
        self.generate("github-action", "--write", "--name=tests")
        target = self.project / ".github/workflows/tests.yml"
        self.assertEqual(target.read_text(), source)
        target.write_text("existing")
        self.generate("github-action", "--write", "--name=tests", ok=False)
        self.assertEqual(target.read_text(), "existing")
        self.generate("github-action", "--write", "--name=../../outside", ok=False)
        self.generate("github-action", "--task", "${{ secrets.TOKEN }}", ok=False)
        self.generate("github-action", "--upgrade-pr", ok=False)


class GenerateConfig(GenerationFixture):
    def test_preview_and_creation_preserve_existing_config_by_default(self):
        original = self.config.read_bytes()
        template = self.generate("config", "--dry-run")
        self.assertEqual(tomllib.loads(template), {})
        self.generate("config", ok=False)
        self.assertEqual(self.config.read_bytes(), original)
        self.generate("config", "other/preview.toml")
        self.assertEqual((self.project / "other/preview.toml").read_text(), template)
        self.config.chmod(0o400)
        self.generate("config", "--force", ok=False)
        self.assertEqual(self.config.read_bytes(), original)
        self.config.chmod(0o600)
        self.generate("config", "--force")
        self.assertEqual(self.config.read_text(), template)
        self.generate("config", ok=False)

    def test_versions_import_matches_reference_and_preserves_other_sections(self):
        source = self.project / ".tool-versions"
        source.write_text("nodejs 24.9.0\npython 3.13 3.12 # comment\n")
        self.config.write_text(
            '# original\n[env]\nX="value"\n[tools]\nnode="20" # retained\n'
        )
        original = self.config.read_bytes()
        cmd = ("config", "--tool-versions", ".tool-versions")
        rust = self.invoke([self.reference, "generate", *cmd, "-n"], self.env)
        preview = self.generate(*cmd, "--dry-run")
        self.assertEqual(tomllib.loads(preview), tomllib.loads(rust.stdout))
        self.assertIn("# retained", preview)
        self.assertEqual(self.config.read_bytes(), original)
        self.generate(*cmd)
        self.assertEqual(self.config.read_text(), preview)
        self.assertEqual(
            tomllib.loads(preview)["tools"],
            {"node": "24.9.0", "python": ["3.13", "3.12"]},
        )

    def test_rejects_invalid_or_structured_version_edits_and_untrusted_input(self):
        source = self.project / ".tool-versions"
        cmd = ("config", "-t", ".tool-versions")
        original = self.config.read_bytes()
        for text in ("node\n", "node {{exec}}\n", "node ../host\n"):
            source.write_text(text)
            self.generate(*cmd, ok=False)
            self.assertEqual(self.config.read_bytes(), original)
        source.write_text("node 24\n")
        self.generate(*cmd, ok=False, MISE_TRUSTED_CONFIG_PATHS="")
        self.config.write_text('[tools]\nnode={version="20", custom=true}\n')
        original = self.config.read_bytes()
        self.generate(*cmd, ok=False)
        self.assertEqual(self.config.read_bytes(), original)
        self.generate("config", "-f", "../outside.toml", ok=False)
        self.generate("config", "-f", "not-a-config", ok=False)

    def test_user_defaults_require_separate_private_directory_approval(self):
        target = self.root / "private"
        target.mkdir(mode=0o700)
        env = {
            "MISEBLOOD_CONFIG_DIR": str(target),
            "MISEBLOOD_SYSTEM_CONFIG_DIR": str(self.root / "system"),
        }

        def generate(*flags):
            # Explicitly separate user directories after the differential
            # fixture populates equivalent settings for both CLIs.
            return subprocess.run(
                [self.blood, "generate", "config", "--global", *flags],
                env=paired_env(self.env) | env,
                cwd=self.project,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )

        self.assertNotEqual(generate().returncode, 0)
        self.assertEqual(list(target.iterdir()), [])
        env["MISEBLOOD_TRUSTED_CONFIG_PATHS"] = str(target)
        result = generate()
        self.assertEqual(result.returncode, 0, result.stderr)
        config = target / "config.toml"
        self.assertEqual(config.stat().st_mode & 0o777, 0o600)
        self.assertEqual(tomllib.loads(config.read_text()), {})
        self.assertNotEqual(generate("other.toml").returncode, 0)
        self.assertEqual(list(target.iterdir()), [config])
