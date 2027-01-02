"""Run task CLI tests in a disposable project with a minimal, offline PATH."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from bench.workloads import Fixture, paired_env

ROOT = Path(__file__).resolve().parents[1]


class TaskCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.native = Path(
            os.getenv("MISEBLOOD_BIN", ROOT / "build/miseblood")
        ).resolve()
        cls.reference = Path(shutil.which(os.getenv("MISE_ORIGINAL_BIN", "mise")))
        if cls.native.samefile(cls.reference):
            raise ValueError("Two distinct executables are required")

    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="mb-task-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        fixture = Fixture(self.root, "empty")
        self.env = fixture.env | {"MISE_TASK_HISTORY": "0"}
        self.p = fixture.project
        self.config = self.p / "mise.toml"
        self.global_config = Path(self.env["MISE_CONFIG_DIR"]) / "config.toml"

    def call(self, *args, binary=None, status=0, stdin="", **env):
        settings = paired_env(
            {k: v for k, v in (self.env | env).items() if v is not None}
        )
        settings.update({k: v for k, v in env.items() if k.startswith("MISEBLOOD_")})
        result = subprocess.run(
            [binary or self.native, *args],
            env={k: v for k, v in settings.items() if v is not None},
            cwd=self.p,
            input=stdin,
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
        before = self.call(*args, binary=self.reference, **kwargs).stdout
        after = self.call(*args, **kwargs).stdout
        if "--json" in args or "-J" in args:
            self.assertEqual(json.loads(before), json.loads(after), args)
        else:
            self.assertEqual(before, after, args)
        return after
