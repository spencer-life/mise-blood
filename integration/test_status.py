"""Offline project overviews, with file access checked in disposable homes."""

import ctypes
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

from bench.workloads import Fixture, paired_env, script

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = "fixture_value_not_for_display"
LOCK = """lockfile_version = 3
[[tools.node]]
version = "26.15.0"
backend = "core:node"
specifiers = ["26"]
"""


class Status(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="mb-status-")
        self.addCleanup(tmp.cleanup)
        self.f = Fixture(Path(tmp.name).resolve(), "empty")
        self.binary = Path(
            os.getenv("MISEBLOOD_BIN", ROOT / "build/miseblood")
        ).resolve()
        self.project = self.f.project
        self.config = self.project / "mise.toml"
        self.lock = self.project / "mise.lock"
        self.env = paired_env(self.f.env)
        self.env["AMBIENT"] = PRIVATE
        self.env["MISEBLOOD_FALLBACK"] = str(self.project / "fallback")
        script(self.project / "fallback", "#!/bin/sh\ntouch invoked\n")

    def snapshot(self):
        result = {}
        for path in self.f.root.rglob("*"):
            st = path.lstat()
            result[path] = st.st_ino, st.st_mode, st.st_size, st.st_ctime_ns
        return result

    @contextmanager
    def unopened(self, *paths):
        # A parse failure or a missing output field cannot prove no open.
        # Linux inotify also observes a read that returns no bytes.
        libc = ctypes.CDLL(None, use_errno=True)
        fd = libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
        self.assertGreaterEqual(fd, 0, ctypes.get_errno())
        try:
            for path in paths:
                events = 0x20 | 0x01  # IN_OPEN | IN_ACCESS
                watch = libc.inotify_add_watch(fd, os.fsencode(path), events)
                self.assertGreaterEqual(watch, 0, (path, ctypes.get_errno()))
            yield
            with self.assertRaises(BlockingIOError, msg=str(paths)):
                os.read(fd, 4096)
        finally:
            os.close(fd)

    def invoke(self, *args, status=0, **env):
        before = self.snapshot()
        proc = subprocess.run(
            [self.binary, *args],
            env=self.env | env,
            cwd=self.project,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=6,
        )
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(proc.returncode, status, (args, proc.stdout, proc.stderr))
        self.assertNotIn(PRIVATE, proc.stderr + proc.stdout)
        if status:
            self.assertEqual(proc.stdout, "")
            self.assertTrue(proc.stderr)
            self.assertNotIn("\x1b", proc.stderr)
        else:
            self.assertEqual(proc.stderr, "")
        return proc.stdout

    def report(self, *options, **env):
        return json.loads(self.invoke(*options, "status", "--json", **env))

    def test_trusted_overview_matches_reference(self):
        rust = shutil.which(os.getenv("MISE_ORIGINAL_BIN", "mise"))
        self.assertIsNotNone(rust)
        self.assertFalse(self.binary.samefile(rust))
        self.config.write_text(
            '[tools]\nnode = "26"\npython = "3.11.5"\ngo = "latest"\n'
            f'[env]\nLABEL = "{PRIVATE}"\nMODE = "dev"\n'
            '[tasks.build]\ndepends = ["lint"]\ndescription = "Build locally"\n'
            'run = "touch invoked"\n[tasks]\nlint = "true"\n'
            'internal = {run = "true", hide = true}\n'
        )
        self.lock.write_text(LOCK)
        for version in ("26.15.0", "26.18.0"):
            script(self.f.install.parent / version / "bin/node", "#!/bin/sh\nexit 0\n")
        script(
            self.project / "mise-tasks/check.sh",
            '#!/bin/sh\n#MISE description="Check files"\ntouch invoked\n',
        )
        with self.unopened(self.f.install / "bin/node"):
            data = self.report()
            self.assertEqual(data, json.loads(self.invoke("status", "-J")))
            text = self.invoke("status")
        self.assertIn("26.15.0", text)
        self.assertIn("Build locally", text)
        self.assertIn("unresolved offline", text)
        self.assertNotIn("touch invoked", text)
        reference = subprocess.run(
            [rust, "status", "-J"],
            env=self.f.env,
            cwd=self.project,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=True,
            timeout=8,
        )
        expected = json.loads(reference.stdout)
        self.assertEqual(data.pop("version"), "0.1.0")
        expected.pop("version")
        self.assertEqual(data, expected)

    def test_untrusted_files_and_locks_are_listed_without_opening(self):
        self.config.write_text(f"[invalid {PRIVATE}")
        legacy = self.project / ".tool-versions"
        legacy.write_text(f"node {PRIVATE}")
        self.lock.write_text("[invalid")
        task = self.project / "mise-tasks/private.sh"
        script(task, f'#!/bin/sh\n#MISE description="{PRIVATE}"\n')
        global_file = Path(self.env["MISEBLOOD_CONFIG_DIR"]) / "config.toml"
        global_file.write_text("[invalid")
        self.env.pop("MISEBLOOD_TRUSTED_CONFIG_PATHS")
        with self.unopened(self.config, legacy, self.lock, task, global_file):
            report = self.report()
            text = self.invoke("status")
        rows = report["config_files"]
        self.assertEqual(
            [item["path"] for item in rows],
            list(map(str, [global_file, legacy, self.config, task])),
        )
        self.assertTrue(rows[0]["global"])
        self.assertTrue(all(not row["loaded"] and row["untrusted"] for row in rows))
        self.assertEqual(report["lockfiles"], [str(self.lock)])
        self.assertEqual(report["tasks"], [])
        self.assertEqual(report["tools"], [])
        self.assertIn("skipped", text)

    def test_mixed_trust_and_profile_selection(self):
        self.config.write_text("[invalid")
        nested = self.project / "sub"
        nested.mkdir()
        local = nested / "mise.toml"
        local.write_text('[env]\nLOCAL="yes"\n[tasks]\nhello="true"\n')
        profile = nested / "mise.test.toml"
        profile.write_text('[env]\nLOCAL=false\nTEST="yes"\n')
        self.env["MISEBLOOD_TRUSTED_CONFIG_PATHS"] = str(nested)
        with self.unopened(self.config):
            report = self.report("-C", nested, "-E", "test")
        files = report["config_files"]
        self.assertEqual([r["loaded"] for r in files], [False, True, True])
        self.assertEqual(report["cwd"], str(nested))
        self.assertEqual(report["env"]["names"], ["TEST"])
        self.assertEqual([r["name"] for r in report["tasks"]], ["hello"])

    def test_symlinks_hardlinks_and_special_files_never_supply_configuration(self):
        outside = self.f.root / "outside"
        outside.mkdir()
        other = outside / "mise.toml"
        other.write_text(f'[tasks]\n{PRIVATE}="true"\n')
        self.config.symlink_to(other)
        os.link(other, self.project / ".mise.toml")
        os.mkfifo(self.project / "mise.local.toml")
        (self.project / ".config").symlink_to(outside, target_is_directory=True)
        (self.project / "mise-tasks").symlink_to(outside, target_is_directory=True)
        with self.unopened(other):
            report = self.report()
        self.assertGreaterEqual(len(report["config_files"]), 4)
        self.assertTrue(all(not r["loaded"] for r in report["config_files"]))
        self.assertEqual(report["tasks"], [])

    def test_no_env_evaluation_network_include_or_command(self):
        private_file = self.project / ".env"
        private_file.write_text(f"OTHER={PRIVATE}\n")
        source = self.project / "setup.sh"
        script(source, "#!/bin/sh\ntouch invoked\n")
        self.config.write_text(
            '[env]\n_.file=".env"\n_.path=["./bin"]\n_.source="setup.sh"\n'
            '_.python.venv=".venv"\nTOKEN="{{ env.AMBIENT }}"\n'
            'NEEDED={required=true}\n[tasks]\nstatus="touch invoked"\n'
            f'[task_config]\nincludes=["https://example.invalid/{PRIVATE}"]\n'
        )
        with self.unopened(private_file, source):
            data = self.report(MISE_OFFLINE="0")
        self.assertIn("tasks_error", data)
        self.assertEqual(data["tasks"], [])
        self.assertEqual(
            data["env"],
            {
                "names": ["TOKEN"],
                "required": ["NEEDED"],
                "files": [".env"],
                "paths": ["./bin"],
                "scripts": ["setup.sh"],
                "venvs": [".venv"],
                "modules": [],
            },
        )

    def test_locked_slot_skips_unrelated_versions_and_rechecks_markers(self):
        self.config.write_text('[tools]\nnode="26"\n')
        self.lock.write_text(LOCK)
        self.f.install.mkdir(parents=True)
        # A version pinned by the lock does not need to scan this other slot.
        (self.f.install.parent / "26.18.0").mkdir()
        other = self.f.root / "cache/node/26.18.0"
        other.parent.mkdir(parents=True)
        other.symlink_to(self.f.root / "outside")
        self.assertTrue(self.report()["tools"][0]["installed"])
        marker = self.f.root / "cache/node/26.15.0/postinstall-token"
        marker.parent.mkdir(parents=True)
        marker.touch()
        self.assertFalse(self.report()["tools"][0]["installed"])
        marker.unlink()
        self.assertTrue(self.report()["tools"][0]["installed"])
        marker.parent.rmdir()
        # Keep the target outside snapshot(), which walks every fixture directory.
        outside = tempfile.TemporaryDirectory(prefix="mb-status-marker-")
        self.addCleanup(outside.cleanup)
        target = Path(outside.name)
        marker.parent.symlink_to(target, target_is_directory=True)
        with self.unopened(target):
            self.invoke("status", "--json", status=1)
        marker.parent.unlink()
        self.f.install.rmdir()
        self.f.install.symlink_to(target, target_is_directory=True)
        with self.unopened(target):
            self.assertFalse(self.report()["tools"][0]["installed"])

    def test_linked_lock_is_rejected_and_incomplete_slots_are_missing(self):
        self.config.write_text('[tools]\nnode="26"\n')
        other = self.f.root / "external.lock"
        other.write_text(LOCK)
        self.lock.symlink_to(other)
        with self.unopened(other):
            self.invoke("status", "-J", status=1)
        self.lock.unlink()
        self.lock.write_text(LOCK)
        self.f.install.mkdir(parents=True)
        marker = self.f.root / "state/incomplete-installs/node/26.15.0/incomplete"
        marker.parent.mkdir(parents=True)
        marker.touch()
        (tool,) = self.report()["tools"]
        self.assertFalse(tool["installed"])
        self.assertTrue(tool["resolved"])
        self.assertEqual(tool["version"], "26.15.0")

    def test_no_config_flags_and_safe_diagnostics(self):
        self.config.write_text(f"[{PRIVATE}")
        with self.unopened(self.config):
            self.assertEqual(self.report("--no-config")["config_files"], [])
            self.invoke("status", "--unknown", status=2)
            self.invoke("status", "-J", "--json", status=2)
        self.invoke("status", "-J", status=1)
        self.config.write_text('[tasks."build\\u001b[2J"]\ndescription="π\\nmore"\n')
        text = self.invoke("status")
        self.assertNotIn("\x1b", text)
        self.assertIn(r"build\x1b[2J", text)
        self.assertIn("π", text)
        self.assertNotIn("more", text)
        self.assertEqual(self.report()["tasks"][0]["name"], "build\x1b[2J")

    def test_saved_trust_and_declaration_precedence(self):
        self.env.pop("MISEBLOOD_TRUSTED_CONFIG_PATHS")
        self.config.write_text(
            '[settings]\nidiomatic_version_file_enable_tools = ["node"]\n'
            '[tools]\nnode = "24"\n'
        )
        script(self.f.install / "bin/node", "#!/bin/sh\nexit 0\n")
        (self.project / ".nvmrc").write_text("26\n")
        (self.project / ".tool-versions").write_text("nodejs 26\n")
        self.assertEqual(self.report()["tools"], [])
        subprocess.run(
            [self.binary, "trust"],
            env=self.env,
            cwd=self.project,
            check=True,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=6,
        )
        data = self.report()
        self.assertEqual(
            [Path(src["path"]).name for src in data["config_files"]],
            [".nvmrc", ".tool-versions", "mise.toml"],
        )
        (tool,) = data["tools"]
        self.assertEqual(tool["request"], "24")
        self.assertFalse(tool["installed"])

    def test_local_task_include_and_home_relative_tool_source(self):
        directory = Path(self.env["HOME"]) / "demo"
        directory.mkdir()
        config = directory / "mise.toml"
        config.write_text(
            '[tools]\nnode = "26"\n[task_config]\nincludes = ["./more.toml"]\n'
        )
        (directory / "more.toml").write_text('[tasks]\npreview = "touch invoked"\n')
        data = self.report(
            "-C", directory, MISEBLOOD_TRUSTED_CONFIG_PATHS=str(directory)
        )
        self.assertEqual(data["tools"][0]["source"], "~/demo/mise.toml")
        self.assertEqual(data["config_files"][0]["path"], str(config))
        self.assertEqual([task["name"] for task in data["tasks"]], ["preview"])

    def test_pipx_graph_selects_only_the_exact_slot(self):
        self.config.write_text(
            '[tool_config]\nlocked=true\n[tools]\npython="3.15.3"\n'
            '"pipx:pyflakes"="4.1.0"\n'
        )
        graph = self.project / ".mise/graph/uv.lock"
        graph.parent.mkdir(parents=True)
        graph.write_text("version = 1\nrevision = 5\n")
        label = "sha256:" + hashlib.sha256(graph.read_bytes()).hexdigest()
        self.lock.write_text(
            'lockfile_version=3\n[[tools.python]]\nversion="3.15.3"\n'
            'backend="core:python"\nspecifiers=["3.15.3"]\n'
            '[[tools."pipx:pyflakes"]]\nversion="4.1.0"\n'
            'backend="pipx:pyflakes"\nspecifiers=["4.1.0"]\n'
            f'uv={{path=".mise/graph",digest="{label}"}}\n'
        )
        installs = self.f.root / "data/installs"
        stored = installs / "pipx-pyflakes"
        (stored / "4.1.0").mkdir(parents=True)
        self.assertFalse(self.report()["tools"][1]["installed"])
        key = f"{label}\ncore:python:3.15.3:{installs}/python/3.15.3\n"
        suffix = hashlib.sha256(key.encode()).hexdigest()[:16]
        (stored / f"4.1.0~uv~{suffix}").mkdir()
        self.assertTrue(self.report()["tools"][1]["installed"])
        outside = self.f.root / "unreviewed"
        graph.rename(outside)
        graph.symlink_to(outside)
        with self.unopened(outside):
            self.invoke("status", "-J", status=1)
