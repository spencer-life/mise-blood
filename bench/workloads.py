"""Offline fixtures and independent output checks for both mise executables."""

import json
import os
import re
import shutil
import tomllib
from dataclasses import dataclass
from pathlib import Path

LARGE = Path(__file__).resolve().parent / "fixtures" / "large"
SMALL = r"""[env]
BENCH_LABEL = "snow day"

[tasks]
hello = "echo hello"

[tasks.start]
alias = "begin"
description = "Start the build"
run = "echo start"

[tasks.left]
depends = ["start"]
run = "echo left"

[tasks.right]
depends = ["start"]
run = "echo right"

[tasks.finish]
depends = ["left", "right"]
run = "echo finish"

[tasks.args]
env = { BENCH_TARGET = "ready" }
run = 'printf "<%s>\n" "$BENCH_LABEL" "$BENCH_TARGET"'

[tasks.fresh]
sources = ["input.dat"]
outputs = ["output.dat"]
run = "echo rebuilt > output.dat; echo rebuilt"

[tasks.worker-a]
run = "echo a:begin >> overlap; sleep 0.03; echo a:end >> overlap"

[tasks.worker-b]
run = "echo b:begin >> overlap; sleep 0.03; echo b:end >> overlap"

[tasks.parallel]
depends = ["worker-a", "worker-b"]
run = "echo joined"

[tasks.payload]
run = "python3 summarize.py"
"""
FILE_TASK = """#!/bin/sh
#MISE description="Run the script"
echo hello from file
"""
PAYLOAD = """import json
with open("records.jsonl", encoding="utf-8") as src:
    print(sum(json.loads(line)["id"] for line in src))
"""
NODE = "26.15.0"
NAMES_500 = [f"job-{i:03}" for i in range(500)]
LARGE_SCRIPTS = (
    "lint/clippy",
    "lint/fmt",
    "lint/shellcheck",
    "release-plz",
    "render",
    "test-e2e",
)
NAMES_LARGE = sorted(
    [
        f"{group}:step{i}"
        for group in ("build", "docs", "lint", "release", "test")
        for i in range(1, 9)
    ]
    + ["flamegraph"]
    + [name.replace("/", ":") for name in LARGE_SCRIPTS]
)
TASKS = tomllib.loads(SMALL)["tasks"]
TASKS["hello"] = {"run": TASKS["hello"]}
TASKS["hello-file"] = {"description": "Run the script"}


@dataclass(frozen=True)
class Case:
    name: str
    fixture: str
    args: tuple[str, ...]
    check: str


CASES = [
    Case("version", "empty", ("--version",), "one version line"),
    Case("list", "small", ("tasks", "--name-only"), "all 12 names in order"),
    Case("list-500", "many", ("tasks", "--name-only"), "500 names in order"),
    Case("upstream-list", "large", ("tasks", "--name-only"), "47 upstream names"),
    Case("tasks-json", "small", ("tasks", "--json"), "12 task records"),
    Case("info", "small", ("tasks", "info", "start", "--json"), "task metadata"),
    Case("graph", "small", ("tasks", "deps", "finish", "--dot"), "4 graph edges"),
    Case("hello", "small", ("run", "-q", "hello"), "single shell output"),
    Case("file", "small", ("run", "-q", "hello-file"), "file task output"),
    Case("args", "small", ("run", "-q", "args", "--", "a b", "x$y"), "env and quoting"),
    Case("diamond", "small", ("run", "-q", "-j", "1", "finish"), "shared dep once"),
    Case(
        "parallel",
        "small",
        ("run", "-q", "-j", "2", "--output", "interleave", "parallel"),
        "two overlapping 30 ms workers",
    ),
    Case("fresh", "small", ("run", "-q", "fresh"), "up-to-date output skipped"),
    Case("payload", "small", ("run", "-q", "payload"), "sum 20,000 JSON records"),
    Case(
        "upstream-chain",
        "large",
        ("run", "-q", "--skip-tools", "-j", "1", "build:step8"),
        "eight upstream tasks in order",
    ),
    Case("env", "tools", ("env", "--json"), "local env and PATH"),
    Case("nested-env", "tools", ("-C", "sub", "env", "--json"), "layered env and PATH"),
    Case("where", "tools", ("where", "node"), "install directory"),
    Case("which", "tools", ("which", "node"), "executable path"),
    Case("current", "tools", ("current", "node"), "active version"),
    Case("bin-paths", "tools", ("bin-paths",), "bin directory"),
    Case("ls", "tools", ("ls", "--current", "--json"), "active installation"),
    Case("exec", "tools", ("exec", "--", "node", "ping"), "tool, arg and env"),
]


def script(path, contents):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(contents)
    path.chmod(0o755)


class Fixture:
    def __init__(self, root: Path, kind: str):
        self.root = root
        self.project = p = root / "project"
        self.install = root / "data" / "installs" / "node" / NODE
        self.env = {
            "PATH": "/usr/bin:/bin",
            "LANG": "C.UTF-8",
            "SHELL": "/bin/sh",
            "NO_COLOR": "1",
            "MISE_OFFLINE": "1",
            "MISE_AUTO_INSTALL": "0",
            "MISE_TRUSTED_CONFIG_PATHS": str(p),
            "MISE_CEILING_PATHS": str(root),
        }
        for key in (
            "HOME",
            "TMPDIR",
            "MISE_DATA_DIR",
            "MISE_STATE_DIR",
            "MISE_CACHE_DIR",
            "MISE_CONFIG_DIR",
            "MISE_SYSTEM_CONFIG_DIR",
            "MISE_SYSTEM_DATA_DIR",
            "MISE_SYSTEM_PLUGINS_DIRS",
        ):
            path = root / key.removeprefix("MISE_").removesuffix("_DIR").lower()
            path.mkdir(parents=True)
            self.env[key] = str(path)
        p.mkdir()
        config = p / "mise.toml"
        if kind == "large":
            (p / "sub").mkdir()
            for name in ("mise.toml", "mise.lock", "sub/mise.toml"):
                shutil.copyfile(LARGE / f"{name}.in", p / name)
            for name in LARGE_SCRIPTS:
                script(p / "mise-tasks" / name, (LARGE / "scripts" / name).read_text())
        elif kind == "small":
            config.write_text(SMALL)
            script(p / "mise-tasks" / "hello-file", FILE_TASK)
            source = p / "input.dat"
            source.write_text("input\n")
            os.utime(source, (1600000000, 1600000000))
            (p / "output.dat").write_text("ready\n")
            (p / "summarize.py").write_text(PAYLOAD)
            with (p / "records.jsonl").open("w") as f:
                for i in range(20000):
                    print(json.dumps({"id": i, "kind": "test"}), file=f)
        elif kind == "many":
            config.write_text(
                "".join(f'[tasks.{n}]\nrun = "true"\n' for n in NAMES_500)
            )
        elif kind == "tools":
            config.write_text(
                f'[tools]\nnode = "{NODE}"\n[env]\nBENCH_MODE = "normal"\n'
                'BENCH_ROOT = "parent"\n'
            )
            (p / "sub").mkdir()
            (p / "sub" / "mise.toml").write_text('[env]\nBENCH_MODE = "nested"\n')
            script(
                self.install / "bin" / "node",
                '#!/bin/sh\necho "fake-node $BENCH_MODE $1"\n',
            )
        elif kind != "empty":
            raise ValueError(kind)


def expect(actual, expected):
    if actual != expected:
        raise ValueError(f"expected {str(expected)[:200]!r}, got {str(actual)[:200]!r}")


def check_task(project, row):
    name = row["name"]
    task = TASKS[name]
    file = str(project / "mise-tasks" / name) if name == "hello-file" else None
    expect(row["file"], file)
    expect(row["description"], task.get("description", ""))
    expect(row["aliases"], [task["alias"]] if "alias" in task else [])
    expect(row["depends"], task.get("depends", []))
    expect(row["run"], [task["run"]] if "run" in task else [])
    for key in ("sources", "outputs"):
        expect(row[key], task.get(key, []))


def check_dot(stdout):
    labels = dict(re.findall(r'(\w+)\s*\[\s*label\s*=\s*"(\w+)"', stdout))
    edges = re.findall(r'"?(\w+)"?\s*->\s*"?(\w+)"?', stdout)
    expect(
        sorted((labels.get(a, a), labels.get(b, b)) for a, b in edges),
        [
            ("finish", "left"),
            ("finish", "right"),
            ("left", "start"),
            ("right", "start"),
        ],
    )


def validate(name: str, fixture: Fixture, stdout: str):
    p, install = fixture.project, fixture.install
    if name == "version":
        if len(stdout.splitlines()) != 1 or not re.search(r"\d+\.\d+", stdout):
            raise ValueError("expected one line with a version number")
    elif name in ("list", "list-500", "upstream-list"):
        expected = {
            "list": sorted(TASKS),
            "list-500": NAMES_500,
            "upstream-list": NAMES_LARGE,
        }
        expect(stdout.splitlines(), expected[name])
    elif name == "tasks-json":
        rows = json.loads(stdout)
        expect(sorted(row["name"] for row in rows), sorted(TASKS))
        for row in rows:
            check_task(p, row)
    elif name == "info":
        row = json.loads(stdout)
        expect(row["name"], "start")
        check_task(p, row)
    elif name == "graph":
        check_dot(stdout)
    elif name == "diamond":
        lines = stdout.splitlines()
        expect(len(lines), 4)
        expect(
            [lines[0], *sorted(lines[1:3]), lines[3]],
            ["start", "left", "right", "finish"],
        )
    elif name == "parallel":
        expect(stdout, "joined\n")
        events = (p / "overlap").read_text().splitlines()
        expect(sorted(events[:2]), ["a:begin", "b:begin"])
        expect(sorted(events[2:]), ["a:end", "b:end"])
    elif name == "fresh":
        expect(stdout, "")
        expect((p / "output.dat").read_text(), "ready\n")
    elif name in ("env", "nested-env"):
        expect(
            json.loads(stdout),
            {
                "BENCH_MODE": "nested" if name == "nested-env" else "normal",
                "BENCH_ROOT": "parent",
                "PATH": f"{install}/bin:/usr/bin:/bin",
            },
        )
    elif name == "ls":
        rows = json.loads(stdout)
        expect(list(rows), ["node"])
        expect(len(rows["node"]), 1)
        row = rows["node"][0]
        expect(row["installed"], True)
        expect(row["active"], True)
        expect(row["version"], NODE)
        expect(row["install_path"], str(install))
    else:
        expected = {
            "hello": "hello",
            "file": "hello from file",
            "args": "<snow day>\n<ready>\n<a b>\n<x$y>",
            "payload": str(sum(range(20000))),
            "upstream-chain": "\n".join(f"build {i}" for i in range(1, 9)),
            "where": str(install),
            "which": f"{install}/bin/node",
            "current": NODE,
            "bin-paths": f"{install}/bin",
            "exec": "fake-node normal ping",
        }
        expect(stdout, f"{expected[name]}\n")
