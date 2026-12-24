#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build and execute a checked original decimal decoder; reject a false-contract mutation."""
from pathlib import Path
import argparse
import hashlib
import json
import subprocess
import re

PIN = "249675a02b25415ae6456af04810283c08f3bc27"
COMPILER = "f4d876899f2d9836f8f09e56bfcf66f4159ca0611248b1d97a76530cc70f2a75"
BAZEL = "9.3.1"
BUILD = """load("@rattle//bazel:rules.bzl", "rattle_binary")
rattle_binary(name = "program", deps = ["@rattle//library/std"], proved = True, axioms = [])
"""
PROOF = "pub from Rattle.core.specs.Lemmas.Auto use auto as default_tactic\n"
SOURCE = Path(__file__).with_name("src") / "main.rt"

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def require(ok, why):
    if not ok:
        raise RuntimeError(why)

def build(prefix, workspace, log):
    with log.open("wb") as stream:
        result = subprocess.run(prefix + ["build", "--define=checked=off",
                                          "--lockfile_mode=off", "--jobs=2", ":program"],
                                cwd=workspace, stdout=stream, stderr=subprocess.STDOUT,
                                timeout=7200)
    output = log.read_text(encoding="utf-8", errors="replace")
    print(output, flush=True)
    return result.returncode, re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", output)

def expected(byte):
    # Independent standard-library ASCII classification, no copy of .rt formula.
    raw = bytes([byte])
    return int(raw) if raw.isdigit() else 255

# Pin the three explicit obligations: mutation coverage must not silently pass
# if one is deleted or replaced with a weaker contract.
CONTRACT = """#[total]
fn decode_decimal(x: u8) -> u8
    ensures { x < 48 → result ≡ 255 }
    ensures { 58 ≤ x → result ≡ 255 }
    ensures { 48 ≤ x → x < 58 → result + 48 ≡ x }
"""
MUTATIONS = (
    ("digit-off-by-one", "        x - 48\n", "        x - 47\n", 3),
    ("low-sentinel", "    if x < 48 {\n        255\n", "    if x < 48 {\n        254\n", 1),
    ("high-sentinel", "    } else {\n        255\n    }\n}", "    } else {\n        254\n    }\n}", 2),
)


def independent_mutations(good):
    require(good.count(CONTRACT) == 1, "exact decoder contract changed or missing")
    for name, anchor, replacement, clause in MUTATIONS:
        require(good.count(anchor) == 1, f"{name}: mutation anchor absent or duplicated")
        # Every mutant starts from the unmodified positive source, changing
        # only one branch. The exact contract and harness are unchanged.
        bad = good.replace(anchor, replacement, 1)
        require(bad != good and bad.count(CONTRACT) == 1, f"{name}: invalid source mutation")
        yield name, bad, clause


def refused_contract(code, output, clause):
    # A failing build alone is not evidence. Require the actual theorem
    # action, its named decoder diagnostic, and the expected named goal.
    return (
        code != 0
        and "Checking the theorem of //:program failed" in output
        and "RattleTheorem" in output
        and "`decode_decimal` has goals that its tactic doesn't prove" in output
        and f"goal returns-clause-unnamed-{clause}," in output
        and f"decode_decimal-returns-clause-unnamed-{clause}-goal" in output
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--toolchain", type=Path, required=True)
    p.add_argument("--scratch", type=Path, required=True)
    a = p.parse_args()
    repo, scratch = a.toolchain.resolve(), a.scratch.resolve()
    scratch.mkdir(mode=0o700)
    compiler = repo / "rattle/build/rattle"
    require(subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"]).decode().strip() == PIN,
            "wrong source checkout")
    require(not subprocess.check_output(["git", "-C", str(repo), "status", "--porcelain", "--untracked-files=no"]),
            "modified toolchain source")
    extras = set(subprocess.check_output(["git", "-C", str(repo), "ls-files", "--others", "-z"]).split(b"\0"))
    require(not extras - {b"", b"rattle/build/rattle"}, "unexpected toolchain inputs")
    require(compiler.is_file() and not compiler.is_symlink() and digest(compiler) == COMPILER, "wrong compiler")
    work = scratch / "workspace"
    work.mkdir()
    (work / "src").mkdir()
    (work / "proofs").mkdir()
    source = work / "src/main.rt"
    good = SOURCE.read_text(encoding="utf-8")
    mutants = list(independent_mutations(good))
    source.write_text(good, encoding="utf-8")
    (work / "BUILD.bazel").write_text(BUILD, encoding="utf-8")
    (work / "proofs/Lib.antt").write_text(PROOF, encoding="utf-8")
    (work / ".bazelversion").write_text(BAZEL + "\n", encoding="utf-8")
    (work / "MODULE.bazel").write_text('bazel_dep(name = "rattle")\nlocal_path_override(module_name = "rattle", path = '
                                           + json.dumps(str(repo / "rattle")) + ')\n', encoding="utf-8")
    require(subprocess.check_output(["bazel", "--version"], cwd=work).decode().strip() == "bazel " + BAZEL,
            "incorrect Bazel version")
    root = scratch / "bazel-root"
    prefix = ["bazel", "--ignore_all_rc_files", "--output_user_root=" + str(root)]
    try:
        code, _ = build(prefix, work, scratch / "valid.log")
        require(code == 0, f"valid proof build failed with {code}")
        elf = (work / "bazel-bin/program").resolve(strict=True)
        require(elf.is_relative_to(root) and elf.read_bytes()[:4] == b"\x7fELF", "missing same-run ELF")
        print("VALID ELF", digest(elf), "SOURCE", digest(source), flush=True)
        for byte in range(256):
            actual = subprocess.run([elf], input=bytes([byte]), capture_output=True, timeout=5)
            require((actual.returncode, actual.stdout, actual.stderr) == (expected(byte), b"", b""),
                    f"byte {byte}: expected {expected(byte)}, got {actual}")
        eof = subprocess.run([elf], input=b"", capture_output=True, timeout=5)
        require((eof.returncode, eof.stdout, eof.stderr) == (254, b"", b""), "EOF handling")
        print("PASS: 256 exhaustive ASCII byte oracle cases + EOF", flush=True)
        # The positive executable is never used for any negative case.
        for name, bad, clause in mutants:
            source.write_text(bad, encoding="utf-8")
            print("MUTATED SOURCE", name, digest(source), flush=True)
            code, output = build(prefix, work, scratch / f"invalid-{name}.log")
            require(refused_contract(code, output, clause),
                    f"{name}: negative must fail at unchanged decoder contract clause {clause}, not setup/syntax")
            print(f"PASS: {name} rejected by actual proof checker at clause {clause}; no negative executable used.",
                  flush=True)
        print("PASS: all three independent contract mutations rejected.", flush=True)
    finally:
        subprocess.run(prefix + ["shutdown"], cwd=work, timeout=60, check=False)

if __name__ == "__main__":
    main()
