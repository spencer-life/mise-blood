"""Executable inline tasks in private, offline Linux projects."""

import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from bench.workloads import Fixture, paired_env

ROOT = Path(__file__).resolve().parents[1]
PROBE = """
import json, os, pathlib, sys
path = pathlib.Path(__file__)
assert path.is_file() and path.name == "script"
assert not path.parent.stat().st_mode & 0o077
assert os.access(path, os.X_OK)
print(json.dumps([sys.argv[1:], os.environ.get("usage_name"), sys.stdin.read()]))
"""
ARGS = ("a b", "", "x'y", "-hmm", "$(touch marker)", "$HOME", "a\nb")


class InlineShebang(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rust = Path(shutil.which(os.getenv("MISE_ORIGINAL_BIN", "mise"))).resolve()
        cls.blood = Path(os.getenv("MISEBLOOD_BIN", ROOT / "build/miseblood")).resolve()
        if cls.blood.samefile(cls.rust):
            raise ValueError("Expected independent Blood and Rust clients")

    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="mise-shebang-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        fixture = Fixture(self.root, "empty")
        self.project = fixture.project
        self.env = paired_env(fixture.env)
        self.tmp = Path(self.env["TMPDIR"])
        self.marker = self.project / "marker"
        self.config = self.project / "mise.toml"

    def define(self, body, *, extra="", top=""):
        self.config.write_text(
            f"{top}\n[tasks.dep]\nrun='touch marker'\n[tasks.probe]\n"
            f"run={json.dumps(body, ensure_ascii=False)}\n{extra}\n"
        )

    def call(self, *args, binary=None, status=0, **env):
        result = subprocess.run(
            [binary or self.blood, "run", "-q", *args],
            cwd=self.project,
            env=self.env | env,
            input="standard input",
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
        if status is None:
            self.assertGreater(result.returncode, 0, args)
        else:
            self.assertEqual(result.returncode, status, (args, result.stderr))
        self.assertFalse(self.marker.exists())
        self.assertEqual(list(self.tmp.iterdir()), [])
        return result.stdout

    def compare(self, *args, **options):
        expected = self.call(*args, binary=self.rust, **options)
        self.assertEqual(self.call(*args, **options), expected)
        return expected

    def test_rendered_python_filename_stdin_and_literal_argv(self):
        for header in (
            "#!/usr/bin/python3",
            " \t\n\u2003#! /usr/bin/env python3",
            "#!/usr/bin/python3 -B",
            "#!/usr/bin/env -S python3 -B -u",
            "{{ vars.interpreter }}",
        ):
            with self.subTest(header=header):
                self.define(
                    header + PROBE, top='[vars]\ninterpreter="#!/usr/bin/env python3"'
                )
                result = self.compare("probe", "--", *ARGS)
                self.assertEqual(
                    json.loads(result), [list(ARGS), None, "standard input"]
                )

    def test_task_path_usage_and_shell_precedence(self):
        folder = self.project / "bin"
        folder.mkdir()
        (folder / "test-python").symlink_to("/usr/bin/python3")
        self.define(
            "#!/usr/bin/env test-python" + PROBE,
            top='[env]\n_.path=["./bin"]',
            extra="""usage='arg "<name>"'
shell="no-such-shell -c"
""",
        )
        result = self.compare(
            "--shell", "another-absent-shell -c", "probe", "--", ARGS[4]
        )
        self.assertEqual(json.loads(result), [[], ARGS[4], "standard input"])

    def test_bash_steps_forward_only_to_last_and_keep_exit_status(self):
        self.define(
            [
                '#!/usr/bin/env bash\n[[ "$#" == 0 ]] && echo first',
                "echo ordinary",
                '#!/bin/bash\nfor arg in "$@"; do printf "<%s>" "$arg"; done',
            ],
            extra='skip_if="false"\nraw_args=true',
        )
        self.assertEqual(
            self.compare("probe", "--", *ARGS),
            "first\nordinary\n" + "".join(f"<{arg}>" for arg in ARGS),
        )
        self.define("#!/usr/bin/env -S bash -e\nexit 31\ntouch marker")
        self.compare("probe", status=31)
        self.define(
            "#!/usr/bin/env -S bash -euo pipefail\n"
            "echo started\nfalse | true\ntouch marker"
        )
        self.assertEqual(self.compare("probe", status=1), "started\n")

    def test_force_bypasses_probe_and_env_overrides_file_shell(self):
        self.define(
            "#!/usr/bin/env python3\nprint(9)",
            extra='skip_if="#!/bin/false\\ntouch marker"',
            top="[settings]\nuse_file_shell_for_executable_tasks=true",
        )
        self.assertEqual(
            self.compare(
                "--force", "probe", MISE_USE_FILE_SHELL_FOR_EXECUTABLE_TASKS="0"
            ),
            "9\n",
        )

    def test_preflight_rejects_unsupported_before_any_dependency_or_step(self):
        for header in (
            "#!",
            "#!python3",
            "#!/bin/absent-python",
            "#!/usr/bin/env",
            "#!/usr/bin/env absent-interpreter",
            "#!/usr/bin/env python3 -B",
            "#!/usr/bin/env -S sh -c",
            "#!/bin/bash -c",
            "#!/usr/bin/env -S $CHOICE",
            "#!/usr/bin/env -S bash 'quoted'",
            "#!/bin/sh\r",
            "#!/" + "a" * 254,
            "\n\t{{ vars.unsupported }}",
        ):
            with self.subTest(header=header):
                self.define(
                    ["touch marker", header + "\ntouch marker"],
                    top='[vars]\nunsupported="#!missing"',
                    extra='depends=["dep"]',
                )
                self.call("probe", status=None)
                self.assertEqual(
                    self.call("--dry-run", "--json", "probe", status=None), ""
                )

    def test_probe_declarations_and_file_shell_setting_fail_closed(self):
        for body, extra, top, env in (
            ("touch marker", 'skip_if="#!/bin/false\\ntouch marker"', "", {}),
            ("#!/bin/bash\necho {{ arg(name='name') }}", "", "", {}),
            (
                "#!/bin/sh\ntouch marker",
                "",
                "[settings]\nuse_file_shell_for_executable_tasks=true",
                {},
            ),
            (
                "#!/bin/sh\ntouch marker",
                "",
                "",
                {"MISE_USE_FILE_SHELL_FOR_EXECUTABLE_TASKS": "1"},
            ),
            ("#!/usr/bin/env python3" + PROBE, "", "", {"PATH": ":/usr/bin"}),
        ):
            with self.subTest(body=body, extra=extra, top=top, env=env):
                self.define(body, extra='depends=["dep"]\n' + extra, top=top)
                self.call("probe", "--", "literal", status=None, **env)

    def test_dry_runs_and_skipped_commands_never_create_scripts(self):
        self.define(
            "#!/bin/sh\ntouch marker\n# hidden-body",
            extra='depends=["dep"]\nskip_if="touch marker"',
        )

        def snapshot():
            return {p: p.lstat().st_mtime_ns for p in self.root.rglob("*")}

        before = snapshot()
        self.call("--dry-run", "probe")
        plan = self.call("--dry-run", "--json", "probe", "--", "hidden-argument")
        self.assertNotIn("hidden", plan)
        self.assertEqual(len(json.loads(plan)["tasks"]), 2)
        self.assertEqual(before, snapshot())
        self.define("#!/bin/sh\ntouch marker", extra='skip_if="true"')
        stamp = self.tmp.stat().st_mtime_ns
        self.call("probe")
        self.assertEqual(stamp, self.tmp.stat().st_mtime_ns)

    def test_refuse_unusable_or_replaced_interpreters(self):
        wrapper = self.project / "custom"
        self.env["PATH"] = f"{self.project}:/usr/bin:/bin"
        self.define("#!/usr/bin/env custom\ntouch marker", extra='depends=["dep"]')
        for source in (
            "touch marker",
            "#!/bin/missing\ntouch marker",
            "#!/usr/bin/env custom\n",
        ):
            wrapper.write_text(source)
            wrapper.chmod(0o700)
            self.call("probe", status=None)
        wrapper.write_text("#!/bin/sh\nexit 0\n")
        self.config.write_text(
            self.config.read_text().replace(
                "run='touch marker'", "run='mv custom old && ln -s /bin/sh custom'"
            )
        )
        self.call("probe", status=None)
        self.assertTrue((self.project / "old").exists())

    def test_termination_reclaims_private_script(self):
        self.define("#!/bin/sh\nprintf ready > ready\nexec sleep 5")
        with subprocess.Popen(
            [self.blood, "run", "-q", "probe"],
            cwd=self.project,
            env=self.env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ) as process:
            try:
                deadline = time.monotonic() + 3
                while not (self.project / "ready").exists():
                    self.assertIsNone(process.poll())
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(0.005)
                (directory,) = self.tmp.iterdir()
                for path in (directory, directory / "script"):
                    self.assertEqual(path.stat().st_mode & 0o077, 0)
                process.terminate()
                self.assertEqual(process.wait(timeout=3), 143)
            finally:
                if process.poll() is None:
                    process.kill()
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_private_script_cleanup_after_launch_failure_or_timeout(self):
        # Linux rejects an individual execve environment entry over 128 KiB
        # after the launcher has created the private script.
        self.define(
            "#!/bin/sh\ntouch marker",
            extra='[tasks.probe.env]\nLARGE="' + "x" * 140000 + '"',
        )
        os.utime(self.tmp, (1, 1))
        self.call("probe", status=None)
        self.assertGreater(self.tmp.stat().st_mtime, 1)
        self.define(
            "#!/usr/bin/python3\nimport time; time.sleep(3)", extra='timeout="40ms"'
        )
        self.call("probe", status=None)
        self.define("#!/bin/bash\nsleep 3")
        self.call("--timeout=40ms", "probe", status=None)
        self.define("#!/bin/sh\ntouch marker", extra='depends=["dep"]')
        self.tmp.chmod(0o777)
        self.call("probe", status=None)
