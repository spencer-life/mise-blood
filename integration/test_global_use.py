"""Explicit user-level selection, isolated from all project and regular mise state."""

import fcntl
import os
import shutil
import stat
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path

from bench.workloads import Fixture, script
from integration import test_install as fixture

ROOT = Path(__file__).resolve().parents[1]
BINARY = Path(os.getenv("MISEBLOOD_BIN", ROOT / "build/miseblood")).resolve()
OLD = '# heading\n[tools]\nnode = "26.15.0" # keep\n[env]\nA = "ok"\n'
USE = ("use", "-g", "node@26")
REMOVE = ("unuse", "-g", "--no-prune", "node")


def snapshot(root, target):
    # Never read a FIFO or follow a symlink. ctime catches writes restored in place.
    skip = {target, target.parent} if target else set()
    out = {}
    for p in root.rglob("*"):
        if p not in skip:
            s = p.lstat()
            out[p] = (s.st_ino, s.st_mode, s.st_size, s.st_ctime_ns)
    return out


class FirstRun(unittest.TestCase):
    def test_install_choose_run_unpin_and_retire_with_default_directories(self):
        self.addCleanup(os.umask, os.umask(0o077))
        case = fixture.Install()
        self.addCleanup(case.doCleanups)
        case.setUp()
        case.release(fixture.tar([(fixture.NODE, fixture.PROGRAM)]))
        home = case.f.root / "new-home"
        config = home / ".config" / "miseblood"
        config.mkdir(parents=True)
        outside = case.f.root / "outside"
        outside.mkdir()
        project = case.f.project
        version = "node@1.2.3"
        data = home / ".local/share/miseblood"
        target = config / "config.toml"

        def invoke(*args, cwd=outside):
            proc = subprocess.run(
                [BINARY, *args],
                cwd=cwd,
                env={"HOME": str(home), "PATH": "/usr/bin:/bin"},
                capture_output=True,
                text=True,
                timeout=8,
            )
            self.assertEqual(proc.returncode, 0, (args, proc.stderr))
            return proc.stdout.strip()

        invoke("trust", project)
        invoke("trust", config)
        invoke("install", "--locked", "--archive", "release", cwd=project)
        invoke("use", "-g", "--dry-run", "--pin", "node@1")
        self.assertFalse(target.exists())
        invoke("use", "-g", "--pin", "node@1")
        self.assertEqual(invoke("current", "node"), "1.2.3")
        self.assertEqual(invoke("exec", "--", "node", "hello"), "tool:hello")
        invoke("unuse", "-g", "--no-prune", "node")
        self.assertNotIn("node", tomllib.loads(target.read_text()).get("tools", {}))
        saved = data / ".miseblood-removed/node/1.2.3"
        self.assertEqual(
            invoke("uninstall", "-n", version), f"would move {version} to {saved}"
        )
        self.assertEqual(invoke("uninstall", version), f"moved {version} to {saved}")
        self.assertEqual((saved / "bin/node").read_bytes(), fixture.PROGRAM)
        self.assertFalse((data / "installs/node/1.2.3").exists())
        for base in [".config", ".local/share", ".local/state", ".cache"]:
            self.assertFalse((home / base / "mise").exists())


class GlobalUse(unittest.TestCase):
    def setUp(self):
        # Group write access is rejected explicitly. Start every synthetic
        # tree private, regardless of the test runner's default permissions.
        self.addCleanup(os.umask, os.umask(0o077))
        tmp = tempfile.TemporaryDirectory(prefix="mb-global-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.fixture = Fixture(self.root, "empty")
        self.project = self.fixture.project
        self.home = Path(self.fixture.env["HOME"])
        self.directory = self.root / "native config"
        self.directory.mkdir(mode=0o700)
        self.config = self.directory / "config.toml"
        self.regular = self.root / "config/config.toml"
        self.regular.write_text("[invalid")
        (self.project / "mise.toml").write_text("[invalid")
        (self.project / "mise.lock").write_text("[invalid")
        self.env = self.fixture.env | {
            "MISEBLOOD_CONFIG_DIR": str(self.directory),
            "MISEBLOOD_TRUSTED_CONFIG_PATHS": str(self.directory),
            "MISEBLOOD_SYSTEM_CONFIG_DIR": str(self.root / "system"),
            "MISEBLOOD_DATA_DIR": str(self.root / "native-data"),
            "MISEBLOOD_STATE_DIR": str(self.root / "native-state"),
            "MISEBLOOD_CACHE_DIR": str(self.root / "native-cache"),
            "MISEBLOOD_FALLBACK": str(self.root / "bin/mise"),
        }
        for name in ("node/26.15.0", "node/26.18.0", "python/3.13.7"):
            self.install(name)
        script(self.root / "bin/mise", "#!/bin/sh\ntouch delegated; exit 7\n")

    def install(self, name):
        path = self.root / "native-data/installs" / name / "bin" / name.split("/")[0]
        script(path, "#!/bin/sh\ntouch unexpected; exit 8\n")
        return path

    def call(self, *args, status=0, target=None, **env):
        before = snapshot(self.root, target)
        p = subprocess.run(
            [BINARY, *args],
            env=self.env | env,
            cwd=self.project,
            stdin=subprocess.DEVNULL,
            text=True,
            capture_output=True,
            timeout=8,
        )
        self.assertEqual(before, snapshot(self.root, target), (args, p.stderr))
        if status is None:
            self.assertIn(p.returncode, (1, 2), (args, p.stdout, p.stderr))
            self.assertTrue(p.stderr)
            self.assertEqual(p.stdout, "")
        else:
            self.assertEqual(p.returncode, status, (args, p.stdout, p.stderr))
        return p

    def test_isolated_rust_comparison(self):
        executable = shutil.which(os.getenv("MISE_ORIGINAL_BIN", "mise"))
        if not executable:
            raise FileNotFoundError("Set MISE_ORIGINAL_BIN to the Rust mise executable")
        rust = Path(executable).resolve()
        self.assertFalse(rust.samefile(BINARY))
        ref = Fixture(self.root / "reference", "empty")
        dest = ref.root / "config/config.toml"
        for version in ("26.15.0", "26.18.0"):
            exe = ref.root / f"data/installs/node/{version}/bin/node"
            exe.parent.mkdir(parents=True)
            shutil.copy2("/usr/bin/true", exe)
        for args in (
            USE,
            (*USE, "--pin"),
            (*USE, "--dry-run"),
            (*USE, "--dry-run-code"),
            ("use", "--global", "--fuzzy", "node@26.15.0"),
            REMOVE,
            ("unuse", "-g", "--no-prune", "node@26.15.0"),
        ):
            with self.subTest(args=args):
                self.config.write_text(OLD)
                dest.write_text(OLD)
                result = subprocess.run(
                    [rust, *args],
                    cwd=ref.project,
                    env=ref.env,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
                code = int("--dry-run-code" in args)
                self.assertEqual(result.returncode, code, result.stderr)
                preview = any(a.startswith("--dry-run") for a in args)
                native = self.call(
                    *args, status=code, target=None if preview else self.config
                )
                self.assertEqual(self.config.read_bytes(), dest.read_bytes())
                self.assertEqual(
                    native.stdout,
                    result.stdout.replace("mise ", "miseblood ", 1).replace(
                        str(dest), str(self.config)
                    ),
                )
                if preview:
                    self.assertIn("already installed", native.stderr)

    def test_uses_only_global_settings_and_never_executes_a_tool(self):
        self.config.write_text(OLD + "[settings]\npin = true\n")
        self.config.chmod(0o640)
        (self.project / "mise.toml").write_text(
            '[settings]\npin = false\n[hooks]\npostinstall = "touch unexpected"\n'
            '[env]\nMISEBLOOD_TOOL_NODE = "26.15.0"\n'
        )
        p = self.call(
            "-C",
            str(self.project),
            "-g",
            "use",
            "node@26",
            "python@3",
            target=self.config,
        )
        self.assertIn(str(self.config), p.stdout)
        self.assertEqual(stat.S_IMODE(self.config.stat().st_mode), 0o640)
        text = self.config.read_text()
        self.assertIn('node = "26.18.0" # keep', text)
        self.assertEqual(
            tomllib.loads(text)["tools"], {"node": "26.18.0", "python": "3.13.7"}
        )
        self.call(*USE, "--fuzzy", "--quiet", target=self.config)
        self.assertIn('node = "26" # keep', self.config.read_text())
        self.call("unuse", "--global", "--no-prune", "node@26.15.0")
        self.call("--global", "unuse", "--no-prune", "node@26", target=self.config)
        self.assertEqual(
            tomllib.loads(self.config.read_text())["tools"], {"python": "3.13.7"}
        )

    def test_default_home_and_xdg_targets_are_private(self):
        del self.env["MISEBLOOD_CONFIG_DIR"]
        (self.project / "mise.toml").unlink()
        (self.project / "mise.lock").unlink()
        for base in (self.home / ".config", self.root / "other xdg"):
            if not base.is_relative_to(self.home):
                self.env["XDG_CONFIG_HOME"] = str(base)
            directory = base / "miseblood"
            target = directory / "config.toml"
            self.env["MISEBLOOD_TRUSTED_CONFIG_PATHS"] = str(directory)
            self.call(*USE, status=None)
            directory.mkdir(parents=True, mode=0o700)
            self.call(*USE, target=target)
            self.assertEqual(target.read_text(), '[tools]\nnode = "26"\n')
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
            self.call(*USE)
            self.assertEqual(self.call("current", "node").stdout, "26.18.0\n")
            self.call(*REMOVE, target=target)
            self.assertEqual(self.call("current", "node").stdout, "")

    def test_exact_approval_only_and_replacement_revokes_saved_grant(self):
        for path in ("", self.project, self.root, "/", f"{self.directory}:relative"):
            self.call(
                *USE,
                status=None,
                MISEBLOOD_TRUSTED_CONFIG_PATHS=str(path),
                MISE_TRUSTED_CONFIG_PATHS=str(self.directory),
            )
        del self.env["MISEBLOOD_TRUSTED_CONFIG_PATHS"]
        self.call(*USE, status=None)
        subprocess.run(
            [BINARY, "trust", self.directory],
            cwd=self.project,
            env=self.env,
            check=True,
            capture_output=True,
            timeout=8,
        )
        self.call(*USE, target=self.config)
        self.call(*REMOVE, status=None, MISEBLOOD_TRUSTED_CONFIG_PATHS="")
        self.directory.rename(self.root / "old")
        self.directory.mkdir(mode=0o700)
        self.call(*USE, status=None)

    def test_missing_failed_or_wrong_installs_do_not_trigger_installation(self):
        self.config.write_text(OLD)
        script(self.root / "data/installs/node/27.1.0/bin/node", "#!/bin/sh\nexit 0\n")
        preview = self.call("use", "-g", "-n", "node@27", MISE_OFFLINE="0")
        self.assertIn("requires installation first", preview.stderr)
        self.call("use", "-g", "python@3", "node@27", status=None, MISE_OFFLINE="0")
        exe = self.install("node/27.1.0")
        marker = self.root / "native-state/incomplete-installs/node/27.1.0/incomplete"
        marker.parent.mkdir(parents=True)
        marker.touch()
        self.call("use", "-g", "node@27.1.0", status=None)
        marker.unlink()
        exe.unlink()
        exe.symlink_to(self.root / "data/installs/node/27.1.0/bin/node")
        self.call("use", "-g", "node@27", status=None)

    def test_refuses_conflicting_options_scope_and_target_overrides(self):
        self.config.write_text(OLD)
        for args in (
            ("unuse", "-g", "node"),
            ("--no-config", *USE),
            ("-l", *USE),
            ("--global", *USE),
            (*USE, "--pin", "--fuzzy"),
            (*USE, "--force"),
            (*USE, "--path", "elsewhere"),
            (*USE, "node@21"),
            ("use", "-g", "node@latest"),
            ("use", "-g", "npm:demo@2"),
            ("use", "-g", "node@path:."),
        ):
            with self.subTest(args=args):
                self.call(*args, status=None)
        for key, value in {
            "MISEBLOOD_USE_MISE_DIRS": "1",
            "MISEBLOOD_TOOL_NODE": "26.15.0",
            "MISE_PROFILE": "dev",
            "MISEBLOOD_GLOBAL_CONFIG_FILE": str(self.regular),
            "MISE_GLOBAL_CONFIG_FILE": str(self.config),
            "MISEBLOOD_INSTALLS_DIR": str(self.root / "data/installs"),
            "MISE_WRITE_TARGETS_TOOLS": "global",
            "MISE_OVERRIDE_CONFIG_FILENAMES": "other",
            "MISE_LOCKED": "1",
            "MISE_AUTO_ENV": "1",
            "MISEBLOOD_DATA_DIR": "relative",
            "MISEBLOOD_CONFIG_DIR": b"\xff",
        }.items():
            with self.subTest(key=key):
                for args in (USE, REMOVE):
                    self.call(*args, status=None, **{key: value})

    def test_refuses_regular_config_roots_and_aliases(self):
        self.regular.write_text(OLD)
        for root in (
            self.regular.parent,
            self.project,
            self.home / ".config/mise",
            self.root / "xdg/mise",
        ):
            root.mkdir(parents=True, exist_ok=True)
            self.call(
                *USE,
                status=None,
                MISEBLOOD_CONFIG_DIR=str(root),
                MISEBLOOD_TRUSTED_CONFIG_PATHS=str(root),
                XDG_CONFIG_HOME=str(self.root / "xdg"),
            )
        alias = self.root / "alias"
        alias.symlink_to(self.directory)
        self.call(
            *USE,
            status=None,
            MISEBLOOD_CONFIG_DIR=str(alias),
            MISEBLOOD_TRUSTED_CONFIG_PATHS=str(alias),
        )
        self.call(*USE, status=None, MISE_CONFIG_DIR=str(alias))
        self.call(*USE, status=None, MISEBLOOD_TOOL_NODE=b"\xff")
        fragment = self.regular.parent / "conf.d"
        fragment.symlink_to(self.directory)
        self.call(*USE, status=None)
        fragment.unlink()
        fragment.mkdir()
        linked = fragment / "personal.toml"
        linked.symlink_to(self.config)
        self.call(*USE, status=None)
        linked.unlink()
        self.regular.unlink()
        self.regular.symlink_to(self.config)
        self.call(*USE, status=None)

    def test_refuses_links_special_files_busy_and_writable_targets(self):
        self.config.symlink_to(self.regular)
        self.call(*USE, status=None)
        self.config.unlink()
        os.mkfifo(self.config)
        self.call(*USE, status=None)
        self.config.unlink()
        self.config.write_text(OLD)
        alias = self.root / "link"
        os.link(self.config, alias)
        self.call(*REMOVE, status=None)
        alias.unlink()
        for mode in (0o400, 0o660, 0o4660):
            self.config.chmod(mode)
            self.call(*REMOVE, status=None)
        self.config.chmod(0o600)
        fd = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            self.call(*REMOVE, status=None)
        finally:
            os.close(fd)
        self.directory.chmod(0o770)
        self.call(*REMOVE, status=None)

    def test_refuses_alternate_layers_and_unsupported_configuration(self):
        self.config.write_text(OLD)
        for name in (
            "config.local.toml",
            "mise.toml",
            "miserc.toml",
            "mise.lock",
            "conf.d",
            "../system/config.toml",
        ):
            path = self.directory / name
            path.parent.mkdir(exist_ok=True)
            path.write_text("[invalid")
            self.call(*USE, status=None)
            self.call(*REMOVE, status=None)
            path.unlink()
        for content in (
            "[invalid",
            '[hooks]\npostinstall="touch unexpected"\n',
            '[tools]\nnode = ["26","25"]\n',
            "[alias.node]\nversions = {}\n",
            "[settings]\nverify_installs = true\n",
        ):
            self.config.write_text(content)
            self.call(*USE, status=None)
            self.call(*REMOVE, status=None)

    def test_option_values_cannot_consume_scope_or_preview(self):
        for flag in (
            "-n",
            "--dry-run",
            "--dry-run-code",
            "-g",
            "--global",
            "-l",
            "--local",
            "--force",
            "--json",
        ):
            with self.subTest(flag=flag):
                (self.project / flag).mkdir()
                self.call("-C", flag, *USE, status=None)
                self.call("--cd", flag, "-C", ".", *USE, status=None)
        self.call("-C", "./-n", *USE, target=self.config)

    def test_rejects_inactive_profiles_fragment_links_and_non_utf8_names(self):
        for root in (
            self.regular.parent,
            self.home / ".config/mise",
            Path(self.env["MISE_SYSTEM_CONFIG_DIR"]),
        ):
            for name in (
                "config.override.toml",
                "config.dev.toml",
                "config.dev.override.toml",
                "mise.dev.toml",
                "config.prod.eu.local.toml",
                "conf.d/web.dev.local.toml",
                "conf.d/child/mise.dev.toml",
                "conf.d/child/mise.prod.eu.local.toml",
                os.fsdecode(b"conf.d/\xff.toml"),
            ):
                with self.subTest(root=root, name=name):
                    link = root / name
                    link.parent.mkdir(parents=True, exist_ok=True)
                    link.symlink_to(self.config)
                    self.call(*USE, status=None)
                    link.unlink()
        legacy = self.home / ".tool-versions"
        legacy.symlink_to(self.config)
        self.call(*USE, status=None)
        legacy.unlink()
        self.call(*USE, target=self.config)

    def test_rejects_projects_and_either_clients_stores_as_config_directories(self):
        def refuse(path, **env):
            path.mkdir(parents=True, exist_ok=True)
            self.call(
                *USE,
                status=None,
                MISEBLOOD_CONFIG_DIR=str(path),
                MISEBLOOD_TRUSTED_CONFIG_PATHS=str(path),
                **env,
            )

        for key in (
            "MISE_DATA_DIR",
            "MISE_INSTALLS_DIR",
            "MISE_SHIMS_DIR",
            "MISE_STATE_DIR",
            "MISE_CACHE_DIR",
            "MISE_SYSTEM_INSTALLS_DIR",
            "MISEBLOOD_SHIMS_DIR",
        ):
            with self.subTest(key=key):
                root = self.root / key
                refuse(root / "installs/node/1.2.3", **{key: str(root)})
        for name in ("mise/conf.d", ".mise/conf.d", ".config/mise/conf.d"):
            refuse(self.project / name)
        for key, name in (
            ("XDG_DATA_HOME", ".local/share"),
            ("XDG_STATE_HOME", ".local/state"),
            ("XDG_CACHE_HOME", ".cache"),
        ):
            root = self.root / key
            refuse(self.home / name / "mise/child", **{key: str(root)})
            refuse(root / "mise/child", **{key: str(root)})

    def test_unsafe_first_program_and_writable_store_cannot_be_selected(self):
        program = self.install("deno/2.0.0")
        fallback = program.parents[1] / ".deno/bin/deno"
        script(fallback, "#!/bin/sh\nexit 8\n")
        program.unlink()
        program.symlink_to(self.root / "bin/mise")
        self.call("use", "-g", "deno@2.0.0", status=None)
        program.unlink()
        program.symlink_to(fallback)
        self.call("use", "-g", "deno@2.0.0", target=self.config)
        # The extra search directory can redirect unrelated commands even
        # when the primary program is safe and wins the first PATH match.
        program.unlink()
        script(program, "#!/bin/sh\nexit 8\n")
        fallback.parent.rename(fallback.parent.with_name("saved"))
        fallback.parent.symlink_to(self.root / "bin")
        self.call("use", "-g", "deno@2.0.0", status=None)
        node = self.install("node/26.18.0")
        for path in (node, *node.parents[:5]):
            with self.subTest(path=path):
                mode = stat.S_IMODE(path.stat().st_mode)
                path.chmod(0o777)
                self.call(*USE, status=None)
                path.chmod(mode)
        self.call(*USE, target=self.config)

    def test_literal_prefix_and_latest_removal(self):
        for request, spec in (("node@prefix:26", "prefix:26"), ("node", "latest")):
            self.call("use", "-g", request, target=self.config)
            self.assertEqual(
                tomllib.loads(self.config.read_text())["tools"], {"node": spec}
            )
            self.call("unuse", "-g", "--no-prune", f"node@{spec}", target=self.config)
            self.assertEqual(self.config.read_text(), "")

    def test_local_overrides_work_with_plain_approved_global_defaults_only(self):
        local = self.project / "mise.toml"
        local.unlink()
        (self.project / "mise.lock").unlink()
        self.env["MISEBLOOD_TRUSTED_CONFIG_PATHS"] = f"{self.directory}:{self.project}"
        self.call("use", "node@26.15.0", target=local)
        self.call(*USE, "--pin", target=self.config)
        self.assertEqual(self.call("current", "node").stdout, "26.15.0\n")
        self.call("unuse", "--no-prune", "node", target=local)
        self.assertEqual(self.call("current", "node").stdout, "26.18.0\n")
        self.call("use", "node@26.15.0", target=local)
        self.call("use", "node@27", MISE_OFFLINE="0", status=None)
        self.call(*REMOVE, target=self.config)
        self.call("unuse", "--no-prune", "node", target=local)
        for approved in (self.project, self.directory):
            self.call(
                "use",
                "node@26",
                MISEBLOOD_TRUSTED_CONFIG_PATHS=str(approved),
                status=None,
            )
        for extra in (
            "[hooks]\npostinstall='touch should-not-run'\n",
            "[settings]\npin=true\n",
            "[env]\nCUSTOM='value'\n",
            "[tools]\nnode=['26']\n",
        ):
            self.config.write_text(extra)
            self.call("use", "node@26", status=None)
