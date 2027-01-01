"""Executable precedence is independent of configuration display order."""

import unittest

from bench.workloads import script
from integration import test_tools


class ToolPriority(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_tools.ToolCompatibility.setUpClass()

    def setUp(self):
        self.c = test_tools.ToolCompatibility()
        self.c.setUp()
        self.addCleanup(self.c.doCleanups)
        for tool, version in (
            ("npm", "11.7.0"),
            ("pnpm", "10.3.0"),
            ("terraform", "1.9.4"),
        ):
            folder = self.c.installs / tool / version
            script(folder / tool, f"#!/bin/sh\necho root-{tool}\n")
            script(folder / "bin" / tool, f"#!/bin/sh\necho nested-{tool}\n")

    def test_package_managers_take_priority_over_node(self):
        self.c.config.write_text('[tools]\nnode="24"\npnpm="10.3.0"\nnpm="11.7.0"\n')
        self.assertEqual(
            self.c.compare("current"), "node 24.15.1\npnpm 10.3.0\nnpm 11.7.0\n"
        )
        self.c.compare("ls", "--current", "--json")
        self.c.compare("bin-paths", "--json")
        self.c.compare("bin-paths", "node", "npm")
        self.c.compare("env", "--paths")
        self.c.compare("which", "npm")
        self.c.compare("which", "--tool", "node", "npm")
        self.assertEqual(self.c.compare("exec", "--", "npm"), "root-npm\n")
        self.assertEqual(self.c.compare("exec", "--", "pnpm"), "root-pnpm\n")

    def test_standalone_aqua_archive_path(self):
        self.c.config.write_text('[tools]\nterraform="1.9.4"\n')
        self.c.compare("bin-paths")
        self.c.compare("which", "terraform")
        self.c.compare("ls", "--current", "--json")
        self.assertEqual(self.c.compare("exec", "--", "terraform"), "root-terraform\n")
