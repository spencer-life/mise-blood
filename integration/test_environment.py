"""Offline differential tests for environment reports and data directives."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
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
