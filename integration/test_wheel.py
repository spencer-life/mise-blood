"""Exercise locked Python console tools without indexes or build scripts."""

import hashlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

from bench.workloads import Fixture, paired_env

ROOT = Path(__file__).resolve().parents[1]
BINARY = Path(os.getenv("MISEBLOOD_BIN", ROOT / "build/miseblood")).resolve()
PYTHON = "3.13.1"
INFO = "foo_tool-1.2.3.dist-info"
WHEEL = "foo_tool-1.2.3-py3-none-any.whl"
URL = f"https://files.pythonhosted.org/packages/aa/bb/{'c' * 60}/{WHEEL}"
ENTRY = "[console_scripts]\nfoo-tool = foo_tool.cli:main\n"
META = "Name: foo-tool\nVersion: 1.2.3\nRequires-Python: >=3.11\n"
FORMAT = "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
PROGRAM = """import json, sys
from pathlib import Path
Path('started').touch()

def main():
    print(json.dumps([sys.flags.isolated, sys.flags.no_site, *sys.argv]))
    return 13
"""


def sha256(data):
    return f"sha256:{hashlib.sha256(data).hexdigest()}"


class WheelInstall(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix="miseblood Python's ")
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.f = Fixture(self.root, "empty")
        self.project = self.f.project
        self.store = self.root / "data/installs"
        self.app = self.store / "pipx-foo-tool"
        self.python = self.store / "python" / PYTHON / "bin/python3"
        self.python.parent.mkdir(parents=True)
        # Simulate a populated interpreter slot. The installer cannot run it.
        shutil.copy2(Path("/usr/bin/python3").resolve(), self.python)
        self.lock = self.project / "mise.lock"
        self.uv = self.project / ".mise/locks/demo/uv.lock"
        self.uv.parent.mkdir(parents=True)
        self.payload = self.project / WHEEL
        self.marker = self.project / "started"
        (self.project / "mise.toml").write_text(
            f'[tools]\n"pipx:foo-tool" = "1.2.3"\npython = "{PYTHON}"\n'
        )
        self.freeze()

    def freeze(self, edits=None, rewrite=None):
        files = {
            "foo_tool/__init__.py": "",
            "foo_tool/cli.py": PROGRAM,
            f"{INFO}/entry_points.txt": ENTRY,
            f"{INFO}/METADATA": META,
            f"{INFO}/WHEEL": FORMAT,
        }
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, value in (files | (edits or {})).items():
                archive.writestr(name, value)
        payload = data.getvalue()
        self.payload.write_bytes(payload)
        uv = f"""version = 1
revision = 5
requires-python = ">=3.11"

[options]
exclude-newer = "2026-12-31T00:07:49Z"

[[package]]
name = "mise-pypi-tool-environment"
version = "0.0.0"
source = {{ virtual = "." }}
dependencies = [{{ name = "foo-tool" }}]

[package.metadata]
requires-dist = [{{ name = "foo-tool", specifier = "==1.2.3" }}]

[[package]]
name = "foo-tool"
version = "1.2.3"
source = {{ registry = "https://pypi.org/simple/" }}
wheels = [
    {{ url = "{URL}", hash = "{sha256(payload)}", size = {len(payload)} }},
]
"""
        if rewrite:
            uv = rewrite(uv)
        self.uv.write_text(uv)
        self.lock.write_text(f"""lockfile_version = 3
[[tools.python]]
version = "{PYTHON}"
backend = "core:python"
specifiers = ["{PYTHON}"]

[[tools."pipx:foo-tool"]]
version = "1.2.3"
backend = "pipx:foo-tool"
specifiers = ["1.2.3"]
uv = {{ path = ".mise/locks/demo", digest = "{sha256(uv.encode())}" }}
""")

    def call(self, *args, status=0):
        result = subprocess.run(
            [BINARY, *args],
            cwd=self.project,
            env=paired_env(self.f.env),
            text=True,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=10,
        )
        self.assertEqual(result.returncode, status, (args, result.stderr))
        self.assertEqual(list(self.store.parent.glob(".miseblood-install*")), [])
        return result

    def install(self, status=0):
        result = self.call(
            "install", "--locked", "--archive", WHEEL, "pipx:foo-tool", status=status
        )
        self.assertFalse(self.marker.exists())
        if status:
            self.assertEqual(list(self.app.glob("*/bin/*")), [])
        return result

    def test_frozen_install_selection_receipt_and_isolated_execution(self):
        first = self.call("install", "--locked", "--dry-run", "--json")
        self.assertEqual(json.loads(first.stdout)["missing_count"], 1)
        self.assertFalse(self.app.exists())
        self.install()
        slot = next(self.app.glob("1.2.3~uv~*"))
        self.assertEqual(len(slot.name.split("~uv~")[1]), 16)
        self.assertIn(
            hashlib.sha256(self.payload.read_bytes()).hexdigest(),
            (slot / ".miseblood.toml").read_text(),
        )
        self.assertEqual(
            self.call("which", "foo-tool").stdout.strip(), str(slot / "bin/foo-tool")
        )
        self.call("install", "--locked", "--dry-run-code")
        # Never import the project's module, PYTHONPATH or sitecustomize.
        (self.project / "foo_tool.py").write_text("raise Exception('wrong package')\n")
        (self.project / "sitecustomize.py").write_text("raise SystemExit(71)\n")
        self.f.env["PYTHONPATH"] = str(self.project)
        args = ["space quote '", "$(touch shell-marker)", "--help"]
        result = self.call("exec", "--", "foo-tool", *args, status=13)
        self.assertEqual(json.loads(result.stdout), [1, 1, "foo-tool", *args])
        self.assertTrue(self.marker.exists())
        self.assertFalse((self.project / "shell-marker").exists())
        self.assertFalse(list(slot.rglob("__pycache__")))

    def test_inventory_refresh_and_receipt_binding(self):
        self.install()
        slot = next(self.app.glob("1.2.3~uv~*"))
        inventory = json.loads(self.call("--no-config", "ls", "--json").stdout)
        (row,) = inventory["pipx:foo-tool"]
        self.assertEqual(row["install_path"], str(slot))
        self.assertEqual(row["version"], "1.2.3")
        self.assertTrue(row["installed"])
        self.assertFalse(row["active"])
        old = self.uv.read_bytes()
        new = old.replace(b"2026-12-31T", b"2027-01-01T")
        self.uv.write_bytes(new)
        self.lock.write_text(self.lock.read_text().replace(sha256(old), sha256(new)))
        self.assertIn("already installed", self.install().stderr)
        self.assertEqual(self.call("current", "pipx:foo-tool").stdout, "1.2.3\n")
        receipt = slot / ".miseblood.toml"
        text = receipt.read_text()
        wheel = hashlib.sha256(self.payload.read_bytes()).hexdigest()
        for change in (
            text.replace(wheel, "1" * 64),
            text.partition("uv_digest")[0],
            text.replace(PYTHON, "3.13.7"),
        ):
            receipt.write_text(change)
            self.call("current", status=1)
            self.call("install", "--locked", "pipx:foo-tool", status=1)
        receipt.write_text(text)
        self.call("current")

    def test_missing_or_redirected_files_cannot_fall_back_to_path(self):
        self.install()
        slot = next(self.app.glob("1.2.3~uv~*"))
        other = self.root / "other"
        other.mkdir()
        trap = other / "foo-tool"
        trap.write_text("#!/bin/sh\ntouch outside\n")
        trap.chmod(0o755)
        self.f.env["PATH"] = f"{other}:/usr/bin:/bin"
        for target in (self.python, slot / "bin/foo-tool", slot / "run.py", slot):
            with self.subTest(target=target.name):
                saved = target.with_name("saved")
                target.rename(saved)
                self.call("exec", "--", "foo-tool", status=1)
                target.symlink_to(other if target == slot else trap)
                self.call("exec", "--", "foo-tool", status=1)
                self.call("install", "--locked", "pipx:foo-tool", status=1)
                self.assertFalse((self.project / "outside").exists())
                self.assertFalse(self.marker.exists())
                target.unlink()
                saved.rename(target)

    def test_interpreter_must_be_enabled_and_agree_with_child_lock(self):
        self.f.env["MISE_DISABLE_TOOLS"] = "python"
        self.install(1)
        del self.f.env["MISE_DISABLE_TOOLS"]
        self.install()
        self.f.env["MISE_DISABLE_TOOLS"] = "python"
        self.call("exec", "--", "foo-tool", status=1)
        del self.f.env["MISE_DISABLE_TOOLS"]
        config = self.project / "mise.toml"
        config.write_text(config.read_text().replace(PYTHON, "3.13"))
        field = f'specifiers = ["{PYTHON}"]'
        self.lock.write_text(
            self.lock.read_text().replace(field, 'specifiers = ["3.13"]')
        )
        child = self.project / "other"
        child.mkdir()
        (child / "mise.toml").write_text('[tools]\npython = "3.13"\n')
        (child / "mise.lock").write_text(
            'lockfile_version=3\n[[tools.python]]\nversion="3.13.2"\n'
            'backend="core:python"\nspecifiers=["3.13"]\n'
        )
        self.call("-C", "other", "install", "--locked", "pipx:foo-tool", status=1)
        self.call("-C", "other", "exec", "--", "foo-tool", status=1)
        self.assertFalse(self.marker.exists())

    def test_bad_lock_or_payload_stops_before_publication(self):
        self.uv.write_text(self.uv.read_text() + "\n# changed\n")
        self.assertIn("checksum mismatch", self.install(1).stderr)
        self.freeze()
        data = self.payload.read_bytes()
        self.payload.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
        self.assertIn("checksum mismatch", self.install(1).stderr)
        self.freeze()
        self.uv.rename(self.uv.with_suffix(".elsewhere"))
        self.uv.symlink_to(self.uv.with_suffix(".elsewhere"))
        self.install(1)

    def test_reject_a_different_source_distribution_or_graph(self):
        for old, new in (
            (URL, URL.replace("files.pythonhosted.org", "unrelated.invalid")),
            (URL, URL.replace("foo_tool-", "another-")),
            (URL, URL.replace("py3-none-any", "cp313-linux-x86_64")),
            ("https://pypi.org/simple/", "https://unrelated.invalid/"),
            ("==1.2.3", "==1.2.4"),
            ("revision = 5", "revision = 77"),
            (">=3.11", ">=3.14"),
            ("wheels =", 'dependencies = [{name = "other"}]\nwheels ='),
        ):
            with self.subTest(change=new):
                self.freeze(rewrite=lambda text, a=old, b=new: text.replace(a, b))
                self.install(1)

    def test_reject_traversal_dependency_or_ambiguous_program(self):
        for name, data in (
            ("foo_tool/../../outside", "bad"),
            ("foo_tool/eager.pth", "import foo_tool"),
            ("foo_tool/extension.so", "bad"),
            ("evil.py", "bad"),
            (f"{INFO}/entry_points.txt", ENTRY + "other = foo_tool.cli:main\n"),
            (f"{INFO}/entry_points.txt", ENTRY.replace("main", "main();bad")),
            (f"{INFO}/entry_points.txt", ENTRY.replace("cli", "missing")),
            (f"{INFO}/METADATA", META + "Requires-Dist: other\n"),
            (f"{INFO}/METADATA", META.replace("foo-tool", "another")),
            (f"{INFO}/METADATA", META.replace("3.11", "3.14")),
            (f"{INFO}/WHEEL", FORMAT.replace("true", "false")),
        ):
            with self.subTest(file=name):
                self.freeze({name: data})
                self.install(1)
                self.assertEqual(list(self.root.rglob("outside")), [])

    def test_python_must_be_installed_and_not_an_external_link(self):
        self.python.rename(self.project / "foreign")
        self.install(1)
        self.python.symlink_to(self.project / "foreign")
        self.install(1)
