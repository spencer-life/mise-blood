"""Test static shell output in disposable sessions, without user startup files."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHELLS = {"bash": ["/bin/bash", "--noprofile", "--norc"], "zsh": ["/bin/zsh", "-df"]}


class ShellCompatibility(unittest.TestCase):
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
        sandbox = tempfile.TemporaryDirectory(prefix="mise-shell-")
        self.addCleanup(sandbox.cleanup)
        self.root = root = Path(sandbox.name).resolve()
        self.project = root / "project"
        self.project.mkdir()
        # Keep the reference executable's directory on PATH. This isolates
        # the user-shim prepend from Rust's extra CLI-directory adjustment.
        self.reference = root / "bin/mise"
        self.reference.parent.mkdir()
        self.reference.symlink_to(self.rust)
        self.shims = (
            root / """user's "quoted" shims $(touch injected) `touch extra` [*] !"""
        )
        self.shims.mkdir()
        for directory in (self.reference.parent, self.shims):
            program = directory / "fixture-tool"
            program.write_text("#!/bin/sh\nexit 99\n")
            program.chmod(0o755)
        self.env = {
            "PATH": f"{self.reference.parent}:/usr/bin:/bin",
            "LANG": "C.UTF-8",
            "NO_COLOR": "1",
            "MISE_TRUSTED_CONFIG_PATHS": str(self.project),
            "MISE_CEILING_PATHS": str(root),
            "MISE_OFFLINE": "1",
            "MISE_AUTO_INSTALL": "0",
            "MISE_SHIMS_DIR": str(self.shims),
        }
        for key in (
            "HOME",
            "TMPDIR",
            "MISE_CONFIG_DIR",
            "MISE_DATA_DIR",
            "MISE_STATE_DIR",
            "MISE_CACHE_DIR",
            "MISE_SYSTEM_CONFIG_DIR",
            "MISE_SYSTEM_DATA_DIR",
            "MISE_SYSTEM_PLUGINS_DIRS",
        ):
            (root / key).mkdir()
            self.env[key] = str(root / key)

    def invoke(self, command, env, *, ok=True):
        result = subprocess.run(
            command,
            cwd=self.project,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if ok:
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            self.assertGreater(result.returncode, 0)
            self.assertEqual(result.stdout, "")
        return result

    def session(self, shell, env, code, *args):
        cmd = [*SHELLS[shell], "-c", "set -eu\n" + code, "fixture", *args]
        return self.invoke(cmd, env)

    def round_trip(self, shell):
        old = self.env["PATH"]
        for position, original in (
            ("missing", old),
            ("later", f"{old}:{self.shims}"),
            ("first", f"{self.shims}:{old}"),
        ):
            with self.subTest(shell=shell, position=position):
                env = dict(self.env, SHELL=SHELLS[shell][0], PATH=original)
                start = ["activate", shell, "--shims"]
                before = self.invoke([self.reference, *start], env).stdout
                after = self.invoke([self.blood, *start], env).stdout
                undo = self.invoke([self.blood, "deactivate", shell], env).stdout
                self.assertNotIn("hook-env", after + undo)
                expected = (
                    original if position == "first" else f"{self.shims}:{original}"
                )
                reference = self.session(
                    shell, env, 'eval "$1"\nprintf "%s" "$PATH"', before
                )
                self.assertEqual(reference.stdout, expected)
                native = self.session(
                    shell,
                    env,
                    """
                    eval "$1"
                    eval "$1"
                    printf '%s\\n' "$PATH"
                    command -v fixture-tool
                    eval "$2"
                    eval "$2"
                    printf '%s\\n' "$PATH"
                    """,
                    after,
                    undo,
                )
                self.assertEqual(native.stderr, "")
                self.assertEqual(
                    native.stdout,
                    f"{expected}\n{self.shims}/fixture-tool\n{original}\n",
                )
                self.assertEqual(list(self.project.iterdir()), [])
                self.assertEqual(list((self.root / "HOME").iterdir()), [])

        # Under allexport, session variables must remain private. Exercise a
        # second CLI invocation in the activated shell before undoing it.
        command = self.session(
            shell,
            dict(self.env, SHELL=SHELLS[shell][0]),
            """
            set -a
            start=$("$1" activate "$2" --shims)
            eval "$start"
            again=$("$1" activate "$2" --shims)
            [[ -z "$again" ]]
            undo=$("$1" deactivate "$2")
            eval "$undo"
            printf '%s' "$PATH"
            """,
            self.blood,
            shell,
        )
        self.assertEqual(command.stdout, old)

    def test_bash_round_trip(self):
        self.round_trip("bash")

    @unittest.skipUnless(Path("/bin/zsh").is_file(), "Zsh is not installed")
    def test_zsh_round_trip_with_unique_path(self):
        self.round_trip("zsh")
        env = dict(self.env, PATH=f"{self.env['PATH']}:{self.shims}")
        activate = self.invoke([self.blood, "activate", "--shims", "zsh"], env).stdout
        undo = self.invoke([self.blood, "deactivate", "zsh"], env).stdout
        result = self.session(
            "zsh",
            env,
            'typeset -U path\neval "$1"\neval "$2"\nprintf "%s" "$PATH"',
            activate,
            undo,
        )
        self.assertEqual(result.stdout, env["PATH"])

    def test_deactivation_keeps_intervening_edits(self):
        code = self.invoke([self.blood, "activate", "bash", "--shims"], self.env).stdout
        undo = self.invoke([self.blood, "deactivate", "bash"], self.env).stdout
        result = self.session(
            "bash",
            self.env,
            """
            eval "$1"
            export PATH="/different:$PATH"
            if eval "$2"; then exit 1; fi
            printf '%s' "$PATH"
            """,
            code,
            undo,
        )
        self.assertEqual(result.stdout, f"/different:{self.shims}:{self.env['PATH']}")
        self.assertIn("PATH changed", result.stderr)

    def test_restore_compares_paths_exactly_even_under_nocasematch(self):
        env = self.env | {"MISE_SHIMS_DIR": str(self.root / "Driver")}
        code = self.invoke([self.blood, "activate", "bash", "--shims"], env).stdout
        undo = self.invoke([self.blood, "deactivate", "bash"], env).stdout
        changed = f"{self.root}/driver:{self.env['PATH']}"
        result = self.session(
            "bash",
            env,
            """
            shopt -s nocasematch
            eval "$1"
            export PATH="$3"
            if eval "$2"; then exit 1; fi
            printf '%s' "$PATH"
            """,
            code,
            undo,
            changed,
        )
        self.assertEqual(result.stdout, changed)
        self.assertIn("PATH changed", result.stderr)

    def test_dynamic_hooks_and_unsafe_paths_emit_nothing(self):
        for args in (
            ["activate", "bash"],
            ["activate", "zsh", "--no-hook-env"],
            ["activate", "fish", "--shims"],
            ["activate", "bash", "--shims", "--status"],
            ["deactivate", "fish"],
            ["hook-env", "-s", "bash"],
        ):
            self.invoke([self.blood, *args], self.env, ok=False)
        for override in (
            {"MISE_SHIMS_DIR": "/tmp/a:/tmp/b"},
            {"MISE_SHIMS_DIR": "relative"},
            {"MISE_SHIMS_DIR": "/unsafe\nnewline"},
            {"PATH": "/bin::/usr/bin"},
            {"PATH": ".:/bin"},
            {"MISE_PARANOID": "1"},
            {"MISE_SANDBOX_DENY_ALL": "1"},
        ):
            self.invoke(
                [self.blood, "activate", "bash", "--shims"],
                self.env | override,
                ok=False,
            )
        self.assertEqual(list(self.project.iterdir()), [])
        self.assertEqual(list((self.root / "HOME").iterdir()), [])


if __name__ == "__main__":
    unittest.main()
