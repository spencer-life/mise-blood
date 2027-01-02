"""Offline checks for the reviewed standalone CPython builds."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bench.workloads import Fixture, paired_env
from scripts import verify_python_builds as builds

ROOT = Path(__file__).resolve().parents[1]
BINARY = Path(os.getenv("MISEBLOOD_BIN", ROOT / "build/miseblood")).resolve()


class PythonBuilds(unittest.TestCase):
    def test_platform_lock_pins_require_the_signed_and_published_digest(self):
        statements = {
            version: [{"verificationResult": {"statement": {"subject": []}}}]
            for version in builds.VERSIONS
        }
        assets = []
        for version, triple, digest in builds.lock_pins():
            target = f"{triple}-install_only_stripped"
            name = f"cpython-{version}-{target}-{builds.BUILD}.tar.gz"
            rows = statements[version][0]["verificationResult"]["statement"]["subject"]
            rows.append({"name": name, "digest": {"sha256": digest}})
            assets.append(
                {
                    "name": f"cpython-{version}+{builds.TAG}-{target}.tar.gz",
                    "digest": f"sha256:{digest}",
                }
            )
        self.assertEqual(len(assets), 35)
        builds.check_lock_builds(statements, assets)
        with self.assertRaisesRegex(ValueError, "publisher digest"):
            builds.check_lock_builds(statements, assets + [assets[0]])
        with self.assertRaisesRegex(ValueError, "publisher digest"):
            builds.check_lock_builds(statements, assets[1:])
        statements[version][0]["verificationResult"]["statement"]["subject"].pop()
        with self.assertRaisesRegex(ValueError, "signed subject"):
            builds.check_lock_builds(statements, assets)

    def test_release_pins_require_the_matching_signed_subject(self):
        pins = builds.pins()
        self.assertEqual(len(pins), 5)
        for version, checksum in pins:
            name = f"cpython-{version}-{builds.TARGET}-{builds.BUILD}.tar.gz"
            target = {"name": name, "digest": {"sha256": checksum}}
            mismatch = target | {"name": "other-architecture"}
            wrong_sum = target | {"digest": {"sha256": "0" * 64}}

            def result(*rows):
                return [{"verificationResult": {"statement": {"subject": list(rows)}}}]

            builds.check_subject(result(target), version, checksum)
            for bad in (
                [],
                result(mismatch),
                result(wrong_sum),
                result(target, target),
                result(target, mismatch),
                result(wrong_sum, mismatch),
            ):
                with self.assertRaisesRegex(ValueError, "signed subject"):
                    builds.check_subject(bad, version, checksum)

    def test_stop_on_changed_tag_or_archive_before_accepting_a_statement(self):
        with tempfile.TemporaryDirectory() as root, patch.object(builds, "gh") as gh:
            directory = Path(root)
            gh.return_value = {"object": {"type": "commit", "sha": "0" * 40}}
            with self.assertRaisesRegex(ValueError, "tag changed"):
                builds.verify(directory)
            gh.return_value = {"object": {"type": "commit", "sha": builds.COMMIT}}
            version = builds.VERSIONS[0]
            path = directory / f"cpython-{version}+{builds.TAG}-{builds.TARGET}.tar.gz"
            path.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "archive digest"):
                builds.verify(directory)
            self.assertEqual(gh.call_count, 2)

    def test_refuse_unreviewed_builds_unsafe_overrides_and_missing_locks(self):
        with tempfile.TemporaryDirectory() as root:
            f = Fixture(Path(root).resolve(), "empty")
            config = f.project / "mise.toml"
            data = Path(f.env["MISE_DATA_DIR"])

            def refused(*args, message=""):
                proc = subprocess.run(
                    [BINARY, *args],
                    cwd=f.project,
                    env=paired_env(f.env),
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                self.assertEqual(proc.returncode, 1, (args, proc.stdout, proc.stderr))
                self.assertIn(message, proc.stderr)
                self.assertFalse(config.exists())
                self.assertFalse((data / "installs").exists())

            refused("install", "python@3.14.11", message="offline")
            refused("use", "python@3.14", message="offline")
            f.env.pop("MISE_OFFLINE")
            refused("install", "--locked", "python@3.14.11")
            for verb in ("install", "use"):
                refused(verb, "python@3.13.7", message="no reviewed CPython build")
                refused(
                    verb,
                    "node@26.1.2",
                    "python@3.13.7",
                    message="no reviewed CPython build",
                )
            f.env["MISE_PYTHON_GITHUB_ATTESTATIONS"] = "0"
            refused(
                "install", "python@3.15.3", message="MISE_PYTHON_GITHUB_ATTESTATIONS"
            )
