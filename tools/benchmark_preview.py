#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Measure TarkSutra's own trusted examples; never claim upstream measurements."""
import argparse
import hashlib
import json
import operator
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


# Independent host oracle for the released expression compiler's documented
# signed-64 postfix language. These checks are runtime evidence, not a proof of
# the executable compiler or functional correctness of its parsing driver.
EXPR_BOUNDARIES = (
    -(1 << 63), -(1 << 63) + 1, -(1 << 32), -2, -1, 0, 1, 2,
    (1 << 31) - 1, 1 << 31, (1 << 32) - 1, (1 << 63) - 2, (1 << 63) - 1,
)
EXPR_CORPUS_LIMIT_SECONDS = 180
EXPR_BAD_SYNTAX_STDERR = (
    b"usage: echo 1 2 add 7 mul neg | cli > program\n"
    b"It takes signed 64-bit integers and neg, not, add, sub, mul, and, or, xor.\n"
)
EXPR_UNARY = {"neg": operator.neg, "not": operator.invert}
EXPR_BINARY = {
    "add": operator.add, "sub": operator.sub, "mul": operator.mul,
    "and": operator.and_, "or": operator.or_, "xor": operator.xor,
}


def signed_word(value):
    """Reduce an arbitrary precision integer modulo 2^64, then print signed."""
    return ((value + (1 << 63)) % (1 << 64)) - (1 << 63)


def exprc_corpus():
    """Generate a fixed ordered roster, with the oracle independent of parsing."""
    def valid(name, text, value):
        return {
            "name": name,
            "input": text.encode("ascii"),
            "compile_exit": 0,
            "expected_stdout": f"{signed_word(value)}\n".encode("ascii"),
        }

    for i, x in enumerate(EXPR_BOUNDARIES):
        yield valid(f"constant-{i}", f"{x}\n", x)

    for name, op in EXPR_UNARY.items():
        for i, x in enumerate(EXPR_BOUNDARIES):
            yield valid(f"{name}-{i}", f"{x} {name}\n", op(x))

    for name, op in EXPR_BINARY.items():
        for i, x in enumerate(EXPR_BOUNDARIES):
            for j, y in enumerate(EXPR_BOUNDARIES):
                yield valid(f"{name}-{i}-{j}", f"{x} {y} {name}\n", op(x, y))

    # Fixed SHAKE bytes rather than an unseeded or version-dependent RNG.
    # An independently evaluated expression tree exercises multi-op order,
    # rather than using the tested driver to parse the oracle's own input.
    for i in range(64):
        raw = hashlib.shake_256(f"tarksutra-exprc-corpus-v1:{i}".encode()).digest(36)
        x, y, z, w = [int.from_bytes(raw[k:k+8], "little", signed=True)
                      for k in range(0, 32, 8)]
        names = tuple(EXPR_BINARY)
        a, b, c = [names[n % len(names)] for n in raw[32:35]]
        u = tuple(EXPR_UNARY)[raw[35] % len(EXPR_UNARY)]
        left = signed_word(EXPR_BINARY[a](x, y))
        right = signed_word(EXPR_BINARY[b](z, w))
        middle = signed_word(EXPR_BINARY[c](left, right))
        # No trailing newline for odd rows, mixed whitespace for even rows.
        text = f"{x} {y} {a} {z} {w} {b} {c} {u}"
        if i % 2 == 0:
            text = "\t" + text.replace(" ", " \r\n") + "\n"
        yield valid(f"composed-{i}", text, EXPR_UNARY[u](middle))

    # The pinned CLI documents bad syntax exit 1. These are driver checks,
    # not requirements of the pure compile theorem.
    malformed = {
        "empty": b"", "whitespace": b" \t\r\n", "missing-unary-operand": b"neg\n",
        "missing-binary-operand": b"1 add\n", "extra-operands": b"1 2\n",
        "unknown-word": b"1 bogus\n", "trailing-operand": b"1 2 add 9\n",
        "positive-overflow": b"9223372036854775808\n",
        "negative-overflow": b"-9223372036854775809\n",
        "invalid-utf8": b"\xff\n",
    }
    for name, text in malformed.items():
        yield {"name": f"bad-{name}", "input": text, "compile_exit": 1,
               "expected_stdout": b""}


def exprc_corpus_evidence(cases):
    """Portable normalized corpus manifest; bytes are always encoded as hex."""
    return [
        {"name": case["name"], "input_hex": case["input"].hex(),
         "compile_exit": case["compile_exit"],
         "expected_stdout_hex": case["expected_stdout"].hex()}
        for case in cases
    ]


def verify_x86_64_elf(image):
    # Exact ELF magic, ELF64 class, little endian, ELF version and x86-64 machine.
    if (len(image) < 64 or image[:7] != b"\x7fELF\x02\x01\x01"
            or int.from_bytes(image[18:20], "little") != 62):
        raise ValueError("expression compiler did not return an x86-64 ELF")


def run_exprc_corpus(exe, *, cwd, out, limit, summary, cases=None,
                     execute=subprocess.run, clock=time.monotonic,
                     total_limit=EXPR_CORPUS_LIMIT_SECONDS):
    """Untimed differential coverage; bounded total run, stop on first failure."""
    if limit <= 0 or total_limit <= 0:
        raise ValueError("expression corpus time limits must be positive")
    deadline = clock() + total_limit

    def remaining():
        left = deadline - clock()
        if left <= 0:
            raise TimeoutError("expression differential corpus wall-clock budget exhausted")
        return min(limit, left)

    cases = list(exprc_corpus() if cases is None else cases)
    manifest = exprc_corpus_evidence(cases)
    manifest_bytes = (json.dumps(manifest, sort_keys=True, separators=(",", ":")) + "\n").encode()
    manifest_path = out / "exprc-corpus-manifest.json"
    rows_path = out / "exprc-corpus-results.jsonl"
    program = out / "exprc-oracle-program"
    with manifest_path.open("xb") as f:
        f.write(manifest_bytes)
    summary.update({
        "status": "running", "definition": "untimed fixed differential runtime/driver coverage",
        "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
        "manifest_file": manifest_path.name, "results_file": rows_path.name,
        "cases": len(cases), "positive_cases": sum(c["compile_exit"] == 0 for c in cases),
        "negative_cases": sum(c["compile_exit"] != 0 for c in cases),
        "attempted": 0, "passed": 0, "failed": 0,
        "total_wall_clock_limit_seconds": total_limit,
        "per_process_limit_seconds": limit,
    })
    if not cases or len({c["name"] for c in cases}) != len(cases):
        summary["status"] = "failed"
        raise ValueError("empty or duplicate-name expression corpus")
    try:
        with rows_path.open("x", encoding="utf-8") as results:
            for case, record in zip(cases, manifest):
                row = dict(record, status="failed")
                summary["attempted"] += 1
                created = False
                try:
                    compiled = execute([str(exe)], cwd=cwd, input=case["input"],
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                       timeout=remaining(), check=False)
                    row["observed_compile_exit"] = compiled.returncode
                    row["compile_stdout_sha256"] = hashlib.sha256(compiled.stdout).hexdigest()
                    row["compile_stdout_bytes"] = len(compiled.stdout)
                    row["compile_stderr_sha256"] = hashlib.sha256(compiled.stderr).hexdigest()
                    if compiled.returncode != case["compile_exit"]:
                        raise ValueError(f"compile exit {compiled.returncode}, expected {case['compile_exit']}")
                    if case["compile_exit"] != 0:
                        check(compiled.stdout, b"", "bad syntax must not emit executable bytes")
                        check(compiled.stderr, EXPR_BAD_SYNTAX_STDERR, "bad syntax must emit exact documented usage")
                        row["observed_stdout_hex"] = compiled.stdout.hex()
                    else:
                        check(compiled.stderr, b"", "successful expression compiler stderr")
                        verify_x86_64_elf(compiled.stdout)
                        row["elf_sha256"] = hashlib.sha256(compiled.stdout).hexdigest()
                        # Fresh exclusive file per successful compiler invocation.
                        with program.open("xb") as f:
                            created = True
                            f.write(compiled.stdout)
                        program.chmod(0o700)
                        ran = execute([str(program)], cwd=cwd, input=b"", stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, timeout=remaining(), check=False)
                        row["observed_run_exit"] = ran.returncode
                        row["observed_stdout_hex"] = ran.stdout[:256].hex()
                        row["observed_stdout_bytes"] = len(ran.stdout)
                        row["runtime_stderr_sha256"] = hashlib.sha256(ran.stderr).hexdigest()
                        if ran.returncode != 0:
                            raise ValueError(f"generated program exit {ran.returncode}, expected 0")
                        check(ran.stdout, case["expected_stdout"], "generated expression differs from host oracle")
                        check(ran.stderr, b"", "generated expression must not emit stderr")
                    remaining()  # Do not label a budget-overrun final case successful.
                    row["status"] = "passed"
                    summary["passed"] += 1
                except Exception as error:
                    summary["failed"] += 1
                    summary["first_failure"] = case["name"]
                    row["error"] = str(error)[:500]
                    raise ValueError(f"exprc differential case {case['name']}: {error}") from error
                finally:
                    if created:
                        program.unlink(missing_ok=True)
                    results.write(json.dumps(row, sort_keys=True) + "\n")
                    results.flush()
        summary["status"] = "passed"
    except BaseException:
        summary["status"] = "failed"
        raise
    finally:
        if rows_path.is_file():
            summary["results_sha256"] = sha(rows_path)
    return summary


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
            # Run after both fixed-input timed samples are complete; do not mix
            # differential corpus timing into the historical benchmark medians.
            report["exprc_runtime_oracle"] = {}
            run_exprc_corpus(exe, cwd=rattle, out=out, limit=a.run_seconds,
                             summary=report["exprc_runtime_oracle"])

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
