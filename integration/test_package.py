"""Check the standalone Linux bundle with only system utilities on PATH."""

import hashlib
import os
import re
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

from scripts.blood_cli import EXE, package

BINARY = Path(os.getenv("MISEBLOOD_BIN", EXE)).resolve()


class StandalonePackage(unittest.TestCase):
    def test_deterministic_archive_checksum_example_and_permissions(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            compiler = root / "notices"
            compiler.mkdir()
            for notice in ("LICENSE", "UNICODE-LICENSE.txt", "THIRD-PARTY-NOTICES.md"):
                (compiler / notice).write_text(f"test fixture {notice}\n")
            out = package(BINARY, compiler, root)
            digest = hashlib.sha256(out.read_bytes()).hexdigest()
            self.assertEqual(
                Path(f"{out}.sha256").read_text(), f"{digest}  {out.name}\n"
            )
            self.assertEqual(
                hashlib.sha256(
                    package(BINARY, compiler, root).read_bytes()
                ).hexdigest(),
                digest,
            )
            stem = out.name.removesuffix(".tar.gz")
            with tarfile.open(out) as packed:
                members = packed.getmembers()
                self.assertEqual(len(members), 10)
                for item in members:
                    self.assertTrue(item.isfile())
                    self.assertTrue(item.name.startswith(f"{stem}/"))
                    self.assertNotIn("..", Path(item.name).parts)
                    self.assertEqual((item.uid, item.gid, item.mtime), (0, 0, 0))
                    self.assertEqual(
                        item.mode, 0o755 if item.name == f"{stem}/miseblood" else 0o644
                    )
                packed.extractall(root, filter="data")

            folder = root / stem
            self.assertEqual((folder / "miseblood").read_bytes(), BINARY.read_bytes())
            self.assertTrue((folder / "LICENSE").is_file())
            skill = Path("skills/miseblood")
            for resource in ("SKILL.md", "agents/openai.yaml"):
                self.assertEqual(
                    (folder / skill / resource).read_bytes(),
                    (
                        Path(__file__).resolve().parents[1] / skill / resource
                    ).read_bytes(),
                )
            self.assertTrue((folder / "licenses/aqua-registry-LICENSE").is_file())
            self.assertEqual(
                (folder / "licenses/blood/LICENSE").read_text(),
                "test fixture LICENSE\n",
            )
            demo = re.findall(
                r"```sh\n(.*?)\n```", (folder / "README.md").read_text(), re.S
            )
            self.assertEqual(len(demo), 1)
            result = subprocess.run(
                ["/bin/sh", "-ec", demo[0]],
                cwd=folder,
                env={"HOME": str(root), "PATH": "/usr/bin:/bin"},
                check=True,
                capture_output=True,
                text=True,
                timeout=10,
            )
            self.assertTrue(result.stdout.endswith("Ready\nHello, Blood CLI\n"))
            self.assertEqual(result.stderr, "")

    def test_refuse_linked_package_input(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "LICENSE").symlink_to(BINARY)
            with self.assertRaisesRegex(ValueError, "Invalid package input"):
                package(BINARY, root, root)
            self.assertEqual(list(root.glob("*.tar.gz*")), [])
