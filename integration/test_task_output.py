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
