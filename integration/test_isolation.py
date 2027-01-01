"""A standalone invocation must leave a neighboring regular mise intact."""

import hashlib
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from bench.workloads import script
from integration.test_install import NODE, PROGRAM, URL, tar

ROOT = Path(__file__).resolve().parents[1]
BINARY = Path(os.getenv("MISEBLOOD_BIN", ROOT / "build/miseblood")).resolve()
SCOPES = ("CONFIG", "CACHE", "DATA", "STATE")
SHARED = {"MISEBLOOD_USE_MISE_DIRS": "1"}
LOCK = """lockfile_version = 3
[[tools.node]]
version = "1.2.3"
backend = "core:node"
specifiers = ["1"]
"""


def write(path, contents):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(contents)


def snapshot(root):
    result = {}
    for path in root.rglob("*"):
        info = path.lstat()
        data = path.read_bytes() if path.is_file() else None
        result[path.relative_to(root)] = (
            info.st_ino,
            info.st_mode,
            info.st_mtime_ns,
            data,
        )
    return result


class StandaloneStorage(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="mb-isolation-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.home = self.root / "home"
        self.project = self.home / "work/project"
        self.regular = self.root / "regular"
        self.mise = self.root / "bin/mise"
        self.trusted = {"MISEBLOOD_TRUSTED_CONFIG_PATHS": str(self.project)}
        self.env = {
            "HOME": str(self.home),
            "TMPDIR": str(self.root),
            "PATH": f"{self.mise.parent}:/usr/bin:/bin",
            "LANG": "C.UTF-8",
            "NO_COLOR": "1",
            "BLOOD_SHIM_OFF": "1",
            "MISE_OFFLINE": "1",
            "MISE_AUTO_INSTALL": "0",
            "MISE_CEILING_PATHS": str(self.root),
            "MISE_SYSTEM_CONFIG_DIR": str(self.regular / "system"),
            "MISEBLOOD_SYSTEM_CONFIG_DIR": str(self.root / "system"),
            "MISE_TRUSTED_CONFIG_PATHS": str(self.home),
        }
        self.native = {}
        for key in SCOPES:
            xdg = self.root / "xdg home" / key.lower()
            self.env[f"XDG_{key}_HOME"] = str(xdg)
            self.native[key] = xdg / "miseblood"
            other = self.regular / key.lower()
            self.env[f"MISE_{key}_DIR"] = str(other)
            write(other / "sentinel", f"regular {key}\n")
        write(self.project / "mise.toml", '[tasks]\nprobe = "echo project"\n')

    def call(self, *args, status=0, **env):
        proc = subprocess.run(
            [BINARY, *args],
            cwd=self.project,
            env=self.env | env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=8,
        )
        self.assertEqual(proc.returncode, status, (args, proc.stdout, proc.stderr))
        return proc.stdout

    def test_dirs_is_read_only_and_needs_no_working_project(self):
        write(self.project / "mise.toml", "[not valid")
        before = snapshot(self.root)
        private = json.loads(self.call("dirs", "--json"))
        self.assertEqual(private["schema_version"], 1)
        self.assertFalse(private["use_mise_dirs"])
        for key in SCOPES:
            self.assertEqual(Path(private[key.lower()]), self.native[key])
        self.assertEqual(Path(private["installs"]), self.native["DATA"] / "installs")
        self.assertEqual(Path(private["shims"]), self.native["DATA"] / "shims")
        self.assertEqual(
            Path(private["trust_file"]), self.native["STATE"] / "trusted.json"
        )
        self.assertEqual(
            Path(private["task_history"]), self.native["STATE"] / "task-history"
        )
        custom = self.root / "other"
        shared = json.loads(
            self.call("dirs", "--json", **SHARED, MISEBLOOD_DATA_DIR=str(custom))
        )
        self.assertTrue(shared["use_mise_dirs"])
        self.assertEqual(Path(shared["config"]), self.regular / "config")
        self.assertEqual(Path(shared["data"]), custom)
        self.assertEqual(Path(shared["state"]), self.regular / "state")
        for key in ("config", "data", "installs", "state", "cache", "shims"):
            self.assertIn(f"{key}\t{private[key]}\n", self.call("dirs"))
        self.call("dirs", "--invalid", status=1)
        self.assertEqual(snapshot(self.root), before)

    def test_home_walk_distinguishes_regular_config_from_project_files(self):
        # Discovery reaches HOME. The same relative path is valid in a project.
        regular = self.home / ".config/mise"
        write(regular / "config.toml", '[tasks]\nforeign = "true"\n')
        write(regular / "mise.toml", '[env]\nRETAIN = "yes"\n')
        write(regular / "conf.d/ignored.toml", "[invalid")
        script(regular / "tasks/foreign-file", "#!/bin/sh\nexit 9\n")
        write(self.project / ".config/mise/config.toml", '[tasks]\nlocal = "true"\n')
        config = self.native["CONFIG"]
        write(config.with_name("mise") / "config.toml", '[tasks]\nregular = "true"\n')
        write(config / "config.toml", '[tasks]\nxdg = "true"\n')
        write(self.home / ".config/miseblood/config.toml", '[tasks]\nhome = "true"\n')
        original = snapshot(regular)
        del self.env["MISE_CONFIG_DIR"]
        for selected in ("xdg", "home"):
            with self.subTest(selected=selected):
                self.assertCountEqual(
                    self.call("tasks", "--name-only").splitlines(),
                    [selected, "local", "probe"],
                )
                self.assertEqual(
                    self.call("tasks", "-g", "--name-only"), selected + "\n"
                )
                self.assertCountEqual(
                    self.call("tasks", "-l", "--name-only").splitlines(),
                    ["local", "probe"],
                )
            self.env.pop("XDG_CONFIG_HOME", None)
        self.assertEqual(self.call("-C", regular, "tasks", "--name-only"), "home\n")
        self.call(
            "-C",
            regular,
            "set",
            "RETAIN=no",
            status=1,
            MISEBLOOD_TRUSTED_CONFIG_PATHS=str(regular),
        )
        self.assertEqual(snapshot(regular), original)

    def test_storage_opt_in_never_imports_regular_trust(self):
        original = snapshot(self.regular)
        for mode in ({}, SHARED):
            with self.subTest(mode=mode):
                self.assertTrue(
                    self.call("trust", "--show", **mode).startswith("untrusted:")
                )
                self.call("run", "-q", "probe", status=1, **mode)
        self.call("trust")
        self.assertEqual(self.call("run", "-q", "probe"), "project\n")
        self.call("run", "-q", "probe", status=1, MISEBLOOD_TRUSTED_CONFIG_PATHS="")
        summary = ("tasks", "history", "--summary", "--json")
        (row,) = json.loads(self.call(*summary))
        self.assertEqual((row["task"], row["runs"]), ("probe", 1))
        self.assertTrue(any(self.native["STATE"].rglob("*.json")))
        other = {"MISEBLOOD_STATE_DIR": str(self.root / "other-state")}
        self.call("run", "-q", "probe", status=1, **other)
        self.assertEqual(json.loads(self.call(*summary, **other, **self.trusted)), [])
        self.call("untrust")
        self.call("run", "-q", "probe", status=1)
        self.assertEqual(snapshot(self.regular), original)

    def test_matching_project_pin_uses_only_the_selected_store(self):
        write(self.project / "mise.toml", '[tools]\nnode = "1"\n')
        write(self.project / "mise.lock", LOCK)
        custom = self.root / "custom"
        explicit = SHARED | {
            "MISEBLOOD_CONFIG_DIR": str(custom / "config"),
            "MISEBLOOD_DATA_DIR": str(custom / "data"),
            "MISEBLOOD_INSTALLS_DIR": str(custom / "slots"),
        }
        stores = [
            ("native", self.native["CONFIG"], self.native["DATA"] / "installs", {}),
            (
                "regular",
                self.regular / "config",
                self.regular / "data/installs",
                SHARED,
            ),
            ("custom", custom / "config", custom / "slots", explicit),
        ]
        for name, config, slots, _ in stores:
            write(config / "config.toml", f'[tasks]\n{name} = "true"\n')
            script(slots / "node/1.2.3/bin/node", f"#!/bin/sh\necho {name}\n")
            script(slots / "node/1.9.0/bin/node", "#!/bin/sh\nexit 9\n")
        self.env["MISE_INSTALLS_DIR"] = str(self.regular / "data/installs")
        original = snapshot(self.regular)
        self.env["MISEBLOOD_TRUSTED_CONFIG_PATHS"] = str(self.root)
        for name, _, slots, mode in stores:
            with self.subTest(name=name):
                self.assertEqual(
                    self.call("tasks", "-g", "--name-only", **mode), name + "\n"
                )
                self.assertEqual(self.call("current", "node", **mode), "1.2.3\n")
                self.assertEqual(
                    self.call("which", "node", **mode), f"{slots}/node/1.2.3/bin/node\n"
                )
                self.assertEqual(self.call("exec", "--", "node", **mode), name + "\n")
        self.assertEqual(snapshot(self.regular), original)

    def test_offline_install_keeps_the_regular_store_untouched(self):
        archive = tar([(NODE, PROGRAM)])
        digest = hashlib.sha256(archive).hexdigest()
        (self.project / "release").write_bytes(archive)
        write(self.project / "mise.toml", '[tools]\nnode = "1"\n')
        write(
            self.project / "mise.lock",
            LOCK
            + (
                f'[tools.node."platforms.linux-x64"]\nurl = "{URL}"\n'
                f'checksum = "sha256:{digest}"\n'
            ),
        )
        before = snapshot(self.regular), snapshot(self.project)
        self.call("install", "--locked", "--archive", "release", **self.trusted)
        self.assertEqual(
            self.call("exec", "--", "node", "ok", **self.trusted), "tool:ok\n"
        )
        program = self.native["DATA"] / "installs/node/1.2.3/bin/node"
        self.assertEqual(program.read_bytes(), PROGRAM)
        self.assertTrue(any(self.native["CACHE"].iterdir()))
        self.assertEqual((snapshot(self.regular), snapshot(self.project)), before)

    def test_explicit_directories_take_priority_for_writes(self):
        custom = self.root / "custom"
        self.env.update(SHARED)
        for key in SCOPES:
            directory = custom / key.lower()
            directory.mkdir(parents=True)
            self.env[f"MISEBLOOD_{key}_DIR"] = str(directory)
        vendor = self.project / "vendor"
        script(vendor / "bin/node", "#!/bin/sh\nexit 0\n")
        original = snapshot(self.regular)
        self.call("trust")
        self.call("link", "node@1.2.3", "./vendor")
        self.assertEqual(self.call("run", "-q", "probe"), "project\n")
        self.assertEqual((custom / "data/installs/node/1.2.3").readlink(), vendor)
        self.assertTrue(any((custom / "cache").iterdir()))
        self.assertTrue(any((custom / "state").rglob("*.json")))
        self.assertEqual(snapshot(self.regular), original)

    def test_shim_selection_preserves_regular_cli_and_path(self):
        script(self.mise, "#!/bin/sh\nexit 37\n")
        shared = self.regular / "shims"
        self.env["MISE_SHIMS_DIR"] = str(shared)
        custom = self.root / "other shims"
        for shims, mode in [
            (self.native["DATA"] / "shims", {}),
            (shared, SHARED),
            (custom, SHARED | {"MISEBLOOD_SHIMS_DIR": str(custom)}),
        ]:
            with self.subTest(shims=shims):
                script(shims / "probe-shim", "#!/bin/sh\necho ready\n")
                on = self.call("activate", "bash", "--shims", **mode)
                off = self.call("deactivate", "bash", **mode)
                result = subprocess.run(
                    [
                        "/bin/bash",
                        "--noprofile",
                        "--norc",
                        "-ec",
                        'eval "$1"; command -v probe-shim; probe-shim; '
                        'command -v mise; eval "$2"; printf "%s\\n" "$PATH"',
                        "isolated",
                        on,
                        off,
                    ],
                    cwd=self.project,
                    env=self.env | mode,
                    text=True,
                    capture_output=True,
                    timeout=8,
                    check=True,
                )
                self.assertEqual(
                    result.stdout.splitlines(),
                    [f"{shims}/probe-shim", "ready", str(self.mise), self.env["PATH"]],
                )

    def test_regular_child_environment_and_program_failures(self):
        script(self.mise, '#!/bin/sh\necho "$MISE_DATA_DIR"\nexit 37\n')
        write(self.project / "mise.toml", '[tasks]\nchild = "mise"\n')
        self.env["MISEBLOOD_FALLBACK"] = str(self.mise)
        for args in [
            ("exec", "--", "mise"),
            ("run", "-q", "child"),
            ("--upstream", "--version"),
        ]:
            self.assertEqual(
                self.call(*args, status=37, **self.trusted),
                self.env["MISE_DATA_DIR"] + "\n",
            )
        self.call("exec", "--", "no-such-isolation-program", status=127, **self.trusted)
        self.call(
            "--upstream",
            "--version",
            status=126,
            MISEBLOOD_FALLBACK=str(self.root / "absent"),
        )
