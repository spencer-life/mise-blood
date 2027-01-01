"""TOML launcher execution using only disposable tool installations."""

import os
import subprocess
import unittest
from pathlib import Path

from bench.workloads import script
from integration import test_plugins as fixture

HEADER = "#!/usr/bin/env -S miseblood tool-stub\n"
STUB = 'tool = "node"\nversion = "24"\nbin = "node"\n'


class ToolStub(unittest.TestCase):
    def setUp(self):
        self.case = fixture.Plugins()
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()
        self.project = self.case.project
        self.call = self.case.call
        self.stub = self.project / "bin/demo"
        self.case.config.write_text('[env]\nCOLOR = "green"\n')
        self.native = self.case.data / "installs"
        self.trap = f"#!/bin/sh\ntouch '{self.case.marker}'\nexit 44\n"
        for root in self.native, Path(self.case.env["MISE_DATA_DIR"]) / "installs":
            for version in ["24.1.0", "24.2.0", "26.0.0"]:
                program = root / "node" / version / "bin/node"
                script(
                    program,
                    "#!/bin/sh\n"
                    f"printf '%s\\n' '{version}' \"$COLOR\" \"$@\"\nexit 9\n",
                )
        self.slot = self.native / "node/24.2.0"
        script(self.stub, HEADER + STUB)

    def compare(self, *args):
        native = self.call("tool-stub", *args, code=9)
        original = self.call("tool-stub", *args, code=9, binary=fixture.UPSTREAM)
        self.assertEqual(native.stdout, original.stdout)
        return native.stdout

    def test_exit_and_argument_forwarding_with_no_option_interception(self):
        args = (
            "--help",
            "--no-config",
            "--no-env",
            "--version",
            "--upstream",
            "-C",
            "not a directory",
            "--",
            "",
            "$(echo literal)",
        )
        result = self.compare("./bin/demo", *args)
        self.assertEqual(result.splitlines(), ["24.2.0", "green", *args])

    def test_shebang_and_explicit_working_directory(self):
        env = self.case.env | {"PATH": f"{fixture.BINARY.parent}:/usr/bin:/bin"}
        run = subprocess.run(
            [self.stub, "--help"],
            cwd=self.project,
            env=env,
            text=True,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=5,
        )
        self.assertEqual(run.returncode, 9, run.stderr)
        native = self.call("-C", "bin", "tool-stub", "demo", "--help", code=9)
        self.assertEqual(run.stdout, "24.2.0\ngreen\n--help\n")
        self.assertEqual(native.stdout, run.stdout)

    def test_name_defaults_and_platform_bin(self):
        auto = self.stub.with_name("node")
        script(auto, HEADER)
        self.assertIn("26.0.0", self.compare(str(auto)))
        self.stub.write_text(
            'tool = "node"\nversion = "24"\nos = ["linux"]\n'
            '[platforms.linux-x64]\nbin = "node"\n'
        )
        self.assertIn("24.2.0", self.compare(str(self.stub)))
        self.stub.write_text(
            'tool = "node"\nversion = "24"\nplatforms_linux_x64_bin = "node"\n'
        )
        self.assertIn("24.2.0", self.call("tool-stub", str(self.stub), code=9).stdout)

    def test_path_and_comment_block_without_bootstrap_execution(self):
        self.stub.write_text(STUB.replace('bin = "node"', 'bin = "bin/node"'))
        self.assertIn("24.2.0", self.compare(str(self.stub)))
        self.stub.write_text(
            self.trap
            + "# MISE_TOOL_STUB:\n"
            + "".join(f"# {line}\n" for line in STUB.splitlines())
            + "# :MISE_TOOL_STUB\n"
        )
        self.assertIn("24.2.0", self.compare(str(self.stub)))

    def test_reads_own_project_lock_again_after_a_change(self):
        # The caller has a different config. Its environment applies, while
        # the nearest parent of the executable owns the version selection.
        folder = self.project / "other"
        stub = folder / "bin/demo"
        script(stub, HEADER + STUB)
        (folder / "mise.toml").write_text("[settings]\nlocked = true\n")
        lock = folder / "mise.lock"
        for version in ("24.1.0", "24.2.0"):
            lock.write_text(
                "lockfile_version = 3\n[[tools.node]]\n"
                f'version = "{version}"\nbackend = "core:node"\nspecifiers = ["24"]\n'
            )
            value = self.call("tool-stub", str(stub), code=9)
            self.assertEqual(value.stdout, version + "\ngreen\n")
        lock.unlink()
        self.call("tool-stub", str(stub), code=1)

    def test_never_uses_the_callers_path_or_other_installed_tools(self):
        script(self.project / "trap/node", self.trap)
        (self.slot / "bin/node").unlink()
        self.call("tool-stub", "bin/demo", code=1, PATH=f"{self.project}/trap:/bin")
        (self.slot / "bin/node").symlink_to(self.project / "trap/node")
        self.call("tool-stub", "bin/demo", code=1)
        (self.slot / "bin/node").unlink()
        script(self.slot / "bin/node", self.trap)
        (self.slot / "bin/node").chmod(0o777)
        self.call("tool-stub", "bin/demo", code=1)

    def test_rejects_untrusted_redirected_or_oversize_stubs(self):
        self.call(
            "tool-stub",
            "bin/demo",
            code=1,
            MISEBLOOD_TRUSTED_CONFIG_PATHS=str(self.case.root / "elsewhere"),
        )
        link = self.stub.with_name("redirect")
        link.symlink_to(self.stub)
        self.call("tool-stub", str(link), code=1)
        self.stub.write_text(STUB + "#" + "x" * (1024 * 1024))
        self.call("tool-stub", str(self.stub), code=1)
        self.stub.unlink()
        os.mkfifo(self.stub)
        self.call("tool-stub", str(self.stub), code=1)

    def test_rejects_unavailable_unsupported_or_unsafe_requests(self):
        for content in [
            STUB.replace("24", "25"),
            STUB.replace("24", "system"),
            STUB.replace("24", "path:/tmp"),
            STUB.replace('tool = "node"', 'tool = "node@path:/tmp"'),
            STUB.replace('bin = "node"', 'bin = "/usr/bin/true"'),
            STUB.replace('bin = "node"', 'bin = "../bin/node"'),
            STUB.replace('bin = "node"', 'bin = "miseblood"'),
            STUB + 'os = ["macos"]\n',
            STUB + 'url = "https://invalid.example/demo"\n',
            STUB + '[install_env]\nDEMO="ignored"\n',
            STUB + "# MISE_TOOL_STUB:\n",
            STUB + "# MISE_TOOL_STUB:\ntrue\n# :MISE_TOOL_STUB\n",
        ]:
            with self.subTest(content=content):
                self.stub.write_text(content)
                self.call("tool-stub", "bin/demo", code=1)
