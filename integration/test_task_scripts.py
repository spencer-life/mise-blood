"""Create and edit file tasks inside isolated, trusted projects."""

import fcntl
import json
import os
import shlex
from pathlib import Path

from integration.task_case import TaskCase


class TaskScripts(TaskCase):
    def setUp(self):
        super().setUp()
        self.config.write_text("""\
[tasks.prepare]
run = "echo prepare"
alias = "prep"
""")
        self.scripts = self.p / "mise-tasks"

    def test_preview_headers_and_execution_match_reference(self):
        args = (
            "tasks",
            "add",
            "--file",
            "test:unit",
            "-J",
            "-d",
            "prepare",
            "-a",
            "unit",
            "--description",
            'Tests "locally"',
            "--env-var",
            "A=unused",
            "--env-var",
            "A=two words",
            "--",
            "echo",
            "passed",
        )
        dry = (*args[:5], "--dry-run", *args[5:])
        preview = json.loads(self.compare(*dry))
        self.assertFalse(self.scripts.exists())
        old = self.config.read_text()
        path = self.scripts / "test/unit"
        self.assertEqual(preview["path"], str(path))
        expected = self.call(*args, binary=self.reference)
        text = path.read_text()
        path.unlink()
        actual = self.call(*args)
        self.assertEqual(json.loads(expected.stdout), json.loads(actual.stdout))
        self.assertEqual(path.read_text(), text)
        self.assertTrue(os.access(path, os.X_OK))
        self.assertEqual(old, self.config.read_text())
        self.assertEqual(self.compare("run", "-q", "unit"), "prepare\npassed\n")
        self.assertEqual(json.loads(self.compare(*args))["action"], "unchanged")

    def test_escaped_command_and_headers_stay_data(self):
        self.call(
            "tasks",
            "add",
            "-f",
            "test",
            "--description",
            "hello\n#MISE hide=true",
            "--usage",
            'arg "<name>"\nflag "--force"',
            "--env-var",
            'A=a"b\nc',
            "--",
            "printf",
            "%s",
            "hello; touch bad",
        )
        text = (self.scripts / "test").read_text()
        self.assertIn('#USAGE arg "<name>"\n#USAGE flag "--force"\n', text)
        self.assertNotIn("\n#MISE hide=true", text)
        self.assertEqual(
            self.call("run", "-q", "test", "Bob").stdout, "hello; touch bad"
        )
        self.assertFalse((self.p / "bad").exists())

    def test_replacement_and_default_script_do_not_change_siblings(self):
        self.call("tasks", "add", "-f", "pkg:lint", "--", "echo", "lint")
        path = self.scripts / "pkg/_default"
        child = self.scripts / "pkg/lint"
        prior = child.read_bytes()
        self.compare("tasks", "add", "-f", "pkg", "-J", "-n")
        self.call("tasks", "add", "-f", "pkg", "--", "echo", "old")
        path.chmod(0o700)
        args = ("tasks", "add", "-f", "pkg", "--", "echo", "new")
        self.call(*args, status=None)
        self.assertIn("echo old", path.read_text())
        self.call(*args[:3], "--force", *args[3:])
        self.assertEqual(path.stat().st_mode & 0o777, 0o700)
        self.assertEqual(self.compare("run", "-q", "pkg"), "new\n")
        self.assertEqual(child.read_bytes(), prior)

    def test_custom_includes_and_existing_directories(self):
        self.config.write_text('[task_config]\nincludes=["more.toml", "tools/jobs"]\n')
        (self.p / "more.toml").write_text('foo="echo foo"\n')
        self.call("tasks", "add", "--file", "x", status=None)
        self.assertFalse((self.p / "tools").exists())
        sub = self.p / "tools/jobs"
        sub.mkdir(parents=True)
        self.compare("tasks", "add", "-n", "-f", "pkg:release", "-J")
        self.call("tasks", "add", "-f", "pkg:release", "--", "true")
        self.assertEqual(
            self.compare("tasks", "edit", "-p", "pkg:release").strip(),
            str(sub / "pkg/release"),
        )
        self.assertFalse(self.scripts.exists())

    def test_edit_prints_toml_or_file_path_and_creates_missing_scripts(self):
        self.assertEqual(
            self.compare("tasks", "edit", "prep", "-p").strip(), str(self.config)
        )
        for name in ("ci:lint", "ci:check.sh"):
            args = ("tasks", "edit", "--path", name)
            expected = self.call(*args, binary=self.reference)
            path = Path(expected.stdout.strip())
            text = path.read_text()
            path.unlink()
            self.assertEqual(self.call(*args).stdout, expected.stdout)
            self.assertEqual(path.read_text(), text)
            self.assertTrue(os.access(path, os.X_OK))
        self.compare("tasks", "edit", "-p", "ci:check")
        self.call("tasks", "edit", "--path", "ci:*", status=None)
        self.assertFalse((self.scripts / "ci/*").exists())

    def test_editor_is_the_users_command_with_one_absolute_path(self):
        editor = self.root / "testing editor"
        editor.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\nexit 19\n')
        editor.chmod(0o700)
        self.config.write_text(
            self.config.read_text() + '\n[env]\nVISUAL="touch bad"\n'
        )
        env = {
            "VISUAL": shlex.join([str(editor), "--wait", "a b"]),
            "EDITOR": "touch bad",
        }
        result = self.call("tasks", "edit", "prepare", **env, status=19)
        self.assertEqual(
            result.stdout.splitlines(), ["--wait", "a b", str(self.config)]
        )
        env.update(VISUAL=None, EDITOR=shlex.quote(str(editor)))
        result = self.call("tasks", "edit", "new", **env, status=19)
        self.assertEqual(result.stdout.strip(), str(self.scripts / "new"))
        self.assertTrue((self.scripts / "new").exists())
        self.assertFalse((self.p / "bad").exists())

    def test_rejects_bad_names_malformed_options_and_untrusted_targets(self):
        for name in (
            ":task",
            "//pkg:task",
            "..:task",
            "bad:..:name",
            "bad/name",
            "test:*",
            "test::x",
            "test:.",
            ".hidden",
            "x?",
        ):
            for op in (("edit", "-p"), ("add", "-f")):
                with self.subTest(name=name, op=op):
                    self.call("tasks", *op, name, status=None)
        for extra in [
            ("--env", "dev"),
            ("-g",),
            ("--path", "x.toml"),
            ("--shell", "bash\nbad"),
            ("--", "echo", "a\nb"),
        ]:
            self.call("tasks", "add", "--file", "unsafe", *extra, status=None)
        self.call(
            "tasks", "add", "-f", "untrusted", MISE_TRUSTED_CONFIG_PATHS="", status=None
        )
        self.call(
            "tasks",
            "edit",
            "-p",
            "untrusted",
            MISE_TRUSTED_CONFIG_PATHS="",
            status=None,
        )
        self.assertFalse(self.scripts.exists())

    def test_does_not_write_through_links_or_edit_special_files(self):
        outside = self.root / "unrelated"
        outside.mkdir()
        self.scripts.symlink_to(outside)
        self.call("tasks", "add", "-f", "outside", status=None)
        self.call("tasks", "edit", "-p", "outside", status=None)
        self.scripts.unlink()
        self.assertEqual(list(outside.iterdir()), [])
        self.scripts.mkdir()
        target = outside / "target"
        target.write_text("preserved\n")
        path = self.scripts / "unsafe"
        for link in (path.symlink_to, path.hardlink_to):
            link(target)
            self.call("tasks", "add", "-F", "-f", "unsafe", status=None)
            self.call("tasks", "edit", "unsafe", EDITOR="touch bad", status=None)
            path.unlink()
        self.assertEqual(target.read_text(), "preserved\n")
        self.assertFalse((self.p / "bad").exists())

    def test_excluded_and_concurrent_targets_do_not_publish(self):
        self.config.write_text('[task_config]\nexcludes=["mise-tasks/disabled"]\n')
        self.call("tasks", "add", "-f", "disabled", status=None)
        fd = os.open(self.p, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.call("tasks", "add", "-f", "test", status=None)
        finally:
            os.close(fd)
        self.assertFalse(self.scripts.exists())
