"""Vfox hooks run only from an approved link or exact Git checkout."""

import hashlib
import io
import json
import shutil
import tarfile
import tomllib
import unittest
import zipfile

from integration import test_plugins as fixture

METADATA = """\
PLUGIN = {
  name = "moonbeam", version = "1.2.3", homepage = "https://example.invalid",
  license = "MIT", description = "Offline fixture"
}
"""
AVAILABLE = """\
function PLUGIN:Available(ctx)
  return {{version = "v2.0.0"}, {version = "1.1.0-rc.1"},
          {version = "1.5.0"}, {version = "1.0.0"}}
end
"""


class Vfox(unittest.TestCase):
    def setUp(self):
        self.case = fixture.Plugins()
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()
        self.source = self.case.source = self.case.project / "vfox-moonbeam"
        self.link = self.case.store / "moonbeam"
        self.hooks = self.source / "hooks"
        self.hooks.mkdir(parents=True)
        self.metadata = self.source / "metadata.lua"
        self.metadata.write_text(METADATA)
        self.available = self.hooks / "available.lua"
        self.available.write_text(AVAILABLE)

    def test_local_hooks_match_mise_including_order_and_leading_v(self):
        c = self.case
        for binary in (fixture.BINARY, fixture.UPSTREAM):
            c.call("plugins", "link", str(self.source), binary=binary)
        for args in [
            ("plugins", "ls"),
            ("plugins", "ls", "--urls"),
            ("ls-remote", "moonbeam"),
            ("ls-remote", "moonbeam", "--json", "--prerelease"),
            ("ls-remote", "moonbeam@1", "--json"),
            ("latest", "moonbeam"),
            ("latest", "moonbeam@1"),
        ]:
            with self.subTest(args=args):
                self.assertEqual(
                    c.active(*args).stdout,
                    c.active(*args, binary=fixture.UPSTREAM).stdout,
                )
        c.call("p", "rm", "moonbeam")
        self.assertEqual(c.call("plugins").stdout, "")
        self.assertEqual(self.available.read_text(), AVAILABLE)

    def test_link_list_preview_and_offline_never_evaluate_lua(self):
        c = self.case
        self.metadata.write_text('error("private fixture value")')
        c.call("p", "ln", str(self.source))
        self.assertEqual(c.call("plugins").stdout, "moonbeam\n")
        self.assertEqual(c.call("ls-remote", "moonbeam", "-J").stdout, "[]\n")
        c.active("install", "--dry-run", "moonbeam@1.0.0")
        result = c.active("latest", "moonbeam", code=1)
        self.assertNotIn("private fixture", result.stdout + result.stderr)
        self.assertIn("metadata", result.stderr)

    def test_vfox_has_no_environment_or_host_api_and_a_finite_budget(self):
        c = self.case
        c.call("p", "ln", str(self.source))
        self.available.write_text(
            'assert(os.getenv("PRIVATE_FIXTURE_VALUE") == nil)\n'
            "assert(io == nil and os.execute == nil and require == nil)\n"
            'assert(RUNTIME.osType == "linux" and RUNTIME.archType == "amd64")\n'
            + AVAILABLE
        )
        self.assertEqual(
            c.active("latest", "moonbeam", PRIVATE_FIXTURE_VALUE="private").stdout,
            "v2.0.0\n",
        )
        for body in [
            f'io.open("{c.marker}", "w")',
            'require("http")',
            "while true do end",
            'return {{version = "../invalid"}}',
            'return {[2] = {version = "1.2.3"}}',
            "return {{version = false}}",
            'error("private fixture value")',
        ]:
            with self.subTest(body=body):
                self.available.write_text(
                    "function PLUGIN:Available()\n" + body + "\nend\n"
                )
                result = c.active("ls-remote", "moonbeam", "--json", code=1)
                self.assertNotIn("private fixture", result.stdout + result.stderr)
                self.assertEqual(result.stdout, "")

    def test_approval_file_validation_and_disabled_names_are_rechecked(self):
        c = self.case
        c.call("p", "ln", str(self.source))
        for settings in [
            {"MISEBLOOD_TRUSTED_CONFIG_PATHS": ""},
            {"MISE_DISABLE_TOOLS": "vfox:moonbeam"},
            {"MISE_VFOX_PLUGIN_PATH": str(c.root)},
            {"MISE_MINIMUM_RELEASE_AGE": "2d"},
        ]:
            c.active("latest", "moonbeam", code=1, **settings)
        self.available.chmod(0o666)
        c.active("latest", "moonbeam", code=1)
        self.available.chmod(0o644)
        self.available.rename(self.hooks / "other.lua")
        self.available.symlink_to("other.lua")
        c.active("latest", "moonbeam", code=1)
        self.available.unlink()
        self.available.write_text(AVAILABLE)
        self.metadata.chmod(0o666)
        c.active("latest", "moonbeam", code=1)

    def test_git_updates_and_plugin_kind_changes_require_review(self):
        c = self.case
        c.git("init", "--quiet", "-b", "main")
        c.git_revision("first")
        origin = self.source.as_uri()
        c.call("plugins", "install", "asdf:moonbeam", origin, code=1)
        self.assertFalse(self.link.is_symlink())
        c.config.write_text(
            f'[tools]\nmoonbeam = "1.0.0"\n[plugins]\n"vfox:moonbeam" = "{origin}"\n'
        )
        c.call("plugins", "install", "--all")
        c.active("latest", "moonbeam", code=1)
        approval = {
            "MISEBLOOD_TRUSTED_CONFIG_PATHS": f"{c.project}:{self.link.resolve()}"
        }
        self.assertEqual(c.active("latest", "moonbeam", **approval).stdout, "v2.0.0\n")
        self.available.write_text(AVAILABLE.replace("v2.0.0", "3.0.0"))
        c.git_revision("second")
        c.call("p", "update")
        c.active("latest", "moonbeam", code=1, **approval)
        current = self.link.resolve()
        approval = {"MISEBLOOD_TRUSTED_CONFIG_PATHS": f"{c.project}:{current}"}
        self.assertEqual(c.active("latest", "moonbeam", **approval).stdout, "3.0.0\n")
        self.metadata.unlink()
        c.inert_plugin()
        c.git_revision("third")
        c.call("p", "update", code=1)
        self.assertEqual(self.link.resolve(), current)

    def test_type_switch_requires_a_fresh_link_and_rejects_mixed_plugins(self):
        c = self.case
        c.call("p", "ln", str(self.source))
        c.inert_plugin()
        c.call("p", "ln", "--force", str(self.source), code=1)
        c.active("latest", "moonbeam", code=1)
        self.metadata.unlink()
        c.active("latest", "moonbeam", code=1)
        c.call("p", "ln", "--force", str(self.source))
        self.assertEqual(c.active("latest", "moonbeam").stdout, "1.0.0\n")

    def test_legacy_receipts_describe_only_asdf(self):
        c = self.case
        self.metadata.unlink()
        c.inert_plugin()
        c.call("p", "ln", str(self.source))
        record = self.link.readlink().parent / "record.json"
        saved = json.loads(record.read_text())
        self.assertEqual(saved.pop("kind"), "asdf")
        record.write_text(json.dumps(saved))
        self.assertEqual(c.active("latest", "moonbeam").stdout, "1.0.0\n")
        shutil.rmtree(self.source / "bin")
        self.metadata.write_text(METADATA)
        c.active("latest", "moonbeam", code=1)

    def installer(self, suffix="", name="moonbeam"):
        c = self.case
        program = b'#!/bin/sh\necho "moonbeam $1"\n'
        self.asset = self.source / f"release{suffix}"
        if suffix == ".tar.gz":
            with tarfile.open(self.asset, "w:gz") as archive:
                member = tarfile.TarInfo(f"moonbeam-release/bin/{name}")
                member.size = len(program)
                member.mode = 0o755
                archive.addfile(member, io.BytesIO(program))
        elif suffix == ".zip":
            with zipfile.ZipFile(self.asset, "w") as archive:
                archive.writestr(f"bin/{name}", program)
        else:
            self.asset.write_bytes(program)
        self.digest = hashlib.sha256(self.asset.read_bytes()).hexdigest()
        self.download = self.hooks / "pre_install.lua"
        self.specification = f"""\
function PLUGIN:PreInstall(ctx)
    return {{ version = ctx.version, url = "{self.asset.as_uri()}",
             sha256 = "{self.digest}" }}
end
"""
        self.download.write_text(self.specification)
        self.env_keys = self.hooks / "env_keys.lua"
        self.env_keys.write_text(
            "function PLUGIN:EnvKeys(ctx)\n"
            '  return {{key = "PATH", '
            'value = ctx.sdkInfo[PLUGIN.name].path .. "/bin"}}\n'
            "end\n"
        )
        self.folder = c.data / "installs" / "moonbeam"
        self.slot = self.folder / "1.5.0"
        c.config.write_text('[tools]\nmoonbeam = "1.5.0"\n')
        c.call("plugins", "link", str(self.source))

    def test_checked_archive_is_reusable_without_lua_and_recoverable(self):
        c = self.case
        self.installer(".tar.gz")
        c.active("install", "--dry-run")
        c.call("install", code=1)
        c.active("install", code=1, MISE_DISABLE_TOOLS="vfox:moonbeam")
        c.active("install", code=1, MISEBLOOD_TRUSTED_CONFIG_PATHS="")
        self.assertFalse(self.folder.exists())
        c.active("install")
        meta = tomllib.loads((self.slot / ".miseblood.toml").read_text())
        self.assertEqual(
            meta,
            {
                "short": "moonbeam",
                "full": "vfox:moonbeam",
                "version": "1.5.0",
                "sha256": self.digest,
            },
        )
        self.metadata.write_text("error('unavailable')")
        self.assertEqual(c.call("exec", "--", "moonbeam", "ok").stdout, "moonbeam ok\n")
        self.assertEqual(
            c.call("which", "moonbeam").stdout.strip(), str(self.slot / "bin/moonbeam")
        )
        self.assertEqual(c.call("latest", "-i", "moonbeam").stdout, "1.5.0\n")
        c.active("install")
        c.call("plugins", "uninstall", "moonbeam")
        c.call("use", "--pin", "moonbeam@1")
        c.call(
            "uninstall", "moonbeam@1.5.0", code=1, MISE_DISABLE_TOOLS="vfox:moonbeam"
        )
        c.call("uninstall", "--dry-run", "moonbeam@1.5.0")
        self.assertTrue(self.slot.is_dir())
        c.call("uninstall", "moonbeam@1.5.0")
        self.assertFalse(self.slot.exists())
        recovery = c.data / ".miseblood-removed/moonbeam/1.5.0/bin/moonbeam"
        self.assertTrue(recovery.is_file())

    def test_zip_prefix_selection_and_multiple_versions(self):
        c = self.case
        self.installer(".zip")
        c.active("install", "moonbeam@1")
        self.assertTrue(self.slot.is_dir())
        c.active("install", "moonbeam@1.1.0-rc.1")
        c.active("install", "moonbeam@2.0.0")
        self.assertEqual(c.call("latest", "-i", "moonbeam").stdout, "2.0.0\n")
        self.assertEqual(c.call("exec", "--", "moonbeam", "1").stdout, "moonbeam 1\n")
        c.call("uninstall", "moonbeam@1.1.0-rc.1")
        self.assertTrue(self.slot.is_dir())
        self.assertTrue((self.folder / "2.0.0").is_dir())

    def test_no_unsigned_invalid_or_changed_downloads(self):
        c = self.case
        self.installer()
        url = self.asset.as_uri()
        for before, after in [
            (self.digest, "0" * 64),
            (self.digest, "not-a-digest"),
            ("sha256", "md5"),
            ("ctx.version", '"9.9.9"'),
            ("url =", 'headers = { test = "private" }, url ='),
            ("url =", "attestation = {}, url ="),
            (url, self.metadata.as_uri().replace("metadata.lua", "../release")),
            (url, "http://example.invalid/asset"),
            (url, "https://github.com/org/demo/releases/download/v3.0.0/file.zip"),
            (url, "https://github.com/org/demo/releases/download/1.5.0/file?private"),
        ]:
            with self.subTest(after=after):
                self.download.write_text(self.specification.replace(before, after))
                result = c.active("install", code=1)
                self.assertNotIn("private", result.stdout + result.stderr)
                self.assertFalse(self.folder.exists())
        self.download.write_text(self.specification)
        original = self.asset.with_name("original")
        self.asset.rename(original)
        self.asset.symlink_to(original)
        c.active("install", code=1)
        self.asset.unlink()
        self.asset.write_text("changed")
        self.assertIn("SHA-256", c.active("install", code=1).stderr)
        self.assertFalse(self.folder.exists())

    def test_no_unimplemented_setup_actions_or_redirected_paths(self):
        c = self.case
        self.installer()
        for extra in [
            "PLUGIN.downloads = false",
            "PLUGIN.systemDependencies = {{name = 'extra'}}",
            "function PLUGIN:PostInstall() end",
            "function PLUGIN:PreUse() end",
        ]:
            with self.subTest(extra=extra):
                self.metadata.write_text(METADATA + "\n" + extra + "\n")
                c.active("install", code=1)
        self.metadata.write_text(METADATA)
        post = self.hooks / "post_install.lua"
        post.write_text("function PLUGIN:PostInstall() end")
        c.active("install", code=1)
        post.unlink()
        self.env_keys.write_text(
            'function PLUGIN:EnvKeys() return {{key = "PATH", value = "/bin"}} end'
        )
        c.active("install", code=1)
        self.assertFalse(self.folder.exists())
        self.env_keys.unlink()
        c.active("install")
        self.assertEqual(c.call("exec", "--", "moonbeam", "2").stdout, "moonbeam 2\n")

    def test_missing_program_and_invalid_receipt(self):
        c = self.case
        self.installer(".zip", name="other")
        c.active("install", code=1)
        self.assertFalse(self.folder.exists())
        self.asset.write_bytes(b"not an executable")
        self.download.write_text(
            self.specification.replace(
                self.digest, hashlib.sha256(self.asset.read_bytes()).hexdigest()
            )
        )
        c.active("install", code=1)
        self.assertFalse(self.folder.exists())
        self.asset = self.source / "moonbeam"
        self.asset.write_bytes(b"#!/bin/sh\nexit 0\n")
        self.download.write_text(
            self.specification.replace("release.zip", "moonbeam").replace(
                self.digest, hashlib.sha256(self.asset.read_bytes()).hexdigest()
            )
        )
        c.active("install")
        receipt = self.slot / ".miseblood.toml"
        receipt.write_text(receipt.read_text().replace("vfox:", "asdf:"))
        c.call("exec", "--", "moonbeam", code=1)
        c.call("use", "--pin", "moonbeam@1", code=1)
        c.call("uninstall", "moonbeam@1.5.0", code=1)
        self.assertTrue(self.slot.exists())

    def freeze(self):
        self.installer(".tar.gz")
        c = self.case
        self.url = (
            "https://github.com/demo/moonbeam/releases/download/v1.5.0/demo.tar.gz"
        )
        self.specification = self.specification.replace(self.asset.as_uri(), self.url)
        self.download.write_text(self.specification)
        self.lock = c.project / "mise.lock"
        self.lock.write_text(f"""\
lockfile_version = 5
[[tools.moonbeam]]
version = "1.5.0"
backend = "vfox:moonbeam"
specifiers = ["1.5.0"]
[tools.moonbeam."platforms.linux-x64"]
checksum = "sha256:{self.digest}"
url = "{self.url}"
""")
        self.args = ["install", "--locked", "--archive", str(self.asset), "moonbeam"]

    def test_offline_archive_uses_exact_project_lock(self):
        c = self.case
        self.freeze()
        self.available.write_text("error('no version lookup')")
        c.call("install", "--locked", "moonbeam", code=1)
        c.call(*self.args, code=1, MISEBLOOD_TRUSTED_CONFIG_PATHS="")
        self.assertFalse(self.folder.exists())
        before = self.lock.read_bytes()
        c.call(*self.args)
        self.assertEqual(
            c.call("exec", "--", "moonbeam", "pinned").stdout, "moonbeam pinned\n"
        )
        self.assertEqual(self.lock.read_bytes(), before)
        self.download.write_text("error('already installed')")
        c.call("install", "--locked")
        self.lock.write_text(self.lock.read_text().replace(self.digest, "a" * 64))
        c.call("exec", "--", "moonbeam", code=1)

    def test_locked_checksum_can_supply_a_missing_provider_digest(self):
        self.freeze()
        self.download.write_text(
            self.specification.replace(f'sha256 = "{self.digest}"', "")
        )
        self.case.call(*self.args)
        self.assertEqual(
            self.case.call("exec", "--", "moonbeam", "pinned").stdout,
            "moonbeam pinned\n",
        )

    def test_lock_provider_and_archive_must_agree(self):
        c = self.case
        self.freeze()
        original = self.lock.read_text()
        for old, new in [
            ("vfox:moonbeam", "asdf:moonbeam"),
            ("vfox:moonbeam", "vfox:other"),
            ("demo.tar.gz", "other.tar.gz"),
            ("sha256:", "md5:"),
            (self.digest, "f" * 64),
            (self.url, self.asset.as_uri()),
        ]:
            with self.subTest(new=new):
                self.lock.write_text(original.replace(old, new))
                c.call(*self.args, code=1)
                self.assertFalse(self.folder.exists())
        self.lock.write_text(original)
        for old, new in [
            (self.digest, "f" * 64),
            ("demo.tar.gz", "other.tar.gz"),
            ("url =", 'headers = {test = "private"}, url ='),
        ]:
            self.download.write_text(self.specification.replace(old, new))
            c.call(*self.args, code=1)
        self.download.write_text(self.specification)
        self.asset.write_text("different")
        self.assertIn("SHA-256", c.call(*self.args, code=1).stderr)
        self.assertFalse(self.folder.exists())
