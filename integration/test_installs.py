"""Identity layout inventory and selection in isolated native roots."""

import concurrent.futures
import fcntl
import json
import subprocess
import unittest
from pathlib import Path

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

    def install(self, script=fixture.PROGRAM, legacy=False):
        self.c.release(fixture.tar([(fixture.NODE, script)]))
        self.invoke(
            "install",
            "--locked",
            "--archive",
            "release",
            MISE_INSTALL_LAYOUT="legacy" if legacy else "identity",
        )

    def installed(self):
        return json.loads(self.invoke("installs", "ls", "--json"))

    @property
    def logical(self):
        return self.installs / "node/1.2.3"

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

    def test_locked_install_matches_rust_and_runs_the_native_variant(self):
        self.install()
        row = self.installed()[0]
        self.assertTrue(row["pinned"])
        self.assertFalse(row["selected"])
        self.assertEqual(row["mode"], "resolved")
        self.assertEqual(self.logical.resolve(), Path(row["dir"]))
        self.assertEqual(self.invoke("current", "node"), "1.2.3\n")
        self.assertEqual(self.invoke("where", "node").strip(), row["dir"])
        self.assertEqual(self.invoke("exec", "--", "node", "ok"), "tool:ok\n")
        status = json.loads(self.invoke("status", "--json"))
        self.assertTrue(status["tools"][0]["installed"])
        self.assertEqual(status["tools"][0]["version"], "1.2.3")
        for args in (("installs", "ls", "-J"), ("installs",), ("where", "node")):
            self.assertEqual(self.invoke(*args), self.invoke(*args, baseline=True))
        before = self.snapshot()
        self.invoke("install", "--locked", "--archive", "release")
        self.assertEqual(before, self.snapshot())
        self.assertEqual(len(json.loads(self.invoke("ls", "--json"))["node"]), 1)

    def test_default_selection_cannot_override_another_projects_checksum(self):
        self.install()
        first = self.installed()[0]
        first_lock = self.c.lock.read_text()
        self.install(b"#!/bin/sh\nprintf second\n")
        second = next(v for v in self.installed() if v["name"] != first["name"])
        self.assertEqual(self.invoke("exec", "--", "node"), "second")
        self.c.lock.unlink()
        self.invoke("current", "node", status=None)
        self.invoke("installs", "select", first["name"])
        self.assertEqual(self.invoke("exec", "--", "node", "ok"), "tool:ok\n")
        self.invoke("installs", "select", second["dir"])
        self.assertEqual(self.invoke("exec", "--", "node"), "second")
        self.assertEqual(self.logical.resolve(), Path(second["dir"]))
        self.c.lock.write_text(first_lock)
        self.assertEqual(
            self.invoke("exec", "--", "node", "ok", MISE_LOCKED="1"), "tool:ok\n"
        )
        self.assertEqual(self.invoke("where", "node").strip(), first["dir"])
        for args in (
            ("installs", "ls", "--json"),
            ("where", "node"),
            ("where", "node@1"),
            ("where", "node@1.2.3"),
            ("where", "node", "1.2.3"),
            ("which", "--tool", "node@1", "node"),
            ("which", "--tool", "node@1.2.3", "node"),
            ("bin-paths", "node@1.2.3"),
        ):
            self.assertEqual(self.invoke(*args), self.invoke(*args, baseline=True))
        self.invoke(
            "which", "--tool", "node@1.2.3", "node", status=None, MISE_LOCKED="1"
        )
        for state in ("locked", "unlocked", "inactive"):
            if state == "unlocked":
                self.c.lock.unlink()
            elif state == "inactive":
                self.c.config.write_text("[tools]\n")
            for args in (
                ("ls",),
                ("ls", "--current"),
                ("ls", "--json"),
                ("ls", "--installed", "node", "--json"),
            ):
                with self.subTest(state=state, args=args):
                    actual = self.invoke(*args)
                    expected = self.invoke(*args, baseline=True)
                    if "--json" in args:
                        self.assertEqual(json.loads(actual), json.loads(expected))
                    else:
                        self.assertEqual(actual, expected)

    def test_concurrent_choices_keep_the_selection_and_version_link_together(self):
        self.install()
        self.install(b"#!/bin/sh\nprintf second\n")
        self.c.lock.unlink()
        rows = self.installed()
        before = {r["name"]: (Path(r["dir"]) / "bin/node").read_bytes() for r in rows}

        def choose(index):
            return subprocess.run(
                [fixture.BINARY, "installs", "select", rows[index % 2]["name"]],
                env=self.env,
                cwd=self.project,
                text=True,
                capture_output=True,
                timeout=8,
            ).returncode

        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            statuses = list(pool.map(choose, range(12)))
        self.assertTrue(all(status in (0, 1) for status in statuses))
        self.assertIn(0, statuses)
        selected = [r for r in self.installed() if r["selected"]]
        self.assertEqual(len(selected), 1)
        self.assertEqual(self.logical.resolve(), Path(selected[0]["dir"]))
        self.assertEqual(self.invoke("where", "node").strip(), selected[0]["dir"])
        self.assertFalse(list(self.installs.rglob(".choice-*")))
        for row in rows:
            self.assertEqual(
                (Path(row["dir"]) / "bin/node").read_bytes(), before[row["name"]]
            )

    def test_migration_preserves_old_path_and_files_with_locked_digest(self):
        self.install(legacy=True)
        old = self.logical.stat()
        (self.logical / "retained").write_text("local")
        before = self.snapshot()
        dry = self.invoke("installs", "migrate", "--dry-run", "node@1.2.3")
        self.assertIn("would migrate node@1.2.3", dry)
        self.assertEqual(
            self.invoke("installs", "migrate", "-n", "node@2.0.0"),
            "no legacy installations to migrate\n",
        )
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(dry, self.invoke("installs", "migrate", "-n", baseline=True))
        self.invoke("installs", "migrate", "node")
        row = self.installed()[0]
        self.assertTrue(row["pinned"])
        self.assertIn(row["dir"], dry)
        self.assertTrue(self.logical.is_symlink())
        self.assertEqual(Path(row["dir"]).stat().st_ino, old.st_ino)
        self.assertEqual((self.logical / "retained").read_text(), "local")
        self.assertEqual(self.invoke("exec", "--", "node", "ok"), "tool:ok\n")
        self.assertEqual(
            self.invoke("installs", "migrate"), "no legacy installations to migrate\n"
        )

    def test_migration_skips_busy_and_unknown_slots(self):
        self.install(legacy=True)
        self.c.lock.unlink()
        other = self.logical.parent / "1.2.5"
        other.mkdir()
        with subprocess.Popen(["/bin/sleep", "15"], cwd=self.logical) as active:
            try:
                self.assertNotIn(
                    "would migrate", self.invoke("installs", "migrate", "-n")
                )
            finally:
                active.terminate()
        self.invoke("installs", "migrate")
        self.assertTrue(self.installed()[0]["selected"])
        self.assertTrue(other.is_dir())
        self.assertFalse(other.is_symlink())
        self.assertEqual(self.invoke("current", "node"), "1.2.5\n")

    def test_unsafe_metadata_or_locks_never_replace_the_legacy_slot(self):
        self.install(legacy=True)
        old = self.logical.stat().st_ino
        meta = self.installs / ".mise"
        meta.mkdir()
        with (meta / "alloc.lock").open("w") as guard:
            fcntl.flock(guard, fcntl.LOCK_EX)
            self.invoke("installs", "migrate", status=None)
        other = self.root / "other"
        other.mkdir()
        (meta / "names").symlink_to(other)
        self.invoke("installs", "migrate", status=None)
        self.assertEqual(self.installed(), [])
        self.assertEqual(list(other.iterdir()), [])
        self.assertEqual(self.logical.stat().st_ino, old)
        self.assertFalse(self.logical.is_symlink())

    def test_mutations_reject_managed_store_overlap_and_untrusted_inputs(self):
        self.c.release(fixture.tar([(fixture.NODE, fixture.PROGRAM)]))
        for environment in (
            {"MISEBLOOD_USE_MISE_DIRS": "1"},
            {"MISEBLOOD_TRUSTED_CONFIG_PATHS": ""},
            {"MISE_VERIFY_INSTALLS": "true"},
            {"MISEBLOOD_CACHE_DIR": str(self.installs.parent)},
            {"MISE_DATA_DIR": str(self.installs.parent)},
        ):
            before = self.snapshot()
            self.invoke(
                "install",
                "--locked",
                "--archive",
                "release",
                status=None,
                **environment,
            )
            self.assertEqual(self.snapshot(), before)
        self.c.archive.write_text("wrong bytes")
        self.invoke("install", "--locked", "--archive", "release", status=None)
        self.assertFalse(self.logical.exists())
        self.assertEqual(self.installed(), [])

    def test_select_rejects_arbitrary_paths_and_malformed_markers(self):
        self.install()
        row = self.installed()[0]
        for arg in (
            "../other",
            str(self.root / row["name"]),
            "node",
            self.logical.name,
        ):
            self.invoke("installs", "select", arg, status=None)
        marker = Path(row["dir"]) / ".miseblood.toml"
        marker.write_text("[broken")
        before = self.snapshot()
        self.invoke("installs", "select", row["name"], status=None)
        self.invoke("exec", "--", "node", status=None)
        self.assertEqual(self.snapshot(), before)

    def test_select_does_not_replace_user_links_or_existing_directories(self):
        self.install()
        row = self.installed()[0]
        self.logical.unlink()
        other = self.root / "other"
        other.mkdir()
        self.logical.symlink_to(other)
        self.invoke("installs", "select", row["name"], status=None)
        self.assertEqual(self.logical.resolve(), other)
        self.logical.unlink()
        self.logical.mkdir()
        self.invoke("installs", "select", row["name"], status=None)
        self.assertFalse(self.logical.is_symlink())
        self.assertEqual(list(self.logical.iterdir()), [])
        self.assertFalse(self.installed()[0]["selected"])
        # A real directory at the link's former path is never a replacement
        # for an exact, usable pinned identity.
        self.assertEqual(self.invoke("where", "node").strip(), row["dir"])

    def test_selection_respects_tool_policies_and_rejects_other_options(self):
        self.install()
        row = self.installed()[0]
        self.invoke(
            "installs", "select", row["name"], MISE_DISABLE_TOOLS="node", status=None
        )
        self.invoke("installs", "select", row["name"], MISE_DISABLE_TOOLS="python")
        self.c.config.write_text('[tools]\nnode={version="1",build="other"}\n')
        for args in (
            ("where", "node"),
            ("exec", "--", "node"),
            ("status", "--json"),
            ("install", "--locked"),
        ):
            self.invoke(*args, status=None)

    def test_broken_selection_cannot_implicitly_activate_another_variant(self):
        self.install()
        row = self.installed()[0]
        self.invoke("installs", "select", row["dir"])
        selection = next((self.installs / ".mise/selections").glob("*.toml"))
        selection.write_text("[broken")
        self.assertEqual(self.invoke("where", "node").strip(), row["dir"])
        self.c.lock.unlink()
        self.invoke("exec", "--", "node", status=None)
        self.invoke("installs", "select", row["name"], status=None)
        self.assertEqual(selection.read_text(), "[broken")

    def test_archive_backend_with_configured_identity_layout_and_lockfile(self):
        tool = "github:acme/example"
        self.c.release(
            fixture.PROGRAM,
            tool=tool,
            url="https://github.com/acme/example/releases/download/1.2.3/example",
        )
        self.c.config.write_text(
            '[settings]\nexperimental=true\ninstall_layout="identity"\nlockfile=true\n'
            + self.c.config.read_text()
        )
        del self.env["MISE_EXPERIMENTAL"], self.env["MISE_INSTALL_LAYOUT"]
        self.invoke("install", "--archive", "release", tool)
        row = self.installed()[0]
        self.assertEqual(row["backend"], tool)
        self.assertTrue(row["name"].startswith("example-"))
        self.assertEqual(self.invoke("where", tool).strip(), row["dir"])
        self.assertEqual(self.invoke("exec", "--", "example", "ok"), "tool:ok\n")
