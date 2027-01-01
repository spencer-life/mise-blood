#!/usr/bin/env python3
"""Cross-check byte-identical mise workloads with bbench 0.1.0 on Linux."""

import argparse
import hashlib
import json
import math
import os
import shutil
import signal
import sys
import tempfile
from pathlib import Path
from statistics import median

import compare
from workloads import CASES, Fixture, snapshot, validate

VERSION = "bbench 0.1.0"
NAMES = "registry-node registry search-jq list-500 hello vars current exec".split()
DIRECT = (
    "--shell none --verify --verify-hash sha256 --output pipe "
    "--order abba --name before --name after"
).split()
SELECTED = {c.label: c for c in CASES if c.label in NAMES}
SIDES = compare.SIDES


def fixture(root, kind):
    f = Fixture(root, kind)
    f.env.update(BLOOD_SHIM_OFF="1", MISE_TASK_HISTORY="0")
    return f


def output_digest(case, binaries, f):
    outputs = []
    for binary in binaries:
        out, err, _ = compare.run(binary, case.args, f)
        try:
            validate(case.name, f, out, err)
        except (ValueError, TypeError, KeyError, IndexError):
            raise ValueError("output failed the fixture checks") from None
        if err:
            raise ValueError("unexpected CLI diagnostics")
        outputs.append(out.encode())
    if outputs[0] != outputs[1]:
        raise ValueError("stdout differs")
    return hashlib.sha256(outputs[0]).hexdigest()


def checked_results(report, commands, digest, runs, warmup):
    # Export only verified timings. bbench's own JSON includes paths and host data.
    config = report["config"]
    expected = {
        "runs": runs,
        "warmup": warmup,
        "order": "ABBA",
        "shell": "none",
        "verify": True,
        "verify_sort": False,
        "ignore_failure": False,
        "parity_hash": "sha256",
    }
    if (
        report["schema"] != "bbench.v1"
        or report["version"] != VERSION
        or any(config[k] != v for k, v in expected.items())
        or not report["parity_checked"]
        or not report["parity_ok"]
    ):
        raise ValueError("bbench settings or parity check failed")
    result = {"stdout_sha256": digest}
    for i, (side, row) in enumerate(zip(SIDES, report["results"], strict=True)):
        p = row["parity"]
        if (
            row["name"] != side
            or row["command"] != commands[i]
            or row["disqualified"]
            or p["status"] != ("BASELINE" if i == 0 else "PASS")
            or not p["checked"]
            or not p["matches_baseline"]
            or p["exit_code"] != 0
            or p["sorted"]
            or p["parity_hash"] != "sha256"
            or p["digest"] != digest
        ):
            raise ValueError("unexpected command, status or stdout digest")
        times = []
        for n, sample in enumerate(row["samples"]):
            wall = sample["wall_ns"]
            if (
                sample["round"] != n
                or sample["seq"] != 2 * n + (n + i) % 2
                or sample["exit_code"] != 0
                or type(wall) is not int
                or wall <= 0
            ):
                raise ValueError("invalid bbench sample or launch order")
            times.append(wall)
        seconds = row["stats"]["median_s"]
        if len(times) != runs or not math.isclose(seconds, median(times) / 1e9):
            raise ValueError("inconsistent bbench sample count or median")
        result[side] = {"wall_ns": times, "median_ms": seconds * 1000}
    result["ratio"] = result["before"]["median_ms"] / result["after"]["median_ms"]
    return result


def measure(case, runner, binaries, f, runs, warmup):
    original = snapshot(f)
    digest = output_digest(case, binaries, f)
    # Private binary paths and the fixed case arguments are single words.
    # No wrapper, prepare or cleanup command is passed to bbench.
    commands = [" ".join((str(exe), *case.args)) for exe in binaries]
    private = f.root / "bbench.json"
    args = (*DIRECT, "--runs", str(runs), "--warmup", str(warmup))
    args += ("--json", str(private), "--", *commands)
    _, err, _ = compare.run(runner, args, f)
    if err or output_digest(case, binaries, f) != digest:
        raise ValueError("bbench emitted diagnostics or CLI output changed")
    if snapshot(f) != original or any((f.root / "state/task-history").rglob("*.json")):
        raise ValueError("fixture changed or task history was written")
    return checked_results(
        json.loads(private.read_text()), commands, digest, runs, warmup
    )


def summary(data):
    lines = [
        "# bbench cross-check",
        "",
        f"{VERSION} compared {data['before']['version']} and "
        f"{data['after']['version']} using direct launches. "
        f"The run included {data['warmup']} warmup and {data['runs']} measured rounds.",
        "Each case used ABBA order, piped output and SHA-256 stdout verification. "
        "Task history was disabled. These exploratory ratios divide the before "
        "median by the after median.",
        "",
        "| Case | Before (ms) | After (ms) | Ratio |",
        "| --- | ---: | ---: | ---: |",
    ]
    for name, case in data["cases"].items():
        b, a = (case[side]["median_ms"] for side in SIDES)
        lines.append(f"| `{name}` | {b:.3f} | {a:.3f} | {case['ratio']:.2f}× |")
    return "\n".join(lines) + "\n"


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for side in SIDES:
        parser.add_argument(f"--{side}", required=True, type=Path)
    parser.add_argument("--case", action="append", choices=NAMES)
    parser.add_argument("--runs", type=int, default=60)
    parser.add_argument("--warmup", type=int, default=8)
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--out", type=Path)
    opts = parser.parse_args()
    sources = (opts.before, opts.after)
    if not all(
        p.is_absolute() and p.is_file() and os.access(p, os.X_OK) for p in sources
    ):
        parser.error("provide absolute paths to trusted standalone executables")
    if opts.check_only:
        opts.runs, opts.warmup = 1, 0
    elif not opts.out or opts.out.exists():
        parser.error("provide a new --out directory")
    if not 1 <= opts.runs <= 500 or not 0 <= opts.warmup <= 100:
        parser.error("use 1–500 rounds and 0–100 warmups")
    found = shutil.which("bbench")
    if not found:
        parser.error(f"this optional comparison requires {VERSION} on PATH")
    runner = Path(found).resolve()
    signal.signal(signal.SIGALRM, compare.timeout)
    data = {
        "runner": VERSION,
        "runner_sha256": sha256(runner),
        "order": "ABBA",
        "runs": opts.runs,
        "warmup": opts.warmup,
        "cases": {},
    }
    with tempfile.TemporaryDirectory(prefix="mise-bbench-", dir="/tmp") as tmp:
        root = Path(tmp)
        empty = fixture(root / "empty", "empty")
        out, err, _ = compare.run(runner, ("--version",), empty)
        if out.strip() != VERSION or err:
            parser.error(f"expected {VERSION}")
        binaries = []
        for i, side in enumerate(SIDES):
            exe = root / str(i) / "mise"
            exe.parent.mkdir()
            shutil.copyfile(sources[i], exe)
            exe.chmod(0o700)
            binaries.append(exe)
            data[side] = compare.describe(exe, empty)
        for name in NAMES:
            if opts.case and name not in opts.case:
                continue
            case = SELECTED[name]
            f = fixture(root / name, case.fixture)
            try:
                data["cases"][name] = measure(
                    case, runner, binaries, f, opts.runs, opts.warmup
                )
            except ValueError as error:
                raise ValueError(f"{name} failed verification ({error})") from None
            except (KeyError, OSError, TypeError, IndexError):
                raise ValueError(f"{name} could not be verified") from None
        for i, side in enumerate(SIDES):
            if any(
                sha256(p) != data[side]["sha256"] for p in (sources[i], binaries[i])
            ):
                raise ValueError(f"{side} executable changed")
        if sha256(runner) != data["runner_sha256"]:
            raise ValueError("bbench changed")
    if opts.check_only:
        print(f"Checked {len(data['cases'])} cases with {VERSION}.")
        return
    opts.out.mkdir(parents=True)
    with (opts.out / "raw.json").open("x") as stream:
        json.dump(data, stream, indent=1)
        stream.write("\n")
    with (opts.out / "summary.md").open("x") as stream:
        stream.write(summary(data))
    print(summary(data), end="")


if __name__ == "__main__":
    try:
        main()
    except ValueError as error:
        sys.exit(str(error))
    except OSError:
        sys.exit("Failed to read an executable or write comparison results.")
