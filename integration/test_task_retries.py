"""Retries restart commands, preserving graph and deadline boundaries."""

from integration.task_case import TaskCase


class RetryTasks(TaskCase):
    def setUp(self):
        super().setUp()
        self.config.write_text("""\
[settings]
experimental = true
[tasks.dep]
run = "echo dep"
[tasks.retry]
depends = "dep"
retry = 1
skip_if = "echo checked >> probes; false"
run = [
  "echo first",
  "echo second; if test ! -f marker; then touch marker; exit 7; fi",
  "cat probes"
]
[tasks.fail]
run = "echo failed; exit 8"
retry = 3
[tasks.after]
depends = ["fail"]
run = "touch after"
""")

    def test_retry_restarts_all_commands_and_keeps_successful_prerequisites(self):
        for binary in (self.reference, self.native):
            result = self.call("run", "-q", "retry", binary=binary)
            self.assertEqual(
                result.stdout, "dep\nfirst\nsecond\nfirst\nsecond\nchecked\n"
            )
            self.assertIn("flaky", result.stderr)
            (self.p / "marker").unlink()
            (self.p / "probes").unlink()
        self.compare("tasks", "info", "retry", "-J")

    def test_exhaustion_and_cli_override_do_not_run_dependents(self):
        for flags, count in [((), 4), (("--retry", "1"), 2), (("--retry=0",), 1)]:
            result = self.compare("run", "-q", *flags, "after", status=8)
            self.assertEqual(result, "failed\n" * count)
            self.assertFalse((self.p / "after").exists())

    def test_nested_runs_do_not_replay_completed_child_tasks(self):
        self.config.write_text(
            self.config.read_text()
            + """\
[tasks.parent]
retry = 2
run = [{task="dep"}, "echo parent; exit 9"]
"""
        )
        self.assertEqual(self.compare("run", "-q", "parent", status=9), "dep\nparent\n")

    def test_dry_run_and_invalid_retry_counts_have_no_effects(self):
        self.call("run", "-n", "retry")
        for flags in [
            ("--retry", "-1"),
            ("--retry=4294967296",),
            ("--retry", "invalid"),
        ]:
            self.call("run", *flags, "retry", status=None)
        self.call("run", "retry", MISE_EXPERIMENTAL="0", status=None)
        self.assertFalse((self.p / "marker").exists())
        self.assertFalse((self.p / "probes").exists())

    def test_retry_keeps_only_the_passing_attempt_in_the_artifact(self):
        self.config.write_text("""\
[settings]
experimental = true
[tasks.try]
retry = 1
sources = ["input"]
outputs = []
cache = {enabled=true}
run = "if test ! -f marker; then touch marker; echo no; exit 2; fi; echo yes"
""")
        (self.p / "input").write_text("data")
        self.assertEqual(self.call("run", "-q", "try").stdout, "no\nyes\n")
        (self.p / "marker").unlink()
        self.assertEqual(self.call("run", "-q", "try").stdout, "yes\n")
        self.assertFalse((self.p / "marker").exists())

    def test_timeout_syntax_and_invalid_values(self):
        for value in (
            "1.5s",
            "1s 500ms",
            "1m60s",
            "PT2.0S",
            "3000000us",
            "1day",
            "1month",
        ):
            self.compare("run", "-q", "--timeout", value, "dep")
        for value in ("1.5", "1s1h", "10d2", "1e9", "0", "18446744073709551616s"):
            self.call("run", "--timeout", value, "retry", status=None)
        self.assertFalse((self.p / "marker").exists())

    def test_whole_deadline_is_not_reset_by_retries(self):
        self.config.write_text("""\
[settings]
experimental = true
[tasks.budget]
retry = 10
run = "echo started >> count; sleep .06; exit 4"
""")
        result = self.call("run", "--timeout=PT0.18S", "budget", status=1)
        self.assertIn("run timed out", result.stderr)
        self.assertLess(len((self.p / "count").read_text().splitlines()), 5)
