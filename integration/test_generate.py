"""Generate files and inspect wrappers in disposable, explicitly trusted roots."""

import os
import re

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
