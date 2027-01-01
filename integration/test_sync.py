"""Reconcile external managers in disposable private and baseline tool stores."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from bench.workloads import Fixture, paired_env, script
from integration import test_install, test_tools


class Sync(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_tools.ToolCompatibility.setUpClass()
        cls.rust = test_tools.ToolCompatibility.rust

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="mb-sync-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        fixture = Fixture(self.root, "empty")
        self.project = fixture.project
        self.config = self.project / "mise.toml"
        self.config.write_text("[tools]\n")
        self.env = paired_env(fixture.env)
        self.home = Path(self.env["HOME"])
        self.nvm = self.home / ".nvm/versions/node"
        self.nodenv = self.home / ".nodenv/versions"
        self.pyenv = self.home / ".pyenv/versions"
        self.brew = self.home / "brew"
        self.env.update(
            MISEBLOOD_TRUSTED_CONFIG_PATHS=f"{self.project}:{self.home}",
            HOMEBREW_PREFIX=str(self.brew),
        )
        for key in ("DATA", "CACHE", "STATE"):
            self.env[f"MISEBLOOD_{key}_DIR"] = str(self.root / f"blood-{key}")
        self.data = Path(self.env["MISEBLOOD_DATA_DIR"])
        self.store = self.data / "installs"
        self.node = self.store / "node"
        self.rust_store = Path(self.env["MISE_DATA_DIR"]) / "installs"

    def invoke(self, *args, status=0, rust=False, **env):
        result = subprocess.run(
            [self.rust if rust else test_install.BINARY, *args],
            env=self.env | env,
            cwd=self.project,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, status, (args, result))
        return result.stdout

    def differential(self, *args):
        expected = self.invoke(*args, rust=True)
        self.assertEqual(self.invoke(*args), expected)
        return expected

    def install(self, path, name="node"):
        script(path / "bin" / name, f"#!/bin/sh\necho {name}-fixture\n")
        return path

    def test_nvm_nodenv_precedence_and_incremental_sync_match_baseline(self):
        first = self.install(self.nvm / "v22.4.1")
        second = self.install(self.nodenv / "22.4.1")
        self.install(self.nvm / "v22.12.0")
        self.install(self.nodenv / "20.8.3")
        self.install(self.nvm / ".incomplete")
        args = ("sync", "node", "--nodenv", "--nvm")
        output = self.differential(*args)
        self.assertEqual(len(output.splitlines()), 3)
        slot = self.node / "22.4.1"
        self.assertEqual(slot.readlink(), first)
        self.assertFalse((self.node / ".incomplete").exists())
        self.assertEqual(self.differential(*args), "")
        self.assertEqual(self.differential("sync", "node", "--nodenv"), "")
        self.assertEqual(slot.readlink(), first)
        first.rename(self.nvm / ".retired")
        self.assertEqual(self.differential(*args), "Synced node@22.4.1 from nodenv\n")
        self.assertEqual(slot.readlink(), second)
        second.rename(self.nodenv / ".retired")
        self.assertEqual(self.differential(*args), "")
        self.assertFalse(slot.is_symlink())
        self.assertCountEqual(
            [p.readlink() for p in (self.data / ".miseblood-sync").iterdir()],
            [first, second],
        )

    def test_skip_managed_versions_other_providers_and_runtime_aliases(self):
        self.node.mkdir(parents=True)
        foreign = self.install(self.home / "other")
        managed = self.install(self.node / "22.0.0")
        for name in ("22.0.0", "22", "19.1.0", "18.3.0"):
            self.install(self.nvm / f"v{name}")
        (self.node / "22").symlink_to("./22.0.0")
        (self.node / "19.1.0").symlink_to(foreign)
        (self.node / "18.3.0").symlink_to(self.home / "other-missing")
        (self.node / "16.2.0").symlink_to(self.nvm.parent / "node-other/v16.2.0")
        self.assertEqual(self.invoke("sync", "node", "--nvm"), "")
        self.assertTrue(managed.is_dir() and not managed.is_symlink())
        self.assertEqual(os.readlink(self.node / "22"), "./22.0.0")
        self.assertEqual((self.node / "19.1.0").readlink(), foreign)
        self.assertTrue((self.node / "18.3.0").is_symlink())
        self.assertTrue((self.node / "16.2.0").is_symlink())

    def test_pyenv_activation_and_configuration_are_read_only(self):
        source = self.install(self.pyenv / "3.12.9", "python")
        self.config.write_text('[tools]\npython = "3.12"\n')
        before = self.config.read_bytes()
        self.assertEqual(self.invoke("sync", "python"), "")
        self.assertEqual(
            self.differential("sync", "python", "--pyenv"),
            "Synced python@3.12.9 from pyenv\n",
        )
        self.assertEqual((self.store / "python/3.12.9").readlink(), source)
        self.assertEqual(self.invoke("current", "python"), "3.12.9\n")
        self.assertEqual(self.invoke("exec", "--", "python"), "python-fixture\n")
        self.assertEqual(self.config.read_bytes(), before)

    def test_homebrew_preserves_opt_namespace_and_never_executes_brew(self):
        (self.brew / "opt").mkdir(parents=True)
        script(self.brew / "bin/brew", "#!/bin/sh\ntouch ran\n")
        self.env["PATH"] = f"{self.brew}/bin:/usr/bin:/bin"
        for tool, version in (("ruby", "3.4"), ("node", "24")):
            target = self.install(self.brew / f"Cellar/{tool}/{version}", tool)
            link = self.brew / f"opt/{tool}@{version}"
            link.symlink_to(target)
            (self.brew / "opt" / tool).symlink_to(target)
            self.assertEqual(
                self.invoke("sync", tool, "--brew"),
                f"Synced {tool}@{version} from Homebrew\n",
            )
            self.assertEqual((self.store / tool / version).readlink(), link)
            self.assertEqual(len(list((self.store / tool).iterdir())), 1)
        self.assertFalse((self.project / "ran").exists())

    def test_environment_and_trusted_config_settings_choose_provider(self):
        self.install(self.home / "config/versions/node/v2.1.0")
        self.install(self.home / "env/versions/node/v1.2.0")
        self.config.write_text('[settings.node]\nnvm_dir = "~/config"\n')
        self.assertEqual(
            self.invoke("sync", "node", "--nvm"), "Synced node@2.1.0 from nvm\n"
        )
        self.assertEqual(
            self.invoke("sync", "node", "--nvm", NVM_DIR=str(self.home / "env")),
            "Synced node@1.2.0 from nvm\n",
        )
        self.assertTrue((self.node / "2.1.0").is_symlink())

    def test_preview_and_status_have_no_side_effects(self):
        source = self.install(self.nvm / "v22.4.1")
        args = ("sync", "node", "--nvm", "--json")
        preview = self.invoke(*args, "--dry-run-code", status=1)
        self.assertEqual(
            json.loads(preview),
            [
                {
                    "action": "link",
                    "provider": "nvm",
                    "version": "22.4.1",
                    "target": str(source),
                    "previous": "",
                }
            ],
        )
        self.assertEqual(self.invoke(*args, "-n"), preview)
        self.assertFalse(self.data.exists())
        self.assertFalse(Path(self.env["MISEBLOOD_CACHE_DIR"]).exists())
        self.assertEqual(self.invoke(*args), preview)
        self.assertEqual(json.loads(self.invoke(*args, "--dry-run-code")), [])
        self.assertFalse(self.rust_store.exists())

    def test_rejects_invalid_providers_and_untrusted_or_shared_paths(self):
        self.install(self.nvm / "v22.4.1")
        for args in [
            (),
            ("node",),
            ("ruby",),
            ("node", "--pyenv"),
            ("python", "--brew"),
            ("ruby", "--nvm"),
            ("node", "--nvm", "--force"),
        ]:
            self.invoke("sync", *args, status=1)
        for override in (
            dict(MISEBLOOD_TRUSTED_CONFIG_PATHS=str(self.project)),
            dict(MISEBLOOD_TRUSTED_CONFIG_PATHS=str(self.home)),
            dict(MISEBLOOD_DATA_DIR=self.env["MISE_DATA_DIR"]),
            dict(MISEBLOOD_STATE_DIR=self.env["MISE_STATE_DIR"]),
            dict(MISEBLOOD_CACHE_DIR=self.env["MISE_CACHE_DIR"]),
            dict(MISEBLOOD_DATA_DIR=str(self.nvm)),
            dict(MISE_LOCKED="1"),
            dict(MISE_VERIFY_INSTALLS="1"),
            dict(MISE_DISABLE_TOOLS="node"),
            dict(NVM_DIR="../home/.nvm"),
        ):
            self.invoke("sync", "node", "--nvm", status=1, **override)
        self.assertFalse(self.store.exists())
        self.assertFalse(self.rust_store.exists())

    def test_full_preflight_rejects_redirected_exec_and_interrupted_slots(self):
        self.install(self.nvm / "v22.4.1")
        other = self.install(self.nvm / "v22.5.0")
        outside = self.install(self.root / "outside")
        redirect = other / "bin/other"
        redirect.symlink_to(outside / "bin/node")
        self.invoke("sync", "node", "--nvm", status=1)
        self.assertFalse(self.store.exists())
        redirect.unlink()
        marker = Path(self.env["MISEBLOOD_CACHE_DIR"]) / "node/22.5.0/incomplete"
        marker.parent.mkdir(parents=True)
        marker.touch()
        self.invoke("sync", "node", "--nvm", status=1)
        self.assertFalse(self.store.exists())
        self.assertTrue(marker.exists())

    def test_redirected_installs_and_recovery_folders_are_preserved(self):
        target = self.install(self.nvm / "v22.4.1")
        other = self.root / "elsewhere"
        other.mkdir()
        self.store.mkdir(parents=True)
        self.node.symlink_to(other)
        self.invoke("sync", "node", "--nvm", status=1)
        self.assertEqual(list(other.iterdir()), [])
        self.node.unlink()
        self.invoke("sync", "node", "--nvm")
        (self.data / ".miseblood-sync").symlink_to(other)
        target.rename(self.nvm / ".retired")
        self.invoke("sync", "node", "--nvm", status=1)
        self.assertTrue((self.node / "22.4.1").is_symlink())
        self.assertEqual(list(other.iterdir()), [])
