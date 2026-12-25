#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Unit and preflight tests; these are not native compiler benchmarks."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zlib
import benchmark_preview as bench


class BenchmarkHelpers(unittest.TestCase):
    def test_job_flags_are_fixed_and_bounded(self):
        for jobs in range(1, bench.MAX_BAZEL_JOBS + 1):
            with self.subTest(jobs=jobs):
                self.assertEqual(bench.bazel_jobs_flag(jobs), f"--jobs={jobs}")
                self.assertEqual(bench.parse_jobs(str(jobs)), jobs)
        self.assertEqual(bench.parse_jobs("0002"), 2)
        for jobs in (0, -1, bench.MAX_BAZEL_JOBS + 1, True, 1.0, "2",
                     "2 --keep_going", "2; echo injected", None):
            with self.subTest(jobs=jobs):
                with self.assertRaises(ValueError):
                    bench.bazel_jobs_flag(jobs)
        for text in ("", "0", "-1", str(bench.MAX_BAZEL_JOBS + 1),
                     "2 --keep_going", "2\n--keep_going", "2; echo injected"):
            with self.subTest(text=text):
                with self.assertRaises(argparse.ArgumentTypeError):
                    bench.parse_jobs(text)

    def test_cli_rejects_bad_jobs_before_touching_checkout(self):
        with tempfile.TemporaryDirectory() as base:
            root = Path(base) / "missing-source"
            out = Path(base) / "report"
            for value in ("0", "257", "2 --keep_going", "2\n--keep_going"):
                with self.subTest(value=value):
                    p = subprocess.run([
                        sys.executable, str(Path(bench.__file__).resolve()),
                        "--repo", str(root), "--output", str(out), "--suite", "exprc",
                        "--compiler-sha256", "0" * 64, "--source-commit", "0" * 40,
                        f"--jobs={value}",
                    ], capture_output=True, text=True)
                    self.assertEqual(p.returncode, 2)
                    self.assertIn("jobs must be an integer from 1 to 256", p.stderr)
                    self.assertFalse(root.exists())
                    self.assertFalse(out.exists())

    def test_reference_fixture_and_strict_stream(self):
        packed = zlib.compress(bench.PAYLOAD)
        self.assertEqual(bench.strict_zlib(packed), bench.PAYLOAD)
        for malformed in (packed + b"x", packed[:-1]):
            with self.subTest(malformed=malformed[-4:]):
                with self.assertRaises(ValueError):
                    bench.strict_zlib(malformed)

    def test_output_comparison_and_median(self):
        bench.check(b"-21\n", b"-21\n", "exact")
        with self.assertRaises(ValueError):
            bench.check(b"-21", b"-21\n", "missing newline")
        self.assertEqual(bench.summarize([3.0, 1.0, 2.0])["median_seconds"], 2.0)

    def test_preflight_refuses_wrong_compiler_hash(self):
        with tempfile.TemporaryDirectory() as base:
            root = Path(base) / "repo"
            compiler = root / "rattle/build/rattle"
            compiler.parent.mkdir(parents=True)
            compiler.write_bytes(b"fixture")
            compiler.chmod(0o700)
            out = Path(base) / "report"
            p = subprocess.run([
                sys.executable, str(Path(bench.__file__).resolve()),
                "--repo", str(root), "--output", str(out), "--suite", "exprc",
                "--compiler-sha256", "0" * 64, "--source-commit", "0" * 40,
            ], capture_output=True, text=True)
            self.assertNotEqual(p.returncode, 0)
            self.assertIn("compiler hash mismatch", p.stderr)
            self.assertFalse(out.exists())

    def test_version_probe_is_standalone_and_build_stays_isolated(self):
        # Strict stand-in for Bazel's special version argument handling.
        # The old harness stops with "Unknown startup option" before build.
        with tempfile.TemporaryDirectory() as base:
            root = Path(base) / "repo"
            compiler = root / "rattle/build/rattle"
            compiler.parent.mkdir(parents=True)
            compiler.write_bytes(b"fixture")
            compiler.chmod(0o700)
            (root / "rattle/.bazelversion").write_text("9.3.1\n")
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            subprocess.run(["git", "-C", str(root), "add", "."], check=True)
            subprocess.run([
                "git", "-C", str(root), "-c", "user.name=Fixture",
                "-c", "user.email=fixture@example.invalid",
                "commit", "-q", "-m", "fixture",
            ], check=True)
            commit = subprocess.check_output(
                ["git", "-C", str(root), "rev-parse", "HEAD"], text=True
            ).strip()
            tools = Path(base) / "tools"
            tools.mkdir()
            fake = tools / "bazel"
            fake.write_text("""#!/bin/sh
if [ "$#" -eq 1 ] && [ "$1" = "--version" ]; then
    test "$(cat .bazelversion)" = "9.3.1" || exit 3
    echo 'bazel 9.3.1'
    exit 0
fi
case " $* " in
    *" --version "*) echo "Unknown startup option: --version" >&2; exit 2 ;;
esac
if [ "$1" = "--nosystem_rc" ] && [ "$2" = "--nohome_rc" ] &&
   [ "$3" = "--output_user_root=$EXPECTED_ROOT" ] && [ "$4" = "build" ] &&
   [ "$5" = "--jobs=3" ] && [ "$6" = "--define=checked=off" ]; then
    echo 'fixture reached isolated build' >&2
    exit 23
fi
exit 24
""")
            fake.chmod(0o700)
            out = Path(base) / "result"
            env = dict(os.environ, PATH=str(tools) + os.pathsep + os.environ["PATH"],
                       EXPECTED_ROOT=str(out / "bazel-root"))
            p = subprocess.run([
                sys.executable, str(Path(bench.__file__).resolve()),
                "--repo", str(root), "--output", str(out), "--suite", "exprc",
                "--compiler-sha256", bench.sha(compiler), "--source-commit", commit,
                "--jobs", "3",
            ], capture_output=True, text=True, env=env)
            self.assertNotEqual(p.returncode, 0)
            report = json.loads((out / "report.json").read_text())
            self.assertEqual(report["bazel_version_actual"], "bazel 9.3.1")
            self.assertEqual(report["status"], "failed")
            self.assertEqual(report["jobs"], 3)
            self.assertIn("exit status 23", report["error"])
            self.assertEqual((out / "fresh.stderr").read_text().strip(),
                             "fixture reached isolated build")

    def test_digest(self):
        with tempfile.TemporaryDirectory() as base:
            p = Path(base) / "file"
            p.write_bytes(b"fixture")
            self.assertEqual(bench.sha(p), hashlib.sha256(b"fixture").hexdigest())


if __name__ == "__main__":
    unittest.main()
