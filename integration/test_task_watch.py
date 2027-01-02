"""Test watcher arguments, event lifetimes and task execution offline."""

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from bench.workloads import paired_env
from integration.task_case import TaskCase

WATCHER = r"""
import json, os, sys, time
args = sys.argv[1:]
with open(os.environ["WATCH_RECORD"], "w", encoding="utf-8") as output:
    json.dump({"argv":args, "pid":os.getpid(), "cwd":os.getcwd()}, output)
mode = os.environ.get("WATCH_MODE")
if mode == "run":
    argv = args[args.index("--") + 1:]
    os.execv(argv[0], argv)
if mode == "wait":
    time.sleep(5)
if mode == "change":
    print('{"tags":[{"kind":"path","absolute":"/not-a-command"}]}', flush=True)
    time.sleep(5)
if mode == "interrupt":
    sys.exit(130)
if mode == "reload":
    with open("mise.toml", "w") as output:
        output.write('[tasks.build]\nrun="echo changed"\n')
    print("{}")
"""


class WatchTasks(TaskCase):
    def setUp(self):
        super().setUp()
        self.config.write_text("""\
[tasks.default]
run = "echo default"
[tasks.build]
depends = ["lint"]
alias = "b"
sources = ["src/*.ts", "!src/excluded", "!@gitignore"]
run = "echo build"
[tasks.lint]
sources = ["config.toml", "!src/*.ts"]
watch = { no_vcs_ignore = true }
run = "echo lint"
""")
        self.record = self.root / "watch.json"
        self.env.update(
            PATH=f"{self.root}:{self.env['PATH']}", WATCH_RECORD=str(self.record)
        )
        watcher = self.root / "watchexec"
        watcher.write_text(f"#!{sys.executable}\n" + WATCHER)
        watcher.chmod(0o700)

    def invocation(self, *args, **kwargs):
        self.record.unlink(missing_ok=True)
        self.call("watch", *args, **kwargs)
        return json.loads(self.record.read_text())["argv"]

    def parts(self, args):
        split = args.index("--")
        return args[:split], args[split + 2 :]

    def test_canonical_names_patterns_default_and_dependency_skip(self):
        for args in [
            (),
            ("b",),
            ("b", "--skip-deps"),
            ("b", "-g", "override"),
            ("b", ":::", "lint", "--restart"),
            ("b", "arg", "--restart"),
        ]:
            with self.subTest(args=args):
                expected, commands = self.parts(
                    self.invocation(*args, binary=self.reference)
                )
                actual = self.invocation(*args)
                options, runs = self.parts(actual)
                self.assertEqual(commands, runs)
                self.assertEqual(expected, [v for v in options if v != "-n"])
                self.assertEqual(options[-1], "-n")
                self.assertEqual(Path(actual[actual.index("--") + 1]), self.native)
        options, _ = self.parts(self.invocation("b"))
        self.assertIn("--no-vcs-ignore", options)
        self.assertIn("src/excluded", options)
        self.assertEqual(options.count("src/*.ts"), 1)
        self.assertNotIn("!@gitignore", options)

    def test_paths_rebase_across_task_directories_and_parent_sources(self):
        (self.p / "pkg").mkdir()
        (self.p / "assets").mkdir()
        self.config.write_text("""\
[tasks.gen]
dir = "pkg"
sources = ["*.ts", "../assets/**/*.json", "!../**/*.tmp", '\\!literal']
run = "true"
""")
        args = ("gen",)
        before, _ = self.parts(self.invocation(*args, binary=self.reference))
        after, _ = self.parts(self.invocation(*args))
        self.assertEqual(before, after[:-1])
        self.assertIn("pkg/*.ts", after)
        self.assertIn("pkg/!literal", after)
        self.assertIn("assets/**/*.json", after)
        self.assertIn(str(self.p / "assets"), after)
        self.assertIn("**/*.tmp", after)
        self.call("watch", "--project-origin", "pkg", "gen", status=None)

    def test_task_arguments_are_never_shell_code(self):
        result = self.call(
            "watch",
            "--skip-deps",
            "b",
            "two words",
            "; touch bad",
            "$(touch bad2)",
            "--restart",
            WATCH_MODE="run",
        )
        self.assertEqual(
            result.stdout, "build two words ; touch bad $(touch bad2) --restart\n"
        )
        for name in ("bad", "bad2"):
            self.assertFalse((self.p / name).exists())

    def test_task_directory_and_profiles_survive_reexecution(self):
        (self.p / "mise.dev.toml").write_text('[tasks.env]\nrun="pwd"\n')
        child = self.p / "src"
        child.mkdir()
        result = self.call(
            "-C", str(child), "-E", "dev", "watch", "env", WATCH_MODE="run"
        )
        self.assertEqual(json.loads(self.record.read_text())["cwd"], str(child))
        self.assertEqual(result.stdout.strip(), str(self.p))

    def test_filter_options_and_event_only_mode(self):
        args = self.invocation(
            "--only-emit-events",
            "-w",
            "src",
            "-W",
            "docs",
            "-i",
            "tmp",
            "-e",
            "ts",
            "--poll=3s",
            "--debounce",
            "10ms",
            "-f",
            "README*",
            "--no-meta",
            "default",
        )
        self.assertNotIn("--", args)
        self.assertNotIn(str(self.native), args)
        for option, value in (
            ("--watch", "src"),
            ("--watch-non-recursive", "docs"),
            ("--ignore", "tmp"),
            ("--exts", "ts"),
            ("--poll", "3s"),
            ("--debounce", "10ms"),
            ("--filter", "README*"),
        ):
            self.assertEqual(args[args.index(option) + 1], value)
        self.assertIn("--no-meta", args)
        self.assertEqual(self.invocation("--manual", "missing"), ["--manual"])

    def test_once_reaps_the_watcher_propagates_status_and_reloads_sources(self):
        self.config.write_text("""\
[tasks.build]
run = 'echo "$RUNTIME"; exit 23'
""")
        for binary in [self.reference, self.native]:
            result = self.call(
                "watch",
                "build",
                "--once",
                "--watchexec-env",
                "RUNTIME=two words",
                WATCH_MODE="change",
                status=23,
                binary=binary,
            )
            self.assertEqual(result.stdout, "two words\n")
            event = json.loads(self.record.read_text())
            self.assertIn("--only-emit-events", event["argv"])
            with self.assertRaises(ProcessLookupError):
                os.kill(event["pid"], 0)
        self.assertEqual(
            self.call("watch", "--once", "build", WATCH_MODE="reload").stdout,
            "changed\n",
        )

    def test_once_empty_stream_interrupt_and_conflicts_do_not_run(self):
        self.config.write_text('[tasks]\ndefault="touch ran"\n')
        self.call("watch", "--once", status=1)
        self.call("watch", "--once", WATCH_MODE="interrupt", status=130)
        self.record.unlink()
        for bad in [
            "--restart",
            "--clear",
            "-n",
            "--only-emit-events",
            "--bell",
            "--notify",
        ]:
            self.call("watch", "--once", bad, WATCH_MODE="change", status=None)
        self.assertFalse((self.p / "ran").exists())
        self.assertFalse(self.record.exists())

    def test_preflight_rejects_unsupported_protections_and_unknown_tasks(self):
        self.config.write_text('[tasks.build]\nsandbox=true\nrun="touch ran"\n')
        for args in [
            ("build",),
            ("missing",),
            ("--watchexec-env", "INVALID KEY", "build"),
        ]:
            self.call("watch", *args, status=None)
        self.config.write_text('[tasks]\nbuild="touch ran"\n')
        self.call("watch", "build", status=None, MISE_TRUSTED_CONFIG_PATHS="")
        self.assertFalse(self.record.exists())
        self.assertFalse((self.p / "ran").exists())

    def test_interrupt_cancels_the_wait_without_starting_a_task(self):
        env = paired_env(self.env | {"WATCH_MODE": "wait"})
        self.config.write_text('[tasks]\ndefault="touch ran"\n')
        with subprocess.Popen(
            [self.native, "watch", "--once"],
            env=env,
            cwd=self.p,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        ) as proc:
            try:
                deadline = time.monotonic() + 3
                while (
                    not self.record.exists()
                    and time.monotonic() < deadline
                    and proc.poll() is None
                ):
                    time.sleep(0.01)
                self.assertTrue(self.record.exists())
                proc.send_signal(signal.SIGINT)
                proc.communicate(timeout=2)
                self.assertEqual(proc.returncode, 130)
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    proc.communicate(timeout=3)
        with self.assertRaises(ProcessLookupError):
            os.kill(json.loads(self.record.read_text())["pid"], 0)
        self.assertFalse((self.p / "ran").exists())
