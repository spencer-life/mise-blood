#!/usr/bin/env python3
"""Generate Linux x64 discovery metadata from an unpacked mise v2026.12.19.

Run with Python 3.11+ and PyYAML 6.0.1 only when refreshing the snapshot.
Neither builds nor CLI use need Python, PyYAML, Rust or network access.
"""

import argparse
import hashlib
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "native/registry/snapshot.blood"
NOTICE = ROOT / "licenses/aqua-registry-LICENSE"
SOURCE = "0390ac454c75d81dcb838089254506834998da1c"
DIGEST = "65c9d8c78d5c4d3c859d52048053c50269978354651239869879e16a151be9f1"


def bin_names(package):
    """Collect destinations across installed variants, as in aqua-registry."""
    variants = []
    rule = package.get("version_constraint")
    if rule != "false":
        variants.append(package)
    if rule:
        variants.extend(package | v for v in package.get("version_overrides", []))
    names = set()
    for variant in variants:
        if variant.get("no_asset") == "true":
            continue
        for override in [{}, *variant.get("overrides", [])]:
            files = override.get("files") or variant.get("files")
            if not files:
                name = package.get("name") or override.get("repo_name")
                name = name or variant.get("repo_name", "")
                names.add(name.rsplit("/", 1)[-1])
                continue
            for item in files:
                target = item.get("link") or item["name"]
                name = target.replace("\\", "/").rsplit("/", 1)[-1]
                if name and "{{" not in name:
                    names.add(name.removesuffix(".exe").removesuffix(".EXE"))
    return sorted(names - {""})


def aqua_search(name, package):
    """Describe only runnable backends from the bundled Aqua catalog."""
    owner = package.get("repo_owner")
    repo = f"{owner}/{package['repo_name']}" if owner else ""
    effective = package
    disabled = package.get("version_constraint", "").strip() == "false"
    if disabled:
        for item in package.get("version_overrides", []):
            if item.get("version_constraint", "").strip() in ("", "true"):
                effective = package | item
                break
    for option in effective.get("overrides", []):
        if option.get("goos", "linux") != "linux":
            continue
        if (
            option.get("goarch", "amd64") != "amd64"
            or option.get("libc", "gnu") != "gnu"
        ):
            continue
        if option.get("envs") and not {
            "all",
            "linux",
            "amd64",
            "linux/amd64",
        }.intersection(option["envs"]):
            continue
        effective = effective | option
        break
    kind = effective.get("type")
    backend = ""
    if kind == "cargo":
        crate = effective.get("crate") or (
            name[10:] if name.startswith("crates.io/") else ""
        )
        if not crate:
            return None
        backend = "cargo:" + crate
    elif kind == "go_install":
        path = effective.get("path") or (
            f"github.com/{repo}" if repo and not disabled else ""
        )
        if not path:
            return None
        backend = "go:" + path
    elif kind == "go_build":
        return None
    if "{{" in backend or "}}" in backend:
        return None
    text = package.get("description", "")
    if "\n" in text:
        text = text.partition("\n")[0] + "..."
    row = "|".join([name, backend, repo if backend or repo != name else "", text])
    if '"""' in row or any(ord(ch) < 32 for ch in row):
        raise ValueError(f"Unexpected Aqua description for {name}")
    return row.replace("\\", "\\\\").replace("$", "$$")


def aqua_packages(path):
    import yaml

    # BaseLoader leaves scalars alone, including the repo name "on".
    loader = getattr(yaml, "CBaseLoader", yaml.BaseLoader)
    packages = yaml.load(path.read_bytes(), Loader=loader)["packages"]
    bins = {}
    search = []
    for package in packages:
        name = package.get("name")
        if not name and package.get("repo_owner"):
            name = package["repo_owner"] + "/" + package["repo_name"]
        name = name or package.get("path")
        if name:
            bins[name] = bin_names(package)
            if row := aqua_search(name, package):
                search.append(row)
            for alias in package.get("aliases", []):
                bins[alias["name"]] = bins[name]
    return bins, search


def row(name, tool, packages):
    backends = []
    options = [
        {"full": entry} if isinstance(entry, str) else entry
        for entry in tool["backends"]
    ]
    for entry in options:
        full = entry["full"]
        platforms = set(entry.get("platforms", []))
        if platforms and not platforms.intersection({"linux", "x64", "linux-x64"}):
            continue
        if full.startswith(("nix:", "spinel:")):
            continue
        if full.startswith("pipx:"):
            full = "pypi:" + full[5:]
        if full not in backends:
            backends.append(full)
    bins = tool.get("bins")
    first = options[0]["full"]
    if bins is None and first.startswith("aqua:"):
        bins = packages[first[5:]]
        if not bins:
            raise ValueError(f"No binary found for {name}")
    fields = [
        name,
        " ".join(backends),
        " ".join(bins or []),
        tool["description"],
        tool.get("url", ""),
        " ".join(tool.get("aliases", [])),
        tool["version_order"],
    ]
    for field in fields:
        if any(c in field for c in ("|", "$", "\\", "\n", "\r", '"""')):
            raise ValueError(f"Unsafe field in {name}")
    return "|".join(fields)


def render(upstream):
    files = sorted((upstream / "registry").glob("*.toml"))
    aqua = upstream / "vendor/aqua-registry"
    source = aqua / "registry.yml"
    notice = aqua / "LICENSE"
    license_file = upstream / "LICENSE"
    digest = hashlib.sha256()
    for path in [*files, source, notice, license_file]:
        digest.update(path.relative_to(upstream).as_posix().encode() + b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    if digest.hexdigest() != DIGEST:
        raise ValueError(f"Expected mise {SOURCE} and its vendored Aqua registry")
    if license_file.read_bytes() != (ROOT / "LICENSE").read_bytes():
        raise ValueError("Check the upstream MIT notice before regenerating")
    packages, search = aqua_packages(source)
    rows = {}
    for path in files:
        tool = tomllib.loads(path.read_text(encoding="utf-8"))
        body = row(path.stem, tool, packages)
        for key in [path.stem, *tool.get("aliases", [])]:
            if (
                key in rows
                or not key.isascii()
                or not key.replace("-", "").replace("_", "").replace(".", "").isalnum()
            ):
                raise ValueError(f"Unexpected or duplicate name {key}")
            rows[key] = key + "|" + body
    header = (
        "namespace mbl.registry\n\n"
        "// Generated by scripts/registry_snapshot.py from jdx/mise v2026.12.19.\n"
        f"// https://github.com/jdx/mise/tree/{SOURCE}/registry\n"
        "// MIT. See LICENSE and licenses/aqua-registry-LICENSE.\n"
        "// short|canonical|backends|bins|description|url|aliases|version order\n"
        'priv const ROWS: str = """\n'
    )
    registry = header + "\n".join(rows[key] for key in sorted(rows))
    # Preserve meaningful spaces without trailing whitespace in the source.
    fallback = "\n".join(
        row.rstrip(" ") + r"\x20" * (len(row) - len(row.rstrip(" "))) for row in search
    )
    data = (
        registry
        + '\n"""\n\n// Aqua id|backend override|repository override|description\n'
        + 'priv const AQUA: str = """\n'
        + fallback
        + '\n"""\n'
    )
    return data, notice.read_bytes()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("upstream", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    data, notice = render(args.upstream)
    for path, blob in [(OUTPUT, data.encode()), (NOTICE, notice)]:
        if args.check:
            if path.read_bytes() != blob:
                raise SystemExit(f"Out of date: {path}")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(blob)


if __name__ == "__main__":
    main()
