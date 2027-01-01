"""User unit previews with synthetic runtime directories and no live bus."""

import json

from integration.test_bootstrap import BootstrapFixture


class BootstrapSystemd(BootstrapFixture):
    def setUp(self):
        super().setUp()
        self.config.write_text(
            """[bootstrap.linux.systemd.units.sync]
exec_start = "touch forbidden-operation"
environment = { EXAMPLE = "private-value" }
type = "oneshot"
start = false
wanted_by = []

[bootstrap.linux.systemd.units.sync-timer]
on_calendar = "daily"
unit = "sync"
persistent = true

[bootstrap.linux.systemd.units.old]
state = "absent"

[bootstrap.linux.systemd.units.skip]
skip = true
"""
        )

    def manager(self):
        runtime = self.root / "runtime"
        (runtime / "systemd/private").mkdir(parents=True)
        self.env["XDG_RUNTIME_DIR"] = str(runtime)

    def compare_units(self, *args, code=0):
        self.assertTrue("status" in args or "--dry-run" in args)
        original = self.bootstrap(*args, binary=self.reference, code=code)
        native = self.bootstrap(*args, code=code)
        self.assertNotIn("private-value", native.stdout + native.stderr)
        self.assertNotIn("forbidden-operation", native.stdout + native.stderr)
        self.assertNotIn("dev.mise.", native.stdout)
        normalized = native.stdout.replace("dev.miseblood.", "dev.mise.")
        if {"--json", "-J"} & set(args):
            self.assertEqual(json.loads(normalized), json.loads(original.stdout))
        else:
            self.assertEqual(normalized.rstrip(), original.stdout.rstrip())
        return native.stdout

    def test_unavailable_without_a_user_bus(self):
        self.compare("linux", "systemd-units", "status", "--json", "--missing")
        self.compare_units("status", "-J", "--missing")
        self.compare("plan", "-J")
        self.compare_units("linux", "systemd", "status")
        self.compare("--dry-run", "--only", "linux-systemd-units")
        self.assertFalse(any(self.home.iterdir()))

    def test_discovery_missing_timer_service_and_absent_unit(self):
        self.manager()
        self.compare_units(
            "linux", "systemd-units", "status", "-J", "--missing", code=1
        )
        self.compare_units("systemd", "status")
        self.compare_units("status", "--json", "--missing", code=1)
        self.compare_units("linux", "systemd", "apply", "--dry-run")
        self.compare_units("--dry-run", "--only", "systemd")
        self.assertFalse(any(self.home.iterdir()))

    def test_existing_files_never_trigger_subprocesses_or_mutations(self):
        self.manager()
        units = self.home / ".config/systemd/user"
        units.mkdir(parents=True)
        for unit in (
            "dev.mise.sync.service",
            "dev.miseblood.old.service",
            "dev.miseblood.old.timer",
            "dev.miseblood.sync-timer.timer",
        ):
            (units / unit).write_text("test")
        result = self.bootstrap("systemd", "status", "-J", "--missing", code=1)
        entries = json.loads(result.stdout)["systemd"]["units"]
        self.assertEqual(
            [entry["state"] for entry in entries],
            ["missing", "unknown", "present", "present"],
        )
        self.assertNotIn("active", entries[1])
        self.assertTrue(entries[2]["unit"].endswith(".timer"))
        self.bootstrap("systemd", "apply", "--dry-run", code=1)
        self.bootstrap("linux", "systemd-units", "apply", "--yes", code=1)
        self.assertEqual([p.read_text() for p in units.iterdir()], ["test"] * 4)

    def test_invalid_directives_and_preflight_do_not_change_files(self):
        self.config.write_text(
            self.config.read_text()
            + '\n[bootstrap.files."~/note"]\ncontent = "protected"\n'
        )
        self.bootstrap("--yes", code=1)
        self.assertFalse((self.home / "note").exists())
        self.bootstrap("--skip", "systemd", "--dry-run")
        for declaration in (
            '"../file" = { state = "absent" }',
            'a = { unit = "another" }',
            'a = { on_calendar = "daily", exec_start = "/bin/true" }',
            'a = { exec_start = "   " }',
            'a = { exec_start = "/bin/true", nice = 45 }',
            'a = { exec_start = "/bin/true", umask = "087" }',
            'a = { exec_start = "/bin/true", wanted_by = "target" }',
            'a = { exec_start = "/bin/true", restart_when = {} }',
        ):
            with self.subTest(declaration):
                self.config.write_text(
                    "[bootstrap.linux.systemd.units]\n" + declaration
                )
                self.bootstrap("systemd", "status", "--json", code=1)
                self.bootstrap("systemd", "apply", "--dry-run", code=1)

    def test_empty_configuration_and_absent_only(self):
        self.config.write_text("")
        self.compare("systemd", "status", "-J")
        self.manager()
        self.config.write_text(
            '[bootstrap.linux.systemd.units.old]\nstate = "absent"\n'
        )
        self.compare_units("systemd", "status", "--json", "--missing")
        self.compare_units("systemd", "apply", "--dry-run")
