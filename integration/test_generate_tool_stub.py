"""Compare executable tool metadata without downloading or installing software."""

import hashlib
import os
import tomllib
from pathlib import Path

from integration.test_generate import GenerationFixture


class GenerateToolStub(GenerationFixture):
    def test_local_stub_selects_an_installed_tool_and_preserves_arguments(self):
        path = self.project / "bin/local-node"
        args = (
            "tool-stub",
            "bin/local-node",
            "--tool",
            "node",
            "--version=24",
            "--bin",
            "node",
        )
        self.generate(*args, "--dry-run")
        self.assertFalse(path.parent.exists())
        self.generate(*args)
        self.assertTrue(os.access(path, os.X_OK))
        self.assertTrue(
            path.read_text().startswith("#!/usr/bin/env -S miseblood tool-stub\n")
        )
        self.assertEqual(
            tomllib.loads(path.read_text()),
            {"tool": "node", "version": "24", "bin": "node"},
        )
        # Validate the generated metadata against an independent interpreter.
        program = Path(self.env["MISE_DATA_DIR"]) / "installs/node/24.3.0/bin/node"
        program.parent.mkdir(parents=True)
        program.write_text("#!/bin/sh\nprintf '%s\\n' '24.3.0' \"$@\"\n")
        program.chmod(0o700)
        result = self.invoke(
            [self.reference, "tool-stub", path, "--demo", "two words"], self.env
        )
        self.assertEqual(result.stdout.splitlines(), ["24.3.0", "--demo", "two words"])
        self.assertFalse((self.project / "ran").exists())

    def test_bootstrap_pins_the_cli_and_keeps_stub_metadata_as_comments(self):
        path = self.project / "deep/bin/demo"
        self.generate(
            "tool-stub",
            "deep/bin/demo",
            "--tool=node",
            "--version",
            "24",
            "--platform-bin=linux-x64:bin/node",
            "--bootstrap",
        )
        self.invoke(["/bin/sh", "-n", path], self.env)
        body = path.read_text()
        digest = hashlib.sha256(self.blood.read_bytes()).hexdigest()
        self.assertIn(f"expected='{digest}'", body)
        self.assertIn('exec "$target" tool-stub "$0" "$@"', body)
        block = body.split("# MISE_TOOL_STUB:\n")[1].split("# :MISE_TOOL_STUB")[0]
        doc = tomllib.loads("\n".join(s.removeprefix("# ") for s in block.splitlines()))
        self.assertEqual(doc["platforms"]["linux-x64"]["bin"], "bin/node")
        self.assertEqual(doc["tool"], "node")
        self.assertEqual(doc["version"], "24")

    def test_url_drafts_match_upstream_toml_without_a_download(self):
        for name, args in (
            ("demo", ["--url=https://example.invalid/demo.tgz", "--bin", "bin/demo"]),
            (
                "backup",
                [
                    "--version",
                    "1.2.3",
                    "--platform-url",
                    "linux-x64:https://example.invalid/backup-linux.tgz",
                    "--platform-bin",
                    "linux-x64:bin/backup",
                    "--platform-url=darwin-arm64:https://example.invalid/mac.tgz",
                ],
            ),
        ):
            with self.subTest(name=name):
                args.append("--skip-download")
                old, new = f"old/{name}", f"new/{name}"
                self.invoke(
                    [self.reference, "generate", "tool-stub", old, *args], self.env
                )
                self.generate("tool-stub", new, *args)
                self.assertEqual(
                    tomllib.loads((self.project / old).read_text()),
                    tomllib.loads((self.project / new).read_text()),
                )
                self.assertFalse((self.project / f"{new}.cmd").exists())

    def test_unsafe_or_unavailable_options_leave_no_stub(self):
        for args in (
            ["--tool", "node", "--bin=../node"],
            ["--tool", "node", "--version=system"],
            ["--tool", "node", "--platform-bin", "linux-x64:/usr/bin/sh"],
            ["--tool", "node", "--bootstrap-version", "1"],
            ["--tool", "node", "--bootstrap", "--bootstrap-version=1"],
            ["--url", "https://host.example/demo.tgz"],
            ["--url", "https://user@host.example/demo.tgz", "--skip-download"],
            ["--url", "https://host.example/demo.tgz?private", "--skip-download"],
            [
                "--url",
                "https://host.example/demo.tgz",
                "--skip-download",
                "--bootstrap",
            ],
            ["--tool", "demo\nbad"],
        ):
            with self.subTest(args=args):
                self.generate("tool-stub", "bin/demo", *args, ok=False)
        self.assertFalse((self.project / "bin").exists())

    def test_existing_files_and_untrusted_projects_are_protected(self):
        path = self.project / "demo"
        path.write_text("custom file\n")
        self.generate("tool-stub", "demo", "--tool", "node", ok=False)
        self.assertEqual(path.read_text(), "custom file\n")
        self.generate(
            "tool-stub",
            "bin/other",
            "--tool",
            "node",
            MISE_TRUSTED_CONFIG_PATHS="",
            ok=False,
        )
        self.assertFalse((self.project / "bin").exists())
