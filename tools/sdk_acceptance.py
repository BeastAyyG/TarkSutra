#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Actual released-compiler SDK acceptance; not a mock test."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

from tarksutra import COMMIT, COMPILER, BAZEL

VALID = """#[total]
fn identity(x: u8) -> u8
    ensures { result ≡ x }
{ x }

fn main() { let _ = identity(1); }
"""
INVALID = VALID.replace("{ x }", "{ 0 }")
# Pinned GUIDE.md and compiler cli/rattle/src/sources.rt Error::TacticFailed.
# Missing proofs alone is no longer sufficient negative evidence.
EXPECTED_PROOF = b"pub from Rattle.core.specs.Lemmas.Auto use auto as default_tactic\n"
PROOF_REFUSAL = "`identity` has goals that its tactic doesn't prove"


def require(condition, why):
    if not condition:
        raise RuntimeError(why)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def invoke(argv, log, expected):
    with log.open("wb") as stream:
        result = subprocess.run(argv, stdout=stream, stderr=subprocess.STDOUT)
    output = log.read_text(encoding="utf-8", errors="replace")
    print(f"=== {log.name}; exit {result.returncode} ===", flush=True)
    print(output, flush=True)
    require(result.returncode == expected,
            f"{log.name}: expected exit {expected}, got {result.returncode}")
    return re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", output)


def load_report(out, text, status):
    report = json.loads((out / "report.json").read_text())
    print(json.dumps(report, indent=2), flush=True)
    for key, value in {
        "schema": 1, "operation": "run", "status": status,
        "source_commit": COMMIT, "compiler_sha256": COMPILER,
        "expected_compiler_sha256": COMPILER,
        "project_source_sha256": digest(text.encode()),
        "proof_mode": "checked=off; generated proved=True, axioms=[]",
        "generated_proof_sha256": digest(EXPECTED_PROOF),
        "bazel_version_actual": "bazel " + BAZEL,
    }.items():
        require(report.get(key) == value, f"report mismatch: {key}")
    require("--define=checked=off" in report["build_command"], "proof build flag missing")
    require("--unproved" not in report["build_command"], "unproved invocation")
    config = (out / "workspace/BUILD.bazel").read_text()
    require("proved = True" in config and "axioms = []" in config, "proof config missing")
    require((out / "workspace/src/main.rt").read_text() == text, "staged source mismatch")
    require((out / "workspace/proofs/Lib.antt").read_bytes() == EXPECTED_PROOF,
            "staged default tactic mismatch")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--toolchain", type=Path, required=True)
    parser.add_argument("--scratch", type=Path, required=True)
    parser.add_argument("--case", choices=["positive", "negative"], required=True)
    args = parser.parse_args()
    scratch = args.scratch.resolve()
    scratch.mkdir(mode=0o700)
    project = scratch / "project with spaces"
    out = scratch / "result"
    cli = [sys.executable, str(Path(__file__).with_name("tarksutra.py").resolve())]
    invoke(cli + ["new", str(project)], scratch / "new.log", 0)
    source = project / "src/main.rt"
    text = VALID if args.case == "positive" else INVALID
    source.write_text(text, encoding="utf-8")
    command = cli + ["run", str(project), "--toolchain", str(args.toolchain.resolve()),
                     "--output", str(out), "--jobs", "2", "--build-seconds", "18000"]
    if args.case == "positive":
        invoke(command, scratch / "positive.log", 0)
        report = load_report(out, text, "passed")
        executable = out / "program"
        require(report.get("proof_build") == "passed" and report.get("run_exit_code") == 0,
                "same-invocation proof/run success missing")
        require(executable.is_file() and not executable.is_symlink(),
                "missing published executable")
        old_program = executable.read_bytes()
        require(old_program.startswith(b"\x7fELF"), "not ELF")
        require(report.get("binary_sha256") == digest(old_program), "binary digest mismatch")
        actual = subprocess.run([executable], cwd=project, capture_output=True, timeout=120)
        require(actual.returncode == 0 and actual.stdout == b"", "unexpected executable result")
        old_report = (out / "report.json").read_bytes()
        source.write_text(INVALID, encoding="utf-8")
        log = invoke(command, scratch / "reuse.log", 1)
        require("File exists" in log, "not refusal to reuse existing output")
        require((out / "report.json").read_bytes() == old_report, "old report was changed")
        require(executable.read_bytes() == old_program, "old executable was changed")
    else:
        log = invoke(command, scratch / "negative.log", 1)
        report = load_report(out, text, "failed")
        require(PROOF_REFUSAL in log,
                "no actual identity tactic failure; missing proofs/setup/parse failures are not proof evidence")
        require(report.get("exit_code", 0) != 0, "missing build failure exit code")
        require(not {"proof_build", "binary_sha256", "run_exit_code"} & report.keys(),
                "negative run reported successful proof/build/run")
        require(not (out / "program").exists(), "negative run published a binary")
    print(f"Actual SDK {args.case} acceptance PASSED", flush=True)


if __name__ == "__main__":
    main()
