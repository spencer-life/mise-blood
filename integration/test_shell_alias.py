"""Read, update and activate aliases within disposable trusted projects."""

import json
import os
import subprocess
import tomllib
from pathlib import Path

from bench.workloads import paired_env
from integration.test_shell import SHELLS, ShellFixture


class ShellAliases(ShellFixture):
    def test_effective_aliases_match_upstream(self):
        top = self.project / "mise.toml"
        child = self.project / "child"
        child.mkdir()
        top.write_text(
            "[shell_alias]\nll='ls -la'\ngs='git status'\n"
            "proj='cd {{ config_root | quote }}'\n"
        )
        (child / "mise.toml").write_text(
            "[shell_alias]\nll='ls -lh'\nmore='printf %s $HOME'\n"
        )
        base = ["-C", str(child), "shell-alias"]
        for args in (
            [],
            ["--no-header"],
            ["ls"],
            ["list", "--no-header"],
            ["get", "proj"],
            ["get", "ll"],
            ["get", "more"],
        ):
            with self.subTest(args=args):
                ref = self.invoke([self.reference, *base, *args], self.env)
                mb = self.invoke([self.blood, *base, *args], self.env)
                self.assertEqual(mb.stdout, ref.stdout)
                self.assertEqual(mb.stderr, "")
        for binary in (self.blood, self.reference):
            self.invoke([binary, *base, "get", "absent"], self.env, ok=False)
        after = self.invoke([self.blood, *base, "ls", "--json"], self.env)
        self.assertEqual(
            json.loads(after.stdout),
            {
                "ll": "ls -lh",
                "gs": "git status",
                "proj": f"cd '{self.project}'",
                "more": "printf %s $HOME",
            },
        )

    def test_interactive_aliases_follow_nested_projects(self):
        (self.project / "mise.toml").write_text(
            "[shell_alias]\nshowhere='echo parent'\n"
        )
        (self.project / "child").mkdir()
        (self.project / "child/mise.toml").write_text(
            "[shell_alias]\nshowhere='echo child'\n"
        )
        script = r"""
eval "$("$BINARY" activate "$SESSION")"
showhere
cd child
showhere
cd ..
showhere
cd ..
if builtin alias showhere >/dev/null 2>&1; then exit 3; fi
exit 0
"""
        for shell in self.dynamic_shells():
            for binary in (self.blood, self.reference):
                with self.subTest(shell=shell, binary=binary):
                    env = self.env | {
                        "PS1": "",
                        "PS2": "",
                        "PROMPT": "",
                        "BINARY": str(binary),
                        "SESSION": shell,
                        "SHELL": SHELLS[shell][0],
                    }
                    result = subprocess.run(
                        [*SHELLS[shell], "-i"],
                        input=script,
                        cwd=self.project,
                        env=paired_env(env),
                        text=True,
                        capture_output=True,
                        check=False,
                        start_new_session=True,
                        timeout=10,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(
                        result.stdout.splitlines(), ["parent", "child", "parent"]
                    )

    def test_refresh_and_cleanup_preserve_prior_and_manual_aliases(self):
        payload = "printf '%s' @KEY@ '$(touch injected)' $HOME $(touch extra)"
        config = self.project / "mise.toml"
        config.write_text(
            "[shell_alias]\n"
            f'"my-alias" = {json.dumps(payload)}\n'
            'changed = "echo from-project"\n'
            'temporary = "echo remove"\n'
        )
        code = r"""
        builtin alias my-alias="echo prior"
        set -a
        eval "$("$1" activate "$2")"
        if [[ "$2" == bash ]]; then
            [[ "${BASH_ALIASES[my-alias]}" == "$3" ]]
        else
            [[ "${aliases[my-alias]}" == "$3" ]]
        fi
        __miseblood_hook
        printf '%s\n' '[shell_alias]' 'my-alias="echo updated"' \
            'changed="echo from-project"' >mise.toml
        __miseblood_hook
        [[ "$(builtin alias my-alias)" == *updated* ]]
        if builtin alias temporary >/dev/null 2>&1; then exit 1; fi
        builtin alias changed="echo manual"
        __miseblood_hook
        miseblood deactivate
        [[ "$(builtin alias my-alias)" == *prior* ]]
        [[ "$(builtin alias changed)" == *manual* ]]
        """
        original = config.read_text()
        for shell in self.dynamic_shells():
            with self.subTest(shell=shell):
                config.write_text(original)
                result = self.session(shell, self.env, code, self.blood, shell, payload)
                self.assertEqual(result.stderr, "")
                self.assertEqual(set(self.project.iterdir()), {config})

    def test_invalid_alias_and_untrusted_project_print_no_code(self):
        config = self.project / "mise.toml"
        for line in (
            "cd='echo hidden'",
            "miseblood='echo bypass'",
            "builtin='echo hidden'",
            '"a[0]"="echo hidden"',
            'll="one\\ntwo"',
            "ll=123",
        ):
            config.write_text(f"[shell_alias]\n{line}\n")
            for args in (["hook-env", "-s", "bash"], ["shell-alias"]):
                result = self.invoke([self.blood, *args], self.env, ok=False)
                self.assertNotIn("hidden", result.stderr)
        config.write_text("[shell_alias]\nll='echo private'\n")
        env = self.env | {"MISE_TRUSTED_CONFIG_PATHS": ""}
        for args in (["hook-env", "-s", "zsh"], ["shell-alias", "get", "ll"]):
            result = self.invoke([self.blood, *args], env, ok=False)
            self.assertNotIn("private", result.stderr)

    def test_global_edits_are_scoped_to_separately_approved_user_config(self):
        private = self.root / "private"
        private.mkdir(mode=0o700)
        target = private / "config.toml"
        regular = Path(self.env["MISE_CONFIG_DIR"]) / "config.toml"
        project = self.project / "mise.toml"
        for f in (regular, project):
            f.write_text("[invalid")
        env = self.env | {
            "MISEBLOOD_CONFIG_DIR": str(private),
            "MISEBLOOD_TRUSTED_CONFIG_PATHS": str(private),
            "MISEBLOOD_CEILING_PATHS": str(self.root),
        }

        def invoke(*args, ok=True, **changes):
            result = subprocess.run(
                [self.blood, "shell-alias", *args],
                env=env | changes,
                cwd=self.project,
                capture_output=True,
                text=True,
                timeout=5,
            )
            self.assertEqual(result.returncode == 0, ok, (args, result.stderr))
            self.assertFalse(result.stdout)
            self.assertEqual(regular.read_text(), "[invalid")
            self.assertEqual(project.read_text(), "[invalid")

        invoke("set", "ll", "ls -la", ok=False, MISEBLOOD_TRUSTED_CONFIG_PATHS="")
        invoke("set", "ll", "ls -la", ok=False, MISEBLOOD_USE_MISE_DIRS="1")
        self.assertFalse(target.exists())
        invoke("set", "ll", "ls -la")
        self.assertEqual(os.stat(target).st_mode & 0o777, 0o600)
        self.assertEqual(
            tomllib.loads(target.read_text())["shell_alias"]["ll"], "ls -la"
        )
        target.write_text('[shell_alias]\n# keep\nll = "ls -l" # keep here\n')
        invoke("add", "ll=ls -lh")
        self.assertEqual(
            target.read_text(), '[shell_alias]\n# keep\nll = "ls -lh" # keep here\n'
        )
        invoke("create", "newkey=true")
        expected = {"ll": "ls -lh", "newkey": "true"}
        self.assertEqual(tomllib.loads(target.read_text())["shell_alias"], expected)
        for args in (
            ["set", "ll"],
            ["set", "ll", "--helped"],
            ["set", "cd=ls"],
            ["unset", "ll", "more"],
        ):
            before = target.read_bytes()
            invoke(*args, ok=False)
            self.assertEqual(target.read_bytes(), before)
        invoke("rm", "newkey")
        invoke("delete", "missing")
        invoke("unset", "ll")
        self.assertEqual(tomllib.loads(target.read_text()), {})
        target.unlink()
        target.symlink_to(regular)
        invoke("set", "ab=echo unsafe", ok=False)
        self.assertTrue(target.is_symlink())
