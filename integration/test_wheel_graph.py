"""Verified, offline uv locks with multiple universal Python wheels."""

import json
import shutil
import unittest
import zipfile

from integration import test_wheel as fixture


class WheelGraph(unittest.TestCase):
    def setUp(self):
        self.case = fixture.WheelInstall()
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()
        self.wheels = self.case.project / "wheelhouse"
        self.wheels.mkdir()
        self.middle = "middle_lib-1.1.0-py3-none-any.whl"
        self.leaf = "leaf_lib-2.3.4-py3-none-any.whl"
        self.freeze()

    def library(self, file, code, *, requirement="", edge="", extra=None):
        stem, version, *_ = file.split("-")
        name = stem.replace("_", "-")
        info = f"{stem}-{version}.dist-info"
        path = self.wheels / file
        headers = f"Name: {name}\nVersion: {version}\nRequires-Python: >=3.10\n"
        if requirement:
            headers += f"Requires-Dist: {requirement}\n"
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as wheel:
            wheel.writestr(f"{stem}/__init__.py", code)
            wheel.writestr(f"{info}/METADATA", headers)
            wheel.writestr(f"{info}/WHEEL", fixture.FORMAT)
            for key, value in (extra or {}).items():
                wheel.writestr(key, value)
        payload = path.read_bytes()
        url = fixture.URL.replace(fixture.WHEEL, file)
        deps = f'dependencies = [{{name = "{edge}"}}]\n' if edge else ""
        return f"""[[package]]
name = "{name}"
version = "{version}"
source = {{registry = "https://pypi.org/simple/"}}
{deps}wheels = [
    {{url = "{url}", hash = "{fixture.sha256(payload)}", size = {len(payload)}}},
]
"""

    def freeze(self, *, requirement="leaf-lib>=2.3, <3", extra=None, rewrite=None):
        leaf = self.library(self.leaf, "value = 'from leaf'\n", extra=extra)
        middle = self.library(
            self.middle,
            "from leaf_lib import value\n",
            requirement=requirement,
            edge="leaf-lib",
        )

        def graph(raw):
            root, app = raw.split('[[package]]\nname = "foo-tool"')
            app = app.replace(
                "wheels =", 'dependencies = [{name = "middle-lib"}]\nwheels ='
            )
            raw = root + leaf + '[[package]]\nname = "foo-tool"' + app + middle
            return rewrite(raw) if rewrite else raw

        self.case.freeze(
            {
                f"{fixture.INFO}/METADATA": fixture.META
                + "Requires-Dist: middle-lib ==1.1.0\n",
                "foo_tool/cli.py": fixture.PROGRAM.replace(
                    "import json, sys",
                    "import json, sys\nfrom middle_lib import value",
                ).replace("sys.flags.isolated", "value"),
            },
            graph,
        )
        shutil.copyfile(self.case.payload, self.wheels / fixture.WHEEL)

    def install(self, status=0):
        result = self.case.call(
            "install",
            "--locked",
            "--archive",
            "wheelhouse",
            "pipx:foo-tool",
            status=status,
        )
        self.assertFalse(self.case.marker.exists())
        if status:
            self.assertFalse(list(self.case.app.glob("*/bin/*")))
        return result

    def test_install_transitive_wheels_offline_verify_and_execute(self):
        self.install()
        slot = next(self.case.app.glob("1.2.3~uv~*"))
        self.assertTrue((slot / "lib/leaf_lib/__init__.py").is_file())
        self.case.call("install", "--locked", "--dry-run-code")
        (self.case.project / "leaf_lib.py").write_text("raise SystemExit(66)")
        result = self.case.call("exec", "--", "foo-tool", "arg with space", status=13)
        self.assertEqual(
            json.loads(result.stdout), ["from leaf", 1, "foo-tool", "arg with space"]
        )
        self.assertTrue(self.case.marker.exists())
        self.case.marker.unlink()
        (slot / "lib/leaf_lib/__init__.py").unlink()
        self.case.call("exec", "--", "foo-tool", status=1)
        self.assertFalse(self.case.marker.exists())

    def test_missing_or_damaged_file_leaves_no_partial_install(self):
        self.case.install(1)
        leaf = self.wheels / self.leaf
        original = leaf.read_bytes()
        leaf.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
        self.assertIn("checksum mismatch", self.install(1).stderr)
        leaf.unlink()
        self.install(1)
        leaf.symlink_to(self.wheels / self.middle)
        self.install(1)
        self.assertFalse(list(self.case.store.parent.glob(".miseblood-install*")))

    def test_metadata_requirements_must_match_the_frozen_graph(self):
        for other in [
            "",
            "other-package",
            "leaf-lib>=3",
            "leaf-lib==2.3.4; python_version > '3.12'",
            "leaf-lib[extra]>=2",
            "leaf-lib\n >=4",
        ]:
            with self.subTest(value=other):
                self.freeze(requirement=other)
                self.install(1)
        self.freeze(extra={"other.py": "raise SystemExit(7)"})
        self.install(1)

    def test_invalid_graphs_fail_before_publication(self):
        for old, new in [
            ('{name = "middle-lib"}', '{name = "leaf-lib"}'),
            ('{name = "leaf-lib"}', '{name = "foo-tool"}'),
            ('{name = "leaf-lib"}', '{name = "absent"}'),
            ('{name = "leaf-lib"}', '{name = "leaf-lib", marker = "true"}'),
            ('{name = "leaf-lib"}', '{name = "leaf-lib"},{name = "leaf-lib"}'),
            ("leaf_lib-2.3.4-py3-none-any.whl", "leaf_lib-2.3.4-cp313-none-any.whl"),
        ]:
            with self.subTest(case=new):
                self.freeze(rewrite=lambda text, a=old, b=new: text.replace(a, b))
                self.install(1)
