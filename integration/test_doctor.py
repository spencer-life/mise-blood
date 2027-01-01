"""Read-only, private diagnostics for entirely disposable projects."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from bench.workloads import Fixture, paired_env, script

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = "fixture_private_marker"


class DoctorTests(unittest.TestCase):
    def setUp(self):
        self.blood = Path(
            os.getenv("MISEBLOOD_BIN", ROOT / "build/miseblood")
        ).resolve()
        tmp = tempfile.TemporaryDirectory(prefix=PRIVATE)
        self.addCleanup(tmp.cleanup)
        self.f = Fixture(Path(tmp.name).resolve(), "tools")
        self.config = self.f.project / "mise.toml"
        self.node = self.f.install / "bin/node"
        self.env = self.f.env
        self.env["MISE_PRIVATE_VALUE"] = PRIVATE
        self.env["MISEBLOOD_FALLBACK"] = str(self.node)
        script(self.node, "#!/bin/sh\necho unexpected > executed\n")

    def snapshot(self):
        # Ignore access times but catch truncation, replacement and new state.
        result = {}
        for path in self.f.root.rglob("*"):
            st = path.lstat()
            result[path] = (st.st_ino, st.st_mode, st.st_size, st.st_ctime_ns)
        return result

    def invoke(self, *args, status=0):
        before = self.snapshot()
        result = subprocess.run(
            [self.blood, *args],
            cwd=self.f.project,
            env=paired_env(self.env),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        self.assertEqual(before, self.snapshot())
        self.assertNotIn(PRIVATE, result.stdout + result.stderr)
        self.assertEqual(
            status, result.returncode, (args, result.stdout, result.stderr)
        )
        if status == 2:
            self.assertIn("usage:", result.stderr)
            self.assertEqual(result.stdout, "")
        else:
            self.assertEqual(result.stderr, "")
        return result.stdout

    def report(self, *options, status=0):
        data = json.loads(self.invoke(*options, "doctor", "--json", status=status))
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(bool(data["errors"]), status == 1)
        text = self.invoke(*options, "doctor", status=status)
        for message in data["errors"] + data["warnings"] + data["skipped"]:
            self.assertIn(message, text)
        return data

    def test_health_and_flags(self):
        self.env["__MISE_DIFF"] = PRIVATE
        data = self.report()
        self.assertEqual(self.invoke("doctor", "-J"), self.invoke("dr", "--json"))
        self.assertIn("No activation marker", str(data["warnings"]))
        self.assertFalse(data["activated"])
        self.assertFalse(data["shims_on_path"])
        self.assertEqual(data["config"], "trusted")
        self.assertEqual(data["environment"], "ok")
        self.assertEqual(data["tools"], "ok")
        self.assertEqual(
            (data["installed"], data["missing"], data["broken"]), (1, 0, 0)
        )
        self.assertIn("tool execution", data["skipped"])
        self.assertEqual(self.report("-C", "sub")["config_files"], 2)
        for args in (["path"], ["--json", "-J"], [f"--{PRIVATE}"]):
            self.invoke("doctor", *args, status=2)

    def test_shell_and_shims_are_optional(self):
        data = self.report()
        self.assertFalse(data["activated"])
        self.assertTrue(data["warnings"])
        shims = self.f.root / "data/shims"
        self.env["PATH"] = f"{shims}:/usr/bin"
        self.assertIn("inaccessible shim", str(self.report()["warnings"]))
        shims.mkdir()
        data = self.report()
        self.assertTrue(data["shims_on_path"])
        self.assertEqual(data["warnings"], [])
        self.env["MISE_SHIMS_DIR"] = str(self.f.root / PRIVATE)
        self.env["SHELL"] = str(self.f.root / PRIVATE)
        data = self.report()
        self.assertFalse(data["shims_on_path"])
        self.assertEqual(data["shell"], "unavailable")
        self.assertIn("SHELL", str(data["warnings"]))

    def test_native_prompt_marker_lasts_only_for_the_session(self):
        for shell, flags in [("bash", ["--noprofile", "--norc"]), ("zsh", ["-df"])]:
            with self.subTest(shell=shell):
                if not Path(f"/bin/{shell}").is_file():
                    continue
                cmd = """
eval "$("$1" activate "$2")" || exit 1
"$1" doctor --json || exit 2
eval "$("$1" deactivate)" || exit 3
test -z "${__MISEBLOOD_SHELL+x}" || exit 4
"""
                result = subprocess.run(
                    [f"/bin/{shell}", *flags, "-c", cmd, "test", self.blood, shell],
                    cwd=self.f.project,
                    env=paired_env(self.env | {"SHELL": f"/bin/{shell}"}),
                    text=True,
                    capture_output=True,
                    timeout=5,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue(json.loads(result.stdout)["activated"])
                self.assertEqual(result.stderr, "")
                self.assertNotIn(PRIVATE, result.stdout)

    def test_malformed_environment(self):
        for key, value in (
            ("HOME", PRIVATE),
            ("PATH", "/bin::/usr/bin"),
            ("MISE_JOBS", PRIVATE),
            ("MISE_NO_ENV", PRIVATE),
        ):
            with self.subTest(key=key):
                self.env = dict(self.f.env, **{key: value})
                self.assertEqual(self.report(status=1)["config"], "skipped")

    def test_invalid_configuration_and_no_config(self):
        self.config.write_text(f"[{PRIVATE}\n")
        self.assertIn("Invalid TOML", str(self.report(status=1)["errors"]))
        data = self.report("--no-config")
        self.assertEqual((data["config"], data["installed"]), ("disabled", 0))

    def test_untrusted_files_and_symlink_escape(self):
        self.env["MISE_TRUSTED_CONFIG_PATHS"] = "/"
        self.assertIn("entire filesystem", str(self.report()["warnings"]))
        self.env["MISE_TRUSTED_CONFIG_PATHS"] = ""
        self.assertEqual(self.report(status=1)["config"], "untrusted")
        self.env["MISE_TRUSTED_CONFIG_PATHS"] = str(self.f.project)
        target = self.config.rename(self.f.root / PRIVATE)
        self.config.symlink_to(target)
        data = self.report(status=1)
        self.assertEqual(data["config"], "untrusted")
        self.assertEqual(data["tools"], "skipped")
        self.assertEqual(data["environment"], "skipped")

    def test_restrictive_policy_is_not_bypassed(self):
        self.env["MISE_SAFE"] = "1"
        data = self.report(status=1)
        self.assertIn("policy", str(data["errors"]))
        self.assertEqual(data["tools"], "skipped")

    def test_missing_and_incomplete_tools(self):
        self.config.write_text(f'[tools]\nnode = "26"\n{PRIVATE} = "1.2.3"\n')
        self.node.chmod(0o644)
        data = self.report(status=1)
        self.assertEqual((data["missing"], data["broken"]), (1, 1))
        self.assertIn("ls --missing", str(data["errors"]))
        self.env["MISE_DISABLE_TOOLS"] = PRIVATE
        self.node.chmod(0o755)
        self.node.write_text("")
        self.assertEqual(self.report(status=1)["broken"], 1)
        self.node.write_text("#!/bin/sh\nexit 0\n")
        self.assertEqual(self.report()["tools"], "ok")
        self.env["MISE_LOCKED"] = "1"
        self.assertIn("lockfile", str(self.report(status=1)["errors"]))

    def test_no_private_values_or_execution(self):
        self.env["SHELL"] = str(self.node)
        (self.f.project / ".env").write_text(f"API_VALUE={PRIVATE}\n")
        self.config.write_text(
            f'env_file = ".env"\n[env]\n{PRIVATE} = "{PRIVATE}"\n'
            '[tasks]\ndoctor = "touch executed"\ndr = "touch executed"\n'
            '[tools]\nnode = "26"\n'
        )
        data = self.report()
        self.assertEqual(data["shell"], "other")
        self.assertNotIn("env_vars", data)
        self.assertNotIn("paths", data)
        self.config.write_text(f'[env]\n{PRIVATE} = "{{{{ env.{PRIVATE} }}}}"\n')
        self.assertEqual(self.report(status=1)["environment"], "error")
        self.assertEqual(self.report("--no-env")["environment"], "disabled")
        self.config.write_text('[hooks]\nenter = "touch executed"\n')
        self.assertEqual(self.report(status=1)["environment"], "error")
