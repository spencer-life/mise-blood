"""Exercise discovery with only disposable config, tools and cache paths."""

import unittest

from bench.workloads import script
from integration import test_tools


class RegistryCompatibility(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_tools.ToolCompatibility.setUpClass()

    def setUp(self):
        self.case = test_tools.ToolCompatibility()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def test_bundled_registry_matches_every_public_field(self):
        for args in (
            ("registry",),
            ("registry", "--json"),
            ("registry", "--complete"),
            ("registry", "--hide-aliased", "-J"),
            ("registry", "-b", "core"),
            ("registry", "--backend=pipx", "--json"),
            ("registry", "node"),
            ("registry", "gh", "--json"),
            ("registry", "blaze", "--json"),
            ("registry", "jq", "-b", "asdf"),
            ("backends",),
            ("backends", "list"),
        ):
            with self.subTest(args=args):
                self.case.compare(*args)
        self.case.compare("registry", "unknown-tool-xyz", status=1)
        self.case.compare("registry", "--backend", "invalid", status=2)
        self.case.assert_refused("registry", "--json", "--security")

    def test_local_search_and_completions(self):
        for args in (
            (),
            ("--complete",),
            ("--complete-ids",),
            ("jq",),
            ("node",),
            ("rg", "--no-header"),
            ("py",),
            ("--match-type=contains", "git"),
            ("-m", "equal", "gh"),
            ("-m", "equal", "mise"),
            ("-m", "equal", "aqua:jqlang/jq"),
            ("--all", "-m", "equal", "node"),
        ):
            with self.subTest(args=args):
                self.case.compare("search", *args)
        self.case.compare("search", "-m", "equal", "not-in-this-catalog", status=1)

    def test_static_overrides_and_trusted_aliases(self):
        self.case.env.update(
            MISE_DISABLE_TOOLS="go,zig", MISE_BACKENDS_NODE="github:example/node"
        )
        self.case.config.write_text(
            '[tool_alias.hello]\nbackend = "github:example/hello"\n'
        )
        self.case.compare("registry", "node", "--json")
        self.case.compare("registry", "--backend", "core")
        self.case.compare("search", "-m", "equal", "node")
        self.case.compare("search", "-m", "equal", "hello")
        self.case.env["MISE_BACKENDS_NODE"] = "https://not-a-backend.invalid/tool"
        self.case.assert_refused("registry", "node")

    def test_latest_installed_and_cold_offline_results(self):
        self.case.config.write_text('[tools]\nnode = "24"\n')
        for args in (
            ("latest", "--installed", "node"),
            ("latest", "node@24", "-i"),
            ("latest", "-i", "node@prefix:24"),
            ("latest", "-i", "nodejs", "24"),
            ("latest", "-i", "node@23"),
            ("latest", "node@24"),
            ("ls-remote", "--json", "node"),
            ("ls-remote", "node@24"),
            ("list-remote", "node", "24"),
            ("list-all", "node"),
        ):
            with self.subTest(args=args):
                self.case.compare(*args)
        self.case.compare("latest", "--installed", "node@system", status=1)
        self.case.compare("latest", "-i", "node", "--before", "1d", status=2)
        self.case.compare("latest", "-i", "unknown-tool-xyz", status=1)

    def test_installed_aliases_and_release_markers(self):
        root = self.case.installs / "node"
        (root / "latest").symlink_to("./26.15.0")
        self.assertEqual(self.case.compare("latest", "-i", "node"), "26.15.0\n")
        self.assertEqual(self.case.compare("latest", "-i", "node@latest"), "26.18.1\n")
        (root / "26.18.1/.mise.published-at").write_text(
            "2026-02-12T00:00:00Z\nprerelease\n"
        )
        self.assertEqual(self.case.compare("latest", "-i", "node@26"), "26.15.0\n")
        self.case.env["MISE_PRERELEASES"] = "1"
        self.assertEqual(self.case.compare("latest", "-i", "node@26"), "26.18.1\n")

    def test_restricted_sources_never_run_a_path_override(self):
        marker = self.case.project / "unexpected-curl"
        script(self.case.project / "curl", "#!/bin/sh\n: > unexpected-curl\nexit 1\n")
        self.case.env["PATH"] = str(self.case.project)
        self.case.env.pop("MISE_OFFLINE")
        self.case.config.write_text("[settings]\noffline=true\n")
        self.assertEqual(self.case.compare("ls-remote", "--json", "node"), [])
        self.case.config.write_text("[settings]\nuse_versions_host=false\n")
        self.case.assert_refused("latest", "node")
        self.case.config.write_text("[settings]\nversions_host_exclude=['example/*']\n")
        self.case.assert_refused("ls-remote", "gh")
        self.case.config.write_text("")
        self.case.assert_refused("latest", "github:private/example")
        result = self.case.invoke(
            self.case.blood, "--offline", "ls-remote", "node", "-J"
        )
        self.assertEqual((result.returncode, result.stdout), (0, "[]\n"))
        self.assertFalse(marker.exists())
