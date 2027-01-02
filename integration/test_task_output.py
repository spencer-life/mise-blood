"""Task output routing and private last-run logs in disposable project roots."""

import os
from pathlib import Path

from integration.task_case import TaskCase


class TaskOutput(TaskCase):
    def setUp(self):
        super().setUp()
        self.config.write_text("""\
[tasks]
one = {alias="first",run=["echo first; printf partial","echo next"]}
two = {run="echo second; printf err >&2",output="prefix"}
serial = {depends=["one"],run="echo last"}
group = {depends=["one","two"]}
failure = {run="echo failed >&2; exit 7"}
""")

    def path(self, name="one"):
        return Path(self.call("tasks", "log", name, "--path").stdout.strip())

    def streams(self, *args, **kw):
        before = self.call("run", *args, binary=self.reference, **kw)
        after = self.call("run", *args, **kw)
        self.assertEqual((before.stdout, before.stderr), (after.stdout, after.stderr))
        return after

    def test_prefix_mode_uses_canonical_labels_and_flushes_partial_lines(self):
        result = self.streams("-q", "--output=prefix", "first")
        self.assertEqual(result.stdout, "[one] first\n[one] partial\n[one] next\n")
        self.streams("-q", "serial")
        self.streams("-q", "two")
        self.streams("-q", "-o", "interleave", "two")
        self.streams("-q", "-o", "prefix", "failure", status=7)
        self.streams("-q", "two", MISE_TASK_OUTPUT="silent")
        for binary in (self.native, self.reference):
            p = self.call("run", "-q", "-j2", "group", binary=binary)
            self.assertCountEqual(
                p.stdout.splitlines(),
                ["[one] first", "[one] partial", "[one] next", "[two] second"],
            )
            self.assertEqual(p.stderr, "[two] err\n")
        self.assertIn("Finished in", self.call("run", "-o", "prefix", "one").stderr)
        self.assertNotIn(
            "Finished in",
            self.call("run", "--no-timings", "-o", "prefix", "one").stderr,
        )

    def test_task_silence_can_suppress_a_single_stream(self):
        self.config.write_text("""\
[settings.task]
output="prefix"
[tasks]
quiet = {run="echo out; echo err >&2", quiet=true}
out = {run="echo out; echo err >&2", silent="stdout"}
err = {run="echo out; echo err >&2", silent="stderr"}
both = {run="echo out; echo err >&2", silent=true}
""")
        self.compare("tasks", "--json")
        self.compare("tasks", "info", "out", "-J")
        for task in ("quiet", "out", "err", "both"):
            self.streams(task)
            self.streams("-o", "interleave", task)
        self.config.write_text('[tasks.bad]\nrun="touch marker"\nsilent="stdouterr"\n')
        self.call("run", "bad", status=None)
        self.assertFalse((self.p / "marker").exists())

    def test_task_logs_are_opt_in_private_and_last_only(self):
        path = self.path()
        self.assertEqual(path, self.path("first"))
        self.assertTrue(path.is_relative_to(self.root / "state" / "miseblood"))
        self.assertFalse(path.parent.exists())
        self.call("run", "-q", "-o", "prefix", "one")
        self.call("tasks", "log", "one", status=None)
        self.assertFalse(path.exists())
        self.env["MISE_TASK_LOGS"] = "1"
        self.compare("run", "-q", "-o", "prefix", "first")
        log = self.compare("tasks", "log", "one")
        self.assertEqual(
            log, "$ echo first; printf partial\nfirst\npartial\n$ echo next\nnext\n"
        )
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)
        self.call("run", "-n", "one")
        self.call("run", "one", MISE_TASK_SKIP="one")
        self.assertEqual(self.call("tasks", "log", "first").stdout, log)
        self.compare("run", "-q", "-o", "silent", "failure", status=7)
        self.assertIn("\nfailed\n", self.compare("tasks", "log", "failure"))
        self.compare("run", "-q", "-o", "interleave", "first")
        self.assertFalse(path.exists())
        self.call("tasks", "log", "one", status=None)

    def test_credentialed_urls_and_log_path_substitution(self):
        self.config.write_text("""\
[settings.task]
logs=true
output="prefix"
[tasks.one]
run="echo https://user:password@host.invalid/data"
""")
        self.compare("run", "-q", "one")
        log = self.compare("tasks", "log", "one")
        self.assertEqual(log.count("[redacted]"), 2)
        self.assertNotIn("password", log)
        path = self.path()
        target = self.root / "protected"
        target.write_text("sensitive")
        path.unlink()
        path.symlink_to(target)
        self.call("tasks", "log", "one", status=None)
        self.call("run", "one")
        self.call("run", "-o", "interleave", "one")
        self.assertTrue(path.is_symlink())
        self.assertEqual(target.read_text(), "sensitive")
        path.unlink()
        os.mkfifo(path)
        self.call("tasks", "log", "one", status=None)
        self.call("run", "one")
        self.assertTrue(path.is_fifo())

    def test_logs_retain_a_bounded_tail_and_do_not_deadlock(self):
        (self.p / "payload").write_bytes(
            (b"x" * 8192 + b"\n") * 600 + "final ∆".encode()
        )
        self.config.write_text('[tasks.one]\nrun="cat payload"\n')
        result = self.call("run", "-o", "silent", "one", MISE_TASK_LOGS="1")
        self.assertEqual(result.stdout + result.stderr, "")
        log = self.path().read_bytes()
        self.assertLessEqual(len(log), 4 * 1024 * 1024)
        self.assertIn(b"earlier bytes dropped", log[:128])
        self.assertTrue(log.decode().endswith("final ∆\n"))

    def test_cache_replay_respects_the_current_style(self):
        self.config.write_text("""\
[settings]
experimental=true
[tasks.one]
sources=["in"]
outputs=["out"]
cache={enabled=true}
run="echo ran >> count; echo out; echo err >&2; touch out"
""")
        (self.p / "in").write_text("data")
        for mode in ("interleave", "prefix", "silent"):
            result = self.call("run", "-q", "-o", mode, "one")
            prefix = "[one] " if mode == "prefix" else ""
            self.assertEqual(
                result.stdout, "" if mode == "silent" else f"{prefix}out\n"
            )
            self.assertEqual(
                result.stderr, "" if mode == "silent" else f"{prefix}err\n"
            )
        self.assertEqual((self.p / "count").read_text(), "ran\n")


class DeferredOutput(TaskCase):
    def setUp(self):
        super().setUp()
        self.config.write_text("""\
[tasks]
a = "echo a0; sleep .03; echo a1"
b = "echo b0; echo diagnostic >&2; echo b1"
c = {run="echo c",depends=["a","b"]}
fail = "echo start; echo reason >&2; exit 4"
nested = {run=["echo parent1",{task="a"},"echo parent2"]}
""")

    def paired(self, *args, **kw):
        before = self.call("run", *args, binary=self.reference, **kw)
        after = self.call("run", *args, **kw)
        self.assertEqual((after.stdout, after.stderr), (before.stdout, before.stderr))
        return after

    def test_keep_order_uses_creation_order_for_roots_dependencies_and_stages(self):
        self.paired("-q", "-o", "keep-order", "a", ":::", "b")
        out = self.paired("--no-timings", "-o", "keep-order", "c")
        self.assertTrue(out.stdout.startswith("[c] c\n[a] a0\n"))
        self.paired("-q", "-o", "keep-order", "nested")
        self.paired("-q", "-o", "keep-order", "fail", status=4)

    def test_keep_order_does_not_serialize_parallel_jobs(self):
        self.config.write_text("""\
[tasks]
a = "echo first; while test ! -f joined; do sleep .01; done; echo last"
b = "echo peer; touch joined"
""")
        out = self.call(
            "run", "-q", "-j2", "--timeout", "2s", "-o", "keep-order", "a", ":::", "b"
        )
        self.assertEqual(out.stdout, "[a] first\n[a] last\n[b] peer\n")

    def test_summary_suppresses_success_and_preserves_the_error_channels(self):
        self.paired("-q", "-o", "summary", "c")
        self.paired("--no-timings", "-o", "summary", "b")
        self.paired("-o", "summary", "fail", status=4)
        self.paired("-q", "-o", "summary", "fail", status=4)
        self.assertIn("[a] passed in", self.call("run", "-o", "summary", "a").stderr)
        self.assertIn("diagnostic", self.call("run", "-n", "-o", "summary", "b").stderr)

    def test_summary_preserves_the_first_line_and_a_bounded_tail(self):
        (self.p / "data").write_text("initial\n" + "α" * 60000 + "\nend\n")
        self.config.write_text('[tasks.x]\nrun="cat data; exit 1"\n')
        out = self.paired("-q", "-o", "summary", "x", status=1)
        self.assertTrue(out.stdout.startswith("[x] initial\n"))
        self.assertTrue(out.stdout.endswith("[x] end\n"))
        self.assertIn("last 64 KiB", out.stderr)

    def test_timed_and_replacing_modes(self):
        self.paired("-q", "-o", "timed", "b")
        self.paired("-q", "-o", "replacing", "b")
        output = self.call("run", "-o", "replacing", "b")
        self.assertEqual(output.stdout, "")
        self.assertIn("[b] b0", output.stderr)
        self.assertIn("diagnostic", output.stderr)
        self.config.write_text(
            '[tasks.progress]\nrun="echo old; echo latest; sleep 1.12; echo end"\n'
        )
        output = self.call("run", "-q", "-o", "timed", "progress")
        self.assertEqual(output.stdout, "[progress] latest\n")
