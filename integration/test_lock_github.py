"""Reproduce the reviewed GitHub and Aqua locks without a network connection."""

import json
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

from integration import test_tools
from scripts import verify_github_locks as verify

ROOT = Path(__file__).resolve().parents[1]


class ReviewedLocks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_tools.ToolCompatibility.setUpClass()

    def setUp(self):
        self.c = test_tools.ToolCompatibility()
        self.c.setUp()
        self.addCleanup(self.c.doCleanups)
        self.lock = self.c.project / "mise.lock"

    def generate(self, *args):
        proc = self.c.invoke(self.c.blood, "lock", "--json", *args)
        self.assertEqual(proc.returncode, 0, (args, proc.stderr))
        return json.loads(proc.stdout)

    def test_reviewed_project_assets_reproduce_foreign_and_host_metadata(self):
        original = tomllib.loads((ROOT / "mise.lock").read_text())["tools"]
        entries = {
            name: rows[0]
            for name, rows in original.items()
            if rows[0]["backend"].startswith(("aqua:", "github:"))
        }
        self.assertTrue(entries)
        self.c.config.write_text(
            "[tools]\n"
            + "".join(f'"{name}"="{r["version"]}"\n' for name, r in entries.items())
        )
        plan = self.generate("--dry-run")
        self.assertFalse(self.lock.exists())
        self.assertEqual(plan, self.generate())
        self.assertEqual({item["name"] for item in plan}, set(entries))
        locked = tomllib.loads(self.lock.read_text())["tools"]
        for key, old in entries.items():
            row = locked[key][0]
            self.assertEqual(row["backend"], old["backend"])
            for field, value in old.items():
                if field.startswith("platforms."):
                    self.assertEqual(row[field], value, (key, field))
        self.c.compare("lock", "--check", "--json")
        self.c.compare("lock", "--check", "--json", "-p", "linux-x64")
        before = self.lock.stat().st_mtime_ns
        self.assertEqual(self.generate(), [])
        self.assertEqual(self.lock.stat().st_mtime_ns, before)

    def test_exact_overrides_keep_latest_and_replace_attested_artifacts_together(self):
        self.c.config.write_text('[tools]\ngolangci-lint = "latest"\n')
        self.generate("golangci-lint@2.14.0")
        self.c.compare("lock", "--check", "--json")
        old = tomllib.loads(self.lock.read_text())["tools"]["golangci-lint"][0]
        self.assertEqual(old["specifiers"], ["latest"])
        self.assertEqual(self.generate(), [])
        self.c.assert_refused("lock", "--bump")
        self.c.assert_refused("lock", "golangci-lint@2.16.0", "-p", "linux-x64")
        self.assertEqual(
            self.generate("golangci-lint@2.16.0")[0]["old_versions"], ["2.14.0"]
        )
        new = tomllib.loads(self.lock.read_text())["tools"]["golangci-lint"][0]
        for key, item in old.items():
            if key.startswith("platforms."):
                self.assertEqual(new[key]["provenance"], "github-attestations")
                for field in ("url", "url_api", "checksum"):
                    self.assertNotEqual(item[field], new[key][field])
        self.assertEqual(
            self.c.config.read_text(), '[tools]\ngolangci-lint = "latest"\n'
        )
        self.c.compare("lock", "--check", "--json")

    def test_no_substitution_for_unknown_or_contradictory_release(self):
        self.c.config.write_text('[tools]\n"aqua:astral-sh/ruff"="0.17.4"\n')
        self.generate("-p", "linux-x64")
        old = self.lock.read_text()
        digest = tomllib.loads(old)["tools"]["aqua:astral-sh/ruff"][0][
            "platforms.linux-x64"
        ]["checksum"]
        self.lock.write_text(old.replace(digest, "sha256:" + "a" * 64))
        self.c.assert_refused("lock")
        self.lock.write_text(old)
        self.c.assert_refused("lock", "aqua:astral-sh/ruff@9.9.9")
        self.assertEqual(self.lock.read_text(), old)
        for name in ("aqua:other/ruff", "github:astral-sh/new-tool"):
            self.c.config.write_text(f'[tools]\n"{name}"="0.17.4"\n')
            self.c.assert_refused("lock")
            self.assertEqual(self.lock.read_text(), old)

    def test_catalog_contains_every_reviewed_target_once(self):
        rows = [
            line.split("|")
            for line in verify.SOURCE.read_text().splitlines()
            if line and line[0].isalnum() and "|" in line
        ]
        expected = []
        for repo, tag, workflow in verify.RELEASES:
            for platform in verify.target_list(repo):
                expected.append(
                    (
                        repo,
                        tag.removeprefix("v"),
                        platform,
                        tag,
                        verify.archive(repo, tag, platform),
                        workflow,
                    )
                )
        self.assertEqual([(r[0], r[1], r[2], r[3], r[4], r[7]) for r in rows], expected)
        self.assertEqual(len({(r[0], r[1], r[2]) for r in rows}), len(rows))
        for row in rows:
            self.assertRegex(row[5], r"^[1-9][0-9]*$")
            self.assertRegex(row[6], r"^[0-9a-f]{64}$")

    def test_release_verifier_rejects_duplicate_subjects_and_moved_assets(self):
        file = "ruff-x86_64-unknown-linux-gnu.tar.gz"
        digest = "a" * 64
        subject = {"name": file, "digest": {"sha256": digest}}
        statement = {"subject": [subject]}
        proof = [{"verificationResult": {"statement": statement}}]
        verify.check_subject(proof, file, digest)
        for extra in (
            subject,
            subject | {"name": "another"},
            subject | {"digest": {"sha256": "b" * 64}},
        ):
            statement["subject"] = [subject, extra]
            with self.assertRaisesRegex(ValueError, "signed subject"):
                verify.check_subject(proof, file, digest)
        release = {
            "tag_name": "0.17.4",
            "draft": False,
            "prerelease": False,
            "html_url": "https://github.com/other/ruff/releases/tag/0.17.4",
        }
        with patch.object(verify, "gh", return_value=release):
            with self.assertRaisesRegex(ValueError, "unexpected release"):
                list(verify.release_rows(self.c.project, *verify.RELEASES[0]))
