"""Fast, synthetic controls for persistent Bash hook measurements."""

import json
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import shell_compare as shell
from workloads import script

# Shell text and private paths stay fixed even if caller paths contain quotes.
FAKE = r"""#!/bin/bash
case "$1" in
    --version) printf 'mise-blood 0.1.0\n' ;;
    activate)
        printf '%s\n' 'PROMPT_COMMAND=__mise_blood_hook' \
            'function mise-blood {' \
            '    case "$2" in' \
            '        node@24) export MISE_NODE_VERSION=24.9.0 ;;' \
            '        --unset) unset MISE_NODE_VERSION ;;' \
            '        *) return 1 ;;' \
            '    esac' \
            '}' \
            '__mise_blood_hook() { builtin eval "$(command mise hook-env -s bash)"; }' \
            '__mise_blood_hook' ;;
    hook-env)
        [[ "$2" == -s && "$3" == bash ]] || exit 1
        printf '%s\n' 'saved=${saved-"$PATH"}' 'export PATH="$PWD/bin:$saved"'
        if [[ -n "$MISE_NODE_VERSION" ]]; then
            printf '%s\n' 'node="$MISE_DATA_DIR/installs/node/24.9.0/bin:"' \
                'export PATH="$PWD/bin:$node$saved"'
        fi
        case "$PWD" in
            */a) printf '%s\n' 'export LABEL="blue sky" FIRST=one' \
                     'unset GONE SECOND' ;;
            */b) printf '%s\n' 'export LABEL="orange day" SECOND=two GONE=original' \
                     'unset FIRST' ;;
            *) exit 2 ;;
        esac ;;
    *) exit 3 ;;
esac
"""


class ShellComparisonTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        old = signal.signal(signal.SIGALRM, shell.compare.timeout)
        self.addCleanup(signal.signal, signal.SIGALRM, old)

    def projects(self, name="sandbox", code=FAKE):
        root = self.root / name
        exe = root / "bin/mise"
        script(exe, code)
        return shell.Projects(root / "case", exe)

    def test_live_refresh_retains_session_and_balances_switch_directions(self):
        projects = {side: self.projects(side) for side in shell.SIDES}
        opts = SimpleNamespace(warmup=1, runs=4, check_only=False)
        result = shell.measure("prompt-switch", projects, opts)
        pairs = result["samples"]
        self.assertEqual([p["action"] for p in pairs], ["a", "b", "a", "b"])
        for action in ("a", "b"):
            first = [p["first"] for p in pairs if p["action"] == action]
            self.assertCountEqual(first, shell.SIDES)
        self.assertIsNone(result["summary"]["ratio_ci95"])
        self.assertTrue(all(p[s]["wall_ns"] > 0 for p in pairs for s in shell.SIDES))

    def test_a_noop_with_the_expected_values_is_not_a_refresh(self):
        noop = FAKE.replace(
            "'__mise_blood_hook' ;;",
            "'__mise_blood_hook' '__mise_blood_hook() { :; }' ;;",
        )
        with self.assertRaisesRegex(ValueError, "did not open"):
            with shell.live(self.projects(code=noop)) as refresh:
                refresh("stay")

    def test_switch_checks_both_steps_and_detects_noop_or_wrong_version(self):
        opts = SimpleNamespace(warmup=0, runs=2, check_only=False)
        projects = {side: self.projects(side) for side in shell.SIDES}
        result = shell.measure("shell-select", projects, opts)
        for pair in result["samples"]:
            for side in shell.SIDES:
                sample = pair[side]
                self.assertEqual(
                    sample["wall_ns"], sample["select_ns"] + sample["clear_ns"]
                )
        for i, broken in enumerate(
            (
                FAKE.replace("export MISE_NODE_VERSION=24.9.0", ":"),
                FAKE.replace("unset MISE_NODE_VERSION", ":"),
                FAKE.replace("MISE_NODE_VERSION=24.9.0", "MISE_NODE_VERSION=24.9.1"),
                FAKE.replace("/24.9.0/bin:", "/26.0.0/bin:"),
            )
        ):
            with self.subTest(case=i), self.assertRaises(ValueError):
                test = {s: self.projects(f"bad-{i}-{s}", broken) for s in shell.SIDES}
                shell.measure("shell-select", test, opts)

    def test_broken_exports_path_and_side_effects_fail_checks(self):
        for i, code in enumerate(
            (
                FAKE.replace(" FIRST=one", "; FIRST=one"),
                FAKE.replace("/bin:$saved", "/other:$saved"),
                FAKE.replace("unset GONE SECOND", "unset SECOND"),
                FAKE.replace("unset GONE SECOND", "unset GONE SECOND; : > changed"),
            )
        ):
            with self.subTest(case=i), self.assertRaises(ValueError):
                shell.one_shot(self.projects(str(i), code))

    def test_cli_does_not_inherit_startup_files_or_report_caller_data(self):
        binary = self.root / "private fixture's directory" / "sample"
        script(binary, FAKE)
        startup = self.root / "startup"
        startup.write_text("exit 64\n")
        out = self.root / "result"
        command = [
            sys.executable,
            "-B",
            shell.__file__,
            "--before",
            binary,
            "--after",
            binary,
            "--out",
            out,
            "--runs",
            "2",
            "--warmup",
            "0",
        ]
        env = {"BASH_ENV": str(startup), "ENV": str(startup), "HOME": str(self.root)}
        opts = {"capture_output": True, "timeout": 12, "env": env}
        subprocess.run([*command, "--check-only"], check=True, **opts)
        self.assertFalse(out.exists())
        subprocess.run(command, check=True, **opts)
        data = json.loads((out / "raw.json").read_text())
        self.assertEqual(set(data["cases"]), set(shell.CASES))
        self.assertNotIn(str(self.root), json.dumps(data))
        self.assertNotIn("/tmp/", (out / "summary.md").read_text())
        result = subprocess.run(command, **opts)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(data, json.loads((out / "raw.json").read_text()))
