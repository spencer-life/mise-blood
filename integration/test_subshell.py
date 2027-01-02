"""Shell invocations must discover the target project and preserve argv."""

import json

from integration.task_case import TaskCase


class ShellCommand(TaskCase):
    def setUp(self):
        super().setUp()
        self.config.write_text('[env]\nLABEL = "first"\n')
        self.env["SHELL"] = "/bin/sh"
        self.child = self.p / "two words"
        self.child.mkdir()
        (self.child / "mise.toml").write_text('[env]\nLABEL = "second"\n')

    def test_shell_arguments_and_directory_precede_discovery(self):
        command = """/bin/sh -c 'printf "%s|%s" "$LABEL" "$PWD"'"""
        for args in (
            ("en", "-s", command, "two words"),
            ("en", "two words", f"--shell={command}"),
            ("--cd=two words", "en", "--shell", command),
            ("-C", "two words", "en", "-s", command, ".."),
        ):
            with self.subTest(args=args):
                result = self.compare(*args)
                self.assertEqual(
                    result,
                    f"first|{self.p}" if ".." in args else f"second|{self.child}",
                )
        self.assertEqual(self.compare("en", stdin="echo $LABEL\n"), "first\n")
        self.compare("en", "-s", "/bin/sh -c 'exit 17'", status=17)

    def test_command_string_is_explicit_and_literal_argv_is_unchanged(self):
        command = 'printf "%s" "$LABEL" | tr a-z A-Z'
        for verb in ("exec", "x"):
            self.assertEqual(self.compare(verb, "-c", command), "FIRST")
            self.assertEqual(self.compare(verb, f"--command={command}"), "FIRST")
            self.compare(verb, "--command", "exit 23", status=23)
            self.assertEqual(
                self.compare(
                    verb, "--", "printf", "<%s>", "-c", "$LABEL", "--command=echo"
                ),
                "<-c><$LABEL><--command=echo>",
            )

    def test_reject_invalid_forms_and_untrusted_data_before_execution(self):
        for args in (
            ("en", "two words", "extra"),
            ("en", "-s", ""),
            ("en", "-s", "'/bin/sh"),
            ("exec", "-c", "touch marker", "--", "true"),
            ("exec", "-c", "touch marker", "--command", "true"),
            ("exec", "--deny-net", "-c", "touch marker"),
        ):
            self.call(*args, status=None)
        for args in (
            ("exec", "-c", "touch marker"),
            ("en", "-s", "/bin/sh -c 'touch marker'"),
        ):
            self.call(*args, status=None, MISE_TRUSTED_CONFIG_PATHS="")
        self.assertFalse((self.p / "marker").exists())

    def test_reserved_commands_never_fall_back_to_tasks(self):
        words = ["direnv", "local", "usage", "__tool-update", "asdf", "github"]
        self.config.write_text(
            "[tasks]\n" + "".join(f'{s} = "touch marker"\n' for s in words)
        )
        for word in words:
            self.call(word, status=None)
            self.assertFalse((self.p / "marker").exists())
        self.call("run", "-q", "usage")
        self.assertTrue((self.p / "marker").exists())

    def test_prefix_locked_is_enforced_and_child_flags_stay_literal(self):
        self.config.write_text('[tools]\nnode = "26"\n')
        self.call("--locked", "install", "--dry-run", status=None)
        self.call("install", "--dry-run", MISE_LOCKED="1", status=None)
        self.call("install", "--dry-run")
        self.config.write_text("")
        self.assertEqual(
            self.call("exec", "--", "printf", "%s", "--locked").stdout, "--locked"
        )

    def test_no_hooks_is_explicit_and_does_not_ignore_other_controls(self):
        self.config.write_text(
            '[env]\nLABEL = "value"\n[hooks]\nenter = "touch marker"\n'
        )
        self.assertEqual(
            json.loads(self.call("--no-hooks", "env", "--json").stdout)["LABEL"],
            "value",
        )
        self.assertFalse((self.p / "marker").exists())
        self.call(
            "--no-hooks", "exec", "-c", "touch marker", MISE_SANDBOX="1", status=None
        )
        self.assertFalse((self.p / "marker").exists())
