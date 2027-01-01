"""Ordered run entries share the scheduler, including on a single job slot."""

import json
import os
import time

from integration.task_case import TaskCase


class TaskEntries(TaskCase):
    def setUp(self):
        super().setUp()
        self.config.write_text("""\
[task_templates.workflow]
env.PARENT = "outer"
[tasks]
prep = "echo prep:$PARENT"
test={alias="t",depends=["prep"],run="echo test:$PARENT:$MODE", env={MODE="inner"} }
finish = "echo finish"
[tasks.check]
extends = "workflow"
run = [
  "echo start",
  {task="t"},
  {task="test",args=["alpha beta","gamma"]},
  {task="test",env={MODE="override"}},
  {task="test"},
  {task="finish"},
  "echo end",
]
""")

    def test_structure_survives_listing_details_inheritance_and_validation(self):
        self.compare("tasks", "--json")
        self.compare("tasks", "info", "check", "--json")
        self.compare("tasks", "deps", "check")
        self.compare("tasks", "validate")

    def test_in_order_shared_prerequisites_overrides_and_arguments(self):
        out = self.compare("run", "-j1", "-q", "check", "tail")
        self.assertEqual(
            out.splitlines(),
            [
                "start",
                "prep:outer",
                "test:outer:inner",
                "test:outer:inner alpha beta gamma",
                "test:outer:override",
                "finish",
                "end tail",
            ],
        )
        self.compare("run", "-j2", "-q", "--skip-deps", "check")
        self.compare("run", "-j1", "-q", "check", MISE_TASK_SKIP="test")
        self.compare("run", "-j1", "-q", "check", MISE_TASK_SKIP="check")

    def test_shorthand_and_sequential_calls_prune_explicit_dependencies(self):
        self.config.write_text("""\
[tasks]
build = 'echo build'
suite = {depends=['build'],run='echo test'}
stage = {depends=['build'],run=[{task='suite'},{task='build'},{task='suite'}]}
outer = [{task='stage'}]
final = {run={task='outer'}}
""")
        self.assertEqual(self.compare("run", "-q", "-j1", "final"), "build\ntest\n")
        self.compare("tasks", "--json")

    def test_arguments_remain_data_and_do_not_become_shell_source(self):
        self.config.write_text("""\
[env]
LABEL = "target"
[tasks]
target = 'printf "<%s>\\n"'
invoke = {run=[
  {task="{{env.LABEL}}",args=["{{env.LABEL}}","two words","$(touch marker)","a;b"]},
]}
""")
        out = self.call("run", "-q", "invoke").stdout
        self.assertEqual(
            out.splitlines(), ["<target>", "<two words>", "<$(touch marker)>", "<a;b>"]
        )
        self.assertFalse((self.p / "marker").exists())

    def test_checks_apply_before_all_scripts_and_nested_tasks(self):
        self.config.write_text("""\
[tasks]
child = 'echo child'
conditional = {skip_if="true",run=[{task="child"}]}
fresh = {sources=["in"],outputs=["out"],run=[{task="child"}]}
""")
        for path in ("in", "out"):
            (self.p / path).touch()
        now = time.time()
        os.utime(self.p / "out", (now + 60, now + 60))
        for name in ("conditional", "fresh"):
            self.assertEqual(self.call("run", "-q", name).stdout, "")
            self.assertEqual(self.call("run", "-q", "--force", name).stdout, "child\n")

    def test_nested_groups_wait_for_parallel_tasks_and_scripts(self):
        self.config.write_text("""\
[tasks]
left = 'test -f started && touch left'
right = 'test -f started && touch right'
all = {run=[
  'touch started',
  {tasks=['left','right']},
  'test -f left && test -f right && touch both',
  {parallel=['test -f both && touch first','test -f both && touch second']},
  'test -f first && test -f second && echo complete',
]}
""")
        for jobs in ("-j1", "-j2"):
            self.assertEqual(self.call("run", jobs, "-q", "all").stdout, "complete\n")
            for name in ("started", "left", "right", "both", "first", "second"):
                (self.p / name).unlink()

    def test_single_shared_job_limit_and_concurrent_refill(self):
        self.config.write_text("""\
[tasks]
a = 'touch a; for i in $(seq 1 100); do test ! -f b || exit 0; sleep .01; done; exit 1'
b = 'touch b; for i in $(seq 1 100); do test ! -f a || exit 0; sleep .01; done; exit 1'
group = {run=[{tasks=["a","b"]},"echo done"]}
""")
        self.assertEqual(self.call("run", "-q", "-j2", "group").stdout, "done\n")

    def test_plan_contains_structural_steps_and_only_public_task_names(self):
        self.config.write_text("""\
[tasks]
base = "touch marker"
nested = {depends=["base"],run="touch marker"}
dispatch = {skip_if="touch marker",run=[
  "touch marker",
  {task="nested",args=["private-argv"],env={SECRET="private-override"}},
  {parallel=["touch marker","touch other"]},
  "touch marker",
]}
""")
        data = self.call("run", "--dry-run", "--json", "dispatch").stdout
        self.assertNotIn("private", data)
        self.assertNotIn("marker", data)
        self.assertNotIn("SECRET", data)
        plan = json.loads(data)
        self.assertEqual(plan["roots"], [0])
        parent, base, nested = plan["tasks"]
        self.assertEqual(parent["checks"], ["skip_if"])
        self.assertEqual(
            parent["steps"],
            [
                {"kind": "script"},
                {"kind": "task", "tasks": [base["id"], nested["id"]]},
                {"kind": "parallel", "commands": 2},
                {"kind": "script"},
            ],
        )
        self.assertEqual(nested["argument_count"], 1)
        self.assertEqual(nested["depends_on"], [base["id"]])
        self.call("run", "-n", "dispatch")
        self.assertFalse((self.p / "marker").exists())
        self.assertFalse((self.p / "other").exists())

    def test_nested_failure_prevents_following_scripts_until_keep_going(self):
        self.config.write_text("""\
[tasks]
fail = "exit 23"
all = {run=["echo before",{task="fail"},"echo after"]}
""")
        for extra in ([], ["--continue-on-error"]):
            self.compare("run", "-j1", "-q", *extra, "all", status=23)

    def test_invalid_late_entry_and_cycles_fail_before_any_execution(self):
        for problem in (
            "{task='absent'}",
            "{task='all'}",
            "{task='middle'}",
            "{tasks=['good','absent']}",
            "{task='good',args='oops'}",
            "{task='good',env={X=false}}",
            "{task='good',unsafe=true}",
        ):
            with self.subTest(problem=problem):
                self.config.write_text(f"""\
[tasks]
good = 'touch marker'
middle = {{run=[{{task='all'}}]}}
all = {{run=['touch marker',{{task='good'}},{problem}]}}
""")
                self.call("tasks", "validate", status=None)
                self.call("run", "all", status=None)
                self.assertFalse((self.p / "marker").exists())
                self.assertEqual(
                    self.call("run", "-n", "--json", "all", status=None).stdout, ""
                )
