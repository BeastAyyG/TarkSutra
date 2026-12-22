#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Regression tests for carry_nat.py argument validation (upstream issue #1592)."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ANTT = Path(__file__).resolve().parents[2]
TOOL = ANTT / "tools/carry-nat/carry_nat.py"
FIXTURES = ("lib/src/Nat.antt", "lib/native/src/Laws.antt", "lib/native/src/Nat.antt")


class Arguments(unittest.TestCase):
    def setUp(self):
        self.sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(self.sandbox.cleanup)
        self.root = Path(self.sandbox.name)
        for rel in FIXTURES:
            dst = self.root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ANTT / rel, dst)

    def snapshot(self):
        return {rel: (self.root / rel).read_bytes() for rel in FIXTURES}

    def run_tool(self, *args):
        return subprocess.run([sys.executable, str(TOOL), *args], cwd=self.root,
                              text=True, capture_output=True)

    def test_valid_check_and_root_orders(self):
        before = self.snapshot()
        for args in (("--check",), ("--check", "."), (".", "--check")):
            with self.subTest(args=args):
                result = self.run_tool(*args)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(self.snapshot(), before)

    def test_invalid_arguments_do_not_write(self):
        dirty = self.root / FIXTURES[1]
        with dirty.open("a", encoding="utf-8") as out:
            out.write("\ninvalid_fixture_marker\n")
        before = self.snapshot()
        for args in ((".", "--chek"), (".", "--dry-run"), (".", "--check=true"),
                     (".", "-x"), (".", "extra"), ("--check", "--check"),
                     ("--check", ".", "extra")):
            with self.subTest(args=args):
                result = self.run_tool(*args)
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("Run from the antt folder", result.stderr)
                self.assertEqual(self.snapshot(), before)

    def test_dirty_check_refuses_without_write(self):
        with (self.root / FIXTURES[1]).open("a", encoding="utf-8") as out:
            out.write("\ninvalid_fixture_marker\n")
        before = self.snapshot()
        result = self.run_tool("--check")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.snapshot(), before)


if __name__ == "__main__":
    unittest.main()
