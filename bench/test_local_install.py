"""Local release fixtures and verification, without invoking either CLI."""

import hashlib
import json
import tarfile
import tempfile
import unittest
from pathlib import Path

import local_install as install
from workloads import Fixture


class LocalInstall(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_identical_inputs_and_only_payload_differs_for_negative_control(self):
        raw = []
        for bad in (False, True):
            f = Fixture(self.root / str(bad), "empty")
            install.prepare(f, bad)
            artifact = f.project / install.FILE
            cas = f.root / "cache/downloads-cas"
            entry = json.loads((cas / f"pins/sha256/{install.DIGEST}.json").read_text())
            self.assertTrue(
                artifact.samefile(cas / "blobs" / entry["blake3"] / install.FILE)
            )
            self.assertEqual((f.project / "mise.lock").read_text(), install.LOCK)
            self.assertEqual(list((f.root / "data").iterdir()), [])
            with tarfile.open(artifact) as tar:
                self.assertTrue(tar.getmember("bin/benchtool").isfile())
            raw.append(artifact.read_bytes())
        self.assertEqual(hashlib.sha256(raw[0]).hexdigest(), install.DIGEST)
        self.assertEqual(sum(a != b for a, b in zip(*raw, strict=True)), 1)

    def test_damaged_payload_is_rejected_before_a_followup_command(self):
        f = Fixture(self.root / "bad", "empty")

        def corrupted(_, args, fixture, **kwargs):
            self.assertEqual(args, install.argv("mise-blood"))
            slot = fixture.root / "data/installs/github-example-benchtool/1.2.3/bin"
            slot.mkdir(parents=True)
            (slot / "benchtool").write_bytes(b"wrong")
            (slot / "benchtool").chmod(0o755)
            return "", "", {}

        with self.assertRaises(ValueError):
            install.check("cli", install.argv("mise-blood"), f, corrupted)

    def test_a_cache_miss_is_not_a_checksum_check(self):
        f = Fixture(self.root / "miss", "empty")

        def missed(_, args, fixture, **kwargs):
            self.assertEqual(args, ("install", "--locked", "-q"))
            self.assertEqual(kwargs["expected_status"], 1)
            return "", "offline mode is enabled", {}

        with self.assertRaises(ValueError):
            install.check("cli", install.argv("mise"), f, missed, corrupt=True)
