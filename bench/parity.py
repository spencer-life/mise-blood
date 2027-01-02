"""Report Linux CLI discovery separately from verified, offline behavior."""

import argparse
import json
import re
import signal
import subprocess
import tempfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import compare
from workloads import CASES, DIRECT_PAYLOAD, Fixture, paired_env

WORD = re.compile(r"[-a-z0-9_]+")
COMMAND = re.compile(r"^( *)cmd ([-a-z0-9_]+)( .*) \{$")
FLAG = re.compile(r'^flag (?:"([^"]+)"|(\S+))')


@dataclass
class Spec:
    commands: set[str]
    aliases: dict[str, str]
    flags: dict[str, set[str]]


def public_spec(text: str) -> Spec:
    """Read command headers from the pinned CLI's indented usage export."""
    commands = {"help"}  # Built into the CLI, outside the generated command spec.
    aliases = {}
    flags = defaultdict(set)
    stack = []
    if text.count('#"""') != text.count('"""#'):
        raise ValueError("Incomplete multiline string in usage export")
    headers = re.sub(r'#""".*?"""#', '""', text, flags=re.DOTALL)
    for line in headers.splitlines():
        stripped = line.lstrip(" ")
        if not stripped or stripped.startswith("//"):
            continue
        indent = len(line) - len(stripped)
        while stack and indent <= stack[-1][0]:
            stack.pop()
        if stripped.startswith("cmd "):
            match = COMMAND.fullmatch(line)
            if not match or indent != 4 * len(stack):
                raise ValueError("Unexpected command layout in mise usage")
            _, name, metadata = match.groups()
            hidden = " hide=#true" in metadata or bool(stack and stack[-1][2])
            path = " ".join([*(row[1] for row in stack), name])
            stack.append((indent, name, hidden))
            if not hidden:
                commands.add(path)
            continue
        if not stack or stack[-1][2] or indent != stack[-1][0] + 4:
            continue
        if " hide=#true" in line:
            continue
        path = " ".join(row[1] for row in stack)
        if stripped.startswith("alias "):
            for name in stripped.split()[1:]:
                if WORD.fullmatch(name):
                    aliases[" ".join([*(row[1] for row in stack[:-1]), name])] = path
        if match := FLAG.match(stripped):
            for spelling in (match[1] or match[2]).split():
                if spelling.startswith("--") and spelling != "--help":
                    flags[path].add(spelling)
    if len(commands) == 1:
        raise ValueError("Empty or incomplete usage export")
    return Spec(commands, aliases, dict(flags))


def delta(expected, found):
    return {
        "total": len(expected),
        "advertised": len(expected & found),
        "missing": sorted(expected - found),
    }


def inventory(spec, metadata, complete):
    """Only count names that are actually advertised by the tested binary."""
    top = {cmd for cmd in spec.commands if " " not in cmd}
    available = set(metadata["commands"]) - set(metadata["aliases"])
    aliases = {key for key, target in spec.aliases.items() if " " not in key}
    correct = {a for a in aliases if metadata["aliases"].get(a) == spec.aliases[a]}
    children = spec.commands - top
    seen = set(available)
    for parent in sorted({path.rsplit(" ", 1)[0] for path in children}):
        if parent in seen:
            seen.update(f"{parent} {word}" for word in complete(parent + " "))
    flags, offered = set(), set()
    for verb in sorted(top & spec.flags.keys()):
        flags.update(f"{verb} {word}" for word in spec.flags[verb])
        if verb in available:
            offered.update(f"{verb} {word}" for word in complete(verb + " --"))
    return {
        "commands": delta(top, available),
        "aliases": delta(aliases, correct),
        "subcommands": delta(children, seen),
        "long_options": delta(flags, offered),
        "additional_names": sorted(available - top),
    }


def probe(binary, fixture, args, line=""):
    return subprocess.run(
        [binary, *args],
        env=paired_env(fixture.env),
        cwd=fixture.project,
        input=line,
        capture_output=True,
        check=True,
        text=True,
        timeout=15,
    ).stdout


def behavior(binary, directory, identity, full):
    """Run semantic checks, including file effects, in independent scratch roots."""
    cases = [case for case in CASES if case != DIRECT_PAYLOAD]
    cases.append(compare.local_install.CASE)
    if full:
        cases.append(compare.REPOSITORY)
    fixtures = compare.case_projects(directory, cases)
    if full:
        fixture = Fixture(directory / "repository", "empty")
        compare.repository.prepare(fixture)
        fixtures[compare.REPOSITORY.label] = fixture
    empty = fixtures["empty"]
    compare.describe(binary, empty)
    empty.install_args = compare.local_install.argv(identity["binary"])
    fixtures["shim-node"].shim_owner = identity["binary"]
    for fixture in fixtures.values():
        fixture.release = empty.release
    for label in ("status-json", "status-100"):
        fixtures[label].status_version = identity["version"].split()[-1]
    failed = []
    for case in cases:
        try:
            compare.measure(binary, case, fixtures, preflight=True)
        except compare.CHECK_FAILURES:
            # Sanitized public reports only contain synthetic fixture names.
            failed.append(case.label)
    return {"total": len(cases), "passed": len(cases) - len(failed), "failed": failed}


def report(before, after, directory, mode):
    result = {"schema_version": 1, "platform": "linux-x86_64"}
    a = Fixture(directory / "reference", "empty")
    b = Fixture(directory / "native", "empty")
    result["before"] = compare.describe(before, a)
    result["after"] = compare.describe(after, b)
    if (result["before"]["binary"], result["after"]["binary"]) != ("mise", "miseblood"):
        raise ValueError(
            "Expected mise as the reference and miseblood as the candidate"
        )
    spec = public_spec(probe(before, a, ["usage"]))
    metadata = json.loads(probe(after, b, ["capabilities", "--json"]))

    def complete(prefix):
        return probe(
            after,
            b,
            ["--complete-line", "bash", "--no-config"],
            "miseblood " + prefix,
        ).splitlines()

    result["discovery"] = inventory(spec, metadata, complete)
    if mode != "discovery":
        result["behavior"] = {
            side: behavior(binary, directory / side, result[side], mode == "full")
            for side, binary in (("before", before), ("after", after))
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, required=True)
    parser.add_argument("--after", type=Path, required=True)
    parser.add_argument(
        "--mode", choices=("discovery", "offline", "full"), default="offline"
    )
    parser.add_argument("--json", action="store_true")
    opts = parser.parse_args()
    signal.signal(signal.SIGALRM, compare.timeout)
    with tempfile.TemporaryDirectory(prefix="mb-parity-") as scratch:
        data = report(
            opts.before.resolve(), opts.after.resolve(), Path(scratch), opts.mode
        )
    if opts.json:
        print(json.dumps(data, indent=2, sort_keys=True))
    else:
        print(f"{data['before']['version']} and {data['after']['version']}")
        print("Discovery measures advertised names and completions only.")
        for key in ("commands", "aliases", "subcommands", "long_options"):
            row = data["discovery"][key]
            print(f"{key:<18} {row['advertised']:>4} / {row['total']}")
        missing = data["discovery"]["commands"]["missing"]
        if missing:
            print("Missing command names")
            print("  " + ", ".join(missing))
        for key, row in data.get("behavior", {}).items():
            print(f"{key} passed {row['passed']} of {row['total']} offline checks")
            if row["failed"]:
                print("  Failed " + ", ".join(row["failed"]))
    return int(any(row["failed"] for row in data.get("behavior", {}).values()))


if __name__ == "__main__":
    raise SystemExit(main())
