"""Recoverable pruning of disposable native slots and missing grants."""

import json
import stat
import subprocess
import unittest

from integration import test_upgrade_apply as fixture


class Prune(unittest.TestCase):
    def setUp(self):
        c = fixture.Apply()
        c.setUp()
        self.addCleanup(c.doCleanups)
        self.c = c
        self.cli = c.invoke
        self.nodes = c.data / "installs/node"
        self.old = self.nodes / "24.15.1"
        self.new = self.nodes / "26.18.1"
        self.saved = c.data / ".miseblood-removed/node"
        self.private = c.state / "miseblood"
        self.queue = self.private / "prune.json"
        for node in (self.old, self.new):
            self.receipt(node)

    def receipt(self, slot):
        marker = slot / ".miseblood.toml"
        marker.write_text(
            f'short="node"\nfull="core:node"\nversion="{slot.name}"\n'
            f'sha256="{"f" * 64}"\n'
        )
        return marker

    def snapshot(self):
        return {
            path: (path.lstat().st_ino, path.lstat().st_ctime_ns)
            for path in self.c.root.rglob("*")
        }

    def test_preview_and_named_recovery_move(self):
        original = self.new.stat().st_ino
        (self.new / "custom").write_text("preserve")
        before = self.snapshot()
        result = self.cli("prune", "--dry-run-code", "--json", status=1)
        self.assertEqual(
            json.loads(result.stdout),
            {"schema_version": 1, "tools": ["node@26.18.1"], "missing_grants": 0},
        )
        self.assertNotIn(str(self.c.root), result.stdout)
        self.assertEqual(self.cli("prune", "--dry-run-code", "python").stdout, "")
        self.assertEqual(self.cli("prune", "--tools", "node@24.15.1").stdout, "")
        self.assertEqual(self.snapshot(), before)
        result = self.cli("prune", "--tools", "node")
        self.assertIn("moved node@26.18.1 to recovery", result.stdout)
        self.assertTrue(self.old.exists())
        self.assertFalse(self.new.exists())
        saved = self.saved / self.new.name
        self.assertEqual(saved.stat().st_ino, original)
        self.assertEqual((saved / "custom").read_text(), "preserve")
        self.assertEqual(stat.S_IMODE(self.saved.stat().st_mode), 0o700)
        self.assertEqual(self.cli("prune", "--dry-run-code").stdout, "")

    def test_global_trusted_and_locked_selections_are_preserved(self):
        self.c.global_config.write_text('[tools]\nnode="26"\n')
        self.assertEqual(self.cli("prune", "--tools").stdout, "")
        self.c.global_config.unlink()
        sibling = self.c.root / "sibling"
        sibling.mkdir()
        (sibling / "mise.toml").write_text('[tools]\nnode="latest"\n')
        env = self.c.env["MISEBLOOD_TRUSTED_CONFIG_PATHS"] + f":{sibling}"
        self.assertEqual(
            self.cli("prune", MISEBLOOD_TRUSTED_CONFIG_PATHS=env).stdout, ""
        )
        self.c.config.write_text('[tools]\nnode="latest"\n')
        self.c.lock.write_text(fixture.LOCK.replace('["24"]', '["latest"]'))
        result = self.cli("prune", "-n", MISE_LOCKED="1")
        self.assertEqual(result.stdout, "would move node@26.18.1 to recovery\n")
        self.assertTrue(self.old.exists())
        self.assertTrue(self.new.exists())

    def test_unsafe_roots_sources_and_invalid_options_never_move(self):
        before = self.snapshot()
        for key, value in [
            ("MISE_DATA_DIR", str(self.c.data)),
            ("MISEBLOOD_CACHE_DIR", str(self.c.data)),
            ("MISEBLOOD_STATE_DIR", str(self.c.cache)),
            ("MISEBLOOD_TRUSTED_CONFIG_PATHS", ""),
            ("MISE_VERIFY_INSTALLS", "true"),
        ]:
            self.cli("prune", status=None, **{key: value})
        for args in (
            ("--system",),
            ("--no-config",),
            ("--monorepo",),
            ("--configs", "node"),
            ("--json",),
            ("node@../slot",),
            ("node", "--dry-run", "--unknown"),
        ):
            self.cli("prune", *args, status=None)
        self.assertEqual(self.snapshot(), before)
        self.c.config.write_text(fixture.OLD + '[hooks]\npreinstall="touch executed"\n')
        self.cli("prune", status=None)
        self.assertTrue(self.new.exists())

    def test_bad_slots_and_process_working_directories_are_kept(self):
        for exclude in ("node", "core:node"):
            self.assertEqual(self.cli("prune", MISE_PRUNE_EXCLUDE=exclude).stdout, "")
        self.assertEqual(self.cli("prune", MISEBLOOD_TOOL_NODE="24").stdout, "")
        with subprocess.Popen(["/bin/sleep", "15"], cwd=self.new) as active:
            try:
                self.assertEqual(self.cli("prune").stdout, "")
            finally:
                active.terminate()
        self.assertIn("26.18.1", self.cli("prune", "-n").stdout)
        self.receipt(self.new).write_text("[broken")
        self.assertEqual(self.cli("prune").stdout, "")
        self.receipt(self.new)
        (self.nodes / "latest").symlink_to(self.new, target_is_directory=True)
        self.assertEqual(self.cli("prune").stdout, "")
        self.assertTrue(self.new.exists())

    def test_schedule_is_private_and_does_not_run_early(self):
        result = self.cli("up", "-b", "--installed")
        self.assertIn("scheduled node@24.15.1", result.stderr)
        self.assertEqual(self.c.config.read_text(), fixture.OLD.replace("24", "26"))
        self.assertEqual(stat.S_IMODE(self.queue.stat().st_mode), 0o600)
        pending = json.loads(self.queue.read_text())["pending"]
        self.assertEqual(pending[0]["slot"]["version"], self.old.name)
        self.assertEqual(pending[0]["slot"]["inode"], self.old.stat().st_ino)
        before = self.snapshot()
        self.assertEqual(self.cli("prune", "--scheduled").stdout, "")
        self.assertNotIn(
            "node",
            json.loads(
                self.cli("outdated", "--installed", "--inactive", "--json").stdout
            ),
        )
        result = self.cli("up", "--installed", "--inactive", "--prune", "--dry-run")
        self.assertIn("24.15.1", result.stdout + result.stderr)
        self.assertEqual(before, self.snapshot())
        self.assertIn("24.15.1", self.cli("prune", "--dry-run").stdout)
        self.cli("prune", "--tools", "node")
        self.assertEqual(json.loads(self.queue.read_text())["pending"], [])
        self.assertFalse(self.old.exists())
        self.assertTrue(self.new.exists())

    def test_inactive_and_active_updates_share_new_release(self):
        self.c.install("node", "18.0.1")
        self.receipt(self.nodes / "18.0.1")
        result = self.cli("up", "--installed", "--inactive", "-b")
        self.assertEqual(result.stderr.count("upgraded node@26.18.1"), 1)
        self.assertEqual(self.c.config.read_text(), fixture.OLD.replace("24", "26"))
        pending = json.loads(self.queue.read_text())["pending"]
        self.assertCountEqual(
            [row["slot"]["version"] for row in pending], ["18.0.1", "24.15.1"]
        )

    def test_prune_respects_managed_lockfile_and_cadence_options(self):
        text = (
            "[settings]\nlockfile=true\n[tools]\n"
            'node={version="24",auto_update="7d",bump=false}\n'
        )
        self.c.config.write_text(text)
        self.c.lock.write_text(fixture.LOCK)
        result = self.cli("prune", "-n", MISE_LOCKED="1")
        self.assertEqual(result.stdout, "would move node@26.18.1 to recovery\n")
        for invalid in (
            text + '[hooks]\npreinstall="touch executed"\n',
            text.replace("bump=false", 'custom="unsupported"'),
        ):
            self.c.config.write_text(invalid)
            before = self.snapshot()
            self.cli("prune", status=None, MISE_LOCKED="1")
            self.assertEqual(self.snapshot(), before)

    def test_due_schedule_rechecks_replacement_and_activation(self):
        self.cli("up", "-b", "--installed", MISE_UPGRADE_PRUNE_AFTER="0s")
        self.c.config.write_text(fixture.OLD)
        self.assertEqual(self.cli("prune", "--scheduled").stdout, "")
        self.c.config.write_text(fixture.OLD.replace("24", "26"))
        self.assertIn("24.15.1", self.cli("prune", "--scheduled", "-n").stdout)
        backup = self.c.root / "old"
        self.old.rename(backup)
        self.c.install("node", self.old.name)
        self.receipt(self.old)
        self.assertEqual(self.cli("prune", "--scheduled").stdout, "")
        self.assertTrue(self.old.exists())
        self.assertTrue(backup.exists())
        self.assertFalse(self.saved.exists())
        result = self.cli("outdated", "--installed", "--inactive", "--json")
        self.assertEqual(json.loads(result.stdout)["node"]["current"], "24.15.1")

    def test_due_schedule_retires_only_the_replaced_native_slot(self):
        self.cli("up", "-b", "--installed", MISE_UPGRADE_PRUNE_AFTER="0s")
        self.c.install("node", "18.0.1")
        self.receipt(self.nodes / "18.0.1")
        self.cli("prune", "--scheduled")
        self.assertFalse(self.old.exists())
        self.assertTrue((self.saved / self.old.name).exists())
        self.assertTrue((self.nodes / "18.0.1").exists())
        self.assertEqual(json.loads(self.queue.read_text())["pending"], [])

    def test_immediate_pruning_and_explicit_opt_out(self):
        self.cli("up", "-b", "--installed", "--no-prune")
        self.assertTrue(self.old.exists())
        self.assertFalse(self.queue.exists())
        self.c.config.write_text(fixture.OLD)
        self.cli("up", "-b", "--installed", "--prune", MISE_PRUNE_EXCLUDE="node")
        self.assertTrue(self.old.exists())
        self.c.config.write_text(fixture.OLD)
        self.cli("up", "-b", "--installed", "--prune")
        self.assertFalse(self.old.exists())
        self.assertTrue((self.saved / self.old.name).exists())
        self.assertFalse(self.queue.exists())

    def test_immediate_pruning_keeps_a_shadowed_global_selection(self):
        self.c.global_config.write_text(fixture.OLD)
        self.cli("up", "-b", "--installed", "--prune")
        self.assertTrue(self.old.exists())
        self.assertEqual(self.c.config.read_text(), fixture.OLD.replace("24", "26"))

    def test_unuse_prunes_exact_selector_only_and_rechecks_global_defaults(self):
        self.cli("unuse", "node@24")
        self.assertNotIn("node", self.c.config.read_text())
        self.assertTrue((self.saved / self.old.name).exists())
        self.assertTrue(self.new.exists())
        self.c.config.write_text(fixture.OLD.replace("24", "26"))
        self.c.global_config.write_text(fixture.OLD.replace("24", "26"))
        self.cli("unuse", "node")
        self.assertTrue(self.new.exists())
        self.assertNotIn("node", self.c.config.read_text())
        self.assertIn("node", self.c.global_config.read_text())

    def test_bare_unuse_moves_only_owned_versions_and_respects_opt_out(self):
        self.c.install("node", "18.0.1")
        self.cli("unuse", "--no-prune", "node")
        self.assertTrue(self.old.exists() and self.new.exists())
        self.c.config.write_text(fixture.OLD)
        self.cli("unuse", "node")
        self.assertTrue((self.saved / self.old.name).exists())
        self.assertTrue((self.saved / self.new.name).exists())
        self.assertTrue((self.nodes / "18.0.1").exists())

    def test_unuse_disallows_pruning_when_selection_edit_fails(self):
        before = self.snapshot()
        for args in (("node", "node"), ("--unknown", "node"), ("node@24.x",)):
            self.cli("unuse", *args, status=None)
        self.assertEqual(before, self.snapshot())
        self.c.lock.write_text(fixture.LOCK)
        before = self.snapshot()
        self.cli("unuse", "node", status=None)
        self.assertEqual(before, self.snapshot())
        self.c.lock.unlink()
        self.cli("unuse", "node", MISE_PRUNE_EXCLUDE="node")
        self.assertNotIn("node", self.c.config.read_text())
        self.assertTrue(self.old.exists() and self.new.exists())

    def test_malformed_schedule_cannot_redirect_state_or_config_writes(self):
        self.private.mkdir(mode=0o700)
        foreign = self.c.root / "foreign"
        foreign.write_text("other data")
        self.queue.symlink_to(foreign)
        self.cli("prune", status=None)
        self.cli("up", "-b", "--installed", status=None)
        self.assertEqual(self.c.config.read_text(), fixture.OLD)
        self.assertEqual(foreign.read_text(), "other data")
        self.assertTrue(self.old.exists())
        self.queue.unlink()
        self.queue.write_text('{"schema_version":2,"pending":[]}')
        self.cli("prune", status=None)
        self.assertTrue(self.new.exists())

    def test_configs_forgets_only_confirmed_missing_native_grants(self):
        del self.c.env["MISEBLOOD_TRUSTED_CONFIG_PATHS"]
        sibling = self.c.root / "second"
        sibling.mkdir()
        self.cli("trust", str(self.c.project))
        self.cli("trust", str(sibling))
        sibling.rmdir()
        trust = self.private / "trusted.json"
        before = trust.read_bytes()
        result = self.cli("prune", "--configs", "--dry-run", "--json")
        self.assertEqual(json.loads(result.stdout)["missing_grants"], 1)
        self.assertEqual(trust.read_bytes(), before)
        self.cli("prune", "--configs")
        roots = json.loads(trust.read_bytes())["roots"]
        self.assertEqual([root["path"] for root in roots], [str(self.c.project)])
        self.assertTrue(self.new.exists())
