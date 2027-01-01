#!/usr/bin/env python3
"""Opt-in Bash hook timings for two trusted Linux mise executables."""

import argparse
import contextlib
import ctypes
import hashlib
import json
import math
import os
import platform
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from statistics import median

import compare
from workloads import Fixture, script, snapshot

BASH = Path("/bin/bash")
FLAGS = ("--noprofile", "--norc", "-c")
HOOK = ("hook-env", "-s", "bash")
CASES = {
    "hook-env-bash": "Generate a fresh Bash hook",
    "prompt-unchanged": "Refresh in the same directory",
    "prompt-switch": "Change projects and refresh",
    "shell-select": "Select and unset Node with two refreshes",
}
SIDES = compare.SIDES
IN_OPEN = 0x20

# Check the export attribute, presence and value separately. Unset, empty
# and shell-local variables are different states.
VIEW = r"""
builtin printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$PWD" "${LABEL@a}:$LABEL" \
    "${GONE+x}${GONE@a}:${GONE-}" "${FIRST+x}${FIRST@a}:${FIRST-}" \
    "${SECOND+x}${SECOND@a}:${SECOND-}" "${PATH@a}:$PATH"
"""
APPLY = 'builtin source "$1" || exit 1\n' + VIEW

# Rust's cd wrapper refreshes on directory change and skips the following
# prompt. Blood refreshes at the prompt. Exercise each CLI's own registration.
SESSION = (
    r"""
show() {
    [[ ${#PROMPT_COMMAND[@]} == 1 && ${PROMPT_COMMAND[0]} == "$registered" ]] || exit 2
"""
    + VIEW
    + r"""
}
start=$(command "$1" activate bash) || exit 3
builtin eval "$start" || exit 4
registered=${PROMPT_COMMAND[0]}
case "$registered" in
    _mise_hook_prompt_command) client=mise ;;
    __miseblood_hook) client=miseblood ;;
    *) exit 5 ;;
esac
if [[ "$client" == miseblood ]]; then
    selector=MISEBLOOD_TOOL_NODE
    untouched=MISE_NODE_VERSION
else
    selector=MISE_NODE_VERSION
    untouched=MISEBLOOD_TOOL_NODE
fi
builtin declare -F "$registered" >/dev/null || exit 6
# Drain the initial prompt, which Rust can skip after activation.
"$registered" || exit 7
[[ ! -v "$selector" && ! -v "$untouched" ]] || exit 17
# The first untimed select/clear pair must preserve the other client's
# inherited override. The second probe and all measurements start clean.
probe="$4"
if [[ "$probe" == select ]]; then builtin export "$untouched=system"; fi
show
while IFS= read -r action; do
    case "$action" in
        stay) : ;;
        a) cd "$2" || exit 8 ;;
        b) cd "$3" || exit 8 ;;
        select) "$client" shell node@24 || exit 12 ;;
        clear) "$client" shell --unset node || exit 13 ;;
        *) exit 9 ;;
    esac
    "$registered" || exit 10
    builtin printf 'done\n'
    IFS= read -r reply && [[ "$reply" == check ]] || exit 11
    if [[ "$probe" == select ]]; then
        [[ -v "$untouched" && "${!untouched@a}:${!untouched}" == x:system ]] || exit 18
        if [[ "$action" == clear ]]; then builtin unset "$untouched"; probe=''; fi
    else
        [[ ! -v "$untouched" ]] || exit 18
    fi
    case "$action" in
        select)
            [[ -v "$selector" && "${!selector@a}:${!selector}" == x:24.9.0 ]] || exit 14
            expected_node="$MISE_DATA_DIR/installs/node/24.9.0/bin/node"
            [[ $(command -v node) == "$expected_node" ]] || exit 15 ;;
        *) [[ ! -v "$selector" ]] || exit 16 ;;
    esac
    show
done
"""
)


class Projects:
    """Only generated directories, fixed inputs and a private CLI reach Bash."""

    stdin = None

    def __init__(self, root, binary):
        self.base = Fixture(root, "empty")
        self.root = root
        self.binary = binary
        self.project = self.base.project / "a"
        self.other = self.base.project / "b"
        self.env = self.base.env | {
            "SHELL": str(BASH),
            "PATH": f"{binary.parent}:/usr/bin:/bin",
            "LABEL": "before",
            "GONE": "original",
        }
        self.expected = {}
        for folder, label, extra, values in (
            (self.project, "blue sky", 'GONE=false\nFIRST="one"', ":\txx:one\t:"),
            (self.other, "orange day", 'SECOND="two"', "xx:original\t:\txx:two"),
        ):
            (folder / "bin").mkdir(parents=True)
            (folder / "mise.toml").write_text(
                f'[env]\nLABEL="{label}"\n_.path="bin"\n{extra}\n'
            )
            self.expected[folder.name] = (
                f"{folder}\tx:{label}\t{values}\tx:{folder}/bin:{self.env['PATH']}\n"
            )
        self.original = snapshot(self.base)

    def add_selection(self):
        node = Path(self.env["MISE_DATA_DIR"]) / "installs/node/24.9.0/bin"
        script(node / "node", "#!/bin/sh\nexit 90\n")
        self.expected["select"] = self.expected["a"].replace(
            f":{self.env['PATH']}\n", f":{node}:{self.env['PATH']}\n"
        )
        self.expected["clear"] = self.expected["a"]
        self.original = snapshot(self.base)

    def verify(self, target, line, diagnostics):
        if diagnostics or line != self.expected[target]:
            raise compare.CheckError(
                "unexpected diagnostics, exports, working directory or PATH"
            )
        if snapshot(self.base) != self.original:
            raise compare.CheckError("a project or installation changed")


def one_shot(f):
    code, err, sample = compare.run(f.binary, HOOK, f)
    if err or not code:
        raise compare.CheckError("expected hook code without diagnostics")
    # Apply only output from the explicitly selected CLI, after the timer.
    snippet = f.root / "apply.bash"
    snippet.write_text(code)
    line, err, _ = compare.run(BASH, (*FLAGS, APPLY, "check", str(snippet)), f)
    f.verify("a", line, err)
    return sample


@contextlib.contextmanager
def watch(binary):
    # An unchanged environment by itself cannot distinguish a real refresh
    # from a skipped prompt. Each CLI copy is otherwise idle during the check.
    libc = ctypes.CDLL(None, use_errno=True)
    fd = libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
    if fd < 0:
        raise OSError("cannot initialize inotify for prompt verification")
    try:
        if libc.inotify_add_watch(fd, os.fsencode(binary), IN_OPEN) < 0:
            raise OSError("cannot watch the private CLI executable")
        yield fd
    finally:
        os.close(fd)


def verify_open(fd):
    try:
        events = os.read(fd, 4096)
    except BlockingIOError:
        raise compare.CheckError("prompt did not open the CLI executable") from None
    if not events or any(
        mask != IN_OPEN for _, mask, _, _ in struct.iter_unpack("iIII", events)
    ):
        raise compare.CheckError("unexpected CLI watch event")


def exchange(proc, request=b""):
    signal.alarm(30)
    try:
        start = time.perf_counter_ns()
        if request:
            proc.stdin.write(request)
            proc.stdin.flush()
        response = proc.stdout.readline(4096)
        elapsed = time.perf_counter_ns() - start
    finally:
        signal.alarm(0)
    if not response.endswith(b"\n"):
        raise compare.CheckError("incomplete Bash response")
    return response, elapsed


@contextlib.contextmanager
def live(f):
    command = [BASH, *FLAGS, SESSION, "session", f.binary, f.project, f.other]
    command.append("select" if "select" in f.expected else "prompt")
    with (
        tempfile.TemporaryFile(dir=f.root) as errors,
        subprocess.Popen(
            command,
            cwd=f.project,
            env=compare.benchmark_env(f),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=errors,
            start_new_session=True,
            umask=0o022,
        ) as proc,
    ):
        try:
            line, _ = exchange(proc)
            f.verify("a", line.decode(), errors.tell())
            with watch(f.binary) as fd:

                def refresh(action):
                    done, elapsed = exchange(proc, action.encode() + b"\n")
                    if done != b"done\n":
                        raise compare.CheckError("prompt did not complete cleanly")
                    verify_open(fd)
                    line, _ = exchange(proc, b"check\n")
                    f.verify(
                        "a" if action == "stay" else action,
                        line.decode(),
                        errors.tell(),
                    )
                    return {"wall_ns": elapsed}

                yield refresh
            try:
                trailing, _ = proc.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                raise TimeoutError("Bash shutdown timed out") from None
            if proc.returncode or errors.tell() or trailing:
                raise compare.CheckError("Bash did not exit cleanly")
        except BaseException:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGKILL)
            raise


def summary(pairs):
    if "cpu_us" in pairs[0]["before"]:
        return compare.summarize(pairs, [])
    stats = {}
    for side in SIDES:
        times = sorted(pair[side]["wall_ns"] / 1e6 for pair in pairs)
        stats[side] = {
            "median_ms": median(times),
            "p95_ms": times[math.ceil(len(times) * 0.95) - 1],
        }
    stats["ratio"] = stats["before"]["median_ms"] / stats["after"]["median_ms"]
    stats["ratio_ci95"] = compare.paired_interval(pairs)
    return stats


def measure(name, projects, options):
    with contextlib.ExitStack() as stack:
        sessions = {}
        if name == "shell-select":
            for project in projects.values():
                project.add_selection()
        if name != "hook-env-bash":
            sessions = {
                side: stack.enter_context(live(projects[side])) for side in SIDES
            }

        def pair(i):
            # ABBA balances which side runs first for each switch direction.
            switch = name == "prompt-switch"
            before_first = i % 4 in (0, 3) if switch else i % 2 == 0
            order = SIDES if before_first else SIDES[::-1]
            action = ("b" if i % 2 == 0 else "a") if switch else "stay"
            result = {"first": order[0]}
            if sessions:
                result["action"] = "select-clear" if name == "shell-select" else action
            for side in order:
                try:
                    if name == "shell-select":
                        # Each exchange stops timing before its own state check.
                        first = sessions[side]("select")["wall_ns"]
                        second = sessions[side]("clear")["wall_ns"]
                        result[side] = {
                            "wall_ns": first + second,
                            "select_ns": first,
                            "clear_ns": second,
                        }
                    else:
                        result[side] = (
                            sessions[side](action)
                            if sessions
                            else one_shot(projects[side])
                        )
                except compare.CHECK_FAILURES as err:
                    raise compare.CheckError(
                        f"{name}/{side}, pair {i + 1}: {compare.diagnostic(err)}"
                    ) from None
            return result

        # Two probes cover both directions and leave each shell in project a.
        for i in range(2):
            pair(i)
        if options.check_only:
            return None
        for i in range(options.warmup):
            pair(i)
        samples = [pair(options.warmup + i) for i in range(options.runs)]
        return {"summary": summary(samples), "samples": samples}


def report(data):
    lines = [
        "# Bash hook comparison",
        "",
        f"Compared {data['before']['version']} and {data['after']['version']} "
        f"on {data['system']} with Bash {data['bash']}.",
        f"Each row used {data['runs']} measured pairs after {data['warmup']} warmups.",
        "Wall times are in milliseconds. The ratio is before p50 / after p50.",
        "",
        "| Operation | Before p50 | After p50 | Before p95 | After p95 | Ratio | "
        "95% interval |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name, case in data["cases"].items():
        s = case["summary"]
        b, a = (s[side] for side in SIDES)
        ci = s["ratio_ci95"]
        interval = f"{ci[0]:.2f}–{ci[1]:.2f}×" if ci else "—"
        lines.append(
            f"| {CASES[name]} | {b['median_ms']:.3f} | {a['median_ms']:.3f} | "
            f"{b['p95_ms']:.3f} | {a['p95_ms']:.3f} | {s['ratio']:.2f}× | {interval} |"
        )
    lines.extend(
        [
            "",
            "Hook generation times one CLI launch. Live refreshes include the "
            "hook, evaluation and a pipe round trip. Project changes include `cd`.",
            "Tool selection adds two timed steps, each with a prompt refresh. "
            "The shell selects the installed Node and then clears the override.",
            "Each sample checked exports, removals, working directory and PATH. "
            "Live samples also required a file-open event on the isolated CLI.",
            f"Intervals use {compare.RESAMPLES:,} paired bootstrap resamples at "
            f"{compare.MIN_PAIRS} pairs or more. All observations were retained.",
            "",
        ]
    )
    if "hook-env-bash" in data["cases"]:
        s = data["cases"]["hook-env-bash"]["summary"]
        b, a = (s[side] for side in SIDES)
        lines.extend(
            [
                f"Median script sizes were {b['stdout_bytes']:g} bytes before "
                f"and {a['stdout_bytes']:g} bytes after. Median CLI CPU times were "
                f"{b['cpu_ms']:.3f} ms and {a['cpu_ms']:.3f} ms respectively.",
                "",
            ]
        )
    return "\n".join(lines)


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    for side in SIDES:
        parser.add_argument(f"--{side}", required=True, type=Path)
    parser.add_argument("--case", action="append", choices=CASES)
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--runs", type=int, default=60)
    parser.add_argument("--warmup", type=int, default=8)
    parser.add_argument("--out", type=Path)
    options = parser.parse_args()
    for path in (options.before, options.after):
        if not path.is_absolute() or not path.is_file() or not os.access(path, os.X_OK):
            parser.error("provide absolute paths to trusted executables")
    if not 1 <= options.runs <= 1000 or not 0 <= options.warmup <= 100:
        parser.error("use 1–1000 measured pairs and 0–100 warmup pairs")
    if not options.check_only and (not options.out or options.out.exists()):
        parser.error("provide a new --out directory")
    return options


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    options = arguments()
    signal.signal(signal.SIGALRM, compare.timeout)
    data = {
        "started_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "system": f"{platform.system()} {platform.machine()}",
        "runs": options.runs,
        "warmup": options.warmup,
        "paired_bootstrap": {
            "resamples": compare.RESAMPLES,
            "seed": 731,
            "minimum_pairs": compare.MIN_PAIRS,
        },
        "cases": {},
    }
    # Use an invariant, shell-safe name regardless of caller paths or TMPDIR.
    with tempfile.TemporaryDirectory(prefix="mise-bash-", dir="/tmp") as tmp:
        binaries = {}
        for i, side in enumerate(SIDES):
            root = Path(tmp) / str(i)
            empty = Fixture(root / "empty", "empty")
            exe = root / "bin/mise"
            exe.parent.mkdir()
            shutil.copyfile(getattr(options, side), exe)
            exe.chmod(0o700)
            binaries[side] = exe
            data[side] = compare.describe(exe, empty)
        data["bash"] = compare.run(
            BASH, (*FLAGS, 'printf "%s" "$BASH_VERSION"'), empty
        )[0]
        for name in CASES:
            if options.case and name not in options.case:
                continue
            projects = {
                side: Projects(Path(tmp) / str(i) / name, binaries[side])
                for i, side in enumerate(SIDES)
            }
            result = measure(name, projects, options)
            if result:
                data["cases"][name] = result
            else:
                print(f"{name} checks passed", flush=True)
        for side in SIDES:
            for path in (binaries[side], getattr(options, side)):
                if digest(path) != data[side]["sha256"]:
                    raise compare.CheckError(
                        f"{side} executable changed during the comparison"
                    )
    if options.check_only:
        return
    options.out.mkdir(parents=True)
    with (options.out / "raw.json").open("x") as stream:
        json.dump(data, stream, indent=1)
        stream.write("\n")
    with (options.out / "summary.md").open("x") as stream:
        stream.write(report(data))
    for name, case in data["cases"].items():
        print(f"{name} {case['summary']['ratio']:.2f}×")


if __name__ == "__main__":
    try:
        main()
    except compare.CHECK_FAILURES as error:
        sys.exit(compare.diagnostic(error))
