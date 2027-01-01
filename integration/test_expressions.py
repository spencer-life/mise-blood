"""Differential and safety checks for declarative project templates."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from bench.workloads import Fixture, paired_env

ROOT = Path(__file__).resolve().parents[1]


class ProjectExpressions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.blood = Path(
            os.environ.get("MISEBLOOD_BIN", ROOT / "build/miseblood")
        ).resolve()
        cls.rust = Path(shutil.which(os.getenv("MISE_ORIGINAL_BIN", "mise"))).resolve()
        if cls.blood.samefile(cls.rust):
            raise ValueError("Expected separate Rust and Blood executables")

    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="mise-expressions-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        fixture = Fixture(self.root, "empty")
        self.env = fixture.env
        self.project = fixture.project
        self.config = self.project / "mise.toml"
        self.marker = self.project / "unexpected"
        self.env.update(
            TOKEN="host",
            TITLE=" Hello World ",
            EMPTY="",
            UNRELATED="private-value",
        )

    def call(self, *args, binary=None, status=0, **env):
        result = subprocess.run(
            [binary or self.blood, *args],
            env=paired_env(self.env | env),
            cwd=self.project,
            stdin=subprocess.DEVNULL,
            text=True,
            capture_output=True,
            check=False,
            timeout=8,
        )
        self.assertFalse(self.marker.exists())
        self.assertNotIn("private-value", result.stdout + result.stderr)
        self.assertEqual(result.returncode, status, (args, result.stderr))
        if status:
            self.assertEqual(result.stdout, "")
        return result.stdout

    def compare(self, *args, **kwargs):
        expected = self.call(*args, binary=self.rust, **kwargs)
        actual = self.call(*args, **kwargs)
        if "--json" in args and actual:
            self.assertEqual(json.loads(actual), json.loads(expected), args)
            return json.loads(actual)
        self.assertEqual(actual, expected, args)
        return actual

    def test_defaults_filter_chains_and_inherited_values(self):
        self.config.write_text("""[vars]
slug = "{{env.TITLE | trim | replace(from=' ',to='-') | lower}}"
label = "{{vars.slug | capitalize}}"
blank = "{{env.EMPTY | default(value='missing')}}"
fallback = "{{env.EMPTY | default(boolean=true, value='empty')}}"
[env]
TOKEN = "local"
COMBINED = "{{ vars.label ~ ':' ~ env.TOKEN ~ ':' ~ get_env(name='TOKEN') }}"
FALLBACK = "{{get_env(name='ABSENT',default='other') | upper}}"
EMPTY = "{{get_env(name='EMPTY',default='fallback')}}"
SPECIAL = "{{vars.absent | default(value='a, | b') | replace(to='-',from=', | ')}}"
TRIM = "{{env['UNICODE'] | trim}}"
START = "{{env.TITLE | trim_start}}"
END = "{{env.TITLE | trim_end}}"
""")
        self.env["UNICODE"] = "\u2003naïve 🦊\u00a0"
        values = self.compare("vars", "--json")
        self.assertEqual(values["blank"], "")
        self.assertEqual(values["fallback"], "empty")
        data = self.compare("env", "--json")
        self.assertEqual(data["COMBINED"], "Hello-world:local:host")
        self.assertEqual(data["SPECIAL"], "a-b")
        self.assertEqual(data["TRIM"], "naïve 🦊")
        self.assertNotIn("UNRELATED", data)
        self.compare("exec", "--", "printenv", "COMBINED", "EMPTY", "FALLBACK")

    def test_env_uses_previous_assignments_but_get_env_preserves_inheritance(self):
        self.config.write_text("""[env]
TOKEN=false
REMOVED="{{env.TOKEN|default(value='missing')}}"
ORIGINAL="{{get_env(name='TOKEN', default='missing')}}"
EARLY="{{env.LATER | default(value='early')}}"
LATER="later"
FROM_PROJECT="{{env.LATER | upper}}"
FROM_HOST="{{get_env(name='LATER',default='absent')}}"
""")
        data = self.compare("env", "--json")
        self.assertEqual(data["REMOVED"], "missing")
        self.assertEqual(data["ORIGINAL"], "host")
        self.assertEqual(data["EARLY"], "early")
        self.assertEqual(data["FROM_PROJECT"], "LATER")
        self.assertEqual(data["FROM_HOST"], "absent")
        self.assertNotIn("TOKEN", data)

    def test_vars_across_layers_resolve_before_project_env(self):
        child = self.project / "child"
        child.mkdir()
        self.config.write_text("""[vars]
CHANNEL="first"
[env]
PARENT="{{vars.CHANNEL | upper}}/{{vars.CHILD | default(value='fallback')}}"
""")
        (child / "mise.toml").write_text("""[vars]
CHANNEL="last"
CHILD="{{env.PARENT|default(value='from-vars')}}"
[env]
FINAL="{{env.PARENT | lower}}"
""")
        self.compare("-C", "child", "vars", "--json")
        data = self.compare("-C", "child", "env", "--json")
        self.assertEqual(data["FINAL"], "last/from-vars")

    def test_path_context_handles_nested_configs_without_filesystem_filters(self):
        (self.project / "child").mkdir()
        for relative in (
            "mise.toml",
            ".mise/config.toml",
            ".config/mise/mise.toml",
            "mise/conf.d/tools/mise.toml",
        ):
            path = self.project / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("""[env]
ROOT="{{config_root}}"
SOURCE="{{config_source}}"
LEAF="{{config_source|basename}}"
PARENT="{{config_source|dirname}}"
STEM="{{config_source|file_stem}}"
EXT="{{config_source|extname}}"
DIR="{{cwd|basename}}"
RELATIVE="{{'./a/../bin' | absolute}}"
BIN="{{[config_root, 'node_modules', '.bin'] | join_path}}"
""")
            with self.subTest(relative=relative):
                data = self.compare("-C", "child", "env", "--json")
                self.assertEqual(data["SOURCE"], str(path))
                self.assertEqual(data["DIR"], "child")
            path.unlink()
        (self.project / "bin").mkdir()
        self.config.write_text("""[env]
_.path=["{{[config_root, 'bin'] | join_path}}"]
""")
        self.compare("env", "--json")

    def test_rendered_input_is_data_in_env_exec_and_tasks(self):
        self.env["INPUT"] = "it's $(touch unexpected); {{env.UNRELATED}} | ok"
        self.config.write_text("""[vars]
value="{{get_env(name='INPUT')}}"
[env]
PAYLOAD="{{vars.value}}"
[tasks.display]
run='printf "%s" "$PAYLOAD"'
""")
        data = self.compare("env", "--json")
        self.assertEqual(data["PAYLOAD"], self.env["INPUT"])
        self.assertEqual(
            self.compare("exec", "--", "printenv", "PAYLOAD"), self.env["INPUT"] + "\n"
        )
        self.assertEqual(self.compare("run", "-q", "display"), self.env["INPUT"])
        exports = self.call("env", "-s", "bash")
        self.assertEqual(
            self.call(
                "--no-config",
                "exec",
                "--",
                "/bin/bash",
                "--noprofile",
                "--norc",
                "-c",
                exports + 'printf "%s" "$PAYLOAD"',
            ),
            self.env["INPUT"],
        )

    def test_missing_input_is_an_error_and_empty_input_is_present(self):
        for expr in (
            "get_env(name='MISSING')",
            "get_env(name='MISSING')|default(value='x')",
            "env.MISSING|upper|default(value='x')",
        ):
            self.config.write_text('[env]\nX="{{' + expr + '}}"\n')
            self.compare("env", "--json", status=1)
        self.config.write_text("""[env]
X="{{get_env(name='EMPTY',default='fallback')}}"
""")
        self.assertEqual(self.compare("env", "--json")["X"], "")

    def test_computed_values_cannot_be_reinterpreted_as_shell_or_file_input(self):
        self.env["INPUT"] = ";touch unexpected"
        for task in ("echo {{env.COPY}}", "echo {{vars.value}}"):
            self.config.write_text(
                """[vars]
value="{{get_env(name='INPUT')}}"
[env]
PAYLOAD="{{vars.value}}"
COPY="$PAYLOAD"
[tasks.display]
run="""
                + json.dumps(task)
                + "\n"
            )
            self.call("run", "-q", "display", status=1)
        (self.project / "private.env").write_text("LEAK=private-value\n")
        self.config.write_text("""[env]
SOURCE="{{get_env(name='FILE')}}"
_.file="{{env.SOURCE}}"
""")
        self.call("env", "--json", FILE="private.env", status=1)
        self.config.write_text("[env]\nX=\"{{env.INPUT | default(value='none')}}\"\n")
        self.call("env", "--json", INPUT="$UNRELATED", status=1)
        data = self.compare(
            "env", "--json", INPUT="$UNRELATED", MISE_ENV_SHELL_EXPAND="false"
        )
        self.assertEqual(data["X"], "$UNRELATED")

    def test_get_env_reads_the_filtered_view_even_for_explicit_exec(self):
        self.env.update(
            __MISE_SECRET_KEYS="UNRELATED", __MISE_FISH_SECRET_7="private-value"
        )
        self.config.write_text("""[env]
FIRST="{{get_env(name='UNRELATED', default='absent')}}"
SECOND="{{env.UNRELATED | default(value='absent')}}"
FISH="{{get_env(name='__MISE_FISH_SECRET_7', default='absent')}}"
MARKER="{{get_env(name='__MISE_SECRET_KEYS', default='absent')}}"
""")
        data = self.compare("env", "--json")
        for key in ("FIRST", "SECOND", "FISH", "MARKER"):
            self.assertEqual(data[key], "absent")
        code = (
            "import os; print(os.getenv('FIRST'), os.getenv('SECOND'),"
            " 'UNRELATED' in os.environ, '__MISE_FISH_SECRET_7' in os.environ)"
        )
        self.assertEqual(
            self.compare("exec", "--", "python3", "-c", code),
            "absent absent True True\n",
        )

    def test_untrusted_or_unsupported_requests_stop_before_a_child_runs(self):
        for expr in (
            "exec(command='touch unexpected')",
            "load_file(path='private.env')",
            "get_env(name=vars.key)",
            "get_env(name='UNRELATED',default=exec(command='touch unexpected'))",
            "env | json_encode",
            "vars | json_encode",
            "env[vars.key]",
            "config_source | canonicalize",
            "env.UNRELATED | default(value='private-value') | unknown",
            "env.A | default(value='{{env.UNRELATED}}')",
            "env.TITLE | replace(from='a',from='b',to='c')",
            "get_env(name='INPUT',name='UNRELATED')",
            "env.TITLE | " + "lower | " * 33 + "trim",
        ):
            with self.subTest(expr=expr):
                self.config.write_text(
                    '[vars]\nkey="UNRELATED"\n[env]\nOK="first"\nX='
                    + json.dumps("{{ " + expr + " }}")
                    + '\n[tasks]\nprobe="touch unexpected"\n'
                )
                self.call("env", "--json", status=1)
                self.call("run", "-q", "probe", status=1)
        self.config.write_text("""[env]
X="{{ get_env(name='UNRELATED') }}"
""")
        self.call("env", "--json", MISE_TRUSTED_CONFIG_PATHS="", status=1)
        self.assertNotIn("X", json.loads(self.call("--no-config", "env", "--json")))
        self.assertNotIn("X", json.loads(self.call("--no-env", "env", "--json")))
