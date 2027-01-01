"""Composite host inspection and explicit local runs in a synthetic home."""

import json
from pathlib import Path

from integration.test_bootstrap import BootstrapFixture


class BootstrapStatus(BootstrapFixture):
    def setUp(self):
        super().setUp()
        self.state = Path(self.env["MISE_STATE_DIR"]) / "miseblood/bootstrap"
        self.record = self.state / "last-applied.json"
        self.config.write_text(
            """[tools]
node = "24"
go = "1.22.4"
python = "system"
[tasks.bootstrap]
run = "touch forbidden-operation"
[bootstrap.files."~/file"]
content = "hidden-marker"
[bootstrap.mise_shell_activate]
bashrc = true
"""
        )
        node = Path(self.env["MISE_DATA_DIR"]) / "installs/node/24.9.2/bin/node"
        node.parent.mkdir(parents=True)
        node.write_text("#!/bin/sh\ntouch forbidden-operation\n")
        node.chmod(0o700)

    def test_whole_status_and_dry_run_match_upstream_without_running_tasks(self):
        result = self.compare("status", "-J", "--missing", code=1)
        rows = json.loads(result)
        self.assertIsNone(rows["last_applied"])
        self.assertEqual(rows["tools"][0]["resolved_version"], "24.9.2")
        self.assertNotIn("hidden-marker", result)
        self.assertNotIn("forbidden-operation", result)
        self.compare("status", "--missing", code=1)
        self.compare("--dry-run")
        self.compare("--dry-run", "--only", "files,mise-shell-activate")
        self.compare("--dry-run", "--skip", "files,tools,task")
        self.assertEqual(list(self.home.iterdir()), [])
        self.assertFalse(self.state.exists())

    def test_full_apply_checks_tools_and_task_first_and_never_delegates(self):
        self.bootstrap("--yes", code=1)
        self.bootstrap("--skip", "task", "--yes", code=1)
        self.bootstrap("--skip", "tools", "--yes", code=1)
        self.bootstrap("--only", "files", "--skip", "task", "--yes", code=1)
        self.bootstrap("--only", "task", "--yes", code=1)
        self.bootstrap("--only", "packages", "--yes", code=1)
        self.assertEqual(list(self.home.iterdir()), [])
        self.assertFalse(self.state.exists())
        self.bootstrap("--skip", "tools,task", "--yes")
        self.assertEqual((self.home / "file").read_text(), "hidden-marker")
        self.assertTrue((self.home / ".bashrc").exists())
        self.assertTrue(self.record.is_file())
        self.assertEqual(self.state.stat().st_mode & 0o777, 0o700)
        self.assertEqual(self.record.stat().st_mode & 0o777, 0o600)
        record = json.loads(self.record.read_text())
        self.assertEqual(record["schema"], 1)
        self.assertEqual(record["skip"], ["tools", "task"])
        self.assertEqual(record["steps"]["file"]["changed"], 1)
        self.assertTrue(record["config_hash"].startswith("sha256:"))
        self.assertNotIn("hidden-marker", self.record.read_text())
        self.assertNotIn("forbidden-operation", self.record.read_text())
        self.assertEqual(
            json.loads(self.bootstrap("status", "--json").stdout)["last_applied"],
            record,
        )
        self.bootstrap("--only", "files", "--yes")
        next_record = json.loads(self.record.read_text())
        self.assertEqual(record["config_hash"], next_record["config_hash"])
        self.assertEqual(next_record["steps"]["file"]["unchanged"], 1)
        self.assertEqual(next_record["only"], ["files"])

    def test_last_applied_is_independent_of_project_discovery_and_rejects_links(self):
        self.compare("status", "--last-applied", "-J")
        self.bootstrap("--only=files", "-y", USER="fixture")
        record = self.record.read_text()
        self.config.write_text("invalid TOML")
        result = self.bootstrap("status", "--last-applied", "--json")
        self.assertEqual(json.loads(result.stdout), json.loads(record))
        self.assertEqual(json.loads(record)["user"], "fixture")
        self.record.unlink()
        self.record.symlink_to(self.config)
        self.bootstrap("status", "--last-applied", "--json", code=1)
        self.assertEqual(self.config.read_text(), "invalid TOML")

    def test_conflicting_profile_stops_batch_and_unsupported_parts_are_explicit(self):
        startup = self.home / ".bashrc"
        startup.write_text('eval "$(mise activate bash)"\n')
        self.bootstrap("--only", "files,shell", "-y", code=1)
        self.assertFalse((self.home / "file").exists())
        self.assertFalse(self.state.exists())
        self.config.write_text(
            '[bootstrap.services.example]\nstate="started"\n'
            '[bootstrap.files."~/only-file"]\ncontent="safe"\n'
        )
        self.bootstrap("status", "--json", code=1)
        self.bootstrap("--yes", code=1)
        self.assertFalse((self.home / "only-file").exists())
        self.bootstrap("--only", "files", "-y")
        self.assertEqual((self.home / "only-file").read_text(), "safe")
