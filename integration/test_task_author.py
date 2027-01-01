"""Exercise native task edits without running user code or granting trust."""

import fcntl
import json
import os
import tomllib
from pathlib import Path

from integration.task_case import TaskCase


class Author(TaskCase):
    def setUp(self):
        super().setUp()
        self.config.write_text(
            """\
# retain
[env]
MODE = "test"

[tasks]
quick = "echo quick" # inline
multi = ["echo one", "echo two"]
inline = {run="echo inline", env={BASE="original"}, tools={node="20"}}

[tasks."build:lib"]
description = "Build" # explanation
run = "echo old"
[tasks."build:lib".env]
LABEL = "initial" # label
"""
        )

    def data(self):
        return tomllib.loads(self.config.read_text())

    def compare_preview(self, action, *args):
        before = self.config.read_bytes()
        result = self.compare("tasks", action, "-n", "--json", *args)
        self.assertEqual(before, self.config.read_bytes())
        return json.loads(result)

    def test_authoring_reports_match_and_preserve_other_tables(self):
        common = (
            "demo:app.run",
            "--description",
            "Build the app",
            "-a",
            "demo",
            "--depends",
            "quick",
            "-d",
            "multi",
            "--wait-for",
            "build:lib",
            "-s",
            "src/**",
            "--outputs",
            "dist/app",
            "--tools",
            "npm:@scope/demo",
            "--tools",
            "node@24",
            "--env-var",
            "LABEL=ignored",
            "--env-var",
            "LABEL=last=value",
            "--",
            "echo",
            "hello world",
            "$HOME",
        )
        preview = self.compare_preview("add", *common)
        self.config.chmod(0o640)
        applied = json.loads(self.call("tasks", "add", "-J", *common).stdout)
        self.assertEqual(applied, preview | {"dry_run": False})
        self.assertEqual(self.data()["tasks"]["demo:app.run"], applied["table"])
        self.assertEqual(self.config.stat().st_mode & 0o777, 0o640)
        self.assertEqual(self.data()["env"], {"MODE": "test"})
        old_inode = self.config.stat().st_ino
        same = json.loads(self.call("tasks", "add", "-J", *common).stdout)
        self.assertEqual(same["action"], "unchanged")
        self.assertEqual(self.config.stat().st_ino, old_inode)
        self.assertIn("# retain", self.config.read_text())

    def test_toml_set_promotes_shorthand_merges_maps_preserves_comments(self):
        for fields in [
            ("quick", "--description", "New", "-H"),
            ("multi", "-q", "--silent"),
            ("inline", "--env-var", "EXTRA=ok", "--tools", "python@3.14"),
            ("build:lib", "--description", "Compile", "--env-var", "EXTRA=42"),
            ("build:lib", "-u", "description", "-d", "quick", "--", "echo", "next"),
            ("quick", "--unset", "hide"),
        ]:
            with self.subTest(fields=fields):
                preview = self.compare_preview("set", *fields)
                actual = json.loads(self.call("tasks", "set", "-J", *fields).stdout)
                self.assertEqual(actual, preview | {"dry_run": False})
                self.assertEqual(self.data()["tasks"][fields[0]], actual["table"])
                if fields[1] == "--description":
                    self.assertIn("# explanation", self.config.read_text())
        self.assertIn("# inline", self.config.read_text())
        self.assertIn("# label", self.config.read_text())
        self.assertEqual(self.compare("run", "-q", "build:lib"), "quick\nnext\n")

    def test_toml_remove_preflights_every_name_and_requires_confirmation(self):
        names = ("build:lib", "multi", "quick")
        preview = self.compare_preview("rm", *names)
        before = self.config.read_bytes()
        self.call("tasks", "rm", "--yes", *names, "missing", status=None)
        self.call("tasks", "rm", *names, status=None)
        self.assertEqual(before, self.config.read_bytes())
        removed = self.call("tasks", "remove", "-J", "--yes", *names, "quick")
        self.assertEqual(
            json.loads(removed.stdout), [row | {"dry_run": False} for row in preview]
        )
        self.assertEqual(list(self.data()["tasks"]), ["inline"])
        self.call("-y", "tasks", "rm", "inline")
        self.assertEqual(self.data(), {"env": {"MODE": "test"}})

    def test_add_replacement_and_option_boundaries(self):
        command = ("quick", "--", "echo", "-g", "--global", "--yes", "--dry-run")
        old = self.config.read_bytes()
        self.call("tasks", "add", *command, status=None)
        self.assertEqual(old, self.config.read_bytes())
        self.call("tasks", "add", "--force", *command)
        self.assertEqual(
            self.call("run", "-q", "quick").stdout, "-g --global --yes --dry-run\n"
        )
        self.assertFalse(self.global_config.exists())
        self.call("tasks", "add", "literal", "--", "echo", "$(touch marker)", "a'b", "")
        self.assertEqual(
            self.call("run", "-q", "literal").stdout, "$(touch marker) a'b \n"
        )
        self.assertFalse((self.p / "marker").exists())

    def test_explicit_profile_and_path(self):
        for flags, target in [
            (("--env", "local"), self.p / "mise.local.toml"),
            (("-p", "other.toml"), self.p / "other.toml"),
        ]:
            preview = self.compare_preview("add", *flags, "alt", "--", "echo", "alt")
            self.assertEqual(preview["path"], str(target))
            self.assertFalse(target.exists())
            self.call("tasks", "add", *flags, "alt", "--", "echo", "alt")
            self.assertEqual(
                tomllib.loads(target.read_text())["tasks"]["alt"]["run"], "echo alt"
            )
        self.assertNotIn("alt", self.data()["tasks"])

    def test_errors_cannot_change_task_contents(self):
        old = self.config.read_bytes()
        for flags in [
            ("add", "--description", "--dry-run", "new"),
            ("add", "new", "echo", "command"),
            ("add", "--env", "../other", "new"),
            ("add", "--path", "../other.toml", "new"),
            ("add", "--path", "not-config.sh", "new"),
            ("add", "--env-var", "NO_EQUALS", "new"),
            ("add", "--global", "-p", "config.toml", "new"),
            ("set", "quick", "--unset", "not-a-field"),
            ("set", "missing", "--description", "x"),
            ("set", "quick"),
            ("rm", "quick", "--yes", "--", "-J"),
        ]:
            with self.subTest(flags=flags):
                self.call("tasks", *flags, status=None)
        self.call("tasks", "add", "new", MISE_TRUSTED_CONFIG_PATHS="", status=None)
        self.assertEqual(old, self.config.read_bytes())
        self.assertFalse((self.root / "other.toml").exists())

    def test_links_and_concurrent_writers_are_rejected(self):
        old = self.config.read_bytes()
        linked = self.p / "other.toml"
        linked.symlink_to(self.config)
        self.call("tasks", "add", "--path", linked.name, "new", status=None)
        linked.unlink()
        linked.hardlink_to(self.config)
        self.call("tasks", "add", "new", status=None)
        linked.unlink()
        fd = os.open(self.p, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.call("tasks", "add", "new", status=None)
        finally:
            os.close(fd)
        self.assertEqual(old, self.config.read_bytes())

    def test_global_edit_is_confined_to_the_separate_store(self):
        target = self.root / "private"
        target.mkdir(mode=0o700)
        options = dict(
            MISEBLOOD_CONFIG_DIR=str(target),
            MISEBLOOD_TRUSTED_CONFIG_PATHS=str(target),
        )
        flags = ("tasks", "add", "--global", "-J", "new", "--", "echo", "global")
        self.call(*flags, status=None)
        preview = json.loads(self.call(*flags[:2], "-n", *flags[2:], **options).stdout)
        location = Path(preview["path"])
        self.assertEqual(location, target / "config.toml")
        self.assertFalse(location.exists())
        self.call(*flags, **options)
        self.assertEqual(
            tomllib.loads(location.read_text())["tasks"]["new"]["run"], "echo global"
        )
        self.assertNotIn("new", self.data()["tasks"])
        self.assertFalse(self.global_config.exists())
