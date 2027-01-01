"""Compare exported KDL and command argument boundaries with Rust."""

from integration.task_case import TaskCase


class TaskUsageExport(TaskCase):
    def test_implicit_arguments_defaults_choices_and_alias_collisions(self):
        self.config.write_text("""\
[tasks.build]
run = 'echo {{arg(name="name")}}'
description = "Build"
[tasks."pkg:build"]
description = "Compile with options"
depends = ["build"]
alias = ["build", "pkg"]
usage = '''
arg "[target]" help="Which one" default="auto" env="TARGET"
flag "-m --mode <kind>" required=#true env="MODE" { choices "red" "blue" }
flag "--verbose" help="more info"
flag "--port <port>" default="3000"
'''
run = "touch unexpected"
[tasks.hidden]
hide = true
run = "touch unexpected"
""")
        for flags in ((), ("--hidden",), ("--tag", "other"), ("--sort-order", "desc")):
            self.compare("tasks", "ls", "--usage", *flags)
        self.call("tasks", "--usage", "--name-only", status=None)
        self.assertFalse((self.p / "unexpected").exists())

    def test_trusted_external_scripts_and_regular_file_tasks(self):
        self.config.write_text('[tasks.bundle]\nfile="runner"\n')
        script = self.p / "runner"
        script.write_text('#!/bin/sh\n#USAGE arg "<who>"\ntouch ran\n')
        script.chmod(0o700)
        scripts = self.p / "mise-tasks"
        scripts.mkdir()
        target = scripts / "test.sh"
        target.write_text('#!/bin/sh\n#USAGE flag "-n --name <who>"\ntouch ran\n')
        target.chmod(0o700)
        self.compare("tasks", "--usage")
        self.call("tasks", "--usage", MISE_TRUSTED_CONFIG_PATHS="", status=None)
        self.assertFalse((self.p / "ran").exists())

    def test_completion_code_cannot_escape_a_description(self):
        self.config.write_text("""\
[tasks.safe]
description = 'Data " with quotes and braces }'
run = "echo ok"
""")
        self.compare("tasks", "--usage")
        self.config.write_text("""\
[tasks.hook]
run = "touch ran"
usage = 'complete "name" run="touch ran"'
""")
        result = self.call("tasks", "--usage", status=None)
        self.assertEqual(result.stdout, "")
        self.assertFalse((self.p / "ran").exists())

    def test_arguments_after_double_dash_apply_to_all_roots(self):
        self.config.write_text('[tasks]\na="echo a"\nb="echo b"\n')
        for args in [
            ("a", "first", ":::", "b", "second", "--", "shared", "--flag"),
            ("a", ":::", "b", "--", "--help"),
            ("a", "--", "shared", ":::", "b"),
        ]:
            self.compare("run", "-j1", "-q", *args)
