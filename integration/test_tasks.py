"""Exercise argument boundaries, graph execution and isolated project scopes."""

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from bench.workloads import Fixture, paired_env

ROOT = Path(__file__).resolve().parents[1]
PROBE = """[tasks]
probe = 'echo ran >> marker'
second = 'echo second >> marker'
"""


class NativeTasks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.blood = Path(os.getenv("MISEBLOOD_BIN", ROOT / "build/miseblood")).resolve()
        cls.rust = Path(shutil.which(os.getenv("MISE_ORIGINAL_BIN", "mise"))).resolve()
        if cls.blood.samefile(cls.rust):
            raise ValueError("Two distinct executables are required")

    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="mise-tasks-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        fixture = Fixture(self.root, "empty")
        self.env, self.p = fixture.env, fixture.project
        self.config = self.p / "mise.toml"
        self.marker = self.p / "marker"
        self.config.write_text(PROBE)

    def call(self, *args, binary=None, status=0, **env):
        result = subprocess.run(
            [binary or self.blood, *args],
            env=paired_env(
                {k: v for k, v in (self.env | env).items() if v is not None}
            ),
            cwd=self.p,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
        if status is None:
            self.assertGreater(result.returncode, 0, args)
        else:
            self.assertEqual(result.returncode, status, (args, result.stderr))
        return result

    def compare(self, *args, **kwargs):
        before = self.call(*args, binary=self.rust, **kwargs).stdout
        after = self.call(*args, **kwargs).stdout
        if "--json" in args:
            self.assertEqual(json.loads(before), json.loads(after), args)
        else:
            self.assertEqual(before, after, args)
        return after

    def test_task_config_defaults_apply_to_inline_tasks_in_the_same_root(self):
        self.config.write_text("""\
[task_config]
shell = "env -u BASH_ENV bash --noprofile --norc -euo pipefail -c"
dir = "sub"
[tasks]
who = 'test -n "$BASH_VERSION" && pwd'
explicit = { run = "pwd", shell = "sh -c", dir = "." }
pipe = "false | true"
""")
        folder = self.p / "sub"
        folder.mkdir()
        scripts = self.p / "mise-tasks"
        scripts.mkdir()
        file = scripts / "check"
        file.write_text('#!/bin/sh\necho "file:$#:$1"\n')
        file.chmod(0o755)
        self.compare("tasks", "--json")
        self.assertEqual(self.compare("run", "-q", "who").strip(), str(folder))
        self.assertEqual(self.compare("run", "-q", "explicit").strip(), str(self.p))
        self.assertEqual(self.compare("run", "-q", "check", "a b"), "file:1:a b\n")
        for binary in (self.rust, self.blood):
            self.call("run", "-q", "pipe", binary=binary, status=1)
        (folder / "mise.toml").write_text('[tasks]\nchild = "pwd"\n')
        inner = json.loads(self.compare("-C", str(folder), "tasks", "--json"))
        self.assertIsNone(next(row["shell"] for row in inner if row["name"] == "child"))

    def test_task_metadata_preserves_the_configured_directory_spelling(self):
        paths = [
            ".",
            "./sub",
            "sub/",
            "sub/../sub",
            "sub//part",
            "",
            "~/sub",
            "{{config_root}}/./sub",
            "/path/../a",
        ]
        self.config.write_text(
            "[tasks]\n"
            + "".join(
                f'task{i} = {{run="true", dir="{path}"}}\n'
                for i, path in enumerate(paths)
            )
        )
        self.compare("tasks", "--json")

    def test_task_config_override_shell_keeps_file_execution_direct(self):
        self.config.write_text(
            '[task_config]\nshell="bash -c"\n[tasks]\nprobe="echo inline"\n'
        )
        (self.p / "mise.local.toml").write_text('[task_config]\nshell="false -c"\n')
        scripts = self.p / "mise-tasks"
        scripts.mkdir()
        task = scripts / "direct"
        task.write_text("#!/bin/sh\necho direct\n")
        task.chmod(0o755)
        self.compare("tasks", "--json")
        self.assertEqual(self.compare("run", "-q", "direct"), "direct\n")
        for binary in (self.rust, self.blood):
            self.call("run", "-q", "probe", binary=binary, status=1)

    def test_nested_task_runs_the_same_binary_without_path_lookup(self):
        self.config.write_text(
            """[tasks]
who = 'printf "%s\\n" "$MISEBLOOD_EXE"; "$MISEBLOOD_EXE" --version'
"""
        )
        output = self.call("run", "-q", "who", MISEBLOOD_EXE="/foreign").stdout
        self.assertEqual(output, str(self.blood) + "\n" + self.call("--version").stdout)

    def test_inherited_grants_are_hidden_from_tasks_but_not_explicit_exec(self):
        shell = (
            'printf "%s" "${COVERED-none}|${__MISE_FISH_SECRET_1-none}|'
            '${__MISE_SECRET_KEYS-none}|${PUBLIC-none}"'
        )
        self.config.write_text(
            f"[tasks.probe]\nrun = '{shell}'\n"
            """skip_if = 'test -n "$COVERED$__MISE_FISH_SECRET_1"'\n"""
        )
        env = {
            "__MISE_SECRET_KEYS": "COVERED",
            "COVERED": "sample",
            "__MISE_FISH_SECRET_1": "copy",
            "PUBLIC": "visible",
        }
        self.assertEqual(
            self.compare("run", "-q", "probe", **env), "none|none|none|visible"
        )
        self.assertEqual(
            self.compare("exec", "--", "/bin/sh", "-c", shell, **env),
            "sample|copy|COVERED|visible",
        )
        self.config.write_text('[env]\nLABEL="{{ env.COVERED }}"\n')
        for args in (("env", "--json"), ("exec", "--", "/bin/true")):
            result = self.call(*args, status=None, **env)
            self.assertNotIn("sample", result.stderr + result.stdout)

    def test_markers_cannot_hide_safety_configuration(self):
        self.config.write_text(PROBE)
        result = self.call(
            "run",
            "-q",
            "probe",
            status=None,
            __MISE_SECRET_KEYS="MISE_SANDBOX",
            MISE_SANDBOX="1",
        )
        self.assertIn("conflicts", result.stderr)
        self.assertFalse(self.marker.exists())

    def test_untrusted_task_diagnostics_and_failing_paths_are_one_line(self):
        name = "item\x1b[0m\u009b\u202e"
        visible = r"item\x1b[0m\u{009b}\u{202e}"
        self.config.write_text(f"[tasks.root]\ndepends=[{json.dumps(name)}]\n")
        del self.env["MISE_TRUSTED_CONFIG_PATHS"]
        for args in [
            ("tasks", "info", name),
            ("tasks", "deps", "root"),
            ("tasks", "validate"),
            ("run", name, "--help"),
            ("-C", name, "tasks"),
        ]:
            result = self.call(*args, status=1)
            self.assertEqual(result.stdout, "")
            self.assertEqual(len(result.stderr.splitlines()), 1)
            self.assertIn(visible, result.stderr)
        quoted = json.dumps(name)
        self.config.write_text(f"[tasks.{quoted}]\ndepends=[{quoted}]\n")
        result = self.call("tasks", "validate", status=1)
        self.assertEqual(result.stderr, f"miseblood: dependency cycle at {visible}\n")

    def test_history_escapes_control_characters_in_table_output(self):
        self.call("run", "-q", "probe", binary=self.rust)
        (record,) = (Path(self.env["MISE_STATE_DIR"]) / "task-history").rglob("*.json")
        data = json.loads(record.read_text())
        name = "one\ttwo\nthree\x1b[31m"
        data["runs"][0]["task"] = name
        digest = hashlib.sha256(name.encode()).hexdigest()[:16]
        record.with_name(digest + ".json").write_text(json.dumps(data))
        text = self.call("tasks", "history", "--summary").stdout
        self.assertEqual(len(text.splitlines()), 2)
        self.assertNotIn("\t", text)
        self.assertNotIn("\x1b", text)
        rows = json.loads(self.call("tasks", "history", "--summary", "--json").stdout)
        self.assertIn(name, [row["task"] for row in rows])

    def test_history_summaries_are_read_only_and_skip_bad_records(self):
        self.config.write_text(
            '[tasks.work]\nalias="w"\nrun="echo work"\n'
            '[tasks.done]\ndepends=["work"]\nrun="echo done"\n'
        )
        self.compare("tasks", "info", "done", "--json")
        self.compare("tasks", "history", "--summary", "--json")
        self.call("run", "-q", "work", "private-test", binary=self.rust)
        history = Path(self.env["MISE_STATE_DIR"]) / "task-history"
        (record,) = history.rglob("*.json")
        saved = record.read_bytes()
        modified = record.stat().st_mtime_ns
        summary = self.compare("tasks", "history", "--summary", "--json")
        self.assertNotIn("private-test", summary)
        self.assertEqual(json.loads(summary)[0]["runs"], 1)
        self.compare("tasks", "history", "w", "--summary", "--json")
        self.compare("tasks", "--json")
        self.compare("tasks", "info", "work", "--json")
        self.assertEqual(record.read_bytes(), saved)
        self.assertEqual(record.stat().st_mtime_ns, modified)
        record.write_text("{")
        self.assertEqual(
            json.loads(self.call("tasks", "history", "-s", "-J").stdout), []
        )
        self.compare("tasks", "--json")
        record.unlink()
        self.compare("tasks", "--json")

    def test_run_timings_report_each_completed_task_once(self):
        self.config.write_text(
            '[tasks.start]\nrun=["echo 1", "echo 2"]\n'
            '[tasks.end]\ndepends=["start"]\nrun="echo 3"\n'
            '[tasks.fail]\nrun="exit 7"\n'
        )
        for binary in (self.rust, self.blood):
            result = self.call(
                "run", "--timings", "-q", "-j", "1", "end", binary=binary
            )
            self.assertEqual(result.stdout, "1\n2\n3\n")
            lines = result.stderr.splitlines()
            self.assertEqual(len(lines), 2, result.stderr)
            for name, line in zip(("start", "end"), lines, strict=True):
                self.assertRegex(
                    line, rf"^\[{name}\] Finished in [\d.]+(?:ns|µs|ms|s)$"
                )
            off = self.call(
                "run",
                "-q",
                "--no-timings",
                "start",
                MISE_TASK_TIMINGS="true",
                binary=binary,
            )
            self.assertEqual(off.stderr, "")
            failed = self.call(
                "run", "--timings", "-q", "fail", binary=binary, status=7
            )
            self.assertNotIn("Finished in", failed.stderr)

    def test_verbose_option_does_not_short_circuit_execution(self):
        self.config.write_text('[tasks]\nprobe="echo ran"\n')
        for args in (
            ("-v", "run", "probe"),
            ("run", "-v", "probe"),
            ("run", "--verbose", "probe"),
            ("-vv", "probe"),
            ("--version", "run", "probe"),
            ("-V", "run", "probe"),
        ):
            self.assertEqual(self.compare(*args), "ran\n")
        for arg in ("-V", "-v", "--version"):
            self.assertIn("miseblood ", self.call(arg).stdout)
        self.call("run", "-V", "probe", status=None)

    def test_topic_help_precedes_project_loading_without_stealing_child_flags(self):
        self.config.write_text("[invalid")
        for name, flag in [
            ("install", "--locked"),
            ("run", "--skip-deps"),
            ("tasks", "history"),
            ("config", "config unset"),
            ("exec", "COMMAND"),
            ("trust", "--show"),
            ("activate", "--shims"),
            ("env", "--dotenv"),
        ]:
            help_text = self.call("help", name).stdout
            self.assertIn(f"Usage: miseblood {name}", help_text)
            self.assertIn(flag, help_text)
            for option in ["--help", "-h"]:
                self.assertEqual(self.call(name, option).stdout, help_text)
        self.assertEqual(
            # Host printf implementations disagree on an argument named --help.
            self.call(
                "--no-config",
                "exec",
                "--",
                "/bin/sh",
                "-c",
                'printf "%s" "$1"',
                "child",
                "--help",
            ).stdout,
            "--help",
        )
        self.assertEqual(self.config.read_text(), "[invalid")

    def test_help_is_read_only_and_double_dash_stops_parsing(self):
        self.config.write_text(PROBE + "args = \"printf '<%s>\\\\n'\"\n")
        for flag in ("-h", "--help"):
            self.assertIn("Usage", self.call("run", "probe", "a", flag).stdout)
        self.call("run", "probe", ":::", "second", "--help")
        quoted = self.call(
            "run", "-q", "args", "leading", "--", "--help", ":::", "probe"
        )
        self.assertEqual(quoted.stdout, "<leading>\n<--help>\n<:::>\n<probe>\n")
        self.assertFalse(self.marker.exists())

    def test_task_args_never_become_shell_code(self):
        self.config.write_text("[tasks]\nshow = \"printf '<%s>\\\\n'\"\n")
        args = [
            "a b",
            "",
            "'quoted'",
            "☃",
            "$(touch marker)",
            "; touch marker",
            "$HOME",
        ]
        out = self.call("run", "-q", "show", "--", *args).stdout
        self.assertEqual(out, "".join(f"<{s}>\n" for s in args))
        self.assertFalse(self.marker.exists())

    def test_dependency_arguments_are_literal_and_support_array_form(self):
        self.config.write_text("""[tasks]
show = "printf '<%s>\\\\n'"
a = {depends = ["show 'one two' three"]}
b = {depends = [["show", "one two", "next"]]}
""")
        self.assertEqual(self.compare("run", "-q", "a"), "<one two>\n<three>\n")
        self.assertEqual(self.compare("run", "-q", "b"), "<one two>\n<next>\n")

    def test_builtin_collision_and_explicit_names(self):
        self.config.write_text(
            PROBE
            + """install = "touch marker"
version = "echo local-version"
help = "echo local-help"
default = "echo default-task"
"""
        )
        self.call("install")
        self.assertFalse(self.marker.exists())
        for name in ("help", "version"):
            self.assertEqual(self.call("run", "-q", name).stdout, f"local-{name}\n")
        self.assertEqual(self.compare("run", "-q"), "default-task\n")

    def test_no_config_prevents_discovery_and_changes(self):
        self.config.write_text('[env]\nLEAK="value"\n' + PROBE)
        global_file = Path(self.env["MISE_CONFIG_DIR"]) / "config.toml"
        global_file.write_text('[env]\nGLOBAL_VAR="secret"\n')
        for flags, env in ((["--no-config"], {}), ([], {"MISE_NO_CONFIG": "1"})):
            self.compare(*flags, "env", "--json", **env)
            self.compare(*flags, "config", "ls", "--json", **env)
            self.compare(*flags, "tasks", "--json", **env)
            self.compare(
                *flags, "exec", "--", "sh", "-c", 'echo "$LEAK:$GLOBAL_VAR"', **env
            )
            self.call(*flags, "run", "probe", status=None, **env)
            self.call(*flags, "set", "LEAK=changed", status=None, **env)
        self.assertFalse(self.marker.exists())
        self.assertNotIn("changed", self.config.read_text())
        self.config.write_text("broken = [")
        result = self.call("env", "--json", MISE_NO_CONFIG="true")
        self.assertEqual(json.loads(result.stdout), {"PATH": self.env["PATH"]})
        self.call("env", "--json", MISE_NO_CONFIG="0", status=None)

    def test_exec_preserves_pid_after_directory_change(self):
        # A supervisor must be able to signal the command through the same
        # process ID, including when the user supplied -C.
        sub = self.p / "sub"
        sub.mkdir()
        with subprocess.Popen(
            [self.blood, "-C", "sub", "exec", "--", "sh", "-c", 'echo "$$"; pwd'],
            env=paired_env(self.env),
            cwd=self.p,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        ) as process:
            stdout, stderr = process.communicate(timeout=5)
            self.assertEqual(process.returncode, 0, stderr)
            self.assertEqual(stdout.splitlines(), [str(process.pid), str(sub)])

    def test_invalid_exec_requires_delimiter_and_command(self):
        for args in (("/usr/bin/touch", "marker"), ("--",), ()):
            self.call("exec", *args, status=2)
        self.assertFalse(self.marker.exists())
        self.compare("exec", "--", "/bin/sh", "-c", "exit 9", status=9)
        self.call("exec", "--", "missing-command", status=127)

    def test_shell_fails_early_and_propagates_status(self):
        self.config.write_text("""[tasks]
fail = "false; touch marker"
explicit = "exit 42"
later = { depends = ["explicit"], run = "touch marker" }
""")
        self.call("run", "-q", "fail", status=1)
        self.call("run", "-q", "later", status=42)
        self.assertFalse(self.marker.exists())
        self.call("run", "-q", "-s", "sh -c", "fail")
        self.assertTrue(self.marker.exists())

    def test_cycles_unknown_dependencies_and_malformed_toml_are_atomic(self):
        for extra in (
            'a = { depends = ["probe","b"] }\nb = { depends = ["a"] }\n',
            'a = { depends = ["probe","missing"] }\n',
            'a = { depends = ["probe"], run = "echo {{ unknown() }}" }\n',
            'a = { depends = ["probe"], run = ',
        ):
            self.config.write_text(PROBE + extra)
            self.call("run", "a", status=None)
            self.assertFalse(self.marker.exists())

    def test_skipped_vertices_preserve_order_without_starting_their_commands(self):
        tasks = """[tasks]
prepare = "echo first"
finish = "echo last"
[tasks.work]
alias = "w"
depends = ["prepare"]
depends_post = ["finish"]
run = "echo middle"
"""
        for config, env in (
            ("", {"MISE_TASK_SKIP": "work"}),
            ("", {"MISE_TASK_SKIP": "other, work"}),
            ('[settings.task]\nskip=["work"]\n', {}),
            ('[settings]\ntask_skip=["work"]\n', {}),
            ('[settings.task]\nskip=["prepare"]\n', {"MISE_TASK_SKIP": "work"}),
            (
                "[settings.task]\nskip_depends=true\n",
                {"MISE_TASK_SKIP": "work", "MISE_TASK_SKIP_DEPENDS": "0"},
            ),
        ):
            with self.subTest(config=config, env=env):
                self.config.write_text(config + tasks)
                self.assertEqual(
                    self.compare("run", "-q", "--force", "w", **env),
                    "first\nlast\n",
                )
        self.config.write_text(tasks)
        self.compare("run", "-q", "w", MISE_TASK_SKIP="w")
        self.compare("run", "-q", "w", MISE_TASK_SKIP="prepare,finish")
        self.compare("run", "-q", "w", MISE_TASK_SKIP_DEPENDS="1")
        self.config.write_text(
            tasks
            + """skip_if = "touch marker"
usage = 'arg "<required>"'
"""
        )
        self.compare("run", "-q", "w", MISE_TASK_SKIP="work")
        self.assertFalse(self.marker.exists())
        self.config.write_text('[settings.task]\nskip="work"\n' + tasks)
        self.compare("run", "-q", "work", status=1)

    def test_whole_run_timeout_covers_multiple_commands_and_other_workers(self):
        tasks = """[tasks]
first = ["sleep 0.12", "sleep 0.12; echo late >> marker"]
second = "sleep 0.25; echo late >> marker"
fast = "echo done"
"""
        for cfg, flags, env in (
            ("", ["--timeout", "180ms"], {}),
            ("", [], {"MISE_TASK_TIMEOUT": "180ms"}),
            ('[settings.task]\ntimeout="180ms"\n', [], {}),
        ):
            with self.subTest(cfg=cfg, env=env, flags=flags):
                self.config.write_text(cfg + tasks)
                for binary in (self.rust, self.blood):
                    result = self.call(
                        "run",
                        "-q",
                        *flags,
                        "-c",
                        "-j",
                        "2",
                        "first",
                        ":::",
                        "second",
                        status=1,
                        binary=binary,
                        **env,
                    )
                    self.assertIn("timed out", result.stderr)
        self.compare("run", "-q", "--timeout=2s", "fast", MISE_TASK_TIMEOUT="1ms")
        self.assertFalse(self.marker.exists())

    def test_task_quiet_hides_commands_but_keeps_program_output(self):
        for cfg, env in (
            ("", {"MISE_TASK_QUIET": "true"}),
            ("[settings.task]\nquiet=true\n", {}),
        ):
            self.config.write_text(cfg + '[tasks]\nshow="echo output"\n')
            for binary in (self.rust, self.blood):
                result = self.call("run", "show", binary=binary, **env)
                self.assertEqual(result.stdout, "output\n")
                self.assertEqual(result.stderr, "")

    def test_freshness_settings_can_treat_equal_times_as_fresh(self):
        tasks = """[tasks.build]
sources = ["input"]
outputs = ["output"]
run = "touch marker"
"""
        # Rust persists metadata snapshots by task name. Keep one identity
        # per test so changing the config cannot invalidate an earlier snapshot.
        for task, cfg, env in (
            ("first", "", {"MISE_TASK_SOURCE_FRESHNESS_EQUAL_MTIME_IS_FRESH": "true"}),
            (
                "build",
                "[settings.task]\nsource_freshness_equal_mtime_is_fresh=true\n",
                {},
            ),
        ):
            self.config.write_text(cfg + tasks.replace("tasks.build", f"tasks.{task}"))
            stamp = self.config.stat().st_mtime_ns + 5_000_000_000
            for name in ("input", "output"):
                path = self.p / name
                path.touch()
                os.utime(path, ns=(stamp, stamp))
            self.compare("run", "-q", task, **env)
            self.assertFalse(self.marker.exists())
        # Content mode needs a successful baseline before it can skip a task,
        # even when an existing output has the same timestamp as its source.
        self.call("run", "-q", "build", MISE_TASK_SOURCE_FRESHNESS_HASH_CONTENTS="true")
        self.assertTrue(self.marker.exists())
        self.marker.unlink()
        self.call("run", "-q", "build", MISE_TASK_SOURCE_FRESHNESS_HASH_CONTENTS="true")
        self.assertFalse(self.marker.exists())

    def test_skip_names_are_literal_even_when_run_accepts_globs_and_aliases(self):
        self.config.write_text("""[tasks."deploy:build"]
alias = "ship"
run = "echo selected"
""")
        for pattern in ("deploy:*", "deploy:build", "ship", "*"):
            with self.subTest(pattern=pattern):
                expected = "" if pattern == "deploy:build" else "selected\n"
                self.assertEqual(
                    self.compare("run", "-q", "ship", MISE_TASK_SKIP=pattern), expected
                )
        self.config.write_text(
            '[settings.task]\nskip=["deploy:*"]\n' + self.config.read_text()
        )
        self.assertEqual(self.compare("run", "-q", "deploy:*"), "selected\n")

    def test_file_skip_uses_full_name_before_probes_or_argument_preparation(self):
        folder = self.p / "mise-tasks/deploy"
        folder.mkdir(parents=True)
        task = folder / "check.sh"
        task.write_text("#!/bin/sh\n#MISE skip_if='touch marker; false'\necho file\n")
        task.chmod(0o700)
        for arg in ("deploy:check", "deploy:check.sh", "deploy:*"):
            with self.subTest(arg=arg):
                self.assertEqual(
                    self.compare("run", "-q", arg, MISE_TASK_SKIP="deploy:check.sh"), ""
                )
                self.assertFalse(self.marker.exists())
        self.assertEqual(
            self.compare("run", "-q", "deploy:check", MISE_TASK_SKIP="deploy:check"),
            "file\n",
        )
        self.marker.unlink()
        self.config.write_text('[settings.task]\nskip=["deploy:check.sh"]\n')
        task.write_text('#!/bin/sh\n#USAGE arg "<value>"\ntouch marker\n')
        self.assertEqual(self.compare("run", "-q", "--force", "deploy:check"), "")
        self.assertFalse(self.marker.exists())
        task.rename(folder / "_default.sh")
        self.config.write_text('[settings.task]\nskip=["deploy"]\n')
        self.assertEqual(self.compare("run", "-q", "deploy"), "")
        self.assertFalse(self.marker.exists())

    def test_same_stem_scripts_keep_distinct_names_and_skip_independently(self):
        folder = self.p / "mise-tasks"
        folder.mkdir()
        for ext in ("sh", "py"):
            task = folder / f"check.{ext}"
            task.write_text(f'#!/bin/sh\necho "$MISE_TASK_NAME {ext}"\n')
            task.chmod(0o700)
        self.config.write_text(
            '[tasks]\nci = { depends = ["check"], run = "echo done" }\n'
        )
        self.compare("tasks", "--name-only")
        for name in ("check", "ci"):
            self.compare("tasks", "deps", name)
            self.compare("tasks", "deps", name, "--dot")
        self.assertEqual(self.compare("run", "-q", "check.sh"), "check sh\n")
        self.assertEqual(self.compare("run", "-q", "check.py"), "check py\n")
        self.assertEqual(
            self.compare("run", "-q", "-j", "1", "check"), "check py\ncheck sh\n"
        )
        self.assertEqual(
            self.compare("run", "-q", "-j", "1", "ci", MISE_TASK_SKIP="check.py"),
            "check sh\ndone\n",
        )
        self.config.write_text('[tasks]\ncheck = "echo inline"\n')
        self.assertEqual(self.compare("run", "-q", "check"), "inline\n")
        self.compare("tasks", "--name-only")
        self.config.write_text("")
        exact = folder / "check"
        exact.write_text("#!/bin/sh\necho exact\n")
        exact.chmod(0o700)
        self.assertEqual(self.compare("run", "-q", "check"), "exact\n")
        self.compare("tasks", "--name-only")
        self.assertEqual(self.compare("run", "-q", "check.sh"), "check.sh sh\n")

    def test_nested_inline_keeps_a_parent_script_available_by_exact_name(self):
        path = self.p / "mise-tasks/check.sh"
        path.parent.mkdir()
        path.write_text("#!/bin/sh\necho parent\n")
        path.chmod(0o700)
        self.config.write_text("")
        child = self.p / "nested"
        child.mkdir()
        (child / "mise.toml").write_text('[tasks]\ncheck = "echo child"\n')
        self.assertEqual(
            self.compare("-C", "nested", "tasks", "--name-only"), "check\ncheck.sh\n"
        )
        for name, result in (
            ("check", "child\n"),
            ("check.sh", "parent\n"),
            ("check*", "child\nparent\n"),
        ):
            self.assertEqual(
                self.compare("-C", "nested", "run", "-q", "-j", "1", name), result
            )

    def test_local_task_metadata_decorates_scripts_and_replacements_keep_the_stem(self):
        path = self.p / "mise-tasks/check.sh"
        path.parent.mkdir()
        path.write_text("""#!/bin/sh
#MISE alias="shell"
#MISE env.A="header"
#MISE depends=["setup"]
echo "$A $B $MISE_TASK_NAME"
""")
        path.chmod(0o700)
        for key in ("check", '"check.sh"'):
            self.config.write_text(
                '[tasks]\nsetup = "echo first"\nextra = "echo second"\n'
                f'[tasks.{key}]\ndescription = "Run the check"\n'
                'depends = ["extra"]\nenv.B = "overlay"\nalias = "verify"\n'
            )
            for name in ("check", "check.sh", "shell", "verify"):
                with self.subTest(key=key, name=name):
                    result = self.compare("run", "-q", "-j", "1", name)
                    self.assertEqual(
                        result.splitlines(), ["first", "second", "header overlay check"]
                    )
            self.assertEqual(
                self.compare(
                    "run", "-q", "-j", "1", "verify", MISE_TASK_SKIP="check.sh"
                ),
                "first\nsecond\n",
            )
        self.config.write_text('[tasks."check.sh"]\nrun = "echo replacement"\n')
        self.assertEqual(self.compare("tasks", "--name-only"), "check\n")
        for name in ("check", "check.sh"):
            self.assertEqual(self.compare("run", "-q", name), "replacement\n")
            self.assertEqual(
                self.compare("run", "-q", name, MISE_TASK_SKIP="check.sh"), ""
            )

    def test_non_executable_cannot_add_dependencies_to_skipped_task(self):
        folder = self.p / "mise-tasks"
        folder.mkdir()
        path = folder / "check.sh"
        path.write_text('#!/bin/sh\n#MISE depends=["probe"]\nexit 9\n')
        path.chmod(0o644)
        self.assertEqual(
            self.compare("tasks", "--hidden", "--name-only"), "probe\nsecond\n"
        )
        for binary in (self.rust, self.blood):
            for name in ("check", "check.sh"):
                with self.subTest(name=name, binary=binary):
                    self.call(
                        "run",
                        "-q",
                        name,
                        binary=binary,
                        status=None,
                        MISE_TASK_SKIP="check.sh",
                    )
                    self.assertFalse(self.marker.exists())

    def test_inline_command_claims_are_order_independent(self):
        path = self.p / "mise-tasks/check.sh"
        path.parent.mkdir()
        path.write_text("#!/bin/sh\ntouch marker\n")
        path.chmod(0o700)
        local = self.p / "mise.local.toml"
        stem, full = 'check="echo stem"\n', '"check.sh"="echo full"\n'
        for base, override, expected in (
            (stem + full, "", "stem"),
            (full + stem, "", "stem"),
            (stem, full, "full"),
            (full, stem, "stem"),
        ):
            with self.subTest(base=base, override=override):
                self.config.write_text("[tasks]\n" + base)
                local.write_text("[tasks]\n" + override)
                self.assertEqual(self.compare("tasks", "--name-only"), "check\n")
                for key in ("check", "check*"):
                    self.assertEqual(self.compare("run", "-q", key), expected + "\n")
                if expected == "full":
                    self.assertEqual(self.compare("run", "-q", "check.sh"), "full\n")
                else:
                    for binary in (self.rust, self.blood):
                        self.call("run", "-q", "check.sh", binary=binary, status=None)
                self.assertFalse(self.marker.exists())

    def test_script_displays_short_name_and_sorts_by_canonical_name(self):
        folder = self.p / "mise-tasks"
        folder.mkdir()
        self.config.write_text("")
        for name in ("check.sh", "check-alpha.sh"):
            path = folder / name
            path.write_text("#!/bin/sh\necho ok\n")
            path.chmod(0o700)
        self.assertEqual(self.compare("tasks", "--name-only"), "check-alpha\ncheck\n")
        for binary in (self.rust, self.blood):
            output = self.call("run", "--timings", "check", binary=binary).stderr
            self.assertIn("[check]", output)
            self.assertNotIn("[check.sh]", output)

    def test_script_uses_highest_overlay_and_inline_keeps_lower_command(self):
        folder = self.p / "mise-tasks"
        folder.mkdir()
        path = folder / "check.sh"
        path.write_text('#!/bin/sh\n#MISE env.A="script"\necho "$A $B"\n')
        path.chmod(0o700)
        self.config.write_text("""[tasks.check]
env.A="discarded"
[tasks.inline]
run='echo "$C $D"'
env.C="base"
""")
        (self.p / "mise.local.toml").write_text("""[tasks."check.sh"]
env.B="metadata"
[tasks.inline]
env.D="local"
""")
        self.assertEqual(self.compare("run", "-q", "check"), "script metadata\n")
        self.assertEqual(self.compare("run", "-q", "inline"), "base local\n")

    def test_empty_run_lists_keep_commands_and_template_commands_replace_files(self):
        script = self.p / "mise-tasks/check.sh"
        script.parent.mkdir()
        script.write_text("#!/bin/sh\necho script\n")
        script.chmod(0o700)
        for source in (
            '[tasks."check.sh"]\nrun=[]',
            "[tasks.check]\nrun=[]",
            "[tasks]\ncheck=[]",
            "[tasks.check]\nrun_windows=[]",
        ):
            self.config.write_text(source + "\n")
            self.assertEqual(self.compare("run", "-q", "check"), "script\n")
        self.config.write_text('[tasks]\ncheck=""\n')
        self.assertEqual(self.compare("run", "-q", "check"), "")
        self.config.write_text(
            '[task_templates.base]\nrun="echo inherited"\n'
            '[tasks.check]\nextends="base"\n'
        )
        self.assertEqual(self.compare("run", "-q", "check"), "inherited\n")
        self.assertEqual(self.compare("run", "-q", "check", MISE_TASK_SKIP="check"), "")
        self.config.write_text('[tasks]\ninline="echo command"\n')
        (self.p / "mise.local.toml").write_text("[tasks.inline]\nrun=[]\n")
        self.assertEqual(self.compare("run", "-q", "inline"), "command\n")

    def test_guarded_stem_beats_same_file_long_spelling_in_either_order(self):
        script = self.p / "mise-tasks/check.sh"
        script.parent.mkdir()
        script.write_text("#!/bin/sh\ntouch marker\n")
        script.chmod(0o700)
        stem = '[tasks.check]\nskip_if="true"\n'
        for declaration in ('description="other"', 'run="touch marker"'):
            full = f'[tasks."check.sh"]\n{declaration}\n'
            for source in (stem + full, full + stem):
                with self.subTest(source=source):
                    self.config.write_text(source)
                    self.compare("tasks", "--name-only")
                    self.assertEqual(self.compare("run", "-q", "check.sh"), "")
                    self.assertFalse(self.marker.exists())

    def test_explicit_include_outranks_lower_commands_and_keeps_guard(self):
        script = self.p / "mise-tasks/check.sh"
        script.parent.mkdir()
        script.write_text('#!/bin/sh\n#MISE skip_if="true"\necho "$A"\n')
        script.chmod(0o700)
        (self.p / "mise.local.toml").write_text(
            '[task_config]\nincludes=["mise-tasks"]\n'
        )
        for key in ("check", '"check.sh"'):
            self.config.write_text(
                f'[tasks.{key}]\nrun="touch marker"\nenv.A="metadata"\n'
            )
            self.assertEqual(self.compare("run", "-q", "check"), "")
            self.assertEqual(
                self.compare("run", "-q", "--force", "check"), "metadata\n"
            )
            self.assertFalse(self.marker.exists())

    def test_extensionless_command_cannot_make_a_guarded_sibling_run(self):
        folder = self.p / "mise-tasks"
        folder.mkdir()
        for name in ("check", "check.sh"):
            script = folder / name
            script.write_text("#!/bin/sh\ntouch marker\n")
            script.chmod(0o700)
        self.config.write_text('[tasks.check]\nrun="touch marker"\nskip_if="true"\n')
        self.assertEqual(self.compare("tasks", "--name-only"), "check\n")
        for name in ("check", "check.sh", "check*"):
            self.assertEqual(self.compare("run", "-q", name), "")
            self.assertFalse(self.marker.exists())

    def test_mise_header_requires_column_zero_and_a_literal_space(self):
        check = self.p / "mise-tasks/check"
        check.parent.mkdir()
        for prefix in ("  #MISE ", "\t#MISE ", "#MISE", "#MISE\t", "#[MISE]"):
            with self.subTest(prefix=prefix):
                check.write_text(
                    f'#!/bin/sh\n{prefix}skip_if="touch marker; true"\necho main\n'
                )
                check.chmod(0o700)
                self.assertEqual(self.compare("run", "-q", "check"), "main\n")
                self.assertFalse(self.marker.exists())
        check.write_text("""#!/bin/sh
# MISE env . FOO="ok"
#MISE raw_args=true
#[MISE] skip_if='test "$FOO" = "ok"'
touch marker
""")
        self.compare("run", "-q", "check")
        self.assertFalse(self.marker.exists())

    def test_wildcard_dependencies_include_aliases_once_and_propagate_failure(self):
        self.config.write_text("""[tasks.verify]
alias = ["front:test", "front:unit"]
run = "exit 7"
[tasks."front:lint"]
run = "true"
[tasks.check]
depends = ["front:*"]
run = "touch marker"
""")
        self.compare("run", "-q", "-j", "1", "check", status=7)
        self.assertFalse(self.marker.exists())
        self.config.write_text(self.config.read_text().replace("exit 7", "echo once"))
        self.assertEqual(self.compare("run", "-q", "-j", "1", "front:*"), "once\n")
        script = self.p / "mise-tasks/probe.sh"
        script.parent.mkdir()
        script.write_text("#!/bin/sh\necho file\n")
        script.chmod(0o700)
        self.compare("run", "-q", "*.sh")

    def test_invalid_task_field_types_stop_before_any_prerequisite(self):
        for field in (
            "timeout = 2",
            "file = false",
            "dir = false",
            "shell = false",
            "description = 5",
            "usage = 4",
            "skip_if = false",
            'raw = "false"',
            'quiet = "yes"',
            'silent = "true"',
            'hide = "true"',
            "interactive = 2",
            "raw_args = 1",
            "env = []",
            "tools = false",
            "vars = []",
        ):
            with self.subTest(field=field):
                self.config.write_text(
                    PROBE
                    + '[tasks.bad]\ndepends = ["probe"]\nrun = "echo started"\n'
                    + field
                    + "\n"
                )
                self.compare("run", "-q", "bad", status=1)
                self.assertFalse(self.marker.exists())

    def test_skip_if_checks_cwd_and_environment_after_dependencies(self):
        (self.p / "work").mkdir()
        self.config.write_text(
            PROBE
            + """[tasks.work]
depends = ["probe"]
dir = "work"
env = { STATE = "complete" }
skip_if = 'echo ok; echo diagnostic >&2; test "$STATE" = complete && test -s ../marker'
run = "echo unnecessary"
[tasks.after]
depends = ["work"]
run = "echo done"
"""
        )
        for binary in (self.rust, self.blood):
            result = self.call(
                "run", "-q", "after", binary=binary, MISE_TASK_HISTORY="0"
            )
            self.assertEqual(result.stdout, "done\n")
            self.assertNotIn("diagnostic", result.stderr)
            self.assertEqual(self.marker.read_text(), "ran\n")
            self.marker.unlink()
        self.compare("tasks", "info", "work", "--json", MISE_TASK_HISTORY="0")

    def test_skip_if_is_silent_ignores_stdin_and_respects_force_and_dry_run(self):
        self.config.write_text("""[tasks.work]
skip_if = 'echo checked >> marker; if read -r line; then exit 9; fi; exit 0'
run = "echo work"
""")
        for binary in (self.rust, self.blood):
            dry = self.call("run", "--dry-run", "work", binary=binary)
            self.assertIn("not checked", dry.stderr)
            self.assertFalse(self.marker.exists())
            forced = self.call("run", "-q", "--force", "work", binary=binary)
            self.assertEqual(forced.stdout, "work\n")
            self.assertFalse(self.marker.exists())
            result = subprocess.run(
                [binary, "run", "-q", "work"],
                input="unexpected\n",
                cwd=self.p,
                env=paired_env(self.env),
                text=True,
                capture_output=True,
                check=True,
                timeout=8,
            )
            self.assertEqual(result.stdout, "")
            self.assertEqual(self.marker.read_text(), "checked\n")
            self.marker.unlink()

    def test_skip_if_only_ordinary_exit_codes_decide_whether_to_run(self):
        for condition, status in (
            ("true", 0),
            ("exit 5", 0),
            ("exit 143", 0),
            ("kill -TERM $$", 1),
            ("sleep 4", 1),
            (" ", 1),
        ):
            with self.subTest(condition=condition):
                self.config.write_text(
                    f'[tasks.work]\nskip_if = "{condition}"\n'
                    'timeout = "100ms"\nrun = ["echo first", "echo second"]\n'
                )
                text = self.compare("run", "-q", "work", status=status)
                expected = "first\nsecond\n" if condition.startswith("exit ") else ""
                self.assertEqual(text, expected)

    def test_restricted_modes_and_explicit_fallback(self):
        self.env["MISEBLOOD_FALLBACK"] = "/bin/echo"
        for key, value in {
            "MISE_SAFE": "1",
            "MISE_PARANOID": "true",
            "MISE_SANDBOX_DENY_ENV": "1",
            "MISE_SANDBOX_DENY_NET": "1",
            "MISE_IGNORED_CONFIG_PATHS": str(self.p),
            "MISE_ENABLE_TOOLS": "",
            "MISE_ENABLE_BACKENDS": "core",
            "MISE_DISABLE_BACKENDS": "core",
        }.items():
            with self.subTest(key=key):
                p = self.call(
                    "run", "--skip-tools", "probe", status=None, **{key: value}
                )
                self.assertNotIn("probe", p.stdout)
                self.call(
                    "exec",
                    "--",
                    "/usr/bin/touch",
                    "marker",
                    status=None,
                    **{key: value},
                )
        for options in (
            "[settings.sandbox]\ndeny_env = true\n",
            "[settings.sandbox]\ndeny_net = true\n",
        ):
            self.config.write_text(options + PROBE)
            self.call("run", "--skip-tools", "probe", status=None)
        self.assertFalse(self.marker.exists())

    def test_unhandled_platform_profiles_cannot_relax_policy(self):
        cfg = Path(self.env["MISE_CONFIG_DIR"]) / "config.linux.toml"
        cfg.write_text("[settings.sandbox]\ndeny_env=true\n")
        self.call(
            "run",
            "probe",
            MISE_AUTO_ENV="1",
            MISEBLOOD_FALLBACK="/bin/echo",
            status=None,
        )
        self.assertFalse(self.marker.exists())

    def test_environment_removal_hides_earlier_set_values(self):
        self.config.write_text('[env]\nQA_LABEL="parent"\n')
        (self.p / "sub").mkdir()
        (self.p / "sub/mise.toml").write_text("[env]\nQA_LABEL=false\n")
        self.compare("-C", "sub", "set", "QA_LABEL", status=1)
        self.compare("-C", "sub", "env", "--json")

    def test_early_unsupported_directive_cannot_override_tool_trust(self):
        (self.root / "outside/bin").mkdir(parents=True)
        self.config.write_text('[tools]\nnode="path:../outside"\n[hooks]\n' + PROBE)
        for args in (("run", "--dry-run", "probe"), ("exec", "-c", "echo example")):
            result = self.call(*args, status=None, MISEBLOOD_FALLBACK="/bin/echo")
            self.assertEqual(result.stdout, "")
        self.assertFalse(self.marker.exists())

    def test_scope_flags_cannot_drop_restrictive_settings(self):
        for key in ("MISE_SYSTEM_CONFIG_DIR", "MISE_CONFIG_DIR"):
            source = Path(self.env[key]) / "config.toml"
            source.write_text("[settings.sandbox]\ndeny_env=true\n")
            for args in (("--local", "run"), ("run", "--no-global")):
                result = self.call(
                    *args, "probe", status=None, MISEBLOOD_FALLBACK="/bin/echo"
                )
                self.assertEqual(result.stdout, "")
            source.unlink()
        for source in (
            Path(self.env["MISE_SYSTEM_CONFIG_DIR"]) / "miserc.toml",
            Path(self.env["MISE_CONFIG_DIR"]) / "miserc.toml",
            self.p / ".miserc.toml",
            self.p / ".miserc.local.toml",
        ):
            source.write_text('ignored_config_paths=["mise.toml"]\n')
            self.call("run", "probe", status=None)
            source.unlink()
        self.assertFalse(self.marker.exists())

    def test_additional_system_and_user_restrictions(self):
        for key, relative in (
            ("MISE_SYSTEM_CONFIG_DIR", "mise.toml"),
            ("MISE_SYSTEM_CONFIG_DIR", "conf.d/a.toml"),
            ("MISE_SYSTEM_CONFIG_DIR", "config.local.toml"),
            ("MISE_CONFIG_DIR", "mise.toml"),
            ("MISE_CONFIG_DIR", "config.override.toml"),
            ("MISE_CONFIG_DIR", "config.qa.override.toml"),
            ("MISE_CONFIG_DIR", "mise.qa.toml"),
        ):
            source = Path(self.env[key]) / relative
            source.parent.mkdir(exist_ok=True)
            source.write_text("[settings.sandbox]\ndeny_env=true\n")
            self.call("-E", "qa", "run", "probe", status=None)
            source.unlink()
        self.assertFalse(self.marker.exists())

    def test_explicit_global_and_project_profile_precedence(self):
        root = Path(self.env["MISE_CONFIG_DIR"])
        self.env["MISE_TRUSTED_CONFIG_PATHS"] += os.pathsep + str(root)
        (root / "chosen.toml").write_text('[env]\nCHOSEN="yes"\n')
        (root / "config.local.toml").write_text('[env]\nOTHER="local"\n')
        (root / "config.override.toml").write_text('[env]\nCHOICE="forced"\n')
        self.config.write_text('[env]\nCHOICE="shared"\n')
        (self.p / "mise.qa.toml").write_text('[env]\nCHOICE="qa"\n')
        (self.p / "mise.local.toml").write_text('[env]\nCHOICE="local"\n')
        self.compare("-E", "qa", "env", "--json")
        result = self.compare(
            "-E",
            "qa",
            "env",
            "--json",
            MISE_GLOBAL_CONFIG_FILE=str(root / "chosen.toml"),
        )
        self.assertEqual(json.loads(result)["CHOICE"], "local")
        self.compare("env", "--json", MISE_NO_ENV="true")
        self.compare("exec", "--", "sh", "-c", "echo $CHOICE", MISE_NO_ENV="1")

    def test_late_no_config_flag_blocks_discovery_until_literal_delimiter(self):
        for args in (
            ["run", "-q", "probe", "--no-config"],
            ["probe", "--no-config"],
            ["run", "-q", "probe", ":::", "second", "--no-config"],
        ):
            self.compare(*args, status=1)
            self.assertFalse(self.marker.exists())
        self.config.write_text('[tasks]\nargs="echo"\n')
        self.compare("run", "-q", "args", "--", "--no-config")

    def test_repeated_profiles_reach_every_child_in_order(self):
        command = 'echo "$A $B $V $MISE_ENV $__MISE_ENV_GIVEN $__MISE_ENV_SELECTED"'
        self.config.write_text(f"[tasks]\nprobe='{command}'\n")
        (self.p / "mise.qa.toml").write_text('[env]\nA="a"\nV="first"\n')
        (self.p / "mise.dev.toml").write_text('[env]\nB="b"\nV="last"\n')
        for flags, env in (
            (["-E", "qa", "-E", "dev"], {}),
            (["--profile=qa", "-Pdev"], {}),
            (["-Eqa,dev"], {"MISE_ENV": "dev"}),
            ([], {"MISE_PROFILE": "qa,dev"}),
            ([], {"MISE_ENVIRONMENT": "qa,dev"}),
        ):
            with self.subTest(flags=flags, env=env):
                self.compare(*flags, "run", "-q", "probe", **env)
                self.compare(*flags, "exec", "--", "sh", "-c", command, **env)
        self.config.write_text(PROBE)
        (self.p / "mise.qa.toml").write_text("[settings.sandbox]\ndeny_env=true\n")
        self.call("-E", "qa", "-E", "dev", "run", "probe", status=1)
        self.call("run", "probe", MISE_PROFILE="qa", status=1)
        self.assertFalse(self.marker.exists())

    def test_no_global_filters_tasks_but_keeps_environment_for_skip_if(self):
        directory = Path(self.env["MISE_CONFIG_DIR"])
        (directory / "config.toml").write_text(
            '[env]\nALREADY_DONE="1"\n[tasks]\nother="echo global"\n'
        )
        self.env["MISE_TRUSTED_CONFIG_PATHS"] += ":" + str(directory)
        self.config.write_text("""[tasks.check]
skip_if = 'test "$ALREADY_DONE" = 1'
run = "echo ran >> marker"
""")
        self.compare("run", "--no-global", "-q", "check")
        self.compare("run", "--no-global", "-q", "other", status=1)
        self.assertFalse(self.marker.exists())

    def test_listing_does_not_apply_untrusted_execution_or_version_settings(self):
        self.config.write_text(
            '[settings]\nidiomatic_version_file_enable_tools=["node"]\n'
            '[settings.task]\nskip=["probe"]\n' + PROBE
        )
        (self.p / ".nvmrc").symlink_to(self.root / "missing")
        self.env["MISE_TRUSTED_CONFIG_PATHS"] = ""
        for args in (("tasks", "--json"), ("task", "ls", "--json")):
            rows = json.loads(self.call(*args).stdout)
            self.assertEqual([row["name"] for row in rows], ["probe", "second"])
        self.call("tasks", "info", "probe")
        self.call("tasks", "validate")
        self.call("run", "probe", status=1)
        self.call("probe", status=1)
        self.assertFalse(self.marker.exists())
        self.config.write_text('[settings.task]\ndisable_paths=["other"]\n' + PROBE)
        self.call("tasks", "--json", status=1)
        self.config.write_text("[settings]\nsandbox=true\n" + PROBE)
        self.call("tasks", "--json", status=1)

    def test_untrusted_local_settings_cannot_skip_a_trusted_global_check(self):
        directory = Path(self.env["MISE_CONFIG_DIR"])
        self.env["MISE_TRUSTED_CONFIG_PATHS"] = str(directory)
        (directory / "config.toml").write_text(
            '[tasks]\ncheck="echo guarded && exit 3"\n'
            'verify={depends=["check"],run="echo final >> marker"}\n'
        )
        for scope in (["--global"], []):
            self.config.write_text("")
            args = ("run", "-q", *scope, "verify")
            self.assertEqual(self.call(*args, status=3).stdout, "guarded\n")
            for value in (
                "[settings.task]\nskip_depends = true\n",
                '[settings.task]\nskip = ["check","verify"]\n',
                "[settings]\ntask_skip_depends=true\nsilent=true\n",
            ):
                self.config.write_text(value)
                failed = self.call(*args, status=1)
                self.assertIn("untrusted", failed.stderr)
                self.assertEqual(failed.stdout, "")
                self.assertFalse(self.marker.exists())

    def test_skipped_task_cannot_inherit_dependencies_from_untrusted_template(self):
        directory = Path(self.env["MISE_CONFIG_DIR"])
        self.env["MISE_TRUSTED_CONFIG_PATHS"] = str(directory)
        self.env["MISE_TASK_SKIP"] = "verify"
        (directory / "config.toml").write_text(
            '[task_templates.base]\nrun="echo first"\n'
            '[tasks.verify]\nextends="base"\n[tasks.other]\nrun="echo other"\n'
        )
        self.assertEqual(self.call("run", "-q", "verify").stdout, "")
        self.config.write_text(
            '[task_templates.base]\ndepends=["other"]\nrun="echo second"\n'
        )
        stopped = self.call("run", "-q", "verify", status=1)
        self.assertEqual(stopped.stdout, "")
        self.assertIn("untrusted", stopped.stderr)
        self.env["MISE_TRUSTED_CONFIG_PATHS"] += ":" + str(self.p)
        self.assertEqual(self.call("run", "-q", "verify").stdout, "other\n")

    def test_default_task_directory_link_requires_two_sided_trust_before_listing(self):
        folder = self.root / "shared"
        scripts = folder / "tasks"
        scripts.mkdir(parents=True)
        script = scripts / "linked"
        script.write_text('#!/bin/sh\n#MISE description="sample-header"\necho ran\n')
        script.chmod(0o755)
        (self.p / ".mise").symlink_to(folder, target_is_directory=True)
        for args in (("tasks", "--json"), ("tasks", "info", "linked")):
            rejected = self.call(*args, status=1)
            self.assertNotIn("sample-header", rejected.stdout + rejected.stderr)
        self.env["MISE_TRUSTED_CONFIG_PATHS"] += ":" + str(folder)
        self.assertIn("sample-header", self.call("tasks", "--json").stdout)
        self.assertEqual(self.call("run", "-q", "linked").stdout, "ran\n")

    def test_global_task_filter_preserves_settings_precedence(self):
        directory = Path(self.env["MISE_CONFIG_DIR"])
        self.env["MISE_TRUSTED_CONFIG_PATHS"] += ":" + str(directory)
        (directory / "config.toml").write_text("""[settings.task]
skip = ["first"]
[tasks]
first = "echo prepare"
check = {depends=["first"], run="echo main"}
""")
        self.config.write_text('[settings.task]\nskip=["check"]\n')
        args = ("run", "-q", "--global", "check")
        self.assertEqual(self.compare(*args), "prepare\n")
        self.config.write_text("[settings.task]\nskip=[]\n")
        self.assertEqual(self.compare(*args), "prepare\nmain\n")
        (directory / "config.override.toml").write_text(
            '[settings.task]\nskip=["first"]\n'
        )
        self.assertEqual(self.compare(*args), "main\n")

    def test_legacy_system_directory_cannot_bypass_restrictions(self):
        legacy = self.root / "legacy"
        legacy.mkdir()
        (legacy / "config.toml").write_text("[settings.sandbox]\ndeny_env=true\n")
        self.call(
            "run",
            "-q",
            "probe",
            MISE_SYSTEM_CONFIG_DIR=None,
            MISE_SYSTEM_DIR=str(legacy),
            status=1,
        )
        self.assertFalse(self.marker.exists())
        self.compare("run", "-q", "probe", MISE_SYSTEM_DIR=str(legacy))

    def test_default_task_metadata_cannot_trigger_automatic_fallback(self):
        directory = Path(self.env["MISE_CONFIG_DIR"]) / "tasks"
        directory.mkdir()
        script = directory / "unrelated"
        script.write_text('#!/bin/sh\n#MISE sources=[{file="x"}]\necho other\n')
        script.chmod(0o700)
        result = self.call(
            "run", "--dry-run", "probe", MISEBLOOD_FALLBACK="/bin/echo", status=None
        )
        self.assertEqual(result.stdout, "")
        self.assertFalse(self.marker.exists())

    def test_untrusted_include_cannot_select_fallback(self):
        self.config.write_text('[task_config]\nincludes = ["../offsite.toml"]\n')
        (self.root / "offsite.toml").write_text('[tasks.x]\nrun=[{task="probe"}]\n')
        result = self.call("run", "x", status=None, MISEBLOOD_FALLBACK="/bin/echo")
        self.assertEqual(result.stdout, "")

    def test_silent_settings_hide_both_streams(self):
        task = '[tasks]\nnoisy="echo hello; echo error >&2"\n'
        self.config.write_text(task)
        for value in ("yes", "true", "on", "1"):
            p = self.call("run", "noisy", MISE_SILENT=value)
            self.assertEqual((p.stdout, p.stderr), ("", ""))
        for block in (
            "[settings]\nsilent=true\n",
            '[settings.task]\noutput="silent"\n',
        ):
            self.config.write_text(block + task)
            p = self.call("run", "noisy")
            self.assertEqual((p.stdout, p.stderr), ("", ""))

    def test_variable_and_explicit_setting_inspection(self):
        self.config.write_text("""[vars]
PROJECT = "demo"
COUNT = 2
[env]
LOCAL = "{{vars.PROJECT}}"
[settings]
jobs = 3
[settings.task]
output = "interleave"
""")
        self.compare("vars", "PROJECT", "COUNT")
        self.compare("vars", "--json")
        self.compare("vars", "ls", "--json-extended")
        self.compare("set", "LOCAL")
        self.compare("settings", "--local", "--json")
        self.compare("settings", "get", "task.output")
        self.compare("vars", "MISSING", status=1)

    def test_global_file_task_remains_global_on_ancestor_walk(self):
        config = self.p / ".config/mise"
        self.env["HOME"] = str(self.p)
        self.env["MISE_CONFIG_DIR"] = str(config)
        (config / "tasks").mkdir(parents=True)
        script = config / "tasks/check"
        script.write_text("#!/bin/sh\necho ok\n")
        script.chmod(0o700)
        for exe in (self.rust, self.blood):
            rows = json.loads(
                self.call("-C", str(config), "tasks", "--json", binary=exe).stdout
            )
            row = next(r for r in rows if r["name"] == "check")
            self.assertTrue(row["global"])
            self.assertEqual(row["source"], str(script))

    def test_expansion_defaults_and_literal_dollar_signs(self):
        self.config.write_text("""[env]
NAME = "Sasha"
EMPTY = ""
RESULT = "$NAME:${EMPTY:-hello}:${EMPTY-alt}:$$"
DEFAULT = "${NOT_SET:-${NAME}}"
""")
        self.compare("env", "--json")
        self.compare("env", "--json", MISE_ENV_SHELL_EXPAND="0")

    def test_link_does_not_fall_through_to_an_untrusted_target(self):
        self.env["MISEBLOOD_FALLBACK"] = "/bin/echo"
        for args in (("--force", "node@26.0.0", ".."), ("node@26", "..")):
            r = self.call("link", *args, status=None)
            self.assertEqual(r.stdout, "")
        (self.p / "mise.local.toml").write_text('[hooks]\npostinstall="touch marker"\n')
        self.env.pop("MISEBLOOD_FALLBACK")
        self.call("install", "--dry-run", status=None)
        self.assertFalse(self.marker.exists())

    def test_exclusions_prevent_file_task_discovery(self):
        tasks = self.p / "mise-tasks"
        tasks.mkdir()
        f = tasks / "hidden"
        f.write_text("#!/bin/sh\ntouch marker\n")
        f.chmod(0o700)
        self.compare("tasks", "--name-only")
        for path in (tasks, f):
            output = self.compare(
                "tasks", "--name-only", MISE_TASK_DISABLE_PATHS=str(path)
            )
            self.assertNotIn("hidden", output)
            self.call("run", "hidden", status=None, MISE_TASK_DISABLE_PATHS=str(path))
        for rules in (
            '[settings.task]\ndisable_paths = ["mise-tasks"]\n',
            '[task_config]\nexcludes = ["mise-tasks/hidden"]\n',
        ):
            self.config.write_text(rules + PROBE)
            self.assertNotIn("hidden", self.compare("tasks", "--name-only"))
            self.call("run", "hidden", status=None)
        self.assertFalse(self.marker.exists())

    def test_named_template_merge_and_trust(self):
        self.config.write_text("""[task_templates.build]
description = "default"
tags = ["basic"]
depends = ["setup"]
env.A = "template"
env.B = "template"
run = 'echo "$A:$B"'
[tasks]
setup = "echo setup"
[tasks.test]
extends = "build"
tags = ["custom"]
env.B = "child"
""")
        self.compare("tasks", "validate")
        self.compare("tasks", "--tag", "basic", "--name-only")
        self.assertEqual(self.compare("run", "-q", "test"), "setup\ntemplate:child\n")
        sub = self.p / "sub"
        sub.mkdir()
        self.config.write_text('[task_templates.test]\nrun = "touch marker"\n')
        (sub / "mise.toml").write_text('[tasks.child]\nextends = "test"\n')
        self.call(
            "-C", "sub", "run", "child", status=None, MISE_TRUSTED_CONFIG_PATHS=str(sub)
        )
        self.assertFalse((sub / "marker").exists())
        self.config.write_text("")
        self.call("-C", "sub", "tasks", "validate", status=None)

    def test_upstream_execution_requires_an_explicit_flag_and_absolute_path(self):
        self.env["MISEBLOOD_FALLBACK"] = "/bin/echo"
        self.config.write_text(
            PROBE
            + """[tasks.unsupported]
depends = ["probe"]
confirm = "prompt"
run = "touch marker"
[tasks.fail]
run = "echo once >> marker; exit 8"
"""
        )
        self.assertEqual(self.call("run", "unsupported", status=1).stdout, "")
        self.assertEqual(
            self.call("--upstream", "run", "unsupported").stdout, "run unsupported\n"
        )
        self.assertFalse(self.marker.exists())
        self.assertEqual(self.call("run", "fail", status=8).stdout, "")
        self.assertEqual(self.marker.read_text(), "once\n")
        self.call("--upstream", "test", MISEBLOOD_FALLBACK="echo", status=2)
        self.call("--upstream", "test", MISEBLOOD_FALLBACK=str(self.blood), status=2)
        self.assertEqual(self.call("--upstream", "a b", "c").stdout, "a b c\n")

    def test_unsupported_features_never_redirect_unresolved_paths(self):
        self.env["MISEBLOOD_FALLBACK"] = "/bin/echo"
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "script").write_text("#!/bin/sh\necho other\n")
        (outside / "script").chmod(0o700)
        (self.p / "linked").symlink_to(outside / "script")
        for field in (
            'file = "../outside/script"',
            'file = "linked"',
            'tools = {node="path:../outside"}\nrun = "echo tool"',
            'env = {_.file="../outside/env"}\nrun = "echo env"',
        ):
            with self.subTest(field=field):
                self.config.write_text(
                    PROBE
                    + '[tasks.bad]\nconfirm = "Confirm?"\ndepends = ["probe"]\n'
                    + field
                    + "\n"
                )
                result = self.call("run", "bad", status=1)
                self.assertEqual(result.stdout, "")
                self.assertFalse(self.marker.exists())

    def test_no_untrusted_execution_through_includes_or_fallback(self):
        other = self.root / "elsewhere"
        other.mkdir()
        (other / "tasks.toml").write_text(PROBE)
        self.config.write_text('[task_config]\nincludes=["../elsewhere/tasks.toml"]')
        self.call("run", "probe", MISE_TRUSTED_CONFIG_PATHS=str(other), status=None)
        self.call("run", "probe", status=None)
        self.config.write_text("[hooks]\n" + PROBE)
        self.call(
            "run",
            "probe",
            MISE_TRUSTED_CONFIG_PATHS="",
            MISEBLOOD_FALLBACK="/bin/echo",
            status=None,
        )
        self.assertFalse(self.marker.exists())

    def test_canonical_trust_and_ceiling_boundaries(self):
        self.config.write_text('[env]\nVISIBLE="secret-marker"\n')
        self.call(
            "env", "--json", HOME=None, MISE_TRUSTED_CONFIG_PATHS="~/", status=None
        )
        (self.p / "sub").mkdir()
        result = self.call(
            "-C", "sub", "env", "--json", MISE_CEILING_PATHS=f"{self.p}/:{self.root}"
        )
        self.assertNotIn("VISIBLE", json.loads(result.stdout))
        (self.root / "external.env").write_text("VISIBLE=secret-marker\n")
        (self.p / "alias.env").symlink_to(self.root / "external.env")
        self.config.write_text('[env]\n_.file = "alias.env"\n')
        self.call("env", "--json", status=None)
        self.config.rename(self.root / "external.toml")
        self.config.symlink_to(self.root / "external.toml")
        self.call("env", "--json", status=None)

    def test_nearer_path_groups_and_parent_task_scope(self):
        self.config.write_text("""[env]
_.path = ["first", "second"]
LAYER = "parent"
[tasks.probe]
run = 'echo "$PATH:$LAYER"'
[tasks.probe.env]
_.path = ["task"]
""")
        (self.p / "sub").mkdir()
        (self.p / "sub/mise.toml").write_text(
            '[env]\n_.path = ["near", "next"]\nLAYER="child"\n'
        )
        self.compare("-C", "sub", "env", "--json")
        self.compare("-C", "sub", "run", "-q", "probe")
        self.compare("run", "-q", "probe")

    def test_dotenv_has_one_assignment_per_line_and_no_inherited_secrets(self):
        self.config.write_text(
            '[env]\nPATH=false\nA="line one\\nOTHER=two"\nB="literal$UNSET"\n'
        )
        self.env["HIDDEN"] = "not-in-config"
        out = self.compare("env", "--dotenv")
        self.assertEqual(len(out.splitlines()), 2)
        self.assertNotIn("HIDDEN", self.compare("env", "--json"))

    def test_dependency_order_multiple_roots_and_wait_for(self):
        self.config.write_text("""[tasks]
base = 'echo base >> marker'
a = { depends = ["base"], run = "echo a >> marker" }
b = { depends = ["base"], wait_for = ["a"], run = "echo b >> marker" }
end = { depends = ["a", "b"], depends_post = ["post"], run = "echo end >> marker" }
post = 'echo post >> marker'
""")
        self.call("run", "-q", "-j2", "end", ":::", "a")
        self.assertEqual(self.marker.read_text(), "base\na\nb\nend\npost\n")
        self.marker.unlink()
        self.call("run", "-q", "b")
        self.assertEqual(self.marker.read_text(), "base\nb\n")

    def test_wait_for_orders_calls_with_arguments_without_adding_roots(self):
        for spec in ("a", "a arg"):
            self.config.write_text(
                '[tasks.a]\nrun="sleep 0.03; echo a"\n'
                f'[tasks.b]\nrun="echo b"\nwait_for=["{spec}"]\n'
            )
            self.assertEqual(
                self.compare("run", "-q", "-j", "2", "a", "arg", ":::", "b"),
                "a arg\nb\n",
            )
            self.assertEqual(self.compare("run", "-q", "b"), "b\n")

    def test_fresh_globs_skip_until_a_source_changes(self):
        self.config.write_text("""[tasks.build]
sources = ["src/*.txt"]
outputs = ["out.txt"]
run = "echo ran >> marker; touch out.txt"
""")
        (self.p / "src").mkdir()
        for name in ("a", "b"):
            (self.p / f"src/{name}.txt").touch()
        self.call("run", "-n", "build")
        self.assertFalse(self.marker.exists())
        self.call("run", "-q", "build")
        t = self.config.stat().st_mtime + 30
        os.utime(self.p / "out.txt", (t, t))
        self.call("run", "-q", "build")
        self.assertEqual(self.marker.read_text(), "ran\n")
        os.utime(self.p / "src/b.txt", (t + 1, t + 1))
        self.call("run", "-q", "build")
        self.call("run", "-q", "--force", "build")
        self.assertEqual(self.marker.read_text(), "ran\nran\nran\n")

    def test_timeout_cancels_children_and_prevents_later_steps(self):
        self.config.write_text("""[tasks.slow]
timeout = "50ms"
run = ["sleep 5", "touch marker"]
""")
        self.call("run", "-q", "slow", status=None)
        self.assertFalse(self.marker.exists())
