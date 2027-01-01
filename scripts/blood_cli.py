#!/usr/bin/env python3
"""Build the native CLI without installing a global toolchain or shim."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".repo-state"
NATIVE = ROOT / "native"
EXE = ROOT / "build/miseblood"
VERSION = "0.0.29"
ARCHIVE = f"blood-{VERSION}-linux-x86_64.tar.gz"
URL = f"https://github.com/anomalyco/blood/releases/download/v{VERSION}/{ARCHIVE}"
SHA256 = "9b79537d6096747979ea1d63d92a14aacd4a041ab8e1b4c6e8e74329ab421083"


def compiler() -> Path:
    if (platform.system(), platform.machine()) != ("Linux", "x86_64"):
        raise SystemExit("This port targets Linux x86-64 (including WSL2).")
    folder = STATE / f"blood-{VERSION}"
    if folder.is_symlink():
        raise SystemExit("Expected a local Blood compiler directory")
    if not folder.exists():
        with tempfile.TemporaryDirectory(dir=STATE) as location:
            archive = Path(location) / ARCHIVE
            subprocess.run(
                [
                    "curl",
                    "--disable",
                    "--proto-redir",
                    "=https",
                    "--proto",
                    "=https",
                    "--fail",
                    "--silent",
                    "--show-error",
                    "--location",
                    "--retry",
                    "2",
                    "--max-time",
                    "240",
                    "--output",
                    archive,
                    URL,
                ],
                check=True,
            )
            with archive.open("rb") as source:
                if hashlib.file_digest(source, "sha256").hexdigest() != SHA256:
                    raise SystemExit("Blood archive checksum mismatch")
            staged = Path(location) / "compiler"
            with tarfile.open(archive) as release:
                release.extractall(staged, filter="data")
            if not (staged / "std-store/sysroot.k2").is_file():
                raise SystemExit("Incomplete Blood standard library")
            staged.rename(folder)
    binary = folder / "blood"
    line = subprocess.check_output([binary, "--version"], text=True).strip()
    if not line.startswith(f"blood {VERSION} "):
        raise SystemExit(f"Expected blood {VERSION}, got {line}")
    print(line, flush=True)
    return binary


def native_tool(name: str) -> Path | None:
    # A mise shim inside the isolated tool store cannot see a host Conda tool.
    for directory in os.get_exec_path():
        path = Path(directory) / name
        if (
            path.is_absolute()
            and path.parent.name != "shims"
            and path.is_file()
            and os.access(path, os.X_OK)
        ):
            return path
    return None


def build_env(linker_dir: Path) -> dict[str, str]:
    env = os.environ.copy()
    env["XDG_CACHE_HOME"] = str(STATE / "cache")
    env.pop("BLOOD_DB", None)
    if not env.get("BLOOD_CC"):
        clang = native_tool("clang")
        if not clang:
            raise SystemExit("Install Clang 16+ or set BLOOD_CC to its absolute path")
        env["BLOOD_CC"] = str(clang)
    linker = native_tool("ld.lld")
    if linker:
        paths = [str(linker.parent), env["PATH"]]
        # Some Conda Linux libm scripts refer to a non-existent /lib64/libm.so.6
        # on Debian/Ubuntu. Prefer the native multiarch linker scripts there.
        multiarch = Path("/usr/lib/x86_64-linux-gnu")
        if (
            "conda" in str(linker)
            and not Path("/lib64/libm.so.6").exists()
            and (multiarch / "libm.so").is_file()
        ):
            wrapper = linker_dir / "ld.lld"
            wrapper.write_text(
                f'#!/bin/sh\nexec {shlex.quote(str(linker))} -L{multiarch} "$@"\n'
            )
            wrapper.chmod(0o700)
            paths.insert(0, str(wrapper.parent))
        env["PATH"] = os.pathsep.join(paths)
    return env


def package(exe: Path, compiler_dir: Path, destination: Path) -> Path:
    """Bundle the CLI, quickstart, example, Codex skill and required notices."""
    if exe.is_symlink() or not exe.is_file() or compiler_dir.is_symlink():
        raise ValueError("Expected regular build inputs")
    line = subprocess.check_output(
        [exe, "--version"], text=True, env={"PATH": "/usr/bin:/bin"}
    )
    match = re.fullmatch(r"miseblood (\d+\.\d+\.\d+) \([^\n]+\)\n", line)
    if not match:
        raise ValueError("Unexpected miseblood release label")
    name = f"miseblood-{match[1]}-linux-x86_64"
    files = {
        "miseblood": exe,
        "README.md": ROOT / "docs/binary.md",
        "example/mise.toml": ROOT / "examples/hello/mise.toml",
        "skills/miseblood/SKILL.md": ROOT / "skills/miseblood/SKILL.md",
        "skills/miseblood/agents/openai.yaml": ROOT
        / "skills/miseblood/agents/openai.yaml",
        "LICENSE": ROOT / "LICENSE",
        "licenses/aqua-registry-LICENSE": ROOT / "licenses/aqua-registry-LICENSE",
    }
    for notice in ("LICENSE", "THIRD-PARTY-NOTICES.md", "UNICODE-LICENSE.txt"):
        files[f"licenses/blood/{notice}"] = compiler_dir / notice

    dest = destination / f"{name}.tar.gz"
    with tempfile.TemporaryDirectory(dir=destination) as tmp:
        staged = Path(tmp) / dest.name
        with (
            staged.open("xb") as raw,
            gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz,
            tarfile.open(fileobj=gz, mode="w", format=tarfile.USTAR_FORMAT) as out,
        ):
            for relative, source in files.items():
                if source.is_symlink() or not source.is_file():
                    raise ValueError(f"Invalid package input for {relative}")
                with source.open("rb") as stream:
                    item = tarfile.TarInfo(f"{name}/{relative}")
                    item.size = os.fstat(stream.fileno()).st_size
                    item.mode = 0o755 if relative == "miseblood" else 0o644
                    out.addfile(item, stream)
        with staged.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        checksum = staged.with_suffix(".gz.sha256")
        checksum.write_text(f"{digest}  {dest.name}\n", encoding="ascii")
        staged.replace(dest)
        checksum.replace(destination / checksum.name)
    return dest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=("setup", "build", "package", "check", "test", "ci")
    )
    args = parser.parse_args()
    if STATE.is_symlink() or EXE.parent.is_symlink() or EXE.is_symlink():
        raise SystemExit("Expected local build and state directories without links")
    STATE.mkdir(exist_ok=True)
    binary = compiler()
    with tempfile.TemporaryDirectory(dir=STATE) as tmp:
        run(args, binary, build_env(Path(tmp)))


def run(args: argparse.Namespace, binary: Path, env: dict[str, str]) -> None:
    def blood(*argv: str | Path) -> None:
        subprocess.run([binary, *argv], cwd=NATIVE, env=env, check=True)

    # Verify the existing lock even on a warm checkout. Never auto-update it.
    lock = NATIVE / "package.lock"
    original = lock.read_bytes()
    blood("pkg", "fetch")
    if lock.read_bytes() != original:
        raise SystemExit("Unexpected Blood lockfile change")
    if args.action in ("check", "ci"):
        blood("--frozen", "check")
        blood("--frozen", "lint")
    if args.action in ("test", "ci"):
        blood("--frozen", "test", "--release")
    if args.action in ("build", "package", "test", "ci"):
        EXE.parent.mkdir(exist_ok=True)
        blood("--frozen", "build", "-o", EXE)
        print(EXE, flush=True)
    if args.action == "package":
        print(package(EXE, binary.parent, EXE.parent), flush=True)
    if args.action in ("test", "ci"):
        before = shutil.which("mise")
        if not before:
            raise SystemExit("Rust mise is required for compatibility tests")
        env["MISEBLOOD_BIN"] = str(EXE)
        env["MISE_ORIGINAL_BIN"] = before
        for command in [
            ["-m", "unittest", "discover", "-s", "integration", "-v"],
            ["-m", "unittest", "discover", "-s", "bench", "-v"],
            [
                "bench/compare.py",
                "--before",
                before,
                "--after",
                EXE,
                "--check-only",
                "--repository",
                "--local-install",
            ],
        ]:
            subprocess.run([sys.executable, *command], cwd=ROOT, env=env, check=True)


if __name__ == "__main__":
    main()
