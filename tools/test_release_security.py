#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Static regression and shell syntax tests: do not execute release workflows."""
from collections import Counter
from pathlib import Path
import shlex
import subprocess
import unittest

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github/workflows"
RELEASE = WORKFLOWS / "release-preview.yml"
HELPER = WORKFLOWS / "release-helper-tests.yml"
RUST = "https://raw.githubusercontent.com/rust-lang/rust/d453bdd8f/src/ci/docker/scripts/musl.sh"
MUSL = "https://musl.libc.org/releases/musl-1.2.5.tar.gz"
MUSL_SHA = "a9a118bbe84d8764da0ea0d28b3ab3fae8477fc7e4085d90102b8596fc7c75e4"


class ReleaseSecurity(unittest.TestCase):
    def test_https_only_initial_and_redirect_protocols(self):
        lines = RELEASE.read_text().splitlines()
        urls = []
        for i, line in enumerate(lines):
            if not line.lstrip().startswith("curl "):
                continue
            argv = shlex.split(line)
            self.assertIn("--location", argv)
            for option in ("--proto", "--proto-redir"):
                self.assertEqual(argv.count(option), 1)
                self.assertEqual(argv[argv.index(option) + 1], "=https")
            self.assertEqual(argv.count("--retry"), 1)
            url = next(arg for arg in argv if arg.startswith("https://"))
            urls.append(url)
            if url == MUSL:
                self.assertIn(MUSL_SHA, lines[i + 1])
                self.assertIn("sha256sum -c -", lines[i + 1])
                self.assertIn('tar -xOzf "$RUNNER_TEMP/musl.tar.gz"', lines[i + 2])
            elif url == RUST:
                self.assertIn('grep -Fx "MUSL=musl-1.2.5"', lines[i + 1])
        self.assertEqual(Counter(urls), Counter({RUST: 2, MUSL: 2}))

    def test_helper_has_no_workflow_token_grants(self):
        text = HELPER.read_text()
        self.assertIn("\npermissions: {}\njobs:\n", text)
        self.assertIn("  unit:\n    runs-on: ubuntu-24.04\n"
                      "    permissions:\n      contents: read\n", text)
        self.assertIn("  cache-preflight:\n    runs-on: ubuntu-24.04\n"
                      "    permissions:\n      actions: read\n", text)
        # Preserve the narrowly branch-guarded draft lookup job.
        self.assertIn("github.head_ref == 'review/preview-draft-identity'", text)
        self.assertIn("    permissions:\n      contents: write\n", text)

    def test_multiline_workflow_shell_syntax(self):
        for path in (RELEASE, HELPER):
            lines = path.read_text().splitlines()
            blocks = 0
            for i, line in enumerate(lines):
                if line.strip() != "run: |":
                    continue
                indent = len(line) - len(line.lstrip()) + 2
                body = []
                for child in lines[i + 1:]:
                    if child.strip() and len(child) - len(child.lstrip()) < indent:
                        break
                    body.append(child[indent:])
                self.assertTrue(body)
                blocks += 1
                with self.subTest(workflow=path.name, line=i + 1):
                    result = subprocess.run(["bash", "-n"], text=True,
                                            input="\n".join(body) + "\n",
                                            capture_output=True)
                    self.assertEqual(result.returncode, 0, result.stderr)
            self.assertGreater(blocks, 0)


if __name__ == "__main__":
    unittest.main()
