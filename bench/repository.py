"""Opt-in benchmark on a local snapshot of this repository's read-only task."""

import hashlib
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

from workloads import CheckError

REPO = Path(__file__).resolve().parents[1]
TASK = (
    "ruff format --check scripts tests bench integration",
    "taplo fmt --check mise.toml ruff.toml .rumdl.toml",
)
INPUTS = ("mise.toml", "mise.lock", ".rumdl.toml", "ruff.toml")
FOLDERS = ("scripts", "tests", "bench", "integration")


def digest_tree(root):
    parts = []
    for path in sorted(root.rglob("*")):
        if path.is_file() and ".ruff_cache" not in path.parts:
            parts.extend([str(path.relative_to(root)).encode(), path.read_bytes()])
    return hashlib.sha256(b"\0".join(parts)).hexdigest()


def prepare(fixture):
    """Use only tracked formatter inputs and this checkout's installed tools."""
    source = REPO / ".repo-state/mise/data/installs"
    if not source.is_dir():
        raise CheckError("Run python3 scripts/mise_project.py run setup first")
    project = fixture.project
    files = subprocess.check_output(
        [
            "git",
            "ls-files",
            "-z",
            "--",
            *INPUTS,
            ".mise/locks",
            *(f"{part}/*.py" for part in FOLDERS),
        ],
        cwd=REPO,
        stderr=subprocess.PIPE,
    )
    for entry in files.decode().split("\0"):
        if not entry:
            continue
        if (REPO / entry).is_symlink():
            raise CheckError("unexpected linked formatter input")
        dest = project / entry
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO / entry, dest)
    manifest = tomllib.loads((project / "mise.toml").read_text())
    task = dict(manifest["tasks"]["format:check"])
    task.pop("description", None)
    if task != {"run": list(TASK)} or manifest.keys() - {
        "min_version",
        "tool_config",
        "tools",
        "tasks",
        "task_templates",
    }:
        raise CheckError("Review the changed repository fixture before timing it")
    # Installations are read-only inputs. Runtime caches and user state are
    # isolated per side. No task runs against the developer's working tree.
    # The uv graph identity includes the absolute Python installation path.
    # Both implementations begin with empty, independent caches.
    fixture.env["MISE_INSTALLS_DIR"] = str(source)
    fixture.env["RUFF_CACHE_DIR"] = str(fixture.root / "ruff-cache")
    fixture.env["MISE_AUTO_INSTALL"] = "0"
    fixture.target_files = len(list(project.rglob("*.py")))
    fixture.fingerprint = digest_tree(project)


def verify_tools(fixture, binary, run):
    tools = tomllib.loads((fixture.project / "mise.toml").read_text())["tools"]
    fixture.formatters = {}
    for name, key in (("ruff", "aqua:astral-sh/ruff"), ("taplo", "aqua:tamasfe/taplo")):
        out, _, _ = run(binary, ("which", name), fixture)
        exe = Path(out.strip()).resolve(strict=True)
        slot = key.replace(":", "-").replace("/", "-")
        pin = tools[key]
        if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", pin):
            raise CheckError("expected a pinned formatter release")
        expected = REPO / ".repo-state/mise/data/installs" / slot / pin
        if not exe.is_relative_to(expected) or not exe.name.startswith(name):
            raise CheckError(f"expected pinned {name} in the project store")
        fixture.formatters[name] = (exe, pin)
    # A broken copy must fail, demonstrating both sides really run --check.
    bad = fixture.project / "bench/invalid_format.py"
    bad.write_text("item   =   1\n")
    try:
        stdout, stderr, _ = run(
            binary, ("run", "-q", "format:check"), fixture, expected_status=1
        )
        if bad.name not in stdout + stderr or bad.read_text() != "item   =   1\n":
            raise CheckError("formatter failed to diagnose or preserve the sentinel")
    finally:
        bad.unlink()


def tool_identities(fixture):
    identities = {}
    for name, (exe, pin) in fixture.formatters.items():
        with exe.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        identities[name] = {"version": pin, "sha256": digest}
    return identities


def revision():
    value = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=REPO, text=True, stderr=subprocess.PIPE
    ).strip()
    if not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", value):
        raise CheckError("expected a Git commit ID")
    return value


def verify_output(fixture, stdout, stderr):
    match = re.fullmatch(r"(\d+) files? already formatted\s*", stdout)
    if not match or int(match[1]) != fixture.target_files:
        raise CheckError("unexpected Ruff check result")
    if "total=3" not in stderr or "excluded=0" not in stderr:
        raise CheckError("expected Taplo to check all three inputs")
    if digest_tree(fixture.project) != fixture.fingerprint:
        raise CheckError("format check changed its inputs")
