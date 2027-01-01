"""Offline differential tests for the Blood CLI's installed-tool commands."""

import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path

from bench.workloads import paired_env, script

# Multi-call coreutils builds may reject a renamed utility at exec time.
ECHO = """#!/bin/sh
printf '%s\\n' "$*"
"""
SUCCESS = "#!/bin/sh\nexit 0\n"

ROOT = Path(__file__).resolve().parents[1]


class ToolCompatibility(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rust = shutil.which(os.getenv("MISE_ORIGINAL_BIN", "mise"))
        if not rust:
            raise FileNotFoundError("Set MISE_ORIGINAL_BIN to the Rust mise executable")
        cls.rust = Path(rust).resolve()
        cls.blood = Path(os.getenv("MISEBLOOD_BIN", ROOT / "build/miseblood")).resolve()
        if cls.rust.samefile(cls.blood):
            raise ValueError("The Rust and Blood binaries must be different")

    def setUp(self):
        sandbox = tempfile.TemporaryDirectory(prefix="mise-tools-")
        self.addCleanup(sandbox.cleanup)
        root = Path(sandbox.name).resolve()
        self.project = root / "project"
        self.project.mkdir()
        self.env = {
            "PATH": "/usr/bin:/bin",
            "NO_COLOR": "1",
            "LANG": "C.UTF-8",
            "SHELL": "/bin/sh",
            "MISE_TRUSTED_CONFIG_PATHS": str(self.project),
            "MISE_CEILING_PATHS": str(root),
            "MISE_OFFLINE": "1",
            "MISE_AUTO_INSTALL": "0",
        }
        for key in (
            "HOME",
            "TMPDIR",
            "MISE_CONFIG_DIR",
            "MISE_STATE_DIR",
            "MISE_DATA_DIR",
            "MISE_CACHE_DIR",
            "MISE_SYSTEM_CONFIG_DIR",
            "MISE_SYSTEM_DATA_DIR",
            "MISE_SYSTEM_PLUGINS_DIRS",
        ):
            (root / key).mkdir()
            self.env[key] = str(root / key)
        self.installs = root / "MISE_DATA_DIR/installs"
        self.config = self.project / "mise.toml"
        for version in ("24.9.0", "24.15.1", "26.15.0", "26.18.1"):
            bindir = self.installs / "node" / version / "bin"
            bindir.mkdir(parents=True)
            (bindir / "node").symlink_to("/usr/bin/true")
            (bindir / "npm").symlink_to("node")
            (bindir / "README").write_text("Not executable\n")

    def invoke(self, binary, *args, env=None):
        return subprocess.run(
            [binary, *args],
            cwd=self.project,
            env=paired_env(self.env if env is None else env),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )

    def assert_refused(self, *args):
        result = self.invoke(self.blood, *args)
        self.assertNotEqual(result.returncode, 0, args)
        self.assertEqual(result.stdout, "", args)
        self.assertTrue(result.stderr.strip(), args)

    def compare(self, *args, status=0):
        outputs = []
        for binary in (self.rust, self.blood):
            # Exercise each CLI's own selector and compare the source key
            # using its native Blood spelling. Direct invoke() stays literal.
            env = self.env.copy()
            rename = binary == self.rust and "MISEBLOOD_TOOL_NODE" in env
            if rename:
                env["MISE_NODE_VERSION"] = env.pop("MISEBLOOD_TOOL_NODE")
            proc = self.invoke(binary, *args, env=env)
            self.assertEqual(proc.returncode, status, (binary, args, proc.stderr))
            if status:
                self.assertTrue(proc.stderr.strip(), (binary, args))
            text = proc.stdout
            if rename:
                text = text.replace("MISE_NODE_VERSION", "MISEBLOOD_TOOL_NODE")
            if "--json" in args and not status:
                outputs.append(json.loads(text))
            else:
                outputs.append(text)
        self.assertEqual(*outputs, msg=str(args))
        return outputs[1]

    def test_version_aliases_merge_and_resolve_without_backend_execution(self):
        user = Path(self.env["MISE_CONFIG_DIR"]) / "config.toml"
        user.write_text('[tool_alias.node.versions]\nfirst="26"\nshared="26"\n')
        self.env["MISE_TRUSTED_CONFIG_PATHS"] += f":{user.parent}"
        self.config.write_text(
            '[tool_alias.node.versions]\nproject="24"\nshared="24"\nfuture="26"\n'
            '[alias.demo.versions]\nold="1"\nnew="2"\n[tools]\nnode="project"\n'
        )
        for args in (
            ("tool-alias",),
            ("tool-alias", "list", "nodejs", "--no-header"),
            ("alias", "-p", "demo"),
            ("aliases", "--plugin=java"),
            ("tool-alias", "get", "node", "shared"),
            ("tool-alias", "get", "node", "lts/krypton"),
            ("tool-alias", "get", "java", "lts"),
            ("tool-alias", "ls", "unknown"),
            ("current", "node"),
            ("ls", "--json"),
            ("env", "--json"),
            ("tool", "node", "--requested"),
            ("where", "node@future"),
            ("bin-paths", "node@lts"),
            ("exec", "node@future", "--", "node"),
        ):
            with self.subTest(args=args):
                self.compare(*args)
        self.compare("tool-alias", "get", "node", "missing", status=1)

    def test_backend_aliases_keep_the_short_install_name_and_match_records(self):
        self.config.write_text('[tool_alias]\nfmt="npm:prettier"\n[tools]\nfmt="3"\n')
        script(self.installs / "fmt/3.1.2/bin/prettier", SUCCESS)
        for args in (
            ("tool", "fmt", "--json"),
            ("search", "-m", "equal", "fmt"),
            ("env", "--json"),
            ("current", "fmt"),
        ):
            with self.subTest(args=args):
                self.compare(*args)
        (self.installs / "fmt/.mise.backend.toml").write_text(
            'short="fmt"\nfull="github:acme/fmt"\n'
        )
        self.assert_refused("env", "--json")
        self.assert_refused("exec", "--", "prettier")

    def test_locked_aliases_require_the_original_specifier_and_backend(self):
        self.config.write_text(
            '[tool_alias.node]\nbackend="core:node"\nversions.project="24"\n'
            '[tools]\nnode="project"\n'
        )
        self.env["MISE_LOCKED"] = "1"
        lock = self.project / "mise.lock"
        pin = (
            'lockfile_version=1\n[[tools.node]]\nversion="24.9.0"\n'
            'backend="core:node"\nspecifiers=["project"]\n'
        )
        lock.write_text(pin)
        self.assertEqual(self.compare("current", "node"), "24.9.0\n")
        for invalid in (
            pin.replace("project", "24"),
            pin.replace("core:node", "asdf:node"),
        ):
            lock.write_text(invalid)
            self.assert_refused("env", "--json")

    def test_alias_only_layers_require_trust_and_never_execute_dynamic_values(self):
        self.config.write_text('[tool_alias.node.versions]\nproject="24"\n')
        trust = self.env.pop("MISE_TRUSTED_CONFIG_PATHS")
        self.assert_refused("tool-alias", "get", "node", "project")
        self.assert_refused("exec", "node@project", "--", "node")
        self.env["MISE_TRUSTED_CONFIG_PATHS"] = trust
        for source in (
            '[tool_alias.node.versions]\nproject="path:/bin"',
            '[tool_alias.node.versions]\nsystem="24"',
            "[tool_alias.node.versions]\nproject=\"{{exec(command='touch marker')}}\"",
            '[tool_alias]\nfmt="https://user:private@example.invalid/tool"',
            '[tool_alias]\nfmt="github:acme/fmt[api_url=https://example.invalid]"',
        ):
            self.config.write_text(source)
            for args in (("tool-alias",), ("env", "--json"), ("search", "fmt")):
                proc = self.invoke(self.blood, *args)
                self.assertNotEqual(proc.returncode, 0, args)
                self.assertNotIn("private", proc.stdout + proc.stderr)
                self.assertEqual(proc.stdout, "")
            self.assertFalse((self.project / "marker").exists())

    def managed_rustup(self, root, *versions):
        # The shell is available, but no host Rustup or Cargo can be probed.
        shells = self.project / "shells"
        shells.mkdir()
        for name in ("sh", "bash"):
            (shells / name).symlink_to("/bin/" + name)
        self.env.update(PATH=str(shells), RUSTUP_AUTO_INSTALL="0")
        cargo = root / ".cargo"
        rustup = root / ".rustup"
        host = "x86_64-unknown-linux-gnu"
        marker = Path(self.env["HOME"]) / "probed"
        script(cargo / "bin/rustup", '#!/bin/sh\n: > "$HOME/probed"\nexit 19\n')
        for name in ("cargo", "rustc"):
            script(
                cargo / "bin" / name,
                '#!/bin/sh\nprintf "%s|%s|%s|%s\\n" '
                '"$CARGO_HOME" "$RUSTUP_HOME" "$RUSTUP_TOOLCHAIN" "$*"\n',
            )
        (self.installs / "rust").mkdir()
        for version in versions:
            (self.installs / "rust" / version).symlink_to(cargo / "bin")
            toolchain = rustup / "toolchains" / f"{version}-{host}"
            for name in ("cargo", "rustc"):
                script(toolchain / "bin" / name, SUCCESS)
            # Rust mise recognizes this minimal profile without invoking rustup.
            lib = toolchain / "lib/rustlib"
            lib.mkdir(parents=True)
            (lib / "rust-installer-version").write_text("3\n")
            (lib / "multirust-channel-manifest.toml").write_text(
                'manifest-version = "2"\ndate = "2026-01-01"\n\n[pkg.rustc]\n'
            )
            items = ("rustc", "cargo", "rust-std")
            (lib / "components").write_text("".join(f"{i}-{host}\n" for i in items))
            (lib / "multirust-config.toml").write_text(
                'config_version = "1"\n'
                + "".join(
                    f'[[components]]\npkg = "{i}"\ntarget = "{host}"\n' for i in items
                )
            )
        (rustup / "settings.toml").write_text(
            'version = "12"\nprofile = "minimal"\n'
            f'default_toolchain = "stable-{host}"\n'
        )
        self.addCleanup(lambda: self.assertFalse(marker.exists()))
        proxies = self.installs.parent / "rust-proxies"
        self.addCleanup(lambda: self.assertFalse(proxies.exists()))
        return cargo, rustup

    def test_rustup_active_toolchain_and_task_overrides(self):
        cargo, _ = self.managed_rustup(
            Path(self.env["HOME"]), "stable", "1.97.0", "nightly-2026-12-13"
        )
        self.env["RUSTUP_TOOLCHAIN"] = "ignored"
        task = '[tasks.test]\nrun = "rustc test"\n'
        self.config.write_text('[tools]\nnode="26"\nrust="1.97"\n' + task)
        value = self.compare("env", "--json")
        self.assertEqual(value["RUSTUP_TOOLCHAIN"], "1.97.0")
        self.assertEqual(self.compare("which", "rustc"), f"{cargo}/bin/rustc\n")
        self.compare("which", "cargo", "--version")
        self.compare("bin-paths", "--json")
        self.compare("env", "--paths")
        self.compare("env", "--dotenv")
        self.compare("exec", "--", "cargo", "example")
        self.compare("run", "-q", "test")
        self.compare("run", "-q", "--skip-tools", "test")
        self.config.write_text('[tools]\nrust=["nightly", "stable"]\n')
        self.assertEqual(self.compare("current", "rust"), "nightly-2026-12-13 stable\n")
        self.compare("env", "--json")
        self.config.write_text(task)
        self.compare("which", "cargo", "--tool", "rust@1.97.0")
        self.compare("bin-paths", "rust@1.97.0")
        self.compare("exec", "rust@1.97.0", "--", "cargo", "test")
        self.compare("run", "-q", "-t", "rust@stable", "test")
        self.config.write_text(task + 'tools = {rust = "stable"}\n')
        self.compare("run", "-q", "test")

    def test_rustup_sharing_proxies_cannot_bypass_version_lock(self):
        self.managed_rustup(Path(self.env["HOME"]), "1.97.0", "1.98.0")
        self.config.write_text('[tool_config]\nlocked=true\n[tools]\nrust="1"\n')
        (self.project / "mise.lock").write_text(
            'lockfile_version = 3\n[[tools.rust]]\nversion = "1.97.0"\n'
            'backend = "core:rust"\nspecifiers = ["1"]\n'
        )
        self.assertEqual(self.compare("env", "--json")["RUSTUP_TOOLCHAIN"], "1.97.0")
        self.compare("exec", "--", "cargo", "test")
        self.compare("exec", "rust@1.98.0", "--", "cargo", "test", status=1)
        self.compare("which", "cargo", "--tool=rust@1.98.0", status=1)
        self.compare("bin-paths", "rust@1.98.0")

    def test_rustup_custom_homes(self):
        cargo, rustup = self.managed_rustup(self.project / "custom", "stable")
        self.env.update(CARGO_HOME="/unused", RUSTUP_HOME="/unused")
        config = '[tools]\nrust="stable"\n'
        for extra in (
            f'[settings.rust]\ncargo_home="{cargo}"\nrustup_home="{rustup}"\n',
            '[env]\nCARGO_HOME="{{config_root}}/custom/.cargo"\n'
            'RUSTUP_HOME="{{config_root}}/custom/.rustup"\n',
        ):
            self.config.write_text(config + extra)
            self.compare("env", "--json")
            self.compare("exec", "--", "rustc", "test")
        self.config.write_text(config)
        self.env.update(MISE_CARGO_HOME=str(cargo), MISE_RUSTUP_HOME=str(rustup))
        self.compare("bin-paths")
        self.compare("env", "--json")

    def test_rustup_ambiguous_providers_are_declined_without_probing(self):
        cargo, rustup = self.managed_rustup(Path(self.env["HOME"]), "stable")
        config = '[tools]\nrust="stable"\n'
        self.config.write_text(config + '[env]\nRUSTUP_TOOLCHAIN="other"\n')
        self.assert_refused("exec", "--", "cargo")
        self.config.write_text(config)
        self.env["RUSTUP_OVERRIDE_HOST_TUPLE"] = "another-host"
        self.assert_refused("env", "--json")
        del self.env["RUSTUP_OVERRIDE_HOST_TUPLE"]
        settings = rustup / "settings.toml"
        original = settings.read_text()
        settings.write_text('version = "11"\n')
        self.assert_refused("which", "rustc")
        settings.write_text(original)
        alternate = self.project / "outside"
        script(alternate / "cargo", SUCCESS)
        slot = self.installs / "rust/stable"
        slot.unlink()
        slot.symlink_to(alternate)
        self.assert_refused("env", "--paths")
        slot.unlink()
        slot.symlink_to(cargo / "bin")
        (cargo / "bin/cargo").unlink()
        (cargo / "bin/cargo").symlink_to(alternate / "cargo")
        self.assert_refused("exec", "--", "cargo")

    def test_core_backend_environment_matches_rust(self):
        for tool in ("java", "go", "deno", "elixir"):
            for version in ("21.0.1", "22.0.1"):
                script(self.installs / tool / version / "bin" / tool, SUCCESS)
            (self.installs / tool / "21").symlink_to("./21.0.1")
        self.config.write_text("""[tools]
java=["21.0.1", "22.0.1"]
go="21"
deno="21"
elixir="21"
[tasks.test]
run='echo "$JAVA_HOME:$GOROOT:$GOBIN:$DENO_INSTALL_ROOT:$MIX_HOME"'
""")
        self.env["JAVA_HOME"] = "/inherited"
        result = self.compare("env", "--json")
        self.assertEqual(result["JAVA_HOME"], str(self.installs / "java/21.0.1"))
        self.compare("env", "--dotenv")
        self.compare("env", "--paths")
        self.compare("exec", "--", "sh", "-c", 'echo "$JAVA_HOME:$GOROOT:$GOBIN"')
        self.compare("run", "-q", "test")
        self.env.update(GOBIN="/inherited", MIX_HOME="/other")
        self.compare("env", "--json")
        self.env.update(MISE_GO_SET_GOBIN="1", MISE_GO_SET_GOROOT="0")
        self.compare("env", "--json")
        self.config.write_text(
            self.config.read_text() + '[env]\nJAVA_HOME="/project"\nGOROOT=false\n'
        )
        self.compare("env", "--json")
        self.compare("run", "-q", "test")

    def test_go_settings_and_backend_path_selection(self):
        script(self.installs / "go/1.25.0/bin/go", SUCCESS)
        (self.installs / "go/1.25.0/go").mkdir()
        self.config.write_text("""[tools]
go="1.25.0"
[settings.go]
set_gopath=true
set_gobin=false
""")
        value = self.compare("env", "--json")
        self.assertEqual(value["GOROOT"], str(self.installs / "go/1.25.0/go"))
        self.config.write_text('[tools]\njava="system"\ngo="system"\n')
        self.compare("env", "--json")

    def test_active_prefix_overrides_and_executable_filtering(self):
        self.config.write_text('[tools]\nnode = "24"\n')
        self.assertEqual(self.compare("current", "node"), "24.15.1\n")
        self.assertEqual(self.compare("which", "npm", "--plugin"), "node\n")
        self.assertEqual(
            self.compare("which", "npm", "--tool=node@26", "--version"), "26.18.1\n"
        )
        self.compare("where", "node", "26.15")
        self.compare("which", "README", status=1)
        bins = self.compare("bin-paths", "--json")
        self.assertEqual([b["name"] for b in bins], ["node", "npm"])
        self.assertTrue(all(b["symlink"] for b in bins))
        self.compare("tool", "node", "--installed", "--json")
        self.compare("tool", "node", "--requested")
        self.compare("tool", "node", "--backend")
        self.compare("tool", "node", "--active", "--json")
        self.compare("tool", "node", "--config-source")
        self.compare("where", "node@24")

    def test_lock_and_missing_version(self):
        self.config.write_text('[tools]\nnode = "26"\n')
        lock = self.project / "mise.lock"
        for pin, present in (("26.15.0", True), ("26.16.0", False)):
            with self.subTest(pin=pin):
                lock.write_text(
                    f'lockfile_version = 3\n[[tools.node]]\nversion = "{pin}"\n'
                    'backend = "core:node"\nspecifiers = ["26"]\n'
                )
                self.assertEqual(self.compare("current", "node"), pin + "\n")
                self.compare("where", "node", status=0 if present else 1)
                listing = self.compare("ls", "node", "--current", "--json")
                self.assertEqual(listing[0]["installed"], present)
                self.assertEqual(listing[0]["active"], present)
                self.compare("ls", "--missing", "--json")
                self.compare("ls", "--installed", "--json")
                self.compare("bin-paths")

    def test_asdf_multi_version_and_environment(self):
        (self.project / ".tool-versions").write_text("nodejs 26 24 # two versions\n")
        self.assertEqual(self.compare("current", "node"), "26.18.1 24.15.1\n")
        self.compare("bin-paths", "node")
        self.compare("ls", "--current", "--json")
        self.compare("tool", "node", "--config-source", "--json")
        self.env["MISEBLOOD_TOOL_NODE"] = "24.9"
        self.assertEqual(self.compare("which", "node", "--version"), "24.9.0\n")
        self.compare("ls", "--current", "--json")

    def test_distinct_overrides_do_not_cross_cli_or_proxy_boundaries(self):
        self.config.write_text('[tools]\nnode="26.15.0"\n')
        self.env["MISEBLOOD_FALLBACK"] = str(self.rust)
        for rust, native in (
            ("24.9.0", None),
            (None, "24.15.1"),
            ("24.9.0", "24.15.1"),
        ):
            with self.subTest(rust=rust, native=native):
                env = self.env.copy()
                if rust:
                    env["MISE_NODE_VERSION"] = rust
                if native:
                    env["MISEBLOOD_TOOL_NODE"] = native
                for binary, args, expected in (
                    (self.rust, (), rust),
                    (self.blood, (), native),
                    (self.blood, ("--upstream",), rust),
                ):
                    result = self.invoke(binary, *args, "current", "node", env=env)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout, (expected or "26.15.0") + "\n")
                if native:
                    listing = self.invoke(
                        self.blood, "ls", "node", "--current", "--json", env=env
                    )
                    source = json.loads(listing.stdout)[0]["source"]
                    self.assertEqual(source["key"], "MISEBLOOD_TOOL_NODE")
                    self.assertEqual(source["value"], native)

    def test_locked_npm_directory(self):
        self.config.write_text('[tools]\n"npm:prettier" = "3.7.1"\n')
        digest = "a" * 64
        (self.project / "mise.lock").write_text(
            'lockfile_version = 3\n[[tools."npm:prettier"]]\nversion = "3.7.1"\n'
            'backend = "npm:prettier"\nspecifiers = ["3.7.1"]\n'
            'aube = { path = ".mise/locks/npm-prettier/3.7.1", '
            f'digest = "sha256:{digest}" }}\n'
        )
        bindir = self.installs / "npm-prettier/3.7.1~aube~6c72a5fcba33ca22/bin"
        bindir.mkdir(parents=True)
        (bindir / "prettier").symlink_to("/usr/bin/true")
        self.assertEqual(self.compare("where", "npm:prettier"), f"{bindir.parent}\n")
        self.compare("which", "prettier", "--plugin")
        self.compare("ls", "--current", "--json")
        self.compare("bin-paths")

    def test_os_filter_and_missing_tool(self):
        self.config.write_text(
            '[tools]\nnode = { version = "24", os = ["windows"] }\npython = "3.13.7"\n'
        )
        self.compare("where", "node", status=1)
        self.compare("which", "node", status=1)
        self.compare("where", "python", status=1)
        self.compare("ls", "--current", "--json")
        self.compare("ls", "--missing", "--json")
        self.assertEqual(self.compare("bin-paths"), "")

    def test_versioned_lock_bindings_and_linked_lock_trust(self):
        self.config.write_text('[tools]\nnode = "26.15.0"\n')
        lock = self.project / "mise.lock"
        binding = (
            '[[tools.node]]\nversion = "24.9.0"\nbackend = "core:node"\n'
            'specifiers = ["26.15.0"]\n'
        )
        for version in (None, 0, 1, 3, 8):
            with self.subTest(version=version):
                header = "" if version is None else f"lockfile_version = {version}\n"
                lock.write_text(header + binding)
                expected = "24.9.0" if version else "26.15.0"
                self.assertEqual(self.compare("current", "node"), expected + "\n")
        lock.write_text("lockfile_version = 9\n" + binding)
        self.assert_refused("current", "node")
        other = self.project.with_name("project-other")
        other.mkdir()
        outside = other / "mise.lock"
        lock.rename(outside)
        outside.write_text("lockfile_version = 3\n" + binding)
        lock.symlink_to(outside)
        self.assert_refused("current", "node")
        self.assert_refused("bin-paths")
        self.env["MISE_TRUSTED_CONFIG_PATHS"] += os.pathsep + str(other)
        self.assertEqual(self.compare("current", "node"), "24.9.0\n")

    def test_locked_tool_override_cannot_execute_an_unbound_version(self):
        for executable in self.installs.glob("node/*/bin/node"):
            script(executable.with_name("bench-node"), ECHO)
        (self.project / "mise.lock").write_text(
            'lockfile_version = 3\n[[tools.node]]\nversion = "26.15.0"\n'
            'backend = "core:node"\nspecifiers = ["26"]\n'
        )
        for policy in ("tool_config", "settings", "environment"):
            with self.subTest(policy=policy):
                self.env.pop("MISE_LOCKED", None)
                header = ""
                if policy == "environment":
                    self.env["MISE_LOCKED"] = "1"
                else:
                    header = f"[{policy}]\nlocked = true\n"
                self.config.write_text(header + '[tools]\nnode = "26"\n')
                self.assertEqual(
                    self.compare("which", "bench-node", "--version"), "26.15.0\n"
                )
                self.compare("which", "bench-node", "--tool=node@26.18.1", status=1)
                self.compare("bin-paths", "node@26.18.1")
                for version in ("26.18.1", "26.15.0"):
                    args = ("exec", f"node@{version}", "--", "bench-node", "version")
                    for binary in (self.rust, self.blood):
                        result = self.invoke(binary, *args)
                        self.assertEqual(result.returncode, 1, (binary, args))
                        self.assertEqual(result.stdout, "", (binary, args))
                        self.assertIn("lockfile", result.stderr.lower(), (binary, args))

    def test_recorded_backends_and_github_release_paths(self):
        self.config.write_text(
            '[tools]\n"aqua:astral-sh/ruff" = "0.17.8"\n'
            '"github:mitsuhiko/gh-issue-sync" = "0.3.0"\nuv = "0.14.0"\n'
        )
        records = []
        for slug, name, backend, version, program in (
            (
                "aqua-astral-sh-ruff",
                "aqua:astral-sh/ruff",
                "aqua:astral-sh/ruff",
                "0.17.8",
                "ruff",
            ),
            (
                "github-mitsuhiko-gh-issue-sync",
                "github:mitsuhiko/gh-issue-sync",
                "github:mitsuhiko/gh-issue-sync",
                "0.3.0",
                "gh-issue-sync",
            ),
            ("uv", "uv", "aqua:astral-sh/uv", "0.14.0", "uv"),
        ):
            root = self.installs / slug
            release = root / version
            directory = release / "release-linux-x64/bin"
            directory.mkdir(parents=True)
            script(directory / program, SUCCESS)
            records.append(f'[{slug}]\nshort = "{name}"\nfull = "{backend}"\n')
            if name.startswith("github:"):
                continue
            bins = release / ".mise-bins"
            bins.mkdir()
            (bins / program).symlink_to(f"../release-linux-x64/bin/{program}")
            script(directory / "unpublished", SUCCESS)
            (root / ".mise.backend.toml").write_text(
                f'short = "{name}"\nfull = "{backend}"\n'
            )
        manifest = self.installs / ".mise-installs.toml"
        manifest.write_text("\n".join(records))
        before = manifest.read_bytes()
        result = self.invoke(self.blood, "ls", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(manifest.read_bytes(), before)
        self.compare("current")
        self.compare("which", "ruff", "--plugin")
        self.compare("which", "ruff", "--tool=uv")
        self.compare("which", "gh-issue-sync")
        self.compare("which", "unpublished", status=1)
        self.compare("tool", "uv", "--backend")
        self.compare("ls", "--backend", "aqua", "--json")
        self.compare("ls", "--current", "--backend=github", "--json")
        self.compare("ls", "ruff", "--prefix=0.17", "--json")
        self.compare("ls", "-b", "github", "-b", "aqua", "--json")
        self.compare("bin-paths")
        self.compare("bin-paths", "--json")

    def test_pipx_lock_resolves_before_rust_populates_the_cache(self):
        self.config.write_text(
            '[tool_config]\nlocked = true\n[tools]\npython = "3.15.3"\n'
            '"pipx:pyflakes" = "4.1.0"\n'
        )
        sidecar = ".mise/locks/pipx-pyflakes/4.1.0"
        (self.project / sidecar).mkdir(parents=True)
        head = 'version = 1\nrevision = 5\nrequires-python = ">=3.11"\n'
        tail = '\n[[package]]\nname = "pyflakes"\nversion = "4.1.0"\n'
        options = '\n[options]\nexclude-newer = "2026-12-31T00:07:49.363734385Z"\n'
        raw = head + options + tail
        (self.project / sidecar / "uv.lock").write_text(raw)
        digest = hashlib.sha256(raw.encode()).hexdigest()
        label = hashlib.sha256((head + tail).encode()).hexdigest()
        (self.project / "mise.lock").write_text(
            'lockfile_version = 3\n[[tools.python]]\nversion = "3.15.3"\n'
            'backend = "core:python"\nspecifiers = ["3.15.3"]\n'
            '[[tools."pipx:pyflakes"]]\nversion = "4.1.0"\n'
            'backend = "pipx:pyflakes"\nspecifiers = ["4.1.0"]\n'
            f'uv = {{ path = "{sidecar}", digest = "sha256:{digest}" }}\n'
        )
        python = self.installs / "python/3.15.3"
        (python / "bin").mkdir(parents=True)
        script(python / "bin/python", SUCCESS)
        identity = f"sha256:{label}\ncore:python:3.15.3:{python}\n"
        suffix = hashlib.sha256(identity.encode()).hexdigest()[:16]
        root = self.installs / "pipx-pyflakes"
        slot = root / f"4.1.0~uv~{suffix}"
        for version in (slot, root / "4.0.3~uv~f0a3bcc49f234b89"):
            real = version / ".mise-uv/.venv/bin"
            real.mkdir(parents=True)
            script(real / "pyflakes", SUCCESS)
            (version / "bin").mkdir()
            (version / "bin/pyflakes").symlink_to("../.mise-uv/.venv/bin/pyflakes")
        (root / ".mise.backend.toml").write_text(
            'short = "pipx:pyflakes"\nfull = "pipx:pyflakes"\n'
        )
        cold = self.invoke(self.blood, "which", "pyflakes")
        self.assertEqual(cold.returncode, 0, cold.stderr)
        self.assertEqual(cold.stdout, f"{slot}/bin/pyflakes\n")
        self.assertEqual(self.compare("which", "pyflakes"), cold.stdout)
        self.assertEqual(self.compare("which", "pyflakes", "--version"), "4.1.0\n")
        self.compare("current")
        self.compare("ls", "pipx:pyflakes", "--json")
        self.compare("ls", "--backend", "pypi", "--json")
        self.compare("tool", "pipx:pyflakes", "--installed")
        self.compare("bin-paths")

    def test_runtime_alias_and_broken_user_link(self):
        self.config.write_text('[tools]\nnode = "26"\n')
        root = self.installs / "node"
        (root / "26").symlink_to("./26.18.1")
        self.assertEqual(self.compare("which", "node"), f"{root}/26/bin/node\n")
        self.assertEqual(self.compare("where", "node"), f"{root}/26.18.1\n")
        (root / "26").unlink()
        (root / "26").symlink_to("./26.15.0")
        self.assertEqual(self.compare("which", "node"), f"{root}/26.18.1/bin/node\n")
        (root / "23.0.0").symlink_to(self.project / "not-present")
        (root / "23").symlink_to("./23.0.0")
        self.compare("ls", "node", "--json")
        self.compare("ls", "node", "--missing", "--json")
        self.compare("ls", "node", "--installed", "--json")
        self.compare("tool", "node", "--installed")
        (self.project / "mise.lock").write_text(
            'lockfile_version = 3\n[[tools.node]]\nversion = "26.15.0"\n'
            'backend = "core:node"\nspecifiers = ["26"]\n'
        )
        self.assertEqual(self.compare("which", "node"), f"{root}/26.15.0/bin/node\n")

    def test_local_install_and_checked_dry_runs(self):
        self.config.write_text('[tools]\nnode = "26.15.0"\n')
        before = set(self.installs.rglob("*"))
        result = self.invoke(self.blood, "install")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(set(self.installs.rglob("*")), before)
        self.compare("install")
        self.compare("i", "node")
        self.compare("install", "node@24.9.0", "node@26.15.0")
        self.compare("install", "--dry-run-code")
        self.config.write_text('[tools]\nnode = "26.22.9"\n')
        self.compare("install", "--dry-run")
        self.compare("install", "--dry-run-code", status=1)
        self.assertFalse((self.installs / "node/26.22.9").exists())

    def local_tools(self):
        vendor = self.project / "vendor"
        bins = vendor / "bin"
        bins.mkdir(parents=True)
        script(bins / "vendor-only", ECHO)
        (bins / "node").symlink_to("vendor-only")
        system = self.project.with_name("system-bin")
        system.mkdir()
        script(system / "system-only", ECHO)
        (system / "sh").symlink_to("/bin/sh")
        (system / "bash").symlink_to("/bin/bash")
        self.env["PATH"] = str(system)
        return vendor

    def test_project_path_tools_and_linked_directories(self):
        vendor = self.local_tools()
        (self.project / "alias").symlink_to("vendor")
        for path in ("vendor", "alias"):
            with self.subTest(path=path):
                self.config.write_text(
                    f'[tools]\nnode = "path:./{path}"\n'
                    '[tasks.demo]\nrun = "vendor-only task"\n'
                )
                directory = self.project / path
                self.assertEqual(self.compare("current", "node"), f"path:{directory}\n")
                self.assertEqual(self.compare("where", "node"), f"{directory}\n")
                self.assertEqual(
                    self.compare("which", "node"), f"{directory}/bin/node\n"
                )
                self.compare("which", "vendor-only", "--plugin")
                self.compare("which", "node", "--version")
                self.compare("bin-paths", "--json")
                self.compare("ls", "--current", "--json")
                self.compare("env", "--json")
                self.compare("env", "--paths")
                self.assertEqual(self.compare("exec", "--", "node", "ok"), "ok\n")
                self.assertEqual(self.compare("run", "-q", "demo"), "task\n")
        self.config.unlink()
        nested = self.project / ".mise/config.toml"
        nested.parent.mkdir()
        nested.write_text('[tools]\nnode = { path = "./vendor" }\n')
        self.assertEqual(self.compare("where", "node"), f"{vendor}\n")
        self.compare("bin-paths", "node")
        self.env["MISEBLOOD_TOOL_NODE"] = "path:./alias"
        self.compare("ls", "--current", "--json")
        self.compare("tool", "node", "--config-source", "--json")

    def test_asdf_and_task_scoped_path_selections(self):
        vendor = self.local_tools()
        versions = self.project / ".tool-versions"
        versions.write_text("nodejs path:./vendor\n")
        self.assertEqual(self.compare("where", "node"), f"{vendor}\n")
        self.compare("ls", "--current", "--json")
        versions.unlink()
        self.config.write_text(
            '[tools]\nnode = "system"\n[tasks.demo]\nrun = "vendor-only scoped"\n'
            'tools = { node = "path:./vendor" }\n'
        )
        self.assertEqual(self.compare("run", "-q", "demo"), "scoped\n")
        self.assertEqual(self.compare("current", "node"), "system\n")
        self.compare("which", "vendor-only", status=1)

    def test_relative_path_requests_remain_distinct_from_locked_releases(self):
        self.local_tools()
        self.config.write_text(
            '[tool_config]\nlocked = true\n[tools]\nnode = "26"\n'
            '[tasks.demo]\nrun = "vendor-only task"\n'
        )
        (self.project / "mise.lock").write_text(
            'lockfile_version = 3\n[[tools.node]]\nversion = "26.15.0"\n'
            'backend = "core:node"\nspecifiers = ["26"]\n'
        )
        spec = "node@path:./vendor"
        self.compare("where", spec)
        self.compare("which", "vendor-only", "--tool", spec)
        self.compare("bin-paths", spec)
        self.assertEqual(self.compare("exec", spec, "--", "node", "ok"), "ok\n")
        self.assertEqual(self.compare("run", "-q", "-t", spec, "demo"), "task\n")
        self.compare("run", "-q", f"--tool={spec}", "demo")
        self.assert_refused("exec", "node@26.18.1", "--", "vendor-only", "bad")
        self.assertEqual(self.compare("current", "node"), "26.15.0\n")

    def test_system_uses_inherited_path_without_advertising_managed_binaries(self):
        self.local_tools()
        self.config.write_text(
            '[tools]\nnode = "system"\n[tasks.demo]\nrun = "system-only task"\n'
        )
        self.assertEqual(self.compare("current", "node"), "system\n")
        self.compare("where", "node")
        self.compare("which", "system-only", status=1)
        self.assertEqual(self.compare("bin-paths", "--json"), [])
        self.compare("ls", "--current", "--json")
        self.compare("env", "--json")
        self.assertEqual(self.compare("exec", "--", "system-only", "ok"), "ok\n")
        self.assertEqual(self.compare("run", "-q", "demo"), "task\n")

    def test_local_paths_refuse_untrusted_links_and_ambient_fallback(self):
        vendor = self.local_tools()
        outside = self.project.with_name("project-other")
        (outside / "bin").mkdir(parents=True)
        script(outside / "bin/node", ECHO)
        (self.project / "redirect").symlink_to(outside)
        (self.project / "hop").symlink_to(outside / "bin")
        (outside / "vendor/bin").mkdir(parents=True)
        script(outside / "vendor/bin/node", ECHO)
        (self.project / "linked").mkdir()
        (self.project / "linked/bin").symlink_to(outside / "bin")
        (vendor / "bin/untrusted").symlink_to(outside / "bin/node")
        self.env["MISEBLOOD_FALLBACK"] = self.rust.as_posix()
        for path in (
            "./redirect",
            "./hop/../vendor",
            "./linked",
            "./vendor",
            "./vendor/bin/node",
            "./missing",
            "../project-other",
        ):
            with self.subTest(path=path):
                self.config.write_text(
                    f'[tools]\nnode = "path:{path}"\n'
                    '[tasks.demo]\nrun = "system-only bad"\n'
                )
                self.assert_refused("which", "node")
                self.assert_refused("bin-paths")
                self.assert_refused("exec", "--", "system-only", "bad")
                self.assert_refused("run", "--skip-tools", "-q", "demo")
        self.config.write_text('[tools]\nnode = "system"\n')
        self.assert_refused("where", "node@path:./redirect")
        self.assert_refused("which", "node", "--tool=node@path:./linked")
        self.assert_refused("exec", "node@path:./vendor", "--", "node", "bad")
        self.env["MISE_TRUSTED_CONFIG_PATHS"] += os.pathsep + str(outside)
        self.assertEqual(
            self.compare("exec", "node@path:./vendor", "--", "untrusted", "ok"),
            "ok\n",
        )

    def vendor(self):
        path = self.project / "vendor"
        (path / "bin").mkdir(parents=True)
        executable = path / "bin/node"
        executable.write_text("#!/bin/sh\nexit 0\n")
        executable.chmod(0o755)
        return path

    def test_local_link_is_visible_to_rust_and_cannot_replace_an_install(self):
        path = self.vendor()
        self.config.write_text('[tools]\nnode = "26.22.0"\n')
        slot = self.installs / "node/26.22.0"
        for verb in ("link", "ln"):
            result = self.invoke(self.blood, verb, "node@26.22.0", "./vendor")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(slot.readlink(), path)
        self.assertEqual(self.compare("where", "node"), f"{slot}\n")
        self.assertEqual(self.compare("which", "node"), f"{slot}/bin/node\n")
        self.compare("ls", "--current", "--json")
        self.compare("bin-paths")
        other = self.project / "alternate"
        other.mkdir()
        self.assert_refused("link", "node@26.22.0", str(other))
        self.assertEqual(slot.readlink(), path)
        self.assert_refused("link", "node@26.15.0", str(path))
        self.assertFalse((self.installs / "node/26.15.0").is_symlink())

    def test_link_refuses_untrusted_targets_stale_slots_and_symlinked_parents(self):
        path = self.vendor()
        outside = self.project.with_name("project-other")
        outside.mkdir()
        (self.project / "redirect").symlink_to(outside)
        slot = self.installs / "node/26.22.0"
        for target in ("./missing", str(outside), "./redirect", "./vendor/bin/node"):
            with self.subTest(target=target):
                self.assert_refused("link", "node@26.22.0", target)
        data = self.env.pop("MISE_DATA_DIR")
        self.assert_refused("link", "node@26.22.0", str(path))
        self.env["MISE_DATA_DIR"] = data
        self.assertFalse(os.path.lexists(slot))
        slot.symlink_to(outside / "missing")
        self.assert_refused("link", "node@26.22.0", str(path))
        self.assertEqual(slot.readlink(), outside / "missing")
        (self.installs / "python").symlink_to(outside)
        self.assert_refused("link", "python@3.14.0", str(path))
        self.assertEqual(list(outside.iterdir()), [])
        state = Path(self.env["MISE_STATE_DIR"])
        marker = state / "incomplete-installs/node/26.22.1/incomplete"
        marker.parent.mkdir(parents=True)
        marker.write_text("unfinished")
        self.assert_refused("link", "node@26.22.1", str(path))
        self.assertEqual(marker.read_text(), "unfinished")
        self.assertFalse(os.path.lexists(slot.with_name("26.22.1")))
        pending = Path(self.env["MISE_CACHE_DIR"]) / "node/26.22.2/postinstall-token"
        pending.parent.mkdir(parents=True)
        pending.write_text("pending")
        self.assert_refused("link", "node@26.22.2", str(path))
        self.assertFalse(os.path.lexists(slot.with_name("26.22.2")))
        self.assertEqual(pending.read_text(), "pending")

    def test_link_needs_explicit_cache_and_unambiguous_backend_ownership(self):
        path = self.vendor()
        args = ("link", "node@26.22.0", str(path))
        fallback = Path(self.env["HOME"]) / ".cache/mise"
        fallback.mkdir(parents=True)
        cache = self.env.pop("MISE_CACHE_DIR")
        self.assert_refused(*args)
        self.assertEqual(list(fallback.iterdir()), [])
        linked_cache = self.project / "cache"
        linked_cache.symlink_to(cache)
        self.env["MISE_CACHE_DIR"] = str(linked_cache)
        self.assert_refused(*args)
        self.env["MISE_CACHE_DIR"] = cache
        for name, record in (
            (".mise.backend", "node\\ngithub:org/demo\\n1\\n"),
            (".mise.backend.json", '{"short":"node","id":"github:org/demo"}'),
        ):
            owner = self.installs / "node" / name
            owner.write_text(record)
            self.assert_refused(*args)
            self.assertEqual(owner.read_text(), record)
            owner.unlink()
        self.assertEqual(list(Path(cache).iterdir()), [])
        self.assertFalse(os.path.lexists(self.installs / "node/26.22.0"))

    def test_chdir_affects_environment_path_tools_but_not_explicit_cli_paths(self):
        vendor = self.local_tools()
        nested = self.project / "sub/vendor/bin"
        nested.mkdir(parents=True)
        script(nested / "child-only", ECHO)
        (nested / "node").symlink_to("child-only")
        self.config.write_text('[tasks.demo]\nrun = "child-only task"\n')
        self.env["MISEBLOOD_TOOL_NODE"] = "path:./vendor"
        root = ("-C", "sub")
        self.assertEqual(self.compare(*root, "where", "node"), f"{nested.parent}\n")
        self.assertEqual(self.compare(*root, "which", "node"), f"{nested}/node\n")
        self.compare(*root, "current", "node")
        self.compare(*root, "bin-paths")
        self.compare(*root, "env", "--paths")
        self.compare(*root, "exec", "--", "child-only", "ok")
        self.assertEqual(self.compare(*root, "run", "-q", "demo"), "task\n")
        spec = "node@path:./vendor"
        self.assertEqual(self.compare(*root, "where", spec), f"{vendor}\n")
        self.compare(*root, "which", "vendor-only", "--tool", spec)
        self.compare(*root, "exec", spec, "--", "vendor-only", "ok")

    def test_link_rejects_untrusted_and_stale_executables_before_any_write(self):
        vendor = self.local_tools()
        outside = self.project.with_name("outside")
        outside.mkdir()
        script(outside / "node", ECHO)
        filtered = vendor / ".mise-bins"
        filtered.mkdir()
        (filtered / "node").symlink_to("../bin/node")
        args = ("link", "node@26.22.0", "./vendor")
        slot = self.installs / "node/26.22.0"
        cache = Path(self.env["MISE_CACHE_DIR"])
        for program, target in (
            (vendor / "bin/node", outside / "node"),
            (filtered / "node", outside / "node"),
            (filtered / "node", vendor / "bin/missing"),
        ):
            with self.subTest(program=program, target=target):
                original = program.readlink()
                program.unlink()
                program.symlink_to(target)
                self.assert_refused(*args)
                self.assertFalse(os.path.lexists(slot))
                self.assertEqual(list(cache.iterdir()), [])
                self.assertEqual(program.readlink(), target)
                program.unlink()
                program.symlink_to(original)

    def test_link_rechecks_executables_after_registration_even_through_alias(self):
        vendor = self.local_tools()
        args = ("link", "node@26.22.0", "./vendor")
        self.config.write_text(
            '[tools]\nnode = "26"\n[tasks.demo]\nrun = "node unsafe"\n'
        )
        result = self.invoke(self.blood, *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        slot = self.installs / "node/26.22.0"
        (slot.parent / "26").symlink_to("./26.22.0")
        self.compare("which", "node")
        outside = self.project.with_name("outside")
        outside.mkdir()
        script(outside / "node", ECHO)
        program = vendor / "bin/node"
        program.unlink()
        program.symlink_to(outside / "node")
        self.env["MISEBLOOD_FALLBACK"] = str(self.rust)
        self.assert_refused(*args)
        self.assert_refused("which", "node")
        self.assert_refused("bin-paths")
        self.assert_refused("exec", "--", "node", "unsafe")
        self.assert_refused("run", "--skip-tools", "-q", "demo")
        self.assertEqual(slot.readlink(), vendor)
        self.assertEqual(program.readlink(), outside / "node")
        self.config.write_text('[tools]\nnode = "system"\n')
        self.assert_refused("which", "node", "--tool=node@26.22.0")
        self.assert_refused("exec", "node@26.22.0", "--", "node", "unsafe")
        self.config.write_text('[tools]\nnode = "26.22.0"\n')
        self.env["MISE_TRUSTED_CONFIG_PATHS"] += os.pathsep + str(outside)
        self.assertEqual(self.compare("exec", "--", "node", "ok"), "ok\n")

    def test_link_requires_owned_directories_and_a_protected_lockfile(self):
        path = self.vendor()
        args = ("link", "node@26.22.0", str(path))
        cache = Path(self.env["MISE_CACHE_DIR"])
        data = Path(self.env["MISE_DATA_DIR"])
        locks = cache / "lockfiles"
        locks.mkdir()
        slot = self.installs / "node/26.22.0"
        for directory in (data, cache, locks, self.installs, slot.parent):
            with self.subTest(directory=directory):
                mode = directory.stat().st_mode
                directory.chmod(0o777)
                try:
                    self.assert_refused(*args)
                    self.assertFalse(slot.is_symlink())
                finally:
                    directory.chmod(mode)
        (lock,) = locks.iterdir()
        lock.chmod(0o666)
        self.assert_refused(*args)
        self.assertFalse(slot.is_symlink())
        lock.chmod(0o600)
        self.assertEqual(self.invoke(self.blood, *args).returncode, 0)
        self.assertEqual(slot.readlink(), path)

    def test_project_path_directory_link_needs_separate_approval(self):
        outside = self.project.with_name("outside")
        outside.mkdir()
        script(outside / "fixture-path", ECHO)
        (self.project / "bin").symlink_to(outside)
        self.config.write_text('[env]\n_.path=["bin"]\n')
        self.assert_refused("exec", "--", "fixture-path", "outside")
        self.assert_refused("hook-env", "-s", "bash", "--_snapshot")
        self.env["MISE_TRUSTED_CONFIG_PATHS"] += f":{outside}"
        approved = self.invoke(self.blood, "exec", "--", "fixture-path", "ok")
        self.assertEqual(approved.returncode, 0, approved.stderr)
        self.assertEqual(approved.stdout, "ok\n")

    def test_link_honors_the_original_version_lock(self):
        # Rust derives its lock name from the cache and version, independent
        # of the installation root. Hold its actual files across a second store.
        path = self.vendor()
        args = ("link", "node@26.22.0", str(path))
        original = self.invoke(self.rust, *args)
        self.assertEqual(original.returncode, 0, original.stderr)
        lock_dir = Path(self.env["MISE_CACHE_DIR"]) / "lockfiles"
        locks = set(lock_dir.iterdir())
        self.assertTrue(locks)
        second = self.project.with_name("second-data")
        second.mkdir()
        self.env["MISE_DATA_DIR"] = str(second)
        with ExitStack() as stack:
            for lock in locks:
                handle = stack.enter_context(lock.open("r+"))
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assert_refused(*args)
            self.assertEqual(set(lock_dir.iterdir()), locks)
            self.assertEqual(list(second.iterdir()), [])
        result = self.invoke(self.blood, *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((second / "installs/node/26.22.0").readlink(), path)
        self.assertEqual(set(lock_dir.iterdir()), locks)


if __name__ == "__main__":
    unittest.main()
