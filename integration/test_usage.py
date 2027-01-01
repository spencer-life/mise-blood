"""Black-box task usage comparisons with Rust in isolated, disposable projects."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from bench.workloads import paired_env

ROOT = Path(__file__).resolve().parents[1]
SHOW = """import json, os, sys
values = {k: v for k, v in os.environ.items() if k.startswith("usage_")}
print(json.dumps([values, sys.argv[1:]], sort_keys=True))
"""
SPEC = """arg "<target>" help="Target name"
arg "[profile]" help="Profile name"
flag "-v --verbose" help="Enable verbose mode"
flag "-o --output-file <path>" help="Destination"
"""


class UsageCompatibility(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rust = shutil.which(os.getenv("MISE_ORIGINAL_BIN", "mise"))
        if not rust:
            raise FileNotFoundError("Set MISE_ORIGINAL_BIN to the Rust mise executable")
        cls.rust = Path(rust).resolve()
        cls.blood = Path(os.getenv("MISEBLOOD_BIN", ROOT / "build/miseblood")).resolve()
        if cls.rust.samefile(cls.blood):
            raise ValueError("The Rust and Blood binaries must be different")

    def setUp(self):
        sandbox = tempfile.TemporaryDirectory(prefix="mise-usage-")
        self.addCleanup(sandbox.cleanup)
        root = Path(sandbox.name).resolve()
        self.project = root / "project"
        self.task = self.project / "mise-tasks/file"
        self.task.parent.mkdir(parents=True)
        self.config = self.project / "mise.toml"
        (self.project / "show.py").write_text(SHOW)
        self.env = {
            "PATH": "/usr/bin:/bin",
            "NO_COLOR": "1",
            "LANG": "C.UTF-8",
            "SHELL": "/bin/sh",
            "MISE_TRUSTED_CONFIG_PATHS": str(self.project),
            "MISE_CEILING_PATHS": str(root),
            "MISE_OFFLINE": "1",
            "MISE_AUTO_INSTALL": "0",
            "usage_stale": "old",
            "usage_target": "stale",
            "usage_verbose": "inherited",
        }
        for key in (
            "HOME",
            "TMPDIR",
            "MISE_CONFIG_DIR",
            "MISE_STATE_DIR",
            "MISE_DATA_DIR",
            "MISE_CACHE_DIR",
            "MISE_SYSTEM_CONFIG_DIR",
            "MISE_SYSTEM_DATA_DIR",
            "MISE_SYSTEM_PLUGINS_DIRS",
        ):
            (root / key).mkdir()
            self.env[key] = str(root / key)

    def install(self, spec=SPEC, *, extra="", header="", marker="#USAGE "):
        self.config.write_text(
            '[tasks.inline]\nrun="python3 show.py"\n'
            f"usage={json.dumps(spec)}\n{extra}\n"
        )
        usage = "".join(marker + line + "\n" for line in spec.splitlines())
        self.task.write_text("#!/usr/bin/python3\n" + header + usage + SHOW)
        self.task.chmod(0o755)

    def invoke(self, binary, *args, info=False):
        command = ["tasks", "info", *args, "--json"] if info else ["run", "-q", *args]
        return subprocess.run(
            [binary, *command],
            cwd=self.project,
            env=paired_env(self.env),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )

    def compare(self, *args, status=0):
        results = []
        for binary in (self.rust, self.blood):
            proc = self.invoke(binary, *args)
            self.assertEqual(proc.returncode, status, (binary, args, proc.stderr))
            if status:
                self.assertTrue(proc.stderr.strip())
                self.assertEqual(proc.stdout, "")
            results.append(proc.stdout)
        self.assertEqual(*results, msg=str(args))
        return [json.loads(line) for line in results[1].splitlines()]

    def compare_info(self, name):
        documents = []
        for binary in (self.rust, self.blood):
            proc = self.invoke(binary, name, info=True)
            self.assertEqual(proc.returncode, 0, (name, binary, proc.stderr))
            documents.append(json.loads(proc.stdout))
        # Compare every key, including task metadata outside the usage schema.
        self.assertEqual(*documents, msg=name)
        return documents[1]

    def test_info_json_for_annotated_tasks_aliases_and_file_references(self):
        self.install(
            extra="""description="Deploy\\nMore detail."
alias=["publish"]
depends=[["prepare", "two words", "--flag"], "build"]
depends_post=["cleanup done"]
wait_for=["ready"]
env={MODE="ci", ENABLED=true, INHERITED=false, COUNT=3}
[tasks.wrap]
file="mise-tasks/file"
description="Wrapper"
""",
            header='#MISE description="File task"\n#MISE alias=["f"]\n',
        )
        for name in ("inline", "publish", "file", "f", "wrap"):
            with self.subTest(name=name):
                schema = self.compare_info(name)["usage_spec"]
                self.assertEqual(
                    schema["cmd"]["usage"],
                    "[-v --verbose] [-o --output-file <path>] <target> [profile]",
                )
        self.assertEqual(self.compare_info("wrap")["file"], "mise-tasks/file")

    def test_info_json_nested_choices_defaults_help_and_summaries(self):
        self.env["COLOR"] = "sensitive fixture value"
        specs = (
            'arg "<NAME>" default="" help="First\\nSecond"; flag "--dry-run -n"',
            'arg "[color]" env="COLOR" { choices "red" "blue" }; flag "-q" help=""',
            'flag "-o --out [path]" required=#true { choices "a" "b" }',
            'flag "--debug" default=#false; flag "-p <PORT>" default="8080"',
            'arg "[first]"; flag "-a"; arg "[second]"; flag "-b"; '
            'arg "<third>"; flag "--color <fmt>" required=#true',
            'arg "[one]"; arg "[two]"; arg "[three]"; flag "-V"',
        )
        for spec in specs:
            self.install(spec, extra="raw_args=true", header="#MISE raw_args=true\n")
            for name in ("inline", "file"):
                with self.subTest(name=name, spec=spec):
                    document = self.compare_info(name)
                    self.assertNotIn(self.env["COLOR"], json.dumps(document))

    def test_info_refuses_unsupported_usage_and_untrusted_file_targets(self):
        for spec in (
            'arg "<files>" var=#true',
            'flag "--verbose" count=#true',
            'arg "<item>"; mount "dynamic"',
            'include "untrusted"',
        ):
            self.install(spec)
            for name in ("inline", "file"):
                result = self.invoke(self.blood, name, info=True)
                self.assertNotEqual(result.returncode, 0, spec)
                self.assertEqual(result.stdout, "")
                self.assertTrue(result.stderr.strip())
        outside = self.project.parent / "outside"
        outside.write_text('#!/bin/sh\n#USAGE arg "<private>"\ntouch ran\n')
        outside.chmod(0o755)
        (self.project / "ref").symlink_to(outside)
        self.config.write_text('[tasks.ref]\nfile="ref"\n')
        result = self.invoke(self.blood, "ref", info=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertNotIn("private", result.stderr)
        self.assertFalse((self.project / "ran").exists())

    def install_declarations(self, script, extra=""):
        self.config.write_text(f"[tasks.inline]\nrun={json.dumps(script)}\n{extra}\n")

    def test_script_declarations_preserve_literal_values_without_evaluation(self):
        self.install_declarations(
            "python3 show.py {{ arg(name='target') }} "
            "{{option(name='output-file', short='o')}} "
            "{{flag(name='verbose',short='v')}}",
            extra='description="Legacy task\\nMore details."',
        )
        self.compare_info("inline")
        self.assertEqual(
            self.compare("inline", "name"),
            [[{"usage_target": "name"}, ["name", "false"]]],
        )
        literal = "one 'two' \\three\n$(touch injected) `touch extra` $HOME ☂ {{bad}}"
        values, argv = self.compare("inline", literal, "-vo", literal)[0]
        self.assertEqual(argv, [literal, literal, "true"])
        self.assertEqual(values["usage_output_file"], literal)
        self.assertEqual(values["usage_target"], literal)
        self.assertEqual(values["usage_verbose"], "true")
        for path in ("injected", "extra"):
            self.assertFalse((self.project / path).exists())
        self.assertEqual(
            self.compare("inline", "", "--output-file=")[0][1], ["", "", "false"]
        )
        self.compare("inline", "--", "--help")
        for args in ((), ("one", "two"), ("one", "-o"), ("one", "-o", "-v")):
            self.compare("inline", *args, status=1)

    def test_script_declarations_defaults_required_values_and_reuse(self):
        # Compare all metadata after a run without per-process timestamps.
        self.env["MISE_TASK_HISTORY"] = "0"
        self.install_declarations(
            [
                'python3 show.py {{arg(name="name", default="two words")}} '
                '--out={{option(name="out",short="o",required=true)}}',
                'python3 show.py hello-{{arg(name="name", default="two words")}}!',
            ]
        )
        self.compare_info("inline")
        self.compare("inline", status=1)
        data = self.compare("inline", "-o", "output file")
        self.assertEqual(data[0][1], ["two words", "--out=output file"])
        self.assertEqual(data[1][1], ["hello-two words!"])
        self.assertEqual(data[0][0], data[1][0])
        self.install_declarations(
            'python3 show.py {{arg(name="first", required=false)}} '
            '{{option(name="color",default="blue", help="Color")}} '
            '{{flag(name="quiet",default="true")}}'
        )
        self.compare_info("inline")
        self.assertEqual(self.compare("inline")[0][1], ["blue", "true"])
        self.compare("inline", "one", "--color=green")
        self.install_declarations(
            'python3 show.py {{arg(name="target")}}', extra="raw_args=true"
        )
        self.compare("inline", "one", "two", "-v")

    def test_script_declarations_shell_builtin_preserves_single_argv(self):
        self.install_declarations("printf '%s\\n' {{arg(name='who')}}")
        for binary in (self.rust, self.blood):
            result = self.invoke(binary, "inline", "two words; printf other")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, "two words; printf other\n")

    def test_script_declaration_setting_and_environment_precedence(self):
        setting = "MISE_TASK_DISABLE_SPEC_FROM_RUN_SCRIPTS"
        script = "python3 show.py {{arg(name='name')}}"
        self.install_declarations(
            script, extra="[settings.task]\ndisable_spec_from_run_scripts=true"
        )
        for value in (None, "yes", "1", "true"):
            if value is not None:
                self.env[setting] = value
            self.assertEqual(
                self.compare_info("inline")["usage_spec"]["cmd"]["args"], []
            )
            # The native subset refuses execution when extraction is disabled.
            result = self.invoke(self.blood, "inline", "abc")
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
        self.env[setting] = "false"
        self.compare_info("inline")
        self.compare("inline", "enabled")
        self.env[setting] = "true"
        self.install('arg "<name>"')
        self.compare("inline", "explicit")

    def test_unsafe_script_declaration_contexts_never_start_prerequisites(self):
        expressions = (
            "echo \"{{arg(name='target')}}\"",
            "echo '{{arg(name=\"target\")}}'",
            "echo {{arg(name='who')}} && touch ran",
            "echo {{arg(name='who')}} > ran",
            "eval {{arg(name='who')}}",
            "sh -c {{arg(name='who')}}",
            "{{arg(name='command')}}",
            "echo {{arg(name=env.NAME)}}",
            "echo {{arg(name='who') | safe}}",
            "echo {{arg(name='who',var=true)}}",
            "echo {{option(name='which',short='ab')}}",
            "echo {{arg(name='who')}} {{env.HOME}}",
        )
        for script in expressions:
            self.install_declarations(
                script, extra='depends=["first"]\n[tasks.first]\nrun="touch ran"'
            )
            result = self.invoke(self.blood, "inline", "touch ran")
            self.assertNotEqual(result.returncode, 0, script)
            self.assertEqual(result.stdout, "")
            self.assertTrue(result.stderr.strip())
            self.assertFalse((self.project / "ran").exists(), script)

    def test_usage_values_and_original_argv_are_separate(self):
        self.install(extra='env={usage_hidden="task"}')
        args = ("one", "two words", "-v", "--output-file=foo=bar")
        values = {
            "usage_target": "one",
            "usage_profile": "two words",
            "usage_verbose": "true",
            "usage_output_file": "foo=bar",
        }
        self.assertEqual(self.compare("inline", *args), [[values, []]])
        self.assertEqual(self.compare("file", *args), [[values, list(args)]])
        self.assertEqual(self.compare("inline", "a"), [[{"usage_target": "a"}, []]])

    def test_literal_values_are_never_shell_or_template_source(self):
        self.install()
        literal = "a'\";\n$(touch injected) `touch extra` $HOME * {{ bad }} ☂"
        for name in ("inline", "file"):
            args = (literal, "", "-o", literal)
            data = self.compare(name, *args)[0]
            self.assertEqual(data[0]["usage_target"], literal)
            self.assertEqual(data[0]["usage_output_file"], literal)
            self.assertEqual(data[0]["usage_profile"], "")
            self.assertEqual(data[1], [] if name == "inline" else list(args))
        for path in ("injected", "extra"):
            self.assertFalse((self.project / path).exists())

    def test_flags_clusters_and_literal_help_after_separator(self):
        self.install()
        for args in (
            ("-vvoFILE", "target"),
            ("-ov=FILE", "target"),
            ("-o=-dash", "target"),
            ("-o", "-1.5", "target"),
            ("-o", "-x", "filename"),
            ("target", "-o", "first", "--output-file=last"),
            ("target", "--output-file=", "--verbose=false"),
            ("-vx",),
            ("--", "--", "-v"),
            ("--", "--help"),
            ("--", "-h"),
        ):
            for name in ("inline", "file"):
                with self.subTest(task=name, args=args):
                    self.compare(name, *args)
        for args in ((), ("one", "two", "three"), ("foo", "-o"), ("-o", "-v", "x")):
            for name in ("inline", "file"):
                self.compare(name, *args, status=1)

    def test_defaults_environment_precedence_and_choices(self):
        spec = """arg "[color]" default="red" env="COLOR" {
    choices "red" "blue"
}
flag "--debug" default=#false env="DEBUG"
flag "-f --file <path>" required=#true
"""
        self.install(spec)
        self.compare("inline", status=1)
        defaults = self.compare("inline", "-f", "path")[0][0]
        self.assertEqual(defaults["usage_color"], "red")
        self.assertEqual(defaults["usage_debug"], "false")
        self.env.update(COLOR="blue", DEBUG="TRUE")
        for name in ("inline", "file"):
            inherited = self.compare(name, "-f", "path")[0][0]
            self.assertEqual(inherited["usage_color"], "blue")
            self.assertEqual(inherited["usage_debug"], "true")
            self.compare(name, "red", "-f", "path")
            self.compare(name, "invalid", "-f", "path", status=1)
        self.install(spec, extra='env={COLOR="red"}')
        self.assertEqual(
            self.compare("inline", "-f", "file")[0][0]["usage_color"], "red"
        )

    def test_unannotated_raw_and_multi_command_tasks(self):
        self.install(
            "", extra='[tasks.multi]\nrun=["python3 show.py","python3 show.py"]'
        )
        for name in ("inline", "file", "multi"):
            data = self.compare(name, "two words", "", "--as-is")
            self.assertEqual(data[-1], [{}, ["two words", "", "--as-is"]])
        self.install(extra="raw_args=true", header="#MISE raw_args=true\n")
        for name in ("inline", "file"):
            data = self.compare(name, "--help")
            self.assertEqual(data[0][0]["usage_target"], "stale")
            self.assertEqual(data[0][1], ["--help"])
            self.compare(name)
        self.install(
            extra='[tasks.multi]\nrun=["python3 show.py","python3 show.py"]\n'
            f"usage={json.dumps(SPEC)}"
        )
        data = self.compare("multi", "hello", "-v")
        self.assertEqual(len(data), 2)
        self.assertEqual(data[0], data[1])
        self.assertEqual(data[0][1], [])

    def test_script_header_forms_and_file_reference(self):
        for marker in ("# USAGE ", "#[USAGE] ", "# MISE ", "#USAGE\t"):
            with self.subTest(marker=marker):
                self.install(
                    marker=marker, extra='[tasks.wrap]\nfile="mise-tasks/file"'
                )
                for name in ("file", "wrap"):
                    self.compare(name, "alice", "-v")
                    self.compare(name, status=1)

    def test_executable_file_tasks_without_headers_keep_literal_argv(self):
        binary = self.project / "sh"
        shutil.copy("/bin/sh", binary)
        self.config.write_text('[tasks.binary]\nfile="sh"\n')
        for cli in (self.rust, self.blood):
            result = self.invoke(
                cli,
                "binary",
                "--",
                "-c",
                'printf "%s\\n" "$*"',
                "sh",
                "two words",
                "$(touch injected)",
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, "two words $(touch injected)\n")
        self.assertFalse((self.project / "injected").exists())

    def test_dependency_values_do_not_leak_into_callers(self):
        self.install(
            extra="""[tasks.parent]
run="python3 show.py"
depends=[["inline", "literal value", "-o", "path a"]]
"""
        )
        results = self.compare("parent")
        self.assertEqual(results[0][0]["usage_target"], "literal value")
        self.assertEqual(results[1], [{}, []])

    def test_unsupported_specs_and_invalid_calls_never_start_any_job(self):
        marker = self.project / "ran"
        extra = 'depends=["prepare"]\n[tasks.prepare]\nrun="touch ran"'
        for spec in (
            SPEC,
            'arg "<files>" var=#true',
            'flag "--flag" count=#true',
            'arg "[x]"; flag "--x"',
            'arg "<x>" { choices "ok"; complete "unknown" }',
            'include "unexpected"',
            'mount "dynamic"',
            'arg "[x]" default="{{env.SECRET}}"',
            'arg "unterminated',
        ):
            self.install(spec, extra=extra)
            for args in (("inline",), ("prepare", ":::", "file")):
                result = self.invoke(self.blood, *args)
                self.assertNotEqual(result.returncode, 0, (spec, args))
                self.assertTrue(result.stderr.strip())
                self.assertEqual(result.stdout, "")
                self.assertFalse(marker.exists(), (spec, args))

    def test_inherited_usage_values_cannot_become_shell_source(self):
        self.env["usage_target"] = "$(touch injected)"
        self.config.write_text(
            """[tasks.unsafe]
usage='arg "<target>"'
run='echo {{env.usage_target}}'
"""
        )
        self.compare("unsafe", "target", status=1)
        self.assertFalse((self.project / "injected").exists())

    def test_type_errors_and_unsafe_usage_templates_are_refused(self):
        for declaration in (
            "usage=false",
            'usage=["arg"]',
            'raw_args="false"',
            "usage='arg \"<who>\"'\nrun='echo {{usage.who}}'",
        ):
            self.config.write_text(
                '[tasks.prepare]\nrun="touch ran"\n[tasks.bad]\n' + declaration
            )
            result = self.invoke(self.blood, "prepare", ":::", "bad", "x")
            self.assertNotEqual(result.returncode, 0, declaration)
            self.assertFalse((self.project / "ran").exists())


if __name__ == "__main__":
    unittest.main()
