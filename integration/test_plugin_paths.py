"""Asdf installations with multiple executable directories."""

import tomllib
import unittest

from bench.workloads import script
from integration import test_plugins as fixture

INSTALL = """#!/bin/sh
set -eu
cd "$ASDF_INSTALL_PATH"
mkdir -p tools nested/commands
printf '#!/bin/sh\\necho first\\n' > tools/color
printf '#!/bin/sh\\necho second\\n' > nested/commands/color
printf '#!/bin/sh\\necho root\\n' > star
chmod +x tools/color nested/commands/color star
"""
PATHS = "#!/bin/sh\necho tools nested/commands .\n"


class PluginPaths(unittest.TestCase):
    def setUp(self):
        self.case = fixture.Plugins()
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()
        self.call = self.case.call
        self.binary = self.case.installer()
        self.case.config.write_text('[tools]\nmoonbeam="1.2.3"\n')
        self.slot = self.case.data / "installs/moonbeam/1.2.3"
        self.receipt = self.slot / ".miseblood-asdf.toml"
        script(self.binary / "install", INSTALL)
        script(self.binary / "list-bin-paths", PATHS)
        self.call("plugins", "link", str(self.case.source))

    def test_registry_path_order_and_root_match_the_reference(self):
        rust = fixture.UPSTREAM
        self.call("plugins", "link", str(self.case.source), binary=rust)
        self.case.active("install", binary=rust)
        self.case.active("install")
        self.assertEqual(
            tomllib.loads(self.receipt.read_text())["bin_paths"],
            ["tools", "nested/commands", "."],
        )
        for args in [
            ("bin-paths",),
            ("bin-paths", "--json"),
            ("which", "color"),
            ("which", "star"),
            ("exec", "--", "color"),
            ("exec", "--", "star"),
        ]:
            with self.subTest(args=args):
                native = self.call(*args).stdout
                baseline = self.call(*args, binary=rust).stdout
                self.assertEqual(
                    native.replace(str(self.case.data), self.case.env["MISE_DATA_DIR"]),
                    baseline,
                )

    def test_use_reshim_and_retire_never_reenter_the_plugin(self):
        self.case.active("install")
        script(
            self.binary / "list-bin-paths",
            f"#!/bin/sh\ntouch '{self.case.marker}'\nexit 45\n",
        )
        self.call("plugins", "rm", "moonbeam")
        self.case.config.write_text("")
        paths = self.call("bin-paths", "moonbeam@1.2.3").stdout.splitlines()
        self.assertEqual(paths[0], str(self.slot / "tools"))
        self.call("use", "--pin", "moonbeam@1")
        self.call("reshim")
        self.assertEqual(
            self.call(binary=self.case.data / "shims/star").stdout, "root\n"
        )
        self.assertEqual(
            self.call(binary=self.case.data / "shims/color").stdout, "first\n"
        )
        self.call("unuse", "--no-prune", "moonbeam")
        self.call("uninstall", "moonbeam@1.2.3")
        self.assertFalse(self.slot.exists())

    def test_rejects_missing_duplicate_and_external_directories(self):
        for names in [
            "missing",
            "tools tools",
            ". /bin",
            "../bin",
            "nested/../tools",
            "tools:other",
            "nested/commands tools missing",
        ]:
            with self.subTest(names=names):
                script(self.binary / "list-bin-paths", f"#!/bin/sh\necho '{names}'\n")
                self.case.active("install", code=1)
                self.assertFalse(self.slot.exists())

    def test_rechecks_each_path_and_receipt_before_activation(self):
        self.case.active("install")
        original = self.receipt.read_text()
        self.receipt.write_text(original.replace('"tools"', '"../tools"'))
        self.call("which", "color", code=1)
        self.receipt.write_text(original)
        sub = self.slot / "nested"
        renamed = self.slot / "hidden"
        sub.rename(renamed)
        sub.symlink_to(renamed)
        self.call("exec", "--", "color", code=1)
        self.call("bin-paths", code=1)
        self.call("uninstall", "moonbeam@1.2.3", code=1)
        self.assertTrue(self.slot.is_dir())
