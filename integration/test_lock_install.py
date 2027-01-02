"""Install trusted local copies using upstream release metadata."""

import unittest
from pathlib import Path

from integration import test_install


class PinnedProgram(unittest.TestCase):
    def setUp(self):
        self.c = test_install.Install()
        self.c.setUp()
        self.addCleanup(self.c.doCleanups)

    def test_registry_program_names_and_verified_download_metadata(self):
        for tool, backend, program in (
            ("golangci-lint", "aqua:golangci/golangci-lint", "golangci-lint"),
            ("aqua:casey/just", "aqua:casey/just", "just"),
            ("aqua:cli/cli", "aqua:cli/cli", "gh"),
            ("gh", "aqua:cli/cli", "gh"),
            ("ripgrep", "aqua:BurntSushi/ripgrep", "rg"),
            ("github:example/app", "github:example/app", "app"),
        ):
            with self.subTest(tool=tool):
                repo = backend.split(":")[1]
                data = test_install.tar(
                    [(f"{program}/bin/{program}", test_install.PROGRAM)]
                )
                self.c.release(
                    data,
                    tool=tool,
                    backend=backend,
                    url=f"https://github.com/{repo}/releases/download/v1.2.3/{program}.tar.gz",
                    extra=(
                        f'url_api = "https://api.github.com/repos/{repo}/releases/assets/98765"\n'
                        'checksum_source = "mise-versions"\n'
                        'provenance = "github-attestations"\n'
                        f"size = {len(data)}\n"
                    ),
                )
                self.c.config.write_text(f'[tools]\n"{tool}"="latest"\n')
                self.c.lock.write_text(
                    self.c.lock.read_text().replace('["1"]', '["latest"]')
                )
                self.c.invoke("lock", "--check", "--json")
                self.c.install()
                path = Path(self.c.invoke("which", program).stdout.strip())
                self.assertEqual(path.read_bytes(), test_install.PROGRAM)
                self.assertTrue(path.is_relative_to(self.c.installs))

    def test_go_source_metadata_does_not_replace_archive_verification(self):
        data = test_install.tar(
            [
                ("go/bin/go", test_install.PROGRAM),
                ("go/bin/gofmt", test_install.PROGRAM),
            ]
        )
        self.c.release(
            data,
            tool="go",
            backend="core:go",
            url="https://dl.google.com/go/go1.2.3.linux-amd64.tar.gz",
            extra=f'checksum_source = "mise-versions"\nsize = {len(data)}\n',
        )
        self.c.archive.write_bytes(b"x" * len(data))
        self.assertIn("SHA-256 checksum mismatch", self.c.install(1).stderr)
        self.c.archive.write_bytes(data)
        self.c.install()
        for name in ("go", "gofmt"):
            path = Path(self.c.invoke("which", name).stdout.strip())
            self.assertEqual(path.read_bytes(), test_install.PROGRAM)

    def test_reject_unknown_or_conflicting_verification_metadata(self):
        data = test_install.PROGRAM
        for extra in (
            'checksum_source = "unknown"',
            'url_api = "https://api.github.com/repos/other/repo/releases/assets/1"',
            'url_api = "https://api.github.com/repos/acme/example/releases/assets/1?bad"',
            f"size = {len(data) + 1}",
            f"size = {len(data) - 1}",
            "size = -1",
            "size = 268435457",
            'provenance_verified = "invalid"',
            'github_attestations = "unknown"',
            'provenance = "github-attestations"\ngithub_attestations = "unavailable"',
            'signer = "requires-identity"',
            'additional_artifacts = [{ url = "https://example.org/other" }]',
            'tree = "sha256:unverified"',
        ):
            with self.subTest(metadata=extra):
                self.c.release(
                    data,
                    tool=test_install.SINGLE,
                    url="https://github.com/acme/example/releases/download/v1.2.3/example",
                    extra=extra + "\n",
                )
                self.c.install(1)
                self.assertFalse((self.c.installs / "aqua-acme-example/1.2.3").exists())
