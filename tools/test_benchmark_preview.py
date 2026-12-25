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


class ExpressionCorpus(unittest.TestCase):
    def test_signed_word_wrap_and_manifest(self):
        self.assertEqual(bench.signed_word(1 << 63), -(1 << 63))
        self.assertEqual(bench.signed_word(-(1 << 63) - 1), (1 << 63) - 1)
        self.assertEqual(bench.signed_word((1 << 64) + 1), 1)
        cases = list(bench.exprc_corpus())
        self.assertEqual(len(cases), 1127)
        self.assertEqual(len({c["name"] for c in cases}), 1127)
        self.assertEqual(sum(c["compile_exit"] == 0 for c in cases), 1117)
        self.assertEqual(sum(c["compile_exit"] == 1 for c in cases), 10)
        self.assertEqual(bench.exprc_corpus_evidence(cases),
                         bench.exprc_corpus_evidence(list(bench.exprc_corpus())))
        by_name = {c["name"]: c for c in cases}
        self.assertEqual(by_name["neg-0"]["expected_stdout"], b"-9223372036854775808\n")
        self.assertEqual(by_name["add-12-6"]["expected_stdout"], b"-9223372036854775808\n")
        self.assertEqual(by_name["sub-5-6"]["expected_stdout"], b"-1\n")
        self.assertEqual(by_name["mul-0-0"]["expected_stdout"], b"0\n")
        self.assertEqual(by_name["not-5"]["expected_stdout"], b"-1\n")
        self.assertEqual(by_name["and-4-6"]["expected_stdout"], b"1\n")
        self.assertEqual(by_name["or-4-6"]["expected_stdout"], b"-1\n")
        self.assertEqual(by_name["xor-4-6"]["expected_stdout"], b"-2\n")
        for opname in bench.EXPR_BINARY:
            self.assertEqual(sum(c["name"].startswith(opname + "-") for c in cases), 169)
        self.assertTrue(by_name["composed-0"]["input"].startswith(b"\t"))
        self.assertFalse(by_name["composed-1"]["input"].endswith(b"\n"))

    def test_all_positive_postfix_inputs_agree_with_unsigned_stack_interpreter(self):
        # Independent operand-stack evaluation of the *rendered text*, unlike
        # the generator's direct signed expression-tree oracle. This catches
        # swapped operands, bad whitespace or serialization of a wrong tree.
        mask=(1 << 64)-1
        for case in bench.exprc_corpus():
            if case["compile_exit"] != 0:
                continue
            stack=[]
            for token in case["input"].split():
                if token==b"neg":
                    stack.append((-stack.pop()) & mask)
                elif token==b"not":
                    stack.append(stack.pop() ^ mask)
                elif token in {b"add",b"sub",b"mul",b"and",b"or",b"xor"}:
                    r,l=stack.pop(),stack.pop()
                    if token==b"add": value=l+r
                    elif token==b"sub": value=l-r
                    elif token==b"mul": value=l*r
                    elif token==b"and": value=l&r
                    elif token==b"or": value=l|r
                    else: value=l^r
                    stack.append(value & mask)
                else:
                    n=int(token)
                    self.assertGreaterEqual(n,-(1 << 63))
                    self.assertLess(n,1 << 63)
                    stack.append(n & mask)
            self.assertEqual(len(stack),1,case["name"])
            result=stack[0]-(1 << 64) if stack[0] >= (1 << 63) else stack[0]
            self.assertEqual(case["expected_stdout"],f"{result}\n".encode(),case["name"])

    @staticmethod
    def elf():
        image = bytearray(64)
        image[:7] = b"\x7fELF\x02\x01\x01"
        image[18:20] = (62).to_bytes(2, "little")
        return bytes(image)

    def test_elf_validation_refuses_non_x86_64(self):
        bench.verify_x86_64_elf(self.elf())
        with self.assertRaises(ValueError):
            bench.verify_x86_64_elf(b"\x7fELF")
        bad = bytearray(self.elf())
        bad[18:20] = (183).to_bytes(2, "little")
        with self.assertRaises(ValueError):
            bench.verify_x86_64_elf(bytes(bad))

    def run_fixture(self, mode):
        # A controlled stand-in proves the harness actually checks both process
        # exits, architecture, generated output and parser refusal. It is NOT
        # a real TarkSutra executable run.
        positive = {"name":"positive", "input":b"1 2 add\n", "compile_exit":0,
                    "expected_stdout":b"3\n"}
        negative = {"name":"negative", "input":b"add\n", "compile_exit":1,
                    "expected_stdout":b""}
        calls=[]
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            exe=root/"compiler-fixture"
            def execute(argv, **kwargs):
                calls.append((Path(argv[0]).name, kwargs["input"]))
                if Path(argv[0]) == exe:
                    if kwargs["input"] == positive["input"]:
                        return subprocess.CompletedProcess(argv, 3 if mode=="compile-exit" else 0,
                            b"\x7fELF" if mode=="bad-elf" else self.elf(),
                            b"unexpected" if mode=="compile-stderr" else b"")
                    bad_stderr = (b"" if mode=="bad-syntax-no-usage" else b"other error"
                                  if mode=="bad-syntax-foreign-usage" else bench.EXPR_BAD_SYNTAX_STDERR)
                    return subprocess.CompletedProcess(argv, 0 if mode=="bad-syntax-accepted" else 1,
                        b"leaked" if mode=="bad-syntax-output" else b"", bad_stderr)
                # Generated image exists and is executable during its one invocation.
                self.assertEqual(Path(argv[0]).read_bytes(), self.elf())
                self.assertTrue(os.access(argv[0], os.X_OK))
                return subprocess.CompletedProcess(argv, 7 if mode=="run-exit" else 0,
                    b"4\n" if mode=="wrong-output" else b"3\n",
                    b"unexpected" if mode=="run-stderr" else b"")
            summary={}
            error=None
            try:
                bench.run_exprc_corpus(exe, cwd=root, out=root, limit=1, summary=summary,
                                       cases=[positive,negative], execute=execute)
            except ValueError as e:
                error=e
            manifest_path=root/"exprc-corpus-manifest.json"
            results_path=root/"exprc-corpus-results.jsonl"
            self.assertEqual(summary["manifest_sha256"], bench.sha(manifest_path))
            self.assertEqual(summary["results_sha256"], bench.sha(results_path))
            self.assertFalse((root/"exprc-oracle-program").exists())
            rows=[json.loads(l) for l in results_path.read_text().splitlines()]
            return summary,calls,rows,error

    def test_native_gate_positive_and_malformed_fixture(self):
        report,calls,rows,error=self.run_fixture("good")
        self.assertIsNone(error)
        self.assertEqual(report["status"],"passed")
        self.assertEqual((report["attempted"],report["passed"],report["failed"]),(2,2,0))
        self.assertEqual(len(calls),3)
        self.assertEqual(rows[0]["elf_sha256"],hashlib.sha256(self.elf()).hexdigest())
        self.assertEqual(rows[0]["observed_stdout_hex"],b"3\n".hex())
        self.assertEqual(rows[1]["observed_compile_exit"],1)
        self.assertNotIn("observed_run_exit", rows[1])

    def test_native_gate_fails_closed_on_early_positive_failure(self):
        for mode in ("compile-exit","bad-elf","run-exit","wrong-output","compile-stderr","run-stderr"):
            with self.subTest(mode=mode):
                report,calls,rows,error=self.run_fixture(mode)
                self.assertIsNotNone(error)
                self.assertEqual(report["status"],"failed")
                self.assertEqual((report["attempted"],report["passed"],report["failed"]),(1,0,1))
                self.assertEqual(report["first_failure"],"positive")
                self.assertEqual(rows[0]["status"],"failed")
                self.assertNotIn(("compiler-fixture",b"add\n"),calls)

    def test_total_oracle_wall_clock_cap_fails_closed(self):
        case = {"name":"budget", "input":b"1\n", "compile_exit":0,
                "expected_stdout":b"1\n"}
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            summary={}
            times=iter([10.0,191.0])
            def forbidden(*args, **kwargs):
                raise AssertionError("expired budget must not launch a process")
            with self.assertRaisesRegex(ValueError,"wall-clock budget exhausted"):
                bench.run_exprc_corpus(root/"never",cwd=root,out=root,limit=120,
                    summary=summary,cases=[case],execute=forbidden,clock=lambda:next(times))
            self.assertEqual(summary["status"],"failed")
            self.assertEqual(summary["total_wall_clock_limit_seconds"],180)
            self.assertEqual((summary["attempted"],summary["passed"],summary["failed"]),(1,0,1))
            self.assertEqual(summary["first_failure"],"budget")
            row=json.loads((root/"exprc-corpus-results.jsonl").read_text())
            self.assertIn("wall-clock budget exhausted",row["error"])

    def test_native_gate_rejects_malformed_input_acceptance_or_output(self):
        for mode in ("bad-syntax-accepted","bad-syntax-output","bad-syntax-no-usage","bad-syntax-foreign-usage"):
            with self.subTest(mode=mode):
                report,calls,rows,error=self.run_fixture(mode)
                self.assertIsNotNone(error)
                self.assertEqual(report["status"],"failed")
                self.assertEqual((report["attempted"],report["passed"],report["failed"]),(2,1,1))
                self.assertEqual(report["first_failure"],"negative")
                self.assertEqual(rows[-1]["status"],"failed")
                self.assertEqual(len(calls),3)


if __name__ == "__main__":
    unittest.main()
