"""Offline crates with exact lock identities and optional real compiler coverage."""

import hashlib
import io
import json
import os
import tarfile
import tomllib
import unittest
from pathlib import Path

from bench.workloads import script
from integration import test_plugins as fixture

HOST = "x86_64-unknown-linux-gnu"
APP = "cargo:night-sky"
RELEASE = "night-sky-1.2.3"
RUSTUP = os.getenv("MISEBLOOD_TEST_RUSTUP_HOME")
SOURCE = "registry+https://github.com/rust-lang/crates.io-index"
URL = f"https://static.crates.io/crates/night-sky/{RELEASE}.crate"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pack(path, manifest, files):
    with tarfile.open(path, "w:gz", format=tarfile.USTAR_FORMAT) as archive:
        for name, content in ({"Cargo.toml": manifest} | files).items():
            body = content.encode()
            entry = tarfile.TarInfo(f"{path.stem}/{name}")
            entry.size = len(body)
            archive.addfile(entry, io.BytesIO(body))


class CargoInstall(unittest.TestCase):
    def setUp(self):
        self.case = fixture.Plugins()
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()
        self.project = self.case.project
        self.home = Path(self.case.env["HOME"])
        self.root = self.home / ".rustup"
        self.bin = self.root / "toolchains" / f"stable-{HOST}" / "bin"
        self.trigger = self.case.root / "compiled"
        self.slot = self.case.data / "installs/cargo-night-sky/1.2.3"
        self.call = self.case.call
        self.lock = self.project / "mise.lock"
        self.directory = self.project / "crates"
        self.directory.mkdir()
        self.crate = self.directory / f"{RELEASE}.crate"
        self.lib = self.directory / "cloud-2.0.0.crate"
        self.case.config.write_text(f'[tools]\nrust = "stable"\n"{APP}" = "1.2.3"\n')
        self.setup_rustup()
        self.freeze()

    def setup_rustup(self):
        self.bin.mkdir(parents=True)
        (self.root / "settings.toml").write_text(
            f'version = "12"\ndefault_toolchain = "stable-{HOST}"\n'
        )
        proxy = self.home / ".cargo/bin"
        trap = f"#!/bin/sh\ntouch '{self.case.marker}'\nexit 44\n"
        for name in ["cargo", "rustup", "rustc"]:
            script(proxy / name, trap)
        rust = self.case.data / "installs/rust"
        rust.mkdir(parents=True)
        (rust / "stable").symlink_to(proxy)
        script(self.bin / "rustc", trap)
        # This double checks the frozen invocation and environment. An optional
        # end-to-end test below builds the same inputs with real Cargo and rustc.
        script(
            self.bin / "cargo",
            "#!/bin/sh\nset -eu\n"
            f"touch '{self.trigger}'\n"
            'test "$PWD" = /\n'
            'test "$CARGO_NET_OFFLINE" = true\n'
            'test -z "${RUSTFLAGS-}${RUSTC_WRAPPER-}${CARGO_REGISTRY_TOKEN-}"\n'
            'test "$CARGO_HOME" = "$HOME"\n'
            f"test \"$HOME\" != '{self.home}'\n"
            f"test \"$RUSTC\" = '{self.bin}/rustc'\n"
            'test "$1" = --config && test "$3" = --config\n'
            'test "$5" = build && test "$6" = --frozen\n'
            "shift 8\n"
            'test "$1" = --manifest-path && test -s "$2"\n'
            'test "$3" = --target-dir\n'
            'mkdir -p "$4/release"\n'
            'cp /usr/bin/true "$4/release/night-sky"\n',
        )

    def freeze(self, *, dependency=True, edits=None, rewrite=None):
        pack(
            self.lib,
            '[package]\nname="cloud"\nversion="2.0.0"\nedition="2021"\n',
            {"src/lib.rs": "pub fn count() -> i32 { 42 }\n"},
        )
        manifest = '[package]\nname="night-sky"\nversion="1.2.3"\nedition="2021"\n'
        lock = 'version=4\n[[package]]\nname="night-sky"\nversion="1.2.3"\n'
        count = "42"
        if dependency:
            count = "cloud::count()"
            manifest += '[dependencies]\ncloud="2"\n'
            lock += f"""dependencies=["cloud"]
[[package]]
name="cloud"
version="2.0.0"
source="{SOURCE}"
checksum="{digest(self.lib)}"
"""
        files = {
            "src/main.rs": 'fn main() { println!("stars {}", ' + count + "); }\n",
            "Cargo.lock": rewrite(lock) if rewrite else lock,
        }
        pack(self.crate, manifest, files | (edits or {}))
        self.lock.write_text(f"""lockfile_version = 3
[[tools.rust]]
version="stable"
backend="core:rust"
specifiers=["stable"]
[[tools."{APP}"]]
version="1.2.3"
backend="{APP}"
specifiers=["1.2.3"]
[tools."{APP}"."platforms.linux-x64"]
url="{URL}"
checksum="sha256:{digest(self.crate)}"
""")

    def install(self, *, archive=None, code=0, **env):
        return self.call(
            "install",
            "--locked",
            "--archive",
            str(archive or self.directory),
            APP,
            code=code,
            **env,
        )

    def refused(self, **kwargs):
        result = self.install(code=1, **kwargs)
        self.assertFalse(self.slot.exists(), result.stderr)
        self.assertFalse(self.trigger.exists(), result.stderr)
        return result

    def test_dry_run_named_build_and_cache_hit(self):
        before = self.call("install", "--locked", "--dry-run", "--json", APP)
        self.assertEqual(json.loads(before.stdout)["missing_count"], 1)
        self.assertFalse(self.trigger.exists())
        self.install(RUSTFLAGS="ignored", RUSTC_WRAPPER="ignored")
        self.assertTrue(self.trigger.is_file())
        self.assertTrue((self.slot / "bin/night-sky").is_file())
        receipt = tomllib.loads((self.slot / ".miseblood.toml").read_text())
        self.assertEqual(receipt["sha256"], digest(self.crate))
        self.assertEqual(receipt["full"], APP)
        self.assertEqual(self.call("current", APP).stdout, "1.2.3\n")
        self.call("exec", "--", "night-sky")
        self.trigger.unlink()
        self.install()
        self.assertFalse(self.trigger.exists())

    @unittest.skipUnless(RUSTUP, "set MISEBLOOD_TEST_RUSTUP_HOME to use local Cargo")
    def test_real_offline_vendored_build(self):
        self.install(RUSTUP_HOME=RUSTUP)
        self.assertEqual(
            self.call("exec", "--", "night-sky", RUSTUP_HOME=RUSTUP).stdout,
            "stars 42\n",
        )

    def test_standalone_archive(self):
        self.freeze(dependency=False)
        self.install(archive=self.crate)
        self.assertTrue(self.trigger.is_file())

    def test_dependency_archive_is_required_and_checked_before_compilation(self):
        self.refused(archive=self.crate)
        self.lib.write_bytes(b"modified")
        self.refused()
        self.lib.unlink()
        self.refused()
        self.lib.symlink_to(self.crate)
        self.refused()

    def test_explicit_and_trusted_build_only(self):
        for args in (
            ("install", "--locked", "--archive", str(self.directory)),
            ("install", "--archive", str(self.directory), APP),
            ("install", "--locked", APP),
        ):
            with self.subTest(args=args):
                self.call(*args, code=1)
                self.assertFalse(self.trigger.exists())
        self.refused(MISEBLOOD_TRUSTED_CONFIG_PATHS=str(self.home))
        self.refused(MISE_CARGO_BINSTALL="1")
        self.refused(MISEBLOOD_DATA_DIR=self.case.env["MISE_DATA_DIR"])

    def test_invalid_lock_or_source_identity(self):
        original = self.lock.read_text()
        for change in [
            original.split('\n[tools."cargo:night-sky"')[0],
            original.replace(URL, "https://invalid.example/other.crate"),
            original.replace(digest(self.crate), "f" * 64),
            original.replace('backend="cargo:night-sky"', 'backend="cargo:other"'),
            original.replace('backend="core:rust"', 'backend="core:another"'),
            original.replace('version="1.2.3"', 'version="1.2.4"'),
        ]:
            with self.subTest(lock=change):
                self.lock.write_text(change)
                self.refused()

    def test_invalid_build_inputs(self):
        for files in [
            {"Cargo.lock": "version = 4"},
            {"Cargo.toml": '[package]\nname = "fake"\nversion="1.2.3"\n'},
            {".cargo/config.toml": "[build]\nrustc='custom'\n"},
            {"../outside": "bad"},
        ]:
            with self.subTest(files=files):
                self.freeze(edits=files)
                self.refused()
        self.freeze(rewrite=lambda text: text.replace(SOURCE, "git+https://invalid"))
        self.refused()

    def test_failed_or_invalid_compilation_does_not_publish(self):
        for body in [
            "exit 1",
            "exit 0",
            'shift 8\nmkdir -p "$4/release"\nln -s /bin/true "$4/release/night-sky"',
            'shift 8\nmkdir -p "$4/release"\necho invalid > "$4/release/night-sky"',
        ]:
            with self.subTest(body=body):
                script(self.bin / "cargo", f"#!/bin/sh\n{body}\n")
                self.refused()
