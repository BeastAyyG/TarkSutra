#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Unit and preflight tests; these are not native compiler benchmarks."""
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zlib
import benchmark_preview as bench


class BenchmarkHelpers(unittest.TestCase):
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

    def test_digest(self):
        with tempfile.TemporaryDirectory() as base:
            p = Path(base) / "file"
            p.write_bytes(b"fixture")
            self.assertEqual(bench.sha(p), hashlib.sha256(b"fixture").hexdigest())


if __name__ == "__main__":
    unittest.main()
