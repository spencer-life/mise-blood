"""Upgrade temporary installations without global state, tool execution or a network."""

import fcntl
import os
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path

from bench.workloads import script

ROOT = Path(__file__).resolve().parents[1]
BINARY = Path(os.getenv("MISEBLOOD_BIN", ROOT / "build/miseblood")).resolve()
OLD = '# note\n[tools]\nnode = "24" # keep\n'
LOCK = """# reviewed
lockfile_version = 5

[[tools.python]]
version = "3.13.18"
backend = "core:python"
specifiers = ["3.13"]

[tools.python."platforms.linux-x64"]
checksum = "sha256:ff74eb4cbfedf13968cb04545b4626bbcd1c05bf976f7dbaa625cb5143ef44b7"
url = "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.13.18+20261215-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz"

[[tools.node]]
version = "24.15.1" # preserve
backend = "core:node"
specifiers = ["24"]
"""


class Apply(unittest.TestCase):
    def setUp(self):
        self.addCleanup(os.umask, os.umask(0o077))
        tmp = tempfile.TemporaryDirectory(prefix="mb-upgrade-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.project = self.root / "project"
        self.project.mkdir()
        self.config = self.project / "mise.toml"
        self.lock = self.project / "mise.lock"
        self.global_dir = self.root / "config"
        self.global_config = self.global_dir / "config.toml"
        self.data = self.root / "data"
        self.cache = self.root / "cache"
        self.state = self.root / "state"
        self.env = {
            "PATH": "/usr/bin:/bin",
            "NO_COLOR": "1",
            "MISE_OFFLINE": "1",
            "MISEBLOOD_CEILING_PATHS": str(self.root),
            "MISEBLOOD_TRUSTED_CONFIG_PATHS": f"{self.project}:{self.global_dir}",
        }
        for key in ("home", "config", "state", "data", "cache", "system_config"):
            directory = self.root / key
            directory.mkdir()
            name = "HOME" if key == "home" else f"MISEBLOOD_{key.upper()}_DIR"
            self.env[name] = str(directory)
        for version in ("24.15.1", "26.18.1"):
            self.install("node", version)
        for version in ("3.13.18", "3.14.11"):
            self.install("python", version)
        self.config.write_text(OLD)

    def install(self, tool, version):
        target = self.data / "installs" / tool / version / "bin" / tool
        script(target, "#!/bin/sh\ntouch executed; exit 7\n")
        return target

    def invoke(self, *args, status=0, **env):
        p = subprocess.run(
            [BINARY, *args],
            cwd=self.project,
            env=self.env | env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertFalse((self.project / "executed").exists())
        if status is None:
            self.assertIn(p.returncode, (1, 2), (args, p.stdout, p.stderr))
            self.assertTrue(p.stderr)
            self.assertEqual(p.stdout, "")
        else:
            self.assertEqual(p.returncode, status, (args, p.stdout, p.stderr))
        return p

    def upgrade(self, *args, **kw):
        return self.invoke("upgrade", "--installed", "--no-prune", *args, **kw)

    def test_precision_preserved_and_selection_matches(self):
        for request, expected in [
            ('"24"', "26"),
            ('"24.15"', "26.18"),
            ('"24.15.1"', "26.18.1"),
            (
                '{version="24",auto_update="7d"}',
                {"version": "26", "auto_update": "7d"},
            ),
            ('{prefix="24", os=["linux"]}', {"prefix": "26", "os": ["linux"]}),
            (
                '{version="24",minimum_release_age="0s",bump=true}',
                {"version": "26", "minimum_release_age": "0s", "bump": True},
            ),
        ]:
            with self.subTest(request=request):
                self.config.write_text(OLD.replace('"24"', request))
                self.upgrade("--bump")
                text = self.config.read_text()
                self.assertEqual(tomllib.loads(text)["tools"]["node"], expected)
                self.assertIn("# keep\n", text)
                self.assertTrue(text.startswith("# note\n"))
                self.assertEqual(self.invoke("current", "node").stdout, "26.18.1\n")
                before = self.config.stat()
                self.upgrade("--bump")
                self.assertEqual(before.st_ctime_ns, self.config.stat().st_ctime_ns)
                self.assertFalse(self.lock.exists())

    def test_explicit_updates_pin_and_prune_policy(self):
        self.upgrade("node@26", "-b")
        self.assertEqual(self.config.read_text(), OLD.replace("24", "26"))
        self.config.write_text(OLD)
        self.upgrade("node@26", "-b", "--pin")
        self.assertEqual(self.config.read_text(), OLD.replace("24", "26.18.1"))
        self.config.write_text(OLD)
        self.upgrade("-b", "--exclude", "node")
        self.assertEqual(self.config.read_text(), OLD)
        self.upgrade("--bump", "--pin", "-q")
        self.assertEqual(self.config.read_text(), OLD.replace("24", "26.18.1"))
        self.assertTrue((self.data / "installs/node/24.15.1").is_dir())
        self.config.write_text('[tools]\nnode={version="24",bump=false}\n')
        self.upgrade("--bump")
        self.assertIn('"24"', self.config.read_text())
        self.upgrade("--bump", "node")
        self.assertIn('"26"', self.config.read_text())

    def test_locked_upgrade_rebinds_without_reformatting_other_tools(self):
        self.config.write_text(OLD + 'python="3.13"\n')
        self.lock.write_text(LOCK)
        self.upgrade("-b", "python", MISE_LOCKED="1")
        self.assertEqual(self.config.read_text(), OLD + 'python="3.14"\n')
        result = self.lock.read_text()
        self.assertTrue(result.startswith("# reviewed\n"))
        self.assertTrue(result.endswith(LOCK[LOCK.index("[[tools.node]]") :]))
        pin = tomllib.loads(result)["tools"]["python"][0]
        self.assertEqual(pin["version"], "3.14.11")
        self.assertEqual(pin["specifiers"], ["3.14"])
        self.assertIn("3.14.11", pin["platforms.linux-x64"]["url"])
        self.assertEqual(
            pin["platforms.linux-x64"]["checksum"],
            "sha256:af8720bd1e0d71d84f3da6cbf0d8ac93fc1bc381e868f173c880a3f134bd0b19",
        )
        self.assertEqual(
            self.invoke("current", "python", MISE_LOCKED="1").stdout, "3.14.11\n"
        )

    def test_refresh_with_no_config_change_and_generate_when_requested(self):
        text = '[tools]\npython="latest"\n'
        self.config.write_text(text)
        self.lock.write_text(LOCK.replace('["3.13"]', '["latest"]'))
        before = self.config.stat()
        self.upgrade(MISE_LOCKED="1")
        self.assertIn("3.14.11", self.lock.read_text())
        self.assertEqual(before.st_ctime_ns, self.config.stat().st_ctime_ns)
        self.lock.unlink()
        self.config.write_text('[tools]\npython="3.13"\n')
        self.upgrade("-b", MISE_LOCKFILE="true")
        self.assertIn("3.14.11", self.lock.read_text())
        self.assertIn('specifiers = ["3.14"]', self.lock.read_text())

    def test_upgrade_refreshes_all_existing_platforms_with_verified_builds(self):
        self.config.write_text('[tools]\npython="3.13.18"\n')
        platforms = ["linux-x64", "macos-arm64", "windows-x64"]
        self.invoke("lock", "python", "--platform", ",".join(platforms))
        previous = tomllib.loads(self.lock.read_text())["tools"]["python"][0]
        self.upgrade("-b", MISE_LOCKED="1")
        after = tomllib.loads(self.lock.read_text())["tools"]["python"][0]
        self.assertEqual(after["version"], "3.14.11")
        self.assertEqual(after["specifiers"], ["3.14.11"])
        self.assertEqual(set(previous), set(after))
        for platform in platforms:
            key = f"platforms.{platform}"
            self.assertNotEqual(previous[key]["checksum"], after[key]["checksum"])
            self.assertIn("3.14.11", after[key]["url"])
        self.invoke("lock", "--check", "--json")

    def test_new_lock_applies_explicit_platforms_and_tool_os_filter(self):
        text = (
            '[settings]\nlockfile=true\n[tools]\npython={version="3.13",os="linux"}\n'
        )
        self.config.write_text(text)
        self.upgrade("-b", MISE_LOCKFILE_PLATFORMS="linux-invalid", status=None)
        self.assertEqual(self.config.read_text(), text)
        self.assertFalse(self.lock.exists())
        self.upgrade("-b", MISE_LOCKFILE_PLATFORMS="linux-arm64,windows-x64")
        row = tomllib.loads(self.lock.read_text())["tools"]["python"][0]
        self.assertIn("platforms.linux-arm64", row)
        self.assertIn("platforms.linux-x64", row)
        self.assertNotIn("platforms.windows-x64", row)
        self.assertEqual(row["specifiers"], ["3.14"])

    def test_global_upgrade_ignores_bad_local_sources(self):
        self.config.write_text("[broken")
        self.lock.write_text("[broken")
        self.global_config.write_text(OLD)
        self.upgrade("--global", "-b")
        self.assertEqual(self.config.read_text(), "[broken")
        self.assertEqual(self.lock.read_text(), "[broken")
        self.assertEqual(self.global_config.read_text(), OLD.replace("24", "26"))
        self.global_config.write_text(OLD)
        self.upgrade(
            "-g", "-b", MISEBLOOD_TRUSTED_CONFIG_PATHS=str(self.root), status=None
        )
        self.assertEqual(self.global_config.read_text(), OLD)

    def archive(self, name, version):
        folder = name.replace(":", "-").replace("/", "-")
        binary = name.split("/")[-1]
        slot = self.data / "installs" / folder / version
        script(slot / "bin" / binary, "#!/bin/sh\ntouch executed\n")
        receipt = slot / ".miseblood.toml"
        receipt.write_text(
            f'short="{name}"\nfull="{name}"\nversion="{version}"\nsha256="{"f" * 64}"\n'
        )
        return receipt

    def test_verified_local_archives_and_unverified_replacements(self):
        for name in ("github:acme/example", "aqua:tamasfe/taplo"):
            with self.subTest(name=name):
                text = f'[tools]\n"{name}"="1" # keep\n'
                self.config.write_text(text)
                self.archive(name, "1.0.0")
                proof = self.archive(name, "2.1.0")
                self.upgrade("-b", name)
                self.assertEqual(self.config.read_text(), text.replace('"1"', '"2"'))
                self.assertEqual(self.invoke("current", name).stdout, "2.1.0\n")
                self.config.write_text(text)
                proof.unlink()
                self.upgrade("-b", name, status=None)
                self.assertEqual(self.config.read_text(), text)

    def test_digest_conflict_with_proposed_lock_prevents_either_edit(self):
        text = '[tools]\npython="3.13"\n'
        self.config.write_text(text)
        self.lock.write_text(LOCK)
        receipt = self.data / "installs/python/3.14.11/.miseblood.toml"
        receipt.write_text(
            'short="python"\nfull="core:python"\nversion="3.14.11"\n'
            f'sha256="{"f" * 64}"\n'
        )
        result = self.upgrade("-b", "python", MISE_LOCKED="1", status=None)
        self.assertIn("checksum", result.stderr)
        self.assertEqual(self.config.read_text(), text)
        self.assertEqual(self.lock.read_text(), LOCK)

    def test_risky_batches_never_edit_either_file(self):
        original = OLD + 'python="3.13"\n'
        self.config.write_text(original)
        self.lock.write_text(LOCK)
        # Node requires a fresh verified checksum and this fixture is offline.
        self.upgrade("-b", status=None)
        for key in ("MISE_LOCKFILE", "MISE_VERIFY_INSTALLS", "MISE_FORCE"):
            value = "0" if key == "MISE_LOCKFILE" else "1"
            self.upgrade("-b", "python", status=None, **{key: value})
        self.assertEqual(self.config.read_text(), original)
        self.assertEqual(self.lock.read_text(), LOCK)
        foreign = LOCK.replace(
            "[[tools.node]]",
            '[tools.python."platforms.macos-arm64"]\nurl="other"\n[[tools.node]]',
        )
        self.lock.write_text(foreign)
        self.upgrade("-b", "python", status=None)
        self.assertEqual(self.config.read_text(), original)
        self.assertEqual(self.lock.read_text(), foreign)

    def test_config_and_slot_guards_run_before_edit(self):
        for extra in (
            {"MISEBLOOD_TRUSTED_CONFIG_PATHS": ""},
            {"MISE_DATA_DIR": str(self.data)},
            {"MISEBLOOD_STATE_DIR": str(self.cache)},
            {"MISEBLOOD_INSTALLS_DIR": str(self.data / "installs")},
            {"MISE_WRITE_TARGETS_TOOLS": "local"},
            {"MISE_LOCKED": "1"},
            {"MISEBLOOD_TOOL_NODE": "24.15.1"},
        ):
            self.upgrade("-b", status=None, **extra)
            self.assertEqual(self.config.read_text(), OLD)
        descriptor = os.open(self.project, os.O_DIRECTORY)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX)
            self.upgrade("-b", status=None)
        finally:
            os.close(descriptor)
        target = self.data / "installs/node/26.18.1/bin/node"
        target.unlink()
        target.symlink_to("/usr/bin/true")
        self.upgrade("-b", status=None)
        self.assertEqual(self.config.read_text(), OLD)

    def test_unsupported_requests_and_partial_plans_do_not_apply(self):
        for text in (
            OLD + 'python="system"\n',
            OLD + 'go="1.1.1"\n',
            OLD + '[hooks]\npostinstall="touch executed"\n',
            OLD.replace('"24"', '{version="24",postinstall="touch executed"}'),
            OLD.replace('"24"', '["24", "26"]'),
        ):
            self.config.write_text(text)
            self.upgrade("-b", status=None)
            self.assertEqual(self.config.read_text(), text)
        self.config.write_text(OLD)
        self.invoke("up", "-b", "--json", "--installed", status=None)
        self.invoke("up", "--exclude", "--dry-run", "-b", "--installed", status=None)
        self.assertEqual(self.config.read_text(), OLD)
        self.assertFalse(self.lock.exists())
