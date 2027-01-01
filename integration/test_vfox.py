"""Vfox hooks run only from an approved link or exact Git checkout."""

import json
import shutil
import unittest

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
