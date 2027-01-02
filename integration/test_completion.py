"""Exercise native completion in real isolated Bash and Zsh sessions."""

import errno
import json
import os
import pty
import select
import shutil
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from bench.workloads import Fixture, paired_env

ROOT = Path(__file__).resolve().parents[1]
SHELLS = {"bash": ["/bin/bash", "--noprofile", "--norc"], "zsh": ["/bin/zsh", "-df"]}
PROMPT = "__MB_PROMPT__ "


def read_prompt(fd):
    deadline = time.monotonic() + 6
    data = bytearray()
    while PROMPT.encode() not in data:
        wait = deadline - time.monotonic()
        if wait <= 0 or not select.select([fd], [], [], wait)[0]:
            raise AssertionError(f"Waiting for a prompt: {bytes(data[-512:])!r}")
        try:
            chunk = os.read(fd, 4096)
        except OSError as error:
            if error.errno != errno.EIO:
                raise
            chunk = b""
        if not chunk:
            raise AssertionError(f"Shell exited: {bytes(data[-512:])!r}")
        data.extend(chunk)
    return bytes(data)


class ShellCompletion(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="mise-complete-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        fixture = Fixture(self.root, "empty")
        self.env = fixture.env
        self.project = fixture.project
        self.config = self.project / "mise.toml"
        self.blood = Path(
            os.getenv("MISEBLOOD_BIN", ROOT / "build/miseblood")
        ).resolve()
        self.install_tasks()

    def install_tasks(self):
        names = (
            "alpha",
            "ci:check",
            "space task",
            "quote'word",
            'double"word',
            "Ωmega",
            "evil; touch injected",
            "evil$(touch injected)",
            "evil`touch injected`",
            "evil\tcontrol",
            "evil\u202elabel",
            "-fake-option",
        )
        self.config.write_text(
            "[tasks]\n"
            + "".join(
                f'{json.dumps(name, ensure_ascii=False)}="touch ran"\n'
                for name in names
            )
            + '[tasks.worker]\nalias=["work-alias","unsafe;alias"]\nrun="touch ran"\n'
            + """usage='flag "-o --output <format>" { choices "json" "table" }'\n"""
            + '[tasks.hidden]\nhide=true\nalias="secret"\nrun="touch hidden"\n'
        )

    def call(self, *args, line="", binary=None, status=0, **env):
        result = subprocess.run(
            [binary or self.blood, *args],
            cwd=self.project,
            env=paired_env(
                {k: v for k, v in (self.env | env).items() if v is not None}
            ),
            input=line,
            text=True,
            capture_output=True,
            timeout=6,
            check=False,
        )
        if status is None:
            self.assertGreater(result.returncode, 0)
            self.assertEqual(result.stdout, "")
        else:
            self.assertEqual(result.returncode, status, (args, result.stderr))
            self.assertEqual(result.stderr, "")
        return result.stdout

    def matches(self, line, *flags, **env):
        result = self.call(
            "--complete-line", "bash", *flags, line="miseblood " + line, **env
        )
        self.assertEqual(result.splitlines(), sorted(set(result.splitlines())))
        return result.splitlines()

    def interactive(self, shell, *, installed=False):
        # Use the system shell's real line editor. A harmless function named
        # miseblood prints the accepted argv instead of dispatching a task.
        binary = self.root / "tool's $(touch crossed) @MODE@ [*]" / "miseblood"
        binary.parent.mkdir()
        shutil.copy(self.blood, binary)
        fake = self.root / "fake"
        fake.mkdir()
        for name in ("mise", "miseblood", "usage", "curl"):
            program = fake / name
            program.write_text("#!/bin/sh\ntouch shadowed\n")
            program.chmod(0o755)
        for name in (".bashrc", ".zshenv", ".zshrc", "startup"):
            (Path(self.env["HOME"]) / name).write_text("touch startup-ran\n")
        env = self.env | {
            "PATH": f"{fake}:{self.env['PATH']}",
            "SHELL": SHELLS[shell][0],
            "PS1": PROMPT,
            "PROMPT": PROMPT,
            "TERM": "xterm",
            "BINARY": str(binary),
            "MISEBLOOD_FALLBACK": str(fake / "mise"),
        }
        if installed:
            self.call("completion", shell, "--install", "-q", binary=binary)
        shell_argv = [*SHELLS[shell], "-i"]
        pid, fd = pty.fork()
        if pid == 0:
            try:
                os.chdir(self.project)
                os.execve(shell_argv[0], shell_argv, paired_env(env))
            finally:
                os._exit(127)
        try:
            read_prompt(fd)
            if shell == "zsh":
                # Omit unsafe host fpath entries without accepting a prompt in CI.
                if installed:
                    os.write(
                        fd, b'fpath=("$HOME/.local/share/zsh/site-functions" $fpath)\n'
                    )
                    read_prompt(fd)
                os.write(fd, b"autoload -Uz compinit; compinit -D -i; unsetopt beep\n")
                read_prompt(fd)
            setup = (
                r"""miseblood() { builtin printf 'ARG'; """
                r"""builtin printf '<%s>' "$@"; builtin printf '\n'; }; """
                r"""export BASH_ENV="$HOME/startup"; """
            )
            if installed:
                setup += "true\n"
            else:
                setup += f"""eval "$("$BINARY" completion {shell})"\n"""
            os.write(fd, setup.encode())
            read_prompt(fd)
            for typed, expected in (
                ("activa", "<activate>"),
                ("tasks in", "<tasks><info>"),
                ("run --dr", "<run><--dry-run>"),
                ("activate --shell=ba", "<activate><--shell=bash>"),
                ("run worker --output=js", "<run><worker><--output=json>"),
                ("run spa", "<run><space task>"),
                ("run quo", "<run><quote'word>"),
                ("run dou", '<run><double"word>'),
                ("run ci:", "<run><ci:check>"),
                ("run ci:ch", "<run><ci:check>"),
                ("run Ω", "<run><Ωmega>"),
                ("r alpha ::: work-a", "<r><alpha><:::><work-alias>"),
                ("tasks deps ci:c", "<tasks><deps><ci:check>"),
                ("--no-config run spa", "<--no-config><run><spa>"),
                ("run evil", "<run><evil>"),
            ):
                with self.subTest(shell=shell, typed=typed):
                    os.write(fd, f"miseblood {typed}\t\n".encode())
                    self.assertIn(("ARG" + expected + "\r").encode(), read_prompt(fd))
            os.write(fd, b"exit\n")
            _, result = os.waitpid(pid, 0)
            pid = None
            self.assertEqual(os.waitstatus_to_exitcode(result), 0)
        finally:
            os.close(fd)
            if pid is not None:
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                os.waitpid(pid, 0)
        self.assertEqual(list(self.project.iterdir()), [self.config])
        self.assertFalse(list(Path(env["HOME"]).glob(".zcompdump*")))

    def test_real_bash_tab_insertion(self):
        self.interactive("bash")

    @unittest.skipUnless(Path("/bin/zsh").is_file(), "Zsh is not installed")
    def test_real_zsh_tab_insertion(self):
        self.interactive("zsh")

    @unittest.skipUnless(Path("/bin/zsh").is_file(), "Zsh is not installed")
    def test_first_zsh_tab_autoloads_installed_script(self):
        self.interactive("zsh", installed=True)

    def test_installs_only_shell_specific_files_and_refreshes_own_output(self):
        home = Path(self.env["HOME"])
        self.config.write_text("[not valid toml")
        for shell, relative in (
            ("bash", ".local/share/bash-completion/completions/miseblood"),
            ("fish", ".config/fish/completions/miseblood.fish"),
            ("zsh", ".local/share/zsh/site-functions/_miseblood"),
        ):
            with self.subTest(shell=shell):
                target = home / relative
                self.call("completion", "--install", "-q", "-s", shell)
                source = self.call("completion", f"--shell={shell}")
                self.assertIn(source, target.read_text())
                self.assertEqual(target.stat().st_mode & 0o777, 0o600)
                version = target.stat().st_ino
                self.call("complete", shell, "--install", "--quiet")
                self.assertEqual(target.stat().st_ino, version)
                self.call("completions", "--no-config", shell, "--install", "-q")
                self.assertIn("--no-config", target.read_text())
        self.assertCountEqual(
            (p.name for p in home.rglob("*") if p.is_file()),
            ["miseblood", "_miseblood", "miseblood.fish"],
        )

    def test_completion_install_respects_xdg_and_foreign_files(self):
        config = self.root / "config"
        data = self.root / "data"
        bash = self.root / "bash"
        env = {
            "XDG_CONFIG_HOME": str(config),
            "XDG_DATA_HOME": str(data),
            "BASH_COMPLETION_USER_DIR": str(bash),
        }
        for shell, target in (
            ("bash", bash / "completions/miseblood"),
            ("fish", config / "fish/completions/miseblood.fish"),
            ("zsh", data / "zsh/site-functions/_miseblood"),
        ):
            with self.subTest(shell=shell):
                target.parent.mkdir(parents=True)
                target.write_text("owner's previous version")
                self.call("completion", shell, "--install", status=None, **env)
                self.assertEqual(target.read_text(), "owner's previous version")
                self.call("completion", shell, "--install", "--force", "-q", **env)
                self.assertIn("generated by miseblood", target.read_text())

    def test_completion_refuses_links_unsafe_paths_and_loose_directories(self):
        base = self.root / "test-install"
        base.mkdir()
        original = self.root / "untouched"
        original.write_text("keep me")
        target = base / "completions/miseblood"
        target.parent.mkdir()

        def attempt(directory):
            self.call(
                "completion",
                "bash",
                "--install",
                "--force",
                status=None,
                BASH_COMPLETION_USER_DIR=str(directory),
            )
            self.assertEqual(original.read_text(), "keep me")

        target.symlink_to(original)
        attempt(base)
        target.unlink()
        target.hardlink_to(original)
        attempt(base)
        target.unlink()
        os.mkfifo(target)
        attempt(base)
        target.unlink()
        target.parent.chmod(0o777)
        attempt(base)
        target.parent.chmod(0o700)
        link = self.root / "link"
        link.symlink_to(base)
        for unsafe in [
            link,
            "relative",
            f"{base}/../test-install",
            f"{base}/newline\n",
        ]:
            attempt(unsafe)
        self.assertFalse(target.exists())
        self.assertEqual(list(target.parent.iterdir()), [])

    def test_scripts_are_opt_in_and_standalone(self):
        self.config.write_text("[not valid toml")
        for shell in SHELLS:
            code = self.call("completion", shell)
            self.assertEqual(self.call("completions", shell), code)
            self.assertEqual(self.call("complete", shell), code)
            self.assertIn(str(self.blood), code)
            self.assertNotIn("source ", code)
            self.assertNotIn("eval ", code)
            self.assertNotIn("hook-env", code)
            self.assertNotIn(str(self.project), code)
        for args in (
            ["completion"],
            ["completions", "unknown"],
            ["completion", "bash", "--force"],
            ["completion", "bash", "zsh"],
        ):
            self.call(*args, status=None)
        self.assertEqual(list(self.project.iterdir()), [self.config])
        self.assertEqual(list(Path(self.env["HOME"]).iterdir()), [])

    def test_bash_registration_preserves_rust_and_honors_disabled_script(self):
        script = r"""
        set -eua
        existing() { :; }
        builtin complete -F existing mise
        old=$(complete -p mise)
        eval "$("$1" completion bash)"
        COMP_LINE='miseblood run al'
        __miseblood_complete
        [[ "${COMPREPLY[*]}" == alpha ]]
        eval "$("$1" --no-config completions bash)"
        __miseblood_complete
        [[ "${#COMPREPLY[@]}" == 0 ]]
        COMP_LINE='miseblood tas'
        __miseblood_complete
        [[ "${COMPREPLY[*]}" == 'task tasks' ]]
        [[ "$(complete -p mise)" == "$old" ]]
        """
        result = subprocess.run(
            [*SHELLS["bash"], "-c", script, "fixture", self.blood],
            env=paired_env(self.env),
            cwd=self.project,
            capture_output=True,
            text=True,
            timeout=6,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")

    @unittest.skipUnless(Path("/bin/zsh").is_file(), "Zsh is not installed")
    def test_zsh_does_not_initialize_completion_on_its_own(self):
        script = r"""
        if eval "$("$1" completion zsh)"; then exit 3; fi
        if (( $+functions[__miseblood_complete] )); then exit 4; fi
        mkdir -m 777 "$HOME/unsafe" || exit 6
        fpath+=("$HOME/unsafe")
        autoload -Uz compinit
        compinit -D -i || exit 7
        (( ! ${fpath[(Ie)$HOME/unsafe]} )) || exit 8
        rmdir "$HOME/unsafe" || exit 9
        compdef existing mise
        eval "$("$1" completions zsh)"
        [[ "$_comps[mise]" == existing ]] || exit 5
        [[ "$_comps[miseblood]" == __miseblood_complete ]]
        """
        result = subprocess.run(
            [*SHELLS["zsh"], "-c", script, "fixture", self.blood],
            env=paired_env(self.env),
            cwd=self.project,
            capture_output=True,
            text=True,
            timeout=6,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("compinit first", result.stderr)
        self.assertEqual(list(Path(self.env["HOME"]).iterdir()), [])

    def test_static_commands_subcommands_and_flag_choices(self):
        expected = set(
            "activate backends backend backend-list b bin-paths capabilities "
            "completion completions config cfg toml current deactivate dirs doctor "
            "dr env e exec x fmt help "
            "hook-env install i latest link ln list ls list-all list-remote ls-remote "
            "outdated up upgrade registry reshim run r search set settings shell sh "
            "status tasks task tool trust untrust uninstall unuse unset use vars "
            "version where which x".split()
        )
        self.assertLessEqual(expected, set(self.matches("", MISE_NO_CONFIG="1")))
        self.config.write_text("[malformed")
        for typed, complete in (
            ("run --ti", "--timings"),
            ("run --j", "--json"),
            ("capabilities --j", "--json"),
            ("capabilities inst", "install"),
            ("dirs --j", "--json"),
            ("install --j", "--json"),
            ("tasks va", "validate"),
            ("task info --", "--json"),
            ("tasks history --su", "--summary"),
            ("tasks history --source n", "native"),
            ("outdated --inst", "--installed"),
            ("reshim --dry", "--dry-run"),
            ("uninstall --dry", "--dry-run"),
            ("use --g", "--global"),
            ("unuse --g", "--global"),
            ("upgrade --dry-run-c", "--dry-run-code"),
            ("tasks deps --d", "--dot"),
            ("tasks ls --na", "--name-only"),
            ("cfg un", "unset"),
            ("toml se", "set"),
            ("settings g", "get"),
            ("backends l", "ls"),
            ("e --do", "--dotenv"),
            ("vars --json-e", "--json-extended"),
            ("latest --ins", "--installed"),
            ("list-remote --pre", "--prerelease"),
            ("registry --hid", "--hide-aliased"),
            ("search --match-type eq", "equal"),
            ("run -o si", "silent"),
            ("hook-env --shell z", "zsh"),
            ("completion ba", "bash"),
            ("complete --no-config z", "zsh"),
            ("activate --no-", "--no-hook-env"),
            ("activate --shell b", "bash"),
            ("hook-env --reason ch", "chpwd"),
            ("activate --s", "--shims"),
            ("shell --u", "--unset"),
            ("sh --a", "--all"),
            ("status --j", "--json"),
            ("trust --j", "--json"),
            ("doctor --j", "--json"),
            ("bin-paths --b", "--bin-names"),
            ("ls --mis", "--missing"),
            ("which --v", "--version"),
            ("tool --req", "--requested"),
            ("install --ar", "--archive"),
            ("use --pi", "--pin"),
            ("unuse --no-p", "--no-prune"),
            ("fmt --ch", "--check"),
        ):
            with self.subTest(typed=typed):
                self.assertIn(complete, self.matches(typed))

    def test_dynamic_names_scopes_profiles_and_disabled_config(self):
        self.assertEqual(
            self.matches("run "),
            sorted(
                [
                    "alpha",
                    "ci:check",
                    "space task",
                    "quote'word",
                    'double"word',
                    "Ωmega",
                    "worker",
                    "work-alias",
                ]
            ),
        )
        self.assertEqual(self.matches("run ci:c", "--colon"), ["check"])
        self.assertEqual(self.matches("ci:"), ["ci:check"])
        self.assertEqual(self.matches("r -q --jobs=2 wo"), ["work-alias", "worker"])
        self.assertEqual(self.matches("run alpha ::: ci:"), ["ci:check"])
        self.assertEqual(self.matches("tasks history --summary al"), ["alpha"])
        self.assertEqual(self.matches("task info al"), ["alpha"])
        self.assertEqual(self.matches("tasks deps alpha al"), ["alpha"])
        self.assertEqual(self.matches("run alpha -- ::: al"), [])
        self.assertEqual(self.matches("run alpha al"), [])
        self.assertEqual(self.matches("run ", "--no-config"), [])
        self.assertEqual(self.matches("--no-config run "), [])
        self.assertEqual(self.matches("run ", MISE_NO_CONFIG="1"), [])
        self.assertEqual(self.matches("run ", MISE_TRUSTED_CONFIG_PATHS=None), [])
        self.assertEqual(self.matches("run ", MISE_PARANOID="1"), [])
        self.assertEqual(self.matches("run ", MISE_SANDBOX_DENY_ALL="1"), [])
        self.assertIn("tasks", self.matches("", MISE_TRUSTED_CONFIG_PATHS=None))
        nested = self.project / "child project"
        nested.mkdir()
        (nested / "mise.qa.toml").write_text('[tasks]\nstaging="touch executed"\n')
        self.assertEqual(self.matches('-C "child project" run stag'), [])
        self.assertEqual(self.matches('-C "child project" -E qa run stag'), ["staging"])
        self.assertEqual(list(nested.iterdir()), [nested / "mise.qa.toml"])

    def test_scripts_aliases_and_linked_or_untrusted_directories(self):
        directory = self.project / "mise-tasks"
        directory.mkdir()
        task = directory / "deploy.sh"
        task.write_text('#!/bin/sh\n#MISE alias="release"\ntouch executed\n')
        self.assertEqual(self.matches("run dep"), [])
        task.chmod(0o755)
        self.assertEqual(self.matches("run dep"), ["deploy"])
        self.assertEqual(self.matches("run rel"), ["release"])
        self.assertEqual(
            self.matches("run ", MISE_TASK_DISABLE_PATHS=str(directory)),
            self.matches("run ", MISE_TASK_DISABLE_PATHS=str(task)),
        )
        outside = self.root / "outside"
        directory.rename(outside)
        directory.symlink_to(outside, target_is_directory=True)
        self.assertEqual(self.matches("run dep"), [])
        directory.unlink()
        self.config.write_text('[task_config]\nincludes=["../outside"]\n')
        self.assertEqual(self.matches("run rel"), [])
        self.config.write_text('[tasks.external]\nfile="../outside/deploy.sh"\n')
        self.assertEqual(self.matches("run ext"), [])
        self.assertFalse((self.project / "executed").exists())

    def test_trusted_usage_flags_and_choices_stay_declarative(self):
        usage = (
            'arg "[color]" { choices "red" "rose" "green" "bad;touch injected" }; '
            'flag "-o --output <format>" { choices "json" "table" }; '
            'flag "-q --quiet"'
        )
        self.config.write_text(
            '[tasks.build]\nalias="compile"\nrun="touch ran"\nusage='
            + json.dumps(usage)
            + '\n[tasks.secret]\nhide=true\nrun="true"\nusage='
            + json.dumps(usage)
            + '\n[shell_alias]\nll="touch trigger"\n'
        )
        for typed, expected in (
            ("run build ", ["green", "red", "rose"]),
            ("build r", ["red", "rose"]),
            ("compile -o t", ["table"]),
            ("r compile -q --", ["--output"]),
            ("r compile -q ::: build --q", ["--quiet"]),
            ("run build --output=j", ["--output=json"]),
            ("run build --output json -", ["--quiet", "-q"]),
            ("run build --output ", ["json", "table"]),
            ("run secret --", []),
            ("run build -- --", []),
            ("--no-config run build --", []),
            ("shell-alias get l", ["ll"]),
            ("shell-alias unset l", ["ll"]),
        ):
            with self.subTest(typed=typed):
                self.assertEqual(self.matches(typed), expected)
        self.assertEqual(self.matches("run build --output=j", "--equals"), ["json"])
        self.assertEqual(
            self.matches("run build --", MISE_TRUSTED_CONFIG_PATHS=None), []
        )
        self.assertEqual(self.matches("shell-alias get ", "--no-config"), [])
        self.assertEqual(list(self.project.iterdir()), [self.config])

    def test_bundled_registry_and_installed_versions_have_no_network_fallback(self):
        self.config.write_text('[tools]\nnode="24"\npython="3.13"\n')
        root = Path(self.env["MISE_DATA_DIR"]) / "installs/node"
        for version in ("24.9.0", "26.15.0", "invalid;touch injected"):
            target = root / version / "bin"
            target.mkdir(parents=True)
            (target / "node").symlink_to("/usr/bin/true")
        for typed, expected in (
            ("install nod", "node"),
            ("install aqua:Burnt", "aqua:BurntSushi/ripgrep"),
            ("install node@24", "node@24.9.0"),
            ("shell core:node@26", "core:node@26.15.0"),
            ("sh nodejs@26", "nodejs@26.15.0"),
            ("run --tool=node@26", "--tool=node@26.15.0"),
            ("run -t no", "node"),
            ("where no", "node"),
            ("current py", "python"),
            ("registry --backend aq", "aqua"),
            ("activate --shell=fi", "--shell=fish"),
            ("hook-env --reason=pr", "--reason=precmd"),
            ("env --shell=fi", "--shell=fish"),
        ):
            with self.subTest(typed=typed):
                self.assertIn(expected, self.matches(typed))
        self.assertEqual(
            self.matches("sh --unset no", MISEBLOOD_TOOL_NODE="24"), ["node"]
        )
        self.assertEqual(self.matches("sh node@"), ["node@24.9.0", "node@26.15.0"])
        self.assertEqual(self.matches("install node@9999"), [])
        self.assertEqual(self.matches("--no-config current py"), [])
        self.assertEqual(self.matches("current py", MISE_TRUSTED_CONFIG_PATHS=None), [])
        self.assertEqual(self.matches("install node@", MISE_PARANOID="1"), [])
        self.assertEqual(list(self.project.iterdir()), [self.config])

    def test_no_task_hooks_plugins_commands_or_remote_queries(self):
        trap = self.root / "trap"
        trap.write_text("#!/bin/sh\ntouch delegated\n")
        trap.chmod(0o755)
        self.config.write_text("""[hooks]
enter = "touch hooked"
[tools]
node = "latest"
[env]
_.source = "command.sh"
[tasks.check]
run = "touch executed"
skip_if = "touch condition"
usage = 'complete "value" run="touch expanded"'
""")
        (self.project / "command.sh").write_text("touch sourced\n")
        for typed, expected in (
            ("run ch", ["check"]),
            ("run check ", []),
            ("--upstream run ch", []),
            ("run $(touch injected) ", []),
            ("run 'unfinished", []),
            ("run " + "x" * 20000, []),
            ("run check -- $(touch bad)", []),
            ("latest nod", ["node"]),
            ("latest node@", []),
        ):
            with self.subTest(typed=typed):
                self.assertEqual(
                    self.matches(
                        typed, MISEBLOOD_FALLBACK=str(trap), MISE_AUTO_INSTALL="1"
                    ),
                    expected,
                )
        self.assertEqual(
            {child.name for child in self.project.iterdir()},
            {"mise.toml", "command.sh"},
        )
        for key in ("HOME", "MISE_DATA_DIR", "MISE_STATE_DIR", "MISE_CACHE_DIR"):
            self.assertEqual(list(Path(self.env[key]).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
