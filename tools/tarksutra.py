#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Managed, local TarkSutra project SDK. Trusted inputs only."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys

COMMIT = "249675a02b25415ae6456af04810283c08f3bc27"
COMPILER = "f4d876899f2d9836f8f09e56bfcf66f4159ca0611248b1d97a76530cc70f2a75"
BAZEL = "9.3.1"
MANIFEST = f'''schema = 1
source_commit = "{COMMIT}"
compiler_sha256 = "{COMPILER}"
bazel_version = "{BAZEL}"
'''
# Adapted from the original external-project fixture rattle/tests/outside
# (Copyright 2026 Anthropic PBC, Apache-2.0).
BUILD = '''load("@rattle//bazel:rules.bzl", "rattle_binary")

rattle_binary(
    name = "program",
    deps = ["@rattle//library/std"],
    proved = True,
    axioms = [],
)
'''
# Pinned rattle/docs/GUIDE.md: checked default tactic for open goals.
DEFAULT_PROOF = "pub from Rattle.core.specs.Lemmas.Auto use auto as default_tactic\n"
STARTER = """fn main() {}
"""


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def execute(argv, cwd, timeout, capture=False):
    return subprocess.run(
        [str(a) for a in argv], cwd=cwd, timeout=timeout, check=True,
        stdout=subprocess.PIPE if capture else None,
    ).stdout


def plain(path):
    return path.is_file() and not path.is_symlink()


def scaffold(project):
    # mkdir refuses to overwrite, including an existing empty project.
    if project.is_symlink():
        raise ValueError("project path is a symlink")
    project = project.resolve()
    if project.is_relative_to(Path(__file__).resolve().parents[1]):
        raise ValueError("create a project outside the SDK checkout")
    project.mkdir()
    (project / "src").mkdir()
    (project / "TarkSutra.toml").write_text(MANIFEST, encoding="utf-8")
    (project / "src/main.rt").write_text(STARTER, encoding="utf-8")


def source(project):
    if project.is_symlink() or not project.is_dir():
        raise ValueError("project must be a real directory")
    if {p.name for p in project.iterdir()} != {"src", "TarkSutra.toml"}:
        raise ValueError("managed v1 project permits only src and TarkSutra.toml")
    manifest, src = project / "TarkSutra.toml", project / "src"
    if (not plain(manifest) or manifest.read_bytes() != MANIFEST.encode()
            or not src.is_dir() or src.is_symlink()
            or {p.name for p in src.iterdir()} != {"main.rt"}
            or not plain(src / "main.rt")):
        raise ValueError("managed project manifest or source layout mismatch")
    return (src / "main.rt").read_bytes()


def validate_toolchain(repo):
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        raise ValueError("requires x86-64 Linux (WSL2 is not yet tested)")
    compiler = repo / "rattle/build/rattle"
    if not plain(compiler) or not os.access(compiler, os.X_OK) or sha(compiler) != COMPILER:
        raise ValueError("install exact pinned preview compiler (SHA mismatch or missing)")
    if execute(["git", "rev-parse", "HEAD"], repo, 30, True).decode().strip() != COMMIT:
        raise ValueError("toolchain checkout is not the pinned source commit")
    if execute(["git", "status", "--porcelain", "--untracked-files=no"], repo, 30, True):
        raise ValueError("tracked toolchain files differ from pin")
    # Without --exclude-standard this also detects ignored inputs. The only
    # permitted untracked file is the separately hash-checked compiler.
    extras = execute(["git", "ls-files", "--others", "-z"], repo, 30, True)
    unexpected = set(extras.split(b"\0")) - {b"", b"rattle/build/rattle"}
    if unexpected:
        raise ValueError("unexpected untracked/ignored toolchain files; use a fresh checkout")
    if (repo / "rattle/.bazelversion").read_text().strip() != BAZEL:
        raise ValueError("toolchain Bazel version mismatch")
    return compiler


def module(repo):
    # JSON quoting prevents accidental Starlark interpolation/escaping.
    path = json.dumps(str(repo / "rattle"), ensure_ascii=False)
    return ('bazel_dep(name = "rattle")\n'
            'local_path_override(module_name = "rattle", path = ' + path + ')\n')


def save_report(out, report):
    tmp = out / "report.tmp"
    tmp.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    tmp.replace(out / "report.json")


def jobs_flag(jobs):
    # Constrain resource consumption and never interpolate a CLI string into argv.
    if jobs == 1:
        return "--jobs=1"
    if jobs == 2:
        return "--jobs=2"
    if jobs == 4:
        return "--jobs=4"
    if jobs == 8:
        return "--jobs=8"
    raise ValueError("jobs must be 1, 2, 4 or 8")


def managed_build(a):
    job_option = jobs_flag(a.jobs)
    project = a.project.absolute()
    data = source(project)
    repo, out = a.toolchain.resolve(), a.output.absolute()
    if out.resolve().is_relative_to(project.resolve()) or out.resolve().is_relative_to(repo):
        raise ValueError("output must be outside project and toolchain checkout")
    # No existing build/artifact may be reused.
    out.mkdir(mode=0o700)
    report = {
        "schema": 1, "status": "running", "operation": a.action,
        "source_commit": COMMIT, "expected_compiler_sha256": COMPILER,
        "project_source_sha256": hashlib.sha256(data).hexdigest(),
        "proof_mode": "checked=off; generated proved=True, axioms=[]",
        "dependency_lock": "not pinned transitively; lockfile_mode=off",
        "limitations": "Research preview, trusted inputs only; not verification of compiler executable or security audit.",
    }
    save_report(out, report)
    prefix = None
    try:
        compiler = validate_toolchain(repo)
        report["compiler_sha256"] = sha(compiler)
        bazel = shutil.which("bazel")
        if not bazel:
            raise ValueError("install Bazelisk as bazel")
        work = out / "workspace"
        work.mkdir()
        (work / "src").mkdir()
        (work / "src/main.rt").write_bytes(data)
        (work / "proofs").mkdir()
        (work / "proofs/Lib.antt").write_text(DEFAULT_PROOF, encoding="utf-8")
        report["generated_proof_sha256"] = sha(work / "proofs/Lib.antt")
        (work / "MODULE.bazel").write_text(module(repo), encoding="utf-8")
        (work / "BUILD.bazel").write_text(BUILD, encoding="utf-8")
        (work / ".bazelversion").write_text(BAZEL + "\n", encoding="utf-8")
        root = out / "bazel-root"
        prefix = [bazel, "--ignore_all_rc_files", f"--output_user_root={root}"]
        # Bazel handles --version only as the first and sole argument.
        version = execute([bazel, "--version"], work, 120, True).decode().strip()
        report["bazel_version_actual"] = version
        if version != "bazel " + BAZEL:
            raise ValueError("Bazel version differs from pin")
        cmd = prefix + ["build", "--define=checked=off", "--lockfile_mode=off",
                        job_option, ":program"]
        report["build_command"] = cmd
        save_report(out, report)
        execute(cmd, work, a.build_seconds)
        binary = (work / "bazel-bin/program").resolve(strict=True)
        if not binary.is_relative_to(root.resolve()) or not plain(binary) or not os.access(binary, os.X_OK):
            raise ValueError("missing executable in isolated Bazel output root")
        with binary.open("rb") as f:
            if f.read(4) != b"\x7fELF":
                raise ValueError("build did not emit an ELF executable")
        # Only publish bytes from this successful invocation.
        published = out / "program"
        shutil.copy2(binary, published)
        report["binary_sha256"] = sha(published)
        report["proof_build"] = "passed"
        if a.action == "run":
            execute([published], project, a.run_seconds)
            report["run_exit_code"] = 0
        report["status"] = "passed"
    except Exception as exc:
        report["status"] = "failed"
        report["error"] = str(exc)
        if isinstance(exc, subprocess.CalledProcessError):
            report["exit_code"] = exc.returncode
        raise
    finally:
        if prefix is not None:
            try:
                execute(prefix + ["shutdown"], work, 60)
            except (OSError, subprocess.SubprocessError):
                pass
        save_report(out, report)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    new = subs.add_parser("new", help="Create a new managed project")
    new.add_argument("project", type=Path)
    for action in ("check", "build", "run"):
        sub = subs.add_parser(action, help="Run a fresh proof-producing build" + (" and execute" if action == "run" else ""))
        sub.add_argument("project", type=Path)
        sub.add_argument("--toolchain", type=Path, required=True)
        sub.add_argument("--output", type=Path, required=True)
        sub.add_argument("--jobs", type=int, choices=(1, 2, 4, 8), default=2)
        sub.add_argument("--build-seconds", type=int, default=18000)
        if action == "run":
            sub.add_argument("--run-seconds", type=int, default=120)
    a = parser.parse_args(argv)
    try:
        if a.action == "new":
            scaffold(a.project.absolute())
        else:
            if min(a.build_seconds, getattr(a, "run_seconds", 1)) < 1:
                raise ValueError("timeouts must be positive")
            managed_build(a)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        print(f"tarksutra: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
