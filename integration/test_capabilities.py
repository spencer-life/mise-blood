"""Contract tests for the self-describing CLI and its inspection examples."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from bench.workloads import Fixture, paired_env

ROOT = Path(__file__).resolve().parents[1]
BINARY = Path(os.getenv("MISEBLOOD_BIN", ROOT / "build/miseblood")).resolve()


class Capabilities(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="miseblood-capabilities-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        fixture = Fixture(self.root, "empty")
        self.env, self.project = paired_env(fixture.env), fixture.project
        # Even a recovery preview validates that it is targeting a native
        # store. Keep all three roots distinct from the Rust fixture.
        for key in ("DATA", "CACHE", "STATE"):
            self.env[f"MISEBLOOD_{key}_DIR"] = str(self.root / f"native-{key.lower()}")
        self.config = self.project / "mise.toml"
        self.config.write_text(
            '[env]\nITEM = "local"\n\n[tasks]\nwork = "touch marker"\n'
        )

    def snapshot(self):
        return {p: p.lstat().st_mtime_ns for p in self.root.rglob("*")}

    def call(self, *args, code=0):
        before = self.snapshot()
        result = subprocess.run(
            [BINARY, *args],
            cwd=self.project,
            env=self.env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
        self.assertEqual(self.snapshot(), before, args)
        self.assertEqual(result.returncode, code, (args, result.stderr))
        return result

    def test_independent_of_project_trust_and_user_values(self):
        before = self.call("capabilities", "--json")
        self.assertFalse(before.stderr)
        self.env.update(MISEBLOOD_TRUSTED_CONFIG_PATHS="", ITEM="private-content")
        for text in ("[broken", '[tasks]\ncapabilities = "touch marker"\n'):
            self.config.write_text(text)
            for flags in ((), ("--no-config",)):
                after = self.call(*flags, "capabilities", "--json")
                self.assertEqual(after.stdout, before.stdout)
                self.assertFalse(after.stderr)
        for private in (str(self.root), "private-content", "marker"):
            self.assertNotIn(private, before.stdout)
        self.assertIn("inspect", self.call("capabilities").stdout)
        self.assertIn("capabilities", self.call("help", "capabilities").stdout)
        bad = self.call("capabilities", "--json", "private-content", code=1)
        self.assertFalse(bad.stdout)
        self.assertNotIn("private-content", bad.stderr)

    def test_command_and_alias_discovery_is_filtered_and_read_only(self):
        full = json.loads(self.call("capabilities", "--json").stdout)
        self.assertEqual(full["aliases"]["r"], "run")
        self.assertNotIn("untrust", full["aliases"])
        self.config.write_text("[broken")
        for alias, command in full["aliases"].items():
            with self.subTest(alias=alias):
                selected = self.call("capabilities", "--json", alias)
                self.assertEqual(
                    selected.stdout, self.call("capabilities", command, "--json").stdout
                )
                info = json.loads(selected.stdout)
                self.assertIn(command, info["commands"])
                self.assertIn(alias, info["commands"])
                self.assertEqual(
                    set(info["commands"]), set(info["aliases"]) | {command}
                )
                self.assertTrue(info["examples"])
                self.assertEqual(
                    info["examples"],
                    [row for row in full["examples"] if row["argv"][0] == command],
                )
        for args in (("foo",), ("--json", "--json"), ("run", "tasks"), ("run", "-n")):
            self.assertEqual(self.call("capabilities", *args, code=1).stdout, "")

    def test_version_alias_and_json_work_without_a_project(self):
        self.config.write_text("[broken")
        text = self.call("--version").stdout.strip()
        self.assertEqual(self.call("version").stdout.strip(), text)
        for name in ("v", "version"):
            for flag in ("-J", "--json"):
                info = json.loads(self.call(name, flag).stdout)
                self.assertEqual(info["version"], text)
                self.assertEqual(info["compatibility_target"], "2026.12.19")
                self.assertEqual((info["os"], info["arch"]), ("linux", "x64"))
                self.assertIsNone(info["latest"])
                self.assertIsNone(info["build_time"])
            self.assertIn("--json", self.call(name, "--help").stdout)
            self.assertFalse(self.call(name, "bad", code=2).stdout)

    def test_shortcuts_resolve_before_implicit_task_dispatch(self):
        with self.config.open("a") as target:
            target.write('t = "touch t"\nev = "touch ev"\nv = "touch v"\n')
        for alias, name, args in (
            ("t", "tasks", ["--json"]),
            ("ev", "set", ["ITEM"]),
            ("env-vars", "set", ["ITEM"]),
            ("v", "version", []),
        ):
            with self.subTest(alias=alias):
                self.assertEqual(
                    self.call(alias, *args).stdout, self.call(name, *args).stdout
                )

    def test_versioned_examples_and_possible_effects(self):
        info = json.loads(self.call("capabilities", "--json").stdout)
        self.assertEqual(info["schema_version"], 1)
        self.assertEqual(info["name"], "miseblood")
        self.assertTrue(
            self.call("--version").stdout.startswith(f"miseblood {info['version']} ")
        )
        self.assertEqual(info["platform"], "linux-x86_64")
        self.assertEqual(info["shells"], ["bash", "fish", "zsh"])
        self.assertEqual(info["commands"], sorted(set(info["commands"])))
        effects = {}
        for row in info["examples"]:
            argv = row["argv"]
            self.assertIsInstance(argv, list)
            self.assertIn(argv[0], info["commands"])
            self.assertTrue(all(arg and arg.strip() == arg for arg in argv))
            self.assertEqual(row["json"], "--json" in argv)
            key = " ".join(argv)
            self.assertNotIn(key, effects)
            effects[key] = row["effects"]
        for form in (
            "capabilities --json",
            "dirs --json",
            "status --json",
            "trust --show --json",
            "run --dry-run --json TASK",
            "install --locked --dry-run",
            "reshim --dry-run",
            "use --global --dry-run --pin TOOL@VERSION",
            "uninstall --dry-run TOOL@X.Y.Z",
            "use --dry-run --pin TOOL@VERSION",
        ):
            self.assertEqual(effects[form], [])
        self.assertEqual(effects["run TASK"], ["execute", "write_state"])
        self.assertEqual(effects["trust DIR"], ["write_trust"])
        self.assertEqual(effects["activate bash"], ["shell_code"])
        self.assertEqual(
            effects["completion bash --install"], ["write_user_completions"]
        )
        self.assertEqual(effects["reshim"], ["write_store"])
        self.assertEqual(effects["uninstall TOOL@X.Y.Z"], ["write_store"])
        for form in (
            "use --global --pin TOOL@VERSION",
            "unuse --global --no-prune TOOL",
        ):
            self.assertEqual(effects[form], ["write_user_config"])
        self.assertEqual(effects["install --locked"], ["network", "write_store"])
        self.assertEqual(
            effects["use --pin TOOL@VERSION"],
            ["network", "write_store", "write_project"],
        )
        self.assertEqual(effects["upgrade --dry-run"], ["network"])
        self.assertEqual(effects["upgrade --dry-run --json"], ["network"])
        self.assertIn("write_project", effects["upgrade --bump TOOL"])
        self.assertIn("write_user_config", effects["upgrade --global --bump TOOL"])
        self.assertEqual(effects["prune --dry-run --json"], [])
        self.assertEqual(effects["prune --configs"], ["write_trust"])
        self.assertEqual(effects["prune --scheduled"], ["write_store", "write_state"])

    def test_every_json_inspection_example_produces_json_without_writes(self):
        info = json.loads(self.call("capabilities", "--json").stdout)
        values = {"TASK": "work", "TOOL": "node", "COMMAND": "run"}
        for row in info["examples"]:
            if not row["json"] or row["effects"]:
                continue
            with self.subTest(argv=row["argv"]):
                args = [values.get(arg, arg) for arg in row["argv"]]
                result = self.call(*args)
                self.assertFalse(result.stderr)
                self.assertIsInstance(json.loads(result.stdout), (dict, list))
