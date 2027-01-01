"""Identity layout inventory and selection in isolated native roots."""

import json
import subprocess
import unittest

from integration import test_install as fixture
from integration import test_tools

AGE_ID = "hlencrstldyjkqnpak2zyr453avqxfjf6so4vopt7au5nsxvzska"
AGE_NAME = f"age-{AGE_ID[:8]}"
AGE = f"""format = 1
algorithm = "blake3"
digest = "{AGE_ID}"
dir = "{AGE_NAME}"
requested_as = "age"
[identity]
mode = "fallback"
backend = "aqua:FiloSottile/age"
version = "1.2.1"
platform = "linux-x64"
options = {{}}
inputs = {{}}
"""


class Installs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_tools.ToolCompatibility.setUpClass()
        cls.rust = test_tools.ToolCompatibility.rust

    def setUp(self):
        c = fixture.Install()
        c.setUp()
        self.addCleanup(c.doCleanups)
        self.c = c
        self.project = c.f.project
        self.root = self.project.parent
        self.env = fixture.paired_env(c.f.env)
        self.env.update(MISE_EXPERIMENTAL="1", MISE_INSTALL_LAYOUT="identity")
        for store in ("DATA", "CACHE", "STATE"):
            self.env[f"MISEBLOOD_{store}_DIR"] = str(self.root / store.lower() / "mb")
            self.env[f"MISE_{store}_DIR"] = str(self.root / f"original-{store.lower()}")
        self.installs = self.root / "data/mb/installs"
        self.age = self.installs / AGE_NAME
        self.sidecar = self.installs / ".mise-receipts" / AGE_NAME
        c.config.write_text("[tools]\n")

    def invoke(self, *args, status=0, baseline=False, **overrides):
        env = self.env | overrides
        if baseline:
            for key in ("DATA", "CACHE", "STATE"):
                env[f"MISE_{key}_DIR"] = env[f"MISEBLOOD_{key}_DIR"]
        result = subprocess.run(
            [self.rust if baseline else fixture.BINARY, *args],
            env=env,
            cwd=self.project,
            text=True,
            capture_output=True,
            timeout=10,
        )
        if status is None:
            self.assertNotEqual(result.returncode, 0, (args, result))
        else:
            self.assertEqual(result.returncode, status, (args, result))
        return result.stdout

    def record(self):
        self.age.mkdir(parents=True)
        self.sidecar.parent.mkdir(parents=True)
        self.sidecar.write_text(AGE)

    def snapshot(self):
        return {
            path: (path.lstat().st_ino, path.lstat().st_ctime_ns)
            for path in self.root.rglob("*")
        }

    def test_empty_inventory_and_settings_gate(self):
        before = self.snapshot()
        self.assertEqual(self.invoke("installs", "ls", "-J"), "[]\n")
        self.assertEqual(self.invoke("installs"), "")
        for option in (
            {"MISE_EXPERIMENTAL": "0"},
            {"MISE_INSTALL_LAYOUT": "legacy"},
            {"MISEBLOOD_INSTALL_STORE_DIR": str(self.root / "store")},
            {"MISEBLOOD_SHARED_INSTALL_DIRS": str(self.root / "shared")},
        ):
            self.invoke("installs", status=None, **option)
        self.assertEqual(self.snapshot(), before)
        self.c.config.write_text(
            '[settings]\nexperimental=true\ninstall_layout="identity"\n'
        )
        del self.env["MISE_EXPERIMENTAL"], self.env["MISE_INSTALL_LAYOUT"]
        self.assertEqual(self.invoke("installs", "ls", "-J"), "[]\n")

    def test_inventory_matches_rust_before_and_after_its_selection(self):
        self.record()
        for selected in (False, True):
            if selected:
                self.invoke("installs", "select", AGE_NAME, baseline=True)
            for args in (
                (),
                ("ls", "--json"),
                ("list", "age", "--no-header"),
                ("ls", "aqua:FiloSottile/age", "-J"),
                ("ls", "node", "--json"),
            ):
                with self.subTest(selected=selected, args=args):
                    oracle = self.invoke("installs", *args, baseline=True)
                    before = self.snapshot()
                    self.assertEqual(self.invoke("installs", *args), oracle)
                    self.assertEqual(self.snapshot(), before)
            row = json.loads(self.invoke("installs", "ls", "-J"))[0]
            self.assertEqual(row["selected"], selected)
            self.assertEqual(row["dir"], str(self.age))

    def test_bad_records_do_not_appear_in_the_inventory(self):
        self.record()
        for bad in (
            "[broken",
            AGE.replace("1.2.1", "1.2.2"),
            AGE.replace("format = 1", "format = 2"),
            AGE.replace(AGE_NAME, "../other"),
            AGE.replace("blake3", "unsupported"),
            AGE.replace("options = {}", 'options = { changed = "yes" }'),
            "removing = true\n" + AGE,
        ):
            self.sidecar.write_text(bad)
            self.assertEqual(self.invoke("installs", "ls", "-J"), "[]\n")
        self.sidecar.unlink()
        source = self.root / "external"
        source.write_text(AGE)
        self.sidecar.symlink_to(source)
        self.assertEqual(self.invoke("installs", "ls", "-J"), "[]\n")
        self.sidecar.unlink()
        (self.age / ".mise-install.toml").write_text(AGE)
        self.assertIn(AGE_NAME, self.invoke("installs"))
        self.sidecar.write_text("removing = true\n")
        self.assertEqual(self.invoke("installs", "ls", "-J"), "[]\n")
