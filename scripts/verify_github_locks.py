#!/usr/bin/env python3
"""Recheck the reviewed public GitHub release catalog without running binaries."""

import argparse
import hashlib
import re
from collections import Counter
from pathlib import Path

from scripts.verify_python_builds import gh

SOURCE = Path(__file__).resolve().parents[1] / "native/tools/github_catalog.blood"
# Repository, tag, expected signing workflow. An empty workflow indicates a
# checksum-only release. Keep the vendor's spelling of each published tag.
RELEASES = (
    ("astral-sh/ruff", "0.17.4", "release.yml"),
    ("astral-sh/ruff", "0.17.8", "release.yml"),
    ("astral-sh/uv", "0.14.0", "release.yml"),
    ("casey/just", "1.55.1", ""),
    ("casey/just", "1.60.0", ""),
    ("gitleaks/gitleaks", "v8.30.1", ""),
    ("golangci/golangci-lint", "v2.14.0", "release.yml"),
    ("golangci/golangci-lint", "v2.16.0", "release.yml"),
    ("jdx/jactionlint", "v2.7.2", "release.yaml"),
    ("mitsuhiko/gh-issue-sync", "v0.3.0", ""),
    ("rhysd/actionlint", "v1.7.12", "release.yaml"),
    ("rvben/rumdl", "v0.4.5", "release.yml"),
    ("tamasfe/taplo", "0.10.0", ""),
    ("zizmorcore/zizmor", "v1.34.0", "release-binaries.yml"),
)
TARGETS = (
    "linux-arm64",
    "linux-x64",
    "macos-arm64",
    "macos-x64",
    "windows-arm64",
    "windows-x64",
)
MUSL = ("linux-arm64-musl", "linux-x64-musl")


def archive(repo, tag, platform):
    """Select one known archive layout, without matching partial filenames."""
    tool = repo.split("/")[1]
    os_name, arch, *suffix = platform.split("-")
    os_name = "darwin" if os_name == "macos" else os_name
    windows = os_name == "windows"
    ext = "zip" if windows else "tar.gz"
    machine = "x86_64" if arch == "x64" else "aarch64"
    go_arch = "amd64" if arch == "x64" else "arm64"
    version = tag.removeprefix("v")
    if tool == "gh-issue-sync":
        return f"{tool}-{os_name}-{go_arch}" + (".exe" if windows else "")
    if tool == "taplo":
        return f"{tool}-{os_name}-{machine}" + (".zip" if windows else ".gz")
    if tool == "golangci-lint":
        return f"{tool}-{version}-{os_name}-{go_arch}.{ext}"
    if tool in {"actionlint", "jactionlint", "gitleaks"}:
        cpu = arch if tool == "gitleaks" else go_arch
        return f"{tool}_{version}_{os_name}_{cpu}.{ext}"
    base = "apple-darwin" if os_name == "darwin" else "pc-windows-msvc"
    if os_name == "linux":
        base = "unknown-linux-musl" if suffix or tool == "just" else "unknown-linux-gnu"
    prefix = f"{tool}-{tag}" if tool in {"just", "rumdl"} else tool
    return f"{prefix}-{machine}-{base}.{ext}"


def target_list(repo):
    targets = list(TARGETS)
    if repo == "mitsuhiko/gh-issue-sync":
        targets.remove("macos-x64")
    if repo in ("rvben/rumdl", "zizmorcore/zizmor"):
        targets.remove("windows-arm64")
    if repo in ("astral-sh/ruff", "astral-sh/uv", "rvben/rumdl", "casey/just"):
        targets.extend(MUSL)
    return sorted(targets)


def local_sha(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"expected local archive {path}")
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def check_subject(results, filename, sha):
    for result in results:
        rows = result["verificationResult"]["statement"]["subject"]
        matches = [
            r for r in rows if r["name"] == filename or r["digest"].get("sha256") == sha
        ]
        if (
            len(matches) == 1
            and matches[0]["name"] == filename
            and matches[0]["digest"].get("sha256") == sha
        ):
            return
    raise ValueError(f"missing or ambiguous signed subject for {filename}")


def checksum_manifest(directory, repo, tag, assets):
    if repo == "casey/just":
        name = "SHA256SUMS"
    elif repo == "gitleaks/gitleaks":
        name = f"gitleaks_{tag.removeprefix('v')}_checksums.txt"
    else:
        return None
    path = directory / name
    if assets[name]["digest"] != "sha256:" + local_sha(path):
        raise ValueError(f"unexpected checksum list for {repo}")
    entries = [line.split() for line in path.read_text().splitlines()]
    if not all(len(row) == 2 for row in entries) or any(
        n > 1 for n in Counter(row[1] for row in entries).values()
    ):
        raise ValueError(f"invalid checksum list for {repo}")
    return {file: sha for sha, file in entries}


def release_rows(root, repo, tag, workflow):
    directory = root / repo / tag
    release = gh("api", f"repos/{repo}/releases/tags/{tag}")
    # The jactionlint project was renamed after this release.
    published = "jdx/arbitre" if repo == "jdx/jactionlint" else repo
    if (
        release["tag_name"] != tag
        or release["draft"]
        or release["prerelease"]
        or release["html_url"] != f"https://github.com/{published}/releases/tag/{tag}"
    ):
        raise ValueError(f"unexpected release for {repo} {tag}")
    assets = {asset["name"]: asset for asset in release["assets"]}
    if len(assets) != len(release["assets"]):
        raise ValueError(f"duplicate assets for {repo} {tag}")
    host = directory / archive(repo, tag, "linux-x64")
    host_sha = local_sha(host)
    signed = []
    if workflow:
        signed = gh(
            "attestation",
            "verify",
            str(host.resolve()),
            "--repo",
            repo,
            "--signer-workflow",
            f"{repo}/.github/workflows/{workflow}",
            "--format",
            "json",
        )
        check_subject(signed, host.name, host_sha)
    sums = checksum_manifest(directory, repo, tag, assets)
    for key in target_list(repo):
        filename = archive(repo, tag, key)
        item = assets[filename]
        artifact_id = item["id"]
        if (
            not isinstance(artifact_id, int)
            or artifact_id <= 0
            or item["url"]
            != f"https://api.github.com/repos/{published}/releases/assets/{artifact_id}"
            or item["browser_download_url"]
            != f"https://github.com/{published}/releases/download/{tag}/{filename}"
        ):
            raise ValueError(f"unexpected asset identity for {filename}")
        digest = item["digest"]
        if digest is None and repo == "tamasfe/taplo":
            # This older release predates GitHub's asset digest field.
            digest = "sha256:" + local_sha(directory / filename)
        if not digest or not re.fullmatch("sha256:[0-9a-f]{64}", digest):
            raise ValueError(f"missing publisher digest for {filename}")
        sha = digest[7:]
        if (key == "linux-x64" and host_sha != sha) or (
            sums is not None and sums.get(filename) != sha
        ):
            raise ValueError(f"checksum mismatch for {filename}")
        if workflow:
            check_subject(signed, filename, sha)
        yield "|".join(
            (
                repo,
                tag.removeprefix("v"),
                key,
                tag,
                filename,
                str(artifact_id),
                sha,
                workflow,
            )
        )


def render(root):
    rows = [row for recipe in RELEASES for row in release_rows(root, *recipe)]
    return (
        "namespace mbl.tools\n\n"
        "// Generated by scripts/verify_github_locks.py from public release metadata.\n"
        "// Repo, version, platform, tag, file, asset id, SHA-256, workflow.\n"
        'priv const GITHUB_LOCK_CATALOG: str = """\n' + "\n".join(rows) + '\n"""\n'
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "directory", type=Path, help="reviewed files under OWNER/REPOSITORY/TAG/"
    )
    parser.add_argument(
        "--write", action="store_true", help="replace the catalog after all checks pass"
    )
    options = parser.parse_args()
    generated = render(options.directory)
    if options.write:
        SOURCE.write_text(generated, encoding="utf-8")
    elif SOURCE.read_text(encoding="utf-8") != generated:
        raise ValueError("publisher metadata differs from the reviewed release catalog")
    print(f"Verified {len(RELEASES)} releases")
