"""Verify the two independent task history stores in disposable projects."""

import fcntl
import hashlib
import json
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

from bench.workloads import Fixture, paired_env

ROOT = Path(__file__).resolve().parents[1]


def label(value):
    return hashlib.sha256(str(value).encode()).hexdigest()[:16]


class TaskHistory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.blood = Path(
            os.environ.get("MISEBLOOD_BIN", ROOT / "build/miseblood")
        ).resolve()
        cls.rust = Path(shutil.which(os.getenv("MISE_ORIGINAL_BIN", "mise"))).resolve()
        if cls.blood.samefile(cls.rust):
            raise ValueError("Expected separate Rust and Blood executables")

    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="mise-history-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        fixture = Fixture(self.root, "empty")
        self.env = fixture.env
        self.project = fixture.project
        self.state = Path(self.env["MISE_STATE_DIR"])
        self.native = self.state / "miseblood"
        self.directory = self.native / "task-history" / label(self.project)
        self.config = self.project / "mise.toml"
        self.config.write_text('[tasks]\nprobe="true"\n')

    def call(self, *args, binary=None, status=0, **env):
        result = subprocess.run(
            [binary or self.blood, *args],
            env=paired_env(
                {k: v for k, v in (self.env | env).items() if v is not None}
            ),
            cwd=self.project,
            stdin=subprocess.DEVNULL,
            text=True,
            capture_output=True,
            check=False,
            timeout=8,
        )
        if status is None:
            self.assertGreater(result.returncode, 0, args)
        else:
            self.assertEqual(result.returncode, status, (args, result.stderr))
        return result

    def summary(self, *extra, **kwargs):
        return json.loads(
            self.call(
                "tasks", "history", "--summary", "--json", *extra, **kwargs
            ).stdout
        )

    def file(self, task="probe"):
        return self.directory / f"{label(task)}.json"

    def records(self, task="probe"):
        data = json.loads(self.file(task).read_text())
        self.assertEqual(data["root"], str(self.project))
        self.assertEqual(data["version"], 1)
        return data["runs"]

    def test_schema_scope_privacy_and_independent_rust_readback(self):
        self.config.write_text(
            "[tasks.probe]\nalias='p'\nrun=['echo private-command','true']\n"
            "[tasks.other]\nrun='true'\n"
            "[tasks.fail]\nrun='exit 7'\n"
        )
        self.call("run", "-q", "probe", "rust-private", binary=self.rust)
        self.call("run", "-q", "other", binary=self.rust)
        upstream = self.state / "task-history"
        originals = {
            path: (path.read_bytes(), path.stat().st_mtime_ns)
            for path in upstream.rglob("*.json")
        }
        self.assertEqual(len(originals), 2)
        reference = self.summary(binary=self.rust)
        self.assertEqual(self.summary(), reference)
        self.assertEqual(self.summary("--source=native"), [])
        self.assertFalse(self.native.exists())

        for _ in range(2):
            self.call("run", "-q", "p", "private-argument", SECRET="private-env")
        self.call("run", "-q", "fail", status=7)
        self.assertEqual(self.summary("--source", "upstream"), reference)
        self.assertEqual(
            originals,
            {
                path: (path.read_bytes(), path.stat().st_mtime_ns)
                for path in upstream.rglob("*.json")
            },
        )
        for path in (self.native, self.native / "task-history", self.directory):
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o700)
        for path in self.directory.iterdir():
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertEqual(path.suffix, ".json")
            self.assertNotIn("private", path.read_text())
        for row in self.records():
            self.assertEqual(row["task"], "probe")
            self.assertEqual(row["args"], [])
            self.assertEqual(row["status"], "ok")
            self.assertEqual(row["exit_code"], 0)
            self.assertGreaterEqual(row["duration_ms"], 0)
            stamp = datetime.fromisoformat(row["started_at"])
            self.assertIs(stamp.tzinfo, UTC)
            self.assertEqual(stamp.microsecond % 1000, 0)
        (failure,) = self.records("fail")
        self.assertEqual((failure["status"], failure["exit_code"]), ("failed", 7))

        # Read the actual v1 files with the pinned reference, in a disposable
        # state root. No native timing values are substituted or normalized.
        native = self.summary("--source=native")
        self.assertEqual(
            native, self.summary(binary=self.rust, MISE_STATE_DIR=str(self.native))
        )
        actual = {item["task"]: item for item in self.summary()}
        self.assertEqual(set(actual), {"probe", "other", "fail"})
        self.assertEqual(actual["probe"]["runs"], 2)
        self.assertEqual(actual["fail"]["failures"], 1)
        self.assertIsNone(actual["fail"]["median_ms"])
        self.assertEqual(self.summary("p", "-J"), [actual["probe"]])
        info = json.loads(self.call("tasks", "info", "p", "--json").stdout)
        self.assertEqual(info["history"], actual["probe"])
        for task in json.loads(self.call("tasks", "--json").stdout):
            self.assertEqual(task["history"], actual[task["name"]])
        self.call("tasks", "history", "--summary", "--source=unknown", status=None)

    def test_rust_recording_switches_and_config_precedence(self):
        for index, (settings, variables, enabled) in enumerate(
            (
                ("", {}, True),
                ("", {"MISE_TASK_HISTORY": "0"}, False),
                ("", {"MISE_TASK_HISTORY": "False"}, False),
                ("", {"MISE_TASK_HISTORY": "nO"}, False),
                ("", {"MISE_TASK_HISTORY_LIMIT": "0"}, False),
                ("", {"MISE_TASK_HISTORY_LIMIT": "-1"}, False),
                ("history=false", {}, False),
                ("history=false", {"MISE_TASK_HISTORY": ""}, False),
                ("history=false", {"MISE_TASK_HISTORY": "1"}, True),
                ("history=false", {"MISE_TASK_HISTORY": "yes"}, True),
                ("history=false", {"MISE_TASK_HISTORY": "true"}, True),
                ("history_limit=0", {}, False),
                ("history_limit=0", {"MISE_TASK_HISTORY_LIMIT": "1"}, True),
                ("", {"MISE_TASK_HISTORY": "off"}, None),
                ("", {"MISE_TASK_HISTORY": "on"}, None),
                ("", {"MISE_TASK_HISTORY_LIMIT": "invalid"}, None),
            )
        ):
            with self.subTest(settings=settings, variables=variables):
                self.config.write_text(
                    f'[settings.task]\n{settings}\n[tasks]\nprobe="true"\n'
                )
                state = self.root / f"state-{index}"
                state.mkdir()
                for binary in (self.rust, self.blood):
                    self.call(
                        "run",
                        "-q",
                        "probe",
                        binary=binary,
                        MISE_STATE_DIR=str(state),
                        status=None if enabled is None else 0,
                        **variables,
                    )
                    base = state if binary == self.rust else state / "miseblood"
                    self.assertEqual(
                        len(list((base / "task-history").rglob("*.json"))),
                        int(bool(enabled)),
                    )
                self.assertEqual((state / "miseblood").exists(), bool(enabled))

    def test_default_bound_and_disabled_recording_keep_existing_history(self):
        self.config.write_text("""[tasks.probe]
run = 'exit "$RESULT"'
""")
        for i in range(23):
            code = i % 8
            self.call("run", "-q", "probe", RESULT=str(code), status=code)
        self.assertEqual(
            [row["exit_code"] for row in self.records()], [i % 8 for i in range(3, 23)]
        )
        self.call("run", "-q", "probe", RESULT="0", MISE_TASK_HISTORY_LIMIT="2")
        self.assertEqual([row["exit_code"] for row in self.records()], [6, 0])
        snapshot = self.file().read_bytes()
        modified = self.file().stat().st_mtime_ns
        for override in (
            {"MISE_TASK_HISTORY": "0"},
            {"MISE_TASK_HISTORY_LIMIT": "0"},
        ):
            self.call("run", "-q", "probe", RESULT="0", **override)
            self.assertEqual(self.summary(**override)[0]["runs"], 2)
            self.assertEqual(self.file().read_bytes(), snapshot)
            self.assertEqual(self.file().stat().st_mtime_ns, modified)

    def test_dry_run_untrusted_errors_and_groups_do_not_create_state(self):
        self.config.write_text(
            '[tasks]\nprobe="touch ran"\ngroup={depends=["probe"]}\n'
            'missing={depends=["unknown"],run="true"}\n'
        )
        self.call("run", "-n", "group")
        self.call("run", "-q", "probe", MISE_TRUSTED_CONFIG_PATHS=None, status=None)
        self.call("run", "-q", "missing", status=None)
        self.call("run", "-q", "probe", "-h")
        self.assertEqual(self.summary(), [])
        self.assertFalse(self.native.exists())
        self.assertFalse((self.project / "ran").exists())
        self.call("run", "-q", "group", MISE_TASK_SKIP="group")
        self.assertEqual([row["task"] for row in self.summary()], ["probe"])

    def test_skip_conditions_freshness_and_failed_dependencies(self):
        self.config.write_text("""[tasks]
disabled = "exit 9"
condition = { skip_if = "true", run = "exit 8" }
fresh = { sources = ["input"], outputs = ["output"], run = "exit 6" }
fail = "exit 7"
not_reached = { depends = ["fail"], run = "exit 3" }
[settings.task]
skip = ["disabled"]
""")
        (self.project / "input").touch()
        output = self.project / "output"
        output.touch()
        os.utime(
            output, ns=(output.stat().st_atime_ns, output.stat().st_mtime_ns + 10**9)
        )
        for binary in (self.rust, self.blood):
            for name in ("disabled", "condition", "fresh"):
                self.call("run", "-q", name, binary=binary)
            self.call("run", "-q", "not_reached", binary=binary, status=7)
        for name in ("disabled", "condition", "fresh"):
            (skipped,) = self.records(name)
            self.assertEqual(skipped["status"], "skipped")
            self.assertNotIn("exit_code", skipped)
        self.assertFalse(self.file("not_reached").exists())
        keys = ("task", "runs", "failures", "last_status")
        expected = self.summary(binary=self.rust)
        self.assertEqual(
            [[row[k] for k in keys] for row in self.summary("--source=native")],
            [[row[k] for k in keys] for row in expected],
        )

    def test_timeout_marks_active_jobs_only(self):
        self.config.write_text(
            '[tasks]\nslow="sleep 10"\nafter={depends=["slow"],run="true"}\n'
        )
        self.call("run", "-q", "--timeout", "80ms", "after", status=1)
        (row,) = self.records("slow")
        self.assertEqual(row["status"], "cancelled")
        self.assertGreater(row["duration_ms"], 0)
        self.assertFalse(self.file("after").exists())

    def test_parallel_processes_and_first_run_directory_creation(self):
        self.config.write_text("""[tasks.probe]
run = 'exit "$RESULT"'
""")

        def invoke(index):
            code = index % 8
            self.call(
                "run",
                "-q",
                "probe",
                RESULT=str(code),
                MISE_TASK_HISTORY_LIMIT="100",
                status=code,
            )

        with ThreadPoolExecutor(max_workers=8) as executor:
            list(executor.map(invoke, range(32)))
        records = self.records()
        self.assertEqual(
            sorted(r["exit_code"] for r in records), sorted(list(range(8)) * 4)
        )
        starts = [datetime.fromisoformat(row["started_at"]) for row in records]
        self.assertEqual(starts, sorted(starts))
        self.assertEqual(list(self.directory.iterdir()), [self.file()])

    def test_symlink_at_every_component_and_a_relative_state_root_are_refused(self):
        target = self.root / "untouched"
        target.mkdir()
        for depth, component in enumerate(
            ("parent", "state", "miseblood", "task-history", label(self.project))
        ):
            with self.subTest(component=component):
                base = self.root / f"unsafe-{depth}"
                path = base
                for part in (
                    "parent",
                    "state",
                    "miseblood",
                    "task-history",
                    label(self.project),
                ):
                    path /= part
                    if part == component:
                        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                        path.symlink_to(target, target_is_directory=True)
                        break
                    path.mkdir(parents=True, mode=0o700)
                state = base / "parent/state"
                self.call("run", "-q", "probe", MISE_STATE_DIR=str(state))
                self.assertEqual(self.summary(MISE_STATE_DIR=str(state)), [])
                self.assertEqual(list(target.iterdir()), [])
                self.assertTrue(path.is_symlink())
        self.call("run", "-q", "probe", MISE_STATE_DIR="relative")
        self.assertFalse((self.project / "relative").exists())
        self.assertFalse(self.native.exists())

    def test_foreign_files_links_and_special_nodes_are_never_replaced(self):
        self.call("run", "-q", "probe")
        original = self.file().read_bytes()
        outside = self.root / "outside"
        outside.write_bytes(original)
        outside.chmod(0o600)
        self.file().unlink()
        for kind in ("symbolic", "hard", "fifo", "malformed", "wrong-root", "public"):
            with self.subTest(kind=kind):
                if kind == "symbolic":
                    self.file().symlink_to(outside)
                elif kind == "hard":
                    self.file().hardlink_to(outside)
                elif kind == "fifo":
                    os.mkfifo(self.file(), 0o600)
                else:
                    data = json.loads(original)
                    if kind == "wrong-root":
                        data["root"] = "/other"
                    payload = "{" if kind == "malformed" else json.dumps(data)
                    self.file().write_text(payload)
                    self.file().chmod(0o644 if kind == "public" else 0o600)
                before = self.file().lstat()
                self.call("run", "-q", "probe")
                self.assertEqual(self.summary(), [])
                after = self.file().lstat()
                self.assertEqual(before.st_ino, after.st_ino)
                self.assertEqual(before.st_mtime_ns, after.st_mtime_ns)
                self.assertEqual(outside.read_bytes(), original)
                self.file().unlink()

    def test_contended_lock_preserves_the_result_and_recovers(self):
        self.call("run", "-q", "probe")
        snapshot = self.file().read_bytes()
        self.config.write_text('[tasks]\nprobe="sleep 10"\n')
        fd = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            self.call("run", "-q", "--timeout", "50ms", "probe", status=1)
            self.assertEqual(self.file().read_bytes(), snapshot)
        finally:
            os.close(fd)
        self.config.write_text('[tasks]\nprobe="exit 7"\n')
        self.call("run", "-q", "probe", status=7)
        self.assertEqual([row["status"] for row in self.records()], ["ok", "failed"])

    def test_default_xdg_state_and_nested_project_invocation(self):
        folder = self.project / "nested"
        folder.mkdir()
        xdg = self.root / "xdg"
        variables = {"MISE_STATE_DIR": None, "XDG_STATE_HOME": str(xdg)}
        self.call("-C", str(folder), "run", "-q", "probe", **variables)
        expected = xdg / "miseblood/task-history" / label(self.project)
        self.assertTrue((expected / f"{label('probe')}.json").is_file())
        self.assertEqual(self.summary(**variables)[0]["runs"], 1)
        self.assertFalse(self.native.exists())


if __name__ == "__main__":
    unittest.main()
