"""Offline comparisons and filesystem safeguards for local configuration edits."""

import json
import os
import shutil
import stat
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path

from bench.workloads import paired_env

ROOT = Path(__file__).resolve().parents[1]
SOURCE = """# project
[tools]
node = "20"
"aqua:x/y" = "1.2"
[env]
A = "old" # keep
KEEP = "123"
[tasks."build.sh"]
run = ["echo hello", "echo world"]
"""


class EditorCompatibility(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rust = shutil.which(os.getenv("MISE_ORIGINAL_BIN", "mise"))
        if not rust:
            raise FileNotFoundError("Set MISE_ORIGINAL_BIN to the Rust mise executable")
        cls.rust = Path(rust).resolve()
        cls.blood = Path(os.getenv("MISEBLOOD_BIN", ROOT / "build/miseblood")).resolve()
        if cls.rust.samefile(cls.blood):
            raise ValueError("The Rust and Blood binaries must be different")

    def setUp(self):
        sandbox = tempfile.TemporaryDirectory(prefix="mise-editor-")
        self.addCleanup(sandbox.cleanup)
        self.root = Path(sandbox.name).resolve()
        self.project = self.root / "project"
        self.project.mkdir()
        self.config = self.project / "mise.toml"
        self.env = {
            "PATH": "/usr/bin:/bin",
            "NO_COLOR": "1",
            "LANG": "C.UTF-8",
            "SHELL": "/bin/sh",
            "MISE_TRUSTED_CONFIG_PATHS": str(self.project),
            "MISE_CEILING_PATHS": str(self.root),
            "MISE_OFFLINE": "1",
            "MISE_AUTO_INSTALL": "0",
        }
        for key in (
            "HOME",
            "TMPDIR",
            "MISE_CONFIG_DIR",
            "MISE_STATE_DIR",
            "MISE_DATA_DIR",
            "MISE_CACHE_DIR",
            "MISE_SHIMS_DIR",
            "MISE_SYSTEM_CONFIG_DIR",
            "MISE_SYSTEM_DATA_DIR",
            "MISE_SYSTEM_PLUGINS_DIRS",
        ):
            (self.root / key).mkdir()
            self.env[key] = str(self.root / key)

    def invoke(self, binary, *args, status=0, stdin="", cwd=None):
        proc = subprocess.run(
            [binary, *args],
            cwd=cwd or self.project,
            env=paired_env(self.env),
            input=stdin,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(proc.returncode, status, (binary, args, proc.stderr))
        if status:
            self.assertTrue(proc.stderr.strip(), (binary, args))
        return proc

    def compare(self, *args, source=SOURCE, status=0, stdin=""):
        outcomes = []
        for binary in (self.rust, self.blood):
            # Every command starts from identical bytes, including after a mutation.
            self.config.write_text(source)
            result = self.invoke(binary, *args, status=status, stdin=stdin)
            stdout = result.stdout
            if args[0] == "use" and stdout:
                # Require each CLI to name itself, then compare all remaining text.
                prefix = "mise " if binary == self.rust else "miseblood "
                self.assertTrue(stdout.startswith(prefix), stdout)
                stdout = stdout.removeprefix(prefix)
            outcomes.append((stdout, self.config.read_bytes()))
        self.assertEqual(*outcomes, msg=str(args))
        return outcomes[1][0]

    def install_fixture(self, name="node", version="26.15.0"):
        slot = self.root / "MISE_DATA_DIR/installs" / name / version
        binary = slot / "bin" / name
        binary.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2("/usr/bin/true", binary)
        return binary

    def test_exact_use_and_no_prune_removal_match_rust(self):
        # The Rust reference may rebuild shims in the disposable fixture.
        # Prove its exact targets exist first, so no installation is needed.
        for name, version in (("node", "26.15.0"), ("python", "3.13.7")):
            binary = self.install_fixture(name, version)
            before = self.invoke(self.rust, "where", f"{name}@{version}")
            self.assertEqual(before.stdout.strip(), str(binary.parents[1]))
        source = '[tools]\nnode = "24" # keep\n'
        for args in (
            ("use", "--pin", "node@26.15.0"),
            ("use", "node@26.15.0"),
            ("use", "-q", "node@26.15.0"),
            ("use", "python@3.13.7", "node@26.15.0"),
            ("unuse", "--no-prune", "node"),
            ("unuse", "--no-prune", "node@24"),
            ("unuse", "--no-prune", "node@26.15.0"),
        ):
            with self.subTest(args=args):
                self.compare(*args, source=source)

    def test_use_prefix_latest_installed_and_pin_match_rust(self):
        for version in ("24.12.0", "26.9.0", "26.15.0", "26.15.1"):
            self.install_fixture("node", version)
        self.install_fixture("go", "1.25.7")
        source = '[tools]\nnode = "24" # keep\n[env]\nKEEP = "yes"\n'
        for args in (
            ("node",),
            ("--pin", "node"),
            ("node@26",),
            ("--pin", "node@26"),
            ("node@26.15",),
            ("node@prefix:26",),
            ("--pin", "node@prefix:26"),
            ("--pin", "--fuzzy", "node@26"),
            ("--fuzzy", "--pin", "node@26.15"),
            ("--pin", "node@26.15.0"),
            ("-q", "node@26"),
            ("--dry-run", "node@26"),
            ("-n", "node@77"),
        ):
            with self.subTest(args=args):
                self.compare("use", *args, source=source)
        self.compare("use", "--dry-run-code", "node@24", source=source, status=1)
        self.compare("use", "--pin", "go@1.25", source='[tools]\ngo = "1"\n')
        self.env["MISE_PIN"] = "1"
        self.compare("use", "node@26", source=source)
        self.compare("use", "--fuzzy", "node@26", source=source)
        self.env.pop("MISE_PIN")
        self.compare("use", "node@26", source=source + "[settings]\npin = true\n")

    def test_multi_tool_selection_then_current_and_where(self):
        installed = {
            "node": self.install_fixture(),
            "go": self.install_fixture("go", "1.25.7"),
            "python": self.install_fixture("python", "3.13.7"),
        }
        self.config.write_text('[env]\nKEEP = "yes"\n')
        for flags, selectors in (
            ([], {"node": "latest", "go": "1.25", "python": "3"}),
            (["--pin"], {"node": "26.15.0", "go": "1.25.7", "python": "3.13.7"}),
        ):
            result = self.invoke(
                self.blood, "use", *flags, "node", "go@1.25", "python@3"
            )
            self.assertIn("node@26.15.0, go@1.25.7, python@3.13.7", result.stdout)
            self.assertEqual(
                tomllib.loads(self.config.read_text()),
                {"tools": selectors, "env": {"KEEP": "yes"}},
            )
            for name, exe in installed.items():
                slot = exe.parents[1]
                self.assertEqual(
                    self.invoke(self.blood, "current", name).stdout.strip(), slot.name
                )
                self.assertEqual(
                    self.invoke(self.blood, "where", name).stdout.strip(), str(slot)
                )
        for key in ("MISE_SHIMS_DIR", "MISE_CACHE_DIR", "MISE_STATE_DIR"):
            self.assertEqual(list((self.root / key).iterdir()), [])

    def test_missing_selectors_never_write_in_dry_run_or_offline_mode(self):
        for args in (("node",), ("--pin", "node@26"), ("go@1.25", "node@26.15.0")):
            result = self.invoke(self.blood, "use", "-n", *args)
            self.assertTrue(result.stderr.startswith("miseblood "))
            self.assertIn("would install", result.stderr)
            self.assertTrue(result.stdout.startswith("miseblood would update "))
            self.invoke(self.blood, "use", "--dry-run-code", *args, status=1)
            result = self.invoke(self.blood, "use", *args, status=1)
            self.assertIn("offline", result.stderr)
            self.assertFalse(self.config.exists())
        self.env.pop("MISE_OFFLINE")
        for args in (("--offline", "use", "node@26"), ("use", "node@26", "--offline")):
            self.assertIn("offline", self.invoke(self.blood, *args, status=1).stderr)
        for key in ("offline", "prefer_offline"):
            source = f"[settings]\n{key} = true\n"
            self.config.write_text(source)
            self.assertIn(
                "offline", self.invoke(self.blood, "use", "node", status=1).stderr
            )
            self.assertEqual(self.config.read_text(), source)
        for key in (
            "MISE_SHIMS_DIR",
            "MISE_CACHE_DIR",
            "MISE_STATE_DIR",
            "MISE_DATA_DIR",
        ):
            self.assertEqual(list((self.root / key).iterdir()), [])

    def test_prefix_selection_refuses_partial_batches_and_untrusted_targets(self):
        source = '[tools]\nnode = "24"\n'
        self.config.write_text(source)
        self.install_fixture()
        for args in (
            ("go@1", "node@26", "python@3"),
            ("node@26", "go@1.2.3"),
        ):
            self.invoke(self.blood, "use", *args, status=1)
        for args in (
            ("node@26", "go@1.x"),
            ("--pin", "node@26", "node@24"),
            ("node@26", "--global"),
            ("node@26", "--path", "elsewhere.toml"),
            ("node@26", "--postinstall", "private-value"),
            ("node@latest",),
        ):
            proc = self.invoke(self.blood, "use", *args, status=2)
            self.assertNotIn("private-value", proc.stderr)
        args = ("use", "node@26")
        self.env["MISE_NODE_VERSION"] = "24.0.0"
        self.invoke(self.blood, "use", "-n", "node@26")
        self.env.pop("MISE_NODE_VERSION")
        for key in ("MISEBLOOD_TOOL_NODE", "MISE_DISABLE_TOOLS", "MISE_INSTALLS_DIR"):
            self.env[key] = "node"
            self.invoke(self.blood, *args, status=2)
            self.env.pop(key)
        lock = self.project / "mise.lock"
        lock.symlink_to("missing")
        self.invoke(self.blood, *args, status=2)
        lock.unlink()
        self.env.pop("MISE_TRUSTED_CONFIG_PATHS")
        self.invoke(self.blood, *args, status=1)
        self.assertEqual(self.config.read_text(), source)
        self.assertEqual(list(self.project.iterdir()), [self.config])

    def test_selection_never_touches_installs_state_cache_or_shims(self):
        binary = self.install_fixture()
        binary.rename(binary.with_name("runtime"))
        binary.symlink_to("runtime")
        initial = binary.stat()
        self.invoke(self.blood, "use", "--pin", "node@26.15.0")
        self.assertEqual(self.config.read_text(), '[tools]\nnode = "26.15.0"\n')
        self.invoke(self.blood, "unuse", "--no-prune", "node@26.15.0")
        self.assertEqual(self.config.read_text(), "")
        self.assertEqual(binary.stat().st_ino, initial.st_ino)
        self.assertEqual(binary.stat().st_mtime_ns, initial.st_mtime_ns)
        self.assertEqual(list(binary.parents[2].iterdir()), [binary.parents[1]])
        self.assertTrue(binary.is_symlink())
        for name in ("MISE_SHIMS_DIR", "MISE_CACHE_DIR", "MISE_STATE_DIR"):
            self.assertEqual(list((self.root / name).iterdir()), [])

    def test_use_refuses_missing_wrong_or_incomplete_installations(self):
        source = '[tools]\nnode = "24"\n'
        self.config.write_text(source)
        args = ("use", "--pin", "python@3.13.7", "node@26.15.0")
        self.install_fixture("python", "3.13.7")
        self.install_fixture("node", "26.15.01")
        self.invoke(self.blood, *args, status=1)
        binary = self.install_fixture()
        binary.chmod(0o600)
        self.invoke(self.blood, *args, status=1)
        binary.chmod(0o755)
        for location in (
            "MISE_STATE_DIR/incomplete-installs/node/26.15.0/incomplete",
            "MISE_STATE_DIR/incomplete-installs/node/26.15.0/postinstall-token",
            "MISE_CACHE_DIR/node/26.15.0/incomplete",
        ):
            marker = self.root / location
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.touch()
            self.invoke(self.blood, *args, status=1)
            marker.unlink()
        (binary.parents[2] / ".mise.backend.toml").write_text(
            'short = "node"\nfull = "asdf:node"\n'
        )
        self.invoke(self.blood, *args, status=1)
        self.assertEqual(self.config.read_text(), source)

    def test_selection_refuses_hooks_lockfiles_extra_layers_and_pruning(self):
        self.install_fixture()
        source = '[tools]\nnode = "24"\n'
        self.config.write_text(source)
        args = ("use", "node@26.15.0")
        self.invoke(self.blood, "unuse", "node", status=2)
        self.invoke(self.blood, "use", "--pin", "node@26.x", status=2)
        self.invoke(self.blood, "use", "--global", "node@26.15.0", status=2)
        self.invoke(self.blood, *args, "--postinstall", "exit 9", status=2)
        lock = self.project / "mise.lock"
        lock.write_text("lockfile_version = 3\n")
        self.invoke(self.blood, *args, status=2)
        self.invoke(self.blood, "unuse", "--no-prune", "node", status=2)
        self.assertEqual(lock.read_text(), "lockfile_version = 3\n")
        lock.unlink()
        other = self.project / "mise.local.toml"
        other.write_text('[hooks]\npostinstall = "touch unexpected"\n')
        self.invoke(self.blood, *args, status=1)
        self.assertEqual(self.config.read_text(), source)
        self.config.write_text(source + other.read_text())
        other.unlink()
        self.invoke(self.blood, *args, status=2)
        self.assertFalse((self.project / "unexpected").exists())
        self.assertTrue(self.config.read_text().startswith(source))

    def test_read_local_keys(self):
        for key, expected in (
            ("tools.node", "20\n"),
            ("tools.aqua:x/y", "1.2\n"),
            ("tasks.build.sh.run", '["echo hello", "echo world"]\n'),
            ('tasks."build.sh".run', '["echo hello", "echo world"]\n'),
            ("env", 'A = "old"\nKEEP = "123"\n\n'),
        ):
            with self.subTest(key=key):
                self.assertEqual(self.compare("config", "get", key), expected)
        self.compare("config", "get", "env.MISSING", status=1)
        self.compare("config", "get", "env.A", "--json", status=2)
        self.assertEqual(self.config.read_text(), SOURCE)

    def test_local_edits_match_rust_without_installation(self):
        for args in (
            ("set", "A=one=two", "MORE=true", "EMPTY="),
            ("unset", "A", "KEEP"),
            ("config", "set", "tools.node", "22"),
            ("config", "set", "tools.aqua:x/y=2.0"),
            ("config", "unset", "tools.node"),
        ):
            with self.subTest(args=args):
                self.assertEqual(self.compare(*args), "")
        self.compare("config", "unset", "tools.MISSING", status=1)
        self.assertFalse((self.root / "MISE_DATA_DIR/installs").exists())

    def test_check_format_and_stdin(self):
        source = '[tools]\nnode="22"\n'
        formatted = '[tools]\nnode = "22"\n'
        self.compare("fmt", "--check", source=source, status=1)
        self.assertEqual(self.config.read_text(), source)
        self.compare("fmt", source=source)
        self.assertEqual(self.config.read_text(), formatted)
        self.compare("fmt", "-c", source=formatted)
        self.assertEqual(self.compare("fmt", "--stdin", stdin=source), formatted)
        self.assertEqual(self.config.read_text(), SOURCE)

    def test_private_creation_and_literal_strings(self):
        value = 'one=two\n[tools]\nnode="99"\\'
        self.invoke(self.blood, "set", f"VALUE={value}", "FLAG=true")
        self.assertEqual(stat.S_IMODE(self.config.stat().st_mode), 0o600)
        self.assertEqual(
            tomllib.loads(self.config.read_text()),
            {"env": {"VALUE": value, "FLAG": "true"}},
        )
        self.assertEqual(list(self.project.iterdir()), [self.config])

    def test_atomic_update_preserves_mode_and_unrelated_files(self):
        self.config.write_text(SOURCE)
        self.config.chmod(0o640)
        originals = {}
        for path in (
            self.root / "mise.toml",
            self.root / "HOME/mise.toml",
            self.root / "MISE_CONFIG_DIR/config.toml",
            self.root / "MISE_SYSTEM_CONFIG_DIR/config.toml",
            self.project / "notes.toml",
        ):
            path.write_text('[env]\nA = "unrelated"\n')
            originals[path] = (path.read_bytes(), path.stat().st_ino)
        with self.config.open() as previous:
            self.invoke(self.blood, "set", "A=updated")
            self.assertEqual(previous.read(), SOURCE)
        self.assertEqual(stat.S_IMODE(self.config.stat().st_mode), 0o640)
        self.assertEqual(self.config.read_text(), SOURCE.replace('"old"', '"updated"'))
        for path, original in originals.items():
            self.assertEqual((path.read_bytes(), path.stat().st_ino), original, path)
        self.assertEqual(
            set(self.project.iterdir()), {self.config, self.project / "notes.toml"}
        )

    def test_ambiguous_or_overridden_write_targets_are_refused(self):
        for alt in ("mise.local.toml", ".mise.toml", ".mise/config.toml"):
            path = self.project / alt
            path.parent.mkdir(exist_ok=True)
            path.write_text(SOURCE)
            self.invoke(self.blood, "set", "A=wrong", status=1)
            self.assertFalse(self.config.exists())
            self.config.write_text(SOURCE)
            self.invoke(self.blood, "config", "unset", "env.A", status=1)
            self.assertEqual(self.config.read_text(), SOURCE)
            self.assertEqual(path.read_text(), SOURCE)
            self.config.unlink()
            path.unlink()
        self.env["MISE_DEFAULT_CONFIG_FILENAME"] = "preferred.toml"
        self.invoke(self.blood, "set", "A=wrong", status=1)
        self.assertFalse(self.config.exists())
        self.assertFalse((self.project / "preferred.toml").exists())

    def test_writes_require_trust_with_a_directory_boundary(self):
        self.config.write_text(SOURCE)
        for trusted in ("", str(self.root / "proj")):
            with self.subTest(trusted=trusted):
                self.env["MISE_TRUSTED_CONFIG_PATHS"] = trusted
                result = self.invoke(self.blood, "set", "A=hidden", status=1)
                self.assertNotIn("hidden", result.stderr)
                self.assertEqual(self.config.read_text(), SOURCE)

    def test_trust_never_authorizes_global_or_explicit_file_edits(self):
        self.env["MISE_TRUSTED_CONFIG_PATHS"] = str(self.root)
        for key in ("HOME", "MISE_CONFIG_DIR", "MISE_SYSTEM_CONFIG_DIR"):
            with self.subTest(key=key):
                cwd = Path(self.env[key])
                self.invoke(self.blood, "set", "A=changed", cwd=cwd, status=1)
                self.assertFalse((cwd / "mise.toml").exists())
        self.config.write_text(SOURCE)
        other = self.root / "other.toml"
        other.write_text(SOURCE)
        self.invoke(
            self.blood, "config", "set", "--file", str(other), "env.A", "new", status=2
        )
        self.env["MISE_GLOBAL_CONFIG_FILE"] = str(self.config)
        self.invoke(self.blood, "unset", "A", status=1)
        self.assertEqual(self.config.read_text(), SOURCE)
        self.assertEqual(other.read_text(), SOURCE)

    def test_links_and_protected_files_remain_untouched(self):
        outside = self.root / "outside.toml"
        self.config.symlink_to(outside)
        self.invoke(self.blood, "set", "A=changed", status=1)
        self.assertTrue(self.config.is_symlink())
        self.assertFalse(outside.exists())
        outside.write_text(SOURCE)
        self.invoke(self.blood, "unset", "A", status=1)
        self.assertTrue(self.config.is_symlink())
        self.config.unlink()
        self.config.hardlink_to(outside)
        self.invoke(self.blood, "set", "A=changed", status=1)
        self.assertTrue(self.config.samefile(outside))
        self.assertEqual(outside.read_text(), SOURCE)
        self.config.unlink()
        self.config.write_text(SOURCE)
        self.config.chmod(0o444)
        self.invoke(self.blood, "set", "A=changed", status=1)
        self.assertEqual(self.config.read_text(), SOURCE)

    def test_invalid_input_or_structured_values_leave_no_partial_edit(self):
        malformed = '[env]\nA = "private-data\n'
        self.config.write_text(malformed)
        result = self.invoke(self.blood, "set", "A=new", status=1)
        self.assertNotIn("private-data", result.stderr)
        self.assertEqual(self.config.read_text(), malformed)
        structured = '[env]\nA = "one"\nB = { value = "two", redact = true }\n'
        self.config.write_text(structured)
        self.invoke(self.blood, "set", "A=new", "B=removed", status=2)
        self.invoke(self.blood, "unset", "A", "B", status=2)
        self.assertEqual(self.config.read_text(), structured)

    def test_stdin_input_preserves_multiline_literals_and_strips_one_newline(self):
        for text in ("", "x\n", "x\r\n", "a\nb\n\n", "a\n[env]\nOTHER='v'\n"):
            expected = []
            for binary in (self.rust, self.blood):
                self.config.write_text(SOURCE)
                self.invoke(binary, "set", "--stdin", "MESSAGE", stdin=text)
                expected.append(tomllib.loads(self.config.read_text()))
            self.assertEqual(*expected)
        before = self.config.read_bytes()
        for args in (
            ("--stdin", "A", "B"),
            ("--stdin", "A=bad"),
            ("--prompt", "A"),
            ("--age-encrypt", "A=bad"),
        ):
            self.invoke(self.blood, "set", *args, stdin="private", status=1)
            self.assertEqual(self.config.read_bytes(), before)

    def test_explicit_local_files_profiles_and_removals(self):
        self.config.write_text(SOURCE)
        profile = self.project / "mise.dev.toml"
        for binary in (self.rust, self.blood):
            profile.write_text('[env]\nX="original"\n')
            self.invoke(binary, "set", "-E", "dev", "Y=profile")
            self.assertEqual(
                self.invoke(binary, "set", "--env=dev", "Y").stdout, "profile\n"
            )
            self.assertEqual(
                self.invoke(binary, "set", "--file", profile.name, "X").stdout,
                "original\n",
            )
            self.invoke(
                binary, "set", "--file", profile.name, "--remove", "X", "ADDED=one"
            )
            self.invoke(binary, "unset", "-f", profile.name, "Y")
            self.assertEqual(
                tomllib.loads(profile.read_text())["env"], {"ADDED": "one"}
            )
            self.assertEqual(self.config.read_text(), SOURCE)
        self.compare("set", "--file", profile.name)
        self.compare("set", "--complete")

    def test_explicit_environment_paths_cannot_override_file_checks(self):
        self.config.write_text(SOURCE)
        outside = self.root / "outside.toml"
        outside.write_text(SOURCE)
        linked = self.project / "redirect.toml"
        linked.symlink_to(outside)
        self.env["MISE_TRUSTED_CONFIG_PATHS"] = str(self.root)
        for verb, argument in (("set", "A=wrong"), ("unset", "A")):
            self.invoke(self.blood, verb, "--file", str(outside), argument, status=2)
            self.invoke(
                self.blood, verb, "--file", "../outside.toml", argument, status=2
            )
            self.invoke(self.blood, verb, "--file", linked.name, argument, status=1)
        self.invoke(self.blood, "set", "-E", "../outside", "A=wrong", status=1)
        self.assertEqual(self.config.read_text(), SOURCE)
        self.assertEqual(outside.read_text(), SOURCE)
        self.assertTrue(linked.is_symlink())

    def test_scoped_config_reads_and_tiers(self):
        self.config.write_text(SOURCE)
        local = self.project / "mise.local.toml"
        local.write_text('[env]\nA="local"\n')
        user = Path(self.env["MISE_CONFIG_DIR"])
        (user / "config.toml").write_text('[env]\nA="user"\n')
        (user / "config.override.toml").write_text('[env]\nA="override"\n')
        self.env["MISE_TRUSTED_CONFIG_PATHS"] += f":{user}"
        for args in (
            ("cfg", "ls"),
            ("config", "ls", "--no-truncate"),
            ("config", "-J"),
            ("config", "get", "env.A"),
            ("config", "get", "-f", "mise.toml", "env.A"),
            ("config", "get", "--path=.", "env.A"),
            ("config", "get", "--global", "env.A"),
            ("config", "get", "--override", "env.A"),
        ):
            with self.subTest(args=args):
                expected = self.invoke(self.rust, *args)
                actual = self.invoke(self.blood, *args)
                self.assertEqual(expected.stdout, actual.stdout)
        self.invoke(self.blood, "config", "set", "-f", local.name, "env.A=new")
        self.assertEqual(self.config.read_text(), SOURCE)
        self.assertEqual(tomllib.loads(local.read_text())["env"]["A"], "new")

    def test_config_typed_and_collection_edits(self):
        actions = (
            ("set", "env.BUILD_NUMBER", "7", "-t", "integer"),
            ("set", "env.FLAG", "yes", "--type=bool"),
            ("set", "--type", "string", "env.TEXT", "true"),
            ("set", "vars.tag", "release"),
            ("set", "--append", "tools.node", "22"),
            ("set", "--append", "tools.node", "22"),
            ("set", "--remove", "tools.node", "20"),
            ("set", "settings.jobs", "3"),
            ("set", "settings.task.history=false"),
            ("set", "--append", "settings.disable_hints", "x"),
            ("set", "tasks.build.sh.description", "safe"),
            ("set", 'tasks."build.sh".run', "echo a,echo b", "--type=list"),
            ("set", "tasks.build.sh.depends", "prepare,upload,prepare", "--type=set"),
            ("set", "--remove", "tasks.build.sh.depends", "upload"),
            ("set", "env._.path", "one,two", "--type=list"),
            ("set", "--append", "env._.path", "other"),
            ("unset", "env.FLAG"),
            ("unset", "tasks.build.sh.description"),
            ("unset", "settings.task.history"),
            ("unset", "vars.tag"),
        )
        expected = []
        for binary in (self.rust, self.blood):
            self.config.write_text(SOURCE)
            for i, args in enumerate(actions):
                with self.subTest(args=args, binary=binary):
                    self.invoke(binary, "config", *args)
                    parsed = tomllib.loads(self.config.read_text())
                    if binary == self.rust:
                        expected.append(parsed)
                    else:
                        self.assertEqual(parsed, expected[i])
                        self.assertIn('A = "old" # keep', self.config.read_text())

    def test_config_invalid_input_never_removes_guards_or_runs_commands(self):
        guarded = SOURCE + '[env.SECRET]\nvalue="private"\nredact=true\n'
        self.config.write_text(guarded)
        for args, status in (
            (("set", "env.SECRET=changed"), 2),
            (("unset", "env.SECRET"), 2),
            (("set", "settings.sandbox.deny_net=false"), 1),
            (("set", "settings.jobs", "2\\n[env]\\nBAD=1"), 1),
            (("set", "--type", "float", "env.COUNT", "2.0"), 1),
            (("set", "--type", "integer", "env.COUNT", "private"), 1),
            (("set", "--append", "--remove", "tools.node", "22"), 2),
            (("set", "--system", "env.A=changed"), 1),
        ):
            with self.subTest(args=args):
                proc = self.invoke(self.blood, "config", *args, status=status)
                self.assertNotIn("private", proc.stderr)
                self.assertEqual(self.config.read_text(), guarded)
        self.invoke(self.blood, "config", "set", "tasks.sample.run", "touch marker")
        self.assertFalse((self.project / "marker").exists())

    def test_config_explain_preserves_file_order_shape_and_typo_hints(self):
        source = """env=[{FIRST="hidden"},{SECOND={value="never-print",redat=true}}]
[tasks.hello]
run="touch marker"
[tools]
node=["22","23"]
python={version="3.13",venv=".venv"}
[tasks."hello.sh"]
run="echo test"
descripton="typo"
[hooks]
enter={script="touch marker"}
cd={script="touch marker",shell="bash"}
[settings]
experimantal=true
"""
        options = ("config", "explain", "--file", "mise.toml")
        text = self.compare(*options, source=source)
        self.assertNotIn("never-print", text)
        self.assertFalse((self.project / "marker").exists())
        rows = json.loads(self.compare(*options, "--json", source=source))
        indexed = {row["key"]: row for row in rows}
        lines = [row["line"] for row in rows]
        self.assertEqual(lines, sorted(lines))
        self.assertEqual(indexed["env.1.SECOND.redat"]["suggestion"], "redact")
        self.assertFalse(indexed["settings.experimantal"]["known"])
        self.assertTrue(indexed["hooks.enter.script"]["deprecated"])
        self.assertFalse(indexed["hooks.cd.script"]["deprecated"])
        for key in (
            "tasks.hello",
            'tasks."hello.sh"',
            "tasks.hello.sh",
            r'tasks."hello\u002esh"',
        ):
            with self.subTest(key=key):
                self.compare(*options, key, "--json", source=source)
        self.invoke(self.blood, *options, "missing", status=1)

    def test_config_explain_reads_invalid_settings_safely_by_explicit_name(self):
        source = r"""[settings.status]
missing_tools="sometimes"
[tasks."a\u009b2J"]
run="true"
"""
        for extra in ((), ("--json",)):
            out = self.compare(
                "config", "explain", "--file", "mise.toml", *extra, source=source
            )
            self.assertNotIn("\u009b", out)
            self.assertIn(r"\u009B", out)
        self.env.pop("MISE_TRUSTED_CONFIG_PATHS")
        self.invoke(self.blood, "config", "explain", "--file", "mise.toml", status=1)


if __name__ == "__main__":
    unittest.main()
