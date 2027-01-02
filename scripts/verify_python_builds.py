#!/usr/bin/env python3
"""Recheck the embedded CPython pins without executing downloaded code."""

import argparse
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

REPO = "astral-sh/python-build-standalone"
TAG = "20261215"
COMMIT = "e71e6429170678ded6b7c5033cb9a71254df6260"
SIGNER = f"https://github.com/{REPO}/.github/workflows/release.yml@refs/heads/main"
TARGET = "x86_64-unknown-linux-gnu-install_only_stripped"
BUILD = f"{TAG}T1428"
SOURCE = Path(__file__).resolve().parents[1] / "native/tools/python_builds.blood"
PLATFORM_SOURCE = SOURCE.with_name("lock_python.blood")
LOCK_TARGETS = (
    "aarch64-unknown-linux-gnu",
    "aarch64-unknown-linux-musl",
    "x86_64-unknown-linux-musl",
    "aarch64-apple-darwin",
    "x86_64-apple-darwin",
    "aarch64-pc-windows-msvc",
    "x86_64-pc-windows-msvc",
)
VERSIONS = ("3.11.18", "3.12.16", "3.13.18", "3.14.11", "3.15.3")


def pins():
    source = SOURCE.read_text(encoding="utf-8")
    entries = re.findall(
        r'^        "([0-9.]+)" => "([0-9a-f]{64})"$', source, flags=re.MULTILINE
    )
    if (
        tuple(v for v, _ in entries) != VERSIONS
        or f'const PYTHON_TAG: str = "{TAG}"' not in source
        or len({digest for _, digest in entries}) != len(VERSIONS)
    ):
        raise ValueError("unexpected release set, digest or tag")
    return entries


def gh(*args):
    return json.loads(
        subprocess.check_output(
            ["gh", *args],
            env=os.environ
            | {
                "GH_HOST": "github.com",
                "GH_PROMPT_DISABLED": "1",
                "GH_NO_UPDATE_NOTIFIER": "1",
            },
            timeout=120,
        )
    )


def check_subject(statements, version, digest, target=TARGET):
    expected = f"cpython-{version}-{target}-{BUILD}.tar.gz"
    for result in statements:
        statement = result["verificationResult"]["statement"]
        matches = [
            row
            for row in statement["subject"]
            if row["digest"].get("sha256") == digest or row["name"] == expected
        ]
        if (
            len(matches) == 1
            and matches[0]["name"] == expected
            and matches[0]["digest"].get("sha256") == digest
        ):
            return
    raise ValueError(f"missing or ambiguous signed subject for {version}")


def lock_pins():
    source = PLATFORM_SOURCE.read_text(encoding="utf-8")
    entries = re.findall(
        r'^        "([0-9.]+)/([a-z0-9_-]+)" => "([0-9a-f]{64})"$',
        source,
        flags=re.MULTILINE,
    )
    expected = [(v, key) for v in VERSIONS for key in LOCK_TARGETS]
    if [(v, key) for v, key, _ in entries] != expected or len(
        {digest for _, _, digest in entries}
    ) != len(expected):
        raise ValueError("unexpected cross-platform release set")
    return entries


def check_lock_builds(statements, assets):
    """Match each foreign target to the signed build and published release."""
    for version, triple, digest in lock_pins():
        target = f"{triple}-install_only_stripped"
        check_subject(statements[version], version, digest, target)
        file = f"cpython-{version}+{TAG}-{target}.tar.gz"
        matches = [a["digest"] for a in assets if a["name"] == file]
        if matches != [f"sha256:{digest}"]:
            raise ValueError(f"missing or ambiguous publisher digest for {file}")


def verify(directory):
    entries = pins()
    tag = gh("api", f"repos/{REPO}/git/ref/tags/{TAG}")["object"]
    if tag["type"] != "commit" or tag["sha"] != COMMIT:
        raise ValueError("publisher release tag changed")
    statements = {}
    for version, digest in entries:
        path = directory / f"cpython-{version}+{TAG}-{TARGET}.tar.gz"
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"expected the release archive {path.name}")
        with path.open("rb") as file:
            actual = hashlib.file_digest(file, "sha256").hexdigest()
        if actual != digest:
            raise ValueError(f"unexpected archive digest for {version}")
        # This release workflow ran on main at the exact commit tagged above.
        # The verified statement also needs to identify this version and target.
        results = gh(
            "attestation",
            "verify",
            str(path.resolve()),
            "--repo",
            REPO,
            "--source-ref",
            "refs/heads/main",
            "--source-digest",
            COMMIT,
            "--cert-identity",
            SIGNER,
            "--format",
            "json",
        )
        check_subject(results, version, actual)
        statements[version] = results
        print(f"Verified {path.name}")
    release = gh("api", f"repos/{REPO}/releases/tags/{TAG}")
    if release["tag_name"] != TAG:
        raise ValueError("unexpected publisher release tag")
    check_lock_builds(statements, release["assets"])
    print(f"Verified {len(lock_pins())} additional signed lockfile targets")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "directory", type=Path, help="local copies of the five archives"
    )
    verify(parser.parse_args().directory)
