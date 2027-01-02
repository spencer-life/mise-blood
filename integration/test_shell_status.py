"""Check shell status output separately from the shell code on stdout."""

import json
import shutil
import unittest
from pathlib import Path

from integration.test_shell import ShellFixture

FISH = shutil.which("fish")


class ShellStatus(ShellFixture):
    def setUp(self):
        super().setUp()
        self.env.update(CLI=str(self.blood), EXISTING="old", GONE="present")
        self.config = self.project / "mise.toml"
        self.config.write_text(
            """[env]
LABEL="private-1"
EXISTING="private-2"
HIDE_ME="private-3"
GONE=false
_.path=["./pkg"]
[tools]
node="24.3.1"
"""
        )
        (self.project / "pkg").mkdir()
        child = self.project / "child"
        child.mkdir()
        (child / "mise.toml").write_text(
            """[env]
LABEL="private-4"
NEW="private-5"
[tools]
node="26.0.0"
"""
        )
        for version in ["24.3.1", "26.0.0"]:
            root = Path(self.env["MISE_DATA_DIR"]) / "installs/node" / version
            tool = root / "bin/node"
            tool.parent.mkdir(parents=True)
            tool.write_text("#!/bin/sh\ntouch should-not-run\n")
            tool.chmod(0o700)

    def check_direct(self, args, expected, **extra):
        env = self.env | extra
        for binary in (self.reference, self.blood):
            result = self.invoke([binary, "hook-env", "-s", "bash", *args], env)
            self.assertIn("LABEL", result.stdout)
            self.assertEqual(result.stderr.replace("miseblood ", "mise "), expected)
            self.assertNotIn("private-", result.stderr)
        self.assertFalse((self.project / "should-not-run").exists())

    def test_status_flag_and_quiet_precedence_match_the_reference(self):
        self.check_direct([], "")
        self.check_direct(
            ["--status"],
            "mise +node@24.3.1\nmise +EXISTING +HIDE_ME +LABEL\nmise +./pkg\n",
        )
        self.check_direct(["--status", "--quiet"], "")
        self.check_direct(["--status", "--silent"], "")

    def test_settings_and_environment_overrides_match_the_reference(self):
        self.config.write_text(
            self.config.read_text()
            + """[settings.status]
show_env=true
show_env_ignore=["HIDE_*"]
"""
        )
        self.check_direct([], "mise +EXISTING +LABEL\nmise +./pkg\n")
        self.check_direct(
            [],
            "mise +node@24.3.1\n",
            MISE_STATUS_MESSAGE_SHOW_ENV="false",
            MISE_STATUS_MESSAGE_SHOW_TOOLS="true",
        )
        self.check_direct(
            [],
            "mise +LABEL\nmise +./pkg\n",
            MISE_STATUS_MESSAGE_SHOW_ENV_IGNORE="EXIST*,HIDE*",
        )

    def test_snapshot_never_emits_status_or_alias_values_in_the_report(self):
        result = self.invoke(
            [self.blood, "hook-env", "--status", "-s", "bash", "--_snapshot"], self.env
        )
        self.assertEqual(result.stderr, "")
        report = json.loads(result.stdout)["report"]
        self.assertNotIn("private-", report)
        self.assertIn("LABEL", json.loads(report)["variables"])
        self.assertEqual(json.loads(report)["paths"], [str(self.project / "pkg")])

    def check_transitions(self, result):
        self.assertEqual(result.stdout.splitlines(), ["private-4", "restored"])
        self.assertEqual(
            result.stderr.splitlines(),
            [
                "miseblood +node@24.3.1",
                "miseblood +EXISTING +LABEL",
                "miseblood +./pkg",
                "miseblood +node@26.0.0",
                "miseblood -node@24.3.1",
                "miseblood ~LABEL +NEW",
                "miseblood -node@26.0.0",
                "miseblood -EXISTING -LABEL -NEW",
                "miseblood -./project/pkg",
            ],
        )
        self.assertFalse((self.project / "should-not-run").exists())

    def test_prompt_reports_only_changes_and_never_exports_comparison_state(self):
        env = self.env | {"MISE_STATUS_MESSAGE_SHOW_ENV_IGNORE": "HIDE_*"}
        for shell in self.dynamic_shells():
            with self.subTest(shell=shell):
                result = self.session(
                    shell,
                    env,
                    r"""
                    eval "$("$CLI" activate "$1" --status)"
                    __miseblood_hook
                    cd child
                    __miseblood_hook
                    printf '%s\n' "$LABEL"
                    if /usr/bin/env | /bin/grep -q '^__MBL_'; then exit 1; fi
                    cd ../..
                    __miseblood_hook
                    eval "$("$CLI" deactivate "$1")"
                    [[ -z "${__MBL_REPORT+x}${LABEL+x}" && "$EXISTING" = old ]]
                    printf 'restored\n'
                    """,
                    shell,
                )
                self.check_transitions(result)

    @unittest.skipUnless(FISH, "Fish is not installed")
    def test_fish_pwd_and_prompt_events_share_the_previous_report(self):
        result = self.invoke(
            [
                FISH,
                "-N",
                "-c",
                r"""
                $CLI activate fish --status | source
                __miseblood_hook
                cd child
                __miseblood_hook
                printf '%s\n' "$LABEL"
                if /usr/bin/env | /bin/grep -q '^__MBL_'
                    exit 1
                end
                cd ../..
                __miseblood_hook
                $CLI deactivate fish | source
                set -q __MBL_REPORT; and exit 1
                set -q LABEL; and exit 1
                test "$EXISTING" = old; or exit 1
                printf 'restored\n'
                """,
            ],
            self.env | {"MISE_STATUS_MESSAGE_SHOW_ENV_IGNORE": "HIDE_*"},
        )
        self.check_transitions(result)
