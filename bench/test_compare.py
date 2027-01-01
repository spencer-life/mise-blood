"""Fast, offline checks for experiment isolation, validation and statistics."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import compare
from workloads import (
    CASES,
    EDIT_SOURCE,
    FORMAT_EXPECTED,
    NODE,
    OLD_NODE,
    Fixture,
    check_edit,
    expected_status,
    script,
    validate,
)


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

    def test_private_fixture_roots_and_child_mask_are_independent_of_caller(self):
        for mask in (0o002, 0o077):
            with self.subTest(mask=mask):
                old = os.umask(mask)
                try:
                    f = Fixture(self.root / str(mask), "empty")
                    for key in ("MISE_STATE_DIR", "MISE_DATA_DIR", "HOME", "TMPDIR"):
                        self.assertEqual(Path(f.env[key]).stat().st_mode & 0o777, 0o700)
                    # Check the exec'd process, not just Python's launcher.
                    args = ("-c", "import os; print(oct(os.umask(0)))")
                    out, err, _ = compare.run(sys.executable, args, f)
                    self.assertEqual((out, err), ("0o22\n", ""))
                    self.assertEqual(os.umask(mask), mask)
                    with self.assertRaises(OSError):
                        compare.run(self.root / "absent", (), f)
                    self.assertEqual(os.umask(mask), mask)
                finally:
                    os.umask(old)

    def test_history_outcomes_cover_every_task_workload(self):
        runs = {
            c.name
            for c in [*CASES, compare.REPOSITORY]
            if c.args[0] == "run" and "--dry-run" not in c.args
        }
        self.assertEqual(runs, set(compare.TASK_RECORDS))
        for case in (c for c in CASES if c.name in ("file", "pinned-ci", "hello")):
            fixtures = compare.case_projects(self.root / case.label, [case])
            with (
                self.subTest(case=case.label),
                patch.object(compare, "run", return_value=("", "", 120)),
                self.assertRaisesRegex(ValueError, "record all outcomes"),
            ):
                compare.measure("binary", case, fixtures, rss=True)

    def test_default_history_must_be_complete_fresh_and_in_the_correct_store(self):
        case = next(c for c in CASES if c.name == "skip-if")
        f = Fixture(self.root / "history", case.fixture)
        f.release = "miseblood 0.1.0\n"
        folder = Path(f.env["MISE_STATE_DIR"]) / "miseblood/task-history/project"
        folder.mkdir(parents=True)

        def record(task, status):
            data = {
                "version": 1,
                "root": str(f.project),
                "runs": [{"task": task, "status": status}],
            }
            (folder / f"{task}.json").write_text(json.dumps(data))

        record("check", "skipped")
        with self.assertRaisesRegex(ValueError, "record all outcomes"):
            compare.check_history(case, f, {})
        record("finish", "failed")
        with self.assertRaisesRegex(ValueError, "record all outcomes"):
            compare.check_history(case, f, {})
        record("finish", "ok")
        compare.check_history(case, f, {})
        previous = {path: compare.file_state(path) for path in compare.history_files(f)}
        with self.assertRaisesRegex(ValueError, "not refreshed"):
            compare.check_history(case, f, previous)
        f.release = "mise 2026.12.19\n"
        with self.assertRaisesRegex(ValueError, "history store"):
            compare.check_history(case, f, {})
        f.env["MISE_TASK_HISTORY"] = "0"
        with self.assertRaisesRegex(ValueError, "history was recorded"):
            compare.check_history(case, f, {})

    def test_release_formats_and_repeat_identity(self):
        f = Fixture(self.root / "version", "empty")
        rust = "2026.12.19 linux-x64 (2026-12-26)\n"
        blood = "miseblood 0.1.0 (mise 2026.12.19 compatibility target)\n"
        for line, expected in (
            (rust, ("mise", "2026.12.19")),
            (blood, ("miseblood", "0.1.0")),
        ):
            self.assertEqual(compare.release_identity(line, ""), expected)
            f.release = line
            validate("version", f, line, "")
            with self.assertRaises(ValueError):
                validate("version", f, line, "warning")
        for line in (
            "bogus 1.0\n",
            "2026.12.19\n",
            "mise-blood 0.1.0\n",
            "Python 3.12.3\n",
            blood + "private\n",
        ):
            with self.subTest(line=line), self.assertRaises(ValueError):
                compare.release_identity(line, "")
        for line in (
            rust,
            blood.replace("0.1.0", "0.2.0"),
            blood.replace("2026.12.19", "2026.11.1"),
        ):
            with self.subTest(line=line), self.assertRaisesRegex(ValueError, "changed"):
                validate("version", f, line, "")
        with self.assertRaises(ValueError):
            compare.release_identity(rust, "", python=True)
        with self.assertRaisesRegex(ValueError, "diagnostics"):
            validate("hello", f, "hello\n", "warning")

    def test_failure_diagnostics_keep_case_and_side_without_private_values(self):
        secret = "private-fixture-data"
        cli = self.root / "client"
        script(
            cli,
            "#!/bin/sh\n"
            'if [ "$1" = --version ]; then echo "mise 2026.12.19"; '
            f'else echo "{secret}"; fi\n',
        )
        result = subprocess.run(
            [
                sys.executable,
                "-B",
                compare.__file__,
                "--before",
                cli,
                "--after",
                cli,
                "--case",
                "registry-node",
                "--check-only",
            ],
            env={
                "PATH": "/usr/bin:/bin",
                "HOME": str(self.root),
                "TMPDIR": str(self.root),
            },
            text=True,
            capture_output=True,
            timeout=8,
            check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("registry-node/after", result.stderr)
        self.assertNotIn(secret, result.stdout + result.stderr)
        self.assertNotIn(str(self.root), result.stdout + result.stderr)
        for error in (KeyError(secret), ValueError(secret), OSError(secret)):
            self.assertNotIn(secret, compare.diagnostic(error))

    def test_first_use_has_a_matching_reused_command_except_for_edits(self):
        labels = {case.label for case in CASES}
        self.assertEqual(len(labels), len(CASES))
        for case in CASES:
            if case.fixture == "edit":
                self.assertTrue(case.first_use)
            elif case.first_use:
                other = next(c for c in CASES if c.label == case.name)
                self.assertEqual((case.fixture, case.args), (other.fixture, other.args))

    def test_each_launch_mirrors_the_current_fixture_for_both_clients(self):
        fixture = Fixture(self.root / "python", "direct")
        keys = (
            "CONFIG_DIR DATA_DIR CACHE_DIR STATE_DIR SHIMS_DIR INSTALLS_DIR "
            "SYSTEM_CONFIG_DIR SYSTEM_DATA_DIR SYSTEM_PLUGINS_DIRS "
            "TRUSTED_CONFIG_PATHS CEILING_PATHS"
        ).split()
        probe = (
            "import json, os, sys\n"
            "print(json.dumps([[os.getenv(prefix + key) for prefix in "
            "('MISE_', 'MISEBLOOD_')] for key in sys.argv[1:]]))"
        )

        def check():
            original = fixture.env.copy()
            out, err, _ = compare.run(sys.executable, ("-c", probe, *keys), fixture)
            self.assertEqual(err, "")
            expected = original.copy()
            expected.setdefault("MISE_SHIMS_DIR", str(fixture.root / "data/shims"))
            values = [[expected.get(f"MISE_{key}")] * 2 for key in keys]
            self.assertEqual(json.loads(out), values)
            self.assertEqual(fixture.env, original)

        check()
        # The repository benchmark supplies its installs only after setup.
        fixture.env.update(
            MISE_INSTALLS_DIR=str(self.root / "tools"),
            MISE_SHIMS_DIR=str(self.root / "shims"),
            MISE_TRUSTED_CONFIG_PATHS="",
        )
        check()
        del fixture.env["MISE_INSTALLS_DIR"]
        fixture.env["MISEBLOOD_INSTALLS_DIR"] = str(self.root / "stale")
        check()
        fixture.env["MISEBLOOD_USE_MISE_DIRS"] = "1"
        with self.assertRaisesRegex(ValueError, "explicit fixture"):
            compare.run(sys.executable, ("--version",), fixture)

    def test_every_edit_starts_from_scratch_and_has_an_untimed_readback(self):
        fixtures = {"empty": Fixture(self.root / "empty", "empty")}
        roots = []
        readbacks = []

        def probe(binary, args, fixture, *, rss=False):
            config = fixture.project / "mise.toml"
            if args[0] == "which" or args[:2] == ("config", "get"):
                self.assertFalse(rss)
                self.assertEqual(fixture.root, roots[-1])
                readbacks.append(fixture.root)
                value = (
                    f"{fixture.install}/bin/node"
                    if args[0] == "which"
                    else "team review"
                )
                return value + "\n", "", reading(100)
            self.assertEqual(config.read_text(), EDIT_SOURCE)
            self.assertEqual(list((fixture.root / "state").iterdir()), [])
            roots.append(fixture.root)
            (fixture.root / "state/ran").touch()
            updated = (
                EDIT_SOURCE.replace(OLD_NODE, NODE)
                if args[0] == "use"
                else EDIT_SOURCE.replace('"local"', '"team review"')
            )
            config.write_text(updated)
            return "", "", 2048 if rss else reading(2)

        with patch.object(compare, "run", probe):
            for case in (c for c in CASES if c.fixture == "edit"):
                compare.measure("binary", case, fixtures, preflight=True)
                result = compare.compare(
                    case,
                    dict.fromkeys(compare.SIDES, "binary"),
                    dict.fromkeys(compare.SIDES, fixtures),
                    SimpleNamespace(warmup=1, runs=2, rss_runs=1),
                )
                self.assertEqual(result["summary"]["before"]["median_ms"], 2)
                self.assertEqual(result["summary"]["after"]["rss_mib"], 2)
        self.assertEqual(len(set(roots)), 18)
        self.assertEqual(roots, readbacks)
        self.assertFalse(any(p.exists() for p in roots))

    def test_edit_rejects_noop_changed_comments_modes_and_modified_tools(self):
        fixture = Fixture(self.root / "edit", "edit")
        config = fixture.project / "mise.toml"
        expected = EDIT_SOURCE.replace(OLD_NODE, NODE)
        for text, mode in [
            (EDIT_SOURCE, 0o640),
            (expected.replace("# another note", ""), 0o640),
            (expected, 0o644),
        ]:
            config.write_text(text)
            config.chmod(mode)
            with self.assertRaises(ValueError):
                check_edit("use-pin", fixture, None, "", "")
        config.chmod(0o640)
        (fixture.install.parent / OLD_NODE / "bin/node").write_text("changed")
        with self.assertRaises(ValueError):
            check_edit("use-pin", fixture, None, "", "")

    def test_edited_config_must_be_visible_to_a_second_command(self):
        case = next(c for c in CASES if c.name == "config-set")
        fixtures = {"empty": Fixture(self.root / "empty", "empty")}

        def wrong_readback(binary, args, fixture, *, rss=False):
            if args == case.args:
                (fixture.project / "mise.toml").write_text(
                    EDIT_SOURCE.replace('"local"', '"team review"')
                )
                return "", "", reading(2)
            return "local\n", "", reading(1)

        with (
            patch.object(compare, "run", wrong_readback),
            self.assertRaises(ValueError),
        ):
            compare.measure("binary", case, fixtures)

    def test_pin_accounts_for_runtime_aliases_and_rejects_foreign_targets(self):
        fixture = Fixture(self.root / "edit", "edit")
        (fixture.project / "mise.toml").write_text(EDIT_SOURCE.replace(OLD_NODE, NODE))
        (fixture.install.parent / "latest").symlink_to(NODE)
        binary = self.root / "cli"
        binary.touch()
        shim = fixture.root / "data/shims/node"
        shim.parent.mkdir()
        shim.symlink_to(binary)
        result = check_edit("use-pin", fixture, binary, "", "")
        self.assertEqual(result, {"node_aliases": 1, "node_shim": True})
        with self.assertRaises(ValueError):
            check_edit("use-pin", fixture, fixture.install / "bin/node", "", "")
        (fixture.install.parent / "unknown").symlink_to(fixture.project)
        with self.assertRaises(ValueError):
            check_edit("use-pin", fixture, binary, "", "")

    def test_environment_and_inventory_reject_incomplete_answers(self):
        for name, kind, partial in [
            ("path-exec", "disabled", "<two words>\n<x$y>\n"),
            ("env-bash", "shell", "export BENCH_NAME='two words'\n"),
            ("tool-installed", "versions", f"{NODE}\n"),
            ("pinned-bins", "bins", "[]\n"),
        ]:
            fixture = Fixture(self.root / kind, kind)
            with self.subTest(name=name), self.assertRaises(ValueError):
                validate(name, fixture, partial, "")

    def test_large_inventory_rejects_newer_releases_and_missing_tools(self):
        fixture = Fixture(self.root / "many-tools", "inventory")
        fixture.status_version = "0.1.0"
        expected = expected_status(fixture)
        self.assertEqual(len(expected["tools"]), 100)
        expected["tools"].reverse()
        validate("status-100", fixture, json.dumps(expected), "")
        for field, changed in (
            ("version", "1.110.0"),
            ("installed", 1),
            ("source", "wrong"),
        ):
            data = expected_status(fixture)
            data["tools"][88][field] = changed
            with self.assertRaises(ValueError):
                validate("status-100", fixture, json.dumps(data), "")
        with self.assertRaises(ValueError):
            validate("pinned-ls-100", fixture, "{}", "")
        (fixture.project / "ran-tool").touch()
        with self.assertRaises(ValueError):
            validate("status-100", fixture, json.dumps(expected), "")

    def test_status_requires_the_complete_report_without_environment_values(self):
        fixture = Fixture(self.root, "status")
        for release in ("2026.12.19", "0.1.0"):
            fixture.status_version = release
            valid = json.dumps(expected_status(fixture), sort_keys=True)
            validate("status-json", fixture, valid, "")
        for path, wrong in (
            (("version",), "2026.12.19"),
            (("config_files", 0, "loaded"), False),
            (("tools", 0, "version"), "26.18.0"),
            (("tools", 0, "resolved"), 1),
            (("tools", 0, "installed"), False),
            (("env", "names"), ["BENCH_MODE"]),
            (("env", "values"), ["mode-for-status"]),
            (("tasks", 0, "name"), "internal"),
            (("tasks", 1, "source"), "other.toml"),
            (("tasks_error",), "unexpected"),
            (("lockfiles",), []),
        ):
            changed = json.loads(valid)
            field = changed
            for key in path[:-1]:
                field = field[key]
            field[path[-1]] = wrong
            with self.subTest(path=path), self.assertRaises(ValueError):
                validate("status-json", fixture, json.dumps(changed), "")
        with self.assertRaisesRegex(ValueError, "repeated"):
            validate(
                "status-json", fixture, '{"env":"mode-for-status",' + valid[1:], ""
            )
        with self.assertRaises(ValueError):
            validate("status-json", fixture, valid, "warning")

    def test_status_rejects_task_history_and_executed_scripts_even_during_rss(self):
        case = next(c for c in CASES if c.label == "status-json")
        fixtures = compare.case_projects(self.root, [case])
        fixture = fixtures[case.label]
        fixture.status_version = "0.1.0"
        output = json.dumps(expected_status(fixture))
        for suffix in (
            "project/ran-task",
            f"data/installs/node/{NODE}/bin/ran-tool",
            "state/task-history/run.json",
            "state/miseblood/task-history/run.json",
        ):
            marker = fixture.root / suffix
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.touch()
            with (
                self.subTest(suffix=suffix),
                patch.object(compare, "run", return_value=(output, "", 1234)),
                self.assertRaises(ValueError),
            ):
                compare.measure("cli", case, fixtures, rss=True)
            marker.unlink()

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
            self.assertNotIn("MISEBLOOD_FALLBACK", fixture.env)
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
            history = Path(fixture.env["MISE_STATE_DIR"]) / subdir / "task-history"
            history.mkdir(parents=True)
            (history / "test.json").write_text("{}")
            return "hello\n", "", reading(1)

        for subdir in ("miseblood", ""):
            for case in [case for case in CASES if case.name == "hello"]:
                with (
                    self.subTest(case=case.label, subdir=subdir),
                    patch.object(compare, "run", side_effect=unexpected_write),
                    self.assertRaisesRegex(ValueError, "history was recorded"),
                ):
                    compare.measure("mise", case, fixtures)
                if not case.label.startswith("cold-"):
                    state = Path(fixtures["hello"].env["MISE_STATE_DIR"])
                    (state / subdir / "task-history" / "test.json").unlink()

    def test_normal_hello_preflight_requires_history(self):
        case = next(c for c in CASES if c.label == "hello")
        fixtures = compare.case_projects(self.root, [case])
        with (
            patch.object(compare, "run", return_value=("hello\n", "", reading(1))),
            self.assertRaisesRegex(ValueError, "expected the hello task to record"),
        ):
            compare.measure("mise", case, fixtures, preflight=True)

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

    def test_offline_previews_leave_the_project_and_store_empty(self):
        fixture = Fixture(self.root / "preview", "empty")
        previews = (
            ("upgrade-preview", "Would install node@27.1.0\n"),
            (
                "outdated-json",
                json.dumps(
                    {
                        "node": {
                            "name": "node",
                            "requested": "27.1.0",
                            "current": None,
                            "bump": None,
                            "latest": "27.1.0",
                            "source": {"type": "argument"},
                        }
                    }
                ),
            ),
        )
        for name, text in previews:
            validate(name, fixture, text, "")
            for path in (fixture.project / "mise.toml", fixture.root / "data/installs"):
                path.touch()
                with self.subTest(case=name, path=path), self.assertRaises(ValueError):
                    validate(name, fixture, text, "")
                path.unlink()

    def test_bare_exec_requires_a_marker_and_propagates_child_failure(self):
        case = next(c for c in CASES if c.name == "bare-exec")
        fixtures = compare.case_projects(self.root, [case])
        with self.assertRaises(ValueError):
            validate(case.name, fixtures[case.label], "", "")
        with patch.object(
            compare,
            "run",
            side_effect=[("", "", reading(3)), ("ran\n", "", reading(2))],
        ) as run:
            result = compare.measure("cli", case, fixtures, preflight=True)
        self.assertEqual(result, reading(2))
        self.assertEqual(run.call_args_list[0].args[1][-1], "/usr/bin/false")
        self.assertEqual(run.call_args_list[0].kwargs, {"expected_status": 1})
        self.assertEqual(run.call_args_list[1].args[1], case.args)

    def test_payloads_require_the_project_environment_sum_and_unchanged_inputs(self):
        scripts = []
        for case in (c for c in CASES if c.name in compare.PAYLOADS):
            fixture = Fixture(self.root / case.label, case.fixture)
            scripts.append((fixture.project / "summarize.py").read_bytes())
            self.assertEqual(
                "BENCH_LABEL" in fixture.env, case == compare.DIRECT_PAYLOAD
            )
            valid = "snow day 199990000\n"
            validate(case.name, fixture, valid, "")
            for out, err in (
                ("199990000\n", ""),
                ("snow day 0\n", ""),
                (valid, "warn"),
            ):
                with self.subTest(case=case.name), self.assertRaises(ValueError):
                    validate(case.name, fixture, out, err)
            (fixture.project / "records.jsonl").write_text("{}\n")
            with self.assertRaises(ValueError):
                validate(case.name, fixture, valid, "")
        self.assertEqual(len(scripts), 3)
        self.assertEqual(len(set(scripts)), 1)

    def test_direct_python_control_bypasses_clis_and_stays_out_of_their_results(self):
        # A CLI stub answering only the metadata probe fails any other command.
        cli = self.root / "mise"
        script(
            cli,
            '#!/bin/sh\n[ "$1" = --version ] || exit 93\necho "mise 2026.12.19"\n',
        )
        out = self.root / "result"
        subprocess.run(
            [
                sys.executable,
                "-B",
                compare.__file__,
                "--before",
                cli,
                "--after",
                cli,
                "--case",
                "direct-payload",
                "--warmup",
                "0",
                "--runs",
                "2",
                "--rss-runs",
                "0",
                "--out",
                out,
            ],
            env={
                "PATH": "/usr/bin:/bin",
                "TMPDIR": str(self.root),
                "HOME": str(self.root),
            },
            capture_output=True,
            timeout=15,
            check=True,
        )
        raw = json.loads((out / "raw.json").read_text())
        self.assertEqual(raw["cases"], {})
        self.assertEqual(list(raw["controls"]), ["direct-payload"])
        control = raw["controls"]["direct-payload"]
        self.assertEqual(control["argv"], ["/usr/bin/python3", "summarize.py"])
        self.assertEqual([r["first"] for r in control["samples"]], ["before", "after"])
        self.assertEqual(len(raw["payload_python"]["sha256"]), 64)
        summary = (out / "summary.md").read_text()
        self.assertIn("Direct Python control", summary)
        self.assertNotIn("| `direct-payload`", summary)
        self.assertNotIn(str(self.root), json.dumps(raw) + summary)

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
        validate("pinned-check", fixture, "", "miseblood all tools are installed\n")
        for invalid in ("", "other all tools are installed\n", msg + "warning\n"):
            with self.assertRaises(ValueError):
                validate("pinned-check", fixture, "", invalid)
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
