"""Match explicit and implicit root selection without filtering dependencies."""

import json

from integration.task_case import TaskCase

TAGGED = """\
[task_templates.check]
tags = "lint"

[tasks.quick]
extends = "check"
run = 'echo quick'

[tasks."test:unit"]
tags = ["test"]
alias = "unit"
run = 'echo unit'

[tasks."test:slow"]
tags = ["test", "slow"]
run = 'echo slow'

[tasks.build]
run = 'echo built'

[tasks.release]
tags = "ship"
depends = ["build"]
depends_post = ["finish"]
run = 'echo released'

[tasks.finish]
run = 'echo finished'

[tasks.secret]
hide = true
tags = "hidden"
run = 'echo hidden'
"""


class Selection(TaskCase):
    def test_run_tags_and_graph(self):
        self.config.write_text(TAGGED)
        for args in [
            ("--tag", "lint"),
            ("--tag", "hidden"),
            ("--tag", "slow", "test:*"),
            ("--tag=test", "unit", "input"),
            ("--tag", "ship"),
            ("--tag", "ship", "--skip-deps"),
            ("--tag", "slow", "test:unit", ":::", "test:*", "--", "forwarded"),
        ]:
            with self.subTest(args=args):
                self.compare("run", "-j1", "-q", *args)
        data = json.loads(
            self.call("run", "-n", "--json", "--tag=lint", "--tag", "ship").stdout
        )
        names = [task["name"] for task in data["tasks"]]
        self.assertCountEqual([names[i] for i in data["roots"]], ["quick", "release"])
        self.assertCountEqual(names, ["build", "quick", "release", "finish"])
        self.assertEqual(
            self.compare("tasks", "run", "-q", "--tag=slow", "test:*"), "slow\n"
        )

    def test_unmatched_tags_abort_before_any_command(self):
        self.config.write_text(TAGGED + "\n[tasks.other]\nrun='touch marker'\n")
        for args in [
            ("--tag", "missing"),
            ("--tag", "ship", "other"),
            ("--tag", "ship", "not-a-task", ":::", "release"),
            ("--tag", "--dry-run", "other"),
        ]:
            with self.subTest(args=args):
                self.call("run", *args, status=None)
                self.assertFalse((self.p / "marker").exists())

    def test_listing_order_aliases_and_info(self):
        self.config.write_text(
            """
[tasks.z]
description = "A"
alias = ["ping", "pong"]
run = "echo z"
[tasks."demo:x"]
description = "B: line\\ntwo"
alias = "p"
run = "echo demo"
[tasks.a]
description = "A"
run = "echo a"
"""
        )
        for column in ["name", "source", "description", "alias"]:
            for order in ["asc", "desc"]:
                self.compare(
                    "tasks",
                    "--name-only",
                    "ls",
                    "--sort",
                    column,
                    f"--sort-order={order}",
                )
        self.compare("t", "ls", "--sort=description", "--sort-order", "desc", "-J")
        self.compare("tasks", "--all", "--name-only")
        self.compare("tasks", "ls", "--complete")
        self.compare("tasks", "--json", "demo:x")
        self.compare("tasks", "info", "a", "-J")
        self.compare("task", "list", "--name-only")
        self.config.write_text("[tasks]\nhello='echo hello'\nlist='echo listed'\n")
        self.assertEqual(
            json.loads(self.compare("tasks", "list", "-J"))["name"], "list"
        )
        self.assertEqual(self.compare("tasks", "ls", "--name-only"), "hello\nlist\n")
        for invalid in [
            ("--sort", "other"),
            ("--sort-order", "descending"),
            ("--name-only", "-J"),
            ("--hidden", "hello"),
            ("ls", "hello"),
        ]:
            self.call("tasks", *invalid, status=None)

    def test_global_scope_and_fallback_after_tag_filter(self):
        self.global_config.write_text(
            """\
[settings]
task.ls_global = false
[tasks]
global_build = {run = 'echo global', tags='build'}
global_check = {run = 'echo global', tags='check'}
"""
        )
        self.config.write_text("[tasks]\nlocal = {run = 'echo local', tags='build'}\n")
        self.env["MISE_TRUSTED_CONFIG_PATHS"] += f":{self.global_config.parent}"
        for flags in [
            (),
            ("--include-global",),
            ("--global", "--no-global"),
            ("--global", "ls", "--include-global"),
            ("--tag=check",),
            ("--tag=build",),
            ("--tag", "missing"),
            ("--tag=build", "--tag", "check"),
        ]:
            self.compare("tasks", *flags, "--name-only")
        self.compare("tasks", "--name-only", MISE_TASK_LS_GLOBAL="1")
        self.compare("tasks", "ls", "--complete")
        self.assertIn("2 global tasks hidden", self.call("tasks").stderr)
        self.assertEqual(self.compare("run", "-q", "global_build"), "global\n")
