"""Compare command-free definition plans in disposable trusted trees."""

import json

from integration.task_case import TaskCase


class DefinitionPlans(TaskCase):
    def setUp(self):
        super().setUp()
        self.config.write_text("""\
[settings]
experimental = true
task.skip = ["skip"]

[tasks.compile]
alias = "c"
run = "touch ran"
depends = [{task="fetch", env={PROFILE="test set"}}]
wait_for = ["lint"]
depends_post = ["clean"]
sources = ["**/*.txt", "!pkg/exclude.txt"]
outputs = ["build/app"]

[tasks.fetch]
run = "touch ran"
sources = ["*.toml"]

[tasks.lint]
run = "touch ran"
depends = ["fetch"]
outputs = []

[tasks.clean]
run = "touch ran"
depends = ["fetch"]

[tasks.skip]
run = [{task="lint"}]
depends = ["fetch"]

[tasks.all]
run = [
  "touch ran",
  {task="compile", args=["two words"], env={TARGET="debug"}},
  {tasks=["compile", "lint"]},
  {parallel=["touch ran","touch ran"]}
]
""")
        (self.p / "pkg").mkdir()
        for name in ["top.txt", "pkg/in.txt", "pkg/exclude.txt", "pkg/ignored.csv"]:
            (self.p / name).touch()

    def tearDown(self):
        self.assertFalse((self.p / "ran").exists())

    def plan(self, *args):
        return json.loads(self.compare("tasks", "plan", "-J", *args))

    def test_dependencies_followups_wait_edges_and_source_files(self):
        result = self.plan("c", ":::", "lint")
        self.assertEqual(result["version"], 1)
        self.assertEqual(result["roots"], [0, 1])
        self.assertEqual(
            result["tasks"][0]["sources"]["files"], ["pkg/in.txt", "top.txt"]
        )
        self.assertEqual(
            {edge["kind"] for edge in result["edges"]},
            {"depends", "depends_post", "wait_for"},
        )
        self.compare("tasks", "plan", "c", ":::", "lint")

    def test_multiple_run_steps_keep_indices_and_argument_identity(self):
        result = self.plan("all")
        entries = [e for e in result["edges"] if e["kind"] == "run"]
        self.assertEqual([e["step"] for e in entries], [1, 2, 2])
        self.assertEqual(result["tasks"][entries[0]["to"]]["env"], {"TARGET": "debug"})
        self.compare("tasks", "plan", "all")

    def test_skipping_a_task_keeps_its_prerequisite_and_omits_its_run_entries(self):
        result = self.plan("skip")
        self.assertEqual([task["name"] for task in result["tasks"]], ["skip", "fetch"])
        self.assertTrue(result["tasks"][0]["skipped"])
        self.compare("tasks", "plan", "skip")

    def test_skip_depends_applies_to_roots_and_nested_calls(self):
        self.config.write_text(
            self.config.read_text().replace(
                "experimental = true", "experimental = true\ntask.skip_depends = true"
            )
        )
        result = self.plan("all")
        self.assertTrue(all(edge["kind"] == "run" for edge in result["edges"]))

    def test_trailing_arguments_are_shared_between_roots(self):
        result = self.plan(
            "compile", "first", ":::", "lint", "--", "two words", "--flag"
        )
        self.assertEqual(result["tasks"][0]["args"], ["first", "two words", "--flag"])
        self.assertEqual(result["tasks"][1]["args"], ["two words", "--flag"])

    def test_file_task_names_config_provenance_and_relative_working_directories(self):
        self.env["MISE_TRUSTED_CONFIG_PATHS"] = f"{self.p}:{self.global_config.parent}"
        self.global_config.write_text('[tasks]\nglobal="touch ran"\n')
        (self.p / "mise.local.toml").write_text('[tasks]\nlocal="touch ran"\n')
        (self.p / "mise-tasks").mkdir()
        script = self.p / "mise-tasks/gen.sh"
        script.write_text(
            '#!/bin/sh\n#MISE dir="pkg"\n'
            '#MISE sources=["*.txt","../*.toml"]\ntouch ../ran\n'
        )
        script.chmod(0o700)
        result = self.plan("gen")
        self.assertEqual(result["tasks"][0]["config_source"], str(script))
        self.assertNotIn(str(script), result["config_files"])
        self.assertEqual(result["tasks"][0]["dir"], str(self.p / "pkg"))

    def test_auto_and_explicit_empty_outputs_are_distinct(self):
        self.config.write_text(
            self.config.read_text()
            + '\n[tasks.auto]\noutputs={auto=true}\nrun="touch ran"\n'
        )
        result = self.plan("fetch", ":::", "lint", ":::", "auto")
        self.assertEqual(
            [task["outputs"]["kind"] for task in result["tasks"]],
            ["auto", "none", "auto"],
        )
        for name in ["fetch", "lint", "auto"]:
            self.compare("tasks", "info", name, "-J")

    def test_execution_only_expressions_are_never_evaluated(self):
        self.config.write_text("""\
[settings]
experimental = true
[tasks.check]
sources = ['{{ exec(command="touch ran") }}']
depends = ['{{ exec(command="touch ran") }}']
run = [{task='{{ exec(command="touch ran") }}'}]
skip_if = "touch ran"
""")
        result = json.loads(self.call("tasks", "plan", "check", "--json").stdout)
        fields = result["tasks"][0]["unresolved"]
        self.assertEqual(
            {value["field"] for value in fields}, {"run", "depends", "sources"}
        )
        self.assertTrue(all("exec()" in entry["reason"] for entry in fields))

    def test_rejects_untrusted_disabled_and_invalid_requests(self):
        self.call("tasks", "plan", "c", status=None, MISE_TRUSTED_CONFIG_PATHS="")
        self.call("tasks", "plan", "missing", status=None)
        self.call("tasks", "plan", "-J", status=None)
        self.config.write_text('[tasks]\ncheck="touch ran"\n')
        self.call("tasks", "plan", "check", status=None)
        self.call("tasks", "plan", "check", MISE_EXPERIMENTAL="1")
