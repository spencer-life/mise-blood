"""Offline differential tests for environment reports and data directives."""

import json
import os
import pty
import shutil
import stat
import subprocess
import tempfile
import tomllib
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from bench.workloads import Fixture, paired_env, script

ROOT = Path(__file__).resolve().parents[1]


class Environment(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.blood = Path(
            os.environ.get("MISEBLOOD_BIN", ROOT / "build/miseblood")
        ).resolve()
        cls.rust = Path(shutil.which(os.getenv("MISE_ORIGINAL_BIN", "mise"))).resolve()
        if cls.rust.samefile(cls.blood):
            raise ValueError("Expected two different executables")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="mise-environment-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        fixture = Fixture(self.root, "empty")
        self.env = fixture.env | {"UNRELATED": "hidden-test-value"}
        self.project = fixture.project
        self.config = self.project / "mise.toml"
        self.marker = self.project / "unexpected"

    def tool(self, name, version):
        directory = self.root / "data/installs" / name / version / "bin"
        script(directory / name, "#!/bin/sh\ntouch unexpected\nexit 6\n")
        return directory

    def call(self, *args, binary=None, status=0, **env):
        proc = subprocess.run(
            [binary or self.blood, *args],
            cwd=self.project,
            env=paired_env(self.env | env),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertFalse(self.marker.exists())
        self.assertNotIn("hidden-test-value", proc.stdout + proc.stderr)
        self.assertEqual(proc.returncode, status, (args, proc.stderr))
        if status:
            self.assertEqual(proc.stdout, "")
            self.assertTrue(proc.stderr.strip())
        return proc.stdout

    def compare(self, *args, **env):
        expected = self.call(*args, binary=self.rust, **env)
        actual = self.call(*args, **env)
        if actual and any(k in args for k in ("--json", "-J", "--json-extended")):
            actual, expected = json.loads(actual), json.loads(expected)
        self.assertEqual(expected, actual, args)
        return actual

    def test_report_formats_and_layered_sources(self):
        self.config.write_text(
            '[env]\n_.file="base.env"\nB="config"\n_.path=["bin"]\nZ=false\n'
        )
        data_file = self.project / "base.env"
        data_file.write_text("A=dotenv\nB=dotenv\nZ=removed\n")
        local = self.project / "mise.local.toml"
        local.write_text('[env]\nC="local"\n')
        report = self.compare("env", "--json-extended")
        self.assertEqual(report["A"], {"value": "dotenv", "source": str(data_file)})
        self.assertEqual(report["B"], {"value": "config", "source": str(self.config)})
        self.assertEqual(report["C"], {"value": "local", "source": str(local)})
        self.assertNotIn("source", report["PATH"])
        self.assertNotIn("Z", report)
        self.compare("env", "--values")
        self.compare("env", "-J")
        self.compare("env", "-D")
        self.compare("e", "-J", "--values")
        self.compare("env", "--paths")
        self.compare("--no-env", "env", "--json-extended")
        self.call("env", "-D", "node@33.0.0", status=1)
        self.call("env", "--shell=other", status=2)
        self.call("env", "--shell", "--values", status=2)

    def test_tool_provenance_differs_from_applied_values(self):
        first = self.tool("go", "1.26.0")
        self.tool("go", "1.25.0")
        self.config.write_text(
            '[tools]\ngo="1.26.0"\n[env]\nGOBIN=false\nGOROOT="override"\n'
            'PATH="/declared"\n'
        )
        self.assertEqual(self.compare("env", "-J")["GOROOT"], "override")
        declared = self.compare("env", "--json-extended")
        self.assertEqual(declared["GOBIN"]["value"], str(first))
        self.assertEqual(declared["GOROOT"]["tool"], "go")
        self.assertEqual(declared["PATH"]["value"], "/declared")
        self.config.write_text('[tools]\ngo=["1.26.0", "1.25.0"]\n')
        self.compare("env", "--json-extended")
        selected = self.compare("env", "go@1.25.0", "--json-extended")
        self.assertEqual(selected["GOBIN"]["source"], "")
        self.compare("env", "-D", "go@1.25.0")

    def test_multiple_tool_overrides_keep_order_and_respect_locks(self):
        old = self.tool("node", "24.1.0")
        new = self.tool("node", "26.0.1")
        self.config.write_text('[tools]\nnode="26.0.1"\n')
        both = ("node@24.1.0", "node@26.0.1")
        self.assertEqual(self.compare("env", "--paths", *both), f"{old}\n{new}\n")
        self.compare("env", *both, "--json")
        self.compare("exec", *both, "--", "/usr/bin/printenv", "PATH")
        self.config.write_text('[tool_config]\nlocked=true\n[tools]\nnode="26.0.1"\n')
        (self.project / "mise.lock").write_text(
            'lockfile_version=3\n[[tools.node]]\nbackend="core:node"\n'
            'version="26.0.1"\nspecifiers=["26.0.1"]\n'
        )
        self.call("env", *both, "-J", status=1)
        self.call("exec", *both, "--", "touch", "unexpected", status=1)
        self.call("env", "node@26.0.1", "-J")

    def test_fish_exports_are_literal_and_keep_path_elements(self):
        fish = shutil.which("fish")
        value = "a'b\\'c\\d $(touch unexpected)\nsecond"
        self.config.write_text(
            '[env]\n_.path=["one two", "three"]\nREMOVE=false\nEMPTY=""\n'
            f"EXAMPLE={json.dumps(value)}\n"
        )
        code = self.call("env", "--shell=fish")
        self.assertIn("set -e -- REMOVE", code)
        self.assertIn(f"'{self.project}/one two' '{self.project}/three'", code)
        self.assertEqual(self.call("e", "-s", "fish"), code)
        self.assertEqual(self.call("env", SHELL="/usr/bin/fish"), code)
        self.assertEqual(self.call("env", MISE_SHELL="fish"), code)
        bash = self.call("env", "-s", "bash", SHELL="/usr/bin/fish")
        self.assertIn("export EXAMPLE=", bash)
        if fish:
            proc = subprocess.run(
                [
                    fish,
                    "-N",
                    "-c",
                    code + "\nset -q REMOVE; and exit 9\n"
                    "/usr/bin/printenv EXAMPLE EMPTY PATH",
                ],
                cwd=self.project,
                env=self.env | {"REMOVE": "previous"},
                text=True,
                capture_output=True,
                stdin=subprocess.DEVNULL,
                timeout=10,
            )
            self.assertFalse(self.marker.exists())
            self.assertEqual(proc.returncode, 0, proc.stderr)
            path = f"{self.project}/one two:{self.project}/three:{self.env['PATH']}"
            self.assertEqual(proc.stdout, f"{value}\n\n{path}\n")

    def test_defaults_are_lazy_and_required_values_can_come_from_later_sources(self):
        self.config.write_text("""[vars]
REGION = { default = "fallback" }
CHANNEL = { required = "Select the channel in a local override" }
"build-name" = "demo"
[env]
HTTP_PORT = { default = 3000 }
NOTE = { default = "{{env.MISSING}}" }
LEVEL = { default = "$REGION/{{vars.REGION}}" }
ENABLED = { value = true }
REMOVE = { value = false }
PICK = { required = true }
SUMMARY = { value = "{{vars['build-name']}}/{{vars.CHANNEL}}:$HTTP_PORT" }
""")
        local = self.project / "mise.local.toml"
        local.write_text(
            '[vars]\nCHANNEL="edge"\n[env]\nHTTP_PORT={default=2026}\nPICK="done"\n'
        )
        defaults = {"NOTE": "set", "HTTP_PORT": "", "REGION": "west", "REMOVE": "old"}
        result = self.compare("env", "--json", **defaults)
        self.assertNotIn("NOTE", result)
        self.assertNotIn("REMOVE", result)
        self.assertEqual(result["SUMMARY"], "demo/edge:3000")
        self.assertEqual(result["LEVEL"], "west/west")
        sources = self.compare("env", "--json-extended", **defaults)
        self.assertEqual(sources["HTTP_PORT"]["source"], str(self.config))
        self.assertEqual(sources["PICK"]["source"], str(local))
        self.compare("vars", "ls", "--no-header", **defaults)
        self.compare("vars", "-J", **defaults)
        self.compare("vars", "CHANNEL", "build-name", **defaults)
        self.compare("vars", "ls", "--json-extended", **defaults)
        self.compare("set", **defaults)
        self.compare("set", "SUMMARY", **defaults)
        self.compare("set", "HTTP_PORT", status=1, **defaults)
        self.compare("set", "PICK", status=1, **defaults)
        self.compare("exec", "--", "printenv", "SUMMARY", "PICK", **defaults)

    def test_required_assignments_distinguish_absent_empty_and_inherited_values(self):
        self.config.write_text(
            "[vars]\nREGION={required=true}\nRETRIES={default=3}\n"
            '[env]\nKEY={required="Set KEY"}\n'
        )
        self.compare("vars", "-J", KEY="")
        self.compare("vars", "--json-extended", REGION="", RETRIES="", KEY="")
        self.compare("env", "--json", REGION="", KEY="")
        self.compare("env", "--json", REGION="one", status=1)
        self.compare("env", "--json", KEY="one", status=1)
        self.call("exec", "--", "touch", "unexpected", status=1)
        self.call(
            "env", "-J", REGION="one", KEY="secret", __MISE_SECRET_KEYS="KEY", status=1
        )
        self.call("env", "-J", REGION="one", KEY="ok", __MISE_DIFF="foreign", status=1)
        self.config.write_text('[[env]]\nA={required=true}\n[[env]]\nA="same file"\n')
        self.compare("env", "--json", status=1)
        self.compare("env", "--json", A="")

    def test_data_assignments_never_enable_scripts_or_discard_guards(self):
        self.config.write_text(
            '[vars]\nNAME={default="local"}\n[env]\nCOPY="{{vars.NAME}}"\n'
            '[tasks.show]\nrun="echo {{env.COPY}}"\n'
        )
        self.call("run", "-q", "show", NAME="$(touch unexpected)", status=1)
        for value in (
            '{default="ignored", redact=true}',
            '{default="ignored", required=false}',
            '{value="ignored", required="missing"}',
            '{value="ignored", unknown=true}',
            '{age="ignored"}',
            '{prompt="text"}',
            "{default=true}",
            "1.5",
        ):
            with self.subTest(value=value):
                self.config.write_text(f"[env]\nKEY={value}\n")
                self.call("env", "--json", KEY="present", status=1)
                self.call("exec", "--", "touch", "unexpected", KEY="present", status=1)

    def test_tools_assignments_see_the_resolved_environment_on_the_second_pass(self):
        go = self.tool("go", "1.26.0")
        node = self.tool("node", "24.1.0")
        other = self.tool("node", "22.1.0")
        self.config.write_text("""[tools]
go="1.26.0"
node=["24.1.0", "22.1.0"]

[[env]]
_.path=["local"]
PREFIX={value="$EARLY/$GOROOT", tools=true}
GO_BIN={default="$GOROOT/bin", tools=true}
GO_VERSION={value="{{ tools.go.version }}", tools=true}
NODE_ONE={value="{{ tools.node[0].version }}", tools=true}
NODE_TWO={value="{{ tools['node'][1].path }}", tools=true}
REMOVED={value=false, tools=true}
LATE_PATH={value="$PATH", tools=true}
GOROOT={required=true, tools=true}
OVERLAP={value="$GO_BIN", tools=true}
[[env]]
EARLY="ready"
OVERLAP="before"
REMOVED="gone"
[tasks.demo]
env.NODE_ONE="task"
run="printenv NODE_ONE GO_BIN OVERLAP REMOVED"
""")
        result = self.compare("env", "--json")
        self.assertEqual(result["GO_BIN"], str(go))
        self.assertEqual(result["GO_VERSION"], "1.26.0")
        self.assertEqual(result["NODE_ONE"], node.parent.name)
        self.assertEqual(result["NODE_TWO"], str(other.parent))
        self.assertEqual(result["LATE_PATH"], result["PATH"])
        self.assertNotIn("REMOVED", result)
        self.assertEqual(result["OVERLAP"], str(go))
        sources = self.compare("env", "--json-extended")
        self.assertEqual(sources["OVERLAP"]["value"], "before")
        self.assertEqual(sources["REMOVED"]["value"], "gone")
        self.assertNotIn("source", sources["NODE_TWO"])
        self.compare("env", "-D")
        self.compare("set", "OVERLAP")
        self.compare("set")
        self.compare("exec", "--", "printenv", "GO_BIN", "OVERLAP", "NODE_TWO")
        self.compare("run", "-q", "demo")

    def test_tool_expressions_use_explicit_backend_names_and_enforce_shape(self):
        for backend, directory in [
            ("npm:prettier", "npm-prettier"),
            ("pipx:black", "pipx-black"),
            ("cargo:ripgrep", "cargo-ripgrep"),
        ]:
            with self.subTest(backend=backend):
                tool = self.tool(directory, "1.2.3")
                self.config.write_text(
                    f'[tools]\n"{backend}"="1.2.3"\n[env]\n'
                    f"ROOT={{value=\"{{{{tools['{backend}'].path}}}}\",tools=true}}\n"
                )
                self.assertEqual(self.compare("env", "-J")["ROOT"], str(tool.parent))
                self.compare("env", "--paths")
                self.compare("set")
        self.tool("node", "24.1.0")
        for expr in (
            "tools.node[0].version",
            "tools.node[99].path",
            "tools.node[env.INDEX].path",
            "tools.absent.path",
            "tools.node.install_path",
            "exec(command='touch unexpected')",
        ):
            with self.subTest(expr=expr):
                self.config.write_text(
                    '[tools]\nnode="24.1.0"\n[env]\n'
                    f'VALUE={{value="{{{{{expr}}}}}",tools=true}}\n'
                )
                self.call("env", "-J", status=1)
                self.call("exec", "--", "touch", "unexpected", status=1)
        self.config.write_text(
            '[tools]\nnode="24.1.0"\n[env]\nVALUE="{{ tools.node.version }}"\n'
        )
        self.compare("env", "-J", status=1)

    def test_dotenv_expansion_uses_file_values_first_and_keeps_quoted_data(self):
        self.config.write_text('[env]\n_.file=["optional.env", ".env"]\n')
        dotenv = self.project / ".env"
        dotenv.write_text(
            r"""export BASE=own
MID=$BASE/path
COPY="${MID}/$BASE"
PLAIN=words with spaces  # comment
HASH=keep#hash
EMPTY=# comment
UNC='\\server\share'
TRAILING='C:\temp\'
APOSTROPHE='it'\''s'
MIXED=a'b c'd
DOUBLE="one"'two'three
NAME=O'Brien
ESCAPED=\$BASE
LITERAL='$BASE'
MULTILINE="first
second"
MISSING=$UNKNOWN
AMB=$AMBIENT
NESTED=${ABSENT:-${BASE}/${MID}}
ALTERNATE=${EMPTY:+unset}${EMPTY+present}
UNSUPPORTED=${UNKNOWN:=literal}
INERT=$(touch unexpected)
UNICODE=π'λ'γ
"""
        )
        result = self.compare("env", "-J", BASE="ambient", AMBIENT="known")
        self.assertEqual(result["COPY"], "own/path/own")
        self.assertEqual(result["ESCAPED"], "$BASE")
        self.assertEqual(result["LITERAL"], "$BASE")
        self.assertEqual(result["APOSTROPHE"], "it's")
        self.assertEqual(result["MULTILINE"], "first\nsecond")
        self.assertEqual(result["ALTERNATE"], "present")
        self.assertEqual(result["AMB"], "known")
        self.compare("env", "--json-extended", BASE="caller", MISE_ENV_SHELL_EXPAND="0")
        self.compare("exec", "--", "printenv", "LITERAL", "MID", "NAME")
        self.config.write_text(
            '[env]\n_.file=".env"\n[tasks.show]\nrun="echo {{env.INERT}}"\n'
        )
        self.call("run", "-q", "show", status=1)

    def test_dotenv_encoding_missing_files_and_filtered_inheritance(self):
        self.config.write_text('env_file=["optional.env","sample.env"]\n')
        dotenv = self.project / "sample.env"
        for encoding in ("utf-8-sig", "utf-16"):
            with self.subTest(encoding=encoding):
                dotenv.write_text("A=見本\r\nB=$A\r\n", encoding=encoding)
                self.assertEqual(self.compare("env", "-J")["B"], "見本")
        dotenv.write_text("SAFE=$UNRELATED\n")
        env = json.loads(self.call("env", "-J", __MISE_SECRET_KEYS="UNRELATED"))
        self.assertEqual(env["SAFE"], "")
        for line in (
            'BAD="hidden-test-value',
            "BAD=${MISSING:?hidden-test-value}",
            "BAD=${MISSING",
            "hidden-test-value",
            "BAD=hidden-test-value\0",
        ):
            with self.subTest(line=line):
                dotenv.write_text("GOOD=before\n" + line)
                self.call("env", "-J", status=1)
                self.call("exec", "--", "touch", "unexpected", status=1)
        dotenv.write_bytes(b"\xff\xfe\x00")
        self.call("env", "-J", status=1)
        outside = self.root / "untrusted.env"
        outside.write_text("DONT_PRINT=hidden-test-value\n")
        (self.project / "link.env").symlink_to(outside)
        self.config.write_text('[env]\n_.file="link.env"\n')
        self.call("env", "-J", status=1)

    def test_structured_files_keep_literal_data_and_opt_into_expansion(self):
        self.config.write_text("""[env]
FIRST="value"
_.file = [
    { path = ["base.env", "later.env"], expand=true },
    "literal.json",
    { paths = ["app.toml", "stages.yaml", "more.json"], expand=true },
]
""")
        (self.project / "base.env").write_text("LOCAL=$FIRST/local\n")
        (self.project / "later.env").write_text("NEXT=$LOCAL/next\n")
        (self.project / "literal.json").write_text(
            '{"HASH":"$6$salt$hash", "N":1.10, "T":"{{ env.FIRST }}"}',
            encoding="utf-8-sig",
        )
        (self.project / "app.toml").write_text(
            'COUNT=3\nENABLED=false\nAPP="$NEXT/app"\n'
        )
        (self.project / "stages.yaml").write_text(
            "VAR: $APP/last\nVERSION: 1.10\nZIP: 02134\nNOTE: yes\n"
        )
        (self.project / "more.json").write_text(
            '{"FINAL":"$VAR","LINK":"$FINAL/stage","NUM":4,"BOOL":true}'
        )
        result = self.compare("env", "-J", salt="changed", hash="changed")
        self.assertEqual(result["LINK"], "value/local/next/app/last/stage")
        self.assertEqual(result["HASH"], "$6$salt$hash")
        self.assertEqual(result["VERSION"], "1.10")
        self.assertEqual(result["ZIP"], "02134")
        self.assertEqual(result["N"], "1.1")
        self.assertEqual(result["ENABLED"], "false")
        self.assertEqual(result["T"], "{{ env.FIRST }}")
        self.compare("env", "--json-extended")
        self.assertEqual(
            json.loads(self.call("status", "--json"))["env"]["files"],
            [
                "base.env",
                "later.env",
                "literal.json",
                "app.toml",
                "stages.yaml",
                "more.json",
            ],
        )
        self.compare("env", "-J", MISE_ENV_SHELL_EXPAND="false")
        self.compare("exec", "--", "printenv", "LINK", "HASH", "ENABLED")

    def test_deferred_files_see_backend_variables_in_order(self):
        go = self.tool("go", "1.26.0")
        self.config.write_text("""[tools]
go="1.26.0"
[env]
_.file=[{path="go.env",tools=true, expand=true},"ordinary.env"]
AFTER={value="$FROM_GO",tools=true}
""")
        (self.project / "go.env").write_text("FROM_GO=$GOROOT/bin:$DIR\n")
        (self.project / "ordinary.env").write_text("DIR=ordinary\n")
        result = self.compare("env", "-J")
        self.assertEqual(result["AFTER"], f"{go}:ordinary")
        self.compare("env", "--json-extended")
        self.compare("env", "-D")
        self.compare("set")

    def test_structured_and_protected_data_fail_closed_without_value_echo(self):
        for name, value in [
            ("x.json", '{"OUTER":{"X":"hidden-test-value"}}'),
            ("x.json", '{"S":null}'),
            ("x.json", '{"sops":{"age":"hidden-test-value"}}'),
            ("x.json", '{"FIRST":1} {"SECOND":"hidden-test-value"}'),
            ("x.yaml", "A: null\nB: hidden-test-value\n"),
            ("x.yaml", "A: [hidden-test-value]\n"),
            ("x.yaml", "sops: hidden-test-value\n"),
            ("x.toml", '[NESTED]\nKEY="hidden-test-value"\n'),
            ("x.toml", 'KEY="hidden-test-value"\nFLOAT=1.2\n'),
            ("x.toml", 'A="hidden-test-value"\nsops=false\n'),
        ]:
            with self.subTest(value=value):
                (self.project / name).write_text(value)
                self.config.write_text(f'[env]\n_.file="{name}"\n')
                self.call("env", "-J", status=1)
                self.call("exec", "--", "touch", "unexpected", status=1)
        for field in (
            'value="missing"',
            'values=["missing"]',
            'path="missing", redact=true',
            'path="missing", expand="true"',
            'path="missing", unsupported=false',
        ):
            with self.subTest(field=field):
                self.config.write_text(f"[env]\n_.file={{{field}}}\n")
                self.call("env", "--json", status=1)

    def test_literal_glob_prefixes_shallow_recursive_and_sorted_matches(self):
        for name in ("env.d/nested", "src*", "srcfoo"):
            (self.project / name).mkdir(parents=True)
        for name, contents in [
            ("env.d/2.env", "TWO=two\nORDER=2\n"),
            ("env.d/1.env", "ONE=one\nORDER=1\n"),
            ("env.d/nested/d.env", "DEEP=yes\nORDER=deep\n"),
            ("src*/.env", "OWN=yes\n"),
            ("src*/.env.local", "LOCAL=yes\n"),
            ("srcfoo/.env", "SIBLING=hidden-test-value\n"),
            ("srcfoo/.env.local", "OTHER=hidden-test-value\n"),
        ]:
            (self.project / name).write_text(contents)
        self.config.write_text('[env]\n_.file="env.d/*.env"\n')
        shallow = self.compare("env", "-J")
        self.assertEqual(shallow["ORDER"], "2")
        self.assertNotIn("DEEP", shallow)
        self.config.write_text('[env]\n_.file="env.d/**/*.env"\n')
        deep = self.compare("env", "-J")
        self.assertEqual(deep["DEEP"], "yes")
        self.assertEqual(deep["ORDER"], "deep")
        self.compare("env", "--json-extended")
        for value in ("{{cwd}}", "$SUB", "${SUB}", "{{env.SUB}}"):
            with self.subTest(value=value):
                self.config.write_text(
                    f'[env]\n_.file=["{value}/.env", "{value}/.env.*"]\n'
                )
                result = self.compare("-C", "src*", "env", "-J", SUB="src*")
                self.assertEqual(result["OWN"], "yes")
                self.assertEqual(result["LOCAL"], "yes")
        for value in ("{{env.SUB}}*", "$SUB*", "${SUB}*.env"):
            self.config.write_text(f'[env]\n_.file="{value}"\n')
            self.call("env", "-J", SUB="src", status=1)

    def test_find_up_respects_directory_group_order_and_trusted_roots(self):
        child = self.project / "child"
        deeper = child / "deeper"
        deeper.mkdir(parents=True)
        (self.project / ".env").write_text("ORDER=parent\nPARENT=one\n")
        (self.project / ".env.local").write_text("ORDER=parent-local\nEXTRA=two\n")
        (child / ".env").write_text("ORDER=child\nCHILD=three\n")
        config = child / "mise.toml"
        config.write_text('[env]\n_.file={path=[".env",".env.local"],find_up=true}\n')
        result = self.compare("-C", "child/deeper", "env", "-J")
        self.assertEqual(result["ORDER"], "child")
        self.assertEqual(result["EXTRA"], "two")
        self.compare("-C", "child", "env", "--json-extended")
        config.write_text(
            '[env]\n_.file=[{path=".env",find_up=true},'
            '{path=".env.local",find_up=true}]\n'
        )
        self.assertEqual(
            self.compare("-C", "child/deeper", "env", "-J")["ORDER"], "parent-local"
        )
        config.write_text('[env]\n_.file={path="{{cwd}}/.env*",find_up=true}\n')
        self.assertEqual(
            self.compare("-C", "child/deeper", "env", "-J")["ORDER"], "child"
        )
        (self.root / ".env.private").write_text("PRIVATE=hidden-test-value\n")
        self.call("-C", "child/deeper", "env", "-J")
        (child / ".env.external").symlink_to(self.root / ".env.private")
        self.call("-C", "child/deeper", "env", "-J", status=1)

    def test_expansion_cannot_reclassify_file_data_as_a_filename(self):
        (self.project / "input.env").write_text("SELECTED=private.env\n")
        (self.project / "private.env").write_text("HIDDEN=hidden-test-value\n")
        for value in ("$SELECTED", "${SELECTED}", "{{env.SELECTED}}"):
            self.config.write_text(f'[env]\n_.file=["input.env", "{value}"]\n')
            self.call("env", "-J", status=1)

    def test_env_file_setting_is_a_late_literal_dotenv_search(self):
        child = self.project / "child"
        child.mkdir()
        (self.project / "a.env").write_text("A=one\nORDER=first\n")
        (self.project / "b.env").write_text("B=$A\nORDER=second\n")
        (child / "a.env").write_text("ORDER=child\nCHILD=yes\n")
        self.config.write_text("""[settings]
env_file=["a.env","b.env"]
[env]
ORDER="project"
BEFORE="$A"
AFTER={value="$A",tools=true}
""")
        result = self.compare("-C", "child", "env", "-J")
        self.assertEqual(result["ORDER"], "child")
        self.assertEqual(result["BEFORE"], "$A")
        self.assertEqual(result["AFTER"], "one")
        self.assertEqual(result["B"], "")
        self.compare("-C", "child", "env", "--json-extended")
        self.compare("env", "-J", MISE_ENV_FILE="a.env")
        self.compare("env", "-J", MISE_ENV_FILE="b.env:a.env")
        self.compare("env", "-J", MISE_ENV_FILE="*.env")
        self.compare("--no-env", "env", "-J", MISE_ENV_FILE="a.env")
        self.config.write_text(
            '[settings]\nenv_file="a.env"\n[env]\nA={required=true}\n'
        )
        self.compare("env", "-J", status=1)

    def test_path_groups_keep_layer_order_and_respect_tool_boundaries(self):
        node = self.tool("node", "24.1.0")
        self.config.write_text("""[tools]
node="24.1.0"
[[env]]
_.path=["first", "second", {path="tools",tools=true}]
WITH_TOOLS={value="$PATH",tools=true}
[[env]]
_.path=["third", "second", {path="tail",position="append"}]
""")
        (self.project / "mise.local.toml").write_text("""[env]
_.path=[
    "near",
    {path="{{tools.node.path}}/extras",tools=true},
    {paths=["near-tail","last"],position="append"},
    {path="late-tail",position="append",tools=true},
]
""")
        result = self.compare("env", "--paths")
        paths = [
            node.parent / "extras",
            self.project / "tools",
            self.project / "near",
            self.project / "first",
            self.project / "second",
            self.project / "third",
            node,
            self.project / "late-tail",
            self.project / "near-tail",
            self.project / "last",
            self.project / "tail",
        ]
        self.assertEqual(result, "".join(f"{path}\n" for path in paths))
        applied = self.compare("env", "-J", PATH="/usr/bin:/bin:/usr/bin")
        self.assertNotIn(str(node.parent / "extras"), applied["WITH_TOOLS"])
        self.compare("env", "-D")
        self.compare("exec", "--", "printenv", "PATH")

    def test_existing_python_environment_uses_final_trusted_directory(self):
        self.tool("python", "3.13.2")
        venv = self.project / ".venv"
        (venv / "bin").mkdir(parents=True)
        script(venv / "bin/python", "#!/bin/sh\ntouch unexpected\nexit 1\n")
        self.config.write_text("""[tools]
python="3.13.2"
[env]
_.path=["local",{path="late",tools=true}]
_.python.venv="old"
""")
        local = self.project / "mise.local.toml"
        local.write_text("""[env]
_.python.venv={path=".venv",create=true,python="3.13"}
AFTER={value="$VIRTUAL_ENV",tools=true}
""")
        values = self.compare("env", "-J")
        self.assertEqual(values["VIRTUAL_ENV"], str(venv))
        self.assertEqual(values["AFTER"], str(venv))
        self.compare("env", "--paths")
        self.compare("env", "--json-extended")
        self.compare("env", "-D")
        self.compare("exec", "--", "printenv", "VIRTUAL_ENV", "PATH")
        self.compare("env", "-J", MISE_DISABLE_TOOLS="python")
        local.write_text('[env]\n_.python.venv={path="missing",create=false}\n')
        self.compare("env", "-J")
        local.write_text('[env]\n_.python.venv={path="missing",create=true}\n')
        self.call("env", "-J", status=1)
        self.call("exec", "--", "touch", "unexpected", status=1)
        self.assertFalse((self.project / "missing").exists())
        (self.root / "outside").mkdir()
        (self.project / "redirect").symlink_to(self.root / "outside")
        local.write_text('[env]\n_.python.venv="redirect"\n')
        self.call("env", "-J", status=1)
        local.write_text('[env]\n_.path={path="redirect",position="append"}\n')
        self.call("env", "-J", status=1)

    def test_saved_vars_resolve_before_defaults_and_after_explicit_values(self):
        self.config.write_text("""[vars]
NAME={prompt="Name", default="fallback"}
SITE={prompt="Site", required=true}
COPY="{{vars.NAME}}"
[env]
ANSWER="{{vars.NAME}} @ {{vars.SITE}}"
""")
        original = self.config.read_bytes()
        self.compare("vars", "NAME=Ada", "SITE=London", "build-label=first")
        self.compare("vars", "-J")
        self.compare("vars", "--json", "ls")
        self.compare("--no-config", "vars", "LABEL=office")
        self.compare("--no-config", "vars", "-J")
        self.compare("vars", "NAME", "COPY", "build-label")
        self.compare("env", "-J")
        self.compare("vars", "prompt", "SITE=Paris")
        self.compare("vars", "NAME=Grace", "NAME", "SITE")
        self.compare("vars", "-J", NAME="environment")
        self.compare("env", "-J", SITE="environment")
        self.assertEqual(self.config.read_bytes(), original)
        self.config.write_text('[vars]\nNAME="project"\n')
        self.compare("vars", "-J")
        self.compare("vars", "unset", "NAME", "SITE")
        self.compare("vars", "-J")
        self.assertEqual(self.config.read_text(), '[vars]\nNAME="project"\n')

    def test_answer_storage_is_private_distinct_and_concurrent(self):
        legacy = Path(self.env["MISE_STATE_DIR"]) / "vars.toml"
        legacy.write_text('[vars]\nNAME="legacy"\n')
        path = legacy.parent / "miseblood" / "vars.toml"
        self.assertEqual(json.loads(self.call("vars", "-J")), {})
        self.assertFalse(path.exists())
        with ThreadPoolExecutor(max_workers=5) as pool:
            list(pool.map(lambda n: self.call("vars", f"field{n}=v{n}"), range(12)))
        expected = {f"field{i}": f"v{i}" for i in range(12)}
        self.assertEqual(tomllib.loads(path.read_text())["vars"], expected)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)
        extended = json.loads(self.call("vars", "--json-extended"))
        self.assertEqual(
            extended,
            {k: {"value": v, "source": str(path)} for k, v in expected.items()},
        )
        self.assertEqual(legacy.read_text(), '[vars]\nNAME="legacy"\n')
        self.assertFalse(self.config.exists())

    def test_saved_answers_cannot_become_code_or_follow_links(self):
        payload = "$(touch unexpected)"
        self.call("vars", f"QUESTION={payload}")
        self.config.write_text(
            '[vars]\nQUESTION={required=true}\n[env]\nVALUE="{{vars.QUESTION}}"\n'
            '[tasks.test]\nrun="echo {{vars.QUESTION}}"\n'
        )
        self.assertEqual(json.loads(self.call("env", "-J"))["VALUE"], payload)
        self.call("run", "-q", "test", status=1)
        path = Path(self.env["MISE_STATE_DIR"]) / "miseblood/vars.toml"
        original = path.read_bytes()
        for args in (
            ("NEW=one", "EMPTY="),
            ("NEW=one", "=invalid"),
            ("--json", "NEW=one"),
            ("unset",),
            ("prompt", "QUESTION"),
        ):
            self.call("vars", *args, status=1)
            self.assertEqual(path.read_bytes(), original)
        target = self.root / "unrelated"
        path.rename(target)
        for linked in ("symlink", "hardlink"):
            if linked == "symlink":
                path.symlink_to(target)
            else:
                path.hardlink_to(target)
            self.call("vars", "NEW=two", status=1)
            self.call("vars", "-J", status=1)
            self.assertEqual(target.read_bytes(), original)
            path.unlink()
        target.rename(path)
        path.chmod(0o644)
        self.call("vars", "unset", "QUESTION", status=1)
        self.assertEqual(path.read_bytes(), original)

    def test_prompt_is_explicit_and_keeps_following_defaults(self):
        self.config.write_text(
            '[vars]\nFIRST={required=true,prompt="First"}\n'
            'SECOND={default="{{vars.FIRST}}-copy",prompt="Second"}\n'
            '[env]\nRESULT="{{vars.SECOND}}"\n'
        )
        self.call("vars", "prompt", status=1)
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        proc = subprocess.Popen(
            [self.blood, "vars", "prompt"],
            cwd=self.project,
            env=paired_env(self.env),
            stdin=slave,
            stderr=slave,
            stdout=subprocess.PIPE,
        )
        try:
            os.write(master, b"first answer\n\n")
            stdout, _ = proc.communicate(timeout=8)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
        self.assertEqual(proc.returncode, 0, stdout)
        self.assertNotIn(b"first answer", stdout)
        self.assertEqual(self.call("vars", "SECOND"), "first answer-copy\n")
        self.assertEqual(
            json.loads(self.call("env", "-J"))["RESULT"], "first answer-copy"
        )
