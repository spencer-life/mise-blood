"""One missing synthetic executable, one locked TAR, no external release."""

import hashlib
import io
import json
import stat
import tarfile
import tomllib
from functools import cache

from workloads import Case, expect

CASE = Case(
    "install-archive",
    "empty",
    ("install", "--locked", "-q"),
    "fresh install from one cached TAR, verify bytes, links, lookup and execution",
    first_use=True,
)
NAME = "benchtool"
TOOL = f"github:example/{NAME}"
VERSION = "1.2.3"
FILE = f"{NAME}.tar"
URL = f"https://github.com/example/{NAME}/releases/download/v{VERSION}/{FILE}"
PROGRAM = b"#!/bin/sh\nprintf 'fixture:%s\\n' \"$1\"\n"
DIGEST = "26717e8c1d943a9af2a6f040f5f211cd5815a733e2abffeae640274c91d442fe"
# BLAKE3 labels for the TAR and URL in mise 2026.12.19's downloads-cas.
# Only the SHA-256 in the lockfile establishes the expected archive bytes.
BLOB = "47f2e72c3e9fb08b0ecf7bb99e3cc25e42dcf55deaac49d9204809b6b6489fb6"
BAD_BLOB = "703b032e15f56b8d0fe15d854f59b60d318f7c44aa44ce22bda302ce55b4a36b"
URL_HASH = "b7f7d7dcca081dbe3b15c4efedf8f8ad9a15f0ac681abd776e1215601bfbfe1f"
CONFIG = f'[tools]\n"{TOOL}" = "{VERSION}"\n'
LOCK = f"""lockfile_version = 3
[[tools."{TOOL}"]]
version = "{VERSION}"
backend = "{TOOL}"
specifiers = ["{VERSION}"]
[tools."{TOOL}"."platforms.linux-x64"]
url = "{URL}"
checksum = "sha256:{DIGEST}"
"""


def argv(family):
    return CASE.args + (("--archive", FILE) if family == "mise-blood" else ())


@cache
def archive():
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        entry = tarfile.TarInfo(f"bin/{NAME}")
        entry.mode, entry.size = 0o755, len(PROGRAM)
        tar.addfile(entry, io.BytesIO(PROGRAM))
        # Keep Rust from flattening a single top-level directory.
        directory = tarfile.TarInfo("lib/")
        directory.mode, directory.type = 0o755, tarfile.DIRTYPE
        tar.addfile(directory)
    data = buf.getvalue()
    expect(hashlib.sha256(data).hexdigest(), DIGEST)
    return data


def prepare(fixture, corrupt=False):
    expect(fixture.env["MISE_OFFLINE"], "1")
    expect(list((fixture.root / "data").iterdir()), [])
    project = fixture.project
    (project / "mise.toml").write_text(CONFIG)
    (project / "mise.lock").write_text(LOCK)
    data = archive()
    if corrupt:
        # A valid TAR whose executable differs by one byte.
        data = data.replace(b"fixture:", b"Fixture:")
    artifact = project / FILE
    artifact.write_bytes(data)
    cache_dir = fixture.root / "cache/downloads-cas"
    # Both variants have correct cache labels. Only the SHA-256 pin is
    # wrong for the negative control, so a cache miss is insufficient proof.
    label = BAD_BLOB if corrupt else BLOB
    blob = cache_dir / "blobs" / label / FILE
    pin = cache_dir / "pins/sha256" / f"{DIGEST}.json"
    blob.parent.mkdir(parents=True)
    pin.parent.mkdir(parents=True)
    blob.hardlink_to(artifact)
    pin.write_text(
        json.dumps({"blake3": label, "pinned_urls": [{"url_hash": URL_HASH}]})
    )


def check(binary, args, fixture, run, *, corrupt=False, rss=False):
    prepare(fixture, corrupt)
    out, err, sample = run(binary, args, fixture, rss=rss, expected_status=int(corrupt))
    project = fixture.project
    expect((project / "mise.toml").read_text(), CONFIG)
    expect((project / "mise.lock").read_text(), LOCK)
    expect(out, "")
    expect(list((fixture.root / "state").rglob("task-history")), [])
    data = fixture.root / "data"
    root = data / "installs/github-example-benchtool"
    slot = root / VERSION
    shims = list((data / "shims").glob("*"))
    native = "--archive" in args
    if corrupt:
        message = "checksum mismatch" if native else "offline mode is enabled"
        expect(message in err, True)
        if not native:
            # Rust removes an invalid pin before the offline fallback fails.
            pin = fixture.root / "cache/downloads-cas/pins/sha256" / f"{DIGEST}.json"
            expect(pin.exists(), False)
        expect(slot.exists() or slot.is_symlink() or bool(shims), False)
        return
    expect(err, "")
    expect((project / FILE).read_bytes(), archive())
    program = slot / "bin" / NAME
    for path in (data / "installs", root, slot, slot / "bin"):
        expect(stat.S_ISDIR(path.lstat().st_mode), True)
    expect(program.lstat().st_mode, stat.S_IFREG | 0o755)
    expect(program.read_bytes(), PROGRAM)
    receipt_name = ".mise-blood.toml" if native else ".mise-install-options.toml"
    files = sorted(
        p.relative_to(slot).as_posix()
        for p in slot.rglob("*")
        if p.is_symlink() or not p.is_dir()
    )
    expect(files, [receipt_name, f"bin/{NAME}"])
    aliases = sorted(p.name for p in root.iterdir() if p.is_symlink())
    expect(aliases, [] if native else ["1", "1.2", "latest"])
    for name in aliases:
        expect((root / name).resolve(strict=True), slot)
    expect(shims, [] if native else [data / "shims" / NAME])
    for link in shims:
        expect(link.is_symlink() and link.samefile(binary), True)
    if native:
        receipt = tomllib.loads((slot / ".mise-blood.toml").read_text())
        expect(
            receipt, {"short": TOOL, "full": TOOL, "version": VERSION, "sha256": DIGEST}
        )
    else:
        owner = tomllib.loads((root / ".mise.backend.toml").read_text())
        expect((owner["short"], owner["full"]), (TOOL, TOOL))
    out, err, _ = run(binary, ("which", NAME), fixture)
    expect((out, err), (f"{program}\n", ""))
    out, err, _ = run(binary, ("exec", "--", NAME, "check"), fixture)
    expect((out, err), ("fixture:check\n", ""))
    if not rss:
        sample.update(runtime_aliases=len(aliases), shim=bool(shims))
    return sample
