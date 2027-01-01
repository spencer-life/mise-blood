"""Require a real dispatcher and prove that it follows a version switch."""

import os
import tempfile
import unittest
from pathlib import Path

import command_shim
import compare
from workloads import CASES, NODE, OLD_NODE, Fixture, script

CASE = next(case for case in CASES if case.name == "shim-node")


class ShimMeasurement(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix="dispatch-")
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.binary = self.root / "miseblood"
        script(self.binary, "#!/bin/sh\nexit 1\n")
        self.f = Fixture(self.root / "fixture", "shim")
        self.f.shim_owner = "miseblood"
        self.launcher = self.f.root / "data/shims/node"

    def test_shim_store_ancestors_are_not_group_writable(self):
        previous = os.umask(0o002)
        try:
            fixtures = compare.case_projects(self.root / "side", [CASE])
            store = fixtures[CASE.label].root / "data"
            for path in (store, store.parent, store.parent.parent):
                self.assertEqual(path.stat().st_mode & 0o022, 0)
            self.assertEqual(os.umask(0o002), 0o002)
        finally:
            os.umask(previous)

    def test_only_the_owner_receives_the_fixture_store(self):
        for owner, key, other in (
            ("mise", "MISE_DATA_DIR", "MISEBLOOD_DATA_DIR"),
            ("miseblood", "MISEBLOOD_DATA_DIR", "MISE_DATA_DIR"),
        ):
            self.f.shim_owner = owner
            env = compare.benchmark_env(self.f)
            self.assertEqual(env[key], str(self.f.root / "data"))
            self.assertNotIn(other, env)
            for k in ("MISE_SHIMS_DIR", "MISEBLOOD_SHIMS_DIR"):
                self.assertNotIn(k, env)
        self.f.shim_owner = "unknown"
        with self.assertRaises(ValueError):
            compare.benchmark_env(self.f)

    def test_static_or_redirected_launchers_are_rejected(self):
        script(self.launcher, "#!/bin/sh\nexit 0\n")
        for family in ("mise", "miseblood"):
            with self.assertRaises(ValueError):
                command_shim.inspect_launcher(self.launcher, self.binary, family)
        self.launcher.unlink()
        self.launcher.symlink_to(self.binary)
        with self.assertRaises(ValueError):
            command_shim.inspect_launcher(self.launcher, self.binary, "miseblood")
        command_shim.inspect_launcher(self.launcher, self.binary, "mise")

    def test_version_change_args_and_diagnostics_are_verified(self):
        self.calls = []

        def run(binary, argv, fixture, **_):
            self.calls.append(binary)
            if binary == self.binary:
                self.assertEqual(argv, ("reshim",))
                script(self.launcher, f"#!{binary} --_shim\n")
                return "created node\n", "", {}
            self.assertEqual(binary, self.launcher)
            self.assertEqual(argv, ("--version", "a b", ""))
            config = (fixture.project / "mise.toml").read_text()
            version = OLD_NODE if '"24"' in config else NODE
            return f"{version}:bench:3\n<--version>\n<a b>\n<>\n", "", {"sample": 1}

        result = command_shim.measure(self.binary, CASE, self.f, run, preflight=True)
        self.assertEqual(self.calls, [self.binary, self.launcher, self.launcher])
        self.assertEqual(result, {"sample": 1})
        out, _, _ = run(self.launcher, CASE.args[1:], self.f)
        for output, err in (
            (out, "unexpected"),
            (out.replace(NODE, OLD_NODE), ""),
            (out.replace("<>", ""), ""),
        ):
            with self.assertRaises(ValueError):
                command_shim.verify(output, err, NODE)
