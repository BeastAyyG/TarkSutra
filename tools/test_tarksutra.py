# SPDX-License-Identifier: Apache-2.0
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import tarksutra as sdk


class SDKTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="TarkSutra SDK ")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.project = self.root / "project with spaces"
        self.toolchain = self.root / "tool chain"
        self.toolchain.mkdir()
        self.compiler = self.toolchain / "compiler"
        self.compiler.write_bytes(b"test stub, not compiler")
        self.calls = []
        self.assertEqual(sdk.main(["new", str(self.project)]), 0)

    def command(self, action, output="result"):
        return [action, str(self.project), "--toolchain", str(self.toolchain),
                "--output", str(self.root / output)]

    def stub(self, argv, cwd, timeout, capture=False):
        self.calls.append([str(x) for x in argv])
        if "--version" in argv:
            if argv[1:] != ["--version"]:
                raise subprocess.CalledProcessError(2, argv)
            return b"bazel 9.3.1\n"
        if "build" in argv:
            root = Path(next(x.split("=", 1)[1] for x in argv if x.startswith("--output_user_root=")))
            exe = root / "out/program"
            exe.parent.mkdir(parents=True)
            exe.write_bytes(b"\x7fELFtest only")
            exe.chmod(0o755)
            (cwd / "bazel-bin").symlink_to(exe.parent, target_is_directory=True)
        return None

    def run_stubbed(self, action, effect=None, output="result"):
        with patch.object(sdk, "validate_toolchain", return_value=self.compiler), \
             patch.object(sdk.shutil, "which", return_value="/fake/bazel"), \
             patch.object(sdk, "execute", side_effect=effect or self.stub):
            return sdk.main(self.command(action, output))

    def report(self, output="result"):
        return json.loads((self.root / output / "report.json").read_text())

    def test_cli_new_and_no_overwrite(self):
        project = self.root / "from real CLI"
        cli = Path(sdk.__file__)
        command = [sys.executable, str(cli), "new", str(project)]
        subprocess.run(command, check=True)
        self.assertEqual((project / "src/main.rt").read_text(), sdk.STARTER)
        self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)
        self.assertEqual((project / "TarkSutra.toml").read_text(), sdk.MANIFEST)

    def test_build_produces_fresh_artifact_and_report(self):
        self.assertEqual(self.run_stubbed("build"), 0)
        report = self.report()
        self.assertEqual(report["status"], "passed")
        self.assertIn(["/fake/bazel", "--version"], self.calls)
        self.assertIn("--define=checked=off", report["build_command"])
        self.assertIn("--ignore_all_rc_files", report["build_command"])
        self.assertEqual(report["binary_sha256"], sdk.sha(self.root / "result/program"))
        ws = self.root / "result/workspace"
        self.assertEqual((ws / "BUILD.bazel").read_text(), sdk.BUILD)
        proof = ws / "proofs/Lib.antt"
        self.assertEqual(proof.read_bytes(), b"pub from Rattle.core.specs.Lemmas.Auto use auto as default_tactic\n")
        self.assertEqual(report["generated_proof_sha256"], sdk.sha(proof))
        self.assertFalse((self.project / "proofs").exists())
        self.assertIn("proved = True", sdk.BUILD)
        self.assertIn("axioms = []", sdk.BUILD)
        self.assertIn('"'+ str(self.toolchain / "rattle") + '"', (ws / "MODULE.bazel").read_text())

    def test_run_dispatches_exact_same_invocation_artifact(self):
        self.assertEqual(self.run_stubbed("run"), 0)
        self.assertIn([str(self.root / "result/program")], self.calls)
        self.assertEqual(self.report()["run_exit_code"], 0)

    def test_run_rejects_arguments_before_build(self):
        for suffix in (["--arg", "ordinary"], ["--arg=--example"]):
            with self.subTest(suffix=suffix), patch.object(sdk, "managed_build") as build, \
                 contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as err:
                    sdk.main(self.command("run") + suffix)
                self.assertEqual(err.exception.code, 2)
                build.assert_not_called()
                self.assertFalse((self.root / "result").exists())

    def test_jobs_limits_and_exact_build_flags(self):
        for jobs in (1, 2, 4, 8):
            with self.subTest(jobs=jobs), \
                 patch.object(sdk, "validate_toolchain", return_value=self.compiler), \
                 patch.object(sdk.shutil, "which", return_value="/fake/bazel"), \
                 patch.object(sdk, "execute", side_effect=self.stub):
                output = f"result-{jobs}"
                self.assertEqual(sdk.main(self.command("build", output) + ["--jobs", str(jobs)]), 0)
                cmd = self.report(output)["build_command"]
                self.assertEqual([arg for arg in cmd if arg.startswith("--jobs=")], [f"--jobs={jobs}"])
                self.assertIn("--define=checked=off", cmd)

    def test_jobs_rejected_before_build(self):
        for value in ("0", "-1", "3", "9", "1000000000", "--foo"):
            with self.subTest(value=value), patch.object(sdk, "managed_build") as build, \
                 contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as err:
                    sdk.main(self.command("run") + ["--jobs=" + value])
                self.assertEqual(err.exception.code, 2)
                build.assert_not_called()
                self.assertFalse((self.root / "result").exists())

    def test_check_is_real_build_dispatch(self):
        self.assertEqual(self.run_stubbed("check"), 0)
        self.assertTrue(any("build" in call for call in self.calls))
        self.assertFalse(any("--nobuild" in call for call in self.calls))

    def test_modified_manifest_refused_before_bazel(self):
        (self.project / "TarkSutra.toml").write_text("schema = 1\n")
        self.assertEqual(self.run_stubbed("run"), 1)
        self.assertFalse(self.calls)

    def test_user_build_file_refused(self):
        (self.project / "BUILD.bazel").write_text("proved = False")
        self.assertEqual(self.run_stubbed("run"), 1)
        self.assertFalse(self.calls)

    def test_user_proof_override_refused(self):
        (self.project / "proofs").mkdir()
        (self.project / "proofs/Lib.antt").write_text("user override")
        self.assertEqual(self.run_stubbed("run"), 1)
        self.assertFalse(self.calls)
        self.assertFalse((self.root / "result").exists())

    def test_symlink_source_refused(self):
        link = self.project / "src/main.rt"
        link.unlink()
        link.symlink_to(self.compiler)
        self.assertEqual(self.run_stubbed("run"), 1)
        self.assertFalse(self.calls)

    def test_failed_build_never_runs(self):
        def fail(argv, cwd, timeout, capture=False):
            if "build" in argv:
                raise subprocess.CalledProcessError(1, argv)
            return self.stub(argv, cwd, timeout, capture)
        self.assertEqual(self.run_stubbed("run", fail), 1)
        self.assertEqual(self.report()["status"], "failed")
        self.assertNotIn("proof_build", self.report())
        self.assertFalse((self.root / "result/program").exists())
        self.assertNotIn([str(self.root / "result/program")], self.calls)

    def test_no_reuse_of_existing_output(self):
        (self.root / "result").mkdir()
        (self.root / "result/program").write_bytes(b"old artifact")
        self.assertEqual(self.run_stubbed("run"), 1)
        self.assertFalse(self.calls)
        self.assertEqual((self.root / "result/program").read_bytes(), b"old artifact")

    def test_wrong_bazel_version_refused(self):
        def wrong(argv, cwd, timeout, capture=False):
            if "--version" in argv:
                return b"bazel 1.0\n"
            return self.stub(argv, cwd, timeout, capture)
        self.assertEqual(self.run_stubbed("run", wrong), 1)
        self.assertEqual(self.report()["status"], "failed")
        self.assertFalse(any("build" in call for call in self.calls))

    def test_toolchain_untracked_and_ignored_sources_refused(self):
        repo = self.toolchain
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        (repo / "rattle/build").mkdir(parents=True)
        (repo / "rattle/.bazelversion").write_text("9.3.1\n")
        (repo / ".gitignore").write_text("rattle/build/\n*.rt\n")
        subprocess.run(["git", "add", ".gitignore", "rattle/.bazelversion"], cwd=repo, check=True)
        subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                        "commit", "-qm", "fixture pin"], cwd=repo, check=True)
        self.compiler.unlink()  # no other untracked files
        binary = repo / "rattle/build/rattle"
        binary.write_bytes(b"test compiler pin")
        binary.chmod(0o755)
        pin = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()
        with patch.object(sdk, "COMMIT", pin), \
             patch.object(sdk, "COMPILER", sdk.sha(binary)), \
             patch.object(sdk.platform, "system", return_value="Linux"), \
             patch.object(sdk.platform, "machine", return_value="x86_64"):
            self.assertEqual(sdk.validate_toolchain(repo), binary)
            rogue = repo / "rattle/library/std/src/local.rt"
            rogue.parent.mkdir(parents=True)
            rogue.write_text("ignored source file")
            with self.assertRaisesRegex(ValueError, "unexpected untracked/ignored"):
                sdk.validate_toolchain(repo)
            rogue.unlink()
            (repo / "rogue.bzl").write_text("untracked config")
            with self.assertRaisesRegex(ValueError, "unexpected untracked/ignored"):
                sdk.validate_toolchain(repo)

    def test_scaffold_resolves_ancestor_symlink_and_dotdot(self):
        checkout = self.root / "sdk"
        (checkout / "tools").mkdir(parents=True)
        link = self.root / "checkout-link"
        link.symlink_to(checkout, target_is_directory=True)
        with patch.object(sdk, "__file__", str(checkout / "tools/tarksutra.py")):
            with self.assertRaisesRegex(ValueError, "outside the SDK"):
                sdk.scaffold(link / "child")
            with self.assertRaisesRegex(ValueError, "outside the SDK"):
                sdk.scaffold(checkout / "tools/../child")
        self.assertFalse((checkout / "child").exists())
        dangling = self.root / "dangling"
        dangling.symlink_to(self.root / "target")
        with self.assertRaisesRegex(ValueError, "symlink"):
            sdk.scaffold(dangling)
        self.assertFalse((self.root / "target").exists())

    def test_wrong_compiler_refused(self):
        binary = self.toolchain / "rattle/build/rattle"
        binary.parent.mkdir(parents=True)
        binary.write_bytes(b"wrong")
        binary.chmod(0o755)
        with patch.object(sdk.platform, "system", return_value="Linux"), \
             patch.object(sdk.platform, "machine", return_value="x86_64"):
            self.assertEqual(sdk.main(self.command("build")), 1)
        self.assertEqual(self.report()["status"], "failed")
        self.assertNotIn("proof_build", self.report())


if __name__ == "__main__":
    unittest.main()
