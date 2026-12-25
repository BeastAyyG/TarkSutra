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


# Match the mathematical obligation, not the compiler-generated goal name.
# The first clause was actually named "returns" in the pinned checker, while
# the third was "returns-clause-unnamed-3". No label is guessed for clause 2.
EXPECTED_GOALS = {
    1: "x < 48 → result ≡ 255",
    2: "58 ≤ x → result ≡ 255",
    3: "48 ≤ x → x < 58 → result + 48 ≡ x",
}
_THEOREM_FAILURE = re.compile(
    r"ERROR: .*BUILD\.bazel:\d+:\d+: Checking the theorem of //:program failed: "
    r"\(Exit 1\): rattle failed: error executing RattleTheorem command "
    r"\(from _binary rule target //:program\) .*rattle theorem --crate-name program(?: .*)?"
)
_DECODER_REFUSAL = "error: `decode_decimal` has goals that its tactic doesn't prove"
_GOAL = re.compile(
    r"\s*goal (returns(?:-[A-Za-z0-9_-]+)?), line \d+\s*:\s*"
    r"⟦([^⟧]+)⟧ where x = args\.x, result = \S+\s*"
)


def refused_contract(code, output, clause):
    """Accept only one actual decoder theorem failure with its precise goal."""
    if code != 1 or clause not in EXPECTED_GOALS:
        return False
    lines = output.splitlines()
    # A setup, parser or unrelated theorem error cannot be redeemed by an
    # isolated goal substring elsewhere in the log. Demand the exact ordered
    # three error lines from the actual failed program theorem.
    errors = [(i, s) for i, s in enumerate(lines) if s.startswith(("ERROR:", "error:"))]
    if len(errors) != 3:
        return False
    (_, theorem), (decoder_i, decoder), (end_i, end) = errors
    if (_THEOREM_FAILURE.fullmatch(theorem) is None
            or decoder != _DECODER_REFUSAL
            or end != "ERROR: Build did NOT complete successfully"):
        return False
    block = lines[decoder_i + 1:end_i]
    if not block or re.fullmatch(r"\s*--> src/main\.rt:\d+:\d+", block[0]) is None:
        return False
    if not any(re.fullmatch(r"\s*\d+ \| fn decode_decimal\(x: u8\) -> u8", s) for s in block):
        return False
    found = [i for i, s in enumerate(block) if s == "found 1 error"]
    target = [i for i, s in enumerate(block) if s == "Target //:program failed to build"]
    if len(found) != 1 or len(target) != 1 or found[0] >= target[0]:
        return False
    diagnostic = block[:found[0]]
    goals = [(i, _GOAL.fullmatch(s)) for i, s in enumerate(diagnostic)
             if s.lstrip().startswith("goal ")]
    if len(goals) != 1 or goals[0][1] is None:
        return False
    goal_i, match = goals[0]
    name, formula = match.groups()
    numbered = re.fullmatch(r"returns-clause-unnamed-(\d+)", name)
    if numbered and int(numbered.group(1)) != clause:
        return False
    # Only insignificant whitespace is normalized; every operator, variable
    # and constant must agree with the pinned source clause exactly.
    if " ".join(formula.split()) != EXPECTED_GOALS[clause]:
        return False
    import_line = f"from Rattle.program.crate.needs use decode_decimal-{name}-goal"
    return sum(s.strip() == import_line for s in diagnostic[goal_i + 1:]) == 1


def refusal_regressions():
    """Offline parser tests from actual captured job 159327382921 excerpts.

    These two captures are real digit and low-sentinel outputs, selected
    line-for-line (with CI timestamps omitted). The high-sentinel goal was
    not run; its expectation comes solely from the exact source contract.
    Adversarial variants below are synthetic NEGATIVE tests, not proof logs.
    """
    digit = """ERROR: /home/runner/work/_temp/decimal-acceptance/workspace/BUILD.bazel:2:14: Checking the theorem of //:program failed: (Exit 1): rattle failed: error executing RattleTheorem command (from _binary rule target //:program) bazel-out/k8-fastbuild/bin/external/rattle+/rattle theorem --crate-name program --output bazel-out/k8-fastbuild/bin/program.theorem --threads 12 --logic-hashes ... (remaining 107 arguments skipped)
error: `decode_decimal` has goals that its tactic doesn't prove
 --> src/main.rt:4:1
4 | fn decode_decimal(x: u8) -> u8
    goal returns-clause-unnamed-3, line 15 : ⟦48 ≤ x → x < 58 → result + 48 ≡ x⟧ where x = args.x, result = if-x-lt48.value
      from Rattle.program.crate.needs use decode_decimal-returns-clause-unnamed-3-goal
found 1 error
Target //:program failed to build
ERROR: Build did NOT complete successfully"""
    low = """ERROR: /home/runner/work/_temp/decimal-acceptance/workspace/BUILD.bazel:2:14: Checking the theorem of //:program failed: (Exit 1): rattle failed: error executing RattleTheorem command (from _binary rule target //:program) bazel-out/k8-fastbuild/bin/external/rattle+/rattle theorem --crate-name program --output bazel-out/k8-fastbuild/bin/program.theorem --threads 12 --logic-hashes ... (remaining 107 arguments skipped)
error: `decode_decimal` has goals that its tactic doesn't prove
 --> src/main.rt:4:1
4 | fn decode_decimal(x: u8) -> u8
    goal returns, line 15 : ⟦x < 48 → result ≡ 255⟧ where x = args.x, result = if-x-lt48.value
      from Rattle.program.crate.needs use decode_decimal-returns-goal
found 1 error
Target //:program failed to build
ERROR: Build did NOT complete successfully"""
    require(refused_contract(1, digit, 3), "captured digit refusal rejected")
    require(refused_contract(1, low, 1), "captured low-sentinel refusal rejected")
    require(not refused_contract(1, low, 2) and not refused_contract(1, digit, 2),
            "unrun high-sentinel incorrectly inferred from other goals")
    require(not refused_contract(0, low, 1), "successful build accepted as refusal")
    require(not refused_contract(2, low, 1), "unrelated exit code accepted")
    require(not refused_contract(-9, low, 1), "terminated build accepted")
    require(not refused_contract(1, low.replace("x < 48 → result ≡ 255",
                                                "x < 48 → result ≡ 254"), 1),
            "wrong formula accepted")
    require(not refused_contract(1, low.replace("decode_decimal-returns-goal",
                                                "another_function-returns-goal"), 1),
            "foreign goal binding accepted")
    require(not refused_contract(1, low.replace("RattleTheorem", "RattleTyping"), 1),
            "non-theorem action accepted")
    require(not refused_contract(1, low.replace("//:program failed", "//:other failed"), 1),
            "foreign theorem target accepted")
    require(not refused_contract(1, "ERROR: setup failed\n" + low, 1),
            "setup failure plus diagnostic accepted")
    require(not refused_contract(1, low.replace(_DECODER_REFUSAL, "error: unexpected token"), 1),
            "parser failure accepted")
    require(not refused_contract(1, low.replace(_DECODER_REFUSAL,
                                                _DECODER_REFUSAL.replace("decode_decimal", "other")), 1),
            "foreign decoder diagnostic accepted")
    require(not refused_contract(1, low.replace("src/main.rt:4:1", "src/other.rt:4:1"), 1),
            "foreign source location accepted")
    require(not refused_contract(1, low.replace("goal returns,", "goal returns-clause-unnamed-2,")
                                 .replace("decode_decimal-returns-goal", "decode_decimal-returns-clause-unnamed-2-goal"), 1),
            "wrong numbered goal accepted despite matching expression")
    require(not refused_contract(1, low.replace("found 1 error", "found 2 errors"), 1),
            "multiple errors accepted")
    require(not refused_contract(1, low.replace("    goal returns,", "    -- goal returns,"), 1),
            "quoted goal text accepted")
    print("PASS: captured digit/low goal parser and adversarial refusal regressions", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--toolchain", type=Path, required=True)
    p.add_argument("--scratch", type=Path, required=True)
    a = p.parse_args()
    refusal_regressions()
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
