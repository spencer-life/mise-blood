"""The native JSON task plan validates a graph without scheduling any work."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from bench.workloads import Fixture, paired_env

ROOT = Path(__file__).resolve().parents[1]
PLAN = ("run", "--dry-run", "--json")


class TaskPlan(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="mise-plan-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        fixture = Fixture(self.root, "empty")
        self.env, self.project = fixture.env, fixture.project
        self.binary = Path(
            os.getenv("MISEBLOOD_BIN", ROOT / "build/miseblood")
        ).resolve()
        self.config = self.project / "mise.toml"
        self.config.write_text("[tasks]\nwork='touch marker'\n")
        trap = self.root / "fallback"
        trap.write_text("#!/bin/sh\ntouch marker\n")
        trap.chmod(0o700)
        self.env["MISEBLOOD_FALLBACK"] = str(trap)

    def test_missing_option_values_cannot_consume_preview_or_scope_flags(self):
        for word in (
            "--dry-run",
            "-n",
            "--dry-run-code",
            "--json",
            "-J",
            "--show",
            "-g",
            "--global",
            "-l",
            "--local",
            "--offline",
            "--locked",
        ):
            (self.project / word).mkdir()
            for option in ("-C", "--cd", "-E", "--profile"):
                with self.subTest(option=option, flag=word):
                    self.call(
                        option, word, "-C", ".", "run", "work", error="missing value"
                    )
            self.call("run", "--dir", word, "work", error="missing value")
        self.assertEqual(
            json.loads(self.call("-C", "./--dry-run/..", *PLAN, "work"))["tasks"][0][
                "name"
            ],
            "work",
        )

    def snapshot(self):
        # Include project, home, state, config, installation and cache trees.
        return {path: path.lstat().st_mtime_ns for path in self.root.rglob("*")}

    def call(self, *args, error=None, **env):
        before = self.snapshot()
        result = subprocess.run(
            [self.binary, *args],
            env=paired_env(self.env | env),
            cwd=self.project,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
        self.assertEqual(self.snapshot(), before)
        for private in (str(self.root), "private-", "marker"):
            self.assertNotIn(private, result.stdout + result.stderr)
        if error:
            self.assertEqual(result.returncode, 1, args)
            self.assertEqual(result.stdout, "")
            self.assertIn(error, result.stderr)
        else:
            self.assertEqual(result.returncode, 0, (args, result.stderr))
            self.assertEqual(result.stderr, "")
        return result.stdout

    def test_stable_graph_uses_full_identities_and_runtime_ordering(self):
        self.config.write_text("""[settings.task]
skip = ["right", "check.py"]
[tasks]
base = "touch marker"
left = { depends = ["base"], run = "touch marker" }
end = { alias = "build", depends = ["left", "right", "check"], depends_post = ["post"] }
post = "touch marker"
[tasks.right]
depends = ["base"]
wait_for = ["left"]
run = "touch marker"
skip_if = "touch marker"
""")
        folder = self.project / "mise-tasks"
        folder.mkdir()
        for name in ("check.sh", "check.py"):
            script = folder / name
            script.write_text(
                "#!/bin/sh\n#MISE skip_if='touch marker; false'\ntouch marker\n"
            )
            script.chmod(0o700)
        args = ("build", ":::", "left")
        output = self.call(*PLAN, *args)
        self.assertEqual(output, self.call("r", "--json", "-n", "-j1", *args))
        plan = json.loads(output)
        self.assertEqual(set(plan), {"schema_version", "roots", "tasks", "order"})
        self.assertEqual(plan["schema_version"], 1)
        tasks = plan["tasks"]
        self.assertEqual([row["id"] for row in tasks], list(range(7)))
        self.assertEqual(sorted(plan["order"]), list(range(7)))
        self.assertEqual([tasks[i]["name"] for i in plan["roots"]], ["end", "left"])
        edges = {}
        for row in tasks:
            edges[row["name"]] = [tasks[i]["name"] for i in row["depends_on"]]
            for dep in row["depends_on"]:
                self.assertLess(
                    plan["order"].index(dep), plan["order"].index(row["id"])
                )
        self.assertEqual(
            edges,
            {
                "end": ["left", "right", "check.py", "check.sh"],
                "left": ["base"],
                "right": ["base", "left"],
                "post": ["end"],
                "base": [],
                "check.py": [],
                "check.sh": [],
            },
        )
        by_name = {row["name"]: row for row in tasks}
        self.assertEqual(by_name["end"]["kind"], "group")
        self.assertEqual(by_name["check.sh"]["kind"], "file")
        self.assertEqual(by_name["check.sh"]["checks"], ["skip_if"])
        for name in ("right", "check.py"):
            self.assertTrue(by_name[name]["configured_skip"])
            self.assertEqual(by_name[name]["checks"], [])
        single = json.loads(self.call(*PLAN, "--skip-deps", "build"))
        self.assertEqual([row["name"] for row in single["tasks"]], ["end"])

    def test_argument_identity_and_double_dash_without_value_disclosure(self):
        self.config.write_text(
            '[tasks.work]\ndescription="private-help"\nrun="touch marker"\n'
        )
        args = (
            "work",
            "private-a",
            ":::",
            "work",
            "private-b",
            ":::",
            "work",
            "private-a",
        )
        result = json.loads(self.call(*PLAN, *args))
        self.assertEqual(result["roots"], [0, 1])
        self.assertEqual([row["argument_count"] for row in result["tasks"]], [1, 1])
        for flags in (
            ("--", "--json", ":::", "private-value"),
            ("--help",),
            ("--json",),
        ):
            task = json.loads(self.call(*PLAN, "work", *flags))["tasks"][0]
            self.assertEqual(task["argument_count"], len(flags) - int(flags[0] == "--"))

    def test_json_requires_dry_run_only_as_a_run_option(self):
        for args in (("run", "--json", "work"), ("r", "--json", "work", "-n")):
            self.call(*args, error="requires --dry-run")
        self.call("run", "-E", "--json", "work", error="missing value")
        self.call("--json", "run", "work", error="--json")
        self.config.write_text("""[tasks]
work = 'printf "<%s>\\n"'
""")
        for args in (("--", "--json"), ("--json",)):
            self.assertEqual(
                self.call("run", "-q", "work", *args, MISE_TASK_HISTORY="0"),
                "<--json>\n",
            )

    def test_conditional_checks_are_reported_without_evaluation(self):
        self.config.write_text("""[tasks.work]
env = { API_TOKEN = "private-env" }
sources = ["private-src/*.txt"]
outputs = ["private-out.txt"]
skip_if = "touch marker; false"
run = "echo private-body >> marker"
""")
        output = self.call(*PLAN, "work", "private-arg", MISE_TASK_HISTORY="1")
        task = json.loads(output)["tasks"][0]
        self.assertEqual(
            task,
            {
                "id": 0,
                "name": "work",
                "kind": "inline",
                "argument_count": 1,
                "configured_skip": False,
                "depends_on": [],
                "checks": ["freshness", "skip_if"],
            },
        )
        folder = self.project / "private-src"
        folder.mkdir()
        (folder / "input.txt").touch()
        target = self.project / "private-out.txt"
        target.touch()
        future = self.config.stat().st_mtime + 60
        os.utime(target, (future, future))
        self.assertEqual(self.call(*PLAN, "work", "private-arg"), output)
        task = json.loads(self.call(*PLAN, "--force", "work"))["tasks"][0]
        self.assertEqual(task["checks"], [])

    def test_selected_sources_templates_and_external_files_require_trust(self):
        self.call(*PLAN, "work", error="untrusted", MISE_TRUSTED_CONFIG_PATHS="")
        external = self.root / "private-file"
        external.write_text("#!/bin/sh\ntouch marker\n")
        external.chmod(0o700)
        (self.project / "bridge").symlink_to(external)
        self.config.write_text('[tasks.work]\nfile="bridge"\n')
        for skip in ("", "work"):
            self.call(*PLAN, "work", error="untrusted", MISE_TASK_SKIP=skip)
        directory = Path(self.env["MISE_CONFIG_DIR"])
        (directory / "config.toml").write_text(
            '[task_templates.base]\nrun="touch marker"\n[tasks.work]\nextends="base"\n'
        )
        self.config.write_text('[task_templates.base]\nrun="touch marker"\n')
        self.call(
            *PLAN,
            "work",
            error="untrusted",
            MISE_TASK_SKIP="work",
            MISE_TRUSTED_CONFIG_PATHS=str(directory),
        )

    def test_failures_never_emit_a_partial_graph_or_install_tools(self):
        self.call(*PLAN, "work", error="security policy", MISE_SANDBOX="1")
        for config, error in (
            ('[tasks.work]\ndepends=["work"]', "dependency cycle"),
            ('[tasks.work]\ndepends=["private-unknown"]', "unknown task"),
            ('[tasks.work]\nrun="touch marker"\ninteractive=true', "unsupported"),
            ('[tasks.work]\nfile="private-missing"', "required file"),
            (
                '[tasks.work]\nrun="touch marker"\nusage=\'arg "<private-required>"\'',
                "invalid task",
            ),
            (
                '[hooks]\nenter="touch marker"\n[tasks]\nwork="touch marker"',
                "unsupported",
            ),
            (
                '[tools]\nnode="999.999.999"\n[tasks]\nwork="touch marker"',
                "missing local installation",
            ),
        ):
            with self.subTest(error=error):
                self.config.write_text(config + "\n")
                self.call(*PLAN, "work", error=error, MISE_AUTO_INSTALL="1")
