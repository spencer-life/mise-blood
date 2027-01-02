"""Test command discovery and completion counts."""

import unittest

from parity import inventory, public_spec

EXPORT = '''name mise
cmd run help="Run a task" {
    alias r
    flag "-n --dry-run" help="Simulate"
    flag "--hidden" hide=#true
    flag "-h --help" builtin=#true
    long_help #"""
cmd inside-example help="A command in a documentation excerpt" {
"""# style=green
}
cmd tools help="Manage tools" {
    alias t tool
    cmd ls help="List tools" {
        alias list
        flag "--json"
        cmd fields help="List available names" {
        }
    }
    cmd old hide=#true {
        cmd legacy help="Used to be a subcommand" {
        }
    }
}
cmd internal hide=#true help="Internal" {
    alias bypass
}
'''


class Discovery(unittest.TestCase):
    def test_skips_hidden_subtrees_and_examples(self):
        spec = public_spec(EXPORT)
        self.assertEqual(
            spec.commands, {"help", "run", "tools", "tools ls", "tools ls fields"}
        )
        self.assertEqual(
            spec.aliases,
            {"r": "run", "t": "tools", "tool": "tools", "tools list": "tools ls"},
        )
        self.assertEqual(spec.flags, {"run": {"--dry-run"}, "tools ls": {"--json"}})

    def test_alias_targets_and_nested_completions(self):
        native = {
            "commands": ["run", "tools", "r", "t", "extra"],
            "aliases": {"t": "run", "r": "run"},
        }
        answers = {"run --": ["--dry-run"], "tools ": ["ls"], "tools ls ": []}
        data = inventory(public_spec(EXPORT), native, answers.__getitem__)
        self.assertEqual(data["commands"]["missing"], ["help"])
        self.assertEqual(data["additional_names"], ["extra"])
        self.assertEqual(data["aliases"]["advertised"], 1)
        self.assertEqual(data["long_options"]["advertised"], 1)
        self.assertEqual(data["subcommands"]["missing"], ["tools ls fields"])

    def test_unrecognized_exports_fail_loudly(self):
        for text in (
            "",
            "cmd foo",
            "    cmd oops help=bad {",
            EXPORT + 'long_help #"""',
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                public_spec(text)
