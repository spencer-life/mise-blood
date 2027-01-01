#!/usr/bin/env python3
"""Compare two local Linux mise executables without using a shell or a live config."""

import argparse
import contextlib
import hashlib
import json
import math
import os
import platform
import shlex
import signal
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from statistics import median

from workloads import CASES, Fixture, expect, validate

SIDES = ("before", "after")
GNU_TIME = Path("/usr/bin/time")


def timeout(_signum, _frame):
    raise TimeoutError("command exceeded 30 seconds")


def run(binary, args, fixture, *, rss=False):
    """Use files so wait4 can collect CPU time without pipe stalls."""
    command = [str(binary), *args]
    usage_file = fixture.root / "rss"
    if rss:
        command = [str(GNU_TIME), "-o", str(usage_file), "-f", "%M", *command]
    with (
        contextlib.chdir(fixture.project),
        tempfile.TemporaryFile(dir=fixture.root) as out,
        tempfile.TemporaryFile(dir=fixture.root) as err,
    ):
        actions = [
            (os.POSIX_SPAWN_OPEN, 0, "/dev/null", os.O_RDONLY, 0),
            (os.POSIX_SPAWN_DUP2, out.fileno(), 1),
            (os.POSIX_SPAWN_DUP2, err.fileno(), 2),
        ]
        start = time.perf_counter_ns()
        pid = os.posix_spawn(
            command[0], command, fixture.env, file_actions=actions, setpgroup=0
        )
        try:
            signal.alarm(30)
            _, status, usage = os.wait4(pid, 0)
            elapsed = time.perf_counter_ns() - start
        except BaseException:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(pid, signal.SIGKILL)
            with contextlib.suppress(ChildProcessError):
                os.waitpid(pid, 0)
            raise
        finally:
            signal.alarm(0)
        if status:
            err.seek(0)
            detail = err.read(600).decode(errors="replace").strip()
            raise ValueError(f"exit {os.waitstatus_to_exitcode(status)} {detail}")
        sample = {
            "wall_ns": elapsed,
            "cpu_us": round(1e6 * (usage.ru_utime + usage.ru_stime)),
            "stdout_bytes": out.tell(),
            "stderr_bytes": err.tell(),
        }
        if rss:
            sample = int(usage_file.read_text().strip())
        out.seek(0)
        return out.read().decode(), sample


def measure(binary, case, fixture, *, rss=False, preflight=False):
    if case.name == "parallel":
        (fixture.project / "overlap").write_text("")
    if case.name == "fresh" and preflight:
        output = fixture.project / "output.dat"
        os.utime(output, (1500000000, 1500000000))
        for args in (case.args, ("run", "-q", "--force", "fresh")):
            stdout, _ = run(binary, args, fixture)
            expect(stdout, "rebuilt\n")
            expect(output.read_text(), "rebuilt\n")
            output.write_text("ready\n")
    stdout, sample = run(binary, case.args, fixture, rss=rss)
    validate(case.name, fixture, stdout)
    return sample


def describe(binary, fixture):
    version, _ = run(binary, ("--version",), fixture)
    validate("version", fixture, version)
    with binary.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    return {
        "binary": binary.name,
        "version": version.strip(),
        "sha256": digest,
        "bytes": binary.stat().st_size,
    }


def summarize(samples, memory):
    stats = {}
    for side in SIDES:
        times = sorted(pair[side]["wall_ns"] / 1e6 for pair in samples)
        stats[side] = {
            "median_ms": median(times),
            "p95_ms": times[math.ceil(len(times) * 0.95) - 1],
            "cpu_ms": median(pair[side]["cpu_us"] / 1000 for pair in samples),
            "rss_mib": median(pair[side] / 1024 for pair in memory) if memory else None,
            "stdout_bytes": median(pair[side]["stdout_bytes"] for pair in samples),
        }
    stats["ratio"] = stats["before"]["median_ms"] / stats["after"]["median_ms"]
    return stats


def compare(case, binaries, fixtures, options):
    def pair(i, *, rss=False):
        order = SIDES if i % 2 == 0 else SIDES[::-1]
        result = {"first": order[0]}
        for side in order:
            try:
                result[side] = measure(
                    binaries[side], case, fixtures[side][case.fixture], rss=rss
                )
            except (ValueError, TypeError, KeyError, OSError, IndexError) as e:
                raise ValueError(f"{case.name}/{side}, sample {i + 1}: {e}") from e
        return result

    for i in range(options.warmup):
        pair(i)
    samples = [pair(i) for i in range(options.runs)]
    memory = [pair(i, rss=True) for i in range(options.rss_runs)]
    return {
        "argv": case.args,
        "fixture": case.fixture,
        "check": case.check,
        "summary": summarize(samples, memory),
        "samples": samples,
        "peak_rss_kib": memory,
    }


def report(data):
    before, after = (data[side] for side in SIDES)
    rows = [
        "# Local mise comparison",
        "",
        f"Run on {data['started_utc']} with {data['system']} "
        f"and {data['cpu_count']} available CPUs.",
        f"Each case used {data['warmup']} warmup and {data['runs']} measured pairs.",
        "Each sample launched a new process with warm caches and offline fixtures.",
        "Order alternated. All selected checks passed before and during timing.",
        "",
        "| Binary | Version | Size (MiB) |",
        "| --- | --- | ---: |",
    ]
    for label, binary in (("Before", before), ("After", after)):
        rows.append(
            f"| {label} | `{binary['version']}` | {binary['bytes'] / 1048576:.2f} |"
        )
    rows.extend(
        [
            "",
            "## Wall time",
            "",
            "Times are in milliseconds. Ratios above 1 favor the after binary.",
            "",
            "| Case | Before p50 | After p50 | Before p95 | After p95 | p50 ratio |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    costs = [
        "",
        "## Resource use",
        "",
        "Each cell shows before / after medians. CPU includes child work.",
        f"Peak RSS came from {data['rss_runs']} separate pairs per case using GNU time."
        if data["rss_runs"]
        else "This run omitted peak RSS measurements.",
        "Output lengths may differ for the same checked fields.",
        "",
        "| Case | CPU (ms) | Peak RSS (MiB) | Stdout (bytes) |",
        "| --- | ---: | ---: | ---: |",
    ]
    commands = [
        "",
        "## Workloads",
        "",
        "| Case | Arguments | Check |",
        "| --- | --- | --- |",
    ]
    for name, case in data["cases"].items():
        summary = case["summary"]
        b, a = (summary[side] for side in SIDES)
        rows.append(
            f"| `{name}` | {b['median_ms']:.3f} | {a['median_ms']:.3f} | "
            f"{b['p95_ms']:.3f} | {a['p95_ms']:.3f} | {summary['ratio']:.2f}× |"
        )
        rss = f"{b['rss_mib']:.2f} / {a['rss_mib']:.2f}" if data["rss_runs"] else "—"
        costs.append(
            f"| `{name}` | {b['cpu_ms']:.3f} / {a['cpu_ms']:.3f} | {rss} | "
            f"{b['stdout_bytes']:g} / {a['stdout_bytes']:g} |"
        )
        commands.append(
            f"| `{name}` | `{shlex.join(case['argv'])}` | {case['check']} |"
        )
    return "\n".join(rows + costs + commands) + "\n"


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, help="absolute path to upstream mise")
    parser.add_argument("--after", type=Path, help="absolute path to built mise-blood")
    parser.add_argument(
        "--out", type=Path, help="destination for raw.json and summary.md"
    )
    parser.add_argument("--case", action="append", choices=[c.name for c in CASES])
    parser.add_argument(
        "--runs", type=int, default=40, help="measured pairs (default 40)"
    )
    parser.add_argument(
        "--warmup", type=int, default=5, help="warmup pairs (default 5)"
    )
    parser.add_argument(
        "--rss-runs",
        type=int,
        default=3 if GNU_TIME.exists() else 0,
        help="separate pairs with GNU time (default 3 when available)",
    )
    parser.add_argument("--list", action="store_true", help="list available cases")
    parser.add_argument(
        "--check-only", action="store_true", help="only verify correctness"
    )
    options = parser.parse_args()
    if options.list:
        for c in CASES:
            print(f"{c.name:17} {shlex.join(c.args)}")
        parser.exit()
    for path in (options.before, options.after):
        if (
            not path
            or not path.is_absolute()
            or not path.is_file()
            or not os.access(path, os.X_OK)
        ):
            parser.error("--before and --after must be absolute paths to executables")
    if options.runs < 1 or min(options.warmup, options.rss_runs) < 0:
        parser.error(
            "--runs must be positive. Warmup and RSS counts cannot be negative."
        )
    if not options.check_only:
        if options.rss_runs and not GNU_TIME.exists():
            parser.error("GNU time unavailable. Pass --rss-runs 0.")
        if not options.out:
            parser.error("provide --out DIR for timing results")
        if any((options.out / f).exists() for f in ("raw.json", "summary.md")):
            parser.error("use a new output directory to preserve previous results")
    return options


def main():
    options = arguments()
    cases = [c for c in CASES if not options.case or c.name in options.case]
    binaries = {"before": options.before, "after": options.after}
    signal.signal(signal.SIGALRM, timeout)
    with tempfile.TemporaryDirectory(prefix="mise-compare-") as tmp:
        kinds = {c.fixture for c in cases} | {"empty"}
        fixtures = {
            side: {k: Fixture(Path(tmp) / str(i) / k, k) for k in kinds}
            for i, side in enumerate(SIDES)
        }
        data = {
            "started_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "system": f"{platform.system()} {platform.release()} {platform.machine()}",
            "cpu_count": len(os.sched_getaffinity(0)),
            "python": platform.python_version(),
            "runs": options.runs,
            "warmup": options.warmup,
            "rss_runs": options.rss_runs,
            "cases": {},
        }
        for side in SIDES:
            data[side] = describe(binaries[side], fixtures[side]["empty"])
            print(f"{side}: {data[side]['version']}", flush=True)
        failures = 0
        for c in cases:
            for side in SIDES:
                try:
                    measure(
                        binaries[side], c, fixtures[side][c.fixture], preflight=True
                    )
                except (ValueError, TypeError, KeyError, OSError, IndexError) as e:
                    print(f"FAILED {c.name}/{side}: {e}", file=sys.stderr)
                    failures += 1
        if failures:
            raise ValueError(
                f"{failures} failed preflight checks. No timings reported."
            )
        print(
            f"Preflight passed for all {len(cases)} cases on both binaries.", flush=True
        )
        if options.check_only:
            return
        for c in cases:
            result = compare(c, binaries, fixtures, options)
            data["cases"][c.name] = result
            s = result["summary"]
            print(
                f"{c.name:17} {s['before']['median_ms']:7.3f} → "
                f"{s['after']['median_ms']:7.3f} ms {s['ratio']:6.2f}×",
                flush=True,
            )
        for side in SIDES:
            with binaries[side].open("rb") as binary:
                digest = hashlib.file_digest(binary, "sha256").hexdigest()
            if digest != data[side]["sha256"]:
                raise ValueError(f"{side} binary changed during measurement")
    options.out.mkdir(parents=True, exist_ok=True)
    with (options.out / "raw.json").open("x") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    with (options.out / "summary.md").open("x") as f:
        f.write(report(data))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as error:
        sys.exit(str(error))
