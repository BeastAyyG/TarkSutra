#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Offline candidate guards, independent argv oracle, and false-claim preparation."""
import argparse
import hashlib
import json
import os
import stat
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
DECODER_PREFIX_SHA = "8fc636aa6f410f95ea8c48fad4c45288dc5cdc4ba21cdfadc5feff3c4671da29"
GOOD_CLAUSE = "ensures = λ status _. Status inputs.arguments status;"
BAD_CLAUSE = "ensures = λ status _. status ≡ 0;"
MAX_NEGATIVE_LOG_BYTES = 65536


def require(test, reason):
    if not test:
        raise RuntimeError(reason)


def expected(args):
    if len(args) != 1 or len(args[0]) > 1:
        return 254
    raw = args[0]
    return int(raw) if raw.isdigit() else 255


def cases():
    # Linux argv strings cannot contain NUL. Empty encodes byte zero.
    for byte in range(256):
        yield [b"" if byte == 0 else bytes([byte])]
    # Distinguish malformed arity/length from arbitrary non-digit bytes.
    yield from [[], [b"12"], [b"\xff\xfe"], [b"1", b"2"], [b"", b""], [b"\xff", b"x", b"y"]]


def check_source(output=None):
    body = (ROOT / "producer/src/main.rt").read_bytes()
    prefix, marker, _ = body.partition(b"// Confined argv adapter:")
    require(bool(marker) and hashlib.sha256(prefix).hexdigest() == DECODER_PREFIX_SHA,
            "PR17 decoder prefix differs")
    claim = (ROOT / "claims/decimal_argv.antt").read_text(encoding="utf-8")
    require(claim.count(GOOD_CLAUSE) == 1 and BAD_CLAUSE not in claim,
            "exact independent positive clause absent or duplicated")
    roster = [tuple(args) for args in cases()]
    exact = [(b"" if byte == 0 else bytes([byte]),) for byte in range(256)] + [
        (), (b"12",), (b"\xff\xfe",), (b"1", b"2"), (b"", b""), (b"\xff", b"x", b"y"),
    ]
    require(roster == exact and len(set(roster)) == 262, "oracle roster changed or duplicated")
    roster_hash = hashlib.sha256(json.dumps([[arg.hex() for arg in args] for args in roster],
                                            separators=(",", ":")).encode()).hexdigest()
    print("ORACLE ROSTER SHA256", roster_hash, "cases", len(roster), file=output, flush=True)
    require([expected([b"" if i == 0 else bytes([i])]) for i in range(256)]
            == [i - 48 if 48 <= i <= 57 else 255 for i in range(256)], "oracle mapping differs")
    require(all(expected(args) == 254 for args in list(cases())[256:]), "malformed oracle differs")
    print("PASS candidate source digest and 256 + 6 reference roster (not a compiler/proof test)",
          file=output, flush=True)


def oracle(binary):
    require(not binary.is_symlink(), "ELF input must not be a symlink")
    p = binary.resolve(strict=True)
    require(stat.S_ISREG(p.stat().st_mode) and os.access(p, os.X_OK), "ELF input must be regular and executable")
    with p.open("rb") as stream:
        header = stream.read(64)
    require(len(header) == 64 and header[:7] == b"\x7fELF\x02\x01\x01"
            and int.from_bytes(header[16:18], "little") in (2, 3)
            and int.from_bytes(header[18:20], "little") == 62
            and int.from_bytes(header[20:24], "little") == 1,
            "expected little-endian ELF64 x86-64 executable")
    print("ELF SHA256", hashlib.sha256(p.read_bytes()).hexdigest(), p.name, flush=True)
    for args in cases():
        proc = subprocess.run([bytes(p), *args], input=b"", stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, env={}, timeout=5)
        require((proc.returncode, proc.stdout, proc.stderr) == (expected(args), b"", b""),
                f"{args!r}: wanted status {expected(args)}, got {proc!r}")
    print("PASS 256 raw argv byte encodings + 6 malformed cases:", p.name, flush=True)


def negative():
    # The dedicated workflow helper owns the fixed verifier path. This
    # byte-stream transform cannot read or write a caller-selected pathname.
    original = (ROOT / "claims/decimal_argv.antt").read_bytes()
    good, bad = GOOD_CLAUSE.encode("utf-8"), BAD_CLAUSE.encode("utf-8")
    require(sys.stdin.buffer.read(len(original) + 1) == original,
            "verifier claim differs from trusted source")
    require(original.count(good) == 1 and bad not in original, "claim mutation anchor changed")
    mutated = original.replace(good, bad, 1)
    # Only the exact exit-status claim changes; all checker inputs are retained.
    require(mutated != original and mutated.count(bad) == 1, "invalid claim mutation")
    sys.stdout.buffer.write(mutated)
    sys.stdout.buffer.flush()
    print("NEGATIVE CLAIM", hashlib.sha256(mutated).hexdigest(), file=sys.stderr, flush=True)


# Captured on the pinned checker in actual run 51766277542/job 160032870010.
# Require the complete ordered recheck output and exact quoted type-mismatch
# diagnostic. Status 1 alone also covers parsing or unbound-name errors.
NEGATIVE_STAGES = (
    "the claim, from source",
    "the MIR, as modules",
    "the backend's proof, and the MIR",
    "the program's proof",
)
NEGATIVE_DIAGNOSTIC = (
    'antt-core: "final.core.antt": "Final.theorem": 1:1: TypeMismatch: '
    "in the check of `Final.theorem`: the kernel refuses this (TypeMismatch)"
)


def refused_false_claim(output):
    return output.splitlines() == [*NEGATIVE_STAGES, NEGATIVE_DIAGNOSTIC]


def negative_diagnostic_regressions(output=None):
    captured = (ROOT / "fixtures/negative-final-core.txt").read_text(encoding="utf-8")
    require(refused_false_claim(captured), "actual pinned final-core diagnostic refused")
    adversarial = (
        captured.replace('"final.core.antt"', 'final.core.antt'),
        captured.replace('"Final.theorem"', '"Final.is_proved"'),
        captured.replace("Final.theorem", "Other.theorem"),
        captured.replace("TypeMismatch", "UnboundName"),
        captured.replace("TypeMismatch", "Parse"),
        captured.replace("TypeMismatch", "ResourceLimit"),
        captured.replace('1:1:', '2:1:'),
        captured.replace("the program's proof\n", ""),
        captured.replace("the claim, from source\n", ""),
        "setup failed\n" + captured,
        captured + "antt-core: additional unrelated failure\n",
        captured + NEGATIVE_DIAGNOSTIC + "\n",
        captured.replace(NEGATIVE_DIAGNOSTIC, "antt-core: generic refusal (TypeMismatch)"),
    )
    require(all(not refused_false_claim(case) for case in adversarial),
            "invalid or unrelated negative-checker diagnostic accepted")
    print("PASS captured negative core diagnostic and adversarial refusals", file=output, flush=True)


def check_negative_log():
    record = sys.stdin.buffer.read(MAX_NEGATIVE_LOG_BYTES + 1)
    require(len(record) <= MAX_NEGATIVE_LOG_BYTES, "negative checker diagnostic exceeds bounded input")
    require(refused_false_claim(record.decode("utf-8")),
            "negative checker did not emit the exact pinned Final.theorem TypeMismatch")
    print("PASS exact actual independent Final.theorem TypeMismatch diagnostic", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--elf", type=Path, action="append", default=[])
    negative_mode = p.add_mutually_exclusive_group()
    negative_mode.add_argument("--negative-claim", action="store_true",
                               help="read exact positive claim from stdin, emit mutation on stdout")
    negative_mode.add_argument("--negative-log", action="store_true",
                               help="check the bounded captured negative diagnostic from stdin")
    a = p.parse_args()
    if (a.negative_claim or a.negative_log) and a.elf:
        p.error("negative modes cannot be combined with ELF execution")
    # Keep mutation stdout exclusively the claim bytes, never test diagnostics.
    output = sys.stderr if a.negative_claim else None
    check_source(output=output)
    negative_diagnostic_regressions(output=output)
    require(len(a.elf) <= 2, "expected no more than producer/reference ELF pair")
    if len(a.elf) == 2:
        require(not os.path.samefile(*a.elf), "producer and reference must be separate files")
    for elf in a.elf:
        oracle(elf)
    if a.negative_claim:
        negative()
    if a.negative_log:
        check_negative_log()


if __name__ == "__main__":
    main()
