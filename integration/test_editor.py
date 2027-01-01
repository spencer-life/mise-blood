"""Offline comparisons and filesystem safeguards for local configuration edits."""

import os
import shutil
import stat
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path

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
        cls.blood = Path(
            os.getenv("MISE_BLOOD_BIN", ROOT / "build/mise-blood")
        ).resolve()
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
            env=self.env,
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
            outcomes.append((result.stdout, self.config.read_bytes()))
        self.assertEqual(*outcomes, msg=str(args))
        return outcomes[1][0]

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
            self.project / "mise.local.toml",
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
            set(self.project.iterdir()), {self.config, self.project / "mise.local.toml"}
        )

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


if __name__ == "__main__":
    unittest.main()
