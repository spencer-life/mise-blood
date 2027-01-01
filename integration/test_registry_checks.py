"""Registry checks against isolated installations without cleaning user stores."""

import os
import unittest
from pathlib import Path

from bench.workloads import script
from integration import test_plugins as fixture

COMPLETIONS = """
case "$*" in
  *bash|*fish) echo 'complete -c tool' ;;
  *zsh) echo '#compdef command' ;;
  *powershell) echo 'Register-ArgumentCompleter' ;;
  *) exit 17 ;;
esac
"""


class RegistryChecks(unittest.TestCase):
    def setUp(self):
        self.case = fixture.Plugins()
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()
        self.project = self.case.project
        self.call = self.case.call
        self.installs = self.case.data / "installs"
        self.cache = Path(self.case.env["MISEBLOOD_CACHE_DIR"])
        self.trace = self.case.root / "trace"
        self.case.config.write_text('[env]\nENV_SENTINEL="never"\n')

    def install(self, name, body, *, version="1.2.3", program=None):
        path = self.installs / name / version / "bin" / (program or name)
        script(path, "#!/bin/sh\nset -eu\n" + body + "\n")
        return path

    def test_scratch_execution_keeps_installs_cache_and_project_intact(self):
        self.install("jq", "exit 42", version="0.9.0")
        binary = self.install(
            "jq",
            f"""
test "$PWD" = "$HOME" && test "$TMPDIR" = "$PWD"
test "$PWD" != "{self.project}"
test -z "${{ENV_SENTINEL-}}"
test -z "${{INTERACTIVE_SENTINEL-}}"
test "$1" = --version
printf '%s\\n' "$HOME" > "{self.trace}"
touch "$HOME/temporary"
printf '\\033[32mjq-1.2.3\\033[0m\\n'
""",
        )
        sentinel = self.cache / "jq/unchanged"
        sentinel.parent.mkdir(parents=True)
        sentinel.write_text("original")
        before = {p: p.read_bytes() for p in self.installs.rglob("jq") if p.is_file()}
        self.assertIn(binary, before)
        run = self.call("test-tool", "jq", INTERACTIVE_SENTINEL="private")
        self.assertEqual(run.stdout, "jq-1.2.3\n")
        self.assertIn("jq: OK", run.stderr)
        self.assertFalse(Path(self.trace.read_text().strip()).exists())
        self.assertFalse((self.project / "temporary").exists())
        self.assertEqual(sentinel.read_text(), "original")
        self.assertEqual(before, {p: p.read_bytes() for p in before})

    def test_skip_and_error_match_pinned_registry_without_any_install(self):
        for name in ["node", "python", "tart"]:
            with self.subTest(name=name):
                native = self.call("test-tool", name)
                rust = self.call("test-tool", name, binary=fixture.UPSTREAM)
                self.assertEqual(native.stdout, rust.stdout)
        self.assertFalse(self.installs.exists())
        self.call("test-tool", "not-in-the-registry", code=1)
        for args in [(), ("--all", "jq"), ("--all-config", "jq"), ("-j0", "jq")]:
            self.call("test-tool", *args, code=1)

    def test_alias_and_shell_completions_in_registry_order(self):
        self.install(
            "ripgrep",
            f'echo "$*" >> "{self.trace}"\n'
            'if [ "$1" = --version ]; then echo "ripgrep 1.2.3"; exit 0; fi\n'
            + COMPLETIONS,
            program="rg",
        )
        result = self.call("test-tool", "--jobs=2", "rg")
        self.assertEqual(result.stdout, "ripgrep 1.2.3\n")
        self.assertEqual(
            self.trace.read_text().splitlines(),
            ["--version"]
            + [
                f"--generate complete-{shell}"
                for shell in ("bash", "zsh", "fish", "powershell")
            ],
        )

    def test_bad_completion_output_or_exit_status_fails(self):
        self.install(
            "ruff",
            'if [ "$1" = --version ]; then echo "ruff 1.2.3"; else echo "usage"; fi',
        )
        failed = self.call("test-tool", "ruff", code=1)
        self.assertIn("bash completion", failed.stderr)
        self.install("jq", 'echo "jq-1.2.3"\nexit 9')
        self.assertIn("exited 9", self.call("test-tool", "jq", code=1).stderr)
        self.install("jq", 'echo "jq-0.9.0"')
        self.assertIn("jq-1.2.3", self.call("test-tool", "jq", code=1).stderr)

    def test_project_selection_and_parallel_order(self):
        self.case.config.write_text(
            '[tools]\n"cargo:unlisted-app" = "2"\n'
            'just = "1.2.3"\n"aqua:jqlang/jq" = "1.2.3"\nnode = "24"\n'
        )
        self.install("aqua-jqlang-jq", 'echo "jq-1.2.3"', program="jq")
        self.install("just", 'echo "just 1.2.3"')
        check = self.call("test-tool", "--all-config", "-j", "2")
        self.assertEqual(check.stdout, "jq-1.2.3\njust 1.2.3\n")
        check = self.call("test-tool", "-j2", "just", "aqua:jqlang/jq")
        self.assertEqual(check.stdout, "just 1.2.3\njq-1.2.3\n")
        self.call("test-tool", "--raw", "just@1.2.3")
        self.call("test-tool", "just@1.2.4", code=1)

    def test_multiple_failures_keep_order_and_do_not_hide_successes(self):
        self.install("jq", "exit 17")
        self.install("just", 'echo "just 1.2.3"')
        run = self.call("test-tool", "jq", "just", "shellcheck", code=1)
        self.assertEqual(run.stdout, "just 1.2.3\n")
        self.assertIn("jq: registry command exited 17", run.stderr)
        self.assertIn("shellcheck: missing installation", run.stderr)
        shard = self.call(
            "test-tool",
            "jq",
            "just",
            TEST_TRANCHE_COUNT="2",
            TEST_TRANCHE="1",
        )
        self.assertEqual(shard.stdout, "just 1.2.3\n")

    def test_undefined_test_explicitly_fails_and_shows_version(self):
        self.install("node", 'echo "v1.2.3"')
        run = self.call("test-tool", "--include-non-defined", "node", code=1)
        self.assertIn("v1.2.3", run.stderr)
        self.assertIn("no registry test", run.stderr)

    def test_no_execution_through_path_redirect_or_unreviewed_project(self):
        program = self.install("jq", f"touch '{self.case.marker}'")
        self.call("test-tool", "jq", "unknown-tool", code=1)
        self.call(
            "test-tool",
            "jq",
            code=1,
            MISEBLOOD_TRUSTED_CONFIG_PATHS=str(self.case.root / "other"),
        )
        self.call("test-tool", "jq", MISE_DISABLE_TOOLS="jq")
        outside = self.project / "other/jq"
        script(outside, program.read_text())
        program.unlink()
        self.call("test-tool", "jq", code=1, PATH=str(outside.parent))
        program.symlink_to(outside)
        self.call("test-tool", "jq", code=1)
        program.unlink()
        os.mkfifo(program)
        self.call("test-tool", "jq", code=1)

    def test_which_test_only_checks_presence(self):
        self.install("git-filter-repo", f"touch '{self.case.marker}'")
        run = self.call("test-tool", "git-filter-repo")
        self.assertTrue(run.stdout.rstrip().endswith("/bin/git-filter-repo"))

    def test_pinned_output_filters_and_registry_dependency(self):
        self.install(
            "docker-cli", 'echo "Docker version 1.2.3, build 42"', program="docker"
        )
        self.install("kubeone", """echo '{"kubeone":{"gitVersion":"v1.2.3"}}'""")
        self.install("luau", 'test -s "$1"\necho Luau')
        self.install(
            "doggo",
            'if [ "$1" = --version ]; then echo "v1.2.3 rest"; exit 0; fi\n'
            + COMPLETIONS,
        )
        run = self.call("test-tool", "kubeone", "luau", "doggo")
        self.assertEqual(run.stdout, "v1.2.3\nLuau\nv1.2.3\n")
        failure = self.call("test-tool", "docker-cli", code=1)
        self.assertIn("completion", failure.stderr)
        self.install("checkstyle", 'echo "Checkstyle version: 1.2.3"')
        self.call("test-tool", "checkstyle", code=1)
        self.install("java", "exit 1")
        self.call("test-tool", "checkstyle")

    def test_all_reports_absent_installations_without_fetching(self):
        result = self.call("test-tool", "--all", code=1)
        self.assertIn("missing installation", result.stderr)
        self.assertFalse(self.installs.exists())
