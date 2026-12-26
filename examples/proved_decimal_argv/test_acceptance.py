#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Lightweight negative-guard regressions. These do not run the real kernels."""
import hashlib
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import textwrap
import unittest

import acceptance

SOURCE = Path(__file__).resolve().parent


class NegativeGuard(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.workspace = Path(self.directory.name)
        self.root = self.workspace / "candidate/examples/proved_decimal_argv"
        for filename in (
            "acceptance.py", "negative-claim.sh", "negative-core.sh",
            "claims/decimal_argv.antt", "producer/src/main.rt",
            "fixtures/negative-final-core.txt",
        ):
            target = self.root / filename
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SOURCE / filename, target)
        self.verifier = self.workspace / "verifier/rattle"
        self.claim = self.verifier / "bootstrap/recheck/claims/decimal_argv.antt"
        self.claim.parent.mkdir(parents=True)
        self.original = (self.root / "claims/decimal_argv.antt").read_bytes()
        self.mutated = self.original.replace(
            acceptance.GOOD_CLAUSE.encode(), acceptance.BAD_CLAUSE.encode(), 1
        )
        self.claim.write_bytes(self.original)
        self.claim.chmod(0o644)
        self.log = (self.root / "fixtures/negative-final-core.txt").read_bytes()

    def shell(self, *args, cwd=None):
        return subprocess.run(
            ["bash", str(self.root / "negative-claim.sh"), *args],
            cwd=cwd or self.verifier, capture_output=True, timeout=10
        )

    def cli(self, *args, stdin=b""):
        return subprocess.run(
            [sys.executable, str(self.root / "acceptance.py"), *args],
            cwd=self.verifier, input=stdin, capture_output=True, timeout=10
        )

    def refuse(self, result):
        self.assertNotEqual(result.returncode, 0, result)
        self.assertEqual(list(self.claim.parent.glob(".decimal_argv.antt.*")), [])

    def test_success_exact_bytes_and_mode(self):
        before = self.claim.stat()
        result = self.shell()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, b"")
        self.assertEqual(self.claim.read_bytes(), self.mutated)
        self.assertNotEqual((before.st_dev, before.st_ino),
                            (self.claim.stat().st_dev, self.claim.stat().st_ino))
        self.assertEqual(stat.S_IMODE(self.claim.stat().st_mode), 0o644)
        self.assertIn(hashlib.sha256(self.mutated).hexdigest().encode(), result.stderr)
        self.assertEqual(list(self.claim.parent.glob(".decimal_argv.antt.*")), [])
        self.assertEqual((self.root / "claims/decimal_argv.antt").read_bytes(), self.original)

    def test_mutator_stdout_only_and_input_limit(self):
        result = self.cli("--negative-claim", stdin=self.original)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, self.mutated)
        for invalid in (self.original[:-1], self.original + b"x" * 65537,
                        self.mutated, b"", b"foreign claim"):
            with self.subTest(length=len(invalid)):
                result = self.cli("--negative-claim", stdin=invalid)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, b"")
        self.assertEqual(self.claim.read_bytes(), self.original)

    def test_wrong_cwd_and_path_arguments(self):
        self.refuse(self.shell(cwd=self.workspace))
        self.refuse(self.shell(str(self.claim)))
        for flag in ("--negative-log", "--negative-claim"):
            result = self.cli(flag, str(self.claim))
            self.assertEqual(result.returncode, 2)
        self.assertEqual(self.cli("--negative-log", "--negative-claim").returncode, 2)
        self.assertEqual(self.cli("--negative-claim", "--elf", str(self.claim)).returncode, 2)
        self.assertEqual(self.claim.read_bytes(), self.original)

    def test_altered_claim_and_second_mutation_refused(self):
        changed = self.original + b"x"
        self.claim.write_bytes(changed)
        self.refuse(self.shell())
        self.assertEqual(self.claim.read_bytes(), changed)
        self.claim.write_bytes(self.mutated)
        self.refuse(self.shell())
        self.assertEqual(self.claim.read_bytes(), self.mutated)

    def test_symlink_leaf_refused(self):
        sentinel = self.workspace / "sentinel"
        sentinel.write_bytes(self.original)
        self.claim.unlink()
        self.claim.symlink_to(sentinel)
        self.refuse(self.shell())
        self.assertTrue(self.claim.is_symlink())
        self.assertEqual(sentinel.read_bytes(), self.original)

    def test_symlink_each_parent_refused(self):
        for parent in (self.verifier / "bootstrap", self.verifier / "bootstrap/recheck",
                       self.claim.parent):
            with self.subTest(parent=parent):
                moved = parent.with_name(parent.name + "-original")
                parent.rename(moved)
                parent.symlink_to(moved, target_is_directory=True)
                try:
                    self.refuse(self.shell())
                    self.assertEqual(self.claim.read_bytes(), self.original)
                    self.assertTrue(parent.is_symlink())
                finally:
                    parent.unlink()
                    moved.rename(parent)

    def test_hardlink_refused(self):
        sentinel = self.workspace / "sentinel"
        os.link(self.claim, sentinel)
        self.refuse(self.shell())
        self.assertEqual(self.claim.read_bytes(), self.original)
        self.assertEqual(sentinel.read_bytes(), self.original)
        self.assertEqual(self.claim.stat().st_nlink, 2)

    def test_nonregular_and_missing_claim_refused(self):
        self.claim.unlink()
        self.refuse(self.shell())
        self.assertFalse(self.claim.exists())
        os.mkfifo(self.claim)
        self.refuse(self.shell())
        self.assertTrue(stat.S_ISFIFO(self.claim.lstat().st_mode))
        self.claim.unlink()
        self.claim.mkdir()
        self.refuse(self.shell())
        self.assertTrue(self.claim.is_dir())

    def test_exact_bounded_diagnostic_stdin(self):
        result = self.cli("--negative-log", stdin=self.log)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"PASS exact actual independent Final.theorem TypeMismatch diagnostic",
                      result.stdout)
        for invalid in (self.log + b"unexpected", self.log.replace(b"TypeMismatch", b"Parse"),
                        b"\xff", b"x" * (acceptance.MAX_NEGATIVE_LOG_BYTES + 1)):
            with self.subTest(length=len(invalid)):
                result = self.cli("--negative-log", stdin=invalid)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn(b"PASS exact actual independent Final.theorem TypeMismatch diagnostic",
                                 result.stdout)

    def test_workflow_capture_is_fresh_and_preserves_refusal_status(self):
        # Execute only the real workflow's short capture/status block, with a
        # fixture checker instead of a kernel. Never trigger the proof workflow.
        workflow = (SOURCE.parents[1] / ".github/workflows/dual-kernel-decimal-argv.yml").read_text()
        start = workflow.index('          negative_log="$RUNNER_TEMP/decimal-argv-negative.log"')
        end = workflow.index('          test "$status" -eq 1', start)
        end = workflow.index("\n", end) + 1
        block = "set -euo pipefail\ncaches=(one two)\n" + textwrap.dedent(workflow[start:end])
        fake = self.verifier / "bootstrap/recheck/recheck.sh"
        fake.write_text('#!/bin/bash\nprintf "called" > "$RUNNER_TEMP/checker-called"\n'
                        'printf "fixture diagnostic\\n" >&2\nexit "$MOCK_STATUS"\n')
        fake.chmod(0o700)
        runner_temp = self.workspace / "runner-temp"
        runner_temp.mkdir()
        log = runner_temp / "decimal-argv-negative.log"
        called = runner_temp / "checker-called"

        def capture(code):
            return subprocess.run(
                ["bash", "-c", block], cwd=self.verifier, capture_output=True,
                env=dict(os.environ, RUNNER_TEMP=str(runner_temp), MOCK_STATUS=str(code)),
                timeout=10
            )

        for code in (0, 1, 2, 137):
            with self.subTest(code=code):
                log.unlink(missing_ok=True)
                called.unlink(missing_ok=True)
                result = capture(code)
                self.assertEqual(result.returncode == 0, code == 1)
                self.assertEqual(log.read_bytes(), b"fixture diagnostic\n")
                self.assertEqual(called.read_bytes(), b"called")
                self.assertIn(f"Negative recheck exit={code}".encode(), result.stdout)

        # A stale regular file or symlink cannot supply an accepted diagnostic
        # and cannot be overwritten by a second checker invocation.
        called.unlink()
        log.write_bytes(self.log)
        result = capture(1)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(log.read_bytes(), self.log)
        self.assertFalse(called.exists())
        log.unlink()
        sentinel = self.workspace / "sentinel-log"
        sentinel.write_bytes(self.log)
        log.symlink_to(sentinel)
        result = capture(1)
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(log.is_symlink())
        self.assertEqual(sentinel.read_bytes(), self.log)
        self.assertFalse(called.exists())
        log.unlink()
        sentinel.unlink()
        log.symlink_to(sentinel)
        result = capture(1)
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(log.is_symlink())
        self.assertFalse(sentinel.exists())
        self.assertFalse(called.exists())

    def test_wrapper_transparently_records_actual_checker_invocation(self):
        fake = self.workspace / "mock-core"
        fake.write_text('#!/bin/bash\nprintf "%s\\0" "$@"\nexit "$MOCK_STATUS"\n')
        fake.chmod(0o700)
        record = self.workspace / "record"
        for args, code, expected in (
            (["--kernel", "both", "final.core.antt"], 0, b"true 0\n"),
            (["--kernel", "both", "final.core.antt"], 1, b"true 1\n"),
            (["--kernel", "both", "final.core.antt"], 2, b"true 2\n"),
            (["--kernel", "both", "final.core.antt"], 137, b"true 137\n"),
            (["--kernel", "both", "dir/final.core.antt"], 1, b"true 1\n"),
            (["--kernel", "other", "final.core.antt"], 1, b"false 1\n"),
            (["--kernel", "both", "other.core.antt"], 1, None),
        ):
            with self.subTest(args=args, code=code):
                record.unlink(missing_ok=True)
                env = dict(os.environ, REAL_ANTT_CORE=str(fake),
                           NEGATIVE_CORE_RECORD=str(record), MOCK_STATUS=str(code))
                result = subprocess.run(
                    ["bash", str(self.root / "negative-core.sh"), *args],
                    env=env, capture_output=True, timeout=10
                )
                self.assertEqual(result.returncode, code)
                self.assertEqual(result.stdout, b"".join(arg.encode() + b"\0" for arg in args))
                if expected is None:
                    self.assertFalse(record.exists())
                else:
                    self.assertEqual(record.read_bytes(), expected)


if __name__ == "__main__":
    unittest.main()
