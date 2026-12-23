# TarkSutra original proof example: bounded ASCII decimal byte

The function `decode_decimal` operates on every `u8`, returning decimal digit 0–9
for bytes 48–57 and sentinel 255 otherwise. Its total-function contract states
the exact mathematical mapping regardless of input. There is no allocation,
I/O, or foreign axiom in the decoder; it is distinct from the test executable's
unconfined stdin/exit-code adapter (EOF/error sentinel 254). The executable reads
at most the first byte, not a whole record or Unicode digit. The adapter's I/O
behavior is tested, not formally claimed by the decoder theorem.

The CI uses the released compiler, exact source and archive digests, isolated
external Bazel workspace, `proved=True`, `axioms=[]`, and `checked=off` to generate
fresh proof and executable. Python's `bytes.isdigit()` and `int()` serve as the
independent exhaustive oracle over all 256 bytes plus EOF. Then a well-typed
off-by-one mutation of the decoder is checked with the same contract and proof
tactic, and must fail with an actual tactic refusal. No loss of proof or parse
failure counts as successful mutation detection.

Scope: this is a one-byte primitive, not a production parser, Unicode decoder,
full input parser, independent dual-kernel proof, or proof of the compiler binary.
Gate success is required before calling the implementation verified.
