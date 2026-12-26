# Blood evaluation: a one-sided differential oracle

**Experimental only.** Blood is not a dependency of TarkSutra, not part of the proof kernel or trusted base, and cannot approve a rejected TarkSutra proof. Both compiler projects retain their own identities and licenses. No Blood source is imported; the small oracle is original Apache-2.0 code. Blood itself is MIT licensed.

## Snapshot (2026-12-26)

Anomaly's [Blood](https://github.com/anomalyco/blood) is a self-hosted native/WebAssembly systems language with incremental definition-level checking, typed effects, integrated test generation/model checking, ownership checks and bundled libraries. Its [current release v0.0.23](https://github.com/anomalyco/blood/releases/tag/v0.0.23) was published December 25 (source `f3fc22cb0beab5bef698feaf274a7d472deb61af`); official Linux x86-64 archive SHA-256 is pinned in CI. The project explicitly warns that it is pre-alpha, its ownership checker has known gaps, and certain libraries are unaudited. Performance numbers reported by Blood are not comparative TarkSutra benchmarks. Finite-state model checking/property tests are distinct from AnTT's machine-code theorem checks.

## What is incorporated

Blood is a **second-language reference implementation** for the already verified confined decimal argv decoder experiment in TarkSutra draft PR #20, exact head `94ba47930fcc8c5cfc5194fa7448802bf21458e1`. It emits a complete ordered 256-row ASCII decode roster. Python independently validates every row and optionally compares that roster against the actual freshly proof-producing TarkSutra ELF for each raw byte; NUL is encoded as an empty argv string. Existing TarkSutra acceptance additionally checks the six malformed cases. Blood is intentionally constrained to the reference/test side, not compiler, runtime, proof, or build dependencies. The six malformed inputs are not checked by Blood (its side uses a numerical byte domain).

CI uses the official pinned Blood archive (no install script or auto-update), VM and native test, native run, exact preview compiler checksum, and original PR20 producer source pinned by Git commit. It runs the existing ordinary checked producer build with `proved=True`, no new axioms and `checked=off` (fresh proof). No independent kernel recheck is repeated here: #20 has its own separate gate. No cross-language ABI or semantic equivalence theorem is implied; equality on the complete small byte-domain output is functional evidence only.

Local (trusted Linux, Blood 0.0.23, Clang >=16 for native):
```sh
blood check
blood test --engine vm
blood test
blood run > /tmp/blood-roster.txt
python3 -m unittest -v
python3 compare.py < /tmp/blood-roster.txt
# Optional: a trusted freshly built confined TarkSutra ELF from PR20:
python3 compare.py --elf /path/to/decimal_argv < /tmp/blood-roster.txt
```
Do not use external arbitrary binaries. A missing or incorrect row, output order, wrong exit code or any unexpected process output is a failure, not skip. Setup failures do not establish language-level failures.

Potential next work: independently measure cold/warm checking on equivalent projects; introduce seeded, replayable test cases for larger original TarkSutra validators; report resource/time and exact source identity. Blood's incremental cache or effect semantics must not be imported into TarkSutra without a separately specified and reviewed trust boundary. No production linkage or automatic adoption into main.

## Initial verified evidence

On Dec 26, the official pinned Linux archive was downloaded and its SHA-256 matched. The actual Blood command reported version 0.0.23. The exact original source passed `blood check` and one VM test that visits all 256 byte inputs. A separate well-typed mutation (subtract 47 instead of 48) failed that unchanged VM test at byte 48 with `assertion_failed: 1 != 0`; one executed, one failed, zero refused. Five Python guard tests passed. Local native compilation was explicitly blocked by missing Clang; no native output or cross-language agreement is claimed until the new hosted gate actually passes.
