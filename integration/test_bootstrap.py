"""Linux bootstrap with trusted synthetic configs and disposable homes only."""

import json
import os
import subprocess
from pathlib import Path

from bench.workloads import paired_env
from integration.test_shell import ShellFixture


class BootstrapFixture(ShellFixture):
    def setUp(self):
        super().setUp()
        self.home = Path(self.env["HOME"])
        self.config = self.project / "mise.toml"
        self.env.update(MISE_YES="0", MISE_EXPERIMENTAL="1", SHELL="/bin/bash")
        for utility in ("sudo", "systemctl", "curl", "git", "apt-get"):
            program = self.reference.parent / utility
            program.write_text("#!/bin/sh\ntouch forbidden-operation\nexit 94\n")
            program.chmod(0o700)

    def bootstrap(self, *args, code=0, binary=None, alias=False, **extra):
        result = subprocess.run(
            [binary or self.blood, "bs" if alias else "bootstrap", *args],
            cwd=self.project,
            env=paired_env(self.env | extra),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=8,
        )
        self.assertEqual(result.returncode, code, (args, result.stderr, result.stdout))
        self.assertFalse((self.project / "forbidden-operation").exists())
        return result

    def compare(self, *args, code=0, **extra):
        if "apply" in args or not ({"status", "plan"} & set(args)):
            self.assertTrue({"--dry-run", "-n"} & set(args))
        original = self.bootstrap(*args, binary=self.reference, code=code, **extra)
        native = self.bootstrap(*args, code=code, **extra)
        if {"--json", "-J"} & set(args):
            self.assertEqual(json.loads(native.stdout), json.loads(original.stdout))
        else:
            self.assertEqual(native.stdout.rstrip(), original.stdout.rstrip())
        return native.stdout


class BootstrapFiles(BootstrapFixture):
    def setUp(self):
        super().setUp()
        self.config.write_text(
            f"""[bootstrap.directories."~/assets"]
mode = "0700"
[bootstrap.files."~/assets/color"]
content = "private-value"
mode = "0600"
[bootstrap.files."{self.project}/my note"]
content = "apples"
[bootstrap.files."{self.project}/gone"]
state = "absent"
"""
        )

    def test_plan_dependencies_summary_and_exit_status(self):
        data = self.compare(
            "plan", "--json", "--detailed-exitcode", "--unprivileged", code=2
        )
        self.assertNotIn("private-value", data)
        plan = json.loads(data)
        self.assertEqual(plan["summary"]["create"], 3)
        self.assertEqual(plan["summary"]["unchanged"], 1)
        self.assertEqual(
            plan["resources"][-1]["depends_on"], [plan["resources"][0]["id"]]
        )
        self.assertEqual(
            plan,
            json.loads(self.bootstrap("plan", "-J", alias=True).stdout),
        )
        self.compare("files", "status", "--json", "--missing", code=1)
        self.compare("files", "apply", "--dry-run", "--yes")
        self.compare("--dry-run", "--only", "files")
        self.assertEqual(list(self.home.iterdir()), [])
        self.assertEqual(list(self.project.iterdir()), [self.config])

    def test_observe_existing_files_without_changing_them(self):
        assets = self.home / "assets"
        assets.mkdir()
        assets.chmod(0o755)
        color = assets / "color"
        color.write_text("old-value")
        color.chmod(0o600)
        note = self.project / "my note"
        note.write_text("apples")
        note.chmod(0o644)
        gone = self.project / "gone"
        gone.write_text("retained")
        plan = self.compare("plan", "-J", "--unprivileged")
        self.assertNotIn("old-value", plan)
        self.compare("files", "status", "-J", "--missing", code=1)
        self.compare("files", "status")
        self.compare("files", "apply", "--dry-run", "-y")
        self.assertEqual(color.read_text(), "old-value")
        self.assertEqual(assets.stat().st_mode & 0o777, 0o755)
        self.assertEqual(gone.read_text(), "retained")

    def test_phase_order_source_templates_and_noop_detection(self):
        (self.project / "example").write_text("hello {{ vars.greeting }}")
        self.config.write_text(
            """[vars]
greeting = "world"
[bootstrap.files."~/early"]
source = "example"
phase = "pre-packages"
template = true
[bootstrap.directories."~/things"]
[bootstrap.files."~/things/one"]
content = "hello"
[bootstrap.files."~/skip"]
content = "skipped"
skip = true
"""
        )
        self.compare("plan", "-J", "--unprivileged")
        (self.home / "early").write_text("hello world")
        (self.home / "early").chmod(0o644)
        (self.home / "things").mkdir()
        (self.home / "things").chmod(0o755)
        (self.home / "things/one").write_text("hello")
        (self.home / "things/one").chmod(0o644)
        self.compare("plan", "-J", "--detailed-exitcode", "--unprivileged")
        self.compare("files", "status", "-J", "--missing")

    def test_file_apply_requires_explicit_approval_and_is_idempotent(self):
        assets = self.home / "assets"
        self.bootstrap("files", "apply", code=1, MISE_YES="1")
        self.assertFalse(assets.exists())
        self.bootstrap("files", "apply", "--yes")
        self.assertEqual(assets.stat().st_mode & 0o777, 0o700)
        color = assets / "color"
        self.assertEqual(color.read_text(), "private-value")
        self.assertEqual(color.stat().st_mode & 0o777, 0o600)
        note = self.project / "my note"
        self.assertEqual(note.read_text(), "apples")
        self.assertEqual(note.stat().st_mode & 0o777, 0o644)
        self.compare("files", "status", "--missing", "--json")
        before = color.stat()
        self.assertEqual(self.bootstrap("--only=files", "-y", alias=True).stdout, "")
        self.assertEqual(color.stat(), before)
        color.write_text("drifted")
        assets.chmod(0o750)
        self.bootstrap("files", "apply", "-y")
        self.assertEqual(color.read_text(), "private-value")
        self.assertEqual(assets.stat().st_mode & 0o777, 0o700)
        self.compare("plan", "--json", "--detailed-exitcode", "--unprivileged")

    def test_apply_checks_every_target_before_writing_the_first_file(self):
        config = self.config.read_text()
        trap = self.home / "other"
        trap.write_text("unchanged")
        linked = self.home / "linked"
        linked.symlink_to(trap)
        hardlink = self.home / "hardlink"
        hardlink.hardlink_to(trap)
        for target in [
            'files."~/linked".content="x"',
            'files."~/hardlink".content="x"',
            'files."~/.bashrc".content="x"',
            'files."~/.config/autostart/example".content="x"',
            'files."~/unsafe"={content="x",mode="0666"}',
            'files."~/unsafe"={content="x",owner="another-user"}',
            f'files."{self.root}/elsewhere".content="x"',
            f'files."{self.config}".content="x"',
        ]:
            with self.subTest(target=target):
                self.config.write_text(config + f"\n[bootstrap]\n{target}\n")
                self.bootstrap("files", "apply", "--yes", code=1)
                self.assertFalse((self.home / "assets").exists())
                self.assertFalse((self.project / "my note").exists())
                self.assertEqual(trap.read_text(), "unchanged")
        self.config.write_text(config)
        gone = self.project / "gone"
        gone.write_text("do not remove")
        self.bootstrap("files", "apply", "--yes", code=1)
        self.assertEqual(gone.read_text(), "do not remove")
        self.assertFalse((self.home / "assets").exists())

    def test_untrusted_sources_unknown_links_and_unsupported_operations(self):
        self.bootstrap("plan", "-J", MISE_TRUSTED_CONFIG_PATHS="", code=1)
        trap = self.home / "trap"
        trap.write_text("sensitive")
        target = self.project / "my note"
        target.symlink_to(trap)
        plan = self.bootstrap("plan", "-J", "--detailed-exitcode", code=1)
        self.assertEqual(json.loads(plan.stdout)["summary"]["unknown"], 1)
        self.assertNotIn("sensitive", plan.stdout)
        target.unlink()
        os.mkfifo(target)
        self.bootstrap("plan", "--detailed-exitcode", code=1)
        for invalid in (
            'files."relative".content="x"',
            'files."~/a".source="../trap"',
            'files."~/a".mode="7777"',
            'files."~/a"={content="x",on_change=["touch forbidden-operation"]}',
            'files."~/a"={content="{{ exec(command=\'false\') }}",template=true}',
            'directories."~/x".recursive=true',
        ):
            with self.subTest(invalid=invalid):
                self.config.write_text(f"[bootstrap]\n{invalid}\n")
                self.bootstrap("files", "apply", "--dry-run", code=1)
        self.assertEqual(trap.read_text(), "sensitive")
