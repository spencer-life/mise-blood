"""Install local release fixtures offline in an isolated tool store."""

import gzip
import hashlib
import io
import json
import os
import stat
import subprocess
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from bench.workloads import Fixture, paired_env, script

ROOT = Path(__file__).resolve().parents[1]
BINARY = Path(os.getenv("MISEBLOOD_BIN", ROOT / "build/miseblood")).resolve()
PROGRAM = b"#!/bin/sh\nprintf 'tool:%s\\n' \"$1\"\n"
TREE = "node-v1.2.3-linux-x64"
NODE = f"{TREE}/bin/node"
URL = f"https://nodejs.org/dist/v1.2.3/{TREE}.tar.gz"
SINGLE = "aqua:acme/example"
BUN_ZIP = (
    "bun",
    "https://github.com/oven-sh/bun/releases/download/bun-v1.2.3/bun-linux-x64.zip",
    "bun-linux-x64/bun",
)
DENO_ZIP = (
    "deno",
    "https://github.com/denoland/deno/releases/download/v1.2.3/deno-x86_64-unknown-linux-gnu.zip",
    "deno",
)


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
            env=paired_env(self.f.env),
            cwd=self.f.project,
            capture_output=True,
            text=True,
            timeout=8,
        )
        self.assertEqual(proc.returncode, status, (args, proc.stdout, proc.stderr))
        self.assertEqual(list(self.data.glob(".miseblood-install*")), [])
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

    def test_locked_install_consumes_an_existing_managed_lock_without_bootstrap(self):
        self.release(tar([(NODE, PROGRAM)]))
        self.config.write_text(
            '[tools]\nnode = { version = "1", auto_update = "7d" }\n'
            "[settings]\nlockfile = true\n"
            '[bootstrap.services]\ndemo = { run = "touch ran" }\n'
        )
        before = (self.config.read_bytes(), self.lock.read_bytes())
        for flags in (
            ("install", "--locked"),
            ("--locked", "install"),
            ("install",),
        ):
            plan = self.invoke(*flags, "--dry-run", "--json")
            self.assertEqual(json.loads(plan.stdout)["missing_count"], 1)
            self.assertFalse(self.installs.exists())
        self.install()
        self.assertTrue((self.version / "bin/node").is_file())
        self.assertEqual((self.config.read_bytes(), self.lock.read_bytes()), before)
        self.assertFalse((self.f.project / "ran").exists())

    def test_inspection_never_enables_custom_downloads_or_unknown_selectors(self):
        self.release(tar([(NODE, PROGRAM)]))
        self.config.write_text(
            '[tools]\nnode = { version = "1", version_list_url = '
            '"https://example.invalid/versions", version_expr = "ignored" }\n'
        )
        plan = self.invoke("install", "--locked", "--dry-run", "--json")
        self.assertEqual(json.loads(plan.stdout)["missing_count"], 1)
        self.install(1)
        for custom in (
            '[hooks]\npostinstall = "touch ran"\n[tools]\nnode = "1"',
            '[tools]\nnode = {version="1", postinstall="touch ran"}',
            '[tools]\nnode = {version="1", auto_update=13}',
            '[tools]\nnode = {version="1", unsupported_field=true}',
            '[alias.node.versions]\nold="1"\n[tools]\nnode = "old"',
        ):
            self.config.write_text(custom)
            self.invoke("install", "--locked", "--dry-run", "--json", status=1)
            self.install(1)
        self.assertFalse(self.installs.exists())
        self.assertFalse((self.f.project / "ran").exists())

    def test_task_only_release_needs_exact_lock_spec_and_local_trust(self):
        self.release(tar([(NODE, PROGRAM)]))
        self.config.write_text(
            '[tasks.check]\ntools = { node = "1.2.3" }\nrun = "node ready"\n'
        )
        self.lock.write_text(
            self.lock.read_text().replace(
                'specifiers = ["1"]', 'specifiers = ["1.2.3"]'
            )
        )
        args = ("install", "--locked", "--archive", "release")
        self.invoke(*args, "node@1.2.4", status=1)
        self.invoke(*args, "node@1", status=1)
        self.invoke(*args, "node", status=1)
        self.invoke("-C", "..", *args, "node@1.2.3", status=1)
        trust = self.f.env.pop("MISE_TRUSTED_CONFIG_PATHS")
        self.invoke(*args, "node@1.2.3", status=1)
        self.f.env["MISE_TRUSTED_CONFIG_PATHS"] = trust
        self.assertFalse(self.version.exists())
        self.invoke(*args, "node@1.2.3")
        self.assertEqual(self.invoke("run", "-q", "check").stdout, "tool:ready\n")

    def test_machine_plan_requires_preview_and_skips_the_payload(self):
        self.release(tar([(NODE, PROGRAM)]))
        # Passing an archive here would perform a real install without the guard.
        rejected = self.invoke(
            "install", "--locked", "--archive", "release", "--json", status=1
        )
        self.assertEqual(rejected.stdout, "")
        self.assertIn("requires --dry-run", rejected.stderr)
        self.assertFalse(self.installs.exists())
        self.archive.rename(self.archive.with_name("unused"))
        report = {
            "schema_version": 1,
            "missing_count": 1,
            "tools": [
                {
                    "name": "node",
                    "version": "1.2.3",
                    "source": "lockfile",
                    "installed": False,
                }
            ],
        }
        for flag, status in (("--dry-run", 0), ("-n", 0), ("--dry-run-code", 1)):
            proc = self.invoke(
                "i", "--locked", flag, "-J", "--archive", "private-file", status=status
            )
            self.assertEqual(proc.stderr, "")
            self.assertEqual(json.loads(proc.stdout), report)
            self.assertNotIn("private", proc.stdout)
            self.assertFalse(self.installs.exists())
        self.archive.with_name("unused").rename(self.archive)
        self.install()
        report["missing_count"] = 0
        report["tools"][0]["installed"] = True
        proc = self.invoke("install", "--dry-run-code", "--json", "node")
        self.assertEqual(json.loads(proc.stdout), report)
        self.assertFalse(proc.stderr)

    def test_machine_plan_never_fetches_unresolved_requests(self):
        proc = self.invoke("install", "--json", "-n", "node@26", "go@1.26")
        plan = json.loads(proc.stdout)
        self.assertEqual(plan["missing_count"], 2)
        self.assertEqual([row["name"] for row in plan["tools"]], ["node", "go"])
        self.assertEqual([row["version"] for row in plan["tools"]], ["26", "1.26"])
        self.assertTrue(all(row["source"] == "request" for row in plan["tools"]))
        self.assertFalse(self.installs.exists())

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
            (self.version / ".miseblood.toml").read_text(),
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

    def test_native_aqua_programs_resolve_from_their_published_bin_directory(self):
        for tool, owner in (
            ("pnpm", "pnpm"),
            ("terraform", "hashicorp"),
            ("packer", "hashicorp"),
        ):
            backend = f"aqua:{owner}/{tool}"
            url = f"https://github.com/{owner}/{tool}/releases/download/v1.2.3/program.zip"
            for name in (tool, backend):
                with self.subTest(name=name):
                    self.release(
                        zipped([(tool, PROGRAM)]), tool=name, url=url, backend=backend
                    )
                    self.install()
                    version = Path(self.invoke("where", name).stdout.strip())
                    self.assertTrue((version / ".miseblood.toml").is_file())
                    self.assertEqual(
                        self.invoke("which", tool).stdout.strip(),
                        str(version / "bin" / tool),
                    )
                    self.assertEqual(
                        self.invoke("exec", "--", tool, "ok").stdout, "tool:ok\n"
                    )
                    self.install()

    def test_cpython_locks_require_a_release_date_supported_layout_and_both_names(self):
        base = "https://github.com/astral-sh/python-build-standalone/releases/download"
        stem = (
            "cpython-1.2.3+{tag}-x86_64-unknown-linux-gnu-install_only{suffix}.tar.gz"
        )
        entries = [
            ("python/bin/python3", PROGRAM),
            ("python/bin/python", (tarfile.SYMTYPE, "python3")),
        ]
        for tag, suffix in (
            ("release", ""),
            ("2026121X", "_stripped"),
            ("20261215", "_extra"),
            ("20261215", "_stripped"),
        ):
            url = f"{base}/{tag}/" + stem.format(tag=tag, suffix=suffix)
            missing = tag == "20261215" and suffix == "_stripped"
            self.release(
                tar(entries[:1] if missing else entries),
                tool="python",
                backend="core:python",
                url=url,
            )
            self.install(1)
            self.assertFalse((self.installs / "python/1.2.3").exists())
        self.release(tar(entries), tool="python", backend="core:python", url=url)
        self.install()
        for name in ("python3", "python"):
            self.assertEqual(self.invoke("exec", "--", name, "ok").stdout, "tool:ok\n")

    def test_direct_requests_respect_lock_and_network_policy(self):
        self.config.write_text('[tools]\nnode="26"\ngo={prefix="1.26"}\n')
        self.invoke("install", "--dry-run")
        self.invoke("install", "--dry-run-code", status=1)
        self.assertIn("offline", self.invoke("install", status=1).stderr)
        self.f.env.pop("MISE_OFFLINE")
        self.invoke("install", "--locked", status=1)
        self.invoke("install", "--locked", "node@26.1.2", status=1)
        self.invoke("install", "--archive", "file", "node@26.1.2", status=1)
        self.invoke("install", "node@26", "other@1.2.3", status=1)
        self.invoke("install", "node@1.2.3-rc", status=1)
        self.f.env["MISE_PREFER_OFFLINE"] = "1"
        self.invoke("install", "node@26.1.2", status=1)
        self.assertFalse(self.installs.exists())

    def test_runtime_zips_honor_locked_versions_then_support_local_use(self):
        for name, url, member in (BUN_ZIP, DENO_ZIP):
            with self.subTest(runtime=name):
                self.release(
                    zipped([(member, PROGRAM)]),
                    tool=name,
                    backend=f"core:{name}",
                    url=url,
                )
                original = (self.config.read_bytes(), self.lock.read_bytes())
                self.install()
                self.assertEqual(
                    (self.config.read_bytes(), self.lock.read_bytes()), original
                )
                slot = self.installs / name / "1.2.3"
                self.assertEqual((slot / "bin" / name).read_bytes(), PROGRAM)
                self.assertEqual(self.invoke("current", name).stdout, "1.2.3\n")
                self.assertEqual(
                    self.invoke("exec", "--", name, "ok").stdout, "tool:ok\n"
                )
                if name == "bun":
                    alias = slot / "bin/bunx"
                    self.assertEqual(os.readlink(alias), "./bun")
                    self.assertEqual(
                        self.invoke("which", "bunx").stdout.strip(), str(alias)
                    )
                    self.assertEqual(
                        self.invoke("exec", "--", "bunx", "ok").stdout, "tool:ok\n"
                    )
                self.invoke("use", name, status=2)
                self.assertEqual(
                    (self.config.read_bytes(), self.lock.read_bytes()), original
                )
                self.lock.unlink()
        self.config.unlink()
        self.invoke("use", "--offline", "--pin", "bun@1", "deno@1.2")
        self.assertEqual(
            self.config.read_text(), '[tools]\nbun = "1.2.3"\ndeno = "1.2.3"\n'
        )
        self.invoke("install", "--dry-run-code")

    def test_preserves_verified_bun_baseline_and_upstream_deno_lock_urls(self):
        for name, url, member in (
            (
                "bun",
                BUN_ZIP[1].replace("x64.zip", "x64-baseline.zip"),
                "bun-linux-x64-baseline/bun",
            ),
            (
                "deno",
                "https://dl.deno.land/release/v1.2.3/deno-x86_64-unknown-linux-gnu.zip",
                "deno",
            ),
        ):
            archive = zipped([(member, PROGRAM)])
            self.release(archive, tool=name, backend=f"core:{name}", url=url)
            self.archive.write_bytes(b"wrong")
            self.assertIn("checksum mismatch", self.install(1).stderr)
            self.archive.write_bytes(archive)
            self.install()
            self.assertEqual(self.invoke("current", name).stdout, "1.2.3\n")

    def test_runtime_lock_urls_and_archive_members_must_match(self):
        for name, url, member in (BUN_ZIP, DENO_ZIP):
            for bad in (
                url.replace("1.2.3", "1.2.4"),
                url.replace("github.com", "github.com@other.invalid"),
                url.replace("x64", "arm64").replace("x86_64", "aarch64"),
                url + "?extra",
                url + "/",
            ):
                with self.subTest(url=bad):
                    self.release(
                        zipped([(member, PROGRAM)]),
                        tool=name,
                        backend=f"core:{name}",
                        url=bad,
                    )
                    self.install(1)
            for entries in (
                [(f"other/{name}", PROGRAM)],
                [(member, PROGRAM), ("bunx", PROGRAM)],
                [(f"../{name}", PROGRAM)],
            ):
                with self.subTest(entries=entries):
                    self.release(
                        zipped(entries), tool=name, backend=f"core:{name}", url=url
                    )
                    self.install(1)
        self.assertFalse(self.installs.exists())

    def test_direct_runtime_installs_honor_dry_offline_and_locked_requests(self):
        requested = ("bun@1.5.0", "deno@2.9")
        for verb in ("install", "use"):
            result = self.invoke(verb, "--dry-run", *requested)
            for tool in requested:
                self.assertIn(tool, result.stderr)
            self.invoke(verb, "--dry-run-code", *requested, status=1)
            self.assertIn("offline", self.invoke(verb, *requested, status=1).stderr)
        self.f.env.pop("MISE_OFFLINE")
        for verb in ("install", "use"):
            self.assertIn(
                "offline", self.invoke(verb, "--offline", *requested, status=1).stderr
            )
        for spec in requested:
            self.assertIn(
                "mise.lock", self.invoke("install", "--locked", spec, status=1).stderr
            )
            self.invoke("install", "--archive", "release", spec, status=1)
        self.invoke("install", *requested, "other@1.0.0", status=1)
        self.invoke("use", "--dry-run", "bun", "deno")
        self.assertFalse(self.config.exists())
        self.assertFalse(self.installs.exists())

    def test_policy_overrides_and_interruptions_block_the_whole_runtime_batch(self):
        self.f.env.pop("MISE_OFFLINE")
        requested = ("bun@1.5.0", "deno@2.9")
        for key, value, reason in (
            ("MISE_BUN_VERIFY", "0", "MISE_BUN_VERIFY"),
            (
                "MISE_DENO_DOWNLOAD_MIRROR",
                "https://other.invalid",
                "MISE_DENO_DOWNLOAD_MIRROR",
            ),
            ("MISE_USE_VERSIONS_HOST", "0", "host disabled"),
            ("MISE_GITHUB_ATTESTATIONS", "0", "MISE_GITHUB_ATTESTATIONS"),
            ("DENO_INSTALL_MIRROR", "https://other.invalid", "DENO_INSTALL_MIRROR"),
            ("MISE_PREFER_OFFLINE", "1", "offline"),
        ):
            with self.subTest(key=key), patch.dict(self.f.env, {key: value}):
                for verb in ("install", "use"):
                    self.assertIn(
                        reason, self.invoke(verb, *requested, status=1).stderr
                    )
        with patch.dict(self.f.env, {"MISE_LOCKED_VERIFY_PROVENANCE": "1"}):
            self.assertIn(
                "MISE_LOCKED_VERIFY_PROVENANCE",
                self.invoke("install", *requested, status=1).stderr,
            )
            self.assertIn("overrides", self.invoke("use", *requested, status=2).stderr)
        for setting in (
            "bun.verify = false",
            'deno.download_mirror = "https://other.invalid"',
        ):
            self.config.write_text(f"[settings]\n{setting}\n")
            self.assertIn(
                "settings.", self.invoke("install", *requested, status=1).stderr
            )
            self.config.unlink()
        for path in (
            "state/incomplete-installs/deno/2.9.10/postinstall-token",
            "state/incomplete-installs/bun/1.5.0/incomplete",
            "cache/deno/2.9.10/incomplete",
            "cache/deno/2.9.10/postinstall-token",
        ):
            marker = self.f.root / path
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_bytes(b"pending")
            for verb in ("install", "use"):
                self.assertIn(
                    "incomplete", self.invoke(verb, *requested, status=1).stderr
                )
            self.assertEqual(marker.read_bytes(), b"pending")
            marker.unlink()
        outside = self.f.root / "other"
        outside.mkdir()
        self.installs.symlink_to(outside)
        for verb in ("install", "use"):
            self.assertIn("unsafe", self.invoke(verb, *requested, status=1).stderr)
        self.assertEqual(list(outside.iterdir()), [])
        self.assertFalse(self.config.exists())

    def test_install_will_not_reuse_a_runtime_with_unfinished_postinstall(self):
        binary = self.installs / "deno/2.9.10/bin/deno"
        script(binary, "#!/bin/sh\nexit 99\n")
        state = self.f.root / "state/incomplete-installs"
        state.mkdir(parents=True)
        (state / ".migrated").touch()
        for marker in (
            state / "deno/2.9.10/postinstall-token",
            self.f.root / "cache/deno/2.9.10/incomplete",
            self.f.root / "cache/deno/2.9.10/postinstall-token",
        ):
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_bytes(b"pending")
            for verb in ("install", "use"):
                self.assertIn(
                    "incomplete", self.invoke(verb, "deno@2", status=1).stderr
                )
            self.assertEqual(marker.read_bytes(), b"pending")
            marker.unlink()
        self.assertFalse(self.config.exists())
        self.invoke("install", "deno@2")

    def test_interrupted_locked_releases_cannot_be_reused_after_state_migration(self):
        state = self.f.root / "state/incomplete-installs"
        state.mkdir(parents=True)
        (state / ".migrated").touch()
        for backend in ("github", "aqua"):
            name = f"{backend}:acme/example"
            self.release(
                PROGRAM,
                tool=name,
                url="https://github.com/acme/example/releases/download/1.2.3/example",
            )
            self.install()
            for filename in ("incomplete", "postinstall-token"):
                marker = (
                    self.f.root / "cache" / f"{backend}-acme-example/1.2.3" / filename
                )
                marker.parent.mkdir(parents=True, exist_ok=True)
                marker.write_text("busy")
                self.assertIn("incomplete", self.install(1).stderr)
                self.assertEqual(marker.read_text(), "busy")
                marker.unlink()
            self.install()

    def test_frozen_node_accepts_verification_and_github_login_preferences(self):
        self.release(tar([(NODE, PROGRAM)]))
        self.config.write_text(
            self.config.read_text()
            + "\n[settings.node]\nverify = true\n[settings.github]\n"
            + "gh_cli_tokens = false\nuse_git_credentials = true\n"
        )
        self.install()
        self.assertEqual(
            self.invoke("which", "node").stdout.strip(), str(self.version / "bin/node")
        )

    def test_frozen_node_does_not_skip_source_overrides_or_checksums(self):
        self.release(tar([(NODE, PROGRAM)]))
        text = self.config.read_text()
        for extra in (
            "node.verify = false",
            'node.mirror_url = "https://example.invalid"',
            'github.api_url = "https://example.invalid"',
        ):
            self.config.write_text(text + "\n[settings]\n" + extra + "\n")
            self.install(1)
        self.config.write_text(text + "\n[settings.node]\nverify = true\n")
        self.archive.write_bytes(b"wrong payload")
        self.assertIn("checksum", self.install(1).stderr)
        self.assertFalse(self.version.exists())

    def test_recorded_github_attestation_never_relaxes_a_reverification_policy(self):
        self.release(
            PROGRAM,
            tool=SINGLE,
            url="https://github.com/acme/example/releases/download/1.2.3/example",
            extra='provenance = "github-attestations"\n',
        )
        self.f.env["MISE_LOCKED_VERIFY_PROVENANCE"] = "1"
        self.install(1)
        self.assertFalse(self.installs.exists())
        self.f.env.pop("MISE_LOCKED_VERIFY_PROVENANCE")
        self.install()
        self.assertEqual(self.invoke("exec", "--", "example", "ok").stdout, "tool:ok\n")

    def test_install_tree_verification_is_never_silently_skipped(self):
        self.release(tar([(NODE, PROGRAM)]))
        original = self.config.read_text()
        for value in ("true", '"bad"'):
            self.config.write_text(
                original + f"[settings]\nexperimental=true\nverify_installs={value}\n"
            )
            self.assertIn("verify_installs", self.install(1).stderr)
            self.assertFalse(self.installs.exists())
        self.config.write_text(original)
        self.f.env["MISE_VERIFY_INSTALLS"] = "0"
        self.install()
        (self.version / "bin/node").write_bytes(b"modified")
        for value in ("1", "invalid"):
            self.f.env["MISE_VERIFY_INSTALLS"] = value
            for args in (("install", "--dry-run"), ("install",), ("use", "node@1")):
                self.assertIn(
                    "MISE_VERIFY_INSTALLS", self.invoke(*args, status=1).stderr
                )
            self.assertIn("MISE_VERIFY_INSTALLS", self.install(1).stderr)
        self.f.env.pop("MISE_VERIFY_INSTALLS")
        self.config.write_text(original + "[settings]\nverify_installs=true\n")
        self.assertIn("verify_installs", self.install(1).stderr)
        self.assertEqual((self.version / "bin/node").read_bytes(), b"modified")

    def test_disabled_names_cover_aliases_spaces_and_explicit_core_backend(self):
        self.release(tar([(NODE, PROGRAM)]))
        for disabled in ("nodejs", "core:node", "python, node", "core:nodejs"):
            with self.subTest(disabled=disabled):
                self.f.env["MISE_DISABLE_TOOLS"] = disabled
                self.invoke("install", "--dry-run-code")
                self.install()
                self.assertFalse(self.installs.exists())
                self.invoke("install", "--archive", "release", "node", status=1)
        self.f.env.pop("MISE_DISABLE_TOOLS")
        self.install()
        for disabled in ("nodejs", "core:node", "python, node"):
            self.f.env["MISE_DISABLE_TOOLS"] = disabled
            self.invoke("which", "node", status=1)
            self.assertEqual(self.invoke("bin-paths", "--json").stdout.strip(), "[]")

    def test_legacy_and_current_node_mirror_settings_have_the_same_policy(self):
        self.release(tar([(NODE, PROGRAM)]))
        for key in ("NODE_BUILD_MIRROR_URL", "MISE_NODE_MIRROR_URL"):
            self.f.env[key] = "https://mirror.invalid"
            self.assertIn(key, self.install(1).stderr)
            self.assertFalse(self.installs.exists())
            self.f.env.pop(key)
        self.install()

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
            original.replace('specifiers = ["1"]', ""),
            original.replace("core:node", "core:node[flavor=other]"),
            original.replace("core:node", "core:python"),
            original.replace(
                "specifiers =", 'options = { bin = "other" }\nspecifiers ='
            ),
            original.replace(
                "specifiers =", 'unsupported_platforms = "linux-x64"\nspecifiers ='
            ),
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
            (f"{TREE}/.miseblood.toml", b"forged"),
            (f"{TREE}/.mise-bins/README", b"invalid bin override"),
        ]:
            with self.subTest(member=entry[0]):
                self.release(tar([(NODE, PROGRAM), entry]))
                self.install(1)
                self.assertFalse(self.installs.exists())
                self.assertFalse((self.data / "outside").exists())
        for bad in (
            tar([(NODE, b"<html>")]),
            tar([(NODE, b"#!/")]),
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

    def test_conf_d_lock_must_also_be_trusted(self):
        self.release(tar([(NODE, PROGRAM)]))
        fragment = self.f.project / ".mise/conf.d"
        fragment.mkdir(parents=True)
        self.config.rename(fragment / "tools.toml")
        self.lock.rename(fragment.parent / "mise.lock")
        self.f.env["MISE_TRUSTED_CONFIG_PATHS"] = str(fragment)
        self.install(1)
        self.assertFalse(self.installs.exists())
        self.f.env["MISE_TRUSTED_CONFIG_PATHS"] = str(fragment.parent)
        self.install()

    def test_release_settings_cannot_be_ignored(self):
        self.release(tar([(NODE, PROGRAM)]))
        for key, value in (
            ("MISE_LOCKFILE", "0"),
            ("MISE_ARCH", "arm64"),
            ("MISE_OS", "darwin"),
            ("MISE_LIBC", "musl"),
            ("MISE_LOCKED_VERIFY_PROVENANCE", "1"),
            ("MISE_PROVENANCE_API_FAILURES_FATAL", "1"),
            ("MISE_NODE_MIRROR_URL", "local"),
            ("MISE_CACHE_DIR", str(self.version)),
        ):
            with self.subTest(name=key):
                before = self.f.env.copy()
                self.f.env[key] = value
                self.install(1)
                self.assertFalse(self.installs.exists())
                self.f.env = before
        original = self.config.read_text()
        for setting in (
            "lockfile=false",
            'arch="arm64"',
            "locked_verify_provenance=true",
        ):
            self.config.write_text(original + "[settings]\n" + setting + "\n")
            self.install(1)
            self.assertFalse(self.installs.exists())

    def test_platform_filter_and_unsupported_overrides_cannot_install(self):
        self.release(tar([(NODE, PROGRAM)]))
        original = self.config.read_text()
        for macos in ('"macos"', '["macos"]'):
            self.config.write_text(
                '[tools]\nnode = { version="1", os=' + macos + " }\n"
            )
            self.install()
            self.assertFalse(self.installs.exists())
            self.invoke("install", "--archive", "release", "node", status=1)
        for fields in (
            'version="1", path="."',
            'version="1", prefix="1"',
            'version="1", os=42',
        ):
            self.config.write_text("[tools]\nnode = { " + fields + " }\n")
            self.install(1)
        for prefix in (
            'include=["other.toml"]\n',
            '[tool_alias.node]\nbackend="github:acme/example"\n',
            '[wrappers]\nnode="wrapper"\n',
            '[settings]\nlocked="yes"\n',
            '[settings]\ndisable_tools="node"\n',
        ):
            self.config.write_text(prefix + original)
            self.install(1)
            self.assertFalse(self.installs.exists())

    def test_same_version_different_archive_is_not_reused(self):
        self.release(tar([(NODE, PROGRAM)]))
        self.install()
        self.release(tar([(NODE, PROGRAM + b"# changed\n")]))
        self.assertIn("checksum", self.install(1).stderr)
        self.invoke("exec", "--", "node", "bad", status=1)
        self.assertEqual((self.version / "bin/node").read_bytes(), PROGRAM)

    def test_backend_slug_collision_does_not_reuse_another_repository(self):
        for owner, status in (("AcmeTeam", 0), ("acme-team", 1)):
            self.release(
                PROGRAM,
                tool=f"github:{owner}/example",
                url=f"https://github.com/{owner}/example/releases/download/v1.2.3/example",
            )
            self.install(status)
        self.invoke("which", "example", status=1)
        self.config.write_text("")
        inventory = self.invoke("ls", "--installed", "--json").stdout
        self.assertIn("github:AcmeTeam/example", inventory)
        self.assertNotIn("github:acme-team/example", inventory)

    def test_rejects_non_regular_zip_entry(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as archive:
            info = zipfile.ZipInfo("example")
            info.external_attr = (stat.S_IFIFO | 0o755) << 16
            archive.writestr(info, PROGRAM)
        self.release(
            buf.getvalue(),
            tool=SINGLE,
            url="https://github.com/acme/example/releases/download/v1.2.3/linux.zip",
        )
        self.install(1)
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
