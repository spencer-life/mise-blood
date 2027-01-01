"""Synthetic bbench reports keep the optional runner out of the CI dependencies."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import bbench_compare as bc

COMMANDS = ["private/before registry node", "private/after registry node"]
STDOUT = "core:node\n"
DIGEST = hashlib.sha256(STDOUT.encode()).hexdigest()


def example():
    rows = []
    for i, side in enumerate(("before", "after")):
        rows.append(
            {
                "name": side,
                "command": COMMANDS[i],
                "disqualified": False,
                "parity": {
                    "checked": True,
                    "status": ("BASELINE", "PASS")[i],
                    "matches_baseline": True,
                    "exit_code": 0,
                    "sorted": False,
                    "parity_hash": "sha256",
                    "digest": DIGEST,
                },
                "stats": {"median_s": (2 - i) / 1000},
                "samples": [
                    {
                        "round": n,
                        "seq": seq,
                        "exit_code": 0,
                        "wall_ns": (2 - i) * 1_000_000,
                    }
                    for n, seq in enumerate(((0, 3), (1, 2))[i])
                ],
            }
        )
    return {
        "schema": "bbench.v1",
        "version": "bbench 0.1.0",
        "host": "private hostname",
        "notes": ["private machine details"],
        "config": {
            "shell": "none",
            "runs": 2,
            "warmup": 1,
            "order": "ABBA",
            "verify": True,
            "verify_sort": False,
            "ignore_failure": False,
            "parity_hash": "sha256",
            "cwd": "private project",
        },
        "parity_checked": True,
        "parity_ok": True,
        "results": rows,
    }


class BbenchTests(unittest.TestCase):
    def test_only_checked_fields_survive(self):
        data = bc.checked_results(example(), COMMANDS, DIGEST, 2, 1)
        self.assertEqual(data["before"]["wall_ns"], [2_000_000, 2_000_000])
        self.assertEqual(data["ratio"], 2)
        self.assertNotIn("private", json.dumps(data))

    def test_rejects_drift_and_failed_rounds(self):
        for path, bad in (
            (("version",), "other"),
            (("config", "shell"), "sh"),
            (("config", "verify"), False),
            (("config", "verify_sort"), True),
            (("parity_ok",), False),
            (("results", 0, "parity", "digest"), "wrong"),
            (("results", 1, "command"), "wrong"),
            (("results", 1, "samples", 1, "exit_code"), 1),
            (("results", 1, "samples", 1, "seq"), 3),
            (("results", 1, "stats", "median_s"), 0),
        ):
            with self.subTest(path=path):
                report = example()
                node = report
                for key in path[:-1]:
                    node = node[key]
                node[path[-1]] = bad
                with self.assertRaises(ValueError):
                    bc.checked_results(report, COMMANDS, DIGEST, 2, 1)

    def test_unexpected_history_in_either_store_invalidates_the_control(self):
        case = bc.SELECTED["registry-node"]

        def run(binary, args, fixture):
            if binary != "bbench":
                return STDOUT, "", {}
            records = fixture.root / "state" / subdir / "task-history" / "project"
            records.mkdir(parents=True)
            (records / "run.json").write_text("{}")
            Path(args[args.index("--json") + 1]).write_text(json.dumps(example()))
            return "", "", {}

        for subdir in ("", "miseblood"):
            with (
                self.subTest(store=subdir),
                tempfile.TemporaryDirectory() as tmp,
                patch.object(bc.compare, "run", run),
                self.assertRaisesRegex(ValueError, "history was written"),
            ):
                fixture = bc.fixture(Path(tmp), "empty")
                bc.measure(
                    case, "bbench", ("private/before", "private/after"), fixture, 2, 1
                )

    def test_direct_mode_and_independent_postflight(self):
        case = bc.SELECTED["registry-node"]
        calls = []

        def run(binary, args, f):
            calls.append(binary)
            if binary != "bbench":
                return (STDOUT if len(calls) < 5 else "wrong\n"), "", {}
            self.assertEqual(args[args.index("--shell") + 1], "none")
            self.assertEqual(args[args.index("--verify-hash") + 1], "sha256")
            self.assertIn("--verify", args)
            self.assertEqual(list(args[-2:]), COMMANDS)
            self.assertEqual(f.env["BLOOD_SHIM_OFF"], "1")
            self.assertEqual(f.env["MISE_TASK_HISTORY"], "0")
            self.assertEqual(f.env["MISE_OFFLINE"], "1")
            self.assertNotIn("MISEBLOOD_FALLBACK", f.env)
            env = bc.compare.benchmark_env(f)
            self.assertNotIn("MISEBLOOD_USE_MISE_DIRS", env)
            self.assertEqual(env["MISEBLOOD_TRUSTED_CONFIG_PATHS"], str(f.project))
            self.assertEqual(env["MISEBLOOD_DATA_DIR"], env["MISE_DATA_DIR"])
            Path(args[args.index("--json") + 1]).write_text(json.dumps(example()))
            return "", "", {}

        with tempfile.TemporaryDirectory() as tmp, patch.object(bc.compare, "run", run):
            f = bc.fixture(Path(tmp), "empty")
            binaries = ("private/before", "private/after")
            with self.assertRaisesRegex(ValueError, "fixture checks"):
                bc.measure(case, "bbench", binaries, f, 2, 1)
        self.assertEqual(calls, [*binaries, "bbench", *binaries])
