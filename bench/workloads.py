"""Offline fixtures and independent output checks for both mise executables."""

import hashlib
import json
import os
import re
import shutil
import stat
import tomllib
from dataclasses import dataclass, replace
from functools import cache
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
import os
with open("records.jsonl", encoding="utf-8") as src:
    print(os.environ["BENCH_LABEL"], sum(json.loads(line)["id"] for line in src))
"""
NODE = "26.15.0"
OLD_NODE = "24.13.0"
NODE_VERSIONS = [f"{major}.{minor}.0" for major in (22, 24, 26) for minor in range(16)]
STATUS_CONFIG = """[tools]
node = "26"

[env]
BENCH_LABEL = "label-for-status"
BENCH_MODE = "mode-for-status"

[tasks.build]
description = "Build locally"
depends = ["lint"]
run = "echo build >> ran-task"

[tasks.lint]
description = "Check sources"
run = "echo lint >> ran-task"

[tasks.internal]
hide = true
run = "echo hidden >> ran-task"
"""
STATUS_LOCK = f"""lockfile_version = 3
[[tools.node]]
version = "{NODE}"
backend = "core:node"
specifiers = ["26"]
"""
EDIT_SOURCE = f"""# Project tools
[tools]
node = "{OLD_NODE}" # keep this note
[env]
BENCH_MODE = "local"
BENCH_KEEP = "untouched" # another note
[tasks.check]
run = "true"
"""
SHELL_ENV = """[env]
BENCH_NAME = "two words"
BENCH_QUOTE = "O'Connor"
BENCH_UNSET = false
_.path = ["./bin"]
"""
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

# A local CI graph exercises real task and tool dispatch. Its four programs
# print their identities, environment and argument boundaries instead of
# invoking a linter, formatter, package manager or interpreter.
PINNED_TASKS = r"""[env]
BENCH_PROFILE = "review"

[tasks."format:check"]
description = "Check Python and TOML formatting"
run = ["bench-ruff format --check src", "bench-taplo fmt --check mise.toml"]

[tasks.lint]
description = "Check source files and documentation"
run = ["bench-ruff check src", "bench-rumdl check docs"]

[tasks.test]
description = "Run unit tests"
run = 'bench-node test "unit suite"'

[tasks.ci]
description = "Run local project checks"
depends = ["format:check", "lint", "test"]
run = 'echo "done $BENCH_PROFILE"'
"""


@dataclass(frozen=True)
class Pin:
    name: str
    request: str
    version: str
    folder: str
    program: str

    def installation(self, root):
        return root / "data" / "installs" / self.folder / self.version

    def bindir(self, root):
        return self.installation(root) / (
            "bin" if self.name == "node" else ".mise-bins"
        )


PINS = (
    Pin("node", "26", NODE, "node", "node"),
    Pin("aqua:astral-sh/ruff", "0.17.8", "0.17.8", "aqua-astral-sh-ruff", "ruff"),
    Pin("aqua:tamasfe/taplo", "0.10.0", "0.10.0", "aqua-tamasfe-taplo", "taplo"),
    Pin("aqua:rvben/rumdl", "0.4.5", "0.4.5", "aqua-rvben-rumdl", "rumdl"),
)


def inventory_pin(index):
    prefix = ("github:example/", "aqua:example/", "cargo:", "npm:")[index % 4]
    program = f"widget{index:03}"
    name = prefix + program
    folder = name.replace(":", "-").replace("/", "-")
    return Pin(name, "1", f"1.{index}.2", folder, program)


INVENTORY = tuple(inventory_pin(i) for i in range(100))

FORMAT_INPUT = '# formatter workload\n[env]\nBENCH_PROFILE= "review"\n' + "".join(
    f'\n[tasks.job-{i:02}]\ndescription="Check {i}"\n'
    'depends=[ "prepare", "build"]\nrun="echo done"\n'
    for i in range(48)
)
FORMAT_EXPECTED = '# formatter workload\n[env]\nBENCH_PROFILE = "review"\n' + "".join(
    f'\n[tasks.job-{i:02}]\ndescription = "Check {i}"\n'
    'depends = ["prepare", "build"]\nrun = "echo done"\n'
    for i in range(48)
)


@dataclass(frozen=True)
class Case:
    name: str
    fixture: str
    args: tuple[str, ...]
    check: str
    first_use: bool = False

    @property
    def label(self):
        return f"cold-{self.name}" if self.first_use else self.name


DIRECT_PAYLOAD = Case(
    "direct-payload",
    "direct",
    ("/usr/bin/python3", "summarize.py"),
    "Python A/A control, no CLI",
)
PAYLOADS = ("payload", "exec-payload", DIRECT_PAYLOAD.name)


CASES = [
    Case("version", "empty", ("--version",), "one version line"),
    Case(
        "status-json",
        "status",
        ("status", "--json"),
        "trusted config, pinned Node, two env names and two visible tasks",
    ),
    Case(
        "status-100",
        "inventory",
        ("status", "--json"),
        "100 locked tools with newer versions installed, two tasks and two env names",
    ),
    Case(
        "pinned-ls-100",
        "inventory",
        ("ls", "--current", "--json"),
        "all current version and installation fields for 100 locked tools",
    ),
    Case(
        "shim-node",
        "shim",
        ("node", "--version", "a b", ""),
        "generated launcher selects Node stand-in, preserves environment and argv",
    ),
    Case("registry-node", "empty", ("registry", "node"), "core:node"),
    Case("registry", "empty", ("registry",), "1,106 registry rows"),
    Case("registry-json", "empty", ("registry", "--json"), "1,106 registry records"),
    Case("search-jq", "empty", ("search", "jq"), "five ranked results and URLs"),
    Case("backends", "empty", ("backends",), "all built-in backend names"),
    Case(
        "latest-installed",
        "tools",
        ("latest", "-i", "node"),
        "latest installed Node version",
    ),
    Case(
        "outdated-json",
        "empty",
        ("outdated", "--json", "node@27.1.0"),
        "missing exact request and argument source",
    ),
    Case(
        "upgrade-preview",
        "empty",
        ("upgrade", "--dry-run", "node@27.1.0"),
        "one missing install in a read-only preview",
    ),
    Case("list", "small", ("tasks", "--name-only"), "all 12 names in order"),
    Case("list-500", "many", ("tasks", "--name-only"), "500 names in order"),
    Case("upstream-list", "large", ("tasks", "--name-only"), "47 upstream names"),
    Case("tasks-json", "small", ("tasks", "--json"), "12 task records"),
    Case(
        "history",
        "history",
        ("tasks", "history", "--summary", "--json"),
        "100 tasks with ten recorded runs each",
    ),
    Case("vars", "vars", ("vars", "--json"), "100 configuration variables"),
    Case(
        "bare-exec",
        "empty",
        ("--no-config", "exec", "--", "/usr/bin/printf", r"ran\n"),
        "absolute executable, marker and failure propagation",
    ),
    Case(
        "path-exec",
        "disabled",
        ("--no-config", "exec", "--", "printf", r"<%s>\n", "two words", "x$y", ""),
        "PATH lookup, literal arguments and disabled config",
    ),
    Case("info", "small", ("tasks", "info", "start", "--json"), "task metadata"),
    Case("graph", "small", ("tasks", "deps", "finish", "--dot"), "4 graph edges"),
    Case("hello", "small", ("run", "-q", "hello"), "single shell output"),
    Case("file", "small", ("run", "-q", "hello-file"), "file task output"),
    Case("args", "small", ("run", "-q", "args", "--", "a b", "x$y"), "env and quoting"),
    Case(
        "usage",
        "usage",
        ("run", "-q", "greet", "--", "Ada Lovelace", "--language", "es"),
        "quoted positional and validated choice flag",
    ),
    Case(
        "dry-run",
        "dry-run",
        ("run", "--dry-run", "--no-timings", "-j", "1", "build"),
        "ordered plan, neither command writes",
    ),
    Case(
        "skip-if",
        "skip-if",
        ("run", "-q", "finish"),
        "condition runs once, task skipped, dependent runs",
    ),
    Case("diamond", "small", ("run", "-q", "-j", "1", "finish"), "shared dep once"),
    Case(
        "parallel",
        "small",
        ("run", "-q", "-j", "2", "--output", "interleave", "parallel"),
        "two overlapping 30 ms workers",
    ),
    Case("fresh", "small", ("run", "-q", "fresh"), "up-to-date output skipped"),
    Case(
        "payload",
        "payload",
        ("run", "-q", "payload"),
        "environment and sum of 20,000 JSON records",
    ),
    Case(
        "exec-payload",
        "payload",
        ("exec", "--", "python3", "summarize.py"),
        "same environment and JSON sum via exec",
    ),
    DIRECT_PAYLOAD,
    Case(
        "upstream-chain",
        "large",
        ("run", "-q", "--skip-tools", "-j", "1", "build:step8"),
        "eight upstream tasks in order",
    ),
    Case("env", "tools", ("env", "--json"), "local env and PATH"),
    Case(
        "env-template",
        "template",
        ("env", "--json"),
        "defaults, project variables, filters and joined paths",
    ),
    Case(
        "env-bash",
        "shell",
        ("env", "--shell", "bash"),
        "quoted exports, removal and PATH order",
    ),
    Case("nested-env", "tools", ("-C", "sub", "env", "--json"), "layered env and PATH"),
    Case("where", "tools", ("where", "node"), "install directory"),
    Case("which", "tools", ("which", "node"), "executable path"),
    Case("current", "tools", ("current", "node"), "active version"),
    Case("version-file", "version-file", ("current", "node"), "Node from .nvmrc"),
    Case(
        "settings-local",
        "version-file",
        ("settings", "ls", "--local", "--json"),
        "explicit version reader settings",
    ),
    Case("bin-paths", "tools", ("bin-paths",), "bin directory"),
    Case(
        "tool-installed",
        "versions",
        ("tool", "node", "--installed"),
        "48 installed Node versions in numeric order",
    ),
    Case(
        "tool-json",
        "versions",
        ("tool", "node", "--json"),
        "full Node record with 48 installs, source and backend metadata",
    ),
    Case("ls", "tools", ("ls", "--current", "--json"), "active installation"),
    Case("exec", "tools", ("exec", "--", "node", "ping"), "tool, arg and env"),
    Case("validate", "small", ("tasks", "validate"), "validate 12 tasks"),
    Case("validate-500", "many", ("tasks", "validate"), "validate 500 tasks"),
    Case(
        "config-list",
        "tools",
        ("-C", "sub", "config", "ls", "--json"),
        "both source records in precedence order",
    ),
    Case("config-get", "pinned", ("config", "get", "tools"), "complete tools table"),
    Case(
        "fmt-stdin",
        "format",
        ("fmt", "--stdin"),
        "48 tables from stdin, exact bytes and TOML values",
    ),
    Case(
        "pinned-ls",
        "pinned",
        ("ls", "--current", "--json"),
        "all four lock selections and source metadata",
    ),
    Case("pinned-env", "pinned", ("env", "--json"), "four pinned paths and profile"),
    Case(
        "pinned-bins",
        "bins",
        ("bin-paths", "--bin-names", "--json"),
        "five executable records including a symlink",
    ),
    Case(
        "pinned-check",
        "pinned",
        ("install", "--dry-run"),
        "all tools present, unchanged project and install tree",
    ),
    Case(
        "pinned-ci",
        "pinned",
        ("run", "-q", "-j", "1", "ci"),
        "four tasks, five mock tool calls and final join",
    ),
]

# These use identical commands and checks with a new fixture for every launch.
COLD = {"list-500", "hello", "pinned-env", "pinned-check", "pinned-ci"}
CASES += [replace(case, first_use=True) for case in CASES if case.name in COLD]

# A reused write would turn into a no-op after preflight. Recreate the entire
# project, tool store and CLI state for each call, including warmups and RSS.
CASES += [
    Case(
        "config-set",
        "edit",
        ("config", "set", "env.BENCH_MODE", "team review"),
        "change one value, verify bytes and read back",
        first_use=True,
    ),
    Case(
        "use-pin",
        "edit",
        ("use", "-q", "--pin", f"node@{NODE}"),
        "change existing pin, verify resolution. Rust also rebuilds links",
        first_use=True,
    ),
]


def history_rows(root, project):
    """Seed synthetic v1 records in the same layout as mise 2026.12.19."""

    def label(value):
        return hashlib.sha256(str(value).encode()).hexdigest()[:16]

    directory = root / "state" / "task-history" / label(project)
    directory.mkdir(parents=True)
    expected = []
    for i in range(100):
        name = f"check{i:03d}"
        runs = [
            {
                "task": name,
                "args": [],
                "started_at": f"2026-12-01T12:00:{j:02d}Z",
                "duration_ms": i + j,
                "status": "ok" if j < 9 else "failed",
                "exit_code": 0 if j < 9 else 1,
            }
            for j in range(10)
        ]
        data = {"version": 1, "root": str(project), "runs": runs}
        (directory / f"{label(name)}.json").write_text(json.dumps(data))
        expected.append(
            {
                "task": name,
                "runs": 10,
                "failures": 1,
                "median_ms": i + 4,
                "last_ms": i + 9,
                "last_status": "failed",
                "last_started_at": "2026-12-01T12:00:09Z",
            }
        )
    return expected


def script(path, contents):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(contents)
    path.chmod(0o755)


def pinned_project(root, project, *, inventory=False):
    config = "[tool_config]\nlocked = true\n\n[tools]\n"
    lock = "lockfile_version = 3\n"
    for pin in INVENTORY if inventory else PINS:
        backend = "core:node" if pin.name == "node" else pin.name
        config += f'"{pin.name}" = "{pin.request}"\n'
        lock += (
            f'\n[[tools."{pin.name}"]]\nversion = "{pin.version}"\n'
            f'backend = "{backend}"\nspecifiers = ["{pin.request}"]\n'
        )
        if inventory:
            for version in (pin.version, "1.110.0"):
                script(
                    pin.installation(root).parent
                    / version
                    / ".mise-bins"
                    / pin.program,
                    "#!/bin/sh\necho invoked > ran-tool\nexit 1\n",
                )
            continue
        script(
            pin.bindir(root) / f"bench-{pin.program}",
            f"""#!/bin/sh
printf '%s %s' '{pin.program}@{pin.version}' "$BENCH_PROFILE"
printf ' <%s>' "$@"
printf '\\n'
""",
        )
    if inventory:
        config += "\n[env]\n" + STATUS_CONFIG.split("[env]\n", 1)[1]
        (project / "mise.toml").write_text(config)
        (project / "mise.lock").write_text(lock)
        return
    # Without the lock a resolver might pick the newest available 26.x.
    script(
        root / "data/installs/node/26.18.0/bin/bench-node",
        "#!/bin/sh\necho unpinned\n",
    )
    (project / "mise.toml").write_text(config + "\n" + PINNED_TASKS)
    (project / "mise.lock").write_text(lock)


def snapshot(fixture):
    result = {}
    for tree in (fixture.project, fixture.root / "data/installs"):
        for path in tree.rglob("*"):
            info = path.lstat()
            contents = path.read_bytes() if stat.S_ISREG(info.st_mode) else None
            if stat.S_ISLNK(info.st_mode):
                contents = os.readlink(path)
            result[path] = (info.st_mode, info.st_mtime_ns, contents)
    return result


@cache
def records():
    return "".join(json.dumps({"id": i, "kind": "test"}) + "\n" for i in range(20000))


class Fixture:
    def __init__(self, root: Path, kind: str):
        self.root = root
        self.inventory = kind == "inventory"
        self.project = p = root / "project"
        self.install = root / "data" / "installs" / "node" / NODE
        self.stdin = None
        self.release = None
        self.env = {
            "PATH": "/usr/bin:/bin",
            "BLOOD_SHIM_OFF": "1",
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
            # An ambient group-writable umask would disable native history.
            path.mkdir(mode=0o700, parents=True)
            self.env[key] = str(path)
        p.mkdir()
        config = p / "mise.toml"
        if kind == "large":
            (p / "sub").mkdir()
            for name in ("mise.toml", "mise.lock", "sub/mise.toml"):
                shutil.copyfile(LARGE / f"{name}.in", p / name)
            for name in LARGE_SCRIPTS:
                script(p / "mise-tasks" / name, (LARGE / "scripts" / name).read_text())
        elif kind in ("small", "payload", "direct"):
            config.write_text(SMALL)
            script(p / "mise-tasks" / "hello-file", FILE_TASK)
            source = p / "input.dat"
            source.write_text("input\n")
            os.utime(source, (1600000000, 1600000000))
            (p / "output.dat").write_text("ready\n")
            (p / "summarize.py").write_text(PAYLOAD)
            (p / "records.jsonl").write_text(records())
            if kind == "direct":
                # Supply the project label since this A/A control skips mise.
                self.env["BENCH_LABEL"] = "snow day"
            if kind != "small":
                self.original = snapshot(self)
        elif kind == "dry-run":
            config.write_text(
                '[tasks.prepare]\nrun = "echo first >> marker"\n'
                '[tasks.build]\ndepends = ["prepare"]\nrun = "echo second >> marker"\n'
            )
        elif kind == "skip-if":
            config.write_text(
                '[tasks.check]\nskip_if = "echo checked >> probes"\n'
                'run = "echo unexpected >> marker"\n'
                '[tasks.finish]\ndepends = ["check"]\nrun = "echo done"\n'
            )
        elif kind == "usage":
            sample = Path(__file__).resolve().parents[1] / "examples/usage/mise.toml"
            shutil.copyfile(sample, config)
        elif self.inventory:
            pinned_project(root, p, inventory=True)
            self.original = snapshot(self)
        elif kind == "status":
            config.write_text(STATUS_CONFIG)
            (p / "mise.lock").write_text(STATUS_LOCK)
            # An unlocked resolver would select the newer 26.x. Neither
            # the tools nor the task bodies should run during inspection.
            for version in (NODE, "26.18.0"):
                script(
                    self.install.parent / version / "bin/node",
                    '#!/bin/sh\necho tool >> "${0%/*}/ran-tool"\nexit 99\n',
                )
            self.original = snapshot(self)
        elif kind == "history":
            self.expected = history_rows(root, p)
            config.write_text(
                "".join(f'[tasks.{r["task"]}]\nrun = "true"\n' for r in self.expected)
            )
        elif kind == "vars":
            self.expected = {f"tag{i}": f"item {i}" for i in range(100)}
            config.write_text(
                "[vars]\n" + "".join(f'{k} = "{v}"\n' for k, v in self.expected.items())
            )
        elif kind == "many":
            config.write_text(
                "".join(f'[tasks.{n}]\nrun = "true"\n' for n in NAMES_500)
            )
        elif kind == "template":
            config.write_text(
                """[vars]
project = "{{ get_env(name='RELEASE_LABEL', default=' local ') | trim | upper }}"
[env]
PROFILE = "{{ env.MODE | default(value='dev') }}"
NAME = "{{ vars.project ~ '-' ~ env.PROFILE }}"
ROOT = "{{ [config_root, 'build'] | join_path }}"
"""
            )
            self.original = snapshot(self)
        elif kind == "version-file":
            config.write_text(
                '[settings]\nidiomatic_version_file_enable_tools = ["node"]\n'
            )
            (p / ".nvmrc").write_text("v26 # project release\n")
            for version in (OLD_NODE, NODE):
                script(
                    self.install.parent / version / "bin/node",
                    f"#!/bin/sh\necho node-{version}\n",
                )
            self.original = snapshot(self)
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
        elif kind == "format":
            self.stdin = root / "input.toml"
            self.stdin.write_text(FORMAT_INPUT)
        elif kind == "disabled":
            # This is deliberately invalid. --no-config must ignore it entirely.
            config.write_text("invalid = [\n")
            self.original = snapshot(self)
        elif kind == "shell":
            self.env["BENCH_UNSET"] = "inherited"
            config.write_text(SHELL_ENV)
            (p / "bin").mkdir()
            self.original = snapshot(self)
        elif kind in ("versions", "edit"):
            config.write_text(
                EDIT_SOURCE if kind == "edit" else f'[tools]\nnode = "{NODE}"\n'
            )
            config.chmod(0o640)
            versions = (OLD_NODE, NODE) if kind == "edit" else NODE_VERSIONS
            for version in reversed(versions):
                script(
                    self.install.parent / version / "bin/node",
                    f"#!/bin/sh\necho node-{version}\n",
                )
            self.original = snapshot(self)
        elif kind in ("pinned", "bins"):
            pinned_project(root, p)
            if kind == "bins":
                (self.install / "bin/bench-npm").symlink_to("bench-node")
                (self.install / "bin/notes").write_text("not executable\n")
            self.original = snapshot(self)
        elif kind not in ("empty", "shim"):
            raise ValueError(kind)


class CheckError(ValueError):
    """A public error. Include only harness labels and fixed diagnostics."""


def expect(actual, expected):
    if actual != expected:
        raise CheckError("result did not match the fixture")


def release_identity(stdout, stderr, *, python=False):
    """Accept released client formats, excluding arbitrary build metadata."""
    if not stderr and len(stdout) <= 128:
        if python:
            match = re.fullmatch(r"Python ([0-9]+\.[0-9]+\.[0-9]+)\n", stdout)
            if match:
                return "Python", match[1]
        else:
            release = r"[0-9]{4}\.[0-9]{1,2}\.[0-9]{1,2}"
            platform = r" linux-x64(?: \([0-9]{4}-[0-9]{2}-[0-9]{2}\))?"
            rust = re.fullmatch(
                rf"mise ({release})(?:{platform})?\n", stdout
            ) or re.fullmatch(rf"({release}){platform}\n", stdout)
            if rust:
                return "mise", rust[1]
            blood = re.fullmatch(
                r"miseblood ([0-9]+\.[0-9]+\.[0-9]+)"
                rf"(?: \(mise {release} compatibility target\))?\n",
                stdout,
            )
            if blood:
                return "miseblood", blood[1]
    raise CheckError("unexpected release identity or version diagnostics")


def check_edit(name, fixture, binary, stdout, stderr):
    """Check the exact edit and account separately for Rust's generated links."""
    expect((stdout, stderr), ("", ""))
    config = fixture.project / "mise.toml"
    before = fixture.original.copy()
    after = snapshot(fixture)
    mode, _, source = before.pop(config)
    expect(source, EDIT_SOURCE.encode())
    changed_mode, _, contents = after.pop(config)
    expect(changed_mode, mode)
    links = set()
    shims = list((fixture.root / "data/shims").glob("*"))
    if name == "config-set":
        expected = EDIT_SOURCE.replace('"local"', '"team review"')
        expect(shims, [])
    elif name == "use-pin":
        expected = EDIT_SOURCE.replace(OLD_NODE, NODE)
        # Updating aliases can change the parent directory's mtime. Existing
        # slots, executables, permissions and all other files must stay intact.
        base = fixture.install.parent
        expect(after.pop(base)[0], before.pop(base)[0])
        links = after.keys() - before.keys()
        for path in links:
            expect(path.parent, base)
            expect(stat.S_ISLNK(after.pop(path)[0]), True)
            if path.resolve(strict=True) not in (base / OLD_NODE, fixture.install):
                raise ValueError("unexpected runtime alias target")
        if shims:
            expect(shims, [fixture.root / "data/shims/node"])
            expect(shims[0].is_symlink() and shims[0].samefile(binary), True)
    else:
        raise ValueError(f"missing edit check for {name}")
    expect(contents, expected.encode())
    expect(after, before)
    return {"node_aliases": len(links), "node_shim": bool(shims)}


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


def check_pinned(name, fixture, stdout, stderr):
    # Both clients name themselves in this diagnostic. Match the entire line.
    if name == "pinned-check" and stderr == "miseblood all tools are installed\n":
        stderr = "mise all tools are installed\n"
    expect(stderr, "mise all tools are installed\n" if name == "pinned-check" else "")
    if name == "pinned-check":
        expect(stdout, "")
    elif name == "config-get":
        expect(tomllib.loads(stdout), {pin.name: pin.request for pin in PINS})
    elif name in ("pinned-ls", "pinned-ls-100"):
        source = {"type": "mise.toml", "path": str(fixture.project / "mise.toml")}
        expected = {
            pin.name: [
                {
                    "version": pin.version,
                    "requested_version": pin.request,
                    "install_path": str(pin.installation(fixture.root)),
                    "source": source,
                    "installed": True,
                    "active": True,
                }
            ]
            for pin in (INVENTORY if fixture.inventory else PINS)
        }
        rows = json.loads(stdout, object_pairs_hook=status_fields)
        expect(json.dumps(rows, sort_keys=True), json.dumps(expected, sort_keys=True))
    elif name == "pinned-env":
        bins = ":".join(str(pin.bindir(fixture.root)) for pin in PINS)
        expect(
            json.loads(stdout),
            {"BENCH_PROFILE": "review", "PATH": f"{bins}:/usr/bin:/bin"},
        )
    elif name == "pinned-bins":
        programs = [pin.bindir(fixture.root) / f"bench-{pin.program}" for pin in PINS]
        programs.append(fixture.install / "bin/bench-npm")
        expected = [
            {"name": p.name, "path": str(p), "symlink": p.name == "bench-npm"}
            for p in sorted(programs, key=lambda p: p.name)
        ]
        expect(json.loads(stdout), expected)
    elif name == "pinned-ci":
        groups = (
            (
                "ruff@0.17.8 review <format> <--check> <src>",
                "taplo@0.10.0 review <fmt> <--check> <mise.toml>",
            ),
            ("ruff@0.17.8 review <check> <src>", "rumdl@0.4.5 review <check> <docs>"),
            (f"node@{NODE} review <test> <unit suite>",),
        )
        # Independent prerequisites may run in any order. Commands within
        # each task must stay in order and the join must be last.
        lines = stdout.splitlines()
        expect(lines[-1:], ["done review"])
        expect(sorted(lines[:-1]), sorted(line for group in groups for line in group))
        for group in groups:
            expect(tuple(line for line in lines if line in group), group)
    else:
        raise ValueError(f"missing check for {name}")
    expect(snapshot(fixture), fixture.original)


def expected_status(fixture):
    source = str(fixture.project / "mise.toml")
    declarations = tomllib.loads(STATUS_CONFIG)
    return {
        "version": fixture.status_version,
        "cwd": str(fixture.project),
        "config_files": [{"path": source, "global": False, "loaded": True}],
        "tools": [
            {
                "name": pin.name,
                "request": pin.request,
                "version": pin.version,
                "installed": True,
                "source": source,
                "global": False,
                "resolved": True,
            }
            for pin in (INVENTORY if fixture.inventory else PINS[:1])
        ],
        "tasks": [
            {
                "name": name,
                "description": task["description"],
                "source": source,
                "global": False,
            }
            for name, task in declarations["tasks"].items()
            if not task.get("hide")
        ],
        "env": {
            "names": list(declarations["env"]),
            "required": [],
            "files": [],
            "scripts": [],
            "paths": [],
            "venvs": [],
            "modules": [],
        },
        "lockfiles": [str(fixture.project / "mise.lock")],
    }


def status_fields(pairs):
    fields = dict(pairs)
    if len(pairs) != len(fields):
        raise CheckError("repeated status field")
    return fields


def validate(name: str, fixture: Fixture, stdout: str, stderr: str):
    p = fixture.project
    if stderr and name not in ("dry-run", "pinned-check"):
        raise CheckError("unexpected CLI diagnostics")
    if name in ("outdated-json", "upgrade-preview"):
        # Both trees start empty. Rust can write bookkeeping to the isolated
        # state directory, but neither command should edit the project or store.
        expect(list(p.iterdir()), [])
        expect(list((fixture.root / "data").iterdir()), [])
    if name == "version":
        release_identity(stdout, stderr)
        if fixture.release is not None and fixture.release != stdout:
            raise CheckError("client release changed during comparison")
    elif name in ("status-json", "status-100"):
        # Preserve boolean types, reject extra fields such as env values and
        # keep the report itself out of failure messages.
        actual = json.loads(stdout, object_pairs_hook=status_fields)
        expected = expected_status(fixture)
        if fixture.inventory:
            # Tool order differs across clients. Compare every field by name.
            for report in (actual, expected):
                report["tools"].sort(key=lambda item: item["name"])
        if stderr or json.dumps(actual, sort_keys=True) != json.dumps(
            expected, sort_keys=True
        ):
            raise CheckError("unexpected status report or diagnostics")
        expect(snapshot(fixture), fixture.original)
    elif name in ("registry", "registry-json", "search-jq", "backends"):
        # Compare the entire v2026.12.19 Linux x64 output, including order.
        expected = {
            "registry": (
                "3473a75b4df49e0e306173201d221269d23311cc8827d21ea1cd14d992f8efa1"
            ),
            "registry-json": (
                "3c9fbced583aec35a08aa5cc1d2e7f1ddb2c12a186a72bcb995d88165a4f5cb2"
            ),
            "search-jq": (
                "9b1e27664726d0220aca8205d857a4c7ad4f699c90c907d9eae43b93a4add870"
            ),
            "backends": (
                "65d7fe9885bb07852bd8248b0eddc73a4d61b9784c2ad7b87e9f16f567d2ef20"
            ),
        }
        expect(hashlib.sha256(stdout.encode()).hexdigest(), expected[name])
        expect(stderr, "")
    elif name == "registry-node":
        expect((stdout, stderr), ("core:node\n", ""))
    elif name == "env-template":
        expect(
            json.loads(stdout),
            {
                "NAME": "LOCAL-dev",
                "PROFILE": "dev",
                "ROOT": str(fixture.project / "build"),
                "PATH": "/usr/bin:/bin",
            },
        )
        expect(stderr, "")
        expect(snapshot(fixture), fixture.original)
    elif name == "settings-local":
        expect(json.loads(stdout), {"idiomatic_version_file_enable_tools": ["node"]})
        expect(stderr, "")
        expect(snapshot(fixture), fixture.original)
    elif name == "version-file":
        expect((stdout, stderr), (f"{NODE}\n", ""))
        expect(snapshot(fixture), fixture.original)
    elif name == "latest-installed":
        expect((stdout, stderr), (f"{NODE}\n", ""))
    elif name == "outdated-json":
        expect(
            json.loads(stdout),
            {
                "node": {
                    "name": "node",
                    "requested": "27.1.0",
                    "current": None,
                    "bump": None,
                    "latest": "27.1.0",
                    "source": {"type": "argument"},
                }
            },
        )
        expect(stderr, "")
    elif name == "upgrade-preview":
        expect((stdout, stderr), ("Would install node@27.1.0\n", ""))
    elif name == "dry-run":
        expect(stdout, "")
        expect(
            stderr.splitlines(),
            [
                "[prepare] $ echo first >> marker",
                "[build] $ echo second >> marker",
            ],
        )
        expect((p / "marker").exists(), False)
    elif name == "skip-if":
        expect((stdout, stderr), ("done\n", ""))
        expect((p / "probes").read_text(), "checked\n")
        expect((p / "marker").exists(), False)
    elif name == "usage":
        expect(stdout, "Hola, Ada Lovelace\n")
        expect(stderr, "")
    elif name in ("vars", "history"):
        expect(json.loads(stdout), fixture.expected)
        expect(stderr, "")
    elif name == "bare-exec":
        expect((stdout, stderr), ("ran\n", ""))
    elif name in PAYLOADS:
        expect((stdout, stderr), (f"snow day {sum(range(20000))}\n", ""))
        expect(snapshot(fixture), fixture.original)
    elif name == "tool-json":
        expect(stderr, "")
        expect(
            json.loads(stdout),
            {
                "backend": "core:node",
                "description": None,
                "url": None,
                "deprecated": None,
                "installed_versions": NODE_VERSIONS,
                "requested_versions": [NODE],
                "active_versions": [NODE],
                "config_source": {"type": "mise.toml", "path": str(p / "mise.toml")},
                "tool_options": {
                    "os": None,
                    "depends": None,
                    "install_env": {},
                    "lazy": None,
                    "lazy_bins": [],
                    "auto_update": None,
                },
                "security": [
                    {"type": "checksum", "algorithm": "sha256"},
                    {"type": "gpg"},
                ],
            },
        )
        expect(snapshot(fixture), fixture.original)
    elif name in ("path-exec", "env-bash", "tool-installed"):
        if name == "path-exec":
            expected = "<two words>\n<x$y>\n<>\n"
        elif name == "tool-installed":
            expected = " ".join(NODE_VERSIONS) + "\n"
        else:
            # Match literal single quotes and escaping without evaluating code.
            path = str(p / "bin").replace("'", "'\\''")
            expected = (
                "unset BENCH_UNSET\n"
                "export BENCH_NAME='two words'\n"
                "export BENCH_QUOTE='O'\\''Connor'\n"
                f"export PATH='{path}:/usr/bin:/bin'\n"
            )
        expect((stdout, stderr), (expected, ""))
        expect(snapshot(fixture), fixture.original)
    elif name.startswith("pinned-") or name == "config-get":
        check_pinned(name, fixture, stdout, stderr)
    elif name in ("validate", "validate-500"):
        count = len(TASKS) if name == "validate" else len(NAMES_500)
        expect(stdout, f"✓ All {count} task(s) validated successfully\n")
        expect(stderr, "")
    elif name == "config-list":
        expect(
            json.loads(stdout),
            [
                {"path": str(p / "sub/mise.toml"), "tools": [], "override": False},
                {"path": str(p / "mise.toml"), "tools": ["node"], "override": False},
            ],
        )
        expect(stderr, "")
    elif name == "fmt-stdin":
        expect(stdout, FORMAT_EXPECTED)
        expect(tomllib.loads(stdout), tomllib.loads(FORMAT_INPUT))
        expect(stderr, "")
        expect(list(p.iterdir()), [])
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
        usage = row["usage_spec"]
        expect((usage["name"], usage["bin"]), ("start", "start"))
        expect(usage["cmd"]["help"], "Start the build")
        expect(usage["cmd"]["aliases"], ["begin"])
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
                "PATH": f"{fixture.install}/bin:/usr/bin:/bin",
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
        expect(row["install_path"], str(fixture.install))
    else:
        install = fixture.install
        expected = {
            "hello": "hello",
            "file": "hello from file",
            "args": "<snow day>\n<ready>\n<a b>\n<x$y>",
            "upstream-chain": "\n".join(f"build {i}" for i in range(1, 9)),
            "where": str(install),
            "which": f"{install}/bin/node",
            "current": NODE,
            "bin-paths": f"{install}/bin",
            "exec": "fake-node normal ping",
        }
        expect(stdout, f"{expected[name]}\n")


def paired_env(settings):
    """Share only reviewed fixture paths between the two isolated clients."""
    env = settings.copy()
    for key in (
        "CONFIG_FILE",
        "GLOBAL_CONFIG_FILE",
        "GLOBAL_CONFIG_ROOT",
        "SYSTEM_CONFIG_FILE",
        "CONFIG_DIR",
        "DATA_DIR",
        "CACHE_DIR",
        "STATE_DIR",
        "SHIMS_DIR",
        "INSTALLS_DIR",
        "SYSTEM_DIR",
        "SYSTEM_CONFIG_DIR",
        "SYSTEM_DATA_DIR",
        "SYSTEM_SHIMS_DIR",
        "SYSTEM_PLUGINS_DIRS",
        "TRUSTED_CONFIG_PATHS",
        "CEILING_PATHS",
    ):
        original, native = f"MISE_{key}", f"MISEBLOOD_{key}"
        if original in env:
            env[native] = env[original]
        else:
            env.pop(native, None)
    return env
