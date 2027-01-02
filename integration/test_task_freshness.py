"""Task freshness depends on successful runs and complete input snapshots."""

import json
import os
from pathlib import Path

from integration.task_case import TaskCase


class SourceFreshness(TaskCase):
    def setUp(self):
        super().setUp()
        self.state = Path(self.env["MISE_STATE_DIR"]) / "miseblood/task-freshness-v1"
        self.input = self.p / "input"
        self.input.write_text("first")
        self.config.write_text("""\
[tasks.auto]
sources = ["input"]
run = "echo ran"
[tasks.explicit]
sources = ["input"]
outputs = {auto=true}
run = "echo explicit"
[tasks.none]
sources = ["input"]
outputs = []
run = "echo always"
""")

    def test_automatic_outputs_are_private_per_call_and_preview_is_read_only(self):
        data = json.loads(self.call("run", "-n", "--json", "auto").stdout)
        self.assertIn("freshness", data["tasks"][0]["checks"])
        self.call("run", "-n", "auto")
        self.assertFalse(self.state.exists())
        for name in ("auto", "explicit"):
            self.assertTrue(self.compare("run", "-q", name))
            self.assertEqual(self.compare("run", "-q", name), "")
            self.assertTrue(self.compare("run", "-q", name, "private-value"))
            self.assertEqual(self.compare("run", "-q", name, "private-value"), "")
            self.assertTrue(self.compare("run", "-q", "-f", name))
        for _ in range(2):
            self.assertEqual(self.compare("run", "-q", "none"), "always\n")
        self.assertEqual(self.state.stat().st_mode & 0o777, 0o700)
        records = list(self.state.glob("*.json"))
        self.assertEqual(len(records), 4)
        for record in records:
            self.assertEqual(record.stat().st_mode & 0o777, 0o600)
            for private in ("private-value", str(self.p), "first"):
                self.assertNotIn(private, record.read_text())

    def test_glob_membership_negative_patterns_and_missing_sources(self):
        self.config.write_text("""\
[tasks.auto]
sources = ["*.src", "!ignored.src"]
run = "echo ran"
""")
        self.assertTrue(self.compare("run", "-q", "auto"))
        self.assertFalse(self.compare("run", "-q", "auto"))
        (self.p / "ignored.src").touch()
        self.assertFalse(self.compare("run", "-q", "auto"))
        extra = self.p / "extra.src"
        extra.touch()
        self.assertTrue(self.compare("run", "-q", "auto"))
        self.assertFalse(self.compare("run", "-q", "auto"))
        extra.unlink()
        self.assertTrue(self.compare("run", "-q", "auto"))

    def test_hash_mode_notices_input_bytes_and_edited_outputs(self):
        self.config.write_text("""\
[settings.task]
source_freshness_hash_contents = true
[tasks.build]
sources = ["input"]
outputs = ["output"]
run = "echo rebuilt; cp input output"
""")
        output = self.p / "output"
        for binary in (self.reference, self.native):
            self.input.write_text("first")
            output.unlink(missing_ok=True)

            def run(binary=binary):
                return self.call("run", "-q", "build", binary=binary).stdout

            self.assertEqual(run(), "rebuilt\n")
            self.assertEqual(run(), "")
            self.input.touch()
            self.assertEqual(run(), "")
            stamp = self.input.stat().st_mtime_ns
            self.input.write_text("other")
            os.utime(self.input, ns=(stamp, stamp))
            self.assertEqual(run(), "rebuilt\n")
            output.write_text("edited")
            self.assertEqual(run(), "rebuilt\n")
            self.assertEqual(output.read_text(), "other")
            output.unlink()
            self.assertEqual(run(), "rebuilt\n")

    def test_old_marker_is_invalidated_on_forced_failure(self):
        self.config.write_text("""\
[tasks.start]
sources = ["input"]
run = 'if test -f fail; then exit 23; fi; echo ok'
""")
        self.assertTrue(self.call("run", "-q", "start").stdout)
        self.assertFalse(self.call("run", "-q", "start").stdout)
        (self.p / "fail").touch()
        self.call("run", "-q", "-f", "start", status=23)
        (self.p / "fail").unlink()
        self.assertTrue(self.call("run", "-q", "start").stdout)
        self.assertFalse(self.call("run", "-q", "start").stdout)

    def test_mutated_sources_and_symlinked_state_never_create_false_hits(self):
        self.config.write_text(
            '[tasks.mutate]\nsources=["input"]\n'
            'run="echo changed; echo change >> input"\n'
        )
        for _ in range(2):
            self.assertTrue(self.call("run", "-q", "mutate").stdout)
        moved = self.state.with_name("foreign")
        self.state.rename(moved)
        self.state.symlink_to(moved)
        before = {f.name: f.read_bytes() for f in moved.iterdir()}
        for _ in range(2):
            self.assertTrue(self.call("run", "-q", "mutate").stdout)
        self.assertEqual(before, {f.name: f.read_bytes() for f in moved.iterdir()})

    def test_auto_marker_commits_after_ordered_task_groups(self):
        self.config.write_text("""\
[tasks.build]
sources = ["input"]
run = ["echo first", {task="compile"}]
[tasks.compile]
run = "echo second"
""")
        self.assertEqual(self.call("run", "-q", "build").stdout, "first\nsecond\n")
        self.assertEqual(self.call("run", "-q", "build").stdout, "")
        self.input.write_text("later")
        self.assertEqual(self.call("run", "-q", "build").stdout, "first\nsecond\n")
