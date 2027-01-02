"""Post-task scheduling and dependency graph presentation."""

import json

from integration.task_case import TaskCase


class TaskCleanup(TaskCase):
    def test_full_tree_compact_and_dot_with_hidden_and_post_tasks(self):
        self.config.write_text("""\
[tasks]
base = "echo base"
left = {depends=["base"],run="echo left"}
right = {depends=["base"],run="echo right"}
hidden = {run="echo hidden",hide=true}
all = {depends=["left","right","hidden"],run="echo all",depends_post=["post"]}
post = "echo post"
""")
        for args in ((), ("--hidden",), ("hidden",), ("all",), ("left", "right")):
            self.compare("tasks", "deps", *args)
            self.compare("tasks", "deps", "--compact", *args)
        self.compare("tasks", "deps", "--dot", "all")
        self.compare("tasks", "deps", "--dot", "left", "right")

    def test_ordinary_and_post_invocations_have_distinct_identity(self):
        self.config.write_text("""\
[tasks]
check = "echo check"
build = {run="echo build",depends=["check"],depends_post=["check"]}
""")
        self.assertEqual(
            self.compare("run", "-q", "-j1", "build"), "check\nbuild\ncheck\n"
        )
        self.compare("tasks", "deps", "build")
        self.compare("tasks", "deps", "--dot", "build")
        plan = json.loads(self.call("run", "-n", "--json", "build").stdout)
        self.assertEqual(
            [row.get("phase") for row in plan["tasks"]], [None, None, "post"]
        )

    def test_cleanup_subtree_is_gated_by_parent_and_runs_even_on_error(self):
        self.config.write_text("""\
[tasks]
start = "echo start"
fail = {run=["echo enter","exit 9"],depends=["start"],depends_post=["clean"]}
clean = {run="echo clean",depends=["start"],depends_post=["finished"]}
finished = "echo finished"
""")
        out = self.compare("run", "-q", "-j1", "fail", status=9)
        self.assertEqual(out, "start\nenter\nstart\nclean\nfinished\n")
        self.assertEqual(
            self.compare("run", "-q", "--skip-deps", "fail", status=9), "enter\n"
        )

    def test_cleanup_needs_a_started_parent_and_successful_prerequisites(self):
        self.config.write_text("""\
[tasks]
bad = "exit 8"
unreached = {depends=["bad"],run="touch marker",depends_post=["clean"]}
failed = {run="exit 9",depends_post=["broken"]}
clean = "touch marker"
broken = {run="touch marker",depends=["bad"],depends_post=["clean"]}
""")
        for name, code in (("unreached", 8), ("failed", 9)):
            self.compare("run", "-q", name, status=code)
            self.assertFalse((self.p / "marker").exists())

    def test_nested_cleanup_does_not_resume_the_failed_task(self):
        self.config.write_text("""\
[tasks]
fail = {run="exit 7",depends_post=["cleanup"]}
cleanup = {run=["echo start",{task="finish"},"echo stop"]}
finish = "echo finish"
parent = {run=[{task="fail"},"touch marker"]}
""")
        out = self.call("run", "-q", "-j1", "parent", status=7).stdout
        self.assertEqual(out, "start\nfinish\nstop\n")
        self.assertFalse((self.p / "marker").exists())

    def test_parallel_failure_cancels_siblings_before_cleanup(self):
        self.config.write_text("""\
[tasks]
busy = {run="touch started; sleep 7; touch marker",depends_post=["clean"]}
bad = 'for i in $(seq 100); do test ! -f started || exit 17; sleep .01; done; exit 2'
clean = 'test -f started && echo stopped'
""")
        out = self.call("run", "-q", "-j2", "busy", ":::", "bad", status=17).stdout
        self.assertEqual(out, "[clean] stopped\n")
        self.assertFalse((self.p / "marker").exists())
