"""Install local release fixtures offline in an isolated tool store."""

import gzip
import hashlib
import io
import os
import stat
import subprocess
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

from bench.workloads import Fixture, script

ROOT = Path(__file__).resolve().parents[1]
BINARY = Path(os.getenv("MISE_BLOOD_BIN", ROOT / "build/mise-blood")).resolve()
PROGRAM = b"#!/bin/sh\nprintf 'tool:%s\\n' \"$1\"\n"
TREE = "node-v1.2.3-linux-x64"
NODE = f"{TREE}/bin/node"
URL = f"https://nodejs.org/dist/v1.2.3/{TREE}.tar.gz"
SINGLE = "aqua:acme/example"


def tar(entries):
    buf = io.BytesIO()
    with tarfile.open(mode="w:gz", fileobj=buf, format=tarfile.PAX_FORMAT) as archive:
        for path, content in entries:
            member = tarfile.TarInfo(path)
            member.mode = 0o6755
            if isinstance(content, tuple):
                member.type, member.linkname = content
            else:
                member.size = len(content)
            archive.addfile(member, io.BytesIO(content) if member.size else None)
    return buf.getvalue()


def zipped(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path, content in entries:
            archive.writestr(path, content)
    return buf.getvalue()


class Install(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix="mb-release-")
        self.addCleanup(work.cleanup)
        self.f = Fixture(Path(work.name).resolve(), "empty")
        self.config = self.f.project / "mise.toml"
        self.lock = self.f.project / "mise.lock"
        self.archive = self.f.project / "release"
        self.data = Path(self.f.env["MISE_DATA_DIR"])
        self.installs = self.data / "installs"
        self.version = self.installs / "node/1.2.3"

    def invoke(self, *args, status=0):
        proc = subprocess.run(
            [BINARY, *args],
            env=self.f.env,
            cwd=self.f.project,
            capture_output=True,
            text=True,
            timeout=8,
        )
        self.assertEqual(proc.returncode, status, (args, proc.stdout, proc.stderr))
        self.assertEqual(list(self.data.glob(".mise-blood-install*")), [])
        return proc

    def release(self, archive, *, tool="node", url=URL, extra="", backend=None):
        self.archive.write_bytes(archive)
        if backend is None:
            backend = "core:node" if tool == "node" else tool
        digest = hashlib.sha256(archive).hexdigest()
        self.config.write_text(f'[tools]\n"{tool}" = "1"\n')
        self.lock.write_text(
            f'lockfile_version = 3\n[[tools."{tool}"]]\nversion = "1.2.3"\n'
            f'backend = "{backend}"\nspecifiers = ["1"]\n'
            f'[tools."{tool}"."platforms.linux-x64"]\n'
            f'url = "{url}"\nchecksum = "sha256:{digest}"\n{extra}'
        )

    def install(self, status=0):
        return self.invoke("install", "--locked", "--archive", "release", status=status)

    def test_install_consumes_the_configured_lock_then_executes_without_mise(self):
        self.release(
            tar(
                [
                    (NODE, PROGRAM),
                    (f"{TREE}/bin/npm", (tarfile.SYMTYPE, "../lib/npm.js")),
                    (f"{TREE}/lib/npm.js", PROGRAM),
                    (f"{TREE}/share/{'a' * 145}.txt", b"fixture\n" * 12000),
                ]
            )
        )
        before = (self.config.read_bytes(), self.lock.read_bytes())
        for name in ("curl", "sha256sum", "mise"):
            script(self.f.project / name, "#!/bin/sh\ntouch invoked\nexit 100\n")
        self.f.env["PATH"] = f"{self.f.project}:/usr/bin:/bin"
        self.invoke("install", "--dry-run")
        self.invoke("install", "--dry-run-code", status=1)
        self.assertFalse(self.installs.exists())
        self.install()
        self.assertFalse((self.f.project / "invoked").exists())
        self.assertEqual(self.invoke("current", "node").stdout, "1.2.3\n")
        self.assertEqual(self.invoke("where", "node").stdout.strip(), str(self.version))
        for name in ("node", "npm"):
            self.assertEqual(self.invoke("exec", "--", name, "ok").stdout, "tool:ok\n")
        self.assertEqual(
            stat.S_IMODE((self.version / "bin/node").stat().st_mode), 0o755
        )
        self.assertEqual((self.version / "bin/npm").readlink(), Path("../lib/npm.js"))
        self.assertIn(
            hashlib.sha256(self.archive.read_bytes()).hexdigest(),
            (self.version / ".mise-blood.toml").read_text(),
        )
        self.assertEqual((self.config.read_bytes(), self.lock.read_bytes()), before)
        self.invoke("i", "node")
        self.invoke("install", "--dry-run-code")

    def test_supports_release_archives_zip_gzip_and_raw_files(self):
        for i, (filename, archive) in enumerate(
            [
                (
                    "release.zip",
                    zipped([("x/example", PROGRAM), ("LICENSE", b"license")]),
                ),
                ("release.tgz", tar([("bin/example", PROGRAM), ("tool", PROGRAM)])),
                ("release.tar", gzip.decompress(tar([("example", PROGRAM)]))),
                ("example.gz", gzip.compress(PROGRAM)),
                ("example", PROGRAM),
            ]
        ):
            with self.subTest(file=filename):
                name = f"github:owner{i}/example"
                url = f"https://github.com/owner{i}/example/releases/download/1.2.3/{filename}"
                self.release(archive, tool=name, url=url)
                self.install()
                self.assertEqual(
                    self.invoke("exec", "--", "example", "ok").stdout, "tool:ok\n"
                )
                slot = self.installs / f"github-owner{i}-example/1.2.3"
                self.assertEqual(
                    {p.name for p in (slot / "bin").iterdir()}, {"example"}
                )
                self.assertFalse((slot / "LICENSE").exists())

    def test_checksum_is_required_before_extraction_or_execution(self):
        self.release(tar([(NODE, PROGRAM)]))
        self.archive.write_bytes(b"not even an archive")
        self.assertIn("checksum mismatch", self.install(1).stderr)
        self.assertFalse(self.installs.exists())

    def test_rejects_unbound_misbound_or_ambiguous_release(self):
        self.release(tar([(NODE, PROGRAM)]))
        original = self.lock.read_text()
        for bad in (
            original.replace('specifiers = ["1"]', 'specifiers = ["2"]'),
            original.replace("1.2.3-linux", "1.2.4-linux"),
            original.replace('linux-x64"]', 'linux-arm64"]'),
            original.replace("https://nodejs.org", "http://nodejs.org"),
            original.replace("https://nodejs.org", "https://nodejs.org@host"),
            original.replace("sha256:", "blake3:"),
            original + 'provenance = "github-attestations"\n',
            original + 'repository_ids = ["required"]\n',
            original + "[tools.node.platforms.linux-x64]\n",
            "",
        ):
            with self.subTest(record=bad[:80]):
                self.lock.write_text(bad)
                self.install(1)
                self.assertFalse(self.installs.exists())

    def test_rejects_unsafe_members_and_invalid_runtime_trees(self):
        for entry in [
            ("../outside", PROGRAM),
            (f"{TREE}/../outside", PROGRAM),
            ("/outside", PROGRAM),
            (f"{TREE}/link", (tarfile.SYMTYPE, "../outside")),
            (f"{TREE}/bin/link", (tarfile.SYMTYPE, "../../outside")),
            (f"{TREE}/bin/link", (tarfile.LNKTYPE, NODE)),
            (f"{TREE}/fifo", (tarfile.FIFOTYPE, "")),
            (NODE, PROGRAM),
            ("other/file", PROGRAM),
            (f"{TREE}/.mise-blood.toml", b"forged"),
        ]:
            with self.subTest(member=entry[0]):
                self.release(tar([(NODE, PROGRAM), entry]))
                self.install(1)
                self.assertFalse(self.installs.exists())
                self.assertFalse((self.data / "outside").exists())
        for bad in (
            tar([(NODE, b"<html>")]),
            tar([(f"{TREE}/README", b"only docs")]),
            tar(
                [
                    (f"{TREE}/opt", (tarfile.SYMTYPE, "lib")),
                    (f"{TREE}/opt/child", PROGRAM),
                    (NODE, PROGRAM),
                ]
            ),
            tar([(NODE, PROGRAM)])[:-8],
        ):
            self.release(bad)
            self.install(1)
            self.assertFalse(self.installs.exists())

    def test_refuses_zip_traversal_collision_and_wrong_binary_format(self):
        url = "https://github.com/acme/example/releases/download/v1.2.3/linux.zip"
        for entries in [
            [("../example", PROGRAM)],
            [("x/example", PROGRAM), ("another/example", PROGRAM)],
            [("example", b"<html>bad download")],
        ]:
            self.release(zipped(entries), tool=SINGLE, url=url)
            self.install(1)
            self.assertFalse(self.installs.exists())

    def test_refuses_unsafe_store_and_incomplete_or_busy_slots(self):
        self.release(tar([(NODE, PROGRAM)]))
        other = self.f.root / "foreign"
        other.mkdir()
        self.installs.symlink_to(other)
        self.install(1)
        self.assertEqual(list(other.iterdir()), [])
        self.installs.unlink()
        self.version.parent.mkdir(parents=True)
        self.version.symlink_to(other / "dangling")
        self.install(1)
        self.assertEqual(self.version.readlink(), other / "dangling")
        self.version.unlink()
        marker = self.f.root / "state/incomplete-installs/node/1.2.3/postinstall-token"
        marker.parent.mkdir(parents=True)
        marker.write_text("busy")
        self.install(1)
        self.assertFalse(self.version.exists())
        self.assertEqual(marker.read_text(), "busy")

    def test_never_overwrites_an_existing_slot_or_runs_a_postinstall(self):
        self.release(tar([(NODE, PROGRAM)]))
        self.config.write_text(
            '[tools]\nnode = { version = "1", postinstall = "touch bad" }\n'
        )
        self.install(1)
        self.assertFalse((self.f.project / "bad").exists())
        self.assertFalse(self.installs.exists())
        self.config.write_text('[tools]\nnode = "1"\n')
        self.version.mkdir(parents=True)
        (self.version / "before").write_text("untouched")
        self.install()
        self.invoke("install", "--force", status=1)
        self.assertEqual([p.name for p in self.version.iterdir()], ["before"])

    def test_untrusted_projects_and_local_symlinks_are_refused(self):
        self.release(tar([(NODE, PROGRAM)]))
        trust = self.f.env.pop("MISE_TRUSTED_CONFIG_PATHS")
        self.install(1)
        self.f.env["MISE_TRUSTED_CONFIG_PATHS"] = trust
        alias = self.archive.with_suffix(".link")
        alias.symlink_to(self.archive)
        self.invoke("install", "--archive", alias, status=1)
        self.assertFalse(self.installs.exists())

    def test_offline_is_honored_in_every_position(self):
        self.release(tar([(NODE, PROGRAM)]))
        self.assertIn("offline", self.invoke("install", status=1).stderr)
        self.f.env.pop("MISE_OFFLINE")
        for command in [("--offline", "install"), ("install", "--offline")]:
            self.assertIn("offline", self.invoke(*command, status=1).stderr)
        self.config.write_text(self.config.read_text() + "[settings]\noffline = true\n")
        self.assertIn("offline", self.invoke("install", status=1).stderr)
        self.install()
