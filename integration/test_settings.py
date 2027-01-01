"""Compare settings with the pinned Rust CLI inside disposable projects."""

import fcntl
import json
import os
import shutil
import stat
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path

from bench.workloads import Fixture, paired_env

ROOT = Path(__file__).resolve().parents[1]
SOURCE = """# project
[settings]
jobs = 3 # workers
[settings.task]
history = false # records
quiet = true
[env]
OTHER = "unchanged" # keep
"""


class Settings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.blood = Path(
            os.environ.get("MISEBLOOD_BIN", ROOT / "build/miseblood")
        ).resolve()
        cls.rust = Path(shutil.which(os.getenv("MISE_ORIGINAL_BIN", "mise"))).resolve()
        if cls.blood.samefile(cls.rust):
            raise ValueError("Expected separate Rust and Blood executables")

    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="mise-settings-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        fixture = Fixture(self.root, "empty")
        self.env = fixture.env
        self.project = fixture.project
        self.config = self.project / "mise.toml"
        self.user = Path(self.env["MISE_CONFIG_DIR"]) / "config.toml"

    def call(self, *args, binary=None, status=0, cwd=None, **env):
        result = subprocess.run(
            [binary or self.blood, *args],
            env=paired_env(
                {k: v for k, v in (self.env | env).items() if v is not None}
            ),
            cwd=cwd or self.project,
            stdin=subprocess.DEVNULL,
            text=True,
            capture_output=True,
            check=False,
            timeout=8,
        )
        if status is None:
            self.assertGreater(result.returncode, 0, args)
        else:
            self.assertEqual(result.returncode, status, (args, result.stderr))
        if result.returncode:
            self.assertEqual(result.stdout, "")
            self.assertNotIn("private", result.stderr)
        return result.stdout

    def compare(self, *args, **kwargs):
        expected = self.call(*args, binary=self.rust, **kwargs)
        actual = self.call(*args, **kwargs)
        if "-J" in args or "--json" in args:
            self.assertEqual(json.loads(actual), json.loads(expected), args)
        else:
            self.assertEqual(actual, expected, args)
        return actual

    def test_bundled_defaults_and_unset_optional_values(self):
        for name in (
            "pin",
            "offline",
            "prefer_offline",
            "locked",
            "lockfile_idiomatic_version_files",
            "idiomatic_version_file_enable_tools",
            "idiomatic_version_file_disable_files",
            "jobs",
            "quiet",
            "silent",
            "raw",
            "experimental",
            "verbose",
            "task.history",
            "task.history_limit",
            "task.quiet",
            "task.disable_spec_from_run_scripts",
            "task.skip_depends",
            "task.skip",
            "task.source_freshness_equal_mtime_is_fresh",
            "task.source_freshness_hash_contents",
            "task.ls_global",
            "task.show_full_cmd",
            "task.logs",
            "task.monorepo_depth",
            "task.monorepo_respect_gitignore",
        ):
            with self.subTest(name=name):
                self.compare("settings", "get", name)
        for name in ("task.output", "task.timeout", "task.timings", "nonexistent"):
            self.compare("settings", "get", name, status=1)
        self.compare("settings", "get", "--local", "jobs", status=1)
        self.compare("settings", "--local", "--json")
        self.compare("settings", "ls")
        self.assertFalse(self.config.exists())

    def test_local_and_effective_layers_have_different_precedence(self):
        self.user.write_text("[settings]\njobs=7\n[settings.task]\nhistory_limit=5\n")
        self.env["MISE_TRUSTED_CONFIG_PATHS"] += f":{self.user.parent}"
        self.config.write_text(
            SOURCE.replace(
                "quiet = true",
                """quiet = true
output = "interleave"
skip = ["z", "a", "z"]""",
            )
        )
        self.env.update(
            MISE_JOBS="4",
            MISE_TASK_HISTORY="true",
            MISE_TASK_OUTPUT="prefix",
            MISE_TASK_SKIP="lint,build,lint",
        )
        self.compare("settings")
        self.compare("settings", "list", "-l")
        self.compare("settings", "--json")
        self.compare("settings", "ls", "--local", "-J")
        for name in ("jobs", "task.history", "task.output", "task.skip"):
            self.compare("settings", name)
            self.compare("settings", "get", "-l", name)
        self.compare("-j", "11", "settings", "get", "jobs")
        self.compare("settings", "get", "task.history_limit")
        self.compare("settings", "-l", "get", "task.history_limit", status=1)
        override = self.project / "mise.local.toml"
        override.write_text("[settings.task]\nquiet=false\n")
        self.compare("settings", "get", "task.quiet")
        self.compare("settings", "get", "task.quiet", "--local")

    def test_legacy_declarations_and_ambiguous_modern_writes(self):
        self.user.write_text("[settings]\ntask_timeout='8s'\ntask_skip=['old']\n")
        self.env["MISE_TRUSTED_CONFIG_PATHS"] += f":{self.user.parent}"
        self.config.write_text("[settings.task]\ntimeout='3s'\nskip=['new']\n")
        self.compare("settings", "get", "task.timeout", MISE_TASK_TIMEOUT="1s")
        self.compare("settings", "get", "--local", "task.timeout")
        self.compare("settings", "get", "task.skip", MISE_TASK_SKIP="env,old")
        self.compare("settings", "--json")
        before = self.config.read_bytes()
        self.call("settings", "set", "--local", "task.timeout=2s", status=1)
        self.call("settings", "unset", "-l", "task.timeout", status=1)
        self.assertEqual(self.config.read_bytes(), before)

    def test_local_changes_are_typed_and_preserve_unrelated_content(self):
        actions = (
            ("set", "--local", "pin", "true"),
            ("set", "--local", "offline", "yes"),
            ("set", "--local", "prefer_offline", "false"),
            ("set", "--local", "jobs", "006"),
            ("set", "-l", "task.history=YES"),
            ("--local", "set", "task.history_limit=0"),
            ("set", "task.quiet", "n", "--local"),
            ("set", "-l", "task.source_freshness_equal_mtime_is_fresh", "yes"),
            ("set", "--local", "task.disable_spec_from_run_scripts", "true"),
            ("set", "-l", "task.skip_depends=0"),
            ("set", "-l", "task.timings", "1"),
            ("set", "-l", "task.timeout", "125ms"),
            ("set", "-l", "task.output", "interleave"),
            ("set", "--local", "quiet=false"),
            ("set", "--local", "silent", "no"),
            ("unset", "-l", "task.timings"),
            ("unset", "--local", "task.timings"),
        )
        expected = []
        for binary in (self.rust, self.blood):
            self.config.write_text(SOURCE)
            self.config.chmod(0o640)
            for i, args in enumerate(actions):
                with self.subTest(args=args, binary=binary):
                    self.assertEqual(self.call("settings", *args, binary=binary), "")
                    raw = self.config.read_text()
                    parsed = tomllib.loads(raw)
                    if binary == self.rust:
                        expected.append(parsed)
                    else:
                        self.assertEqual(parsed, expected[i])
                        self.assertIn("# workers", raw)
                        self.assertIn("# records", raw)
                        self.assertIn('OTHER = "unchanged" # keep', raw)
                        self.assertEqual(
                            stat.S_IMODE(self.config.stat().st_mode), 0o640
                        )
            self.assertFalse(self.user.exists())
        self.compare("settings", "--local", "--json")
        self.compare("settings", "get", "task.timeout")
        self.compare("settings", "get", "task.timings", status=1)

    def test_creation_no_op_and_restoring_inherited_values(self):
        self.user.write_text("[settings]\njobs=5\n")
        self.env["MISE_TRUSTED_CONFIG_PATHS"] += f":{self.user.parent}"
        self.call("settings", "set", "-l", "jobs=0")
        self.assertEqual(stat.S_IMODE(self.config.stat().st_mode), 0o600)
        self.assertEqual(self.compare("settings", "get", "jobs"), "1\n")
        self.assertEqual(self.compare("settings", "get", "-l", "jobs"), "0\n")
        before = self.config.stat()
        self.call("settings", "set", "--local", "jobs=0")
        self.call("settings", "unset", "-l", "task.history")
        after = self.config.stat()
        self.assertEqual(
            (after.st_ino, after.st_mtime_ns), (before.st_ino, before.st_mtime_ns)
        )
        self.call("settings", "unset", "--local", "jobs")
        self.assertEqual(self.compare("settings", "get", "jobs"), "5\n")
        self.assertEqual(self.user.read_text(), "[settings]\njobs=5\n")

    def test_local_version_reader_roundtrip(self):
        self.config.write_text("# preserved\n")
        key = "idiomatic_version_file_enable_tools"
        skip = "idiomatic_version_file_disable_files"
        self.call("settings", "set", "-l", key, "python,node,python")
        self.call("settings", "set", "-l", skip, "node:package.json")
        self.assertEqual(self.compare("settings", "get", key), '["node", "python"]\n')
        self.assertEqual(
            self.compare("settings", "get", skip), '["node:package.json"]\n'
        )
        self.compare("settings", "ls", "--local", "--json")
        slot = Path(self.env["MISE_DATA_DIR"]) / "installs/node/26.15.0/bin"
        slot.mkdir(parents=True)
        (slot / "node").write_text("#!/bin/sh\nexit 0\n")
        (slot / "node").chmod(0o755)
        version = self.project / ".nvmrc"
        version.write_text("v26\n")
        self.assertEqual(self.compare("current", "node"), "26.15.0\n")
        self.call("settings", "unset", "--local", key)
        self.assertEqual(self.compare("settings", "get", key), "[]\n")
        self.assertIn("# preserved", self.config.read_text())
        self.assertEqual(version.read_text(), "v26\n")

    def test_edited_setting_affects_real_native_tasks(self):
        self.config.write_text(
            '[tasks]\nfirst="echo first"\n[tasks.last]\n'
            'depends=["first"]\nrun="echo last"\n'
        )
        self.call("settings", "set", "--local", "task.skip_depends=true")
        self.assertEqual(self.compare("run", "-q", "last"), "last\n")
        self.call("settings", "unset", "--local", "task.skip_depends")
        self.assertEqual(self.compare("run", "-q", "last"), "first\nlast\n")

    def test_calendar_timeouts_round_trip_as_settings(self):
        self.config.write_text(SOURCE)
        for binary in (self.rust, self.blood):
            self.call("settings", "set", "-l", "task.timeout=1month", binary=binary)
            doc = tomllib.loads(self.config.read_text())
            self.assertEqual(doc["settings"]["task"]["timeout"], "1month")
            self.config.write_text(SOURCE)

    def test_unsupported_edits_and_invalid_inputs_do_not_write(self):
        self.config.write_text(SOURCE)
        for name in (
            "sandbox.deny_net",
            "locked",
            "trusted_config_paths",
            "ignored_config_paths",
            "disable_backends",
            "task.logs",
            "task.skip",
            "task.source_freshness_hash_contents",
            "experimental",
            "task_output",
            "yes",
            "global_config_file",
            "task.history.extra",
        ):
            self.call("settings", "set", "--local", name, "private", status=None)
            self.call("settings", "unset", "--local", name, status=None)
        for args in (
            ("set", "jobs=1"),
            ("unset", "jobs"),
            ("set", "-l", "jobs=1", "--override"),
            ("set", "-l", "--global", "jobs=1"),
            ("set", "-l", "jobs=1", "--local"),
            ("set", "-l", "jobs=-1"),
            ("set", "-l", "jobs=999999999999999999999"),
            ("set", "-l", "task.history=on"),
            ("set", "-l", "task.timeout=0s"),
            ("set", "-l", "task.timeout=1monthish"),
            ("set", "-l", "task.output=prefix"),
            ("set", "-l", "task.history=true\n[env]\nINJECT='private'"),
            ("set", "-l", "task.timeout", '7s"\n[env]\nINJECT="private'),
            ("unset", "-l", "jobs", "task.history"),
        ):
            self.call("settings", *args, status=None)
        self.assertEqual(self.config.read_text(), SOURCE)
        self.assertFalse(self.user.exists())

    def test_writes_require_explicit_trust_and_one_local_target(self):
        args = ("settings", "set", "-l", "jobs=2")
        self.config.write_text(SOURCE)
        self.call("settings", "get", "jobs", status=1, MISE_TRUSTED_CONFIG_PATHS="")
        for options in (
            {"MISE_TRUSTED_CONFIG_PATHS": ""},
            {"MISE_TRUSTED_CONFIG_PATHS": str(self.root / "proj")},
            {"MISE_NO_CONFIG": "true"},
            {"MISE_ENV": "qa"},
            {"MISE_GLOBAL_CONFIG_FILE": str(self.config)},
            {"MISE_OVERRIDE_CONFIG_FILENAMES": "mise.toml"},
            {"MISE_OVERRIDE_TOOL_VERSIONS_FILENAMES": "mise.toml"},
            {"MISE_DEFAULT_TOOL_VERSIONS_FILENAME": "mise.toml"},
            {"MISE_CEILING_PATHS": str(self.project)},
            {
                "MISE_SYSTEM_CONFIG_DIR": None,
                "MISE_SYSTEM_DIR": str(self.project),
            },
        ):
            self.call(*args, status=1, **options)
        self.call("--no-config", *args, status=1)
        child = self.project / "child"
        child.mkdir()
        self.compare("settings", "get", "--local", "jobs", cwd=child)
        self.call(*args, cwd=child, status=1)
        self.assertFalse((child / "mise.toml").exists())
        other = self.project / "mise.local.toml"
        other.write_text("[settings]\njobs=9\n")
        self.call(*args, status=1)
        self.assertEqual(self.config.read_text(), SOURCE)
        self.assertEqual(other.read_text(), "[settings]\njobs=9\n")

    def test_system_directory_alias_cannot_become_a_new_local_file(self):
        self.call(
            "settings",
            "set",
            "--local",
            "jobs=4",
            MISE_SYSTEM_CONFIG_DIR=None,
            MISE_SYSTEM_DIR=str(self.project),
            status=1,
        )
        self.assertFalse(self.config.exists())

    def test_refuse_linked_read_only_and_locked_files(self):
        args = ("settings", "set", "-l", "jobs=2")
        other = self.root / "outside.toml"
        self.config.symlink_to(other)
        self.call(*args, status=1)
        self.assertTrue(self.config.is_symlink())
        self.assertFalse(other.exists())
        other.write_text(SOURCE)
        self.call(*args, status=1)
        self.assertTrue(self.config.is_symlink())
        self.config.unlink()
        self.config.hardlink_to(other)
        self.call(*args, status=1)
        self.assertTrue(self.config.samefile(other))
        self.assertEqual(other.read_text(), SOURCE)
        self.config.unlink()
        self.config.write_text(SOURCE)
        self.config.chmod(0o444)
        self.call(*args, status=1)
        self.config.chmod(0o640)
        fd = os.open(self.project, os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            self.call(*args, status=1)
        finally:
            os.close(fd)
        self.assertEqual(self.config.read_text(), SOURCE)

    def test_conflicts_and_malformed_settings_are_never_rewritten(self):
        for source in (
            "[settings]\njobs='private'\n",
            "[settings]\ntask='private'\n",
            "[settings]\ntask_timeout='7s'\n",
            '[settings]\n"task.timeout"="7s"\n',
            "settings.task.timeout = ['private']\n",
            "[settings]\njobs = 1\njobs = 2\n",
            "[settings.sandbox]\ndeny_env = true\n",
        ):
            self.config.write_text(source)
            self.call("settings", "set", "-l", "task.timeout=2s", status=1)
            self.assertEqual(self.config.read_text(), source)

    def test_full_catalog_prefixes_and_completion(self):
        for args in (
            ("ls", "-a", "-J"),
            ("--all", "--json-extended"),
            ("ls", "python", "--all", "-T"),
            ("ls", "task", "-a"),
            ("ls", "--complete"),
            ("ls", "unknown", "--json"),
            ("get", "python"),
            ("get", "task"),
            ("get", "pypi.registry_url"),
            ("get", "pipx.registry_url"),
            ("get", "node.corepack"),
            ("get", "env_shell_expand"),
            ("get", "http_timeout"),
        ):
            with self.subTest(args=args):
                self.compare("settings", *args)
        self.assertFalse(self.config.exists())
        self.assertFalse(self.user.exists())

    def test_nondefault_catalog_values_and_sources(self):
        self.user.write_text(
            "[settings]\njobs=7\nidiomatic_version_file_enable_tools=['go','node']\n"
            "minimum_release_age_excludes=['node','go']\n[settings.task]\nquiet=true\n"
        )
        self.env["MISE_TRUSTED_CONFIG_PATHS"] += f":{self.user.parent}"
        self.config.write_text(
            "[settings]\nenv_file=['.env.dev', '.env.local']\n"
            "experimental=true\njobs=4\ndisable_hints=['z','a','z']\n"
            "minimum_release_age_excludes=['go','python']\n"
            "idiomatic_version_file_enable_tools=['python','node']\n"
            "[settings.task]\nhistory=false\n[settings.python]\nvenv_stdlib=true\n"
        )
        self.env.update(MISE_JOBS="12", MISE_TASK_HISTORY="true")
        for args in (
            ("ls", "-a", "--json-extended"),
            ("ls", "task", "--json-extended"),
            ("ls", "--all", "-T"),
            ("-l", "--json-extended"),
            ("ls", "--toml"),
            ("ls", "task", "--all"),
            ("ls", "jobs", "--all"),
            ("ls", "env_file"),
            ("get", "env_file"),
            ("get", "task"),
            ("get", "--local", "task"),
            ("get", "minimum_release_age_excludes"),
            ("get", "idiomatic_version_file_enable_tools"),
        ):
            with self.subTest(args=args):
                self.compare("settings", *args)

    def test_settings_schema_does_not_expose_secrets_or_supply_write_access(self):
        self.config.write_text("[settings.task.cache]\nremote_token = 'private-file'\n")
        self.env.update(
            MISE_SOPS_AGE_KEY="private-value", MISE_UNKNOWN="private-unknown"
        )
        for args in (("-a", "-J"), ("--json-extended",), ("ls", "-l", "-T")):
            text = self.call("settings", *args)
            self.assertNotIn("private-", text)
        for key in ("task.cache.remote_token", "sops.age_key", "unknown"):
            self.call("settings", "get", key, status=1)
        before = self.config.read_bytes()
        self.call("settings", "set", "-l", "sops.age_key=private", status=1)
        self.call("settings", "ls", "--json", "--toml", status=None)
        self.assertEqual(self.config.read_bytes(), before)

    def test_local_add_and_assignment_forms(self):
        actions = (
            ("-l", "jobs=4"),
            ("--local", "task.history", "false"),
            ("create", "-l", "color", "no"),
            ("add", "--local", "disable_hints", "b,a,b"),
            ("--local", "add", "disable_hints=b,c"),
            ("add", "-l", "idiomatic_version_file_enable_tools=ruby,go"),
            ("add", "-l", "idiomatic_version_file_enable_tools=go,python"),
            ("add", "-l", "env_file=.env.dev:.env.local"),
            ("add", "-l", "env_file", ".env.local"),
            ("set", "-l", "env_shell_expand=false"),
            ("rm", "-l", "jobs"),
        )
        expected = []
        for binary in (self.rust, self.blood):
            self.config.write_text(SOURCE)
            for i, args in enumerate(actions):
                with self.subTest(args=args, binary=binary):
                    self.call("settings", *args, binary=binary)
                    parsed = tomllib.loads(self.config.read_text())
                    if binary == self.rust:
                        expected.append(parsed)
                    else:
                        self.assertEqual(parsed, expected[i])
        self.compare("settings", "get", "disable_hints")
        self.compare("settings", "--local", "-J")
        before = self.config.read_bytes()
        for args in (
            ("-l", "jobs", "--override", "1"),
            ("add", "-l", "trusted_config_paths=/untrusted"),
            ("add", "-l", "env_file=a\n[env]\nBAD=1"),
            ("--local", "task.history", "bad"),
        ):
            self.call("settings", *args, status=None)
        self.assertEqual(self.config.read_bytes(), before)
