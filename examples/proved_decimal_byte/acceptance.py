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


# Match the exact mathematical obligation and the observed generated label
# together. All three labels/locations are from the same pinned checker,
# confirmed in run 51761619877 / job 160017933980.
EXPECTED_GOALS = {
    1: ("returns", "x < 48 → result ≡ 255"),
    2: ("returns-clause-unnamed-2", "58 ≤ x → result ≡ 255"),
    3: ("returns-clause-unnamed-3", "48 ≤ x → x < 58 → result + 48 ≡ x"),
}
_THEOREM_FAILURE = re.compile(
    r"ERROR: .*BUILD\.bazel:2:14: Checking the theorem of //:program failed: "
    r"\(Exit 1\): rattle failed: error executing RattleTheorem command "
    r"\(from _binary rule target //:program\) .*rattle theorem --crate-name program(?: .*)?"
)
_DECODER_REFUSAL = "error: `decode_decimal` has goals that its tactic doesn't prove"
_SOURCE_EXCERPT = [
    " --> src/main.rt:4:1", "  |", "4 | fn decode_decimal(x: u8) -> u8", "  | ^",
]


def refused_contract(code, output, clause):
    """Accept only the observed decoder theorem failure for the exact goal."""
    if code != 1 or clause not in EXPECTED_GOALS:
        return False
    lines = output.splitlines()
    # Indented error headers also count. A second setup/parser error must
    # never be hidden by whitespace, or by a valid refusal elsewhere.
    errors = [(i, s) for i, s in enumerate(lines)
              if s.lstrip().lower().startswith("error:")]
    if len(errors) != 3:
        return False
    (_, theorem), (decoder_i, decoder), (end_i, end) = errors
    if (_THEOREM_FAILURE.fullmatch(theorem) is None
            or decoder != _DECODER_REFUSAL
            or end != "ERROR: Build did NOT complete successfully"
            or any(s.strip() for s in lines[end_i + 1:])):
        return False
    block = lines[decoder_i + 1:end_i]
    if block[:4] != _SOURCE_EXCERPT:
        return False
    found = [(i, s) for i, s in enumerate(block)
             if re.fullmatch(r"\s*found \d+ errors?\s*", s)]
    target = [(i, s) for i, s in enumerate(block)
              if re.fullmatch(r"\s*Target .* failed to build\s*", s)]
    if (len(found) != 1 or len(target) != 1
            or found[0][1] != "found 1 error"
            or target[0][1] != "Target //:program failed to build"
            or found[0][0] >= target[0][0]):
        return False
    name, formula = EXPECTED_GOALS[clause]
    expected_goal = (f"    goal {name}, line 15 : ⟦{formula}⟧ "
                     "where x = args.x, result = if-x-lt48.value")
    goals = [(i, s) for i, s in enumerate(block) if s.lstrip().startswith("goal ")]
    if len(goals) != 1 or goals[0][1] != expected_goal:
        return False
    goal_i = goals[0][0]
    # All three actual refusals include a consistent generated proof
    # import, declaration and tactic template, in that order before the
    # one-error summary. A quoted/import-only imitation is insufficient.
    symbol = f"decode_decimal-{name}"
    required = (
        f"      from Rattle.program.crate.needs use {symbol}-goal",
        f"      pub {symbol} {{𝓁}} : {symbol}-goal {{𝓁}}",
        f"      {symbol} known = grind_qf",
    )
    positions = [[i for i, s in enumerate(block) if s == line] for line in required]
    if any(len(p) != 1 for p in positions):
        return False
    import_i, pub_i, tactic_i = (p[0] for p in positions)
    return 4 <= goal_i < import_i < pub_i < tactic_i < found[0][0]


def refusal_regressions():
    """Offline parser regressions using the complete three actual build logs.

    Captured from 51761619877/job 160017933980, removing only the GitHub
    Actions timestamp prefix. Altered logs below are synthetic negative tests,
    never evidence of a compiler execution.
    """
    fixtures = {
        "digit-off-by-one": "Computing main repo mapping: \nLoading: \nLoading: 0 packages loaded\nAnalyzing: target //:program (0 packages loaded, 0 targets configured)\nAnalyzing: target //:program (0 packages loaded, 0 targets configured)\n\nINFO: Analyzed target //:program (0 packages loaded, 0 targets configured).\n[6 / 10] Checking the theorem of //:program; 1s processwrapper-sandbox\nERROR: /home/runner/work/_temp/decimal-acceptance/workspace/BUILD.bazel:2:14: Checking the theorem of //:program failed: (Exit 1): rattle failed: error executing RattleTheorem command (from _binary rule target //:program) bazel-out/k8-fastbuild/bin/external/rattle+/rattle theorem --crate-name program --output bazel-out/k8-fastbuild/bin/program.theorem --threads 12 --logic-hashes ... (remaining 107 arguments skipped)\n\nUse --sandbox_debug to see verbose messages from the sandbox and retain the sandbox build root for debugging\nerror: `decode_decimal` has goals that its tactic doesn't prove\n --> src/main.rt:4:1\n  |\n4 | fn decode_decimal(x: u8) -> u8\n  | ^\n      this-call : ThisCall\n      args : { x : ℕ; }\n      ranges : { x : args.x < (2 ^ 8); }\n      if-x-lt48 : { is : 48 ≤ args.x; }\n      if-x-lt58 : { is : args.x < 58; }\n      -- no longer known: if-x-lt48, if-x-lt58\n      if-x-lt48 : { value : ℕ; branch :\n      | inl way\n        if-x-lt48 : { is : args.x < 48; }\n        value-is : if-x-lt48.value ≡ 255\n      | inr way\n        if-x-lt48 : { is : 48 ≤ args.x; }\n        if-x-lt58 : { value : ℕ; branch :\n        | inl way\n          if-x-lt58 : { is : args.x < 58; }\n          value-is : if-x-lt58.value ≡ args.x - 47\n        | inr way\n          if-x-lt58 : { is : 58 ≤ args.x; }\n          value-is : if-x-lt58.value ≡ 255\n        }\n        ranges-if-x-lt58 : { value : if-x-lt58.value < (2 ^ 8); }\n        value-is : if-x-lt48.value ≡ if-x-lt58.value\n      }\n      ranges-if-x-lt48 : { value : if-x-lt48.value < (2 ^ 8); }\n    goal returns-clause-unnamed-3, line 15 : ⟦48 ≤ x → x < 58 → result + 48 ≡ x⟧ where x = args.x, result = if-x-lt48.value\n    if a goal is false, fix the code, its contract or an invariant\n    otherwise answer each goal in proofs/, like this:\n      from RattleGenerated.Prelude use ThisTarget\n      mod proofs ⦃this_target : ThisTarget⦄ where\n      from Rattle.program.crate.needs use decode_decimal-returns-clause-unnamed-3-goal\n      pub decode_decimal-returns-clause-unnamed-3 {𝓁} : decode_decimal-returns-clause-unnamed-3-goal {𝓁}\n      -- A tactic sees inside an `unfoldable` spec only with the line `unfolding NAME` here.\n      decode_decimal-returns-clause-unnamed-3 known = grind_qf\n\nfound 1 error\nTarget //:program failed to build\nUse --verbose_failures to see the command lines of failed build steps.\nINFO: Elapsed time: 2.440s, Critical Path: 2.01s\nINFO: 4 processes: 2 internal, 2 processwrapper-sandbox.\nERROR: Build did NOT complete successfully",
        "low-sentinel": "Computing main repo mapping: \nLoading: \nLoading: 0 packages loaded\nAnalyzing: target //:program (0 packages loaded, 0 targets configured)\nAnalyzing: target //:program (0 packages loaded, 0 targets configured)\n\nINFO: Analyzed target //:program (0 packages loaded, 0 targets configured).\nERROR: /home/runner/work/_temp/decimal-acceptance/workspace/BUILD.bazel:2:14: Checking the theorem of //:program failed: (Exit 1): rattle failed: error executing RattleTheorem command (from _binary rule target //:program) bazel-out/k8-fastbuild/bin/external/rattle+/rattle theorem --crate-name program --output bazel-out/k8-fastbuild/bin/program.theorem --threads 12 --logic-hashes ... (remaining 107 arguments skipped)\n\nUse --sandbox_debug to see verbose messages from the sandbox and retain the sandbox build root for debugging\nerror: `decode_decimal` has goals that its tactic doesn't prove\n --> src/main.rt:4:1\n  |\n4 | fn decode_decimal(x: u8) -> u8\n  | ^\n      this-call : ThisCall\n      args : { x : ℕ; }\n      ranges : { x : args.x < (2 ^ 8); }\n      if-x-lt48 : { is : 48 ≤ args.x; }\n      if-x-lt58 : { is : args.x < 58; }\n      -- no longer known: if-x-lt48, if-x-lt58\n      if-x-lt48 : { value : ℕ; branch :\n      | inl way\n        if-x-lt48 : { is : args.x < 48; }\n        value-is : if-x-lt48.value ≡ 254\n      | inr way\n        if-x-lt48 : { is : 48 ≤ args.x; }\n        if-x-lt58 : { value : ℕ; branch :\n        | inl way\n          if-x-lt58 : { is : args.x < 58; }\n          value-is : if-x-lt58.value ≡ args.x - 48\n        | inr way\n          if-x-lt58 : { is : 58 ≤ args.x; }\n          value-is : if-x-lt58.value ≡ 255\n        }\n        ranges-if-x-lt58 : { value : if-x-lt58.value < (2 ^ 8); }\n        value-is : if-x-lt48.value ≡ if-x-lt58.value\n      }\n      ranges-if-x-lt48 : { value : if-x-lt48.value < (2 ^ 8); }\n    goal returns, line 15 : ⟦x < 48 → result ≡ 255⟧ where x = args.x, result = if-x-lt48.value\n      -- change the statement, or bring in a hypothesis that rules out the values shown — `grind_qf`: the goal does not follow.\n      -- The hypotheses hold, and the goal fails, where it asks for `std.Path.◌≡◌ known.if-x-lt48.value 255`, at `known.if-x-lt48.value` = `254`, `known.args.x` = `0`\n    if a goal is false, fix the code, its contract or an invariant\n    otherwise answer each goal in proofs/, like this:\n      from RattleGenerated.Prelude use ThisTarget\n      mod proofs ⦃this_target : ThisTarget⦄ where\n      from Rattle.program.crate.needs use decode_decimal-returns-goal\n      pub decode_decimal-returns {𝓁} : decode_decimal-returns-goal {𝓁}\n      -- A tactic sees inside an `unfoldable` spec only with the line `unfolding NAME` here.\n      decode_decimal-returns known = grind_qf\n\nfound 1 error\nTarget //:program failed to build\nUse --verbose_failures to see the command lines of failed build steps.\nINFO: Elapsed time: 2.070s, Critical Path: 1.77s\nINFO: 4 processes: 2 internal, 2 processwrapper-sandbox.\nERROR: Build did NOT complete successfully",
        "high-sentinel": "Computing main repo mapping: \nLoading: \nLoading: 0 packages loaded\nAnalyzing: target //:program (0 packages loaded, 0 targets configured)\nAnalyzing: target //:program (0 packages loaded, 0 targets configured)\n\nINFO: Analyzed target //:program (0 packages loaded, 0 targets configured).\nERROR: /home/runner/work/_temp/decimal-acceptance/workspace/BUILD.bazel:2:14: Checking the theorem of //:program failed: (Exit 1): rattle failed: error executing RattleTheorem command (from _binary rule target //:program) bazel-out/k8-fastbuild/bin/external/rattle+/rattle theorem --crate-name program --output bazel-out/k8-fastbuild/bin/program.theorem --threads 12 --logic-hashes ... (remaining 107 arguments skipped)\n\nUse --sandbox_debug to see verbose messages from the sandbox and retain the sandbox build root for debugging\nerror: `decode_decimal` has goals that its tactic doesn't prove\n --> src/main.rt:4:1\n  |\n4 | fn decode_decimal(x: u8) -> u8\n  | ^\n      this-call : ThisCall\n      args : { x : ℕ; }\n      ranges : { x : args.x < (2 ^ 8); }\n      if-x-lt48 : { is : 48 ≤ args.x; }\n      if-x-lt58 : { is : args.x < 58; }\n      -- no longer known: if-x-lt48, if-x-lt58\n      if-x-lt48 : { value : ℕ; branch :\n      | inl way\n        if-x-lt48 : { is : args.x < 48; }\n        value-is : if-x-lt48.value ≡ 255\n      | inr way\n        if-x-lt48 : { is : 48 ≤ args.x; }\n        if-x-lt58 : { value : ℕ; branch :\n        | inl way\n          if-x-lt58 : { is : args.x < 58; }\n          value-is : if-x-lt58.value ≡ args.x - 48\n        | inr way\n          if-x-lt58 : { is : 58 ≤ args.x; }\n          value-is : if-x-lt58.value ≡ 254\n        }\n        ranges-if-x-lt58 : { value : if-x-lt58.value < (2 ^ 8); }\n        value-is : if-x-lt48.value ≡ if-x-lt58.value\n      }\n      ranges-if-x-lt48 : { value : if-x-lt48.value < (2 ^ 8); }\n    goal returns-clause-unnamed-2, line 15 : ⟦58 ≤ x → result ≡ 255⟧ where x = args.x, result = if-x-lt48.value\n    if a goal is false, fix the code, its contract or an invariant\n    otherwise answer each goal in proofs/, like this:\n      from RattleGenerated.Prelude use ThisTarget\n      mod proofs ⦃this_target : ThisTarget⦄ where\n      from Rattle.program.crate.needs use decode_decimal-returns-clause-unnamed-2-goal\n      pub decode_decimal-returns-clause-unnamed-2 {𝓁} : decode_decimal-returns-clause-unnamed-2-goal {𝓁}\n      -- A tactic sees inside an `unfoldable` spec only with the line `unfolding NAME` here.\n      decode_decimal-returns-clause-unnamed-2 known = grind_qf\n\nfound 1 error\nTarget //:program failed to build\nUse --verbose_failures to see the command lines of failed build steps.\nINFO: Elapsed time: 2.003s, Critical Path: 1.74s\nINFO: 4 processes: 2 internal, 2 processwrapper-sandbox.\nERROR: Build did NOT complete successfully",
    }
    for mutation, _, _, clause in MUTATIONS:
        actual = fixtures[mutation]
        require(refused_contract(1, actual, clause), f"captured {mutation} refusal rejected")
        for other in EXPECTED_GOALS:
            if other != clause:
                require(not refused_contract(1, actual, other), "incorrect clause inferred")
    low = fixtures["low-sentinel"]
    digit = fixtures["digit-off-by-one"]
    adversarial = (
        ("wrong formula", low.replace("x < 48 → result ≡ 255", "x < 48 → result ≡ 254")),
        ("foreign goal binding", low.replace("decode_decimal-returns-goal", "another_function-returns-goal")),
        ("non-theorem action", low.replace("RattleTheorem", "RattleTyping")),
        ("foreign theorem target", low.replace("//:program failed", "//:other failed")),
        ("setup error", "ERROR: setup failed\n" + low),
        ("parser error", low.replace(_DECODER_REFUSAL, "error: unexpected token")),
        ("foreign decoder", low.replace(_DECODER_REFUSAL, _DECODER_REFUSAL.replace("decode_decimal", "other"))),
        ("wrong source path", low.replace("src/main.rt:4:1", "src/other.rt:4:1")),
        ("wrong source span", low.replace("src/main.rt:4:1", "src/main.rt:999:5").replace(
            "4 | fn decode_decimal", "999 | fn decode_decimal")),
        ("wrong numbered goal", low.replace("goal returns,", "goal returns-clause-unnamed-2,").replace(
            "decode_decimal-returns", "decode_decimal-returns-clause-unnamed-2")),
        ("arbitrary goal label", low.replace("goal returns,", "goal returns-random,").replace(
            "decode_decimal-returns", "decode_decimal-returns-random")),
        ("wrong result mapping", low.replace("where x = args.x, result = if-x-lt48.value",
                                             "where x = args.x, result = unrelated")),
        ("wrong goal line", low.replace("goal returns, line 15", "goal returns, line 99")),
        ("multiple errors", low.replace("found 1 error", "found 2 errors")),
        ("indented extra error", low.replace("found 1 error", "  error: unrelated parse failure\nfound 1 error")),
        ("quoted goal", low.replace("    goal returns,", "    -- goal returns,")),
        ("missing pub declaration", "\n".join(s for s in low.splitlines()
                                               if not s.strip().startswith("pub decode_decimal-returns"))),
        ("missing tactic template", "\n".join(s for s in low.splitlines()
                                               if not s.strip().startswith("decode_decimal-returns known"))),
        ("wrong tactic template", low.replace("decode_decimal-returns known = grind_qf",
                                               "decode_decimal-returns known = other_tactic")),
        ("extra structured goal", low.replace("found 1 error",
                                               "    goal returns, line 15 : ⟦x < 48 → result ≡ 255⟧ "
                                               "where x = args.x, result = if-x-lt48.value\nfound 1 error")),
        ("extra summary", low.replace("found 1 error", "found 2 errors\nfound 1 error")),
        ("trailing output", low + "\nother failure"),
    )
    for label, output in adversarial:
        require(output != low and not refused_contract(1, output, 1), f"{label} accepted")
    for exit_code in (0, 2, -9):
        require(not refused_contract(exit_code, low, 1), f"exit {exit_code} accepted as refusal")
    require(not refused_contract(1, digit, 1), "digit refusal accepted as low sentinel")
    print("PASS: all three complete captured refusal logs and adversarial regressions", flush=True)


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
