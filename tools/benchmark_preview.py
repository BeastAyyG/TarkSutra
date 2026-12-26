#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Measure TarkSutra's own trusted examples; never claim upstream measurements."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import statistics
import subprocess
import time
import zlib

EXPR = b"1 2 add 7 mul neg\n"
PAYLOAD = (
    b"TarkSutra deterministic fixture\x00\xff\n" * 16384
    + hashlib.shake_256(b"tarksutra-bench-v1").digest(524288)
)
SUITES = {
    "exprc": ["//examples/exprc/cli"],
    "zlib": ["//examples/zlib:programs"],
}
# Fixed, bounded choices. Never interpolate caller-supplied text into a flag.
MAX_BAZEL_JOBS = 256
BAZEL_JOB_FLAGS = tuple(f"--jobs={n}" for n in range(1, MAX_BAZEL_JOBS + 1))


def bazel_jobs_flag(jobs):
    if type(jobs) is not int or not 1 <= jobs <= MAX_BAZEL_JOBS:
        raise ValueError(f"jobs must be an integer from 1 to {MAX_BAZEL_JOBS}")
    return BAZEL_JOB_FLAGS[jobs - 1]


def parse_jobs(value):
    try:
        jobs = int(value)
        bazel_jobs_flag(jobs)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"jobs must be an integer from 1 to {MAX_BAZEL_JOBS}"
        ) from exc
    return jobs


def sha(path):
    with path.open("rb") as data:
        return hashlib.file_digest(data, "sha256").hexdigest()


def summarize(samples):
    return {
        "samples_seconds": samples,
        "median_seconds": statistics.median(samples),
    }


def run(argv, *, cwd, limit, stdin=None, stderr):
    start = time.monotonic()
    with stderr.open("wb") as err:
        p = subprocess.run(
            argv, cwd=cwd, input=stdin, stdout=subprocess.PIPE,
            stderr=err, timeout=limit, check=True, shell=False,
        )
    return p.stdout, time.monotonic() - start


def check(actual, expected, description):
    if actual != expected:
        raise ValueError(f"{description}: output differs from reference")


def strict_zlib(stream):
    decoder = zlib.decompressobj()
    output = decoder.decompress(stream) + decoder.flush()
    if not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:
        raise ValueError("Trailing bytes or incomplete zlib stream")
    return output


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--suite", choices=SUITES, required=True)
    p.add_argument("--compiler-sha256", required=True)
    p.add_argument("--source-commit", required=True)
    p.add_argument("--repeats", type=int, default=5)
    p.add_argument("--jobs", type=parse_jobs, default=2,
                   help=f"Bazel job count (1-{MAX_BAZEL_JOBS}; default: 2)")
    p.add_argument("--build-seconds", type=int, default=18000)
    p.add_argument("--run-seconds", type=int, default=120)
    a = p.parse_args()

    if any(x < 1 for x in (
        a.repeats, a.jobs, a.build_seconds, a.run_seconds
    )):
        p.error("counts and timeouts must be positive")
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        p.error("released compiler requires Linux x86_64")

    repo = a.repo.resolve()
    rattle = repo / "rattle"
    out = a.output.resolve()
    if out.is_relative_to(repo):
        p.error("output must be outside checkout")

    compiler = rattle / "build/rattle"
    if not compiler.is_file() or not os.access(compiler, os.X_OK):
        p.error("install the exact source-built release compiler first")
    if sha(compiler) != a.compiler_sha256.lower():
        p.error("compiler hash mismatch")
    if (rattle / "user.bazelrc").exists():
        p.error("user.bazelrc present; use a clean checkout")

    def git(*args):
        return subprocess.check_output(
            ["git", *args], cwd=repo, text=True
        ).strip()

    if git("rev-parse", "HEAD") != a.source_commit.lower():
        p.error("checkout differs from requested source commit")
    if git("status", "--porcelain", "--untracked-files=no"):
        p.error("tracked files differ from the checked-out commit")

    bazel = shutil.which("bazel")
    if bazel is None:
        p.error("install Bazelisk as bazel; repository pins the version")

    out.mkdir(parents=True, exist_ok=False)
    report = {
        "schema": 1,
        "status": "running",
        "suite": a.suite,
        "commit": git("rev-parse", "HEAD"),
        "compiler_sha256": sha(compiler),
        "benchmark_script_sha256": sha(Path(__file__).resolve()),
        "bazel_version_pin": (
            rattle / ".bazelversion"
        ).read_text().strip(),
        "host": platform.platform(),
        "cpu_count": os.cpu_count(),
        "python": platform.python_version(),
        "zlib": zlib.ZLIB_RUNTIME_VERSION,
        "jobs": a.jobs,
        "repeats": a.repeats,
        "proof_mode": "checked=off (fresh checks; not --unproved)",
        "build_definition": (
            "new isolated Bazel output root; includes setup/downloads"
        ),
        "warm_definition": (
            "same output root; no source edit; incremental/no-op build"
        ),
        "runtime_definition": (
            "wall time including process launch and stdin/stdout transfer"
        ),
    }

    def save():
        temp = out / "report.tmp"
        temp.write_text(json.dumps(report, indent=2) + "\n")
        temp.replace(out / "report.json")

    save()

    def call(argv, label, *, stdin=None, limit=None):
        return run(
            [str(x) for x in argv],
            cwd=rattle,
            limit=limit or a.run_seconds,
            stdin=stdin,
            stderr=out / f"{label}.stderr",
        )

    prefix = [
        bazel, "--nosystem_rc", "--nohome_rc",
        f"--output_user_root={out / 'bazel-root'}",
    ]
    flags = [bazel_jobs_flag(a.jobs), "--define=checked=off"]
    if a.suite == "zlib":
        flags.append("--define=variant=faster")

    cmd = prefix + ["build"] + flags + SUITES[a.suite]

    try:
        # Bazel recognises --version only when it is the first/sole
        # argument. Cwd still selects the pinned .bazelversion.
        version, _ = call([bazel, "--version"], "bazel-version")
        report["bazel_version_actual"] = version.decode().strip()
        if report["bazel_version_actual"] != (
            "bazel " + report["bazel_version_pin"]
        ):
            raise ValueError("actual Bazel version differs from pin")
        print(f'Verified {report["bazel_version_actual"]}', flush=True)

        report["build_command"] = cmd

        for name in ("fresh", "warm"):
            b, seconds = call(cmd, name, limit=a.build_seconds)
            (out / f"{name}.stdout").write_bytes(b)
            report[name + "_build_seconds"] = seconds
            save()

        bin_path, _ = call(
            prefix + ["info"] + flags + ["bazel-bin"], "bazel-info"
        )
        bin_dir = Path(bin_path.decode().strip())

        if a.suite == "exprc":
            exe = bin_dir / "examples/exprc/cli/cli"
            report["example_binary_sha256"] = sha(exe)
            report["input_sha256"] = hashlib.sha256(EXPR).hexdigest()
            compile_time, exec_time = [], []

            for i in range(a.repeats):
                generated, elapsed = call(
                    [exe], f"expr-compile-{i}", stdin=EXPR
                )
                if not generated.startswith(b"\x7fELF"):
                    raise ValueError("expression compiler did not return ELF")

                program = out / f"expr-{i}"
                program.write_bytes(generated)
                program.chmod(0o700)

                result, runtime = call([program], f"expr-run-{i}")
                check(result, b"-21\n", "exprc generated program")
                compile_time.append(elapsed)
                exec_time.append(runtime)

            report["exprc_compile"] = summarize(compile_time)
            report["exprc_generated_program"] = summarize(exec_time)

        else:
            compress = bin_dir / "examples/zlib/compress/compress"
            decompress = bin_dir / "examples/zlib/decompress/decompress"
            report["example_binary_sha256"] = [
                sha(compress), sha(decompress)
            ]
            report["input_sha256"] = hashlib.sha256(PAYLOAD).hexdigest()
            report["input_bytes"] = len(PAYLOAD)
            enc, dec = [], []

            python_stream = zlib.compress(PAYLOAD, level=6)
            decoded, _ = call(
                [decompress], "python-zlib-compat", stdin=python_stream
            )
            check(decoded, PAYLOAD, "Python encoder / TarkSutra decoder")

            for i in range(a.repeats):
                packed, elapsed = call(
                    [compress, "6"], f"zlib-encode-{i}", stdin=PAYLOAD
                )
                check(
                    strict_zlib(packed), PAYLOAD,
                    "TarkSutra encoder / Python decoder",
                )
                unpacked, runtime = call(
                    [decompress], f"zlib-decode-{i}", stdin=packed
                )
                check(unpacked, PAYLOAD, "TarkSutra roundtrip")
                enc.append(elapsed)
                dec.append(runtime)

            report["zlib_encode"] = summarize(enc)
            report["zlib_decode"] = summarize(dec)
            report["compressed_bytes_last"] = len(packed)

        report["status"] = "passed"

    except Exception as e:
        report["status"] = "failed"
        report["error"] = str(e)
        raise

    finally:
        save()
        # Stop only this harness's isolated Bazel server.
        try:
            call(prefix + ["shutdown"], "shutdown")
        except Exception:
            pass


if __name__ == "__main__":
    main()
