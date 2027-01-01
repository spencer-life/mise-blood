"""Validate selected task metadata without executing commands or shell probes."""

import json

from integration.task_case import TaskCase


class TaskValidation(TaskCase):
    def setUp(self):
        super().setUp()
        self.config.write_text(
            """\
[tasks]
a = {depends=["missing"],run="touch marker",wait_for=["gone"],depends_post=["gone"]}
b = {run=[
    "",{parallel=[]},{task="ghost arg"},{tasks=["missing ok"]},
],dir="/definitely-missing-dir",shell="/absent -c",timeout="not-a-duration"}
c = {description="nothing"}
d = {run="echo d",alias=["dup","b"]}
e = {run="echo e",alias="dup"}
f = {run="echo f",timeout="1bogus"}
good = {run="touch marker",alias="ok",skip_if="touch marker"}
"""
        )

    def test_all_issues_and_filtered_results_match_the_reference(self):
        data = self.compare("tasks", "validate", "--json", status=1)
        report = json.loads(data)
        self.assertEqual(report["tasks_validated"], 7)
        self.assertEqual((report["errors"], report["warnings"]), (12, 3))
        self.compare("tasks", "validate", "--errors-only", "--json", status=1)
        self.compare("tasks", "validate", "a", "d", status=1)
        self.compare("tasks", "validate", "--json", "b", status=1)
        self.assertFalse((self.p / "marker").exists())

    def test_explicit_selection_also_accepts_aliases(self):
        self.compare("tasks", "validate", "ok", "--json")
        self.compare("tasks", "validate", "ok")
        self.compare("tasks", "validate", "ok", "good", "--json")
        self.assertFalse((self.p / "marker").exists())
        self.assertEqual(self.call("tasks", "validate", "absent", status=1).stdout, "")

    def test_file_paths_and_glob_syntax_are_checked_without_writing(self):
        self.config.write_text("""\
[tasks]
missing = {file="missing.sh"}
plain = {file="plain.sh"}
patterns = {sources=["a[","[z-a]","bad{","!missing["], outputs=["[x"],run="echo x"}
""")
        script = self.p / "plain.sh"
        script.write_text("#!/bin/sh\ntouch marker\n")
        script.chmod(0o600)
        self.compare("tasks", "validate", "--json", status=1)
        self.compare("tasks", "validate", "--errors-only", "--json", status=1)
        self.assertFalse((self.p / "marker").exists())
        self.assertEqual(script.stat().st_mode & 0o777, 0o600)

    def test_posix_warnings_can_be_filtered_without_changing_exit_status(self):
        self.config.write_text("""\
[tasks]
quoted = "echo 'literal' ${X:-fallback}"
escaped = 'echo "quote with spaces"'
slash = {shell="sh -c",run="echo 'quoted'"}
here = {run=["#!/bin/sh\\necho 'still quoted'"]}
warn = {run=["  ",{parallel=["echo yes",""]}]}
""")
        self.compare("tasks", "validate", "--json")
        self.compare("tasks", "validate", "quoted")
        data = self.compare("tasks", "validate", "--errors-only", "--json")
        self.assertEqual(json.loads(data)["issues"], [])

    def test_cycles_return_an_actionable_path_and_do_not_abort_other_checks(self):
        self.config.write_text("""\
[tasks]
a = {depends=["b"]}
b = {depends=["a"]}
c = {timeout="bad",run="touch marker"}
""")
        data = self.compare("tasks", "validate", "--json", status=1)
        self.assertEqual(json.loads(data)["errors"], 2)
        self.compare("tasks", "validate", "a", "--json", status=1)
        self.assertFalse((self.p / "marker").exists())

    def test_nested_cycle_and_bad_usage_are_reported_without_shell_execution(self):
        self.config.write_text("""\
[tasks]
a = {run=[{task="b"}]}
b = {run=[{task="a"}]}
c = {usage="unknown bad",run="touch marker"}
""")
        report = json.loads(self.call("tasks", "validate", "--json", status=1).stdout)
        self.assertEqual(
            [row["category"] for row in report["issues"]],
            ["circular-dependency", "usage-parse-error"],
        )
        self.assertFalse((self.p / "marker").exists())
