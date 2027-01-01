#!/usr/bin/env python3
"""Run reviewed repository mise config with isolated project tool state."""

from __future__ import annotations

import json
import os
import secrets
import shutil
import stat
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path


def _project_config(root: Path, namespace: str, text: str) -> None:
    """Publish a complete config without following checkout-local links."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    with ExitStack() as handles:
        directory = os.open(root, flags)
        handles.callback(os.close, directory)
        for name in (".repo-state", namespace, "config"):
            try:
                os.mkdir(name, 0o700, dir_fd=directory)
            except FileExistsError:
                pass
            directory = os.open(name, flags, dir_fd=directory)
            handles.callback(os.close, directory)

        filename = "config.toml"
        try:
            info = os.stat(filename, dir_fd=directory, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError("expected a regular config file without extra links")

        pending = f".config-{secrets.token_hex(12)}.tmp"
        fd = os.open(
            pending,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            0o600,
            dir_fd=directory,
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as file:
                file.write(text)
            os.replace(pending, filename, src_dir_fd=directory, dst_dir_fd=directory)
        except BaseException:
            os.unlink(pending, dir_fd=directory)
            raise


def environment(
    root: Path, inherited: dict[str, str], *, blood: bool = False
) -> dict[str, str]:
    namespace = "miseblood" if blood else "mise"
    state = root / ".repo-state" / namespace
    config = state / "config"
    original = Path(
        inherited.get(
            "MISE_CONFIG_DIR",
            str(
                Path(inherited.get("XDG_CONFIG_HOME", str(Path.home() / ".config")))
                / "mise"
            ),
        )
    )
    temporary = config / "config.toml"
    _project_config(
        root,
        namespace,
        "[task_config]\nincludes = []\n[settings]\ntask.disable_paths = ["
        + json.dumps(str(original / "tasks"))
        + "]\n",
    )
    env = dict(inherited)
    for name in (
        "MISEBLOOD_EXE",
        "MISE_CONFIG_FILE",
        "MISE_ENV",
        "MISE_PROFILE",
        "MISE_ENVIRONMENT",
        "__MISE_ENV_GIVEN",
        "__MISE_ENV_SELECTED",
        "MISE_GLOBAL_CONFIG_ROOT",
        "MISE_INSTALL_STORE_DIR",
        "MISE_PLUGINS_DIR",
        "MISE_OVERRIDE_CONFIG_FILENAMES",
        "MISE_OVERRIDE_TOOL_VERSIONS_FILENAMES",
    ):
        env.pop(name, None)
    for name, path in {
        "MISE_CONFIG_DIR": config,
        "MISE_GLOBAL_CONFIG_FILE": temporary,
        "MISE_SYSTEM_CONFIG_FILE": temporary,
        "MISE_CEILING_PATHS": root.parent,
        "UV_CACHE_DIR": state / "uv-cache",
    }.items():
        env[name] = str(path)
    env["MISE_TRUSTED_CONFIG_PATHS"] = str(root) + os.pathsep + str(config)
    # Isolate each runner and its child processes from ambient settings.
    for name in (
        "USE_MISE_DIRS",
        "CONFIG_FILE",
        "GLOBAL_CONFIG_ROOT",
        "SYSTEM_CONFIG_DIR",
        "SYSTEM_DIR",
    ):
        env.pop(f"MISEBLOOD_{name}", None)
    for name in (
        "CONFIG_DIR",
        "GLOBAL_CONFIG_FILE",
        "SYSTEM_CONFIG_FILE",
        "CEILING_PATHS",
        "TRUSTED_CONFIG_PATHS",
    ):
        env[f"MISEBLOOD_{name}"] = env[f"MISE_{name}"]
    # A nested call to the other CLI must never reuse this runner's tools,
    # shims or state. Keep both stores in their own checkout-local directories.
    for prefix in ("MISE", "MISEBLOOD"):
        store = root / ".repo-state" / prefix.lower()
        for suffix in ("data", "cache", "state"):
            env[f"{prefix}_{suffix.upper()}_DIR"] = str(store / suffix)
        env[f"{prefix}_DOWNLOADS_DIR"] = str(store / "data/downloads")
    for suffix in ("installs", "shims"):
        env[f"MISE_{suffix.upper()}_DIR"] = str(root / ".repo-state/mise/data" / suffix)
        env.pop(f"MISEBLOOD_{suffix.upper()}_DIR", None)
    return env


def project_command(root: Path, argv: list[str]) -> list[str]:
    """Select the runner explicitly. Never change PATH or retry with another CLI."""
    if argv[:1] == ["--blood"]:
        binary = root / "build" / "miseblood"
        if (
            binary.parent.is_symlink()
            or binary.is_symlink()
            or not binary.is_file()
            or not os.access(binary, os.X_OK)
        ):
            raise SystemExit(
                "Expected a local build/miseblood executable. "
                "Run python3 scripts/blood_cli.py build first."
            )
        return [str(binary), *argv[1:]]
    mise = shutil.which("mise")
    if mise is None:
        raise SystemExit("mise is required; install it from the official source")
    return [mise, *argv]


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    return subprocess.run(
        project_command(root, sys.argv[1:]),
        cwd=root,
        env=environment(root, dict(os.environ), blood=sys.argv[1:2] == ["--blood"]),
        check=False,
    ).returncode


if __name__ == "__main__":
    raise SystemExit(main())
