"""Native task artifacts are local, opt-in and bounded by task identity."""

import json
import os
import shutil

from integration.task_case import TaskCase


class TaskArtifacts(TaskCase):
    def setUp(self):
        super().setUp()
        self.cache = self.root / "cache" / "miseblood-artifacts-v1"
        self.source = self.p / "in"
        self.output = self.p / "out"
        self.count = self.p / "count"
        self.source.write_bytes(b"first\x00binary")
        self.config.write_text("""\
[settings]
experimental=true
[tasks.build]
alias="b"
sources=["in"]
outputs=["out"]
cache={enabled=true,env=["FLAVOR"]}
run="cat in > out; echo x >> count; echo stdout; echo stderr >&2"
""")

    def runs(self):
        return len(self.count.read_text().splitlines())

    def entries(self, task="build"):
        return json.loads(self.call("cache", "task", "-J", task).stdout)[0]["entries"]

    def test_preview_is_pure_and_hit_replays_both_streams_without_running(self):
        self.compare("cache", "task", "-J", "build")
        self.compare("cache", "task", "build")
        self.call("run", "-n", "build")
        self.call("run", "-n", "--json", "build")
        self.assertFalse(self.cache.exists())
        self.assertFalse(self.count.exists())
        for _ in range(2):
            result = self.call("run", "-q", "b")
            self.assertEqual((result.stdout, result.stderr), ("stdout\n", "stderr\n"))
            self.assertEqual(self.output.read_bytes(), self.source.read_bytes())
            self.output.unlink()
        self.assertEqual(self.runs(), 1)
        (row,) = self.entries()
        self.assertTrue(row["current"])
        self.assertEqual(row["outputs"], ["out"])
        self.assertGreater(row["size_bytes"], row["restored_bytes"])
        self.assertGreater(row["execution_duration_ns"], 0)
        self.assertTrue(row["artifact_checksum"].startswith("sha256:"))
        self.assertEqual(len(row["key"]), 64)
        (entry,) = self.cache.rglob("*.json")
        self.assertEqual(entry.stat().st_mode & 0o777, 0o600)
        self.assertEqual(entry.parent.stat().st_mode & 0o777, 0o700)

    def test_source_content_cache_env_and_args_change_keys_but_unlisted_env_does_not(
        self,
    ):
        self.call("run", "-q", "build", UNUSED="a")
        stamp = self.source.stat().st_mtime_ns
        self.source.write_bytes(b"second")
        os.utime(self.source, ns=(stamp, stamp))
        self.call("run", "-q", "build", UNUSED="b")
        self.assertEqual(self.output.read_bytes(), b"second")
        self.source.write_bytes(b"first\x00binary")
        self.call("run", "-q", "build", UNUSED="c")
        self.assertEqual(self.output.read_bytes(), self.source.read_bytes())
        self.assertEqual(self.runs(), 2)
        self.call("run", "-q", "build", FLAVOR="private-flavor")
        self.call("run", "-q", "build", FLAVOR="private-flavor")
        self.assertEqual(self.runs(), 3)
        self.config.write_text(
            self.config.read_text().replace("echo stderr >&2", "echo stderr >&2; :")
        )
        self.call("run", "-q", "build", "private-argument")
        self.call("run", "-q", "build", "other")
        self.assertEqual(self.runs(), 5)
        self.assertEqual(len(self.entries()), 5)
        for entry in self.cache.rglob("*.json"):
            self.assertNotIn("private-flavor", entry.read_text())
            self.assertNotIn("private-argument", entry.read_text())

    def test_cache_modes_and_force(self):
        self.call("run", "-q", "--task-cache=read-only", "build")
        self.assertEqual(self.entries(), [])
        self.call("run", "-q", "build", MISE_TASK_CACHE="read-write")
        self.output.unlink()
        self.call("run", "-q", "--task-cache", "read-only", "build")
        self.assertTrue(self.output.exists())
        self.assertEqual(self.runs(), 2)
        self.call("run", "-q", "--task-cache=write-only", "build")
        self.call("run", "-q", "--force", "build")
        self.assertEqual(self.runs(), 4)
        self.output.unlink()
        self.call("run", "-q", "build", MISE_TASK_CACHE="off")
        self.call("run", "-q", "build", MISE_TASK_CACHE="invalid", status=1)
        self.assertEqual(self.runs(), 5)

    def test_scoped_clear_preserves_outputs_neighbors_and_unrelated_files(self):
        self.config.write_text(
            self.config.read_text()
            + """
[tasks.check]
cache={enabled=true}
sources=["in"]
outputs=[]
run="echo check"
"""
        )
        self.call("run", "-q", "build", ":::", "check")
        (entry,) = [
            path
            for path in self.cache.rglob("*.json")
            if self.entries()[0]["key"] in path.name
        ]
        neighbor = entry.parent / "keep"
        neighbor.write_text("unrelated")
        before = self.entries()
        dry = self.call("cache", "clear", "--task=b", "--dry-run", "-J")
        self.assertEqual(json.loads(dry.stdout)[0]["entries"], before)
        self.assertEqual(self.entries(), before)
        self.call("cache", "clear", "--task", "b")
        self.assertEqual(self.entries(), [])
        self.assertEqual(len(self.entries("check")), 1)
        self.assertEqual(neighbor.read_text(), "unrelated")
        self.assertEqual(self.output.read_bytes(), self.source.read_bytes())

    def test_explicit_directories_include_empty_folders_and_executable_modes(self):
        self.config.write_text("""\
[settings]
experimental=true
[task_config.cache]
enabled=true
[tasks.bundle]
sources=["*.source"]
outputs=["dist"]
run=[
    "mkdir -p dist/bin dist/empty",
    "cat *.source > dist/bin/test; chmod 755 dist/bin/test; echo x >> count",
]
""")
        (self.p / "a.source").write_bytes(b"\x00\xff")
        for i in range(2):
            self.call("run", "-q", "bundle")
            binary = self.p / "dist/bin/test"
            self.assertEqual(binary.read_bytes(), b"\x00\xff")
            self.assertEqual(binary.stat().st_mode & 0o777, 0o755)
            self.assertTrue((self.p / "dist/empty").is_dir())
            if i == 0:
                shutil.rmtree(self.p / "dist")
        self.assertEqual(self.runs(), 1)

    def test_failure_mutated_source_and_corrupt_payload_do_not_get_replayed(self):
        original = self.config.read_text()
        self.config.write_text(original.replace("cat in > out", "exit 11"))
        self.call("run", "-q", "build", status=11)
        self.assertEqual(self.entries(), [])
        self.config.write_text(original.replace("cat in > out", "echo change >> in"))
        self.call("run", "-q", "build")
        self.assertEqual(self.entries(), [])
        self.config.write_text(original)
        self.call("run", "-q", "build")
        (entry,) = self.cache.rglob("*.json")
        data = json.loads(entry.read_text())
        data["payload"]["outputs"][0]["path"] = "../other"
        entry.write_text(json.dumps(data))
        self.output.unlink()
        self.call("run", "-q", "build")
        self.assertEqual(self.runs(), 3)
        self.assertFalse((self.root / "other").exists())

    def test_explicit_guards_are_never_silently_disabled(self):
        original = self.config.read_text()
        for before, after in (
            ("experimental=true", "experimental=false"),
            ('outputs=["out"]', 'outputs=["../out"]'),
            ('outputs=["out"]', 'outputs=["in"]'),
            ('outputs=["out"]', 'outputs=["mise.toml"]'),
            ('outputs=["out"]', ""),
            ('sources=["in"]', ""),
            ("enabled=true", "enabled=true,sandbox=true"),
            ("enabled=true", "enabled=true,audit=true"),
            ("enabled=true", "enabled=true,command_inputs=['touch bad']"),
        ):
            with self.subTest(after=after):
                self.config.write_text(original.replace(before, after))
                self.call("run", "-q", "build", status=1)
                self.assertFalse(self.output.exists())
                self.assertFalse((self.p / "bad").exists())
        self.config.write_text(original.replace("enabled=true", "sandbox=true"))
        self.call("run", "-q", "--task-cache=off", "build", status=1)
        self.assertFalse(self.count.exists())

    def test_cache_and_output_links_never_redirect_writes(self):
        self.call("run", "-q", "build")
        external = self.root / "external"
        external.write_text("keep")
        self.output.unlink()
        self.output.symlink_to(external)
        self.call("run", "-q", "build", status=1)
        self.assertEqual(external.read_text(), "keep")
        self.output.unlink()
        original = self.cache.with_suffix(".old")
        self.cache.rename(original)
        self.cache.symlink_to(original)
        self.call("cache", "clear", "--task", "build", status=1)
        self.assertEqual(len(list(original.rglob("*.json"))), 1)
        self.call("run", "-q", "build")
        self.assertEqual(self.runs(), 2)

    def test_output_larger_than_pipe_capacity_is_drained_before_waiting(self):
        self.config.write_text(
            self.config.read_text().replace(
                "echo stdout; echo stderr >&2",
                "head -c 180000 /dev/zero; head -c 220000 /dev/zero >&2",
            )
        )
        for _ in range(2):
            p = self.call("run", "-q", "build")
            self.assertEqual(len(p.stdout), 180000)
            self.assertEqual(len(p.stderr), 220000)
        self.assertEqual(self.runs(), 1)

    def test_whole_cache_clear_preserves_foreign_and_unrecognized_entries(self):
        self.call("run", "-q", "build")
        self.call("run", "-q", "build", FLAVOR="other")
        self.assertEqual(len(self.entries()), 2)
        unknown = self.cache / "keep"
        unknown.write_text("unrelated")
        env = {
            f"MISEBLOOD_{key}_DIR": self.env[f"MISE_{key}_DIR"]
            for key in ("DATA", "STATE", "CACHE")
        }
        env.update({f"MISE_{key}_DIR": None for key in ("DATA", "STATE", "CACHE")})
        for malformed in (
            ("--task",),
            ("--task=",),
            ("--task", "--json"),
            ("--task=b", "node"),
            ("--task", "b", "--outdate"),
            ("--task=b", "--task=b"),
        ):
            self.call("cache", "clear", *malformed, status=None, **env)
        for other in (("clear", "node"), ("clear", "--outdate"), ("prune",)):
            self.call("cache", *other, **env)
        dry = json.loads(self.call("cache", "clear", "--dry-run", "-J", **env).stdout)
        self.assertTrue(dry["dry_run"])
        self.assertEqual(len(self.entries()), 2)
        paths = sorted(
            str(p.relative_to(self.cache.parent)) for p in self.cache.rglob("*.json")
        )
        self.assertEqual(dry["paths"], paths)
        self.assertEqual(dry["files"], 2)
        self.assertEqual(
            dry["bytes"], sum(p.stat().st_size for p in self.cache.rglob("*.json"))
        )
        actual = json.loads(self.call("cache", "clear", "-J", **env).stdout)
        self.assertEqual(actual, dry | {"dry_run": False})
        self.assertEqual(self.entries(), [])
        self.assertEqual(unknown.read_text(), "unrelated")
        self.assertEqual(self.output.read_bytes(), self.source.read_bytes())

    def test_dependency_keys_and_config_defaults_invalidate_dependents(self):
        self.config.write_text("""\
[settings]
experimental=true
[task_config]
global_env=["FLAVOR"]
cache={enabled=true}
[tasks.prep]
sources=["in"]
outputs=["out"]
run="cat in > out"
[tasks.build]
depends=["prep"]
sources=["mise.toml"]
outputs=[]
run="echo x >> count"
""")
        self.call("run", "-q", "build")
        self.call("run", "-q", "build")
        self.assertEqual(self.runs(), 1)
        self.source.write_text("changed")
        self.call("run", "-q", "build")
        self.call("run", "-q", "build", FLAVOR="different")
        self.assertEqual(self.runs(), 3)
        self.assertEqual(len(self.entries()), 3)
