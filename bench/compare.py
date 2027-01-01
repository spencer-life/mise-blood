#!/usr/bin/env python3
"""Compare two local Linux mise executables without using a shell or a live config."""

import argparse
import contextlib
import hashlib
import json
import math
import os
import platform
import random
import shlex
import signal
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from statistics import median

import command_shim
import local_install
import repository
from workloads import (
    CASES,
    DIRECT_PAYLOAD,
    FORMAT_INPUT,
    PAYLOADS,
    Case,
    CheckError,
    Fixture,
    check_edit,
    expect,
    paired_env,
    release_identity,
    validate,
)

REPOSITORY = Case(
    "repository-format",
    "repository",
    ("run", "-q", "format:check"),
    "Ruff and Taplo, unchanged inputs",
)

SIDES = ("before", "after")
GNU_TIME = Path("/usr/bin/time")
RESAMPLES = 2000
MIN_PAIRS = 20
CHECK_FAILURES = (
    ValueError,
    TypeError,
    LookupError,
    OSError,
    OverflowError,
    subprocess.SubprocessError,
)


def diagnostic(error):
    # Library errors can embed paths, output, environment values or JSON keys.
    if isinstance(error, CheckError):
        return str(error)
    if isinstance(error, TimeoutError):
        return "benchmark command timed out"
    if isinstance(error, OSError):
        return "benchmark I/O failed"
    return "invalid benchmark output or fixture"


@contextlib.contextmanager
def child_permissions():
    # Like chdir, this is scoped to a single-threaded launch. Restore the
    # caller's mask even on a timeout and before writing any public report.
    previous = os.umask(0o022)
    try:
        yield
    finally:
        os.umask(previous)


def timeout(_signum, _frame):
    raise TimeoutError("command exceeded 30 seconds")


def benchmark_env(fixture):
    """Point both clients at this fixture, including late repository overrides."""
    env = fixture.env.copy()
    if "MISEBLOOD_USE_MISE_DIRS" in env:
        raise CheckError("benchmarks require explicit fixture directories")
    env.setdefault("MISE_SHIMS_DIR", str(Path(env["MISE_DATA_DIR"]) / "shims"))
    env = paired_env(env)
    if hasattr(fixture, "shim_owner"):
        return command_shim.environment(env, fixture.shim_owner)
    return env


def run(binary, args, fixture, *, rss=False, expected_status=0):
    """Use files so wait4 can collect CPU time without pipe stalls."""
    command = [str(binary), *args]
    usage_file = fixture.root / "rss"
    if rss:
        command = [str(GNU_TIME), "-o", str(usage_file), "-f", "%M", *command]
    with (
        contextlib.chdir(fixture.project),
        child_permissions(),
        tempfile.TemporaryFile(dir=fixture.root) as out,
        tempfile.TemporaryFile(dir=fixture.root) as err,
    ):
        actions = [
            (os.POSIX_SPAWN_OPEN, 0, str(fixture.stdin or "/dev/null"), os.O_RDONLY, 0),
            (os.POSIX_SPAWN_DUP2, out.fileno(), 1),
            (os.POSIX_SPAWN_DUP2, err.fileno(), 2),
        ]
        env = benchmark_env(fixture)
        start = time.perf_counter_ns()
        pid = os.posix_spawn(
            command[0], command, env, file_actions=actions, setpgroup=0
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
        code = os.waitstatus_to_exitcode(status)
        if code != expected_status:
            raise CheckError(f"expected exit {expected_status}, got {code}")
        sample = {
            "wall_ns": elapsed,
            "cpu_us": round(1e6 * (usage.ru_utime + usage.ru_stime)),
            "stdout_bytes": out.tell(),
            "stderr_bytes": err.tell(),
        }
        if rss:
            sample = int(usage_file.read_text().strip())
        out.seek(0)
        err.seek(0)
        return out.read().decode(), err.read().decode(), sample


@contextlib.contextmanager
def project_for(case, fixtures):
    if not case.first_use:
        yield fixtures[case.label]
        return
    # No command, including preflight or --version, ran in this project or
    # its isolated home. Fixture creation and cleanup are outside the timer.
    with tempfile.TemporaryDirectory(dir=fixtures["empty"].root.parent) as tmp:
        fresh = Fixture(Path(tmp), case.fixture)
        fresh.release = fixtures["empty"].release
        if "MISE_TASK_HISTORY" in fixtures["empty"].env:
            fresh.env["MISE_TASK_HISTORY"] = fixtures["empty"].env["MISE_TASK_HISTORY"]
        yield fresh


def rejected_graph(binary, fixtures):
    with tempfile.TemporaryDirectory(dir=fixtures["empty"].root.parent) as tmp:
        fixture = Fixture(Path(tmp), "empty")
        (fixture.project / "mise.toml").write_text(
            '[tasks.check]\ndepends = ["unresolved:check"]\n'
        )
        out, err, _ = run(binary, ("tasks", "validate"), fixture, expected_status=1)
        if "unresolved:check" not in out + err:
            raise CheckError("validation did not identify the missing dependency")


def file_state(path):
    st = path.stat()
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns


# Every runnable task in these graphs records one outcome, including
# individual skips. Check by workload name so subsets and cold runs cannot
# silently omit a side's default recording cost.
TASK_RECORDS = {
    "hello": "hello",
    "file": "hello-file",
    "args": "args",
    "usage": "greet",
    "skip-if": "check finish",
    "diamond": "start left right finish",
    "parallel": "worker-a worker-b parallel",
    "fresh": "fresh",
    "payload": "payload",
    "upstream-chain": " ".join(f"build:step{i}" for i in range(1, 9)),
    "pinned-ci": "format:check lint test ci",
    "repository-format": "format:check",
}


def history_files(fixture):
    state = Path(fixture.env["MISE_STATE_DIR"])
    for folder in (state, state / "miseblood"):
        yield from (folder / "task-history").rglob("*.json")


def wrote_history(fixture):
    return any(history_files(fixture))


def check_history(case, fixture, previous):
    if case.fixture == "history":
        return  # These are preseeded records for a read-only query.
    if fixture.env.get("MISE_TASK_HISTORY") == "0":
        if wrote_history(fixture):
            raise CheckError("history was recorded during the disabled-history control")
        return
    if case.name in ("status-json", "status-100", "pinned-ls-100", "dry-run"):
        if wrote_history(fixture):
            raise CheckError("read-only inspection recorded task history")
        return
    if case.name not in TASK_RECORDS:
        return
    state = Path(fixture.env["MISE_STATE_DIR"])
    if fixture.release and fixture.release.startswith("miseblood "):
        state /= "miseblood"
    expected = sorted(
        (name, "skipped" if name in ("check", "fresh") else "ok")
        for name in TASK_RECORDS[case.name].split()
    )
    actual = []
    for path in history_files(fixture):
        if fixture.release and not path.is_relative_to(state / "task-history"):
            raise CheckError("unexpected history store")
        if previous.get(path) == file_state(path):
            raise CheckError("task history was not refreshed")
        record = json.loads(path.read_bytes())
        expect(record["version"], 1)
        expect(record["root"], str(fixture.project))
        latest = record["runs"][-1]
        actual.append((latest["task"], latest["status"]))
    if sorted(actual) != expected:
        raise CheckError(f"expected the {case.name} task to record all outcomes")


def measure(binary, case, fixtures, *, rss=False, preflight=False):
    if case.name == "shim-node":
        # Executable ancestors are checked for group write access as well.
        with child_permissions():
            return command_shim.measure(
                binary, case, fixtures[case.label], run, rss=rss, preflight=preflight
            )
    if case == local_install.CASE:
        args = fixtures["empty"].install_args
        if preflight:
            with project_for(case, fixtures) as fixture:
                local_install.check(binary, args, fixture, run, corrupt=True)
        with project_for(case, fixtures) as fixture:
            return local_install.check(binary, args, fixture, run, rss=rss)
    if preflight and case.name in ("validate", "validate-500"):
        rejected_graph(binary, fixtures)
    with project_for(case, fixtures) as fixture:
        if case.fixture == "repository" and preflight:
            repository.verify_tools(fixture, binary, run)
        if case.name == "skip-if":
            (fixture.project / "probes").write_text("")
        if case.name == "parallel":
            (fixture.project / "overlap").write_text("")
        if case.name == "fresh" and preflight:
            output = fixture.project / "output.dat"
            os.utime(output, (1500000000, 1500000000))
            for args in (case.args, ("run", "-q", "--force", "fresh")):
                stdout, _, _ = run(binary, args, fixture)
                expect(stdout, "rebuilt\n")
                expect(output.read_text(), "rebuilt\n")
                output.write_text("ready\n")
        if case.name == "fresh":
            artifact = fixture.project / "output.dat"
            original = file_state(artifact)
        if preflight and case.name == "bare-exec":
            out, err, _ = run(
                binary,
                ("--no-config", "exec", "--", "/usr/bin/false"),
                fixture,
                expected_status=1,
            )
            expect((out, err), ("", ""))
        if case == DIRECT_PAYLOAD:
            binary, args = Path(case.args[0]), case.args[1:]
        else:
            args = case.args
        # Capture after the untimed stale-output/formatter probes. A previous
        # successful invocation is insufficient evidence for a repeated launch.
        previous = {}
        if case.name in TASK_RECORDS and fixture.env.get("MISE_TASK_HISTORY") != "0":
            previous = {p: file_state(p) for p in history_files(fixture)}
        stdout, stderr, sample = run(binary, args, fixture, rss=rss)
        if case.name == "fresh":
            expect(file_state(artifact), original)
        check_history(case, fixture, previous)
        if case.fixture == "repository":
            repository.verify_output(fixture, stdout, stderr)
        elif case.fixture == "edit":
            effects = check_edit(case.name, fixture, binary, stdout, stderr)
            if not rss:
                sample.update(effects)
            # A second CLI must see the updated project. Its process launch and
            # checks are outside the timed edit and any memory measurement.
            if case.name == "config-set":
                query = ("config", "get", "env.BENCH_MODE")
                expected = "team review\n"
            else:
                query = ("which", "node")
                expected = f"{fixture.install}/bin/node\n"
            value, diagnostics, _ = run(binary, query, fixture)
            expect((value, diagnostics), (expected, ""))
        else:
            validate(case.name, fixture, stdout, stderr)
        return sample


def describe(binary, fixture, *, python=False):
    version, err, _ = run(binary, ("--version",), fixture)
    family, release = release_identity(version, err, python=python)
    if not python:
        fixture.release = version  # Compare the full line, publish just the label.
    with binary.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    return {
        "binary": family,
        "version": f"{family} {release}",
        "sha256": digest,
        "bytes": binary.stat().st_size,
    }


def paired_interval(samples):
    """Resample whole pairs to preserve correlated fluctuations in host load."""
    n = len(samples)
    if n < MIN_PAIRS:
        return None
    rng = random.Random(731)
    draws = []
    for _ in range(RESAMPLES):
        pairs = rng.choices(samples, k=n)
        before, after = (
            median(pair[side]["wall_ns"] for pair in pairs) for side in SIDES
        )
        draws.append(before / after)
    draws.sort()
    return [draws[math.ceil(p * RESAMPLES) - 1] for p in (0.025, 0.975)]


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
            "stderr_bytes": median(pair[side]["stderr_bytes"] for pair in samples),
        }
    stats["ratio"] = stats["before"]["median_ms"] / stats["after"]["median_ms"]
    stats["ratio_ci95"] = paired_interval(samples)
    return stats


def compare(case, binaries, fixtures, options):
    def pair(i, *, rss=False):
        order = SIDES if i % 2 == 0 else SIDES[::-1]
        result = {"first": order[0]}
        for side in order:
            try:
                result[side] = measure(binaries[side], case, fixtures[side], rss=rss)
            except CHECK_FAILURES as e:
                raise CheckError(
                    f"{case.label}/{side}, sample {i + 1}: {diagnostic(e)}"
                ) from None
        return result

    for i in range(options.warmup):
        pair(i)
    samples = [pair(i) for i in range(options.runs)]
    memory = [pair(i, rss=True) for i in range(options.rss_runs)]
    return {
        "argv": case.args,
        "fixture": case.fixture,
        "first_use": case.first_use,
        "stdin_bytes": len(FORMAT_INPUT.encode()) if case.fixture == "format" else 0,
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
        "Each sample launched a new process. CLI state stayed separate for each "
        "side and each case.",
        "Cold cases used fresh projects and CLI state. Only the local install "
        "case preloaded a cached archive. OS caches stayed warm."
        if local_install.CASE.label in data["cases"]
        else "Cold cases used fresh projects with empty CLI state and cache for each "
        "launch. OS caches stayed warm in both modes.",
        "Order alternated. All selected checks passed before and during timing.",
        "Both sides used `MISE_TASK_HISTORY=0` with a check for history writes."
        if data["history_mode"] == "disabled"
        else "Task history settings used each binary's defaults.",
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
            "Times are in milliseconds. Ratios divide the before median by the "
            "after median. Values above 1 favor the after binary.",
            f"Intervals use {RESAMPLES:,} paired bootstrap resamples and describe "
            "variation in this run. All observations were retained."
            if data["runs"] >= MIN_PAIRS
            else f"Intervals require at least {MIN_PAIRS} measured pairs.",
            "",
            "| Case | Before p50 | After p50 | Before p95 | After p95 | p50 ratio | "
            "95% interval |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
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
        "Output lengths may differ for the same checked fields. Raw JSON "
        "retains stdout and stderr byte counts for every sample.",
        "",
        "| Case | CPU (ms) | Peak RSS (MiB) | Stdout (bytes) |",
        "| --- | ---: | ---: | ---: |",
    ]
    commands = [
        "",
        "## Workloads",
        "",
        "Checks cover the named behavior. Task JSON checks selected fields. "
        "The pinned project runs local stand-ins for developer tools. "
        "No network downloads are measured.",
        "",
        "| Case | Project | Arguments | Check |",
        "| --- | --- | --- | --- |",
    ]
    for name, case in data["cases"].items():
        summary = case["summary"]
        b, a = (summary[side] for side in SIDES)
        ci = summary["ratio_ci95"]
        interval = f"{ci[0]:.2f}–{ci[1]:.2f}×" if ci else "—"
        rows.append(
            f"| `{name}` | {b['median_ms']:.3f} | {a['median_ms']:.3f} | "
            f"{b['p95_ms']:.3f} | {a['p95_ms']:.3f} | {summary['ratio']:.2f}× | "
            f"{interval} |"
        )
        rss = f"{b['rss_mib']:.2f} / {a['rss_mib']:.2f}" if data["rss_runs"] else "—"
        costs.append(
            f"| `{name}` | {b['cpu_ms']:.3f} / {a['cpu_ms']:.3f} | {rss} | "
            f"{b['stdout_bytes']:g} / {a['stdout_bytes']:g} |"
        )
        state = "First use" if case["first_use"] else "Reused"
        invocation = shlex.join(case["argv"])
        if "install_argv" in case:
            invocation = " / ".join(shlex.join(case["install_argv"][s]) for s in SIDES)
        commands.append(f"| `{name}` | {state} | `{invocation}` | {case['check']} |")
    if control := data.get("controls", {}).get(DIRECT_PAYLOAD.label):
        b, a = (control["summary"][side] for side in SIDES)
        rows.extend(
            [
                "",
                "## Direct Python control",
                "",
                f"Both arms ran `{shlex.join(control['argv'])}` directly with "
                f"{data['payload_python']['version']}. Neither invoked mise. "
                "This A/A check is separate from the CLI comparisons. "
                "No child time was subtracted.",
                "",
                "| Arm | p50 (ms) | p95 (ms) | CPU (ms) | Peak RSS (MiB) |",
                "| --- | ---: | ---: | ---: | ---: |",
            ]
        )
        for arm, stats in (("A", b), ("B", a)):
            rss = f"{stats['rss_mib']:.2f}" if data["rss_runs"] else "—"
            rows.append(
                f"| {arm} | {stats['median_ms']:.3f} | {stats['p95_ms']:.3f} | "
                f"{stats['cpu_ms']:.3f} | {rss} |"
            )
    if local_install.CASE.label in data["cases"]:
        case = data["cases"][local_install.CASE.label]
        commands += [
            "",
            "Both local installs verified and extracted the same SHA-256-pinned "
            "synthetic TAR. The preflight also rejected an altered payload. "
            "Timing excludes lookup and execution checks. Arguments above "
            "are shown in before / after order.",
            "",
        ]
        for side, args in case["install_argv"].items():
            method = (
                "read a hard link to the archive and recorded its digest"
                if "--archive" in args
                else "used a seeded cache and created three aliases and a shim"
            )
            commands.append(f"- {side.capitalize()} {method}.")
    if "cold-use-pin" in data["cases"]:
        samples = data["cases"]["cold-use-pin"]["samples"]
        commands += [
            "",
            "The pin comparison measures the requested selection. Both sides "
            "preserved the installed tools and resolved the new binary. "
            "Link maintenance contributes additional work.",
            "",
        ]
        for side in SIDES:
            aliases = median(pair[side]["node_aliases"] for pair in samples)
            shims = sum(pair[side]["node_shim"] for pair in samples)
            commands.append(
                f"- {side.capitalize()} created a median of {aliases:g} runtime "
                f"aliases and a Node shim in {shims} of {len(samples)} samples."
            )
    return "\n".join(rows + costs + commands) + "\n"


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, help="absolute path to upstream mise")
    parser.add_argument("--after", type=Path, help="absolute path to built miseblood")
    parser.add_argument(
        "--out", type=Path, help="destination for raw.json and summary.md"
    )
    parser.add_argument(
        "--repository",
        action="store_true",
        help="include this checkout's format:check using its installed tools",
    )
    parser.add_argument(
        "--local-install",
        action="store_true",
        help="include an offline install from a synthetic SHA-256-pinned archive",
    )
    parser.add_argument(
        "--case",
        action="append",
        choices=[c.label for c in [*CASES, REPOSITORY, local_install.CASE]],
    )
    parser.add_argument(
        "--runs", type=int, default=60, help="measured pairs (default 60)"
    )
    parser.add_argument(
        "--warmup", type=int, default=8, help="warmup pairs (default 8)"
    )
    parser.add_argument(
        "--rss-runs",
        type=int,
        default=5 if GNU_TIME.exists() else 0,
        help="separate pairs with GNU time (default 5 when available)",
    )
    parser.add_argument(
        "--without-history",
        action="store_true",
        help="disable task history on both sides and check for unexpected writes",
    )
    parser.add_argument("--list", action="store_true", help="list available cases")
    parser.add_argument(
        "--check-only", action="store_true", help="only verify correctness"
    )
    options = parser.parse_args()
    if options.list:
        for c in [*CASES, REPOSITORY, local_install.CASE]:
            suffix = (
                " [Blood adds --archive benchtool.tar]"
                if c == local_install.CASE
                else ""
            )
            if c == DIRECT_PAYLOAD:
                suffix = " [direct Python A/A control only]"
            print(f"{c.label:20} {shlex.join(c.args)}{suffix}")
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


@child_permissions()
def case_projects(directory, cases):
    # A preflight that executes tasks can populate history, caches or side
    # effects. Keep those effects within the exact command being measured.
    projects = {"empty": Fixture(directory / "empty", "empty")}
    for case in cases:
        if not case.first_use and case != REPOSITORY:
            projects[case.label] = Fixture(directory / case.label, case.fixture)
    return projects


def main():
    options = arguments()
    cases = [c for c in CASES if not options.case or c.label in options.case]
    if (options.repository and not options.case) or REPOSITORY.label in (
        options.case or []
    ):
        cases.append(REPOSITORY)
    if (options.local_install and not options.case) or local_install.CASE.label in (
        options.case or []
    ):
        cases.append(local_install.CASE)
    binaries = {"before": options.before, "after": options.after}
    signal.signal(signal.SIGALRM, timeout)
    with tempfile.TemporaryDirectory(prefix="mise-compare-") as tmp:
        fixtures = {
            side: case_projects(Path(tmp) / str(i), cases)
            for i, side in enumerate(SIDES)
        }
        data = {
            "started_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "system": f"{platform.system()} {platform.machine()}",
            "cpu_count": len(os.sched_getaffinity(0)),
            "python": platform.python_version(),
            "runs": options.runs,
            "warmup": options.warmup,
            "rss_runs": options.rss_runs,
            "history_mode": "disabled" if options.without_history else "default",
            "paired_bootstrap": {
                "resamples": RESAMPLES,
                "seed": 731,
                "minimum_pairs": MIN_PAIRS,
                "statistic": "before median / after median",
                "percentiles": [2.5, 97.5],
            },
            "cases": {},
        }
        if REPOSITORY in cases:
            for i, side in enumerate(SIDES):
                fixture = Fixture(Path(tmp) / str(i) / "repository", "empty")
                repository.prepare(fixture)
                fixtures[side][REPOSITORY.label] = fixture
                info = {
                    "python_files": fixture.target_files,
                    "input_sha256": fixture.fingerprint,
                }
                expect(data.setdefault("repository", info), info)
        if options.without_history:
            for side in SIDES:
                for fixture in fixtures[side].values():
                    fixture.env["MISE_TASK_HISTORY"] = "0"
        for side in SIDES:
            data[side] = describe(binaries[side], fixtures[side]["empty"])
            if shim := fixtures[side].get("shim-node"):
                shim.shim_owner = data[side]["binary"]
            for fixture in fixtures[side].values():
                fixture.release = fixtures[side]["empty"].release
            for label in ("status-json", "status-100"):
                if status := fixtures[side].get(label):
                    # Check each status report against that client's --version.
                    status.status_version = data[side]["version"].split()[-1]
            if local_install.CASE in cases:
                fixtures[side]["empty"].install_args = local_install.argv(
                    data[side]["binary"]
                )
            print(f"{side}: {data[side]['version']}", flush=True)
        if any(case.name in PAYLOADS for case in cases):
            data["payload_python"] = describe(
                Path(DIRECT_PAYLOAD.args[0]), fixtures["before"]["empty"], python=True
            )
        failures = 0
        for c in cases:
            for side in SIDES:
                try:
                    measure(binaries[side], c, fixtures[side], preflight=True)
                except CHECK_FAILURES as e:
                    print(f"FAILED {c.label}/{side}: {diagnostic(e)}", file=sys.stderr)
                    failures += 1
        if failures:
            raise CheckError(
                f"{failures} failed preflight checks. No timings reported."
            )
        if REPOSITORY in cases:
            for side in SIDES:
                digests = repository.tool_identities(fixtures[side][REPOSITORY.label])
                expect(data["repository"].setdefault("formatters", digests), digests)
            data["repository"]["git_commit"] = repository.revision()
        controls = int(DIRECT_PAYLOAD in cases)
        print(
            f"Preflight passed for {len(cases) - controls} paired CLI cases"
            + (" and the direct Python A/A control." if controls else "."),
            flush=True,
        )
        if options.check_only:
            return
        for c in cases:
            result = compare(c, binaries, fixtures, options)
            if c == DIRECT_PAYLOAD:
                data.setdefault("controls", {})[c.label] = result
                arms = [result["summary"][side]["median_ms"] for side in SIDES]
                print(
                    f"{c.label:20} {arms[0]:7.3f} / {arms[1]:7.3f} ms (Python A/A)",
                    flush=True,
                )
                continue
            if c == local_install.CASE:
                result["fixture"] = "cached-archive"
                result["archive_sha256"] = local_install.DIGEST
                result["archive_bytes"] = len(local_install.archive())
                result["install_argv"] = {
                    side: fixtures[side]["empty"].install_args for side in SIDES
                }
            data["cases"][c.label] = result
            s = result["summary"]
            print(
                f"{c.label:20} {s['before']['median_ms']:7.3f} → "
                f"{s['after']['median_ms']:7.3f} ms {s['ratio']:6.2f}×",
                flush=True,
            )
        if "payload_python" in data:
            expect(
                describe(
                    Path(DIRECT_PAYLOAD.args[0]),
                    fixtures["before"]["empty"],
                    python=True,
                ),
                data["payload_python"],
            )
        for side in SIDES:
            if REPOSITORY in cases:
                expect(
                    repository.tool_identities(fixtures[side][REPOSITORY.label]),
                    data["repository"]["formatters"],
                )
                expect(repository.revision(), data["repository"]["git_commit"])
            with binaries[side].open("rb") as binary:
                digest = hashlib.file_digest(binary, "sha256").hexdigest()
            if digest != data[side]["sha256"]:
                raise CheckError(f"{side} binary changed during measurement")
    options.out.mkdir(parents=True, exist_ok=True)
    with (options.out / "raw.json").open("x") as f:
        json.dump(data, f, indent=1)
        f.write("\n")
    with (options.out / "summary.md").open("x") as f:
        f.write(report(data))


if __name__ == "__main__":
    try:
        main()
    except CHECK_FAILURES as error:
        sys.exit(diagnostic(error))
