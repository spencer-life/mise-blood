"""Capture task inspection in disposable projects without sending it to a terminal."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from bench.workloads import Fixture

ROOT = Path(__file__).resolve().parents[1]
HAZARDS = r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069]"


class TaskTerminal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.blood = Path(
            os.getenv("MISE_BLOOD_BIN", ROOT / "build/mise-blood")
        ).resolve()
        cls.rust = Path(shutil.which(os.getenv("MISE_ORIGINAL_BIN", "mise"))).resolve()
        if cls.blood.samefile(cls.rust):
            raise ValueError("Expected separate Rust and Blood executables")

    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="mise-terminal-")
        self.addCleanup(scratch.cleanup)
        fixture = Fixture(Path(scratch.name).resolve(), "empty")
        self.env, self.project = fixture.env, fixture.project
        self.config = self.project / "mise.toml"

    def call(self, *args, binary=None):
        result = subprocess.run(
            [binary or self.blood, *args],
            cwd=self.project,
            env=self.env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=False,
            timeout=8,
        )
        self.assertEqual(result.returncode, 0, (args, result.stderr))
        self.assertEqual(result.stderr, b"")
        # Decode bytes directly. Universal newline mode would hide stray CRs.
        text = result.stdout.decode()
        if "--json" in args:
            return json.loads(text)
        self.assertNotRegex(text, HAZARDS)
        return text

    def test_untrusted_task_fields_and_json(self):
        del self.env["MISE_TRUSTED_CONFIG_PATHS"]
        name, label = "build\x1b[0m", r"build\x1b[0m"
        dep, dependency = "dep\u009b\u202e", r"dep\u{009b}\u{202e}"
        alias = "alias\ttwo\nthree\x7f"
        desc = "test\r\nnext\x07\u2028"
        script = "printf '\\n'\n\t# mark\x1b[0m\r\ntouch marker"
        self.config.write_text(
            f"[tasks.{json.dumps(name)}]\nalias={json.dumps(alias)}\n"
            f"description={json.dumps(desc)}\ndepends=[{json.dumps(dep)}]\n"
            f"run={json.dumps(script)}\n[tasks.{json.dumps(dep)}]\nrun='true'\n"
        )
        self.assertEqual(self.call("tasks", "--name-only"), f"{label}\n{dependency}\n")
        for extra in [(), ("--extended",)]:
            listing = self.call("tasks", *extra)
            self.assertEqual(len(listing.splitlines()), 2)
            self.assertNotIn("\t", listing)
            self.assertIn(r"test\r\nnext\x07\u{2028}", listing)
            if extra:
                self.assertIn(r"alias\ttwo\nthree\x7f", listing)
        info = self.call("tasks", "info", name)
        self.assertIn(f"Task: {label}\n", info)
        self.assertIn(r"Aliases: alias\ttwo\nthree\x7f", info)
        self.assertIn(f"Depends on: {dependency}\n", info)
        self.assertIn("Run:\n  printf '\\n'\n\t# mark\\x1b[0m\ntouch marker\n", info)
        self.assertEqual(
            self.call("tasks", "deps", name), f"{label}\n└── {dependency}\n"
        )
        dot = self.call("tasks", "deps", name, "--dot")
        for field in (label, dependency):
            self.assertIn(f"[ label = {json.dumps(field)}]", dot)
        self.assertIn("0 -> 1 [ ]", dot)
        rows = self.call("tasks", "--json")
        for row in [rows[0], self.call("tasks", "info", name, "--json")]:
            self.assertEqual(row["name"], name)
            self.assertEqual(row["description"], desc)
            self.assertEqual(row["aliases"], [alias])
            self.assertEqual(row["depends"], [dep])
            self.assertEqual(row["run"], [script])
        self.assertFalse((self.project / "marker").exists())

    def test_usage_and_file_metadata_preserve_layout_without_running(self):
        del self.env["MISE_TRUSTED_CONFIG_PATHS"]
        usage = 'arg "<target>" help="Target\x1b[0m"\n\tflag "--extra"'
        self.config.write_text(
            '[tasks."cli\\u001b[0m"]\ndescription="First\\r\\nNext\\rmark"\n'
            f"usage={json.dumps(usage)}\nrun='touch marker'\n"
        )
        text = self.call("run", "cli\x1b[0m", "--help")
        self.assertEqual(
            text,
            "Usage: mise-blood run cli\\x1b[0m [-- ARGS]\nFirst\nNext\\rmark\n"
            'arg "<target>" help="Target\\x1b[0m"\n\tflag "--extra"\n',
        )
        self.assertEqual(self.call("tasks", "--json")[0]["usage"], usage)
        task = self.project / "mise-tasks" / "check\x1b[0m.sh"
        task.parent.mkdir()
        task.write_text(
            '#!/bin/sh\n#MISE description = "File\\u001b[0m"\n'
            '#USAGE arg "<name>" help="Target\x1b[0m"\n'
            '#USAGE flag "--extra"\ntouch marker\n'
        )
        task.chmod(0o700)
        self.assertIn(r"mise-tasks/check\x1b[0m.sh", self.call("tasks", "-x"))
        info = self.call("tasks", "info", task.stem)
        for field in ("Source", "File"):
            self.assertIn(f"{field}: {task.parent}/check\\x1b[0m.sh\n", info)
        self.assertIn(
            'File\\x1b[0m\narg "<name>" help="Target\\x1b[0m"\nflag "--extra"\n',
            self.call("run", task.stem, "-h"),
        )
        self.assertFalse((self.project / "marker").exists())

    def test_unicode_columns_and_plain_graph_match_rust(self):
        self.config.write_text(
            '[tasks]\n"界"={description="Item"}\n"e\u0301"={description="Accent"}\n'
            '"☃"={description="Snow"}\n"👩‍💻"={description="Team"}\n'
            'runme={description="Run", depends=["界", "☃"]}\n'
        )
        for args in [
            ("tasks",),
            ("tasks", "--name-only"),
            ("tasks", "deps", "runme"),
            ("tasks", "--json"),
            ("tasks", "info", "runme", "--json"),
        ]:
            with self.subTest(args=args):
                self.assertEqual(self.call(*args), self.call(*args, binary=self.rust))
