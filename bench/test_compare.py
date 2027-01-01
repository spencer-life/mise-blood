"""Fast, offline checks for experiment isolation, validation and statistics."""

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import compare
from workloads import CASES, FORMAT_EXPECTED, Fixture, validate


def reading(milliseconds):
    return {
        "wall_ns": milliseconds * 1_000_000,
        "cpu_us": milliseconds * 500,
        "stdout_bytes": 20,
        "stderr_bytes": 0,
    }


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_every_first_use_has_a_matching_reused_command(self):
        labels = {case.label for case in CASES}
        self.assertEqual(len(labels), len(CASES))
        for case in CASES:
            if case.first_use:
                other = next(c for c in CASES if c.label == case.name)
                self.assertEqual((case.fixture, case.args), (other.fixture, other.args))

    def test_first_use_never_inherits_state_even_during_warmups_and_rss(self):
        case = next(c for c in CASES if c.label == "cold-pinned-env")
        fixtures = {
            side: {"empty": Fixture(self.root / side / "empty", "empty")}
            for side in compare.SIDES
        }
        roots = []

        def probe(binary, args, fixture, *, rss):
            self.assertEqual(fixture.root.parent, self.root / binary)
            self.assertEqual(
                fixture.env["MISE_TRUSTED_CONFIG_PATHS"], str(fixture.project)
            )
            self.assertEqual(fixture.env["MISE_OFFLINE"], "1")
            self.assertNotIn("MISE_BLOOD_FALLBACK", fixture.env)
            self.assertTrue((fixture.project / "mise.lock").is_file())
            for key in ("HOME", "MISE_STATE_DIR", "MISE_CACHE_DIR"):
                path = Path(fixture.env[key])
                self.assertEqual(list(path.iterdir()), [])
                (path / "marker").touch()
            roots.append(fixture.root)
            bins = [
                "node/26.15.0/bin",
                "aqua-astral-sh-ruff/0.17.8/.mise-bins",
                "aqua-tamasfe-taplo/0.10.0/.mise-bins",
                "aqua-rvben-rumdl/0.4.5/.mise-bins",
            ]
            paths = ":".join(str(fixture.root / "data/installs" / b) for b in bins)
            output = f'{{"BENCH_PROFILE":"review","PATH":"{paths}:/usr/bin:/bin"}}'
            return output, "", 2048 if rss else reading(2)

        options = SimpleNamespace(warmup=1, runs=2, rss_runs=1)
        binaries = {side: side for side in compare.SIDES}
        with patch.object(compare, "run", probe):
            result = compare.compare(case, binaries, fixtures, options)
        self.assertEqual(len(set(roots)), 8)
        self.assertFalse(any(path.exists() for path in roots))
        self.assertEqual([p["first"] for p in result["samples"]], ["before", "after"])
        self.assertEqual(result["summary"]["before"]["rss_mib"], 2)
        self.assertIsNone(result["summary"]["ratio_ci95"])

    def test_running_one_command_cannot_populate_another_commands_history(self):
        cases = [c for c in CASES if c.label in {"hello", "info", "tasks-json"}]
        projects = compare.case_projects(self.root, cases)
        with compare.project_for(cases[-1], projects) as fixture:
            self.assertEqual(fixture.root, self.root / cases[-1].label)
        for key in ("HOME", "MISE_STATE_DIR", "MISE_CACHE_DIR"):
            self.assertEqual(len({projects[c.label].env[key] for c in cases}), 3)
        state = Path(projects["hello"].env["MISE_STATE_DIR"])
        (state / "task-history").mkdir()
        for name in ("info", "tasks-json"):
            self.assertEqual(
                list(Path(projects[name].env["MISE_STATE_DIR"]).iterdir()), []
            )

    def test_disable_history_applies_to_first_use_and_reused_projects(self):
        fixtures = compare.case_projects(
            self.root, [c for c in CASES if c.label == "hello"]
        )
        for fixture in fixtures.values():
            fixture.env["MISE_TASK_HISTORY"] = "0"

        def unexpected_write(binary, args, fixture, *, rss):
            self.assertEqual(fixture.env["MISE_TASK_HISTORY"], "0")
            history = Path(fixture.env["MISE_STATE_DIR"]) / "task-history"
            history.mkdir()
            (history / "test.json").write_text("{}")
            return "hello\n", "", reading(1)

        for case in [case for case in CASES if case.name == "hello"]:
            with (
                self.subTest(case=case.label),
                patch.object(compare, "run", side_effect=unexpected_write),
                self.assertRaisesRegex(ValueError, "history was recorded"),
            ):
                compare.measure("mise", case, fixtures)

    def test_guard_and_dry_run_require_the_exact_side_effects(self):
        guard = Fixture(self.root / "guard", "skip-if")
        for content in ("", "checked\nchecked\n"):
            (guard.project / "probes").write_text(content)
            with self.assertRaises(ValueError):
                validate("skip-if", guard, "done\n", "")
        (guard.project / "probes").write_text("checked\n")
        validate("skip-if", guard, "done\n", "")
        dry = Fixture(self.root / "dry", "dry-run")
        text = "[prepare] $ echo first >> marker\n[build] $ echo second >> marker\n"
        validate("dry-run", dry, "", text)
        for name, fixture, out, err in (
            ("skip-if", guard, "done\n", ""),
            ("dry-run", dry, "", text),
        ):
            (fixture.project / "marker").touch()
            with self.assertRaises(ValueError):
                validate(name, fixture, out, err)

    def test_paired_interval_preserves_correlated_latency(self):
        samples = [
            {"before": reading(2 * i), "after": reading(i)} for i in range(1, 21)
        ]
        stats = compare.summarize(samples, [])
        self.assertEqual(stats["after"]["median_ms"], 10.5)
        self.assertEqual(stats["after"]["p95_ms"], 19)
        self.assertEqual(stats["ratio"], 2)
        self.assertEqual(stats["ratio_ci95"], [2, 2])

    def test_fresh_task_rejects_a_rewrite_with_identical_contents(self):
        fixture = Fixture(self.root / "small", "small")
        case = next(c for c in CASES if c.label == "fresh")

        def touch(*args, **kwargs):
            path = fixture.project / "output.dat"
            st = path.stat()
            os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 10**9))
            return "", "", reading(1)

        with (
            patch.object(compare, "run", side_effect=touch),
            self.assertRaises(ValueError),
        ):
            compare.measure("blood", case, {"fresh": fixture})

    def test_formatter_identity_changes_with_executable_bytes(self):
        path = self.root / "ruff"
        path.write_bytes(b"old")
        fixture = SimpleNamespace(formatters={"ruff": (path, "1.2.3")})
        before = compare.repository.tool_identities(fixture)
        path.write_bytes(b"new")
        after = compare.repository.tool_identities(fixture)
        with self.assertRaises(ValueError):
            compare.expect(before, after)

    def test_noop_requires_correct_message_and_intact_lock(self):
        fixture = Fixture(self.root / "pinned", "pinned")
        msg = "mise all tools are installed\n"
        validate("pinned-check", fixture, "", msg)
        with self.assertRaises(ValueError):
            validate("pinned-check", fixture, "", "")
        (fixture.project / "mise.lock").write_text("lockfile_version = 3\n")
        with self.assertRaises(ValueError):
            validate("pinned-check", fixture, "", msg)

    def test_formatter_rejects_partial_or_unchanged_input(self):
        fixture = Fixture(self.root / "format", "format")
        validate("fmt-stdin", fixture, FORMAT_EXPECTED, "")
        for text in (FORMAT_EXPECTED[:-1], fixture.stdin.read_text()):
            with self.assertRaises(ValueError):
                validate("fmt-stdin", fixture, text, "")


if __name__ == "__main__":
    unittest.main()
