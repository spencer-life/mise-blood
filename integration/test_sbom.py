"""Compare CycloneDX reports for disposable offline tool configurations."""

import json
import shutil
import unittest
import uuid
from datetime import datetime
from pathlib import Path

from integration import test_tools


class SbomCompatibility(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_tools.ToolCompatibility.setUpClass()

    def setUp(self):
        self.c = test_tools.ToolCompatibility()
        self.c.setUp()
        self.addCleanup(self.c.doCleanups)
        self.project = self.c.project
        self.config = self.c.config
        self.lock = self.project / "mise.lock"
        (self.project / ".git").mkdir()

    def snapshot(self):
        return {p: p.lstat().st_mtime_ns for p in self.project.rglob("*")}

    def document(self, binary, *flags, code=0):
        original = self.snapshot()
        result = self.c.invoke(binary, "sbom", *flags)
        self.assertEqual(result.returncode, code, (flags, result.stderr))
        self.assertEqual(self.snapshot(), original)
        data = json.loads(result.stdout)
        self.assertEqual(data["bomFormat"], "CycloneDX")
        self.assertEqual(data["specVersion"], "1.6")
        self.assertEqual(uuid.UUID(data.pop("serialNumber")).version, 4)
        time = data["metadata"].pop("timestamp")
        self.assertTrue(time.endswith("Z"))
        datetime.fromisoformat(time)
        (generator,) = data["metadata"].pop("tools")["components"]
        self.assertEqual(
            generator["name"], "miseblood" if binary == self.c.blood else "mise"
        )
        self.assertTrue(generator["version"])
        ids = [c["bom-ref"] for c in data["components"]]
        self.assertEqual(len(set(ids)), len(ids))
        self.assertEqual(data["dependencies"], [{"ref": "project", "dependsOn": ids}])
        return data

    def compare(self, *flags, code=0):
        reference = self.document(self.c.rust, *flags, code=code)
        actual = self.document(self.c.blood, *flags, code=code)
        self.assertEqual(actual, reference)
        return actual["components"]

    def test_empty_and_repository_inventory(self):
        self.config.write_text("[tasks]\nhello = 'touch ran'\n")
        self.assertEqual(self.compare(), [])
        for name in ("mise.toml", "mise.lock"):
            shutil.copyfile(test_tools.ROOT / name, self.project / name)
        rows = self.compare("--no-global")
        self.assertTrue(
            any(
                row.get("purl", "").startswith("pkg:github/python/cpython@v")
                for row in rows
            )
        )
        self.assertTrue(any(len(row.get("externalReferences", [])) > 2 for row in rows))
        self.assertEqual(
            rows, self.document(self.c.blood, "--json", "--no-global")["components"]
        )

    def test_forge_registry_core_and_unknown_identities(self):
        names = {
            "go": "1.25.1",
            "node": "v22.2.0",
            "python": "3.15.3",
            "deno": "2.5.9",
            "rust": "stable",
            "bun": "1.5.0",
            "erlang": "OTP-27.1",
            "npm:@scope/Foo": "1.0.0",
            "go:example.org/team/module/cmd/tool": "1.2.3",
            "pipx:Black": "1.2.3",
            "pypi:My_Pkg": "1.2.3",
            "gem:Tool": "1.0.0",
            "dotnet:App.Tool": "1.0.0",
            "cargo:bat": "1.2.3",
            "github:cli/cli": "2.108.0",
            "gitlab:org/app": "1.2.3",
            "aqua:nextest-rs/nextest/cargo-nextest": "1.2.3",
            "packslip:github.com/jdx/hk": "2.19.0",
        }
        self.config.write_text(
            "[tools]\n" + "".join(f'"{k}"="{v}"\n' for k, v in names.items())
        )
        self.assertEqual(len(self.compare()), len(names))

    def test_missing_requests_still_report_resolved_tools(self):
        self.config.write_text(
            '[tools]\nnode=["22","22","23"]\npython={version="3.12",os=["windows"]}\n'
            'rust="nightly"\nunknown-application-xyz="1.2.3"\n'
        )
        rows = self.compare(code=1)
        self.assertEqual([r.get("version") for r in rows], ["22", "23", None, None])
        self.config.write_text('[tool_config]\nlocked=true\n[tools]\nnode="22.1.0"\n')
        self.assertNotIn("version", self.compare(code=1)[0])

    def test_global_and_installed_tools_follow_inventory_scope(self):
        global_dir = Path(self.c.env["MISE_CONFIG_DIR"])
        (global_dir / "config.toml").write_text('[tools]\npython="3.13.8"\n')
        self.c.env["MISE_TRUSTED_CONFIG_PATHS"] += ":" + str(global_dir)
        self.config.write_text('[tools]\nnode="24"\n')
        local = self.compare("--no-global")
        self.assertEqual([entry["name"] for entry in local], ["node"])
        self.assertEqual(local[0]["version"], "24.15.1")
        self.assertEqual({item["name"] for item in self.compare()}, {"python", "node"})
        self.c.env["MISEBLOOD_TOOL_NODE"] = "26.15.0"
        full = self.document(self.c.blood)["components"]
        active = next(row for row in full if row["name"] == "node")
        self.assertEqual(active["version"], "26.15.0")
        self.assertIn("MISEBLOOD_TOOL_NODE", [p["value"] for p in active["properties"]])
        self.assertEqual(
            self.document(self.c.blood, "--no-global")["components"], local
        )

    def test_multiple_sources_merge_and_ids_stay_unique(self):
        self.config.write_text(
            'monorepo_root=true\n[monorepo]\nconfig_roots=["packages/*"]\n[tools]\npython="3.15.3"\n'
        )
        for name, version in (("a", "1.2.3"), ("b", "1.2.3"), ("c", "1.3.0")):
            directory = self.project / "packages" / name
            directory.mkdir(parents=True)
            (directory / "mise.toml").write_text(
                f'[tools]\n"github:cli/cli"="{version}"\n'
            )
        rows = self.compare("--monorepo", "--no-global")
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[2]["bom-ref"], "pkg:github/cli/cli#2")
        self.assertIn(
            "packages/b/mise.toml", [p["value"] for p in rows[1]["properties"]]
        )
        self.c.env["MISE_MONOREPO"] = "1"
        self.compare("--no-global")

    def test_artifact_provenance_checksums_and_url_privacy(self):
        self.config.write_text('[tools]\n"github:cli/cli"="2.108.0"\n')
        self.lock.write_text(
            'lockfile_version=5\n[[tools."github:cli/cli"]]\nversion="2.108.0"\n'
            'specifiers=["2.108.0"]\nbackend="github:cli/cli"\nunsupported_platforms=["windows-x64"]\n'
            '[tools."github:cli/cli"."platforms.linux-x64"]\n'
            'url="https://github.com/cli/cli/releases/download/v2.108.0/app.tar.gz"\n'
            f'checksum="sha256:{"A" * 64}"\n'
            'provenance={slsa={url="https://example.org/app.intoto.jsonl"}}\n'
            'additional_artifacts=[{url="https://example.org/extra.zip",'
            f'checksum="sha512:{"b" * 128}"}}]\n'
            '[tools."github:cli/cli"."platforms.macos-arm64"]\n'
            f'checksum="sha256:{"c" * 64}"\n'
        )
        (row,) = self.compare()
        self.assertEqual(row["purl"], "pkg:github/cli/cli@v2.108.0")
        self.assertIn("attestation", [ref["type"] for ref in row["externalReferences"]])
        self.lock.write_text(
            self.lock.read_text()
            .replace("https://example.org/", "https://user:private@example.org/")
            .replace("extra.zip", "extra.zip?token=private&id=2")
        )
        report = self.document(self.c.blood)
        self.assertNotIn("private", json.dumps(report))
        self.assertIn("extra.zip?id=2", json.dumps(report))
        self.config.write_text(
            '[tools]\n"npm:tool"={version="1.2.3",registry="https://user:private@example.org/npm?token=private&arch=x64"}\n'
            '[env]\nVALUE="private"\n[tasks]\nsbom="touch ran"\n'
        )
        report = self.document(self.c.blood)
        self.assertNotIn("private", json.dumps(report))
        self.assertIn("https://example.org/npm?arch=x64", json.dumps(report))

    def test_refuse_untrusted_sources_and_unsafe_root_patterns(self):
        self.config.write_text('[tools]\nnode="22"\n')
        self.c.assert_refused("sbom", "--monorepo")
        self.c.assert_refused("sbom", "--unknown")
        (self.project / "link").symlink_to(self.project.parent)
        for pattern in ("../elsewhere", "link", "/tmp"):
            self.config.write_text(
                f'monorepo_root=true\n[monorepo]\nconfig_roots=["{pattern}"]\n'
            )
            self.c.assert_refused("sbom", "--monorepo")
        self.config.write_text('[tools]\nnode="22"\n')
        self.lock.symlink_to(self.config)
        self.c.assert_refused("sbom")
        self.lock.unlink()
        self.c.env["MISE_TRUSTED_CONFIG_PATHS"] = ""
        self.c.assert_refused("sbom")
