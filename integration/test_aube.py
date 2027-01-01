"""Verify frozen npm graphs, staged publication and a private cache."""

import hashlib
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from bench.workloads import Fixture, paired_env, script

ROOT = Path(__file__).resolve().parents[1]
BINARY = Path(os.getenv("MISEBLOOD_BIN", ROOT / "build/miseblood")).resolve()
NAME = "npm:@sample/cli"
LOCK = """lockfileVersion: '9.0'
settings:
  autoInstallPeers: true
importers:
  .:
    dependencies:
      '@sample/cli':
        specifier: 1.2.3
        version: 1.2.3
packages:
  '@sample/cli@1.2.3':
    resolution: {integrity: sha512-PLACEHOLDER}
    hasBin: true
snapshots:
  '@sample/cli@1.2.3': {}
""".replace("PLACEHOLDER", "A" * 86 + "==")
MANAGER = """#!/bin/sh
set -eu
test "$1" = install
for arg in --frozen-lockfile --ignore-scripts --ignore-pnpmfile \\
    --verify-store-integrity --offline; do
    case " $* " in *" $arg "*) ;; *) exit 21 ;; esac
done
test "$PATH" = /usr/bin:/bin
test "$CI" = 1
test "$NO_UPDATE_NOTIFIER" = 1
test -z "${FIXTURE_ENV-}"
test -f aube-workspace.yaml && test -f aube-lock.yaml
mkdir -p "$XDG_DATA_HOME"
echo "$*" > "$XDG_DATA_HOME/args"
mkdir -p node_modules/.bin node_modules/@sample/cli
printf '%s' '{"name":"@sample/cli","version":"1.2.3"}' \\
    > node_modules/@sample/cli/package.json
printf '#!/bin/sh\\necho sample\\n' > node_modules/.bin/sample
chmod 755 node_modules/.bin/sample
"""


class AubeInstall(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix="mb-npm-")
        self.addCleanup(work.cleanup)
        self.f = Fixture(Path(work.name), "empty")
        self.env = paired_env(self.f.env)
        self.env["FIXTURE_ENV"] = "private"
        self.project = self.f.project
        self.config = self.project / "mise.toml"
        self.config.write_text(
            f'[tools]\n"{NAME}" = "1"\n[settings.npm]\npackage_manager = "aube"\n'
        )
        self.manager = Path(work.name) / "aube"
        script(self.manager, MANAGER)
        self.env["MISEBLOOD_AUBE_BIN"] = str(self.manager)
        self.graph = self.project / ".mise/locks/npm-cli/aube-lock.yaml"
        self.graph.parent.mkdir(parents=True)
        self.data = Path(self.env["MISEBLOOD_DATA_DIR"])
        self.installs = self.data / "installs"
        self.record = Path(self.env["MISEBLOOD_CACHE_DIR"]) / "npm-aube/data/args"
        self.pin(LOCK)

    def pin(self, text):
        self.graph.write_text(text)
        self.digest = "sha256:" + hashlib.sha256(self.graph.read_bytes()).hexdigest()
        (self.project / "mise.lock").write_text(
            f'lockfile_version = 7\n[[tools."{NAME}"]]\nversion = "1.2.3"\n'
            f'backend = "{NAME}"\nspecifiers = ["1"]\n'
            f'aube = {{digest = "{self.digest}", path = ".mise/locks/npm-cli"}}\n'
        )

    def cli(self, *args, status=0):
        result = subprocess.run(
            [BINARY, *args],
            cwd=self.project,
            env=self.env,
            text=True,
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(
            result.returncode, status, (args, result.stdout, result.stderr)
        )
        self.assertEqual(list(self.data.glob(".miseblood-install*")), [])
        return result

    def test_frozen_scoped_tool_is_discoverable_and_reused(self):
        plan = self.cli("install", "--locked", "--dry-run", "--json")
        self.assertEqual(json.loads(plan.stdout)["missing_count"], 1)
        self.assertFalse(self.record.exists())
        self.cli("install", "--locked")
        slot = hashlib.sha256((self.digest + "\n").encode()).hexdigest()[:16]
        path = Path(self.cli("which", "sample").stdout.strip())
        self.assertIn(f"/1.2.3~aube~{slot}/node_modules/.bin/sample", str(path))
        self.assertTrue(path.is_file())
        self.assertIn("--package-import-method copy", self.record.read_text())
        self.assertIn("--registry https://registry.npmjs.org/", self.record.read_text())
        self.assertEqual(self.cli("current", NAME).stdout.strip(), "1.2.3")
        self.assertIn(NAME, self.cli("ls", "--installed", "--json").stdout)
        self.manager.unlink()
        self.cli("install", "--locked")
        self.assertEqual(self.cli("exec", "--", "sample").stdout, "sample\n")

    def test_reject_graph_changes_before_invoking_manager(self):
        self.graph.write_text(LOCK + "\n")
        self.assertIn("checksum", self.cli("install", "--locked", status=1).stderr)
        for text in (
            LOCK.replace("specifier: 1.2.3", "specifier: 1.2.4"),
            LOCK.replace("sample/cli", "other/cli"),
            LOCK.replace("integrity:", "tarball: https://example.invalid/, integrity:"),
            LOCK.replace("sha512-", "sha256-"),
            LOCK.replace("hasBin: true", "hasBin: true\n    hasBin: false"),
            LOCK.replace("importers:", "importers:\n  ./other: {}"),
        ):
            with self.subTest(text=text[:90]):
                self.pin(text)
                self.cli("install", "--locked", status=1)
                self.assertFalse(self.record.exists())
        self.assertFalse(self.installs.exists())

    def test_no_fallback_to_path_or_other_package_manager(self):
        self.env["PATH"] = f"{self.manager.parent}:/usr/bin:/bin"
        self.env.pop("MISEBLOOD_AUBE_BIN")
        self.assertIn(
            "MISEBLOOD_AUBE_BIN", self.cli("install", "--locked", status=1).stderr
        )
        self.env["MISEBLOOD_AUBE_BIN"] = str(self.manager)
        self.config.write_text(self.config.read_text().replace('"aube"', '"npm"'))
        self.cli("install", "--locked", status=1)
        self.assertFalse(self.record.exists())

    def test_changed_inputs_and_invalid_payloads_never_publish(self):
        for change in (
            "echo changed >> aube-lock.yaml",
            "echo '{}' > node_modules/@sample/cli/package.json",
            "chmod 644 node_modules/.bin/sample",
            "exit 12",
        ):
            with self.subTest(change=change):
                script(self.manager, MANAGER + change + "\n")
                self.cli("install", "--locked", status=1)
                self.assertTrue(self.record.is_file())
                self.assertFalse(list(self.installs.glob("*/*")))

    def test_unrelated_tool_configuration_does_not_block_named_install(self):
        self.config.write_text(
            self.config.read_text()
            + "[settings.node]\nverify = true\n"
            + "[settings.github]\ngh_cli_tokens = false\n"
            + '[tools.other]\nversion = "2.0.0"\nversion_expr = "custom"\n'
        )
        self.cli("install", "--locked", NAME)
        self.assertTrue(self.record.exists())

    def test_only_approved_sidecar_paths_can_be_installed(self):
        other = self.project / "copy.yaml"
        self.graph.rename(other)
        self.graph.symlink_to(other)
        self.cli("install", "--locked", status=1)
        self.assertFalse(self.record.exists())
