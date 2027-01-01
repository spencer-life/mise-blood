"""Exercise native Linux shim creation and dispatch in private disposable stores."""

import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from bench.workloads import Fixture, paired_env, script

ROOT = Path(__file__).resolve().parents[1]
COMMAND = "fixture-tool"


class NativeShims(unittest.TestCase):
    def setUp(self):
        previous = os.umask(0o022)
        self.addCleanup(os.umask, previous)
        sandbox = tempfile.TemporaryDirectory(prefix="miseblood-reshim-")
        self.addCleanup(sandbox.cleanup)
        self.root = Path(sandbox.name).resolve()
        fixture = Fixture(self.root, "empty")
        self.project = fixture.project
        self.cli = Path(os.getenv("MISEBLOOD_BIN", ROOT / "build/miseblood")).resolve()
        self.data = self.root / "private store"
        self.data.mkdir(mode=0o700)
        self.shims = self.data / "shims"
        self.shim = self.shims / COMMAND
        self.config = self.project / "mise.toml"
        self.config.write_text('[tools]\nnode="26"\n[env]\nLABEL="local"\n')
        self.bins = {}
        for major in (24, 26):
            folder = self.data / f"installs/node/{major}.1.0/bin"
            script(
                folder / COMMAND,
                f"""#!/bin/sh
printf '%s|%s|%s\\n' '{major}' "$LABEL" "$MISE_ENV"
for arg do printf '<%s>\\n' "$arg"; done
exit 17
""",
            )
            self.bins[major] = folder
        trap = self.root / "untrusted" / COMMAND
        script(trap, '#!/bin/sh\necho unexpected > "$HOME/marker"\nexit 42\n')
        self.env = paired_env(fixture.env) | {
            "MISEBLOOD_DATA_DIR": str(self.data),
            "MISEBLOOD_FALLBACK": str(trap),
            "PATH": f"{trap.parent}:/usr/bin:/bin",
        }
        self.marker = Path(self.env["HOME"]) / "marker"

    def invoke(self, *args, status=0, cwd=None, **env):
        result = subprocess.run(
            args,
            cwd=cwd or self.project,
            env=self.env | env,
            text=True,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            check=False,
            timeout=5,
        )
        self.assertFalse(self.marker.exists(), args)
        self.assertEqual(result.returncode, status, (args, result.stderr))
        return result

    def reshim(self, *args, **kwargs):
        return self.invoke(self.cli, "reshim", *args, **kwargs)

    def test_missing_global_option_must_not_turn_a_preview_into_a_write(self):
        for arg in ("--dry-run", "-n"):
            self.invoke(self.cli, "-E", arg, "reshim", status=1)
            self.assertFalse(self.shims.exists())

    def test_preview_concurrent_creation_and_idempotence_preserve_files(self):
        for flag in ("-n", "--dry-run"):
            self.assertEqual(self.reshim(flag).stdout, f"would create {COMMAND}\n")
            self.assertFalse(self.shims.exists())
        with ThreadPoolExecutor(max_workers=5) as pool:
            output = list(pool.map(lambda _: self.reshim().stdout, range(5)))
        self.assertEqual("".join(output), f"created {COMMAND}\n")
        for path in (self.shims, self.shim):
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o700)
        before = self.shim.stat()
        extra = self.shims / "untouched"
        extra.write_text("mine")
        self.assertEqual(self.reshim().stdout, "")
        self.assertEqual(self.reshim("-n").stdout, "")
        self.assertEqual(self.shim.stat().st_ino, before.st_ino)
        self.assertEqual(extra.read_text(), "mine")
        self.assertEqual(set(self.shims.iterdir()), {extra, self.shim})
        self.assertFalse((Path(self.env["MISE_DATA_DIR"]) / "shims").exists())

    def test_bash_and_zsh_activation_and_literal_arguments(self):
        self.reshim()
        for name, flags in (("bash", ("--noprofile", "--norc")), ("zsh", ("-f",))):
            binary = shutil.which(name, path="/usr/bin:/bin")
            with self.subTest(shell=name):
                if binary is None:
                    self.skipTest(f"{name} unavailable")
                command = f"""eval "$("$CLI" activate {name} --shims)" || exit 10
{COMMAND} --upstream 'a b' '' '--' --help '$(touch "$HOME/marker")'
"""
                run = self.invoke(
                    binary, *flags, "-c", command, status=17, CLI=str(self.cli)
                )
                self.assertEqual(
                    run.stdout,
                    "26|local|\n<--upstream>\n<a b>\n<>\n<-->\n<--help>\n"
                    '<$(touch "$HOME/marker")>\n',
                )
                self.assertEqual(run.stderr, "")

    def test_same_shim_follows_directory_profile_override_and_lock(self):
        self.reshim()
        child = self.project / "sub"
        child.mkdir()
        (child / "mise.toml").write_text('[tools]\nnode="24"\n')
        self.assertEqual(
            self.invoke(self.shim, cwd=child, status=17).stdout, "24|local|\n"
        )
        (self.project / "mise.test.toml").write_text('[tools]\nnode="24"\n')
        self.assertEqual(
            self.invoke(self.shim, status=17, MISE_ENV="test").stdout, "24|local|test\n"
        )
        self.assertEqual(
            self.invoke(self.shim, status=17, MISEBLOOD_TOOL_NODE="24").stdout,
            "24|local|\n",
        )
        self.config.write_text('[tool_config]\nlocked=true\n[tools]\nnode="26"\n')
        (self.project / "mise.lock").write_text(
            'lockfile_version=3\n[[tools.node]]\nversion="26.1.0"\n'
            'backend="core:node"\nspecifiers=["26"]\n'
        )
        self.assertEqual(self.invoke(self.shim, status=17).stdout, "26||\n")
        self.config.write_text('[tool_config]\nlocked=true\n[tools]\nnode="24"\n')
        self.invoke(self.shim, status=1)

    def test_default_store_and_active_bin_priority(self):
        data = Path(self.env["HOME"]) / ".local/share/miseblood"
        data.parent.mkdir(parents=True)
        self.data.rename(data)
        del self.env["MISEBLOOD_DATA_DIR"]
        self.config.write_text('[tools]\nnode="26"\nnpm="11.7.0"\n')
        standalone = data / "installs/npm/11.7.0" / COMMAND
        script(standalone, "#!/bin/sh\necho standalone\n")
        self.reshim()
        shim = data / "shims" / COMMAND
        self.assertEqual(self.invoke(shim).stdout, "standalone\n")
        standalone.unlink()
        self.assertEqual(self.invoke(shim, status=17).stdout, "26||\n")

    def test_verify_shim_and_executable_again_before_dispatch(self):
        self.reshim()
        self.invoke(self.shim, b"\xff", status=1)
        self.shim.chmod(0o755)
        self.invoke(self.shim, status=1)
        self.shim.chmod(0o700)
        program = self.bins[26] / COMMAND
        program.chmod(0o777)
        self.invoke(self.shim, status=1)
        program.chmod(0o755)
        with self.shim.open("a") as stream:
            stream.write("# changed\n")
        self.invoke(self.shim, status=1)
        self.reshim(status=1)

    def test_path_selection_and_aliases_are_rechecked_at_invocation(self):
        self.config.write_text('[tools]\nnode="path:./vendor"\n')
        vendor = self.project / "vendor/bin"
        script(vendor / "local", "#!/bin/sh\necho approved\n")
        alias = vendor / COMMAND
        alias.symlink_to("local")
        self.reshim()
        self.assertEqual(self.invoke(self.shim).stdout, "approved\n")
        slot = self.data / "installs/node/25.0.0"
        slot.symlink_to(vendor.parent)
        self.config.write_text('[tools]\nnode="25.0.0"\n')
        self.assertEqual(self.invoke(self.shim).stdout, "approved\n")
        alias.unlink()
        alias.symlink_to(self.env["MISEBLOOD_FALLBACK"])
        self.invoke(self.shim, status=1)
        self.reshim(status=1)

    def test_stale_or_untrusted_selection_cannot_fall_through_to_path(self):
        self.reshim()
        for controls in (
            {"MISEBLOOD_TRUSTED_CONFIG_PATHS": ""},
            {"MISE_SANDBOX": "1"},
            {"MISEBLOOD_USE_MISE_DIRS": "1"},
            {"MISEBLOOD_TOOL_NODE": "99", "MISE_AUTO_INSTALL": "1"},
        ):
            self.invoke(self.shim, status=1, **controls)
        self.config.write_text('[tools]\nnode="system"\n')
        self.invoke(self.shim, status=127)
        self.config.write_text('[env]\n_.path=["../untrusted"]\n')
        self.invoke(self.shim, status=127)
        self.assertFalse((self.data / "installs/node/99").exists())

    def test_recursion_malformed_names_and_outside_targets(self):
        bad = self.bins[26] / "bad name"
        script(bad, "#!/bin/sh\nexit 4\n")
        self.reshim(status=1)
        self.assertFalse(self.shims.exists())
        bad.unlink()
        self.reshim()
        program = self.bins[26] / COMMAND
        script(program, '#!/bin/sh\nexec "$MISEBLOOD_DATA_DIR/shims/fixture-tool"\n')
        self.assertIn("recursive", self.invoke(self.shim, status=1).stderr)
        program.unlink()
        program.symlink_to(self.env["MISEBLOOD_FALLBACK"])
        self.invoke(self.shim, status=1)
        self.reshim(status=1)
        for path in (
            "../x",
            str(self.root / "bad"),
            str(self.shims / "mise"),
            str(program),
        ):
            self.invoke(self.cli, "--_shim", path, status=1)

    def test_project_path_and_marked_secrets_do_not_override_dispatch(self):
        self.reshim()
        self.config.write_text('[tools]\nnode="26"\n[env]\n_.path=["../untrusted"]\n')
        script(self.bins[26] / COMMAND, '#!/bin/sh\necho "${COVERED-absent}"\n')
        result = self.invoke(self.shim, COVERED="private", __MISE_SECRET_KEYS="COVERED")
        self.assertEqual(result.stdout, "absent\n")

    def test_no_overwrite_on_occupied_or_linked_slots(self):
        self.shims.mkdir(mode=0o700)
        script(self.bins[26] / "earlier", "#!/bin/sh\nexit 0\n")
        outside = self.root / "other"
        outside.write_text("untouched")
        self.shim.symlink_to(outside)
        self.reshim(status=1)
        self.assertEqual(self.shim.readlink(), outside)
        self.assertEqual(outside.read_text(), "untouched")
        self.shim.unlink()
        self.shim.write_text("keep")
        self.reshim(status=1)
        self.assertEqual(self.shim.read_text(), "keep")
        self.assertFalse((self.shims / "earlier").exists())
        self.shim.unlink()
        os.mkfifo(self.shim)
        self.reshim(status=1)
        self.assertTrue(self.shim.is_fifo())

    def test_refuse_shared_modes_and_unsafe_paths(self):
        alias = self.root / "alias"
        alias.symlink_to(self.data)
        for controls in (
            {"MISEBLOOD_USE_MISE_DIRS": "1"},
            {"MISE_DATA_DIR": str(self.data)},
            {"MISE_INSTALLS_DIR": str(self.data / "installs")},
            {"MISE_SHIMS_DIR": str(alias / "shims")},
            {"MISEBLOOD_SHIMS_DIR": str(self.root / "other")},
            {"MISEBLOOD_DATA_DIR": str(alias)},
            {"MISEBLOOD_DATA_DIR": str(self.data / ".." / self.data.name)},
            {"MISEBLOOD_TRUSTED_CONFIG_PATHS": ""},
            {"MISE_SANDBOX": "1"},
        ):
            self.reshim(status=1, **controls)
        self.data.chmod(0o755)
        self.reshim(status=1)
        self.data.chmod(0o700)
        self.assertFalse(self.shims.exists())
        outside = self.root / "other"
        outside.mkdir(mode=0o700)
        self.shims.symlink_to(outside)
        self.reshim(status=1)
        self.assertEqual(list(outside.iterdir()), [])
