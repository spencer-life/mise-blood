"""Structured dependency selectors, identity, ordering, and metadata parity."""

import json

from integration.task_case import TaskCase


class TaskDependencies(TaskCase):
    def setUp(self):
        super().setUp()
        self.config.write_text("""\
[tasks]
a = {run="echo a:$O",tags=["x"]}
b = {run="echo b:$O",tags=["x"]}
all = {depends=[
    {task="a",args=["one two"],env={O="hi"}},
    {task="missing",optional=true},
    {tag="x"},
],run="echo done"}
""")

    def test_list_and_detail_serialize_all_dependency_shapes(self):
        for extra in (
            "",
            """\
[tasks.combo]
depends=["a 'hello there'", ["a","two words"], "X=foo a bar",{task="a",args=["x"]}]
wait_for=[{task="a", optional=false}]
depends_post=[{tag=["x","y"],task="b*",env={X="one",Y="two"}}]
""",
        ):
            if extra:
                self.config.write_text(self.config.read_text() + extra)
            self.compare("tasks", "--json")
            self.compare("tasks", "info", "combo" if extra else "all", "-J")

    def test_tag_selection_and_optional_no_match(self):
        self.assertEqual(
            self.compare("run", "-q", "-j1", "all"),
            "a:hi one two\na:\nb:\ndone\n",
        )
        self.compare("run", "-q", "--skip-deps", "all")
        self.compare("tasks", "validate")
        self.config.write_text(
            self.config.read_text()
            + """
[tasks.filtered]
depends = [
    {tag=["x","y"],task="a*"},
    {tag="absent",task="b*",optional=true},
    {tag="absent",optional=true},
]
"""
        )
        self.assertEqual(self.compare("run", "-q", "filtered"), "a:\n")

    def test_repeated_calls_deduplicate_by_name_arguments_and_env(self):
        self.config.write_text("""\
[tasks]
child = {env={O="default"},run="echo $O:$K"}
all = {depends=[
    "O=one K=two child a",
    {task="child",args=["a"],env={K="two", O="one"}},
    {task="child",args=["b"],env={O="ok"}},
    {task="child",args=["b"],env={O="different"}},
]}
""")
        after = self.call("run", "-q", "-j1", "all").stdout
        self.assertEqual(after, "one:two a\nok: b\ndifferent: b\n")
        plan = self.call("run", "--dry-run", "--json", "all").stdout
        self.assertNotIn("different", plan)
        self.assertEqual(len(json.loads(plan)["tasks"]), 4)

    def test_override_templates_use_the_declaring_project_once(self):
        self.config.write_text("""\
[env]
X = "outer value"
[tasks]
a = "echo a:$Y"
all = {env={X="inner"},depends=[
    {task="a",args=["{{env.X}}"],env={Y="{{env.X}}"}},
]}
""")
        self.assertEqual(
            self.compare("run", "-q", "all"), "a:outer value outer value\n"
        )

    def test_wait_only_orders_selected_calls_and_posts_follow_parent(self):
        self.config.write_text("""\
[tasks]
first = "echo first"
last = {run="echo last", wait_for=[{task="first"}]}
post = "echo post:$FLAG"
all = {depends=["last","first"],depends_post=[{task="post",env={FLAG="yes"}}]}
""")
        self.assertEqual(self.compare("run", "-q", "last"), "last\n")
        self.assertEqual(self.compare("run", "-q", "all"), "first\nlast\npost:yes\n")

    def test_invalid_metadata_and_required_tag_misses_abort_before_launch(self):
        for bad in (
            "{tag='missing'}",
            "{task='good',tag=['missing']}",
            "{task='typo',optional='true'}",
            "{task='good',args='oops'}",
            "{task='good',env={MODE=1}}",
            "{optional=true}",
            "{tag=[]}",
            "{task='good',unknown=true}",
            '"KEY=a OTHER=b"',
        ):
            with self.subTest(bad=bad):
                self.config.write_text(f"""\
[tasks]
good = 'touch bad'
all = {{depends=['good',{bad}]}}
""")
                self.call("run", "all", status=None)
                self.assertFalse((self.p / "bad").exists())
